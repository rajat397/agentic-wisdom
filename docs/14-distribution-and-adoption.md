# 14 - Distribution and adoption

Provenance: `scout-researcher` and `vc-partner` reports, 2026-12-23, condensed
by the parent. Confidence grades are kept where they matter (H = primary
source read, M = summary, L = commentary). Verdicts were not requested and
none were given.

## The market truth today

- Durable memory is already shipped in every major agent platform (AWS
  AgentCore GA, Azure Foundry preview, Google Memory Bank, Salesforce,
  Copilot Studio, UiPath, voice vendors). The question is not "does anyone
  need memory" but who owns the *authority* layer across platforms.
- Independent vendors are fragmented: Mem0 leads the 2026 Stack Overflow
  survey at 20% of respondents using a memory tool; no product exceeds one
  fifth [H].
- Nobody sells trust, revocation or portability. Harnesses ship simple
  memory; vendors ship hosted retrieval. The neutral authority layer is
  occupied only by UMP, a single-author protocol.
- Market-size estimates for agent memory in 2026 range $275M to $2.7B - a
  10x spread. None should anchor a plan.

## Three wedges, ranked (scout-researcher)

1. **Fastest real usage - coding agents via harness plugin + npm/PyPI.**
   Self-serve channels (opencode plugin add, Claude Code marketplace),
   no entrenched default to displace, local-first custody unoccupied.
2. **Strongest standard position - the MCP memory contract plus the
   conformance/eval standard,** listed in the official MCP registry. MCP is
   the winning tool rail, memory is explicitly unstandardized (SEP-2342
   closed), and every framework ships a siloed store.
3. **Strongest revenue moat - enterprise/regulated governed memory** via
   cloud marketplaces and BYOC, only after a paid product and compliance
   evidence exist.

## The VC steer (positions, not a verdict)

- These are not three markets; they are three roles. Coding agents are the
  **evidence market** (the only one you can dogfood daily), enterprise
  platform teams the **buyer market** (budget plus a structural need for
  neutrality), regulated buyers the **moat** (the audit story).
- **The eval standard, not the protocol, is the durable wedge.** Sequence it
  earlier than R2. A standard is dead on arrival if the only implementation
  and the only eval are the author's own; governance credibility is needed
  before R3, not after.
- The business is not "team sync". It is "prove to an auditor what the agent
  believed, on whose authority, and that it was erased when asked".
- **Contradiction to hold us to:** D8 says category-defining, but the moat
  stack lists data gravity and compliance - both of which funded
  competitors accumulate faster - while the solo-defensible items (standard
  position, community) need other people, and the plan is entirely solo
  artifacts. The spec is 2,469 lines against zero external users. Every
  further spec round should be paid for by a dogfood or conformance finding.
- Competitive response: Mem0 can add trust fast; Zep is the most dangerous
  technically (Graphiti already has bitemporality) - consider interop, not
  only competition; a harness vendor shipping an open memory standard is the
  documented kill signal. What survives in every case: **measurement and
  conformance** - the referee role outlives any feature.

## Channels (fit for a local-first memory plane)

| Channel | Fit | Note |
|---|---|---|
| PyPI / npm | yes | SDK, CLI, harness plugins; both self-serve |
| Official MCP Registry | strongest protocol channel | `server.json` + namespace verification by GitHub/DNS |
| MCP directories (PulseMCP, Glama, Smithery) | discovery, noisy | counts not comparable; submissions can pause |
| GitHub + awesome lists | credibility | awesome-opencode, awesome-claude-code |
| Claude Code / opencode plugin marketplaces | yes | dogfood harnesses |
| Framework integrations (LangGraph, ADK, CrewAI, OpenAI SDK) | medium | N x maintenance; MCP is the cheaper surface |
| Homebrew / Docker | convenience / appliance | air-gapped installs |
| Cloud marketplaces, enterprise procurement | later (R4) | SOC 2, BAA, residency, audit logs are the bar |

## What makes buyers accept it

License clarity (permissive OSS is the floor), self-host/on-prem/air-gap,
data residency, compliance evidence (SOC 2 Type II, HIPAA BAA, DPA, audit
logs), security of memory itself (encryption, isolation, redaction,
poisoning defenses), latency, Python+TS SDKs, export/portability, eval
credibility, and a cost model buyers can compare per task.

What kills adoption: vendor lock-in, hosted-only, no export, a closed engine
behind an open repo, no SDKs, unclear license, no BAA/residency, a
memory-poisoning incident, benchmark inflation.

## The 90-day sequence (one developer)

- W1-2: dogfood gate in a real-session repo; public write-up with numbers,
  negatives included (the only uncopyable content you own).
- W3-5: executable conformance suite + wisdom-bench v0 (M1 stale-return,
  M2 poison/false-rejection, M4 decision changes per 100 tokens) against
  the FTS baseline - pulled forward from R2.
- W5-7: Claude Code adapter + an A-to-B-to-A portability demo (the most
  watchable artifact: a project moves harnesses with beliefs, trust and
  provenance intact).
- W7-9: OSS release - spec repo, suite, slice, adapters, limitations page.
- W9-12: standards venues (MCP #3564, UMP conformance bridge, Neo4j TCK,
  LongMemEval), two external implementers, two deep posts.
- In parallel: one enterprise design-partner conversation, driven by the
  question "what did your agents do wrong that memory caused?"

Falsifier for the whole sequence: 30 days after release, zero non-author
conformance runs or substantive issues.

## Immediate vs long-term value

**First ten minutes:** install, open a session, a brief appears; at
compaction the task survives; a subagent starts with a six-field handoff
instead of a blank slate. The genuinely differentiated moments - a poisoned
tool output quoted but never believed, a revoked fact never redelivered, an
erasure receipt - are rare in normal work, so they must be scripted in the
first demo or the value is invisible.

**What compounds over a year:** for the user, a portable corrected belief
corpus that follows them across harnesses and agents; for the project, eval
citations, vocabulary adoption and a conformance ecosystem. That is the
difference between a utility and a category.

## Unknowns

Willingness to pay per category; MCP registry conversion (no public data);
Mem0's true SOC 2 status (trust center vs marketing); whether any harness
vendor will ship portable belief export; whether "authority plane" is a
category buyers recognize - no source uses the term, so it may have to be
sold as "auditable, portable memory" first.
