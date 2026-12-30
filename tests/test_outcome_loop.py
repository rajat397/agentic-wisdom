"""WP9 RED tests: outcome loop (audit v2, assignment≠exposure, linkage, §20.3)."""
import pytest

from wisdom.errors import INVALID_REQUEST, WisdomError
from wisdom.measure import measure
from wisdom.ops import (
    checkpoint,
    commit,
    forget,
    recall,
    record_exposure,
    record_outcome,
)
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _seed(log, text="port outcome fact", key="oc1", entity="fact:oc",
          channel="user_message", session="session:test"):
    return checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp9-seed-{key}",
        "project_id": "project:test", "session_id": session,
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": channel,
        "observations": [{"e": entity, "a": "wisdom.fact.claim", "v": text}],
    }, now=NOW)["accepted"][0]


def _recall_req(**over):
    req = {
        "protocol_version": "0.1", "idempotency_key": "wp9-recall-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "port"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }
    req.update(over)
    return req


def _audit(log):
    return log.conn.execute(
        "SELECT datom_id, exposed, decision_id, outcome, verdict, page_id"
        " FROM delivery_audit ORDER BY id").fetchall()


def test_assignment_vs_exposure_distinguished(project):
    log = TxLog.open(project)
    [_seed(log, text=f"port fact {i}", key=f"as{i}", entity=f"fact:as{i}")
     for i in range(3)]
    page = recall(log, _recall_req(budget={"max_tokens": 2000, "max_items": 2}),
                  now=NOW)
    assert len(page["items"]) == 2
    rows = _audit(log)
    assert len(rows) == 2 and all(r[1] == 0 for r in rows)  # assigned, not exposed
    out = record_exposure(log, "session:test", [rows[0][0]])
    assert out["exposed"] == 1
    rows = _audit(log)
    assert rows[0][1] == 1 and rows[1][1] == 0


def test_outcome_links_delivered_ids_and_orphan_rejected(project):
    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    decision_id = receipt["committed"][0]["datom_id"]
    record_exposure(log, "session:test", [tid])  # outcome requires exposure (16.1)
    out = record_outcome(log, "session:test", [tid], decision_id, "changed")
    assert out["updated"] == 1
    rows = _audit(log)
    assert rows[0][2] == decision_id and rows[0][3] == "changed"
    # Orphan: datom never delivered in this session.
    other = _seed(log, text="port orphan fact", key="orph", entity="fact:orph")
    with pytest.raises(WisdomError) as err:
        record_outcome(log, "session:test", [other], decision_id, "changed")
    assert err.value.code == INVALID_REQUEST


def test_deny_verdict_deliveries_not_exposed(project):
    log = TxLog.open(project)
    a = _seed(log, text="port conflict alpha", key="dn1", entity="fact:dn")
    _seed(log, text="port conflict beta", key="dn2", entity="fact:dn")
    page = recall(log, _recall_req(), now=NOW)
    assert all(i["authority"]["verdict"] == "deny" for i in page["items"])
    record_exposure(log, "session:test", [a])
    rows = _audit(log)
    assert rows and all(r[1] == 0 for r in rows)  # deny rows never exposed


def test_measure_section_20_3_counters(project):
    log = TxLog.open(project)
    tid = _seed(log)
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-002",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    recall(log, _recall_req(), now=NOW)
    record_exposure(log, "session:test", [tid])
    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-forget-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "selectors": {"datom_ids": [tid]},
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    log.acquire_lease("measurer", ttl_seconds=3600)
    m = measure(log)
    assert m["datoms_by_op"].get("assert", 0) >= 1
    assert m["pages_by_tier"].get("on_demand", 0) >= 1
    assert m["tokens_exposed_by_tier"].get("on_demand", 0) > 0
    assert m["stale_returns"] == 0
    assert m["lease_acquisitions"] >= 1
    assert m["index_lag_tx"] == 0
    assert "budget_drops" in m["unavailable"]
    assert "verdicts_by_reason" in m


def test_hook_injection_marks_exposure(project):
    from wisdom.hook import handle
    log = TxLog.open(project)
    tid = _seed(log)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-seed-rung1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:oc", "a": "wisdom.rung", "v": "wisdom"}],
    }, now=NOW)
    log.close()
    out = handle("opencode", "UserPromptSubmit",
                 {"cwd": str(project), "session_id": "session:test",
                  "prompt": "port"}, now=NOW)
    assert "port outcome fact" in out
    log2 = TxLog.open(project)
    rows = log2.conn.execute(
        "SELECT exposed FROM delivery_audit WHERE datom_id = ?", (tid,)).fetchall()
    assert rows and all(r[0] == 1 for r in rows)


