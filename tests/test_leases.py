"""WP6 RED tests: lease fencing (C-602), snapshot reads (C-606)."""
import pytest

from wisdom.errors import LEASE_LOST, WisdomError
from wisdom.ops import checkpoint
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _datom(text="lease fact", entity="fact:lease"):
    return {"e": entity, "a": "wisdom.fact.claim", "v": text,
            "valid_from": None, "valid_to": None, "op": "assert",
            "trust": "user",
            "provenance": {"channel": "user_message", "harness_id": "test",
                           "session_id": "session:test",
                           "actor": "agent:test", "source_ref": None}}


def test_lease_fencing_rejects_stale_holder(project):
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=3600)
    # B cannot take a live lease, and neither can A re-acquiring without
    # presenting its current lease.
    with pytest.raises(WisdomError) as err:
        log.acquire_lease("holder-b", ttl_seconds=3600)
    assert err.value.code == LEASE_LOST
    with pytest.raises(WisdomError) as err:
        log.acquire_lease("holder-a", ttl_seconds=3600)
    assert err.value.code == LEASE_LOST
    # A writes fine with its token (dict form accepted).
    log.append(op="checkpoint", writer_session_id="session:a",
               datoms=[_datom()], lease_token=a)
    # A releases; B acquires with a strictly higher token.
    assert log.release_lease(a) is True
    b = log.acquire_lease("holder-b", ttl_seconds=3600)
    assert b["fencing_token"] > a["fencing_token"]
    # Stale holder A resumes and writes: rejected.
    with pytest.raises(WisdomError) as err:
        log.append(op="checkpoint", writer_session_id="session:a",
                   datoms=[_datom("stale write", "fact:stale")],
                   lease_token=a["fencing_token"])
    assert err.value.code == LEASE_LOST
    # Current holder writes fine.
    log.append(op="checkpoint", writer_session_id="session:b",
               datoms=[_datom("fresh write", "fact:fresh")],
               lease_token=b)


def test_lease_renew_and_release(project):
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=3600)
    renewed = log.renew_lease(a, ttl_seconds=3600)
    assert renewed["expires_at"] > a["expires_at"]
    assert renewed["fencing_token"] == a["fencing_token"]
    # Renewal with a stale token fails.
    with pytest.raises(WisdomError) as err:
        log.renew_lease({"lease_id": a["lease_id"], "fencing_token": 999},
                        ttl_seconds=3600)
    assert err.value.code == LEASE_LOST
    assert log.release_lease(a) is True
    b = log.acquire_lease("holder-b", ttl_seconds=3600)
    assert b["fencing_token"] > a["fencing_token"]


def test_snapshot_read_during_uncommitted_write(project):
    log1 = TxLog.open(project)
    checkpoint(log1, {
        "protocol_version": "0.1", "idempotency_key": "wp6-snap-seed-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:snap", "a": "wisdom.fact.claim",
                          "v": "snapshot fact"}],
    }, now=NOW)
    head_before = log1.head()
    log2 = TxLog.open(project)
    log1.conn.execute("BEGIN IMMEDIATE")
    try:
        _next = log1.conn.execute(
            "SELECT COALESCE(MAX(tx_seq),0)+1 FROM tx").fetchone()[0]
        log1.conn.execute(
            "INSERT INTO tx (tx_seq, tx_time, prev_tx, tx_digest, envelope, op,"
            " writer_session_id) VALUES (?, ?, ?, ?, '{}', 'checkpoint', 's')",
            (_next, NOW, head_before, "sha256:" + "0" * 64))
        # WAL snapshot: reader sees the pre-write watermark, not the dirty tx.
        assert log2.head() == head_before
    finally:
        log1.conn.rollback()
    assert log2.head() == head_before


def test_expired_renew_rejected(project):
    log = TxLog.open(project)
    dead = log.acquire_lease("holder-a", ttl_seconds=0)
    with pytest.raises(WisdomError) as err:
        log.renew_lease(dead, ttl_seconds=3600)
    assert err.value.code == LEASE_LOST


def test_replay_after_supersession_returns_receipt(project):
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=3600)
    r1 = log.append(op="checkpoint", writer_session_id="session:a",
                    datoms=[_datom()], lease_token=a,
                    idempotency_key="lease-replay-1")
    assert log.release_lease(a) is True
    log.acquire_lease("holder-b", ttl_seconds=3600)
    r2 = log.append(op="checkpoint", writer_session_id="session:a",
                    datoms=[_datom()], lease_token=a,
                    idempotency_key="lease-replay-1")
    assert r2["tx_seq"] == r1["tx_seq"]


