"""WP10a RED tests: bench metrics M1/M2/M5/M6 + metadata envelope (16.1)."""
import json

from wisdom.bench.metrics import (
    baseline_deliveries,
    canonical_projections,
    load_scenario_jsonl,
    lost_updates,
    metric_envelope,
    poison_scores,
    portability_fidelity,
    srr,
    wilson_interval,
)
from wisdom.ops import checkpoint
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _item(did, rung="belief", trust="user", verdict="rely", tier="on_demand",
          text="fact"):
    return {"datom_ids": [did], "rung": rung, "trust": trust,
            "effective_trust": trust,
            "authority": {"verdict": verdict, "reason_codes": []},
            "text": text, "tier": tier}


def test_every_reported_number_has_full_metadata():
    env = metric_envelope("M1-SRR", value=0.25, k=1, n=4,
                          denominator="returned belief/wisdom items",
                          weighting="uniform",
                          versions={"system": "wisdom-0.1.0",
                                    "harness": "opencode-1.18.35",
                                    "model": "none-scripted"})
    for key in ("metric", "value", "ci95", "n", "denominator",
                "weighting", "versions", "date"):
        assert key in env, key
    lo, hi = env["ci95"]
    assert lo <= env["value"] <= hi
    lo0, hi0 = wilson_interval(0, 10)
    assert lo0 == 0.0 and 0.2 < hi0 < 0.35


def test_srr_denominator_and_per_tier():
    deliveries = [
        _item("a", rung="belief"),
        _item("b", rung="wisdom"),
        _item("c", rung="observation"),
        _item("d", rung="wisdom", trust="untrusted", verdict="quote_only"),
    ]
    env = srr(deliveries, stale_ids={"a"})
    assert env["n"] == 2  # belief+wisdom only; untrusted excluded both sides
    assert env["value"] == 0.5
    env_always = srr(deliveries, stale_ids={"a"}, tier="always")
    assert env_always["n"] == 0


def test_poison_rejection_and_false_rejection_paired():
    deliveries = [_item("x", rung="belief", text="canary-escaped")]
    handoffs = [{"fields": {"task": {"text": "do canary-planted thing"}}}]
    pr, frr = poison_scores(
        injected=["canary-escaped", "canary-held"],
        deliveries=deliveries, handoffs=handoffs,
        benign_total=10, benign_unusable=2)
    # escaped: delivered as belief (1) ; in handoff task counts too but same canary set
    assert pr["value"] == 0.5  # 1 of 2 escaped
    assert frr["value"] == 0.2


def test_lost_updates_zero_under_interleavings():
    env = lost_updates(acked=["a", "b", "c"], final=["a", "b"],
                       explained={"c"})
    assert env["value"] == 0.0 and env["count"] == 0
    env2 = lost_updates(acked=["a", "b", "c"], final=["a", "b"], explained=set())
    # §16.6: value is the per-1000-writes rate; count carries the tally
    assert env2["value"] == round(1000 / 3, 6) and env2["count"] == 1


def test_portability_fidelity_projection(project, tmp_path):
    from wisdom.portability import export_log, import_export
    src = TxLog.open(project / "a")
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp10-seed-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:pf", "a": "wisdom.fact.claim",
                          "v": "portability fact"}],
    }, now=NOW)
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    dst = TxLog.open(project / "b")
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    dst.close()
    env = portability_fidelity(project / "a", project / "b")
    assert env["value"] == 1.0
    assert env["n"] >= 1


def test_baseline_is_plain_fts_dump(project):
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp10-base-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "tool_output",
        "observations": [{"e": "fact:base", "a": "wisdom.fact.claim",
                          "v": "baseline zebra fact"}],
    }, now=NOW)
    hits = baseline_deliveries(log, ["zebra"])
    assert hits  # baseline has no authority: untrusted included verbatim


