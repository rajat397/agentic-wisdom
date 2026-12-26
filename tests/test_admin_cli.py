"""WP8 RED tests: admin CLI (profile install/remove C-706, rebuild C-103)."""
import json
import subprocess
import sys

from wisdom.ops import checkpoint
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _cli(*args, inp=None):
    return subprocess.run([sys.executable, "-m", "wisdom", *args], check=False,
                          input=inp, text=True, capture_output=True)


def _seed(project):
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "admin-seed-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:admin", "a": "wisdom.fact.claim",
                          "v": "rebuildable fact"}],
    }, now=NOW)
    return log


def test_profile_install_remove_roundtrip(project):
    r = _cli("profile", "install", "opencode", "--project", str(project))
    assert r.returncode == 0, r.stderr
    prof = project / ".wisdom" / "profile.json"
    assert prof.exists()
    data = json.loads(prof.read_text())
    assert data["events"]["session_start"]["op"] == "recall"
    r = _cli("profile", "remove", "opencode", "--project", str(project))
    assert r.returncode == 0
    assert not prof.exists()


def test_profile_unknown_name_rejected(project):
    r = _cli("profile", "install", "no-such-harness", "--project", str(project))
    assert r.returncode != 0
    body = json.loads(r.stdout)
    assert body["error"]["code"] == "WISDOM_E_INVALID_REQUEST"


def test_rebuild_reproduces_view_digests(project):
    log = _seed(project)
    head_before = log.head()
    log.conn.execute("DELETE FROM fts_doc")
    log.conn.commit()
    log.close()
    r = _cli("rebuild", "--project", str(project))
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["log_head"] == head_before
    log2 = TxLog.open(project)
    (n,) = log2.conn.execute("SELECT count(*) FROM fts_doc").fetchone()
    assert n >= 1  # view rebuilt from the log alone (C-103)


def test_adapter_install_copies_plugin(project, tmp_path):
    dest = tmp_path / "plugins" / "wisdom-opencode.ts"
    r = _cli("adapter", "install", "opencode", "--dest", str(dest))
    assert r.returncode == 0, r.stderr
    assert dest.exists()
    assert "WisdomOpencode" in dest.read_text()


def test_rebuild_output_view_digest(project):
    log = _seed(project)
    digest_before = log.view_digest()
    log.conn.execute("DELETE FROM fts_doc")
    log.conn.commit()
    log.close()
    r = _cli("rebuild", "--project", str(project))
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["view_digest"] == digest_before


def test_profile_remove_name_mismatch_keeps_install(project):
    r = _cli("profile", "install", "opencode", "--project", str(project))
    assert r.returncode == 0, r.stderr
    r = _cli("profile", "remove", "claude-code", "--project", str(project))
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["removed"] is False
    assert (project / ".wisdom" / "profile.json").exists()


def test_adapter_install_refuses_overwrite(project, tmp_path):
    dest = tmp_path / "mine.ts"
    dest.write_text("// my edits\n")
    r = _cli("adapter", "install", "opencode", "--dest", str(dest))
    assert r.returncode != 0
    assert json.loads(r.stdout)["error"]["code"] == "WISDOM_E_INVALID_REQUEST"
    assert dest.read_text() == "// my edits\n"
    r = _cli("adapter", "install", "opencode", "--dest", str(dest), "--force")
    assert r.returncode == 0, r.stderr
    assert "WisdomOpencode" in dest.read_text()


def test_adapter_install_refuses_symlink_dest(project, tmp_path):
    target = tmp_path / "real.ts"
    target.write_text("// real\n")
    link = tmp_path / "link.ts"
    link.symlink_to(target)
    r = _cli("adapter", "install", "opencode", "--dest", str(link))
    assert r.returncode != 0
    assert target.read_text() == "// real\n"


def test_wheel_contains_package_data(tmp_path):
    import zipfile

    r = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", ".", "--no-deps",
         "-w", str(tmp_path / "dist")],
        capture_output=True, text=True, cwd=str(project_root()), check=False)
    assert r.returncode == 0, r.stderr[-500:]
    whl = sorted((tmp_path / "dist").glob("*.whl"))[-1]
    names = zipfile.ZipFile(whl).namelist()
    for need in ("wisdom/mcp_server.py", "wisdom/schemas/defs.json",
                 "wisdom/schemas/recall.json", "wisdom/profiles/opencode.json",
                 "wisdom/profiles/wisdom-min.json"):
        assert any(n.endswith(need) for n in names), need


def project_root():
    import pathlib as _pl
    return _pl.Path(__file__).resolve().parents[1]


def test_adapter_force_symlink_replaces_link_not_target(project, tmp_path):
    target = tmp_path / "real.ts"
    target.write_text("// real\n")
    link = tmp_path / "link.ts"
    link.symlink_to(target)
    r = _cli("adapter", "install", "opencode", "--dest", str(link), "--force")
    assert r.returncode == 0, r.stderr
    assert target.read_text() == "// real\n"
    assert not link.is_symlink()
    assert "WisdomOpencode" in link.read_text()
