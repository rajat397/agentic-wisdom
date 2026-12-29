"""WP5 RED tests: forget/TTL honesty (spec 11, C-501-505, C-310/314)."""

import json

import pytest

from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, forget, recall, set_legal_hold, ttl_sweep
from wisdom.portability import export_log, verify_export
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"
OLD = "2026-01-01T00:00:00.000000Z"


def _seed(log, text="port fact", key="s1", entity="fact:x", a="wisdom.fact.claim",
          now=NOW, session="session:test"):
    return checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp5-seed-{key}",
        "project_id": "project:test", "session_id": session,
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": entity, "a": a, "v": text}],
    }, now=now)["accepted"][0]


def _forget_req(**over):
    req = {
        "protocol_version": "0.1", "idempotency_key": "wp5-forget-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "selectors": {"datom_ids": []},
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }
    req.update(over)
    return req


def _recall_texts(log, text="port"):
    return [i["text"] for i in recall(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp5-rec-{abs(hash(text)) % 99999:05d}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": text}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)["items"]]


def test_rebuild_excludes_redacted_and_retracted(project):
    log = TxLog.open(project)
    a = _seed(log, text="port alpha fact", key="rb1", entity="fact:rb1")
    b = _seed(log, text="port beta fact", key="rb2", entity="fact:rb2")
    forget(log, _forget_req(selectors={"datom_ids": [a]}), now=NOW)
    forget(log, _forget_req(idempotency_key="wp5-forget-0002", mode="expire",
                             selectors={"datom_ids": [b]}), now=NOW)
    log.rebuild_views()
    assert _recall_texts(log) == []
    (n,) = log.conn.execute(
        "SELECT count(*) FROM fts_doc WHERE datom_id IN (?,?)", (a, b)).fetchone()
    assert n == 0


def test_redacted_payload_absent_from_export(project):
    log = TxLog.open(project)
    tid = _seed(log, text="zebra-canary-12345 secret fact", key="ex1",
                entity="fact:canary")
    forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    out = project.parent / "exp-redacted"
    export_log(log, str(out))
    blob = (out / "log.jsonl").read_text() + (out / "manifest.json").read_text()
    assert "zebra-canary-12345" not in blob
    assert verify_export(str(out))["ok"] is True


def test_selectors_entity_and_attribute(project):
    log = TxLog.open(project)
    _seed(log, text="port one", key="se1", entity="fact:sel")
    _seed(log, text="port two", key="se2", entity="fact:sel", a="wisdom.task.state")
    _seed(log, text="port three", key="se3", entity="fact:other")
    out = forget(log, _forget_req(selectors={"entity": "fact:sel"}), now=NOW)
    assert out["affected_datoms"] == 2
    assert _recall_texts(log) == ["port three"]


def test_selectors_older_than(project):
    log = TxLog.open(project)
    _seed(log, text="port old one", key="ot1", entity="fact:ot1", now=OLD)
    _seed(log, text="port new one", key="ot2", entity="fact:ot2", now=NOW)
    out = forget(log, _forget_req(
        selectors={"older_than": "2026-06-01T00:00:00Z"}), now=NOW)
    assert out["affected_datoms"] == 1
    assert _recall_texts(log) == ["port new one"]


def test_legal_hold_partial_and_full_block(project):
    log = TxLog.open(project)
    held = _seed(log, text="port held fact", key="lh1", entity="fact:lh1")
    free = _seed(log, text="port free fact", key="lh2", entity="fact:lh2")
    set_legal_hold(log, [held])
    out = forget(log, _forget_req(selectors={"datom_ids": [held, free]}), now=NOW)
    assert out["status"] == "partial"
    assert out["held"] == [held]
    assert _recall_texts(log) == ["port held fact"]
    with pytest.raises(WisdomError) as err:
        forget(log, _forget_req(idempotency_key="wp5-forget-0010",
                                 selectors={"datom_ids": [held]}), now=NOW)
    assert err.value.code == "WISDOM_E_LEGAL_HOLD"


def test_shred_reports_not_shreddable(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port inline fact", key="sh1", entity="fact:sh")
    log.destroy_key(tid)  # simulate keyless legacy target
    head = log.head()
    out = forget(log, _forget_req(mode="shred",
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["status"] == "partial"
    assert out["not_shreddable"] == [tid]
    assert out["blobs_shredded"] == 0
    assert log.head() == head


def test_receipt_verification_fields(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port verify fact", key="vf1", entity="fact:vf")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert out["verified_at"] == NOW
    assert out["verification"]["chain_ok"] is True
    assert out["verification"]["fts_absent"] is True
    assert out["verification"]["canary_absent"] is True
    assert out["targets"] == [tid]
    assert out["held"] == []
    assert out["plaintext_limitation"] is False  # WP5b: redact destroys the key


def test_ttl_sweep_expires_old_observation(project):
    log = TxLog.open(project)
    _seed(log, text="port stale obs", key="tt1", entity="fact:ttl1", now=OLD)
    _seed(log, text="port fresh obs", key="tt2", entity="fact:ttl2", now=NOW)
    out = ttl_sweep(log, now=NOW)
    assert out["swept"] == 1
    assert _recall_texts(log) == ["port fresh obs"]
    assert ttl_sweep(log, now=NOW)["swept"] == 0


def test_dry_run_with_entity_selector(project):
    log = TxLog.open(project)
    _seed(log, text="port dry fact", key="dr1", entity="fact:dry")
    head = log.head()
    out = forget(log, _forget_req(mode="redact", dry_run=True,
                                  selectors={"entity": "fact:dry"}), now=NOW)
    assert out["affected_datoms"] == 1
    assert log.head() == head


# --- Adversarial-review fix tests (WP5 review findings 1-13) ---

def test_scrubbed_export_import_does_not_resurrect(tmp_path):
    from wisdom.portability import import_export
    src = TxLog.open(tmp_path / "src")
    tid = _seed(src, text="zebra resurrect canary", key="rs1", entity="fact:rs")
    forget(src, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    dst = TxLog.open(tmp_path / "dst")
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    assert _recall_texts(dst) == []
    assert _recall_texts(dst, text="redacted") == []
    dst.rebuild_views()
    assert _recall_texts(dst) == []
    assert _recall_texts(dst, text="redacted") == []


def test_verify_exemption_requires_real_redact(tmp_path):
    src = TxLog.open(tmp_path / "src")
    _seed(src, text="port innocent fact", key="vf9", entity="fact:vf9")
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    lines = (out / "log.jsonl").read_text().splitlines()
    objs = [json.loads(ln) for ln in lines]
    d = objs[0]["datoms"][0]
    d["v"] = {"redacted": True, "original_id": d["id"]}
    (out / "log.jsonl").write_text(
        "\n".join(json.dumps(o) for o in objs) + "\n")
    assert verify_export(str(out))["ok"] is False


def test_redacted_rung_export_verifies(project):
    from wisdom.ops import commit
    log = TxLog.open(project)
    tid = _seed(log, text="port rung fact", key="rr1", entity="fact:rr")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-commit-rr1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    (rung_id,) = log.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.rung'").fetchone()
    forget(log, _forget_req(selectors={"datom_ids": [rung_id]}), now=NOW)
    out = project.parent / "exp-rung"
    export_log(log, str(out))
    assert verify_export(str(out))["ok"] is True


def test_expire_receipt_honest_copies(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port expire fact", key="ec1", entity="fact:ec")
    out = forget(log, _forget_req(mode="expire",
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["remaining_copies"] == ["log", "exports"]
    assert out["plaintext_limitation"] is True


def test_receipt_fields_match_independent_inspection(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port inspect fact", key="ri1", entity="fact:ri")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert out["targets"] == [tid]
    assert out["held"] == []
    assert out["indexes_purged"] == ["fts"]
    _reds = [log.plain_v(json.loads(r[1]), r[0]) for r in log.conn.execute(
        "SELECT id, v_json FROM datom WHERE op='redact'")]
    assert sum(1 for _v in _reds if _v.get("original_id") == tid) == 1
    assert log.conn.execute(
        "SELECT count(*) FROM fts_doc WHERE datom_id = ?", (tid,)).fetchone()[0] == 0


def test_blob_hashes_strict_and_exact(project):
    import pytest as _pt

    log = TxLog.open(project)
    h = "a" * 64
    tid = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-seed-blob1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:blob", "a": "wisdom.fact.claim",
                          "v": {"blob_ref": f"blob:sha256:{h}"}}],
    }, now=NOW)["accepted"][0]
    for bad in (["%"], ["abc"], [h[:40]]):
        with _pt.raises(WisdomError) as err:
            forget(log, _forget_req(selectors={"blob_hashes": bad}), now=NOW)
        assert err.value.code == "WISDOM_E_INVALID_REQUEST", bad
    out = forget(log, _forget_req(selectors={"blob_hashes": [h]}), now=NOW)
    assert out["targets"] == [tid]
    assert _recall_texts(log, text="blob") == []


def test_ttl_sweep_spares_meta_datoms(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port meta fact", key="mm1", entity="fact:mm", now=OLD)
    # an endorsement-shaped meta datom, aged past the 7d observation TTL
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-seed-meta1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": tid, "a": "wisdom.trust.endorse", "v": True}],
    }, now=OLD)
    out = ttl_sweep(log, now=NOW)
    assert tid in out["ids"]  # the plain fact aged out
    (n,) = log.conn.execute(
        "SELECT count(*) FROM datom WHERE a='wisdom.trust.endorse'"
        " AND op='retract'").fetchone()
    assert n == 0  # endorsement plumbing untouched


def test_duplicate_datom_ids_deduped(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port dup fact", key="dp1", entity="fact:dp")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid, tid]}), now=NOW)
    assert out["affected_datoms"] == 1


def test_selector_presence_types_and_auth_order(project):
    import pytest as _pt

    log = TxLog.open(project)
    _seed(log, text="port sel fact", key="sp1", entity="fact:sp")
    out = forget(log, _forget_req(selectors={"entity": "fact:missing"}), now=NOW)
    assert out["affected_datoms"] == 0
    for sel in ({"datom_ids": "abc"}, {"older_than": "garbage"},
                {"entity": 123}):
        with _pt.raises(WisdomError) as err:
            forget(log, _forget_req(selectors=sel), now=NOW)
        assert err.value.code == "WISDOM_E_INVALID_REQUEST", sel
    with _pt.raises(WisdomError) as err:
        forget(log, _forget_req(
            selectors={"entity": "fact:missing"},
            authorization={"principal": "user:x", "role": "intruder"}), now=NOW)
    assert err.value.code == "WISDOM_E_UNAUTHORIZED"


def test_verification_failure_partial_and_retry(project, monkeypatch):
    import pytest as _pt

    log = TxLog.open(project)
    tid = _seed(log, text="port verify fail fact", key="vf2", entity="fact:vf2")
    monkeypatch.setattr(log, "verify_chain", lambda: 1)
    with _pt.raises(WisdomError) as err:
        forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert err.value.code == "WISDOM_E_PARTIAL"
    assert err.value.details["targets"] == [tid]
    assert err.value.details["redaction_ids"]
    with _pt.raises(WisdomError) as err2:
        forget(log, _forget_req(idempotency_key="wp5-forget-0099",
                                 selectors={"datom_ids": [tid]}), now=NOW)
    assert err2.value.code == "WISDOM_E_PARTIAL"


def test_hold_matrix_expire_and_shred(project):
    log = TxLog.open(project)
    held = _seed(log, text="port held2 fact", key="hm1", entity="fact:hm1")
    free = _seed(log, text="port free2 fact", key="hm2", entity="fact:hm2")
    set_legal_hold(log, [held])
    out = forget(log, _forget_req(mode="expire",
                                  selectors={"datom_ids": [held, free]}), now=NOW)
    assert out["status"] == "partial" and out["held"] == [held]
    out = forget(log, _forget_req(idempotency_key="wp5-forget-0088", mode="shred",
                                  selectors={"datom_ids": [held, free]}), now=NOW)
    assert out["held"] == [held] and out["blobs_shredded"] == 1
    assert out["not_shreddable"] == []


def test_tombstone_shape_and_receipt_redaction_id(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port tomb fact", key="tb1", entity="fact:tb")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    _tomb = log.conn.execute(
        "SELECT id, v_json FROM datom WHERE op='redact'").fetchone()
    v = log.plain_v(json.loads(_tomb[1]), _tomb[0])
    assert v["redacted"] is True
    assert v["original_id"] == tid
    assert v["reason_class"] == "user_request"
    assert v["redaction_id"]
    assert out["redaction_id"] == v["redaction_id"]


# --- Deferred completions: C-506 gaps, C-507 lifetime, holds travel, range ---

def test_c506_no_silent_gaps(project):
    log = TxLog.open(project)
    a = _seed(log, text="port gap one", key="g1", entity="fact:g1")
    b = _seed(log, text="port gap two", key="g2", entity="fact:g2")
    forget(log, _forget_req(selectors={"datom_ids": [a]}), now=NOW)
    forget(log, _forget_req(idempotency_key="wp5-forget-0202", mode="expire",
                             selectors={"datom_ids": [b]}), now=NOW)
    _reds = [log.plain_v(json.loads(r[1]), r[0]) for r in log.conn.execute(
        "SELECT id, v_json FROM datom WHERE op='redact'")]
    n1 = sum(1 for _v in _reds if _v.get("original_id") == a)
    _rets = [log.plain_v(json.loads(r[1]), r[0]) for r in log.conn.execute(
        "SELECT id, v_json FROM datom WHERE op='retract'")]
    n2 = sum(1 for _v in _rets if _v == b)
    assert n1 == 1 and n2 == 1  # every erased position has a tombstone
    assert log.verify_chain() is None


def test_c507_receipt_backup_lifetime(project):
    log = TxLog.open(project)
    tid = _seed(log, text="port backup fact", key="bk1", entity="fact:bk")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert out["backup_lifetime_days"] == 30
    assert out["remaining_copies"] == ["exports"]
    log2_dir = project.parent / "bk2"
    log2 = TxLog.open(log2_dir)
    log2.set_meta("retention.backup_lifetime_days", "7")
    tid2 = _seed(log2, text="port backup two", key="bk2", entity="fact:bk2")
    out2 = forget(log2, _forget_req(selectors={"datom_ids": [tid2]}), now=NOW)
    assert out2["backup_lifetime_days"] == 7


def test_legal_holds_travel_in_export(tmp_path):
    from wisdom.portability import import_export
    src = TxLog.open(tmp_path / "src")
    tid = _seed(src, text="port held travel", key="ht1", entity="fact:ht")
    set_legal_hold(src, [tid])
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    dst = TxLog.open(tmp_path / "dst")
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    with pytest.raises(WisdomError) as err:
        forget(dst, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert err.value.code == "WISDOM_E_LEGAL_HOLD"


def test_selector_valid_time_range(project):
    log = TxLog.open(project)
    def seedw(text, key, entity, vf, vt):
        obs = {"e": entity, "a": "wisdom.fact.claim", "v": text}
        if vf:
            obs["valid_from"] = vf
        if vt:
            obs["valid_to"] = vt
        return checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"wp5-seed-{key}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [obs],
        }, now=NOW)["accepted"][0]
    seedw("port window one", "w1", "fact:w1", "2026-01-01T00:00:00Z",
          "2026-03-01T00:00:00Z")
    seedw("port window two", "w2", "fact:w2", "2026-05-01T00:00:00Z",
          "2026-07-01T00:00:00Z")
    seedw("port window three", "w3", "fact:w3", None, None)
    out = forget(log, _forget_req(selectors={
        "valid_time_range": ["2026-04-01T00:00:00Z", "2026-06-01T00:00:00Z"]}),
        now=NOW)
    # overlap semantics: May-Jul overlaps; unbounded overlaps everything;
    # Jan-Mar ends before the window.
    assert out["affected_datoms"] == 2
    # Jan-Mar window ends before the range: no tombstone for it. (It is also
    # expired at NOW, so recall alone cannot prove non-erasure.)
    (n,) = log.conn.execute(
        "SELECT count(*) FROM datom WHERE op='redact'"
        " AND json_extract(v_json,'$.original_id') IN"
        " (SELECT id FROM datom WHERE e='fact:w1')").fetchone()
    assert n == 0
    assert _recall_texts(log) == []


# --- Review fixes: backup bounds, holds subset/report, C-506 audit, ranges ---

def test_backup_lifetime_invalid_defaults_and_partial_field(project, monkeypatch):
    import pytest as _pt

    log = TxLog.open(project)
    log.set_meta("retention.backup_lifetime_days", "-5")
    tid = _seed(log, text="port backup neg", key="bk9", entity="fact:bk9")
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert out["backup_lifetime_days"] == 30
    tid2 = _seed(log, text="port backup fail", key="bk8", entity="fact:bk8")
    monkeypatch.setattr(log, "verify_chain", lambda: 1)
    with _pt.raises(WisdomError) as err:
        forget(log, _forget_req(idempotency_key="wp5-forget-0303",
                                 selectors={"datom_ids": [tid2]}), now=NOW)
    assert err.value.details["backup_lifetime_days"] == 30


def test_holds_subset_verify_and_import_dropped_report(tmp_path):
    from wisdom.portability import import_export
    src = TxLog.open(tmp_path / "src")
    a = _seed(src, text="port held a", key="ha", entity="fact:ha")
    b = _seed(src, text="port scrub b", key="hb", entity="fact:hb")
    set_legal_hold(src, [a])
    forget(src, _forget_req(selectors={"datom_ids": [b]}), now=NOW)
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    manifest = json.loads((out / "manifest.json").read_text())
    manifest["legal_holds"] = [a, b, "sha256:" + "0" * 64]
    (out / "manifest.json").write_text(json.dumps(manifest))
    assert verify_export(str(out))["ok"] is False  # bogus hold id rejected
    manifest["legal_holds"] = [a, b]
    (out / "manifest.json").write_text(json.dumps(manifest))
    assert verify_export(str(out))["ok"] is True
    dst = TxLog.open(tmp_path / "dst")
    report = import_export(dst, str(out), role="owner",
                           principal="user:rajat", session="session:imp")
    assert report["holds_dropped"] == [b]  # scrubbed original skipped at import


def test_c506_selector_erasure_audit(project):
    log = TxLog.open(project)
    ids = [_seed(log, text=f"port audit {i}", key=f"au{i}", entity="fact:au")
           for i in range(3)]
    out = forget(log, _forget_req(selectors={"entity": "fact:au"}), now=NOW)
    assert out["affected_datoms"] == 3
    (n,) = log.conn.execute("SELECT count(*) FROM datom WHERE op='redact'").fetchone()
    assert n == 3
    assert log.verify_chain() is None


def test_valid_time_range_boundaries(project):
    import pytest as _pt

    log = TxLog.open(project)
    def seedw(text, key, entity, vf, vt):
        obs = {"e": entity, "a": "wisdom.fact.claim", "v": text}
        if vf:
            obs["valid_from"] = vf
        if vt:
            obs["valid_to"] = vt
        return checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"wp5-seed-{key}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [obs],
        }, now=NOW)["accepted"][0]
    seedw("port edge fact", "e1", "fact:edge", "2026-01-01T00:00:00Z",
          "2026-04-01T00:00:00Z")
    with _pt.raises(WisdomError) as err:
        forget(log, _forget_req(selectors={
            "valid_time_range": ["2026-06-01T00:00:00Z", "2026-04-01T00:00:00Z"]}),
            now=NOW)
    assert err.value.code == "WISDOM_E_INVALID_REQUEST"
    out = forget(log, _forget_req(selectors={
        "valid_time_range": ["2026-04-01T00:00:00Z", "2026-06-01T00:00:00Z"]}),
        now=NOW)
    assert out["affected_datoms"] == 0  # valid_to == range_from: no half-open overlap


def test_ttl_sweep_uses_last_corroboration_anchor(project):
    """Source-checked fact survives sweep (age from check, not own tx)."""
    log = TxLog.open(project)

    def _seed_sr(text, key, entity, when, source_ref=None):
        req = {
            "protocol_version": "0.1", "idempotency_key": f"wp5-{key}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": entity, "a": "wisdom.fact.claim",
                              "v": text}],
        }
        if source_ref:
            req["source_ref"] = source_ref
        return checkpoint(log, req, now=when)["accepted"][0]

    _tid = _seed_sr("port sourced fact", "sw-a1", "fact:sw1",
                    "2026-01-01T00:00:00Z", source_ref="src:x")
    _ctl = _seed_sr("port control fact", "sw-a2", "fact:sw2",
                    "2026-01-01T00:00:00Z")
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-swcheck",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": True}}],
    }, now="2026-01-05T00:00:00Z")
    out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert out["ids"] == [_ctl]
    log.close()


