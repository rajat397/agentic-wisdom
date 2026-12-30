"""Independent eval auditor (docs/22): judge bench results without owning them.

Separate-context rule: this checker reads only artifacts (results JSON,
optional pinned corpus + pre-registration file) and never imports the
candidate's scoring code. Procedure (docs/22 minimum):

1. Integrity/honesty: every envelope carries metric, value, CI95, k, n,
   denominator, weighting, versions, date; value == k/n exactly (x100 for
   DC100/RC100, x1000 for M5-LU per §16.6); CI ordered and containing
   value. Degenerate n=0 envelopes are valid only as k=0, value=0,
   ci95=[0,scale] (no evidence). Any other gap = P0 `invalid`.
2. Pins: --corpus sha256 recorded; --prereg {corpus_sha256, commit} must
   match the corpus/candidate, else P0. --commit must appear in results.
3. Reproduction: --reproduce-cmd run --seeds times (>=3): values must be
   identical across seeds and inside the reported CI95, else P1
   `not_reproduced`. --baseline + --baseline-cmd reproduce the baseline
   first; unreproduced baseline invalidates the comparison.
4. Verdict: reproduced | partially_reproduced (valid, unreproduced) |
   not_reproduced | invalid. Exit 0 iff reproduced/partially_reproduced.
   check_report itself is crash-proof on artifact shapes (wrapper guard);
   main adds load/emit guards around it.

Findings carry claim/evidence/what_would_falsify_it plus the exact repro
command (the audit argv itself). Deterministic: environment date is the
latest envelope date, hardware/versions are host facts.
"""

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shlex
import subprocess
import sys
from pathlib import Path

# Last-resort emission when even the fallback report cannot serialize:
# minimal schema-valid constant (all required top-level fields present).
_MINIMAL_INVALID_JSON = (
    '{"verdict":"invalid","corpus":{"id":null,"sha256":null},'
    '"candidate":{"commit":null,"system":null},"metrics":[],'
    '"baseline_reproduced":null,"leakage_checks":[],'
    '"findings":[],"disputes":[],'
    '"environment":{"hardware":"","versions":{},"date":null}}')

_REQUIRED = ("metric", "value", "k", "ci95", "n", "denominator",
             "weighting", "versions", "date")


def _json_safe(v, _depth=0):
    """Recursively stringify non-finite floats / exotic values so report
    evidence always strict-JSON serializes (R10 F4)."""
    if _depth > 50:
        return "<deep>"
    if isinstance(v, float) and not math.isfinite(v):
        return str(v)
    if isinstance(v, dict):
        return {str(k): _json_safe(val, _depth + 1) for k, val in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x, _depth + 1) for x in v]
    if isinstance(v, (str, int, bool)) or v is None:
        return v
    return _safe_str(v)


def _finding(severity, metric, claim, evidence, falsifier, repro, identity=None):
    f = {"severity": severity, "metric": str(metric), "claim": claim,
         "evidence": _json_safe(evidence), "what_would_falsify_it": falsifier,
         "repro_command": repro}
    if identity is not None:
        f["_identity"] = identity  # internal attribution; stripped at emit
    return f


def _is_num(x):
    # Bounded: huge ints/NaN/Infinity from crafted artifacts must fail
    # validation as findings, never crash float conversion downstream.
    import math
    if isinstance(x, bool):
        return False
    if isinstance(x, int):
        return abs(x) < 2**53
    if isinstance(x, float):
        return math.isfinite(x) and abs(x) < 2**53
    return False


def _identity(env):
    """Metric identity: (metric, denominator, weighting) — per-tier and
    per-weighting envelopes coexist (R4 F4 / R5 F4)."""
    return (env.get("metric"), env.get("denominator"), env.get("weighting"))


def _scale(name):
    if str(name).endswith(("DC100", "RC100")):
        return 100.0
    if str(name) == "M5-LU":
        return 1000.0  # §16.6 per-1000-writes rate
    return 1.0


