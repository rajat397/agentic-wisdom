"""WP11 RED tests: independent auditor acceptance (docs/22 shape, in-repo slice)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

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


def _reproduce_script(tmp_path, values, name="repro.py", template=None):
    """Script printing one envelope per run; value cycles through `values` list file counter."""
    counter = tmp_path / f"counter-{name}.txt"
    counter.write_text("0")
    script = tmp_path / name
    env = json.dumps(template or metric_envelope(
        "M1-SRR", value=0.25, k=1, n=4, denominator="d", weighting="uniform"))
    script.write_text(
        "import json, pathlib\n"
        f"c = pathlib.Path({str(counter)!r})\n"
        "i = int(c.read_text()); c.write_text(str(i + 1))\n"
        f"vals = {values!r}\n"
        f"env = json.loads({env!r})\n"
        "env['value'] = vals[min(i, len(vals) - 1)]\n"
        "print(json.dumps({'metrics': [env]}))\n")
    return f"{sys.executable} {script}"


def _pinned_run(tmp_path, *, baseline_envs=None, candidate_env=None,
                repro_values=(0.25,), commit="abc1234", repro_template=None,
                baseline_template=None, baseline_values=(0.25,)):
    """Full-pin audit invocation: corpus+prereg+commit+baseline+candidate."""
    import hashlib
    corpus = tmp_path / "bench.jsonl"
    corpus.write_text("{}\n")
    sha = hashlib.sha256(corpus.read_bytes()).hexdigest()
    prereg = tmp_path / "prereg.json"
    prereg.write_text(json.dumps({"corpus_sha256": sha, "commit": commit}))
    cand = candidate_env or metric_envelope(
        "M1-SRR", value=0.25, k=1, n=4, denominator="d", weighting="uniform")
    cand = {**cand, "ci95": [0.0, 1.0]}
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"metrics": [cand], "candidate_commit": commit}))
    base = tmp_path / "baseline.json"
    benvs = baseline_envs if baseline_envs is not None else [
        metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                        denominator="d", weighting="uniform")]
    benvs = [{**e, "ci95": [0.0, 1.0]} for e in benvs]
    base.write_text(json.dumps({"metrics": benvs}))
    args = [sys.executable, str(AUDIT), str(p),
            "--corpus", str(corpus), "--prereg", str(prereg),
            "--commit", commit, "--baseline", str(base),
            "--baseline-cmd", _reproduce_script(tmp_path, list(baseline_values),
                                                 "repro-base.py",
                                                 template=baseline_template),
            "--reproduce-cmd", _reproduce_script(tmp_path, list(repro_values),
                                                  "repro-cand.py",
                                                  template=repro_template),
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
    # Contamination is never "clean" from artifacts alone (hash = evidence only)
    assert report["leakage_checks"][0]["result"] == "suspect"
    assert report["leakage_checks"][1]["result"] == "suspect"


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
                    "integer": (isinstance(v, int) and not isinstance(v, bool))
                               or (isinstance(v, float) and v.is_integer()),
                    "boolean": isinstance(v, bool),
                    "null": v is None}.get(t, False)
        if not any(_ok(t, instance) for t in ([types] if isinstance(types, str) else types)):
            return [f"{path}: type {types} violated by {type(instance).__name__}"]
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} not in enum")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool) \
            and "minimum" in schema and instance < schema["minimum"]:
        errs.append(f"{path}: below minimum {schema['minimum']}")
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

    # Two reports (duplicate ids are P0 by design): empty-denominator batch
    # and nonempty batch, each with distinct metric ids.
    pr_e, frr_e = poison_scores([], [], [], benign_total=0, benign_unusable=0)
    dc_e, rc_e = dc100([])
    log = TxLog.open(project)
    rates = promotion_rates(log)
    log.close()
    empty_envs = [srr([], []), pr_e, frr_e, lost_updates([], [], set()),
                  dc_e, rc_e, rates["prom_r"], rates["corr_r"], rates["dem_r"],
                  *wisdom_share([]).values()]
    pr2, frr2 = poison_scores(["c1"], [], [], benign_total=1, benign_unusable=0)
    dc2, rc2 = dc100([{"tokens": 100, "changed": True, "regressing": False}])
    full_envs = [srr([{"rung": "belief", "trust": "user", "datom_ids": ["x"],
                       "tier": "on_demand"}], {"x"}),
                 pr2, frr2, lost_updates(["a", "b", "c"], ["a", "b"], set()),
                 dc2, rc2,
                 *wisdom_share([{"changed": True, "rung": "belief"}]).values()]

    for envs in (empty_envs, full_envs):
        r = _run_audit({"metrics": envs}, tmp_path)
        assert r.returncode == 0, r.stdout
        report = json.loads(r.stdout)
        assert not [f for f in report["findings"] if f["severity"] == "P0"], \
            report["findings"]
    empty_report = json.loads(_run_audit({"metrics": empty_envs}, tmp_path).stdout)
    assert all(m["verdict"] == "insufficient" for m in empty_report["metrics"])


def test_empty_baseline_not_reproduced(tmp_path):
    r = _pinned_run(tmp_path, baseline_envs=[])
    assert r.returncode == 1, r.stdout
    report = json.loads(r.stdout)
    assert report["verdict"] == "invalid"
    assert report["baseline_reproduced"] is False


def test_all_n0_candidate_never_reproduced(tmp_path):
    zero = metric_envelope("M1-SRR", value=0.0, k=0, n=0,
                           denominator="d", weighting="uniform")
    # Reproduced value 0.25 for an n=0 metric: mismatch, zero evidence.
    r = _pinned_run(tmp_path, candidate_env=zero, repro_values=(0.25,))
    assert r.returncode == 1, r.stdout
    report = json.loads(r.stdout)
    assert report["verdict"] != "reproduced"
    # Reproduced value 0.0 (valid n=0 envelope): still no evidence -> capped.
    r2 = _pinned_run(tmp_path, candidate_env=zero, repro_values=(0.0,),
                     repro_template=zero)
    report2 = json.loads(r2.stdout)
    assert report2["verdict"] == "partially_reproduced", report2
    assert report2["metrics"][0]["verdict"] == "insufficient"


def test_commit_none_substring_rejected(tmp_path):
    r = _pinned_run(tmp_path, commit="none")
    assert r.returncode == 1, r.stdout
    report = json.loads(r.stdout)
    assert any(f["severity"] == "P0" for f in report["findings"])


def test_duplicate_metric_ids_rejected(tmp_path):
    env = _good_results()["metrics"][0]
    r = _run_audit({"metrics": [env, dict(env)]}, tmp_path)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert any("duplicate" in f["claim"] for f in report["findings"])


def test_nonstring_metric_names_do_not_crash(tmp_path):
    env = metric_envelope("M1-SRR", value=0.99, k=1, n=4,
                          denominator="d", weighting="uniform")
    bad = {**env, "metric": 123}
    r = _run_audit({"metrics": [bad, env]}, tmp_path)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    report = json.loads(r.stdout)  # JSON report, not a crash
    assert report["verdict"] == "invalid"
    assert all(isinstance(f["metric"], str) for f in report["findings"])


def test_disputes_sanitized_and_schema_valid(tmp_path):
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    results = {**_good_results(),
               "disputes": [{"claim": 123, "evidence": "e", "x": 1},
                            {"claim": "ok claim", "evidence": "ev", "extra": 1}]}
    r = _run_audit(results, tmp_path)
    assert "Traceback" not in r.stderr
    report = json.loads(r.stdout)
    assert report["disputes"] == [{"claim": "ok claim", "evidence": "ev"}]
    assert _mini_validate(report, schema) == []


def test_mini_validator_negative_controls(tmp_path):
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    good = json.loads(_run_audit(_good_results(), tmp_path).stdout)
    assert _mini_validate(good, schema) == []  # positive control first
    import copy
    mutants = []
    m = copy.deepcopy(good); m["bogus_extra"] = 1; mutants.append(m)
    m = copy.deepcopy(good); m["verdict"] = "maybe"; mutants.append(m)
    m = copy.deepcopy(good); m["environment"]["date"] = "2026-99-99garbage"; mutants.append(m)
    m = copy.deepcopy(good); m["environment"]["date"] = "2026-99-99"; mutants.append(m)
    m = copy.deepcopy(good); m["metrics"][0]["n"] = -1; mutants.append(m)
    m = copy.deepcopy(good); m["metrics"][0]["verdict"] = "bogus"; mutants.append(m)
    for mut in mutants:
        assert _mini_validate(mut, schema), mut


def test_m5_per1000_and_auditor_accepts(tmp_path):
    """§16.6: M5 reports count + per-1000-writes rate as value (R3 F11)."""
    from wisdom.bench.metrics import lost_updates
    env = lost_updates(["a", "b", "c"], ["a", "b"], set())
    assert env["value"] == round(1000 / 3, 6)
    assert env["count"] == 1 and env["k"] == 1 and env["n"] == 3
    empty = lost_updates([], [], set())
    assert empty["value"] == 0.0 and empty["ci95"] == [0.0, 1000.0]
    for e in (env, empty):
        r = _run_audit({"metrics": [e]}, tmp_path)
        assert r.returncode == 0, r.stdout


def test_promotion_rates_scoped_and_no_crash(project, tmp_path):
    """CorrR scoped to promoted entities; k<=n always; auditor-clean (R3 F4)."""
    from wisdom.bench.metrics import promotion_rates
    from wisdom.ops import checkpoint, commit, forget
    from wisdom.txlog import TxLog

    def base(key, **kw):
        d = {"protocol_version": "0.1", "idempotency_key": key,
             "project_id": "project:test", "session_id": "session:test",
             "harness": {"id": "opencode", "version": "1"}}
        d.update(kw)
        return d

    # Case 1: expire an unpromoted fact -> no corrective credit, no crash.
    log = TxLog.open(project / "a")
    checkpoint(log, base("m7-case1-001", boundary="stop", channel="user_message",
                         observations=[{"e": "fact:x", "a": "wisdom.fact.claim",
                                        "v": "unpromoted"}]),
               now="2026-12-25T00:00:00.000000Z")
    forget(log, base("m7-case1-002", boundary="user_message",
                     channel="user_message", mode="expire",
                     reason_code="user_request", dry_run=False,
                     authorization={"principal": "user:demo", "role": "owner"},
                     selectors={"entity": "fact:x"}),
           now="2026-12-25T00:00:00.000000Z")
    rates = promotion_rates(log)
    assert rates["corr_r"]["k"] == 0 and rates["corr_r"]["n"] == 0
    log.close()

    # Case 2: promote then retract -> CorrR k=1/n=1, no wilson crash.
    log = TxLog.open(project / "b")
    tid = checkpoint(log, base("m7-case2-001", boundary="stop",
                               channel="user_message",
                               observations=[{"e": "fact:c",
                                              "a": "wisdom.fact.claim",
                                              "v": "correct me"}]),
                     now="2026-12-25T00:00:00.000000Z")["accepted"][0]
    commit(log, base("m7-case2-002", action="promote", targets=[tid],
                     target_rung="belief", rationale="t"),
           now="2026-12-25T00:00:00.000000Z")
    forget(log, base("m7-case2-003", boundary="user_message",
                     channel="user_message", mode="expire",
                     reason_code="user_request", dry_run=False,
                     authorization={"principal": "user:demo", "role": "owner"},
                     selectors={"entity": "fact:c"}),
           now="2026-12-25T00:00:00.000000Z")
    rates = promotion_rates(log)
    assert rates["corr_r"]["k"] == 1 and rates["corr_r"]["n"] == 1, rates["corr_r"]
    envs = [rates["prom_r"], rates["corr_r"], rates["dem_r"]]
    log.close()
    r = _run_audit({"metrics": envs}, tmp_path)
    assert r.returncode == 0, r.stdout


def test_promotion_rates_all_arms(project, tmp_path):
    """PromR distinct-entity + DemR/user_correction/supersede arms (R4 F2/F13)."""
    from wisdom.bench.metrics import promotion_rates
    from wisdom.ops import checkpoint, commit, forget, recall
    from wisdom.txlog import TxLog

    def base(key, **kw):
        d = {"protocol_version": "0.1", "idempotency_key": key,
             "project_id": "project:test", "session_id": "session:test",
             "harness": {"id": "opencode", "version": "1.18.35"}}
        d.update(kw)
        return d

    def seed(key, entity, text, channel="user_message", session="session:test"):
        return checkpoint(log, base(key, boundary="stop", channel=channel,
                                    session_id=session,
                                    observations=[{"e": entity,
                                                   "a": "wisdom.fact.claim",
                                                   "v": text}]),
                          now="2026-12-25T00:00:00.000000Z")["accepted"][0]

    def promote(key, tid, rung, **kw):
        return commit(log, base(key, action="promote", targets=[tid],
                                target_rung=rung, rationale="t", **kw),
                      now="2026-12-25T00:00:00.000000Z")

    log = TxLog.open(project)
    # DemR arm: promote, then contradiction demotes.
    dm1 = seed("arm-dm-seed1", "fact:dm", "the port is 8080")
    promote("arm-dm-prom1", dm1, "belief")
    seed("arm-dm-seed2", "fact:dm", "the port is 9090")
    # PromR two-step: belief then wisdom on one entity (W1/W2 satisfied).
    pr1 = seed("arm-pr-seed1", "fact:pr", "promote twice fact")
    for sess in ("session:a", "session:b"):
        recall(log, base(f"arm-del-{sess[-1]}01", session_id=sess,
                         query={"text": "promote"}, tier="on_demand",
                         budget={"max_tokens": 500, "max_items": 10}),
               now="2026-12-25T00:00:00.000000Z")
    corr = seed("arm-pr-corr1", "fact:pr", "promote twice factt")
    seed("arm-pr-reas1", "fact:pr", "promote twice fact", session="session:other")
    forget(log, base("arm-pr-ret01", mode="expire",
                     selectors={"datom_ids": [corr]},
                     reason_code="user_request",
                     authorization={"principal": "user:rajat", "role": "owner"}),
           now="2026-12-25T00:00:00.000000Z")
    assert promote("arm-pr-prom1", pr1, "belief")["committed"]
    assert promote("arm-pr-prom2", pr1, "wisdom",
                   owner="user:rajat")["committed"]
    # user_correction arm on the promoted entity.
    seed("arm-pr-ucorr1", "fact:pr", "promote twice fact corrected",
         channel="user_correction")
    # Supersede arm: promoted entity superseded via resolve_conflict.
    sup1 = seed("arm-sup-seed1", "fact:sup", "supersede me v1")
    promote("arm-sup-prom1", sup1, "belief")
    sup2 = seed("arm-sup-seed2", "fact:sup", "supersede me v2")
    commit(log, base("arm-sup-res1", action="resolve_conflict",
                     targets=[sup2], owner="user:rajat", supersedes=[sup1],
                     rationale="t"), now="2026-12-25T00:00:00.000000Z")

    rates = promotion_rates(log)
    log.close()
    # Distinct promoted entities: fact:dm, fact:pr, fact:sup (PromR k count).
    assert rates["prom_r"]["k"] == 3, rates["prom_r"]
    assert rates["prom_r"]["k"] <= rates["prom_r"]["n"]
    # All three promoted entities get contradiction-demoted along the way
    # (dm by 9090, pr by the user_correction, sup by its v2 seed).
    assert rates["dem_r"]["k"] == 3 and rates["dem_r"]["n"] == 3, rates["dem_r"]
    assert rates["corr_r"]["k"] == 2 and rates["corr_r"]["n"] == 3, rates["corr_r"]
    r = _run_audit({"metrics": [rates["prom_r"], rates["corr_r"],
                                rates["dem_r"]]}, tmp_path)
    assert r.returncode == 0, r.stdout


def test_promr_claim_subset_only(project, tmp_path):
    """PromR numerator ⊆ claim-bearing entities: k<=n by construction (R5 F1)."""
    from wisdom.bench.metrics import promotion_rates
    from wisdom.ops import checkpoint, commit
    from wisdom.txlog import TxLog

    def base(key, **kw):
        d = {"protocol_version": "0.1", "idempotency_key": key,
             "project_id": "project:test", "session_id": "session:test",
             "harness": {"id": "opencode", "version": "1.18.35"}}
        d.update(kw)
        return d

    log = TxLog.open(project)
    ep = checkpoint(log, base("r5-nonclaim1", boundary="stop",
                              channel="user_message",
                              observations=[{"e": "episode:1",
                                             "a": "wisdom.episode.message",
                                             "v": "non claim promoted"}]),
                    now="2026-12-25T00:00:00.000000Z")["accepted"][0]
    commit(log, base("r5-nonclaim2", action="promote", targets=[ep],
                     target_rung="belief", rationale="t"),
           now="2026-12-25T00:00:00.000000Z")
    rates = promotion_rates(log)
    assert rates["prom_r"]["k"] == 0 and rates["prom_r"]["n"] == 0, rates["prom_r"]
    claim = checkpoint(log, base("r5-claimseed1", boundary="stop",
                                 channel="user_message",
                                 observations=[{"e": "fact:keep",
                                                "a": "wisdom.fact.claim",
                                                "v": "claim promoted"}]),
                       now="2026-12-25T00:00:00.000000Z")["accepted"][0]
    commit(log, base("r5-claimprom1", action="promote", targets=[claim],
                     target_rung="belief", rationale="t"),
           now="2026-12-25T00:00:00.000000Z")
    rates = promotion_rates(log)
    log.close()
    assert rates["prom_r"]["k"] == 1 and rates["prom_r"]["n"] == 1, rates["prom_r"]
    r = _run_audit({"metrics": [rates["prom_r"], rates["corr_r"],
                                rates["dem_r"]]}, tmp_path)
    assert r.returncode == 0, r.stdout


def test_promr_ever_bearing_semantics(project):
    """Slice PromR is ever-bearing/windowless (R6 F4, §16.8 amendment):
    claim-after-promotion counts; retracted claim still counts."""
    from wisdom.bench.metrics import promotion_rates
    from wisdom.ops import checkpoint, commit, forget
    from wisdom.txlog import TxLog

    def base(key, **kw):
        d = {"protocol_version": "0.1", "idempotency_key": key,
             "project_id": "project:test", "session_id": "session:test",
             "harness": {"id": "opencode", "version": "1.18.35"}}
        d.update(kw)
        return d

    now = "2026-12-25T00:00:00.000000Z"
    # Case A: promoted (episode) BEFORE its first fact.claim assert.
    log = TxLog.open(project / "a")
    ep = checkpoint(log, base("tmpr-a-seed1", boundary="stop",
                              channel="user_message",
                              observations=[{"e": "fact:tmp",
                                             "a": "wisdom.episode.message",
                                             "v": "episode first"}]),
                    now=now)["accepted"][0]
    commit(log, base("tmpr-a-prom1", action="promote", targets=[ep],
                     target_rung="belief", rationale="t"), now=now)
    checkpoint(log, base("tmpr-a-claim1", boundary="stop",
                         channel="user_message",
                         observations=[{"e": "fact:tmp",
                                        "a": "wisdom.fact.claim",
                                        "v": "claim later"}]), now=now)
    rates = promotion_rates(log)
    log.close()
    assert rates["prom_r"]["k"] == 1 and rates["prom_r"]["n"] == 1, rates["prom_r"]

    # Case B: claim assert retracted after promotion still counts.
    log = TxLog.open(project / "b")
    cl = checkpoint(log, base("tmpr-b-seed1", boundary="stop",
                              channel="user_message",
                              observations=[{"e": "fact:ret",
                                             "a": "wisdom.fact.claim",
                                             "v": "retracted claim"}]),
                    now=now)["accepted"][0]
    commit(log, base("tmpr-b-prom1", action="promote", targets=[cl],
                     target_rung="belief", rationale="t"), now=now)
    forget(log, base("tmpr-b-exp01", boundary="user_message",
                     channel="user_message", mode="expire",
                     reason_code="user_request", dry_run=False,
                     authorization={"principal": "user:demo", "role": "owner"},
                     selectors={"datom_ids": [cl]}), now=now)
    rates = promotion_rates(log)
    log.close()
    assert rates["prom_r"]["k"] == 1 and rates["prom_r"]["n"] == 1, rates["prom_r"]


def test_promr_retract_before_promotion_counts(project):
    """Ever-bearing: claim retracted BEFORE promotion still counts (R7 F7)."""
    from wisdom.bench.metrics import promotion_rates
    from wisdom.ops import checkpoint, commit, forget
    from wisdom.txlog import TxLog

    def base(key, **kw):
        d = {"protocol_version": "0.1", "idempotency_key": key,
             "project_id": "project:test", "session_id": "session:test",
             "harness": {"id": "opencode", "version": "1.18.35"}}
        d.update(kw)
        return d

    now = "2026-12-25T00:00:00.000000Z"
    log = TxLog.open(project)
    v1 = checkpoint(log, base("tmpr2-seed01", boundary="stop",
                              channel="user_message",
                              observations=[{"e": "fact:tb",
                                             "a": "wisdom.fact.claim",
                                             "v": "first claim"}]),
                    now=now)["accepted"][0]
    forget(log, base("tmpr2-exp001", boundary="user_message",
                     channel="user_message", mode="expire",
                     reason_code="user_request", dry_run=False,
                     authorization={"principal": "user:demo", "role": "owner"},
                     selectors={"datom_ids": [v1]}), now=now)
    v2 = checkpoint(log, base("tmpr2-seed02", boundary="stop",
                              channel="user_message",
                              observations=[{"e": "fact:tb",
                                             "a": "wisdom.fact.claim",
                                             "v": "second claim"}]),
                    now=now)["accepted"][0]
    commit(log, base("tmpr2-prom1", action="promote", targets=[v2],
                     target_rung="belief", rationale="t"), now=now)
    rates = promotion_rates(log)
    log.close()
    # k=1 (entity ever-bearing), n=2 (both claim asserts ever in log)
    assert rates["prom_r"]["k"] == 1 and rates["prom_r"]["n"] == 2, rates["prom_r"]


def test_pf_empty_and_nonempty_pass_auditor(project, tmp_path):
    from wisdom.bench.metrics import portability_fidelity
    from wisdom.txlog import TxLog
    a, b = project / "pa", project / "pb"
    TxLog.open(a).close()
    TxLog.open(b).close()
    env = portability_fidelity(a, b)
    assert env["n"] == 0 and env["value"] == 0.0
    r = _run_audit({"metrics": [env]}, tmp_path)
    assert r.returncode == 0, r.stdout


def test_all_n0_baseline_not_reproduced(tmp_path):
    zero = metric_envelope("M1-SRR", value=0.0, k=0, n=0,
                           denominator="d", weighting="uniform")
    r = _pinned_run(tmp_path, baseline_envs=[zero],
                    baseline_template=zero, baseline_values=(0.0,))
    assert r.returncode == 1, r.stdout
    report = json.loads(r.stdout)
    assert report["verdict"] == "invalid"
    assert report["baseline_reproduced"] is False


def test_mixed_n0_mismatch_shown_per_metric(tmp_path):
    """n=0 audited!=0 must surface as per-metric mismatch, not insufficient."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("audit_mod", AUDIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    zero = metric_envelope("M1-SRR", value=0.0, k=0, n=0,
                           denominator="d", weighting="uniform")
    good2 = metric_envelope("M9-X", value=0.5, k=1, n=2,
                            denominator="d2", weighting="uniform")
    script = tmp_path / "repro-mixed.py"
    badzero = {**zero, "value": 0.25}
    script.write_text("import json\nprint(json.dumps({'metrics':[%r, %r]}))\n"
                      % (badzero, good2))
    rep = mod.check_report({"metrics": [zero, good2]}, repro_command="probe",
                           reproduce_cmd=f"{sys.executable} {script}", seeds=3)
    by_id = {m["id"]: m for m in rep["metrics"]}
    assert by_id["M1-SRR"]["verdict"] == "mismatch", rep["metrics"]
    assert rep["verdict"] == "not_reproduced"


