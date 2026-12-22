# kodand revamp via agent feedback

**Status:** design note, 2026-12-22. Written from an agent's perspective after a long multi-session engineering project, as feedback for kodand's direction. It is not a kodand benchmark result, and it is labelled where it is opinion rather than measurement. (Filename uses "Feedback"; the request spelled it "Feedack".)

## The root

Memory is not storage. Memory is the subset of the past that a later agent is allowed to rely on when deciding. That reframing turns a memory system into an **authorization system for beliefs**: who may write, what may be relied on, and how it is revoked.

Most memory products are built as storage, which is why they fail exactly when memory matters: when two agents disagree, when a fact goes stale, or when something poisoned gets remembered.

## Five layers

Each layer is derived from the one below it; the index is never the source of truth.

- **L0 working context** - the session window. Ephemeral, expensive, private.
- **L1 task state** - a small canonical state: current task, decisions, next move, open questions.
- **L2 artifact store** - exact, versioned, content-addressed: specs, diffs, receipts, commits. Never summarized.
- **L3 episodic log** - append-only events: what happened, in order, immutable.
- **L4 retrieval index** - derived from L1-L3, rebuildable. If it disagrees with the artifacts, the artifacts win.

## The ten requirements agents actually need

1. **An exactness boundary.** Numbers, hashes, schemas and diffs stay exact. Summaries are for narrative only. A summary that rewrites an exact fact creates a confident wrong memory.
2. **Provenance and freshness on every retrieval.** Not just text, but who wrote it, when, from what evidence, and whether it is still current. Similarity is not truth.
3. **One owner per fact, or an explicit conflict rule.** Concurrent writers with last-write-wins turn memory into rumour.
4. **Scoped by default, shared by protocol.** Private scratch per session; sharing through explicit handoff artifacts, not a common folder.
5. **Trust levels.** Untrusted input is data, never memory. Persisting a prompt-injected string is memory poisoning: it outlives the session and steers every future decision.
6. **Write-ahead and checkpoint.** Record the decision before acting, update after. A crash should cost minutes, never state.
7. **Portability and offline verifiability.** Plain formats, exportable, checkable without the vendor.
8. **Forgetting.** TTL, retention, erasure. Memory that never forgets becomes stale, legally hazardous and easier to poison.
9. **Concurrency safety.** Atomic writes, one writer per record, no interleaved appends.
10. **Human auditability.** Readable files as truth; embeddings only as a derived index.

## Multi-agent specifics

- **Handoffs beat transcripts.** A handoff artifact (task, state, decisions, evidence, next move, open questions) is smaller and more reliable than replaying a conversation.
- **Shared memory is a service with ownership, not a shared scratchpad.** Reads are cheap; writes carry identity, scope and a merge rule.
- **Isolation is the default.** A subagent should inherit the brief and the files, not the parent's whole context.
- **The parent keeps the index.** Someone must own the consolidated state, or nothing is consolidated.

## What kodand already gets right

- Local, customer-owned SQLite: the memory is not held by a vendor.
- Project scoping: no cross-project contamination.
- Artifact-aware provenance and write-time lifecycle for updated facts: the right raw material for requirements 2 and 3.
- Safety gates in the box.
- CPU rerank and cache-aware context assembly: memory economics, not just memory storage.
- Works offline.

## What I would change, in priority order

- **P1. Make retrieval return provenance, freshness and confidence, not just ranked text.** Even if the data exists internally, it has to be in the payload an agent sees, or the agent cannot tell a current fact from a stale one.
- **P2. Add trust levels to memory items.** Never promote untrusted content into instruction-like memory. This is the poison channel.
- **P3. Make ownership and conflict explicit.** Session-scoped writers, or a merge protocol. No silent last-write-wins on a shared fact.
- **P4. Make expiry and erasure first-class.** TTL per item, retention policy, and an erasure path that does not destroy provenance of everything else.
- **P5. Add a handoff primitive.** Task, state, decisions, evidence, next move. Distinct from raw memory; this is what multi-agent sessions actually need.
- **P6. Keep exact artifacts by reference.** Do not summarize them into the store.
- **P7. Concurrency safety.** Locks or atomic writes per record.
- **P8. Human-auditable export plus a rebuildable index.**
- **P9. Measure what matters:** stale-fact rate, poisoned-memory rejection, retrieval precision at k, tokens saved, handoff success rate.
- **P10. Keep the adapter surface thin.** One shell-out contract beats fifteen bespoke integrations.

## What not to build

A vector-only store. A shared mutable scratchpad across agents. Vendor-hosted opaque memory. Memory with no expiry. Summaries as the primary record.

## Open questions

- What is the unit of memory: fact, event, decision or artifact?
- How do you prove a memory item is still true? Re-verify, TTL, or a link to its source?
- Is the CPU rerank worth its checkpoint and resident memory for ordinary sessions, versus plain FTS with a kill switch?
- Should multiple agents share one database or exchange via a merge protocol?
- What is the smallest handoff artifact that survives a context boundary?

