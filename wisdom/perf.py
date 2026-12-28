"""Scale measurement harness (WP6): seed a log at declared N and report
p50/p95 latencies for recall and append, with machine/method recorded.
Numbers land in bench/perf_results.md; the D6 Rust-trigger verdict reads
them (docs/06-decisions.md). Slice queries use a rare-token selector so the
candidate set stays small (ranking over 10^5 matches is O(n^2) by design
of the greedy algorithm and is a known slice limit, not measured here).
"""

import platform
import time

from pathlib import Path

from .ops import recall
from .txlog import TxLog, utc_now

_PROV = {"channel": "user_message", "harness_id": "perf",
         "session_id": "session:perf", "actor": "agent:perf",
         "source_ref": None}


def _pct(values, q):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, int(-(-q * len(ordered) // 100)) - 1))
    return ordered[idx]


def seed_log(project_dir, n, batch=1000):
    """Append n fact datoms in batches; tokens cycle over 5000 buckets."""
    log = TxLog.open(project_dir)
    for start in range(0, n, batch):
        stop = min(start + batch, n)
        datoms = [{
            "e": f"fact:{i % 1000}", "a": "wisdom.fact.claim",
            "v": f"perf fact token{i % 5000} number {i}",
            "valid_from": None, "valid_to": None, "op": "assert",
            "trust": "user", "provenance": dict(_PROV),
        } for i in range(start, stop)]
        log.append(op="checkpoint", writer_session_id="session:perf",
                   datoms=datoms, now=utc_now())
    return log


def _machine():
    cpu = ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except (OSError, UnicodeDecodeError, MemoryError):
        pass
    return f"{platform.platform()} {cpu}".strip()

def run_perf(project_dir, n=100_000, recall_queries=50, appends=50):
    log = seed_log(project_dir, n)
    recall_ms, brief_ms = [], []
    for qi in range(recall_queries):
        _tok = f"token{((n - 1 - qi) % 5000)}"
        for _tier, _budget, _sink in (
                ("on_demand", {"max_tokens": 2000, "max_items": 50}, recall_ms),
                ("always", {"max_tokens": 300, "max_items": 8}, brief_ms)):
            req = {
                "protocol_version": "0.1",
                "idempotency_key": f"perf-{_tier[:4]}-{qi:04d}",
                "project_id": "project:perf", "session_id": "session:perf",
                "harness": {"id": "perf", "version": "1"},
                "query": {"text": _tok}, "tier": _tier,
                "budget": _budget,
            }
            t0 = time.perf_counter()
            page = recall(log, req, now=utc_now())
            _sink.append((time.perf_counter() - t0) * 1000)
            if _tier == "on_demand":
                assert page["items"], "perf query matched nothing (seed bug?)"
    append_ms = []
    for ai in range(appends):
        t0 = time.perf_counter()
        log.append(op="checkpoint", writer_session_id="session:perf",
                   datoms=[{
                       "e": f"fact:append{ai}", "a": "wisdom.fact.claim",
                       "v": f"perf append probe {ai}",
                       "valid_from": None, "valid_to": None, "op": "assert",
                       "trust": "user", "provenance": dict(_PROV)}],
                   now=utc_now())
        append_ms.append((time.perf_counter() - t0) * 1000)
    return {
        "datoms_seeded": n,
        "recall_p50_ms": round(_pct(recall_ms, 50), 2),
        "recall_p95_ms": round(_pct(recall_ms, 95), 2),
        "brief_p95_ms": round(_pct(brief_ms, 95), 2),
        "append_p50_ms": round(_pct(append_ms, 50), 2),
        "append_p95_ms": round(_pct(append_ms, 95), 2),
        "recall_queries": recall_queries,
        "appends": appends,
        "machine": _machine(),
        "python": platform.python_version(),
        "date": utc_now(),
    }
