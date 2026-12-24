"""Conformance guards: durability, atomicity, secret screening, read-only recall."""

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, recall
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _datom(value):
    return {
        "e": "fact:demo", "a": "wisdom.fact.claim", "v": value,
        "valid_from": None, "valid_to": None, "op": "assert", "trust": "user",
        "provenance": {"channel": "user_message", "harness_id": "opencode",
                       "session_id": "session:test", "actor": "user:rajat",
                       "source_ref": None},
    }


def _request(text):
    return {
        "protocol_version": "0.1", "idempotency_key": f"guardtext-{hashlib.sha256(text.encode()).hexdigest()[:12]}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim", "v": text}],
    }


def test_kill9_durability(project):
    root = Path(__file__).resolve().parents[1]
    script = f"""
import os, signal, sys
sys.path.insert(0, {str(root)!r})
from wisdom.txlog import TxLog
from wisdom.ops import checkpoint
log = TxLog.open(sys.argv[1])
receipt = checkpoint(log, {{
    "protocol_version": "0.1", "idempotency_key": "kill9-testfix",
    "project_id": "project:test", "session_id": "session:test",
    "harness": {{"id": "opencode", "version": "1.18.35"}},
    "boundary": "stop", "channel": "user_message",
    "observations": [{{"e": "fact:demo", "a": "wisdom.fact.claim", "v": "acked"}}],
}})
print(receipt["tx_seq"], flush=True)
os.kill(os.getpid(), signal.SIGKILL)
"""
    proc = subprocess.run([sys.executable, "-c", script, str(project)],
                          capture_output=True, text=True)
    assert proc.returncode == -9
    log = TxLog.open(project)
    assert log.conn.execute("SELECT count(*) FROM tx").fetchone()[0] == 1


def test_transaction_atomicity(project):
    log = TxLog.open(project)
    bad = {**_datom("bad"), "trust": "bogus"}
    with pytest.raises(Exception):
        log.append(op="checkpoint", writer_session_id="s",
                   datoms=[_datom("good"), bad], now=NOW)
    assert log.conn.execute("SELECT count(*) FROM tx").fetchone()[0] == 0
    assert log.conn.execute("SELECT count(*) FROM datom").fetchone()[0] == 0
    assert log.append(op="checkpoint", writer_session_id="s",
                      datoms=[_datom("good")], now=NOW)["tx_seq"] == 1


def test_secret_screening(project):
    log = TxLog.open(project)
    canary = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0"
    with pytest.raises(WisdomError) as err:
        checkpoint(log, _request(f"my key is {canary}"), now=NOW)
    assert err.value.code == "WISDOM_E_SECRET_BLOCKED"
    assert log.head() == "GENESIS"
    assert canary not in str(log.conn.execute("SELECT content FROM datom").fetchall())


def test_recall_read_only(project):
    log = TxLog.open(project)
    checkpoint(log, _request("memory one"), now=NOW)
    checkpoint(log, _request("memory two"), now=NOW)
    head = log.head()
    txs = log.conn.execute("SELECT count(*) FROM tx").fetchone()[0]
    for i in range(100):
        recall(log, {
            "protocol_version": "0.1", "idempotency_key": f"readonly-{i}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1.18.35"},
            "query": {"text": "memory"}, "tier": "on_demand",
            "budget": {"max_tokens": 500, "max_items": 10},
        }, now=NOW)
    assert log.head() == head
    assert log.conn.execute("SELECT count(*) FROM tx").fetchone()[0] == txs
    assert log.verify_chain() is None