def test_outcome_mixed_orphan_is_atomic(project):
    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-003",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc2", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    decision_id = receipt["committed"][0]["datom_id"]
    with pytest.raises(WisdomError):
        record_outcome(log, "session:test",
                       [tid, "sha256:" + "0" * 64], decision_id, "changed")
    rows = _audit(log)
    assert rows[0][2] is None and rows[0][3] is None  # nothing written
    # connection still usable after the rejection (no dangling tx)
    record_exposure(log, "session:test", [tid])
    out = record_outcome(log, "session:test", [tid], decision_id, "changed")
    assert out["updated"] == 1
    # overwrite of a recorded outcome is rejected
    with pytest.raises(WisdomError):
        record_outcome(log, "session:test", [tid], decision_id, "unchanged")


def test_outcome_requires_exposed_and_decision_type(project):
    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-004",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc3", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    decision_id = receipt["committed"][0]["datom_id"]
    with pytest.raises(WisdomError):
        record_outcome(log, "session:test", [tid], decision_id, "changed")  # not exposed yet
    record_exposure(log, "session:test", [tid])
    with pytest.raises(WisdomError):
        record_outcome(log, "session:test", [tid], tid, "changed")  # not a decision datom


def test_measure_decision_counters(project):
    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    record_exposure(log, "session:test", [tid])
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-005",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc4", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    record_outcome(log, "session:test", [tid],
                   receipt["committed"][0]["datom_id"], "changed")
    m = measure(log)
    assert m["assigned_total"] >= 1
    assert m["exposed_total"] >= 1
    assert m["decisions_linked"] >= 1
    assert m["decision_changed"] >= 1
    assert "decision_outcomes" not in m["unavailable"]


def test_outcome_cross_session_rejected(project):
    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    record_exposure(log, "session:test", [tid])
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-006",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc5", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    with pytest.raises(WisdomError):
        record_outcome(log, "session:other", [tid],
                       receipt["committed"][0]["datom_id"], "changed")


def test_measure_shredded_rung_no_crash(project):
    log = TxLog.open(project)
    tid = _seed(log)
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-007",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    (rid,) = log.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.rung'").fetchone()
    from wisdom.ops import forget as _forget
    _forget(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-forget-007",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "shred", "reason_code": "user_request",
        "selectors": {"datom_ids": [rid]},
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    m = measure(log)
    assert isinstance(m["rungs"], dict)


def test_record_exposure_duplicate_ids_count_once(project):
    """Duplicate ids in one call count once (R131 F2)."""
    log = TxLog.open(project)
    _seed(log)
    recall(log, _recall_req(), now=NOW)
    rows = _audit(log)
    assert len(rows) == 1
    out = record_exposure(log, "session:test", [rows[0][0], rows[0][0]])
    assert out["exposed"] == 1
    log.close()


def test_record_exposure_blob_deny_verdict_not_exposed(project):
    """BLOB-converted deny verdict still denies exposure (R143 F1)."""
    log = TxLog.open(project)
    a = _seed(log, text="port conflict alpha", key="bd1", entity="fact:bd")
    _seed(log, text="port conflict beta", key="bd2", entity="fact:bd")
    recall(log, _recall_req(), now=NOW)
    log.conn.execute(
        "UPDATE delivery_audit SET verdict=CAST(verdict AS BLOB)"
        " WHERE datom_id=?", (a,))
    log.conn.commit()
    out = record_exposure(log, "session:test", [a])
    assert out["exposed"] == 0
    log.close()


def test_w1_blob_session_id_counts_once(project):
    """BLOB-converted same-session row does not fake W1 (R143 F2)."""
    from wisdom.ops import commit as _commit

    log = TxLog.open(project)
    tid = _seed(log, text="port w1 fact", key="w1b", entity="fact:w1")
    recall(log, _recall_req(), now=NOW)
    _r2 = _recall_req()
    _r2["idempotency_key"] = "wp9-recall-0002"
    recall(log, _r2, now=NOW)
    _row = log.conn.execute(
        "SELECT id FROM delivery_audit WHERE datom_id=? ORDER BY id LIMIT 1",
        (tid,)).fetchone()
    log.conn.execute(
        "UPDATE delivery_audit SET session_id=CAST(session_id AS BLOB)"
        " WHERE id=?", (_row[0],))
    log.conn.commit()
    receipt = _commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-w1blob-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "wisdom",
        "owner": "user:rajat", "rationale": "w1 pin"}, now=NOW)
    assert receipt["status"] == "denied"
    assert "2 sessions" in receipt["denied"][0]["reason"]
    log.close()