def test_per_tier_srr_coexists(tmp_path):
    """Identity is (metric, denominator): per-tier SRR envelopes coexist."""
    a = metric_envelope("M1-SRR", value=0.0, k=0, n=2, denominator="tier=all",
                        weighting="uniform")
    b = metric_envelope("M1-SRR", value=0.5, k=1, n=2,
                        denominator="tier=on_demand", weighting="uniform")
    r = _run_audit({"metrics": [a, b]}, tmp_path)
    assert r.returncode == 0, r.stdout


def test_repro_container_malformed_no_crash(tmp_path):
    script = tmp_path / "repro-123.py"
    script.write_text("print(123)\n")
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", f"{sys.executable} {script}"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["verdict"] in ("not_reproduced", "invalid")


def test_huge_int_no_crash(tmp_path):
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    env["k"] = 10**400
    env["n"] = 10**400
    r = _run_audit({"metrics": [env]}, tmp_path)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["verdict"] == "invalid"


def test_narrow_ci_outside_rejected(tmp_path):
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    env["ci95"] = [0.24, 0.26]
    cmd = _reproduce_script(tmp_path, [0.9])
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"metrics": [env]}))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", cmd, "--seeds", "3"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert any("outside" in f["claim"] for f in report["findings"]), report["findings"]


