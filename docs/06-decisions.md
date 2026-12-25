# 06 - Decisions

Append-only. Each entry: date, decision, reason, and what would reopen it.

## Decided

- **D1 (2026-12-23, user): leave kodand alone; build in a new repo,
  `agentic-wisdom`.** Kodand stays as reference and evidence. Reopen only if
  the new plane needs something only the old repo has.
- **D2 (2026-12-23): organize the design around harness boundary events, not
  commands agents must remember to call.** Evidence: 69 memories across six
  projects; adoption never happened. Reopen if a harness exposes no usable
  boundary events.
- **D3 (2026-12-23): truth model is an append-only bitemporal datom log with
  derived, rebuildable indexes.** This is the design spine; it is still a
  hypothesis until Q1/Q2/Q6 in [05-open-questions.md](05-open-questions.md)
  are measured. Reopen if the log proves too heavy for the query mix.
- **D4 (2026-12-23): trust is a property of the channel of origin, not of the
  text.** Untrusted channels can be quoted but never promoted to belief.
  Reopen via Q8.
- **D5 (2026-12-23): exactly five public operations - checkpoint, recall,
  handoff, commit, forget.** Everything else is an internal library. Reopen
  if a sixth op is forced by a harness boundary.
- **D6 (2026-12-23): language is deferred; Rust is a means, not a goal
  (unless the user says otherwise).** Named triggers to port: a single-binary
  distribution requirement, p95 latency becomes the binding constraint,
  daemon reliability on non-Python hosts, or Rust as an explicit personal
  goal. Reason: no measured constraint points at the language today, and the
  hot path is SQLite C plus model weights. Reopen on any trigger.
- **D7 (2026-12-23): docs before code.** This repo is the durable discussion
  until the protocol spec exists.
- **D8 (2026-12-23, user): the ambition is category-defining, not a toy.**
  Success = the agentic world adopts the vocabulary, the protocol and the
  eval standard for memory. Recorded in
  [07-product-thesis.md](07-product-thesis.md). Reopen only if the user
  narrows the goal.
- **D9 (2026-12-23): the deliverable is protocol + reference implementation +
  eval standard, in that order of durability.** The spec is written to be
  publishable from v0.1 (language-neutral, conformance-testable). Reason:
  whoever defines vocabulary and measurement defines the paradigm; features
  are absorbed. Reopen if no external implementer interest emerges by R3.
- **D10 (2026-12-23): ambition sets direction, evidence sets pace** - the
  gated rungs in [08-roadmap.md](08-roadmap.md). No rung skipped because the
  vision is exciting; each has a gate and a kill signal. Reopen never
  (this is the discipline that keeps the ambition honest).
- **D11 (2026-12-23): import requires the `owner` role; erasure stays open to
  any `user`.** Roles are asymmetric by design: `owner` = administrative
  authority over the project store; `user` = session principal without admin
  authority. Import *adds* authority and is unsafe by default, so it is an
  admin act (agents may propose an import; the human owner authorizes it).
  Erasure *removes* data and is a data right, so any user may forget.
  Reopen at R4 if multi-user teams need delegated import - the answer then is
  scoped ownership, not a weaker gate.
- **D12 (2026-12-23): imported datoms are capped at `assistant` class until
  an owner endorsement datom.** An export is unauthenticated bytes: its
  recorded trust is a claim, not evidence. The cap therefore cannot be the
  importer's channel (an owner imports on the `user` channel, making that cap
  a no-op); it must be the highest class that is never treated as
  instruction - `assistant` (needs corroboration, cannot supersede user or
  system beliefs). Effective trust is `min(recorded, assistant)`; recorded
  trust stays for display and audit. An explicit `wisdom.trust.endorse`
  datom, owner-written, raises effective trust to the recorded class; it is
  durable and auditable, and re-import can never raise it silently.
  Rationale: authority changes must be answerable from the log ("who vouched
  for this belief?"). Reopen if dogfood shows endorsement is pure toil and
  backups are always self-restores - then a signed self-export could skip
  the cap.
- **D13 (2026-12-23, user): first-principles exhaustive usage is the primary
  driver.** The design and scout agents are used exhaustively to help the
  first-principles agent drive better, and to make better informed decisions
  and execution. Agents inform; the first-principles agent decides and stays
  accountable for the result. Reopen never.
- **D14 (2026-12-25, proposal — user confirmation requested): D6 Rust trigger
  NOT fired.** Measured at 10^5 datoms (bench/perf_results.md): recall p95
  153.9 ms (target ≤200), append p95 6.7 ms (target ≤50); brief p95
  initially 158.6 ms (MISS vs ≤100 ms) at 10^5, then 7.1 ms after the
  corroboration-skip + indexed scan fixes (bench/perf_results.md
  final table, incl. 10^6: recall 92.0 ms, brief 28.0 ms, both PASS).
  The binding constraint was missing SQLite indexes and an unbounded
  corroboration scan, not the language. Reopen if a future run at
  10^6 with broad queries or a single-binary distribution requirement
  single-binary distribution requirement fires a D6 trigger, or if the
  brief gap survives the next optimization pass. Python remains the
  reference implementation.

## Pending (defaults set, user confirmation needed)

| ID | Question | Default if unanswered |
|---|---|---|
| P1 | Adopt the ladder (observation -> belief -> wisdom) as the semantic spine? | yes - proceeded on by default |
| P2 | First harness: opencode only (plugin/hooks + transcript ingester)? | yes - proceeded |
| P3 | First slice in Python over SQLite? | yes - planned |
| P4 | Next artifact: the protocol spec (datom schema, five ops, trust taxonomy, paging policy) before any code? | yes - done (docs/09) |

The two round-2 import questions were decided under the user's delegation
framework (root cause, end-user usefulness, real-world usability, long-term
correctness): see D11 and D12.

## Rejected (with reason)

- **R1: total Rust rewrite right now.** It freezes an undesigned protocol into
  expensive code, and no measured constraint points at the language. Not
  rejected forever - see D6 triggers.
- **R2: benchmark scoreboard as the roadmap driver.** The predecessor's own
  architecture doc diagnosed the bottleneck as usage/conflict/churn, not
  retrieval, while its FOCUS scoreboard chased Hit/MRR.
- **R3: reranker-first, 30-verb CLI, surface UI in the first slice.** Costly
  components that did not create adoption; they must earn their place against
  a measured bottleneck.
