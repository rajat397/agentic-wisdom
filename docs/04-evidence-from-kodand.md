# 04 - Evidence from kodand (the predecessor)

Purpose: keep the honest record of why this project exists, so future sessions
do not re-litigate it from vibes. Every number says how it was obtained.

## Measured in this workspace (2026-12-23)

| Fact | Value | How measured |
|---|---|---|
| Memories ever stored across real projects | **69 total** | read-only `sqlite3` query over six `bridge.db` files: agentid 2, agentic-memory-workspace 1, memorybench 0, development 7, agent-identity 4, kodand 55 |
| Events with `provenance='user'` (real corrections) | **7** | same query; all in `development/` |
| Distinct sessions represented | 1-2 per DB | same query |
| Code size | 36 Python modules, 6,421 LOC | `find` + `wc -l` |
| Test files / tracked files | 17 / 145 | `find`, `git ls-files` |
| Full test suite | **does not finish in 600 s** (`exit=124`) | `python3 -m pytest -q` |
| Where it stalls | `tests/test_gaps.py::test_1_atomic_claim_8proc` after 26 passes | `pytest -v` run |
| That test alone | passes in **0.52 s** | `pytest -q tests/test_gaps.py::test_1_atomic_claim_8proc` |
| HLD claim for the suite | "53 tests in 20-30 s" | docs/HLD.md section 7 (does not reproduce) |

The 8-process test forks after threaded async workers have started, which
points at a fork-with-threads interaction rather than slowness. (inference,
not proven)

## Documented in the kodand repo (not re-measured here)

| Fact | Value | Source |
|---|---|---|
| Version | 0.3.0 | `kodand/__init__.py` |
| Reranker footprint | laya ~1.3 GB resident, ~30 s boot, 400-char sessions | docs/ARCHITECTURE.md, HLD |
| Hardware | AMD Ryzen 3 3250U, 2 cores, 5.8 GB RAM | docs/ARCHITECTURE.md section 4.1 |
| Retrieval after HCIL work | Hit 0.81, MRR 0.375 | FOCUS.md (vs baseline Hit 0.75, MRR 0.574) |
| Search latency in the benchmark loop | 1563 ms -> 3984 ms | FOCUS.md |
| Self-diagnosis | ">80% session-evidence recall but answers still wrong" | docs/ARCHITECTURE.md section 1 |
| Rerank recall latency, warm | 0.08-0.5 s | docs/HLD.md section 7 |

## What this evidence says

1. **Adoption was the failure, not storage.** 69 memories across six projects
   is a demo footprint. Sessions did not use it because nothing forced it into
   their loop and nothing visible rewarded it.
2. **The costliest component is unproven.** 1.3 GB of RAM (~22% of the box)
   for a reranker whose MRR moved backwards while Hit rose.
3. **The repo's own diagnosis agrees with the design note.** Retrieval was not
   the binding constraint; usage, conflict resolution and context churn were.
4. **Claims drift from reality.** The suite does not run in 20-30 s, and
   three "why" documents (README product, FOCUS benchmark scoreboard,
   agent-feedback note) pull in different directions.

## What is still worth carrying over as a reference

Specific files and ideas, not the architecture: `scope.py` secret detectors,
`artifact:path@sha` provenance, content-addressed assembly with a byte-stable
prefix hash, the hooks / adapter shape, and the injection corpus. Copy with
provenance, do not inherit the store.

Kodand's own docs and code remain at `/home/rajat/kodand` and
`https://github.com/rajat397/kodand` for verification.
