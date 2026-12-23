"""Commit tests: the wisdom ladder's promotion rules."""

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, commit
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _seed(log, channel, text="SQLite is embedded", source_ref=None, key="seed"):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": f"{key}-{channel}-{text[:6]}",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop",
        "channel": channel,
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim", "v": text}],
    }
    if source_ref:
        req["source_ref"] = source_ref
    receipt = checkpoint(log, req, now=NOW)
    return receipt["accepted"][0]


def _commit(log, target, rung, owner=None):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": f"commit-{target[:12]}-{rung}",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "action": "promote",
        "targets": [target],
        "target_rung": rung,
        "rationale": "test",
    }
    if owner:
        req["owner"] = owner
    return commit(log, req, now=NOW)


def test_untrusted_never_promoted(project):
    log = TxLog.open(project)
    target = _seed(log, "tool_output")
    with pytest.raises(WisdomError) as err:
        _commit(log, target, "belief")
    assert err.value.code == "WISDOM_E_PROMOTION_DENIED"


def test_assistant_needs_corroboration(project):
    log = TxLog.open(project)
    target = _seed(log, "assistant_output")
    with pytest.raises(WisdomError) as err:
        _commit(log, target, "belief")
    assert err.value.code == "WISDOM_E_NEEDS_CORROBORATION"
    _seed(log, "user_message", source_ref="user:statement-1", key="corroborate")
    receipt = _commit(log, target, "belief")
    assert receipt["status"] == "ok"
    assert receipt["committed"][0]["rung"] == "belief"


def test_wisdom_requires_owner(project):
    log = TxLog.open(project)
    target = _seed(log, "user_message")
    with pytest.raises(WisdomError) as err:
        _commit(log, target, "wisdom")
    assert err.value.code == "WISDOM_E_OWNER_REQUIRED"
    receipt = _commit(log, target, "wisdom", owner="user:rajat")
    assert receipt["committed"][0]["rung"] == "wisdom"