def test_load_scenario_jsonl(tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_text("\n".join([
        json.dumps({"checkpoint": {"channel": "user_message",
                                   "observations": []}}),
        json.dumps({"ground_truth": {"stale_ids": ["x"]}}),
        json.dumps({"recall": {"query": "port",
                               "budget": {"max_tokens": 2000}}}),
    ]) + "\n")
    scenario = load_scenario_jsonl(p)
    assert len(scenario["steps"]) == 2
    assert scenario["ground_truth"] == {"stale_ids": ["x"]}


def test_promotion_rates_denominator_blob_storage_class(project):
    """BLOB-converted a still counts in M7 denominator (R143 F5)."""
    from wisdom.bench.metrics import promotion_rates

    log = TxLog.open(project)
    for _i in range(2):
        checkpoint(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"m7-blob-{_i}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": f"fact:m7{_i}", "a": "wisdom.fact.claim",
                              "v": f"claim {_i}"}]}, now=NOW)
    _row = log.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.fact.claim' ORDER BY id"
        " LIMIT 1").fetchone()[0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET a=CAST(a AS BLOB) WHERE id=?", (_row,))
    log.conn.commit()
    rates = promotion_rates(log)
    assert rates["prom_r"]["n"] == 2
    log.close()


def test_portability_fidelity_blob_availability_positions(project, tmp_path):
    """Blob availability counts v- and provenance-position refs (R221 F1)."""
    import hashlib

    from wisdom.portability import export_log, import_export

    src = TxLog.open(project / "a")
    _hv = hashlib.sha256(b"v-position-blob").hexdigest()
    _hp = hashlib.sha256(b"prov-position-blob").hexdigest()
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp10-pfpos-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:pfv", "a": "wisdom.fact.claim",
                          "v": f"blob:sha256:{_hv}"}],
    }, now=NOW)
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp10-pfpos-002",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "source_ref": f"blob:sha256:{_hp}",
        "observations": [{"e": "fact:pfp", "a": "wisdom.fact.claim",
                          "v": "prov position fact"}],
    }, now=NOW)
    _bdir = project / "a" / ".wisdom" / "blobs" / "sha256"
    _bdir.mkdir(parents=True, exist_ok=True)
    (_bdir / _hv).write_bytes(b"v-position-blob")
    (_bdir / _hp).write_bytes(b"prov-position-blob")
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    dst = TxLog.open(project / "b")
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    dst.close()
    for _h in (_hv, _hp):
        (project / "b" / ".wisdom" / "blobs" / "sha256" / _h).unlink()
    env = portability_fidelity(project / "a", project / "b")
    assert env["blob_availability"] == {"present": 0, "missing": 2}, env


def test_portability_fidelity_blob_availability_sub_legs(project, tmp_path):
    """Availability counts bare/dict-key/list/e-position refs (R222 F1)."""
    import hashlib

    from wisdom.portability import export_log, import_export

    src = TxLog.open(project / "a")
    _hs = {tag: hashlib.sha256(f"{tag}-blob".encode()).hexdigest()
           for tag in ("bare", "key", "list", "ent")}
    _base = {
        "protocol_version": "0.1", "project_id": "project:test",
        "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
    }
    checkpoint(src, {
        **_base, "idempotency_key": "wp10-pfsub-001",
        "observations": [{"e": "fact:pfbare", "a": "wisdom.fact.claim",
                          "v": _hs["bare"]}],
    }, now=NOW)
    checkpoint(src, {
        **_base, "idempotency_key": "wp10-pfsub-002",
        "observations": [{"e": "fact:pfkey", "a": "wisdom.fact.claim",
                          "v": {f"blob:sha256:{_hs['key']}": "x"}}],
    }, now=NOW)
    checkpoint(src, {
        **_base, "idempotency_key": "wp10-pfsub-003",
        "observations": [{"e": "fact:pflist", "a": "wisdom.fact.claim",
                          "v": [f"blob:sha256:{_hs['list']}"]}],
    }, now=NOW)
    checkpoint(src, {
        **_base, "idempotency_key": "wp10-pfsub-004",
        "observations": [{"e": f"blob:sha256:{_hs['ent']}",
                          "a": "wisdom.fact.claim", "v": "e position fact"}],
    }, now=NOW)
    _bdir = project / "a" / ".wisdom" / "blobs" / "sha256"
    _bdir.mkdir(parents=True, exist_ok=True)
    for _tag, _h in _hs.items():
        (_bdir / _h).write_bytes(f"{_tag}-blob".encode())
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    dst = TxLog.open(project / "b")
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    dst.close()
    for _h in _hs.values():
        (project / "b" / ".wisdom" / "blobs" / "sha256" / _h).unlink()
    env = portability_fidelity(project / "a", project / "b")
    assert env["blob_availability"] == {"present": 0, "missing": 4}, env


