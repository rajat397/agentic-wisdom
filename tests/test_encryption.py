"""WP5b RED tests: per-value encryption at rest, key destruction, migration."""
import json

import pytest

from wisdom.canonical import canonical_bytes
from wisdom.errors import STORAGE, WisdomError
from wisdom.ops import checkpoint, forget, recall
from wisdom.portability import export_log, import_export, verify_export
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _seed(log, text="zebra-atrest-6789 fact", key="enc1", entity="fact:enc"):
    return checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp5b-seed-{key}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": entity, "a": "wisdom.fact.claim", "v": text}],
    }, now=NOW)["accepted"][0]


def _recall_texts(log, text="zebra"):
    return [i["text"] for i in recall(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5b-recall-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": text}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)["items"]]


def _forget_req(**over):
    req = {
        "protocol_version": "0.1", "idempotency_key": "wp5b-forget-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "redact", "reason_code": "user_request",
        "selectors": {"datom_ids": []},
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }
    req.update(over)
    return req


def test_plaintext_absent_at_rest_but_recall_works(project):
    log = TxLog.open(project)
    tid = _seed(log)
    (ctext, vtext) = log.conn.execute(
        "SELECT content, v_json FROM datom WHERE id = ?", (tid,)).fetchone()
    assert "zebra-atrest-6789" not in ctext
    assert "zebra-atrest-6789" not in vtext
    assert _recall_texts(log) == ["zebra-atrest-6789 fact"]


def test_shred_destroys_key_and_roundtrip(project, tmp_path):
    log = TxLog.open(project)
    tid = _seed(log)
    out = forget(log, _forget_req(mode="shred",
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["blobs_shredded"] == 1
    assert out["plaintext_limitation"] is False
    assert log.has_key(tid) is False
    assert _recall_texts(log) == []
    exp = tmp_path / "exp-shred"
    export_log(log, str(exp))
    assert verify_export(str(exp))["ok"] is True
    dst = TxLog.open(tmp_path / "dst")
    import_export(dst, str(exp), role="owner", principal="user:rajat",
                  session="session:imp")
    assert _recall_texts(dst) == []


def test_redact_destroys_key(project):
    log = TxLog.open(project)
    tid = _seed(log)
    out = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert log.has_key(tid) is False
    assert out["plaintext_limitation"] is False
    assert out["remaining_copies"] == ["exports"]


def test_migration_encrypts_legacy_plaintext(project):
    log = TxLog.open(project)
    tid = _seed(log)
    plain = log.plain_content(
        log.conn.execute("SELECT content FROM datom WHERE id = ?",
                         (tid,)).fetchone()[0], tid)
    log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
    log.conn.execute(
        "UPDATE datom SET content = ?, v_json = ? WHERE id = ?",
        (canonical_bytes(plain).decode("utf-8"),
         canonical_bytes(plain.get("v")).decode("utf-8"), tid))
    log.conn.execute("DELETE FROM datom_keys")
    log.conn.execute("DELETE FROM meta WHERE key = 'enc_version'")
    log.conn.commit()
    log.close()
    log2 = TxLog.open(project)
    (ctext,) = log2.conn.execute(
        "SELECT content FROM datom WHERE id = ?", (tid,)).fetchone()
    assert "zebra-atrest-6789" not in ctext
    assert _recall_texts(log2) == ["zebra-atrest-6789 fact"]


def test_tampered_ciphertext_fails_loudly(project):
    log = TxLog.open(project)
    tid = _seed(log)
    (vtext,) = log.conn.execute(
        "SELECT v_json FROM datom WHERE id = ?", (tid,)).fetchone()
    wrap = json.loads(vtext)
    ct = wrap["enc"]["c"]
    wrap["enc"]["c"] = ("A" if not ct.startswith("A") else "B") + ct[1:]
    log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
    _ctext = json.loads(log.conn.execute(
        "SELECT content FROM datom WHERE id = ?", (tid,)).fetchone()[0])
    _ctext["v"] = wrap
    log.conn.execute("UPDATE datom SET v_json = ?, content = ? WHERE id = ?",
                     (json.dumps(wrap), json.dumps(_ctext), tid))
    log.conn.commit()
    with pytest.raises(WisdomError) as err:
        _recall_texts(log)
    assert err.value.code == STORAGE


# --- Adversarial-review fix tests (WP5b findings) ---

def test_dry_run_shred_destroys_nothing(project):
    log = TxLog.open(project)
    tid = _seed(log)
    head = log.head()
    out = forget(log, _forget_req(mode="shred", dry_run=True,
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["dry_run"] is True
    assert log.head() == head
    assert log.has_key(tid) is True


def test_ciphertext_transplant_detected(project):
    log = TxLog.open(project)
    a = _seed(log, text="zebra alpha fact", key="tp1", entity="fact:tpa")
    b = _seed(log, text="zebra beta fact", key="tp2", entity="fact:tpb")
    rows = {}
    for did in (a, b):
        rows[did] = log.conn.execute(
            "SELECT content, v_json FROM datom WHERE id = ?", (did,)).fetchone()
        wrap = log.conn.execute(
            "SELECT wrapped FROM datom_keys WHERE datom_id = ?", (did,)).fetchone()[0]
        rows[did] = (rows[did][0], rows[did][1], wrap)
    log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
    for src_id, dst_id in ((a, b), (b, a)):
        log.conn.execute(
            "UPDATE datom SET content = ?, v_json = ? WHERE id = ?",
            (rows[src_id][0], rows[src_id][1], dst_id))
        log.conn.execute(
            "UPDATE datom_keys SET wrapped = ? WHERE datom_id = ?",
            (rows[src_id][2], dst_id))
    log.conn.commit()
    with pytest.raises(WisdomError) as err:
        _recall_texts(log)
    assert err.value.code == STORAGE


def test_measure_rungs_decrypted(project):
    from wisdom.measure import measure
    from wisdom.ops import commit
    log = TxLog.open(project)
    tid = _seed(log)
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5b-commit-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    rungs = measure(log)["rungs"]
    assert set(rungs) <= {"observation", "belief", "wisdom"}
    assert rungs.get("belief", 0) >= 1


def test_shred_blob_file_removed_and_export_excludes(project, tmp_path):
    import hashlib as _hl

    blob_bytes = b"zebra-blob-canary-999"
    h = _hl.sha256(blob_bytes).hexdigest()
    blob_dir = project / ".wisdom" / "blobs" / "sha256"
    blob_dir.mkdir(parents=True, exist_ok=True)
    (blob_dir / h).write_bytes(blob_bytes)
    log = TxLog.open(project)
    tid = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5b-seed-blob1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:blobx", "a": "wisdom.fact.claim",
                          "v": {"blob_ref": f"blob:sha256:{h}"}}],
    }, now=NOW)["accepted"][0]
    out = forget(log, _forget_req(mode="shred",
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["blobs_shredded"] >= 2  # key + blob file
    assert not (blob_dir / h).exists()
    exp = tmp_path / "exp-blob"
    export_log(log, str(exp))
    assert verify_export(str(exp))["ok"] is True
    shipped = b"".join(p.read_bytes() for p in exp.rglob("*") if p.is_file())
    assert b"zebra-blob-canary-999" not in shipped


def test_repeat_redact_receipt_matches_first(project):
    log = TxLog.open(project)
    tid = _seed(log)
    first = forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    again = forget(log, _forget_req(idempotency_key="wp5b-forget-0002",
                                    selectors={"datom_ids": [tid]}), now=NOW)
    assert again["plaintext_limitation"] == first["plaintext_limitation"] is False
    assert again["remaining_copies"] == first["remaining_copies"] == ["exports"]
    assert again["verification"]["decryption"] == "undecryptable"


def test_migration_crash_recovers(project, monkeypatch):
    import wisdom.txlog as _tx

    log = TxLog.open(project)
    tid = _seed(log)
    plain = log.plain_content(
        log.conn.execute("SELECT content FROM datom WHERE id = ?",
                         (tid,)).fetchone()[0], tid)
    log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
    log.conn.execute(
        "UPDATE datom SET content = ?, v_json = ? WHERE id = ?",
        (json.dumps(plain), json.dumps(plain.get("v")), tid))
    log.conn.execute("DELETE FROM datom_keys")
    log.conn.execute("DELETE FROM meta WHERE key = 'enc_version'")
    log.conn.commit()
    log.close()
    calls = {"n": 0}
    real = _tx.encrypt_value

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("crash mid-migration")
        return real(*args, **kwargs)

    monkeypatch.setattr(_tx, "encrypt_value", flaky)
    with pytest.raises(Exception):
        TxLog.open(project)
    monkeypatch.setattr(_tx, "encrypt_value", real)
    log2 = TxLog.open(project)
    assert _recall_texts(log2) == ["zebra-atrest-6789 fact"]
    with pytest.raises(Exception):
        log2.conn.execute("UPDATE datom SET v_json = v_json WHERE id = ?", (tid,))
        log2.conn.commit()


# --- Review-fix RED tests (WP6/WP7 batch) ---

def test_vhash_column_populated(project):
    import hashlib as _hl

    from wisdom.canonical import canonical_bytes as _cb
    log = TxLog.open(project)
    tid = _seed(log)
    (vh,) = log.conn.execute(
        "SELECT v_hash FROM datom WHERE id = ?", (tid,)).fetchone()
    assert vh == _hl.sha256(_cb("zebra-atrest-6789 fact")).hexdigest()


def test_measure_project_id_and_rungs(project):
    from wisdom.measure import measure
    from wisdom.ops import commit
    log = TxLog.open(project)
    tid = _seed(log)
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5b-commit-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    m = measure(log)
    assert m["project_id"] == "project:test"
    assert m["rungs"].get("belief", 0) >= 1



def test_legacy_db_without_vhash_upgrades_on_open(project):
    log = TxLog.open(project)
    tid = _seed(log)
    log.conn.execute("DROP INDEX IF EXISTS idx_datom_vhash")
    log.conn.execute("ALTER TABLE datom DROP COLUMN v_hash")
    log.conn.commit()
    log.close()
    log2 = TxLog.open(project)  # must not raise; must backfill
    (vh,) = log2.conn.execute(
        "SELECT v_hash FROM datom WHERE id = ?", (tid,)).fetchone()
    assert vh
    assert _recall_texts(log2) == ["zebra-atrest-6789 fact"]


def test_dry_run_repeat_shred_does_not_destroy_keys(project):
    log = TxLog.open(project)
    tid = _seed(log)
    (wrapped,) = log.conn.execute(
        "SELECT wrapped FROM datom_keys WHERE datom_id = ?", (tid,)).fetchone()
    forget(log, _forget_req(mode="shred", selectors={"datom_ids": [tid]}), now=NOW)
    assert log.has_key(tid) is False
    # Simulate crash-window survivor: the datom's own key row resurfaces.
    log.conn.execute(
        "INSERT OR REPLACE INTO datom_keys (datom_id, wrapped) VALUES (?,?)",
        (tid, wrapped))
    log.conn.commit()
    out = forget(log, _forget_req(mode="shred", dry_run=True,
                                  selectors={"datom_ids": [tid]}), now=NOW)
    assert out["dry_run"] is True
    assert log.has_key(tid) is True  # dry-run repeat must not heal-destroy


def test_redact_blob_unlinked_and_export_excluded(project, tmp_path):
    import hashlib as _hl

    blob_bytes = b"zebra-redact-blob-777"
    h = _hl.sha256(blob_bytes).hexdigest()
    blob_dir = project / ".wisdom" / "blobs" / "sha256"
    blob_dir.mkdir(parents=True, exist_ok=True)
    (blob_dir / h).write_bytes(blob_bytes)
    log = TxLog.open(project)
    tid = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5b-seed-rblob1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:rblob", "a": "wisdom.fact.claim",
                          "v": {"blob_ref": f"blob:sha256:{h}"}}],
    }, now=NOW)["accepted"][0]
    forget(log, _forget_req(selectors={"datom_ids": [tid]}), now=NOW)
    assert not (blob_dir / h).exists()
    exp = tmp_path / "exp-rblob"
    export_log(log, str(exp))
    shipped = b"".join(q.read_bytes() for q in exp.rglob("*") if q.is_file())
    assert b"zebra-redact-blob-777" not in shipped
    assert verify_export(str(exp))["ok"] is True


