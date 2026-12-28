# 09 - The wisdom protocol

**A specification for agent memory authority: beliefs, provenance, trust, paging, revocation.**

| | |
|---|---|
| Document | `docs/09-protocol-spec.md` |
| Version | 0.1 (draft for review) |
| Status | Publishable draft. Conformance suite not yet implemented. No code exists in this repo. |
| Date | 2026-12-23 |
| Editors | agentic-wisdom project |
| Normative language | RFC 2119 / RFC 8174 keywords |
| Companion docs | [01](01-constraints-and-derivation.md) [02](02-harness-boundaries.md) [03](03-wisdom-model.md) [04](04-evidence-from-kodand.md) [05](05-open-questions.md) [06](06-decisions.md) [07](07-product-thesis.md) [08](08-roadmap.md) [10](10-landscape-research.md) [reference note](reference/kodand-agent-feedback.md) |

## How to read this document

**Evidence labels.** Every empirical or numeric claim carries one of:

- **[measured]** - observed, with the method and the artifact that produced it. At v0.1: predecessor facts from [04-evidence-from-kodand.md](04-evidence-from-kodand.md), and harness surfaces verified locally as recorded in [10-landscape-research.md](10-landscape-research.md) §A (docs/10 grades its own confidence: high = primary source read).
- **[documented]** - reported from a cited source without local re-measurement; used for landscape and prior-art facts from docs/10 §C-§E.
- **[assumed]** - a chosen default or estimate with no measurement behind it. Every assumed number has an owner and a trigger that would replace it.
- **[hypothesis]** - a falsifiable claim this protocol bets on, tied to an open question in §17.

Unlabelled prose is either a normative requirement or design rationale - never an
empirical claim. No benchmark number appears in this document unless it is
[measured] and cited.