## Closing

The revamp that matters is not more storage features. It is turning kodand from a store that agents query into an **authority plane for beliefs**: scoped writes, provenance, expiry, verifiability and a handoff protocol. That is the same shift agentid makes for actions, applied to what agents remember.

---

## Round 2 (2026-12-22): MCP as precedent, a memory protocol, and the storage model

### What MCP teaches

MCP factored N×M integrations into N+M by copying the Language Server Protocol's shape: JSON-RPC 2.0, capability negotiation at `initialize`, tools/resources/prompts, stdio and HTTP transports, an open spec with SDKs. The transferable lesson is not the message format. It is that a protocol wins when it is small, boring, open and solves an integration explosion. (Its governance in 2026 is not verified here.)

### Should an agent have its own protocol and database?

A protocol, yes. A database it *owns*, no: memory belongs to the principal or the project. The interface an agent needs is five operations: `checkpoint`, `recall` (with provenance, freshness and trust), `handoff`, `commit`, `forget`. MCP can be the transport, but memory needs transactional and versioning semantics a generic tool call does not express, so the memory protocol sits above it.

### The storage model for a stateless agent

The binding constraint is not disk. It is the context window: a small, fast, expensive working set over an unbounded store. That is demand paging. So:

- the primary record is an immutable append-only log of events/datoms, not mutable rows;
- the log is **bitemporal** (valid time vs transaction time), because memory is revision, not overwrite;
- indexes (full-text, vector, entity graph) are derived and rebuildable; if an index and the log disagree, the log wins;
- the hot path is context assembly: rank, dedupe, compress and evict into a token budget, so the central data structure is the cache, not the tree;
- erasure is a first-class operation over the log (redaction or crypto-shredding that keeps the chain verifiable);
- concurrent agent writes need merge semantics: CRDTs for additive facts, ownership plus locks for state.

Concrete shape: immutable datoms (EAVT plus both time axes), content-addressed blobs for artifacts, materialised views for retrieval, and a paging policy over context. That is genuinely different from a B-tree (mutable pages, in-place updates) and an LSM (mutable key-value plus compaction): it is a **belief log with derived views**.

### Settling the open questions

Do not argue them; measure them. Pre-register the falsifier before each experiment, use this project's real workload, change one variable at a time, and keep negative results in this file.

| Question | Cheapest decisive test | Kill signal |
|---|---|---|
| Unit of memory: fact, event, decision or artifact | Classify the retrievals that actually changed a decision in real sessions; build `event` as the primitive and the rest as views | Most value comes from artifact recall: the taxonomy is overbuilt |
| Is a remembered fact still true? | Replay a project where facts changed; measure stale-return rate under TTL vs re-verify-on-read vs source-link check | Source checks are unavailable offline and TTL cannot be shown to bound staleness |
| Is the CPU rerank worth it? | A/B on real queries at a fixed budget: precision@k, downstream task success, tokens saved, against the checkpoint and resident-memory cost | No downstream gain over plain FTS with the kill switch |
| Shared DB or merge protocol? | Two agents edit overlapping facts concurrently; count lost updates | A single DB with locks loses nothing for a co-located team |
| Smallest handoff artifact? | Blank-slate test: a fresh agent attempts the task from the artifact alone; measure completion, questions asked, tokens | The fresh agent needs the transcript anyway |

### Ontologies: a derived view, not the store

I do not have reliable knowledge of a specific NVIDIA "Open Ontology" product and will not pretend otherwise. If you mean the OpenUSD family, the transferable idea there is composition: layered, non-destructive opinions over a base. The general case:

**Good for:** typed memory (exact queries and joins), a shared vocabulary for multi-agent interop and human audit, write-time validation, and deriving implied facts.

**Bad as the primary store:** ontologies drift from reality; open-world agent data does not fit clean taxonomies; extraction and grounding are the hard part and their errors compound; reasoning is expensive; the vocabulary is a political choice; and "what is relevant right now" is not a relational query. A poisoned ontology is also persistent prompt injection.

**Recommendation:** keep a small, versioned core schema (agent, session, task, decision, artifact, fact, source, supersedes) projected as a derived view over the bitemporal log. Larger ontologies can be layered on and discarded without touching truth. This helps exactness, provenance, ownership and handoff. It does not solve the context-paging problem, which is the core constraint.

### Decision (2026-12-22)

Revisit this in a separate session, then design the database protocol for the agent on top of this note: the five operations (`checkpoint`, `recall`, `handoff`, `commit`, `forget`), the bitemporal append-only belief log, and demand paging into the context window. Keep ontologies as a derived, versioned core schema, never the store. Honest limit: NVIDIA's "Open Ontology" could not be verified here, so the ontology reasoning above is general, with the OpenUSD reading labelled as a guess.
