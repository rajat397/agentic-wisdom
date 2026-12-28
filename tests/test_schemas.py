"""WP3 boundary tests: envelope, section-7.5 patterns, schemas (C-301),
error registry (C-313), inline cap, provenance-mandatory (C-109)."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from wisdom import errors
from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, commit, forget, handoff, recall
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"
ROOT = Path(__file__).resolve().parents[1]
SPEC = (ROOT / "docs" / "09-protocol-spec.md").read_text(encoding="utf-8")


def _env(**over):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": "schema-test-0001",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
    }
    req.update(over)
    return req


def _checkpoint(log, **over):
    req = _env(boundary="stop", channel="user_message",
               observations=[{"e": "fact:port", "a": "wisdom.fact.claim", "v": "8080"}])
    req.update(over)
    return checkpoint(log, req, now=NOW)


def _code(fn):
    with pytest.raises(WisdomError) as err:
        fn()
    return err.value.code


# --- version ---

@pytest.mark.parametrize("version", ["2.0", "1.0", "10.2", "x", "0", 2])
def test_unknown_major_version_rejected(project, version):
    log = TxLog.open(project)
    assert _code(lambda: _checkpoint(log, protocol_version=version)) == errors.PROTOCOL_VERSION


def test_current_major_accepted(project):
    log = TxLog.open(project)
    assert _checkpoint(log, protocol_version="0.1")["status"] == "ok"


# --- section 7.5 patterns ---

@pytest.mark.parametrize("entity", ["Fact:port", "fact port", "fact:", "nocolon", ":x", "fact:port "])
def test_invalid_entities_rejected(project, entity):
    log = TxLog.open(project)
    code = _code(lambda: _checkpoint(
        log, observations=[{"e": entity, "a": "wisdom.fact.claim", "v": "1"}]))
    assert code == errors.INVALID_REQUEST


@pytest.mark.parametrize("attr", ["wisdom", "Wisdom.claim", "wisdom..claim", "wisdom.claim ", ".wisdom.claim"])
def test_invalid_attributes_rejected(project, attr):
    log = TxLog.open(project)
    code = _code(lambda: _checkpoint(
        log, observations=[{"e": "fact:port", "a": attr, "v": "1"}]))
    assert code == errors.INVALID_REQUEST


def test_valid_patterns_accepted(project):
    log = TxLog.open(project)
    receipt = _checkpoint(log, observations=[
        {"e": "fact:port-8080", "a": "wisdom.fact.claim", "v": "8080"},
        {"e": "source:opencode+db", "a": "x.a-b_c", "v": 1},
    ])
    assert receipt["status"] == "ok" and len(receipt["accepted"]) == 2


# --- idempotency keys ---

@pytest.mark.parametrize("key", ["short", "has space in it", "x" * 129, "tab\tkey", "éééééééé"])
def test_idempotency_key_pattern(project, key):
    log = TxLog.open(project)
    assert _code(lambda: _checkpoint(log, idempotency_key=key)) == errors.INVALID_REQUEST


def test_idempotency_key_bounds_accepted(project):
    log = TxLog.open(project)
    assert _checkpoint(log, idempotency_key="12345678")["status"] == "ok"
    assert _checkpoint(log, idempotency_key="y" * 128)["status"] == "ok"


# --- harness shape / provenance mandatory (C-109) ---

@pytest.mark.parametrize("harness", [{"version": "1"}, "opencode", {"id": ""}, 42])
def test_harness_shape_validated(project, harness):
    log = TxLog.open(project)
    assert _code(lambda: _checkpoint(log, harness=harness)) == errors.INVALID_REQUEST


def test_missing_provenance_inputs_rejected(project):
    log = TxLog.open(project)
    # observation without v
    assert _code(lambda: _checkpoint(
        log, observations=[{"e": "fact:port", "a": "wisdom.fact.claim"}])) == errors.INVALID_REQUEST
    # checkpoint without channel cannot stamp provenance
    req = _checkpoint.__wrapped__ if hasattr(_checkpoint, "__wrapped__") else None
    bad = _env(boundary="stop", observations=[{"e": "fact:port", "a": "wisdom.fact.claim", "v": "1"}])
    assert _code(lambda: checkpoint(log, bad, now=NOW)) == errors.INVALID_REQUEST


# --- inline cap ---

def test_inline_cap_boundary(project):
    log = TxLog.open(project)
    ok = _checkpoint(log, idempotency_key="cap-ok-00000001",
                     observations=[{"e": "fact:cap", "a": "wisdom.fact.claim", "v": "x" * 16382}])
    assert ok["status"] == "ok"  # canonical bytes = 16384 exactly
    code = _code(lambda: _checkpoint(
        log, idempotency_key="cap-big-0000001",
        observations=[{"e": "fact:cap", "a": "wisdom.fact.claim", "v": "x" * 16383}]))
    assert code == errors.BLOB_TOO_LARGE


# --- C-313 error registry ---

def _appendix_b_rows():
    rows = re.findall(
        r"^\| `(WISDOM_E_[A-Z_]+)` \| (yes|no) \| (\d) \|", SPEC, flags=re.M)
    assert len(rows) == 24, f"parsed {len(rows)} Appendix B rows"
    return {code: (retriable == "yes", int(exit_)) for code, retriable, exit_ in rows}


def test_every_appendix_b_code_has_exit_and_retriable():
    table = _appendix_b_rows()
    assert set(table) == set(errors.EXIT_CODES)
    for code, (retriable, exit_) in table.items():
        assert errors.EXIT_CODES[code] == exit_, code
        assert WisdomError(code).retriable is retriable, code
        assert errors.RETRIABLE.get(code, False) is retriable, code


def test_cli_error_serializes_retriable(tmp_path):
    req = _env(protocol_version="2.0", boundary="stop", channel="user_message",
               observations=[{"e": "fact:port", "a": "wisdom.fact.claim", "v": "1"}])
    proc = subprocess.run(
        [sys.executable, "-m", "wisdom", "checkpoint", "--project", str(tmp_path), "--json"],
        input=json.dumps(req), capture_output=True, text=True, cwd=ROOT)
    doc = json.loads(proc.stdout)
    assert proc.returncode == 2
    assert doc["error"]["code"] == errors.PROTOCOL_VERSION
    assert doc["error"]["retriable"] is False


def test_cli_missing_project_id_not_masked(tmp_path):
    req = _env(boundary="stop", channel="user_message",
               observations=[{"e": "fact:port", "a": "wisdom.fact.claim", "v": "1"}])
    del req["project_id"]
    proc = subprocess.run(
        [sys.executable, "-m", "wisdom", "checkpoint", "--project", str(tmp_path), "--json"],
        input=json.dumps(req), capture_output=True, text=True, cwd=ROOT)
    doc = json.loads(proc.stdout)
    assert proc.returncode == 2
    assert doc["error"]["code"] == errors.INVALID_REQUEST


# --- C-301 schema files + fixtures ---

def _load_schemas():
    out = {}
    for name in ("defs", "checkpoint", "recall", "handoff", "commit", "forget"):
        path = ROOT / "wisdom" / "schemas" / f"{name}.json"
        assert path.exists(), f"missing schemas/{name}.json"
        out[name] = json.loads(path.read_text(encoding="utf-8"))
    return out


def _resolve(ref, defs):
    if ref.startswith("defs.json#/$defs/"):
        return defs["$defs"][ref.split("/")[-1]]
    if ref.startswith("#/$defs/"):
        return defs["$defs"][ref.split("/")[-1]]
    raise AssertionError(f"unsupported ref {ref}")


def _validate_mini(instance, schema, defs):
    """Subset JSON-Schema check: types, required, enum/const, pattern,
    lengths, items, additionalProperties=false. `format` is not enforced."""
    if "$ref" in schema:
        return _validate_mini(instance, _resolve(schema["$ref"], defs), defs)
    if "const" in schema and instance != schema["const"]:
        return False
    if "enum" in schema and instance not in schema["enum"]:
        return False
    types = schema.get("type")
    if types:
        types = [types] if isinstance(types, str) else types
        ok = any(
            (t == "object" and isinstance(instance, dict))
            or (t == "array" and isinstance(instance, list))
            or (t == "string" and isinstance(instance, str))
            or (t == "integer" and isinstance(instance, int) and not isinstance(instance, bool))
            or (t == "number" and isinstance(instance, (int, float)) and not isinstance(instance, bool))
            or (t == "boolean" and isinstance(instance, bool))
            or (t == "null" and instance is None)
            for t in types)
        if not ok:
            return False
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            return False
        if "maximum" in schema and instance > schema["maximum"]:
            return False
    if isinstance(instance, str):
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            return False
        if len(instance) < schema.get("minLength", 0):
            return False
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            return False
    if isinstance(instance, dict):
        if len(instance) < schema.get("minProperties", 0):
            return False
        if any(r not in instance for r in schema.get("required", [])):
            return False
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False and not set(instance) <= set(props):
            return False
        for k, sub in props.items():
            if k in instance and not _validate_mini(instance[k], sub, defs):
                return False
    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            return False
        if "items" in schema:
            return all(_validate_mini(v, schema["items"], defs) for v in instance)
    return True


def _valid_fixtures(seeded_id=None):
    return {
        "checkpoint": _env(idempotency_key="fixture-ck-0001", boundary="stop",
                           channel="user_message",
                           observations=[{"e": "fact:port", "a": "wisdom.fact.claim", "v": "8080"}]),
        "recall": _env(idempotency_key="fixture-rc-0001", query={"text": "port"},
                       tier="on_demand", budget={"max_tokens": 500, "max_items": 10}),
        "handoff": _env(idempotency_key="fixture-hf-0001", parent_session="session:parent",
                        child={"agent_role": "general"}, task="continue",
                        budget={"max_tokens": 1500}),
        "commit": _env(idempotency_key="fixture-cm-0001", action="promote",
                       targets=[seeded_id or "sha256:" + "0" * 64],
                       target_rung="belief", rationale="fixture",
                       channel="user_message"),
        "forget": _env(idempotency_key="fixture-fg-0001", mode="expire",
                       selectors={"datom_ids": [seeded_id or "sha256:" + "0" * 64]},
                       reason_code="user_request",
                       authorization={"principal": "user:rajat", "role": "owner"}),
    }


def _ops_accept(op, req, log):
    fn = {"checkpoint": checkpoint, "recall": recall, "handoff": handoff,
          "commit": commit, "forget": forget}[op]
    fn(log, req, now=NOW)


def test_schema_files_match_ops_patterns():
    schemas = _load_schemas()
    defs = schemas["defs"]["$defs"]
    from wisdom.ops import ENTITY_PATTERN, ATTRIBUTE_PATTERN, IDEM_KEY_PATTERN
    assert defs["entity"]["pattern"] == ENTITY_PATTERN
    assert defs["attribute"]["pattern"] == ATTRIBUTE_PATTERN
    assert defs["idem_key"]["pattern"] == IDEM_KEY_PATTERN
    assert defs["idem_key"]["minLength"] == 8 and defs["idem_key"]["maxLength"] == 128


def test_schema_fixtures_accept_reject_exactly(tmp_path):
    schemas = _load_schemas()
    defs = schemas["defs"]
    valid = _valid_fixtures()
    # schema layer accepts every valid fixture
    for op, req in valid.items():
        assert _validate_mini(req, schemas[op], defs), op
    # ops layer accepts every valid fixture (fresh log each)
    for i, (op, req) in enumerate(valid.items()):
        log = TxLog.open(tmp_path / f"valid-{op}")
        if op in ("commit", "forget"):
            seeded = _checkpoint(log, idempotency_key=f"seed-for-{op}-0001")["accepted"][0]
            req = dict(req, targets=[seeded]) if op == "commit" else \
                dict(req, selectors={"datom_ids": [seeded]})
        _ops_accept(op, req, log)
        log.close()
    # invalid mutations: schema layer and ops layer both reject
    invalid = {
        "checkpoint": [dict(valid["checkpoint"], boundary="explode"),
                       dict(valid["checkpoint"], observations=[{"e": "Bad Entity", "a": "wisdom.fact.claim", "v": "1"}])],
        "recall": [dict(valid["recall"], tier="urgent"),
                   dict(valid["recall"], budget={"max_tokens": 10})],
        "handoff": [{k: v for k, v in valid["handoff"].items() if k != "task"}],
        "commit": [dict(valid["commit"], action="explode")],
        "forget": [dict(valid["forget"], mode="destroy"),
                   dict(valid["forget"], authorization={"principal": "user:rajat"})],
    }
    for op, reqs in invalid.items():
        for req in reqs:
            assert not _validate_mini(req, schemas[op], defs), (op, req)
            row = {k: v for k, v in req.items()}
            row["idempotency_key"] = (row.get("idempotency_key", "fixture-x-0001") + "-inv")[:128]
            log = TxLog.open(tmp_path / f"inv-{op}-{abs(hash(json.dumps(row, sort_keys=True))) % 10**8}")
            with pytest.raises(WisdomError):
                _ops_accept(op, row, log)
            log.close()


def test_envelope_project_id_and_required_legs(project):
    """project_id type leg + missing-only required legs (R160 F2)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import checkpoint
    from wisdom.txlog import TxLog

    log = TxLog.open(project)
    for _bad_pid in (123, ["p"], "\ud800"):
        with pytest.raises(WisdomError) as _ei:
            checkpoint(log, {**_env(boundary="stop", channel="user_message",
                                    observations=[{"e": "fact:port",
                                                   "a": "wisdom.fact.claim",
                                                   "v": "1"}]),
                             "project_id": _bad_pid}, now=NOW)
        assert _ei.value.code == "WISDOM_E_INVALID_REQUEST"
    _req_pv = _env(boundary="stop", channel="user_message",
                   observations=[{"e": "fact:port", "a": "wisdom.fact.claim",
                                  "v": "1"}])
    del _req_pv["protocol_version"]
    with pytest.raises(WisdomError) as _ei_pv:
        checkpoint(log, _req_pv, now=NOW)
    assert _ei_pv.value.code == "WISDOM_E_INVALID_REQUEST"
    with pytest.raises(WisdomError) as _ei_pv2:
        checkpoint(log, {**_env(boundary="stop", channel="user_message",
                                observations=[{"e": "fact:port",
                                               "a": "wisdom.fact.claim",
                                               "v": "1"}]),
                         "protocol_version": ""}, now=NOW)
    assert _ei_pv2.value.code == "WISDOM_E_INVALID_REQUEST"
    from wisdom.ops import handoff as _handoff, recall as _recall

    _secret = "sk-ant-" + "a" * 20
    with pytest.raises(WisdomError) as _ei6:
        _recall(log, {**_env(boundary="stop", channel="user_message",
                             observations=[]),
                      "query": {"text": "x"}, "tier": "on_demand",
                      "budget": {"max_tokens": 2000},
                      "harness": {"id": _secret, "version": "1"}}, now=NOW)
    assert _ei6.value.code == "WISDOM_E_SECRET_BLOCKED"
    with pytest.raises(WisdomError) as _ei7:
        checkpoint(log, {**_env(boundary="stop", channel="user_message",
                                observations=[{"e": "fact:port",
                                               "a": "wisdom.fact.claim",
                                               "v": "1"}]),
                         "harness": {"id": "opencode",
                                     "version": _secret}}, now=NOW)
    assert _ei7.value.code == "WISDOM_E_SECRET_BLOCKED"
    with pytest.raises(WisdomError) as _ei8:
        checkpoint(log, {**_env(boundary="stop", channel="user_message",
                                observations=[{"e": "fact:port",
                                               "a": "wisdom.fact.claim",
                                               "v": "1"}]),
                         "idempotency_key": 12345678}, now=NOW)
    assert _ei8.value.code == "WISDOM_E_INVALID_REQUEST"
    for _bad_h in ({"id": "x"}, {"id": 123, "version": "1"},
                   {"id": "x", "version": 123}):
        with pytest.raises(WisdomError) as _ei9:
            checkpoint(log, {**_env(boundary="stop",
                                    channel="user_message",
                                    observations=[{"e": "fact:port",
                                                   "a": "wisdom.fact.claim",
                                                   "v": "1"}]),
                             "harness": _bad_h}, now=NOW)
        assert _ei9.value.code == "WISDOM_E_INVALID_REQUEST"
    from wisdom.ops import handoff as _handoff, recall as _recall

    with pytest.raises(WisdomError) as _ei5:
        checkpoint(log, {**_env(boundary="stop", channel="user_message",
                                observations=[{"e": "fact:port",
                                               "a": "wisdom.fact.claim",
                                               "v": "1"}]),
                         "harness": {"id": "opencode",
                                     "version": "\ud800v"}}, now=NOW)
    assert _ei5.value.code == "WISDOM_E_INVALID_REQUEST"
    for _bad_sid in (123, "\ud800"):
        with pytest.raises(WisdomError) as _ei3:
            _recall(log, {**_env(boundary="stop", channel="user_message",
                                 observations=[]),
                          "query": {"text": "x"}, "tier": "on_demand",
                          "budget": {"max_tokens": 2000},
                          "session_id": _bad_sid}, now=NOW)
        assert _ei3.value.code == "WISDOM_E_INVALID_REQUEST"
        with pytest.raises(WisdomError) as _ei4:
            _handoff(log, {**_env(boundary="stop", channel="user_message",
                                  observations=[]),
                           "task": "t", "parent_session": "session:p",
                           "child": {"agent_role": "w"},
                           "budget": {"max_tokens": 2000},
                           "session_id": _bad_sid}, now=NOW)
        assert _ei4.value.code == "WISDOM_E_INVALID_REQUEST"
    with pytest.raises(WisdomError) as _ei10:
        checkpoint(log, {**_env(boundary="stop", channel="user_message",
                                observations=[{"e": "fact:port",
                                               "a": "wisdom.fact.claim",
                                               "v": "1"}]),
                         "harness": {"id": "", "version": "1"}}, now=NOW)
    assert _ei10.value.code == "WISDOM_E_INVALID_REQUEST"
    with pytest.raises(WisdomError) as _ei11:
        checkpoint(log, [], now=NOW)
    assert _ei11.value.code == "WISDOM_E_INVALID_REQUEST"
    with pytest.raises(WisdomError) as _ei12:
        _recall(log, "x", now=NOW)
    assert _ei12.value.code == "WISDOM_E_INVALID_REQUEST"
    for _del in ("idempotency_key", "harness"):
        _req = _env(boundary="stop", channel="user_message",
                    observations=[{"e": "fact:port", "a": "wisdom.fact.claim",
                                   "v": "1"}])
        del _req[_del]
        with pytest.raises(WisdomError) as _ei2:
            checkpoint(log, _req, now=NOW)
        assert _ei2.value.code == "WISDOM_E_INVALID_REQUEST"
    log.close()
