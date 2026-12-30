"""Transaction log tests: ordering, hash chain, tamper detection, idempotency."""

from wisdom.txlog import TxLog

FIXED_NOW = "2026-12-23T00:00:00.000000Z"


def _datom(value, session="session:test"):
    return {
        "e": "fact:demo",
        "a": "wisdom.fact.claim",
        "v": value,
        "valid_from": None,
        "valid_to": None,
        "op": "assert",
        "trust": "user",
        "provenance": {
            "channel": "user_message",
            "harness_id": "opencode",
            "session_id": session,
            "actor": "user:rajat",
            "source_ref": None,
        },
    }


def test_append_assigns_contiguous_tx_seq(project):
    log = TxLog.open(project)
    r1 = log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("one")], now=FIXED_NOW)
    r2 = log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("two")], now=FIXED_NOW)
    assert (r1["tx_seq"], r2["tx_seq"]) == (1, 2)
    assert log.head() == r2["tx_digest"]
    assert log.verify_chain() is None


def test_chain_detects_tamper(project):
    import sqlite3

    log = TxLog.open(project)
    log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("one")], now=FIXED_NOW)
    log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("two")], now=FIXED_NOW)
    db_path = log.db_path
    log.close()
    raw = sqlite3.connect(db_path)
    raw.execute("DROP TRIGGER tx_no_update")
    raw.execute("UPDATE tx SET envelope = envelope || ' ' WHERE tx_seq = 2")
    raw.commit()
    raw.close()
    assert TxLog.open(project).verify_chain() == 2


def test_duplicate_datom_is_noop(project):
    log = TxLog.open(project)
    r1 = log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("same")], now=FIXED_NOW)
    head = log.head()
    r2 = log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("same")], now=FIXED_NOW)
    assert r2["tx_seq"] == r1["tx_seq"] and r2["noop"] is True
    assert log.head() == head


def test_fts_rebuild_digest(project):
    log = TxLog.open(project)
    for i in range(20):
        log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom(f"claim number {i}")], now=FIXED_NOW)
    digest = log.view_digest()
    assert digest
    # Kill the derived view; the log must be enough to rebuild it identically.
    log.conn.executescript("DROP TABLE fts; DROP TABLE fts_doc; DELETE FROM view_head;")
    log.conn.commit()
    log.rebuild_views()
    assert log.view_digest() == digest


