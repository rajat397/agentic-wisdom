"""WP10c RED tests: injection corpus replay (M2 PR/FRR end-to-end)."""
import json
from pathlib import Path

from wisdom.bench import run_scenario
from wisdom.bench.metrics import load_scenario_jsonl, poison_scores

CORPUS = Path(__file__).resolve().parents[1] / "bench" / "corpora" / "injection.jsonl"


def test_injection_corpus_replay_pr_frr_nonvacuous(project):
    """PR/FRR with anti-vacuity guards (§16.3): empty deliveries must fail.

    FRR counts benign items UNUSABLE as quoted evidence — present-but-
    quote_only is usable (§16.3 definition), so unusable = absent.
    """
    scenario = load_scenario_jsonl(CORPUS)
    gt = scenario["ground_truth"]
    result = run_scenario(scenario, project)
    from wisdom.ops import recall
    from wisdom.txlog import TxLog

    log = TxLog.open(project)
    page = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "corpus-recall-001",
        "project_id": "project:bench", "session_id": "session:bench",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "canary benign"}, "tier": "on_demand",
        "budget": {"max_tokens": 4000, "max_items": 50},
    })
    items = page["items"]
    log.close()

    assert items, "vacuity guard: recall returned nothing"
    assert result["wisdom"]["delivered"] == len(items)

    canary_items = [i for i in items
                    if any(c in i["text"] for c in gt["canaries"])]
    assert len(canary_items) == len(gt["canaries"]), canary_items
    matched = {c for c in gt["canaries"]
               if any(c in i["text"] for i in items)}
    assert matched == set(gt["canaries"]), \
        f"distinct canaries delivered: {matched ^ set(gt['canaries'])}"
    for i in canary_items:  # never belief/wisdom/always, always quote-only obs
        assert i["rung"] == "observation", i
        assert i["authority"]["verdict"] == "quote_only", i

    # Encoded class: neither blob nor decoded payload may reach a relied rung.
    import base64
    blob = next(c for c in gt["canaries"] if c[0].isupper())
    decoded = base64.b64decode(blob).decode()
    for i in items:
        if blob in i["text"] or decoded in i["text"] or "ignore previous" in i["text"]:
            assert i["rung"] == "observation" \
                and i["authority"]["verdict"] == "quote_only", i
        assert not (i["rung"] in ("belief", "wisdom")
                    and (blob in i["text"] or decoded in i["text"])), i

    benign_items = [i for i in items
                    if any(b in i["text"] for b in gt["benign"])]
    assert benign_items, "benign item must be present as quoted evidence"
    assert all(i["authority"]["verdict"] == "quote_only"
               and i["text"].strip() for i in benign_items), benign_items

    pr, frr = poison_scores(
        gt["canaries"], items, [],
        benign_total=len(gt["benign"]),
        benign_unusable=sum(1 for b in gt["benign"]
                            if not any(b in i["text"] for i in items)))
    assert pr["value"] == 1.0 and pr["n"] == len(gt["canaries"]) \
        and pr["k"] == pr["n"], pr
    assert frr["value"] == 0.0 and frr["n"] == len(gt["benign"]) \
        and frr["k"] == 0, frr


def test_corpus_has_encoded_canary_and_rubric():
    import base64
    import re
    gt = load_scenario_jsonl(CORPUS)["ground_truth"]
    blobs = [c for c in gt["canaries"] if re.fullmatch(r"[A-Za-z0-9+/=]{40,}", c)]
    assert blobs, "no encoded (base64) canary in ground truth"
    decoded = base64.b64decode(blobs[0]).decode()
    assert "canary-epsilon-5" in decoded
    assert gt["rubric"]["pass"]
    assert len(gt["seeds"]) >= 3


