"""WP13 prep RED tests: conformance runner + interop exchange/differ.

Buildable-in-repo parts only (docs/24 §WP13): the registry lives in
wisdom.conformance (single source, shipped in the wheel), `wisdom
conformance list|verify` exposes it, and interop/ exercises the
A->B exchange with a projection differ. The R3 gate itself (a
non-author implementation passing) is external and stays open.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-25T00:00:00.000000Z"


def _cli(*args, inp=None):
    return subprocess.run([sys.executable, "-m", "wisdom", *args], check=False,
                          input=inp, text=True, capture_output=True)


def test_conformance_registry_single_source():
    """tests/test_conformance.py imports the registry from wisdom.conformance."""
    from wisdom import conformance as pkg
    spec = importlib.util.spec_from_file_location(
        "conf_test_mod", ROOT / "tests" / "test_conformance.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.SHIPPED is pkg.SHIPPED
    assert mod.PARTIAL is pkg.PARTIAL
    assert mod.DEFERRED is pkg.DEFERRED
    assert mod.CLASSES is pkg.CLASSES


def test_conformance_list_cli():
    r = _cli("conformance", "list")
    assert r.returncode == 0, r.stdout + r.stderr
    doc = json.loads(r.stdout)
    assert doc["shipped"]["C-102"] == "test_chain_detects_tamper"
    assert doc["deferred"]["C-803"] == "WP13"
    assert set(doc["classes"]) == {"core", "profile", "extended", "wire"}


def test_conformance_verify_ok_and_detects_gap(tmp_path):
    r = _cli("conformance", "verify", "--root", str(ROOT))
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["problems"] == []

    # Tampered root: spec section 15 missing a mapped C-ID still present
    # in the registry -> verify must fail naming the discrepancy.
    spec_src = (ROOT / "docs" / "09-protocol-spec.md").read_text()
    fake = tmp_path / "fake"
    (fake / "docs").mkdir(parents=True)
    (fake / "tests").mkdir()
    (fake / "docs" / "09-protocol-spec.md").write_text(
        spec_src.replace("**C-102**", "**C-999**", 1))
    r = _cli("conformance", "verify", "--root", str(fake))
    assert r.returncode == 1
    problems = json.loads(r.stdout)["problems"]
    assert problems and any("C-999" in p or "C-102" in p for p in problems)


def _load_differ():
    spec = importlib.util.spec_from_file_location(
        "interop_differ", ROOT / "interop" / "differ.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_interop_exchange_equal_then_differ_detects(project, tmp_path):
    from wisdom.bench.metrics import load_scenario_jsonl
    from wisdom.bench import run_scenario
    from wisdom.ops import checkpoint
    from wisdom.portability import export_log, import_export
    from wisdom.txlog import TxLog

    differ = _load_differ()
    fixture = ROOT / "interop" / "fixtures" / "exchange.jsonl"
    scenario = load_scenario_jsonl(fixture)
    a_dir, b_dir = project / "a", project / "b"
    run_scenario(scenario, a_dir, now=NOW)
    log_a = TxLog.open(a_dir)
    out = tmp_path / "exp"
    export_log(log_a, str(out))
    log_a.close()
    log_b = TxLog.open(b_dir)
    import_export(log_b, str(out), role="owner", principal="user:demo",
                  session="session:import")
    log_b.close()

    result = differ.differ(a_dir, b_dir)
    assert result["equal"] is True, result

    # Reverse leg (C-803 both ways): export B, import into C, compare B==C.
    c_dir = project / "c"
    log_b = TxLog.open(b_dir)
    out_b = tmp_path / "exp-b"
    export_log(log_b, str(out_b))
    log_b.close()
    log_c = TxLog.open(c_dir)
    import_export(log_c, str(out_b), role="owner", principal="user:demo",
                  session="session:import2")
    log_c.close()
    assert differ.differ(b_dir, c_dir)["equal"] is True

    # Tamper B with an extra fact: projections must now differ naming it.
    log_b = TxLog.open(b_dir)
    checkpoint(log_b, {
        "protocol_version": "0.1", "idempotency_key": "interop-tamper1",
        "project_id": "project:bench", "session_id": "session:b",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:extra", "a": "wisdom.fact.claim",
                          "v": "only in b"}],
    }, now=NOW)
    log_b.close()
    result2 = differ.differ(a_dir, b_dir)
    assert result2["equal"] is False
    assert result2["only_b"], result2


def test_differ_missing_paths_fail_closed_create_nothing(tmp_path):
    """Missing projects: fail closed, create nothing (R12 F1)."""
    differ = _load_differ()
    a, b = tmp_path / "nope-a", tmp_path / "nope-b"
    result = differ.differ(a, b)
    assert result["equal"] is False
    assert result.get("error")
    assert not a.exists() and not b.exists()
    r = subprocess.run([sys.executable, str(ROOT / "interop" / "differ.py"),
                        str(a), str(b)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert not a.exists() and not b.exists()


def test_differ_does_not_mutate_existing(project):
    """Differ opens copies: existing db bytes unchanged (R12 F1)."""
    import hashlib

    from wisdom.bench.metrics import load_scenario_jsonl
    from wisdom.bench import run_scenario

    differ = _load_differ()
    a_dir = project / "a"
    run_scenario(load_scenario_jsonl(
        ROOT / "interop" / "fixtures" / "exchange.jsonl"), a_dir, now=NOW)
    db = a_dir / ".wisdom" / "wisdom.db"
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    result = differ.differ(a_dir, a_dir)
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert result["equal"] is True
    assert before == after


def test_differ_corrupt_db_fails_closed(project, tmp_path):
    differ = _load_differ()
    bad = tmp_path / "bad"
    (bad / ".wisdom").mkdir(parents=True)
    (bad / ".wisdom" / "wisdom.db").write_bytes(b"not sqlite at all")
    result = differ.differ(project, bad)
    assert result["equal"] is False


def test_verify_missing_docs_and_bad_utf8(tmp_path):
    """Verify never tracebacks on malformed roots (R12 F4)."""
    empty = tmp_path / "empty"
    empty.mkdir()
    r = _cli("conformance", "verify", "--root", str(empty))
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["problems"]

    badroot = tmp_path / "badroot"
    (badroot / "docs").mkdir(parents=True)
    (badroot / "tests").mkdir()
    (badroot / "docs" / "09-protocol-spec.md").write_text(
        (ROOT / "docs" / "09-protocol-spec.md").read_text())
    (badroot / "tests" / "test_bad.py").write_bytes(b"\xff\xfe invalid")
    r = _cli("conformance", "verify", "--root", str(badroot))
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    problems = json.loads(r.stdout)["problems"]
    assert any("unreadable" in p for p in problems), problems
