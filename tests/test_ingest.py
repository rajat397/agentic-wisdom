"""Transcript ingester tests against a fixture of the real opencode schema."""

import json
import sqlite3

from wisdom.ingest import ingest
from wisdom.txlog import TxLog

SCHEMA = """
CREATE TABLE session (id TEXT PRIMARY KEY, directory TEXT NOT NULL, title TEXT NOT NULL,
                      time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL);
CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
                      time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL,
                      data TEXT NOT NULL);
CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT NOT NULL, session_id TEXT NOT NULL,
                   time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL,
                   data TEXT NOT NULL);
"""


def _fixture(tmp_path, project_dir):
    db = tmp_path / "opencode.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO session VALUES ('ses_1', ?, 'fixture', 1000, 2000)", (str(project_dir),))
    conn.execute("INSERT INTO session VALUES ('ses_other', '/elsewhere', 'other', 1000, 2000)")
    for mid, sid, role, ts in (("msg_1", "ses_1", "user", 1100), ("msg_2", "ses_1", "assistant", 1200)):
        conn.execute("INSERT INTO message VALUES (?,?,?,?,?)", (mid, sid, ts, ts, json.dumps({"role": role})))
    conn.execute("INSERT INTO part VALUES ('prt_1','msg_1','ses_1',1100,1100,?)",
                 (json.dumps({"type": "text", "text": "remember the bitemporal rule"}),))
    conn.execute("INSERT INTO part VALUES ('prt_2','msg_2','ses_1',1200,1200,?)",
                 (json.dumps({"type": "text", "text": "noted"}),))
    conn.commit()
    conn.close()
    return db


def test_ingest_fixture_session(project):
    db = _fixture(project.parent, project)
    log = TxLog.open(project)
    report = ingest(log, db, project_dir=str(project))
    assert report["parts"] == 2
    rows = log.conn.execute("SELECT trust FROM datom ORDER BY trust").fetchall()
    assert [r[0] for r in rows] == ["assistant", "user"]
    head = log.head()
    ingest(log, db, project_dir=str(project))
    assert log.head() == head  # idempotent: content-addressed datoms


def test_ingest_skips_secret_shaped_parts(project):
    import json as _json
    import sqlite3 as _sq

    from wisdom.portability import export_log, verify_export
    from wisdom.txlog import TxLog

    case_dir = project.parent / "secretcase"
    case_dir.mkdir(parents=True, exist_ok=True)
    db = _fixture(case_dir, project)
    conn = _sq.connect(db)
    conn.execute(
        "INSERT INTO part VALUES ('prt_secret','msg_1','ses_1',1300,1300,?)",
        (_json.dumps({"type": "text", "text": "my key sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0"}),),
    )
    conn.commit()
    conn.close()
    log = TxLog.open(project)
    report = ingest(log, db, project_dir=str(project))
    assert report["skipped_secrets"] == 1
    contents = str(log.conn.execute("SELECT content FROM datom").fetchall())
    assert "sk-ant" not in contents
    out = project / "exp"
    export_log(log, out)
    assert verify_export(out)["ok"] is True


def _multi_fixture(tmp_path, project_dir):
    db = tmp_path / "multi.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO session VALUES ('ses_late', ?, 'late', 1000, 9000)",
                 (str(project_dir),))
    conn.execute("INSERT INTO session VALUES ('ses_early', ?, 'early', 1000, 1000)",
                 (str(project_dir),))
    conn.execute("INSERT INTO message VALUES ('msg_late','ses_late',5000,5000,?)",
                 (json.dumps({"role": "user"}),))
    conn.execute("INSERT INTO message VALUES ('msg_early','ses_early',1500,1500,?)",
                 (json.dumps({"role": "user"}),))
    conn.execute("INSERT INTO part VALUES ('prt_late','msg_late','ses_late',5000,5000,?)",
                 (json.dumps({"type": "text", "text": "late part"}),))
    conn.execute("INSERT INTO part VALUES ('prt_mid','msg_early','ses_early',3000,3000,?)",
                 (json.dumps({"type": "text", "text": "mid part"}),))
    conn.execute("INSERT INTO part VALUES ('prt_early','msg_early','ses_early',1500,1500,?)",
                 (json.dumps({"type": "text", "text": "early part"}),))
    conn.commit()
    conn.close()
    return db


def test_ingest_limit_counts(project, tmp_path):
    """limit bounds ingested parts exactly (R226 F2 limit)."""
    db = _multi_fixture(tmp_path, project)
    log = TxLog.open(project)
    _out = ingest(log, db, project_dir=str(project), limit=1)
    assert _out["parts"] == 1
    log.close()
    log2 = TxLog.open(project)
    _out0 = ingest(log2, db, project_dir=str(project), limit=0)
    assert _out0["parts"] == 0
    log2.close()


def test_ingest_session_and_part_order(project, tmp_path):
    """Sessions by time_updated, parts by time_created (R226 F2 order)."""
    db = _multi_fixture(tmp_path, project)
    log = TxLog.open(project)
    _out = ingest(log, db, project_dir=str(project))
    assert _out["sessions"] == 2 and _out["parts"] == 3, _out
    _rows = log.conn.execute(
        "SELECT id, CAST(content AS BLOB) FROM datom ORDER BY rowid").fetchall()
    _texts = [log.plain_content(r[1], r[0])["v"] for r in _rows]
    assert _texts[:2] == ["early part", "mid part"], _texts
    assert _texts[2] == "late part", _texts
    log.close()
