# Independent eval auditor (WP11)

Separate-context rule: the auditor reads only a bench results JSON file
(metric envelopes from `wisdom.bench.metrics`). It never imports the
candidate's scoring code, never mutates the log under test, and cannot
fix anything — it reports.

Pre-registration: the criteria below are fixed in `audit.py` before any
results are produced. Changing a criterion is a new checker version and
must be recorded in docs/25 with the date and reason.

Checks (all P0 on failure):

1. Every metric envelope carries the full §16.1 metadata set
   (`metric`, `value`, `ci95`, `n`, `denominator`, `weighting`,
   `versions`, `date`).
2. `value` equals `k/n` (×100 scale for DC100/RC100) within tolerance —
   a fabricated value against its own counts is rejected.
3. `ci95` is ordered and contains `value`.

Outputs are deterministic: same input file, byte-identical report.
Every finding carries a `repro` command that re-runs the check.

Run: `python3 auditor/audit.py <results.json>` (exit 0 pass, 1 fail).
Report shape: `auditor/report.schema.json`.

This component is the in-repo acceptance harness (seeded-artifact
fixtures in `tests/test_auditor_acceptance.py`). The independent party
that signs published numbers runs outside this codebase's context
(docs/22); nothing here claims otherwise.
