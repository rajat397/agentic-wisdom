# Interop exchange fixtures (WP13)

Cross-implementation exchange, C-803 shape: authority written in one log
must survive export → import into another log with canonical projections
identical (shape-over-content digests — `wisdom.bench.metrics.
canonical_projections`). Trust caps and endorsement (§8.2) change only
`effective_trust`, recorded trust is compared.

## Fixture

`fixtures/exchange.jsonl` — a scripted boundary-event scenario
(checkpoints on user + tool channels, a promotion, a recall) replayed
through the public ops with `wisdom.bench.run_scenario`.

## Procedure

```bash
# replay the fixture into project A (any implementation under test)
# export A, import into B as owner, then compare projections:
python3 interop/differ.py <project-a> <project-b>   # exit 0 iff equal
```

In-repo acceptance: `tests/test_wp13_prep.py` replays the fixture into
A, exports/imports to B, asserts the differ reports equal, then tampers
B and asserts the differ names the divergence.

## Status

Prep landed 2026-12-26. The WP13 gate (one **non-author** implementation
passing this exchange + the conformance registry) is external by design
(docs/24 §WP13) — internal runs are rehearsal, never the gate. Venue
drafts for soliciting that second implementation live in
`docs/28-venue-drafts.md` (drafts only; sending is operator-gated).