def _validate_envelope(env, repro):
    """Strict §16.1 honesty check. Returns (findings, normalized-or-None)."""
    _raw = env.get("metric", "<unnamed>") if isinstance(env, dict) else "<unnamed>"
    name = _raw if isinstance(_raw, str) else repr(_raw)
    out = []
    if not isinstance(env, dict):
        return [_finding("P0", name, "metric entry is not an object",
                         type(env).__name__, "entry is a JSON object", repro)], None
    for key in _REQUIRED:
        if key not in env:
            out.append(_finding("P0", name, f"envelope missing {key}",
                                f"missing key {key!r}",
                                f"envelope carries {key}", repro))
    metric, value = env.get("metric"), env.get("value")
    k, n, ci = env.get("k"), env.get("n"), env.get("ci95")
    if not (isinstance(metric, str) and metric.strip()):
        out.append(_finding("P0", name, "metric must be a non-empty string",
                            repr(metric), "metric is a non-empty string", repro))
    for key in ("denominator", "weighting"):
        if key in env and not (isinstance(env[key], str) and env[key].strip()):
            out.append(_finding("P0", name, f"{key} must be a non-empty string",
                                repr(env[key]), f"{key} is a non-empty string", repro))
    versions = env.get("versions")
    if "versions" in env and not (isinstance(versions, dict)
                                  and all(isinstance(versions.get(k), str)
                                          and versions.get(k).strip()
                                          for k in ("system", "harness", "model"))):
        out.append(_finding("P0", name,
                            "versions must pin system/harness/model strings",
                            repr(versions), "versions pins system/harness/model",
                            repro))
    date = env.get("date")
    date_ok = False
    if isinstance(date, str) and len(date) >= 10:
        try:
            import datetime
            datetime.datetime.fromisoformat(date.replace("Z", "+00:00"))
            # One shared grammar with report.schema.json (R6 F3): seconds
            # required when a time is present; calendar validity via parse.
            date_ok = bool(re.fullmatch(
                r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
                r"(T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9].*)?", date))
        except ValueError:
            date_ok = False
    if "date" in env and not date_ok:
        out.append(_finding("P0", name, "date must be ISO YYYY-MM-DD...",
                            repr(date), "date is an ISO timestamp", repro))
    nums_ok = _is_num(k) and _is_num(n) and _is_num(value) \
        and float(k).is_integer() and float(n).is_integer() and n >= 0 and k >= 0
    if any(x in env for x in ("k", "n", "value")) and not nums_ok:
        out.append(_finding("P0", name, "k/n/value must be numeric, k<=n, n>=0",
                            {"k": k, "n": n, "value": value},
                            "integral k,n with 0<=k<=n and numeric value", repro))
    if nums_ok:
        scale = _scale(name)
        if n == 0:
            # Degenerate honest-empty envelope (producers emit it when a
            # denominator is empty): no evidence, never a perfect score.
            if not (k == 0 and value == 0.0 and isinstance(ci, list)
                    and len(ci) == 2 and _is_num(ci[0]) and _is_num(ci[1])
                    and abs(ci[0]) <= 1e-9 and abs(ci[1] - scale) <= 1e-9):
                out.append(_finding(
                    "P0", name, "n=0 envelope must be k=0, value=0, ci95=[0,scale]",
                    {"k": k, "value": value, "ci95": ci, "scale": scale},
                    "empty-denominator envelopes claim no evidence", repro))
        else:
            if k > n:
                out.append(_finding("P0", name, "k exceeds n", {"k": k, "n": n},
                                    "k <= n", repro))
            expected = scale * k / n
            if abs(value - expected) > 1e-6 * scale:
                out.append(_finding(
                    "P0", name, "value does not equal k/n",
                    {"value": value, "k": k, "n": n, "expected": expected},
                    "value == k/n computed from the same counts", repro))
    scale = _scale(name)
    if "ci95" in env:
        if not (isinstance(ci, list) and len(ci) == 2 and _is_num(value)
                and all(_is_num(c) for c in ci)
                and 0 <= ci[0] < ci[1] <= scale and ci[0] <= value <= ci[1]):
            out.append(_finding(
                "P0", name, "ci95 must be ordered, contain value, lie in [0, scale]",
                {"ci95": ci, "value": value, "scale": scale},
                "lo <= value <= hi within [0, scale]", repro))
    return out, (None if out else env)


