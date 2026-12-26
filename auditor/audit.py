"""Independent eval auditor (docs/22): check bench result envelopes.

Separate-context rule: this checker reads only a results JSON file (metric
envelopes produced by wisdom.bench.metrics) and never imports the candidate
implementation's scoring code paths beyond the envelope shapes. Criteria
are pre-registered here: metadata completeness (§16.1), value == k/n
(per-100 for DC100/RC100), and CI95 containment/ordering. Findings are
deterministic and each carries a repro command. Exit 0 = pass, 1 = fail.
"""

import json
import sys
from pathlib import Path

_REQUIRED = ("metric", "value", "ci95", "n", "denominator",
             "weighting", "versions", "date")


def _finding(severity, metric, code, message, expected, actual, repro):
    return {"severity": severity, "metric": metric, "code": code,
            "message": message, "expected": expected, "actual": actual,
            "repro": repro}


def check_report(results):
    findings = []
    metrics = results.get("metrics") if isinstance(results, dict) else None
    if not isinstance(metrics, list) or not metrics:
        return {"verdict": "fail", "findings": [_finding(
            "P0", "ALL", "no_metrics", "results carry no metrics list",
            "non-empty metrics", type(metrics).__name__,
            "python3 auditor/audit.py <results.json>")]}
    for env in metrics:
        name = env.get("metric", "<unnamed>") if isinstance(env, dict) else "<unnamed>"
        repro = f"python3 auditor/audit.py <results.json>  # metric={name}"
        if not isinstance(env, dict):
            findings.append(_finding("P0", name, "not_an_envelope",
                                     "metric entry is not an object",
                                     "object", type(env).__name__, repro))
            continue
        for key in _REQUIRED:
            if key not in env:
                findings.append(_finding(
                    "P0", name, "missing_metadata",
                    f"envelope missing {key}", key, None, repro))
        k, n, value = env.get("k"), env.get("n"), env.get("value")
        ci = env.get("ci95")
        if isinstance(k, (int, float)) and isinstance(n, (int, float)) and n > 0 \
                and isinstance(value, (int, float)):
            scale = 100.0 if str(name).endswith(("DC100", "RC100")) else 1.0
            expected = scale * k / n
            if abs(value - expected) > 0.02 * max(1.0, scale):
                findings.append(_finding(
                    "P0", name, "value_mismatch",
                    "value does not equal k/n (x100 scale for DC100/RC100)",
                    expected, value, repro))
        if isinstance(ci, list) and len(ci) == 2 and isinstance(value, (int, float)):
            lo, hi = ci
            if not (isinstance(lo, (int, float)) and isinstance(hi, (int, float))
                    and lo <= value <= hi and lo <= hi):
                findings.append(_finding(
                    "P0", name, "ci95_invalid",
                    "ci95 must be ordered and contain value",
                    f"lo <= {value} <= hi", ci, repro))
    findings.sort(key=lambda f: (f["metric"], f["code"]))
    return {"verdict": "fail" if findings else "pass", "findings": findings}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: audit.py <results.json>", file=sys.stderr)
        return 2
    results = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    report = check_report(results)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
