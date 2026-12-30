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

import hashlib
from urllib.request import pathname2url

from .canonical import canonical_bytes
from .channel import trust_for_channel
from .datom import datom_id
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


def ingest(log, db_path, *, project_dir, limit=None, now=None):
    """Ingest text parts of one project's sessions; idempotent per session."""
    _path_gate(project_dir, "project_dir")
    _path_gate(db_path, "db_path")
    if limit is not None and (isinstance(limit, bool)
                              or not isinstance(limit, int) or limit < 0):
        raise WisdomError(INVALID_REQUEST,
                          "limit must be a non-negative integer")
    try:
        _resolved = Path(project_dir).resolve()
        _log_resolved = Path(log.project_dir).resolve()
    except (RuntimeError, OSError) as err:
        raise WisdomError(
            STORAGE, f"project_dir resolve failed: {err}") from err
    if _resolved != _log_resolved:
        raise WisdomError(PROJECT_NOT_FOUND,
                          "source project does not match the log's project")
    import stat as _stat
    try:
        _db_mode = Path(db_path).stat().st_mode
    except OSError as err:
        raise WisdomError(
            STORAGE, f"source database unusable: {err}") from err
    if not _stat.S_ISREG(_db_mode):
        raise WisdomError(STORAGE, "source database is not a regular file")
    try:
        conn = sqlite3.connect(f"file:{pathname2url(str(db_path))}?mode=ro", uri=True)
        conn.execute("PRAGMA busy_timeout=5000")
    except sqlite3.Error as err:
        raise WisdomError(STORAGE,
                          f"source database unusable: {err}") from err
    conn.row_factory = sqlite3.Row
    sessions = parts = skipped_secrets = skipped_oversize = 0
    skipped_bad_id = 0
    try:
        # IDs/data fetched as BLOB: a decode-hostile TEXT value must not
        # abort the cursor (surrogate/CESU bytes decode per-row below).
        rows = conn.execute(
            "SELECT CAST(id AS BLOB) AS id_b FROM session"
            " WHERE directory = ? ORDER BY time_updated",
            (str(_resolved),),
        ).fetchall()
        for row in rows:
            try:
                sid = bytes(row["id_b"]).decode("utf-8")
                sid.encode("utf-8")
            except (UnicodeDecodeError, UnicodeEncodeError, TypeError):
                skipped_bad_id += 1
                continue
            if not sid:
                skipped_bad_id += 1
                continue
            datoms = []
            _parts_cursor = conn.execute(
                "SELECT CAST(p.id AS BLOB) AS part_id_b,"
                " CAST(p.time_created AS BLOB) AS tc_b,"
                " CAST(p.data AS BLOB) AS part_data_b,"
                " CAST(m.data AS BLOB) AS message_data_b"
                "  FROM part p JOIN message m ON m.id = p.message_id"
                " WHERE p.session_id = ? ORDER BY p.time_created",
                (sid,),
            )
            _parts_iter = iter(_parts_cursor)
            while True:
                try:
                    p = next(_parts_iter)
                except StopIteration:
                    break
                if limit is not None and parts >= limit:
                    break
                try:
                    _part_id = bytes(p["part_id_b"]).decode("utf-8")
                    part_data = json.loads(
                        bytes(p["part_data_b"]).decode("utf-8"))
                except (ValueError, TypeError, RecursionError, MemoryError):
                    skipped_bad_id += 1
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
                if find_secret(sid) or find_secret(_part_id):
                    skipped_secrets += 1
                    continue
                try:
                    _part_id.encode("utf-8")
                except UnicodeEncodeError:
                    skipped_bad_id += 1
                    continue
                try:
                    _validate_assertion(f"session:{sid}", "wisdom.episode.message", text)
                except WisdomError:
                    skipped_oversize += 1
                    continue
                try:
                    _msg = json.loads(bytes(p["message_data_b"]).decode("utf-8"))
                except (ValueError, TypeError, RecursionError, MemoryError):
                    skipped_bad_id += 1
                    continue
                role = _msg.get("role") if isinstance(_msg, dict) else None
                if not isinstance(role, str):
                    continue
                channel = _ROLE_CHANNEL.get(role)
                if channel is None:
                    continue
                try:
                    _tc_s = bytes(p["tc_b"]).decode("utf-8")
                    _ts = int(_tc_s) if _tc_s.lstrip("-").isdigit() else _tc_s
                except (UnicodeDecodeError, TypeError, ValueError,
                        MemoryError):
                    skipped_bad_id += 1
                    continue
                try:
                    _valid_from = _iso(_ts)
                except (TypeError, ValueError, OverflowError, OSError):
                    skipped_bad_id += 1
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
                        "source_ref": f"opencode:part:{_part_id}",
                    },
                })
            if datoms:
                # Key binds the exact datom set: re-ingest of the same
                # parts replays; a grown session gets a fresh key and
                # content-addressed dedupe absorbs the overlap (R85 F1).
                _ids = sorted(datom_id(d) for d in datoms)
                _digest = hashlib.sha256(
                    canonical_bytes(_ids)).hexdigest()[:32]
                log.append(
                    op="checkpoint",
                    writer_session_id=f"ingest:opencode",
                    datoms=datoms,
                    idempotency_key=f"ingest:opencode:{_digest}",
                    now=now,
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
            "skipped_oversize": skipped_oversize,
            "skipped_bad_id": skipped_bad_id}
