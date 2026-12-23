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
