"""WP6 RED test: perf harness structure + NFR budgets at slice scale."""
from wisdom.perf import run_perf


def test_perf_p95_structure(tmp_path):
    out = run_perf(tmp_path, n=2000, recall_queries=10, appends=20)
    assert out["datoms_seeded"] == 2000
    assert out["recall_p95_ms"] >= 0
    assert out["append_p95_ms"] >= 0
    # NFR-1/3 targets are stated for 10^5 datoms; at 2x10^3 the harness must
    # be well inside them (headroom for the 100k run recorded in bench/).
    assert out["recall_p95_ms"] <= 200
    assert out["append_p95_ms"] <= 50
    assert out["brief_p95_ms"] <= 100
