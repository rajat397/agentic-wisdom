"""Harness profiles (spec 13.2 `wisdom-min`): installable event wirings.

A profile maps canonical boundary events to ops. Validation enforces the
wisdom-min floor: session_start -> recall(always), pre_compact -> checkpoint,
stop -> checkpoint, a transcript-ingestion path, and a channel map covering
user/system/assistant/untrusted. Anything less is not a valid profile.
"""

import json
import os
import re
import stat
from pathlib import Path

from .errors import INVALID_REQUEST, STORAGE, WisdomError

PROFILES_DIR = Path(__file__).parent / "profiles"
_NAME_RE = re.compile(r"^[a-z0-9-]+$")
REQUIRED_EVENTS = {
    "session_start": {"op": "recall", "tier": "always"},
    "pre_compact": {"op": "checkpoint"},
    "stop": {"op": "checkpoint"},
}


def validate_profile(data):
    """Return a list of validation problems (empty when valid)."""
    problems = []
    if not isinstance(data, dict):
        return ["profile must be an object"]
    if not isinstance(data.get("harness"), str) or not data["harness"]:
        problems.append("harness must be a non-empty string")
    events = data.get("events")
    if not isinstance(events, dict):
        problems.append("events must be an object")
        events = {}
    for name, want in REQUIRED_EVENTS.items():
        got = events.get(name) or {}
        if not isinstance(got, dict):
            problems.append(f"events.{name} must be an object")
            continue
        for key, val in want.items():
            if got.get(key) != val:
                problems.append(f"events.{name}.{key} must be {_safe_repr(val)}")
    if data.get("transcript_ingest") is not True:
        problems.append("transcript_ingest must be true (wisdom-min)")
    channels = data.get("channels") or []
    if not isinstance(channels, list):
        problems.append("channels must be a list")
        channels = []
    for need in ("user", "system", "assistant", "untrusted"):
        if need not in channels:
            problems.append(f"channels must cover {_safe_repr(need)}")
    return problems


def _safe_repr(value):
    try:
        return repr(value)[:80]
    except Exception:  # noqa: BLE001 - repr itself is the failure mode
        return f"<{type(value).__name__}>"


def load_profile(name):
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise WisdomError(INVALID_REQUEST, f"invalid profile name {_safe_repr(name)}")
    path = PROFILES_DIR / f"{name}.json"
    try:
        _pmode = path.lstat().st_mode
    except FileNotFoundError:
        _pmode = None
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile stat failed: {err}") from err
    if _pmode is not None and not stat.S_ISREG(_pmode):
        raise WisdomError(INVALID_REQUEST, f"profile {name} is not a regular file")
    if _pmode is None:
        raise WisdomError(INVALID_REQUEST, f"unknown profile {_safe_repr(name)}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as err:
        raise WisdomError(INVALID_REQUEST, f"profile {name} unreadable: {err}") from err
    if not isinstance(data, dict) or data.get("name") != name:
        raise WisdomError(INVALID_REQUEST,
                          f"profile {name} name field mismatch")
    problems = validate_profile(data)
    if problems:
        raise WisdomError(INVALID_REQUEST,
                          f"profile {name} invalid: {'; '.join(problems)}")
    return data


def _project_dir(project_dir):
    if not isinstance(project_dir, (str, Path)) or not str(project_dir) \
            or "\x00" in str(project_dir):
        raise WisdomError(INVALID_REQUEST,
                          "project_dir must be a non-empty path")
    try:
        str(project_dir).encode("utf-8")
    except UnicodeEncodeError as err:
        raise WisdomError(INVALID_REQUEST,
                          "project_dir must be UTF-8 encodable") from err
    return Path(project_dir)


def _wisdom_dir(project_dir):
    _wd = _project_dir(project_dir) / ".wisdom"
    try:
        _wmode = _wd.lstat().st_mode
    except FileNotFoundError:
        return _wd
    except (OSError, MemoryError) as err:
        raise WisdomError(
            STORAGE, f".wisdom stat failed: {err}") from err
    if stat.S_ISLNK(_wmode):
        # Planted .wisdom redirect: refuse like TxLog (R88 F1)
        raise WisdomError(STORAGE, "refusing symlinked .wisdom directory")
    if not stat.S_ISDIR(_wmode):
        raise WisdomError(STORAGE, ".wisdom is not a directory")
    return _wd


def install_profile(project_dir, name):
    dest_dir = _wisdom_dir(project_dir)
    data = load_profile(name)
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile dir failed: {err}") from err
    dest = dest_dir / "profile.json"
    tmp = dest.with_suffix(".json.tmp")
    try:
        _tmode = tmp.lstat().st_mode
        _tmp_bad = stat.S_ISLNK(_tmode) or not stat.S_ISREG(_tmode)
    except FileNotFoundError:
        _tmp_bad = False
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile tmp stat failed: {err}") from err
    if _tmp_bad:
        try:
            tmp.unlink()  # never write through a planted link/FIFO (R86 F5/R88 F5)
        except (OSError, MemoryError) as err:
            raise WisdomError(STORAGE, f"profile tmp unlink failed: {err}") from err
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, dest)
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile install failed: {err}") from err
    return dest


def remove_profile(project_dir, name):
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise WisdomError(INVALID_REQUEST, f"invalid profile name {_safe_repr(name)}")
    dest = _wisdom_dir(project_dir) / "profile.json"
    try:
        _dmode = dest.lstat().st_mode
    except FileNotFoundError:
        return False
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile dest stat failed: {err}") from err
    if stat.S_ISLNK(_dmode) or not stat.S_ISREG(_dmode):
        return False
    try:
        installed = json.loads(dest.read_text(encoding="utf-8")).get("name")
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile dest unreadable: {err}") from err
    except Exception:  # noqa: BLE001 - unreadable install: leave it alone
        return False
    if installed != name:
        return False  # removing a different profile than installed: no-op
    try:
        dest.unlink()
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"profile unlink failed: {err}") from err
    return True
