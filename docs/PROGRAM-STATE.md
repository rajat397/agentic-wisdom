# PROGRAM-STATE

Durable checkpoint. Read this first at session start; update it at the end.

## Current phase

R0 of [08-roadmap.md](08-roadmap.md): name the category and prove the loop.
Protocol design (intent-driven-build Phase 1-4). No code exists.

## Current task

Protocol spec v0.1 written (docs/09, 2186 lines, 76 conformance tests),
landscape researched (docs/10), gap map done (docs/11), adversarial review
done (docs/12: PARTIAL, 0 P0, 4 P1, 17 P2, 9 P3).

**AWAITING USER CONFIRMATION** on the review findings before fixing them.
Proposed order: F1 retract bound -> F2 freshness rule -> F3 import trust ->
F4 handoff tiers -> P2 batch.

After fixes: build the R0 reference slice on opencode and dogfood one week.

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

Write `docs/09-protocol-spec.md` v0.1 (publishable): datom schema with both
time axes, trust field, the five ops with inputs/outputs, paging budget
policy, expiry/erasure, harness profile - plus the wisdom-bench metric
definitions. Then the opencode reference slice (pending P2/P3).

## Resume pointers

- Predecessor evidence: [04-evidence-from-kodand.md](04-evidence-from-kodand.md)
- Source spec: [reference/kodand-agent-feedback.md](reference/kodand-agent-feedback.md)
- Predecessor repo: `/home/rajat/kodand` (untouched, dirty tree as of 2026-12-23)