def test_ttl_sweep_boundary_equalities(project):
    """vt==sweep-now and age==ttl both sweep (sole-leg) (R187 F2)."""
    _la = TxLog.open(project / "a")
    checkpoint(_la, {
        "protocol_version": "0.1", "idempotency_key": "wp5-eq-a01",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:eqa", "a": "wisdom.fact.claim",
                          "v": "port eq a", "valid_to": "2026-01-08T00:00:00Z"}],
    }, now="2026-01-07T00:00:00Z")
    assert ttl_sweep(_la, now="2026-01-08T00:00:00Z")["swept"] == 1
    _la.close()
    _lb = TxLog.open(project / "b")
    _seed(_lb, text="port eq b", key="eqb", entity="fact:eqb",
          now="2026-01-01T00:00:00Z")
    assert ttl_sweep(_lb, now="2026-01-08T00:00:00Z")["swept"] == 1
    _lb.close()


def test_forget_valid_time_point_range_includes_vf_at_end(project):
    """[T,T] point range includes vf==T item (R187 F4)."""
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-pr-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:pr", "a": "wisdom.fact.claim",
                          "v": "port point range",
                          "valid_from": "2026-06-01T00:00:00Z"}],
    }, now=NOW)
    out = forget(log, _forget_req(selectors={
        "valid_time_range": ["2026-06-01T00:00:00Z",
                             "2026-06-01T00:00:00Z"]}), now=NOW)
    assert out["affected_datoms"] == 1
    log.close()


