# PROGRAM-STATE

Durable checkpoint. Read this first at session start; update it at the end.

## Current phase

R0 of [08-roadmap.md](08-roadmap.md): name the category and prove the loop.
Protocol design (intent-driven-build Phase 1-4). No code exists.

## Current task

Write the publishable protocol spec v0.1 AND the wisdom-bench metric
definitions (what would make the world change its mind), then build the
first reference slice on opencode and dogfood it for a week.

Ambition is now a constraint (D8): the artifact is protocol + reference
implementation + eval standard, not a private utility.

## Open questions

- All ten in [05-open-questions.md](05-open-questions.md); Q6, Q7, Q8 gate
  the spec.
- Pending user decisions P1-P4 in [06-decisions.md](06-decisions.md).

## Decisions so far

- Leave kodand alone; new repo `agentic-wisdom`.
- Boundary-first integration; bitemporal truth log; trust by channel;
  five ops; language deferred (Rust only behind named triggers).

## Next move

Write `docs/07-protocol-spec.md` (or `protocol/` directory) covering:
datom schema with both time axes, trust field, the five ops with their
inputs/outputs, paging budget policy, expiry/erasure, and the harness hook
mapping for the first harness (opencode, pending P2).

## Resume pointers

- Predecessor evidence: [04-evidence-from-kodand.md](04-evidence-from-kodand.md)
- Source spec: [reference/kodand-agent-feedback.md](reference/kodand-agent-feedback.md)
- Predecessor repo: `/home/rajat/kodand` (untouched, dirty tree as of 2026-12-23)