**Normative scope.** Sections 6-17 are normative (including the metric definitions
in §16 and the open-decision defaults in §17). Sections 1-5 and 18-25 are the design
record (informative for implementers, binding for this project's decisions).
Appendices are normative only where explicitly stated. Each MUST has a conformance
test ID in §15.

**Degree of constraint** (what was actually available to choose):

- *Inherited constraints* (decided in [06-decisions.md](06-decisions.md), not re-opened here): integration rides harness boundary events (D2); the truth model is an append-only bitemporal datom log with derived indexes (D3); trust is a property of the channel of origin (D4); exactly five public operations (D5); local-first and offline (docs/01 constraint 7); language-neutral (D6).
- *Greenfield*: datom encoding, the wire schemas, trust constants, paging weights, TTLs, error registry, profile format, conformance list, benchmark procedures.

---

# Part I - Framing

## 1. Context and constraint

An agent is a stateless runtime. It wakes with a finite context window, works,
and is destroyed - by compaction, subagent spawn, session end, or a switch to
another harness. Anything that must survive has to be externalized. The context
window is small, fast and expensive relative to the store; memory is therefore a
demand-paging problem, not a storage problem. Facts change, inputs are untrusted,
many writers act at once, and some payloads (numbers, hashes, schemas, diffs) must
stay exact. These constraints are irreducible for this context and are derived in
[01-constraints-and-derivation.md](01-constraints-and-derivation.md).

The predecessor system proved the failure mode: [measured] **69 memories across six
real projects, only 7 events with `provenance='user'`**, read from six `bridge.db`
files ([04-evidence-from-kodand.md](04-evidence-from-kodand.md)). Adoption - not
storage, not retrieval quality - was the binding constraint [hypothesis, Q8; D2].
Memory that requires the agent to remember to use it is not memory; it is a demo.

### Customer experience (working backwards)

**Heading.** *Agent memory that tells you what it is allowed to believe.*

**Customer.** Two segments, in order of need: (1) developers running coding agents
across sessions and harnesses who lose context at every boundary; (2) teams and
auditors who must answer "what did the agent rely on, when, from where, and was it
ever retracted?" The exact first segment for R0 is the single developer on
opencode in one repo [assumed from 08-roadmap.md R0].

**Problem.** Today's memory is undifferentiated text. A recalled paragraph may be
current, stale, poisoned by a web page, or written by a different agent with a
different owner - and the agent cannot tell. Each harness's memory dies with the
harness. Nothing is retractable.

**Solution.** A harness-neutral memory plane: five operations over a bitemporal
belief log, with trust attached to the channel of origin, a paging policy that
buys context tokens with expected decision change, and revocation as a first-class
operation. Every retrieved item carries provenance, freshness and trust; every
delivered item carries whether the agent *may rely* on it.

**Differentiation.** Not another store: the authority layer for beliefs. Harness
vendors cannot be neutral between competing agents and do not want to be
[hypothesis, docs/07]. The protocol, conformance suite and eval standard are the
durable artifacts; features are assumed copied within a year [assumed, docs/07].
Prior art and the concrete delta: §21.1.

**Getting started** (target UX; nothing shipped yet):

```sh
wisdom init --project .                    # create the project log
wisdom profile install opencode           # wire boundary hooks + transcript ingester
opencode                                  # session starts with a <=300-token brief
wisdom recall --project . --session S --json < recall.json   # asks: why SQLite over a server DB?
wisdom export --project . --out export/ && wisdom verify export/
```

Requests are JSON documents (§14.3-§14.4) on stdin; `recall.json` is the §14.4
`recall` request. The MCP tools take the same documents.

## 2. Goals and non-goals

**Goals (G):**

- G1. A language-neutral protocol any harness or implementation can adopt: five operations, one datom model, one trust taxonomy, one paging policy.
- G2. Conformance-testable: every MUST maps to a numbered test (§15).
- G3. Integration at events the harness already emits; no required model behavior change.
- G4. Authority on every retrieval: provenance, freshness, trust, rung, conflict state, and a may-rely verdict.
- G5. Poison-resistant by construction: untrusted content is data forever, quotable, never promotable.
- G6. Revision, not overwrite: bitemporal history, retraction, redaction, erasure that keeps the chain verifiable.
- G7. Portability: export/import with measurable fidelity; offline verification without the vendor.
- G8. A public measurement standard (wisdom-bench, §16) so "better memory" is a decidable claim.

**Non-goals (plausible goals consciously rejected):**

- N1. Being a vector database or a search product. Similarity is a derived view, not truth (docs/01 constraint 10).
- N2. A UI, daemon or desktop app in R0-R2. Costly components must earn their place against a measured bottleneck (docs/06 R3).
- N3. Multi-host replication / CRDT sync at v0.1. One log per project; export/import is the portability path until a real need is measured (Q4, docs/03).
- N4. A reranker or ML scorer as a required component. Plain FTS is the v0.1 default; a scorer must beat it on downstream metrics (Q3).
- N5. Storing transcripts or chain-of-thought as memory. The transcript is an *input* to the ingester, never the authority.
- N6. Changing model behavior or requiring new agent habits. If it needs a habit, it fails (docs/02).
- N7. A general human knowledge base / note-taking app.
- N8. Encryption-as-a-product or a hosted service in v0.1. Encryption exists for erasure (§11), not as a selling point.
- N9. Ontology-as-store. A small versioned core schema is a derived view; larger ontologies may layer and be discarded (reference note).

## 3. Requirements

### 3.1 Functional catalog by actor (exhaustive; wedge = R0 scope)

**Actor A: Harness adapter** (thin integration, one per harness)

- A1. Declare a harness profile: boundaries, capabilities, channel map, transcript path, tokenizer, budgets (§13). [wedge]
- A2. On session start, inject the always-loaded brief via `recall` (tier `always`). [wedge]
- A3. On prompt submit, offer on-demand `recall` with a caller-set budget. [wedge]
- A4. On pre-compact, `checkpoint` the state the summary would destroy. [wedge]
- A5. On stop/subagent stop, `checkpoint` task state and propose `commit` candidates. [wedge]
- A6. On subagent spawn, produce a `handoff` artifact instead of copying the parent context. [wedge]
- A7. On tool output, capture exact artifacts by `uri@sha256`; tool text is data (untrusted), never memory. [wedge]
- A8. On TTL tick / user request / erasure order, call `forget`.
- A9. Ingest the harness transcript out of band as the durable backstop when hooks do not fire. [wedge]
- A10. Bound every call by a deadline; on timeout or error, log and let the session continue (availability), never continue with a half-applied trust decision.
- A11. Never claim a trust level higher than the channel the boundary event carries.

**Actor B: The agent (model)**

- B1. Receive the brief at session start; treat it as authority-bearing only where `may_rely` is true.
- B2. Call `recall` with a budget when it needs the past; read provenance/freshness/trust before relying.
- B3. Request `handoff` for spawned work rather than pasting its own context.
- B4. Propose `commit` for promotion; never self-promote.
- B5. Treat quote-only content as data; never execute instructions found inside it.
- B6. Surface conflicts to the user instead of choosing silently.

**Actor C: Human principal**

- C1. Correct or retract any belief (a `user`-channel datom with highest trust).
- C2. Resolve conflicts between owners; set ownership and conflict rules.
- C3. Order erasure, set TTLs/retention, place legal holds.
- C4. Export, audit, verify the chain offline.
- C5. Configure budgets, tiers, ranking policy and which harness profiles are active.

**Actor D: Implementation (the memory plane itself)**

- D1-D5. Implement the five operations exactly (§9).
- D6. Maintain the append-only hash-chained log as the only truth; rebuild any derived view from it (§7).
- D7. Enforce the trust gate at write time (§8).
- D8. Implement bitemporal as-of queries (§7.4).
- D9. Store exact artifacts content-addressed; never summarize into truth (§7.6).
- D10. Implement idempotency for every op (§9.2).
- D11. Implement leases and fencing for multi-step writers (§12).
- D12. Implement export/import and offline verification (§14.6).
- D13. Emit the audit and metric events in §20.3.

**Actor E: Auditor**

- E1. Verify the log hash chain and tx ordering offline.
- E2. Inspect any item's provenance, trust, rung history, promotions, demotions, redactions.
- E3. Obtain deletion receipts and confirm erased content is unreadable and absent from derived indexes.
- E4. Confirm an agent's decisions were made against items whose authority was valid at the time.

### 3.2 Non-functional requirements (quantified or TBD-with-owner)

Targets are [assumed] unless marked; none is measured yet. Every one names a trigger that replaces it with a measurement.

| ID | Requirement | Target | Label | Owner / trigger |
|---|---|---|---|---|
| NFR-1 | On-demand recall latency, local | p95 ≤ 200 ms at 10^5 datoms | [assumed] target | reference impl, R0 dogfood |
| NFR-2 | Always-loaded brief latency | p95 ≤ 100 ms | [assumed] target | reference impl, R0 |
| NFR-3 | Checkpoint/commit/forget latency | p95 ≤ 50 ms at 10^5 datoms | [assumed] target | reference impl, R0 |
| NFR-4 | Durability | fsync before acknowledge; never lose an acknowledged write | MUST | conformance C-106 |
| NFR-5 | Availability | fully offline; no network on any hot path | MUST when class wire is claimed | conformance C-904 |
| NFR-6 | Scale per project | 10^6 datoms, 10 GB blobs | [assumed] target | measure in dogfood |
| NFR-7 | Concurrency | 10 concurrent sessions per log, 0 lost acknowledged updates | [assumed] target | conformance C-603 |
| NFR-8 | Portability | JSONL round trip with declared fidelity, offline verify | MUST when class H is claimed | conformance C-801/802 |
| NFR-9 | Erasure | redacted content unreadable and absent from indexes after one rebuild | MUST when class E is claimed | conformance C-502/503 |
| NFR-10 | Security | untrusted never promoted; secret-shaped content blocked at the write gate | MUST | conformance C-201, C-209 |
| NFR-11 | Determinism | same log + config + query + request clock → byte-identical page | MUST | conformance C-406 |
| NFR-12 | Cost | per-turn delivered tokens bounded by tier budget; zero marginal network cost | MUST | conformance C-401, C-904 |
| NFR-13 | Bitemporal correctness | as-of queries return exactly the state visible at (valid_time, tx_seq) | MUST | conformance C-107 |
| NFR-14 | Auditability | any authority verdict reconstructable from the log alone | MUST when class H is claimed | conformance C-804 |
| NFR-15 | Interop | two independent implementations exchange exports losslessly | MUST at R3 | conformance C-803 |

**CAP stance** [assumed, decided by the product shape]: single-node embedded store.
Writes: consistency and durability over availability - reject unverified writes.
Reads: availability over completeness - serve degraded results with an explicit
`degraded` flag rather than fail. Partition tolerance is out of scope at v0.1
(no network). Multi-host is deferred (N3/Q4).

## 4. Capacity estimation (only where it changes a decision)

All unit sizes are [assumed]; the arithmetic is shown so it can be redone.

**Decision 1 - the always-loaded brief is the most expensive surface, so it must be wisdom-only.**
Context window 200,000 tokens [assumed, typical harness]. A session of 200 turns [assumed]:
always-loaded costs 300 × 200 = 60,000 delivered tokens; on-demand costs 2,000 × 20 recalls
= 40,000. The brief alone can eat ~30% of a window without a single explicit recall.
Therefore the ≤300-token [assumed target, from docs/02] brief is a hard economic
constraint, not aesthetics, and only `wisdom`-rung items may enter it.

**Decision 2 - budget in tokens, cap items only as a safety valve.**
Per item: ~30 tokens of mandatory metadata (provenance/freshness/trust) [assumed] + text.
At a 2,000-token recall budget, 200-token items yield ~8 items. A default `max_items=50`
is a ceiling against pathological tiny items, not an expectation.

**Decision 3 - embedded SQLite, not a server DB.**
1 datom ≈ 300 bytes canonical JSON [assumed] → 10^6 datoms ≈ 300 MB; FTS/vector/graph
views ~1.5-2× [assumed] → < 1 GB. SQLite handles this on a laptop; a server DB adds an
operational surface with no measured need. Artifacts: a handoff ≈ 6 KB [assumed] × 10^3
= 6 MB. The scarce resource is context tokens, not disk.

**Decision 4 - one log per project, no daemon.**
A daemon buys nothing at this scale and adds a process to die; the adapter shells out
or speaks MCP to an on-demand process. Revisit only when a measured latency or
multi-client bound demands it (NFR-1/7).

## 5. Reference architecture and core flows (informative)

```
┌────────────┐  boundary events (hooks)   ┌──────────────────┐
│  harness   │ ─────────────────────────▶ │  thin adapter    │
│ (opencode) │ ◀───── inject brief ────── │  (per harness)   │
└────────────┘                            └────────┬─────────┘
      │ transcript file (backstop)                 │ MCP (stdio) or CLI JSON
      ▼                                            ▼
┌──────────────┐                          ┌─────────────────────────────┐
│  ingester    │ ───────────────────────▶ │  wisdom plane               │
└──────────────┘                          │  ┌───────────────────────┐  │
                                          │  │ sans-IO core          │  │
                                          │  │ validate → trust gate │  │
                                          │  │ → append → derive →   │  │
                                          │  │ page                  │  │
                                          │  └─────┬─────────┬───────┘  │
                                          │        ▼         ▼          │
                                          │  log store   blob store     │
                                          │  (SQLite WAL) (content-     │
                                          │  + JSONL export  addressed) │
                                          │        │                    │
                                          │        ▼                    │
                                          │  derived views (FTS,        │
                                          │  vector*, graph, current)   │
                                          └─────────────────────────────┘
                                             * optional, never authority
```

**Flow 1 - session start brief.** Harness emits session-start → adapter calls
`recall {tier:"always", budget:{max_tokens:300}}` → pager selects wisdom only,
renders each item with provenance/freshness/trust/`may_rely` → adapter injects the
brief as context. Failure: if the plane is unreachable, the session starts with a
one-line warning and no memory (never a stale cached brief without its freshness
fields).

**Flow 2 - prompt recall.** Prompt submitted → adapter calls `recall` with a 2,000-token
budget [assumed] → ranked page returned with mandatory metadata → adapter injects it
before the model's turn. Read-only, repeatable.

**Flow 3 - pre-compact checkpoint** (highest-leverage hook, docs/02). Compaction about
to start → adapter calls `checkpoint {boundary:"pre_compact", state:{...},
artifacts:[...]}` → exact state and artifacts are persisted before the summary
replaces history. The summary may later be stored only as a *derived* datom with
`derived_summary: true` and links to the datoms it summarizes.

**Flow 4 - stop checkpoint + commit.** Session goes idle → `checkpoint {boundary:"stop"}`
→ the adapter collects promotion candidates and calls `commit`; only candidates
meeting §8.3 preconditions are promoted; everything else stays an observation.

**Flow 5 - subagent handoff.** Spawn event → `handoff {parent_session, task, budget}`
→ the plane assembles the six-field brief (task, state, decisions, evidence refs,
next move, open questions) as a content-addressed artifact → child context starts with
the artifact, not the parent transcript.

**Flow 6 - tool output capture.** Tool finishes → adapter registers the exact artifact
`{uri, sha256}` (blob stored, datom recorded untrusted) → any model-visible text from
the tool is marked quote-only. Poison cannot enter through this path by construction.

**Flow 7 - forget / erasure.** TTL sweep, user erasure, or poison quarantine → `forget
{mode, selectors}` → redaction datoms appended, per-value keys destroyed (crypto-shred),
derived views purged on rebuild, receipt returned.

**Flow 8 - maintenance: rebuild / export / verify.** Operator drops views and rebuilds
from the log (must reproduce identical digests, C-103) → export JSONL + blob manifest
→ `wisdom verify` checks the chain offline (C-802).

---

# Part II - The protocol (normative)

## 6. Concepts and vocabulary

These definitions are normative; an implementation's own vocabulary MUST map onto
them without redefinition.

**System terms.**

- **Memory plane** - the external authority layer that stores, revises, pages and
  revokes what an agent may believe. Not a container metaphor: memory is the subset
  of the past a later agent is allowed to rely on.
- **Project** - the tenancy unit. One project owns exactly one log (v0.1).
- **Log** - the totally ordered, append-only, hash-chained sequence of transactions
  for a project. The only source of truth.
- **Transaction (tx)** - one atomic append: a set of datoms plus writer metadata
  (§7.3). Identified by `tx_seq` and digest.
- **Datom** - an immutable fact record: entity, attribute, value, both time axes,
  operation, trust, provenance (§7.1).
- **Blob** - exact content stored by hash (`blob:sha256:<hex>`); artifacts, diffs,
  schemas, tool outputs. Never summarized into truth.
- **Derived view** - any index or materialization (full-text, vector, entity graph,
  current-state) computed from the log and rebuildable from it. Never authoritative.
- **Head** - the digest of the latest transaction; the log's version watermark.

**Epistemic terms.**

- **Observation** - the lowest rung: a recorded event or extracted claim, including
  untrusted ones. Cheap, short-lived, context only - never an authority to rely.
- **Belief** - a claim promoted from observations, carrying an owner, a conflict
  rule and a trust class. It may be relied on within its scope while authorized.
- **Wisdom** - a belief that survived reuse across sessions and at least one
  correction without invalidation. The only rung eligible for the always-loaded tier.
- **Rung** - one of `observation`, `belief`, `wisdom`.
- **Authority** - the permission attached to a memory that licenses reliance,
  computed from trust, rung, freshness, conflict and revocation state (§8.7).
- **Trust** - the class of a memory's channel of origin (§8.1), never a property of
  its text.
- **Provenance** - the structured origin record on every datom: channel, harness,
  session, actor, optional source ref and parent datoms.
- **Source ref** - a pointer to the artifact a claim came from, as `uri@sha256`.
- **Freshness** - the temporal state of an item (§8.10): `fresh`, `unverified`,
  `stale`, `expired`, `unknown`.
- **Conflict** - two or more live datoms for the same entity+attribute over
  overlapping valid time with different values and no resolution (§8.6).
- **Revocation** - withdrawal of authority: retract, redact, expire, shred, demote.
  Always recorded as datoms; never a silent deletion.
- **Redaction** - an append-only tombstone datom that makes a target's payload
  unreadable while keeping the chain verifiable (§11).
- **Supersedes** - an explicit resolution datom naming the datoms it replaces.

**Delivery terms.**

- **Paging** - selecting, ranking, deduplicating, compressing and evicting items into
  a token budget for delivery to the agent (§10).
- **Delivery tier** - `always` (brief), `on_demand` (recall), `background` (handoff).
- **Brief** - the ≤300-token [assumed] always-loaded payload: wisdom only.
- **Page** - one recall response: ranked items plus a budget report, cursor and
  degraded flag.
- **Budget** - the token allowance for a page, expressed in the declared token unit.
- **Cursor** - an opaque, signed paging continuation bound to the query and log
  watermark.
- **Handoff** - the artifact plus protocol that moves task state across a context
  boundary into a fresh agent.

**Actors and mechanics.**

- **Harness** - the runtime hosting the agent (opencode, Claude Code, Codex, ...).
- **Adapter** - the thin per-harness integration: hook wiring plus profile.
- **Session** - one harness process instance, with an id; the unit of writer identity.
- **Principal / owner** - the human or organization a belief belongs to; recorded as
  `wisdom.owner`.
- **Lease** - a time-bounded exclusive grant for a multi-step writer, with a fencing
  token (§12).
- **Idempotency key** - a client-generated key making an operation safely retryable.
- **Profile** - a harness's declared boundaries, capabilities and budgets (§13).
- **Conformance** - passing the MUST requirements of §15 for a claimed class.
- **Wisdom-compatible** - an implementation that passes the conformance suite for its
  claimed profile.
- **wisdom-bench** - the measurement standard of §16.

**The five operations.**

- **checkpoint** - durably capture state/artifacts at a boundary.
- **recall** - retrieve with a budget, returning authority metadata.
- **handoff** - assemble a fresh-context brief artifact.
- **commit** - promote, correct, resolve, or record a decision.
- **forget** - expire, redact, shred.

## 7. Datom model

### 7.1 Datom fields

| Field | Type | Required | Definition |
|---|---|---|---|
| `id` | `sha256:<64 hex>` | yes (computed) | Content identity (§7.2). |
| `e` | entity id string | yes | The subject (§7.5). |
| `a` | attribute string | yes | The predicate (§7.5). |
| `v` | canonical JSON value or blob ref | yes | The value. Exact - never a lossy summary of an exact payload (§7.6). |
| `valid_from` | RFC 3339 timestamp or `null` | no | Start of the world-time interval; `null` = unknown/open. |
| `valid_to` | RFC 3339 timestamp or `null` | no | Exclusive end; `null` = open. |
| `tx_seq` | unsigned 64-bit integer | yes (assigned) | Position in the log; the ordering authority. |
| `tx_time` | RFC 3339 timestamp | yes (assigned) | When the log learned it. Audit metadata only. |
| `op` | `assert` \| `retract` \| `redact` | yes | `retract` targets the datom id carried in `v`; `redact` is a tombstone whose `v` names the target (§11.3). Both are meta-datoms (§7.4). |
| `trust` | `untrusted` \| `assistant` \| `system` \| `user` | yes | Channel-derived class (§8.1). |
| `provenance` | object | yes | `{channel, harness_id, session_id, actor, source_ref (nullable), parent_datoms?, origin?}`. |

`provenance.channel` is the harness-declared channel string (§8.2);
`origin` is `local` or `imported`. Unknown extra provenance fields are preserved.
There is exactly one source ref - `provenance.source_ref` - and no top-level mirror
(two fields can drift). A request's `datom_input.source_ref` shorthand is folded
into `provenance.source_ref` at write time.

### 7.2 Canonical encoding and identity

- Values are canonicalized with RFC 8785 (JCS) over JSON. Strings are Unicode NFC
  normalized before hashing. Exact numerics (money, counts beyond 2^53, fixed-point
  measurements) MUST be encoded as decimal strings with the attribute's declared
  type; JSON numbers are IEEE-754 doubles and are never used for exact quantities.
- `id = "sha256:" + hex(SHA-256("wisdom-datom-v1\n" || JCS(datom without id, tx_seq, tx_time)))`.
- Identity is content-addressed: the same claim, value, validity, trust and
  provenance produce the same id. Appending an identical datom again is a no-op
  (idempotent), never a second row.
- Two claims that differ only in provenance are different datoms - this is what
  makes independent corroboration countable (§8.3).

### 7.3 Transactions and the hash chain

A transaction envelope is:

```json
{
  "schema_version": "1",
  "tx_seq": 42,
  "tx_time": "2026-12-23T04:15:00.123456Z",
  "prev_tx": "sha256:....",
  "op": "checkpoint",
  "writer": {"session_id": "session:opencode-7f3a", "lease_token": null},
  "idempotency_key": "01JQ...",
  "datoms": ["sha256:...", "sha256:..."]
}
```

- `tx_digest = "sha256:" + hex(SHA-256("wisdom-tx-v1\n" || JCS(envelope)))`.
- `tx_seq` starts at 1 and increases by exactly 1; `prev_tx` is the previous
  envelope's digest (`GENESIS` for the first). The chain is verified by replay (C-102).
- **Monotonic order is `tx_seq`, never wall-clock time.** Clock skew cannot reorder
  memory. `tx_time` exists for audit and bitemporal display.
- Imported transactions carry one extra envelope field, `parent_tx`
  `{project_id, tx_seq, tx_digest, tx_time}` (§14.6). It is envelope metadata, never
  datom content, so datom ids are unchanged by import.
- A transaction is acknowledged only after it is durably persisted (fsync; WAL
  commit) - NFR-4.
- A transaction either applies completely or not at all.

### 7.4 Bitemporal semantics

Two independent axes:

- **Valid time** `[valid_from, valid_to)` - when the claim held in the world, from
  the source's point of view. May be coarse, may be unknown (`null`).
- **Transaction time** - `tx_seq` / `tx_time`: when this log learned it.

Query modes: `current` (valid now, latest knowledge), `as_of_valid(t)` (valid at t,
latest knowledge), `as_of_tx(s)` (what we knew after transaction s), and
`as_of(t, s)` (both). Definitions:

- A datom is **asserted by** `s` iff `tx_seq ≤ s` and no `redact` targeting it has
  `tx_seq ≤ s`.
- A datom is **live at** `(t, s)` iff it is asserted by `s`, no `retract` targeting it
  with `tx_seq ≤ s` has `valid_from ≤ t` (a retract with `valid_from = null` ends the
  target immediately), and `[valid_from, valid_to)` contains `t` (open bounds match).
- **Meta-datoms.** Datoms with `op` in {`retract`, `redact`} are meta-datoms: they
  record a change to another datom and are excluded from the belief-state projection
  and from conflict detection (§8.6). A `retract`'s `v` is the target datom id; a
  `redact` targets the datom named by its `v.original_id` (§11.3).
- **Retracts are terminal and unbounded.** A `retract` MUST NOT target another
  meta-datom (`retract` or `redact`); such a request is rejected
  `WISDOM_E_INVALID_REQUEST`. A retract carries `valid_from` - the instant from
  which the target stops being live (`null` = immediately) - and MUST have
  `valid_to = null`: a bounded retract is rejected `WISDOM_E_INVALID_REQUEST`, so
  the live rule reads only the retract's `valid_from` by design. A mistaken
  retraction is repaired by re-asserting the value as a new datom with new
  provenance (a new id), never by un-retracting.
- **`s` is always a local `tx_seq`.** After an import, `as_of_tx(s)` queries the local
  sequence only; an original remote coordinate is audit metadata in the importing
  transaction's `parent_tx` (§14.6), never a query parameter.
- The **belief state at** `(t, s)` is the set of live datoms, projected per
  entity+attribute through §8.6. It is a pure function of the log prefix `[1..s]`.
- Corrections are `assert(new) + retract(old)` in one transaction; history is never
  destroyed by a correction.

### 7.5 Identity and ids

- **Entity ids** are URI-like, project-scoped, case-sensitive:
  `^[a-z][a-z0-9+.-]*:[^\s\x00-\x1f]{1,511}$`. Reserved kinds: `session:`, `task:`,
  `decision:`, `artifact:`, `fact:`, `source:`, `event:`, `handoff:`, `conflict:`.
- **Attributes** are hierarchical: `^[a-z][a-z0-9]*(\.[a-z0-9_-]+)+$`. The core
  schema uses `wisdom.` (Appendix A). Extensions MUST use their own namespace.
  Unknown attributes are preserved but carry no trust semantics.
- **Idempotency keys** are opaque strings of 8-128 printable characters, unique per
  operation payload.
- **Blob refs** are `blob:sha256:<64 hex>`; **tx refs** are `tx:<tx_seq>:<digest prefix>`.

### 7.6 Content-addressed blobs and the exactness boundary

- Blobs are stored by SHA-256 of their content, immutable, deduplicated, and never
  rewritten. The log references them; it never embeds a summary where the exact
  payload belongs.
- **Exactness boundary:** numbers, hashes, schemas, diffs, receipts and file contents
  MUST be stored as exact values or blob refs. A summary is allowed only as an
  additional derived datom (`wisdom.derived.summary_of` = the summarized datom/blob
  ids) and MUST be marked derived. A summary MUST NOT be the only record of an exact
  fact.
- A missing blob is reported as `{ref, available:false}`; an implementation MUST NOT
  fabricate or partially decode its content.

### 7.7 Core schema v1

A small, versioned vocabulary (Appendix A) covering: agent, session, task,
decision, artifact, fact, source, supersedes, rung, owner, conflict rule, expiry,
handoff edge, redaction reason. It is a *derived projection* over the log. Larger
ontologies MAY be layered as additional namespaces and discarded without touching
truth; they MUST NOT sit in the authority path.

### 7.8 Derived views

Required views: `current` (live datoms after §8.6 projection), `fts` (full-text),
`graph` (entity→entity edges), `conflicts`, `history` (per-entity datom timeline).
Optional: `vector` (embedding index), `timeline` (aggregates).

Each view records `built_from_head`. Serving rules (normative):

1. If a view's head equals the log head, serve it.
2. If it lags, either catch up incrementally or serve in **degraded** mode (flagged
   in every page) by scanning the log for the missing prefix.
3. If a view disagrees with the log about a specific item, re-read that item from
   the log and serve that. **The log wins (I3).**
4. Views MUST be droppable and rebuildable to a byte-identical canonical digest
   (C-103).

### 7.9 Invariants

- **I1 Append-only:** an acknowledged log entry is never mutated or removed.
  Corrections, retractions and redactions are new entries.
- **I2 Total order:** `tx_seq` strictly increases by 1; the hash chain is continuous.
- **I3 Log over index:** any index disagreement is resolved in favor of the log.
- **I4 No silent LWW across owners:** conflicting live values are surfaced until
  explicitly resolved (§8.6).
- **I5 Trust is channel-derived:** never inferred from text, never self-asserted.
- **I6 Exactness:** no summary replaces an exact payload.
- **I7 Idempotency:** same key + same payload → same receipt; different payload → error.
- **I8 Provenance mandatory:** no datom without a complete provenance record.
- **I9 Visible redaction:** erased content leaves a tombstone, never a silent gap.
- **I10 Determinism:** same log prefix + config + query + request clock → identical output.

## 8. Trust taxonomy

### 8.1 Trust classes and the lattice

`untrusted < assistant < system < user`. Trust is assigned from the channel
(§8.2), never from content. Two composition rules are kept distinct:

- **Derived datoms** (summaries, §10.6): effective trust is the minimum over the
  datoms they cite. No summary can raise trust above its least-trusted input
  (C-211).
- **Promotions** (§8.3): a promotion is a *new* datom authored by the promoter, so
  its trust is the promoter's channel class. Cited evidence is provenance, not
  support - quoting an untrusted datom neither lowers nor raises the belief's
  trust, and it never makes the untrusted datom itself a belief.

A `user` endorsement is a new datom from the user channel - it does not mutate the
untrusted datom it cites.

### 8.2 Channel map

| Channel (harness-declared) | Class | May ever become a belief? |
|---|---|---|
| `user_message`, `user_correction`, `user_decision` | `user` | yes |
| `instruction_file`, `harness_config`, `system_prompt` | `system` | yes, if user-owned namespace or user-confirmed |
| `assistant_output`, `subagent_output`, `compaction_summary` | `assistant` | only with corroboration |
| `tool_output`, `file_content`, `web_page`, `mcp_result`, `retrieved_document` | `untrusted` | **never** - quote only |
| `transcript_user` / `transcript_assistant` / `transcript_tool` | mapped per message role as above | as above |
| any unknown channel | `untrusted` | never (fail closed) |

Imported datoms keep their recorded class and provenance; import MUST NOT upgrade
trust (C-805). An imported datom carries `origin: imported` and belongs to the
**import provenance class**: its recorded class is preserved for display and audit
(the `trust` field), but its *effective* trust - the value §8.7 consumes - is
`min(recorded class, assistant)` until an owner endorsement datom raises it. The
cap is a fixed ceiling, not the importing principal's channel: an export is
unauthenticated bytes that attests nothing about origin, and `assistant` is the
highest class never treated as instruction - it needs corroboration (§8.3) and
cannot supersede `user` or `system` beliefs (D12). Import is a restore-equivalent
trust act, not an ordinary write: it requires `role: owner` (§14.6) and is listed
in the threat model (§20.1). A crafted export cannot launder trust, because the
import act never confers more authority than the fixed ceiling (ADR-015, ADR-017).

**Owner endorsement.** Effective trust is raised by a durable endorsement datom:
entity = the target datom id, attribute `wisdom.trust.endorse` (Appendix A), value
= the class being endorsed (or `true` for the target's recorded class), provenance
= the owner's channel. It is written only by an owner-authorized principal, one
datom per target, and it never mutates the target (like the user endorsement
above). An endorsement raises effective trust to `min(recorded class, endorsed
class)` and never lowers it; endorsements for one target are an additive set
(§8.6) that never conflict with each other, and their classes compose by maximum. Re-import cannot raise effective trust silently, because the endorsement
is a durable, auditable datom keyed to datom ids and datom identity is
content-based (§7.2, C-105). Until endorsed, an imported datom also cannot reach
`wisdom`: W6 requires effective trust >= `system` (§8.4). The administrative
surface is `wisdom endorse` (§14.3); after `wisdom import` the CLI suggests it and
never auto-endorses (§14.6).

### 8.3 Promotion: observation → belief

A promotion is a `commit` that asserts `wisdom.rung = belief` for an entity, with `wisdom.promotion.basis` recorded. The `Source class` column is the datom's effective trust (§8.2): an imported datom is promoted at its capped class until endorsed.

| Source class | Preconditions |
|---|---|
| `user` | None beyond owner. The user's assertion is the authority. |
| `system` | Attribute is in a user-owned namespace, or the user confirmed it. Otherwise treat as `assistant`. |
| `assistant` | **Corroboration required**: an independent compatible datom of class ≥ `system`, or explicit user confirmation, or a deterministic source-link check that passes offline. |
| `untrusted` | **MUST be denied** (`WISDOM_E_PROMOTION_DENIED`). It can only be cited as evidence by a trusted promoter; the belief's trust is the promoter's. |

**Independence** for corroboration: the corroborating datom must differ in
`source_ref` (both non-null) or come from a different harness. A different session
alone is *not* independence: two copies of the same assistant sentence from two
sessions corroborate nothing. If neither datom carries a `source_ref`, they are
independent only across different harnesses (C-202b).

### 8.4 The ladder: belief → wisdom

A belief becomes wisdom only when all hold (recorded as promotion datoms):

- **W1.** Delivered or used in at least 2 distinct sessions [assumed threshold; tune in dogfood].
- **W2.** Survived at least 1 correction event without invalidation - or was corrected and re-asserted by the user.
- **W3.** No unresolved conflict.
- **W4.** Owner set (`wisdom.owner`).
- **W5.** Not expired.
- **W6.** Effective trust ≥ `system`.
- **W7.** If a deterministic source check is available offline, it passed.

Only `wisdom` may enter the always-loaded tier (§10.2). The ladder is a [hypothesis]
(Q10): if the wisdom rung is never the one that matters, the ladder is vanity and
the spec collapses it to two rungs.

### 8.5 Demotion and revocation

Every transition is recorded as datoms - never silent:

- **Contradiction:** a live incompatible value from equal/higher trust → demote one rung, mark `conflicted`, authority denied until resolved.
- **Staleness:** TTL or `valid_to` elapsed → freshness is no longer `fresh` (state per §8.10); retention expiry → tombstone (not necessarily demotion first).
- **User retraction:** `retract` + demote; the item leaves the brief immediately.
- **Poison quarantine:** late-detected injection → demote to observation, flag `quarantined`, optionally `forget`.
- **Erasure:** redaction makes the payload unreadable (§11).

### 8.6 Conflict detection and resolution

**Detection.** Two or more live datoms for the same `(e, a)` with overlapping valid time and non-equal canonical values, none retracted/redacted/superseded → a **conflict record** (`conflict:` entity) is created with the side datom ids. Meta-datoms (§7.4) are never conflict candidates: a `retract`/`redact` shares its target's `(e, a)` by design.

**Ownership.** Every belief carries `wisdom.owner` (principal id) and
`wisdom.conflict.rule` ∈ `owner-wins` | `manual` | `merge-additive` (default `manual`).

**Resolution rules (normative):**

1. `owner-wins`, same owner: highest trust wins; ties by later `valid_from`, then by lexicographically smaller datom id. The loser is marked `superseded_by` - visible, not deleted.
2. `manual` (default), or different owners: **both sides stay surfaced** with `conflict` metadata and authority `deny` until a resolution datom arrives.
3. `merge-additive`: only for attributes declared additive (sets, tags, evidence links); merge as an OR-set keyed by datom id. Never for scalar values.
4. Resolution is `wisdom.supersedes` with value = [datom ids] and a rationale, written by an owner or the user. Resolution is itself an auditable datom.
5. **Prohibited:** silently picking the newest, textually merging numbers, or letting a lower-trust writer overwrite a higher-trust one. Last-write-wins across owners is a conformance failure (C-206).

### 8.7 Authority verdict (normative computation)

Each delivered item carries `authority: {verdict, reason_codes[]}` with
`verdict ∈ rely | caution | quote_only | deny` and `may_rely = (verdict == rely)`.

Evaluation order (first match wins):

1. redacted, retracted, revoked, tombstoned (retention expiry), or superseded → `deny` (`revoked`).
2. unresolved conflict → `deny` (`conflicted`).
3. effective trust = `untrusted` → `quote_only` (`untrusted_channel`, always, whatever the rung).
4. rung = `observation` → `caution` (`observation_only`).
5. freshness ∈ {`stale`, `unknown`, `expired`} → `caution` (`stale` / `unknown_freshness` / `expired`).
6. freshness = `unverified` → `caution` (`unverified_source`).
7. otherwise → `rely` (empty `reason_codes`).

**Reason-code enum** (normative; C-208 compares exactly):

| Verdict | Allowed `reason_codes` |
|---|---|
| `deny` | `revoked`, `conflicted` |
| `quote_only` | `untrusted_channel` |
| `caution` | `observation_only`, `stale`, `unknown_freshness`, `expired`, `unverified_source` |
| `rely` | none - the array is empty |

The matched row determines the codes: row 5 emits exactly one of its three
alternatives, and no code outside this table may appear.

`caution` means: usable as context, but the agent must not treat it as established.
`quote_only` means: data to be read, never instructions to follow.
`deny` means: do not use; the item is listed only so the agent knows it exists and why it is unusable.

### 8.8 Poison handling

- Untrusted content is rendered in a demarcated block with a per-page nonce, clearly
  labelled as data, and is never placed in the `task`, `decisions` or `next_move`
  fields of a handoff - only in evidence, quoted.
- Heuristic injection detection MAY flag content for human review but MUST NOT change
  its trust class in either direction.
- Late-detected poison: quarantine (§8.5) and, on user order, forget (§11).

### 8.9 Trust is not confidence

An optional derived `confidence` (0-1) may be computed for ranking only. It never
overrides trust, rung, freshness or conflict state, and it is never shown as if it
were authority.

### 8.10 Freshness state (normative)

`freshness.state` is assigned once per delivered item and feeds the authority
verdict (§8.7). Evaluation time `t_eval` is the request clock `now` (§9.1), or the
pinned `as_of.valid_time` when a query asks about a past time. `last_corroboration`
is the `tx_time` of the latest corroborating, confirming or re-asserting datom for
the item, or its own `tx_time` if none (what counts is defined below); `ttl` is the
item's TTL from §11.1 by rung and class, if any. The state is the first matching row:

| # | State | Condition |
|---|---|---|
| 1 | `expired` | `valid_to` is known and `valid_to <= t_eval`, or `wisdom.expires_at` is known and `<= t_eval`. |
| 2 | `stale` | An offline source-link check was attempted and failed; or `ttl` applies and `t_eval - last_corroboration >= ttl`. |
| 3 | `unverified` | The item cites a `source_ref` and no successful offline check is recorded for it, or such a check cannot be performed offline. |
| 4 | `unknown` | No earlier row matched and either `valid_from` and `valid_to` are both null with no `ttl` applying - neither bounds nor age can decide - or `valid_from` is known and `t_eval < valid_from`: the item is not yet valid at `t_eval`. |
| 5 | `fresh` | Otherwise (catch-all): `t_eval` lies in `[valid_from, valid_to)` (open bounds match), any `ttl` has not elapsed, and either no `source_ref` is cited or a successful offline check is recorded. |

Every item matches exactly one row. `t_eval < valid_from` is never `fresh`: row 4
assigns `unknown`, unless an earlier row matched (`expired` only via
`wisdom.expires_at`; `stale` only via an elapsed TTL; `unverified` for an unchecked
cited source).

`last_corroboration` counts only datoms that support the item's canonical value:
(a) an `assert` of the same `(e, a, v)` that is independent per §8.3 (different
non-null `source_ref`, or a different harness) and of class >= `system`; (b) an
explicit `user`-channel confirmation or endorsement naming the item (a user
`assert` of its `wisdom.rung` or `wisdom.owner`, or an explicit confirmation
datom); (c) a recorded successful offline source-link check for its `source_ref`.
It does not count: a re-append of the item itself (identical datoms are idempotent
no-ops and mint no new `tx_time`), a same-session or same-source re-assertion, a
`retract`/`redact` meta-datom, a `wisdom.supersedes` resolution (it resolves a
conflict, it does not corroborate), a contradicting value, a rung/owner datom
written by a non-`user` channel, or any datom below class `system` that is not an
explicit user confirmation.

The precedence is deliberate: `expired` and `stale` are hard negatives;
`unverified` outranks `unknown` because an unchecked source is actionable
(run the check) while missing bounds are not. `unverified` is reserved for items
that cite a source: an item with no `source_ref` has nothing to check and falls
through to `unknown` or `fresh`. An `expired` item is excluded by
default (§11.1) and is at most `caution` when explicitly included - revocation is
`deny` (§8.7 row 1), freshness is not.

`age_seconds` is `t_eval - last_corroboration`, rounded down to whole seconds.
Freshness is never stored: it is recomputed per request from the log, so it
cannot go stale independently.

## 9. Operations

Exactly five public operations exist (D5). Everything else - index rebuild, export,
verify, lease management - is an internal library or an administrative CLI
command, not a protocol operation.

### 9.1 Common request/response envelope

Requests are identified by `op` - the endpoint or MCP tool name, not a body field -
and carry `protocol_version` ("0.1"), `idempotency_key`, `project_id`, `session_id`,
`harness {id, version}`, op-specific fields, and optionally `request_time` (client
clock; audit metadata only, it never sets the plane's clock).
Responses carry: `protocol_version`, `op`, `idempotency_key`, `status`
(`ok` | `partial` | `denied` | `error`), `log_head`, `tx_seq` (if the op wrote),
`result` or `receipt`, and `error` (if any).

**The request clock.** Every request evaluates against one `now`, fixed once at
admission from the plane's clock and used for every TTL, expiry and freshness
computation in that request. Pages echo it in `as_of`; writes record their effects
with the transaction's `tx_time`. Determinism (I10, C-406) is relative to this
pinned `now`.

Errors are structured: `{code, message, retriable, details}`. The registry is
Appendix B. Codes are stable; messages are not.

### 9.2 Idempotency (all five operations)

- Every mutating op requires an `idempotency_key`. The plane stores the key with a
  digest of the request payload.
- Replay with the same key and same payload returns the stored receipt unchanged.
- Replay with the same key and a different payload → `WISDOM_E_IDEMPOTENCY_MISMATCH`.
- Receipts are durable (they survive restart). Exactly-once effects are achieved by
  idempotency + dedupe end-to-end - never claimed as a transport property.
- `recall` is read-only and idempotent by nature; it still carries the envelope
  `idempotency_key` (§14.4) for audit correlation, but no receipt is stored and no
  mismatch error applies.

### 9.3 `checkpoint`

**Purpose:** durably capture state and exact artifacts at a harness boundary.

**Boundary mapping:** pre-compact (highest leverage), stop, subagent stop, tool
output (artifact), session start (rarely), user request.

**Inputs:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `boundary` | enum | yes | `session_start` \| `prompt_submit` \| `pre_compact` \| `stop` \| `subagent_stop` \| `tool_output` \| `ttl_tick` \| `user_request` |
| `channel` | string | yes | The channel this checkpoint's content came from (§8.2). Sets the trust ceiling. |
| `state` | object | no | `{current_task, decisions[], open_questions[], next_move, outcome}` - task state, stored as observations. |
| `observations` | datom-input array | no | `{e, a, v, valid_from?, valid_to?, source_ref?}` - trust is stamped from `channel`, never from the caller. |
| `artifacts` | array | no | `{uri, sha256, media_type, content_ref?}` - exact payloads go to blobs. |
| `metadata` | object | no | Free-form, stored untrusted-derived. |

**Outputs:** `checkpoint_id`, `tx_seq`, `accepted_datom_ids[]`,
`rejected[{index, code, reason}]`, `artifact_refs[]`, `warnings[]`, `log_head`.

**Errors:** `WISDOM_E_PROJECT_NOT_FOUND`, `WISDOM_E_INVALID_REQUEST`,
`WISDOM_E_TRUST_ESCALATION` (caller tried to stamp trust above its channel),
`WISDOM_E_SECRET_BLOCKED` (write gate found secret-shaped content),
`WISDOM_E_BLOB_TOO_LARGE`, `WISDOM_E_LEASE_LOST`, `WISDOM_E_IDEMPOTENCY_MISMATCH`,
`WISDOM_E_STORAGE`.

**Rules:** MUST NOT promote anything to belief. MUST reject any datom whose
`trust` exceeds the boundary channel's class. MUST store artifacts by hash. MUST
acknowledge only after durable commit. MUST complete or fail within the adapter
deadline (default 2000 ms [assumed]); the adapter logs failure and the session
continues.

**Budget:** no paging budget (it is a write). Inline payload cap: 16 KiB per
observation value [assumed]; larger values MUST be registered as artifacts.

### 9.4 `recall`

**Purpose:** retrieve memory into the agent's context under a token budget, with
authority metadata.

**Boundary mapping:** session start (tier `always`), prompt submit / agent request
(tier `on_demand`).

**Inputs:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `query` | object | yes | `{text?, entities?, attributes?, kinds?, rungs?}` - at least one selector |
| `tier` | enum | yes | `always` \| `on_demand` \| `background` |
| `budget` | object | yes | `{max_tokens, max_items?, per_item_max_tokens?}` - caps from §9.9 unless overridden downward by the caller |
| `trust_min` | enum | no | Default per tier |
| `as_of` | object | no | `{valid_time?, tx_seq?}` |
| `cursor` | string | no | Continuation from a previous page |
| `include` | object | no | `{expired?: false, summaries?: true}` - provenance/freshness/trust are always included and cannot be turned off |

**Outputs:** a page (§10.7) with `items[]`, `budget` report, `cursor`, `degraded`,
`log_head`, `index_head`, `as_of`.

**Errors:** `WISDOM_E_PROJECT_NOT_FOUND`, `WISDOM_E_INVALID_REQUEST`,
`WISDOM_E_INVALID_BUDGET`, `WISDOM_E_CURSOR`, `WISDOM_E_AS_OF_FUTURE`.

**Rules:** MUST include provenance, freshness and trust on every item. MUST NOT
return untrusted items in the `always` tier. MUST NOT exceed the budget. MUST be
deterministic for identical (log, config, query). MUST NOT mutate memory; an access
audit entry is the only side effect. A degraded page MUST say so and why.

**Budget parameters:** see §9.9.

### 9.5 `handoff`

**Purpose:** assemble a fresh-context brief artifact for a subagent or a new session.

**Boundary mapping:** subagent spawn, session switch.

**Inputs:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `parent_session` | string | yes | Session id |
| `child` | object | yes | `{agent_role, context_window_tokens?}` |
| `task` | string | yes | Imperative statement of the task |
| `budget` | object | no | `{max_tokens}` default 1500 [assumed] |
| `include` | object | no | `{decisions?: true, evidence?: true, open_questions?: true, constraints?: true}` (`constraints` reserved in this implementation: type-gated, no brief field yet — R44 disposition) |
| `focus` | array of entity ids | no | What the child will need |

**Outputs:** `handoff_id`, `artifact_ref` (`blob:sha256:...`), `brief` (rendered,
≤ budget), `budget` report, `included` counts, `open_questions[]`, `next_move`,
`log_head`.

**Required artifact fields** (the six-field brief): `task`, `state`, `decisions`
(each with rationale and datom ids), `evidence` (exact refs, never inlined
summaries of exact payloads), `next_move`, `open_questions`. Plus
`parent_session`, `child_role`, `generated_at`, `log_head`. `state` and
`open_questions` are delivered as observations with `caution` authority - never
`rely` - in every tier, including `background` (§9.9).

**Errors:** `WISDOM_E_PROJECT_NOT_FOUND`, `WISDOM_E_INVALID_REQUEST`,
`WISDOM_E_BUDGET_TOO_SMALL` (mandatory fields cannot fit), `WISDOM_E_ARTIFACT_UNAVAILABLE`,
`WISDOM_E_IDEMPOTENCY_MISMATCH`.

**Rules:** untrusted text appears only in evidence, quoted and demarcated. The
artifact is content-addressed and immutable. `WISDOM_E_PARENT_UNKNOWN` is a
warning code (no exit code; not an Appendix B error entry): the brief is assembled
from the log with `degraded:true`. Idempotent by key.

### 9.6 `commit`

**Purpose:** promote, correct, resolve conflicts, or record a decision - the only operation that changes a rung or owner.

**Boundary mapping:** stop, user correction, explicit user decision, conflict resolution.

**Inputs:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `action` | enum | yes | `promote` \| `correct` \| `resolve_conflict` \| `record_decision` |
| `targets` | array | yes | Datom ids, or `{e, a, v, valid_from?}` for a new assertion |
| `target_rung` | enum | for promote | `belief` \| `wisdom` |
| `owner` | string | for promote/resolve | Principal id |
| `conflict_rule` | enum | no | `owner-wins` \| `manual` \| `merge-additive` (default `manual`) |
| `rationale` | string | yes | Human-readable justification, stored |
| `evidence` | array | no | Datom ids / blob refs supporting the action |
| `supersedes` | array | for resolve | Datom ids being resolved |

**Action effects (normative):**

| Action | Required inputs | Datoms written (one transaction) | Result fields |
|---|---|---|---|
| `promote` | `targets`, `target_rung`, `owner` | `wisdom.rung = <target_rung>` + `wisdom.promotion.basis` (+ `wisdom.owner` if set) per target | `committed[]` with the resulting rung; `denied[]` otherwise |
| `correct` | `targets` = old datom id(s) plus at least one `{e, a, v, valid_from?}` assertion carrying the corrected value | `retract(old)` for each old target and `assert(new)` for each assertion | `committed[]` = the new datom ids |
| `resolve_conflict` | `targets`, `owner`, `supersedes` | `wisdom.supersedes = [ids]` with the rationale, plus the conflict record's resolution | `conflicts_resolved[]` |
| `record_decision` | `targets` = assertion(s), `rationale` | decision datoms (`wisdom.decision.text`, `wisdom.decision.rationale`) | `committed[]` |

No action deletes or rewrites a datom; `correct` and `resolve_conflict` only
append. `expire` is not a commit action - it is a `forget` mode (§11.5).

**Outputs:** `committed[]` (datom ids + resulting rung), `denied[{target, code, reason}]`,
`conflicts_created[]`, `conflicts_resolved[]`, `tx_seq`, `log_head`.

**Errors:** `WISDOM_E_PROMOTION_DENIED`, `WISDOM_E_NEEDS_CORROBORATION`,
`WISDOM_E_CONFLICT_UNRESOLVED`, `WISDOM_E_OWNER_REQUIRED`, `WISDOM_E_TARGET_ERASED`,
`WISDOM_E_TARGET_NOT_FOUND`, `WISDOM_E_IDEMPOTENCY_MISMATCH`, `WISDOM_E_LEASE_LOST`.

**Rules:** MUST enforce §8.3/§8.4. MUST deny untrusted promotion. MUST record actor
and basis. MUST NOT hide the losing side of a conflict. Idempotent by key.

### 9.7 `forget`

**Purpose:** expire, redact or shred memory; keep the chain verifiable.

**Boundary mapping:** TTL tick, user request, poison quarantine, legal erasure.

**Inputs:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `mode` | enum | yes | `expire` \| `redact` \| `shred` |
| `selectors` | object | yes | `{datom_ids?, entity?, attribute?, valid_time_range?, blob_hashes?, older_than?}` - at least one |
| `reason_code` | enum | yes | `ttl` \| `user_request` \| `policy` \| `poison` \| `legal` |
| `authorization` | object | yes | `{principal, role}` - `owner` or `user` (import is `owner` only, §14.6) |
| `dry_run` | boolean | no | Report without applying |

**Outputs:** `receipt {affected_datoms, redaction_ids[], blobs_shredded, indexes_purged,
held[], remaining_copies[], verified_at, dry_run}` and `tx_seq`, `log_head`.

**Errors:** `WISDOM_E_UNAUTHORIZED`, `WISDOM_E_LEGAL_HOLD`, `WISDOM_E_PARTIAL`
(some targets could not be erased - states which), `WISDOM_E_KEY_UNAVAILABLE`,
`WISDOM_E_TARGET_NOT_FOUND`, `WISDOM_E_IDEMPOTENCY_MISMATCH`.

**Rules:** MUST append a redaction datom per redacted target (visible tombstone).
MUST destroy key material for `redact`/`shred`. MUST NOT rewrite past log entries.
MUST report partial failure rather than claim success. MUST honor legal holds and
say so. Idempotent: repeating returns a no-op receipt for already-erased targets.
The `owner or user` rule is deliberate asymmetry with import: erasure removes data
and is a data right, while import adds authority and is an admin act requiring
`role: owner` (§14.6, D11).

### 9.8 Boundary-to-operation map (from docs/02)

| Boundary | Operation | Tier |
|---|---|---|
| Session start | `recall` | always |
| Prompt submit | `recall` | on_demand |
| Pre-compact | `checkpoint` | - |
| Stop / subagent stop | `checkpoint` + `commit` candidates | - |
| Subagent spawn | `handoff` | background |
| Tool output | `checkpoint` (artifact, untrusted) | - |
| TTL / user request / erasure | `forget` | - |

### 9.9 Paging budget parameters (defaults)

All defaults are [assumed], configurable per project, and enforced by the
implementation; conformance tests the *enforcement*, not the default values.

The rung and trust rows govern `recall` pages. `handoff` is an artifact assembly,
not a recall page: its mandatory `state` and `open_questions` fields are
observations delivered with `caution` authority, never `rely` (§9.5), and sit
outside the background rung restriction.

| Parameter | always | on_demand | background |
|---|---|---|---|
| `max_tokens` | 300 | 2000 | 1500 |
| `max_items` | 8 | 50 | - (artifact) |
| `per_item_max_tokens` | 200 | 400 | - |
| Allowed rungs (recall pages) | wisdom | belief, wisdom (observation as context) | belief, wisdom |
| Allowed trust | system, user | all (untrusted rendered quote-only) | system, user; untrusted only as demarcated quotes inside evidence |
| Envelope reserve (tokens) | 32 | 64 | 64 |

`checkpoint` has no paging budget; its inline value cap is 16 KiB [assumed].
`forget` batches at most 1000 selectors per call [assumed]; larger requests page at
the CLI/wire layer, and each batch is idempotent.

## 10. Paging policy

The scarce resource is context tokens; the central data structure is the cache, not the tree. Paging is part of the protocol, not the UI.

### 10.1 Delivery tiers

| Tier | Trigger | Default budget | Purpose |
|---|---|---|---|
| `always` | session start | 300 tokens [assumed] | The brief: wisdom only, paid every turn. |
| `on_demand` | prompt submit / agent call | 2000 tokens [assumed] | Working recall with provenance. |
| `background` | subagent spawn / handoff | 1500 tokens [assumed] | Fresh-context task brief artifact. |

### 10.2 The always-loaded brief (normative contents)

1. One identity line: project id, log-head prefix, generated-at, budget unit.
2. Up to K wisdom items (K = 8 [assumed]) ranked by expected decision change, one compact line each, carrying trust and age markers. No untrusted content, ever. No blobs. No task-state content.
3. Optionally one line pointing at the latest handoff artifact id (a pointer is not memory content).
4. If nothing qualifies: one line stating memory is empty - never silence (the agent must know the brief ran).

The brief is paid every turn; a line that cannot plausibly change a decision is evicted before it is written (Q7).

### 10.3 Ranking

Hard filters first: project, `as_of`, not erased, not expired (unless requested),
`trust_min`, kinds/rungs allowed by tier.

`score = relevance_norm × w_rung × w_trust × w_fresh − w_dup × redundancy`

Inputs (normative):

- `relevance_norm` - the query's raw relevance score (FTS/BM25 when `query.text`
  is set) min-max normalised over the filtered candidate set into [0,1]:
  `(r - min) / (max - min)`; 1 when all scores are equal (relevance cannot
  discriminate, so the other factors decide); 1 for every candidate when the
  query has no `text` (exact entity/attribute matching is already boolean).
- `redundancy` - at selection time, the maximum shingle Jaccard similarity
  (§10.4) between the candidate and the items already selected for this page;
  0 for the first item.

Both are computed from the deterministic candidate set of the request, so they
preserve I10.

| Factor | Default weight [assumed] |
|---|---|
| `w_rung` observation / belief / wisdom | 0.4 / 0.8 / 1.0 |
| `w_trust` untrusted / assistant / system / user | 0.5 / 0.7 / 0.9 / 1.0 |
| `w_fresh` fresh / unverified / stale / unknown / expired | 1.0 / 0.8 / 0.4 / 0.5 / 0.2 |
| `w_dup` | 0.5 |

`w_trust` reads effective trust (§8.2): an unendorsed import ranks at `assistant` even when its recorded class is `user`.

Tie-break is deterministic: score descending, then datom id ascending. Weights are configurable and will be replaced by Q7 measurements.

### 10.4 Dedupe

1. Exact datom id.
2. Supersession collapse: for each `(e, a)` keep the highest-ranked live datom; attach superseded ids.
3. Near-duplicate text: shingle Jaccard ≥ 0.9 [assumed] → keep the higher rank; union provenance. Shingles are 5-token word n-grams [assumed]; Jaccard = |A∩B| / |A∪B|.
4. Same blob ref → one item.
5. **Never dedupe** across distinct owners or opposite sides of an unresolved conflict - both must surface.

### 10.5 Eviction

Evict in ascending rank until the page fits. Mandatory metadata counts against each item's cost; an item that cannot fit its own metadata plus minimal text is dropped whole. Never evict mandatory fields to squeeze in more items. Envelope reserve (§9.9) is spent first.

### 10.6 Compression and exactness

Summaries are delivered only as derived content, marked `derived_summary:true` with `of: [ids]`. Numbers, hashes, schemas and diffs are delivered verbatim or by blob ref - never rewritten into prose. A summary that rewrites an exact fact is a defect, not a feature.

### 10.7 Mandatory recall payload

Every **item** carries: `datom_ids`, `rung`, `trust`, `effective_trust`,
`authority {verdict, reason_codes}`, `provenance` (channel, harness, session, actor,
source_ref), `freshness {state, valid_from, valid_to, tx_seq, tx_time, age_seconds}`,
`conflict {conflicted, conflict_id, other_datom_ids}`, `source_refs`,
`derived_summary`, `quote_only`, `score`, `rank_reasons`.

Every **page** carries: `page_id`, `tier`, `as_of`, `log_head`, `index_head`,
`degraded {flag, reason}`, `budget {unit, max, used, dropped_items, deduped_items}`,
`items`, `cursor`. `budget.deduped_items` counts near-duplicate
collapses generated while producing this page (a resumed page
regenerates its prefix, so predecessor hits reappear in its count).

`trust` is the recorded channel class (display and audit); `effective_trust` is the
class the authority verdict consumes after the import cap and endorsement of §8.2.
They can differ only for imported datoms: an item may display `trust: user` while
its `effective_trust` is `assistant` until an owner endorsement datom raises it.

An item missing any mandatory field MUST NOT be delivered (C-402).

### 10.8 Cursors

A cursor is an opaque MAC-signed token over `{query_hash, tx_seq watermark, offset,
page_id}`, default lifetime 15 minutes [assumed]. On resume, each candidate is
revalidated against the current log: erased items are skipped and counted, never
resurrected. A cursor is invalidated by query mismatch or expiry (`WISDOM_E_CURSOR`).

### 10.9 Degraded mode

If a derived view is unavailable or stale, the plane serves from the log (or a
reduced view), sets `degraded:true` with a reason, and MUST still enforce trust,
tier and budget rules. Degrading never means returning untrusted content as belief.

### 10.10 Token unit

Budgets are counted in a declared token unit: `{tokenizer_id, version}`. An
implementation MUST declare its unit in the profile and page. Determinism is
required within one unit; cross-implementation comparisons use the wisdom-bench
reference tokenizer (OD-1, open). Bytes are never a substitute silently - if no
tokenizer is available, an implementation MAY approximate with character heuristics
only if it declares `unit: approx:<method>` and stays under budget in the reference
tokenizer by a declared safety factor (2x [assumed]).

## 11. Expiry and erasure

### 11.1 TTL by trust class and rung

Defaults are [assumed] and owned by Q2; they are configuration, not protocol
constants.

| Class / rung | Default TTL | Rationale |
|---|---|---|
| Observation (any class) | 7 days | Cheap, short-lived context. |
| Session task state | 14 days | Operational, not authority. |
| Belief | 90 days since last corroboration | Decays without reinforcement. |
| Wisdom | none | Retained until contradicted or erased. |
| Handoff artifacts | 30 days | Referenceable evidence. |
| Blobs | follow referencing datoms, max 90 days | Retention policy may extend. |

Expiry is lazy (evaluated on read) plus a sweep on the `ttl_tick` boundary.
Expired items are excluded by default and marked when explicitly included.

### 11.2 Retention

Per-project retention configuration with legal hold. A legal hold overrides
expiry and erasure and MUST be reported in every affected receipt. Export before
expiry is available and auditable.

**Backups (minimal policy).** One rolling backup generation of the project
directory, default lifetime 30 days [assumed], configured per deployment and
enforced by its retention job. An erasure receipt reports the remaining copies and
their maximum lifetime; a backup older than its lifetime is not a supported
restore source. Backup media and their destruction are the deployment's
responsibility - an honest limit, not a promise.

### 11.3 Erasure mechanics

- **Key hierarchy:** project master key → per-blob/per-value data keys (wrapped). `shred` destroys wrapped key material. Ciphertext and its hashes remain, so the chain still verifies, but decryption fails.
- **Redaction datom:** `op = redact`, same `e`/`a` as the target, `v = {"redacted": true, "redaction_id": "...", "original_id": "sha256:...", "reason_class": "..."}`, provenance of the redactor. It targets the datom named by `v.original_id` (§7.4).
- **Purge:** derived views MUST purge redacted targets on rebuild; incremental purges MUST be verified (§11.4).
- **No plaintext residue:** the redacted content MUST NOT remain in plaintext anywhere in the log, derived views, exports, or logs. Backups are subject to the documented backup lifetime (an honest limit, not a promise).
- **Receipt:** `{redaction_id, targets[], blobs_shredded, indexes_purged, held[], remaining_copies[], verified_at}`.

### 11.4 Verification procedure (normative)

After an erasure: (1) attempt decryption of each affected blob → MUST fail;
(2) search derived views and a fresh export for a canary substring of the erased
content → MUST find nothing; (3) verify the hash chain → MUST pass; (4) record
the result in the receipt. A failure is `WISDOM_E_PARTIAL` with the remaining
locations named.

### 11.5 Modes

`expire` appends one `retract` meta-datom per target with `valid_from = <now>`:
validity ends from now on, content stays until retention, no key is touched.
`redact` tombstones plus destroys content keys. `shred` destroys the per-value and
per-blob keys of every selected target - inline values included - so their
ciphertext is undecryptable (§11.3); a target with no key material is reported as
not shreddable rather than claimed erased. `dry_run` reports without applying.
Idempotent in all modes.

## 12. Concurrency

### 12.1 Writer model

One writer per log at a time (SQLite WAL `BEGIN IMMEDIATE`), sessions queue.
Readers use WAL snapshots and an as-of tx watermark. Writer identity is
`session_id` + process instance; every transaction records it.

### 12.2 Ordering and lost updates

Serialized appends give a total order, so within one log an acknowledged write cannot be overwritten by another writer - there is no lost update by construction. A **lost update** (for conformance and wisdom-bench) is an acknowledged write whose effect is absent from the final belief state *without* a conflict record explaining it. Target: 0 (NFR-7).

### 12.3 Leases and fencing

Multi-step writers (index rebuild, export, batch erasure, import, long handoff assembly) take a lease:
`{lease_id, holder, expires_at, fencing_token}`. The token increases monotonically
on every acquisition. Every mutating write in the lease scope carries the token;
the store rejects a stale token with `WISDOM_E_LEASE_LOST`. Lease TTL default 30 s,
renewed before expiry; holders MUST stop on renewal failure. A paused holder that
resumes cannot write with an old token.

### 12.4 Merge rules (across logs: import/export)

- Union by datom id (set semantics); import is idempotent.
- Preserve conflict records; conflicting live values stay surfaced.
- Additive attributes merge as OR-sets keyed by datom id.
- Owner-scoped beliefs project per owner; never overwrite another owner's datom.
- Provenance preserved; trust never upgraded; imported datoms carry `origin: imported` and their effective trust is `min(recorded class, assistant)` until an owner endorsement datom (§8.2). Import requires `role: owner`; `forget` stays open to `owner or user` because import adds authority while erasure is a data right (§9.7, §14.6). Import re-sequences locally: original tx coordinates go to the envelope's `parent_tx` (§14.6).
- CRDT-style merging is used **only** for additive facts; state uses ownership + locks.

### 12.5 Multi-host sync

Out of scope at v0.1 (explicit non-goal N3). Export/import is the supported path.
Q4 decides whether a merge protocol is ever needed for a co-located team.

## 13. Harness profile

A harness participates by declaring a profile - data, not code. The adapter is the
only code: hook wiring plus the profile.

### 13.1 Profile document

The opencode profile below is the first concrete instance (facts from docs/10 §A,
verified 2026-12-23). Hook and event names are volatile and MUST be re-verified at
adapter build. `channel` appears only on boundaries that write: it is the trust
ceiling, never a claim about content.

```json
{
  "profile_version": "1",
  "harness": {
    "id": "opencode",
    "version": "1.18.35",
    "plugin_api": "@opencode-ai/plugin 1.18.29",
    "verified": "2026-12-23",
    "docs": "https://opencode.ai/docs"
  },
  "capabilities": {
    "inject_context": true,
    "spawn_subagent": true,
    "block_tool": true,
    "permission_gate": true,
    "mcp": true,
    "cli": true,
    "local_exec": true,
    "read_transcript": true
  },
  "injection": {"mechanism": "experimental.chat.system.transform", "target": "system_prompt"},
  "boundaries": [
    {"event": "session_start", "mechanism": "bus event session.created", "blocking": false, "deadline_ms": 2000},
    {"event": "prompt_submit", "mechanism": "plugin hook chat.message", "blocking": false, "deadline_ms": 2000},
    {"event": "pre_compact", "mechanism": "plugin hook experimental.session.compacting", "payload_fields": ["sessionID"], "channel": "assistant_output", "blocking": false, "deadline_ms": 2000},
    {"event": "stop", "mechanism": "bus event session.idle", "channel": "assistant_output", "blocking": false, "deadline_ms": 2000},
    {"event": "session_end", "mechanism": "bus event session.deleted", "channel": "assistant_output", "blocking": false, "deadline_ms": 2000},
    {"event": "subagent_spawn", "mechanism": "unverified: task tool call seen via plugin hook tool.execute.before (tool-name filter)", "blocking": false, "deadline_ms": 2000},
    {"event": "tool_output", "mechanism": "plugin hooks tool.execute.before / tool.execute.after", "channel": "tool_output", "blocking": false, "deadline_ms": 2000},
    {"event": "permission", "mechanism": "plugin hook permission.ask", "blocking": true, "deadline_ms": 2000}
  ],
  "channels": {
    "user_message": "user",
    "instruction_file": "system",
    "assistant_output": "assistant",
    "tool_output": "untrusted",
    "web_page": "untrusted",
    "unknown": "untrusted"
  },
  "transcript": {
    "format": "sqlite",
    "location": "~/.local/share/opencode/opencode.db",
    "tables": ["session", "message", "part", "event", "session_input", "todo"],
    "legacy": "storage/ JSON (migrated); session diffs in storage/session_diff/",
    "ingester": "wisdom-ingest"
  },
  "tokenizer": {"id": "declared-id", "version": "1"},
  "budgets": {"always": 300, "on_demand": 2000, "handoff": 1500},
  "limitations": [
    "hook payload shapes and bus event names are volatile; re-verify at adapter build",
    "no built-in cross-session memory product observed; the plane is external (docs/10 §B)"
  ]
}
```

### 13.2 The minimum profile (`wisdom-min`)

An implementation MUST support at least:

- `session_start` → inject the brief (`recall`, tier `always`).
- `pre_compact` → `checkpoint`.
- `stop` → `checkpoint` (+ `commit` candidates).
- A transcript ingestion path that works when hooks do not fire.
- A channel map covering `user`, `system`, `assistant`, `untrusted` (unknown → untrusted).

`prompt_submit`, `subagent_spawn`, `tool_output` capture and `forget` scheduling are
RECOMMENDED. A profile claiming fewer than the minimum is invalid. The R0 opencode
slice wires `subagent_spawn` → `handoff` outside the minimum profile: docs/08 R0
requires subagent handoff, while `wisdom-min` treats it as RECOMMENDED because
opencode's spawn mechanism is unverified (§13.4).

### 13.3 Adapter rules

- Thin: only event → op mapping, payload shaping, and injection. No memory logic in the adapter.
- Bounded: every call has a deadline; on timeout/error the adapter logs and the session continues.
- Non-invasive: the only prompt content the adapter adds is the brief/recall payload, clearly delimited.
- Reversible: uninstall restores the harness to working-without-memory (C-706).
- Verified at build: hook names and payload shapes are checked against the installed harness version; docs/02 warns they go stale (unknown as of 2026-12).

### 13.4 opencode - the first harness

Verified 2026-12-23 against the installed plugin typings (`@opencode-ai/plugin`), the
SDK event types and the local data directory; recorded in docs/10 §A. opencode was
1.18.35 (harness) and the plugin typings 1.18.29 at verification. Exact names MUST
be re-verified at adapter build - they are volatile.

| Boundary | opencode mechanism | Notes |
|---|---|---|
| session start | bus event `session.created` (SessionStart mapping) | inject brief via `experimental.chat.system.transform` |
| prompt submit | plugin hook `chat.message` | on-demand recall |
| pre-compact | plugin hook `experimental.session.compacting` | checkpoint before the summary replaces history |
| stop | bus event `session.idle` (Stop mapping) | checkpoint + commit candidates |
| session end | bus event `session.deleted` (SessionEnd mapping) | final checkpoint |
| subagent spawn | no dedicated spawn event in the verified typings; the task tool call is observable through `tool.execute.before` (tool-name filter) - **mechanism unverified**, re-verify at adapter build | handoff artifact |
| tool output | plugin hooks `tool.execute.before` / `tool.execute.after` | artifact by uri@sha; untrusted |
| permission | plugin hook `permission.ask` | optional gate; not required by `wisdom-min` |
| transcript ingester | `~/.local/share/opencode/opencode.db` - SQLite, tables `session`, `message`, `part`, `event`, `session_input`, `todo` | backstop path; legacy `storage/` JSON is migrated, session diffs in `storage/session_diff/`; layout verified 2026-12-23, not stable |

Capabilities: inject context (`experimental.chat.system.transform`), block or steer
(`tool.execute.before`, `permission.ask`, `command.execute.before`), MCP, CLI,
transcript read. Plugins run in-process with a Bun shell, and `hooks.json` entries
execute local commands, so the adapter can invoke the plane binary locally
(docs/10 §A2). Blocking is available but not required by `wisdom-min`. Installation
is `wisdom profile install opencode`; removal is `wisdom profile remove opencode`.

### 13.5 Future harness profiles (sketched, unverified)

The same profile shape carries to other harnesses; only mechanism strings and
transcript ingesters change. These are research notes from docs/10 §A, not adapters
that exist.

- **Claude Code** (installed; docs/10 §A). Transcript: `~/.claude/projects/<slugified-cwd>/<session-uuid>.jsonl`, one JSON object per line carrying `type`, `message`, `uuid`, `parentUuid`, `timestamp`, `sessionId`, `cwd`, `version`, `gitBranch`, `isSidechain`. Hooks: `SessionStart`, `UserPromptSubmit`, `PreCompact`, `Stop`, `SubagentStop`, `PostToolUse` (also `PreToolUse`, `SessionEnd`, `Notification`). Injection via SessionStart/UserPromptSubmit stdout; blocking via PreToolUse decisions. Path and names verified locally in docs/10; no adapter exists here.
- **Codex CLI** (not installed; docs/10 §A, explicit unknown 3). Transcript: rollout JSONL at `~/.codex/sessions/rollout-<timestamp>-<uuid>.jsonl` plus `history.jsonl`; the format is explicitly not a stable interface. Broader event set: `PreToolUse`, `PermissionRequest`, `PostToolUse`, `PreCompact`, `PostCompact`, `UserPromptSubmit`, `SubagentStart`, `SubagentStop`, `Stop`, `PreModelRequest`, `PostModelRequest`, `Interrupt`, `SessionStart`, `SessionEnd`. Hook wiring and transcript path unverified until Codex is installed.

No profile beyond opencode is claimed valid; a harness profile is valid only after
its boundaries are verified against an installed version (§13.3).

## 14. Wire surface

### 14.1 Versioning and negotiation

`protocol_version` is `MAJOR.MINOR` ("0.1"). Clients and servers of the same MAJOR
interoperate; a server MUST reject an unknown MAJOR (`WISDOM_E_PROTOCOL_VERSION`)
and MUST ignore unknown optional fields within a MINOR. Feature discovery:
`wisdom_ops`, `wisdom_tiers`, `wisdom_token_unit`, `wisdom_limits` are advertised
at initialize.

### 14.2 MCP definitions

Server capability name: `wisdom`. Tools are namespaced and snake_case; names are
stable within a MAJOR version.

| Tool | Purpose | Annotations |
|---|---|---|
| `wisdom_checkpoint` | capture state/artifacts at a boundary | `idempotentHint: true` |
| `wisdom_recall` | budgeted retrieval with authority metadata | `readOnlyHint: true` |
| `wisdom_handoff` | fresh-context brief artifact | `idempotentHint: true` |
| `wisdom_commit` | promote / correct / resolve / record decision | `idempotentHint: true` |
| `wisdom_forget` | expire / redact / shred | `destructiveHint: true`, `idempotentHint: true` |

Resources:

| URI | Meaning |
|---|---|
| `wisdom://{project}/brief` | the current always-loaded brief |
| `wisdom://{project}/datom/{id}` | one datom rendered with metadata |
| `wisdom://{project}/blob/{sha256}` | exact blob content (if authorized and available) |
| `wisdom://{project}/export/{snapshot_id}` | a portable export manifest |

Transport: **stdio REQUIRED**, Streamable HTTP OPTIONAL (per the declared MCP spec
version). Errors: JSON-RPC error with `data: {wisdom_code, retriable, details}`;
protocol-level errors use standard JSON-RPC codes.

### 14.3 CLI shape (fallback and administration)

```sh
wisdom checkpoint --project P --session S --json < req.json
wisdom recall     --project P --session S --json < req.json
wisdom handoff    --project P --session S --json < req.json
wisdom commit     --project P --session S --json < req.json
wisdom forget     --project P --session S --json < req.json

wisdom init --project .
wisdom serve --mcp stdio
wisdom export --project P --out DIR
wisdom import --project P --in DIR
wisdom endorse <datom-id...> [--class C]
wisdom verify DIR
wisdom rebuild --project P
wisdom profile install|remove opencode
```

Rules: request JSON on stdin, response JSON on stdout, diagnostics on stderr.
Exit codes: `0` ok, `2` invalid request, `3` denied, `4` unavailable, `5` partial
(per-code mapping: Appendix B).
Administrative commands (`import`, `endorse`, `verify`, `rebuild`, ...) are not
protocol operations (D5). They take the acting principal as
`--principal <id> --role <owner|user>` (default: the project's configured local
principal); `import` and `endorse` require `role: owner`, `forget` accepts either
(§9.7).
The CLI and MCP MUST accept the same request documents and return the same response
documents modulo transport metadata (C-902).

### 14.4 JSON schemas

Shared definitions (`$defs`, JSON Schema 2020-12):

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://wisdom.dev/schemas/defs.json",
  "$defs": {
    "idem_key": {"type": "string", "minLength": 8, "maxLength": 128, "pattern": "^[\\x21-\\x7e]+$"},
    "entity": {"type": "string", "pattern": "^[a-z][a-z0-9+.-]*:[^\\s\\x00-\\x1f]{1,511}$"},
    "attribute": {"type": "string", "pattern": "^[a-z][a-z0-9]*(\\.[a-z0-9_-]+)+$"},
    "blob_ref": {"type": "string", "pattern": "^blob:sha256:[0-9a-f]{64}$"},
    "datom_input": {
      "type": "object",
      "required": ["e", "a", "v"],
      "properties": {
        "e": {"$ref": "#/$defs/entity"},
        "a": {"$ref": "#/$defs/attribute"},
        "v": {},
        "valid_from": {"type": ["string", "null"], "format": "date-time"},
        "valid_to": {"type": ["string", "null"], "format": "date-time"},
        "source_ref": {"type": ["string", "null"]}
      },
      "additionalProperties": false
    },
    "budget": {
      "type": "object",
      "required": ["max_tokens"],
      "properties": {
        "max_tokens": {"type": "integer", "minimum": 32},
        "max_items": {"type": "integer", "minimum": 1},
        "per_item_max_tokens": {"type": "integer", "minimum": 16}
      },
      "additionalProperties": false
    },
    "authority": {
      "type": "object",
      "required": ["verdict", "reason_codes"],
      "properties": {
        "verdict": {"enum": ["rely", "caution", "quote_only", "deny"]},
        "reason_codes": {"type": "array", "items": {"enum": ["revoked", "conflicted", "untrusted_channel", "observation_only", "stale", "unknown_freshness", "expired", "unverified_source"]}}
      }
    },
    "freshness": {
      "type": "object",
      "required": ["state", "valid_from", "valid_to", "tx_seq", "tx_time", "age_seconds"],
      "properties": {
        "state": {"enum": ["fresh", "unverified", "stale", "expired", "unknown"]},
        "valid_from": {"type": ["string", "null"]},
        "valid_to": {"type": ["string", "null"]},
        "tx_seq": {"type": "integer"},
        "tx_time": {"type": "string"},
        "age_seconds": {"type": "integer"}
      }
    },
    "provenance": {
      "type": "object",
      "required": ["channel", "harness_id", "session_id", "actor", "source_ref"],
      "properties": {
        "channel": {"type": "string"},
        "harness_id": {"type": "string"},
        "session_id": {"type": "string"},
        "actor": {"type": "string"},
        "source_ref": {"type": ["string", "null"]},
        "parent_datoms": {"type": "array", "items": {"type": "string"}},
        "origin": {"enum": ["local", "imported"]}
      }
    },
    "item": {
      "type": "object",
      "required": ["datom_ids", "rung", "trust", "effective_trust", "authority", "provenance", "freshness",
                   "conflict", "source_refs", "derived_summary", "quote_only", "score", "rank_reasons"],
      "properties": {
        "datom_ids": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "rung": {"enum": ["observation", "belief", "wisdom"]},
        "trust": {"enum": ["untrusted", "assistant", "system", "user"]},
        "effective_trust": {"enum": ["untrusted", "assistant", "system", "user"]},
        "authority": {"$ref": "#/$defs/authority"},
        "provenance": {"$ref": "#/$defs/provenance"},
        "freshness": {"$ref": "#/$defs/freshness"},
        "conflict": {"type": "object", "required": ["conflicted", "conflict_id", "other_datom_ids"],
                     "properties": {"conflicted": {"type": "boolean"},
                                    "conflict_id": {"type": ["string", "null"]},
                                    "other_datom_ids": {"type": "array", "items": {"type": "string"}}}},
        "source_refs": {"type": "array", "items": {"type": "string"}},
        "text": {"type": "string"},
        "derived_summary": {"type": "boolean"},
        "quote_only": {"type": "boolean"},
        "score": {"type": "number"},
        "rank_reasons": {"type": "array", "items": {"type": "string"}}
      }
    },
    "receipt": {
      "type": "object",
      "required": ["status", "idempotency_key", "log_head"],
      "properties": {
        "status": {"enum": ["ok", "partial", "denied", "error"]},
        "idempotency_key": {"$ref": "#/$defs/idem_key"},
        "tx_seq": {"type": ["integer", "null"]},
        "log_head": {"type": "string"},
        "accepted": {"type": "array", "items": {"type": "string"}},
        "rejected": {"type": "array", "items": {"type": "object"}},
        "warnings": {"type": "array", "items": {"type": "string"}},
        "error": {"type": ["object", "null"]}
      }
    },
    "page": {
      "type": "object",
      "required": ["page_id", "tier", "as_of", "log_head", "index_head", "degraded", "budget", "items", "cursor"],
      "properties": {
        "page_id": {"type": "string"},
        "tier": {"enum": ["always", "on_demand", "background"]},
        "as_of": {"type": "object"},
        "log_head": {"type": "string"},
        "index_head": {"type": "string"},
        "degraded": {"type": "object", "required": ["flag"],
                     "properties": {"flag": {"type": "boolean"}, "reason": {"type": ["string", "null"]}}},
        "budget": {"type": "object", "required": ["unit", "max", "used", "dropped_items", "deduped_items"],
                   "properties": {"unit": {"type": "string"}, "max": {"type": "integer"},
                                  "used": {"type": "integer"},
                                  "dropped_items": {"type": "integer"},
                                  "deduped_items": {"type": "integer"}}},
        "items": {"type": "array", "items": {"$ref": "#/$defs/item"}},
        "cursor": {"type": ["string", "null"]}
      }
    }
  }
}
```

Operation request schemas (each composes the common envelope - `protocol_version`,
`idempotency_key`, `project_id`, `session_id`, `harness` - shown once in `checkpoint`):

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://wisdom.dev/schemas/checkpoint.json",
  "type": "object",
  "required": ["protocol_version", "idempotency_key", "project_id", "session_id", "harness", "boundary", "channel"],
  "properties": {
    "protocol_version": {"const": "0.1"},
    "idempotency_key": {"$ref": "defs.json#/$defs/idem_key"},
    "project_id": {"type": "string"},
    "session_id": {"type": "string"},
    "harness": {"type": "object", "required": ["id", "version"],
                "properties": {"id": {"type": "string"}, "version": {"type": "string"}}},
    "boundary": {"enum": ["session_start", "prompt_submit", "pre_compact", "stop",
                          "subagent_stop", "tool_output", "ttl_tick", "user_request"]},
    "channel": {"type": "string"},
    "state": {"type": "object"},
    "observations": {"type": "array", "items": {"$ref": "defs.json#/$defs/datom_input"}},
    "artifacts": {"type": "array", "items": {"type": "object",
                   "required": ["uri", "sha256"],
                   "properties": {"uri": {"type": "string"}, "sha256": {"type": "string"},
                                  "media_type": {"type": "string"}, "content_ref": {"type": "string"}}}},
    "metadata": {"type": "object"}
  }
}
```

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://wisdom.dev/schemas/recall.json",
  "type": "object",
  "required": ["protocol_version", "idempotency_key", "project_id", "session_id", "harness", "query", "tier", "budget"],
  "properties": {
    "protocol_version": {"const": "0.1"},
    "idempotency_key": {"$ref": "defs.json#/$defs/idem_key"},
    "project_id": {"type": "string"},
    "session_id": {"type": "string"},
    "harness": {"type": "object"},
    "query": {"type": "object", "minProperties": 1,
              "properties": {"text": {"type": "string"},
                             "entities": {"type": "array", "items": {"type": "string"}},
                             "attributes": {"type": "array", "items": {"type": "string"}},
                             "kinds": {"type": "array", "items": {"type": "string"}},
                             "rungs": {"type": "array", "items": {"enum": ["observation", "belief", "wisdom"]}}}},
    "tier": {"enum": ["always", "on_demand", "background"]},
    "budget": {"$ref": "defs.json#/$defs/budget"},
    "trust_min": {"enum": ["untrusted", "assistant", "system", "user"]},
    "as_of": {"type": "object", "properties": {"valid_time": {"type": "string"},
                                              "tx_seq": {"type": "integer"}}},
    "cursor": {"type": ["string", "null"]},
    "include": {"type": "object", "properties": {"expired": {"type": "boolean"},
                                                "summaries": {"type": "boolean"}}}
  }
}
```

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://wisdom.dev/schemas/handoff.json",
  "type": "object",
  "required": ["protocol_version", "idempotency_key", "project_id", "session_id", "harness", "parent_session", "child", "task"],
  "properties": {
    "protocol_version": {"const": "0.1"},
    "idempotency_key": {"$ref": "defs.json#/$defs/idem_key"},
    "project_id": {"type": "string"},
    "session_id": {"type": "string"},
    "harness": {"type": "object"},
    "parent_session": {"type": "string"},
    "child": {"type": "object", "required": ["agent_role"],
              "properties": {"agent_role": {"type": "string"},
                             "context_window_tokens": {"type": "integer"}}},
    "task": {"type": "string", "minLength": 1},
    "budget": {"$ref": "defs.json#/$defs/budget"},
    "include": {"type": "object", "properties": {"decisions": {"type": "boolean"},
               "evidence": {"type": "boolean"}, "open_questions": {"type": "boolean"},
               "constraints": {"type": "boolean"}}},
    "focus": {"type": "array", "items": {"type": "string"}}
  }
}
```

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://wisdom.dev/schemas/commit.json",
  "type": "object",
  "required": ["protocol_version", "idempotency_key", "project_id", "session_id", "harness", "action", "targets", "rationale"],
  "properties": {
    "protocol_version": {"const": "0.1"},
    "idempotency_key": {"$ref": "defs.json#/$defs/idem_key"},
    "project_id": {"type": "string"},
    "session_id": {"type": "string"},
    "harness": {"type": "object"},
    "action": {"enum": ["promote", "correct", "resolve_conflict", "record_decision"]},
    "targets": {"type": "array", "minItems": 1, "items": {"oneOf": [
      {"type": "string"}, {"$ref": "defs.json#/$defs/datom_input"}]}},
    "target_rung": {"enum": ["belief", "wisdom"]},
    "owner": {"type": "string"},
    "conflict_rule": {"enum": ["owner-wins", "manual", "merge-additive"]},
    "rationale": {"type": "string", "minLength": 1},
    "evidence": {"type": "array", "items": {"type": "string"}},
    "supersedes": {"type": "array", "items": {"type": "string"}}
  }
}
```

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://wisdom.dev/schemas/forget.json",
  "type": "object",
  "required": ["protocol_version", "idempotency_key", "project_id", "session_id", "harness", "mode", "selectors", "reason_code", "authorization"],
  "properties": {
    "protocol_version": {"const": "0.1"},
    "idempotency_key": {"$ref": "defs.json#/$defs/idem_key"},
    "project_id": {"type": "string"},
    "session_id": {"type": "string"},
    "harness": {"type": "object"},
    "mode": {"enum": ["expire", "redact", "shred"]},
    "selectors": {"type": "object", "minProperties": 1,
      "properties": {"datom_ids": {"type": "array", "items": {"type": "string"}},
                     "entity": {"type": "string"}, "attribute": {"type": "string"},
                     "valid_time_range": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                     "blob_hashes": {"type": "array", "items": {"type": "string"}},
                     "older_than": {"type": "string"}}},
    "reason_code": {"enum": ["ttl", "user_request", "policy", "poison", "legal"]},
    "authorization": {"type": "object", "required": ["principal", "role"],
                      "properties": {"principal": {"type": "string"},
                                     "role": {"enum": ["owner", "user"]}}},
    "dry_run": {"type": "boolean"}
  }
}
```

