"""Aggregate the evidence the R0 gate reads, straight from the log."""

import json
from collections import Counter


def measure(log, since=None):
    """Counts and token delivery per tier. No judgement - raw numbers."""
    conn = log.conn
    tx_filter = "WHERE tx_time >= ?" if since else ""
    args = (since,) if since else ()
    txs = conn.execute(f"SELECT count(*) FROM tx {tx_filter}", args).fetchone()[0]
    datoms = conn.execute(
        "SELECT d.trust, json_extract(d.provenance, '$.channel') FROM datom d"
    ).fetchall()
    by_trust = Counter(t for t, _ in datoms)
    by_channel = Counter(c or "unknown" for _, c in datoms)
    rungs = Counter(
        log.plain_v(json.loads(vtext), did)
        for did, vtext in conn.execute(
            "SELECT id, v_json FROM datom WHERE a='wisdom.rung'")
    )
    redactions = conn.execute("SELECT count(*) FROM datom WHERE op='redact'").fetchone()[0]
    deliveries = conn.execute("SELECT count(*) FROM delivery_audit").fetchone()[0]
    tokens = Counter(dict(conn.execute(
        "SELECT tier, sum(tokens) FROM delivery_audit GROUP BY tier").fetchall()))
    sessions = conn.execute(
        "SELECT count(DISTINCT session_id) FROM delivery_audit").fetchone()[0]
    return {
        "project_id": log.get_meta("project_id"),
        "log": {"txs": txs, "datoms": len(datoms), "head": log.head(),
                "chain_ok": log.verify_chain() is None},
        "datoms_by_trust": dict(by_trust),
        "datoms_by_channel": dict(by_channel),
        "rungs": dict(rungs),
        "redactions": redactions,
        "deliveries": deliveries,
        "tokens_by_tier": dict(tokens),
        "delivering_sessions": sessions,
    }
