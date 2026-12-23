# 15 - The agentic world, and where wisdom sits

Method: derive the trajectory from constraints that must hold, not from
forecasts. Anything marked (belief) is a shared assumption about the future
that could be wrong; laws are structural facts of the problem.

## The five parts of any agentic system

Every agent system, from a chat assistant to an autonomous fleet, decomposes
into the same five parts:

1. **Principal** - on whose behalf it acts.
2. **Agent** - the model plus runtime.
3. **Tools** - how it changes the world.
4. **Memory** - what it is allowed to rely on later.
5. **Other agents** - peers, subagents, adversaries.

Standards form per interface. Tool calls are being standardized (MCP).
Agent identity/authorization is being standardized (agentid). Payments are
emerging (x402). **Memory has no standard** - MCP declined the space,
UMP is a single-author attempt. That empty seat is the long-term position.

## The laws of the trajectory

- **L-CAP (law).** Raw model capability commoditizes; differentiation moves
  outward to context, tools, trust, memory and identity. Whatever is scarce
  becomes the product. (Measured 2026: context management differentiates, but harness-brand advantage is often statistically indistinguishable from a rerun - [16 §1](16-trajectory-evidence.md).)
- **L-CTX (law).** Context is finite and expensive, so agent memory is a
  paging problem: a small hot working set over an unbounded store. The
  cache/assembler, not the database tree, is the central data structure.
- **L-MULT (law).** Agents multiply - subagents, fleets, parallel sessions.
  Shared truth then needs ownership, conflict records and merge rules, or
  memory becomes rumour (last-write-wins). (Measured 2026: the documented
  failures are silent context/provenance loss at handoffs and two-writer
  races - [16 §3](16-trajectory-evidence.md).)
- **L-ACC (law).** Agents act for principals, so every durable belief must
  answer: who wrote it, when, from what evidence, still true, and how is it
  revoked. Accountability is not a feature; it is what makes autonomy usable.
  (Timing: EU high-risk duties slipped to 2027-12-02 and only 17% of
  organizations had deployed agents in 2026 - the procurement wave is a
  belief, not an observation - [16 §4](16-trajectory-evidence.md).)
- **L-PORT (law).** Harnesses churn. State trapped in one harness's format
  dies with it, so the durable layer must be principal-owned and portable.
- **L-ATK (law).** Inputs are untrusted. Memory is the only subsystem whose
  poisoning outlives the session that ingested it. (Measured 2026: production
  poisoning incidents exist; **revocation is not observable anywhere** -
  vendor fixes remove memory from the prompt instead - [16 §6](16-trajectory-evidence.md).)
- **L-AUD (requirement, belief).** Organizations that deploy agents will be
  asked to prove what an agent knew and did. Auditability becomes
  procurement, not polish.

These laws explain why today's memory products fail exactly when memory
matters: they are built as storage, but the constraints are about
**authority, paging and accountability**.

## Three stages of agent memory

- **S1 - harness memory (now).** Instruction files, skills, compaction,
  subagent briefs, vendor memory tools. Per-harness, per-session,
  unportable, untrusted by construction. Good enough for convenience.
- **S2 - portable memory (the protocol era, 1-3 years, belief).** One open
  contract (five ops), provenance and trust on every retrieval, local-first
  truth, conformance-tested. The thing a principal owns and carries between
  harnesses. This is where the wedge lives.
- **S3 - belief infrastructure (the authority era, 3-10 years, belief).** Memory
  as a governed ledger: revocation is enforceable, erasure is provable,
  conflicts are resolved by authority, audits are routine, and agents
  exchange beliefs with attestations across organizations. The "courthouse".

Wisdom's ambition is S3; its wedge is S2. The eval standard is not the
product - it is the mechanism by which the world changes its mind, which is
why it comes early.

## The full product, stated plainly

**The authority plane for agent beliefs**: an open protocol plus a
conformance suite plus an eval standard plus a local-first reference
implementation, answering one question everywhere - *what may this agent
rely on, on whose authority, until when, and how is it taken back?*

Paired with identity, it completes agent personhood: agentid says **who may
act**; wisdom says **what may be believed**. Both are principal-owned,
portable, auditable, and neutral between vendors.

## What winning changes

- "Where did you learn that?" has a verifiable answer.
- Stale and poisoned memory become a *defect class* with a metric, not an
  incident report.
- Erasure is provable, not promised.
- Switching harnesses no longer lobotomizes an agent.
- Memory quality is argued with numbers the way databases argue with
  benchmarks, and the standard that measures it is ours.

## The anti-vision (what we refuse)

- Vendor-hosted opaque profiles that outlive the user's control
  (memory as surveillance).
- Ontologies as the store (drift, extraction-error compounding,
  ossification).
- Memory that never forgets.
- Silent last-write-wins.
- Benchmark theatre over decision-relevant measurement.

## Where the rungs sit

- **R0** proves the loop on one harness (done in slice form: five ops, trust,
  paging, adapter live, 45 tests).
- **R1** proves portability (second harness, export/import fidelity).
- **R2** proves measurement (wisdom-bench against the FTS baseline).
- **R3** proves neutrality (published spec, conformance suite, a second
  implementer).
- **R4** proves the enterprise surface (audit, retention, erasure receipts,
  team authority).
- Beyond: S3 - cross-organization belief exchange on the same authority
  semantics.

## Falsifiers for this thesis

- If harness vendors ship portable, audited belief export themselves, the
  neutral-substrate bet is dead and only the eval survives.
- If dogfood shows corrections are mostly retrieval misses, the
  authority framing is overbuilt for real pain.
- If no external implementer appears by R3, this is a project, not a
  standard, and the ambition should be re-scoped honestly.
