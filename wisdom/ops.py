"""The five operations as functions over the log (R0 subset)."""

import hashlib
import json
import math
import re
from pathlib import Path

from .canonical import canonical_bytes, reject_nonfinite_constant, strict_float
from .channel import TRUST_ORDER, endorse_ceiling, trust_for_channel, trust_rank
from .errors import (
    AS_OF_FUTURE,
    BLOB_TOO_LARGE,
    CONFLICT_UNRESOLVED,
    BUDGET_TOO_SMALL,
    CURSOR,
    INVALID_BUDGET,
    INVALID_REQUEST,
    LEGAL_HOLD,
    PARTIAL,
    NEEDS_CORROBORATION,
    PROJECT_NOT_FOUND,
    PROTOCOL_VERSION,
    OWNER_REQUIRED,
    PROMOTION_DENIED,
    TARGET_NOT_FOUND,
    SECRET_BLOCKED,
    STORAGE,
    TRUST_ESCALATION,
    UNAUTHORIZED,
    WisdomError,
)
from .datom import datom_id
from .txlog import _decode_text
from .scope import find_secret
from .paging import (
    QUOTE_PREFIX,
    RUNG_ORDER,
    authority_for,
    freshness_of,
    _parse_ts,
    rank_candidates_iter,
    decode_cursor,
    encode_cursor,
    fts_query,
    word_tokens,
    item_tokens,
    value_text,
)

_REQUIRED_ENVELOPE = ("protocol_version", "idempotency_key", "project_id",
                      "session_id", "harness")

# Section 7.5 / schema defs (wisdom/schemas/defs.json carries the same patterns).
ENTITY_PATTERN = r"^[a-z][a-z0-9+.-]*:[^\s\x00-\x1f]{1,511}$"
ATTRIBUTE_PATTERN = r"^[a-z][a-z0-9]*(\.[a-z0-9_-]+)+$"
IDEM_KEY_PATTERN = r"^[\x21-\x7e]+$"
INLINE_CAP_BYTES = 16 * 1024
_BOUNDARIES = {"session_start", "prompt_submit", "pre_compact", "stop",
               "subagent_stop", "tool_output", "ttl_tick", "user_request"}
_TIERS = {"always", "on_demand", "background"}
# Spec 11.1 default TTLs by rung (days since last corroboration);
# wisdom has none. Session-task/handoff/blob rows are not datom rungs.
_TTL_DAYS = {"observation": 7, "belief": 90}
# Authority plumbing is never deliverable content (10.7 items are beliefs).
_META_ATTRS = {"wisdom.rung", "wisdom.promotion.basis", "wisdom.owner",
               "wisdom.supersedes", "wisdom.trust.endorse", "wisdom.conflict.rule",
               "wisdom.evidence", "wisdom.rationale", "wisdom.source.check"}
# Spec 9.9 envelope reserve (tokens), spent before item budget.
_RESERVE = {"always": 32, "on_demand": 64, "background": 64}

def _ph_list(values):
    return ",".join("?" * len(values))


def _epoch_seconds(ts):
    from datetime import datetime, timezone
    dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _safe_repr(value):
    """Repr for error messages over untrusted values (R44 F6): deep or
    hostile containers must never crash error formatting itself."""
    try:
        return repr(value)[:80]
    except Exception:  # noqa: BLE001 - repr itself is the failure mode
        return f"<{type(value).__name__}>"


def _validate_envelope(req):
    if not isinstance(req, dict):
        raise WisdomError(INVALID_REQUEST, "request must be a JSON object")
    for field in _REQUIRED_ENVELOPE:
        if not req.get(field):
            raise WisdomError(INVALID_REQUEST, f"missing {field}")
    version = req["protocol_version"]
    if version != "0.1":
        raise WisdomError(PROTOCOL_VERSION, f"unknown protocol version {_safe_repr(version)}")
    key = req["idempotency_key"]
    if (not isinstance(key, str) or not 8 <= len(key) <= 128
            or not re.fullmatch(IDEM_KEY_PATTERN, key)):
        raise WisdomError(INVALID_REQUEST, "idempotency_key must be 8-128 printable characters")
    harness = req["harness"]
    if (not isinstance(harness, dict)
            or not isinstance(harness.get("id"), str) or not harness["id"]
            or not isinstance(harness.get("version"), str) or not harness["version"]):
        raise WisdomError(INVALID_REQUEST,
                          "harness must be an object with non-empty id and version")
    # Envelope string typing + encodability (R24 F1/R28 F2): session/project
    # must be non-empty strings — containers crash sqlite binds downstream.
    for _f in ("session_id", "project_id"):
        if not isinstance(req.get(_f), str) or not req.get(_f):
            raise WisdomError(INVALID_REQUEST,
                              f"{_f} must be a non-empty string")
        _require_encodable(req[_f], _f)
    _require_encodable(harness["id"], "harness id")
    _require_encodable(harness["version"], "harness version")
    # Envelope fields persist (provenance, meta, tx writer, audit,
    # idempotency): secret-scan them at the single envelope gate so
    # every op surface is covered (R45 F1/F3/F4/F6).
    _reject_secret_shapes(key)
    _reject_secret_shapes(req["session_id"])
    _reject_secret_shapes(req["project_id"])
    _reject_secret_shapes(harness["id"])
    _reject_secret_shapes(harness["version"])


def _check_project(log, req):
    """One log binds one project (C-905); import is the only cross path."""
    bound = log.get_meta("project_id")
    if bound and req.get("project_id") != bound:
        raise WisdomError(PROJECT_NOT_FOUND,
                          f"project {_safe_repr(req.get('project_id'))} is not bound to this log")


def _validate_assertion(e, a, v):
    if not isinstance(e, str) or not re.fullmatch(ENTITY_PATTERN, e):
        raise WisdomError(INVALID_REQUEST, f"invalid entity id {_safe_repr(e)}")
    if not isinstance(a, str) or not re.fullmatch(ATTRIBUTE_PATTERN, a):
        raise WisdomError(INVALID_REQUEST, f"invalid attribute {_safe_repr(a)}")
    _reject_secret_shapes(e)
    _reject_secret_shapes(a)
    try:
        _enc = canonical_bytes(v)
    except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
        raise WisdomError(INVALID_REQUEST,
                          f"value is not canonicalizable: {err}") from err
    if len(_enc) > INLINE_CAP_BYTES:
        raise WisdomError(BLOB_TOO_LARGE, "inline value exceeds 16 KiB; register as artifact")


def _reject_secret_shapes(value):
    """Recursive secret scan for free-form stored fields (R42 F2):
    metadata, artifact refs, commit evidence/rationale — the write
    gate applies to every field that persists, not just observations."""
    if isinstance(value, str):
        hit = find_secret(value)
        if hit:
            raise WisdomError(
                SECRET_BLOCKED,
                f"a {hit}-shaped secret was blocked at the write boundary")
    elif isinstance(value, dict):
        for _k, _v in value.items():
            _reject_secret_shapes(_k)
            _reject_secret_shapes(_v)
    elif isinstance(value, list):
        for _v in value:
            _reject_secret_shapes(_v)


def _validate_budget(budget, default_max=None):
    """Schema budget: max_tokens required>=32 when a budget is supplied."""
    if budget is None:
        return default_max
    if not isinstance(budget, dict):
        raise WisdomError(INVALID_BUDGET, "budget must be an object")
    if "max_tokens" not in budget:
        raise WisdomError(INVALID_BUDGET, "budget.max_tokens is required")
    max_tokens = budget["max_tokens"]
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens < 32:
        raise WisdomError(INVALID_BUDGET, "budget.max_tokens must be an integer >= 32")
    max_items = budget.get("max_items", 50)
    if not isinstance(max_items, int) or isinstance(max_items, bool) or max_items < 1:
        raise WisdomError(INVALID_BUDGET, "budget.max_items must be an integer >= 1")
    return max_tokens


def _reject_nonfinite(v, _depth=0):
    """JSON-value gate for assertion values (R18 F2/R20 F2): finite
    numbers only, string dict keys only, JSON types only (str/int/
    float/bool/None/list/dict), depth-capped — run BEFORE any
    canonical_bytes call so crafted direct-API values fail as
    INVALID_REQUEST, never as canonical TypeError/ValueError."""
    if _depth > 100:
        raise WisdomError(INVALID_REQUEST, "observation value too deeply nested")
    if isinstance(v, str):
        try:
            v.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(
                INVALID_REQUEST,
                "string contains lone surrogates") from err
        return
    if v is None or isinstance(v, bool):
        return
    if isinstance(v, int):
        try:
            str(v)
        except ValueError as err:
            raise WisdomError(
                INVALID_REQUEST,
                "observation value integer has too many digits") from err
        return
    if isinstance(v, float):
        import math
        if not math.isfinite(v):
            raise WisdomError(INVALID_REQUEST,
                              "observation value must be a finite number")
        return
    if isinstance(v, dict):
        for _k, _val in v.items():
            if not isinstance(_k, str):
                raise WisdomError(INVALID_REQUEST,
                                  "observation object keys must be strings")
            try:
                _k.encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "object key contains lone surrogates") from err
            _reject_nonfinite(_val, _depth + 1)
        return
    if isinstance(v, list):
        for _val in v:
            _reject_nonfinite(_val, _depth + 1)
        return
    raise WisdomError(
        INVALID_REQUEST,
        f"observation value type {type(v).__name__} is not a JSON value")


def _require_encodable(s, what):
    """UTF-8 encodability probe for structural id/owner strings (R24 F2):
    lone surrogates fail as INVALID_REQUEST before any sqlite bind."""
    try:
        s.encode("utf-8")
    except UnicodeEncodeError as err:
        raise WisdomError(
            INVALID_REQUEST,
            f"{what} must be UTF-8 encodable") from err


def _actor_of(req, field="actor", default="agent:unknown"):
    """Provenance actor resolution (R28 F3): explicit None/absent -> default;
    present values must be non-empty encodable strings."""
    v = req.get(field)
    if v is None:
        return default
    if not isinstance(v, str) or not v:
        raise WisdomError(INVALID_REQUEST, f"{field} must be a non-empty string")
    _require_encodable(v, field)
    return v


def _normalize_now(now):
    # Canonical implementation lives in txlog (shared with portability/bench);
    # wrapper kept so existing call sites/tests importing ops._normalize_now work.
    from .txlog import normalize_now

    return normalize_now(now)


def _gate_assertion_fields(v, valid_from, valid_to):
    """Shared write-boundary gate for every new assertion (R20 F1/F2):
    temporal fields must parse, values must be finite JSON values."""
    for _vf, _vv in (("valid_from", valid_from), ("valid_to", valid_to)):
        if _vv is not None and (not isinstance(_vv, str)
                                or _parse_ts(_vv) is None):
            raise WisdomError(
                INVALID_REQUEST,
                f"{_vf} must be an ISO timestamp or null")
    _reject_nonfinite(v)


def _build_datoms(req):
    channel = req.get("channel")
    if not channel:
        raise WisdomError(INVALID_REQUEST, "missing channel: provenance cannot be built")
    if not isinstance(channel, str):
        raise WisdomError(INVALID_REQUEST, "channel must be a string")
    if req.get("actor") is not None and not isinstance(req.get("actor"), str):
        raise WisdomError(INVALID_REQUEST, "actor must be a string")
    if req.get("source_ref") is not None \
            and not isinstance(req.get("source_ref"), str):
        raise WisdomError(INVALID_REQUEST, "source_ref must be a string or null")
    derived = trust_for_channel(channel)
    # Provenance string encodability (R24 F1): channel/actor/source_ref
    # reach canonical bytes at append; surrogates fail here as typed errors.
    for _pv in (channel, req.get("actor"), req.get("source_ref")):
        if isinstance(_pv, str):
            _require_encodable(_pv, "provenance field")
    provenance = {
        "channel": channel,
        "harness_id": req["harness"]["id"],
        "session_id": req["session_id"],
        "actor": _actor_of(req),
        "source_ref": req.get("source_ref"),
    }
    for _pv in provenance.values():
        _reject_secret_shapes(_pv)
    datoms = []
    _observations = req.get("observations", [])
    if not isinstance(_observations, list) or not all(
            isinstance(o, dict) for o in _observations):
        raise WisdomError(INVALID_REQUEST,
                          "observations must be a list of objects")
    if req.get("state") is not None and not isinstance(req.get("state"), dict):
        raise WisdomError(INVALID_REQUEST, "state must be an object")
    if req.get("metadata") is not None \
            and not isinstance(req.get("metadata"), dict):
        raise WisdomError(INVALID_REQUEST, "metadata must be an object")
    _artifacts = req.get("artifacts")
    if _artifacts is not None:
        if not isinstance(_artifacts, list) or not all(
                isinstance(a, dict)
                and isinstance(a.get("uri"), str) and a.get("uri")
                and isinstance(a.get("sha256"), str)
                and (a.get("media_type") is None
                     or isinstance(a.get("media_type"), str))
                and (a.get("content_ref") is None
                     or isinstance(a.get("content_ref"), str))
                for a in _artifacts):
            raise WisdomError(
                INVALID_REQUEST,
                "artifacts must be objects with uri and sha256 strings")
    for obs in _observations:
        if "e" not in obs or "a" not in obs or "v" not in obs:
            raise WisdomError(INVALID_REQUEST, "observation needs e, a, v")
        if obs.get("source_ref") is not None \
                and not isinstance(obs.get("source_ref"), str):
            raise WisdomError(INVALID_REQUEST,
                              "observation source_ref must be a string or null")
        if isinstance(obs.get("source_ref"), str):
            _require_encodable(obs["source_ref"], "observation source_ref")
        # Gate BEFORE _validate_assertion (which canonicalizes): crafted
        # values fail as INVALID_REQUEST, never canonical TypeError (R20 F2).
        _gate_assertion_fields(obs["v"], obs.get("valid_from"),
                               obs.get("valid_to"))
        _validate_assertion(obs["e"], obs["a"], obs["v"])
        if obs["a"] == "wisdom.supersedes" and (
                not isinstance(obs["v"], list)
                or not all(isinstance(s, str) for s in obs["v"])):
            raise WisdomError(
                INVALID_REQUEST,
                "wisdom.supersedes value must be a list of datom ids")
        if obs["a"] == "wisdom.rung" and obs["v"] not in ("observation", "belief", "wisdom"):
            raise WisdomError(INVALID_REQUEST, f"invalid rung {_safe_repr(obs['v'])}")
        _reject_secret_shapes(obs["v"])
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
    # F1 semantics (spec 9.3): state stored as observations, metadata
    # stored, artifacts stored by hash — same tx, channel trust.
    _sess = req["session_id"]
    # No verbatim branch (R44 F2): every session id is encoded+hashed, so
    # a crafted pattern-shaped id can never forge another session's entity.
    _enc = "".join(
        ch if ch.isascii() and (ch.isalnum() or ch in "._-")
        else "".join(f"%{b:02X}" for b in ch.encode("utf-8"))
        for ch in _sess)[:40] or "unknown"
    _suffix = hashlib.sha256(
        _sess.encode("utf-8")).hexdigest()[:12]
    _session_entity = f"session:{_enc}-{_suffix}"

    def _synthetic(attr, value):
        _validate_assertion(_session_entity, attr, value)
        datoms.append({
            "e": _session_entity, "a": attr, "v": value,
            "valid_from": None, "valid_to": None, "op": "assert",
            "trust": derived,
            "provenance": provenance,
        })

    _state = req.get("state")
    if _state is not None:
        _reject_nonfinite(_state)
        _unknown_state = set(_state) - {
            "current_task", "decisions", "open_questions", "next_move",
            "outcome"}
        if _unknown_state:
            raise WisdomError(
                INVALID_REQUEST,
                f"unknown state keys: {sorted(_unknown_state)}")
        for _k, _attr, _kind in (
                ("current_task", "wisdom.state.current_task", "str"),
                ("decisions", "wisdom.state.decisions", "list"),
                ("open_questions", "wisdom.state.open_questions", "list"),
                ("next_move", "wisdom.state.next_move", "str"),
                ("outcome", "wisdom.state.outcome", "str")):
            if _k not in _state:
                continue
            _v = _state[_k]
            if _kind == "str":
                if not isinstance(_v, str):
                    raise WisdomError(
                        INVALID_REQUEST, f"state.{_k} must be a string")
                _vals = [_v]
            else:
                if not isinstance(_v, list) or not all(
                        isinstance(s, str) for s in _v):
                    raise WisdomError(
                        INVALID_REQUEST, f"state.{_k} must be a list of strings")
                _vals = _v
            for _sv in _vals:
                _sec = find_secret(_sv)
                if _sec:
                    raise WisdomError(
                        SECRET_BLOCKED,
                        f"a {_sec}-shaped secret was blocked at the write boundary")
            _synthetic(_attr, _v)
    if req.get("metadata") is not None:
        _reject_nonfinite(req["metadata"])
        _reject_secret_shapes(req["metadata"])
        _synthetic("wisdom.checkpoint.metadata", req["metadata"])
    for _art in (req.get("artifacts") or []):
        _art_v = {k: _art[k] for k in
                  ("uri", "sha256", "media_type", "content_ref")
                  if k in _art}
        _reject_nonfinite(_art_v)
        _reject_secret_shapes(_art_v)
        if not re.fullmatch(r"[0-9a-f]{64}", _art["sha256"]):
            raise WisdomError(INVALID_REQUEST,
                              "artifacts sha256 must be 64 hex characters")
        _synthetic("wisdom.artifact", _art_v)
    return datoms


def checkpoint(log, req, now=None):
    """Validate, derive trust, append one transaction, return the receipt.

    Preflights run before append, so an idempotent retry after later
    corruption revalidates and may raise STORAGE instead of returning
    the stored receipt (pinned R51 F8).
    """
    _validate_envelope(req)
    _check_project(log, req)
    now = _normalize_now(now)
    boundary = req.get("boundary")
    if boundary is None:
        raise WisdomError(INVALID_REQUEST, "boundary is required")
    if not isinstance(boundary, str) or boundary not in _BOUNDARIES:
        raise WisdomError(INVALID_REQUEST, f"unknown boundary {_safe_repr(boundary)}")
    datoms = _build_datoms(req)  # validation first: a failed write must not poison meta
    # Preflight demote-conflict scan (R50 F4/R51 F3): corrupt tombstones
    # and rung values fail STORAGE before any write commits, never after.
    for _d in datoms:
        if _d["op"] == "assert":
            _live_conflict(log, _d, exclude_id=datom_id(_d))
            _latest_rung(log, _d["e"])
    if not log.get_meta("project_id"):
        log.set_meta("project_id", req["project_id"])
    result = log.append(
        op="checkpoint",
        writer_session_id=req["session_id"],
        datoms=datoms,
        now=now,
        idempotency_key=req["idempotency_key"],
    )
    _demote_contradicted(log, req, datoms, now)
    return {
        "status": "ok",
        "idempotency_key": req["idempotency_key"],
        "tx_seq": result["tx_seq"],
        "log_head": log.head(),
        "accepted": result["datom_ids"],
        "rejected": [],
        "artifact_refs": [a["sha256"] for a in (req.get("artifacts") or [])],
    }


