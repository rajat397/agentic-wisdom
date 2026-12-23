"""CLI contract tests: JSON on stdin, one JSON document on stdout, exit codes."""

import json
import subprocess
import sys


def run_cli(args, stdin=""):
    return subprocess.run(
        [sys.executable, "-m", "wisdom", *args],
        input=stdin, text=True, capture_output=True,
    )


def _checkpoint_request():
    return {
        "protocol_version": "0.1",
        "idempotency_key": "cli-1",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop",
        "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim", "v": "SQLite is embedded"}],
    }


def _recall_request():
    return {
        "protocol_version": "0.1",
        "idempotency_key": "cli-2",
        "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "query": {"text": "SQLite"},
        "tier": "on_demand",
        "budget": {"max_tokens": 500, "max_items": 10},
    }


def test_cli_json_roundtrip(project):
    assert run_cli(["init", "--project", str(project)]).returncode == 0
    r = run_cli(["checkpoint", "--project", str(project), "--session", "session:test", "--json"],
                json.dumps(_checkpoint_request()))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["status"] == "ok"
    r2 = run_cli(["recall", "--project", str(project), "--session", "session:test", "--json"],
                 json.dumps(_recall_request()))
    assert r2.returncode == 0, r2.stderr
    page = json.loads(r2.stdout)
    assert page["items"] and page["items"][0]["text"] == "SQLite is embedded"


def test_cli_invalid_request_exits_2(project):
    run_cli(["init", "--project", str(project)])
    r = run_cli(["checkpoint", "--project", str(project), "--json"], "{}")
    assert r.returncode == 2
    assert json.loads(r.stdout)["error"]["code"] == "WISDOM_E_INVALID_REQUEST"


def test_cli_trust_escalation_exits_3(project):
    run_cli(["init", "--project", str(project)])
    req = _checkpoint_request()
    req["channel"] = "tool_output"
    req["observations"][0]["trust"] = "user"
    r = run_cli(["checkpoint", "--project", str(project), "--json"], json.dumps(req))
    assert r.returncode == 3
    assert json.loads(r.stdout)["error"]["code"] == "WISDOM_E_TRUST_ESCALATION"
