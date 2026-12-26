"""WP11 RED tests: independent auditor acceptance (docs/22 shape, in-repo slice)."""
import json
import subprocess
import sys
from pathlib import Path

from wisdom.bench.metrics import metric_envelope

AUDIT = Path(__file__).resolve().parents[1] / "auditor" / "audit.py"


def _run_audit(results: dict, tmp_path):
    p = tmp_path / "results.json"
    p.write_text(json.dumps(results))
    r = subprocess.run([sys.executable, str(AUDIT), str(p)],
                       capture_output=True, text=True, check=False)
    return r


def _good_results():
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="returned belief/wisdom items",
                          weighting="uniform")
    return {"metrics": [env]}


def test_auditor_accepts_known_good(tmp_path):
    # Envelope-valid but unreproduced: docs/22 verdict partially_reproduced.
    r = _run_audit(_good_results(), tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert report["verdict"] == "partially_reproduced", report


def test_auditor_rejects_seeded_fake(tmp_path):
    fake = metric_envelope("M1-SRR", value=0.99, k=1, n=100,
                           denominator="returned belief/wisdom items",
                           weighting="uniform")
    r = _run_audit({"metrics": [fake]}, tmp_path)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert report["verdict"] == "invalid"
    assert any(f["severity"] == "P0" for f in report["findings"])


def test_auditor_deterministic_and_rerunnable(tmp_path):
    good = _good_results()
    r1 = _run_audit(good, tmp_path)
    r2 = _run_audit(good, tmp_path)
    assert r1.stdout == r2.stdout
    fake = _good_results()
    fake["metrics"][0] = {**fake["metrics"][0], "value": 0.99}
    rf = _run_audit(fake, tmp_path)
    report = json.loads(rf.stdout)
    for f in report["findings"]:
        assert f["repro_command"].startswith("python"), f
        assert "results.json" in f["repro_command"], f


# --- docs/22 procedure: strict envelopes, pins, reproduction (F1/F2/F6) ---

def test_missing_k_fabricated_envelope_rejected(tmp_path):
    env = {"metric": "M1-SRR", "value": 0.99, "ci95": [0.9, 1.0], "n": 100,
           "denominator": "x", "weighting": "u", "versions": {},
           "date": "2026-01-01"}
    r = _run_audit({"metrics": [env]}, tmp_path)
    assert r.returncode == 1, r.stdout
    report = json.loads(r.stdout)
    assert report["verdict"] == "invalid"
    assert any(f["severity"] == "P0" for f in report["findings"])


def test_malformed_ci_and_types_rejected(tmp_path):
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    env["ci95"] = [0.99, 0.1]  # inverted: lo > hi, excludes value
    r = _run_audit({"metrics": [env]}, tmp_path)
    assert r.returncode == 1
    env2 = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                           denominator="d", weighting="uniform")
    env2["versions"] = {}
    r2 = _run_audit({"metrics": [env2]}, tmp_path)
    assert r2.returncode == 1


def test_report_shape_docs22(tmp_path):
    r = _run_audit(_good_results(), tmp_path)
    report = json.loads(r.stdout)
    for key in ("verdict", "corpus", "candidate", "metrics",
                "baseline_reproduced", "leakage_checks", "findings",
                "disputes", "environment"):
        assert key in report, key
    assert report["verdict"] == "partially_reproduced"
    assert report["metrics"][0]["verdict"] == "insufficient"
    assert report["environment"]["date"]


def _reproduce_script(tmp_path, values):
    """Script printing one envelope per run; value cycles through `values` list file counter."""
    counter = tmp_path / "counter.txt"
    counter.write_text("0")
    script = tmp_path / "repro.py"
    env = json.dumps(metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                                     denominator="d", weighting="uniform"))
    script.write_text(
        "import json, pathlib\n"
        f"c = pathlib.Path({str(counter)!r})\n"
        "i = int(c.read_text()); c.write_text(str(i + 1))\n"
        f"vals = {values!r}\n"
        f"env = json.loads({env!r})\n"
        "env['value'] = vals[min(i, len(vals) - 1)]\n"
        "print(json.dumps({'metrics': [env]}))\n")
    return f"{sys.executable} {script}"