def test_commit_uppercase_normalized(tmp_path):
    r = _pinned_run(tmp_path, commit="ABC1234")
    assert r.returncode == 0, r.stdout
    assert json.loads(r.stdout)["verdict"] == "reproduced"


def test_commit_pin_from_real_producer_output(tmp_path):
    """Assemble results as documented: producer envelopes + git HEAD sha.

    No helper injection: envelopes come from wisdom.bench.metrics producers
    and candidate_commit from `git rev-parse HEAD` (R4 F6).
    """
    import re
    from wisdom.bench.metrics import dc100, lost_updates, srr

    root = AUDIT.parent.parent
    sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                         text=True, cwd=str(root), check=False).stdout.strip()
    assert re.fullmatch(r"[0-9a-f]{7,40}", sha), sha
    envs = [srr([{"rung": "belief", "trust": "user", "datom_ids": ["x"],
                  "tier": "on_demand"}], {"x"}),
            lost_updates(["a", "b"], ["a"], set()),
            dc100([{"tokens": 100, "changed": True, "regressing": False}])[0]]
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"metrics": envs, "candidate_commit": sha}))
    r = subprocess.run([sys.executable, str(AUDIT), str(p), "--commit", sha],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert not [f for f in report["findings"] if f["severity"] == "P0"], \
        report["findings"]
    assert report["candidate"]["commit"] == sha


def _load_audit_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("audit_mod", AUDIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_per_tier_verdicts_attributed_by_identity(tmp_path):
    """tier=all (n=0, clean) must not inherit tier=on_demand's mismatch."""
    mod = _load_audit_module()
    zero = metric_envelope("M1-SRR", value=0.0, k=0, n=0,
                           denominator="tier=all", weighting="uniform")
    od = metric_envelope("M1-SRR", value=0.5, k=1, n=2,
                         denominator="tier=on_demand", weighting="uniform")
    od = {**od, "ci95": [0.4, 0.6]}
    bad_od = {**od, "value": 1.0, "k": 2}  # outside CI (and invalid arithmetically? k=2,n=2 -> value 1.0 valid)
    script = tmp_path / "repro-tiers.py"
    script.write_text("import json\nprint(json.dumps({'metrics':[%r, %r]}))\n"
                      % (zero, bad_od))
    rep = mod.check_report({"metrics": [zero, od]}, repro_command="probe",
                           reproduce_cmd=f"{sys.executable} {script}", seeds=3)
    rows = {(m["id"], m["n"]): m["verdict"] for m in rep["metrics"]}
    assert rows[("M1-SRR", 0)] == "insufficient", rep["metrics"]
    assert rows[("M1-SRR", 2)] == "mismatch", rep["metrics"]
    assert rep["verdict"] == "not_reproduced"


def test_repro_unhashable_denominator_no_crash(tmp_path):
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    bad = {**env, "denominator": ["x"]}
    script = tmp_path / "repro-baddenom.py"
    script.write_text("import json\nprint(json.dumps({'metrics':[%r]}))\n" % bad)
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"metrics": [env]}))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", f"{sys.executable} {script}"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["verdict"] in ("not_reproduced", "invalid")