def _seed_sr(log, text, key, entity, when, source_ref=None, rung=None):
    req = {
        "protocol_version": "0.1", "idempotency_key": f"wp5-{key}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": entity, "a": "wisdom.fact.claim", "v": text}],
    }
    if source_ref:
        req["source_ref"] = source_ref
    return checkpoint(log, req, now=when)["accepted"][0]


def test_ttl_sweep_spares_source_check_anchor(project):
    """Check datoms never swept; belief survives own+90 via check (R188 F1)."""
    from wisdom.ops import commit

    log = TxLog.open(project)
    _tid = _seed_sr(log, "port belief fact", "swb1", "fact:swb",
                    "2026-01-01T00:00:00Z", source_ref="src:x")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-swb-promote",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [_tid], "target_rung": "belief",
        "rationale": "test"}, now="2026-01-01T00:00:00Z")
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-swb-check",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": True}}],
    }, now="2026-01-20T00:00:00Z")["accepted"][0]
    _out1 = ttl_sweep(log, now="2026-01-27T00:00:00Z")
    assert _chk not in _out1["ids"]
    assert _tid not in _out1["ids"]
    _out2 = ttl_sweep(log, now="2026-04-01T00:00:00Z")
    assert _tid not in _out2["ids"]
    log.close()


def test_ttl_sweep_dup_and_excluded_corroborators(project):
    """Same-value anchor holds; superseded/retracted corroborators don't (R188 F2)."""
    log = TxLog.open(project)
    _t1 = _seed_sr(log, "port dup fact", "swd1", "fact:swd",
                   "2026-01-01T00:00:00Z", source_ref="src:a")
    _seed_sr(log, "port dup fact", "swd2", "fact:swd",
             "2026-01-05T00:00:00Z", source_ref="src:b")
    _out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _t1 not in _out["ids"]
    log.close()
    log = TxLog.open(project / "b")
    _t2 = _seed_sr(log, "port dup fact", "swd3", "fact:swd",
                   "2026-01-01T00:00:00Z", source_ref="src:a")
    _dup = _seed_sr(log, "port dup fact", "swd4", "fact:swd",
                    "2026-01-05T00:00:00Z", source_ref="src:b")
    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-swd-retire",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [_dup]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now="2026-01-06T00:00:00Z")
    _out2 = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _t2 in _out2["ids"]
    log.close()