def _demote_contradicted(log, req, new_datoms, now, lease_token=None):
    """8.5: a live incompatible value demotes the entity's rung to observation."""
    demoted = set()
    for d in new_datoms:
        if d["op"] != "assert" or d["e"] in demoted:
            continue
        if not _live_conflict(log, d, exclude_id=datom_id(d)):
            continue
        if _latest_rung(log, d["e"]) not in ("belief", "wisdom"):
            continue
        demoted.add(d["e"])
        log.append(
            op="commit", writer_session_id=req["session_id"],
            datoms=[{
                "e": d["e"], "a": "wisdom.rung", "v": "observation",
                "valid_from": None, "valid_to": None, "op": "assert",
                "trust": d["trust"],
                "provenance": {**d["provenance"], "source_ref": f"demote:{d['e']}"},
            }],
            now=now,
            lease_token=lease_token,
        )


def imported_ids(log):
    """Datoms introduced by an import into this log.

    Authoritative derivation: datoms of every parent_tx-carrying envelope
    (digest/link-verified via _envelope_obj, R72 F4) — a side-table DELETE
    cannot lift the cap. The legacy imported_datoms table is unioned in:
    table INSERTs only ever ADD caps (fail-safe direction), never remove.
    """
    out = set()
    for (seq,) in log.conn.execute("SELECT tx_seq FROM tx ORDER BY tx_seq"):
        if "parent_tx" in log._envelope_obj(seq):
            out.update(log._envelope_datoms(seq))
    out.update(
        _decode_text(did, "datom id")
        for (did,) in log.conn.execute(
            "SELECT CAST(datom_id AS BLOB) FROM imported_datoms"))
    return out


def _canon_bytes(v):
    try:
        return canonical_bytes(v)
    except (ValueError, TypeError, OverflowError,
            RecursionError, MemoryError) as err:
        raise WisdomError(
            STORAGE, f"corrupt datom value: {err}") from err


def _loads_stored(text, label="stored value"):
    """json.loads for stored rows (R52 F7): corrupt storage is STORAGE,
    never a raw JSONDecodeError at ops boundaries."""
    try:
        _value = json.loads(text, parse_constant=reject_nonfinite_constant,
                            parse_float=strict_float)
    except Exception as err:
        raise WisdomError(STORAGE, f"corrupt {label}: {err}") from err
    _stack = [_value]
    while _stack:
        _cur = _stack.pop()
        if isinstance(_cur, str):
            try:
                _cur.encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt {label}: lone surrogate") from err
        elif isinstance(_cur, dict):
            _stack += list(_cur.keys()) + list(_cur.values())
        elif isinstance(_cur, list):
            _stack += _cur
    return _value


def _prov_independent(prov_a, prov_b):
    """Spec 8.3 independence (R57 F1): both source_refs non-null and
    different, or different harnesses. Both guards evaluate first, so
    corrupt values are STORAGE, never short-circuited aliases."""
    _sa = _prov_source_ref(prov_a)
    _sb = _prov_source_ref(prov_b)
    _ha = _prov_harness_id(prov_a)
    _hb = _prov_harness_id(prov_b)
    return ((_sa is not None and _sb is not None and _sa != _sb)
            or _ha != _hb)


def _prov_equal(prov_a, prov_b):
    """Canonical provenance equality (R61 F6): Python == aliases 1/True;
    canonical bytes do not. Corrupt values are STORAGE."""
    try:
        return canonical_bytes(prov_a) == canonical_bytes(prov_b)
    except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
        raise WisdomError(
            STORAGE, f"corrupt provenance: {err}") from err


def _prov_complete(prov):
    """Complete-provenance guard (R59 F1): channel/harness/session/actor
    non-empty encodable strings, source_ref present str-or-None.
    Incomplete/corrupt provenance is STORAGE, never corroboration."""
    if not isinstance(prov, dict):
        raise WisdomError(STORAGE, "corrupt provenance: not an object")
    if not {"channel", "harness_id", "session_id", "actor",
                    "source_ref"} <= set(prov):
        raise WisdomError(STORAGE, "corrupt provenance: missing fields")
    for _f in ("channel", "harness_id", "session_id", "actor"):
        _v = prov.get(_f)
        if not isinstance(_v, str) or not _v:
            raise WisdomError(STORAGE, f"corrupt provenance field {_f}")
        try:
            _v.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(
                STORAGE, f"corrupt provenance field {_f}") from err
    _prov_source_ref(prov)
    return prov


def _prov_harness_id(prov):
    """Provenance harness_id as a non-empty string (R56 F1): corrupt
    values are STORAGE, never an independence-check alias."""
    _h = prov.get("harness_id") if isinstance(prov, dict) else None
    if not isinstance(_h, str) or not _h:
        raise WisdomError(STORAGE, "corrupt provenance harness_id")
    return _h


def _prov_source_ref(prov):
    """Provenance source_ref as a hashable string or None (R54 F4):
    non-string stored values are STORAGE, never raw unhashable crashes."""
    _sr = prov.get("source_ref") if isinstance(prov, dict) else None
    if _sr is not None and not isinstance(_sr, str):
        raise WisdomError(STORAGE, "corrupt provenance source_ref")
    return _sr or None


def _loads_obj(text, label="stored value"):
    """_loads_stored + object shape (R53 F6): non-object stored JSON is
    STORAGE, never an AttributeError at dict-assuming consumers."""
    value = _loads_stored(text, label)
    if not isinstance(value, dict):
        raise WisdomError(STORAGE, f"corrupt {label}: not an object")
    return value


def _verified_asserts(log, max_seq=None):
    """Every column-op='assert' row, parity-checked on RAW content (R75).

    Minting scans filter on CONTENT e/a, never on fetch columns. Parity
    runs on the raw stored dict (e/a/op/trust/vf/vt/prov are plaintext;
    only v is enc-wrapped) — no per-row decrypt. Yields (did, content,
    prov, seq, corrupt, col_e, col_a, ctext_b, vtext_b): corrupt=True
    means shape-destroyed (content None or unparseable); consumers that
    MATCH a row must plain_content + identity-verify it before use
    (wrapper parity + datom_id), matched corrupt rows STORAGE there."""
    for _row in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB),"
            " CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB),"
            " CAST(trust AS BLOB), CAST(valid_from AS BLOB),"
            " CAST(valid_to AS BLOB), CAST(provenance AS BLOB), tx_seq"
            " FROM datom WHERE op='assert' ORDER BY tx_seq"):
        if type(_row[10]) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if max_seq is not None and _row[10] > max_seq:
            continue
        _ce2 = _decode_text(_row[3], "entity")
        _ca2 = _decode_text(_row[4], "attribute")
        _cb1 = _row[1] if isinstance(_row[1], (bytes, bytearray)) else b""
        _cb9 = _row[9] if isinstance(_row[9], (bytes, bytearray)) else b""
        _ckey = (_row[0], hashlib.sha256(bytes(_cb1)).hexdigest(),
                 hashlib.sha256(bytes(_cb9)).hexdigest())
        _pcache = getattr(log, "_parse_cache", None)
        if _pcache is None:
            _pcache = log._parse_cache = {}
        _hit = _pcache.get(_ckey)
        if _hit is not None:
            _cont, _prov, _prov_ok = _hit
        else:
            try:
                _cont = _loads_obj(_row[1], "datom content")
            except WisdomError:
                yield (_row[0], None, None, _row[10], True, _ce2, _ca2,
                       _row[1], _row[2])
                continue
            _prov_col = _loads_obj(_row[9], "provenance")
            _prov = _cont.get("provenance")
            # Canonical equality, fast path: dict equality suffices unless
            # bool/int/float values hide a canonical type difference.
            if _prov != _prov_col:
                _prov_ok = False
            else:
                _stack = [_prov]
                _suspicious = False
                while _stack and not _suspicious:
                    _cur = _stack.pop()
                    if isinstance(_cur, (bool, int, float)):
                        _suspicious = True
                    elif isinstance(_cur, dict):
                        _stack += list(_cur.keys()) + list(_cur.values())
                    elif isinstance(_cur, list):
                        _stack += _cur
                try:
                    _prov_ok = (not _suspicious or canonical_bytes(_prov)
                                == canonical_bytes(_prov_col))
                except (ValueError, TypeError, OverflowError,
                        RecursionError, MemoryError) as err:
                    raise WisdomError(
                        STORAGE,
                        f"corrupt provenance in assert scan: {err}") from err
            if len(_pcache) > 10000:
                _pcache.clear()
            _pcache[_ckey] = (_cont, _prov, _prov_ok)
        if _ce2 != _cont.get("e") \
                or _ca2 != _cont.get("a") \
                or _decode_text(_row[5], "op") != _cont.get("op") \
                or _decode_text(_row[6], "trust") != _cont.get("trust") \
                or _decode_text(_row[7], "valid_from") \
                != _cont.get("valid_from") \
                or _decode_text(_row[8], "valid_to") \
                != _cont.get("valid_to") \
                or not _prov_ok:
            raise WisdomError(
                STORAGE, "assert column/content mismatch")
        yield (_row[0], _cont, _prov, _row[10], False, _ce2, _ca2,
               _row[1], _row[2])

