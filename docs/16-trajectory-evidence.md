# 16 - Trajectory evidence (2026)

Provenance: `scout-researcher` evidence pass, 2026-12-23, over the claims in
[15-agentic-world-thesis.md](15-agentic-world-thesis.md). Firecrawl plus the
built-in search; exa not used. Grades: H = primary source read, M = summary or
sourced secondary, L = commentary. Verdicts per claim are the scout's; the
revisions in §11 are the parent's.

## 1. L-CAP - capability commoditizes, differentiation moves outward: MIXED

FOR
- Stanford HAI 2026 AI Index: top models converge (Anthropic 1503, xAI 1495, Google 1494, OpenAI 1481 Elo) and pressure shifts to cost, reliability, domain performance - https://hai.stanford.edu/ai-index/2026-ai-index-report/technical-performance (H)
- Epoch AI (May 2026): best open-weight model is ~4 months behind SOTA - https://epoch.ai/data-insights/open-closed-eci-gap (H)
- SemiAnalysis (Aug 2026): open models close the gap faster each era; Anthropic wins partly by productizing the model (Claude Code) - https://newsletter.semianalysis.com/p/are-open-models-catching-up (H)
- arXiv 2605.23950: harness-induced variance 7.8x model-induced, 6/9 ranking reversals across harnesses - https://arxiv.org/html/2605.23950 (M, preprint)
- arXiv 2608.26218: same model, better harness context treatment: SWE-bench Verified 43 -> 72 complete solutions - https://arxiv.org/abs/2608.26218 (M)

AGAINST
- arXiv 2610.04433: across 7 models x 3 production harnesses no harness leads consistently; a harness swap flips ~13% of tasks (same as a rerun), a model swap flips 26% - https://arxiv.org/html/2610.04433 (M)
- arXiv 2607.22585: most pairwise harness pass-rate differences are not statistically distinguishable at n=50 - https://arxiv.org/abs/2607.22585 (M)
- Stanford HAI 2026: the open-closed gap reopened in 2025; 6 of the top 10 are closed (H)

## 2. L-CTX - context is scarce, memory is paging: SUPPORTED

- Anthropic Engineering: context is "a finite resource with diminishing marginal returns"; recommends compaction, structured note-taking, subagents returning 1-2k tokens - https://www.anthropic.com/research/effective-context-engineering-for-ai-agents (H)
- Chroma "Context Rot" over 18 models: performance degrades non-uniformly with input length; focused ~300-token prompts beat ~113k full prompts on LongMemEval - https://www.trychroma.com/research/context-rot (H)
- Claude Cookbook (Mar 2026): memory, compaction and tool clearing are distinct primitives; "neither [clearing nor compaction] helps when a new session starts" - https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools (H)
- AAIF CTO (Nov 2026): carrying context between models and harnesses "remains difficult" - https://thenewstack.io/agentic-ai-foundation-projects/ (M)

## 3. L-MULT - agents multiply; shared truth needs ownership: SUPPORTED (coordination), PARTIAL (conflict records)

- MAST (NeurIPS 2025): 14 failure modes; inter-agent misalignment includes context loss, ignoring peer input, information withholding - https://arxiv.org/abs/2503.13657 (H)
- CloudThinker Engineering (Sep 2026): "Two writers shared one folder. A nightly agent could edit the same leaves as the chat agent. We deleted it" - https://engineering.cloudthinker.io/journeys/agentic-memory/02/ (M)
- Ten-agent fleet record (Oct 2026): 64 of 1,501 memory files silently dropped from retrieval over a container-uid mismatch, no log line - https://doi.org/10.5281/zenodo.23404009 (M)
- Copilot Memory: repository facts carry citations validated against the current branch, with 90-day expiry - https://gethrbr.com/blog/claude-code-memory-vs-codex-cursor-copilot (M)
- "Governed Memory" production paper (Nov 2026): append-only spine, agents propose, one human merges, authority recomputed at application - https://doi.org/10.5281/zenodo.24043636 (M)

## 4. L-ACC - accountability becomes procurement: SUPPORTED IN DIRECTION, WEAKER ON TIMING

