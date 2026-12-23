# 19 - The ideal-state README (north-star artifact)

This is the README of the achieved state - written as if the best case has
happened exactly as designed. It is a vision artifact, not a description of
the current repo (which is pre-code). Kept in the repo so every future
session knows what it is building toward, and so drift is visible.

---

# wisdom

> **The authority plane for agent beliefs.** Portable, auditable memory that
> learns from outcomes - across sessions, agents, harnesses and teams.

`wisdom` is the open protocol and reference implementation for what an AI
agent is allowed to rely on: a bitemporal belief log with provenance, trust,
expiry and revocation; five operations; and a public eval standard that
measures memory by the decisions it improves, not the text it stores.

Apache-2.0 · local-first · harness-neutral · conformance-tested

```
checkpoint   save what happened at a boundary
recall       page the most decision-relevant beliefs into context
handoff      move authority to a fresh agent without the transcript
commit       promote, correct or resolve what earned trust
forget       expire, redact, and prove erasure
```

## Why

An LLM is a stateless function. An agent knows only what is in its window,
and every window ends. Harnesses are now excellent at the ephemeral loop -
compaction, skills, subagents - but none of them can be the neutral authority
over memory: they are per-session, per-vendor and not portable by design.

wisdom is the layer that survives the boundaries: what was believed, on whose
authority, until when, and how it was taken back - owned by the principal,
not the harness.

## Install

```bash
wisdom init                      # one command, one hidden directory, reversible
wisdom adapter install opencode  # or claude-code, codex, cursor, gemini-cli
wisdom measure                   # the numbers for your own project
```

The adapter rides lifecycle events (session start, prompt, pre-compact,
stop, subagent spawn, tool output). No workflow changes, no prompts to
remember, no daemons to babysit. If it cannot help, it gets out of the way.

## How people use it

**Developers.** The morning brief carries yesterday's decisions, the failing
test and your corrections, so work starts in the first minute. Switch
harnesses and keep the mind, not just the files. A fixed mistake stays fixed.
*(Buys: 10-20 fewer orientation minutes per day and fewer regressions [est].)*

**Agents and subagents.** A six-field handoff in ~1.5k tokens instead of a
50k-token transcript; untrusted tool output quoted as data, never promoted.
*(Buys: ~90% fewer tokens per spawn and no contradictory edits [est].)*

**Startups.** Embed the protocol instead of building memory: conformance
badge, wisdom-bench numbers, and the security review already answered -
"local, exportable, erasable with a receipt". *(Buys: 2-6 engineer-months and
a shorter enterprise sales cycle [est].)*

**Companies and teams.** One authority-bearing log per project: support
continuity across channels, parallel agents without lost updates,
postmortems that stay useful at 3am, onboarding on day one, audit prep as a
query instead of a scramble.

**Enterprises and regulated industries.** Air-gapped, offline-verified,
with retention classes, legal holds, crypto-shredding and erasure receipts.
*(Buys: agent deployments that stop being blocked by "we cannot explain what
it knew".)*

Long version with the arithmetic: [20-real-world-value.md](20-real-world-value.md).

## The eval standard

Memory quality is reported the same way by everyone:

| Metric | What it answers |
|---|---|
| decision-change rate | did delivered memory change the next action? |
| repeated-mistake rate | did a corrected belief come back? |
| stale-return rate | was an outdated fact delivered as current? |
| poison rejection | was injected content ever promoted? |
| handoff success | did a fresh agent finish from the brief alone? |
| tokens per outcome | what did the memory cost for the result? |
| lost updates | did concurrent writers lose a fact? |
| portability fidelity | did memory survive a harness move intact? |

wisdom-bench runs on public corpora, scripted boundary replays and your own
dogfood logs, against a plain-FTS baseline. Negative results are published
with the positive ones.

## The protocol

- **Truth**: append-only bitemporal datoms (`valid_time`, `tx_time`), with
  derived, rebuildable indexes. The log wins over every index.
- **Trust by channel**: user > system > assistant > tool output; untrusted is
  data forever.
- **The ladder**: observation -> belief -> wisdom, promoted by evidence and
  demoted by contradiction.
- **Ownership**: one writer per log plus leases; explicit conflicts, never
  silent last-write-wins.
- **Erasure**: redaction tombstones plus crypto-shredding, verifiable.

Spec: `docs/09-protocol-spec.md` · Conformance: `wisdom-compatible` suite ·
Ecosystem: adapters, implementations and corpus packs in `awesome-wisdom`.

## The project

Started from the observation that harness memory is a convenience and
principal-owned memory is a right. Open protocol, open implementation, open
eval; the paid surface, where it exists, is compliance and managed audit -
never your data.

Contributions: adapters, conformance cases, corpus packs, docs, and honest
negative results. See `CONTRIBUTING.md` and `docs/PROGRAM-STATE.md`.

**If your agent's memory cannot leave the harness, it was never yours.**
