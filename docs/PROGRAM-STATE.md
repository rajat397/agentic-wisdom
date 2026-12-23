# PROGRAM-STATE

Durable checkpoint. Read this first at session start; update it at the end.

## Current phase

R0 of [08-roadmap.md](08-roadmap.md): name the category and prove the loop.
Protocol design (intent-driven-build Phase 1-4). No code exists.

## Current task

R0 reference slice **started** (2026-12-23). Plan: [13-R0-slice-plan.md](13-R0-slice-plan.md).
Code in `wisdom/` (Python, stdlib, SQLite+FTS5), TDD one failing test at a time:
- `wisdom/canonical.py` - canonical JSON: key sort, NFC, JCS number forms, UTF-16 key order (4 tests).
- `wisdom/datom.py` - content-addressed datom id; matches the spec vector `sha256:5de825e6...` (2 tests).
- `wisdom/txlog.py` - append-only SQLite log with hash chain, contiguous `tx_seq`, tamper detection over stored bytes, duplicate no-op, derived FTS5 view with digest-verified rebuild (4 tests).
- `wisdom/errors.py`, `wisdom/channel.py`, `wisdom/ops.py` - typed error codes, trust by channel (unknown fails closed), `checkpoint` op with provenance validation and the trust-ceiling rule (3 tests).
- 13 tests green total. Next per [13-R0-slice-plan.md](13-R0-slice-plan.md): recall + paging (budget, mandatory payload, tiers), then CLI, then the opencode adapter.

**Open flag for the user:** the next rung after recall is installing the opencode plugin into the live harness config (`~/.config/opencode/plugin`) - that touches global config and needs consent.

Spec v0.1 is at 2,469 lines / 83 conformance tests after adversarial rounds.
Import trust decided as D11/D12 in [06-decisions.md](06-decisions.md).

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