def _run_reproduce(cmd, seeds, repro):
    """Run cmd `seeds` times; return (values-by-metric, findings, ran_ok)."""
    if not isinstance(cmd, str):
        return {}, [_finding("P1", "ALL", "reproduction command unparsable",
                             f"cmd type {type(cmd).__name__}",
                             "reproduction command is a string argv",
                             repro)], False
    try:
        argv = shlex.split(cmd)
    except (ValueError, TypeError) as err:
        return {}, [_finding("P1", "ALL", "reproduction command unparsable",
                             f"{type(err).__name__}: {err}"[:300],
                             "reproduction command parses as argv", repro)], False
    if not argv or any("\x00" in a for a in argv):
        return {}, [_finding(
            "P1", "ALL", "reproduction command is empty or contains NUL",
            {"argv": _safe_str(argv)[:200]},
            "non-empty NUL-free argv", repro)], False
    by_metric, findings = {}, []
    for _ in range(seeds):
        try:
            r = subprocess.run(argv, capture_output=True, text=True,
                               check=False, timeout=60)
        except UnicodeDecodeError as err:
            findings.append(_finding(
                "P1", "ALL", "reproduction output not decodable as UTF-8",
                {"argv": argv, "error": f"{type(err).__name__}: {err}"[:300]},
                "reproduction output is valid UTF-8", repro))
            return {}, findings, False
        except (OSError, ValueError, IndexError) as err:
            findings.append(_finding(
                "P1", "ALL", "reproduction command failed to launch",
                {"argv": argv, "error": f"{type(err).__name__}: {err}"[:300]},
                "reproduction executable exists and starts", repro))
            return {}, findings, False
        except subprocess.TimeoutExpired:
            findings.append(_finding(
                "P1", "ALL", "reproduction command timed out (60s)",
                {"argv": argv}, "reproduction completes within 60s", repro))
            return {}, findings, False
        if r.returncode != 0:
            findings.append(_finding(
                "P1", "ALL", "reproduction command failed",
                {"argv": argv, "returncode": r.returncode, "stderr": r.stderr[-300:]},
                "reproduction command exits 0 and prints metrics JSON", repro))
            return {}, findings, False
        try:
            payload = json.loads(r.stdout)
        except (json.JSONDecodeError, ValueError, RecursionError,
                MemoryError) as err:
            findings.append(_finding("P1", "ALL", "reproduction output is not JSON",
                                     str(err)[:200], "stdout parses as metrics JSON", repro))
            return {}, findings, False
        if isinstance(payload, dict):
            entries = payload.get("metrics")
        elif isinstance(payload, list):
            entries = payload
        else:
            entries = None
        if not isinstance(entries, list):
            findings.append(_finding(
                "P1", "ALL", "reproduction payload is not a metrics list",
                type(payload).__name__,
                "stdout is {metrics:[...]} or a bare metrics list", repro))
            return {}, findings, False
        seen_repro = set()
        for e in entries:
            # Reproduced envelopes face the same honesty gate as reported ones.
            # String-typed entries are identity-tagged AND keyed regardless of
            # validation outcome (so invalid reproduced envelopes attribute
            # mismatch to the right tier); unhashable shapes are skipped —
            # already P1-invalid above.
            ident = _identity(e) if isinstance(e, dict) and all(
                isinstance(e.get(k), str) and e.get(k).strip()
                for k in ("metric", "denominator", "weighting")) else None
            vf, _ok = _validate_envelope(e, repro)
            for f in vf:
                tagged = {**f, "severity": "P1",
                          "claim": f"reproduced envelope invalid: {f['claim']}"}
                if ident is not None:
                    tagged["_identity"] = ident
                findings.append(tagged)
            if ident is not None:
                if ident in seen_repro:
                    findings.append(_finding(
                        "P1", e["metric"],
                        "duplicate metric identity in reproduced payload",
                        {"metric": e["metric"],
                         "denominator": e.get("denominator"),
                         "weighting": e.get("weighting")},
                        "each (metric, denominator, weighting) appears once per run",
                        repro, identity=ident))
                seen_repro.add(ident)
                if _is_num(e.get("value")):
                    by_metric.setdefault(ident, []).append(e["value"])
    return by_metric, findings, True


