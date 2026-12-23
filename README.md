# agentic-wisdom

A memory plane for coding agents: the subset of the past that a later agent is
allowed to rely on, with provenance, trust, freshness and revocation.

This repo carries the first-principles design discussion before any code.
Kodand (`rajat397/kodand`) is kept only as a reference point and evidence
source; nothing here is built on its architecture.

## The one-sentence frame

A harness is a stateless runtime with a finite context window that periodically
destroys state (compaction, subagent spawn, session end, harness switch).
Wisdom is whatever survives those boundaries with authority.

## Doc index

| Doc | What it holds |
|---|---|
| [docs/01-constraints-and-derivation.md](docs/01-constraints-and-derivation.md) | The irreducible constraints and the minimal architecture they force |
| [docs/02-harness-boundaries.md](docs/02-harness-boundaries.md) | What harnesses already provide, the boundary events, and the five-op mapping |
| [docs/03-wisdom-model.md](docs/03-wisdom-model.md) | Truth log, trust by channel, the wisdom ladder, paging, concurrency, forgetting |
| [docs/04-evidence-from-kodand.md](docs/04-evidence-from-kodand.md) | Measured state of the predecessor, with numbers and sources |
| [docs/05-open-questions.md](docs/05-open-questions.md) | Pre-registered questions, their cheapest decisive test, and kill signals |
| [docs/06-decisions.md](docs/06-decisions.md) | Decided, pending, rejected - with reasons |
| [docs/07-product-thesis.md](docs/07-product-thesis.md) | The category attempt: the claim, the vocabulary, the moat stack, the falsifiable world-change test |
| [docs/08-roadmap.md](docs/08-roadmap.md) | Gated rungs R0-R4: ambition sets direction, evidence sets pace |
| [docs/09-protocol-spec.md](docs/09-protocol-spec.md) | Protocol spec v0.1: datoms, trust, five ops, paging, erasure, concurrency, harness profile, wire surface, conformance tests, wisdom-bench metrics |
| [docs/10-landscape-research.md](docs/10-landscape-research.md) | Verified external landscape: harness hook surfaces and transcripts, prior art, protocols, benchmarks |
| [docs/11-gap-map.md](docs/11-gap-map.md) | Nine gaps nobody owns, why they persist, and the conversations worth joining |
| [docs/12-spec-adversarial-review.md](docs/12-spec-adversarial-review.md) | Adversarial review record of spec v0.1 |
| [docs/13-R0-slice-plan.md](docs/13-R0-slice-plan.md) | The R0 reference slice plan: modules, DDL, op signatures, TDD order, adapter wiring, dogfood gate |
| [docs/14-distribution-and-adoption.md](docs/14-distribution-and-adoption.md) | Market truth, three ranked wedges, channels, 90-day sequence, immediate vs compounding value |
| [docs/15-agentic-world-thesis.md](docs/15-agentic-world-thesis.md) | The first-principles vision: the laws of the agentic trajectory, three stages of memory, the authority plane and what winning changes |
| [docs/16-trajectory-evidence.md](docs/16-trajectory-evidence.md) | 2026 evidence for or against each thesis claim, graded, with the revisions it forced |
| [docs/17-funding-and-bets.md](docs/17-funding-and-bets.md) | Funding, revenue, valuations and where the capital actually is - and the vision it implies |
| [docs/18-product-definition.md](docs/18-product-definition.md) | The deepest-root product definition: outcome-learning authority plane, the recursive loop, adoption design, the toy test |
| [docs/PROGRAM-STATE.md](docs/PROGRAM-STATE.md) | Durable session checkpoint: current phase, next move, resume pointers |
| [docs/reference/kodand-agent-feedback.md](docs/reference/kodand-agent-feedback.md) | The original agent-feedback design note (source spec, copied from kodand) |

## Status

Pre-code. Protocol spec v0.1 written; landscape researched; gap map done.
No implementation exists yet.
