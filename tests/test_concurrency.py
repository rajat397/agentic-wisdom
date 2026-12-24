"""WP6 RED tests: concurrent appends (C-601) and lost updates (C-603)."""
import subprocess
import sys
import textwrap

from wisdom.ops import checkpoint, recall
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"

_CHILD = textwrap.dedent("""
    import sys
    sys.path.insert(0, {root!r})
    from wisdom.ops import checkpoint
    from wisdom.txlog import TxLog
    root, wid, count = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    log = TxLog.open(root)
    for i in range(count):
        checkpoint(log, {{
            "protocol_version": "0.1",
            "idempotency_key": f"conc-{{wid}}-{{i}}",
            "project_id": "project:test",
            "session_id": f"session:w{{wid}}",
            "harness": {{"id": "opencode", "version": "1"}},
            "boundary": "stop", "channel": "user_message",
            "observations": [{{"e": f"fact:w{{wid}}", "a": "wisdom.fact.claim",
                               "v": f"concurrent fact {{wid}} {{i}}"}}],
        }}, now="2026-12-25T00:00:00.000000Z")
    log.close()
""")


def test_concurrent_appends_no_gaps(project):
    import pathlib as _pl
    _root = str(_pl.Path(__file__).resolve().parents[1])
    procs = []
    for wid in range(10):
        code = _CHILD.format(root=_root, wid=wid)
        procs.append(subprocess.Popen(
            [sys.executable, "-c", code, str(project), str(wid), "10"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    for p in procs:
        _, err = p.communicate(timeout=120)
        assert p.returncode == 0, err
    log = TxLog.open(project)
    assert log.verify_chain() is None
    (n,) = log.conn.execute("SELECT count(*) FROM tx").fetchone()
    assert n == 100  # 10 writers x 10 appends, all acknowledged, unique sequence


def test_overlapping_facts_both_acknowledged(project):
    log_a = TxLog.open(project)
    log_b = TxLog.open(project)

    def seed(log, text, key, sess):
        return checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": key,
            "project_id": "project:test", "session_id": sess,
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "fact:shared", "a": "wisdom.fact.claim",
                              "v": text}],
        }, now=NOW)["accepted"][0]

    a = seed(log_a, "shared value alpha", "wp6-lu-a1", "session:a")
    b = seed(log_b, "shared value beta", "wp6-lu-b1", "session:b")
    ids = {r[0] for r in log_a.conn.execute("SELECT id FROM datom")}
    assert a in ids and b in ids  # 0 lost acknowledged updates
    page = recall(log_a, {
        "protocol_version": "0.1", "idempotency_key": "wp6-lu-recall-1",
        "project_id": "project:test", "session_id": "session:a",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "shared"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)
    assert all(i["authority"]["verdict"] == "deny" for i in page["items"])
