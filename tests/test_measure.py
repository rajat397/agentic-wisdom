"""Measurement capture: what the dogfood gate reads (spec section 16, R0)."""

from wisdom.measure import measure
from wisdom.ops import checkpoint, recall
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _seed(log):
    for i in range(3):
        checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"measure-{i}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1.18.35"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": f"fact:{i}", "a": "wisdom.fact.claim",
                              "v": f"memory fact number {i}"}],
        }, now=NOW)


def _recall(log):
    return recall(log, {
        "protocol_version": "0.1", "idempotency_key": "m-q-testfix", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1.18.35"},
        "query": {"text": "memory"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 10},
    }, now=NOW)


def test_recall_records_delivery_audit(project):
    log = TxLog.open(project)
    _seed(log)
    page = _recall(log)
    rows = log.conn.execute("SELECT datom_id, tier, tokens FROM delivery_audit").fetchall()
    assert len(rows) == len(page["items"])
    assert sum(r[2] for r in rows) == page["budget"]["used"]


def test_measure_report(project):
    log = TxLog.open(project)
    _seed(log)
    _recall(log)
    report = measure(log)
    assert report["datoms_by_trust"]["user"] == 3
    assert report["deliveries"] == 3
    assert report["tokens_by_tier"]["on_demand"] > 0
    assert report["log"]["txs"] == 3  # recall is read-only: no log tx


def test_measure_counters_blob_storage_class(project):
    """BLOB-converted op/a rows still count (R142 F1)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-forget-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}, now=NOW)
    log.append(op="checkpoint", writer_session_id="session:test",
               datoms=[{"e": "fact:sup", "a": "wisdom.supersedes", "v": [_tid],
                        "op": "assert", "trust": "user",
                        "provenance": {"channel": "user_message",
                                       "harness_id": "opencode",
                                       "session_id": "session:test",
                                       "actor": "user:o",
                                       "source_ref": None},
                        "valid_from": None, "valid_to": None}],
               now=NOW, idempotency_key="meas-sup-0001")
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET a=CAST(a AS BLOB) WHERE a='wisdom.supersedes'")
    log.conn.commit()
    m = measure(log)
    assert m["datoms_by_op"]["redact"] == 1
    assert m["redactions"] == 1
    assert m["conflicts_resolved"] == 1
    log.close()


def test_measure_text_counters_blob_storage_class(project):
    """BLOB-converted outcome/freshness/tier/digest still count (R143 F4)."""
    from wisdom.txlog import TxLog as _TL

    log = _TL.open(project)
    _seed(log)
    _recall(log)
    _row = log.conn.execute(
        "SELECT id FROM delivery_audit ORDER BY id LIMIT 1").fetchone()[0]
    log.conn.execute(
        "UPDATE delivery_audit SET outcome='changed',"
        " freshness_state='stale', exposed=1 WHERE id=?", (_row,))
    log.conn.execute(
        "UPDATE delivery_audit SET outcome=CAST(outcome AS BLOB),"
        " freshness_state=CAST(freshness_state AS BLOB),"
        " tier=CAST(tier AS BLOB) WHERE id=?", (_row,))
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='tx'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute("UPDATE tx SET tx_digest=CAST(tx_digest AS BLOB)")
    log.conn.commit()
    m = measure(log)
    assert m["decision_changed"] == 1
    assert m["stale_returns"] == 1
    assert m["index_lag_tx"] == 0
    _total = log.conn.execute(
        "SELECT sum(tokens) FROM delivery_audit").fetchone()[0]
    assert sum(m["tokens_by_tier"].values()) == _total
    log.close()


def test_forget_blob_fts_id_verification_finds_residue(project):
    """BLOB fts_doc.datom_id residue is found, not claimed absent (R143 F3)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    log.conn.execute(
        "UPDATE fts_doc SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_tid,))
    log.conn.commit()
    _res = forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-fblob-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}, now=NOW)
    assert _res["status"] == "ok"
    assert _res["verification"]["fts_absent"] is True
    assert _res["indexes_purged"] == ["fts"]
    _left = log.conn.execute(
        "SELECT count(*) FROM fts_doc"
        " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
        (_tid,)).fetchone()[0]
    assert _left == 0
    log.close()


def test_view_digest_blob_fts_ids_stable(project):
    """view_digest identical under BLOB-converted fts ids (R144 F3)."""
    log = TxLog.open(project)
    _seed(log)
    _d1 = log.view_digest()
    log.conn.execute(
        "UPDATE fts_doc SET datom_id=CAST(datom_id AS BLOB)")
    log.conn.commit()
    assert log.view_digest() == _d1
    log.close()


