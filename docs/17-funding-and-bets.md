# 17 - Funding, revenue and the bets the field is making

Provenance: `scout-researcher` report, 2026-12-24, firecrawl + built-in search,
exa not used. Grades: H = announced/primary figure read, M = credible press,
L = estimate/hearsay. "Not public" is stated rather than guessed. Tables are
condensed; full source URLs live in the scout report of that date.

## Pure-play memory startups (disclosed rounds)

| Company | Latest round | Raised / investors | Valuation | Revenue |
|---|---|---|---|---|
| Mem0 | Series A, 2025-10-28 | $24M total ($3.9M seed + $20M A); Kindred, Basis Set, Peak XV, GitHub Fund, YC | Marks conflict: $80M vs $150M (third-party, L) | Not public (~$1-3M ARR estimates, L) |
| Letta | Seed, 2024-09-24 | $10M; Felicis | $70M post (M) | Not public |
| Zep | 2023-24 | $2.3M per PitchBook; S&P 451 says $7.4M backing | Not disclosed | "Nearing $1M ARR" (company-reported, M) |
| Supermemory | Seed, 2025-10-06 | $2.6-3M; Susa, Browder, SF1 | ~$40M post reported (L) | Not public |
| Cognee | Seed, 2026-02-19 | $7.5M; Pebblebed, 42CAP, Vermilion | Not disclosed | Not public; 70+ live companies (company) |
| LangChain/LangSmith | Series B, 2025-10-20 | $125M; IVP, Sequoia, Benchmark, CapitalG | **$1.25B post** | $12-16M ARR reported mid-2025 (M) |
| Chroma | 2023 seed, acquired 2026 | $20.3M total | $75M (2023) | Not public; joined Replit |
| Honcho (Plastic Labs) | Series seed, 2026-12 | $10M; Four Rivers + Long Journey, Variant, Mozilla | Not disclosed | Not public; 60k users (company) |
| Hindsight (Vectorize) | Seed, 2024-04 | $3.6M; True Ventures | Not disclosed | Not public |

**Read:** disclosed pure-play memory rounds sum to roughly **$64-69M** (my
arithmetic from the table, L). That is less than one round at Decagon
($250M) or most of Braintrust's ($80M).

## Where the capital actually is

| Bet | Evidence |
|---|---|
| **Vertical agent outcomes** | Sierra $1.75B Series F at **$30B** (2026-11-23); Decagon $250M D at **$4.5B** (2026-01); Salesforce bought Fin for **~$3.6B** (announced 2026-06-15, closed 2026-09-10; Fin ~$100M AI-agent ARR, Reuters, H) |
| **Agent identity** | NewCore $66M seed at $300M post; Oasis Security $120M B; Oak $60M seed; Mintive, Beltic, Alien, Endeem seeds - identity seed rounds alone (~$126M for NewCore+Oak) exceed all disclosed memory funding |
| **Context observability/eval** | LangChain $1.25B post; Braintrust $80M B at $800M post (2026-02-17) |
| **Retrieval primitives (consolidating)** | Qdrant $50M B (2026-03-12); Weaviate needed a Ricoh strategic; Chroma absorbed by Replit (2026-10-23) |

## Hyperscaler memory as a metered commodity

- AWS AgentCore Memory: $1.00/GB ingest, $0.20/GB retrieve, $0.10/GB-month storage, $0.50/1K retrievals (since 2026-10-06).
- Microsoft Foundry Memory: $0.25/1K STM events, $0.25/1K LTM memories/month, $0.50/1K retrievals (preview; billing since 2026-06-01).
- Google Memory Bank: $0.30/GiB-month storage + per-read/write vCPU charges (since 2026-09-01).
- Anthropic, OpenAI, Copilot: memory bundled into subscriptions, no separate fee.

The three hyperscalers independently converged on the same shape: **per-operation metering, cheap storage, paid retrieval**. Memory is priced like a utility, the way object storage was in 2008.

## Standards bodies

- MCP: memory SEPs declined (SEP-2342 closed 2026-03; #3564 closed 2026-11 with "start a Working Group").
- IETF agentproto WG (chartered 2026-10-08): explicitly excludes conversation memory, retrieved documents, prompts.
- W3C AI Agent Memory Interoperability CG (39 participants, 10 orgs): normatively references one vendor's individual draft (draft-saihm-memory-protocol-03), never adopted by IETF; the chair maintains that implementation.
- AAIF/Linux Foundation (MCP, A2A, Agent Skills hosted): no memory-format project as of Nov 2026.

## Market sizing

2026 estimates span $275M (narrow attributable memory infra, Research&Markets) to $2.7B (broad memory management incl. services, Stratistics), with $0.5-0.8B and $1.28B in between. The spread is a **scope artifact**; none publishes a reproducible bottom-up model. Given sub-$10M disclosed ARR per pure-play vendor, the low end is the more defensible for pure memory infrastructure (L).

## What the capital says (synthesis)

1. **Memory as storage is not a venture thesis.** It is metered by hyperscalers at commodity prices, given away by model vendors, bundled by platforms, and pure-plays have raised ~$65M in total.
2. **Memory as authority is being bet on - but inside platforms and identity companies.** Salesforce ties memory to agent identity and Data 360 permissions; identity startups raise at 10-50x the cheques. The authority layer is real; the question is whether a neutral third party can own it.
3. **The underfunded gaps** are exactly our gaps: portable principal-owned memory, memory governance (provenance, revocation, verifiable deletion, audit), and a neutral memory-quality benchmark.

## The vision this implies

Over the next 3-5 years every deployed agent will have an identity, a permission set and a memory. Identity is being built now and funded heavily; memory is being commoditized. The unclaimed seat is the **authority over memory** - the portable, auditable, revocable belief record owned by the principal - which is the same seat agentid occupies for actions. Identity plus wisdom is the passport plus the record of the agent economy.

The load-bearing belief: a party cannot credibly audit its own memory. If that is true, neutrality wins the seat; if hyperscaler and harness memory are "good enough", the standalone layer dies. Our falsifiers already say so.