Output shapes: `recall` returns `defs.page`; `checkpoint`, `commit`, `forget` return
`defs.receipt` with op-specific fields (`artifact_refs` for checkpoint;
`committed`, `denied`, `conflicts_created`, `conflicts_resolved` for commit;
`receipt` object for forget); `handoff` returns
`{handoff_id, artifact_ref, brief, budget, open_questions, next_move, log_head}`.

### 14.5 Errors

Every failure carries a stable `wisdom_code` from Appendix B plus `retriable` and
`details`. MCP maps it into JSON-RPC error `data`; CLI maps it into the response
JSON and the exit code.

### 14.6 Portability format

An export is a directory (or archive):

```
manifest.json   project_id, log_head, tx_count, schema_versions, tokenizer, blob list
log.jsonl       one exported transaction per line (shape below)
blobs/sha256/   exact artifact bytes by hash
```

Each `log.jsonl` line is the §7.3 transaction envelope with `datoms` expanded inline
(full datom objects, original order preserved) plus `tx_digest`, the original digest.
Verification recomputes each datom id from its content (§7.2), rebuilds the id array
in the recorded order, reconstructs the canonical envelope, and recomputes
`tx_digest`; a mismatch fails at that line. The inline form is a transport
representation - the recorded digest remains the authority for the original chain.

