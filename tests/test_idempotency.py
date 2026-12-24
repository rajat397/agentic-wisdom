"""Idempotency tests: a replay returns the same receipt, never a new tx."""

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import checkpoint
from wisdom.txlog import TxLog


def _request(text="SQLite is embedded", key="idem-1-testfix"):
    return {
        "protocol_version": "0.1", "idempotency_key": key,
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim", "v": text}],
    }


def test_idempotent_replay(project):
    log = TxLog.open(project)
    first = checkpoint(log, _request())
    head = log.head()
    second = checkpoint(log, _request())
    assert second == first
    assert log.head() == head


def test_idempotency_mismatch(project):
    log = TxLog.open(project)
    checkpoint(log, _request())
    with pytest.raises(WisdomError) as err:
        checkpoint(log, _request(text="a different claim"))
    assert err.value.code == "WISDOM_E_IDEMPOTENCY_MISMATCH"


def test_receipt_survives_restart(project):
    log = TxLog.open(project)
    first = checkpoint(log, _request())
    log.close()
    reopened = TxLog.open(project)
    assert checkpoint(reopened, _request()) == first