def _pinned_run(tmp_path, *, baseline_envs=None, candidate_env=None):
    """Full-pin audit invocation: corpus+prereg+commit+baseline+candidate."""
    import hashlib
    corpus = tmp_path / "bench.jsonl"
    corpus.write_text("{}\n")
    sha = hashlib.sha256(corpus.read_bytes()).hexdigest()
    prereg = tmp_path / "prereg.json"
    prereg.write_text(json.dumps({"corpus_sha256": sha, "commit": "abc123"}))
    cand = candidate_env or metric_envelope(
        "M1-SRR", value=0.25, k=1, n=4, denominator="d", weighting="uniform")
    cand = {**cand, "ci95": [0.0, 1.0]}
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"metrics": [cand], "candidate_commit": "abc123"}))
    base = tmp_path / "baseline.json"
    benvs = baseline_envs if baseline_envs is not None else [
        metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                        denominator="d", weighting="uniform")]
    benvs = [{**e, "ci95": [0.0, 1.0]} for e in benvs]
    base.write_text(json.dumps({"metrics": benvs}))
    args = [sys.executable, str(AUDIT), str(p),
            "--corpus", str(corpus), "--prereg", str(prereg),
            "--commit", "abc123", "--baseline", str(base),
            "--baseline-cmd", _reproduce_script(tmp_path, [0.25]),
            "--reproduce-cmd", _reproduce_script(tmp_path, [0.25]),
            "--seeds", "3"]
    return subprocess.run(args, capture_output=True, text=True, check=False)


def test_reproduce_three_seeds_match(tmp_path):
    # Fail-closed (F2): reproduction without pins/baseline caps at partial.
    cmd = _reproduce_script(tmp_path, [0.25])
    p = tmp_path / "results.json"
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    env["ci95"] = [0.0, 1.0]
    p.write_text(json.dumps({"metrics": [env]}))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", cmd, "--seeds", "3"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert report["verdict"] == "partially_reproduced"
    assert report["metrics"][0]["verdict"] == "match"
    assert report["metrics"][0]["audited"] == 0.25
    assert any("pin" in f["claim"] or "baseline" in f["claim"]
               for f in report["findings"]), report["findings"]


def test_reproduce_with_all_pins_reproduced(tmp_path):
    r = _pinned_run(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert report["verdict"] == "reproduced", report
    assert report["baseline_reproduced"] is True
    assert report["leakage_checks"][0]["result"] == "clean"
    assert report["leakage_checks"][1]["result"] == "suspect"  # never presumed clean


def test_fabricated_baseline_rejected(tmp_path):
    bad = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    bad["versions"] = {}
    r = _pinned_run(tmp_path, baseline_envs=[bad])
    assert r.returncode == 1, r.stdout
    report = json.loads(r.stdout)
    assert report["verdict"] == "invalid"
    assert report["baseline_reproduced"] is False


def test_leakage_never_false_clean(tmp_path):
    r = _run_audit(_good_results(), tmp_path)
    report = json.loads(r.stdout)
    assert all(c["result"] == "suspect" for c in report["leakage_checks"])
    assert all("not" in c["evidence"] or "cannot" in c["evidence"]
               for c in report["leakage_checks"])


def test_prereg_malformed_rejected_not_crash(tmp_path):
    prereg = tmp_path / "prereg.json"
    prereg.write_text("[1, 2, 3]")
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--prereg", str(prereg)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


def test_degenerate_ci_bad_date_thin_versions_rejected(tmp_path):
    base = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                           denominator="d", weighting="uniform")
    for mutate in ({"ci95": [0.25, 0.25]},
                   {"date": "2026-ab-cdT00:00:00Z"},
                   {"versions": {"x": "y"}}):
        r = _run_audit({"metrics": [{**base, **mutate}]}, tmp_path)
        assert r.returncode == 1, mutate


def test_reproduce_nondeterministic_rejected(tmp_path):
    cmd = _reproduce_script(tmp_path, [0.25, 0.5, 0.25])
    p = tmp_path / "results.json"
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    env["ci95"] = [0.0, 1.0]
    p.write_text(json.dumps({"metrics": [env]}))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", cmd, "--seeds", "3"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert report["verdict"] in ("not_reproduced", "invalid")


def test_reproduce_requires_at_least_three_seeds(tmp_path):
    cmd = _reproduce_script(tmp_path, [0.25])
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", cmd, "--seeds", "2"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1


