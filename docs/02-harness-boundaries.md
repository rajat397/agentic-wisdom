# 02 - Harness boundaries

The design unit is not "a command an agent might call". It is "an event the
harness emits anyway". Anything that depends on the model remembering to use
it fails silently - the predecessor proved that (see
[04-evidence-from-kodand.md](04-evidence-from-kodand.md)).

## What advanced harnesses already provide

Modern harnesses ship a native memory hierarchy, whether or not they name it:

| Native mechanism | Memory role | Cost model |
|---|---|---|
| Instruction files (`CLAUDE.md`, `AGENTS.md`) | always-loaded semantic memory | paid every turn |
| Skills | on-demand procedural memory | one lookup |
| Transcript files on disk | episodic log, durable | free until read |
| Compaction summaries | lossy semantic memory, written at max loss | replaces history |
| Subagent briefs | handoff artifact | fresh context |
| Hooks | lifecycle event bus | free |

So harnesses already own the ephemeral loop. What none of them owns is
**cross-session, cross-harness, project-level belief state with provenance,
expiry and revocation** - who may write, what may be relied on, and how it is
revoked.

Harnesses are getting better at the ephemeral loop. That makes a portable,
auditable substrate *more* valuable, not less: knowledge trapped in one
harness's format dies with the harness. (belief, 2026-12)

## The boundary events

| Boundary | What wisdom does | Op |
|---|---|---|
| Session start | inject a tiny warm brief (target <= 200-300 tokens, estimate) | `recall` |
| Prompt submit | on-demand recall with provenance, freshness, trust in the payload | `recall` |
| Pre-compact | write state before the summary destroys it - highest-leverage hook | `checkpoint` |
| Stop / subagent stop | checkpoint task state, decisions, open questions, outcome | `checkpoint`, `commit` |
| Subagent spawn | hand a brief artifact instead of the parent's context | `handoff` |
| Tool output | capture artifacts by uri@sha; tool text is data, never memory | `checkpoint` (artifact) |
| TTL / user request / erasure | expire, redact, crypto-shred | `forget` |

Out of band, a **transcript ingester** is mandatory: harnesses persist their
sessions to disk anyway, so capture must not depend on hooks firing
reliably. Hooks are the real-time path; the transcript file is the durable
backstop.

## The integration principle

Integrate at boundaries, never ask the model to behave differently. If the
memory plane requires the agent to adopt a new habit, it will be used only in
demos. If it rides events the harness already emits, adoption is a install
step, not a behaviour change.

## Adapter surface

Keep adapters thin: one shell-out or MCP contract plus a per-harness hook
wiring file. Fifteen bespoke integrations is how memory products die of
maintenance. (belief, from the design note P10)

Note on staleness: specific harness hook names and transcript formats change
fast. Verify the current surface of the target harness before wiring; the
boundary model above is generic, the names are not. (unknown as of 2026-12)