def _reproduce_against(envs, cmd, seeds, repro):
    """Compare reproduced values to reported envelopes. Returns (findings, audited)."""
    findings, audited = [], {}
    # Launch first so empty/unparsable claims stay visible even when the
    # seed count is invalid (R10 F5).
    by_metric, run_findings, ran = _run_reproduce(cmd, seeds, repro)
    findings.extend(run_findings)
    if seeds < 3:
        findings.append(_finding("P0", "ALL", "reproduction needs >= 3 seeds (docs/22)",
                                 {"seeds": seeds}, "at least 3 seeds declared", repro))
        return findings, audited
    if not ran:
        return findings, audited
    for env in envs:
        name = env["metric"]
        ident = _identity(env)
        vals = by_metric.get(ident, [])
        if not vals:
            findings.append(_finding("P1", name, "metric missing from reproduction",
                                     {"reproduced": sorted(str(k) for k in by_metric)},
                                     "reproduction reports the metric", repro,
                                     identity=ident))
            continue
        audited[ident] = vals[0]
        if any(abs(v - vals[0]) > 1e-9 for v in vals):
            findings.append(_finding("P1", name, "reproduction not deterministic across seeds",
                                     {"values": vals},
                                     "identical value on every seed", repro,
                                     identity=ident))
        if env["n"] == 0:
            # No evidence: reproduced value must also be 0 (CI is maximally
            # wide [0,scale], so CI containment alone would rubber-stamp).
            if any(abs(v) > 1e-9 for v in vals):
                findings.append(_finding(
                    "P1", name, "n=0 metric reproduced with non-zero value",
                    {"values": vals},
                    "n=0 metrics reproduce as 0.0 (no evidence)", repro,
                    identity=ident))
            continue
        lo, hi = env["ci95"]
        if not (lo - 1e-9 <= vals[0] <= hi + 1e-9):
            findings.append(_finding("P1", name, "reproduced value outside reported CI95",
                                     {"audited": vals[0], "ci95": env["ci95"],
                                      "reported": env["value"]},
                                     "audited value inside reported CI95", repro,
                                     identity=ident))
    return findings, audited


def _safe_str(v, limit=200):
    if isinstance(v, str):
        return v
    try:
        return repr(v)[:limit]
    except Exception:
        return "<unrepresentable>"


def _fallback_report(repro_command, err, *, corpus=None, corpus_sha256=None,
                       commit=None):
    """Schema-shaped invalid report for artifact-triggered failures.

    Total function (R9 F3): every param sanitization is itself guarded —
    mistyped/exploding direct-API objects degrade to null/safe strings.
    """
    repro_safe = _safe_str(repro_command)
    try:
        corpus_id = Path(corpus).name \
            if isinstance(corpus, (str, os.PathLike)) else None
    except Exception:
        corpus_id = None
    try:
        commit_s = commit.lower() if isinstance(commit, str) else None
    except Exception:
        commit_s = None
    try:
        evidence = f"{type(err).__name__}: {err}"[:300]
    except Exception:
        evidence = "<unprintable exception>"
    return {
        "verdict": "invalid",
        "corpus": {"id": corpus_id,
                   "sha256": corpus_sha256 if isinstance(corpus_sha256, str)
                   else None},
        "candidate": {"commit": commit_s,
                      "system": None},
        "metrics": [],
        "baseline_reproduced": None,
        "leakage_checks": [],
        "findings": [_finding(
            "P0", "ALL", "auditor could not process artifacts",
            evidence,
            "artifacts parse and audit without internal errors",
            repro_safe)],
        "disputes": [],
        "environment": {"hardware": f"{platform.system()} {platform.machine()}",
                        "versions": {"python": platform.python_version(),
                                     "auditor": "audit.py-docs22"},
                        "date": None},
    }


def check_report(results, *, repro_command, corpus=None, corpus_sha256=None,
                 prereg=None, commit=None, reproduce_cmd=None, seeds=3,
                 baseline=None, baseline_cmd=None):
    """Crash-proof boundary (R7 F5 decision): crafted artifact shapes
    yield a schema-shaped invalid report, never an exception.

    Params are sanitized once here (R9 F1): repro_command/sha/commit
    become safe strings (mistyped commits fail the hex-format gate in
    the impl rather than leaking non-strings into the report).
    """
    repro_s = _safe_str(repro_command)
    # Non-string pins become sentinels that fail their gates (R10 F3):
    # an int commit stringifying to hex digits must not earn pin credit.
    sha_s = None if corpus_sha256 is None else (
        corpus_sha256 if isinstance(corpus_sha256, str) else "<non-string sha>")
    commit_s = commit if (commit is None or isinstance(commit, str)) \
        else "<non-string commit>"
    try:
        return _check_report_impl(
            results, repro_command=repro_s, corpus=corpus,
            corpus_sha256=sha_s, prereg=prereg, commit=commit_s,
            reproduce_cmd=reproduce_cmd, seeds=seeds,
            baseline=baseline, baseline_cmd=baseline_cmd)
    except Exception as err:  # never raise on artifact shapes (BaseException propagates)
        return _fallback_report(repro_s, err, corpus=corpus,
                                corpus_sha256=sha_s, commit=commit_s)


