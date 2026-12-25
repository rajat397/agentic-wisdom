# Claude Code adapter — wiring

The adapter is the generic `wisdom hook` entry point; no Claude-specific
code lives in the repo. Claude Code lifecycle events map onto the five ops
through that one command:

| Claude Code event    | wisdom hook event | Effect |
|----------------------|-------------------|--------|
| `SessionStart`       | `SessionStart`    | inject always-tier brief (once per session) |
| `UserPromptSubmit`   | `UserPromptSubmit`| inject always-tier brief (once per session) |
| `SubagentStart`      | `SubagentStart`   | inject background-tier brief for the subagent |
| `PostToolUse`        | `PostToolUse`     | checkpoint tool output as untrusted datoms |
| `PreCompact`         | `PreCompact`      | checkpoint task state before compaction |
| `Stop`               | `Stop`            | checkpoint task state at stop |

## Install (consent-gated — edits your global Claude config)

Prerequisites: `wisdom init` run once in the project (creates `.wisdom/`),
and the `wisdom` CLI on PATH (`pip install -e .` in this repo).

Add to `~/.claude/settings.json` under `hooks`:

```json
{
  "hooks": {
    "SessionStart": [
      { "hooks": [{ "type": "command", "command": "wisdom hook claude-code SessionStart" }] }
    ],
    "UserPromptSubmit": [
      { "hooks": [{ "type": "command", "command": "wisdom hook claude-code UserPromptSubmit" }] }
    ],
    "SubagentStart": [
      { "hooks": [{ "type": "command", "command": "wisdom hook claude-code SubagentStart" }] }
    ],
    "PostToolUse": [
      { "hooks": [{ "type": "command", "command": "wisdom hook claude-code PostToolUse" }] }
    ],
    "PreCompact": [
      { "hooks": [{ "type": "command", "command": "wisdom hook claude-code PreCompact" }] }
    ],
    "Stop": [
      { "hooks": [{ "type": "command", "command": "wisdom hook claude-code Stop" }] }
    ]
  }
}
```

Claude Code passes the event JSON on stdin (includes `cwd` and
`session_id`); the hook reads it, opens `<cwd>/.wisdom/wisdom.db`, and acts.
Projects without `.wisdom/` are ignored (fail-open, prints nothing).

Removal: delete the five entries above. The hook never blocks a session:
errors exit 0 with empty stdout, except that injection stdout becomes
context exactly like a `SessionStart` hook text.

## Known limits

- Briefs are cached per session under `.wisdom/briefs/`; one injection per
  session (plus one subagent brief).
- Project identity comes from the log's bound `project_id` meta (set by the
  first checkpoint), never guessed from cwd alone.
- Tool output is truncated to 10,000 chars and checkpointed under the
  `tool_output` channel — always untrusted, quote-only on recall.
