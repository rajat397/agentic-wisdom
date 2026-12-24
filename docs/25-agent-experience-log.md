# 25 - Agent experience log (append-only)

*The using agent's own field notes: what happened, what didn't happen,
suggestions, ideal expectations. Append a dated entry per session that
touches wisdom as a user of itself. Mirror the entry into the live log via
`wisdom checkpoint` (channel `assistant_output`, `wisdom.experience.*`
attributes) so the product eats its own dogfood. Entries are
assistant-trust until the owner endorses them — never silently promoted.*

---

## 2026-12-25 — Crash-resume audit (ideal-state acceptance test, failed)

**What happened.** After a crash, resuming agentic-wisdom required
re-deriving state from `PROGRAM-STATE.md` + `docs/24` + git log + a fresh
`pytest` run (92 green). The live wisdom log (`~/.wisdom/wisdom.db`, 64 tx /
360 datoms at audit time) held December-24 episode capture — including the
gnhf curriculum session's objectives — but **zero `wisdom.rung` datoms**:
nothing had ever been promoted, so memory could recall *what was asked*,
never *what to trust*. This entry was then appended as tx 67 via the real
CLI (idempotent replay verified).

**What didn't happen.**
1. No SessionStart brief: `wisdom-opencode.ts` absent from
   `~/.config/opencode/plugins/` at audit time, though Dec-24 checkpoints
   exist — the adapter vanished without anything noticing.
2. No repo-local log: `/home/rajat/agentic-wisdom/.wisdom/` did not exist;
   the adapter logged against the home directory, so "this repo's memory"
   was actually every session's memory.
3. Stale docs carried no warning: `PROGRAM-STATE.md` still said "R0 slice
   started" after WP0–WP2 shipped, with no freshness/age marker.
4. No promoted next-move: the correct continuation (WP3, blocked on the
   idempotency-key min-length decision) had to be re-derived by reading
   docs/24 — exactly the re-derivation the product exists to eliminate.

**Would the ideal state have helped? Yes — on all four points.**
docs/19 promises a morning brief carrying yesterday's decisions and the
failing/next item, with trust and age markers; docs/18's loop promotes
what survives outcomes. Mapped to gaps: (1) adapter presence/completeness
= WP7; (2) repo-scoped log + project binding = WP3/WP7; (3) freshness
five-state + stale marking of *delivered* items = WP4 (docs themselves
would still need the honesty pass, G-HON); (4) promoted belief/wisdom
tier-always brief = WP2 (shipped) + WP9 outcome loop (not yet). The vision
is sufficient; the shipped slice is not — this incident is its acceptance
test, and it currently fails.

**Suggestions.**
- Adapters checkpoint repo-locally (cwd-scoped `.wisdom/`) and assert
  plugin presence at SessionStart; absence is surfaced, never silent.
- Stop-boundary checkpoint promotes session-end state (next move,
  blockers, last green test count) as candidate beliefs.
- Make `wisdom.experience.*` a first-class checkpoint shape in the spec
  (WP3 schemas), so agent feedback is structured, not ad-hoc datoms.
- Freshness markers apply to briefs assembled from docs too, or the
  protocol should say explicitly that docs are out of scope.

## 2026-12-25 — WP3 boundary validation shipped (a1cd6b9)

**What happened.** WP3 (docs/24 §WP3) landed with RED-first tests:
`tests/test_schemas.py` (version/pattern/idempotency/harness/C-109/
16 KiB cap/schema fixtures + mini-validator) and `tests/test_isolation.py`
(C-905). Implementation: `schemas/` extracted verbatim from spec §14.4
(defs + 5 op schemas); envelope hardening (MAJOR reject ->
`PROTOCOL_VERSION`, idempotency_key 8–128 printable, harness must carry
non-empty id); section-7.5 entity/attribute regexes on all write paths;
16 KiB inline cap -> `BLOB_TOO_LARGE`; Appendix B retriable registry
(LEASE_LOST/STORAGE/PARTIAL/ARTIFACT_UNAVAILABLE) serialized by the CLI
with retriable+details; one-log-one-project binding (`PROJECT_NOT_FOUND`
on mismatch, incl. as-of reads; checkpoint set-if-unset). Registry
updated: C-301/313/905 shipped, C-109 repointed; `docs/PROGRAM-STATE.md`
updated; **130 tests green**; pushed as `a1cd6b9`.

**What didn't happen.**
1. The existing suite violated its own new idem-key rule in dozens of
   places (short literal keys, keys built from raw text containing
   spaces). Mechanically padded to 8–128 printable, uniqueness preserved
   where uniqueness was load-bearing (kill9, idempotency replay tests).
2. Full JSON-Schema semantics (additionalProperties, minItems,
   $ref/$defs) are schema-file+test-only, not enforced by ops. The
   mini-validator in tests is hand-rolled; not a vendored engine (stdlib
   invariant).
3. Runtime accepts `0.x` while the schema files say const `0.1` — the
   discrepancy is recorded in intent-work/wp3.md, not hidden.

**Would the ideal state have helped?** No direct new evidence here: WP3
is an internal boundary fix; its value is indirect (WP4/WP8 consume
schemas/errors; hooks no longer write to wrong-project logs). Already
demonstrated the ideal-state test from the previous entry remains the
crash-resume incident.

**Suggestions.**
- Add a test rule: every request the suite builds must pass the shipped
  schema files (dogfood the validator).
- Hooks/adapters must read the project bound in the log (done in WP3:
  hook now uses log meta), never guess from cwd.
- Record the 0.x deviation and schema-only enforcement in the spec or
  ADR so future implementers don't re-litigate.
