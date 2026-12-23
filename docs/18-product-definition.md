# 18 - Product definition: what the ideal thing is

Derived from the constraints in 01, the evidence in 16 and the capital in
17. This is the deepest-root statement we have; it supersedes "memory plane"
as the product description.

## The root-cause chain

1. **LLMs are stateless functions.** Everything an agent knows at a step is
   in its context; everything that leaves the window is gone unless
   externalized. (law)
2. **The context window is the bottleneck, not storage.** So the hot path is
   paging: rank, compress, deliver the most decision-relevant tokens.
3. **What an agent "knows" is only useful as authorization to act.** The
   unit is not text but "may rely". Without an authority record - who wrote
   it, when, from what evidence, still true, how revoked - stored memory is
   a liability (stale, poisoned, rumour). (law)
4. **The loop does not learn.** Agents repeat corrected mistakes because
   outcomes are never attached to the beliefs that produced them. Memory
   without outcome feedback is a diary; wisdom is what survives outcomes.
5. **Harnesses are where state dies, and vendors will not free it.**
   Integration must ride boundary events, and truth must be portable.

Chain: statelessness -> context bottleneck -> authority gap -> learning gap.
Each link names a required property; a product missing one is not this
product.

## The definition

**Wisdom is the authority-bearing, outcome-learning memory plane: the
portable record of what an agent may rely on, which measurably improves from
the outcomes of its own use.**

Five properties, each forced by the chain:

1. **Outcome-driven, not storage-driven** - every belief is linked to
   decisions and outcomes, promoted or demoted by evidence.
2. **Boundary-native** - rides harness lifecycle events (session start,
   prompt, pre-compact, stop, subagent spawn, tool output); never asks the
   model to change behaviour.
3. **Authority-bearing** - trust by channel, provenance, freshness,
   revocation, erasure; untrusted input is data forever.
4. **Cross-agent, cross-session, multi-session, portable** - one principal-
   owned log, many writers with ownership and merge rules, export/import
   with fidelity across harnesses.
5. **Self-measuring** - the eval standard ships with it: decision-change
   rate, repeated-mistake rate, stale-return rate, poison rejection, handoff
   success, tokens per successful outcome, lost updates, portability
   fidelity.

The ladder already encodes the learning: observation -> belief (reused or
corroborated) -> wisdom (survived reuse AND correction). Wisdom is memory
that earned authority.

## The recursive loop (the engine)

capture (boundaries + transcripts + outcomes)
-> attribute (which delivered beliefs preceded the decision)
-> evaluate (counterfactual replay, corrections, staleness, poison)
-> update (promote/demote, tune paging weights)
-> deliver (better brief/handoff next time)
-> repeat.

The "parameters" it learns are the belief corpus and the paging policy; the
training data is your own agent history; the loss is decision quality per
token. This is why it is not a toy: it can be measured against a plain-FTS
baseline at every step.

## Why this beats the alternatives

| Alternative | What it gets wrong |
|---|---|
| Harness-native memory | Per-session, per-vendor, unportable, no authority, no cross-agent truth |
| Memory storage products | Recall without authority; no outcome loop; hosted lock-in |
| Ontology / graph repos | Structured but mutable, no trust, no revocation, drifts from reality |
| RAG over transcripts | Similarity is not truth; no revision, no ownership, no measurement |
| "Just use a bigger context window" | Cost and context rot (docs/16 L-CTX); statelessness remains at boundaries |

## What earns massive adoption (open source, lakhs of stars)

Stars are a lagging indicator of one thing: a universal, frequent pain made
obviously better by a one-command install. The design for it:

1. **Wedge integration**: the adapter for the harness developers already use
   (opencode now, Claude Code and Codex next). Install in minutes.
2. **A 60-second demo of the magic**: a fresh session that already knows the
   project's decisions; a corrected mistake that never recurs; a subagent
   that does not re-ask; memory imported into a second harness intact; an
   audit page showing what was believed and why.
3. **The public eval**: wisdom-bench with a leaderboard and a badge. Whoever
   defines the measurement becomes the referee - the adoption flywheel.
4. **A standard, not a vendor**: open protocol, conformance suite,
   independent implementers, Apache-2.0 reference.
5. **Community surface**: adapters, corpus packs, issue triage, docs, and
   honest negative results.

Fully open source is not charity here - it is the only way to occupy the
standard seat, and the neutral seat is the long-term position (docs/15).
Stars follow usefulness; the plan is to make the useful thing first.

## The toy test (what we must never become)

A toy is: used only by its author, measured only by itself, integrated only
where convenient, impressive in spec and inert in practice. The guards:
dogfood gates, a baseline comparison, a second implementer, and public
numbers including negatives.

## Falsifiers

- Removing the plane from a week of real work changes nothing measurable.
- The plain-FTS baseline matches it on decision-relevant metrics.
- No external implementer or adopter after the OSS release.
- Harness vendors ship portable, audited belief export themselves.
