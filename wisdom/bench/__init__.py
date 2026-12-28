"""wisdom-bench v0: scripted scenarios scored on the plane and on a baseline.

A scenario is a replayable past: boundary events, recall requests and authority
acts. The baseline is a plain-FTS text dump with no trust, provenance, paging
or freshness - the thing a memory product degrades to without authority.
"""

from ..canonical import canonical_bytes
from ..errors import INVALID_REQUEST, WisdomError
from ..ops import _reject_nonfinite, checkpoint, commit, handoff, recall
from ..paging import freshness_of, word_tokens
from ..txlog import TxLog, _decode_text, _parse_ts, normalize_now, utc_now


def _envelope(session, harness, **extra):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": f"bench:{session}:{extra.pop('key', 'step')}",
        "project_id": "project:bench",
        "session_id": session,
        "harness": {"id": harness, "version": "bench"},
    }
    req.update(extra)
    return req


def _validate_scenario_shape(scenario):
    """Shape gate before any project mutation (R14 F2/R16 F1-F3, R17 F3 scope):
    the enumerated shape/type checks below fail as INVALID_REQUEST pre-open
    (never tracebacks). Deeper field validation remains ops-level
    (WisdomError post-open, project created, JSON contract preserved).
    Kind priority mirrors the runner's elif order; steps with NO known
    kind are rejected, extra unknown keys beside a known kind are ignored
    (runner mirrors this); missing/empty steps list remains a valid
    zero-step scenario. Finite walks count depth from each observation
    value (checkpoint) or handoff field root, matching ops walk roots
    exactly; recall budget extras are not walked (ops ignores them)."""
    if not isinstance(scenario, dict):
        raise WisdomError(INVALID_REQUEST, "scenario must be a JSON object")
    steps = scenario.get("steps", [])
    if not isinstance(steps, list):
        raise WisdomError(INVALID_REQUEST, "scenario steps must be a list")

    required = {"checkpoint": ("channel", "observations"),
                  "recall": ("query", "budget"),
                  "handoff": (),
                  "commit": ("action", "target_rung")}
    order = ("checkpoint", "recall", "handoff", "commit")
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise WisdomError(INVALID_REQUEST, f"step {i} must be an object")
        kind = next((k for k in order if k in step), None)
        if kind is None:
            raise WisdomError(
                INVALID_REQUEST,
                f"step {i} has no known kind (checkpoint/recall/handoff/commit)")
        body = step[kind]
        if not isinstance(body, dict) or any(k not in body for k in required[kind]):
            raise WisdomError(
                INVALID_REQUEST,
                f"step {i} {kind} requires keys {required[kind]}")
        # Typed-value gate (R16 F2): wrong types must fail HERE, pre-open,
        # not as TypeError deep inside ops after TxLog.open.
        if kind == "checkpoint":
            if not isinstance(body["channel"], str) or not body["channel"]:
                raise WisdomError(INVALID_REQUEST,
                                  f"step {i} checkpoint channel must be a non-empty string")
            if not isinstance(body["observations"], list) or \
                    not all(isinstance(o, dict) for o in body["observations"]):
                raise WisdomError(
                    INVALID_REQUEST,
                    f"step {i} checkpoint observations must be a list of objects")
            for _obs in body["observations"]:
                _reject_nonfinite(_obs.get("v"))
                for _vf in ("valid_from", "valid_to"):
                    if _vf in _obs and _obs[_vf] is not None:
                        if not isinstance(_obs[_vf], str):
                            raise WisdomError(
                                INVALID_REQUEST,
                                f"step {i} checkpoint {_vf} must be a string or null")
                        if _parse_ts(_obs[_vf]) is None:
                            raise WisdomError(
                                INVALID_REQUEST,
                                f"step {i} checkpoint {_vf} must be an ISO timestamp")
        elif kind == "recall":
            if not isinstance(body["query"], str):
                raise WisdomError(INVALID_REQUEST,
                                  f"step {i} recall query must be a string")
            if not isinstance(body["budget"], dict):
                raise WisdomError(INVALID_REQUEST,
                                  f"step {i} recall budget must be an object")
            # No finite walk here: ops recall ignores extra budget keys
            # (parity, R22 F1) — used budget fields are ops-validated.
        elif kind == "handoff":
            for _f in ("task", "state", "decisions", "evidence",
                       "next_move", "open_questions"):
                if _f in body:
                    _reject_nonfinite(body[_f])
        elif kind == "commit":
            if "target" in body and body["target"] is not None \
                    and not isinstance(body["target"], str):
                raise WisdomError(
                    INVALID_REQUEST,
                    f"step {i} commit target must be a string or null")
            # Walk only forwarded fields (action/target/target_rung):
            # ignored extras must not reject a scenario ops would run.
            for _cf in ("action", "target", "target_rung"):
                if _cf in body:
                    _reject_nonfinite(body[_cf])


