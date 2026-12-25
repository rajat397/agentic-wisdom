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