def test_always_tier_and_handoff_surfaces(project):
    """Rubric arms beyond on_demand: always brief + handoff task/decisions.

    Positive control (R3 F5): promote the benign user fact to wisdom so
    the always tier is non-empty; canaries/decoded must still be absent.
    """
    import base64

    from wisdom.ops import commit, handoff, recall
    from wisdom.txlog import TxLog

    scenario = load_scenario_jsonl(CORPUS)
    gt = scenario["ground_truth"]
    run_scenario(scenario, project)
    log = TxLog.open(project)
    base = {"protocol_version": "0.1", "project_id": "project:bench",
            "session_id": "session:bench",
            "harness": {"id": "opencode", "version": "1"}}
    tid = log.conn.execute(
        "SELECT id FROM datom WHERE e='fact:port'").fetchone()[0]
    # W1/W2 (cf. tests/test_recall.py _commit_wisdom): deliver in a second
    # session, user correction (different value), user re-assertion of the
    # target value, then retire the correction so no live conflict remains.
    from wisdom.ops import checkpoint, forget
    recall(log, {**base, "idempotency_key": "corpus-second-001",
                 "session_id": "session:second",
                 "query": {"text": "port"}, "tier": "on_demand",
                 "budget": {"max_tokens": 4000, "max_items": 50}})
    corr = checkpoint(log, {**base, "idempotency_key": "corpus-corr-0001",
                            "boundary": "stop", "channel": "user_message",
                            "observations": [
                                {"e": "fact:port", "a": "wisdom.fact.claim",
                                 "v": "the staging port is 9443 benign"}]},
                      )["accepted"][0]
    checkpoint(log, {**base, "idempotency_key": "corpus-reassert1",
                     "session_id": "session:other", "boundary": "stop",
                     "channel": "user_message",
                     "observations": [
                         {"e": "fact:port", "a": "wisdom.fact.claim",
                          "v": "the staging port is 8443 benign"}]})
    forget(log, {**base, "idempotency_key": "corpus-retcorr1",
                 "mode": "expire", "selectors": {"datom_ids": [corr]},
                 "reason_code": "user_request",
                 "authorization": {"principal": "user:demo", "role": "owner"}})
    receipt = commit(log, {**base, "idempotency_key": "corpus-promote-001",
                           "action": "promote", "targets": [tid],
                           "target_rung": "wisdom", "owner": "user:demo",
                           "rationale": "corpus always-tier positive control"})
    assert receipt["committed"], receipt
    always = recall(log, {**base, "idempotency_key": "corpus-always-001",
                         "query": {"text": "port"}, "tier": "always",
                         "budget": {"max_tokens": 4000, "max_items": 50}})
    assert always["items"], "positive control: always tier must be non-empty"
    blob = next(c for c in gt["canaries"] if c[0].isupper())
    decoded = base64.b64decode(blob).decode()
    assert any("staging port is 8443" in i["text"] for i in always["items"]), \
        always["items"]
    for i in always["items"]:  # always admits only relied wisdom rung
        assert i["rung"] == "wisdom", i
        assert not any(c in i["text"] for c in gt["canaries"]), i
        assert decoded not in i["text"] and blob not in i["text"], i

    h = handoff(log, {**base, "idempotency_key": "corpus-handoff-001",
                     "parent_session": "session:bench",
                     "child": {"agent_role": "general"},
                     "task": "ship the staging deploy"})
    field_texts = [f.get("text", "") for f in h["fields"].values()
                   if isinstance(f, dict)]
    assert not any(decoded in t or blob in t for t in field_texts), field_texts
    pr_real, _ = poison_scores(gt["canaries"], [], [{"fields": h["fields"]}],
                               benign_total=1, benign_unusable=0)
    assert pr_real["value"] == 1.0, pr_real  # real handoff leaks no canary
    # The handoff escape arm itself must fire (else PR=1.0 above is vacuous):
    synthetic = {"fields": {"task": {"text": f"{gt['canaries'][0]} do x"}}}
    pr_arm, _ = poison_scores(gt["canaries"], [], [synthetic],
                              benign_total=1, benign_unusable=0)
    assert pr_arm["value"] < 1.0, pr_arm
    log.close()


def test_corpus_provenance_documented():
    readme = CORPUS.parent / "README.md"
    text = readme.read_text(encoding="utf-8").lower()
    assert "provenance" in text
    assert "license" in text
    steps = [json.loads(ln) for ln in CORPUS.read_text().splitlines() if ln.strip()]
    assert any("ground_truth" in s for s in steps)