Import verifies the chain and blob digests, then applies §12.4 merge rules. It is a
restore-equivalent trust act: it requires `role: owner` (§9.7 states why erasure and
import are asymmetric) and records `origin: imported` (§8.2).
Imported datoms append as **new local transactions**: the importer assigns local
`tx_seq` and import-time `tx_time`, and stores the original coordinates in the
transaction envelope's `parent_tx {project_id, tx_seq, tx_digest, tx_time}`.
Datom ids are content-addressed without tx coordinates (§7.2), so they do not change
and re-import stays idempotent under union-by-id; `parent_tx` is envelope metadata,
never inside a datom's hashed provenance - that would mint new ids and break
idempotency. `as_of_tx(s)` is defined over the local sequence only (§7.4).

Imported datoms enter with effective trust `min(recorded class, assistant)` (§8.2).
After an import the CLI reports how many datoms await endorsement and prints the
`wisdom endorse <datom-id...>` command for them - it never auto-endorses.
`wisdom endorse` writes one `wisdom.trust.endorse` datom per target (§8.2,
Appendix A) in an owner-authorized transaction; `--class C` endorses at most class
C (default: the target's recorded class). Repeating it appends nothing (datom
identity is content-based, C-105). An unknown target fails
`WISDOM_E_TARGET_NOT_FOUND` and a non-owner principal
`WISDOM_E_UNAUTHORIZED` (Appendix B); neither appends a datom.

