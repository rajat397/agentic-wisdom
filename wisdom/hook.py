"""Hook entry point: harness lifecycle events -> the five ops, fail-open.

One process per event, so any per-session state (the brief) is cached on disk
under .wisdom/briefs/. Never blocks the session, never prints on
checkpoint-only events.
"""

import hashlib
import json
import os
import re
import stat
from pathlib import Path

from .canonical import canonical_bytes
from .ops import checkpoint, recall, record_exposure
from .paging import QUOTE_PREFIX
from .txlog import TxLog, normalize_now
from .errors import INVALID_REQUEST, STORAGE, WisdomError

# Events where stdout becomes context for the model.
_INJECT = {"UserPromptSubmit", "SessionStart"}
# Events that persist state before a boundary.
_CHECKPOINT_BOUNDARY = {
    "PreCompact": "pre_compact",
    "Stop": "stop",
    "SubagentStop": "subagent_stop",
    "SessionEnd": "stop",
}


def _entity_session(_sess):
    _enc = "".join(
        _ch if _ch.isascii() and (_ch.isalnum() or _ch in "._-")
        else "".join(f"%{bb:02X}" for bb in _ch.encode("utf-8"))
        for _ch in _sess)[:40] or "unknown"
    _suffix = hashlib.sha256(_sess.encode("utf-8")).hexdigest()[:12]
    return f"{_enc}-{_suffix}"


def _request(session, harness, _key_label=None, **extra):
    _label = _key_label or extra.get("boundary", "recall")
    _idem_src = (
        f"{len(harness)}:{harness}\x00{len(session)}:{session}"
        f"\x00{_label}").encode("utf-8", "surrogatepass")
    _idem = hashlib.sha256(_idem_src).hexdigest()[:32]
    req = {
        "protocol_version": "0.1",
        "idempotency_key": f"hook:{_idem}",
        "project_id": "project:local",
        "session_id": session,
        "harness": {"id": harness, "version": "hook"},
    }
    req.update(extra)
    return req