def test_forget_canary_blob_fts_text_found(project):
    """BLOB fts text duplicate residue trips canary (R145 F1)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import checkpoint, forget

    log = TxLog.open(project)
    def _cp(idem, entity, value):
        return checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": idem,
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": entity, "a": "wisdom.fact.claim",
                              "v": value}]}, now=NOW)["accepted"][0]

    _a = _cp("canary-a-001", "fact:ca", "alpha canary text here")
    _b = _cp("canary-b-001", "fact:cb", "alpha canary text here plus more")
    log.conn.execute(
        "UPDATE fts_doc SET text=CAST(text AS BLOB) WHERE datom_id=?",
        (_b,))
    log.conn.commit()
    with pytest.raises(WisdomError) as ei:
        forget(log, {
            "protocol_version": "0.1", "idempotency_key": "canary-f-001",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "mode": "redact", "reason_code": "user_request",
            "authorization": {"principal": "user:o", "role": "owner"},
            "selectors": {"datom_ids": [_a]}}, now=NOW)
    assert ei.value.code == "WISDOM_E_PARTIAL"
    log.close()


def test_forget_shred_blob_fts_id_purged_counted(project):
    """Shred path _fts_pre counts BLOB fts id (R145 F2a)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    log.conn.execute(
        "UPDATE fts_doc SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_tid,))
    log.conn.commit()
    _res = forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-shblob-01",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "shred", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}, now=NOW)
    assert _res["indexes_purged"] == ["fts"]
    log.close()


def test_view_digest_mixed_class_rows_stable(project):
    """view_digest stable under mixed TEXT/BLOB fts ids (R145 F2c)."""
    log = TxLog.open(project)
    _seed(log)
    _d1 = log.view_digest()
    _one = log.conn.execute(
        "SELECT datom_id FROM fts_doc ORDER BY datom_id LIMIT 1"
    ).fetchone()[0]
    log.conn.execute(
        "UPDATE fts_doc SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_one,))
    log.conn.commit()
    assert log.view_digest() == _d1
    log.close()


def _canary_setup(log):
    from wisdom.ops import checkpoint

    def _cp(idem, entity, value):
        return checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": idem,
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": entity, "a": "wisdom.fact.claim",
                              "v": value}]}, now=NOW)["accepted"][0]

    _a = _cp("canary2-a-01", "fact:ca", "alpha canary text here")
    _b = _cp("canary2-b-01", "fact:cb", "alpha canary text here plus more")
    return _a, _b


def _drop_datom_triggers(log):
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")


def test_forget_canary_blob_datom_id_found(project):
    """BLOB datom.id duplicate still trips canary (R146 F1)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import forget

    log = TxLog.open(project)
    _a, _b = _canary_setup(log)
    _drop_datom_triggers(log)
    log.conn.execute(
        "UPDATE datom SET id=CAST(id AS BLOB) WHERE id=?", (_b,))
    log.conn.commit()
    with pytest.raises(WisdomError) as ei:
        forget(log, {
            "protocol_version": "0.1", "idempotency_key": "canary2-f-01",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "mode": "redact", "reason_code": "user_request",
            "authorization": {"principal": "user:o", "role": "owner"},
            "selectors": {"datom_ids": [_a]}}, now=NOW)
    # Fail-closed at forget preflight identity scan (envelope membership
    # on the raw BLOB id) — never a false-ok canary claim (R146 F1).
    assert ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_forget_canary_orphan_fts_hit_is_residue(project):
    """Orphan fts_doc hit (datom row gone) is residue (R146 F1)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import forget

    log = TxLog.open(project)
    _a, _b = _canary_setup(log)
    _drop_datom_triggers(log)
    log.conn.execute("DELETE FROM datom WHERE id=?", (_b,))
    log.conn.commit()
    with pytest.raises(WisdomError) as ei:
        forget(log, {
            "protocol_version": "0.1", "idempotency_key": "canary3-f-01",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "mode": "redact", "reason_code": "user_request",
            "authorization": {"principal": "user:o", "role": "owner"},
            "selectors": {"datom_ids": [_a]}}, now=NOW)
    assert ei.value.code == "WISDOM_E_PARTIAL"
    log.close()