def test_record_outcome_blob_exposed_counts(project):
    """BLOB-converted exposed still gates outcome + measure (R144 F1)."""
    from wisdom.measure import measure

    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    decision_id = receipt["committed"][0]["datom_id"]
    record_exposure(log, "session:test", [tid])
    log.conn.execute(
        "UPDATE delivery_audit SET exposed=CAST(exposed AS BLOB)")
    log.conn.commit()
    _m = measure(log)
    assert _m["exposed_total"] == 1
    _tok = log.conn.execute(
        "SELECT sum(tokens) FROM delivery_audit").fetchone()[0]
    assert sum(_m["tokens_exposed_by_tier"].values()) == _tok
    out = record_outcome(log, "session:test", [tid], decision_id, "changed")
    assert out["updated"] == 1
    log.close()


def test_record_outcome_blob_session_datom_counts(project):
    """BLOB session/datom ids still link outcome (R145 F2b)."""
    log = TxLog.open(project)
    tid = _seed(log)
    recall(log, _recall_req(), now=NOW)
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp9-commit-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "record_decision",
        "targets": [{"e": "decision:oc", "a": "wisdom.fact.claim", "v": "use 8443"}],
        "rationale": "outcome test",
    }, now=NOW)
    decision_id = receipt["committed"][0]["datom_id"]
    record_exposure(log, "session:test", [tid])
    log.conn.execute(
        "UPDATE delivery_audit SET session_id=CAST(session_id AS BLOB),"
        " datom_id=CAST(datom_id AS BLOB)")
    log.conn.commit()
    out = record_outcome(log, "session:test", [tid], decision_id, "changed")
    assert out["updated"] == 1
    log.close()


def test_measure_verdicts_by_reason_exact(project):
    """verdicts_by_reason exact counter incl. split + empty-skip (R231 F6)."""
    log = TxLog.open(project)
    _cols = ("datom_id", "session_id", "tier", "tokens", "tx_head",
             "delivered_at", "exposed", "decision_id", "outcome",
             "page_id", "verdict", "reason_codes", "freshness_state")
    for _did, _verdict, _codes in (
            ("d-rely", "rely", ""),
            ("d-stale", "caution", "stale"),
            ("d-multi", "caution", "stale,expired"),
            ("d-null", "caution", None)):
        log.conn.execute(
            f"INSERT INTO delivery_audit ({', '.join(_cols)})"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_did, "s1", "on_demand", 10, "h", "2026-01-01T00:00:00Z",
             1, None, None, None, _verdict, _codes, "fresh"))
    log.conn.commit()
    m = measure(log)
    assert dict(m["verdicts_by_reason"]) == {"stale": 2, "expired": 1}
    log.close()


def test_measure_stale_returns_expired_member(project):
    """stale_returns counts expired-exposed rows too (R240 F8)."""
    log = TxLog.open(project)
    for _did, _fresh in (("d-exp", "expired"), ("d-stale2", "stale")):
        log.conn.execute(
            "INSERT INTO delivery_audit (datom_id, session_id, tier,"
            " tokens, tx_head, delivered_at, exposed, verdict,"
            " reason_codes, freshness_state)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (_did, "s1", "on_demand", 10, "h", "2026-01-01T00:00:00Z",
             1, "caution", "x", _fresh))
    log.conn.commit()
    assert measure(log)["stale_returns"] == 2
    log.close()
