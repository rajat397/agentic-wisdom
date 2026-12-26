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
    r = _run_audit(_good_results(), tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert report["verdict"] == "pass", report


def test_auditor_rejects_seeded_fake(tmp_path):
    fake = metric_envelope("M1-SRR", value=0.99, k=1, n=100,
                           denominator="returned belief/wisdom items",
                           weighting="uniform")
    r = _run_audit({"metrics": [fake]}, tmp_path)
    assert r.returncode == 1
    report = json.loads(r.stdout)
    assert report["verdict"] == "fail"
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
        assert f["repro"].startswith("python"), f