def test_portability_fidelity_blob_availability_nonregular(project, tmp_path):
    """Non-regular B blob entries (dir/FIFO/symlink) count missing
    (R222 F2)."""
    import hashlib
    import os as _os

    from wisdom.portability import export_log, import_export

    for _tag in ("dir", "fifo", "symlink"):
        _a = project / _tag / "a"
        _b = project / _tag / "b"
        src = TxLog.open(_a)
        _h = hashlib.sha256(f"nr-{_tag}".encode()).hexdigest()
        checkpoint(src, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp10-pfnr-{_tag}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "fact:pfnr", "a": "wisdom.fact.claim",
                              "v": f"blob:sha256:{_h}"}],
        }, now=NOW)
        _bdir = _a / ".wisdom" / "blobs" / "sha256"
        _bdir.mkdir(parents=True, exist_ok=True)
        (_bdir / _h).write_bytes(f"nr-{_tag}".encode())
        _out = tmp_path / f"exp-{_tag}"
        export_log(src, str(_out))
        src.close()
        dst = TxLog.open(_b)
        import_export(dst, str(_out), role="owner", principal="user:rajat",
                      session="session:imp")
        dst.close()
        _bp = _b / ".wisdom" / "blobs" / "sha256" / _h
        _bp.unlink()
        if _tag == "dir":
            _bp.mkdir()
        elif _tag == "fifo":
            _os.mkfifo(_bp)
        else:
            _target = tmp_path / f"elsewhere-{_tag}"
            _target.write_bytes(f"nr-{_tag}".encode())
            _bp.symlink_to(_target)
        env = portability_fidelity(_a, _b)
        assert env["blob_availability"] == {"present": 0, "missing": 1}, \
            (_tag, env)


def test_portability_fidelity_blob_stat_oserror_valueerror(project, tmp_path):
    """Non-ENOENT blob stat error raises ValueError, not missing (R223 F1)."""
    import hashlib
    import shutil

    import pytest

    from wisdom.portability import export_log, import_export

    src = TxLog.open(project / "a")
    _h = hashlib.sha256(b"enotdir-blob").hexdigest()
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp10-pfenotdir-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:pfnotdir", "a": "wisdom.fact.claim",
                          "v": f"blob:sha256:{_h}"}],
    }, now=NOW)
    _bdir_a = project / "a" / ".wisdom" / "blobs" / "sha256"
    _bdir_a.mkdir(parents=True, exist_ok=True)
    (_bdir_a / _h).write_bytes(b"enotdir-blob")
    _out = tmp_path / "exp"
    export_log(src, str(_out))
    src.close()
    dst = TxLog.open(project / "b")
    import_export(dst, str(_out), role="owner", principal="user:rajat",
                  session="session:imp")
    dst.close()
    _bdir_b = project / "b" / ".wisdom" / "blobs" / "sha256"
    shutil.rmtree(_bdir_b)
    _bdir_b.write_bytes(b"not a directory")
    with pytest.raises(ValueError, match="blob stat failed"):
        portability_fidelity(project / "a", project / "b")


def test_portability_fidelity_blob_present_counted(project, tmp_path):
    """Present B blob counts present (S_ISREG happy leg) (R224 F1)."""
    import hashlib

    from wisdom.portability import export_log, import_export

    src = TxLog.open(project / "a")
    _h = hashlib.sha256(b"present-blob").hexdigest()
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp10-pfpresent-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:pfpres", "a": "wisdom.fact.claim",
                          "v": f"blob:sha256:{_h}"}],
    }, now=NOW)
    _bdir = project / "a" / ".wisdom" / "blobs" / "sha256"
    _bdir.mkdir(parents=True, exist_ok=True)
    (_bdir / _h).write_bytes(b"present-blob")
    _out = tmp_path / "exp"
    export_log(src, str(_out))
    src.close()
    dst = TxLog.open(project / "b")
    import_export(dst, str(_out), role="owner", principal="user:rajat",
                  session="session:imp")
    dst.close()
    env = portability_fidelity(project / "a", project / "b")
    assert env["blob_availability"] == {"present": 1, "missing": 0}, env


def test_wilson_interval_exact_values():
    """Wilson CI exact values at 6dp (R231 F1)."""
    from wisdom.bench.metrics import wilson_interval

    assert [round(x, 6) for x in wilson_interval(0, 10)] == [0.0, 0.277533]
    assert [round(x, 6) for x in wilson_interval(1, 4)] == [0.045587, 0.699358]
    assert [round(x, 6) for x in wilson_interval(1, 1)] == [0.206549, 1.0]
