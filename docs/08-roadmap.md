# 08 - Roadmap: big ambition, gated rungs

Rule: ambition sets direction; evidence sets pace. Every rung has a gate
(evidence needed to climb) and a kill signal (evidence to stop or pivot).
No rung is skipped because the vision is exciting.

## R0 - Name the category and prove the loop (now, ~1-2 weeks)

Artifacts:
- `docs/09-protocol-spec.md` v0.1, written to be publishable: datom schema
  (both time axes, trust, provenance), five ops with inputs/outputs, trust
  taxonomy by channel, paging budget policy, expiry/erasure, harness profile.
- Eval definitions: the wisdom-bench metric list with exact procedures.
- Reference slice: Python over SQLite, opencode hooks only (session-start
  brief, pre-compact checkpoint, stop checkpoint, subagent handoff).
- Dogfood log in one real repo.

Gate: after one week, removing the memory plane measurably hurts (the
agent's work needs re-discovery, or a boundary loss is recovered from the
log). Kill signal: no decision-relevant difference; the hooks do not fire
reliably; the brief is ignored.

## R1 - Portability is real (~2-6 weeks)

Artifacts:
- Second harness adapter (Claude Code or Codex).
- Export/import (JSONL) with a fidelity test: a project moves between
  harnesses losing nothing that mattered.
- Merge/conflict rules tested with two concurrent sessions.

Gate: cross-harness reuse observed at least once in your own work; lost
updates = 0 under concurrent edits. Kill signal: nobody ever reads memory
written by another harness.

## R2 - Public evidence and the eval standard (~1-3 months)

Artifacts:
- wisdom-bench: reproducible suite (public memory datasets + scripted
  boundary replays + the injection corpus) reporting stale-return rate,
  poison rejection, handoff success, decision changes per 100 tokens, lost
  updates, portability fidelity - against a plain-FTS baseline.
- Numbers published, negative results kept.
- Rust core port if (and only if) a trigger fires: hook latency or
  single-binary distribution becomes binding.

Gate: the reference implementation beats the baseline on the metrics that
matter without losing on recall quality. Kill signal: the baseline is as
good; the metrics do not discriminate.

## R3 - The standard (~3-6 months)

Artifacts:
- Open-source launch: spec repo, conformance suite, reference implementation,
  adapters, docs.
- Two independent implementers (internal or external) passing conformance.
- Vocabulary adopted in public discussions.

Gate: at least one implementation not written by us, and the eval standard
cited by someone who did not build it. Kill signal: harness vendors ship
portable audited belief export themselves and no one needs the protocol.

## R4 - Enterprise and scale (only after R3)

Team memory with ownership, compliance (retention, erasure, audit reports),
opt-in sync, and the commercial surface. Never before the standard
position exists.

## What each rung refuses

- R0 refuses: UI, daemons, reranker, benchmark scoreboard.
- R1 refuses: more harnesses before portability is proven.
- R2 refuses: optimizing public scores over decision-relevant metrics.
- R3 refuses: closed formats, data-hostage business model.
- R4 refuses: enterprise scope before the open standard exists.

## Language plan across the rungs

Protocol is language-neutral from R0. Reference slice: Python (R0-R2).
Rust core: at the R2 trigger. Python stays for the intelligence layer and
evals; TypeScript only for harness adapters. The spec, not the language, is
the durable artifact.
