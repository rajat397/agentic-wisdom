"""WP3 project isolation (C-905): one log binds one project; import is the
only cross-project path."""

import pytest

from wisdom import errors
from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, forget, recall
from wisdom.portability import export_log, import_export
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _env(project, key, **over):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": key,
        "project_id": project,
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
    }
    req.update(over)
    return req


def _seed(log, project, key):
    return checkpoint(log, _env(
        project, key, boundary="stop", channel="user_message",
        observations=[{"e": "fact:canary", "a": "wisdom.fact.claim", "v": "canary-secret-value"}],
    ), now=NOW)


def _recall(log, project, key, **over):
    return recall(log, _env(
        project, key, query={"text": "canary"}, tier="on_demand",
        budget={"max_tokens": 500, "max_items": 10},
    ), now=NOW)


def test_project_isolation_canary(tmp_path):
    log_a = TxLog.open(tmp_path / "a")
    _seed(log_a, "project:a", "iso-seed-a-0001")
    # Same log, wrong project: write, read, and as-of read all refuse.
    with pytest.raises(WisdomError) as err:
        _seed(log_a, "project:b", "iso-seed-b-0001")
    assert err.value.code == errors.PROJECT_NOT_FOUND
    with pytest.raises(WisdomError) as err:
        _recall(log_a, "project:b", "iso-recall-b-001")
    assert err.value.code == errors.PROJECT_NOT_FOUND
    with pytest.raises(WisdomError) as err:
        recall(log_a, _env("project:b", "iso-asof-b-00001", query={"text": "canary"},
                           tier="on_demand", budget={"max_tokens": 500},
                           as_of={"tx_seq": 1}), now=NOW)
    assert err.value.code == errors.PROJECT_NOT_FOUND
    # The refused write left nothing behind.
    assert log_a.conn.execute("SELECT count(*) FROM datom").fetchone()[0] == 1
    # Right project still sees the canary.
    page = _recall(log_a, "project:a", "iso-recall-a-001")
    assert any("canary-secret-value" in item["text"] for item in page["items"])
    log_a.close()

    # A separate project log never contained it.
    log_b = TxLog.open(tmp_path / "b")
    page = _recall(log_b, "project:b", "iso-recall-b-002")
    assert page["items"] == []
    log_b.close()


def test_import_is_only_cross_project_path(tmp_path):
    log_a = TxLog.open(tmp_path / "a")
    _seed(log_a, "project:a", "imp-seed-a-0001")
    out = tmp_path / "export-a"
    export_log(log_a, str(out))
    log_a.close()

    log_b = TxLog.open(tmp_path / "b")
    assert _recall(log_b, "project:b", "imp-before-0001")["items"] == []
    report = import_export(log_b, str(out), role="owner",
                           principal="user:rajat", session="session:import")
    assert report["imported"] >= 1
    page = _recall(log_b, "project:a", "imp-after-00001")
    assert any("canary-secret-value" in item["text"] for item in page["items"])
    log_b.close()