def _check_report_impl(results, *, repro_command, corpus=None, corpus_sha256=None,
                 prereg=None, commit=None, reproduce_cmd=None, seeds=3,
                 baseline=None, baseline_cmd=None):
    findings = []
    if not isinstance(seeds, int) or isinstance(seeds, bool):
        findings.append(_finding("P0", "ALL", "seeds must be an integer",
                                 repr(seeds)[:100],
                                 "integer seed count for reproduction",
                                 repro_command))
        seeds = 3
    metrics_in = results.get("metrics") if isinstance(results, dict) else None
    valid = []
    if not isinstance(metrics_in, list) or not metrics_in:
        findings.append(_finding("P0", "ALL", "results carry no metrics list",
                                 type(metrics_in).__name__,
                                 "non-empty metrics list", repro_command))
    else:
        seen_ids = set()
        for env in metrics_in:
            f, ok = _validate_envelope(env, repro_command)
            findings.extend(f)
            if ok is not None:
                if _identity(ok) in seen_ids:
                    findings.append(_finding(
                        "P0", ok["metric"],
                        "duplicate metric identity in candidate results",
                        {"metric": ok["metric"],
                         "denominator": ok.get("denominator"),
                         "weighting": ok.get("weighting")},
                        "each (metric, denominator, weighting) appears once",
                        repro_command))
                seen_ids.add(_identity(ok))
                valid.append(ok)

    raw_disputes = results.get("disputes", []) if isinstance(results, dict) else []
    disputes = []
    if not isinstance(raw_disputes, list):
        findings.append(_finding("P1", "ALL", "disputes must be a list",
                                 type(raw_disputes).__name__,
                                 "disputes is a list of claim+evidence objects",
                                 repro_command))
    else:
        dropped = 0
        for d in raw_disputes:
            if isinstance(d, dict) and isinstance(d.get("claim"), str) \
                    and d["claim"] and "evidence" in d:
                disputes.append({"claim": d["claim"],
                                 "evidence": _json_safe(d["evidence"])})
            else:
                dropped += 1
        if dropped:
            findings.append(_finding(
                "P1", "ALL", f"malformed disputes dropped: {dropped}",
                {"dropped": dropped},
                "each dispute is an object with string claim and evidence",
                repro_command))

    audited, metric_verdicts = {}, {}
    baseline_reproduced = None
    if baseline is not None and baseline_cmd is not None:
        bf, benvs = [], []
        bmetrics = baseline.get("metrics") if isinstance(baseline, dict) else None
        if not isinstance(bmetrics, list) or not bmetrics:
            bf.append(_finding("P0", "ALL", "baseline carries no metrics",
                               type(bmetrics).__name__,
                               "non-empty baseline metrics list", repro_command))
        else:
            bseen = set()
            for env in bmetrics:
                f, ok = _validate_envelope(env, repro_command)
                bf.extend(f)
                if ok is not None:
                    if _identity(ok) in bseen:
                        bf.append(_finding(
                            "P0", ok["metric"],
                            "duplicate metric identity in baseline results",
                            {"metric": ok["metric"],
                             "denominator": ok.get("denominator"),
                             "weighting": ok.get("weighting")},
                            "each (metric, denominator, weighting) appears once",
                            repro_command))
                    bseen.add(_identity(ok))
                    benvs.append(ok)
            rf_b, _ = _reproduce_against(benvs, baseline_cmd, seeds, repro_command)
            bf.extend(rf_b)  # merge: validation findings are never discarded
            if benvs and all(e["n"] == 0 for e in benvs):
                bf.append(_finding(
                    "P1", "ALL", "baseline carries no evidence (all metrics n=0)",
                    {"metrics": [e["metric"] for e in benvs]},
                    "baseline reproduced with n>0 evidence", repro_command))
        findings.extend(bf)
        baseline_reproduced = not bf
    elif baseline_cmd is not None:
        findings.append(_finding("P1", "ALL", "baseline command given but no baseline results",
                                 "baseline_cmd supplied without baseline",
                                 "baseline results supplied with a baseline command",
                                 repro_command))
        baseline_reproduced = False
    elif baseline is not None:
        findings.append(_finding("P1", "ALL", "baseline results given but no baseline command",
                                 "baseline not reproduced",
                                 "baseline reproduced before candidate judged", repro_command))
        baseline_reproduced = False

    cand_findings = []
    if reproduce_cmd is not None and valid:
        rf, audited = _reproduce_against(valid, reproduce_cmd, seeds, repro_command)
        cand_findings.extend(rf)
        findings.extend(rf)

    commit_norm = commit.lower() if isinstance(commit, str) else None
    # Pin typing is strict (R10 F1-F3): supplied-but-empty/mistyped pins are
    # P0 findings, never silently absent, and never earn pin credit.
    commit_format_ok = True
    if commit is not None and not re.fullmatch(r"[0-9a-fA-F]{7,40}", commit or ""):
        commit_format_ok = False
        findings.append(_finding("P0", "ALL", "commit must be 7-40 hex chars",
                                 {"commit": commit},
                                 "commit pin is a git short/full SHA", repro_command))
    sha_format_ok = True
    if corpus_sha256 is not None \
            and not re.fullmatch(r"[0-9a-fA-F]{64}", corpus_sha256 or ""):
        sha_format_ok = False
        findings.append(_finding("P0", "ALL", "corpus sha256 must be 64 hex chars",
                                 {"sha256": corpus_sha256},
                                 "corpus sha256 is a SHA-256 hex digest",
                                 repro_command))
    if prereg is not None and not isinstance(prereg, dict):
        findings.append(_finding("P0", "ALL", "pre-registration is not an object",
                                 type(prereg).__name__,
                                 "prereg JSON object with corpus_sha256+commit",
                                 repro_command))
        prereg = None
    if prereg is not None:
        for _key in ("corpus_sha256", "commit"):
            if not isinstance(prereg.get(_key), str) or not prereg.get(_key):
                findings.append(_finding(
                    "P0", "ALL",
                    f"pre-registration {_key} must be a non-empty string",
                    {"key": _key, "value": prereg.get(_key)},
                    "prereg carries string corpus_sha256 and commit",
                    repro_command))
        if corpus_sha256 is not None \
                and isinstance(prereg.get("corpus_sha256"), str) \
                and prereg["corpus_sha256"] \
                and prereg["corpus_sha256"].lower() != str(corpus_sha256).lower():
            findings.append(_finding("P0", "ALL", "corpus hash does not match pre-registration",
                                     {"prereg": prereg["corpus_sha256"],
                                      "actual": corpus_sha256},
                                     "corpus sha256 equals the pre-registered hash",
                                     repro_command))
        if isinstance(prereg.get("commit"), str) and prereg.get("commit") \
                and commit_norm \
                and prereg["commit"].lower() != commit_norm:
            findings.append(_finding("P0", "ALL", "commit does not match pre-registration",
                                     {"prereg": prereg["commit"], "actual": commit},
                                     "candidate commit equals the pre-registered commit",
                                     repro_command))
    commit_found = bool(commit_norm) and isinstance(results, dict) \
        and isinstance(results.get("candidate_commit"), str) \
        and results["candidate_commit"].lower() == commit_norm
    if commit is not None and commit_format_ok and not commit_found:
        findings.append(_finding("P0", "ALL", "candidate commit not found in results",
                                 {"commit": commit},
                                 "results pin the candidate commit in a structured field",
                                 repro_command))

    # Fail-closed pins (docs/22 procedure minimum): `reproduced` requires a
    # pre-registration-matched corpus, a matched commit, and a reproduced
    # baseline. Missing pins cap the verdict and are named in findings.
    prereg_corpus_ok = bool(prereg and sha_format_ok and corpus_sha256
                            and isinstance(prereg.get("corpus_sha256"), str)
                            and prereg.get("corpus_sha256").lower() == str(corpus_sha256).lower())
    prereg_commit_ok = bool(prereg and commit_norm
                            and isinstance(prereg.get("commit"), str)
                            and prereg["commit"].lower() == commit_norm)
    missing_pins = []
    if not prereg_corpus_ok:
        missing_pins.append("corpus pin (corpus+prereg sha256 match)")
    if not (prereg_commit_ok and commit_found):
        missing_pins.append("commit pin (prereg+structured commit match)")
    if baseline_reproduced is not True:
        missing_pins.append("baseline reproduction")
    pins_ok = not missing_pins

    for env in valid:
        name = env["metric"]
        ident = _identity(env)
        if env["n"] == 0:
            # Honest empty: insufficient — unless reproduction contradicted
            # it (audited != 0), which must surface as mismatch (R4 F3).
            # Attribution is by identity, never bare metric name (R5 F2).
            if ident in audited and any(f.get("_identity") == ident
                                        for f in cand_findings):
                metric_verdicts[ident] = "mismatch"
            else:
                metric_verdicts[ident] = "insufficient"
        elif reproduce_cmd is None:
            metric_verdicts[ident] = "insufficient"
        elif ident in audited and any(f.get("_identity") == ident
                                      for f in cand_findings):
            metric_verdicts[ident] = "mismatch"
        elif ident in audited:
            metric_verdicts[ident] = "match"
        else:
            metric_verdicts[ident] = "insufficient"

    all_n0 = bool(valid) and all(e["n"] == 0 for e in valid)
    if any(f["severity"] == "P0" for f in findings) or baseline_reproduced is False:
        verdict = "invalid"
    elif reproduce_cmd is not None and cand_findings:
        verdict = "not_reproduced"
    elif reproduce_cmd is not None and pins_ok and all_n0:
        verdict = "partially_reproduced"
        findings.append(_finding(
            "P1", "ALL", "all metrics n=0: no evidence to reproduce",
            {"metrics": [e["metric"] for e in valid]},
            "at least one metric with n>0 reproduced", repro_command))
    elif reproduce_cmd is not None and pins_ok:
        verdict = "reproduced"
    elif reproduce_cmd is not None:
        verdict = "partially_reproduced"
        findings.append(_finding(
            "P1", "ALL",
            "reproduction unpinned: missing " + ", ".join(missing_pins),
            {"missing": missing_pins},
            "corpus+prereg+commit pins match and baseline reproduced",
            repro_command))
    else:
        verdict = "partially_reproduced"

    system = next((e["versions"].get("system") for e in valid
                   if isinstance(e.get("versions"), dict)), None)
    # environment.date = latest envelope instant (parsed, not lexicographic)
    import datetime as _dt
    _parsed = []
    for e in valid:
        _raw = e.get("date")
        if isinstance(_raw, str):
            try:
                _dtv = _dt.datetime.fromisoformat(_raw.replace("Z", "+00:00"))
                # Normalize naive (date-only) to aware UTC so mixed-format
                # envelope sets compare by instant instead of crashing (R8 F1).
                if _dtv.tzinfo is None:
                    _dtv = _dtv.replace(tzinfo=_dt.timezone.utc)
                _parsed.append(_dtv)
            except ValueError:
                pass
    env_date = (max(_parsed).isoformat().replace("+00:00", "Z")
                if _parsed else None)
    leakage = [{
        "check": "test-set contamination",
        "result": "suspect",  # never "clean" from artifacts alone (hash = evidence, not proof)
        "evidence": (f"corpus sha256 matches pre-registered hash ({corpus_sha256}); "
                     "contamination itself not tested by this checker"
                     if prereg_corpus_ok
                     else "contamination not tested: corpus not "
                          "pre-registration-matched"),
    }, {
        "check": "baseline/candidate same-party",
        "result": "suspect",
        "evidence": "same-party production cannot be determined from supplied "
                    "artifacts; declared by the auditing party, not checked here",
    }]
    findings.sort(key=lambda f: (f["metric"], f["severity"], f["claim"]))
    return {
        "verdict": verdict,
        "corpus": {"id": Path(corpus).name if corpus else None,
                   "sha256": corpus_sha256},
        "candidate": {"commit": commit_norm, "system": system},
        "metrics": [{"id": e["metric"], "reported": e["value"],
                     "audited": audited.get(_identity(e)), "ci95": e["ci95"],
                     "n": e["n"], "denominator": e["denominator"],
                     "weighting": e["weighting"],
                     "verdict": metric_verdicts.get(_identity(e),
                                                     "insufficient")}
                    for e in valid],
        "baseline_reproduced": baseline_reproduced,
        "leakage_checks": leakage,
        "findings": [{k: v for k, v in f.items() if not k.startswith("_")}
                     for f in findings],
        "disputes": disputes,
        "environment": {"hardware": f"{platform.system()} {platform.machine()}",
                        "versions": {"python": platform.python_version(),
                                     "auditor": "audit.py-docs22"},
                        "date": env_date},
    }