def test_migration_null_datom_id_fails_loudly(project):
    """Legacy migration over NULL datom.id: STORAGE, no false completion (R149 F3)."""
    import pytest

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    tid = _seed(log)
    plain = log.plain_content(
        log.conn.execute("SELECT content FROM datom WHERE id = ?",
                         (tid,)).fetchone()[0], tid)
    log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
    log.conn.execute(
        "UPDATE datom SET content = ?, v_json = ? WHERE id = ?",
        (canonical_bytes(plain).decode("utf-8"),
         canonical_bytes(plain.get("v")).decode("utf-8"), tid))
    log.conn.execute("DELETE FROM datom_keys")
    log.conn.execute("DELETE FROM meta WHERE key = 'enc_version'")
    log.conn.execute("UPDATE datom SET id=NULL WHERE id=?", (tid,))
    log.conn.commit()
    log.close()
    with pytest.raises(WisdomError) as ei:
        TxLog.open(project)
    assert ei.value.code == "WISDOM_E_STORAGE"


def test_migration_probe_blob_key_heals(project):
    """enc_version=1 + v_hash NULL + BLOB key row still migrates (R151 F1)."""
    from wisdom.canonical import canonical_bytes

    for _sub, _blob in (("a", False), ("b", True)):
        _dir = project / _sub
        log = TxLog.open(_dir)
        tid = _seed(log)
        plain = log.plain_content(
            log.conn.execute("SELECT content FROM datom WHERE id = ?",
                             (tid,)).fetchone()[0], tid)
        log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
        log.conn.execute(
            "UPDATE datom SET content = ?, v_json = ?, v_hash = NULL"
            " WHERE id = ?",
            (canonical_bytes(plain).decode("utf-8"),
             canonical_bytes(plain.get("v")).decode("utf-8"), tid))
        log.conn.execute("DELETE FROM datom_keys")
        if _blob:
            log.conn.execute(
                "INSERT INTO datom_keys (datom_id, wrapped)"
                " VALUES (CAST(? AS BLOB), 'dummy')", (tid,))
        else:
            log.conn.execute(
                "INSERT INTO datom_keys (datom_id, wrapped)"
                " VALUES (?, 'dummy')", (tid,))
        log.conn.commit()
        log.close()
        log2 = TxLog.open(_dir)
        _vh = log2.conn.execute(
            "SELECT v_hash FROM datom WHERE id=?", (tid,)).fetchone()[0]
        assert _vh is not None
        log2.close()


