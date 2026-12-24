"""Measurement capture: what the dogfood gate reads (spec section 16, R0)."""

from wisdom.measure import measure
from wisdom.ops import checkpoint, recall
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _seed(log):
    for i in range(3):
        checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"measure-{i}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1.18.35"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": f"fact:{i}", "a": "wisdom.fact.claim",
                              "v": f"memory fact number {i}"}],
        }, now=NOW)


def _recall(log):
    return recall(log, {
        "protocol_version": "0.1", "idempotency_key": "m-q-testfix", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1.18.35"},
        "query": {"text": "memory"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 10},
    }, now=NOW)


def test_recall_records_delivery_audit(project):
    log = TxLog.open(project)
    _seed(log)
    page = _recall(log)
    rows = log.conn.execute("SELECT datom_id, tier, tokens FROM delivery_audit").fetchall()
    assert len(rows) == len(page["items"])
    assert sum(r[2] for r in rows) == page["budget"]["used"]


def test_measure_report(project):
    log = TxLog.open(project)
    _seed(log)
    _recall(log)
    report = measure(log)
    assert report["datoms_by_trust"]["user"] == 3
    assert report["deliveries"] == 3
    assert report["tokens_by_tier"]["on_demand"] > 0
    assert report["log"]["txs"] == 3  # recall is read-only: no log tx