def _load_supersedes(log, skip_ids=frozenset(), max_seq=None):
    """Verified (did, tx_seq, targets) for wisdom.supersedes rows (R70 F3).

    Recall-hot-path prefilter (R80 perf): canonical content JSON carries
    the literal marker `"a":"wisdom.supersedes"`, so candidates are found
    by substring + column-a without decrypting every assert row; each
    candidate then gets full plain_content + parity + identity (R75 F1
    mint protection preserved: flipped-away rows still surface here).
    Shape-destroyed content without the marker and with a flipped column
    evades — recorded shape-destroyed residual family."""
    _needle = b'{"a":"wisdom.supersedes"'
    _candidates = []
    for _did, _cb, _ca_b, _seq in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(a AS BLOB), tx_seq"
            " FROM datom WHERE op='assert' ORDER BY tx_seq"):
        if type(_seq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if max_seq is not None and _seq > max_seq:
            continue
        _cbytes = bytes(_cb) if isinstance(_cb, (bytes, bytearray)) else b""
        _abytes = bytes(_ca_b) if isinstance(
            _ca_b, (bytes, bytearray)) else b""
        if _abytes == b"wisdom.supersedes" or _cbytes.startswith(_needle):
            _candidates.append((_did, _seq))
        elif (not _cbytes.startswith(b'{"a":"')
                or b"\\" in _cbytes
                or _cbytes.count(b'"a"') > 1):
            # Parse fallback (R81 F1b + R82 F1): non-canonical spacing,
            # escaped first-pair values, or duplicate keys can hide a
            # supersedes row from both predicates above. The parsed
            # top-level "a" is the disposition (no nested-key FP).
            try:
                _raw = _loads_obj(_cb, "datom content")
            except WisdomError:
                _raw = None
            if _raw is not None and _raw.get("a") == "wisdom.supersedes":
                _candidates.append((_did, _seq))
    out = []
    for _did, _seq in _candidates:
        _row = log.conn.execute(
            "SELECT CAST(content AS BLOB), CAST(v_json AS BLOB),"
            " CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB),"
            " CAST(trust AS BLOB), CAST(valid_from AS BLOB),"
            " CAST(valid_to AS BLOB), CAST(provenance AS BLOB)"
            " FROM datom WHERE id = ?", (_did,)).fetchone()
        if _row is None:
            raise WisdomError(STORAGE, "corrupt supersedes row missing")
        _full = log.plain_content(_row[0], _did, _row[1])
        log.verify_datom_identity(_did, _full, _row[1], tx_seq=_seq)
        if _decode_text(_row[2], "entity") != _full.get("e") \
                or _decode_text(_row[3], "attribute") != _full.get("a") \
                or _full.get("a") != "wisdom.supersedes" \
                or _decode_text(_row[4], "op") != _full.get("op") \
                or _decode_text(_row[5], "trust") != _full.get("trust") \
                or _decode_text(_row[6], "valid_from") \
                != _full.get("valid_from") \
                or _decode_text(_row[7], "valid_to") \
                != _full.get("valid_to") \
                or not _prov_equal(_full.get("provenance"),
                                   _loads_obj(_row[8], "provenance")):
            raise WisdomError(
                STORAGE, "supersedes column/content mismatch")
        if _did in skip_ids:
            continue  # verified above, then excluded (R71 F6)
        _sv = _full.get("v")
        if not isinstance(_sv, list) or not all(
                isinstance(x, str) for x in _sv):
            raise WisdomError(STORAGE, "corrupt wisdom.supersedes value")
        out.append((_did, _seq, _sv))
    return out

def _dead_and_superseded(log):
    """(dead, superseded) datom-id sets from live tombstones (R52 F2/F3).

    """
    dead = set()
    for _op in ("retract", "redact"):
        for _did, _vtext, _cbody in log.conn.execute(
                "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB) FROM datom WHERE op = ?", (_op,)):
            _t = _verified_tombstone(log, _did, _cbody, _vtext, op=_op)
            if _t:
                dead.add(_t)
    superseded = set()
    for _sdid, _sseq, _targets in _load_supersedes(log, skip_ids=dead):
        superseded.update(_targets)
    # Assert-space sweep (R71 F1 inverse): a tombstone flipped to column
    # op='assert' leaves every op-filtered scan; its content still says
    # retract/redact. Raw content dict op is plaintext (no decrypt on the
    # hot path, R75 perf); wrapper-corrupt rows still resolve op here.
    for _did, _cbody in log.conn.execute(
            "SELECT id, CAST(content AS BLOB) FROM datom WHERE op='assert'"):
        try:
            _cont = _loads_obj(_cbody, "datom content")
        except WisdomError:
            try:
                _cont = log.plain_content(_cbody, _did)
            except WisdomError:
                continue  # shape-destroyed: recorded residual
        if _cont.get("op") != "assert":
            raise WisdomError(
                STORAGE, "assert column/content op mismatch")
    return dead, superseded


def _latest_rung(log, entity):
    """Latest live enum rung value for an entity, or None (R52 F2).

    Content-filtered via _verified_asserts (R76 F4): a rung row whose
    e/a columns flipped away cannot evade parity. Non-enum latest rows
    are skipped (mirroring recall), corrupt content is STORAGE."""
    dead, _superseded = _dead_and_superseded(log)
    _matches = []
    for _rid, _cont, _prov, _seq, _corrupt, _ce2, _ca2, _ctext, _vtext \
            in _verified_asserts(log):
        _me = _cont.get("e") if _cont is not None else _ce2
        _ma = _cont.get("a") if _cont is not None else _ca2
        if _me != entity or _ma != "wisdom.rung":
            continue
        if _corrupt:
            raise WisdomError(STORAGE, "rung wrapper corrupt")
        _full = log.plain_content(_ctext, _rid, _vtext)
        log.verify_datom_identity(_rid, _full, _vtext, tx_seq=_seq)
        if _rid in dead:
            continue  # verified above, then excluded (R72 F8)
        _matches.append((_seq, _full.get("v")))
    for _seq, _rv in reversed(_matches):
        if _rv in ("observation", "belief", "wisdom"):
            return _rv
    return None

def _tombstone_target(v, op=None):
    """Resolved erasure target of a retract/redact tombstone value (R48 F3):
    corrupt shapes are STORAGE, never raw unhashable crashes downstream.
    Per-op policy (R50 F6): retract targets are strings, redact targets
    are dicts carrying original_id; op=None keeps legacy leniency."""
    if op == "retract":
        if not isinstance(v, str) or not v:
            raise WisdomError(STORAGE, "corrupt tombstone target")
        return v
    if op == "redact":
        if not isinstance(v, dict):
            raise WisdomError(STORAGE, "corrupt tombstone target")
        oid = v.get("original_id")
        if not isinstance(oid, str) or not oid:
            raise WisdomError(STORAGE, "corrupt tombstone target")
        return oid
    if isinstance(v, str):
        return v or None
    if isinstance(v, dict):
        oid = v.get("original_id")
        if not isinstance(oid, str) or not oid:
            raise WisdomError(STORAGE, "corrupt tombstone target")
        return oid
    raise WisdomError(STORAGE, "corrupt tombstone target")


def _verified_tombstone(log, did, ctext_b, vtext_b, op):
    """Content-verified tombstone target (R68 F1): plain_content with
    v_json wrapper parity; target resolved from CONTENT v."""
    content = log.plain_content(ctext_b, did, vtext_b)
    log.verify_datom_identity(did, content, vtext_b,
                              ops=("assert", "retract", "redact"))
    _op_row = log.conn.execute(
        "SELECT CAST(op AS BLOB) FROM datom WHERE id = ?", (did,)).fetchone()
    if _op_row is None:
        raise WisdomError(STORAGE, "corrupt tombstone row missing")
    _col_op = _decode_text(_op_row[0], "op")
    if content.get("op") != _col_op or _col_op != op:
        raise WisdomError(
            STORAGE, "tombstone column/content op mismatch")
    return _tombstone_target(content.get("v"), op)


def effective_trusts(log, as_of_seq=None):
    """Map datom id -> effective class, for datoms whose recorded class is capped.

    Only endorsements that are local, owner-written, non-imported `assert`
    datoms in an `endorse` envelope (no parent_tx) count. Anything else - a
    forged endorsement inside a crafted export, or a tool-output checkpoint
    claiming to endorse - is ignored, so it cannot launder trust (D12).
    """
    from .channel import TRUST_ORDER

    imported = imported_ids(log)
    retracted = set()
    for _did, vtext, tseq, _cbody in log.conn.execute("SELECT id, CAST(v_json AS BLOB), tx_seq, CAST(content AS BLOB) FROM datom WHERE op='retract'"):
        if type(tseq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if as_of_seq is None or tseq <= as_of_seq:
            _tt = _verified_tombstone(log, _did, _cbody, vtext, op="retract")
            if _tt:
                retracted.add(_tt)
    for _did, vtext, tseq, _cbody in log.conn.execute("SELECT id, CAST(v_json AS BLOB), tx_seq, CAST(content AS BLOB) FROM datom WHERE op='redact'"):
        if type(tseq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if as_of_seq is not None and tseq > as_of_seq:
            continue
        _t = _verified_tombstone(log, _did, _cbody, vtext, op="redact")
        if _t:
            retracted.add(_t)
    endorsements = {}
    for ctext, dtrust, dop, did_, tseq, _ce2, _ca2, _cprov2, _vj2 in log.conn.execute(
        "SELECT CAST(d.content AS BLOB), CAST(d.trust AS BLOB), CAST(d.op AS BLOB), d.id, d.tx_seq, CAST(d.e AS BLOB), CAST(d.a AS BLOB), CAST(d.provenance AS BLOB), CAST(d.v_json AS BLOB)"
        " FROM datom d JOIN tx t ON t.tx_seq = d.tx_seq"
        " WHERE d.a = 'wisdom.trust.endorse'"
    ):
        dtrust = _decode_text(dtrust, "trust")
        dop = _decode_text(dop, "op")
        if as_of_seq is not None and tseq > as_of_seq:
            continue
        c = log.plain_content(ctext, did_, _vj2)
        log.verify_datom_identity(did_, c, _vj2)
        prov = c.get("provenance")
        if prov is None:
            prov = {}
        if not isinstance(prov, dict):
            raise WisdomError(STORAGE,
                              "corrupt provenance in endorse content")
        _prov_complete(prov)
        if _decode_text(_ce2, "entity") != c.get("e") \
                or _decode_text(_ca2, "attribute") != c.get("a") \
                or c.get("op") != dop \
                or c.get("trust") != dtrust \
                or not _prov_equal(c.get("provenance"),
                                   _loads_obj(_cprov2, "provenance")):
            raise WisdomError(
                STORAGE, "endorsement column/content mismatch")
        if dop != "assert" or dtrust != "user" or did_ in imported \
                or did_ in retracted:
            continue  # verified above, then excluded (R73 F1)
        envelope = log._envelope_obj(tseq)
        if envelope.get("op") != "endorse" or "parent_tx" in envelope:
            continue
        if prov.get("channel") != "user_message":
            continue
        value = c.get("v")
        if value is not True and value not in TRUST_ORDER:
            continue
        endorsements.setdefault(c["e"], []).append(value)
    result = {}
    if imported:
        marks = ",".join("?" * len(imported))
        for did, recorded, _ctext3, _vj3, _itseq in log.conn.execute(
            f"SELECT id, CAST(trust AS BLOB), CAST(content AS BLOB),"
            f" CAST(v_json AS BLOB), tx_seq FROM datom WHERE id IN ({marks})",
            tuple(imported)
        ):
            _recorded_t = _decode_text(recorded, "trust")
            _icont = log.plain_content(_ctext3, did, _vj3)
            log.verify_datom_identity(did, _icont, _vj3, tx_seq=_itseq)
            if _icont.get("trust") != _recorded_t:
                raise WisdomError(
                    STORAGE, "effective-trust column/content mismatch")
            result[did] = endorse_ceiling(
                _recorded_t,
                endorsements.get(did, []))
        if set(result) != imported:
            raise WisdomError(
                STORAGE, "imported datom row missing")
    return result

def _source_checks(log, eff, retracted, superseded, as_of_seq, watermark):
    _sys_rank = trust_rank("system")
    _checks = {}
    _latest = {}
    _env_ord = {}

    def _ordinal_of(_did, _seq):
        # Ordinal from the digest-bound envelope order, never tx_datom
        # (unbound side table; tamper there must not reorder outcomes).
        _m = _env_ord.get(_seq)
        if _m is None:
            _m = {d: i for i, d in enumerate(log._envelope_datoms(_seq))}
            _env_ord[_seq] = _m
        return _m.get(_did, 0)

    for _cid, _vtext3, _ctrust, _tt3, _cseq, _ccont_b, _ce2, _ca2, _cop2, _cprov2 in log.conn.execute(
            "SELECT d.id, CAST(d.v_json AS BLOB), CAST(d.trust AS BLOB),"
            " CAST(t.tx_time AS BLOB), d.tx_seq, CAST(d.content AS BLOB),"
            " CAST(d.e AS BLOB), CAST(d.a AS BLOB), CAST(d.op AS BLOB),"
            " CAST(d.provenance AS BLOB) FROM datom d"
            " LEFT JOIN tx t ON t.tx_seq = d.tx_seq"
            " WHERE d.op='assert'"):
        # Content-marker scan (R197 F1/R198 F1): either flip direction
        # must surface the row to parity STORAGE. Stored "a" is plaintext
        # JSON (only v is enc-wrapped), so the marker filter is a shallow
        # parse — no per-row decrypt. Column-claimed rows surface even
        # when the shallow parse fails (garbled content -> plain_content
        # STORAGEs below); only unclaimed garble is skipped.
        _col_is_check = _decode_text(_ca2, "attribute") == "wisdom.source.check"
        try:
            _raw_doc = json.loads(
                bytes(_ccont_b).decode("utf-8"),
                parse_constant=reject_nonfinite_constant,
                parse_float=strict_float)
            _raw_a = _raw_doc.get("a") if isinstance(_raw_doc, dict) else None
        except Exception:
            _raw_a = None
        if _raw_a != "wisdom.source.check" and not _col_is_check:
            continue
        _ccont = log.plain_content(_ccont_b, _cid, _vtext3)
        if type(_cseq) is not int:
            raise WisdomError(
                STORAGE, "source-check tx_seq storage class")
        # Membership before bounds (R199 F1): a tx_seq flip to a future
        # tx must STORAGE here, never hide behind the as_of/watermark
        # guards as a silent stale->unverified downgrade. Legitimate
        # future rows pass membership, then the guards exclude them.
        log._envelope_tx_time(_cseq)
        log.verify_datom_identity(_cid, _ccont, _vtext3, tx_seq=_cseq)
        if as_of_seq is not None and _cseq > as_of_seq:
            continue
        if watermark is not None and _cseq > watermark:
            continue
        _ctrust = _decode_text(_ctrust, "trust")
        _tt3 = _decode_text(_tt3, "tx_time")
        _cprov = _loads_obj(_cprov2, "provenance")
        if _ccont.get("e") != _decode_text(_ce2, "entity") \
                or _ccont.get("a") != _decode_text(_ca2, "attribute") \
                or _ccont.get("a") != "wisdom.source.check" \
                or _ccont.get("op") != "assert" \
                or _ccont.get("op") != _decode_text(_cop2, "op") \
                or _ccont.get("trust") != _ctrust \
                or not _prov_equal(_ccont.get("provenance"), _cprov):
            raise WisdomError(
                STORAGE, "source-check column/content mismatch")
        _prov_complete(_cprov)
        _cv = log.plain_v(_loads_stored(_vtext3), _cid)
        try:
            _same_cv = _canon_bytes(_ccont.get("v")) \
                == _canon_bytes(_cv)
        except (ValueError, TypeError, OverflowError,
                RecursionError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"corrupt source-check value: {err}") from err
        if not _same_cv:
            raise WisdomError(
                STORAGE, "source-check column/content mismatch")
        if _cid in retracted or _cid in superseded:
            continue  # verified above, then excluded (R73 F1)
        if trust_rank(eff.get(_cid, _ctrust)) < _sys_rank:
            continue  # below-system check datoms mint nothing (8.10 exclusions)
        if (isinstance(_cv, dict)
                and type(_cv.get("ok")) is bool
                and isinstance(_cv.get("source_ref"), str)):
            _ref = _cv["source_ref"]
            _k = ((_parse_ts(_tt3) or _parse_ts("1970-01-01T00:00:00Z")),
                  _cseq, _ordinal_of(_cid, _cseq))
            if _ref not in _latest or _k > _latest[_ref][0]:
                _latest[_ref] = (_k, _tt3, _cv.get("ok") is True)
    for _ref, (_k, _tt3, _ok) in _latest.items():
        if _ok:
            _checks[_ref] = _tt3
    _failed = {_ref for _ref, (_k, _tt3, _ok) in _latest.items() if not _ok}
    return _checks, _failed


def _corroboration_map(log, candidates, eff, retracted, superseded,
                       as_of_seq, watermark, tx_times):
    # 8.10 corroboration scan (batched, slice scale): last supporting
    # tx_time per candidate via (a) independent same-value asserts at
    # class >= system, (b) user rung/owner datoms, (c) source checks.
    _corr_best, _src_verified = {}, {}
    if candidates:
        _sys_rank = trust_rank("system")
        _ents = sorted({c["content"]["e"] for c in candidates})
        _ph_e = ",".join("?" * len(_ents))
        _vhashes = sorted({hashlib.sha256(_canon_bytes(
            _c["content"].get("v"))).hexdigest() for _c in candidates})
        _ph_v = ",".join("?" * len(_vhashes))
        _by_ea = {}
        # Two indexed probes instead of one entity sweep: same-value rows via
        # v_hash, rung/owner rows via the (e, a) index. Decrypt only hits.
        for _did2, _e2, _a2, _vtext2, _trust2, _prov2, _tt2, _seq2 in log.conn.execute(
                "SELECT d.id, CAST(d.e AS BLOB), CAST(d.a AS BLOB), CAST(d.v_json AS BLOB), CAST(d.trust AS BLOB), CAST(d.provenance AS BLOB), CAST(t.tx_time AS BLOB), d.tx_seq"
                " FROM datom d INDEXED BY idx_datom_vhash"
                " JOIN tx t ON t.tx_seq = d.tx_seq"
                f" WHERE d.op='assert' AND d.v_hash IN ({_ph_v})", _vhashes):
            _e2 = _decode_text(_e2, "entity")
            _a2 = _decode_text(_a2, "attribute")
            _trust2 = _decode_text(_trust2, "trust")
            _tt2 = _decode_text(_tt2, "tx_time")
            log._envelope_tx_time(_seq2)
            _by_ea.setdefault((_e2, _a2), []).append(
                (_did2, _canon_bytes(log.plain_v(_loads_stored(_vtext2), _did2)).decode("utf-8"),
                 _trust2, _loads_obj(_prov2, "provenance"), _tt2, _seq2))
        for _did2, _e2, _a2, _vtext2, _trust2, _prov2, _tt2, _seq2 in log.conn.execute(
                "SELECT d.id, CAST(d.e AS BLOB), CAST(d.a AS BLOB), CAST(d.v_json AS BLOB), CAST(d.trust AS BLOB), CAST(d.provenance AS BLOB), CAST(t.tx_time AS BLOB), d.tx_seq"
                " FROM datom d INDEXED BY idx_datom_a"
                " JOIN tx t ON t.tx_seq = d.tx_seq"
                f" WHERE d.op='assert' AND d.e IN ({_ph_e})"
                " AND d.a IN ('wisdom.rung', 'wisdom.owner')", _ents):
            _e2 = _decode_text(_e2, "entity")
            _a2 = _decode_text(_a2, "attribute")
            _trust2 = _decode_text(_trust2, "trust")
            _tt2 = _decode_text(_tt2, "tx_time")
            log._envelope_tx_time(_seq2)
            _by_ea.setdefault((_e2, _a2), []).append(
                (_did2, _canon_bytes(log.plain_v(_loads_stored(_vtext2), _did2)).decode("utf-8"),
                 _trust2, _loads_obj(_prov2, "provenance"), _tt2, _seq2))
        _checks = _source_checks(log, eff, retracted, superseded, as_of_seq, watermark)[0]
        for _c in candidates:
            _best = tx_times.get(_c["tx_seq"])
            _best_dt = _parse_ts(_best)
            _ce, _ca = _c["content"]["e"], _c["content"]["a"]
            _cvtext = _canon_bytes(_c["content"].get("v")).decode("utf-8")
            _prov_complete(_c["provenance"])
            _csr = _prov_source_ref(_c["provenance"])
            _groups = [(_ca, _g) for _g in _by_ea.get((_ce, _ca), [])]
            for _ga in ("wisdom.rung", "wisdom.owner"):
                _groups += [(_ga, _g) for _g in _by_ea.get((_ce, _ga), [])]
            for _ga2, (_did2, _vtext2, _trust2, _prov2, _tt2, _seq2) in _groups:
                if _did2 == _c["did"]:
                    continue
                if as_of_seq is not None and _seq2 > as_of_seq:
                    continue  # corroboration is a pure function of the prefix
                if watermark is not None and _seq2 > watermark:
                    continue
                _prov_complete(_prov2)
                _crow = log.conn.execute(
                    "SELECT CAST(content AS BLOB), CAST(v_json AS BLOB)"
                    " FROM datom WHERE id = ?",
                    (_did2,)).fetchone()
                if _crow is None:
                    raise WisdomError(
                        STORAGE, "corrupt corroborator row missing")
                _ccont = log.plain_content(_crow[0], _did2, _crow[1])
                log.verify_datom_identity(_did2, _ccont, _crow[1])
                if not _prov_equal(_ccont.get("provenance"), _prov2):
                    raise WisdomError(
                        STORAGE, "provenance column/content mismatch")
                if _ccont.get("e") != _ce or _ccont.get("a") != _ga2 \
                        or _ccont.get("op") != "assert" \
                        or _ccont.get("trust") != _trust2:
                    raise WisdomError(
                        STORAGE, "corroborator column/content mismatch")
                if _did2 in retracted or _did2 in superseded:
                    continue  # verified above, then excluded (R73 F1)
                try:
                    _same_v2 = _canon_bytes(_ccont.get("v")) \
                        == _vtext2.encode("utf-8")
                except (ValueError, TypeError, OverflowError,
                        RecursionError, MemoryError) as err:
                    raise WisdomError(
                        STORAGE,
                        f"corrupt corroborator value: {err}") from err
                if not _same_v2:
                    raise WisdomError(
                        STORAGE, "corroborator column/content mismatch")
                _tt_dt = _parse_ts(_tt2)
                if _tt_dt is None or (_best_dt is not None and _tt_dt <= _best_dt):
                    continue
                _qual = False
                if (_vtext2 == _cvtext
                        and trust_rank(eff.get(_did2, _trust2)) >= _sys_rank
                        and _prov_independent(_prov2, _c["provenance"])):
                    _qual = True  # (a) mirrors _corroborated: effective >= system
                if (_ga2 in ("wisdom.rung", "wisdom.owner")
                        and eff.get(_did2, _trust2) == "user"
                        and trust_for_channel(_prov2.get("channel", "")) == "user"):
                    _qual = True  # (b) explicit user confirmation, effective user
                if _qual:
                    _best, _best_dt = _tt2, _tt_dt
            if _csr and _csr in _checks:
                _src_verified[_c["did"]] = True
                _ct_dt = _parse_ts(_checks[_csr])
                if _ct_dt is not None and (_best_dt is None or _ct_dt > _best_dt):
                    _best, _best_dt = _checks[_csr], _ct_dt
            _corr_best[_c["did"]] = _best
    return _corr_best, _src_verified


def recall(log, req, now=None, record_delivery=True):
    """Assemble one page of memory under the tier's token budget."""
    from .txlog import utc_now

    _validate_envelope(req)
    _check_project(log, req)
    now = _normalize_now(now)
    _reject_nonfinite(req.get("query"))  # surrogate/finite gate pre-canonical
    query = req.get("query") or {}
    if not isinstance(query, dict) or not any(
            query.get(k) for k in ("text", "entities", "attributes", "kinds", "rungs")):
        raise WisdomError(INVALID_REQUEST, "query needs at least one selector")
    if query.get("text") is not None \
            and not isinstance(query.get("text"), str):
        raise WisdomError(INVALID_REQUEST, "query.text must be a string")
    for _sel in ("entities", "attributes", "kinds", "rungs"):
        _sv = query.get(_sel)
        if _sv is not None and (not isinstance(_sv, list)
                                or not all(isinstance(s, str) for s in _sv)):
            raise WisdomError(INVALID_REQUEST,
                              f"query.{_sel} must be a list of strings")
    if any(r not in ("observation", "belief", "wisdom")
           for r in (query.get("rungs") or [])):
        raise WisdomError(INVALID_REQUEST, "query.rungs has unknown rung")
    text = query.get("text")
    if "tier" not in req or req["tier"] is None:
        raise WisdomError(INVALID_REQUEST, "tier is required")
    tier = req["tier"]
    if not isinstance(tier, str) or tier not in _TIERS:
        raise WisdomError(INVALID_REQUEST, f"unknown tier {_safe_repr(tier)}")
    if not isinstance(req.get("budget"), dict):
        raise WisdomError(INVALID_REQUEST, "budget is required")
    max_tokens = _validate_budget(req["budget"], 2000)
    _include = req.get("include")
    if _include is not None:
        if not isinstance(_include, dict):
            raise WisdomError(INVALID_REQUEST, "include must be an object")
        _exp = _include.get("expired")
        if _exp is not None and not isinstance(_exp, bool):
            raise WisdomError(INVALID_REQUEST,
                              "include.expired must be a boolean")
        _summ = _include.get("summaries")
        if _summ is not None and not isinstance(_summ, bool):
            raise WisdomError(INVALID_REQUEST,
                              "include.summaries must be a boolean")
    max_items = req["budget"].get("max_items", 50)
    per_item_cap = req["budget"].get("per_item_max_tokens")
    if per_item_cap is not None and (not isinstance(per_item_cap, int)
                                     or isinstance(per_item_cap, bool) or per_item_cap < 16):
        raise WisdomError(INVALID_BUDGET,
                          "budget.per_item_max_tokens must be an integer >= 16")
    eff_max_tokens = max(0, max_tokens - _RESERVE[tier])  # 9.9 reserve spent first
    if max_tokens <= _RESERVE[tier]:
        raise WisdomError(INVALID_BUDGET,
                          "budget.max_tokens must exceed the tier envelope reserve")
    _trust_min = req.get("trust_min")
    if _trust_min is not None and _trust_min not in TRUST_ORDER:
        raise WisdomError(INVALID_REQUEST, f"unknown trust_min {_safe_repr(_trust_min)}")
    if not isinstance(max_items, int) or isinstance(max_items, bool) or max_items < 1:
        raise WisdomError(INVALID_BUDGET, "budget.max_items must be an integer >= 1")
    now = now or utc_now()
    _secret_row = log.conn.execute(
        "SELECT CAST(value AS BLOB) FROM meta WHERE key='cursor_secret'"
    ).fetchone()
    if _secret_row is None:
        raise WisdomError(STORAGE, "cursor secret missing")
    secret = _decode_text(_secret_row[0], "cursor secret")
    if not secret or len(secret) < 16:
        raise WisdomError(STORAGE, "cursor secret missing or too short")
    try:
        query_hash = hashlib.sha256(canonical_bytes(query)).hexdigest()[:16]
    except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
        raise WisdomError(INVALID_REQUEST,
                          "query is not canonicalizable") from err
    offset = 0
    watermark = None
    _cursor_t_eval = None
    _cursor_vt = None
    _cursor_exp = None
    _cursor_sum = None
    if req.get("cursor"):
        payload = decode_cursor(secret, req["cursor"])
        _exp = payload.get("exp")
        if _exp is not None and (isinstance(_exp, bool)
                                 or not isinstance(_exp, (int, float))
                                 or (isinstance(_exp, float)
                                     and not math.isfinite(_exp))):
            raise WisdomError(CURSOR, "cursor exp malformed")
        for _of in ("offset", "o", "watermark"):
            _ov = payload.get(_of)
            if _ov is not None and (isinstance(_ov, bool)
                                    or not isinstance(_ov, int)
                                    or _ov < 0):
                raise WisdomError(CURSOR, f"cursor {_of} malformed")
        if "query_hash" in payload and (
                payload.get("exp") is None or payload.get("offset") is None
                or payload.get("watermark") is None):
            raise WisdomError(CURSOR, "cursor payload malformed")
        if "query_hash" not in payload and payload.get("o") is None:
            raise WisdomError(CURSOR, "cursor payload malformed")
        if "query_hash" in payload:  # v2 cursor (10.8)
            if any(_k not in payload
                   for _k in ("exp", "offset", "watermark")):
                raise WisdomError(CURSOR, "cursor payload malformed")
            if payload.get("query_hash") != query_hash:
                raise WisdomError(CURSOR, "cursor belongs to a different query")
            if payload.get("exp") is not None and payload["exp"] < _epoch_seconds(now):
                raise WisdomError(CURSOR, "cursor expired")
            watermark = payload.get("watermark")
            offset = int(payload.get("offset", 0))
            _ct = payload.get("t_eval")
            if _ct is not None:
                if not isinstance(_ct, str) or _parse_ts(_ct) is None:
                    raise WisdomError(CURSOR, "cursor t_eval malformed")
                _cursor_t_eval = _ct
            _vtm = payload.get("vt_mode")
            if _vtm is not None:
                if not isinstance(_vtm, bool):
                    raise WisdomError(CURSOR, "cursor vt_mode malformed")
                _cursor_vt = _vtm
            for _mk, _mn in (("expired_mode", "_cursor_exp"),
                             ("summaries_mode", "_cursor_sum")):
                _mv = payload.get(_mk)
                if _mv is not None:
                    if not isinstance(_mv, bool):
                        raise WisdomError(CURSOR, f"cursor {_mk} malformed")
                    if _mn == "_cursor_exp":
                        _cursor_exp = _mv
                    else:
                        _cursor_sum = _mv
        else:  # legacy {q, o} cursor
            if payload.get("q") != text:
                raise WisdomError(CURSOR, "cursor belongs to a different query")
            offset = int(payload.get("o", 0))

    as_of = req.get("as_of")
    if as_of is not None:
        if not isinstance(as_of, dict):
            raise WisdomError(INVALID_REQUEST, "as_of must be an object")
        if set(as_of) - {"valid_time", "tx_seq"}:
            raise WisdomError(INVALID_REQUEST, "as_of allows only valid_time and tx_seq")
        # valid_time semantics land in WP4; type-checked here so malformed
        # input fails loudly instead of being silently treated as current.
        if "valid_time" in as_of and not isinstance(as_of["valid_time"], str):
            raise WisdomError(INVALID_REQUEST, "as_of.valid_time must be a string")
        if "valid_time" in as_of and _parse_ts(as_of["valid_time"]) is None:
            raise WisdomError(INVALID_REQUEST, "as_of.valid_time must be an ISO timestamp")
        as_of_seq = as_of.get("tx_seq")
        if as_of_seq is not None and (not isinstance(as_of_seq, int)
                                      or isinstance(as_of_seq, bool) or as_of_seq < 1):
            raise WisdomError(INVALID_REQUEST, "as_of.tx_seq must be a positive integer")
        if as_of_seq is not None:
            try:
                str(as_of_seq)
            except ValueError as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "as_of.tx_seq has too many digits") from err
        if as_of_seq is not None:
            max_seq = log.conn.execute(
                "SELECT COALESCE(MAX(tx_seq), 0) FROM tx").fetchone()[0]
            if as_of_seq > max_seq:
                raise WisdomError(AS_OF_FUTURE,
                                  f"as_of tx_seq {as_of_seq} is beyond log head {max_seq}")
    else:
        as_of_seq = None
    # C-407 snapshot: resumed pages rank the watermark snapshot, then
    # revalidate each candidate against the current log (erased items
    # are skipped + counted, never shifting the window).
    _snap_seq = watermark if watermark is not None else as_of_seq
    if _snap_seq is not None and as_of_seq is not None:
        _snap_seq = min(_snap_seq, as_of_seq)
    # t_eval is the pinned valid_time when asked, else the request clock (8.10).
    t_eval = _cursor_t_eval or (as_of or {}).get("valid_time") or now
    imported = imported_ids(log)
    eff = effective_trusts(log, _snap_seq)
    # The projection is a pure function of the log prefix [1..s]: retracts and
    # redactions appended after s must not leak into an as-of answer.
    retracted = set()
    for _did, vtext, tseq, _cbody in log.conn.execute("SELECT id, CAST(v_json AS BLOB), tx_seq, CAST(content AS BLOB) FROM datom WHERE op='retract'"):
        if type(tseq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if _snap_seq is None or tseq <= _snap_seq:
            _tt = _verified_tombstone(log, _did, _cbody, vtext, op="retract")
            if _tt:
                retracted.add(_tt)
    for _did, vtext, tseq, _cbody in log.conn.execute("SELECT id, CAST(v_json AS BLOB), tx_seq, CAST(content AS BLOB) FROM datom WHERE op='redact'"):
        if type(tseq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if _snap_seq is not None and tseq > _snap_seq:
            continue
        _t = _verified_tombstone(log, _did, _cbody, vtext, op="redact")
        if _t:
            retracted.add(_t)
    _erased_now = set()
    if watermark is not None:
        for _op_e in ("retract", "redact"):
            for _did_e, _vt_e, _ts_e, _cb_e in log.conn.execute(
                    "SELECT id, CAST(v_json AS BLOB), tx_seq,"
                    " CAST(content AS BLOB) FROM datom WHERE op=?", (_op_e,)):
                _t_e = _verified_tombstone(
                    log, _did_e, _cb_e, _vt_e, op=_op_e)
                if _t_e:
                    _erased_now.add(_t_e)
    rungs = {}
    for _rid, ctext, rung_seq, _rce, _rca, _rcop, _vj2 in log.conn.execute(
        "SELECT id, CAST(content AS BLOB), tx_seq, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE a='wisdom.rung' AND op='assert' ORDER BY tx_seq"
    ):
        if type(rung_seq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if _snap_seq is not None and rung_seq > _snap_seq:
            continue
        c = log.plain_content(ctext, _rid, _vj2)
        log.verify_datom_identity(_rid, c, _vj2)
        if _decode_text(_rce, "entity") != c.get("e") \
                or _decode_text(_rca, "attribute") != c.get("a") \
                or _decode_text(_rcop, "op") != "assert" \
                or c.get("op") != "assert":
            raise WisdomError(
                STORAGE, "rung column/content mismatch")
        if _rid in retracted:
            continue  # verified above, then excluded (R72 F8)
        if c["v"] in ("observation", "belief", "wisdom"):
            rungs[c["e"]] = c["v"]  # latest live rung datom wins
    superseded = set()
    for _sdid, _sseq, _targets in _load_supersedes(
            log, skip_ids=retracted,
            max_seq=_snap_seq):
        superseded.update(_targets)
    match = fts_query(text) if text else None
    if text and _snap_seq is not None:
        # An as-of answer is a pure function of the log prefix, but the FTS
        # view reflects current erasure - so query the log directly (scan;
        # fine at slice scale).
        _toks = [t.lower() for t in word_tokens(text)]
        rows = []
        if _toks:
            # Content is encrypted at rest; decrypt-filter in Python (slice scale).
            for _did, _ctext, _trust, _prov, _tseq, _ce2, _ca2, _cop2, _cvf2, _cvt2, _vj2 in log.conn.execute(
                    "SELECT id, CAST(content AS BLOB), CAST(trust AS BLOB), CAST(provenance AS BLOB), tx_seq, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(valid_from AS BLOB), CAST(valid_to AS BLOB), CAST(v_json AS BLOB) FROM datom"
                    " WHERE op='assert' AND tx_seq <= ?", (_snap_seq,)):
                _pcont = log.plain_content(_ctext, _did, _vj2)
                log.verify_datom_identity(_did, _pcont, _vj2)
                _plain = _canon_bytes(_pcont).decode("utf-8").lower()
                if any(t in _plain for t in _toks):
                    rows.append((_did, _ctext, _trust, _prov, _tseq, 0,
                                 _ce2, _ca2, _cop2, _cvf2, _cvt2, _vj2))
    elif text:
        rows = [] if match is None else log.conn.execute(
            "SELECT d.id, CAST(d.content AS BLOB), CAST(d.trust AS BLOB), CAST(d.provenance AS BLOB), d.tx_seq, bm25(fts), CAST(d.e AS BLOB), CAST(d.a AS BLOB), CAST(d.op AS BLOB), CAST(d.valid_from AS BLOB), CAST(d.valid_to AS BLOB), CAST(d.v_json AS BLOB)"
            " FROM fts JOIN fts_doc fd ON fts.rowid = fd.rowid"
            " JOIN datom d ON d.id = fd.datom_id"
            " WHERE fts MATCH ? ORDER BY bm25(fts)",
            (match,),
        ).fetchall()
    else:
        # Selector-only query: exact matching over live asserts (10.3);
        # entity/attribute filters pushed into SQL, tx_seq order = stable.
        _conds = ["op='assert'"]
        _params = []
        if query.get("entities"):
            _conds.append(f"e IN ({_ph_list(query['entities'])})")
            _params += list(query["entities"])
        if query.get("attributes"):
            _conds.append(f"a IN ({_ph_list(query['attributes'])})")
            _params += list(query["attributes"])
        if _snap_seq is not None:
            _conds.append("tx_seq <= ?")
            _params.append(_snap_seq)
        rows = log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(trust AS BLOB), CAST(provenance AS BLOB), tx_seq, 0, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(valid_from AS BLOB), CAST(valid_to AS BLOB), CAST(v_json AS BLOB) FROM datom"
            " WHERE " + " AND ".join(_conds) + " ORDER BY tx_seq",
            _params,
        ).fetchall()

    _inc_exp = _cursor_exp if _cursor_exp is not None else bool(
        (_include or {}).get("expired"))
    _inc_sum = _cursor_sum if _cursor_sum is not None else (
        (_include or {}).get("summaries") is not False)
    # Pass 1: live, deduplicated candidates (conflict sides differ in v, so
    # they never collapse), with conflicts computed over the whole set.
    candidates = []
    _sup_by_ea = {}
    deduped = 0
    _sel_e = set(query.get("entities") or [])
    _sel_a = set(query.get("attributes") or [])
    _sel_k = set(query.get("kinds") or [])
    _sel_r = set(query.get("rungs") or [])
    for did, content_text, trust, prov_text, tx_seq, bm25, _ce2, _ca2, _cop2, _cvf2, _cvt2, _vj2 in rows:
        if type(tx_seq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if _snap_seq is not None and tx_seq > _snap_seq:
            continue
        if watermark is not None and tx_seq > watermark:
            continue  # cursor snapshot: newer writes wait for a fresh query
        content = log.plain_content(content_text, did, _vj2)
        log.verify_datom_identity(did, content, _vj2)
        _cprov = _loads_obj(prov_text, "provenance")
        if not _prov_equal(content.get("provenance"), _cprov):
            raise WisdomError(
                STORAGE, "provenance column/content mismatch")
        _trust_d = _decode_text(trust, "trust")
        if content.get("trust") != _trust_d:
            raise WisdomError(
                STORAGE, "trust column/content mismatch")
        if _decode_text(_ce2, "entity") != content.get("e") \
                or _decode_text(_ca2, "attribute") != content.get("a") \
                or _decode_text(_cop2, "op") != content.get("op") \
                or _decode_text(_cvf2, "valid_from") \
                != content.get("valid_from") \
                or _decode_text(_cvt2, "valid_to") \
                != content.get("valid_to"):
            raise WisdomError(
                STORAGE, "column/content mismatch")
        if did in retracted:
            continue  # dead rows verified above, then excluded (R71 F6)
        if not _inc_sum and (
                content.get("derived_summary")
                or str(content.get("a", "")) == "wisdom.summary"
                or str(content.get("a", "")).startswith("wisdom.summary.")):
            continue  # derived summaries excluded on request (10.6)
        if did in superseded:
            _sup_by_ea.setdefault((content["e"], content["a"]), []).append(did)
            continue  # supersession collapse: attach ids to the winner (10.4.2)
        if content["a"] in _META_ATTRS:
            continue
        if _sel_e and content["e"] not in _sel_e:
            continue
        if _sel_a and content["a"] not in _sel_a:
            continue
        if _sel_k and content["e"].split(":", 1)[0] not in _sel_k:
            continue
        if _sel_r and rungs.get(content["e"], "observation") not in _sel_r:
            continue
        raw = value_text(content)
        candidates.append({
            "did": did, "content": content, "trust": _trust_d,
            "provenance": _cprov, "tx_seq": tx_seq,
            "score": round(-bm25, 6),
            "delivered": (QUOTE_PREFIX + raw) if _trust_d == "untrusted" else raw,
        })
    _ea_live = {}
    for _c in candidates:
        _ea_live.setdefault((_c["content"]["e"], _c["content"]["a"]), []).append(_c)
    for _ea, _sup in _sup_by_ea.items():
        _live = _ea_live.get(_ea, [])
        if len(_live) == 1:
            _live[0]["superseded_ids"] = _sup
    tx_times = {}
    if candidates:
        _seqs = sorted({c["tx_seq"] for c in candidates})
        _ph = ",".join("?" * len(_seqs))
        for _seq, _tt in log.conn.execute(
                f"SELECT tx_seq, CAST(tx_time AS BLOB) FROM tx WHERE tx_seq IN ({_ph})", _seqs):
            tx_times[_seq] = log._envelope_tx_time(_seq)
    rules = {}
    for _rid, ctext, rule_seq, _rce, _rca, _rcop, _vj2 in log.conn.execute(
        "SELECT id, CAST(content AS BLOB), tx_seq, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE a='wisdom.conflict.rule' AND op='assert' ORDER BY tx_seq"
    ):
        if type(rule_seq) is not int:
            raise WisdomError(STORAGE, "corrupt datom tx_seq")
        if _snap_seq is not None and rule_seq > _snap_seq:
            continue
        rc = log.plain_content(ctext, _rid, _vj2)
        log.verify_datom_identity(_rid, rc, _vj2)
        if _decode_text(_rce, "entity") != rc.get("e") \
                or _decode_text(_rca, "attribute") != rc.get("a") \
                or _decode_text(_rcop, "op") != "assert" \
                or rc.get("op") != "assert":
            raise WisdomError(
                STORAGE, "conflict-rule column/content mismatch")
        if _rid in retracted:
            continue  # verified above, then excluded (R72 F8)
        if rc["v"] in ("owner-wins", "manual", "merge-additive"):
            rules[rc["e"]] = rc["v"]  # latest live rule wins
    groups = {}
    for c in candidates:
        groups.setdefault((c["content"]["e"], c["content"]["a"]), []).append(c)
    conflicts = {}
    for (entity, _attr), group in groups.items():
        values = [c["content"].get("v") for c in group]
        if rules.get(entity) == "merge-additive" and all(isinstance(v, list) for v in values):
            continue  # additive set union: never a conflict (C-207); scalars stay conflicted (C-207b)
        _canon_vals = set()
        for _v in values:
            _canon_vals.add(_canon_bytes(_v))
        if len(_canon_vals) > 1:
            ids = sorted(c["did"] for c in group)
            cid = "conflict:" + hashlib.sha256("".join(ids).encode()).hexdigest()[:16]
            for c in group:
                conflicts[c["did"]] = {
                    "conflicted": True, "conflict_id": cid,
                    "other_datom_ids": [i for i in ids if i != c["did"]],
                }

    # Pass 2: tier rules, cursor window, then the token budget.
    # Corroboration only matters where a TTL can bite (8.10 row 2);
    # wisdom-only pages (always tier) skip the scan entirely.
    _needs_corr = any(
        _TTL_DAYS.get(rungs.get(c["content"]["e"], "observation")) is not None
        and (tier != "always"
             or rungs.get(c["content"]["e"], "observation") == "wisdom")
        for c in candidates)
    _failed_s = _source_checks(log, eff, retracted, superseded,
                               _snap_seq, watermark)[1]
    if _needs_corr:
        _corr_best, _src_verified = _corroboration_map(
            log, candidates, eff, retracted, superseded, _snap_seq, watermark,
            tx_times)
    else:
        _corr_best = {}
        _checks_s = _source_checks(log, eff, retracted, superseded,
                                   _snap_seq, watermark)[0] \
            if candidates else {}
        for _c in candidates:
            _prov_complete(_c["provenance"])
        _src_verified = {c["did"]: True for c in candidates
                         if _prov_source_ref(c["provenance"]) in _checks_s}
    _valid_time = (as_of or {}).get("valid_time")
    _vt_active = _cursor_vt if _cursor_vt is not None \
        else (_valid_time is not None)
    _trust_min_rank = trust_rank(_trust_min) if _trust_min else None
    deliverable = []
    for c in candidates:
        rung = rungs.get(c["content"]["e"], "observation")
        c["fresh"] = freshness_of(
            c["content"].get("valid_from"), c["content"].get("valid_to"), t_eval,
            tx_time=tx_times.get(c["tx_seq"]),
            source_ref=(None if _src_verified.get(c["did"])
                        else c["provenance"].get("source_ref")),
            ttl_days=_TTL_DAYS.get(rung),
            last_corroboration=_corr_best.get(c["did"]),
            failed_check=(_prov_source_ref(c["provenance"]) in _failed_s))
        if _vt_active:
            _vf_dt = _parse_ts(c["content"].get("valid_from"))
            if _vf_dt is not None and _vf_dt > _parse_ts(t_eval):
                continue  # not yet valid at t_eval (as_of_valid)
        if _trust_min_rank is not None and trust_rank(
                eff.get(c["did"], c["trust"])) < _trust_min_rank:
            continue
        if c["fresh"]["state"] == "expired" and not _inc_exp:
            continue  # expired excluded by default (10.3/11.1)
        if tier == "always" and not (rung == "wisdom" and eff.get(c["did"], c["trust"]) in ("system", "user")):
            continue
        if tier == "background" and rung not in ("belief", "wisdom"):
            continue
        deliverable.append((c, rung))
    _rank_gen, _rank_state = rank_candidates_iter(
        deliverable, eff, conflicts)
    items = []
    _audit_ids = []
    used = dropped = erased_items = 0
    consumed = 0
    _skip = offset
    _peek = None
    for c, rung in _rank_gen:
        if _skip > 0:
            _skip -= 1
            continue
        if len(items) >= max_items:
            _peek = c  # break candidate IS the peek (not yet consumed)
            break
        consumed += 1
        if c["did"] in _erased_now:
            erased_items += 1
            continue
        tokens = item_tokens(c["delivered"])
        if used + tokens > eff_max_tokens or (
                per_item_cap is not None and tokens > per_item_cap):
            dropped += 1
            continue
        used += tokens
        fresh = c["fresh"]
        conflict = conflicts.get(
            c["did"], {"conflicted": False, "conflict_id": None, "other_datom_ids": []}
        )
        effective = eff.get(c["did"], c["trust"])
        authority = authority_for(effective, fresh["state"], rung=rung,
                                  conflicted=conflict["conflicted"])
        if record_delivery:
            _cur = log.conn.execute(
                "INSERT INTO delivery_audit (datom_id, session_id, tier, tokens, tx_head,"
                " delivered_at, verdict, reason_codes, freshness_state)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (c["did"], req["session_id"], tier, tokens, log.head(), now,
                 authority["verdict"], ",".join(authority["reason_codes"]),
                 fresh["state"]),
            )
            _audit_ids.append(_cur.lastrowid)
        items.append({
            "datom_ids": [c["did"]] + c.get("superseded_ids", []),
            "rung": rung,
            "trust": c["trust"],
            "effective_trust": effective,
            "authority": authority,
            "provenance": {**c["provenance"],
                           **({"origin": "imported"} if c["did"] in imported else {})},
            "freshness": {**fresh, "tx_seq": c["tx_seq"]},
            "conflict": conflict,
            "source_refs": ([c["provenance"]["source_ref"]]
                            if c["provenance"].get("source_ref") else []),
            "quote_only": effective == "untrusted",
            "derived_summary": bool(
                str(c["content"].get("a", "")) == "wisdom.summary"
                or str(c["content"].get("a", "")).startswith("wisdom.summary.")
                or c["content"].get("derived_summary")),
            "score": c.get("final_score", c["score"]),
            "rank_reasons": ["bm25_norm", "rung_weight", "trust_weight",
                             "freshness_weight"]
            + (["dup_penalty"] if c.get("redundancy") else []),
            "text": c["delivered"],
        })
    next_offset = offset + consumed
    if _peek is None:
        _peek = next(_rank_gen, None)
    deduped += _rank_state["deduped"]
    log.conn.commit()
    index_head = log.conn.execute(
        "SELECT CAST(built_from_head AS BLOB) FROM view_head WHERE view='fts'"
    ).fetchone()
    index_head = (_decode_text(index_head[0], "built_from_head")
                  if index_head else "GENESIS")
    log_head = log.head()
    page_id = "page:" + hashlib.sha256(
        _canon_bytes({"query": text, "tier": tier,
                         "ids": [i["datom_ids"] for i in items]})
    ).hexdigest()[:16]
    if _audit_ids:
        _ph_a = ",".join("?" * len(_audit_ids))
        log.conn.execute(
            f"UPDATE delivery_audit SET page_id = ? WHERE id IN ({_ph_a})",
            (page_id, *_audit_ids))
        log.conn.commit()
    _head_seq = log.conn.execute(
        "SELECT COALESCE(MAX(tx_seq), 0) FROM tx").fetchone()[0]
    cursor_out = (
        encode_cursor(secret, {"query_hash": query_hash,
                               "watermark": watermark if watermark is not None else _head_seq,
                               "t_eval": t_eval,
                               "vt_mode": _vt_active,
                               "expired_mode": _inc_exp,
                               "summaries_mode": _inc_sum,
                               "offset": next_offset, "page_id": page_id,
                               "exp": _epoch_seconds(now) + 900})
        if _peek is not None else None
    )
    return {
        "page_id": page_id,
        "tier": tier,
        "as_of": {"request_now": now, "tx_seq": as_of_seq if as_of_seq is not None
                  else log.conn.execute("SELECT COALESCE(MAX(tx_seq),0) FROM tx").fetchone()[0]},
        "log_head": log_head,
        "index_head": index_head,
        "degraded": {"flag": index_head != log_head,
                     "reason": "view behind log" if index_head != log_head else None},
        "budget": {"unit": "approx:chars/4", "max": max_tokens, "used": used,
                   "reserve": _RESERVE[tier],
                   "dropped_items": dropped, "deduped_items": deduped,
                   "erased_items": erased_items},
        "items": items,
        "cursor": cursor_out,
    }


def _gate_record_args(session_id, datom_ids, decision_id=None,
                      *, require_decision=False):
    """Positional-arg typing for record helpers (R29 F1/F5): every bind
    value must be an encodable string before any sqlite call."""
    if not isinstance(session_id, str) or not session_id:
        raise WisdomError(INVALID_REQUEST,
                          "session_id must be a non-empty string")
    _require_encodable(session_id, "session_id")
    if not isinstance(datom_ids, list) \
            or not all(isinstance(d, str) for d in datom_ids):
        raise WisdomError(INVALID_REQUEST,
                          "datom_ids must be a list of strings")
    for _d in datom_ids:
        _require_encodable(_d, "datom_id")
    if require_decision:
        if not isinstance(decision_id, str) or not decision_id:
            raise WisdomError(INVALID_REQUEST,
                              "decision_id must be a non-empty string")
        _require_encodable(decision_id, "decision_id")


def record_exposure(log, session_id, datom_ids):
    """Mark assignment rows exposed (actually injected). Deny rows never
    count as exposed (8.7/16.1 assignment != exposure)."""
    _gate_record_args(session_id, datom_ids)
    updated = 0
    for did in list(dict.fromkeys(datom_ids)):
        cur = log.conn.execute(
            "UPDATE delivery_audit SET exposed = 1"
            " WHERE CAST(session_id AS BLOB) = CAST(? AS BLOB)"
            " AND CAST(datom_id AS BLOB) = CAST(? AS BLOB)"
            " AND (verdict IS NULL"
            " OR CAST(verdict AS BLOB) != CAST('deny' AS BLOB))",
            (session_id, did))
        updated += cur.rowcount
    log.conn.commit()
    return {"exposed": updated}

def record_outcome(log, session_id, datom_ids, decision_id, outcome):
    """Link delivered datoms to a decision record + outcome (16.1).

    All-or-nothing: every datom must have an exposed, unlinked assignment
    row in this session, and decision_id must name a decision datom.
    Validation happens before any write; failures roll back.
    """
    _gate_record_args(session_id, datom_ids, decision_id,
                      require_decision=True)
    if outcome not in ("changed", "unchanged"):
        raise WisdomError(INVALID_REQUEST,
                          "outcome must be changed or unchanged")
    _drow = log.conn.execute(
        "SELECT CAST(content AS BLOB), CAST(v_json AS BLOB), CAST(op AS BLOB)"
        " FROM datom WHERE id = ?", (decision_id,)).fetchone()
    if _drow is None:
        raise WisdomError(TARGET_NOT_FOUND, decision_id)
    _dcontent = log.plain_content(_drow[0], decision_id, _drow[1])
    log.verify_datom_identity(decision_id, _dcontent, _drow[1])
    if _dcontent.get("op") != "assert" \
            or _decode_text(_drow[2], "op") != _dcontent.get("op"):
        raise WisdomError(STORAGE,
                          "decision column/content op mismatch")
    if _dcontent.get("a") != "wisdom.decision.text":
        raise WisdomError(INVALID_REQUEST,
                          "decision_id does not name a decision record")
    _ids = list(dict.fromkeys(datom_ids))
    for did in _ids:
        _n = log.conn.execute(
            "SELECT count(*) FROM delivery_audit"
            " WHERE CAST(session_id AS BLOB) = CAST(? AS BLOB)"
            " AND CAST(datom_id AS BLOB) = CAST(? AS BLOB)"
            " AND CAST(exposed AS BLOB) = CAST(1 AS BLOB)"
            " AND outcome IS NULL",
            (session_id, did)).fetchone()[0]
        if not _n:
            raise WisdomError(
                INVALID_REQUEST,
                f"orphan outcome: {did} was not exposed unlinked in this session")
    try:
        updated = 0
        for did in _ids:
            cur = log.conn.execute(
                "UPDATE delivery_audit SET decision_id = ?, outcome = ?"
                " WHERE CAST(session_id AS BLOB) = CAST(? AS BLOB)"
                " AND CAST(datom_id AS BLOB) = CAST(? AS BLOB)"
                " AND CAST(exposed AS BLOB) = CAST(1 AS BLOB)"
                " AND outcome IS NULL",
                (decision_id, outcome, session_id, did))
            updated += cur.rowcount
        if not updated:
            raise WisdomError(INVALID_REQUEST, "orphan outcome")
        log.conn.commit()
    except Exception:
        log.conn.rollback()
        raise
    return {"updated": updated}


def _load_datoms(log, target_ids):
    loaded = []
    for tid in target_ids:
        row = log.conn.execute(
            "SELECT CAST(content AS BLOB), CAST(trust AS BLOB), CAST(provenance AS BLOB), CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(valid_from AS BLOB), CAST(valid_to AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE id = ?", (tid,)
        ).fetchone()
        if row is None:
            raise WisdomError(TARGET_NOT_FOUND, tid)
        _content = log.plain_content(row[0], tid, row[8])
        log.verify_datom_identity(tid, _content, row[8])
        _prov = _loads_obj(row[2], "provenance")
        if not _prov_equal(_content.get("provenance"), _prov):
            raise WisdomError(
                STORAGE, "provenance column/content mismatch")
        _trust_d = _decode_text(row[1], "trust")
        if _content.get("trust") != _trust_d:
            raise WisdomError(
                STORAGE, "trust column/content mismatch")
        if _decode_text(row[3], "entity") != _content.get("e") \
                or _decode_text(row[4], "attribute") != _content.get("a") \
                or _decode_text(row[5], "op") != _content.get("op") \
                or _decode_text(row[6], "valid_from") \
                != _content.get("valid_from") \
                or _decode_text(row[7], "valid_to") \
                != _content.get("valid_to"):
            raise WisdomError(
                STORAGE, "column/content mismatch")
        loaded.append((tid, _content, _trust_d, _prov))
    return loaded


def _corroborated(log, target_id, content, provenance, eff=None):
    """An independent datom asserts the same (e, a, v) from another source.

    The corroborator's *effective* class must be >= system: an unendorsed
    imported datom (effective assistant) corroborates nothing.
    """
    from .channel import trust_rank

    if eff is None:
        eff = effective_trusts(log)
    _dead_c, _superseded_c = _dead_and_superseded(log)
    _prov_complete(provenance)
    for did, other, prov, _seq, _corrupt, _ce2, _ca2, _ctext, _vtext \
            in _verified_asserts(log):
        if did == target_id:
            continue
        _me = other.get("e") if other is not None else _ce2
        _ma = other.get("a") if other is not None else _ca2
        if _me != content["e"] or _ma != content["a"]:
            continue  # content-filtered fetch (R75 F1/F3)
        if _corrupt:
            raise WisdomError(
                STORAGE, "corroborator wrapper corrupt")  # R75 F1-mint
        other = log.plain_content(_ctext, did, _vtext)
        log.verify_datom_identity(did, other, _vtext, tx_seq=_seq)
        _prov_complete(prov)
        if not _prov_equal(other.get("provenance"), prov):
            raise WisdomError(
                STORAGE, "provenance column/content mismatch")
        if did in _dead_c or did in _superseded_c \
                or trust_rank(eff.get(did, other.get("trust"))) \
                < trust_rank("system"):
            continue  # verified above, then excluded (R73 F1/R74 F2)
        try:
            _same_v = canonical_bytes(other.get("v")) \
                == canonical_bytes(content.get("v"))
        except (ValueError, TypeError, OverflowError,
                RecursionError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"corrupt datom value: {err}") from err
        if not _same_v:
            continue
        if _prov_independent(prov, provenance):
            return True
    return False


def _load_one(log, tid):
    return _load_datoms(log, [tid])[0]


def _promoter(req):
    channel = req.get("channel", "assistant_output")
    if not isinstance(channel, str) or not channel:
        raise WisdomError(INVALID_REQUEST,
                          "channel must be a non-empty string")
    return channel, trust_for_channel(channel)


def _provenance(req, channel, source_ref):
    prov = {
        "channel": channel,
        "harness_id": req["harness"]["id"],
        "session_id": req["session_id"],
        "actor": _actor_of(req),
        "source_ref": source_ref,
    }
    for _k, _v in prov.items():
        if isinstance(_v, str):
            _require_encodable(_v, f"provenance {_k}")
    for _v in prov.values():
        _reject_secret_shapes(_v)
    return prov


def _live_conflict(log, content, exclude_id=None):
    """True when another live datom asserts a different value for (e, a)."""
    dead, superseded = _dead_and_superseded(log)
    for did, other, _prov, _seq, _corrupt, _ce2, _ca2, _ctext, _vtext \
            in _verified_asserts(log):
        if did == exclude_id:
            continue
        _me = other.get("e") if other is not None else _ce2
        _ma = other.get("a") if other is not None else _ca2
        if _me != content["e"] or _ma != content["a"]:
            continue  # content-filtered fetch (R75 F1)
        if _corrupt:
            raise WisdomError(
                STORAGE, "conflict row wrapper corrupt")  # R75 F1-mint
        other = log.plain_content(_ctext, did, _vtext)
        log.verify_datom_identity(did, other, _vtext, tx_seq=_seq)
        if did in dead or did in superseded:
            continue  # verified above, then excluded (R73 F1/R74 F2)
        if _canon_bytes(other.get("v")) != _canon_bytes(content.get("v")):
            return True
    return False


def _wisdom_gates(log, tid, content, trust, eff, now=None, failed_refs=None):
    """W1/W2/W3/W5/W6/W7 for a wisdom promotion. Returns (code, reason) or None."""
    from .channel import trust_rank
    from .paging import freshness_of
    from .txlog import utc_now as _utc_now

    if trust_rank(trust) < trust_rank("system"):  # W6
        return PROMOTION_DENIED, "wisdom requires effective trust >= system (W6)"
    sessions = log.conn.execute(
        "SELECT count(DISTINCT CAST(session_id AS BLOB))"
        " FROM delivery_audit WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
        (tid,),
    ).fetchone()[0]
    if sessions < 2:  # W1
        return PROMOTION_DENIED, "wisdom requires delivery in at least 2 sessions (W1)"
    # W2: a user correction (different value) followed by a user re-assertion
    # of the target value, both after the target.
    _trow = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id = ?", (tid,)
    ).fetchone()
    if _trow is None:
        raise WisdomError(STORAGE, "corrupt datom row missing")
    (target_tx,) = _trow
    correction_tx = reasserted = None
    for _cid, ctext, ctrust, tseq, _ce2, _ca2, _cop2, _vj2 in log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(trust AS BLOB), tx_seq, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE e = ? AND a = ? AND op='assert' AND tx_seq > ?"
        " ORDER BY tx_seq",
        (content["e"], content["a"], target_tx),
    ):
        c = log.plain_content(ctext, _cid, _vj2)
        log.verify_datom_identity(_cid, c, _vj2)
        ctrust = _decode_text(ctrust, "trust")
        if c.get("e") != content["e"] or c.get("a") != content["a"] \
                or c.get("op") != "assert" \
                or c.get("trust") != ctrust \
                or _decode_text(_ce2, "entity") != c.get("e") \
                or _decode_text(_ca2, "attribute") != c.get("a") \
                or _decode_text(_cop2, "op") != content.get("op"):
            raise WisdomError(
                STORAGE, "correction row identity mismatch")
        same = _canon_bytes(c.get("v")) == _canon_bytes(content.get("v"))
        _eff_trust = eff.get(_cid, ctrust) if eff else ctrust
        if _eff_trust == "user" and not same and correction_tx is None:
            correction_tx = tseq
        elif _eff_trust == "user" and same and correction_tx is not None and tseq > correction_tx:
            reasserted = True
    if not reasserted:
        return PROMOTION_DENIED, "wisdom requires surviving a correction (W2)"
    if _live_conflict(log, content, exclude_id=tid):  # W3
        return CONFLICT_UNRESOLVED, "unresolved conflict (W3)"
    # W5 is expiry-only (spec: "Not expired"); no ttl_days is passed,
    # so the stale leg is unreachable here by design (R185 F1).
    fresh = freshness_of(content.get("valid_from"), content.get("valid_to"),
                         now or _utc_now())
    if fresh["state"] in ("stale", "expired"):  # W5
        return PROMOTION_DENIED, "wisdom requires unexpired content (W5)"
    _sr_w7 = _prov_source_ref(content.get("provenance") or {})
    if _sr_w7 and failed_refs and _sr_w7 in failed_refs:  # W7
        return PROMOTION_DENIED, "W7: recorded failed source check"
    return None


def commit(log, req, now=None):
    """Authority act (spec 9.6): promote / correct / resolve_conflict / record_decision.

    Denials are per-target: one bad target never aborts the others. The
    receipt carries committed[] and denied[{target, code, reason}].
    Structural mistypes (targets/supersedes/owner containers) are envelope
    INVALID_REQUEST aborting the whole commit; semantic per-target
    failures remain denied[] entries.
    """
    _validate_envelope(req)
    _check_project(log, req)
    now = _normalize_now(now)
    _evidence = req.get("evidence")
    if _evidence is not None and (not isinstance(_evidence, list)
            or not all(isinstance(s, str) for s in _evidence)):
        raise WisdomError(INVALID_REQUEST,
                          "evidence must be a list of strings")
    if _evidence is not None:
        for _ev in _evidence:
            _require_encodable(_ev, "evidence entry")
            _reject_secret_shapes(_ev)
    _rule = req.get("conflict_rule")
    if _rule is not None and _rule not in ("owner-wins", "manual",
                                           "merge-additive"):
        raise WisdomError(INVALID_REQUEST, "conflict_rule has unknown value")
    _tr = req.get("target_rung")
    if _tr is not None and _tr not in ("belief", "wisdom"):
        raise WisdomError(INVALID_REQUEST, "target_rung has unknown value")
    _sup_any = req.get("supersedes")
    if _sup_any is not None and (not isinstance(_sup_any, list)
            or not all(isinstance(s, str) for s in _sup_any)):
        raise WisdomError(INVALID_REQUEST,
                          "supersedes must be a list of datom id strings")
    if _sup_any is not None:
        for _s in _sup_any:
            _require_encodable(_s, "supersedes entry")
            _reject_secret_shapes(_s)
    action = req.get("action")
    if action not in ("promote", "correct", "resolve_conflict", "record_decision"):
        raise WisdomError(INVALID_REQUEST, f"unknown commit action {_safe_repr(action)}")
    _raw_targets = req.get("targets")
    if _raw_targets is not None and not isinstance(_raw_targets, list):
        raise WisdomError(INVALID_REQUEST, "targets must be a list")
    targets = _raw_targets or []
    if not targets:
        raise WisdomError(INVALID_REQUEST, "targets is empty")
    rationale = req.get("rationale")
    if not isinstance(rationale, str) or not rationale:
        raise WisdomError(INVALID_REQUEST, "rationale is required")
    _reject_secret_shapes(rationale)
    _require_encodable(rationale, "rationale")
    # Structural typing at commit entry (R20 F1): mistyped owner/targets
    # fail as INVALID_REQUEST, never as sqlite/canonical crashes.
    if req.get("owner") is not None and not isinstance(req.get("owner"), str):
        raise WisdomError(INVALID_REQUEST, "owner must be a string")
    if isinstance(req.get("owner"), str):
        _require_encodable(req["owner"], "owner")
        _reject_secret_shapes(req["owner"])
    if req.get("actor") is not None:
        _actor_of(req)  # entry gate: mistyped actor fails before any loads
    if action in ("promote", "resolve_conflict"):
        if not all(isinstance(t, str) for t in targets):
            raise WisdomError(INVALID_REQUEST,
                              "targets must be datom id strings")
        for _t in targets:
            _require_encodable(_t, "target")
    channel, promoter_trust = _promoter(req)
    eff = effective_trusts(log)
    datoms, committed, denied, resolved = [], [], [], []

    def _rule_datom(entity, tag):
        return {
            "e": entity, "a": "wisdom.conflict.rule", "v": _rule,
            "valid_from": None, "valid_to": None, "op": "assert",
            "trust": promoter_trust,
            "provenance": _provenance(req, channel, tag),
        }

    def _evidence_datom(entity, tag):
        return {
            "e": entity, "a": "wisdom.evidence", "v": list(_evidence),
            "valid_from": None, "valid_to": None, "op": "assert",
            "trust": promoter_trust,
            "provenance": _provenance(req, channel, tag),
        }

    def _rationale_datom(entity, tag):
        return {
            "e": entity, "a": "wisdom.rationale", "v": rationale,
            "valid_from": None, "valid_to": None, "op": "assert",
            "trust": promoter_trust,
            "provenance": _provenance(req, channel, tag),
        }

    if action == "promote":
        rung = req.get("target_rung")
        if rung not in ("belief", "wisdom"):
            raise WisdomError(INVALID_REQUEST, "target_rung must be belief or wisdom")
        _dead_p, _superseded_p = _dead_and_superseded(log)
        _failed_p = (_source_checks(log, eff, _dead_p, _superseded_p,
                                    None, None)[1]
                     if rung == "wisdom" else frozenset())
        for tid in targets:
            try:
                _, content, recorded, provenance = _load_one(log, tid)
            except WisdomError as err:
                denied.append({"target": tid, "code": err.code, "reason": str(err)})
                continue
            _op_row = log.conn.execute(
                "SELECT CAST(op AS BLOB) FROM datom WHERE id = ?", (tid,)).fetchone()
            if not _op_row or _decode_text(_op_row[0], "op") != "assert" \
                    or tid in _dead_p or tid in _superseded_p:
                denied.append({"target": tid, "code": TARGET_NOT_FOUND,
                               "reason": "target is not a live assert"})
                continue
            try:
                _prov_complete(provenance)
            except WisdomError as _perr:
                denied.append({"target": tid, "code": _perr.code,
                               "reason": str(_perr)})
                continue
            trust = eff.get(tid, recorded)  # source class = effective class (8.3)
            code = reason = None
            if trust == "untrusted":
                code, reason = PROMOTION_DENIED, "untrusted content is data forever"
            elif trust == "assistant" and not _corroborated(log, tid, content, provenance, eff):
                code, reason = NEEDS_CORROBORATION, "independent confirmation required"
            elif rung == "wisdom" and not req.get("owner"):
                code, reason = OWNER_REQUIRED, "wisdom entries need a named owner"
            if code is None and rung == "wisdom":
                gate = _wisdom_gates(log, tid, content, trust, eff, now=now,
                                     failed_refs=_failed_p)
                if gate:
                    code, reason = gate
            if code:
                denied.append({"target": tid, "code": code, "reason": reason})
                continue
            committed.append({"datom_id": tid, "rung": rung})
            datoms.append({
                "e": content["e"], "a": "wisdom.rung", "v": rung,
                "valid_from": None, "valid_to": None, "op": "assert",
                "trust": promoter_trust,
                "provenance": _provenance(req, channel, f"promote:{tid}"),
            })
            _basis_v = {"target": tid, "rung": rung,
                        "rationale": req.get("rationale", "")}
            if req.get("evidence") is not None:
                _basis_v["evidence"] = req["evidence"]
            datoms.append({
                "e": content["e"], "a": "wisdom.promotion.basis",
                "v": _basis_v,
                "valid_from": None, "valid_to": None, "op": "assert",
                "trust": promoter_trust,
                "provenance": _provenance(req, channel, f"basis:{tid}"),
            })
            if req.get("owner"):
                datoms.append({
                    "e": content["e"], "a": "wisdom.owner", "v": req["owner"],
                    "valid_from": None, "valid_to": None, "op": "assert",
                    "trust": promoter_trust,
                    "provenance": _provenance(req, channel, f"owner:{tid}"),
                })
            if _rule is not None:
                datoms.append(_rule_datom(content["e"],
                                          f"conflict-rule:{tid}"))

    elif action == "correct":
        # Structural element gate (R22 F2a): non-str/non-dict elements are
        # envelope INVALID_REQUEST, never silently dropped.
        for _t in targets:
            if not isinstance(_t, (str, dict)):
                raise WisdomError(
                    INVALID_REQUEST,
                    "correct targets must be datom ids or assertion objects")
            if isinstance(_t, str):
                _require_encodable(_t, "target")
        assertions = [t for t in targets if isinstance(t, dict)]
        old_ids = [t for t in targets if isinstance(t, str)]
        if not assertions:
            raise WisdomError(INVALID_REQUEST, "correct needs at least one assertion")
        for tid in old_ids:
            try:
                _, content, _, _ = _load_one(log, tid)
            except WisdomError as err:
                denied.append({"target": tid, "code": err.code, "reason": str(err)})
                continue
            datoms.append({
                "e": content["e"], "a": content["a"], "v": tid,
                "valid_from": None, "valid_to": None, "op": "retract",
                "trust": promoter_trust,
                "provenance": _provenance(req, channel, f"correct:{tid}"),
            })
            if _rule is not None:
                datoms.append(_rule_datom(content["e"],
                                          f"conflict-rule:{tid}"))
        for assertion in assertions:
            if not all(k in assertion for k in ("e", "a", "v")):
                raise WisdomError(INVALID_REQUEST, "correct assertion needs e, a, v")
            _gate_assertion_fields(assertion["v"],
                                   assertion.get("valid_from"),
                                   assertion.get("valid_to"))
            _validate_assertion(assertion["e"], assertion["a"], assertion["v"])
            if assertion["a"] == "wisdom.supersedes" and (
                    not isinstance(assertion["v"], list)
                    or not all(isinstance(s, str)
                               for s in assertion["v"])):
                raise WisdomError(
                    INVALID_REQUEST,
                    "wisdom.supersedes value must be a list of datom ids")
            if assertion["a"] == "wisdom.rung" and assertion["v"] not in (
                    "observation", "belief", "wisdom"):
                raise WisdomError(INVALID_REQUEST, "invalid rung value")
            _reject_secret_shapes(assertion["v"])
            datoms.append({
                "e": assertion["e"], "a": assertion["a"], "v": assertion["v"],
                "valid_from": assertion.get("valid_from"),
                "valid_to": assertion.get("valid_to"),
                "op": "assert", "trust": promoter_trust,
                "provenance": _provenance(req, channel, "correct:new"),
            })
            if _rule is not None:
                datoms.append(_rule_datom(assertion["e"],
                                          "conflict-rule:new"))
            if _evidence:
                datoms.append(_evidence_datom(assertion["e"],
                                              "evidence:new"))
            datoms.append(_rationale_datom(assertion["e"],
                                           "rationale:new"))

    elif action == "resolve_conflict":
        supersedes = req.get("supersedes")
        if supersedes is not None and (not isinstance(supersedes, list)
                                       or not all(isinstance(s, str)
                                                  for s in supersedes)):
            raise WisdomError(INVALID_REQUEST,
                              "supersedes must be a list of datom id strings")
        supersedes = supersedes or []
        for _s in supersedes:
            _require_encodable(_s, "supersedes entry")
        if not supersedes:
            raise WisdomError(INVALID_REQUEST, "resolve_conflict needs supersedes")
        if not req.get("owner"):
            raise WisdomError(OWNER_REQUIRED, "resolution needs an owner")
        entity = None
        loaded = []
        for tid in targets:
            try:
                _, content, _, _ = _load_one(log, tid)
            except WisdomError as err:
                denied.append({"target": tid, "code": err.code,
                               "reason": str(err)})
                continue
            entity = content["e"]
            loaded.append(tid)
        if loaded:
            datoms.append({
                "e": entity, "a": "wisdom.supersedes", "v": supersedes,
                "valid_from": None, "valid_to": None, "op": "assert",
                "trust": promoter_trust,
                "provenance": _provenance(req, channel, "resolve_conflict"),
            })
            if _rule is not None:
                datoms.append(_rule_datom(entity, "conflict-rule:resolve"))
            if _evidence:
                datoms.append(_evidence_datom(entity, "evidence:resolve"))
            datoms.append(_rationale_datom(entity, "rationale:resolve"))
            cid = "conflict:" + hashlib.sha256(
                "".join(sorted(set(loaded) | set(supersedes))).encode()
            ).hexdigest()[:16]
            resolved.append(cid)
            committed.extend({"datom_id": t, "rung": "belief"} for t in loaded)

    elif action == "record_decision":
        for assertion in targets:
            if not isinstance(assertion, dict):
                denied.append({"target": _safe_repr(assertion),
                               "code": INVALID_REQUEST,
                               "reason": "record_decision targets must be assertions"})
                continue
            _e_raw = assertion.get("e")
            if _e_raw is None or _e_raw == "":
                e = "decision:recorded"
            elif not isinstance(_e_raw, str):
                raise WisdomError(
                    INVALID_REQUEST,
                    "decision entity must be a string")
            else:
                e = _e_raw
            v = assertion.get("v", req.get("rationale", ""))
            _reject_nonfinite(v)
            _reject_secret_shapes(v)
            _validate_assertion(e, "wisdom.decision.text", v)
            text_d = {
                "e": e, "a": "wisdom.decision.text", "v": v,
                "valid_from": None, "valid_to": None, "op": "assert",
                "trust": promoter_trust,
                "provenance": _provenance(req, channel, "decision:text"),
            }
            datoms.append(text_d)
            datoms.append({
                "e": e, "a": "wisdom.decision.rationale", "v": req.get("rationale", ""),
                "valid_from": None, "valid_to": None, "op": "assert",
                "trust": promoter_trust,
                "provenance": _provenance(req, channel, "decision:rationale"),
            })
            if _rule is not None:
                datoms.append(_rule_datom(e, "conflict-rule:decision"))
            if _evidence:
                datoms.append(_evidence_datom(e, "evidence:decision"))
            committed.append({"datom_id": datom_id(text_d), "rung": "observation"})

    for _d in datoms:
        _validate_assertion(_d["e"], _d["a"], _d["v"])
    result = {"tx_seq": None, "tx_digest": None, "datom_ids": []}
    if datoms:
        result = log.append(
            op="commit", writer_session_id=req["session_id"], datoms=datoms,
            now=now, idempotency_key=req["idempotency_key"],
        )
        if action == "correct":
            committed = [d for d in result["datom_ids"]
                         if d not in {t for t in targets if isinstance(t, str)}]
            # committed = new assertion ids (retract meta-datoms excluded)
            committed = []
            for did in result["datom_ids"]:
                _row = log.conn.execute(
                    "SELECT CAST(op AS BLOB), CAST(a AS BLOB) FROM datom"
                    " WHERE id = ?",
                    (did,)).fetchone()
                if _row is None:
                    raise WisdomError(
                        STORAGE, "corrupt datom row missing")
                if _decode_text(_row[0], "op") == "assert" \
                        and _decode_text(_row[1], "attribute") not in (
                        "wisdom.conflict.rule", "wisdom.evidence",
                        "wisdom.rationale"):
                    committed.append(did)
    return {
        "status": "ok" if not denied else ("partial" if committed else "denied"),
        "idempotency_key": req["idempotency_key"],
        "tx_seq": result.get("tx_seq"),
        "log_head": log.head(),
        "committed": committed,
        "denied": denied,
        "conflicts_created": [],
        "conflicts_resolved": resolved,
    }

def _render(value):
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(
                INVALID_REQUEST,
                f"handoff field is not encodable: {err}") from err
        return value
    _reject_nonfinite(value)
    try:
        return canonical_bytes(value).decode("utf-8")
    except (ValueError, TypeError, UnicodeEncodeError, OverflowError,
            RecursionError, MemoryError) as err:
        raise WisdomError(
            INVALID_REQUEST,
            f"handoff field is not encodable: {err}") from err


def handoff(log, req, now=None):
    """Build the six-field artifact that survives a context boundary."""
    from .paging import estimate_tokens

    _validate_envelope(req)
    _check_project(log, req)
    now = _normalize_now(now)  # validated for contract consistency; unused below
    if not isinstance(req.get("task"), str) or not req["task"]:
        raise WisdomError(INVALID_REQUEST, "task is required")
    if not isinstance(req.get("parent_session"), str) \
            or not req.get("parent_session"):
        raise WisdomError(INVALID_REQUEST, "parent_session is required")
    _require_encodable(req["parent_session"], "parent_session")
    if not isinstance(req.get("child"), dict) \
            or not isinstance(req["child"].get("agent_role"), str) \
            or not req["child"]["agent_role"]:
        raise WisdomError(INVALID_REQUEST, "child.agent_role is required")
    _require_encodable(req["child"]["agent_role"], "child.agent_role")
    _cwt = req["child"].get("context_window_tokens")
    if _cwt is not None and (isinstance(_cwt, bool)
                             or not isinstance(_cwt, int) or _cwt < 0):
        raise WisdomError(
            INVALID_REQUEST,
            "child.context_window_tokens must be a non-negative integer")
    _hinc = req.get("include")
    if _hinc is not None:
        if not isinstance(_hinc, dict):
            raise WisdomError(INVALID_REQUEST, "include must be an object")
        for _k in ("decisions", "evidence", "open_questions", "constraints"):
            _v = _hinc.get(_k)
            if _v is not None and not isinstance(_v, bool):
                raise WisdomError(INVALID_REQUEST,
                                  f"include.{_k} must be a boolean")
    _focus = req.get("focus")
    if _focus is not None and (not isinstance(_focus, list)
                               or not all(isinstance(s, str) for s in _focus)):
        raise WisdomError(INVALID_REQUEST, "focus must be a list of strings")
    for _f in (_focus or []):
        _require_encodable(_f, "focus entry")
    max_tokens = _validate_budget(req.get("budget"), 1500)
    _inc = req.get("include") or {}

    def _fld(key, val):
        return "" if _inc.get(key) is False else _render(val)

    fields = {
        "task": {"text": _render(req.get("task")), "authority": "rely"},
        "state": {"text": _render(req.get("state")), "authority": "caution"},
        "decisions": {"text": _fld("decisions", req.get("decisions")), "authority": "rely"},
        "evidence": {"text": _fld("evidence", req.get("evidence")), "authority": "caution"},
        "next_move": {"text": _render(req.get("next_move")), "authority": "rely"},
        "open_questions": {"text": _fld("open_questions", req.get("open_questions")), "authority": "caution"},
    }
    for _f in fields.values():
        _reject_secret_shapes(_f["text"])
    brief = canonical_bytes({k: v["text"] for k, v in fields.items()}).decode("utf-8")
    used = estimate_tokens(brief) + 64  # envelope estimate
    if used > max_tokens:
        raise WisdomError(
            BUDGET_TOO_SMALL, f"handoff needs ~{used} tokens, budget is {max_tokens}"
        )
    blob = hashlib.sha256(brief.encode("utf-8")).hexdigest()
    blob_dir = log.project_dir / ".wisdom" / "blobs" / "sha256"
    _blobs_dir = blob_dir.parent
    _wdir_h = Path(log.project_dir) / ".wisdom"
    try:
        import stat as _stat_h

        _wmode_h = _wdir_h.lstat().st_mode
    except FileNotFoundError as _err:
        raise WisdomError(
            STORAGE, "store directory missing") from _err
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"store directory stat failed: {_err}") from _err
    if not _stat_h.S_ISDIR(_wmode_h):
        raise WisdomError(STORAGE, "refusing non-directory .wisdom")
    try:
        _blobs_link = _blobs_dir.is_symlink()
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"handoff blobs stat failed: {_err}") from _err
    if _blobs_link:
        try:
            _blobs_dir.unlink()  # intermediate component guard (R88 F2)
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"handoff blobs unlink failed: {_err}") from _err
    elif _blobs_dir.exists() and not _blobs_dir.is_dir():
        raise WisdomError(
            STORAGE, "handoff blobs path is not a directory")
    try:
        _blob_link = blob_dir.is_symlink()
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"handoff blob dir stat failed: {_err}") from _err
    if _blob_link:
        try:
            blob_dir.unlink()
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"handoff blob dir unlink failed: {_err}") from _err
    elif blob_dir.exists() and not blob_dir.is_dir():
        raise WisdomError(
            STORAGE, "handoff blob dir path is not a directory")
    try:
        blob_dir.mkdir(parents=True, exist_ok=True)
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"handoff blob dir failed: {_err}") from _err
    blob_path = blob_dir / blob
    try:
        _bp_link = blob_path.is_symlink()
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"handoff blob stat failed: {_err}") from _err
    if _bp_link:
        try:
            blob_path.unlink()  # dangling link: replace, never write through (R87 F2)
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"handoff blob unlink failed: {_err}") from _err
    if blob_path.exists() and not blob_path.is_file():
        # FIFO/other non-regular: unlink (never block reading), dir: refuse
        import stat as _stat
        if _stat.S_ISDIR(blob_path.lstat().st_mode):
            raise WisdomError(STORAGE, "handoff blob path is a directory")
        try:
            blob_path.unlink()
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"handoff blob unlink failed: {_err}") from _err
    if blob_path.exists():
        # Content-address integrity: never trust a planted regular file
        try:
            _blob_bytes = blob_path.read_bytes()
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"handoff blob read failed: {_err}") from _err
        if hashlib.sha256(_blob_bytes).hexdigest() != blob:
            raise WisdomError(
                STORAGE, "handoff blob content digest mismatch")
    else:
        try:
            blob_path.write_text(brief, encoding="utf-8")
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"handoff blob write failed: {_err}") from _err
    return {
        "handoff_id": f"handoff:{blob[:16]}",
        "artifact_ref": f"blob:sha256:{blob}",
        "brief": brief,
        "fields": fields,
        "budget": {"unit": "approx:chars/4", "max": max_tokens, "used": used},
        "included": {k: (_inc.get(k) if isinstance(_inc.get(k), bool)
                         else True) for k in
                     ("decisions", "evidence", "open_questions")},
        "focus": list(req.get("focus") or []),
        "log_head": log.head(),
    }


