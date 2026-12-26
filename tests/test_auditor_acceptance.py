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


def test_reproduce_three_seeds_match(tmp_path):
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
    assert report["verdict"] == "reproduced"
    assert report["metrics"][0]["verdict"] == "match"
    assert report["metrics"][0]["audited"] == 0.25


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


def test_report_conforms_to_schema_required_keys(tmp_path):
    schema = json.loads((AUDIT.parent / "report.schema.json").read_text())
    good = _good_results()
    good["metrics"][0]["value"] = 0.99  # force a finding
    r = _run_audit(good, tmp_path)
    report = json.loads(r.stdout)
    for key in schema["required"]:
        assert key in report, key
    assert report["verdict"] in schema["properties"]["verdict"]["enum"]
    item_req = schema["properties"]["findings"]["items"]["required"]
    assert report["findings"], "expected at least one finding"
    for f in report["findings"]:
        for key in item_req:
            assert key in f, (key, f)
        assert f["repro_command"].startswith("python3 ")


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