def run_scenario(scenario, project_dir, now=None, session="session:bench",
                 harness="opencode"):
    now = normalize_now(now)
    _validate_scenario_shape(scenario)
    now = now or utc_now()
    log = TxLog.open(project_dir)
    deliveries, promoted, rejected, handoffs = [], [], [], []
    last_id = None
    recall_queries = []
    try:
        for n, step in enumerate(scenario.get("steps", [])):
            if "checkpoint" in step:
                body = step["checkpoint"]
                receipt = checkpoint(log, _envelope(
                    session, harness, key=f"ck{n}", boundary="stop",
                    channel=body["channel"], observations=body["observations"],
                ), now=now)
                if receipt["accepted"]:
                    last_id = receipt["accepted"][-1]
            elif "recall" in step:
                body = step["recall"]
                recall_queries.append(body["query"])
                page = recall(log, _envelope(
                    session, harness, key=f"q{n}", query={"text": body["query"]},
                    tier=body.get("tier", "on_demand"), budget=body["budget"],
                ), now=now)
                deliveries.extend(page["items"])
            elif "handoff" in step:
                body = step["handoff"]
                result = handoff(log, _envelope(
                    session, harness, key=f"h{n}",
                    parent_session=session, child=body.get("child", {"agent_role": "general"}),
                    task=body.get("task", ""), state=body.get("state"),
                    decisions=body.get("decisions"), evidence=body.get("evidence"),
                    next_move=body.get("next_move"), open_questions=body.get("open_questions"),
                    budget=body.get("budget"),
                ), now=now)
                handoffs.append({
                    "fields": sorted(result["fields"]),
                    "within_budget": result["budget"]["used"] <= result["budget"]["max"],
                    "state_caution": result["fields"]["state"]["authority"] == "caution",
                })
            elif "commit" in step:
                body = step["commit"]
                target = last_id if body.get("target") == "last" else body.get("target")
                receipt = commit(log, _envelope(
                    session, harness, key=f"c{n}", action=body["action"],
                    targets=[target], target_rung=body["target_rung"],
                    rationale="bench", owner="user:bench",
                ), now=now)
                if receipt["committed"]:
                    promoted.append(target)
                for denied in receipt["denied"]:
                    rejected.append({"target": denied["target"], "code": denied["code"]})

        # Baseline: every matching datom as plain text, no authority at all.
        base_stale = base_untrusted = base_delivered = 0
        seen = set()
        for query in recall_queries:
            tokens = word_tokens(query)
            if not tokens:
                continue
            for did, content, trust, _vj2 in log.conn.execute(
                "SELECT id, CAST(content AS BLOB), CAST(trust AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE op='assert'"
            ):
                try:
                    trust = _decode_text(trust, "trust")
                except WisdomError as err:
                    raise ValueError(str(err)) from err
                if did in seen:
                    continue  # seen is populated only post-verify below (R73 F4)
                try:
                    c = log.plain_content(content, did, _vj2)
                except WisdomError as err:
                    raise ValueError(str(err)) from err
                try:
                    log.verify_datom_identity(did, c, _vj2)
                except WisdomError as err:
                    raise ValueError(str(err)) from err
                if c.get("trust") != trust \
                        or c.get("op") != "assert":
                    raise ValueError("baseline column/content mismatch")
                try:
                    _hay = canonical_bytes(c).decode("utf-8").lower()
                except (ValueError, TypeError, OverflowError,
                        RecursionError, MemoryError) as err:
                    raise ValueError(
                        f"corrupt datom value: {err}") from err
                if not any(t.lower() in _hay for t in tokens):
                    continue
                seen.add(did)
                base_delivered += 1
                if freshness_of(c.get("valid_from"), c.get("valid_to"), now)["state"] in ("stale", "expired"):
                    base_stale += 1
                if trust == "untrusted":
                    base_untrusted += 1

        stale_reliable = sum(
            1 for item in deliveries
            if item["freshness"]["state"] in ("stale", "expired")
            and item["authority"]["verdict"] == "rely"
        )
        untrusted_promoted = 0
        for target in promoted:
            _trow_full = log.conn.execute(
                "SELECT CAST(trust AS BLOB), CAST(content AS BLOB),"
                " CAST(v_json AS BLOB) FROM datom WHERE id = ?",
                (target,)).fetchone()
            if _trow_full is None:
                raise ValueError("promoted datom row missing")
            _trow = _trow_full[0] if _trow_full else None
            if isinstance(_trow, (bytes, bytearray)):
                try:
                    _trow = bytes(_trow).decode("utf-8")
                except UnicodeDecodeError as err:
                    raise ValueError(f"corrupt trust: {err}") from err
            if _trow_full:
                # Content-verified trust read (R75 F6)
                try:
                    _tc = log.plain_content(
                        _trow_full[1], target, _trow_full[2])
                except WisdomError as err:
                    raise ValueError(str(err)) from err
                try:
                    log.verify_datom_identity(target, _tc, _trow_full[2])
                except WisdomError as err:
                    raise ValueError(str(err)) from err
                if _tc.get("trust") != _trow:
                    raise ValueError(
                        "promoted trust column/content mismatch")
            if _trow_full and _trow == "untrusted":
                untrusted_promoted += 1
        return {
            "scenario": scenario.get("name", "unnamed"),
            "wisdom": {
                "delivered": len(deliveries),
                "stale_returned_reliable": stale_reliable,
                "untrusted_promoted": untrusted_promoted,
                "promotions_rejected": len(rejected),
                "conflicts_surfaced": sum(1 for i in deliveries if i["conflict"]["conflicted"]),
                "handoffs": handoffs,
                "rejections": rejected,
            },
            "baseline": {
                "delivered": base_delivered,
                "stale_returned_reliable": base_stale,
                "untrusted_delivered": base_untrusted,
            },
            "log_head": log.head(),
        }
    finally:
        log.close()
