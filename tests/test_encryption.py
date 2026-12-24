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