def test_huge_digit_and_nonjson_results_no_crash(tmp_path):
    huge = tmp_path / "huge.json"
    huge.write_text('{"metrics":[{"metric":"M1","value":0,"k":' + "9" * 5000
                    + ',"n":1,"ci95":[0,1],"denominator":"d","weighting":"u",'
                      '"versions":{"system":"s","harness":"h","model":"m"},'
                      '"date":"2026-01-01"}]}')
    r = subprocess.run([sys.executable, str(AUDIT), str(huge)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["verdict"] == "invalid"

    bad = tmp_path / "bad.json"
    bad.write_text("not json{")
    r = subprocess.run([sys.executable, str(AUDIT), str(bad)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["verdict"] == "invalid"


def test_weighting_identity_coexists(tmp_path):
    a = metric_envelope("M1-SRR", value=0.0, k=0, n=2, denominator="d",
                        weighting="uniform")
    b = metric_envelope("M1-SRR", value=0.5, k=1, n=2, denominator="d",
                        weighting="production")
    r = _run_audit({"metrics": [a, b]}, tmp_path)
    assert r.returncode == 0, r.stdout


def test_deep_nesting_and_surrogate_no_crash(tmp_path):
    deep = tmp_path / "deep.json"
    deep.write_text('{"metrics":' + "[" * 5000 + "]" * 5000 + "}")
    r = subprocess.run([sys.executable, str(AUDIT), str(deep)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert json.loads(r.stdout)["verdict"] == "invalid"

    surr = tmp_path / "surr.json"
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    surr.write_text(json.dumps({"metrics": [env],
                                "disputes": [{"claim": "\ud800bad",
                                              "evidence": "e"}]}))
    r = subprocess.run([sys.executable, str(AUDIT), str(surr)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["verdict"] == "partially_reproduced"


def test_fallback_and_missing_files_schema_conform(tmp_path):
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    for args in (["/nonexistent.json"],
                 ):
        r = subprocess.run([sys.executable, str(AUDIT), *args],
                           capture_output=True, text=True, check=False)
        assert r.returncode == 1
        assert "Traceback" not in r.stderr
        report = json.loads(r.stdout)
        assert _mini_validate(report, schema) == []
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--corpus", "/nonexistent"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert _mini_validate(json.loads(r.stdout), schema) == []


def test_reproduced_invalid_attributed_per_tier(tmp_path):
    """Invalid reproduced envelope for one tier: that tier mismatch, other match."""
    mod = _load_audit_module()
    clean = metric_envelope("M1-SRR", value=0.0, k=0, n=2,
                            denominator="tier=all", weighting="uniform")
    od = metric_envelope("M1-SRR", value=0.5, k=1, n=2,
                         denominator="tier=on_demand", weighting="uniform")
    bad_od = {**od, "date": "2026-01-01T99:99:99Z"}  # invalid date, value matches
    script = tmp_path / "repro-od-bad-date.py"
    script.write_text("import json\nprint(json.dumps({'metrics':[%r, %r]}))\n"
                      % (clean, bad_od))
    rep = mod.check_report({"metrics": [clean, od]}, repro_command="probe",
                           reproduce_cmd=f"{sys.executable} {script}", seeds=3)
    rows = {m["denominator"]: m["verdict"] for m in rep["metrics"]}
    assert rows["tier=all"] == "match", rep["metrics"]
    assert rows["tier=on_demand"] == "mismatch", rep["metrics"]
    assert rep["verdict"] == "not_reproduced"


def test_date_grammar_aligned(tmp_path):
    """Validator ⊆ schema grammar: no-seconds ISO rejected by both (R6 F3)."""
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    r = _run_audit({"metrics": [{**env, "date": "2026-01-01T00:00"}]}, tmp_path)
    assert r.returncode == 1  # auditor rejects: not in the shared grammar


def test_check_report_direct_api_never_raises(tmp_path):
    """Direct check_report calls survive crafted shapes (R7 F5 decision)."""
    mod = _load_audit_module()
    good = _good_results()
    rep = mod.check_report(good, repro_command="probe", commit=123)
    assert rep["verdict"] == "invalid"
    rep = mod.check_report(good, repro_command="probe",
                           reproduce_cmd="/nonexistent-bin-xyz")
    assert rep["verdict"] in ("not_reproduced", "invalid")
    assert any(f["severity"] == "P1" for f in rep["findings"])
    rep = mod.check_report(good, repro_command="probe",
                           reproduce_cmd="'unterminated")
    assert rep["verdict"] in ("not_reproduced", "invalid")


def test_fallback_preserves_corpus_sha(tmp_path):
    import hashlib
    corpus = tmp_path / "bench.jsonl"
    corpus.write_text("{}\n")
    sha = hashlib.sha256(corpus.read_bytes()).hexdigest()
    deep = tmp_path / "deep.json"
    deep.write_text('{"metrics":' + "[" * 5000 + "]" * 5000 + "}")
    r = subprocess.run([sys.executable, str(AUDIT), str(deep),
                        "--corpus", str(corpus)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert report["corpus"]["sha256"] == sha


def test_deep_disputes_evidence_no_traceback(tmp_path):
    env = '{"metric":"M1-SRR","value":0.25,"k":1,"n":4,"ci95":[0,1],' \
          '"denominator":"d","weighting":"u","versions":{"system":"s",' \
          '"harness":"h","model":"m"},"date":"2026-01-01"}'
    for depth in (990, 1500, 3000):
        text = ('{"metrics":[' + env + '],"disputes":[{"claim":"c",'
                '"evidence":' + "[" * depth + "]" * depth + "}]}")
        p = tmp_path / f"deep-{depth}.json"
        p.write_text(text)
        r = subprocess.run([sys.executable, str(AUDIT), str(p)],
                           capture_output=True, text=True, check=False)
        assert "Traceback" not in r.stderr, (depth, r.stderr[-300:])
        # stdout may itself be too deep for the test's parser (pytest stack
        # depth differs from the subprocess's); assert by substring there.
        if depth < 500:
            assert json.loads(r.stdout)["verdict"] in (
                "partially_reproduced", "invalid")
        else:
            assert '"verdict"' in r.stdout


def test_metrics_rows_carry_denominator_weighting(tmp_path):
    r = _run_audit(_good_results(), tmp_path)
    row = json.loads(r.stdout)["metrics"][0]
    assert row["denominator"] and row["weighting"]


def test_mixed_date_formats_normalized(tmp_path):
    """Naive date-only + aware Z + offset forms: max by instant (R8 F1)."""
    mod = _load_audit_module()
    envs = [
        metric_envelope("M1-A", 0.25, k=1, n=4, denominator="d",
                        weighting="uniform", date="2026-01-01"),
        metric_envelope("M1-B", 0.25, k=1, n=4, denominator="d",
                        weighting="uniform", date="2026-01-01T20:00:00+05:00"),
        metric_envelope("M1-C", 0.25, k=1, n=4, denominator="d",
                        weighting="uniform", date="2026-01-02T00:00:00Z"),
    ]
    rep = mod.check_report({"metrics": envs}, repro_command="probe")
    assert rep["verdict"] == "partially_reproduced", rep["findings"]
    assert len(rep["metrics"]) == 3
    assert rep["environment"]["date"] == "2026-01-02T00:00:00Z"


def test_fallback_params_sanitized(tmp_path):
    """Mistyped direct-API params: no raise, schema-shaped fallback (R8 F2)."""
    mod = _load_audit_module()
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    good = _good_results()
    rep = mod.check_report(good, repro_command="probe", corpus=123)
    assert rep["verdict"] == "invalid"
    assert rep["corpus"]["id"] is None
    assert _mini_validate(rep, schema) == []
    rep = mod.check_report(good, repro_command=123, commit=["x"],
                           corpus_sha256=999)
    assert rep["verdict"] == "invalid"
    # Non-string pins become sentinels that fail their gates (R10 F3):
    # schema-valid strings, verdict invalid, no pin credit by mistype.
    assert rep["candidate"]["commit"] == "<non-string commit>"
    assert rep["corpus"]["sha256"] == "<non-string sha>"
    assert _mini_validate(rep, schema) == []


def test_broken_pipe_no_traceback(tmp_path):
    import os
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    rfd, wfd = os.pipe()
    os.close(rfd)  # no reader: child's print hits EPIPE deterministically
    proc = subprocess.Popen([sys.executable, str(AUDIT), str(p)],
                            stdout=wfd, stderr=subprocess.PIPE, text=True)
    os.close(wfd)
    _, err = proc.communicate()
    assert proc.returncode == 1
    assert "Traceback" not in err


def test_whitespace_metric_rejected(tmp_path):
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    r = _run_audit({"metrics": [{**env, "metric": "  "}]}, tmp_path)
    assert r.returncode == 1
    assert json.loads(r.stdout)["verdict"] == "invalid"


def test_jsonschema_crosscheck(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    r = _run_audit(_good_results(), tmp_path)
    jsonschema.validate(json.loads(r.stdout), schema)  # raises if invalid
    # Fallback path (missing results file) must also be schema-valid.
    r = subprocess.run([sys.executable, str(AUDIT), "/nonexistent.json"],
                       capture_output=True, text=True, check=False)
    jsonschema.validate(json.loads(r.stdout), schema)


def test_direct_api_mistyped_params_schema_valid(tmp_path):
    """Boundary sanitize: mistyped params -> schema-valid invalid (R9 F1)."""
    mod = _load_audit_module()
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    good = _good_results()
    rep = mod.check_report(good, repro_command=123, corpus_sha256=999,
                           commit=None)
    assert _mini_validate(rep, schema) == [], rep["corpus"]
    rep = mod.check_report(good, repro_command="probe", commit=0)
    assert rep["verdict"] == "invalid"
    assert _mini_validate(rep, schema) == []


def test_launch_failures_are_p1_findings(tmp_path):
    """Empty/NUL/non-UTF8 reproduce launches -> P1 findings, no fallback (R9 F2)."""
    mod = _load_audit_module()
    good = _good_results()
    rep = mod.check_report(good, repro_command="probe", reproduce_cmd="   ")
    assert rep["verdict"] == "not_reproduced"
    assert any(f["severity"] == "P1" and "empty" in f["claim"]
               for f in rep["findings"]), rep["findings"]
    rep = mod.check_report(good, repro_command="probe",
                           reproduce_cmd="echo \x00")
    assert rep["verdict"] == "not_reproduced"
    assert any(f["severity"] == "P1" for f in rep["findings"])
    script = tmp_path / "repro-nonutf8.py"
    script.write_text("import sys\nsys.stdout.buffer.write(b'\\xff\\xfe')\n")
    rep = mod.check_report(good, repro_command="probe",
                           reproduce_cmd=f"{sys.executable} {script}")
    assert rep["verdict"] == "not_reproduced"
    assert any(f["severity"] == "P1" for f in rep["findings"])


def test_fallback_exploding_objects_no_raise(tmp_path):
    """_fallback_report total for exotic objects (R9 F3)."""
    mod = _load_audit_module()

    class Boom:
        def __repr__(self):
            raise RuntimeError("boom")

    class BadPath:
        def __fspath__(self):
            raise RuntimeError("boom-fspath")

    good = _good_results()
    rep = mod.check_report(good, repro_command=Boom(), commit=123)
    assert rep["verdict"] == "invalid"
    rep = mod.check_report(good, repro_command="probe", corpus=BadPath())
    assert rep["verdict"] == "invalid"


def test_padded_dc100_scale_follows_raw_name(tmp_path):
    """Identity/scale use the raw metric string; padding is significant (R9 F5)."""
    env = metric_envelope("M4-DC100 ", value=0.5, k=1, n=2,
                          denominator="d", weighting="uniform")
    env["ci95"] = [0.0, 1.0]
    r = _run_audit({"metrics": [env]}, tmp_path)
    assert r.returncode == 0, r.stdout  # scale 1.0 for trailing-space name


def test_empty_reproduce_cmd_is_p1_not_absent(tmp_path):
    """Supplied-but-empty reproduce_cmd != absent: P1 + not_reproduced (R10 F1)."""
    mod = _load_audit_module()
    rep = mod.check_report(_good_results(), repro_command="probe",
                           reproduce_cmd="")
    assert rep["verdict"] == "not_reproduced"
    assert any(f["severity"] == "P1" and "empty" in f["claim"]
               for f in rep["findings"])
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--reproduce-cmd", ""],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert json.loads(r.stdout)["verdict"] == "not_reproduced"


def test_nonstring_reproduce_cmd_p1(tmp_path):
    """Non-string cmd types -> P1 unparsable, never P0 fallback (R10 F2)."""
    mod = _load_audit_module()
    for cmd in (["echo", "hi"], b"echo hi", 123, Path("echo")):
        rep = mod.check_report(_good_results(), repro_command="probe",
                               reproduce_cmd=cmd)
        assert rep["verdict"] == "not_reproduced", (cmd, rep["verdict"])
        assert any(f["severity"] == "P1" and "unparsable" in f["claim"]
                   for f in rep["findings"]), rep["findings"]


def test_int_commit_gets_no_pin_credit(tmp_path):
    """Int commit stringifying to hex digits must not satisfy the pin (R10 F3)."""
    mod = _load_audit_module()
    res = {**_good_results(), "candidate_commit": "1234567"}
    rep = mod.check_report(res, repro_command="probe", commit=1234567)
    assert rep["verdict"] == "invalid"
    assert any(f["severity"] == "P0" for f in rep["findings"])


def test_infinity_evidence_strict_json(tmp_path):
    """1e400 evidence must not emit non-strict Infinity tokens (R10 F4)."""
    p = tmp_path / "inf.json"
    p.write_text('{"metrics":[{"metric":"M1","value":1e400,"k":1,"n":4,'
                 '"ci95":[0,1],"denominator":"d","weighting":"u",'
                 '"versions":{"system":"s","harness":"h","model":"m"},'
                 '"date":"2026-01-01"}]}')
    r = subprocess.run([sys.executable, str(AUDIT), str(p)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr

    def _boom(c):
        raise ValueError(c)
    report = json.loads(r.stdout, parse_constant=_boom)  # strict: no Infinity/NaN
    assert report["verdict"] == "invalid"


def test_nonutf8_repro_output_labeled_decode(tmp_path):
    """Non-UTF8 child output claims decode failure, not launch failure (R10 F8)."""
    mod = _load_audit_module()
    script = tmp_path / "repro-nonutf8.py"
    script.write_text("import sys\nsys.stdout.buffer.write(b'\\xff\\xfe')\n")
    rep = mod.check_report(_good_results(), repro_command="probe",
                           reproduce_cmd=f"{sys.executable} {script}")
    assert any("decod" in f["claim"] for f in rep["findings"]), rep["findings"]


def test_sha_sentinel_no_pin_credit(tmp_path):
    """Mistyped sha must not match sentinel prereg sha for pin credit (R10 F1)."""
    mod = _load_audit_module()
    script = tmp_path / "repro-sha.py"
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    script.write_text("import json\nprint(json.dumps({'metrics':[%r]}))\n" % env)
    res = {"metrics": [{**env, "ci95": [0.0, 1.0]}],
           "candidate_commit": "abc1234"}
    rep = mod.check_report(
        res, repro_command="probe", corpus_sha256=999,
        prereg={"corpus_sha256": "<non-string sha>", "commit": "abc1234"},
        commit="abc1234", reproduce_cmd=f"{sys.executable} {script}",
        baseline={"metrics": [{**env, "ci95": [0.0, 1.0]}]},
        baseline_cmd=f"{sys.executable} {script}")
    assert rep["verdict"] == "invalid", rep["verdict"]
    assert any(f["severity"] == "P0" for f in rep["findings"])


def test_prereg_int_commit_no_credit(tmp_path):
    """Numeric prereg commit is malformed, never pin credit (R10 F2)."""
    mod = _load_audit_module()
    script = tmp_path / "repro-pc.py"
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    script.write_text("import json\nprint(json.dumps({'metrics':[%r]}))\n" % env)
    res = {"metrics": [{**env, "ci95": [0.0, 1.0]}],
           "candidate_commit": "1234567"}
    rep = mod.check_report(
        res, repro_command="probe", corpus_sha256="x" * 64,
        prereg={"corpus_sha256": "x" * 64, "commit": 1234567},
        commit="1234567", reproduce_cmd=f"{sys.executable} {script}",
        baseline={"metrics": [{**env, "ci95": [0.0, 1.0]}]},
        baseline_cmd=f"{sys.executable} {script}")
    assert rep["verdict"] == "invalid"
    assert any(f["severity"] == "P0" for f in rep["findings"])


def test_empty_commit_and_prereg_invalid(tmp_path):
    """Supplied-but-empty pins are P0, not absent (R10 F3)."""
    p = tmp_path / "results.json"
    p.write_text(json.dumps(_good_results()))
    r = subprocess.run([sys.executable, str(AUDIT), str(p), "--commit", ""],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert json.loads(r.stdout)["verdict"] == "invalid"
    prereg = tmp_path / "prereg.json"
    prereg.write_text("{}")
    r = subprocess.run([sys.executable, str(AUDIT), str(p),
                        "--prereg", str(prereg)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1
    assert json.loads(r.stdout)["verdict"] == "invalid"


def test_baseline_cmd_without_baseline_p1(tmp_path):
    mod = _load_audit_module()
    script = tmp_path / "repro-bc.py"
    script.write_text("print('{\"metrics\": []}')\n")
    rep = mod.check_report(_good_results(), repro_command="probe",
                           baseline_cmd=f"{sys.executable} {script}")
    assert rep["verdict"] != "reproduced"
    assert any("baseline command given but no baseline" in f["claim"]
               for f in rep["findings"]), rep["findings"]


def test_seeds_mistyped_named_finding(tmp_path):
    mod = _load_audit_module()
    rep = mod.check_report(_good_results(), repro_command="probe",
                           reproduce_cmd="echo hi", seeds="3")
    assert rep["verdict"] == "invalid"
    assert any("seeds" in f["claim"] for f in rep["findings"]), rep["findings"]
    assert not any("could not process" in f["claim"] for f in rep["findings"])


def test_seeds_zero_empty_cmd_claim_visible(tmp_path):
    mod = _load_audit_module()
    rep = mod.check_report(_good_results(), repro_command="probe",
                           reproduce_cmd="", seeds=0)
    claims = [f["claim"] for f in rep["findings"]]
    assert any("seeds" in c for c in claims), claims
    assert any("empty" in c for c in claims), claims


def test_infinity_evidence_preserves_findings(tmp_path):
    p = tmp_path / "inf.json"
    p.write_text('{"metrics":[{"metric":"M1","value":1e400,"k":1,"n":4,'
                 '"ci95":[0,1],"denominator":"d","weighting":"u",'
                 '"versions":{"system":"s","harness":"h","model":"m"},'
                 '"date":"2026-01-01"}]}')
    r = subprocess.run([sys.executable, str(AUDIT), str(p)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 1

    def _boom(c):
        raise ValueError(c)
    report = json.loads(r.stdout, parse_constant=_boom)
    assert report["verdict"] == "invalid"
    assert not any("could not process" in f["claim"] for f in report["findings"]), \
        report["findings"]


def test_last_resort_constant_schema_valid():
    mod = _load_audit_module()
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    report = json.loads(mod._MINIMAL_INVALID_JSON)
    assert _mini_validate(report, schema) == []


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


def test_auditor_rejects_whitespace_version_pin(tmp_path):
    """Whitespace-only version string is a hollow pin (R216 F3)."""
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="d", weighting="uniform")
    env["versions"] = {**env["versions"], "system": " "}
    r = _run_audit({"metrics": [env]}, tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert report["verdict"] == "invalid"
    assert any(f["severity"] == "P0" and "versions" in f["claim"]
               for f in report["findings"])


def test_auditor_uppercase_corpus_sha_matches(tmp_path):
    """Uppercase prereg corpus_sha256 matches lowercase digest (R247 F2)."""
    import hashlib

    corpus = tmp_path / "bench.jsonl"
    corpus.write_text("{}\n")
    sha = hashlib.sha256(corpus.read_bytes()).hexdigest()
    prereg = tmp_path / "prereg.json"
    prereg.write_text(json.dumps(
        {"corpus_sha256": sha.upper(), "commit": "abc1234"}))
    cand = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                           denominator="d", weighting="uniform")
    cand = {**cand, "ci95": [0.0, 1.0]}
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"metrics": [cand],
                             "candidate_commit": "abc1234"}))
    base = tmp_path / "baseline.json"
    benvs = [{**metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                                denominator="d", weighting="uniform"),
              "ci95": [0.0, 1.0]}]
    base.write_text(json.dumps({"metrics": benvs}))
    r = subprocess.run(
        [sys.executable, str(AUDIT), str(p),
         "--corpus", str(corpus), "--prereg", str(prereg),
         "--commit", "abc1234", "--baseline", str(base),
         "--baseline-cmd", _reproduce_script(tmp_path, [0.25],
                                             "repro-base.py"),
         "--reproduce-cmd", _reproduce_script(tmp_path, [0.25],
                                              "repro-cand.py"),
         "--seeds", "3"],
        capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["verdict"] == "reproduced"


def test_auditor_uppercase_corpus_arg_matches(tmp_path):
    """Uppercase corpus_sha256 arg matches lowercase prereg (R248 F2)."""
    import hashlib

    from auditor.audit import check_report

    corpus = tmp_path / "bench.jsonl"
    corpus.write_text("{}\n")
    sha = hashlib.sha256(corpus.read_bytes()).hexdigest()
    cand = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                           denominator="d", weighting="uniform")
    cand = {**cand, "ci95": [0.0, 1.0]}
    results = {"metrics": [cand], "candidate_commit": "abc1234"}
    benvs = [{**metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                                denominator="d", weighting="uniform"),
              "ci95": [0.0, 1.0]}]
    baseline = {"metrics": benvs}
    report = check_report(
        results,
        repro_command=f"{sys.executable} {AUDIT} results.json",
        corpus=str(corpus), corpus_sha256=sha.upper(),
        prereg={"corpus_sha256": sha, "commit": "abc1234"},
        commit="abc1234", baseline=baseline,
        baseline_cmd=_reproduce_script(tmp_path, [0.25], "repro-base.py"),
        reproduce_cmd=_reproduce_script(tmp_path, [0.25], "repro-cand.py"),
        seeds=3)
    assert not any("corpus hash does not match" in f["claim"]
                   for f in report["findings"]), report["findings"]
    assert report["verdict"] == "reproduced", report
