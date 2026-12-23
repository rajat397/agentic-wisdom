"""The five operations as functions over the log (R0 subset)."""

import hashlib
import json

from .canonical import canonical_bytes
from .channel import trust_for_channel
from .errors import INVALID_REQUEST, TRUST_ESCALATION, WisdomError
from .paging import (
    QUOTE_PREFIX,
    authority_for,
    freshness_of,
    fts_query,
    item_tokens,
    value_text,
)

_REQUIRED_ENVELOPE = ("protocol_version", "idempotency_key", "project_id",
                      "session_id", "harness")


def _validate_envelope(req):
    for field in _REQUIRED_ENVELOPE:
        if not req.get(field):
            raise WisdomError(INVALID_REQUEST, f"missing {field}")


def _build_datoms(req):
    channel = req.get("channel")
    if not channel:
        raise WisdomError(INVALID_REQUEST, "missing channel: provenance cannot be built")
    derived = trust_for_channel(channel)
    provenance = {
        "channel": channel,
        "harness_id": req["harness"]["id"],
        "session_id": req["session_id"],
        "actor": req.get("actor", "agent:unknown"),
        "source_ref": req.get("source_ref"),
    }
    datoms = []
    for obs in req.get("observations", []):
        if "e" not in obs or "a" not in obs or "v" not in obs:
            raise WisdomError(INVALID_REQUEST, "observation needs e, a, v")
        if obs.get("trust") is not None and obs["trust"] != derived:
            raise WisdomError(
                TRUST_ESCALATION,
                f"channel {channel} carries {derived}, not {obs['trust']}",
            )
        datoms.append({
            "e": obs["e"],
            "a": obs["a"],
            "v": obs["v"],
            "valid_from": obs.get("valid_from"),
            "valid_to": obs.get("valid_to"),
            "op": "assert",
            "trust": derived,
            "provenance": provenance,
        })
    return datoms


def checkpoint(log, req, now=None):
    """Validate, derive trust, append one transaction, return the receipt."""
    _validate_envelope(req)
    datoms = _build_datoms(req)
    result = log.append(
        op="checkpoint",
        writer_session_id=req["session_id"],
        datoms=datoms,
        now=now,
        idempotency_key=req["idempotency_key"],
    )
    return {
        "status": "ok",
        "idempotency_key": req["idempotency_key"],
        "tx_seq": result["tx_seq"],
        "log_head": log.head(),
        "accepted": result["datom_ids"],
        "rejected": [],
    }


def recall(log, req, now=None):
    """Assemble one page of memory under the tier's token budget."""
    from .txlog import utc_now

    _validate_envelope(req)
    text = (req.get("query") or {}).get("text")
    if not text:
        raise WisdomError(INVALID_REQUEST, "query.text is required in the R0 slice")
    tier = req.get("tier", "on_demand")
    budget = req.get("budget") or {}
    max_tokens = int(budget.get("max_tokens", 2000))
    max_items = int(budget.get("max_items", 50))
    now = now or utc_now()

    retracted = {
        json.loads(row[0])
        for row in log.conn.execute("SELECT v_json FROM datom WHERE op='retract'")
    }
    match = fts_query(text)
    rows = [] if match is None else log.conn.execute(
        "SELECT d.id, d.content, d.trust, d.provenance, d.tx_seq, bm25(fts)"
        " FROM fts JOIN fts_doc fd ON fts.rowid = fd.rowid"
        " JOIN datom d ON d.id = fd.datom_id"
        " WHERE fts MATCH ? ORDER BY bm25(fts)",
        (match,),
    ).fetchall()

    items, seen = [], set()
    used = dropped = deduped = 0
    for did, content_text, trust, prov_text, tx_seq, bm25 in rows:
        if did in retracted:
            continue
        content = json.loads(content_text)
        raw = value_text(content)
        if raw in seen:
            deduped += 1
            continue
        quote = trust == "untrusted"
        delivered = (QUOTE_PREFIX + raw) if quote else raw
        tokens = item_tokens(delivered)
        if used + tokens > max_tokens or len(items) >= max_items:
            dropped += 1
            continue
        seen.add(raw)
        used += tokens
        fresh = freshness_of(content.get("valid_from"), content.get("valid_to"), now)
        provenance = json.loads(prov_text)
        items.append({
            "datom_ids": [did],
            "rung": "observation",
            "trust": trust,
            "effective_trust": trust,
            "authority": authority_for(trust, fresh["state"]),
            "provenance": provenance,
            "freshness": {**fresh, "tx_seq": tx_seq},
            "conflict": {"conflicted": False, "conflict_id": None, "other_datom_ids": []},
            "source_refs": [provenance["source_ref"]] if provenance.get("source_ref") else [],
            "quote_only": quote,
            "score": round(-bm25, 6),
            "rank_reasons": ["bm25"],
            "text": delivered,
        })

    index_head = log.conn.execute(
        "SELECT built_from_head FROM view_head WHERE view='fts'"
    ).fetchone()
    index_head = index_head[0] if index_head else "GENESIS"
    log_head = log.head()
    page_id = "page:" + hashlib.sha256(
        canonical_bytes({"query": text, "tier": tier,
                         "ids": [i["datom_ids"] for i in items]})
    ).hexdigest()[:16]
    return {
        "page_id": page_id,
        "tier": tier,
        "as_of": {"request_now": now, "tx_seq": log.conn.execute(
            "SELECT COALESCE(MAX(tx_seq),0) FROM tx").fetchone()[0]},
        "log_head": log_head,
        "index_head": index_head,
        "degraded": {"flag": index_head != log_head,
                     "reason": "view behind log" if index_head != log_head else None},
        "budget": {"unit": "approx:chars/4", "max": max_tokens, "used": used,
                   "dropped_items": dropped, "deduped_items": deduped},
        "items": items,
        "cursor": None,
    }
