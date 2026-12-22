# 01 - Constraints and derivation

Method: take the problem apart into facts that are irreducible *for this
context*, then rebuild the smallest architecture that satisfies them. Nothing
here is an eternal truth; constraints marked (belief) are shared assumptions
that can change.

## The irreducible constraints

1. **The agent is stateless across sessions.** Anything that must survive a
   session has to be externalized. (law of the system)
2. **The context window is finite and expensive.** Memory is therefore a
   demand-paging problem: a small, fast, costly working set over an unbounded
   store. (law)
3. **Facts change.** Memory is revision, not overwrite; a newer fact must be
   able to retire an older one without losing the history. (law)
4. **Inputs are untrusted.** Tool output, web pages and file contents can
   carry injected instructions. Poisoned memory outlives the session that
   ingested it. (law)
5. **There are many writers.** Sessions, subagents and parallel agents can
   write concurrently; last-write-wins turns memory into rumour. (law)
6. **Some payloads must stay exact.** Numbers, hashes, schemas and diffs
   cannot survive summarization. (law)
7. **Operation is local and offline.** Recall cannot depend on the network.
   (requirement for this product, belief)
8. **Humans must be able to audit.** Truth in readable form; indexes derived.
   (requirement, belief)
9. **Forgetting is a feature.** Stale, legally hazardous or poisoned memory
   is a liability. (law)
10. **Similarity is not truth.** A retrieval result without provenance and
    freshness is a confident guess. (law)

## The minimal architecture they force

Seven parts, each traceable to a constraint:

| Part | Forced by |
|---|---|
| Append-only bitemporal truth log | 3, 8, 10 |
| Rebuildable derived indexes | 2, 8 |
| Context assembler (pager) | 2 |
| Write gate: provenance, trust, secret/injection screening | 4, 10 |
| Concurrency rule: ownership / leases, atomic writes | 5 |
| Handoff artifact | 1, 2 |
| Forget / erase path | 9 |

Everything else - reranker, daemons, UI, benchmark harness - is optional
tooling that must earn its place against a measured bottleneck.

## Where the bottleneck actually is

Ranked from evidence in [04-evidence-from-kodand.md](04-evidence-from-kodand.md):

1. **Integration into the agent loop** - the predecessor was never used
   automatically; agents had to remember to call it.
2. **Visible value** - nothing recalled at the right moment changed a
   decision.
3. **An undesigned protocol** - the design note itself defers it.
4. **Cost of the decision model** - a 1.3 GB CPU scorer whose ranking gain is
   unproven.
5. **Language** - no measured constraint points at it. See
   [06-decisions.md](06-decisions.md).

## The smallest reconstruction

Not the most impressive one: one SQLite database per project holding an
append-only datom log, an FTS view, five operations, and hooks on the
harness boundaries. No daemon, no reranker, no UI until the loop is measured.
