"""Read-only ingester for opencode transcripts.

Harnesses persist their sessions anyway; capture must not depend on hooks
firing. This reads the opencode SQLite database in read-only mode and turns
text parts into channel-tagged datoms. Column names are pinned from the
verified schema (docs/13) and must be re-checked when opencode is upgraded.
"""

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

from .channel import trust_for_channel
from .errors import INVALID_REQUEST, PROJECT_NOT_FOUND, STORAGE, WisdomError
from .ops import _validate_assertion
from .scope import find_secret
from .txlog import TxLog  # noqa: F401  (type reference for readers)

_ROLE_CHANNEL = {"user": "user_message", "assistant": "assistant_output"}


def _iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )


def _path_gate(value, label):
    if not isinstance(value, (str, Path)) or not str(value) \
            or "\x00" in str(value):
        raise WisdomError(INVALID_REQUEST,
                          f"{label} must be a non-empty path")
    try:
        str(value).encode("utf-8")
    except UnicodeEncodeError as err:
        raise WisdomError(INVALID_REQUEST,
                          f"{label} must be UTF-8 encodable") from err


def ingest(log, db_path, *, project_dir, limit=None):
    """Ingest text parts of one project's sessions; idempotent per session."""
    _path_gate(project_dir, "project_dir")
    _path_gate(db_path, "db_path")
    if limit is not None and (isinstance(limit, bool)
                              or not isinstance(limit, int) or limit < 0):
        raise WisdomError(INVALID_REQUEST,
                          "limit must be a non-negative integer")
    if Path(project_dir).resolve() != Path(log.project_dir).resolve():
        raise WisdomError(PROJECT_NOT_FOUND,
                          "source project does not match the log's project")
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.execute("PRAGMA busy_timeout=5000")
    except sqlite3.Error as err:
        raise WisdomError(STORAGE,
                          f"source database unusable: {err}") from err
    conn.row_factory = sqlite3.Row
    sessions = parts = skipped_secrets = skipped_oversize = 0
    try:
        rows = conn.execute(
            "SELECT id FROM session WHERE directory = ? ORDER BY time_updated",
            (str(project_dir),),
        ).fetchall()
        for row in rows:
            sid = row["id"]
            if not isinstance(sid, str) or not sid:
                continue
            datoms = []
            for p in conn.execute(
                "SELECT p.id AS part_id, p.time_created, p.data AS part_data,"
                "       m.data AS message_data"
                "  FROM part p JOIN message m ON m.id = p.message_id"
                " WHERE p.session_id = ? ORDER BY p.time_created",
                (sid,),
            ):
                if limit is not None and parts >= limit:
                    break
                try:
                    part_data = json.loads(p["part_data"])
                except (ValueError, TypeError, RecursionError):
                    continue
                if not isinstance(part_data, dict) \
                        or part_data.get("type") != "text":
                    continue
                text = part_data.get("text")
                if not isinstance(text, str):
                    continue
                if not text.strip():
                    continue
                if find_secret(text):
                    skipped_secrets += 1
                    continue
                if find_secret(sid) or find_secret(str(p["part_id"])):
                    skipped_secrets += 1
                    continue
                try:
                    _validate_assertion(f"session:{sid}", "wisdom.episode.message", text)
                except WisdomError:
                    skipped_oversize += 1
                    continue
                try:
                    _msg = json.loads(p["message_data"])
                except (ValueError, TypeError, RecursionError):
                    continue
                role = _msg.get("role") if isinstance(_msg, dict) else None
                if not isinstance(role, str):
                    continue
                channel = _ROLE_CHANNEL.get(role)
                if channel is None:
                    continue
                try:
                    _valid_from = _iso(p["time_created"])
                except (TypeError, ValueError, OverflowError, OSError):
                    continue
                parts += 1
                datoms.append({
                    "e": f"session:{sid}",
                    "a": "wisdom.episode.message",
                    "v": text,
                    "valid_from": _valid_from,
                    "valid_to": None,
                    "op": "assert",
                    "trust": trust_for_channel(channel),
                    "provenance": {
                        "channel": channel,
                        "harness_id": "opencode",
                        "session_id": sid,
                        "actor": f"opencode:{role}",
                        "source_ref": f"opencode:part:{p['part_id']}",
                    },
                })
            if datoms:
                log.append(
                    op="checkpoint",
                    writer_session_id=f"ingest:opencode",
                    datoms=datoms,
                    idempotency_key=f"ingest:opencode:{sid}",
                )
                sessions += 1
            if limit is not None and parts >= limit:
                break
    except sqlite3.Error as err:
        raise WisdomError(STORAGE,
                          f"source database unusable: {err}") from err
    finally:
        conn.close()
    return {"sessions": sessions, "parts": parts, "skipped_secrets": skipped_secrets,
            "skipped_oversize": skipped_oversize}