def test_legacy_delivery_audit_columns_upgraded_on_open(project):
    """Legacy delivery_audit missing WP9 columns gains them on open
    (R226 F7)."""
    log = TxLog.open(project)
    _tid = _seed(log)
    for _col in ("exposed", "decision_id", "outcome", "page_id",
                 "verdict", "reason_codes", "freshness_state"):
        log.conn.execute(f"ALTER TABLE delivery_audit DROP COLUMN {_col}")
    log.conn.commit()
    log.close()
    log2 = TxLog.open(project)
    _cols = {r[1] for r in log2.conn.execute(
        "PRAGMA table_info(delivery_audit)")}
    assert {"exposed", "decision_id", "outcome", "page_id", "verdict",
            "reason_codes", "freshness_state"} <= _cols
    assert _recall_texts(log2) == ["zebra-atrest-6789 fact"]
    log2.close()


def test_legacy_shaped_value_vhash_backfilled_on_open(project):
    """Legit {"shredded":...} value backfills v_hash on migration; genuine
    destroyed-key row stays NULL (R247 F1)."""
    log = TxLog.open(project)
    _shaped = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp5b-shaped-001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:shaped", "a": "wisdom.fact.claim",
                          "v": {"shredded": True, "doc": "x"}}],
    }, now=NOW)["accepted"][0]
    _dead = _seed(log)
    log.destroy_key(_dead)
    log.conn.execute("DROP INDEX IF EXISTS idx_datom_vhash")
    log.conn.execute("ALTER TABLE datom DROP COLUMN v_hash")
    log.conn.commit()
    log.close()
    log2 = TxLog.open(project)
    (vh,) = log2.conn.execute(
        "SELECT v_hash FROM datom WHERE id = ?", (_shaped,)).fetchone()
    assert vh
    import hashlib as _hl3

    assert vh == _hl3.sha256(
        canonical_bytes({"shredded": True, "doc": "x"})).hexdigest()
    (vh2,) = log2.conn.execute(
        "SELECT v_hash FROM datom WHERE id = ?", (_dead,)).fetchone()
    assert vh2 is None
    log2.close()
    # Divergent v_json (garbage) on a destroyed-key enc row: still NULL,
    # never the shred-marker hash (R248 F1).
    log = TxLog.open(project)
    _div = _seed(log, text="divergent zebra fact", key="div1")
    log.destroy_key(_div)
    log.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
    log.conn.execute(
        "UPDATE datom SET v_json = 'garbage' WHERE id = ?", (_div,))
    log.conn.execute("DROP INDEX IF EXISTS idx_datom_vhash")
    log.conn.execute("ALTER TABLE datom DROP COLUMN v_hash")
    log.conn.commit()
    log.close()
    log3 = TxLog.open(project)
    (vh3,) = log3.conn.execute(
        "SELECT v_hash FROM datom WHERE id = ?", (_div,)).fetchone()
    assert vh3 is None
    log3.close()
