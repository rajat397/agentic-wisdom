"""WP12 RED tests: distribution prep (docs/24 §WP12).

server.json must be valid MCP-registry shape bound to this package;
one-command opencode install must work from an installed wheel (not
only a dev checkout), be reversible, and leave the harness untouched.
"""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-25T00:00:00.000000Z"


def _cli(*args, inp=None, env=None, cwd=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, "-m", "wisdom", *args], check=False,
                          input=inp, text=True, capture_output=True,
                          env=e, cwd=cwd)


def _pyproject_version():
    import re
    text = (ROOT / "pyproject.toml").read_text()
    return re.search(r'^version = "([^"]+)"', text, re.M).group(1)


def test_server_json_valid():
    doc = json.loads((ROOT / "server.json").read_text())
    assert doc["name"] == "io.github.rajat397/agentic-wisdom"
    assert 1 <= len(doc["description"]) <= 100
    assert doc["repository"]["url"] == "https://github.com/rajat397/agentic-wisdom"
    assert doc["repository"]["source"] == "github"
    (pkg,) = doc["packages"]
    assert pkg["registryType"] == "pypi"
    assert pkg["identifier"] == "wisdom"
    assert pkg["version"] == _pyproject_version()
    assert pkg["transport"]["type"] == "stdio"


def test_contributing_and_awesome_seed():
    contrib = (ROOT / "CONTRIBUTING.md").read_text()
    assert "pytest" in contrib
    assert "docs/09" in contrib
    awesome = (ROOT / "awesome-wisdom" / "README.md").read_text()
    assert awesome.startswith("# Awesome Wisdom")
    assert "https://github.com/rajat397/agentic-wisdom" in awesome
    assert "## Contents" in awesome


def test_inpackage_adapter_copy_matches_repo_source():
    shipped = ROOT / "wisdom" / "adapters" / "wisdom-opencode.ts"
    source = ROOT / "adapters" / "opencode" / "wisdom-opencode.ts"
    assert shipped.exists()
    assert shipped.read_bytes() == source.read_bytes()


def test_adapter_readme_documents_one_command():
    text = (ROOT / "adapters" / "opencode" / "README.md").read_text()
    assert "wisdom adapter install opencode" in text
    assert "wisdom adapter remove opencode" in text


def test_one_command_install_opencode_reversible(project, tmp_path):
    home = tmp_path / "home"
    cfg = home / ".config" / "opencode"
    cfg.mkdir(parents=True)
    sentinel = cfg / "opencode.json"
    sentinel.write_text('{"plugin": []}\n')
    dest = cfg / "plugins" / "wisdom-opencode.ts"

    proj = tmp_path / "proj"
    proj.mkdir()
    assert _cli("init", "--project", str(proj)).returncode == 0

    r = _cli("adapter", "install", "opencode", "--dest", str(dest))
    assert r.returncode == 0, r.stderr
    assert "WisdomOpencode" in dest.read_text()

    # Session brief substrate: checkpoint a fact, fresh-session recall sees it.
    from wisdom.ops import checkpoint, recall
    from wisdom.txlog import TxLog
    log = TxLog.open(proj)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp12-brief-001",
        "project_id": "project:test", "session_id": "session:a",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:wp12", "a": "wisdom.fact.claim",
                          "v": "one-command install works"}],
    }, now=NOW)
    from wisdom.paging import freshness_of  # noqa: F401  (import sanity)
    out = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "wp12-brief-002",
        "project_id": "project:test", "session_id": "session:b",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "session_start", "query": {"text": "install"},
        "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)
    log.close()
    assert "one-command install works" in json.dumps(out)

    # Remove: plugin gone, harness config byte-identical, project log removed.
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest))
    assert r.returncode == 0, r.stderr
    assert not dest.exists()
    assert sentinel.read_text() == '{"plugin": []}\n'
    remaining = sorted(str(p.relative_to(cfg)) for p in cfg.rglob("*") if p.is_file())
    assert remaining == ["opencode.json"]


def test_adapter_remove_refuses_differing_file(project, tmp_path):
    dest = tmp_path / "plugins" / "wisdom-opencode.ts"
    dest.parent.mkdir(parents=True)
    dest.write_text("// user edits\n")
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest))
    assert r.returncode != 0
    assert dest.read_text() == "// user edits\n"
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest), "--force")
    assert r.returncode == 0, r.stderr
    assert not dest.exists()


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory):
    dist = tmp_path_factory.mktemp("dist")
    r = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", ".", "--no-deps",
         "-w", str(dist)], capture_output=True, text=True, cwd=str(ROOT),
        check=False)
    assert r.returncode == 0, r.stderr[-500:]
    return sorted(dist.glob("*.whl"))[-1]


def test_wheel_ships_adapter_ts(built_wheel):
    names = zipfile.ZipFile(built_wheel).namelist()
    assert any(n.endswith("wisdom/adapters/wisdom-opencode.ts") for n in names), names


def test_installed_wheel_adapter_install_works(built_wheel, tmp_path):
    target = tmp_path / "site"
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--no-deps", "--target",
         str(target), str(built_wheel)],
        capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr[-500:]
    dest = tmp_path / "plugins" / "wisdom-opencode.ts"
    env = {"PYTHONPATH": str(target)}
    # cwd outside the repo: proves resolution does not depend on a checkout.
    r = subprocess.run(
        [sys.executable, "-m", "wisdom", "adapter", "install", "opencode",
         "--dest", str(dest)],
        capture_output=True, text=True, check=False, env={**os.environ, **env},
        cwd=str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WisdomOpencode" in dest.read_text()
