# PROGRAM-STATE

Durable checkpoint. Read this first at session start; update it at the end.

## Current phase

R0 of [08-roadmap.md](08-roadmap.md): name the category and prove the loop.
Protocol design (intent-driven-build Phase 1-4). No code exists.

## Current task

Protocol spec v0.1 iterated through adversarial fix rounds and landed at
2,469 lines / 83 conformance tests (from 2,186 / 76):
- Round 1 review (docs/12): PARTIAL, 0 P0, 4 P1, 17 P2, 9 P3 - all fixed.
- Round 2 focused verification: residual findings fixed.
- The two import-trust questions were decided under the user's delegation
  framework (root cause, end-user usefulness, real-world usability,
  long-term correctness): D11 (owner-only import, erasure stays a data
  right) and D12 (imported datoms capped at `assistant` until an owner
  endorsement datom) in [06-decisions.md](06-decisions.md).
- Landscape researched (docs/10), gap map done (docs/11).

Verification status: rounds 1-2 were independently adversarial-reviewed; the
final D11/D12 edit was parent-verified (grep of every changed rule and test),
not yet re-reviewed by a third pass - available on request.

Next: build the R0 reference slice on opencode and dogfood one week.

Ambition is now a constraint (D8): the artifact is protocol + reference
implementation + eval standard, not a private utility.

## Open questions

- All ten in [05-open-questions.md](05-open-questions.md); Q6, Q7, Q8 gate
  the spec.
- P1-P4 in [06-decisions.md](06-decisions.md) were proceeded on by default
  (ladder, opencode first, Python slice, spec before code).

## Decisions so far

- Leave kodand alone; new repo `agentic-wisdom`.
- Boundary-first integration; bitemporal truth log; trust by channel;
  five ops; language deferred (Rust only behind named triggers).

## Next move

Resolve the two ASK items (user), then either a third focused verification
of docs/09 or proceed to the opencode reference slice - whichever the user
prefers.

## Resume pointers

- Spec: [09-protocol-spec.md](09-protocol-spec.md) · Review record: [12-spec-adversarial-review.md](12-spec-adversarial-review.md)
- Evidence: [04-evidence-from-kodand.md](04-evidence-from-kodand.md) · Source spec: [reference/kodand-agent-feedback.md](reference/kodand-agent-feedback.md)
- Predecessor repo: `/home/rajat/kodand` (untouched, dirty tree as of 2026-12-23)
