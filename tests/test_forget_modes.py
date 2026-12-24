"""WP5 RED tests: forget/TTL honesty (spec 11, C-501-505, C-310/314)."""

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, forget, recall, set_legal_hold, ttl_sweep
from wisdom.portability import export_log, verify_export
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"
OLD = "2026-01-01T00:00:00.000000Z"


def _seed(log, text="port fact", key="s1", entity="fact:x", a="wisdom.fact.claim",
          now=NOW, session="session:test"):
    return checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp5-seed-{key}",
        "project_id": "project:test", "session_id": session,
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": entity, "a": a, "v": text}],
    }, now=now)["accepted"][0]


def _forget_req(**over):
    req = {
        "protocol_version": "0.1", "idempotency_key": "wp5-forget-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "selectors": {"datom_ids": []},
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }
    req.update(over)
    return req


def _recall_texts(log, text="port"):
    return [i["text"] for i in recall(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp5-rec-{abs(hash(text)) % 99999:05d}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": text}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)["items"]]


def test_rebuild_excludes_redacted_and_retracted(project):
    log = TxLog.open(project)
    a = _seed(log, text="port alpha fact", key="rb1", entity="fact:rb1")
    b = _seed(log, text="port beta fact", key="rb2", entity="fact:rb2")
    forget(log, _forget_req(selectors={"datom_ids": [a]}), now=NOW)
    forget(log, _forget_req(idempotency_key="wp5-forget-0002", mode="expire",
                             selectors={"datom_ids": [b]}), now=NOW)
    log.rebuild_views()
    assert _recall_texts(log) == []
    (n,) = log.conn.execute(
        "SELECT count(*) FROM fts_doc WHERE datom_id IN (?,?)", (a, b)).fetchone()
    assert n == 0


def test_redacted_payload_absent_from_export(project):
    log = TxLog.open(project)
    tid = _seed(log, text="zebra-canary-12345 secret fact", key="ex1",
                entity="fact:canary")
    forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    out = project.parent / "exp-redacted"
    export_log(log, str(out))
    blob = (out / "log.jsonl").read_text() + (out / "manifest.json").read_text()
    assert "zebra-canary-12345" not in blob
    assert verify_export(str(out))["ok"] is True


def test_selectors_entity_and_attribute(project):
    log = TxLog.open(project)
    _seed(log, text="port one", key="se1", entity="fact:sel")
    _seed(log, text="port two", key="se2", entity="fact:sel", a="wisdom.task.state")
    _seed(log, text="port three", key="se3", entity="fact:other")
    out = forget(log, _forget_req(selectors={"entity": "fact:sel"}), now=NOW)
    assert out["affected_datoms"] == 2
    assert _recall_texts(log) == ["port three"]


def test_selectors_older_than(project):
    log = TxLog.open(project)
    _seed(log, text="port old one", key="ot1", entity="fact:ot1", now=OLD)
    _seed(log, text="port new one", key="ot2", entity="fact:ot2", now=NOW)
    out = forget(log, _forget_req(
        selectors={"older_than": "2026-06-01T00:00:00Z"}), now=NOW)
    assert out["affected_datoms"] == 1
    assert _recall_texts(log) == ["port new one"]


def test_legal_hold_partial_and_full_block(project):
    log = TxLog.open(project)
    held = _seed(log, text="port held fact", key="lh1", entity="fact:lh1")
    free = _seed(log, text="port free fact", key="lh2", entity="fact:lh2")
    set_legal_hold(log, [held])
    out = forget(log, _forget_req(selectors={"datom_ids": [held, free]}), now=NOW)
    assert out["status"] == "partial"
    assert out["held"] == [held]
    assert _recall_texts(log) == ["port held fact"]
    with pytest.raises(WisdomError) as err:
        forget(log, _forget_req(idempotency_key="wp5-forget-0010",
                                 selectors={"datom_ids": [held]}), now=NOW)
    assert err.value.code == "WISDOM_E_LEGAL_HOLD"


def test_shred_reports_not_shreddable(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port inline fact", key="sh1", entity="fact:sh")
    head = log.head()
    out = forget(log, _forget_req(mode="shred",
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["status"] == "partial"
    assert out["not_shreddable"] == [tid]
    assert out["blobs_shredded"] == 0
    assert log.head() == head


def test_receipt_verification_fields(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port verify fact", key="vf1", entity="fact:vf")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert out["verified_at"] == NOW
    assert out["verification"]["chain_ok"] is True
    assert out["verification"]["fts_absent"] is True
    assert out["verification"]["canary_absent"] is True
    assert out["targets"] == [tid]
    assert out["held"] == []
    assert out["plaintext_limitation"] is True  # interim (b): log still holds plaintext


def test_ttl_sweep_expires_old_observation(project):
    log = TxLog.open(project)
    _seed(log, text="port stale obs", key="tt1", entity="fact:ttl1", now=OLD)
    _seed(log, text="port fresh obs", key="tt2", entity="fact:ttl2", now=NOW)
    out = ttl_sweep(log, now=NOW)
    assert out["swept"] == 1
    assert _recall_texts(log) == ["port fresh obs"]
    assert ttl_sweep(log, now=NOW)["swept"] == 0


def test_dry_run_with_entity_selector(project):
    log = TxLog.open(project)
    _seed(log, text="port dry fact", key="dr1", entity="fact:dry")
    head = log.head()
    out = forget(log, _forget_req(mode="redact", dry_run=True,
                                  selectors={"entity": "fact:dry"}), now=NOW)
    assert out["affected_datoms"] == 1
    assert log.head() == head