def test_ops_import_and_forget_respect_held_lease(project, tmp_path):
    from wisdom.ops import forget
    from wisdom.portability import export_log, import_export
    src = TxLog.open(project / "src")
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp6-lease-seed1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:lease", "a": "wisdom.fact.claim",
                          "v": "lease ops fact"}],
    }, now=NOW)
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    dst = TxLog.open(project / "dst")
    held = dst.acquire_lease("someone-else", ttl_seconds=3600)
    with pytest.raises(WisdomError) as err:
        import_export(dst, str(out), role="owner", principal="user:rajat",
                      session="session:imp")
    assert err.value.code == LEASE_LOST
    assert dst.release_lease(held) is True
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    (did,) = dst.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.fact.claim'").fetchone()
    dst.acquire_lease("someone-else", ttl_seconds=3600)
    with pytest.raises(WisdomError) as err:
        forget(dst, {
            "protocol_version": "0.1", "idempotency_key": "wp6-lease-f1",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "mode": "redact", "reason_code": "user_request",
            "selectors": {"datom_ids": [did]},
            "authorization": {"principal": "user:rajat", "role": "owner"},
        }, now=NOW)
    assert err.value.code == LEASE_LOST


def test_recall_during_long_write_snapshot(project, tmp_path):
    import subprocess
    import sys
    import time

    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp6-snap-seed2",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:snap2", "a": "wisdom.fact.claim",
                          "v": "snapshot visible fact"}],
    }, now=NOW)
    head_before = log.head()
    flag = tmp_path / "writer-ready"
    code = (
        "import time\n"
        "from wisdom.txlog import TxLog\n"
        f"log = TxLog.open({str(project)!r})\n"
        "log.conn.execute('BEGIN IMMEDIATE')\n"
        f"open({str(flag)!r}, 'w').write('x')\n"
        "time.sleep(3)\n"
        "log.conn.rollback()\n"
    )
    import pathlib as _pl
    proc = subprocess.Popen([sys.executable, "-c", code],
                            cwd=str(_pl.Path(__file__).resolve().parents[1]))
    try:
        for _ in range(100):
            if flag.exists():
                break
            time.sleep(0.05)
        from wisdom.ops import recall
        page = recall(log, {
            "protocol_version": "0.1", "idempotency_key": "wp6-snap-recall",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "query": {"text": "snapshot"}, "tier": "on_demand",
            "budget": {"max_tokens": 2000, "max_items": 50},
        }, now=NOW)
        assert page["log_head"] == head_before
        assert [i["text"] for i in page["items"]] == ["snapshot visible fact"]
    finally:
        proc.wait(timeout=30)


def test_tokenless_single_append_ops_run_under_lease(project):
    # Scope decision (12.3): leases guard multi-step writers; single-tx
    # checkpoint/commit/endorse stay tokenless-legal and are serialized by
    # BEGIN IMMEDIATE. Pinned here so the cut is explicit, not accidental.
    log = TxLog.open(project)
    tid = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp6-lease-seed8",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:lease8", "a": "wisdom.fact.claim",
                          "v": "tokenless ops fact"}],
    }, now=NOW)["accepted"][0]
    log.acquire_lease("multi-step-holder", ttl_seconds=3600)
    out = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp6-lease-op-8",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:lease9", "a": "wisdom.fact.claim",
                          "v": "tokenless checkpoint fact"}],
    }, now=NOW)
    assert out["accepted"]
    assert tid


def _fixed_now(monkeypatch):
    import wisdom.txlog as _tx

    monkeypatch.setattr(_tx, "utc_now", lambda: NOW)


def test_lease_acquire_at_expiry_instant_issues(project, monkeypatch):
    """expires == now is dead for acquisition (R211 F4 acquire)."""
    _fixed_now(monkeypatch)
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=0)
    b = log.acquire_lease("holder-b", ttl_seconds=3600)
    assert b["fencing_token"] > a["fencing_token"]
    log.close()


def test_lease_renew_at_expiry_instant_lost(project, monkeypatch):
    """expires == now is dead for renewal (R211 F4 renew)."""
    _fixed_now(monkeypatch)
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=0)
    with pytest.raises(WisdomError) as err:
        log.renew_lease(a, ttl_seconds=3600)
    assert err.value.code == LEASE_LOST
    log.close()


def test_lease_append_at_expiry_instant_lost(project, monkeypatch):
    """expires == now is dead for append fencing (R211 F4 append)."""
    _fixed_now(monkeypatch)
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=0)
    with pytest.raises(WisdomError) as err:
        log.append(op="checkpoint", writer_session_id="session:a",
                   datoms=[_datom()], lease_token=a)
    assert err.value.code == LEASE_LOST
    log.close()


def test_lease_rebuild_at_expiry_instant_lost(project, monkeypatch):
    """expires == now is dead for rebuild fencing (R211 F4 rebuild)."""
    _fixed_now(monkeypatch)
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=0)
    with pytest.raises(WisdomError) as err:
        log.rebuild_views(lease_token=a)
    assert err.value.code == LEASE_LOST
    log.close()