def set_legal_hold(log, datom_ids, hold=True):
    # Retention/legal-hold administration (11.2): held targets block erasure
    # and expiry; release is out-of-band deletion of the hold marker.
    # Holds travel in exports (manifest legal_holds) but remain local
    # meta markers outside the hash chain (interim limitation).
    if not isinstance(datom_ids, list) \
            or not all(isinstance(t, str) for t in datom_ids):
        raise WisdomError(INVALID_REQUEST,
                          "datom_ids must be a list of strings")
    if not isinstance(hold, bool):
        raise WisdomError(INVALID_REQUEST, "hold must be a boolean")
    for _t in list(datom_ids):
        if isinstance(_t, str):
            _require_encodable(_t, "datom_id")
    _load_datoms(log, list(datom_ids))  # TARGET_NOT_FOUND for bogus ids
    for tid in datom_ids:
        if hold:
            log.conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, '1')"
                " ON CONFLICT(key) DO NOTHING", (f"legal_hold:{tid}",))
        else:
            log.conn.execute("DELETE FROM meta WHERE key = ?",
                             (f"legal_hold:{tid}",))
    log.conn.commit()
    return {"held": list(datom_ids) if hold else [],
            "released": [] if hold else list(datom_ids)}


def ttl_sweep(log, now=None):
    # Lazy expiry is on-read (freshness); this is the ttl_tick entry point
    # (11.1): append retracts for live asserts past valid_to or TTL-by-rung.
    # Plumbing meta-datoms are never swept; the rung map reads live rung
    #     datoms only, as of `now`.
    now = _normalize_now(now)
    from .txlog import utc_now
    now = now or utc_now()
    now_dt = _parse_ts(now)
    dead = set()
    for _did3, vtext, _op3, _cbody in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), op, CAST(content AS BLOB) FROM datom WHERE op IN ('retract','redact')"):
        _t = _verified_tombstone(log, _did3, _cbody, vtext, op=_op3)
        if _t:
            dead.add(_t)
    rungs = {}
    for rid, ctext, rseq, _ce2, _ca2, _cop2, _vj2 in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), tx_seq, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE a='wisdom.rung' AND op='assert' ORDER BY tx_seq"):
        c = log.plain_content(ctext, rid, _vj2)
        log.verify_datom_identity(rid, c, _vj2)
        if _decode_text(_ce2, "entity") != c.get("e") \
                or _decode_text(_ca2, "attribute") != c.get("a") \
                or _decode_text(_cop2, "op") != "assert" \
                or c.get("op") != "assert":
            raise WisdomError(
                STORAGE, "rung column/content mismatch")
        if rid in dead:
            continue  # verified above, then excluded (R72 F8)
        if c["v"] in ("observation", "belief", "wisdom"):
            rungs[c["e"]] = c["v"]
    datoms, swept = [], []
    _sweep_rows = []
    for did, e, a, vt, ttime, _tcont_b, _tseq, _tvj in log.conn.execute(
            "SELECT d.id, CAST(d.e AS BLOB), CAST(d.a AS BLOB), CAST(d.valid_to AS BLOB), CAST(t.tx_time AS BLOB), CAST(d.content AS BLOB), d.tx_seq, CAST(d.v_json AS BLOB) FROM datom d"
            " JOIN tx t ON t.tx_seq = d.tx_seq WHERE d.op='assert' ORDER BY d.tx_seq"):
        e = _decode_text(e, "entity")
        a = _decode_text(a, "attribute")
        vt = _decode_text(vt, "valid_to")
        ttime = log._envelope_tx_time(_tseq)
        _tcont = log.plain_content(_tcont_b, did, _tvj)
        log.verify_datom_identity(did, _tcont, _tvj)
        if _tcont.get("e") != e or _tcont.get("a") != a \
                or _tcont.get("op") != "assert" \
                or _tcont.get("valid_to") != vt:
            raise WisdomError(
                STORAGE, "ttl column/content mismatch")
        if did in dead or a in _META_ATTRS:
            continue
        if log.get_meta(f"legal_hold:{did}") == "1":
            continue
        _sweep_rows.append((did, e, a, vt, ttime, _tcont, _tseq))
    # TTL age anchors on last corroboration (8.10/11.1), matching lazy
    # recall — not the candidate's own tx_time (R187 F1).
    _eff_sw = effective_trusts(log)
    _sup_sw = set()
    for _sdid_sw, _sseq_sw, _targets in _load_supersedes(
            log, skip_ids=dead):
        _sup_sw.update(_targets)
    _cands_sw = [{"did": _did, "content": _cont,
                  "provenance": _cont.get("provenance"), "tx_seq": _seq}
                 for _did, _e, _a, _vt, _tt, _cont, _seq in _sweep_rows]
    _tx_times_sw = {_seq: _tt for _did, _e, _a, _vt, _tt, _cont, _seq
                    in _sweep_rows}
    _corr_best_sw, _ = _corroboration_map(
        log, _cands_sw, _eff_sw, dead, _sup_sw, None, None, _tx_times_sw)
    for did, e, a, vt, ttime, _tcont, _tseq in _sweep_rows:
        vt_dt = _parse_ts(vt)
        expired_validity = vt_dt is not None and now_dt is not None and vt_dt <= now_dt
        ttl = _TTL_DAYS.get(rungs.get(e, "observation"))
        _lc = _corr_best_sw.get(did) or ttime
        tx_dt = _parse_ts(_lc)
        aged = (ttl is not None and tx_dt is not None and now_dt is not None
                and (now_dt - tx_dt).total_seconds() >= ttl * 86400)
        if expired_validity or aged:
            swept.append(did)
            datoms.append({
                "e": e, "a": a, "v": did, "valid_from": now, "valid_to": None,
                "op": "retract", "trust": trust_for_channel("harness_config"),
                "provenance": {
                    "channel": "harness_config", "harness_id": "wisdom",
                    "session_id": "session:ttl-sweep",
                    "actor": "wisdom:ttl-sweep", "source_ref": f"ttl:{did}",
                },
            })
    if not datoms:
        return {"swept": 0, "ids": []}
    _key = "ttl-sweep:" + hashlib.sha256(
        ",".join(sorted(swept)).encode()).hexdigest()[:16]
    _lease_t = log.acquire_lease("ttl-sweep", ttl_seconds=30)
    try:
        result = log.append(op="ttl_tick", writer_session_id="session:ttl-sweep",
                            datoms=datoms, now=now, idempotency_key=_key,
                            lease_token=_lease_t)
    finally:
        log.release_lease(_lease_t)
    _new = set(result.get("datom_ids") or [])
    swept_done = [tid for tid, d in zip(swept, datoms) if datom_id(d) in _new]
    return {"swept": len(swept_done), "ids": swept_done}