def _loads_no_dup(text):
    """Strict JSON loads rejecting duplicate keys (R85 F7): parser-
    differential smuggling must not pin a different value than reviewed."""
    def _hook(pairs):
        obj = {}
        for _k, _v in pairs:
            if _k in obj:
                raise ValueError(f"duplicate JSON key: {_k!r}")
            obj[_k] = _v
        return obj
    return json.loads(text, object_pairs_hook=_hook)


def _read_capped(path, limit=16 * 1024 * 1024):
    import stat as _stat
    if not _stat.S_ISREG(Path(path).lstat().st_mode):
        raise ValueError(f"non-regular artifact file: {path}")
    with open(path, "rb") as _fh:
        data = _fh.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"artifact too large: {path}")
    return data.decode("utf-8")


def main(argv=None):
    try:
        argv = list(sys.argv[1:] if argv is None else argv)
        if not all(isinstance(a, str) for a in argv):
            argv = []  # non-str elements -> argparse usage error (exit 2)
    except Exception:
        argv = []  # uniterable argv -> argparse usage error (exit 2, documented)
    parser = argparse.ArgumentParser(prog="audit.py")
    parser.add_argument("results")
    parser.add_argument("--corpus", default=None)
    parser.add_argument("--prereg", default=None)
    parser.add_argument("--commit", default=None)
    parser.add_argument("--reproduce-cmd", default=None)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--baseline", default=None)
    parser.add_argument("--baseline-cmd", default=None)
    args = parser.parse_args(argv)

    try:
        repro_command = "python3 " + shlex.join(
            [str(Path(__file__).resolve()), *argv])
    except (RuntimeError, OSError):
        repro_command = "python3 audit.py"
    corpus_sha = None
    try:
        # Corpus first (R7 F2): its sha survives in the fallback even when
        # results parsing crashes. Supplied-but-empty paths are errors
        # (OSError -> guard), never silently absent (R10 F4).
        if args.corpus is not None:
            _h = hashlib.sha256()
            import stat as _stat
            if not _stat.S_ISREG(Path(args.corpus).lstat().st_mode):
                raise ValueError("non-regular corpus file")
            with open(args.corpus, "rb") as _cf:
                for _chunk in iter(lambda: _cf.read(65536), b""):
                    _h.update(_chunk)
            corpus_sha = _h.hexdigest()
        results = _loads_no_dup(_read_capped(Path(args.results)))
        prereg = _loads_no_dup(_read_capped(Path(args.prereg))) \
            if args.prereg is not None else None
        baseline = _loads_no_dup(_read_capped(Path(args.baseline))) \
            if args.baseline is not None else None
        report = check_report(
            results, repro_command=repro_command, corpus=args.corpus,
            corpus_sha256=corpus_sha, prereg=prereg, commit=args.commit,
            reproduce_cmd=args.reproduce_cmd, seeds=args.seeds,
            baseline=baseline, baseline_cmd=args.baseline_cmd)
    except Exception as err:
        # Boundary guard: crafted artifacts yield a JSON invalid report.
        report = _fallback_report(repro_command, err, corpus=args.corpus,
                                  corpus_sha256=corpus_sha, commit=args.commit)
    # Guarded emit (R7 F1): serialization inside the guard's protection;
    # ensure_ascii escapes lone surrogates instead of crashing print.
    try:
        out = json.dumps(report, ensure_ascii=True, sort_keys=True,
                         allow_nan=False)
    except Exception as err:
        try:
            out = json.dumps(_fallback_report(
                repro_command, err, corpus=args.corpus,
                corpus_sha256=corpus_sha, commit=args.commit),
                ensure_ascii=True, sort_keys=True, allow_nan=False)
        except Exception:
            out = _MINIMAL_INVALID_JSON  # last-resort constant emission
        report = {"verdict": "invalid"}
    try:
        sys.stdout.write(out + "\n")
        sys.stdout.flush()  # surface EPIPE here, not at interpreter shutdown
    except (OSError, ValueError):  # broken pipe / closed stdout / emit failures
        import contextlib
        with contextlib.suppress(Exception):
            _devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(_devnull, sys.stdout.fileno())
            sys.stdout = open(os.devnull, "w")
        return 1
    return 0 if report["verdict"] in ("reproduced", "partially_reproduced") else 1


if __name__ == "__main__":
    sys.exit(main())
