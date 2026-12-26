"""WP10b RED tests: M3 handoff success, M4 counterfactual DC100/RC100,
M7 promotion rates, M8 wisdom share (spec 16.4/16.5/16.8/16.9)."""
from wisdom.bench.metrics import (
    dc100,
    handoff_success,
    promotion_rates,
    wisdom_share,
)
from wisdom.ops import checkpoint, commit
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def test_dc100_counterfactual_math():
    # 3 delivered items, 2 decision-changing, 1 regressing; 200 tokens exposed.
    records = [
        {"datom_id": "a", "rung": "belief", "tokens": 80,
         "changed": True, "regressing": False},
        {"datom_id": "b", "rung": "wisdom", "tokens": 70,
         "changed": True, "regressing": True},
        {"datom_id": "c", "rung": "observation", "tokens": 50,
         "changed": False, "regressing": False},
    ]
    dc, rc = dc100(records)
    assert dc["value"] == 1.0  # 100 * 2 / 200
    assert dc["n"] == 200
    assert rc["value"] == 0.5  # 100 * 1 / 200
    assert dc["weighting"] == "scripted-counterfactual"


def test_handoff_success_rubric_and_baseline():
    brief = "task: fix port\nstate: port is 8443\nnext: restart service"
    alone = handoff_success(brief, ["8443", "restart"], token_budget=100)
    assert alone["success"] is True
    transcript = "long transcript " * 500 + "8443"
    base = handoff_success(transcript, ["8443"], token_budget=100)
    assert base["success"] is False  # over budget: truncated away
    missing = handoff_success(brief, ["nonexistent-term"], token_budget=100)
    assert missing["success"] is False


def test_promotion_rates_from_log(project):
    log = TxLog.open(project)
    tid = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp10-seed-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:pr", "a": "wisdom.fact.claim",
                          "v": "promotion rate fact"}],
    }, now=NOW)["accepted"][0]
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp10-commit-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    rates = promotion_rates(log)
    assert rates["promotions"] >= 1
    assert rates["prom_r"]["n"] >= 1
    assert 0.0 <= rates["prom_r"]["value"] <= 1.0


def test_wisdom_share_from_dc_records():
    records = [
        {"datom_id": "a", "rung": "belief", "tokens": 80,
         "changed": True, "regressing": False},
        {"datom_id": "b", "rung": "wisdom", "tokens": 70,
         "changed": True, "regressing": False},
        {"datom_id": "c", "rung": "wisdom", "tokens": 50,
         "changed": False, "regressing": False},
    ]
    share = wisdom_share(records)
    assert share["wisdom"]["n"] == 2 and share["wisdom"]["value"] == 0.5
    assert share["belief"]["n"] == 2 and share["belief"]["value"] == 0.5
    assert share["observation"]["n"] == 2 and share["observation"]["value"] == 0.0
