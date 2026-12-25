"""Hook entry point: harness lifecycle events -> the five ops, fail-open.

One process per event, so any per-session state (the brief) is cached on disk
under .wisdom/briefs/. Never blocks the session, never prints on
checkpoint-only events.
"""

import hashlib
import json
import os
from pathlib import Path

from .ops import checkpoint, recall
from .txlog import TxLog

# Events where stdout becomes context for the model.
_INJECT = {"UserPromptSubmit", "SessionStart"}
# Events that persist state before a boundary.
_CHECKPOINT_BOUNDARY = {
    "PreCompact": "pre_compact",
    "Stop": "stop",
    "SubagentStop": "subagent_stop",
    "SessionEnd": "stop",
}


def _request(session, harness, **extra):
    req = {
        "protocol_version": "0.1",
        "idempotency_key": f"hook:{harness}:{session}:{extra.get('boundary', 'recall')}",
        "project_id": "project:local",
        "session_id": session,
        "harness": {"id": harness, "version": "hook"},
    }
    req.update(extra)
    return req


def handle(harness, event, doc, now=None):
    """Return text to inject (or ""), doing the boundary work as a side effect."""
    cwd = doc.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    root = Path(cwd)
    if not (root / ".wisdom").exists():
        return ""
    session = doc.get("session_id") or "session:unknown"
    log = TxLog.open(root)
    # Address the project this log is bound to (C-905); derive only for fresh logs.
    pid = log.get_meta("project_id") or f"project:{root.name or 'local'}"
    try:
        if event == "PostToolUse":
            raw = doc.get("tool_response") or doc.get("tool_output") or doc.get("response") or ""
            if isinstance(raw, str) and raw.strip():
                text = raw.strip()[:10000]
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
                checkpoint(log, _request(
                    session, harness, project_id=pid,
                    idempotency_key=f"hook:{harness}:{session}:tool:{digest}",
                    boundary="tool_output", channel="tool_output",
                    observations=[{
                        "e": f"tool:{session}:{digest}",
                        "a": "wisdom.tool.output",
                        "v": text,
                    }],
                ), now=now)
            return ""
        if event in _INJECT or event == "SubagentStart":
            is_sub = event == "SubagentStart"
            prompt = doc.get("prompt") or doc.get("description") or ""
            if not prompt.strip() and not is_sub:
                return ""
            brief = root / ".wisdom" / "briefs" / (
                f"{session}-sub.txt" if is_sub else f"{session}.txt")
            if brief.exists():
                return ""  # one brief per session: tokens are paid every turn
            tier = "background" if is_sub else "always"
            budget = ({"max_tokens": 1500, "max_items": 50} if is_sub
                      else {"max_tokens": 300, "max_items": 8})
            query = ({"text": prompt} if prompt.strip()
                     else {"rungs": ["belief", "wisdom"]})
            page = recall(log, _request(session, harness, project_id=pid,
                                        query=query, tier=tier,
                                        budget=budget), now=now)
            items = page["items"]
            identity = (f"[wisdom brief] {pid} head:{log.head()[:12]} "
                        f"unit:approx:chars/4")
            body = "\n".join(item["text"] for item in items) or "memory empty"
            text = f"{identity}\n{body}"
            brief.parent.mkdir(parents=True, exist_ok=True)
            brief.write_text(text, encoding="utf-8")
            return text
        boundary = _CHECKPOINT_BOUNDARY.get(event)
        if boundary:
            checkpoint(log, _request(
                session, harness, project_id=pid,
                boundary=boundary, channel="assistant_output",
                observations=[{
                    "e": f"task:{session}", "a": "wisdom.task.state",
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
