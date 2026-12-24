"""Operation-level tests: validation, trust derivation, receipts."""

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import checkpoint
from wisdom.txlog import TxLog


def request(**overrides):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": "key-1-testfix",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop",
        "channel": "user_message",
        "observations": [
            {"e": "fact:demo", "a": "wisdom.fact.claim", "v": "SQLite is embedded"}
        ],
    }
    req.update(overrides)
    return req


def test_provenance_required(project):
    log = TxLog.open(project)
    head = log.head()
    req = request()
    del req["channel"]  # the plane cannot build provenance without it
    with pytest.raises(WisdomError) as err:
        checkpoint(log, req)
    assert err.value.code == "WISDOM_E_INVALID_REQUEST"
    assert log.head() == head


def test_checkpoint_trust_ceiling(project):
    log = TxLog.open(project)
    req = request(
        channel="tool_output",
        observations=[{"e": "fact:demo", "a": "wisdom.fact.claim", "v": "x", "trust": "user"}],
    )
    with pytest.raises(WisdomError) as err:
        checkpoint(log, req)
    assert err.value.code == "WISDOM_E_TRUST_ESCALATION"
    assert log.head() == "GENESIS"


def test_unknown_channel_fails_closed(project):
    log = TxLog.open(project)
    checkpoint(log, request(channel="weird_new_channel"))
    (trust,) = log.conn.execute("SELECT trust FROM datom").fetchone()
    assert trust == "untrusted"
