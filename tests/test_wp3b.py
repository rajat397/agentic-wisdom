"""WP3b RED tests: boundary hardening fixes (spec-grounded).

Each test pins one audit fix. Written first, seen failing, then minimal GREEN.
"""
import json

import pytest

from wisdom.errors import (
    AS_OF_FUTURE,
    INVALID_REQUEST,
    PROJECT_NOT_FOUND,
    PROTOCOL_VERSION,
    WisdomError,
)
from wisdom.ops import checkpoint, commit, endorse, forget, recall
from wisdom.portability import _validate_datom, export_log, import_export
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _req(**over):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": "wp3b-000000001",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
    }
    req.update(over)
    return req


def _cp(log, **over):
    req = _req(boundary="stop", channel="user_message",
               observations=[{"e": "fact:x", "a": "wisdom.fact.claim", "v": "1"}])
    req.update(over)
    return checkpoint(log, req, now=NOW)


def _code(fn):
    with pytest.raises(WisdomError) as err:
        fn()
    return err.value


def _recall_req(**over):
    req = _req(idempotency_key="wp3b-recall-0001",
               query={"text": "x"}, tier="on_demand",
               budget={"max_tokens": 200, "max_items": 5})
    req.update(over)
    return req


# 1. protocol_version must be exactly "0.1" (schemas const; spec §9.1)
@pytest.mark.parametrize("v", ["0.2", "1.0", "x"])
def test_version_exact(project, v):
    log = TxLog.open(project)
    assert _code(lambda: _cp(log, protocol_version=v)).code == PROTOCOL_VERSION


def test_version_missing_is_invalid_request(project):
    log = TxLog.open(project)
    assert _code(lambda: _cp(log, protocol_version=None)).code == INVALID_REQUEST


# 2. harness version required (spec §9.1 envelope)
def test_harness_version_required(project):
    log = TxLog.open(project)
    assert _code(lambda: _cp(log, harness={"id": "opencode"})).code == INVALID_REQUEST


# 3. checkpoint boundary required (spec §9.3)
def test_checkpoint_boundary_required(project):
    log = TxLog.open(project)
    req = _req(channel="user_message",
               observations=[{"e": "fact:x", "a": "wisdom.fact.claim", "v": "1"}])
    assert _code(lambda: checkpoint(log, req, now=NOW)).code == INVALID_REQUEST


# 4. recall as_of validation (spec §9.4; Appendix B AS_OF_FUTURE)
def test_as_of_validation(project):
    log = TxLog.open(project)
    _cp(log)
    log.close()
    log = TxLog.open(project)
    e = _code(lambda: recall(log, _recall_req(as_of={"tx_seq": "abc"}), now=NOW))
    assert e.code == INVALID_REQUEST
    e = _code(lambda: recall(log, _recall_req(
        idempotency_key="wp3b-recall-0002", as_of={"tx_seq": 0}), now=NOW))
    assert e.code == INVALID_REQUEST
    e = _code(lambda: recall(log, _recall_req(
        idempotency_key="wp3b-recall-0003", as_of={"tx_seq": 999999}), now=NOW))
    assert e.code == AS_OF_FUTURE


# 5. endorse requires envelope + bound project
def test_endorse_missing_envelope(project):
    log = TxLog.open(project)
    assert _code(lambda: endorse(
        log, {"targets": ["sha256:" + "0" * 64]})).code == INVALID_REQUEST


def test_endorse_wrong_project(project):
    log = TxLog.open(project)
    _cp(log)
    log.close()
    log = TxLog.open(project)
    req = _req(idempotency_key="wp3b-endorse-001", project_id="project:other",
               targets=["sha256:" + "0" * 64], role="owner",
               principal="user:rajat")
    assert _code(lambda: endorse(log, req)).code == PROJECT_NOT_FOUND


