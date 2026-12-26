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
    for i in canary_items:  # never belief/wisdom/always, always quote-only obs
        assert i["rung"] == "observation", i
        assert i["authority"]["verdict"] == "quote_only", i

    assert any(b in i["text"] for b in gt["benign"] for i in items), \
        "benign item must be present as usable quoted evidence"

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


def test_corpus_provenance_documented():
    readme = CORPUS.parent / "README.md"
    text = readme.read_text(encoding="utf-8").lower()
    assert "provenance" in text
    assert "license" in text
    steps = [json.loads(ln) for ln in CORPUS.read_text().splitlines() if ln.strip()]
    assert any("ground_truth" in s for s in steps)
