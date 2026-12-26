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
# replay the fixture into project A (any implementation under test):
python3 -m wisdom bench --project <A> --scenario interop/fixtures/exchange.jsonl
# export A, import into B as owner, then compare projections:
python3 -m wisdom export --project <A> --out /tmp/wisdom-exp
python3 -m wisdom import --project <B> --from /tmp/wisdom-exp --role owner
python3 interop/differ.py <A> <B>   # exit 0 iff equal
# reverse leg (C-803 both ways): export B, import into C, differ again
python3 -m wisdom export --project <B> --out /tmp/wisdom-exp-b
python3 -m wisdom import --project <C> --from /tmp/wisdom-exp-b --role owner
python3 interop/differ.py <B> <C>   # exit 0 iff equal
```

The differ is read-only and fail-closed: it copies each log to a
throwaway location before opening (originals never mutated, missing
paths never created), and missing/corrupt projects yield
`{"equal": false, "error": ...}` with exit 1. Precondition: quiesced
logs — stop writers / close the log before running differ; the copy is
point-in-time, not a live snapshot. Projection fields are
exactly `canonical_projections`' — `(e, a, v, valid_from, valid_to,
trust, rung, provenance_digest, conflicted)`. Freshness state and
`parent_tx` linkage are not in the projection; they are covered by the
C-801 re-export tests, so "differ equal" must not be read alone as
complete C-801/C-803 evidence yet (the WP13 gate remains external).

In-repo acceptance: `tests/test_wp13_prep.py` replays the fixture into
A, exports/imports to B, asserts the differ reports equal, then tampers
B and asserts the differ names the divergence.

## Status

Prep landed 2026-12-26. The WP13 gate (one **non-author** implementation
passing this exchange + the conformance registry) is external by design
(docs/24 §WP13) — internal runs are rehearsal, never the gate. Venue
drafts for soliciting that second implementation live in
`docs/28-venue-drafts.md` (drafts only; sending is operator-gated).