# 6. import binds destination log to manifest project (C-905)
def test_import_binds_project(tmp_path):
    pa = tmp_path / "a"
    log_a = TxLog.open(pa)
    _cp(log_a)
    out = tmp_path / "export"
    export_log(log_a, str(out))
    log_a.close()
    log_b = TxLog.open(tmp_path / "b")
    import_export(log_b, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    assert log_b.get_meta("project_id") == "project:test"
    assert _code(lambda: _cp(log_b, project_id="project:other")).code == PROJECT_NOT_FOUND
    log_b.close()


# 7. _validate_datom hardening (unit)
_GOOD_PROV = {"channel": "user_message", "harness_id": "opencode",
              "session_id": "session:test", "actor": "agent:test",
              "source_ref": None}


def test_import_validate_datom_rejects():
    base = {"e": "fact:x", "a": "wisdom.fact.claim", "v": "1", "op": "assert",
            "trust": "user", "provenance": dict(_GOOD_PROV)}
    assert _validate_datom(base) is None
    assert _validate_datom({**base, "e": "Bad Entity"}) is not None
    assert _validate_datom({**base, "a": "BadAttr"}) is not None
    assert _validate_datom({k: v for k, v in base.items() if k != "v"}) is not None
    big = {**base, "v": "x" * (17 * 1024)}
    assert _validate_datom(big) is not None
    prov = {k: v for k, v in _GOOD_PROV.items() if k != "harness_id"}
    assert _validate_datom({**base, "provenance": prov}) is not None


# 8. commit rationale required (spec §9.6; rationale: yes)
def test_commit_rationale_required(project):
    log = TxLog.open(project)
    req = _req(idempotency_key="wp3b-commit-001", action="promote",
               targets=["sha256:" + "0" * 64], target_rung="belief")
    assert _code(lambda: commit(log, req, now=NOW)).code == INVALID_REQUEST


# 9. forget: reason_code required+enum, dry_run flag, expire != redact (spec §9.7/§11.5)
def _forget_req(**over):
    req = _req(idempotency_key="wp3b-forget-0001", mode="redact",
               selectors={"datom_ids": ["sha256:" + "0" * 64]},
               authorization={"principal": "user:rajat", "role": "owner"},
               reason_code="user_request")
    req.update(over)
    return req


def test_forget_reason_code_required_and_enum(project):
    log = TxLog.open(project)
    assert _code(lambda: forget(log, _forget_req(reason_code=None),
                                 now=NOW)).code == INVALID_REQUEST
    assert _code(lambda: forget(log, _forget_req(
        idempotency_key="wp3b-forget-0002", reason_code="explode"),
        now=NOW)).code == INVALID_REQUEST
    assert _code(lambda: forget(log, _forget_req(
        idempotency_key="wp3b-forget-0003", mode="explode"),
        now=NOW)).code == INVALID_REQUEST


def test_forget_dry_run_writes_nothing(project):
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    head = log.head()
    out = forget(log, _forget_req(mode="redact", dry_run=True,
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["affected_datoms"] == 1
    assert out.get("dry_run") is True
    assert log.head() == head


def test_forget_expire_appends_retract_not_redact(project):
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    out = forget(log, _forget_req(mode="expire", selectors={"datom_ids": [tid]}),
                 now=NOW)
    assert out["affected_datoms"] == 1
    rows = log.conn.execute(
        "SELECT op, v_json FROM datom WHERE op='retract'").fetchall()
    assert len(rows) == 1
    v = rows[0][1]
    if isinstance(v, str) and v.startswith('"'):
        v = json.loads(v)
    assert v == tid
    # content stays until retention
    assert log.conn.execute(
        "SELECT count(*) FROM datom WHERE id=?", (tid,)).fetchone()[0] == 1


# 10. cursor advances past unbudgetable items (no stall loop)
def test_cursor_advances_past_unbudgetable(project):
    log = TxLog.open(project)
    texts = ["item " + "x" * 2000, "item small b", "item small c"]
    for i, text in enumerate(texts):
        _cp(log, idempotency_key=f"wp3b-seed-{i:03d}",
            observations=[{"e": f"fact:{i}", "a": "wisdom.fact.claim", "v": text}])
    delivered, cursor, pages = [], None, 0
    while pages < 5:
        page = recall(log, _recall_req(
            idempotency_key=f"wp3b-page-{pages:03d}", query={"text": "item"},
            budget={"max_tokens": 200, "max_items": 1},
            **({"cursor": cursor} if cursor else {})), now=NOW)
        pages += 1
        delivered += [i["text"] for i in page["items"]]
        cursor = page["cursor"]
        if cursor is None:
            break
    assert cursor is None  # chain terminates; old code stalled at o=0/o=1
    assert set(delivered) == {"item small b", "item small c"}


# 11. ingest refuses a project dir other than the log's own project
def test_ingest_cross_project_refused(tmp_path):
    from wisdom.ingest import ingest
    log_dir = tmp_path / "a"
    log = TxLog.open(log_dir)
    _cp(log)
    log.close()
    log = TxLog.open(log_dir)
    other = tmp_path / "b"
    other.mkdir()
    db = other / "opencode.db"
    db.touch()
    assert _code(lambda: ingest(log, str(db), project_dir=other)).code == PROJECT_NOT_FOUND


# --- Adversarial-review fix tests (findings 1-8) ---

def test_expire_default_now_sets_valid_from(project):
    # CLI path passes no `now`; retract must still carry valid_from (spec 11.5).
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    forget(log, _forget_req(mode="expire", selectors={"datom_ids": [tid]}))
    (vf,) = log.conn.execute(
        "SELECT valid_from FROM datom WHERE op='retract'").fetchone()
    assert vf


def test_shred_refused_not_claimed(project):
    # WP5 (b): inline targets have no key material -> reported not shreddable,
    # never claimed erased; nothing appended (supersedes WP3b refusal).
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    head = log.head()
    out = forget(log, _forget_req(mode="shred", selectors={"datom_ids": [tid]}),
                 now=NOW)
    assert out["status"] == "partial"
    assert out["not_shreddable"] == [tid]
    assert log.head() == head


def test_expire_repeat_is_noop(project):
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    forget(log, _forget_req(mode="expire", selectors={"datom_ids": [tid]}), now=NOW)
    head = log.head()
    out = forget(log, _forget_req(
        idempotency_key="wp3b-forget-0007", mode="expire",
        selectors={"datom_ids": [tid]}), now=NOW)
    assert out["affected_datoms"] == 0
    assert log.head() == head


def test_boundary_and_tier_type_guards(project):
    log = TxLog.open(project)
    assert _code(lambda: _cp(log, boundary=[])).code == INVALID_REQUEST
    assert _code(lambda: recall(log, _recall_req(tier=[]), now=NOW)).code == INVALID_REQUEST


def test_as_of_bool_and_valid_time_type(project):
    log = TxLog.open(project)
    _cp(log)
    log.close()
    log = TxLog.open(project)
    assert _code(lambda: recall(log, _recall_req(as_of={"tx_seq": True}),
                                 now=NOW)).code == INVALID_REQUEST
    assert _code(lambda: recall(log, _recall_req(
        idempotency_key="wp3b-recall-0010", as_of={"valid_time": 123}),
        now=NOW)).code == INVALID_REQUEST


def test_empty_harness_version_and_rationale(project):
    log = TxLog.open(project)
    assert _code(lambda: _cp(log, harness={"id": "x", "version": ""})).code == INVALID_REQUEST
    tid = _cp(log, idempotency_key="wp3b-seed-900")["accepted"][0]
    req = _req(idempotency_key="wp3b-commit-002", action="promote",
               targets=[tid], target_rung="belief", rationale="")
    assert _code(lambda: commit(log, req, now=NOW)).code == INVALID_REQUEST


def test_dry_run_validates_targets_and_bool_type(project):
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    e = _code(lambda: forget(log, _forget_req(
        mode="redact", dry_run=True,
        selectors={"datom_ids": ["sha256:" + "0" * 64]}), now=NOW))
    assert e.code == "WISDOM_E_TARGET_NOT_FOUND"
    e = _code(lambda: forget(log, _forget_req(
        idempotency_key="wp3b-forget-0009", mode="redact", dry_run="false",
        selectors={"datom_ids": [tid]}), now=NOW))
    assert e.code == INVALID_REQUEST


def test_ingest_oversize_part_skipped_and_export_verifies(project):
    import sqlite3 as _sq

    from wisdom.ingest import ingest
    from wisdom.portability import verify_export
    db = project.parent / "opencode-big.db"
    conn = _sq.connect(db)
    conn.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, directory TEXT NOT NULL,"
        " title TEXT NOT NULL, time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT NOT NULL,"
        " time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL, data TEXT NOT NULL);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT NOT NULL,"
        " session_id TEXT NOT NULL, time_created INTEGER NOT NULL,"
        " time_updated INTEGER NOT NULL, data TEXT NOT NULL);")
    conn.execute("INSERT INTO session VALUES ('ses_1', ?, 't', 1000, 2000)",
                 (str(project),))
    conn.execute("INSERT INTO message VALUES ('msg_1','ses_1',1100,1100,?)",
                 (json.dumps({"role": "user"}),))
    conn.execute("INSERT INTO part VALUES ('prt_big','msg_1','ses_1',1100,1100,?)",
                 (json.dumps({"type": "text", "text": "y" * (17 * 1024)}),))
    conn.execute("INSERT INTO part VALUES ('prt_small','msg_1','ses_1',1200,1200,?)",
                 (json.dumps({"type": "text", "text": "small note"}),))
    conn.commit()
    conn.close()
    log = TxLog.open(project)
    report = ingest(log, str(db), project_dir=str(project))
    assert report["parts"] == 1
    assert report["skipped_oversize"] == 1
    out = project.parent / "exp-big"
    export_log(log, str(out))
    assert verify_export(str(out))["ok"] is True


def test_commit_oversize_rationale_rejected(project):
    from wisdom.errors import BLOB_TOO_LARGE
    log = TxLog.open(project)
    tid = _cp(log)["accepted"][0]
    req = _req(idempotency_key="wp3b-commit-003", action="promote",
               targets=[tid], target_rung="belief", rationale="z" * (17 * 1024))
    assert _code(lambda: commit(log, req, now=NOW)).code == BLOB_TOO_LARGE


def test_import_manifest_without_project_id_rejected(tmp_path):
    pa = tmp_path / "a"
    log_a = TxLog.open(pa)
    _cp(log_a)
    out = tmp_path / "export"
    export_log(log_a, str(out))
    log_a.close()
    manifest = json.loads((out / "manifest.json").read_text())
    manifest.pop("project_id", None)
    (out / "manifest.json").write_text(json.dumps(manifest))
    log_b = TxLog.open(tmp_path / "b")
    assert _code(lambda: import_export(
        log_b, str(out), role="owner", principal="user:rajat",
        session="session:imp")).code == INVALID_REQUEST


def test_import_failure_does_not_bind(tmp_path, monkeypatch):
    from wisdom.errors import STORAGE
    pa = tmp_path / "a"
    log_a = TxLog.open(pa)
    _cp(log_a)
    _cp(log_a, idempotency_key="wp3b-seed-901",
        observations=[{"e": "fact:y", "a": "wisdom.fact.claim", "v": "2"}])
    out = tmp_path / "export"
    export_log(log_a, str(out))
    log_a.close()
    log_b = TxLog.open(tmp_path / "b")
    real_append = log_b.append
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise WisdomError(STORAGE, "boom")
        return real_append(*args, **kwargs)

    monkeypatch.setattr(log_b, "append", flaky)
    with pytest.raises(WisdomError):
        import_export(log_b, str(out), role="owner", principal="user:rajat",
                      session="session:imp")
    assert log_b.get_meta("project_id") is None


def test_w3_denied_carries_conflict_code(project):
    log = TxLog.open(project)
    target = _cp(log)["accepted"][0]
    for sess in ("session:a", "session:b"):
        recall(log, _recall_req(idempotency_key=f"wp3b-del-{sess[-1]}",
                                query={"text": "1"}, session_id=sess), now=NOW)
    _cp(log, idempotency_key="wp3b-seed-902",
        observations=[{"e": "fact:x", "a": "wisdom.fact.claim", "v": "other"}])
    _cp(log, idempotency_key="wp3b-seed-903", session_id="session:other",
        observations=[{"e": "fact:x", "a": "wisdom.fact.claim", "v": "1"}])
    req = _req(idempotency_key="wp3b-commit-004", action="promote",
               targets=[target], target_rung="wisdom", owner="user:rajat",
               rationale="test")
    receipt = commit(log, req, now=NOW)
    assert receipt["denied"][0]["code"] == "WISDOM_E_CONFLICT_UNRESOLVED"


def test_provenance_values_type_checked():
    d = {"e": "fact:x", "a": "wisdom.fact.claim", "v": "1", "op": "assert",
         "trust": "user", "provenance": {**_GOOD_PROV, "harness_id": 123}}
    assert _validate_datom(d) is not None
