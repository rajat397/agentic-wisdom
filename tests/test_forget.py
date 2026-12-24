"""Forget tests: redaction is first-class, auditable and idempotent."""

from wisdom.ops import checkpoint, forget
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _seed(log):
    receipt = checkpoint(log, {
        "protocol_version": "0.1",
        "idempotency_key": "forget-seed",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop",
        "channel": "user_message",
        "observations": [{"e": "fact:secret", "a": "wisdom.fact.claim",
                          "v": "the deploy key lives in vault"}],
    }, now=NOW)
    return receipt["accepted"][0]


def _request(target):
    return {
        "protocol_version": "0.1",
        "idempotency_key": "forget-1",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "mode": "redact",
        "selectors": {"datom_ids": [target]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }


def test_forget_redact_purges_fts(project):
    log = TxLog.open(project)
    target = _seed(log)
    before = log.conn.execute("SELECT count(*) FROM fts_doc").fetchone()[0]
    receipt = forget(log, _request(target), now=NOW)
    after = log.conn.execute("SELECT count(*) FROM fts_doc").fetchone()[0]
    assert after == before - 1
    assert receipt["affected_datoms"] == 1
    tomb = log.conn.execute(
        "SELECT id, v_json FROM datom WHERE op='redact'").fetchone()
    import json as _json
    assert log.plain_v(_json.loads(tomb[1]), tomb[0])["original_id"] == target


def test_forget_idempotent(project):
    log = TxLog.open(project)
    target = _seed(log)
    first = forget(log, _request(target), now=NOW)
    head = log.head()
    second = forget(log, _request(target), now=NOW)
    assert second["redaction_ids"] == first["redaction_ids"]
    assert log.head() == head  # no new transaction
