"""Aggregate the evidence the R0 gate reads, straight from the log."""

import json
import sqlite3
from collections import Counter

from .canonical import canonical_bytes, reject_nonfinite_constant, strict_float
from .errors import INVALID_REQUEST, STORAGE, WisdomError
from .txlog import _decode_text, _parse_ts


def measure(log, since=None):
    """Counts and token delivery per tier. No judgement - raw numbers.
    `since` filters only the tx count; other counters are lifetime totals.
    Legacy rows with unparseable tx_time are counted unfiltered but
    excluded by any since filter (pinned semantics, R34 F5)."""
    if since is not None and (not isinstance(since, str)
                              or _parse_ts(since) is None):
        raise WisdomError(INVALID_REQUEST,
                          "since must be an ISO timestamp or null")
    conn = log.conn
    if since:
        # Parse-compare by instant, not lexical SQL text compare: stored
        # tx_time forms vary (Z / naive / date-only) while instants are
        # equal at boundaries (R32 F4).
        _since_dt = _parse_ts(since)
        txs = 0
        for (_tseq,) in conn.execute("SELECT tx_seq FROM tx"):
            _dt = _parse_ts(log._envelope_tx_time(_tseq))
            if _dt is not None and _dt >= _since_dt:
                txs += 1
    else:
        txs = conn.execute("SELECT count(*) FROM tx").fetchone()[0]
    try:
        datoms = conn.execute(
            "SELECT CAST(d.trust AS BLOB), json_extract(CAST(d.provenance AS BLOB), '$.channel') FROM datom d"
        ).fetchall()
    except sqlite3.Error as err:
        raise WisdomError(
            STORAGE, f"corrupt provenance: {err}") from err
    by_trust = Counter(_decode_text(t, "trust") for t, _ in datoms)
    by_channel = Counter(c or "unknown" for _, c in datoms)
    _rung_counts = Counter()
    for _mid, _mc, _me2, _ma2, _mop2, _mtr2, _mvf2, _mvt2, ptext, _mvj2 in conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(e AS BLOB),"
            " CAST(a AS BLOB), CAST(op AS BLOB), CAST(trust AS BLOB),"
            " CAST(valid_from AS BLOB), CAST(valid_to AS BLOB),"
            " CAST(provenance AS BLOB), CAST(v_json AS BLOB) FROM datom"):
        _mcontent = log.plain_content(_mc, _mid, _mvj2)
        log.verify_datom_identity(
            _mid, _mcontent, _mvj2, ops=("assert", "retract", "redact"))
        if _mcontent.get("a") == "wisdom.rung" \
                and _mcontent.get("op") == "assert":
            _rv = _mcontent.get("v")
            _rung_counts[_rv if isinstance(_rv, str) else "shredded"] += 1
        if _decode_text(_me2, "entity") != _mcontent.get("e") \
                or _decode_text(_ma2, "attribute") != _mcontent.get("a") \
                or _decode_text(_mop2, "op") != _mcontent.get("op") \
                or _decode_text(_mtr2, "trust") != _mcontent.get("trust") \
                or _decode_text(_mvf2, "valid_from") \
                != _mcontent.get("valid_from") \
                or _decode_text(_mvt2, "valid_to") \
                != _mcontent.get("valid_to"):
            raise WisdomError(STORAGE,
                              "column/content mismatch in measure scan")
        try:
            _pv = json.loads(ptext,
                             parse_constant=reject_nonfinite_constant,
                             parse_float=strict_float)
        except Exception as err:
            raise WisdomError(
                STORAGE, f"corrupt provenance: {err}") from err
        if not isinstance(_pv, dict):
            raise WisdomError(STORAGE,
                              "corrupt provenance: not an object")
        try:
            _same_pv = canonical_bytes(_pv) == canonical_bytes(
                _mcontent.get("provenance"))
        except (ValueError, TypeError, OverflowError,
                RecursionError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"corrupt provenance: {err}") from err
        if not _same_pv:
            raise WisdomError(
                STORAGE, "provenance column/content mismatch")
        if not {"channel", "harness_id", "session_id", "actor",
                        "source_ref"} <= set(_pv):
            raise WisdomError(STORAGE,
                              "corrupt provenance: missing fields")
        for _fld in ("channel", "harness_id", "session_id", "actor",
                     "source_ref"):
            _fv = _pv.get(_fld)
            if _fld == "source_ref":
                if _fv is not None and not isinstance(_fv, str):
                    raise WisdomError(
                        STORAGE, f"corrupt provenance field {_fld}")
            elif not isinstance(_fv, str) or not _fv:
                raise WisdomError(
                    STORAGE, f"corrupt provenance field {_fld}")
            if isinstance(_fv, str):
                try:
                    _fv.encode("utf-8")
                except UnicodeEncodeError as err:
                    raise WisdomError(
                        STORAGE,
                        f"corrupt provenance field {_fld}") from err
        _sr = _pv.get("source_ref")
        if _sr is not None and not isinstance(_sr, str):
            raise WisdomError(
                STORAGE, "corrupt provenance field source_ref")
    def _rung_key(v):
        return v if isinstance(v, str) else "shredded"
    rungs = _rung_counts
    deliveries = conn.execute("SELECT count(*) FROM delivery_audit").fetchone()[0]
    tokens = Counter({_decode_text(_t, "tier"): _n for _t, _n in conn.execute(
        "SELECT CAST(tier AS BLOB), sum(tokens) FROM delivery_audit GROUP BY CAST(tier AS BLOB)").fetchall()})
    sessions = conn.execute(
        "SELECT count(DISTINCT CAST(session_id AS BLOB)) FROM delivery_audit").fetchone()[0]
    datoms_by_op = Counter(_decode_text(op, "op") for (op,) in conn.execute("SELECT CAST(op AS BLOB) FROM datom"))
    redactions = datoms_by_op.get("redact", 0)
    pages_by_tier = {_decode_text(_t, "tier"): _n for _t, _n in conn.execute(
        "SELECT CAST(tier AS BLOB), count(DISTINCT CAST(session_id AS BLOB) || '|' || CAST(delivered_at AS BLOB) || '|' || CAST(page_id AS BLOB))"
        " FROM delivery_audit WHERE page_id IS NOT NULL GROUP BY CAST(tier AS BLOB)").fetchall()}
    assigned_total = conn.execute(
        "SELECT count(*) FROM delivery_audit").fetchone()[0]
    exposed_total = conn.execute(
        "SELECT count(*) FROM delivery_audit"
        " WHERE CAST(exposed AS BLOB) = CAST(1 AS BLOB)").fetchone()[0]
    decisions_linked = conn.execute(
        "SELECT count(*) FROM delivery_audit WHERE decision_id IS NOT NULL"
    ).fetchone()[0]
    decision_changed = conn.execute(
        "SELECT count(*) FROM delivery_audit"
        " WHERE CAST(outcome AS BLOB) = CAST('changed' AS BLOB)"
    ).fetchone()[0]
    tokens_exposed = Counter({_decode_text(_t, "tier"): _n for _t, _n in conn.execute(
        "SELECT CAST(tier AS BLOB), sum(tokens) FROM delivery_audit"
        " WHERE CAST(exposed AS BLOB) = CAST(1 AS BLOB)"
        " GROUP BY CAST(tier AS BLOB)").fetchall()})
    stale_returns = conn.execute(
        "SELECT count(*) FROM delivery_audit"
        " WHERE CAST(exposed AS BLOB) = CAST(1 AS BLOB)"
        " AND CAST(freshness_state AS BLOB) IN"
        " (CAST('stale' AS BLOB), CAST('expired' AS BLOB))").fetchone()[0]
    verdicts_by_reason = Counter()
    for (codes,) in conn.execute(
            "SELECT CAST(reason_codes AS BLOB) FROM delivery_audit WHERE reason_codes IS NOT NULL"):
        for code in _decode_text(codes, "reason_codes").split(","):
            if code:
                verdicts_by_reason[code] += 1
    conflicts_resolved = sum(
        1 for (a, _op) in conn.execute(
            "SELECT CAST(a AS BLOB), CAST(op AS BLOB) FROM datom")
        if _decode_text(_op, "op") == "assert"
        and _decode_text(a, "attribute") == "wisdom.supersedes")
    try:
        lease_acquisitions = int(log.get_meta("lease_token_highwater", "0") or 0)
    except (TypeError, ValueError) as err:
        raise WisdomError(
            STORAGE, f"corrupt lease highwater: {err}") from err
    _vh = conn.execute(
        "SELECT CAST(built_from_head AS BLOB) FROM view_head WHERE view = 'fts'").fetchone()
    if _vh:
        _lag = conn.execute(
            "SELECT count(*) FROM tx WHERE tx_seq >"
            " (SELECT COALESCE(MAX(tx_seq), 0) FROM tx"
            " WHERE CAST(tx_digest AS BLOB) = CAST(? AS BLOB))",
            (_decode_text(_vh[0], "built_from_head"),)).fetchone()[0]
    else:
        _lag = conn.execute("SELECT count(*) FROM tx").fetchone()[0]  # unfiltered: lag is view state, not since-scoped
    return {
        "project_id": log.get_meta("project_id"),
        "log": {"txs": txs, "datoms": len(datoms), "head": log.head(),
                "chain_ok": log.verify_chain() is None},
        "datoms_by_trust": dict(by_trust),
        "datoms_by_channel": dict(by_channel),
        "datoms_by_op": dict(datoms_by_op),
        "rungs": dict(rungs),
        "redactions": redactions,
        "deliveries": deliveries,
        "tokens_by_tier": dict(tokens),
        "tokens_exposed_by_tier": dict(tokens_exposed),
        "pages_by_tier": pages_by_tier,
        "stale_returns": stale_returns,
        "assigned_total": assigned_total,
        "exposed_total": exposed_total,
        "decisions_linked": decisions_linked,
        "decision_changed": decision_changed,
        "conflicts_resolved": conflicts_resolved,
        "conflicts_resolved_basis": "supersedes datoms (proxy; creation events not persisted)",
        "verdicts_by_reason": dict(verdicts_by_reason),
        "lease_acquisitions": lease_acquisitions,
        "index_lag_tx": _lag,
        "unavailable": {
            "budget_drops": "not persisted per page (page budget reports only)",
            "promotion_denials_by_code": "denials are receipt-only, not logged",
            "erasure_verification_results": "receipt-only; tombstones prove erasure",
            "conflicts_created": "derived at recall time, not persisted",
            "lease_fences": "rejections are not logged",
            "degraded_seconds": "not tracked",
            "idempotent_replays": "replay hits are not counted",
        },
        "delivering_sessions": sessions,
    }