def forget(log, req, now=None):
    # Erasure act (spec 9.7/11.5, WP5b encryption-at-rest): expire appends
    # retract meta-datoms; redact tombstones, destroys the value key and
    # purges views/exports; shred destroys key material (and unreferenced
    # blob files), reporting keyless targets as not shreddable.
    _validate_envelope(req)
    _check_project(log, req)
    now = _normalize_now(now)
    mode = req.get("mode")
    if mode not in ("expire", "redact", "shred"):
        raise WisdomError(INVALID_REQUEST, "mode must be expire, redact or shred")
    reason_code = req.get("reason_code")
    if reason_code not in ("ttl", "user_request", "policy", "poison", "legal"):
        raise WisdomError(INVALID_REQUEST,
                          "reason_code must be ttl, user_request, policy, poison or legal")
    if "dry_run" in req and not isinstance(req["dry_run"], bool):
        raise WisdomError(INVALID_REQUEST, "dry_run must be a boolean")
    dry_run = bool(req.get("dry_run"))
    _auth_raw = req.get("authorization")
    if _auth_raw is not None and not isinstance(_auth_raw, dict):
        raise WisdomError(INVALID_REQUEST, "authorization must be an object")
    auth = _auth_raw or {}
    _princ = auth.get("principal")
    if _princ is not None and (not isinstance(_princ, str) or not _princ):
        raise WisdomError(INVALID_REQUEST,
                          "authorization.principal must be a non-empty string")
    if isinstance(_princ, str):
        _require_encodable(_princ, "authorization.principal")
    if not auth.get("principal") or auth.get("role") not in ("owner", "user"):
        raise WisdomError(UNAUTHORIZED, "erasure needs an owner or user principal")
    sel = req.get("selectors") or {}
    if not isinstance(sel, dict):
        raise WisdomError(INVALID_REQUEST, "selectors must be an object")
    def _sel_present(k):
        v = sel.get(k)
        if v is None:
            return False
        return len(v) > 0 if isinstance(v, list) else True

    if not any(_sel_present(k) for k in
               ("datom_ids", "entity", "attribute", "older_than", "blob_hashes",
                "valid_time_range")):
        raise WisdomError(INVALID_REQUEST,
                          "selectors need datom_ids, entity, attribute, older_than, blob_hashes or valid_time_range")
    _ids_raw = sel.get("datom_ids")
    if _ids_raw is not None and (not isinstance(_ids_raw, list)
            or not all(isinstance(x, str) for x in _ids_raw)):
        raise WisdomError(INVALID_REQUEST, "selectors.datom_ids must be a list of strings")
    _ids = _ids_raw or []
    for _i in _ids:
        _require_encodable(_i, "datom_id")
    targets = list(dict.fromkeys(_ids))
    _seen = set(targets)
    def _add(ids):
        for _i in ids:
            if _i not in _seen:
                _seen.add(_i)
                targets.append(_i)
    if sel.get("entity") is not None:
        if not isinstance(sel["entity"], str) or not sel["entity"]:
            raise WisdomError(INVALID_REQUEST,
                              "selectors.entity must be a non-empty string")
        _require_encodable(sel["entity"], "selectors.entity")
        _add([r[0] for r in log.conn.execute(
            "SELECT id FROM datom WHERE op='assert' AND e = ?", (sel["entity"],))])
    if sel.get("attribute") is not None:
        if not isinstance(sel["attribute"], str) or not sel["attribute"]:
            raise WisdomError(INVALID_REQUEST,
                              "selectors.attribute must be a non-empty string")
        _require_encodable(sel["attribute"], "selectors.attribute")
        _add([r[0] for r in log.conn.execute(
            "SELECT id FROM datom WHERE op='assert' AND a = ?", (sel["attribute"],))])
    if sel.get("older_than") is not None:
        if not isinstance(sel["older_than"], str) or _parse_ts(sel["older_than"]) is None:
            raise WisdomError(INVALID_REQUEST, "selectors.older_than must be an ISO timestamp")
        _cut = _parse_ts(sel["older_than"])
        for _did, _tt, _tseq in log.conn.execute(
                "SELECT d.id, CAST(t.tx_time AS BLOB), d.tx_seq FROM datom d JOIN tx t"
                " ON t.tx_seq = d.tx_seq WHERE d.op='assert'"):
            _td = _parse_ts(log._envelope_tx_time(_tseq))
            if _td is not None and _cut is not None and _td < _cut:
                _add([_did])
    _vr = sel.get("valid_time_range")
    if _vr is not None:
        if (not isinstance(_vr, list) or len(_vr) != 2
                or not all(isinstance(x, str) and _parse_ts(x) is not None for x in _vr)):
            raise WisdomError(INVALID_REQUEST,
                              "selectors.valid_time_range must be two ISO timestamps")
        _vf_dt, _vt_dt = _parse_ts(_vr[0]), _parse_ts(_vr[1])
        if _vf_dt > _vt_dt:
            raise WisdomError(INVALID_REQUEST,
                              "selectors.valid_time_range is reversed")
        for _did, _vfrom, _vto in log.conn.execute(
                "SELECT id, CAST(valid_from AS BLOB), CAST(valid_to AS BLOB) FROM datom WHERE op='assert'"):
            _a_dt = _parse_ts(_decode_text(_vfrom, "valid_from"))
            _b_dt = _parse_ts(_decode_text(_vto, "valid_to"))
            if (_a_dt is None or _a_dt <= _vt_dt) and (_b_dt is None or _b_dt > _vf_dt):
                _add([_did])  # half-open [valid_from, valid_to) overlap
    _hashes_raw = sel.get("blob_hashes")
    if _hashes_raw is not None and (not isinstance(_hashes_raw, list)
            or not all(isinstance(h, str) for h in _hashes_raw)):
        raise WisdomError(INVALID_REQUEST,
                          "selectors.blob_hashes must be a list of strings")
    _hashes = _hashes_raw or []
    if not all(re.fullmatch(r"[0-9a-f]{64}", h) for h in _hashes):
        raise WisdomError(INVALID_REQUEST,
                          "selectors.blob_hashes must be sha256 hex digests")
    if _hashes:
        def _strings(o):
            # Whole-content string positions (R122 F1): dict keys count too.
            if isinstance(o, str):
                yield o
            elif isinstance(o, dict):
                for _k in o.keys():
                    yield from _strings(_k)
                for _v in o.values():
                    yield from _strings(_v)
            elif isinstance(o, list):
                for _v in o:
                    yield from _strings(_v)
        for _did, _cbody_s, _vtext in log.conn.execute(
                "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
                " FROM datom WHERE op='assert'"):
            try:
                _vals = list(_strings(
                    log.plain_content(_cbody_s, _did, _vtext)))
            except WisdomError:
                raise
            except Exception:
                continue
            if any(h in _vals or f"blob:sha256:{h}" in _vals for h in _hashes):
                _add([_did])
    channel = req.get("channel", "user_message")
    # Forget provenance inputs are embedded in every retract/redact datom
    # (inline dicts, not _provenance): probe before any canonical call (R25 F1).
    if not isinstance(channel, str) or not channel:
        raise WisdomError(INVALID_REQUEST,
                          "channel must be a non-empty string")
    _require_encodable(channel, "channel")
    _reject_secret_shapes(channel)
    if req.get("actor") is not None:
        _reject_secret_shapes(_actor_of(req))  # before any dry/noop return
    if now is None:
        from .txlog import utc_now
        now = utc_now()

    # Preflight assert-value scan (R50 F5): corrupt rows fail STORAGE
    # before any erasure commits, never mid-receipt after the tx lands.
    for _did, _vtext, _cbody, _ce2, _ca2, _cop2, _ctr2, _cvf2, _cvt2, _cprov2 in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB),"
            " CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB),"
            " CAST(trust AS BLOB), CAST(valid_from AS BLOB),"
            " CAST(valid_to AS BLOB), CAST(provenance AS BLOB)"
            " FROM datom WHERE op='assert'"):
        _pcont = log.plain_content(_cbody, _did, _vtext)
        log.verify_datom_identity(_did, _pcont, _vtext)
        _pprov = _loads_obj(_cprov2, "provenance")
        if _decode_text(_ce2, "entity") != _pcont.get("e") \
                or _decode_text(_ca2, "attribute") != _pcont.get("a") \
                or _decode_text(_cop2, "op") != "assert" \
                or _pcont.get("op") != "assert" \
                or _decode_text(_ctr2, "trust") != _pcont.get("trust") \
                or _decode_text(_cvf2, "valid_from") \
                != _pcont.get("valid_from") \
                or _decode_text(_cvt2, "valid_to") \
                != _pcont.get("valid_to") \
                or not _prov_equal(_pcont.get("provenance"), _pprov):
            raise WisdomError(
                STORAGE, "column/content mismatch in forget preflight")
    _redact_by, _retract_by = {}, {}
    for _did, _vtext, _cbody in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB) FROM datom WHERE op='redact'"):
        _t = _verified_tombstone(log, _did, _cbody, _vtext, op="redact")
        if _t:
            _redact_by[_t] = _did
    for _did, _vtext, _cbody in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB) FROM datom WHERE op='retract'"):
        _t = _verified_tombstone(log, _did, _cbody, _vtext, op="retract")
        if _t:
            _retract_by[_t] = _did
    existing = {}
    for tid in targets:
        if tid in _redact_by:
            existing[tid] = _redact_by[tid]
        elif mode == "expire" and tid in _retract_by:
            existing[tid] = _retract_by[tid]
    todo = [tid for tid in targets if tid not in existing]
    held = [t for t in todo if log.get_meta(f"legal_hold:{t}") == "1"]
    if held:
        todo = [t for t in todo if t not in set(held)]
        if not todo and not dry_run:
            raise WisdomError(LEGAL_HOLD,
                              f"legal hold blocks erasure of: {held}")

    def _backup_days():
        try:
            _v = int(log.get_meta("retention.backup_lifetime_days", "30"))
        except (TypeError, ValueError):
            return 30
        return _v if _v >= 0 else 30

    def _blob_refs(_v):
        # Whole-structure walk (R121 F1): refs recognized in ALL string
        # positions (dict keys and values, provenance included) so no
        # position can hide a blob reference from erasure sets.
        _out = set()
        _stack = [_v]
        while _stack:
            _o = _stack.pop()
            if isinstance(_o, str):
                _m = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", _o)
                if _m:
                    _out.add(_m.group(1))
                elif re.fullmatch(r"[0-9a-f]{64}", _o):
                    _out.add(_o)
            elif isinstance(_o, dict):
                _stack.extend(_o.keys())
                _stack.extend(_o.values())
            elif isinstance(_o, list):
                _stack.extend(_o)
        return _out

    def _is_link(_p):
        try:
            return _p.is_symlink()
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"blob path stat failed: {_err}") from _err

    def _remaining_blob_refs(exclude_ids):
        _refs = set()
        for _oid, _cbody, _ovtext in log.conn.execute(
                "SELECT CAST(id AS BLOB), CAST(content AS BLOB),"
                " CAST(v_json AS BLOB) FROM datom WHERE op='assert'"):
            _oid = _decode_text(_oid, "datom_id")
            if _oid in exclude_ids:
                continue
            _refs |= _blob_refs(log.plain_content(_cbody, _oid, _ovtext))
        return _refs

    def _existing_heal_refs():
        # Gate + whole-scan refs for already-erased targets (R127 F1):
        # mixed existing+todo calls heal existing targets too, not only
        # the all-existing noop branch. Mirrors the noop heal gates.
        _refs_ex = set()
        _loaded_existing = _load_datoms(log, list(existing)) if existing else []
        for _tid2, _content2, _, _ in _loaded_existing:
            _refs_ex |= _blob_refs(_content2)
        for _rid2 in existing.values():
            _rt = _load_datoms(log, [_rid2])
            _rv = _rt[0][1].get("v") if _rt else None
            if isinstance(_rv, dict):
                _br = _rv.get("blob_refs")
                if "blob_refs" in _rv and (not isinstance(_br, list)
                                        or not all(
                                            isinstance(x, str) for x in _br)):
                    raise WisdomError(
                        STORAGE, "corrupt redact blob_refs shape")
                for _h in _br or []:
                    _m2 = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", _h)
                    if re.fullmatch(r"[0-9a-f]{64}", _h):
                        _refs_ex.add(_h)
                    elif _m2:
                        _refs_ex.add(_m2.group(1))
                    else:
                        raise WisdomError(
                            STORAGE, "corrupt redact blob_refs entry")
        return _refs_ex

    def _heal_destroy_existing_keys():
        # Unconditional (R149 F2): TEXT has_key would miss BLOB remnants
        # this heal exists to destroy; destroy is an idempotent delete.
        for _tid in existing:
            log.destroy_key(_tid)

    def _heal_unlink_existing(_refs_ex, _exclude_extra=()):
        _bdir_hu = Path(log.project_dir) / ".wisdom" / "blobs"
        if _is_link(_bdir_hu) or _is_link(_bdir_hu / "sha256"):
            raise WisdomError(
                STORAGE, "refusing symlinked blobs directory in heal")
        _rem_ex = _remaining_blob_refs(set(existing) | set(_exclude_extra))
        _todo_unlink = _refs_ex - _rem_ex
        _refuse_blob_dirs(_todo_unlink)
        _n = 0
        for _h in sorted(_todo_unlink):
            _fp = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256" / _h
            if _fp.exists() or _fp.is_symlink():
                try:
                    _fp.unlink()
                except (OSError, MemoryError) as _err:
                    raise WisdomError(
                        STORAGE, f"blob unlink failed: {_err}") from _err
                _n += 1
        return _n

    def _refuse_blob_dirs(hashes):
        import stat as _stat_r

        _bdir = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
        for _h in sorted(hashes):
            _fp = _bdir / _h
            try:
                _mode = _fp.lstat().st_mode
            except FileNotFoundError:
                continue
            except (OSError, MemoryError) as _err:
                raise WisdomError(
                    STORAGE, f"blob path inaccessible: {_err}") from _err
            if _stat_r.S_ISDIR(_mode):
                raise WisdomError(
                    STORAGE, f"blob dest is a directory: {_h}")

    def _receipt(status, **kw):
        base = {"status": status, "mode": mode, "dry_run": dry_run,
                "tx_seq": None, "redaction_id": None, "redaction_ids": [],
                "targets": [], "held": held, "not_shreddable": [],
                "blobs_shredded": 0, "indexes_purged": [],
                "remaining_copies": ["log", "exports"],
                "plaintext_limitation": True, "verified_at": None,
                "backup_lifetime_days": _backup_days(),
                "verification": None, "affected_datoms": 0,
                "log_head": log.head()}
        base.update(kw)
        return base

    def _verify(loaded_list, ids, _mode=None):
        locations = []
        chain_ok = log.verify_chain() is None
        if not chain_ok:
            locations.append("chain")
        fts_absent = True
        if ids:
            _ph = ",".join("CAST(? AS BLOB)" for _ in ids)
            if log.conn.execute(
                    f"SELECT count(*) FROM fts_doc"
                    f" WHERE CAST(datom_id AS BLOB) IN ({_ph})",
                    ids).fetchone()[0]:
                fts_absent = False
                locations.append("fts")
        canary_absent = True
        for _tid, _content, _, _ in loaded_list:
            _raw = value_text(_content)
            if len(_raw) < 8:
                continue  # too short to be a distinctive canary substring
            _needle = _raw[:40]
            _hits = [_decode_text(r[0], "fts datom_id") for r in log.conn.execute(
                "SELECT CAST(datom_id AS BLOB) FROM fts_doc"
                " WHERE instr(CAST(text AS BLOB), CAST(? AS BLOB)) > 0",
                (_needle,))]
            for _hid in _hits:
                if _hid in ids:
                    continue  # the erased rows themselves (fts_absent covers)
                _hv = log.conn.execute(
                    "SELECT CAST(v_json AS BLOB) FROM datom"
                    " WHERE CAST(id AS BLOB) = CAST(? AS BLOB)",
                    (_hid,)).fetchone()
                if _hv is None:
                    # Orphan fts hit: needle remains in the derived view
                    # with no datom row — residue, not absence (R146 F1).
                    canary_absent = False
                    if "fts" not in locations:
                        locations.append("fts")
                    break
                try:
                    _same = canonical_bytes(log.plain_v(_loads_stored(_hv[0]), _hid)) == canonical_bytes(_content.get("v"))
                except WisdomError:
                    raise  # corrupt canary value is STORAGE, not absent (R73 F5)
                except Exception:
                    _same = False
                if not _same:
                    # Residue: erased text survives in a non-duplicate row.
                    canary_absent = False
                    if "fts" not in locations:
                        locations.append("fts")
                    break
        if _mode == "expire":
            _dec = "retained-by-design"
        elif _mode in ("redact", "shred") and ids and all(not log.has_key(_i) for _i in ids):
            _dec = "undecryptable"
        else:
            _dec = "n/a-no-key-material"
        return ({"chain_ok": chain_ok, "fts_absent": fts_absent,
                 "canary_absent": canary_absent,
                 "decryption": _dec},
                list(dict.fromkeys(locations)))

    def _partial(locations, tx_seq, redaction_ids, ids):
        raise WisdomError(PARTIAL, "erasure verification failed", details={
            "remaining_locations": locations, "tx_seq": tx_seq,
            "targets": ids, "redaction_ids": redaction_ids,
            "held": held, "verified_at": now, "mode": mode,
            "backup_lifetime_days": _backup_days()})

    # .wisdom ancestor typing (R96 F2): post-open swap to file/link
    # must not redirect blob writes/deletes outside the store.
    import stat as _stat_w

    _wdir_f = Path(log.project_dir) / ".wisdom"
    try:
        _wmode = _wdir_f.lstat().st_mode
    except FileNotFoundError as _err:
        raise WisdomError(
            STORAGE, "store directory missing") from _err
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"store directory stat failed: {_err}") from _err
    if not _stat_w.S_ISDIR(_wmode):
        raise WisdomError(STORAGE, "refusing non-directory .wisdom")
    if not todo and not held:
        # Idempotent repeat: heal any surviving keys (crash-window), then
        # re-verify rather than silently reporting success.
        _loaded_existing = _load_datoms(log, list(existing)) if existing else []
        _n_noop = 0
        if mode in ("redact", "shred") and not dry_run:
            for _tid in existing:
                log.destroy_key(_tid)
            # Heal orphaned blob files (crash-window / prior post-commit
            # refusal): unlink now-unreferenced refs (R95 F1).
            _bdir_h = Path(log.project_dir) / ".wisdom" / "blobs"
            if _is_link(_bdir_h) or _is_link(_bdir_h / "sha256"):
                raise WisdomError(
                    STORAGE, "refusing symlinked blobs directory in heal")
            _refs_ex = set()
            for _tid2, _content2, _, _ in _loaded_existing:
                _refs_ex |= _blob_refs(_content2)
            # Redact datoms carry blob_refs hex lists (their keys survive;
            # originals read as shred markers post-erasure) (R95 F1 heal).
            for _rid2 in existing.values():
                _rt = _load_datoms(log, [_rid2])
                _rv = _rt[0][1].get("v") if _rt else None
                if isinstance(_rv, dict):
                    _br = _rv.get("blob_refs")
                    if "blob_refs" in _rv and (not isinstance(_br, list)
                                            or not all(
                                                isinstance(x, str) for x in _br)):
                        raise WisdomError(
                            STORAGE, "corrupt redact blob_refs shape")
                    for _h in _br or []:
                        _m2 = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", _h)
                        if re.fullmatch(r"[0-9a-f]{64}", _h):
                            _refs_ex.add(_h)
                        elif _m2:
                            _refs_ex.add(_m2.group(1))
                        else:
                            raise WisdomError(
                                STORAGE, "corrupt redact blob_refs entry")
            _rem_ex = _remaining_blob_refs(set(existing))
            _todo_unlink = _refs_ex - _rem_ex
            _refuse_blob_dirs(_todo_unlink)
            for _h in sorted(_todo_unlink):
                _fp = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256" / _h
                if _fp.exists() or _fp.is_symlink():
                    try:
                        _fp.unlink()
                    except (OSError, MemoryError) as _err:
                        raise WisdomError(
                            STORAGE, f"blob unlink failed: {_err}") from _err
                    _n_noop += 1
        _ver, _locs = _verify(_loaded_existing, list(existing), mode)
        if _locs:
            _partial(_locs, None, sorted(existing.values()), list(existing))
        return _receipt("ok", redaction_ids=sorted(existing.values()),
                        noop=True, verification=_ver, verified_at=now,
                        blobs_shredded=_n_noop,
                        plaintext_limitation=(mode == "expire"),
                        remaining_copies=(["exports"] if mode in ("redact", "shred")
                                          else ["log", "exports"]),
                        targets=list(existing))
    loaded = _load_datoms(log, todo)  # validate existence even on dry_run
    for _tid, _content, _, _ in loaded:
        if _content.get("op") != "assert":
            raise WisdomError(INVALID_REQUEST,
                              f"target {_tid} is not a live assert datom")
    if mode == "shred":
        _shredded_all = [_t for _t in todo if log.has_key(_t)]
        _not = [_t for _t in todo if _t not in set(_shredded_all)]
        if dry_run:
            return _receipt("partial" if (_not or held) else "ok",
                            dry_run=True, targets=_shredded_all,
                            not_shreddable=_not, affected_datoms=0)
        if not _shredded_all:
            _n_e = 0
            if existing:
                _refs_ex_e = _existing_heal_refs()
                _heal_destroy_existing_keys()
                _n_e = _heal_unlink_existing(_refs_ex_e)
            return _receipt("partial", not_shreddable=todo,
                            indexes_purged=[],
                            targets=list(existing),
                            redaction_ids=sorted(existing.values()),
                            blobs_shredded=_n_e)
        _loaded_s = [x for x in loaded if x[0] in set(_shredded_all)]
        _sdatoms, _first_rid_s = [], None
        for _tid, _content, _, _ in _loaded_s:
            _rid = "redaction:" + hashlib.sha256(
                f"{req['idempotency_key']}|{_tid}".encode()).hexdigest()[:16]
            if _first_rid_s is None:
                _first_rid_s = _rid
            _sdatoms.append({
                "e": _content["e"], "a": _content["a"],
                "v": {"redacted": True, "redaction_id": _rid,
                      "original_id": _tid, "reason_class": reason_code,
                      "shredded": True,
                      **({"blob_refs": sorted(_blob_refs(_content))}
                         if _blob_refs(_content) else {})},
                "valid_from": now, "valid_to": None, "op": "redact",
                "trust": trust_for_channel(channel),
                "provenance": {
                    "channel": channel,
                    "harness_id": req["harness"]["id"],
                    "session_id": req["session_id"],
                    "actor": _actor_of(req),
                    "source_ref": f"shred:{_tid}",
                },
            })
        _ph_s = ",".join("CAST(? AS BLOB)" for _ in _shredded_all)
        _fts_pre_s = log.conn.execute(
            f"SELECT count(*) FROM fts_doc"
            f" WHERE CAST(datom_id AS BLOB) IN ({_ph_s})",
            _shredded_all).fetchone()[0]
        _bdir_s = Path(log.project_dir) / ".wisdom" / "blobs"
        if _is_link(_bdir_s) or _is_link(_bdir_s / "sha256"):
            raise WisdomError(
                STORAGE, "refusing symlinked blobs directory in shred")
        _refs_pre_s = set()
        for _tid, _content, _, _ in _loaded_s:
            _refs_pre_s |= _blob_refs(_content)
        _refuse_blob_dirs(_refs_pre_s - _remaining_blob_refs(
            set(_shredded_all) | set(_redact_by) | set(_retract_by)))
        _refs_ex_s = set()
        if existing:
            _refs_ex_s = _existing_heal_refs()
            _heal_destroy_existing_keys()
            _refuse_blob_dirs(_refs_ex_s - _remaining_blob_refs(
                set(existing) | set(_shredded_all)
                | set(_redact_by) | set(_retract_by)))
        _lease_s = log.acquire_lease(f"forget:{req['session_id']}", ttl_seconds=30)
        try:
            _sres = log.append(op="forget", writer_session_id=req["session_id"],
                               datoms=_sdatoms, now=now,
                               idempotency_key=req["idempotency_key"],
                               destroy_keys=_shredded_all, lease_token=_lease_s)
        finally:
            log.release_lease(_lease_s)
        # Unlink blob files whose only references were shredded.
        _refs_s = set()
        for _tid, _content, _, _ in _loaded_s:
            _refs_s |= _blob_refs(_content)
        _remaining_refs = set()
        for _oid, _cbody2, _ovtext in log.conn.execute(
                "SELECT CAST(id AS BLOB), CAST(content AS BLOB),"
                " CAST(v_json AS BLOB) FROM datom WHERE op='assert'"):
            _oid = _decode_text(_oid, "datom_id")
            if _oid in set(_shredded_all) or _oid in _redact_by or _oid in _retract_by:
                continue
            try:
                _remaining_refs |= _blob_refs(
                    log.plain_content(_cbody2, _oid, _ovtext))
            except WisdomError:
                raise
            except Exception as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt datom value: {err}") from err
        _bdir = Path(log.project_dir) / ".wisdom" / "blobs"
        if _is_link(_bdir) or _is_link(_bdir / "sha256"):
            raise WisdomError(
                STORAGE, "refusing symlinked blobs directory in shred")
        _deleted_files = 0
        for _h in sorted(_refs_s - _remaining_refs):
            _fp = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256" / _h
            if _fp.exists() or _fp.is_symlink():
                try:
                    _fp.unlink()
                except (OSError, MemoryError) as _err:
                    raise WisdomError(
                        STORAGE, f"blob unlink failed: {_err}") from _err
                _deleted_files += 1
        if existing:
            _deleted_files += _heal_unlink_existing(
                _refs_ex_s, set(_shredded_all)
                | set(_redact_by) | set(_retract_by))
        _ver_s, _locs_s = _verify(_loaded_s, _shredded_all, mode)
        if _locs_s:
            _partial(_locs_s, _sres["tx_seq"], sorted(_sres["datom_ids"]),
                     _shredded_all)
        return _receipt("partial" if (_not or held) else "ok",
                        tx_seq=_sres["tx_seq"], redaction_id=_first_rid_s,
                        redaction_ids=sorted(set(_sres["datom_ids"])
                                           | set(existing.values())),
                        targets=_shredded_all, not_shreddable=_not,
                        blobs_shredded=len(_shredded_all) + _deleted_files,
                        indexes_purged=["fts"] if _fts_pre_s else [],
                        remaining_copies=["exports"],
                        plaintext_limitation=bool(_not),
                        verified_at=now, verification=_ver_s,
                        affected_datoms=len(_shredded_all))
    if dry_run:
        return _receipt("partial" if held else "ok", dry_run=True,
                        targets=todo, affected_datoms=len(todo),
                        redaction_ids=sorted(existing.values()))

    _fts_pre = 0
    if todo:
        _ph = ",".join("CAST(? AS BLOB)" for _ in todo)
        _fts_pre = log.conn.execute(
            f"SELECT count(*) FROM fts_doc"
            f" WHERE CAST(datom_id AS BLOB) IN ({_ph})",
            todo).fetchone()[0]
    datoms, first_rid = [], None
    for tid, content, _, _ in loaded:
        if mode == "expire":
            datoms.append({
                "e": content["e"],
                "a": content["a"],
                "v": tid,
                "valid_from": now,
                "valid_to": None,
                "op": "retract",
                "trust": trust_for_channel(channel),
                "provenance": {
                    "channel": channel,
                    "harness_id": req["harness"]["id"],
                    "session_id": req["session_id"],
                    "actor": _actor_of(req),
                    "source_ref": f"expire:{tid}",
                },
            })
        else:
            _rid = "redaction:" + hashlib.sha256(
                f"{req['idempotency_key']}|{tid}".encode()).hexdigest()[:16]
            if first_rid is None:
                first_rid = _rid
            datoms.append({
                "e": content["e"],
                "a": content["a"],
                "v": {"redacted": True, "redaction_id": _rid,
                      "original_id": tid, "reason_class": reason_code,
                      **({"blob_refs": sorted(_blob_refs(content))}
                         if _blob_refs(content) else {})},
                "valid_from": now,
                "valid_to": None,
                "op": "redact",
                "trust": trust_for_channel(channel),
                "provenance": {
                    "channel": channel,
                    "harness_id": req["harness"]["id"],
                    "session_id": req["session_id"],
                    "actor": _actor_of(req),
                    "source_ref": f"redact:{tid}",
                },
            })
    _bdir_r = Path(log.project_dir) / ".wisdom" / "blobs"
    if mode == "redact" and (_is_link(_bdir_r)
                             or _is_link(_bdir_r / "sha256")):
        raise WisdomError(
            STORAGE, "refusing symlinked blobs directory in forget")
    if mode == "redact":
        _refs_pre_r = set()
        for _tid, _content, _, _ in loaded:
            _refs_pre_r |= _blob_refs(_content)
        _refuse_blob_dirs(_refs_pre_r - _remaining_blob_refs(
            set(todo) | set(_redact_by) | set(_retract_by)))
        _refs_ex_r = set()
        if existing:
            _refs_ex_r = _existing_heal_refs()
            _heal_destroy_existing_keys()
            _refuse_blob_dirs(_refs_ex_r - _remaining_blob_refs(
                set(existing) | set(todo)
                | set(_redact_by) | set(_retract_by)))
    _lease = log.acquire_lease(f"forget:{req['session_id']}", ttl_seconds=30)
    try:
        result = log.append(
            op="forget",
            writer_session_id=req["session_id"],
            datoms=datoms,
            now=now,
            idempotency_key=req["idempotency_key"],
            destroy_keys=(todo if mode == "redact" else ()),
            lease_token=_lease,
        )
    finally:
        log.release_lease(_lease)
    _deleted_r = 0
    if mode == "redact" and todo:
        _refs_r = set()
        for _tid, _content, _, _ in loaded:
            _refs_r |= _blob_refs(_content)
        _remaining_r = set()
        for _oid, _cbody2, _ovtext in log.conn.execute(
                "SELECT CAST(id AS BLOB), CAST(content AS BLOB),"
                " CAST(v_json AS BLOB) FROM datom WHERE op='assert'"):
            _oid = _decode_text(_oid, "datom_id")
            if _oid in set(todo) or _oid in _redact_by or _oid in _retract_by:
                continue
            try:
                _remaining_r |= _blob_refs(
                    log.plain_content(_cbody2, _oid, _ovtext))
            except WisdomError:
                raise
            except Exception as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt datom value: {err}") from err
        _bdir = Path(log.project_dir) / ".wisdom" / "blobs"
        if _is_link(_bdir) or _is_link(_bdir / "sha256"):
            raise WisdomError(
                STORAGE, "refusing symlinked blobs directory in shred")
        for _h in sorted(_refs_r - _remaining_r):
            _fp = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256" / _h
            if _fp.exists() or _fp.is_symlink():
                try:
                    _fp.unlink()
                except (OSError, MemoryError) as _err:
                    raise WisdomError(
                        STORAGE, f"blob unlink failed: {_err}") from _err
                _deleted_r += 1
        if existing:
            _deleted_r += _heal_unlink_existing(
                _refs_ex_r, set(todo)
                | set(_redact_by) | set(_retract_by))
    verification, locations = _verify(loaded, todo, mode)
    if locations:
        _partial(locations, result["tx_seq"],
                 sorted(result["datom_ids"]), todo)
    return _receipt("partial" if held else "ok",
                    tx_seq=result["tx_seq"],
                    redaction_id=first_rid,
                    redaction_ids=sorted(set(result["datom_ids"])
                                         | set(existing.values())),
                    targets=todo,
                    blobs_shredded=_deleted_r,
                    indexes_purged=["fts"] if _fts_pre else [],
                    remaining_copies=(["exports"] if mode == "redact"
                                      else ["log", "exports"]),
                    plaintext_limitation=(mode == "expire"),
                    verified_at=now, verification=verification,
                    affected_datoms=len(todo))


