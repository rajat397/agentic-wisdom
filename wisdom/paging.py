"""Context paging: rank, render and fit memory into a token budget.

The context window is the scarce resource, so this module is the hot path:
what is delivered, in what order, with what authority, and how much of the
budget each item costs.
"""

import base64
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone

from .canonical import canonical_bytes, reject_nonfinite_constant, strict_float
from .errors import CURSOR, STORAGE, WisdomError
from .txlog import _parse_ts  # noqa: F401 - single shared ts parser (R34 F4)

# Delivered text for an untrusted item is always demarcated as data.
QUOTE_PREFIX = "[untrusted - quote only] "

RUNG_ORDER = {"observation": 0, "belief": 1, "wisdom": 2}

METADATA_TOKENS = 32  # per-item envelope estimate (assumed), chars/4 unit

_WORD = re.compile(r"\w+", re.UNICODE)


def word_tokens(text):
    return _WORD.findall(text or "")


def fts_query(text):
    """Turn free text into a safe FTS5 expression (None when nothing matches).

    Prompt text is arbitrary: commas, parentheses, quotes and operators are
    syntax to FTS5. Tokenize to words, quote each, and OR them so recall ranks
    rather than crashes.
    """
    tokens = word_tokens(text)
    if not tokens:
        return None
    return " OR ".join(f'"{t}"' for t in tokens)


def estimate_tokens(text):
    """Declared unit: approx. chars/4 (no tokenizer in the slice)."""
    return (len(text) + 3) // 4


def item_tokens(text):
    return estimate_tokens(text) + METADATA_TOKENS


def value_text(content):
    v = content.get("v")
    if isinstance(v, str):
        return v
    try:
        return canonical_bytes(v).decode("utf-8")
    except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
        raise WisdomError(
            STORAGE, f"corrupt datom value: {err}") from err


_W_RUNG = {"observation": 0.4, "belief": 0.8, "wisdom": 1.0}
_W_TRUST = {"untrusted": 0.5, "assistant": 0.7, "system": 0.9, "user": 1.0}
_W_FRESH = {"fresh": 1.0, "unverified": 0.8, "stale": 0.4, "unknown": 0.5, "expired": 0.2}
_W_DUP = 0.5

def shingles(text):
    tokens = word_tokens((text or "").lower())
    if len(tokens) < 5:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i:i + 5]) for i in range(len(tokens) - 4)}

def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)