def test_ttl_sweep_superseded_corroborator_excluded(project):
    """Superseded same-value dup does not anchor sweep survival (R189 F1)."""
    from wisdom.ops import commit

    log = TxLog.open(project)
    _t1 = _seed_sr(log, "port dup fact", "sws1", "fact:swd",
                   "2026-01-01T00:00:00Z", source_ref="src:a")
    _dup = _seed_sr(log, "port dup fact", "sws2", "fact:swd",
                    "2026-01-05T00:00:00Z", source_ref="src:b")
    _win = _seed_sr(log, "port dup winner", "sws3", "fact:swd",
                    "2026-01-06T00:00:00Z", source_ref="src:c")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-sws-resolve",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "resolve_conflict", "targets": [_win],
        "owner": "user:rajat", "supersedes": [_dup],
        "rationale": "supersede dup"}, now="2026-01-06T00:00:00Z")
    _out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _t1 in _out["ids"]
    log.close()


def test_ttl_sweep_imported_unendorsed_dup_does_not_anchor(project, tmp_path):
    """Imported unendorsed dup cannot anchor sweep survival (R190 F1)."""
    from wisdom.portability import export_log, import_export

    _pa = project / "pa"
    _la = TxLog.open(_pa)
    _seed_sr(_la, "port dup fact", "eff1", "fact:swd",
             "2026-01-05T00:00:00Z", source_ref="src:b")
    _out = tmp_path / "exp-eff"
    export_log(_la, str(_out))
    _la.close()
    log = TxLog.open(project / "pb")
    _t1 = _seed_sr(log, "port dup fact", "eff2", "fact:swd",
                   "2026-01-01T00:00:00Z", source_ref="src:a")
    import_export(log, str(_out), role="owner", principal="user:demo",
                  session="session:import", now="2026-01-05T00:00:00Z")
    _out_sweep = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _t1 in _out_sweep["ids"]
    log.close()


