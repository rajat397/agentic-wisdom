# Perf results (WP6, measured)

Method: `wisdom/perf.py` `run_perf` — seed N fact datoms via batched
`TxLog.append` (1000/tx), then time on-demand `recall` (rare-token query,
`token4999` at 100k) and single-datom appends. Latencies exclude seed time.
Machine: Linux-6.8.0-149-generic-x86_64-with-glibc2.35, Python 3.10.12.
Date: 2026-12-24.

| Datoms | recall p50 | recall p95 | append p50 | append p95 | NFR-1 (≤200ms) | NFR-3 (≤50ms) |
|---|---|---|---|---|---|---|
| 100,000 | 95.5 ms | 141.8 ms | 3.6 ms | 4.7 ms | PASS | PASS |

Notes:
- Before indexes on `datom(e,a,tx_seq)`, `datom(a,tx_seq)`, `datom(op,tx_seq)`
  the same run measured recall p95 832 ms (unindexed dead-set scans dominated);
  after indexes 347 ms; after the `op` index 141.8 ms. Indexing, not language,
  was the binding constraint.
- Recall here uses a rare-token query (20 matches at 100k). Broad queries
  matching most of the log still pay greedy-ranking O(n^2) over candidates —
  a known slice limit, not measured here.
- Single-writer appends are WAL-serialized; 10-process concurrency is
  conformance-tested (C-601), not latency-tested.
