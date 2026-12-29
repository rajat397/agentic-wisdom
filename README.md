# agentic-wisdom

> **The authority plane for agent beliefs** - portable, auditable memory for AI
> agents that learns from outcomes, across sessions, agents, harnesses and teams.

An open **protocol**, a **reference implementation**, and an **eval standard**
for what an agent may rely on: a bitemporal belief log with provenance,
trust, expiry and revocation; five operations; and a public way to measure
memory by the decisions it improves, not the text it stores.

Local-first (SQLite, plain files, no network on the recall path) ·
harness-neutral · Apache-2.0.

## Why

An LLM is stateless: an agent knows only what is in its window, and every
window ends. Harnesses now ship good per-session memory (instruction files,
skills, compaction, subagents) - but none can be the neutral authority over
memory: they are per-vendor and not portable by design. And memory without
authority is a liability: stale facts, poisoned input, lost updates, no audit.

wisdom is the layer that survives the boundaries - what was believed, on whose
authority, until when, and how it was taken back - owned by the principal, not
the harness.

## The five operations

```
checkpoint   save what happened at a boundary
recall       page the most decision-relevant beliefs into context
handoff      move authority to a fresh agent without the transcript
commit       promote, correct or resolve what earned trust
forget       expire, redact, and prove erasure
```

## Status (honest)

Working reference implementation: the five ops over an append-only
bitemporal SQLite log (encrypted at rest), trust by channel, budgeted
paging, conflict detection, as-of queries, signed cursors, portability
export/import with offline verification, MCP stdio server, opencode and
Claude Code hook adapters, MCP registry manifest (`server.json`), and
1027 tests. Public repo and Pages live; wheel builds with schemas,
profiles, and adapters inside — publication (PyPI/MCP registry) is
pending per-channel consent (WP12 prep landed).

## Start here

| Doc | What it holds |
|---|---|
| [docs/19-ideal-state-readme.md](docs/19-ideal-state-readme.md) | The README of the achieved state - the north star |
| [docs/18-product-definition.md](docs/18-product-definition.md) | The deepest-root product definition |
| [docs/15-agentic-world-thesis.md](docs/15-agentic-world-thesis.md) | The first-principles vision of the agentic trajectory |
| [docs/20-real-world-value.md](docs/20-real-world-value.md) | What it is actually worth, per entity, with labelled estimates |
| [docs/09-protocol-spec.md](docs/09-protocol-spec.md) | Protocol spec v0.1 (2.4k lines, 83 conformance tests) |
| [docs/16-trajectory-evidence.md](docs/16-trajectory-evidence.md) | 2026 evidence for or against each thesis claim |
| [docs/17-funding-and-bets.md](docs/17-funding-and-bets.md) | Funding, revenue and where the capital is |
| [docs/11-gap-map.md](docs/11-gap-map.md) | Nine gaps nobody owns, and the conversations to join |

Full index of the design record:

| Doc | What it holds |
|---|---|
| [docs/01-constraints-and-derivation.md](docs/01-constraints-and-derivation.md) | Irreducible constraints and the minimal architecture they force |
| [docs/02-harness-boundaries.md](docs/02-harness-boundaries.md) | Harness memory hierarchy and boundary events |
| [docs/03-wisdom-model.md](docs/03-wisdom-model.md) | Truth log, trust, ladder, paging, concurrency, forgetting |
| [docs/04-evidence-from-kodand.md](docs/04-evidence-from-kodand.md) | Measured state of the predecessor |
| [docs/05-open-questions.md](docs/05-open-questions.md) | Pre-registered questions with kill signals |
| [docs/06-decisions.md](docs/06-decisions.md) | Decision log |
| [docs/07-product-thesis.md](docs/07-product-thesis.md) | The category attempt |
| [docs/08-roadmap.md](docs/08-roadmap.md) | Gated rungs R0-R4 |
| [docs/10-landscape-research.md](docs/10-landscape-research.md) | Prior art, protocols, benchmarks |
| [docs/12-spec-adversarial-review.md](docs/12-spec-adversarial-review.md) | Adversarial review of the spec |
| [docs/13-R0-slice-plan.md](docs/13-R0-slice-plan.md) | The slice plan |
| [docs/14-distribution-and-adoption.md](docs/14-distribution-and-adoption.md) | Channels and the 90-day sequence |
| [docs/21-adapter-surfaces.md](docs/21-adapter-surfaces.md) | Verified hook surfaces for Claude Code, Codex and opencode |
| [docs/22-eval-auditor-requirements.md](docs/22-eval-auditor-requirements.md) | Requirements for the independent eval auditor agent |
| [docs/PROGRAM-STATE.md](docs/PROGRAM-STATE.md) | Durable state checkpoint |

## Try the slice

```bash
python3 -m pip install --user -e .
wisdom init --project <your-repo>
wisdom checkpoint --project <your-repo> --session <id> --json < request.json
wisdom recall    --project <your-repo> --session <id> --json < query.json
wisdom measure   --project <your-repo>
wisdom ingest    --project <your-repo>          # backfill from opencode.db
```

The opencode adapter lives in `adapters/opencode/` and activates only in
projects with a `.wisdom/` directory.

## The line it hangs on

**If your agent's memory cannot leave the harness, it was never yours.**