def test_ttl_sweep_dup_survives_via_own_anchor(project):
    """Jan5 dup survives Jan9 sweep via its own anchor (R190 F2)."""
    log = TxLog.open(project)
    _t1 = _seed_sr(log, "port dup fact", "txa1", "fact:swd",
                   "2026-01-01T00:00:00Z", source_ref="src:a")
    _dup = _seed_sr(log, "port dup fact", "txa2", "fact:swd",
                    "2026-01-05T00:00:00Z", source_ref="src:b")
    _out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _t1 not in _out["ids"]
    assert _dup not in _out["ids"]
    log.close()


def test_ttl_sweep_rung_dead_falls_back_to_observation(project):
    """Retracted belief rung: sweep uses observation TTL (R190 F2-note)."""
    from wisdom.ops import commit

    log = TxLog.open(project)
    _tid = _seed_sr(log, "port rung fact", "rng1", "fact:rng",
                    "2026-01-01T00:00:00Z")
    _r = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-rng-promote",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [_tid], "target_rung": "belief",
        "rationale": "test"}, now="2026-01-01T00:00:00Z")
    _rung_id = log.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.rung'").fetchone()[0]
    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-rng-retire",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [_rung_id]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now="2026-01-05T00:00:00Z")
    _out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _tid in _out["ids"]
    log.close()