- EU AI Act: Digital Omnibus Regulation (EU) 2026/1744 (adopted 2026-07-08, in force 2026-07-27) moved Annex III high-risk duties from 2026-08-02 to **2027-12-02**; GPAI duties since Aug 2025; transparency Aug 2026 - https://www.swfte.com/eu/ai-act-timeline, https://learnframe.com/blog/ai-act-delay-certification-bodies (M, secondary citing EUR-Lex)
- Gartner 2026 Hype Cycle: only **17%** of organizations have deployed agents; >60% expect to within two years; 74% see agents as a new attack vector; only 13% strongly agree governance structures exist - https://www.gartner.com/en/articles/hype-cycle-for-agentic-ai (H)
- Gartner (Dec 2026): 35% of organizations remain locked in the AI pilot phase - https://www.gartner.com/en/newsroom/press-releases/2026-12-08-gartner-says-35-percent-of-organizations-remain-locked-in-the-ai-pilot-phase (H)

## 5. L-PORT - harnesses churn; state must be portable: SUPPORTED

- Anthropic Help Center (Dec 2026): memory import/export exists, but import is pasted text ("experimental... may not always successfully incorporate"), export is a markdown zip - https://support.claude.com/en/articles/12123587-import-and-export-your-memory-from-claude (H)
- Anthropic data export: exported data cannot be imported into another personal Claude account - https://support.claude.com/en/articles/9450526-export-your-claude-data (H)
- Codex `/import` copies a Claude Code project's memories **once**; "nothing flows back"; Claude auto memory is machine-local - https://gethrbr.com/blog/claude-code-memory-vs-codex-cursor-copilot (M)
- MacPaw Research (Jul 2026): memory is "locked inside each vendor's proprietary storage, in incompatible shapes, with no way to move it and no way to prove it was ever deleted" - https://research.macpaw.com/publications/portable-memory/portable-memory.pdf (M-H)

## 6. L-ATK - memory poisoning outlives sessions: SUPPORTED

- Cisco (Apr 2026): poisoned Claude Code memory persisted across projects, sessions and reboots; the fix (v2.1.50) removed user memories from the system prompt; Anthropic's position: the local user principal is fully trusted - https://blogs.cisco.com/ai/identifying-and-remediating-a-persistent-memory-compromise-in-claude-code (H)
- Microsoft Security (Feb 2026): "AI Recommendation Poisoning" - 50+ hidden prompts from 31 companies trying to be remembered as trusted sources (ATLAS AML.T0080/T0051) - https://www.microsoft.com/en-us/security/blog/2026/02/10/ai-recommendation-poisoning/ (H)
- Copilot Memory poisoning via a summarized web page, persisted across work/web contexts; mitigated globally - https://enklypesalt.com/posts/context-collapse-part1-poisoning-copilot-memory/ (M)
- OWASP GenAI (May 2026): "Memory is a feature. It is also an attack surface." - https://genai.owasp.org/2026/05/13/memory-is-a-feature-it-is-also-an-attack-surface/ (M)
- MemPoison (arXiv 2607.14651): persistent-memory poisoning benchmark; write-time defenses degrade on harder attacks - https://arxiv.org/html/2607.14651v2 (M)
- OpenAI memory injection (2024) closed as "safety issue, not a security concern"; exfiltration fixed, memory writes stayed possible - https://arstechnica.com/security/2024/09/false-memories-planted-in-chatgpt-give-hacker-persistent-exfiltration-channel/ (H)

## 7. L-AUD - auditability becomes procurement: MIXED

- W3C AI Agent Memory Interoperability CG charter v1.1: regulatory crosswalk pack maps memory protocol to GDPR Art. 17, EU AI Act, NIST AI RMF, ISO 27001/42001, HIPAA, PIPL - https://www.w3.org/community/ai-agent-memory-interop/2026/11/23/charter-ai-agent-memory-interoperability-community-group-v1-1/ (H)
- No public record of a deal decided on memory audit was found. The thesis's "belief" tag is correct.

## 8. S1/S2/S3 staging: SUPPORTED WITH CORRECTIONS

