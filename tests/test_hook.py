"""Hook command tests: inject once per session, checkpoint at boundaries, fail open."""

import json
import subprocess
import sys

from wisdom.ops import checkpoint
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _run(event, doc):
    return subprocess.run(
        [sys.executable, "-m", "wisdom", "hook", "claude", event],
        input=json.dumps(doc), text=True, capture_output=True,
    )


def _seed(project):
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "hook-seed",
        "project_id": "project:test", "session_id": "seed",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim",
                          "v": "memory paging keeps the context small"}],
    }, now=NOW)
    return log


def test_prompt_submit_injects_brief_once(project):
    log = _seed(project)
    doc = {"cwd": str(project), "session_id": "s1", "prompt": "memory"}
    first = _run("UserPromptSubmit", doc)
    assert first.returncode == 0
    assert "memory paging keeps the context small" in first.stdout
    second = _run("UserPromptSubmit", doc)
    assert second.stdout == ""  # one brief per session


def test_stop_checkpoints_and_prints_nothing(project):
    log = _seed(project)
    before = log.conn.execute("SELECT count(*) FROM tx").fetchone()[0]
    r = _run("Stop", {"cwd": str(project), "session_id": "s1"})
    assert r.returncode == 0 and r.stdout == ""
    after = log.conn.execute("SELECT count(*) FROM tx").fetchone()[0]
    assert after == before + 1


def test_not_opted_in_does_nothing(project):
    r = _run("UserPromptSubmit", {"cwd": str(project), "session_id": "s1", "prompt": "memory"})
    assert r.returncode == 0 and r.stdout == ""
    assert not (project / ".wisdom").exists()
