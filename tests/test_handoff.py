"""Handoff tests: the artifact that survives a context boundary."""

import json

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import handoff
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"
SIX = ("task", "state", "decisions", "evidence", "next_move", "open_questions")


def _request(**over):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": "handoff-1",
        "project_id": "project:test",
        "session_id": "session:parent",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "parent_session": "session:parent",
        "child": {"agent_role": "general"},
        "task": "continue the R0 slice",
        "state": {"current_task": "handoff op"},
        "decisions": ["log wins over index"],
        "evidence": ["tests pass"],
        "next_move": "write the adapter test",
        "open_questions": ["token unit?"],
        "budget": {"max_tokens": 1500},
    }
    req.update(over)
    return req


def test_handoff_six_fields(project):
    log = TxLog.open(project)
    result = handoff(log, _request(), now=NOW)
    assert set(result["fields"]) == set(SIX)
    assert result["artifact_ref"].startswith("blob:sha256:")
    assert (log.project_dir / ".wisdom" / "blobs" / "sha256" /
            result["artifact_ref"].split(":")[-1]).exists()
    # Delivered state is always caution, never rely.
    assert result["fields"]["state"]["authority"] == "caution"
    assert result["fields"]["open_questions"]["authority"] == "caution"


def test_handoff_budget_too_small(project):
    log = TxLog.open(project)
    with pytest.raises(WisdomError) as err:
        handoff(log, _request(budget={"max_tokens": 32}), now=NOW)
    assert err.value.code == "WISDOM_E_BUDGET_TOO_SMALL"


def test_handoff_budget_below_schema_floor(project):
    """max_tokens=31 rejected at schema floor, not BUDGET_TOO_SMALL
    (R212 F1). Deleting ops.py:182 floor -> WISDOM_E_BUDGET_TOO_SMALL."""
    log = TxLog.open(project)
    with pytest.raises(WisdomError) as err:
        handoff(log, _request(budget={"max_tokens": 31}), now=NOW)
    assert err.value.code == "WISDOM_E_INVALID_BUDGET"
    log.close()


def test_handoff_budget_max_items_zero(project):
    """max_items=0 rejected at schema floor (R212 F1).

    Deleting ops.py:185-186 floor -> handoff succeeds silently."""
    log = TxLog.open(project)
    with pytest.raises(WisdomError) as err:
        handoff(log, _request(budget={"max_tokens": 2000, "max_items": 0}),
                now=NOW)
    assert err.value.code == "WISDOM_E_INVALID_BUDGET"
    log.close()


def test_handoff_budget_type_legs(project):
    """Mistyped/missing budget legs reject INVALID_BUDGET (R213 F1).

    Non-dict, str/float/bool max_tokens/max_items, and present-but-
    missing max_tokens (schema-required key; default applies only
    when budget is absent entirely)."""
    for _tag, _budget in (
            ("nondict", 123),
            ("tokstr", {"max_tokens": "x"}),
            ("tokfloat", {"max_tokens": 2000.0}),
            ("itemsstr", {"max_tokens": 2000, "max_items": "x"}),
            ("itemsfloat", {"max_tokens": 2000, "max_items": 2.0}),
            ("itemsbool", {"max_tokens": 2000, "max_items": True}),
            ("missingtok", {}),
            ("missingtokitems", {"max_items": 2})):
        _log = TxLog.open(project / _tag)
        with pytest.raises(WisdomError) as err:
            handoff(_log, _request(budget=_budget), now=NOW)
        assert err.value.code == "WISDOM_E_INVALID_BUDGET", _tag
        _log.close()