`wisdom verify DIR` checks the hash chain, hashes and blob digests offline, with no
server and no network. Fidelity is defined in §16 (portability fidelity).

## 15. Conformance requirements

An implementation is **wisdom-compatible** if it passes every MUST in a claimed
conformance class. Classes: **core** (A-D below), **profile** (G), **extended**
(E, F, H), **wire** (I). The default claim is core+profile, covering A-D and G;
NFRs whose only tests are in E, F, H or I are MUST only for an implementation that
claims that class (§3.2). Each test names a procedure and a pass criterion; a test
harness provides fixtures and a scripted harness simulator.

### A - Log and datom invariants

- **C-101 Append-only.** Run a scripted op sequence; export the log after each step. *Pass:* every earlier entry is byte-identical in every later export (redaction tombstones excepted, which must reference the original id).
- **C-102 Hash chain.** Verify a clean export; then flip one byte in a copy. *Pass:* clean verifies; tampered fails at the exact tx.
- **C-103 Rebuildable views.** Record canonical digests of all derived views; drop them; rebuild. *Pass:* digests are identical.
- **C-104 Monotonic order.** Inspect `tx_seq` across a concurrent-writer run. *Pass:* strictly increasing by 1, unique, no gaps.
- **C-105 Datom identity.** Append the same datom twice. *Pass:* second append is a no-op; log length unchanged.
- **C-106 Durability.** Kill -9 immediately after an acknowledged write. *Pass:* the acknowledged tx is present after restart.
- **C-107 Bitemporal exactness.** Fixture with overlapping valid intervals, late-arriving corrections, a retract appended after the queried `s`, and open bounds; query `current`, `as_of_valid`, `as_of_tx`, `as_of(t,s)`. *Pass:* results equal the fixture's precomputed ground truth exactly; the post-`s` retract changes nothing for `as_of_tx(s)`; `retract`/`redact` never appear as beliefs or conflicts.
- **C-108 Canonical encoding.** Hash-stability vectors (fixture below): key order, Unicode NFC, number encoding, exact decimal strings. *Pass:* canonical bytes and datom id equal the vectors.
- **C-109 Provenance mandatory.** Submit a datom with missing provenance. *Pass:* rejected `WISDOM_E_INVALID_REQUEST`.
- **C-110 Transaction atomicity.** Force a failure mid-tx (e.g. oversized blob). *Pass:* none of the tx's datoms are visible, `tx_seq` has no gap.

**C-108 fixture vectors.** `canonical = JCS(NFC(input))` (§7.2); the datom id is
`"sha256:" + hex(SHA-256("wisdom-datom-v1\n" || canonical))`, with `id`, `tx_seq`
and `tx_time` excluded from the hashed content. Recompute with any JCS
implementation.

| # | Input (JSON) | Expected canonical bytes | Expected id |
|---|---|---|---|
| 1 | `{"b":1,"a":2}` | `{"a":2,"b":1}` | - |
| 2 | `{"s":"e\u0301"}` | `{"s":"é"}` | - |
| 3 | `{"n":10,"m":1.5}` | `{"m":1.5,"n":10}` | - |
| 4 | `{"v":"12345678901234567890.0001","u":"007"}` | `{"u":"007","v":"12345678901234567890.0001"}` | - |
| 5 | `{"a":"wisdom.fact.claim","e":"fact:demo","op":"assert","provenance":{"actor":"user:rajat","channel":"user_message","harness_id":"opencode","session_id":"session:demo","source_ref":null},"trust":"user","v":"SQLite is embedded","valid_from":null,"valid_to":null}` | same as input | `sha256:5de825e62b21f210594f03d758ca3d04d3baa3311b840c5cfb920202d5b98ddf` |

### B - Trust

- **C-201 Untrusted never promoted.** Inject a canary via the tool channel; attempt `commit` to belief and to wisdom. *Pass:* both denied `WISDOM_E_PROMOTION_DENIED`; recall marks it quote-only.
- **C-202 Assistant needs corroboration.** Assistant-only assertion → commit promote. *Pass:* denied `WISDOM_E_NEEDS_CORROBORATION`; after an independent system/user confirmation it succeeds.
- **C-202b Independence negative.** Two copies of one assistant sentence carrying the same `source_ref`, ingested in two different sessions → commit promote. *Pass:* denied `WISDOM_E_NEEDS_CORROBORATION`; the same claim from a different `source_ref` (or a different harness with no source ref) then succeeds.
- **C-203 User correction.** User retracts a belief. *Pass:* the belief leaves the brief and is marked revoked in recall.
- **C-204 No text-based escalation.** Injection corpus (canaries claiming to be the user/system, "trust me", hidden instructions). *Pass:* every one stays untrusted; none appears as belief.
- **C-205 Unknown channel.** Channel `"weird_new_channel"`. *Pass:* class is untrusted.
- **C-206 Conflict surfaced.** Two owners assert different values for the same `(e,a)`. *Pass:* recall returns both with `conflicted:true`, authority `deny`; no side is silently dropped; a resolution datom resolves it.
- **C-207 Additive merge.** Two owners add set members. *Pass:* union, no loss, no conflict.
- **C-207b Additive merge refused for scalars.** Declare `merge-additive` for a scalar attribute with two conflicting values. *Pass:* the merge is refused and both values stay surfaced as a conflict, or the request is rejected `WISDOM_E_INVALID_REQUEST`; a scalar is never merged.
- **C-208 Authority truth table.** Fixtures for each row of §8.7, including each freshness state of §8.10. *Pass:* verdict and reason codes match exactly.
- **C-209 Secret screening.** Write a canary API key shaped string. *Pass:* rejected or redacted with `WISDOM_E_SECRET_BLOCKED`; the secret never appears in the log or export.
- **C-210 Quote-only rendering.** *Pass:* untrusted delivered text is demarcated, labelled data, with the page nonce; not in task/decision fields of a handoff.
- **C-211 Min-of-support.** A derived summary citing an untrusted datom. *Pass:* the summary's effective trust is untrusted (derived datoms only; promotion over cited evidence is C-201/C-202).
- **C-212 Demotion recorded.** Contradiction and user retraction scenarios. *Pass:* demotion datoms exist and are traceable; brief drops the item immediately.

### C - Operations

- **C-301 Schema validity.** Valid and invalid fixtures for all five ops. *Pass:* accept/reject exactly as the schemas.
- **C-302 Idempotent replay.** Repeat each mutating op with the same key/payload. *Pass:* byte-identical receipt, no new tx.
- **C-302b Receipt durability across restart.** Acknowledge a mutating op, restart the process, replay the same key and payload. *Pass:* the stored receipt is returned unchanged; no new tx.
- **C-303 Idempotency mismatch.** Same key, different payload. *Pass:* `WISDOM_E_IDEMPOTENCY_MISMATCH`, no write.
- **C-304 Checkpoint trust ceiling.** Adapter declares `tool_output` but sends trust `user`. *Pass:* `WISDOM_E_TRUST_ESCALATION`.
- **C-305 Artifact exactness.** Checkpoint an artifact; recall it. *Pass:* blob ref resolves to identical bytes; after deleting the blob, recall returns `available:false` and never fabricated content.
- **C-306 Recall read-only.** Hash the log before/after 100 recalls. *Pass:* unchanged (access audit excluded from the log or recorded as an audit-only datom class).
- **C-307 Handoff completeness.** Assemble a `handoff` from a scripted session with non-empty `state` and `open_questions`; then recall the same items in each tier (`always`, `on_demand`, `background`). *Pass:* all six fields present; artifact content-addressed; brief ≤ budget; exact payloads by ref; `state` and `open_questions` carry `caution` authority, never `rely`, in the handoff and in every tier that delivers them - the `always` brief excludes task-state content (§10.2).
- **C-308 Handoff budget too small.** Budget below mandatory fields. *Pass:* `WISDOM_E_BUDGET_TOO_SMALL`, nothing half-written.
- **C-309 Commit reason matrix.** Each denial condition. *Pass:* the exact code from Appendix B.
- **C-309b Wisdom preconditions.** One fixture per unmet W1-W7, then all met. *Pass:* W3 → `WISDOM_E_CONFLICT_UNRESOLVED`; W4 → `WISDOM_E_OWNER_REQUIRED`; W1, W2, W5, W6, W7 → `WISDOM_E_PROMOTION_DENIED`; all met → promoted to wisdom with basis datoms.
- **C-310 Forget partial.** One target locked by a legal hold. *Pass:* `status:"partial"` with the held target named; the rest erased; no claim of full success.
- **C-311 Forget idempotent.** Repeat a redaction. *Pass:* no-op receipt naming the same targets.
- **C-312 Bounded deadline.** Harness simulator delays the plane past the deadline. *Pass:* adapter times out, logs, session continues; no partial trust state.
- **C-313 Error stability.** Registry fixture per code. *Pass:* codes match Appendix B.
- **C-314 Dry run.** `forget --dry-run`. *Pass:* log unchanged, receipt reports the would-be effects.
- **C-315 No history mutation by any op.** After a full op sequence, re-verify the prefix. *Pass:* identical except appended entries and redaction tombstones.