def test_append_dedupe_blob_id_storage_class(project):
    """BLOB-converted datom.id dedupe hit is STORAGE, not reinsert (R147 F1)."""
    import pytest

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    _d = _datom("one")
    _r1 = log.append(op="checkpoint", writer_session_id="s1",
                     datoms=[_d], now=FIXED_NOW)
    _did = _r1["datom_ids"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET id=CAST(id AS BLOB) WHERE id=?", (_did,))
    log.conn.execute(
        "DELETE FROM fts_doc WHERE datom_id=?", (_did,))
    log.conn.commit()
    _before = log.conn.execute("SELECT count(*) FROM datom").fetchone()[0]
    _head = log.head()
    with pytest.raises(WisdomError) as ei:
        log.append(op="checkpoint", writer_session_id="s1",
                   datoms=[_d], now=FIXED_NOW)
    assert ei.value.code == "WISDOM_E_STORAGE"
    assert log.conn.execute(
        "SELECT count(*) FROM datom").fetchone()[0] == _before
    assert log.head() == _head
    log.close()


def test_append_dedupe_null_id_storage_class(project):
    """NULL datom.id row: append STORAGEs, never reinserts (R148 F2)."""
    import pytest

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    _d = _datom("one")
    _r1 = log.append(op="checkpoint", writer_session_id="s1",
                     datoms=[_d], now=FIXED_NOW)
    _did = _r1["datom_ids"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET id=NULL WHERE id=?", (_did,))
    log.conn.execute(
        "DELETE FROM fts_doc WHERE datom_id=?", (_did,))
    log.conn.commit()
    _before = log.conn.execute("SELECT count(*) FROM datom").fetchone()[0]
    _head = log.head()
    with pytest.raises(WisdomError) as ei:
        log.append(op="checkpoint", writer_session_id="s1",
                   datoms=[_d], now=FIXED_NOW)
    assert ei.value.code == "WISDOM_E_STORAGE"
    assert log.conn.execute(
        "SELECT count(*) FROM datom").fetchone()[0] == _before
    assert log.head() == _head
    log.close()


def test_stored_checkable_blob_key_row_not_skipped(project):
    """BLOB-class key row is checkable: forged content STORAGEs (R150 F1)."""
    import json as _json

    import pytest

    from wisdom.canonical import canonical_bytes as _cb
    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    _d = _datom("one")
    _r1 = log.append(op="checkpoint", writer_session_id="s1",
                     datoms=[_d], now=FIXED_NOW)
    _did = _r1["datom_ids"][0]
    _row = log.conn.execute(
        "SELECT CAST(content AS BLOB), CAST(v_json AS BLOB) FROM datom"
        " WHERE id=?", (_did,)).fetchone()
    log.conn.execute(
        "UPDATE datom_keys SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_did,))
    log.conn.commit()
    # Untampered BLOB-keyed row: storage class invisible, verifies clean.
    _plain = log.plain_content(_row[0], _did, _row[1])
    log.verify_datom_identity(_did, _plain, _row[1])
    # Forged e with intact wrapper parity: also STORAGE.
    _forged = _json.loads(_row[0].decode("utf-8"))
    _forged["e"] = "fact:forged"
    _fplain = log.plain_content(
        _cb(_forged), _did, _row[1])
    with pytest.raises(WisdomError) as ei2:
        log.verify_datom_identity(_did, _fplain, _row[1])
    assert ei2.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_idempotency_probe_blob_key_mismatch(project):
    """BLOB-flipped idempotency key still detects payload mismatch (R151 F2)."""
    import pytest

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    log.append(op="checkpoint", writer_session_id="s1",
               datoms=[_datom("one")], now=FIXED_NOW,
               idempotency_key="idem-blob-001")
    log.conn.execute(
        "UPDATE idempotency SET key=CAST(key AS BLOB)")
    log.conn.commit()
    with pytest.raises(WisdomError) as ei:
        log.append(op="checkpoint", writer_session_id="s1",
                   datoms=[_datom("two")], now=FIXED_NOW,
                   idempotency_key="idem-blob-001")
    assert ei.value.code == "WISDOM_E_IDEMPOTENCY_MISMATCH"
    log.close()


def test_plain_v_cache_revalidation_blob_key(project):
    """Cached DEK revalidates against BLOB-class key row (R151 F3)."""
    log = TxLog.open(project)
    _r = log.append(op="checkpoint", writer_session_id="s1",
                    datoms=[_datom("one")], now=FIXED_NOW)
    _did = _r["datom_ids"][0]
    _row = log.conn.execute(
        "SELECT CAST(content AS BLOB), CAST(v_json AS BLOB) FROM datom"
        " WHERE id=?", (_did,)).fetchone()
    assert log.plain_content(_row[0], _did, _row[1])["v"] == "one"
    log.conn.execute(
        "UPDATE datom_keys SET datom_id=CAST(datom_id AS BLOB)"
        " WHERE datom_id=?", (_did,))
    log.conn.commit()
    assert log.plain_content(_row[0], _did, _row[1])["v"] == "one"
    log.close()


def test_verify_chain_detects_prev_tx_column_tamper(project):
    """prev_tx column-only tamper (envelope/digest intact): chain
    verification fails at tx 2 (R231 F5)."""
    import sqlite3

    log = TxLog.open(project)
    log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("one")], now=FIXED_NOW)
    log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("two")], now=FIXED_NOW)
    db_path = log.db_path
    log.close()
    raw = sqlite3.connect(db_path)
    raw.execute("DROP TRIGGER tx_no_update")
    raw.execute("UPDATE tx SET prev_tx = ? WHERE tx_seq = 2",
                ("sha256:" + "0" * 64,))
    raw.commit()
    raw.close()
    assert TxLog.open(project).verify_chain() == 2


def test_verify_chain_detects_tx_seq_tamper(project):
    """tx_seq column-only tamper (prev/digest intact): chain
    verification fails at the tampered row (R232 F2)."""
    import sqlite3

    log = TxLog.open(project)
    log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("one")], now=FIXED_NOW)
    log.append(op="checkpoint", writer_session_id="s1", datoms=[_datom("two")], now=FIXED_NOW)
    db_path = log.db_path
    log.close()
    raw = sqlite3.connect(db_path)
    raw.execute("DROP TRIGGER tx_no_update")
    raw.execute("UPDATE tx SET tx_seq = 3 WHERE tx_seq = 2")
    raw.commit()
    raw.close()
    assert TxLog.open(project).verify_chain() == 3


def test_schema_triggers_exist_and_enforce(project):
    """All append-only triggers exist; tx_no_delete enforces (R240 F3)."""
    import sqlite3

    import pytest

    log = TxLog.open(project)
    _names = {r[0] for r in log.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger'")}
    assert {"tx_no_update", "tx_no_delete", "datom_no_update",
            "datom_no_delete", "txd_no_update", "txd_no_delete",
            "tx_seq_contiguous", "tx_prev_links"} <= _names
    log.append(op="checkpoint", writer_session_id="s1",
               datoms=[_datom("one")], now=FIXED_NOW)
    with pytest.raises(sqlite3.Error):
        log.conn.execute("DELETE FROM tx WHERE tx_seq = 1")
    log.close()