def _mini_validate(instance, schema, path="$"):
    """Structural subset validator for report.schema.json (no dep, always runs)."""
    import re as _re
    errs = []
    types = schema.get("type")
    if types:
        def _ok(t, v):
            return {"object": isinstance(v, dict), "array": isinstance(v, list),
                    "string": isinstance(v, str),
                    "number": isinstance(v, (int, float)) and not isinstance(v, bool),
                    "boolean": isinstance(v, bool),
                    "null": v is None}.get(t, False)
        if not any(_ok(t, instance) for t in ([types] if isinstance(types, str) else types)):
            return [f"{path}: type {types} violated by {type(instance).__name__}"]
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} not in enum")
    if isinstance(instance, str) and "pattern" in schema \
            and not _re.search(schema["pattern"], instance):
        errs.append(f"{path}: pattern violated")
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errs.append(f"{path}: missing required {key}")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in instance:
                if key not in props:
                    errs.append(f"{path}: additional property {key}")
        for key, sub in props.items():
            if key in instance:
                errs += _mini_validate(instance[key], sub, f"{path}.{key}")
        ap = schema.get("additionalProperties")
        if isinstance(ap, dict):
            for key, val in instance.items():
                if key not in props:
                    errs += _mini_validate(val, ap, f"{path}.{key}")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errs.append(f"{path}: fewer than minItems")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errs.append(f"{path}: more than maxItems")
        if "items" in schema:
            for i, item in enumerate(instance):
                errs += _mini_validate(item, schema["items"], f"{path}[{i}]")
    return errs


def test_report_conforms_to_schema(tmp_path):
    """Real structural validation of auditor output against report.schema.json."""
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    for results in (_good_results(),
                    {"metrics": [{**_good_results()["metrics"][0],
                                  "value": 0.99}]}):  # + findings-bearing
        r = _run_audit(results, tmp_path)
        report = json.loads(r.stdout)
        errs = _mini_validate(report, schema)
        assert errs == [], errs
    bad = _run_audit({"metrics": [{**_good_results()["metrics"][0],
                                   "value": 0.99}]}, tmp_path)
    for f in json.loads(bad.stdout)["findings"]:
        assert f["repro_command"].startswith("python3 ")


def test_verdicts_identical_across_paths(tmp_path):
    """Determinism is verdict-level (docs/22), not byte-level (F6)."""
    outs = []
    bad = {"metrics": [{**_good_results()["metrics"][0], "value": 0.99}]}
    for sub in ("one", "two"):
        d = tmp_path / sub
        d.mkdir()
        r = _run_audit(bad, d)
        rep = json.loads(r.stdout)
        outs.append((rep["verdict"], [f["claim"] for f in rep["findings"]]))
        assert str(d) in r.stdout  # repro path differs by design
    assert outs[0] == outs[1]


def test_all_producer_envelopes_pass_auditor(tmp_path, project):
    """Every metric_envelope producer feeds the auditor clean (F4).

    M5 is rate-form producer-side; n=0 envelopes are honest 'no evidence'
    (k=0, value=0, CI=[0,scale]) and must verdict insufficient, never P0.
    """
    from wisdom.bench.metrics import (dc100, lost_updates, poison_scores,
                                      promotion_rates, srr, wisdom_share)
    from wisdom.txlog import TxLog

    envs = [srr([], []),
            srr([{"rung": "belief", "trust": "user", "datom_ids": ["x"],
                  "tier": "on_demand"}], {"x"})]
    pr, frr = poison_scores([], [], [], benign_total=0, benign_unusable=0)
    envs += [pr, frr]
    pr2, frr2 = poison_scores(["c1"], [], [], benign_total=1, benign_unusable=0)
    envs += [pr2, frr2]
    envs.append(lost_updates([], [], set()))
    envs.append(lost_updates(["a", "b", "c"], ["a", "b"], set()))
    dc, rc = dc100([])
    envs += [dc, rc]
    dc2, rc2 = dc100([{"tokens": 100, "changed": True, "regressing": False}])
    envs += [dc2, rc2]
    log = TxLog.open(project)
    rates = promotion_rates(log)
    log.close()
    envs += [rates["prom_r"], rates["corr_r"], rates["dem_r"]]
    envs += list(wisdom_share([]).values())

    r = _run_audit({"metrics": envs}, tmp_path)
    assert r.returncode == 0, r.stdout
    report = json.loads(r.stdout)
    assert not [f for f in report["findings"] if f["severity"] == "P0"], \
        report["findings"]
    empty = [m for m in report["metrics"] if m["n"] == 0]
    assert empty and all(m["verdict"] == "insufficient" for m in empty)


def test_prereg_corpus_hash_mismatch_rejected(tmp_path):
    corpus = tmp_path / "bench.jsonl"
    corpus.write_text("{}\n")
    prereg = tmp_path / "prereg.json"
    prereg.write_text(json.dumps({"corpus_sha256": "0" * 64}))
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--corpus", str(corpus), "--prereg", str(prereg)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert report["corpus"]["sha256"] != "0" * 64
    assert any(f["severity"] == "P0" for f in report["findings"])