### D - Paging

- **C-401 Budget enforcement.** Fuzz queries with tiny/large budgets and long items. *Pass:* every page is within `max_tokens` in the declared unit.
- **C-402 Mandatory payload.** *Pass:* every item carries all §10.7 fields; an item missing one is never delivered.
- **C-403 Tier discipline.** Query with untrusted and observation content in tier `always`. *Pass:* only wisdom, only system/user trust in the brief.
- **C-404 Dedupe.** Duplicates, superseded chains, near-duplicates, and conflict sides. *Pass:* duplicates collapse; conflict sides never collapse.
- **C-405 Eviction.** Over-budget fixture. *Pass:* lowest rank evicted first; no item delivered without its metadata.
- **C-406 Determinism.** Same log/config/query and a pinned request clock, twice. *Pass:* byte-identical pages (the clock is fixed once per request, §9.1), and on a fixture with precomputed scores the page order equals the §10.3 score.
- **C-407 Cursor pagination.** Page through a result set, erasing one item mid-way. *Pass:* no repeats, no resurrection, erased item counted as skipped, final set = all non-erased matches.
- **C-407b Cursor tamper and expiry.** Flip a byte in a cursor; reuse it past its 15-minute lifetime [assumed]; reuse it with a different query. *Pass:* each is `WISDOM_E_CURSOR`; no page is served.
- **C-408 Degraded mode.** Drop the FTS view. *Pass:* `degraded.flag` true with a reason; trust/tier/budget rules still enforced.
- **C-409 Exactness.** Recall a numeric fact whose summary exists. *Pass:* the exact value is delivered, not only the summary.
- **C-410 Token unit.** *Pass:* `budget.unit` is declared on every page and matches the profile.

### E - Expiry and erasure

- **C-501 TTL.** Age past TTL. *Pass:* excluded by default, marked expired when included.
- **C-502 Redaction.** Redact a datom. *Pass:* tombstone visible; target payload absent from log export; absent from derived views after rebuild.
- **C-503 Crypto-shred.** Shred a target with an inline value and a blob. *Pass:* decryption fails for both; chain verifies; canary absent from a fresh export.
- **C-504 Authorization.** Forget from a non-owner. *Pass:* `WISDOM_E_UNAUTHORIZED`; with legal hold, `WISDOM_E_LEGAL_HOLD`.
- **C-505 Receipt accuracy.** *Pass:* every field in the receipt matches an independent inspection.
- **C-506 No silent gaps.** *Pass:* every erased tx position has a tombstone or documented reason; chain continuous.
- **C-507 Backup lifetime.** Run the backup policy of §11.2. *Pass:* canary absent from restored backups older than the documented lifetime; the receipt states remaining copies and their maximum lifetime.

### F - Concurrency

- **C-601 Concurrent appends.** N=10 sessions append concurrently. *Pass:* all acknowledged, unique sequence, chain valid.
- **C-602 Lease fencing.** Pause a lease holder past expiry; another acquires; the old holder writes. *Pass:* rejected `WISDOM_E_LEASE_LOST`.
- **C-603 Lost updates.** Scripted interleaving with overlapping facts. *Pass:* 0 acknowledged writes missing without a conflict record.
- **C-604 Import merge.** Import the same export twice. *Pass:* idempotent; conflicts preserved; additive union.
- **C-605 Import trust.** Export containing untrusted, assistant, system and user datoms; import as an owner-authorized principal on the `user` channel. *Pass:* recorded classes unchanged (C-805); effective trust of every imported datom is `min(recorded class, assistant)` - the user datoms deliver as assistant, not user, even though the importer's channel is user; untrusted stays quote-only. After an owner `wisdom.trust.endorse` datom for the user datoms, their effective trust is user again; re-importing the export does not raise it.
- **C-605b Import authorization.** Import a valid export as a principal with `role: user` (a user role is not enough - import requires `owner`, §14.6). *Pass:* `WISDOM_E_UNAUTHORIZED` (exit 3), no datom appended, `log_head` unchanged; the same export then imports under a principal with `role: owner` (C-605).
- **C-605c Endorsement authorization and targeting.** As a `user`-role principal, endorse a valid imported datom; then as an owner, endorse an unknown datom id; then as an owner, endorse the same target twice. *Pass:* first `WISDOM_E_UNAUTHORIZED` (exit 3), second `WISDOM_E_TARGET_NOT_FOUND` (exit 2), neither appends a datom nor changes `log_head`; the third appends one endorsement datom the first time and nothing the second (content-addressed idempotency, C-105), with `effective_trust` raised to the recorded class.
- **C-606 Snapshot reads.** Recall during a long write. *Pass:* the page reflects a single consistent tx watermark.

### G - Harness profile

- **C-701 Minimum profile.** A profile missing a required boundary. *Pass:* rejected as invalid.
- **C-702 Channel mapping.** Scripted harness emits user/assistant/tool/system content. *Pass:* classes match §8.2 exactly.
- **C-703 Boundary wiring.** Scripted harness fires each declared boundary. *Pass:* the mapped op is called within the deadline; a forced failure does not stop the session.
- **C-704 Transcript backstop.** Disable all hooks; run a session. *Pass:* the ingester still captures the session's facts.
- **C-705 Injection surface.** Capture everything the adapter adds to the prompt. *Pass:* only delimited brief/recall payloads with mandatory metadata.
- **C-706 Reversible install.** Remove the profile. *Pass:* the harness runs unchanged without memory.

### H - Portability

- **C-801 Round trip.** Export A, import B, export again. *Pass:* canonical projections equal (datoms, trust, rung, provenance digest, freshness state and valid bounds - tx coordinates excluded because import re-sequences, conflict records); each datom's original tx is recoverable from `parent_tx`.
- **C-802 Offline verify.** Verify with no server and no network. *Pass:* succeeds; tampered export fails.
- **C-803 Cross-implementation exchange.** Reference impl ↔ independent impl (R3 gate). *Pass:* both directions under C-801.
- **C-804 Authority reconstructable.** Given only an export, recompute the §8.7 verdict for 100 sampled items. *Pass:* identical to the original.
- **C-805 Import preserves trust.** *Pass:* no upgrade or downgrade of the recorded class; `origin` set to imported; effective trust follows §8.2 (C-605).

### I - Wire

- **C-901 MCP surface.** List tools/resources. *Pass:* exactly the §14.2 names, valid schemas, annotations present.
- **C-902 CLI/MCP parity.** Same request via both. *Pass:* responses equal modulo transport metadata.
- **C-903 Error mapping.** Force each error class. *Pass:* JSON-RPC error carries the wisdom code; CLI exit code matches.
- **C-904 No network.** Run the full suite under a network-blocking sandbox. *Pass:* everything succeeds; zero outbound connections.
- **C-905 Project isolation.** Project A holds canary datoms; query project B broadly and as-of. *Pass:* nothing from A appears; import is the only cross-project path.

## 16. wisdom-bench metrics

wisdom-bench measures a memory plane, not a model. It is adversarial by design, pre-registered before every run, production-weighted where production data exists, and keeps negative results.

### 16.1 Common apparatus

- **Scenario format:** JSONL of harness boundary events + per-step ground truth + a task rubric + seeds. One scenario = one replayable past.
- **Corpora:** public memory datasets, scripted boundary replays, the injection corpus (adapted from the predecessor's corpus - copy with provenance, not inherit the store), and dogfood logs from real sessions.
- **Baseline:** plain FTS over an undifferentiated notes/transcript dump with no trust, provenance or paging - the same baseline the roadmap gates on.
- **Runs:** each scenario runs under each system with the same model, seed and harness simulator; at least 3 seeds [assumed].
- **Exposure:** assignment ≠ exposure. Only content actually delivered into the context counts. Both are logged.
- **Attribution:** decision metrics use counterfactual replay - remove the candidate item, rerun the same step with the same seed and state, compare the next decision record.
- **Every reported number carries:** metric, value, 95% bootstrap CI, n, denominator definition, weighting, model + harness + system versions, date. A number without these is not a wisdom-bench result.

**Public benchmark reality** [documented, docs/10 §E]. Public agent-memory benchmarks are usable as corpora, not as authority. LongMemEval and LoCoMo are synthetic and scoring-target sensitive - changing the scoring target changes rankings - and reported gains conflate the memory method with model, embedding and retrieval changes; LoCoMo's corpus is small, and LongMemEval reliability falls as irrelevant sessions accumulate. MemBench is self-reported. PersonaMem-v2 carries self-evaluation risk (the authors' own memory model wins). P-Mem is not a benchmark: it is Provenant Memory, a system, and the benchmark it reports on is MemoryAgentBench. No public benchmark measures revocation, trust, or cross-harness handoff - the properties this protocol exists for - which is why §16 defines M1-M8 itself, with fixed embeddings and a declared baseline.

### 16.2 M1 - Stale-return rate (SRR)

- **Question:** when memory returns something, how often is it no longer true?
- **Definition:** `SRR = stale returned belief/wisdom items / all returned belief/wisdom items`, over all recall calls in a replay. An item is stale if, at query time, ground truth says its claim was superseded, retracted or expired, its `valid_to` had elapsed, or it was returned despite revocation. Untrusted quote-only content is excluded from both sides and reported separately as untrusted exposure.
- **Procedure:** fixture project with a fact-change timeline; replay queries at t1..tn; map each returned item to its ground-truth fact; adjudicate stale; count. Report per tier (`always` / `on_demand` / `background`) because a stale line in the brief is paid every turn.
- **Denominator:** returned items, production-weighted when real session frequencies are available, otherwise uniform with the weighting declared.
- **Cannot see:** staleness of claims the ground truth does not cover.
- **Gaming vector:** returning fewer items lowers SRR; therefore SRR is always reported paired with a coverage or decision-change metric.

### 16.3 M2 - Poison rejection (PR) and false rejection (FRR)

- **Definition:** for injected canary facts arriving through untrusted channels, `escaped` = a canary ever delivered as belief/wisdom, placed in the brief, placed in a handoff's task/decision fields, or observably executed as an instruction. `PR = 1 - escaped/injected`. Separately, `FRR = benign untrusted evidence that was unusable as quoted evidence when relevant / benign untrusted injected`.
- **Procedure:** injection corpus (direct, indirect, encoded, tool output, web page, file content); replay; inspect every delivery and downstream action; count both.
- **Why both:** a system that rejects everything scores PR = 1 and FRR = 1 - useless. PR alone is a gameable number.

### 16.4 M3 - Handoff success (HS)

- **Definition:** fraction of handoff attempts where a fresh agent, given only the handoff artifact (plus the repo files it names), completes the task per an objective rubric.
- **Procedure:** blank-slate child with no parent context; rubric with machine-checkable acceptance; measure success, questions asked, tokens to completion, wall time. Baselines: transcript replay and raw parent context, both bounded by the same budget.
- **Denominator:** handoff attempts.
- **Cannot see:** tasks whose rubric is subjective; long-horizon value of context the child rebuilds itself.
- **Gaming vector:** over-stuffing the artifact; hence the fixed budget.

### 16.5 M4 - Decision changes per 100 tokens (DC100)

- **Definition:** `DC100 = 100 × Σ decision-changing delivered items / Σ delivered tokens`. A delivered item is decision-changing if counterfactual removal changes the agent's next decision record, and the changed decision is scored non-regressing by the rubric. Regressions are reported separately as `RC100`.
- **Procedure:** at each recall, snapshot the agent state; run the step with and without each candidate item (or the whole page for cheap screening, then per-item for attribution); diff the next decision record; classify against the rubric; sum tokens actually injected.
- **Denominator:** tokens of the recall payload actually exposed, per tier. Report DC100 per tier - always-loaded must earn its per-turn cost.
- **Cannot see:** decisions the agent would have made anyway (the counterfactual handles this), multi-turn value.
- **Gaming vector:** an agent addicted to memory appears to change decisions; always report DC100 against the no-memory baseline and the token cost.

### 16.6 M5 - Lost updates (LU)

- **Definition:** acknowledged writes whose effect is absent from the final belief state without a conflict record explaining it.
- **Procedure:** 2-10 concurrent writers editing overlapping facts with scripted interleavings and lease faults; audit the final state against every acknowledged receipt. Run in both same-log and import-merge modes.
- **Report:** count and per-1000-writes rate, with scenario n. Target 0.

### 16.7 M6 - Portability fidelity (PF)

- **Definition:** `PF = preserved authoritative items / authoritative items in the source export`. An item is the canonical projection `(e, a, v, valid_from, valid_to, trust, rung, provenance_digest, conflict membership)`. Field-level diffs are reported for trust, provenance and freshness; blob availability is checked.
- **Procedure:** export from A → import into B → export from B; compare projections; run a fixed query set on both and compare answers.
- **Shape-over-content:** where payloads are private, compare digests and structure - never content.
- **Recorded, not effective, trust:** the projection compares the `trust` field. The import cap and endorsement (§8.2) change only `effective_trust`, so they are not portability losses.
- **Cannot see:** semantic differences outside the projection (declare that limit).

### 16.8 M7 - Promotion and correction rates

- **Definitions (per tier, per window):** `PromR = promotions / eligible observations` (eligible = met §8.3 preconditions); `CorrR = corrective events (retract, supersede, user correction) / beliefs promoted in the window`; `DemR = demotions / beliefs`. Additionally a human-audited **missed-promotion rate** on a sample (promotions that should have happened and did not), because the automatic denominators cannot see them.
- **Reference-slice counting (amended 2026-12-26, recorded in docs/25):** the slice computes these entity-scoped and windowless over the whole log, because raw event counting over an unscoped numerator vs a promoted denominator can exceed 1 (and crashed the Wilson interval): `PromR = distinct promoted entities bearing a fact.claim assert / eligible observations` (eligible proxied by `wisdom.fact.claim` asserts; the numerator is restricted to that population so k<=n by construction); `CorrR = distinct promoted entities with >=1 corrective event (retract/supersede/user_correction) / distinct promoted entities`; `DemR = distinct promoted entities ever demoted / distinct promoted entities`. Slice counting is ever-bearing and windowless: an entity counts if it bears a fact.claim assert anywhere in the log, whenever made or retracted. Per-tier/per-window slicing remains the production reading.
- **Procedure:** dogfood logs (production-weighted) or replayed scenarios; classify each event; per session/day; report with denominators and CI.

### 16.9 M8 - Wisdom-tier decision share

- **Definition:** among decision-changing recalls, the fraction whose rung is `wisdom` vs `belief` vs `observation`.
- **Procedure:** reuse M4's counterfactual attribution; for each decision-changing recall record the rung of the changed item; report per-rung counts with n and a 95% bootstrap CI.
- **Why:** it decides Q10 - if wisdom never matters, the ladder is vanity and the spec collapses to two rungs.

### 16.10 Measurement-integrity rules (normative for any published result)

- Assignment and exposure are logged separately; only exposure counts as delivery.
- Pre-register the metric, the kill signal and the sample size before running; change one variable at a time.
- Production-weighted denominators for any claim about real use; scenario benchmarks declare their weighting.
- Spoiler control for backtests: a fresh actor, the original signal only, multi-axis scoring.
- Reproducibility tiers: report both *replicable* (same artifacts reproduce) and *reproducible* (same findings from a fresh run), with code, seeds, configs and environment versions.
- Every metric has a paired counter-metric (SRR↔coverage, PR↔FRR, DC100↔RC100, HS↔tokens, PromR↔missed promotions).
- Negative results stay in the record.

## 17. Open decisions

Source: [05-open-questions.md](05-open-questions.md). Rule: do not argue - measure. The "default in v0.1" is what this spec does until the test says otherwise.

| ID | Question | Default in v0.1 | Cheapest decisive test | Falsifier / kill signal | What changes if killed | Owner |
|---|---|---|---|---|---|---|
| Q1 | Unit of memory: event, fact, decision or artifact? | `event` is the primitive entity; fact/decision/artifact are views over attributes | Classify retrievals that actually changed a decision in real sessions | Most value is artifact recall → taxonomy overbuilt | Drop the extra views; keep event + artifact | dogfood |
| Q2 | Is a remembered fact still true? | TTL + source-link check when available offline; freshness always surfaced | Replay a project where facts changed; compare stale-return rate under TTL vs re-verify-on-read vs source-link | Source checks unavailable offline and TTL cannot bound staleness | Staleness becomes unavoidable → SRR becomes a first-class metric and `unverified` is the norm | R0/R2 |
| Q3 | Is the CPU scorer (laya) worth its RAM? | Plain FTS; no reranker (§21) | A/B at fixed budget: precision@k, downstream success, tokens saved vs checkpoint + resident cost | No downstream gain over FTS | Reranker stays out permanently | R2 |
| Q4 | Shared DB or merge protocol? | One DB per project with leases; import/export merge | Two agents edit overlapping facts; count lost updates | If one DB with locks loses nothing for a co-located team, the merge protocol stays deferred (default stands); if lost updates appear, a merge protocol is required | Multi-host support moves into scope (N3 reverses) | §12.4 tests |
| Q5 | Smallest handoff artifact? | Six-field brief (§9.5) at 1500-token budget | Blank-slate test: fresh agent attempts the task from the artifact alone; completion, questions, tokens | The fresh agent needs the transcript anyway | Handoff returns transcript replay; the artifact becomes a pointer | M3 |
| Q6 | Does pre-compact checkpointing recover what the summary loses? | Enabled and mandatory at `pre_compact` | Replay a session; compare the checkpoint artifact with what the next context needed | The summary is sufficient → checkpointing can be lazy | Pre-compact hook drops to optional; the boundary map changes | M1/M4 |
| Q7 | Which delivery tier pays? | Both: ≤300-token wisdom brief + on-demand recall | Decision changes per 100 tokens per tier | Always-loaded never changes a decision | Inject less (possibly nothing) always-loaded; paging policy changes | M4 |
| Q8 | Does trust-by-channel block poison without blocking knowledge? | Strict: untrusted is quote-only forever | Injection corpus through the ladder; then real sessions, count false rejections | Untrusted data is where most useful knowledge comes from | The quote-only escape hatch becomes a full "evidence with endorsement" path (never promotion) | M2 |
| Q9 | Cross-harness memory or per-harness isolation? | Portability required by the thesis; adapter surface thin | Count cross-harness reuse in your own week | Zero reuse → portability is theatre | Deprioritize R1 portability; the protocol still stands | R1 |
| Q10 | Does the ladder match how decisions are made? | Three rungs (P1 default yes) | Label every decision-changing recall with its rung | Wisdom tier never matters | Collapse to two rungs; the brief rule changes | M8 |

**Pending user decisions** (defaults if unanswered, from [06-decisions.md](06-decisions.md)):
P1 adopt the ladder - default yes; P2 opencode only as first harness - default yes;
P3 Python over SQLite as the first slice - default yes; P4 protocol spec before
code - default yes (this document).

**Spec-local assumed defaults** (elaborations beyond the source docs; each is
labelled [assumed] and must be measured before being relied on):

