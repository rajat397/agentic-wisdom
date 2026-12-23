# 21 - Harness adapter surfaces (verified)

Provenance: `scout-researcher` brief, 2026-12-24, read-only over local installs
plus official docs. Grades: H = primary source read, M = summary, L =
commentary. Local state that day: Claude Code 2.1.346, opencode 1.18.35,
Codex CLI not installed.

## The convergence

All three harnesses now use the same hook grammar:

```json
{ "hooks": { "<Event>": [ { "matcher": "...", "hooks": [
  { "type": "command", "command": "...", "timeout": 10, "async": true } ] } ] } }
```

So one hook binary plus a per-harness event-name profile is enough. The hook
receives one JSON document on stdin with `cwd`, `session_id`,
`transcript_path`, `hook_event_name` and event fields. Every harness can
invoke a local binary.

## Event mapping (what we use)

| Boundary | Claude Code | Codex CLI | opencode (plugin) |
|---|---|---|---|
| session start | `SessionStart` | `SessionStart` | bus `session.created` |
| prompt submit | `UserPromptSubmit` | `UserPromptSubmit` | `chat.message` |
| pre-compact | `PreCompact` | `PreCompact`/`PostCompact` | `experimental.session.compacting` |
| stop | `Stop` | `Stop` | bus `session.idle` |
| subagent start | `SubagentStart` | `SubagentStart` | `tool.execute.before` (tool == "task") |
| subagent stop | `SubagentStop` | `SubagentStop` | `tool.execute.after` / bus |
| tool output | `PostToolUse` | `PostToolUse` | `tool.execute.after` |
| session end | `SessionEnd` | `SessionEnd` | bus `session.deleted` |

## Output rules (we must never block)

- Inject only on start/submit events: plain stdout or
  `hookSpecificOutput.additionalContext` (Claude), plain stdout or
  `additionalContext` (Codex).
- PreCompact/Stop/SubagentStop: print nothing. Claude's Stop `decision:block`
  or `additionalContext` continues the conversation; PreCompact stdout
  becomes instructions for the summary. Codex Stop requires JSON-only output.
- Always `exit 0`. Exit 2 blocks in both harnesses.
- Injection caps: Claude 10,000 chars per string; Codex ~2,500 tokens by
  default (`additionalContextLimit` per handler).

## Activation

Matchers cannot see the project. The hook script reads `cwd` from stdin
(Claude also `CLAUDE_PROJECT_DIR`, which does not follow `/cd`) and exits 0
unless `<cwd>/.wisdom` exists. This is implemented in `wisdom/hook.py`.

## Transcripts (the durable backstop)

- Claude Code: `~/.claude/projects/<slugified-cwd>/<session-uuid>.jsonl`;
  JSONL with message and non-message lines - the reader must skip unknown
  `type`s. Subagent transcripts at `<session>/subagents/agent-<id>.jsonl`.
- Codex: `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<timestamp>-<uuid>.jsonl`;
  envelope `{timestamp, type, payload}`; the first `session_meta` carries
  `cwd`. Compressed after ~7 days; docs call the format unstable.
- opencode: `~/.local/share/opencode/opencode.db` (SQLite; `message`/`part`
  carry JSON in `data`).

## Gotchas

- Hooks load at session start; config edits need a restart.
- Matching hooks run in parallel, with no ordering.
- Hooks also run inside subagents (Claude passes `agent_id`/`agent_type`).
- `UserPromptSubmit` blocks model processing until it finishes (30 s timeout).
- Codex requires hook trust, recorded per command hash; edits need re-trust.
- Same command in two files runs twice (Codex warns).
- Claude Stop continuation cap: 8.

## opencode subagent spawn

Confirmed reachable: `tool.execute.before` fires with `tool == "task"`, args
carry `subagent_type`/`description`/`prompt`; mutating `output.args.prompt` is
the documented way to inject a handoff. `tool.execute.after` exposes the child
session id in `output.metadata.sessionId`. There is no dedicated
SubagentStart hook in the plugin API.

## Unknowns

Per-event version gates in Claude 2.1.346; PostToolUse stdout visibility;
`cleanupPeriodDays`; Codex runtime behaviour (not installed); whether
`SessionStart` fires for Codex subagents; trust granularity; async teardown.