def handle(harness, event, doc, now=None):
    """Return text to inject (or ""), doing the boundary work as a side effect."""
    now = normalize_now(now)  # entry validation before any open/no-op return
    if not isinstance(doc, dict):
        raise WisdomError(INVALID_REQUEST, "doc must be an object")
    _cwd_norm = None
    if doc.get("cwd") is not None:
        try:
            _fs = os.fspath(doc["cwd"])
        except (TypeError, ValueError, RuntimeError, OSError) as err:
            raise WisdomError(INVALID_REQUEST, "cwd must be a path") from err
        if isinstance(_fs, bytes):
            try:
                _cwd_norm = _fs.decode("utf-8")
            except UnicodeDecodeError as err:
                raise WisdomError(
                    INVALID_REQUEST, "cwd must be UTF-8 encodable") from err
        elif isinstance(_fs, str):
            _cwd_norm = _fs
        else:
            raise WisdomError(INVALID_REQUEST, "cwd must be a path")
        try:
            _cwd_norm.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(INVALID_REQUEST,
                              "cwd must be UTF-8 encodable") from err
        if _cwd_norm == "":
            raise WisdomError(INVALID_REQUEST, "cwd must not be empty")
    if doc.get("prompt") is not None \
            and not isinstance(doc.get("prompt"), str):
        raise WisdomError(INVALID_REQUEST, "prompt must be a string")
    if doc.get("description") is not None \
            and not isinstance(doc.get("description"), str):
        raise WisdomError(INVALID_REQUEST, "description must be a string")
    if not isinstance(harness, str) or not isinstance(event, str):
        raise WisdomError(INVALID_REQUEST, "harness and event must be strings")
    _sess = doc.get("session_id")
    if _sess is not None and not isinstance(_sess, str):
        raise WisdomError(INVALID_REQUEST, "session_id must be a string")
    if isinstance(_sess, str):
        try:
            _sess.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(INVALID_REQUEST,
                              "session_id must be UTF-8 encodable") from err
        if _sess == "":
            raise WisdomError(INVALID_REQUEST, "session_id must not be empty")
    try:
        if _cwd_norm:
            cwd = _cwd_norm
        else:
            _env_cwd = os.environ.get("CLAUDE_PROJECT_DIR")
            if _env_cwd is not None and _env_cwd == "":
                raise WisdomError(
                    INVALID_REQUEST, "CLAUDE_PROJECT_DIR must not be empty")
            cwd = _env_cwd or os.getcwd()
    except OSError as err:
        raise WisdomError(STORAGE, f"cwd unavailable: {err}") from err
    if "\x00" in str(cwd):
        raise WisdomError(INVALID_REQUEST, "cwd must not contain NUL")
    try:
        root = Path(cwd).resolve()
    except (RuntimeError, ValueError, OSError) as err:
        raise WisdomError(STORAGE, f"cwd resolve failed: {err}") from err
    _wdir = root / ".wisdom"
    try:
        _wmode = _wdir.lstat().st_mode
    except FileNotFoundError:
        return ""
    except OSError as err:
        raise WisdomError(
            STORAGE, f"store dir stat failed: {err}") from err
    if stat.S_ISLNK(_wmode):
        try:
            _wdir.unlink()  # planted .wisdom link: replace, never follow (R86 F4)
        except OSError as err:
            raise WisdomError(
                STORAGE, f"store dir unlink failed: {err}") from err
        return ""
    if not stat.S_ISDIR(_wmode):
        raise WisdomError(STORAGE, "refusing non-directory .wisdom")
    session = doc.get("session_id") or "session:unknown"
    log = TxLog.open(root)
    # Address the project this log is bound to (C-905); derive only for fresh logs.
    pid = log.get_meta("project_id") or f"project:{root.name or 'local'}"
    try:
        if event == "PostToolUse":
            raw = None
            for _k in ("tool_response", "tool_output", "response"):
                if doc.get(_k) not in (None, ""):
                    raw = doc.get(_k)
                    break
            try:
                if isinstance(raw, str):
                    text = raw.strip()
                elif raw is not None:
                    text = canonical_bytes(raw).decode("utf-8")
                else:
                    text = ""
                text = text.encode("utf-8")[:12000].decode("utf-8", "ignore").strip()
            except (UnicodeEncodeError, ValueError, TypeError,
                    RecursionError, MemoryError) as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "tool_response must be JSON-encodable") from err
            if text:
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
                _idem_src = (
                    f"{len(harness)}:{harness}\x00{len(session)}:{session}"
                    f"\x00{digest}").encode("utf-8", "surrogatepass")
                _idem = hashlib.sha256(_idem_src).hexdigest()[:32]
                checkpoint(log, _request(
                    session, harness, project_id=pid,
                    idempotency_key=f"hook:{_idem}",
                    boundary="tool_output", channel="tool_output",
                    observations=[{
                        "e": f"tool:{_entity_session(session)}:{digest}",
                        "a": "wisdom.tool.output",
                        "v": text,
                    }],
                ), now=now)
            return ""
        if event in _INJECT or event == "SubagentStart":
            is_sub = event == "SubagentStart"
            prompt = doc.get("prompt") or doc.get("description") or ""

            def _brief_name(_parts):
                _src = "\x00".join(f"{len(p)}:{p}" for p in _parts)
                if len(_parts) == 1:
                    _enc0 = re.sub(r"[^A-Za-z0-9._-]", "_", _parts[0])
                    if _enc0 == _parts[0] and len(_enc0) <= 64 \
                            and not re.fullmatch(
                                r".{1,40}-[0-9a-f]{12}", _enc0):
                        return (_enc0 or "unknown") + ".txt"
                _enc = re.sub(r"[^A-Za-z0-9._-]", "_", _src)
                _suffix = hashlib.sha256(
                    _src.encode("utf-8", "surrogatepass")).hexdigest()[:12]
                return f"{_enc[:40] or 'unknown'}-{_suffix}.txt"

            if is_sub:
                for _ak in ("agent_id", "agent_type"):
                    if doc.get(_ak) is not None \
                            and not isinstance(doc.get(_ak), str):
                        raise WisdomError(
                            INVALID_REQUEST, f"{_ak} must be a string")
                _agent = doc.get("agent_id") or doc.get("agent_type") or "sub"
                _brief_name = _brief_name(("subagent", session, _agent))
            else:
                _brief_name = _brief_name((session,))
            brief = root / ".wisdom" / "briefs" / _brief_name
            _first = []
            try:
                if stat.S_ISREG(os.lstat(brief).st_mode):
                    _first = brief.read_text(
                        encoding="utf-8").splitlines()[:1]
            except (OSError, UnicodeDecodeError, MemoryError):
                _first = []
            if _first and f"head:{log.head()[:12]}" in _first[0]:
                return ""  # head unchanged: brief still current
            _pid_safe = re.sub(r"[\r\n\u2028\u2029\u0085]", "_", pid)
            identity = (f"[wisdom brief] {_pid_safe} head:{log.head()[:12]} "
                        f"unit:approx:chars/4")
            _expose_ids = []
            if True:
                tier = "background" if is_sub else "always"
                budget = ({"max_tokens": 1500, "max_items": 50} if is_sub
                          else {"max_tokens": 300, "max_items": 8})
                if prompt.strip():
                    query = {"text": prompt}
                else:
                    # Promptless injection events (Claude SessionStart/
                    # SubagentStart carry no prompt): recall by rung
                    # selector instead of silence/false-empty, mirroring
                    # the MCP brief resource (R178 F1).
                    query = {"rungs": ["belief", "wisdom"] if is_sub
                             else ["wisdom"]}
                page = recall(log, _request(session, harness, event, project_id=pid,
                                            query=query, tier=tier,
                                            budget=budget), now=now)
                _expose_ids = [i["datom_ids"][0] for i in page["items"]]

                def _demarcate(_t):
                    # Every line of a quote-prefixed (untrusted) item keeps
                    # the prefix: embedded separators (\n, \r, U+2028/29,
                    # U+0085) must not forge lines outside the frame (R87 F5).
                    if _t.startswith(QUOTE_PREFIX):
                        return re.sub(r"\r\n|\r|\n|\u2028|\u2029|\u0085",
                                      "\n" + QUOTE_PREFIX, _t)
                    return _t

                body = ("\n".join(_demarcate(item["text"])
                                   for item in page["items"])
                        if page["items"] else "memory empty")
                text = f"{identity}\n{body}"
            # Refuse planted symlinks (R85 F3): replace the link itself,
            # never write through it (mirrors cli adapter posture).
            # Cache persistence is best-effort: failures never lose the
            # already-recalled brief text (R99 F4).
            try:
                if brief.parent.is_symlink():
                    brief.parent.unlink()
                brief.parent.mkdir(parents=True, exist_ok=True)
                if brief.is_symlink() or (
                        brief.exists()
                        and not stat.S_ISREG(os.lstat(brief).st_mode)):
                    brief.unlink()  # symlink/FIFO: replace, never write through
                brief.write_text(text, encoding="utf-8")
            except OSError:
                pass
            if _expose_ids:
                # Exposure marking is best-effort audit persistence:
                # a write failure must never suppress the brief (R178 F2).
                try:
                    record_exposure(log, session, _expose_ids)
                except Exception:
                    pass
            return text
        boundary = _CHECKPOINT_BOUNDARY.get(event)
        if boundary:
            checkpoint(log, _request(
                session, harness, event, project_id=pid,
                boundary=boundary, channel="assistant_output",
                observations=[{
                    "e": f"task:{_entity_session(session)}", "a": "wisdom.task.state",
                    "v": {"boundary": boundary, "event": event},
                }],
            ), now=now)
        return ""
    finally:
        log.close()


def main(harness, event):
    """CLI wrapper: read one JSON document from stdin, never fail the session."""
    try:
        raw = os.sys.stdin.read()
        doc = json.loads(raw) if raw.strip() else {}
        out = handle(harness, event, doc if isinstance(doc, dict) else {})
        if out:
            os.sys.stdout.write(out)
    except Exception:
        pass
    return 0