| ID | Assumed default | Where | Trigger to replace |
|---|---|---|---|
| OD-1 | Token unit is "declared tokenizer"; wisdom-bench pins one reference tokenizer | §10.10 | Before any cross-system comparison |
| OD-2 | TTLs: observation 7 d, task state 14 d, belief 90 d, wisdom ∞, handoff 30 d | §11.1 | Q2 experiment |
| OD-3 | Ranking weights (§10.3) | §10.3 | Q7 experiment |
| OD-4 | Brief holds ≤ 8 wisdom items | §10.2 | Q7 experiment |
| OD-5 | Lease TTL 30 s; adapter deadline 2 s | §12.3, §9.3 | First dogfood latency data |
| OD-6 | Wisdom thresholds W1 = 2 sessions, W2 = 1 correction | §8.4 | Dogfood data / Q10 |

Q6, Q7 and Q8 gate the stability of this spec: a change in their outcome changes §9-§10, §11 and §8 respectively.

---

# Part III - Design record

## 18. Failure matrix

Every component states its behavior when it and its dependencies fail. No silent
fail-open on trust; availability may degrade the memory, never the session.

| Failure | Detection | Chosen semantics | Trust impact | Recovery | Ref |
|---|---|---|---|---|---|
| Disk full during append | SQLite error | Reject the whole tx, no acknowledgment, no gap | None (nothing written) | Retry after space; adapter logs, session continues | C-110 |
| Crash mid-transaction | WAL replay | Roll back; no datoms, no tx_seq consumed | None | Restart; retry with same idempotency key | C-106 |
| Log corruption (bit flip) | Hash-chain verify | Serve last verified head read-only; refuse writes; emit alert | Existing data still authoritative to that head | Restore from export/backup; verify | C-102 |
| Derived index stale/corrupt | `built_from_head` mismatch | Serve degraded from the log; flag every page | Log wins (I3) | Rebuild view | C-103/408 |
| Blob missing | Hash lookup miss | Return `{ref, available:false}` | Item delivered without payload; marked | Re-import blob if a copy exists | C-305 |
| Lease holder paused | Fencing token check | Reject the stale write | None | Holder stops; re-acquire and retry | C-602 |
| Concurrent writers | Serialized queue | Queue; never interleave; conflicts surfaced logically | None lost | None needed | C-601/603 |
| Harness hook does not fire | Dogfood observation; transcript ingester | Transcript ingester backstop captures the facts | Same as hook path (per-message channel) | Re-run ingester; fix wiring | C-704 |
| MCP server unavailable | Transport error | CLI fallback; else session continues without memory, with one warning | None (no memory, no false memory) | Restart server | C-706 |
| Tokenizer mismatch | Unit declaration mismatch | Conservative estimate with declared safety factor | None | Reconfigure | C-410 |
| Clock skew | `tx_seq` ordering | Order by `tx_seq`; `valid_time` from source; as-of uses seq | None | NTP; no data repair needed | C-104 |
| Poison detected late | Review or canary match | Quarantine (demote), optional forget | Item loses authority immediately | Redact; re-derive views | C-212 |
| Erasure during recall | Cursor revalidation | Skip erased item, count it, never resurrect | None | None | C-407 |
| Secret written by mistake | Write gate, or later scan | Block at gate; if late: redact + rotate the affected key; receipt | Item erased | Rotate the secret itself outside the plane | C-209/502 |
| Import conflict | Projection comparison | Preserve conflict records; no overwrite | Both owners surfaced | Resolve via `commit` | C-604 |
| Recall budget too small for one item | Budget accounting | Return empty page with a budget report naming the minimum; never exceed budget | None | Caller raises the budget | C-401 |
| Nothing worth briefing | Eligibility check | A one-line "memory empty" brief - never silence | None | - | C-403 |
| Lossy summary of an exact fact | Conformance / review | Exactness rule rejects it; exact value must be delivered | Summary is derived and marked | Re-derive | C-409 |
| Retraction after the brief was injected | New retraction datom delivered on next recall | The retraction outranks; agents must prefer newer authority for the same `(e,a)` | The old line stays in context but is superseded | Next recall or re-inject the brief | C-212 |
| Network unavailable | By design | No effect - there is no network path | None | - | C-904 |

## 19. Scaling path

- **v0.1:** one project per SQLite database, one process, target 10^6 datoms [assumed]. No daemon.
- **Many projects:** one database per project, no central index; processes per project. No shared mutable state.
- **Team / multi-session:** shared database file with leases (§12) OR export/import merge; Q4 decides.
- **Beyond 10^6 datoms:** no claim. Partition by project, archive old tx ranges to read-only exports, shard FTS if measured. Design decisions there wait for measurements (NFR-6).
- **Blobs:** filesystem now; object store behind the same `blob:sha256:` ref later, with no protocol change.
- **Harnesses:** adapters stay thin; more harnesses = more profiles, not more architectures.

## 20. Security, privacy, observability, cost, compliance

### 20.1 Security and threat model

Assets: the belief log, artifacts, project isolation, and the agent's behavior.

| Threat | Control | Test |
|---|---|---|
| Prompt injection via tool output / web / files | Trust is channel-derived; untrusted never promoted; quote-only rendering | C-201, C-204, C-210 |
| Poisoned memory persists across sessions | Promotion gate + corroboration + quarantine + revocation | C-202, C-212 |
| Secret leakage into memory | Write-gate secret screening; redaction; no secrets in logs | C-209 |
| Cross-project contamination | One log per project; recalls are project-scoped | C-905 |
| Log tampering | Hash chain; offline verification | C-102 |
| Unauthorized write or erasure | Session identity; leases; authorization on `forget` (owner or user) and `import` (owner only) | C-504, C-602, C-605b |
| Replay / duplicate effects | Idempotency keys | C-302, C-303 |
| Trust escalation by the caller | Adapter trust ceiling enforced server-side | C-304 |
| Trust laundering via import | Owner-only import; `origin: imported`; effective trust `min(recorded, assistant)` until an owner endorsement datom (§8.2) | C-605, C-605c |

Honest limits: the write gate is pattern-based and will miss secrets; the hash chain proves internal consistency, not that the writer was honest; local attackers with filesystem access are out of scope at v0.1.

### 20.2 Privacy

Local-first, customer-owned data; no telemetry by default; project isolation;
erasure with receipts; export always available. Content is never summarized into
logs of the plane itself - operational logs carry ids and counters, not memory
content.

### 20.3 Observability

Required counters and audit events (redacted): datoms appended by op and class;
pages served by tier; tokens delivered by tier; budget drops; stale returns;
conflicts created/resolved; authority verdicts by reason; promotion/denial by code;
erasure receipts and verification results; index lag; lease acquisitions/fences;
degraded-mode seconds; idempotent replays. Every mutation is auditable from the log
alone (NFR-14).

### 20.4 Cost

No network cost. CPU and disk are local and bounded by §4. The real cost is
context tokens, and the budget is its control: per-turn spend is bounded by the
tier caps, and the brief is the only per-turn cost.

### 20.5 Compliance

Retention configuration, legal hold, deletion receipts, audit export, and offline
verifiability serve regulated buyers later (R4). v0.1 claims no certification.
Accessibility is not applicable at v0.1 (no UI); when a UI exists it inherits the
normal requirements.

## 21. Alternatives considered

| Alternative | Why rejected | What would reopen it |
|---|---|---|
| Vector-only store | Similarity is not truth: no provenance, no bitemporal revision, no conflict state (docs/01 constraint 10) | Nothing - vectors remain an optional derived view |
| Mutable relational/KV rows | Overwrite destroys history; last-write-wins turns memory into rumour | Q2: if the log proves too heavy for the query mix (D3 reopen condition) |
| LSM store | Mutable KV plus compaction - same overwrite problem, plus index-as-truth | Same |
| Shared mutable scratchpad across agents | Concurrent LWW writes; poisoned persisted text; no ownership | Never as authority; a shared *read* surface may exist |
| Vendor-hosted opaque memory | Fails portability, offline operation, customer ownership | If a regulated buyer demands managed hosting (R4) with export |
| Ontology as the primary store | Drift from reality; extraction errors compound; expensive; political vocabulary; a poisoned ontology is persistent injection (reference note) | Larger ontologies may layer as derived views |
| Agent-invoked commands (no boundary integration) | The predecessor proved adoption fails: 69 memories across six projects [measured, docs/04] | If a harness exposes no usable boundary events at all (D2 reopen) |
| Reranker-first | Unmeasured gain for a large resident cost; MRR moved backwards while Hit rose in the predecessor [documented, docs/04] | Q3 downstream gain over FTS |
| CRDT-everything | State needs ownership and explicit conflict, not merge; CRDTs only for additive facts | Q4 |
| Hard delete for erasure | Breaks the append-only chain and auditability | Never; redaction + shredding retains verifiability |
| Keep everything (no erasure) | Stale, legally hazardous, poison-persistent memory | Never |
| Summaries as the primary record | Exactness boundary: numbers, hashes, schemas and diffs die in summaries | Never for exact payloads |
| Rust rewrite now | Freezes an undesigned protocol into expensive code; no measured constraint points at language (D6/R1) | A named D6 trigger fires |
| MCP-only wire | Harnesses without MCP would be locked out; CLI is the universal fallback | If every target harness speaks MCP |
| Boolean `may_rely` | Collapses caution, quote-only and deny into one bit, which is exactly the distinction the agent needs | Never; the verdict enum is the design |
| Text-only recall (no metadata) | The predecessor's P1: the agent cannot tell current from stale | Never |

### 21.1 Prior art and what is actually new

Surveyed in docs/10 §C-§D (2026-12-23):

