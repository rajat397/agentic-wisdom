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
