# Perf results (WP6, measured)

Method: `wisdom/perf.py` `run_perf` — seed N fact datoms via batched
`TxLog.append` (1000/tx), then time on-demand `recall` (rare-token query,
`token4999` at 100k) and single-datom appends. Latencies exclude seed time.
Machine: Linux-6.8.0-149-generic-x86_64-with-glibc2.35 AMD Ryzen 3 3250U
with Radeon Graphics, Python 3.10.12. Date: 2026-12-24.
Method disclosures: same-process runs immediately after seeding (OS/SQLite
caches warm); recall queries vary the rare token per iteration (30 queries);
single machine, single core regime. The always-tier brief (NFR-2) measures
158.6 ms p95 at 100k — above the 100 ms target; the fixed per-recall scan
costs (dead-set/trust/corraboration queries) dominate it. Recorded as a
miss, not optimized away in this slice.

| Datoms | recall p50 | recall p95 | brief p95 | append p50 | append p95 | NFR-1 (≤200ms) | NFR-2 (≤100ms) | NFR-3 (≤50ms) |
|---|---|---|---|---|---|---|---|---|
| 100,000 | 132.0 ms | 153.9 ms | 158.6 ms | 3.8 ms | 6.7 ms | PASS | **MISS** | PASS |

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