def test_forget_shared_blob_survives_blob_id_sibling(project):
    """Shared blob survives when sibling datom.id is BLOB (R146 F2)."""
    from wisdom.ops import checkpoint, forget

    log = TxLog.open(project)
    _hh = "cc" * 32

    def _cp(idem, entity):
        return checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": idem,
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": entity, "a": "wisdom.fact.claim",
                              "v": "blob:sha256:" + _hh}]},
            now=NOW)["accepted"][0]

    _a = _cp("shared-a-001", "fact:sa")
    _b = _cp("shared-b-001", "fact:sb")
    _bdir = project / ".wisdom" / "blobs" / "sha256"
    _bdir.mkdir(parents=True, exist_ok=True)
    (_bdir / _hh).write_bytes(b"shared-blob")
    _drop_datom_triggers(log)
    log.conn.execute(
        "UPDATE datom SET id=CAST(id AS BLOB) WHERE id=?", (_b,))
    log.conn.commit()
    # Fail-closed at preflight identity scan; blob never over-unlinked.
    import pytest

    from wisdom.errors import WisdomError

    with pytest.raises(WisdomError) as ei:
        forget(log, {
            "protocol_version": "0.1", "idempotency_key": "shared-f-001",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "mode": "redact", "reason_code": "user_request",
            "authorization": {"principal": "user:o", "role": "owner"},
            "selectors": {"datom_ids": [_a]}}, now=NOW)
    assert ei.value.code == "WISDOM_E_STORAGE"
    assert (_bdir / _hh).exists()
    log.close()


def test_forget_blob_datom_keys_remnant_destroyed(project):
    """BLOB datom_keys row is deleted by redact, not retained (R148 F1)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    log.conn.execute(
        "UPDATE datom_keys SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_tid,))
    log.conn.commit()
    _res = forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-keyblob-01",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}, now=NOW)
    assert _res["status"] == "ok"
    _left = log.conn.execute(
        "SELECT count(*) FROM datom_keys"
        " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
        (_tid,)).fetchone()[0]
    assert _left == 0
    log.close()


def test_forget_null_datom_keys_remnant_destroyed(project):
    """NULL datom_keys row is deleted by redact (R149 F1)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    log.conn.execute(
        "UPDATE datom_keys SET datom_id=NULL WHERE datom_id=?", (_tid,))
    log.conn.commit()
    _res = forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-keynull-01",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}, now=NOW)
    assert _res["status"] == "ok"
    _left = log.conn.execute(
        "SELECT count(*) FROM datom_keys WHERE datom_id IS NULL"
    ).fetchone()[0]
    assert _left == 0
    log.close()


def test_forget_noop_heal_blob_key_remnant_destroyed(project):
    """Noop heal destroys BLOB remnant key row (R149 F2)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    _wrapped = log.conn.execute(
        "SELECT CAST(wrapped AS BLOB) FROM datom_keys WHERE datom_id=?",
        (_tid,)).fetchone()[0]
    _req = {
        "protocol_version": "0.1", "idempotency_key": "meas-healblob-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}
    forget(log, dict(_req), now=NOW)
    log.conn.execute(
        "INSERT INTO datom_keys (datom_id, wrapped)"
        " VALUES (CAST(? AS BLOB), CAST(? AS BLOB))",
        (_tid, _wrapped))
    log.conn.commit()
    _res = forget(log, {**_req, "idempotency_key": "meas-healblob-2"},
                  now=NOW)
    assert _res["status"] == "ok"
    _left = log.conn.execute(
        "SELECT count(*) FROM datom_keys"
        " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
        (_tid,)).fetchone()[0]
    assert _left == 0
    log.close()


def test_forget_shred_blob_key_row_shreddable(project):
    """BLOB-keyed live target shreds for real (R150 F2)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    log.conn.execute(
        "UPDATE datom_keys SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_tid,))
    log.conn.commit()
    _head = log.head()
    _res = forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-shkeyblob-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "shred", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_tid]}}, now=NOW)
    assert _res["status"] == "ok"
    assert log.head() != _head
    _left = log.conn.execute(
        "SELECT count(*) FROM datom_keys"
        " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
        (_tid,)).fetchone()[0]
    assert _left == 0
    log.close()


def test_measure_conflicts_resolved_excludes_tombstones(project):
    """Retracted supersedes tombstone does not double-count (R247 F3)."""
    from wisdom.ops import forget

    log = TxLog.open(project)
    _seed(log)
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE op='assert' LIMIT 1").fetchone()[0]
    _sup = log.append(op="checkpoint", writer_session_id="session:test",
                      datoms=[{"e": "fact:sup", "a": "wisdom.supersedes",
                               "v": [_tid], "op": "assert", "trust": "user",
                               "provenance": {
                                   "channel": "user_message",
                                   "harness_id": "opencode",
                                   "session_id": "session:test",
                                   "actor": "user:o", "source_ref": None},
                               "valid_from": None, "valid_to": None}],
                      now=NOW, idempotency_key="meas-sup-tomb-1")
    _sup_id = _sup["datom_ids"][0]
    assert measure(log)["conflicts_resolved"] == 1
    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "meas-sup-expire-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "reason_code": "user_request",
        "authorization": {"principal": "user:o", "role": "owner"},
        "selectors": {"datom_ids": [_sup_id]}}, now=NOW)
    assert measure(log)["conflicts_resolved"] == 1
    log.close()