def endorse(log, req, now=None):
    """Owner endorsement: raise imported datoms' effective trust to recorded.

    One `wisdom.trust.endorse` datom per imported target, with canonical
    session-independent provenance, so repeating it (any session) appends
    nothing. Non-imported targets are skipped, never endorsed. The datom is
    written in an `endorse` envelope with no parent_tx - the only shape
    `effective_trusts` accepts.
    """
    from .channel import TRUST_ORDER

    _validate_envelope(req)
    _check_project(log, req)
    now = _normalize_now(now)
    if req.get("role") != "owner":
        raise WisdomError(UNAUTHORIZED, "endorsement requires the owner role")
    cls = req.get("class", True)
    if cls is not True and cls not in TRUST_ORDER:
        raise WisdomError(INVALID_REQUEST, f"invalid endorsement class: {_safe_repr(cls)}")
    targets = req.get("targets") or []
    if not targets:
        raise WisdomError(INVALID_REQUEST, "targets is empty")
    if not isinstance(targets, list):
        raise WisdomError(INVALID_REQUEST, "targets must be a list")
    for _t in targets:
        if not isinstance(_t, str):
            raise WisdomError(INVALID_REQUEST, "targets must be datom id strings")
        _require_encodable(_t, "target")
    if req.get("principal") is not None:
        _reject_secret_shapes(
            _actor_of(req, field="principal", default="user:unknown"))
    loaded = _load_datoms(log, targets)  # raises TARGET_NOT_FOUND for unknown ids
    for _tid, _content, _trust, _prov in loaded:
        _prov_complete(_prov)
    imported = imported_ids(log)
    datoms, endorsed, skipped = [], [], []
    for tid, content, trust, provenance in loaded:
        if tid not in imported:
            skipped.append(tid)
            continue
        endorsed.append(tid)
        datoms.append({
            "e": tid,
            "a": "wisdom.trust.endorse",
            "v": cls,
            "valid_from": None,
            "valid_to": None,
            "op": "assert",
            "trust": "user",
            "provenance": {
                "channel": "user_message",
                "harness_id": "wisdom-cli",
                "session_id": "session:endorse",
                "actor": _actor_of(req, field="principal", default="user:unknown"),
                "source_ref": f"endorse:{tid}",
            },
        })
    if not datoms:
        return {"status": "ok", "endorsed": [], "skipped": skipped,
                "noop": True, "log_head": log.head()}
    result = log.append(
        op="endorse",
        writer_session_id=req.get("session_id", "session:cli"),
        datoms=datoms,
        now=now,
        idempotency_key=req.get("idempotency_key"),
    )
    return {
        "status": "ok",
        "endorsed": endorsed,
        "skipped": skipped,
        "noop": bool(result.get("noop")),
        "log_head": log.head(),
    }