def test_ttl_sweep_legal_hold_spares(project):
    """Legal-held item is never swept (R190 F2-note)."""
    log = TxLog.open(project)
    _tid = _seed(log, text="port held fact", key="lhsw", entity="fact:lhsw",
                 now="2026-01-01T00:00:00Z")
    set_legal_hold(log, [_tid])
    _out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _tid not in _out["ids"]
    log.close()


def test_ttl_sweep_retracted_supersedes_skip_ids(project):
    """Retracted supersedes datom un-supersedes dup (anchor restored)."""
    from wisdom.ops import commit

    log = TxLog.open(project)
    _t1 = _seed_sr(log, "port dup fact", "skp1", "fact:swd",
                   "2026-01-01T00:00:00Z", source_ref="src:a")
    _dup = _seed_sr(log, "port dup fact", "skp2", "fact:swd",
                    "2026-01-05T00:00:00Z", source_ref="src:b")
    _win = _seed_sr(log, "port dup winner", "skp3", "fact:swd",
                    "2026-01-06T00:00:00Z", source_ref="src:c")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-skp-resolve",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "resolve_conflict", "targets": [_win],
        "owner": "user:rajat", "supersedes": [_dup],
        "rationale": "supersede dup"}, now="2026-01-06T00:00:00Z")
    _sup_id = log.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.supersedes'").fetchone()[0]
    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-skp-retire",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [_sup_id]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now="2026-01-07T00:00:00Z")
    _out = ttl_sweep(log, now="2026-01-09T00:00:00Z")
    assert _t1 not in _out["ids"]
    log.close()