- S1 populated: Claude auto memory (Feb 2026), Codex memories (off by default), Copilot Memory GA (Oct 2026, hosted on GitHub), Gemini experimental Auto Memory - https://gethrbr.com/blog/claude-code-memory-vs-codex-cursor-copilot, https://diffox.ai/blog/coding-agent-memory (M)
- MCP maintainers declined memory: MIF SEP #2342 closed - "get adoption and then bring it back"; "MCP ... is not necessarily opinionated about what is being transported" - https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2342 (H)
- **IETF agentproto WG (chartered 2026-10-08) explicitly excludes** "conversation memory, retrieved documents, or prompts" (W3C charter §6) - https://www.w3.org/community/ai-agent-memory-interop/ (H)
- W3C "AI Agent Memory Interoperability" CG (v1.0 Jun 2026, v1.1 Nov 2026) is built on one vendor's individual I-D (draft-saihm-memory-protocol-03, never adopted by an IETF WG) - same URL (H)
- AAIF/Linux Foundation hosts MCP, A2A, Agent Skills but **no memory format** as of Nov 2026 - https://thenewstack.io/agentic-ai-foundation-projects/ (M)
- Competing S2 shapes: MacPaw Portable Memory (.mem, deletion tombstones, Ed25519), Cognition Agent Memory Repo (git-based), Open Memory Protocol (five verbs), Letta Agent File, Cognee COGX - https://aiagentmemory.org/articles/open-agent-memory-format/ (M)
- S3: one production paper with a human merge gate; no cross-organization belief exchange found (M)

## 9. Agent identity: SUPPORTED THAT IDENTITY IS PROGRESSING AND FRAGMENTING

- MCP authorization: protected server = OAuth 2.1 resource server, RFC 9728, RFC 8707, Client ID Metadata Documents; "Authorization is OPTIONAL" - https://modelcontextprotocol.io/specification/draft/basic/authorization (H)
- MCP OAuth cannot prove which agent or runtime holds a token; verifiable workload identity still needed - https://aembit.io/blog/mcp-oauth-2-1-pkce-and-the-future-of-ai-authorization/ (M)
- AgentID individual I-D submitted to the OAuth WG (Mar 2026) - https://datatracker.ietf.org/doc/draft-gudlab-agentid-protocol/ (M)
- "State of AI Agent Identity 2026" (Sep 2026): no cross-industry delegation object has emerged; MCP auth identifies an OAuth client, not a portable agent identity - https://www.agenid.com/state-of-agent-identity (M)
- OpenID AAuth Protocol 1.0 draft 00 (Dec 2026): five resource-access modes, "agent governance as an orthogonal layer" - https://openid.net/specs/aauth-protocol-1_0.md (H)
- Payments: x402 (Coinbase) and Machine Payments Protocol (Stripe+Tempo, Mar 2026); x402scan reports $52.4M settled all-time across 195M+ transactions - https://agentcash.dev/learn/payments-for-ai-agents (M)

## 10. Counter-thesis - harness-native memory absorbs everything: MIXED

FOR: Copilot Memory GA is real shared memory (repo facts, citation-validated, expiring); Claude auto memory; Codex memories; Gemini Auto Memory; Anthropic ships memory import/export; MCP treats memory as a tool concern; one team retired its graph for markdown files ("the agent already has a computer").
AGAINST: no cross-harness sharing (Copilot facts never reach Claude/Codex; Codex import is one-way; Claude memory is machine-local); no standard and no neutral home (MCP declined, IETF excludes, AAIF has no memory project, W3C CG anchored to one vendor draft); poisoning incidents are handled by vendor security boundaries, not user-controllable authority; enterprises need authority semantics beyond storage.
The thesis's own falsifier (vendors ship portable, audited belief export) is **not met**: what ships is experimental paste-based import, not audited belief export.

## 11. Revisions applied to docs/15 (parent)

1. L-CAP: keep the first half (capability converges), soften the second: context *management* differentiates; harness brand advantage is often statistically indistinguishable from a rerun.
2. S1/S2/S3: S2 is crowded - MCP declined, IETF explicitly excludes memory, a W3C CG exists around one vendor draft, plus MacPaw/Cognition/OMP/Letta/COGX proposals. The "UMP only" framing is retired.
3. L-ACC/L-AUD: the regulatory clock slipped (EU high-risk duties to 2027-12-02) and only 17% of orgs have deployed agents; procurement pressure is a 2027-28 event, still a belief.
4. L-MULT: the dominant documented failure is silent context/provenance loss at handoffs and two-writer races; conflict-record mechanisms are rare, while human merge gates and citation validation are actual practice.
5. L-ATK: poisoning is proven in production; **revocation is not observable anywhere** - vendor fixes remove memory from the prompt rather than make it revocable. That gap is precisely the product thesis, and it is now evidenced rather than asserted.
