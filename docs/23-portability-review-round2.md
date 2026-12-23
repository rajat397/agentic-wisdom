# 23 - Portability adversarial review, rounds 1-2

Provenance: `adversarial-reviewer` subagent, 2026-12-24. Round 1 on cc7f8b6
(verdict FAIL: 1 P0, 4 P1, 5 P2, 1 P3); fixes in d79513d under explicit user
confirmation ("fix all P0, P1, P2, P3 exhaustively"); round 2 focused
re-review on d79513d.

## Round 2 verdict: PARTIAL (focused scope)

Claims 1-9 RESOLVED; claim 10 (CLI exit table) PARTIAL only for Appendix B
codes the code never emits. No original P0/P1 mechanism remains in the cited
paths.

Verified closures:
- Forged endorsements blocked by envelope op + no-parent_tx, datom trust,
  imported marker, and channel checks; ceiling never above recorded.
- Effective trust in tier-always filter, corroboration (>= system effective),
  and the W6 wisdom gate.
- verify: manifest tx_count/log_head, contiguous tx_seq, schema_version,
  inline id equality, datom schema, exact blob list + sha256.
- Import: marking inside the append transaction; full up-front validation
  including secret screening; failures mapped to WisdomError.
- Blobs verified and copied; `origin: imported` dynamic in recall.
- Awaiting-endorsement per datom; endorsement lifecycle bounded by as_of
  prefix and live asserts; canonical session-independent endorsement content;
  project_id persisted and exported.

## New findings from round 2 (pending user confirmation)

- **P2** CLI multi-target endorse: idempotency key uses only the first target,
  so endorsing [A] then [A,B] raises IDEMPOTENCY_MISMATCH; the printed hint
  omits `--role owner` while the CLI defaults role=user, so following the
  hint fails UNAUTHORIZED. Fix: key on digest of all targets+class; hint
  includes `--role owner`; add a CLI endorse test.
- **P3** Whole-import atomicity is per-transaction only (safe: partial states
  stay capped and re-import resumes idempotently; document the semantics).
- **P3** `effective_trusts` does one SELECT per imported datom (perf only).
- **P3** `set_meta(project_id)` runs before datom validation, so a failed
  first checkpoint can poison it; move after validation, keep first-wins.
- **P3** Repeat-endorse canonicality covers session only; harness/actor still
  vary. Canonicalize harness too (or scope the docstring claim).
- **P3 (literal)** Appendix B has 24 codes; the CLI table lacks the 13 never
  emitted. Add them for literal completeness.
- **Residual unknown** `ingest` bypasses secret screening: a transcript
  containing a secret shape would produce a log whose own export fails
  verification. Screen (skip secret-shaped parts) in the ingester.