def test_ttl_sweep_imported_check_does_not_anchor(project, tmp_path):
    """Imported unendorsed check cannot anchor belief survival (R191 F1)."""
    from wisdom.portability import export_log, import_export

    _pa = project / "pa"
    _la = TxLog.open(_pa)
    checkpoint(_la, {
        "protocol_version": "0.1", "idempotency_key": "wp5-impchk-src",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": True}}],
    }, now="2026-01-20T00:00:00Z")
    _out = tmp_path / "exp-chk"
    export_log(_la, str(_out))
    _la.close()
    log = TxLog.open(project / "pb")
    _tid = _seed_sr(log, "port belief fact", "impb1", "fact:impb",
                    "2026-01-01T00:00:00Z", source_ref="src:x")
    from wisdom.ops import commit

    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-impb-promote",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [_tid], "target_rung": "belief",
        "rationale": "test"}, now="2026-01-01T00:00:00Z")
    import_export(log, str(_out), role="owner", principal="user:demo",
                  session="session:import", now="2026-01-20T00:00:00Z")
    _swept = ttl_sweep(log, now="2026-04-01T00:00:00Z")
    assert _tid in _swept["ids"]
    log.close()


def _garbage_tx_time(log, seq):
    """Legacy craft: both-sides garbage tx_time, digest recomputed."""
    from wisdom.canonical import canonical_bytes as _cb
    from wisdom.txlog import tx_digest as _tdigest

    log.conn.execute("DROP TRIGGER IF EXISTS tx_no_update")
    _envd = json.loads(bytes(log.conn.execute(
        "SELECT CAST(envelope AS BLOB) FROM tx WHERE tx_seq=?",
        (seq,)).fetchone()[0]).decode("utf-8"))
    _envd["tx_time"] = "garbage"
    log.conn.execute(
        "UPDATE tx SET tx_time='garbage', envelope=?, tx_digest=?"
        " WHERE tx_seq=?",
        (_cb(_envd).decode("utf-8"), _tdigest(_envd), seq))
    log.conn.commit()


