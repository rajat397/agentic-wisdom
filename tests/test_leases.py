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
    a = log.acquire_lease("holder-a", ttl_seconds=10, now=NOW)
    # B cannot take a live lease.
    with pytest.raises(WisdomError) as err:
        log.acquire_lease("holder-b", ttl_seconds=10, now=NOW)
    assert err.value.code == LEASE_LOST
    # A writes fine with its token.
    log.append(op="checkpoint", writer_session_id="session:a",
               datoms=[_datom()], now=NOW, lease_token=a["fencing_token"])
    # Lease expires; B acquires with a strictly higher token.
    later = "2026-12-25T00:00:30.000000Z"
    b = log.acquire_lease("holder-b", ttl_seconds=10, now=later)
    assert b["fencing_token"] > a["fencing_token"]
    # Stale holder A resumes and writes: rejected.
    with pytest.raises(WisdomError) as err:
        log.append(op="checkpoint", writer_session_id="session:a",
                   datoms=[_datom("stale write", "fact:stale")], now=later,
                   lease_token=a["fencing_token"])
    assert err.value.code == LEASE_LOST
    # Current holder writes fine.
    log.append(op="checkpoint", writer_session_id="session:b",
               datoms=[_datom("fresh write", "fact:fresh")], now=later,
                   lease_token=b["fencing_token"])


def test_lease_renew_and_release(project):
    log = TxLog.open(project)
    a = log.acquire_lease("holder-a", ttl_seconds=10, now=NOW)
    renewed = log.renew_lease(a, ttl_seconds=10,
                              now="2026-12-25T00:00:05.000000Z")
    assert renewed["expires_at"] > a["expires_at"]
    # Renewal with a stale token fails.
    with pytest.raises(WisdomError) as err:
        log.renew_lease({"lease_id": a["lease_id"], "fencing_token": 999},
                        ttl_seconds=10, now=NOW)
    assert err.value.code == LEASE_LOST
    assert log.release_lease(a) is True
    b = log.acquire_lease("holder-b", ttl_seconds=10, now=NOW)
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