def freshness_of(valid_from, valid_to, now, *, tx_time=None, source_ref=None,
                 ttl_days=None, last_corroboration=None):
    # Spec 8.10, first matching row wins. Callers pass last_corroboration
    # from the corroboration scan and source_ref=None when a recorded
    # offline source check exists; wisdom.expires_at has no storage yet.
    t_eval = _parse_ts(now) or datetime.now(timezone.utc)
    vf, vt = _parse_ts(valid_from), _parse_ts(valid_to)
    tx_dt = _parse_ts(tx_time)
    lc = _parse_ts(last_corroboration) or tx_dt
    age_seconds = int((t_eval - lc).total_seconds() // 1) if lc else None
    if vt is not None and vt <= t_eval:
        state = "expired"
    else:
        if (ttl_days is not None and lc is not None
                and (t_eval - lc).total_seconds() >= ttl_days * 86400):
            state = "stale"
        elif source_ref:
            state = "unverified"
        elif (vf is None and vt is None and ttl_days is None) or (
                vf is not None and t_eval < vf):
            state = "unknown"
        else:
            state = "fresh"
    return {"state": state, "valid_from": valid_from, "valid_to": valid_to,
            "tx_time": tx_time, "age_seconds": age_seconds}


def authority_for(trust, freshness_state, *, rung=None, conflicted=False,
                  revoked=False):
    # Spec 8.7 evaluation order, first match wins; codes exact per C-208.
    if revoked:
        return {"verdict": "deny", "reason_codes": ["revoked"], "may_rely": False}
    if conflicted:
        return {"verdict": "deny", "reason_codes": ["conflicted"], "may_rely": False}
    if trust == "untrusted" or trust not in ("assistant", "system", "user"):
        return {"verdict": "quote_only", "reason_codes": ["untrusted_channel"],
                "may_rely": False}
    if rung == "observation":
        return {"verdict": "caution", "reason_codes": ["observation_only"],
                "may_rely": False}
    codes = {"stale": "stale", "unknown": "unknown_freshness",
             "expired": "expired", "unverified": "unverified_source"}
    if freshness_state in codes:
        return {"verdict": "caution", "reason_codes": [codes[freshness_state]],
                "may_rely": False}
    return {"verdict": "rely", "reason_codes": [], "may_rely": True}


def rank_candidates(deliverable, eff, conflicts, limit=None):
    # Spec 10.3/10.4: greedy selection by final score (relevance_norm x
    # weights - dup penalty), datom-id tie-break; near-duplicates at
    # Jaccard >= 0.9 collapse unless opposite sides of a conflict.
    # `limit` caps greedy rounds (pages only need the ranked prefix);
    # the tail keeps base-score order deterministically. Redundancy is
    # maintained incrementally against the growing selected set.
    if not deliverable:
        return [], 0
    lo = min(c["score"] for c, _ in deliverable)
    hi = max(c["score"] for c, _ in deliverable)
    def rel(c):
        return 1.0 if hi == lo else (c["score"] - lo) / (hi - lo)
    def base_final(c, rung):
        return (rel(c) * _W_RUNG.get(rung, 0.4)
                * _W_TRUST.get(eff.get(c["did"], c["trust"]), 0.5)
                * _W_FRESH.get(c["fresh"]["state"], 0.5))
    remaining = list(deliverable)
    _sh_cache = {}
    _red = {}
    _hit = set()
    selected = []  # (did, shingles, other_datom_ids)
    ranked, deduped = [], 0
    while remaining:
        if limit is not None and len(ranked) >= limit:
            break
        best = None
        for i, (c, rung) in enumerate(remaining):
            if c["did"] in _hit:
                continue
            final = base_final(c, rung) - _W_DUP * _red.get(c["did"], 0.0)
            key = (-final, c["did"])
            if best is None or key < best[0]:
                best = (key, i, final, _red.get(c["did"], 0.0))
        if best is None:
            break
        _, bi, bfinal, bred = best
        bc, brung = remaining.pop(bi)
        if bc["did"] not in _sh_cache:
            _sh_cache[bc["did"]] = shingles(bc["delivered"])
        bc["final_score"] = round(bfinal, 6)
        bc["redundancy"] = bred
        ranked.append((bc, brung))
        _bc_others = conflicts.get(bc["did"], {}).get("other_datom_ids") or []
        selected.append((bc["did"], _sh_cache[bc["did"]], _bc_others))
        # Incremental redundancy/dedupe update against the new selection only.
        _bsh = _sh_cache[bc["did"]]
        _still = []
        for c, rung in remaining:
            if c["did"] in _hit:
                continue
            if c["did"] not in _sh_cache:
                _sh_cache[c["did"]] = shingles(c["delivered"])
            _j = jaccard(_sh_cache[c["did"]], _bsh)
            if _j > _red.get(c["did"], 0.0):
                _red[c["did"]] = _j
            _opp = (c["did"] in _bc_others or bc["did"] in
                    (conflicts.get(c["did"], {}).get("other_datom_ids") or []))
            if _j >= 0.9 and not _opp:
                _hit.add(c["did"])
                deduped += 1
                continue
            _still.append((c, rung))
        remaining = _still
    if remaining:
        _tail = []
        for c, rung in remaining:
            if c["did"] in _hit:
                continue
            _tail.append(((-base_final(c, rung), c["did"]), c, rung))
        _kept = list(selected)
        for _key, c, rung in sorted(_tail):
            if c["did"] not in _sh_cache:
                _sh_cache[c["did"]] = shingles(c["delivered"])
            _sh = _sh_cache[c["did"]]
            _red_t, _hit_t = 0.0, False
            for _sdid, _ssh, _sothers in _kept:
                _j = jaccard(_sh, _ssh)
                _red_t = max(_red_t, _j)
                _opp = (c["did"] in _sothers or _sdid in
                        (conflicts.get(c["did"], {}).get("other_datom_ids") or []))
                if _j >= 0.9 and not _opp:
                    _hit_t = True
            if _hit_t:
                if c["did"] not in _hit:
                    _hit.add(c["did"])
                    deduped += 1
                continue
            c["final_score"] = round(base_final(c, rung) - _W_DUP * _red_t, 6)
            c["redundancy"] = _red_t
            ranked.append((c, rung))
            _kept.append((c["did"], _sh,
                          conflicts.get(c["did"], {}).get("other_datom_ids") or []))
    return ranked, deduped


def encode_cursor(secret, payload):
    body = base64.urlsafe_b64encode(canonical_bytes(payload)).rstrip(b"=").decode()
    mac = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{mac}"


def decode_cursor(secret, token):
    try:
        body, mac = token.split(".", 1)
        expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(mac, expected):
            raise ValueError("bad mac")
        padded = body + "=" * (-len(body) % 4)
        _payload = json.loads(base64.urlsafe_b64decode(padded),
                              parse_constant=reject_nonfinite_constant,
                              parse_float=strict_float)
        if not isinstance(_payload, dict):
            raise ValueError("cursor payload malformed")
        return _payload
    except Exception as err:
        raise WisdomError(CURSOR, "invalid cursor") from err
