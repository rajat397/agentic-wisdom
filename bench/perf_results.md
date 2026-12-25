# Perf results (WP6, measured)

Method: `wisdom/perf.py` `run_perf` — seed N fact datoms via batched
`TxLog.append` (1000/tx), then time on-demand `recall` (rare-token query,
`token4999` at 100k) and single-datom appends. Latencies exclude seed time.
Machine: Linux-6.8.0-149-generic-x86_64-with-glibc2.35 AMD Ryzen 3 3250U
with Radeon Graphics, Python 3.10.12. Dates: 2026-12-24 (100k baseline),
2026-12-25 (final 100k rerun; 1M spot timing on the seeded 1M log).
Method disclosures: same-process runs immediately after seeding (OS/SQLite
caches warm); recall queries vary the rare token per iteration (30 queries
at 100k; 15-query spot timing at 1M); single machine. Earlier 100k brief
p95 was 158.6 ms (pre-optimization); the corroboration scan is now skipped
when no tier-eligible candidate carries a TTL, the scan reads same-value
rows via a v_hash index instead of decrypting every same-entity row, dead
sets read via op/a indexes, and greedy ranking is incremental with a
max_items round cap. At 1M the brief is 28.0 ms p95. *Append p95 at 1M is
from the original seed run (append path unchanged by scan fixes).
Broad queries matching most of the log still pay greedy ranking over the
full candidate set beyond the ranked prefix (tail is base-score ordered);
the rare-token method above does not measure that path.

| Datoms | recall p50 | recall p95 | brief p95 | append p50 | append p95 | NFR-1 (≤200ms) | NFR-2 (≤100ms) | NFR-3 (≤50ms) |
|---|---|---|---|---|---|---|---|---|
| 100,000 | 12.6 ms | 16.2 ms | 7.1 ms | 3.4 ms | 6.4 ms | PASS | PASS | PASS |
| 1,000,000 | 75.2 ms | 92.0 ms | 28.0 ms | — | 4.7 ms* | PASS | PASS | PASS |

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
