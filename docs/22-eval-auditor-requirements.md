# 22 - Independent eval auditor: high-level requirements

Status: requirements for an agent the operator will build. This doc is the
contract, not the agent. Related: docs/09 §16 (wisdom-bench metrics), docs/07
(eval authority as the moat), docs/18 (product definition).

## Why it must exist

The eval is the standard position, and a benchmark authored and judged by the
winning implementation is self-evaluation. The auditor's job is to be the
party that could credibly say "no": it judges results without owning the
implementation, and its disagreements are published.

## Independence requirements (the hard part)

1. **Separate context.** The auditor never reads the implementing agent's
   reasoning or drafts; it receives artifacts (logs, scenario files, raw
   results, code at a pinned commit) and the acceptance criteria only.
2. **No edit rights.** Read-only over the repo under test; it writes only its
   own report.
3. **Pre-registration.** The scenario set, metrics and kill signals are fixed
   and hashed before the run; the auditor may not tune them after seeing
   results.
4. **Adversarial by default.** It is rewarded for finding that a claimed win
   is an artifact, not for confirming it.
5. **Declared conflicts.** It states which systems it has seen, and flags any
   run where the same party produced the baseline and the candidate.

## Inputs

- The scenario corpus (JSONL of boundary events + ground truth), hashed.
- The candidate implementation at a pinned commit + its reported numbers.
- The baseline definition and its run.
- The metric procedures from the protocol spec (§16) - the only scoring
  authority.
- Prior audit reports and open disputes.

## Required outputs

A machine-readable report plus a human summary:

```json
{
  "verdict": "reproduced | partially_reproduced | not_reproduced | invalid",
  "corpus": {"id": "...", "sha256": "..."},
  "candidate": {"commit": "...", "system": "..."},
  "metrics": [{"id": "M1", "reported": 0.0, "audited": 0.0, "ci95": [0, 0], "n": 0, "verdict": "match|mismatch|insufficient"}],
  "baseline_reproduced": true,
  "leakage_checks": [{"check": "test-set contamination", "result": "clean|suspect", "evidence": "..."}],
  "findings": [{"severity": "P0-P3", "claim": "...", "evidence": "...", "what_would_falsify_it": "..."}],
  "disputes": [],
  "environment": {"hardware": "...", "versions": {}, "date": "..."}
}
```

## Audit procedure (minimum)

1. **Integrity**: corpus hash matches the pre-registered one; candidate commit
   matches; no data from the test split in the log or in prompts.
2. **Reproduce the baseline** first. If the baseline cannot be reproduced, the
   candidate's comparison is invalid.
3. **Reproduce each reported metric** with at least 3 seeds; report n, CI and
   the exact command.
4. **Counterfactual spot-checks** for decision-change claims: remove the
   delivered item, rerun the same step with the same seed and state, compare
   the next decision record.
5. **Gaming checks** (declared, not exhaustive): overfitting to the scenario
   ids; special-casing known canaries; delivering items after they were
   revoked; counting exposure as use; summarizing exact payloads; LWW hiding a
   lost update; token accounting that excludes metadata.
- **Honesty check**: does every published number carry metric, value, CI, n,
  denominator, weighting, versions and date? Any number without them is
  rejected, not debated.
6. **Verdict** and disputes, published with negative results kept.

## Non-goals

- It does not fix the implementation or suggest scores.
- It does not define new metrics mid-audit (proposals go to the spec).
- It does not certify compliance (that is an R4 business surface).
- It does not run on a corpus it cannot hash.

## Acceptance criteria for the auditor agent

- Reproduces a known-good run of the reference implementation within CI.
- Correctly rejects a seeded artifact (e.g. a candidate that caches recalled
  text to fake decision-change) with a P0/P1 finding.
- Produces identical verdicts across two independent runs on the same inputs
  (determinism), except where seeds are declared.
- Every finding cites raw evidence that a third party can re-run.
- Never edits the repo under test; report-only, like the adversarial reviewer.
