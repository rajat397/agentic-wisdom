# Independent eval auditor (WP11, docs/22)

Separate-context rule: the auditor reads only artifacts — a bench results
JSON file (metric envelopes from `wisdom.bench.metrics`), an optional
pinned corpus and pre-registration file. It never imports the candidate's
scoring code, never mutates the log under test, and cannot fix anything —
it reports.

Pre-registration: the criteria below are fixed in `audit.py` before any
results are produced. Changing a criterion is a new checker version and
must be recorded in docs/25 with the date and reason. A run-level
pre-registration is a JSON file: `{"corpus_sha256": "...", "commit": "..."}`.

## Procedure (docs/22 minimum, in-repo checker)

1. **Honesty (P0):** every envelope carries `metric`, `value`, `k`,
   `ci95`, `n`, `denominator`, `weighting`, `versions`, `date`;
   `value == k/n` exactly (×100 for DC100/RC100, ×1000 for M5-LU per
   §16.6; degenerate n=0 only as k=0/value=0/ci95=[0,scale]); `ci95` ordered,
   containing `value`, within `[0, scale]`; types valid, `0 <= k <= n`.
   A fabricated envelope (e.g. missing `k`, invented `value`) is `invalid`.
2. **Pins (P0):** `--corpus <file>` records its sha256; `--prereg <file>`
   must match corpus hash and candidate commit; `--commit <sha>` must
   appear in the results.
3. **Baseline first:** `--baseline <results.json> --baseline-cmd "<cmd>"`
   reproduces the baseline before the candidate is judged; an
   unreproduced baseline makes the verdict `invalid`.
4. **Reproduction:** `--reproduce-cmd "<cmd>" --seeds N` (N≥3) runs the
   command N times; values must be identical across seeds and inside the
   reported CI95, else `not_reproduced`.
5. **Verdict:** `reproduced | partially_reproduced | not_reproduced |
   invalid` (docs/22 shape, `auditor/report.schema.json`). Envelope-valid
   but unreproduced is `partially_reproduced`, never a pass claim.
   `reproduced` means every n>0 metric reproduced identical-across-seeds
   inside its reported CI95, every n=0 metric reproduced as 0.0, all pins
   matched, and the baseline reproduced with n>0 evidence; n=0 metrics
   alone never carry a `reproduced` verdict.

Declared leakage checks are always `suspect` from artifacts alone:
contamination is never certified clean by a hash match (the match is
reported as evidence), and same-party production cannot be determined
from supplied artifacts. Findings carry `claim`, `evidence`,
`what_would_falsify_it`, and the exact `repro_command` (the audit argv).
Reproduced payloads are validated whole — any invalid or duplicate
entry fails reproduction (fail-closed), including helper metrics absent
from the candidate set.

Verdicts are deterministic: same inputs give identical verdicts
(docs/22 wording); findings are identical except `repro_command` paths.
Bytes differ across paths/hosts because `repro_command` embeds the
invocation argv and `environment` carries host facts; environment date
is the latest envelope instant (parsed and normalized; mixed
naive/aware formats compare by instant). The schema's date pattern is
shape-only (e.g. Feb-31 passes the pattern); calendar validity is
enforced by the auditor's validator, so schema-plus-validator is the
contract. Per-row verdicts: `match` = reproduced inside CI (n>0) or
audited 0.0 for n=0 with no contradiction; `mismatch` = reproduced
contradicts the reported envelope; `insufficient` = n=0 with no
contradiction, or not reproduced at all.

Run: `python3 auditor/audit.py <results.json> [--corpus F] [--prereg F]
[--commit SHA] [--reproduce-cmd CMD --seeds 3] [--baseline F --baseline-cmd CMD]`
(exit 0 iff reproduced/partially_reproduced, else 1; exit 2 on usage
errors such as missing arguments — argparse's contract, deliberately
outside the JSON-report guarantee). Metric identity is the exact raw
(metric, denominator, weighting) tuple: padding is significant, and the
value scale follows the raw metric spelling (e.g. a trailing space
takes `"M4-DC100 "` out of the ×100 class).

## Assembling a results file

The results JSON is `{"metrics": [<envelopes>], "candidate_commit": "<sha>"}`
where envelopes come from the `wisdom.bench.metrics` producers and
`candidate_commit` is the candidate's git commit (`git rev-parse HEAD`,
7–40 hex chars, case-insensitive). `--commit` must equal that field
(structured pin) and the pre-registration's commit. Without a pre-reg
matching corpus/commit and a reproduced baseline, the verdict caps at
`partially_reproduced` (fail-closed): a bare `--commit` alone never
yields `reproduced`.

## Status

This checker + seeded-artifact acceptance tests
(`tests/test_auditor_acceptance.py`) are the in-repo procedure. WP11's
acceptance — a first published audit report on WP10 numbers, signed by a
separate-context party — is **outstanding** (docs/24 records WP11 as
partial): in-repo runs are rehearsal, not sign-off.
