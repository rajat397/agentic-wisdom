"""Harness profiles (spec 13.2 `wisdom-min`): installable event wirings.

A profile maps canonical boundary events to ops. Validation enforces the
wisdom-min floor: session_start -> recall(always), pre_compact -> checkpoint,
stop -> checkpoint, a transcript-ingestion path, and a channel map covering
user/system/assistant/untrusted. Anything less is not a valid profile.
"""

import json
import re
from pathlib import Path

from .errors import INVALID_REQUEST, WisdomError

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
        for key, val in want.items():
            if got.get(key) != val:
                problems.append(f"events.{name}.{key} must be {val!r}")
    if data.get("transcript_ingest") is not True:
        problems.append("transcript_ingest must be true (wisdom-min)")
    channels = data.get("channels") or []
    for need in ("user", "system", "assistant", "untrusted"):
        if need not in channels:
            problems.append(f"channels must cover {need!r}")
    return problems


def load_profile(name):
    if not _NAME_RE.fullmatch(name or ""):
        raise WisdomError(INVALID_REQUEST, f"invalid profile name {name!r}")
    path = PROFILES_DIR / f"{name}.json"
    if not path.exists():
        raise WisdomError(INVALID_REQUEST, f"unknown profile {name!r}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as err:
        raise WisdomError(INVALID_REQUEST, f"profile {name} unreadable: {err}") from err
    problems = validate_profile(data)
    if problems:
        raise WisdomError(INVALID_REQUEST,
                          f"profile {name} invalid: {'; '.join(problems)}")
    return data


def install_profile(project_dir, name):
    data = load_profile(name)
    dest_dir = Path(project_dir) / ".wisdom"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "profile.json"
    dest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return dest


def remove_profile(project_dir, name):
    if not _NAME_RE.fullmatch(name or ""):
        raise WisdomError(INVALID_REQUEST, f"invalid profile name {name!r}")
    dest = Path(project_dir) / ".wisdom" / "profile.json"
    if dest.exists():
        dest.unlink()
        return True
    return False