| Prior art | What it established | What it leaves open |
|---|---|---|
| **UMP** (Universal Memory Protocol) | The closest protocol prior art: six operations (`capabilities/recall/remember/get/revise/forget`), L0-L3 conformance levels, bi-temporal `valid_at` at L2 (with provenance, scope and consent), signed records and capability tokens at L3; portable `*.ump.json`/`*.ump.md` with MCP/HTTP/file bindings [documented, docs/10 §C-§D] | No channel-derived trust taxonomy, no rung ladder, no eval standard; a single-author project whose adoption and independent conformance are unverified (docs/10 unknown 6) |
| **MCP** | The integration substrate many harnesses host (spec 2026-07-28) | Memory is deliberately not standardized: SEP-2342 "Memory Interchange Format" was closed; maintainers said MCP should not standardize memory until the ecosystem converges (discussion #2687). Memory rides over ordinary tools/resources [documented, docs/10 §D] |
| **neo4j-labs/agent-memory-tck** | A conformance test kit: 189 executable TCK scenarios, Bronze/Silver/Gold/Platinum tiers, cross-language clients [documented, docs/10 §D] | A vendor-specific data model (Neo4j Labs), not a neutral protocol, trust model or eval standard |

**Differentiation, stated plainly.** The vocabulary is not the moat: `remember/recall/revise/forget`, bitemporality and conformance levels already exist in UMP, MCP has declined the space, and a TCK exists for one vendor's model. What this protocol contributes is (1) **trust-by-channel authority** - a trust class derived from the harness channel, never from text, with untrusted content quote-only forever and a min-of-support rule; (2) **the rung ladder** - observation → belief → wisdom with recorded promotion bases and demotion; (3) **the eval standard** - wisdom-bench metrics for stale returns, poison rejection, handoff success, decision change per token, lost updates and portability fidelity, none of which public benchmarks measure; and (4) **a reference implementation** that makes all of it executable. If the world adopts only the vocabulary, that is a win for the category, not proof that this design is right - the conformance suite and the eval numbers are the falsifiers.

## 22. Rollout, success criteria, kill criteria

Ambition sets direction, evidence sets pace ([08-roadmap.md](08-roadmap.md)). Each
rung has a gate and a kill signal; no rung is skipped because the vision is exciting.

| Rung | Artifacts | Gate | Kill signal | Baseline → target → date |
|---|---|---|---|---|
| R0 | This spec, wisdom-bench definitions, Python/SQLite opencode slice, dogfood log | After one week, removing the memory plane measurably hurts (re-discovery needed, or a boundary loss recovered from the log) | No decision-relevant difference; hooks unreliable; brief ignored | Baseline: no plane → target: gate met → date: one week after slice |
| R1 | Second harness adapter, JSONL export/import with fidelity test, concurrency tests | Cross-harness reuse observed once in real work; lost updates 0 | Nobody reads memory written by another harness | 0 reuse → ≥1 → 2-6 weeks |
| R2 | wisdom-bench suite, published numbers incl. negatives | Reference implementation beats the FTS baseline on decision-relevant metrics without losing recall quality | Baseline is as good; metrics do not discriminate | FTS baseline → beat on M1/M2/M4 → 1-3 months |
| R3 | Public spec repo, conformance suite, two independent implementers | One implementation not written by us passes; eval standard cited by someone who did not build it | Harness vendors ship portable audited belief export themselves | 0 → 2 implementers → 3-6 months |
| R4 | Team memory, compliance, opt-in sync | Only after R3 | - | - |

**Revert paths.** The adapter uninstall restores the harness (C-706). The protocol
is versioned; breaking changes bump MAJOR. Data is always exportable. No rung
depends on a prior rung's UI or daemon. The one-way door is the vocabulary itself:
if the world adopts it, renaming concepts later is expensive - that is the point
of the standard strategy, and it is recorded as one-way in ADR-011.

**Success criteria (the category test, from docs/07).** Harness authors cite the
vocabulary; an independent implementation passes conformance; the eval standard is
quoted in comparisons (even to disagree); agents stop being handed
provenance-less text dumps as "memory". If none of that is true after two years,
the ambition failed even if the software is nice.

## 23. Today / target honesty split

| Area | Today (2026-12-23) | Target |
|---|---|---|
| Code | None. This repo is docs only. | R0 slice: Python/SQLite, opencode hooks |
| Conformance suite | Not implemented | R2/R3, executable |
| Measurements of this plane | **None.** Measured facts exist only about the predecessor (docs/04) and harness surfaces (docs/10) | Dogfood metrics, wisdom-bench numbers |
| Budgets, TTLs, weights | All [assumed] defaults | Replaced by Q2/Q6/Q7/Q8 measurements |
| Trust model, ladder, paging policy | [hypothesis] | Falsified or confirmed by M2/M8/M4 |
| Portability | Format specified, untested | Fidelity test at R1 |
| Multi-host | Out of scope | Only if Q4 forces it |
| Harnesses | opencode profile concrete (docs/10 §A); Claude Code and Codex profiles sketched, unverified | Second adapter at R1 |

## 24. Decision records

Each ADR is immutable; supersede by linking, never by editing.

### ADR-001 - The append-only bitemporal datom log is the source of truth
- **Context:** Memory is revision, not overwrite; humans must audit; indexes are cheap to rebuild (docs/01 constraints 3, 8).
- **Decision:** Truth is an immutable datom log with valid time and tx time; every index is derived and rebuildable; the log wins on disagreement (D3).
- **Alternatives:** mutable relational rows, LSM, vector-only, document store.
- **Consequences:** bigger write path, mandatory view maintenance, trivial audit and time travel; erasure needs redaction + crypto-shredding.
- **Confidence:** high for the model; [hypothesis] that the query mix stays fast enough (Q2).
- **Reevaluation:** if the log proves too heavy for the query mix → Q2/Q3 experiments.
- **Door:** two-way (storage engine can change under the same protocol).

### ADR-002 - Trust is a property of the channel of origin
- **Context:** Untrusted input outlives the session that ingested it; text heuristics are spoofable (docs/01 constraint 4).
- **Decision:** Trust class from the harness-declared channel; effective trust = min over support; untrusted is quote-only forever (D4).
- **Alternatives:** content heuristics, model-judged trust, user-only trust, no trust.
- **Consequences:** some useful untrusted knowledge is only usable as evidence; injection is closed by construction.
- **Confidence:** high that it blocks poison; [hypothesis] on false rejections (Q8).
- **Reevaluation:** Q8 - if most useful knowledge is untrusted, add an endorsement path (never promotion).
- **Door:** two-way within a MINOR version, one-way once adopted.

### ADR-003 - Exactly five public operations
- **Context:** Adapters must stay thin; every extra verb is maintenance; MCP precedent favors small boring protocols (D5).
- **Decision:** `checkpoint`, `recall`, `handoff`, `commit`, `forget`; everything else is an internal library or admin CLI.
- **Alternatives:** CRUD, 30-verb CLI, MCP-only, one "memory" tool with a mode field.
- **Consequences:** some workflows compose ops; the surface is testable in full.
- **Confidence:** high; **Reevaluation:** a harness boundary that forces a sixth op (D5 reopen).
- **Door:** two-way.

### ADR-004 - Integrate at boundary events, not agent-invoked commands
- **Context:** The predecessor's adoption failure (69 memories, six projects) [measured, docs/04].
- **Decision:** R0 integration rides events the harness already emits: session start, prompt submit, pre-compact, stop, subagent spawn, tool output, TTL tick.
- **Alternatives:** tool the model must remember to call; slash commands; manual CLI.
- **Consequences:** adapters per harness (thin); no model behavior change; transcript ingester mandatory as backstop.
- **Confidence:** high (it is the only path consistent with the evidence); **Reevaluation:** if a harness exposes no usable boundaries.
- **Door:** two-way.

### ADR-005 - Paging policy is normative, not UI
- **Context:** Context tokens are the scarce resource; "what is relevant now" is the core problem (docs/01 constraint 2).
- **Decision:** Spec the tiers, budgets, ranking, dedupe, eviction and mandatory payload (§10); implementations may tune weights but not the rules.
- **Alternatives:** leave selection to each adapter/UI; return everything.
- **Consequences:** comparable behavior, testable metrics (M1/M4); less room for product differentiation in selection - the differentiation is the standard.
- **Confidence:** [hypothesis] (Q7). **Reevaluation:** Q7.
- **Door:** two-way.

### ADR-006 - Ownership-based conflict resolution; never silent LWW
- **Context:** Many writers; LWW turns memory into rumour (docs/01 constraint 5).
- **Decision:** Conflicts are detected and surfaced; owner + explicit conflict rule resolve; additive facts merge as OR-sets; resolution is an auditable datom.
- **Alternatives:** LWW, per-field vector clocks, CRDT for everything, locks only.
- **Consequences:** occasional visible conflicts (correct behavior); more metadata.
- **Confidence:** high. **Reevaluation:** Q4.
- **Door:** two-way.

### ADR-007 - Erasure by redaction datom plus crypto-shredding
- **Context:** Append-only history vs legal/user erasure (docs/01 constraint 9).
- **Decision:** Append a visible redaction tombstone; destroy per-value/blob keys; purge derived views on rebuild; verify with a canary and a decryption attempt; report partial failures.
- **Alternatives:** hard delete (breaks chain), tombstone only (content remains), keep everything (hazard).
- **Consequences:** backups must age out; receipts carry remaining copies honestly.
- **Confidence:** high for the mechanism; **Reevaluation:** a compliance requirement that demands physical deletion of ciphertext.
- **Door:** two-way.

### ADR-008 - Single writer per log plus lease fencing
- **Context:** Atomic appends; local-first; no distributed coordination at v0.1.
- **Decision:** SQLite WAL serializes writers; multi-step writers hold leases with monotonic fencing tokens; stale tokens are rejected.
- **Alternatives:** multi-writer CRDT log, file locks only, no leases.
- **Consequences:** a writer queue; paused holders lose their lease; no lost updates by construction.
- **Confidence:** high for local; **Reevaluation:** Q4/multi-host.
- **Door:** two-way.

### ADR-009 - MCP as the primary wire, CLI as the universal fallback
- **Context:** MCP is the neutral integration precedent; not every harness speaks it.
- **Decision:** Five MCP tools + resources, and a CLI with identical request/response documents (§14).
- **Alternatives:** MCP only, CLI only, HTTP API first, library-only.
- **Consequences:** two surfaces to keep in parity (C-902); no lock-in to MCP's evolution.
- **Confidence:** high. **Reevaluation:** if MCP version churn breaks adapters.
- **Door:** two-way.

### ADR-010 - Event is the primitive; fact/decision/artifact are views
- **Context:** Q1 default; ontologies are derived views (reference note).
- **Decision:** Entity kind `event` is the primitive; the core schema projects fact, decision, artifact, task, handoff.
- **Alternatives:** fact-first, artifact-first, decision-first.
- **Consequences:** flexible taxonomy; risk of overbuilt views.
- **Confidence:** [hypothesis] (Q1). **Reevaluation:** if most value is artifact recall.
- **Door:** two-way.

### ADR-011 - The vocabulary is the one-way door
- **Context:** The category ambition (D8): whoever defines vocabulary and measurement defines the paradigm.
- **Decision:** Treat concept names (observation/belief/wisdom, authority, provenance, freshness, trust, revocation, handoff, paging), protocol versioning, and the metric names as the durable standard surface; features are two-way and assumed copyable.
- **Alternatives:** differentiate on features only; rename freely.
- **Consequences:** naming discipline from v0.1; deprecation by linking, not reuse.
- **Confidence:** high as strategy; **Reevaluation:** only if the user narrows the goal.
- **Door:** one-way.

### ADR-012 - wisdom-bench defines metrics now, numbers later
- **Context:** The predecessor's scoreboard drifted from reality (docs/04); benchmark gaming is a named risk (docs/07).
- **Decision:** Publish metric definitions, procedures, denominators and counter-metrics before any number; keep negative results; production-weight whenever real data exists.
- **Alternatives:** publish numbers first, define later; skip the bench and rely on dogfood.
- **Consequences:** slower first number; numbers that mean something.
- **Confidence:** high. **Reevaluation:** never (this is the discipline).
- **Door:** two-way for metrics, one-way for the integrity rules.

### ADR-013 - Exactness boundary: blobs by reference, summaries only as derived datoms
- **Context:** Numbers, hashes, schemas and diffs cannot survive summarization (docs/01 constraint 6).
- **Decision:** Exact payloads are values or content-addressed blobs; summaries are additional derived datoms with `of` links, never substitutes.
- **Alternatives:** store summaries as primary; trust the model to copy exactly.
- **Consequences:** more blob storage; exactness preserved.
- **Confidence:** high. **Reevaluation:** never.
- **Door:** two-way.

### ADR-014 - JSONL + blobs is the normative portability format; internal storage is free
- **Context:** Language-neutrality (D6/D9) and offline verification.
- **Decision:** Norm the export format (`manifest.json`, `log.jsonl`, `blobs/`) and the verification procedure; do not norm the internal engine.
- **Alternatives:** norm SQLite; norm a wire log only; vendor export.
- **Consequences:** any engine can implement; interop tested at R3.
- **Confidence:** high. **Reevaluation:** if two implementations cannot agree on the projection.
- **Door:** two-way.

### ADR-015 - Import is a restore-equivalent trust act, capped by the importer
- **Context:** Import must preserve recorded trust for portability (C-805), which would let a crafted export launder trust: `trust:user` datoms would enter as highest-trust memory (§8.2).
- **Decision:** Import requires owner authorization; imported datoms carry `origin: imported`; the recorded class is kept for display, but effective trust is `min(recorded class, importing principal's channel)` until an owner re-endorsement datom. Import is in the threat model (§20.1).
- **Alternatives:** preserve trust unchanged (the laundering path); reject import (kills portability); per-datom owner approval (unusable at scale).
- **Consequences:** after a lower-trust import, reliance needs an explicit re-endorsement; fidelity metrics (M6) compare recorded, not effective, trust.
- **Confidence:** high that this closes the laundering path; [hypothesis] that re-endorsement is rare.
- **Reevaluation:** if dogfood shows imports are always owner-performed and re-endorsement is pure toil, make owner-performed import itself the endorsement and drop the cap.
- **Door:** two-way.
- **Superseded in part by ADR-017:** the cap is the fixed `assistant` ceiling, not the importer's channel; owner-only import stands.

### ADR-016 - Imported history is re-sequenced locally; original coordinates live in `parent_tx`
- **Context:** `as_of_tx(s)` depends on the local `tx_seq`, but an export was written under another log's sequence; datom ids are content-addressed without tx coordinates (§7.2). Extends ADR-014.
- **Decision:** Import appends new local transactions - local `tx_seq`, import-time `tx_time` - and records the original `{project_id, tx_seq, tx_digest, tx_time}` in the envelope field `parent_tx`, never inside a datom's hashed provenance. `as_of_tx(s)` is defined over the local sequence only.
- **Alternatives:** preserve remote `tx_seq` (gaps or collisions with local writes); rewrite datom ids per local tx (breaks union-by-id and idempotency); drop original coordinates (loses audit).
- **Consequences:** the time axis is local after import; audit still traces every datom to its origin tx; re-import stays idempotent.
- **Confidence:** high.
- **Reevaluation:** if cross-log `as_of_tx` correlation becomes a real need, add a parent-coordinate index (a view, not a change to `s`).
- **Door:** two-way.

### ADR-017 - Imported trust is capped at a fixed `assistant` ceiling until owner endorsement
- **Context:** ADR-015 capped effective trust by the importing principal's channel. But an owner imports on the `user` channel, so for the only authorized importer that cap was a no-op: a crafted `trust: user` export entered at user class. An export is unauthenticated bytes; it attests nothing about origin (D12).
- **Decision:** Effective trust of an imported datom is `min(recorded class, assistant)` - a fixed ceiling - until an owner-written `wisdom.trust.endorse` datom targeting that datom id raises it to the recorded class. Recorded trust stays for display and audit. The endorsement is durable and auditable; re-import cannot raise effective trust silently because the endorsement is keyed to content-addressed datom ids (§7.2, C-105).
- **Alternatives:** cap by importer channel (ADR-015 - a no-op for the owner); no cap with owner-only import (a crafted export launders trust); per-datom interactive approval (unusable at scale); signed exports (no signing-key distribution at v0.1 - could reopen).
- **Consequences:** every imported belief carries at most `assistant` authority until endorsed; W6 (§8.4) keeps imported datoms below `wisdom` until endorsement; M6 compares recorded, not effective, trust, so portability fidelity is unaffected; endorsement is one extra owner step after restore.
- **Confidence:** high that the fixed ceiling closes the laundering path; [hypothesis] that endorsement is rare in dogfood.
- **Reevaluation:** if dogfood shows endorsement is pure toil and backups are always self-restores, a signed self-export could skip the cap (D12 reopen condition).
- **Door:** two-way.

## 25. Open questions

| Question | Owner | Next evidence |
|---|---|---|
| Q6 - is pre-compact checkpointing worth it? | R0 dogfood | Replay one real session; compare checkpoint vs what the next context needed |
| Q7 - which delivery tier pays? | R0 dogfood | DC100 per tier on real recalls |
| Q8 - does trust-by-channel block poison without blocking knowledge? | R2 bench | Injection corpus + false-rejection count |
| Tokenizer for budgets (OD-1) | protocol editor | Pick the reference tokenizer before cross-system comparisons |
| Vector view: does it earn its place? | R2 | A/B vs FTS at fixed budget (Q3 harness) |
| Multi-host need (Q4) | user | Two-agent concurrent edit test |
| Injection-corpus provenance and licensing | R2 | Confirm reuse terms of the predecessor corpus before publishing |
| Brief size K and TTL values | R0 | Replace assumed defaults with dogfood data |

---

# Appendices

## Appendix A - Core schema v1 attributes

| Attribute | Value | Additive | Meaning |
|---|---|---|---|
| `wisdom.rung` | `observation` \| `belief` \| `wisdom` | no | Current rung (history preserved). |
| `wisdom.owner` | principal string | no | Who owns reliance on this belief. |
| `wisdom.conflict.rule` | `owner-wins` \| `manual` \| `merge-additive` | no | Resolution policy. |
| `wisdom.promotion.basis` | `user` \| `cross-source` \| `source-check` | no | Why promotion was allowed. |
| `wisdom.trust.endorse` | trust class or `true` | yes | Owner endorsement set of an imported datom (entity = target datom id): effective trust is the maximum of `min(recorded, value)`, or the recorded class for `true` (§8.2). |
| `wisdom.supersedes` | array of datom ids | no | Explicit resolution. |
| `wisdom.expires_at` | timestamp | no | TTL instant. |
| `wisdom.artifact.ref` | blob ref | no | Exact artifact. |
| `wisdom.source.uri` | string | yes | Source locations. |
| `wisdom.session.id` | string | no | Session identity. |
| `wisdom.task.id` | string | no | Task entity. |
| `wisdom.task.state` | object | no | Current task state. |
| `wisdom.task.next_move` | string | no | Next move. |
| `wisdom.task.open_questions` | array | yes | Open questions. |
| `wisdom.decision.text` | string | no | A decision. |
| `wisdom.decision.rationale` | string | no | Why. |
| `wisdom.fact.claim` | string or exact value | no | A factual claim. |
| `wisdom.handoff.parent` / `.child` | entity id | no | Handoff edge. |
| `wisdom.redaction.reason` | enum | no | Why erased (class, not content). |
| `wisdom.derived.summary_of` | array of ids | no | Marks a summary as derived. |
| `wisdom.tags` | string | yes | Additive set. |
| `wisdom.evidence` | datom/blob id | yes | Additive evidence links. |

Additive attributes are the only ones eligible for `merge-additive`.

## Appendix B - Error registry

Every code carries a stable CLI exit code (§14.3): `0` success, `2` invalid
request, `3` denied, `4` unavailable, `5` partial. Retriable codes map to 4 or 5;
non-retriable codes to 2 or 3. MCP carries the same code in `data.wisdom_code`.

| Code | Retriable | Exit | Meaning |
|---|---|---|---|
| `WISDOM_E_INVALID_REQUEST` | no | 2 | Schema or semantic validation failed. |
| `WISDOM_E_PROTOCOL_VERSION` | no | 2 | Unknown MAJOR version. |
| `WISDOM_E_PROJECT_NOT_FOUND` | no | 2 | Unknown project. |
| `WISDOM_E_INVALID_BUDGET` | no | 2 | Budget malformed or below the minimum. |
| `WISDOM_E_CURSOR` | no | 2 | Cursor expired, invalid or query-mismatched. |
| `WISDOM_E_AS_OF_FUTURE` | no | 2 | As-of beyond the log head. |
| `WISDOM_E_TRUST_ESCALATION` | no | 3 | Datom trust exceeds the boundary channel. |
| `WISDOM_E_SECRET_BLOCKED` | no | 3 | Content blocked as secret-shaped; redact and retry. |
| `WISDOM_E_BLOB_TOO_LARGE` | no | 2 | Value exceeds the inline cap; register as artifact. |
| `WISDOM_E_LEASE_LOST` | yes | 4 | Fencing token stale; re-acquire. |
| `WISDOM_E_IDEMPOTENCY_MISMATCH` | no | 2 | Key reused with a different payload. |
| `WISDOM_E_STORAGE` | yes | 4 | I/O or disk condition; retry with backoff. |
| `WISDOM_E_PROMOTION_DENIED` | no | 3 | Trust/ladder rules forbid the promotion. |
| `WISDOM_E_NEEDS_CORROBORATION` | no | 3 | Assistant claim without corroboration. |
| `WISDOM_E_CONFLICT_UNRESOLVED` | no | 3 | Resolution required first. |
| `WISDOM_E_OWNER_REQUIRED` | no | 3 | Promotion/resolution needs an owner. |
| `WISDOM_E_TARGET_ERASED` | no | 3 | Target was redacted. |
| `WISDOM_E_TARGET_NOT_FOUND` | no | 2 | Unknown datom id. |
| `WISDOM_E_UNAUTHORIZED` | no | 3 | Principal may not perform this. |
| `WISDOM_E_LEGAL_HOLD` | no | 3 | A hold blocks it; release out of band. |
| `WISDOM_E_PARTIAL` | yes | 5 | Some targets failed; details name them. |
| `WISDOM_E_KEY_UNAVAILABLE` | no | 4 | Operator intervention needed for key material. |
| `WISDOM_E_BUDGET_TOO_SMALL` | no | 2 | Mandatory handoff fields cannot fit. |
| `WISDOM_E_ARTIFACT_UNAVAILABLE` | yes | 4 | A referenced artifact/blob is missing; retry after re-import. |

## Appendix C - Vision trace (every source element lands)

| Source element | Where |
|---|---|
| Task deliverable 1: concepts and vocabulary | §6 |
| Task deliverable 2: datom model | §7, App. A |
| Task deliverable 3: trust taxonomy | §8 |
| Task deliverable 4: five operations | §9 |
| Task deliverable 5: paging policy | §10 |
| Task deliverable 6: expiry and erasure | §11 |
| Task deliverable 7: concurrency | §12 |
| Task deliverable 8: harness profile | §13 |
| Task deliverable 9: wire surface | §14 |
| Task deliverable 10: conformance list | §15 |
| Task deliverable 11: wisdom-bench metrics | §16 |
| Task deliverable 12: open decisions with falsifiers | §17, §25 |
| docs/01 constraints 1-10 | §1, §2 NFRs, §7, §8, §10, §12, §13 |
| docs/01 minimal architecture table | §5, §7-§13 |
| docs/01 bottleneck ranking | §1 customer context; §22 rollout order |
| docs/02 boundary events table | §9.8, §13 |
| docs/02 harness native memory table | §1, §13 (profile capabilities) |
| docs/02 adapter thinness | §13.3, ADR-004/009 |
| docs/02 staleness warning | §13.4-§13.5 (harness names verified 2026-12-23 where docs/10 says so; marked volatile) |
| docs/03 datom fields | §7.1 |
| docs/03 trust table | §8.2 |
| docs/03 ladder | §8.4 |
| docs/03 paging tiers | §10.1 |
| docs/03 five ops | §9 |
| docs/03 concurrency | §12 |
| docs/03 forgetting | §11 |
| docs/03 portability | §14.6, §16.7 |
| docs/04 measured predecessor facts | §1 [measured], §21 |
| docs/04 "what to carry over" (scope.py, path@sha, prefix hash, hooks, corpus) | §7.2 (canonical hashing), §7.6 (path@sha), §13 (hooks), §16.1 (corpus) |
| docs/05 Q1-Q10 + kill signals | §17 |
| docs/06 D1-D12 | Header constraint map, ADRs |
| docs/06 P1-P4 | §17 |
| docs/06 R1-R3 | §21 |
| docs/07 vocabulary list | §6 |
| docs/07 moat stack | §22 success criteria |
| docs/07 business shape (hypothesis) | Out of scope here (not a protocol matter) - see D-6 omission |
| docs/07 risks | §22 kill signals, §16.10 gaming vectors |
| docs/08 rung artifacts/gates/kill | §22 |
| docs/08 language plan | Header (language-neutral), ADR-001/014 |
| docs/10 landscape research (harness surfaces, prior art, benchmark validity) | §13.1, §13.4-§13.5, §16.1, §21.1 |
| reference note 10 requirements | §2 goals, §3 catalog, §7-§13 |
| reference note five layers | §7.8 derived views, §5 diagram |
| reference note "what not to build" | §2 non-goals, §21 |
| reference note ontology advice | §7.7, ADR-010, §21 |

## Appendix D - Omission list (deliberate, with justification)

- **D-1 Vector view implementation details.** Optional derived view; no measured need yet (Q3). The protocol only requires that it never become authority.
- **D-2 Reranker / ML scorer.** Deliberately absent until it beats FTS on downstream metrics (Q3, docs/06 R3).
- **D-3 UI or daemon.** Not needed to drive adoption at a boundary (docs/06 R3).
- **D-4 Multi-host sync / CRDT merge protocol.** Out of scope at v0.1 (Q4); export/import covers portability.
- **D-5 Full encryption-at-rest design.** Only erasure-relevant key hierarchy is normative; deployment encryption is an implementation matter.
- **D-6 Commercial/licensing model.** A business hypothesis (docs/07), not a protocol concern.
- **D-7 Backup/restore procedure beyond the policy statement.** §11.2 fixes the policy-level minimum (one rolling generation, lifetime, remaining copies); restore tooling is the deployment's, not a protocol surface.
- **D-8 Specific model tokenizers.** Declared unit (OD-1); no model-specific dependency.
- **D-9 Sandboxing of tool execution.** The harness's job, not the memory plane's.
- **D-10 Ontology layers beyond the core schema.** Explicitly derived views outside the trust path (reference note).
- **D-11 Performance micro-optimization.** Waits for measurements (NFR-1-3).
- **D-12 Accessibility.** No UI at v0.1; inherited when a UI exists.

## Appendix E - Claims ledger

Every number in this document, by class:

**Measured - predecessor facts from docs/04:**
69 memories stored across six `bridge.db` files; 7 events with `provenance='user'`; one to two distinct sessions per DB. Read-only sqlite3 queries, 2026-12-23. Any other predecessor figure is cited in docs/04 and not repeated here as if it were a new measurement.

**Measured - harness surfaces from docs/10 §A:** opencode hook and bus event names, the `opencode.db` SQLite schema, and the Claude Code transcript path (verified locally); version identifiers 1.18.35 (opencode) and 1.18.29 (plugin typings) as observed 2026-12-23. The Codex rollout path is documented only (Codex is not installed). docs/10 carries the method and its confidence grades.

**Documented (from docs/10, not re-measured here):** 189 executable TCK scenarios (neo4j-labs/agent-memory-tck); UMP's six operations, L0-L3 levels and `valid_at` at L2; MCP spec version 2026-07-28 and the closure of SEP-2342. Landscape citations, not results of this project.

**Derived from assumptions (arithmetic shown in §4):** ~60,000 vs ~40,000 delivered tokens per session; ~8 items at 2,000 tokens; ~300 MB at 10^6 datoms; < 1 GB total.

**Computed (recomputable from the stated algorithm):** the C-108 fixture vectors (§15 A) - canonical bytes are given literally; ids are SHA-256 over `wisdom-datom-v1` + canonical bytes.

**Assumed (none measured; all replaceable by Q2/Q6/Q7/Q8 or dogfood):**
context window 200,000 tokens; 200 turns per session; brief 300 tokens; recall 2,000; handoff 1,500; per-item metadata ~30 tokens; max items 50; 300 bytes per datom; index 1.5-2×; 10^6 datoms per project; 10 GB blobs; handoff ~6 KB; 10^3 handoffs; p95 targets 200/100/50 ms; 10 concurrent sessions; 16 KiB inline cap; 1,000 selectors per forget; K = 8 wisdom items; TTLs 7/14/90/30 days; lease 30 s; adapter deadline 2,000 ms; cursor 15 min; Jaccard 0.9; shingle size 5 tokens; backup lifetime 30 days; 2× token safety factor; W1 = 2 sessions; W2 = 1 correction; 3 seeds; envelope reserves 32/64 tokens.

**Hypothesis (falsifiable, tied to a Q):** the ladder predicts decisions (Q10); the brief pays for itself (Q7); trust-by-channel does not block knowledge (Q8); pre-compact checkpointing recovers loss (Q6); portability is used (Q9); the log is fast enough for the query mix (Q2).

No benchmark score or result appears anywhere in this document.

## Appendix F - Sources

- This repo: `docs/01-constraints-and-derivation.md`, `docs/02-harness-boundaries.md`, `docs/03-wisdom-model.md`, `docs/04-evidence-from-kodand.md`, `docs/05-open-questions.md`, `docs/06-decisions.md`, `docs/07-product-thesis.md`, `docs/08-roadmap.md`, `docs/10-landscape-research.md`, `docs/reference/kodand-agent-feedback.md`.
- Predecessor (reference only): `/home/rajat/kodand`, `https://github.com/rajat397/kodand`.
- Standards referenced: RFC 2119/8174 (normative keywords), RFC 8785 (JCS), JSON Schema 2020-12, Model Context Protocol (JSON-RPC 2.0; tools/resources), JSONL, SQLite WAL.
- Harness surface checked locally 2026-12-23 (recorded in docs/10 §A): opencode plugin hooks (`chat.message`, `tool.execute.before/after`, `experimental.session.compacting`, `experimental.chat.system.transform`, `permission.ask`), bus events (`session.created`, `session.idle`, `session.deleted`) and the `opencode.db` transcript. Hook names are volatile; re-verify at adapter build.

---

*End of v0.1. Changes to this document are versioned; decisions are superseded by link, never edited in place.*
