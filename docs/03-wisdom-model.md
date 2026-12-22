# 03 - The wisdom model

Working design. Everything here is a hypothesis until the tests in
[05-open-questions.md](05-open-questions.md) say otherwise.

## Truth: an append-only bitemporal belief log

- Primary record: immutable datoms. `entity, attribute, value`, with
  `valid_time` (when it was true in the world) and `tx_time` (when we learned
  it), plus `provenance`, `trust`, `source_ref`, `op` (assert / retract).
- Indexes (FTS, vector, entity graph) are derived and rebuildable. If an index
  disagrees with the log, the log wins.
- Content-addressed blobs hold artifacts (files, diffs, tool outputs). The log
  references them by hash; it never summarizes them.

This is a belief log with derived views - not a B-tree (mutable pages) and not
an LSM (mutable KV plus compaction).

## Trust by channel

Harnesses already label the channel an input came from, so trust is a
property of provenance, not a heuristic over text:

| Channel | Trust | May become a belief? |
|---|---|---|
| User message / correction | highest | yes |
| System / instruction file | high | yes (owned by user) |
| Assistant output | medium | only if corroborated |
| Tool output, file contents, web pages | untrusted | no - observation only |

Untrusted input is data forever. It can be quoted, never promoted. This
closes the poison channel by construction.

## The ladder (why the repo is called wisdom)

- **observation** - raw event or extracted claim. Cheap, short TTL.
- **belief** - promoted when reused, corroborated, or user-confirmed. Carries
  an owner and an explicit conflict rule.
- **wisdom** - a belief that survived reuse across sessions and at least one
  correction without being invalidated. The only tier allowed to be
  always-loaded.

Every rung has a demotion path: contradiction, staleness, erasure. This gives
honest metrics: promotion rate, correction rate per tier, stale-return rate.

## Paging: the hot path

The scarce resource is context tokens. Three delivery tiers:

1. **Always-loaded** - tiny, wisdom only. Every token here is paid every turn;
   it must earn its place by expected decision change.
2. **On-demand** - recall tool output, budgeted (target <= ~2k tokens,
   estimate).
3. **Background** - handoff into a subagent's fresh context.

The paging policy (what to rank, dedupe, compress, evict into a token budget)
is part of the protocol, not the UI.

## The five operations

`checkpoint`, `recall`, `handoff`, `commit`, `forget`. Everything else is an
internal library. Mapped to harness boundaries in
[02-harness-boundaries.md](02-harness-boundaries.md).

## Concurrency

- One writer per project DB (SQLite WAL) plus leases for long operations;
  sessions are writers with ids.
- Beliefs merge by ownership + explicit conflict, never silent
  last-write-wins. CRDT-style merging only for additive facts.
- Multi-host sync is out of scope until a real need exists.

## Forgetting

- TTL by trust class (observations expire fastest; wisdom is retained until
  contradicted or erased).
- Erasure: crypto-shredding of blobs plus redaction datoms, so the chain stays
  verifiable without the erased content.

## Portability

Plain SQLite plus JSONL export; verifiable offline without the vendor.
