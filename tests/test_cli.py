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
        "idempotency_key": "cli-1-testfix",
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
        "idempotency_key": "cli-2-testfix",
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


def _portable_project(tmp_path):
    """Seed A, export, import into B; return (B dir, imported datom id)."""
    from wisdom.ops import checkpoint
    from wisdom.portability import export_log, import_export
    from wisdom.txlog import TxLog

    src = TxLog.open(tmp_path / "a")
    receipt = checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp0-seed",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim", "v": "SQLite is embedded"}],
    })
    fact_id = receipt["accepted"][0]
    out = tmp_path / "exp"
    export_log(src, out)
    dst = TxLog.open(tmp_path / "b")
    import_export(dst, out, role="owner", principal="user:rajat", session="s2")
    return tmp_path / "b", fact_id


def test_cli_endorse_multi_target_then_subset(tmp_path):
    bdir, fact_id = _portable_project(tmp_path)
    r1 = run_cli(["endorse", "--project", str(bdir), "--role", "owner",
                  "--principal", "user:rajat", "--datom", fact_id])
    assert r1.returncode == 0, r1.stderr
    # Superset repeat must not collide on the old first-target-only key.
    r2 = run_cli(["endorse", "--project", str(bdir), "--role", "owner",
                  "--principal", "user:rajat", "--datom", fact_id, "--datom", fact_id])
    assert r2.returncode == 0, r2.stderr


def test_cli_endorse_defaults(tmp_path):
    bdir, fact_id = _portable_project(tmp_path)
    no_role = run_cli(["endorse", "--project", str(bdir),
                       "--principal", "user:rajat", "--datom", fact_id])
    assert no_role.returncode == 3
    with_role = run_cli(["endorse", "--project", str(bdir), "--role", "owner",
                         "--principal", "user:rajat", "--datom", fact_id])
    assert with_role.returncode == 0, with_role.stderr


def test_import_hint_includes_role_owner(tmp_path):
    from wisdom.ops import recall
    from wisdom.portability import export_log, import_export
    from wisdom.txlog import TxLog

    src = TxLog.open(tmp_path / "a")
    checkpoint_req = {
        "protocol_version": "0.1", "idempotency_key": "hint-seed",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim", "v": "SQLite is embedded"}],
    }
    from wisdom.ops import checkpoint

    checkpoint(src, checkpoint_req)
    out = tmp_path / "exp"
    export_log(src, out)
    dst = TxLog.open(tmp_path / "b")
    report = import_export(dst, out, role="owner", principal="user:rajat", session="s2")
    assert "--role owner" in report["endorse_hint"]


def test_exit_code_table_matches_appendix_b():
    import re
    from pathlib import Path

    from wisdom.cli import _EXIT_CODES

    spec = Path(__file__).resolve().parents[1] / "docs" / "09-protocol-spec.md"
    rows = re.findall(r"\| `(WISDOM_E_[A-Z_]+)` \| (?:yes|no) \| (\d) \|", spec.read_text())
    assert len(rows) == 24, rows
    for code, exit_code in rows:
        assert _EXIT_CODES.get(code) == int(exit_code), code


def _commit_req(targets, key="cli-commit-001"):
    return {
        "protocol_version": "0.1", "idempotency_key": key,
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": targets, "target_rung": "belief",
        "rationale": "exit-code pin",
    }


def test_cli_denied_receipt_exit_3(project):
    """Denied commit receipt (no raise) exits 3, not 0 (R139 F2)."""
    assert run_cli(["init", "--project", str(project)]).returncode == 0
    _req = _checkpoint_request()
    _req["channel"] = "tool_output"
    r = run_cli(["checkpoint", "--project", str(project),
                 "--session", "session:test", "--json"],
                json.dumps(_req))
    assert r.returncode == 0, r.stderr
    tid = json.loads(r.stdout)["accepted"][0]
    r2 = run_cli(["commit", "--project", str(project),
                  "--session", "session:test", "--json"],
                 json.dumps(_commit_req([tid])))
    assert json.loads(r2.stdout)["status"] == "denied"
    assert r2.returncode == 3


def test_cli_partial_receipt_exit_5(project):
    """Partial commit receipt exits 5 (R139 F2)."""
    assert run_cli(["init", "--project", str(project)]).returncode == 0

    def _cp(idem, harness_id, entity, value):
        req = _checkpoint_request()
        req["idempotency_key"] = idem
        req["harness"] = {"id": harness_id, "version": "1"}
        req["observations"] = [
            {"e": entity, "a": "wisdom.fact.claim", "v": value}]
        out = run_cli(["checkpoint", "--project", str(project),
                       "--session", "session:test", "--json"],
                      json.dumps(req))
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)["accepted"][0]

    t1 = _cp("cli-p1-xxxxxx", "cli-a", "fact:p", "shared value")
    r = run_cli(["commit", "--project", str(project),
                 "--session", "session:test", "--json"],
                json.dumps(_commit_req([t1, "datom:bogus"],
                                       key="cli-commit-002")))
    assert json.loads(r.stdout)["status"] == "partial"
    assert r.returncode == 5


def test_cli_forget_partial_receipt_exit_5(project):
    """Forget partial receipt (not shreddable) exits 5 (R140 F3)."""
    from wisdom.txlog import TxLog

    assert run_cli(["init", "--project", str(project)]).returncode == 0
    r = run_cli(["checkpoint", "--project", str(project),
                 "--session", "session:test", "--json"],
                json.dumps(_checkpoint_request()))
    assert r.returncode == 0, r.stderr
    tid = json.loads(r.stdout)["accepted"][0]
    _log = TxLog.open(project)
    _log.destroy_key(tid)
    _log.close()
    req = {
        "protocol_version": "0.1", "idempotency_key": "cli-fgt-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "shred", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [tid]},
    }
    r2 = run_cli(["forget", "--project", str(project),
                  "--session", "session:test", "--json"],
                 json.dumps(req))
    assert json.loads(r2.stdout)["status"] == "partial"
    assert r2.returncode == 5


def test_cli_verify_exit_codes(project, tmp_path):
    """CLI verify: clean export rc0, tampered export rc2 (R226 F6)."""
    import hashlib

    from wisdom.ops import checkpoint
    from wisdom.portability import export_log
    from wisdom.txlog import TxLog

    log = TxLog.open(project)
    _h = hashlib.sha256(b"cli-verify-blob").hexdigest()
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "cli-verify-seed-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:cvfy", "a": "wisdom.fact.claim",
                          "v": "cli verify fact"}],
    }, now="2026-12-23T00:00:00.000000Z")
    _bdir = project / ".wisdom" / "blobs" / "sha256"
    _bdir.mkdir(parents=True, exist_ok=True)
    (_bdir / _h).write_bytes(b"cli-verify-blob")
    _out = tmp_path / "exp"
    export_log(log, _out)
    log.close()
    assert run_cli(["verify", str(_out)]).returncode == 0
    (_out / "blobs" / "sha256" / _h).write_bytes(b"tampered")
    assert run_cli(["verify", str(_out)]).returncode == 2
