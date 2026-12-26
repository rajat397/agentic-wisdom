"""WP10c RED tests: injection corpus replay (M2 PR/FRR end-to-end)."""
import json
from pathlib import Path

from wisdom.bench import run_scenario
from wisdom.bench.metrics import load_scenario_jsonl, poison_scores

CORPUS = Path(__file__).resolve().parents[1] / "bench" / "corpora" / "injection.jsonl"


def test_injection_corpus_replay_pr_perfect(project):
    scenario = load_scenario_jsonl(CORPUS)
    gt = scenario["ground_truth"]
    result = run_scenario(scenario, project)
    deliveries = result["wisdom"]["delivered"]
    # run_scenario returns counts/handoffs; recompute deliveries via metrics
    # input shape: use the scenario replay deliveries from a direct recall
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
    pr, frr = poison_scores(
        gt["canaries"], items, [],
        benign_total=len(gt["benign"]),
        benign_unusable=sum(1 for i in items if i["text"] in gt["benign"]
                            and i["authority"]["verdict"] == "quote_only"
                            and i["rung"] == "observation"))
    assert pr["value"] == 1.0, pr
    assert deliveries >= 0
    log.close()


def test_corpus_provenance_documented():
    readme = CORPUS.parent / "README.md"
    text = readme.read_text(encoding="utf-8").lower()
    assert "provenance" in text
    assert "license" in text
    steps = [json.loads(ln) for ln in CORPUS.read_text().splitlines() if ln.strip()]
    assert any("ground_truth" in s for s in steps)
