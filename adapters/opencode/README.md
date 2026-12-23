# opencode adapter

A thin boundary mapper: opencode lifecycle events -> the `wisdom` CLI JSON
contract. No memory logic lives in the adapter.

## What it wires (opencode 1.18.35)

| Boundary | Mechanism | Action |
|---|---|---|
| session start | bus event `session.created` | prime the warm brief (session title as query, tier `always`, 300-token budget) |
| injection | `experimental.chat.system.transform` | append the cached brief to the system prompt |
| pre-compact | `experimental.session.compacting` | `checkpoint` task state before the summary destroys it |
| stop | bus event `session.idle` | `checkpoint` task state |

Every handler is fail-open: errors go to
`~/.local/share/wisdom/opencode-adapter.log` and the session continues.

## Install (what was done on 2026-12-23)

1. CLI: `python3 -m pip install --user -e /home/rajat/agentic-wisdom`
   (puts `wisdom` in `~/.local/bin`).
2. Plugin: this file copied to
   `~/.config/opencode/plugins/wisdom-opencode.ts` - opencode auto-loads the
   `./plugins` directory (already listed in `opencode.json`), so **no config
   edit was needed**.
3. Activate per project: `wisdom init --project <dir>`. The plugin does
   nothing in projects without a `.wisdom/` directory.

## Remove

Delete `~/.config/opencode/plugins/wisdom-opencode.ts`; optionally remove the
`.wisdom/` directories. Nothing else was changed.

## Configuration

- `WISDOM_CLI` - CLI path (default `wisdom`)
- `WISDOM_TIMEOUT_MS` - per-call timeout (default 2000)

## Known limits

- Subagent handoff is not wired yet (the spawn mechanism is unverified).
- Tool-output capture is not wired yet.
- The brief is primed from the session title; a session with an empty title
  gets no brief.
