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
| subagent spawn | `tool.execute.before` (task tool) | background brief into the subagent prompt |
| tool output | `tool.execute.after` | checkpoint the observation as untrusted data |

Every handler is fail-open: errors go to
`~/.local/share/wisdom/opencode-adapter.log` and the session continues.

## Install (one command)

```bash
python3 -m pip install --user -e <checkout> # not yet on PyPI (publication pending consent)
wisdom adapter install opencode             # -> ~/.config/opencode/plugins/wisdom-opencode.ts
wisdom init --project <your-repo>           # activates the plugin for that project
```

Once published, the first line becomes `python3 -m pip install --user wisdom`.

opencode auto-loads `~/.config/opencode/plugins/`, so **no config edit is
needed**. The plugin does nothing in projects without a `.wisdom/`
directory. Install refuses to overwrite a differing file or a symlink
unless `--force` is passed; it works from an installed wheel, not only
from a checkout.

## Remove (one command, reversible)

```bash
wisdom adapter remove opencode              # deletes the plugin file only
rm -rf <your-repo>/.wisdom                  # optional: the project's log
```

Remove likewise refuses a differing file or a symlink without `--force`,
never deletes a symlink's target, and is a no-op (`removed: false`) when
nothing is installed. It leaves the now-empty `plugins/` directory
behind. Nothing else was changed.

## Configuration

- `WISDOM_CLI` - CLI path (default `wisdom`)
- `WISDOM_TIMEOUT_MS` - per-call timeout (default 2000)

## Known limits

- The brief is primed from the session title; a session with an empty title
  gets no primed brief (lazy prime on first message covers resumed
  sessions).
- Tests install/copy this plugin but never execute it against a live
  opencode process; runtime wiring is verified by manual/demo runs, not
  by CI. Do not cite the install tests as harness-level evidence.
