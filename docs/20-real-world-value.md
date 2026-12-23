# 20 - What it is actually worth in the real world

Method: start from the final successful state and walk backward. Value only
exists where a constraint in someone's day is relaxed - so first name the
constraints and their observable cost, then show each entity's day before
and after, then say which number moves and why anyone pays.

Every dollar figure below is **illustrative arithmetic with its basis
shown**, not a measurement - label `[est]`. Adoption-dependent by nature:
the value exists only if the plane is actually used.

## The eight constraints (each with its observable cost)

| # | Constraint | What it costs today |
|---|---|---|
| C1 | Re-discovery: every session re-reads the project to remember | tokens, minutes, wrong first moves |
| C2 | Corrections do not persist: a fixed mistake returns | repeated debugging, trust loss |
| C3 | Handoff loss: subagents and teammates start blank | re-asking, duplicate work, contradictions |
| C4 | Compaction loss: exact state destroyed mid-task | restarts, drift, silently dropped details |
| C5 | Trust failures: stale or poisoned beliefs acted on | wrong edits, incidents, bad decisions |
| C6 | Audit gaps: cannot prove what the agent knew | blocked deployments, delayed deals |
| C7 | Coordination loss: parallel writers lose updates | overwritten work, conflicting changes |
| C8 | Lock-in: memory dies with the tool | switching costs, stranded knowledge |

## A day in the life, before and after

### The developer

**Before.** 20-40 minutes re-orienting: which branch, what was decided, why
the test fails, what was rejected last week. The agent re-proposes the
approach you rejected. The bug you fixed in another session comes back.

**After.** The session opens with a 300-token brief: yesterday's decision
("keep SQLite; defer Postgres"), the failing test's name, the open
question, and the correction ("do not touch the payments module"). The
subagent for the test fix starts from a six-field handoff and does not
touch payments. At compaction the checkpoint preserves what the summary
would drop. A stale belief ("API v1 deprecated") arrives labelled stale and
is not acted on.

**What moves:** orientation time (C1), repeated mistakes (C2), handoff
re-asks (C3), compaction restarts (C4). `[est]` Saving 10-20 min per engineer
per day at 20 engineers is 33-66 h/month; at a $50-100/h loaded cost that is
~$20k-$80k/year, before counting avoided regressions.

### The agent / subagent

**Before.** The subagent gets the prompt only, re-reads ten files, and
undoes a parent decision it never saw.

**After.** Task, state, decisions, evidence, next move, open questions - in
1.5k tokens instead of a 50k-token transcript. It knows what it may rely on
and what is merely quoted data.

**What moves:** tokens per task (C1), contradictory edits (C3), and the
number of agent-months a team can actually run in parallel (C7). `[est]` A
5k-token handoff replacing a 50k-token context replay is ~90% fewer tokens
per spawn.

### The startup

**Before.** Own memory layer to build, or a hosted vendor's black box; every
enterprise security review asks the same three questions and stalls.

**After.** The product embeds wisdom: customers' agents remember across
harnesses, and the customer's data is local, exportable and erasable with a
receipt. The README carries the conformance badge and wisdom-bench numbers.
The 2-6 engineer-months `[est]` that would have gone into a homegrown,
unaudited memory layer go into the vertical instead.

**What moves:** time-to-market, sales cycle (security review answered),
retention (memory accumulates per customer - and because it is portable, the
customer trusts it rather than resenting it), and the enterprise price tier.

### The company / team

**Support.** Cross-channel continuity: the agent knows Monday's escalation
when it handles Friday's email. Resolution reuse from past tickets.
`[est]` A 10% reduction in repeat contacts on 100k contacts/year is 10k
fewer contacts; at $2-5 per contact that is $20k-$50k, plus CSAT.
**Engineering.** Ten parallel agents on one repo with ownership and merge
rules - no lost updates; stale facts retire when a deploy invalidates
them. Fewer "why did it do that?" reviews.
**Ops / incidents.** Postmortems become durable beliefs: at 3am the agent
knows the rollback procedure from the last incident instead of re-deriving
it.
**Onboarding.** A new teammate or agent is productive on day one from the
belief corpus with provenance, not from a three-hour transcript.
**Audit prep.** Export with provenance and erasure receipts turns a
weeks-long SOC 2 / ISO 42001 evidence scramble into a query.

### The enterprise / regulated buyer

**A bank.** A loan agent cites the underwriting rule datom and its source
for every decision; model-risk management signs off because each belief has
an authority record; a regulator receives an offline-verifiable export; a
customer's erasure request produces a receipt, not a promise. New agent
deployments stop being blocked by "we cannot explain what the model knew".

**A hospital.** PHI never leaves the local plane; retention classes and
legal holds are policy; the audit verifier runs without the vendor.

**Government.** Air-gapped install, FedRAMP-shaped controls, no network on
the recall path.

**What moves:** deals that require audit evidence, fines and discovery cost
avoided, and the months of procurement that a missing control adds to every
agent deployment.

## Where the money is, summarized

| Constraint | Who feels it | How it becomes revenue |
|---|---|---|
| C1-C4 | every dev, every team | throughput: more shipped per engineer-hour; less token spend |
| C5 | anyone with autonomy | risk: avoided incidents, insured trust |
| C6 | regulated and enterprise | deal enablement: compliance evidence as a product |
| C7 | teams, agent fleets | scale: more agents doing real work instead of duplicating |
| C8 | everyone, eventually | retention and standards position |

## Honest limits

- The only currently measured numbers are the slice's own (45 tests, one
  live adapter); everything else here is a model of value, not evidence.
- The central assumption is that decision quality improves with the plane.
  If wisdom-bench shows no gain over a plain-FTS baseline, the value
  collapses to "a nicer file store" and the project should stop.
- Enterprises buy audit only when someone is accountable for it; that is an
  R4 business, not an R0 one.