def test_ttl_sweep_garbage_tx_time_not_swept(project):
    """Both-garbage tx_time claim: aged=False, no crash (R207 F1).

    Deleting `tx_dt is not None and` -> TypeError (datetime - None)."""
    log = TxLog.open(project)
    _tid = _seed(log, text="port garbage aged fact", key="gaged1",
                 entity="fact:gaged", now=OLD)
    _seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_tid,)).fetchone()[0]
    _garbage_tx_time(log, _seq)
    _out = ttl_sweep(log, now="2026-06-01T00:00:00Z")
    assert _tid not in _out["ids"]
    log.close()


def test_ttl_sweep_wisdom_rung_not_aged(project):
    """Wisdom-rung claim (ttl None): never aged, no crash (R207 F1).

    Deleting `ttl is not None and` -> TypeError (None * 86400)."""
    log = TxLog.open(project)
    _tid = _seed(log, text="port wisdom rung fact", key="wrung1",
                 entity="fact:wrung", now=OLD)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5-wrung-stamp-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:wrung", "a": "wisdom.rung",
                          "v": "wisdom"}],
    }, now=OLD)
    _out = ttl_sweep(log, now="2026-06-01T00:00:00Z")
    assert _tid not in _out["ids"]
    log.close()


def test_ttl_sweep_garbage_valid_to_not_swept(project):
    """Garbage valid_to (keyless enc row): expired=False, no crash
    (R208 F1). Deleting `vt_dt is not None and` -> TypeError.

    Identity recompute is skipped for keyless enc rows
    (_stored_checkable), so a both-consistent garbage valid_to
    reaches the aged line without any envelope/digest forge."""
    from wisdom.canonical import canonical_bytes as _cb

    log = TxLog.open(project)
    _tid = _seed(log, text="port garbage vt fact", key="gvt1",
                 entity="fact:gvt", now=OLD)
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    _raw = log.conn.execute(
        "SELECT CAST(content AS BLOB) FROM datom WHERE id=?", (_tid,)
    ).fetchone()[0]
    _stored = json.loads(bytes(_raw).decode("utf-8"))
    _plain = log.plain_content(_raw, _tid)
    _plain["valid_to"] = "garbage"
    _new_stored = {**_plain, "v": _stored["v"]}
    log.conn.execute(
        "UPDATE datom SET content=?, valid_to='garbage' WHERE id=?",
        (_cb(_new_stored).decode("utf-8"), _tid))
    log.conn.commit()
    log.destroy_key(_tid)
    _out = ttl_sweep(log, now="2026-01-03T00:00:00Z")
    assert _tid not in _out["ids"]
    log.close()


def test_ttl_sweep_default_now_sweeps_epoch_old(project):
    """Default wall-clock sweep (now=None -> utc_now) sweeps epoch-old
    claim (R209 F1). Deleting `or utc_now()` -> silent no-op."""
    log = TxLog.open(project)
    _tid = _seed(log, text="port epoch old fact", key="epoch1",
                 entity="fact:epoch", now="2020-01-01T00:00:00.000000Z")
    _out = ttl_sweep(log)
    assert _tid in _out["ids"]
    log.close()
