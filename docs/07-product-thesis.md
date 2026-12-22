# 07 - Product thesis: agentic wisdom

Ambition is a constraint now: this is not a utility, it is a category
attempt. The measure of success is that the agentic world changes how it
thinks about memory - its vocabulary, its defaults, and its benchmarks.

## The claim

**Agent memory is not storage. It is the authority layer for what an agent
may believe**: which past may be relied on, who wrote it, how much it is
trusted, when it expires, and how it is revoked. Every memory product built
as storage fails exactly when memory matters - when two agents disagree,
when a fact goes stale, or when something poisoned gets remembered.

The product is therefore not a database but a **protocol + reference
implementation + eval standard**:

1. **Protocol** - five operations (`checkpoint`, `recall`, `handoff`,
   `commit`, `forget`) over a bitemporal belief log, with a trust taxonomy
   and a paging policy. Language-neutral, conformance-tested.
2. **Reference implementation** - local-first, harness-neutral, running on
   the boundaries every harness already has.
3. **Eval standard** - the public, adversarial measurements that decide
   whether any memory plane is good: stale-return rate, poison rejection,
   handoff success, decision changes per 100 tokens, lost updates,
   portability fidelity.

Whoever defines the vocabulary and the benchmark defines the paradigm. That
is the lever that outlives any feature a harness copies.

## The vocabulary we want the world to use

- **observation / belief / wisdom** - the three rungs of trusted memory.
- **authority** - memory as permission to rely, not a container.
- **provenance, freshness, trust** - mandatory fields of every retrieval.
- **revocation** - memory you cannot retract is a liability.
- **handoff** - the artifact that survives a context boundary.
- **paging** - the context window is the scarce resource; the cache is the
  central data structure.

## What "changing the world" means, falsifiably

- Harness authors cite the vocabulary when describing memory.
- An independent implementation passes the conformance suite.
- The eval standard is quoted in memory comparisons (including by
  competitors, even to disagree).
- Agents stop being handed undifferentiated text dumps as "memory", because
  provenance-less recall is considered a defect.

If after two years none of that is true, the ambition failed even if the
software is nice. That is the honest test.

## Why now

Harnesses ship more memory every quarter (instruction files, skills,
compaction, subagents, memory tools). That makes the per-session problem
crowded and the neutral, portable, auditable layer empty. Harness vendors
cannot be Switzerland between competing agents, cannot credibly promise
portability, and do not want to. The gap widens as harnesses improve.

## The moat stack (in order of durability)

1. **Standard position** - spec + conformance suite + vocabulary.
2. **Eval authority** - the accepted way to measure memory quality.
3. **Data gravity** - accumulated, corrected belief corpora, portable so
   trust is earned rather than enforced.
4. **Compliance** - audit, retention, erasure for regulated buyers.
5. **Community** - contributors and implementers of the protocol.

Features are not in the stack. Assume each one is copied within a year.

## Business shape (hypothesis, not decision)

Open protocol, free local core, paid later for team sync, compliance and
managed audit. Lock-in by data hostage is explicitly refused - it contradicts
the thesis and is the fastest way to lose the standard position.

## Risks we accept knowingly

- Harness vendors absorb the simple cases (mitigation: live where their
  incentives do not follow).
- Protocol fragmentation: a competing "memory standard" from a big vendor.
  (Mitigation: be first, open, and measurably better; MCP itself is the
  precedent for a neutral protocol winning.)
- Benchmark gaming and metric ossification - the predecessor's failure.
  (Mitigation: decision-relevant metrics, adversarial suite, kept negative
  results.)
- Overreach: ambition that outruns evidence. (Mitigation: the rung gates in
  [08-roadmap.md](08-roadmap.md) - ambition sets direction, evidence sets
  pace.)
