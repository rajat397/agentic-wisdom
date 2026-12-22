# 10 - External landscape research

Provenance: produced by the `scout-researcher` subagent on 2026-12-23, read-only
research over locally installed harness files, official docs and papers.
Confidence grades: high = primary source read; medium = summary; low =
secondary commentary. Kept verbatim (minus formatting noise) as the evidence
base for protocol decisions.

## A. Harness boundary surfaces

### A1. Lifecycle events, injection and blocking

| Harness | Lifecycle events available | Can inject context | Can block / steer |
|---|---|---|---|
| **opencode** (installed, 1.18.35) | Plugin hooks (`~/.config/opencode/node_modules/@opencode-ai/plugin/dist/index.d.ts`): `chat.message`, `chat.params`, `chat.headers`, `command.execute.before`, `experimental.chat.messages.transform`, `experimental.chat.system.transform`, `experimental.compaction.autocontinue`, `experimental.session.compacting`, `experimental.text.complete`, `permission.ask`, `shell.env`, `tool.definition`, `tool.execute.before`, `tool.execute.after`; bus events incl. `session.created`, `session.idle`, `session.compacted`, `session.deleted`. Local mapping doc `~/.config/opencode/README.md` maps SessionStart->`session.created`, Stop->`session.idle`, SessionEnd->`session.deleted`, PreCompact->`experimental.session.compacting`. | Yes: `experimental.chat.system.transform` pushes into the system prompt; the prompt-admission hook can rewrite/add files (opencode.ai docs). | Yes: `tool.execute.before`, `permission.ask`, `command.execute.before`; a plugin can nudge a session with a synthetic prompt. |
| **Claude Code** (installed, 2.1.322) | `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `UserPromptSubmit`, `SessionStart`, `SessionEnd`, `Stop`, `SubagentStop`, `PreCompact`, `Notification` (`~/.claude/plugins/.../hook-development/SKILL.md`; also `~/.config/opencode/hooks/hooks.json`). | Yes: SessionStart and UserPromptSubmit stdout/`systemMessage` become context; PreCompact can add info to preserve. | Yes: PreToolUse `permissionDecision: allow/deny/ask`, exit 2 blocks; Stop/SubagentStop `decision: block`. |
| **Codex CLI** (not installed here) | `PreToolUse`, `PermissionRequest`, `PostToolUse`, `PreCompact`, `PostCompact`, `UserPromptSubmit`, `SubagentStart`, `SubagentStop`, `Stop`, `PreModelRequest`, `PostModelRequest`, `Interrupt`, `SessionStart`, `SessionEnd` (learn.chatgpt.com/docs/hooks). | Yes: hook `additionalContext` with `additionalContextLimit` (default 2500 tokens). | Yes: hooks are part of the loop; command + `mcp_tool` handlers supported. |
| **Cursor** | `sessionStart`/`sessionEnd`, `preToolUse`/`postToolUse`/`postToolUseFailure`, `subagentStart`/`subagentStop`, `beforeShellExecution`/`afterShellExecution`, `beforeMCPExecution`/`afterMCPExecution`, `beforeReadFile`/`afterFileEdit`, `beforeSubmitPrompt`, `preCompact`, `stop`, `afterAgentResponse`/`afterAgentThought`, Tab events, `workspaceOpen` (cursor.com/docs/hooks). | Yes: `sessionStart` returns `additional_context`; `stop`/`subagentStop` can return `followup_message`. | Partly: `beforeSubmitPrompt` `continue:false` blocks; tool/MCP hooks allow/deny; `sessionStart` cannot block. |

### A2. Transcript storage and local-binary invocation

| Harness | Transcript path / format | Hook/plugin can invoke a local binary? |
|---|---|---|
| **opencode** | `~/.local/share/opencode/opencode.db` - SQLite (verified locally; tables `session`, `message`, `part`, `event`, `session_input`, `todo`; 2,341 sessions). Legacy JSON under `storage/` migrated. Session diffs as JSON in `~/.local/share/opencode/storage/session_diff/`. | Yes: plugins run in-process with a Bun shell; `hooks.json` entries execute `node ...` locally. |
| **Claude Code** | `~/.claude/projects/<slugified-cwd>/<session-uuid>.jsonl` (verified locally; line objects carry `type`, `message`, `uuid`, `parentUuid`, `timestamp`, `sessionId`, `cwd`, `version`, `gitBranch`, `isSidechain`). Auto-memory beside it: `memory/MEMORY.md` + topic files. Old transcripts pruned after `cleanupPeriodDays`; memory files excluded. | Yes: command hooks are arbitrary shell commands. |
| **Codex CLI** | `~/.codex/sessions/rollout-<timestamp>-<uuid>.jsonl`, JSONL, plus `history.jsonl` (repo code comment; docs warn the format is not a stable interface). | Yes: `"type": "command"` handlers. |
| **Cursor** | `transcript_path` input field and `CURSOR_TRANSCRIPT_PATH` env var; on-disk path pattern unpublished (unknown). | Yes: hooks are subprocesses speaking JSON over stdio. |

## B. Native memory features per harness (2026)

| Harness | Instruction files | Skills | Subagents | Compaction | Memory tools / other |
|---|---|---|---|---|---|
| opencode | AGENTS.md global + project; `instructions` array | SKILL.md dirs from `./skills`, `~/.agents/skills`, `~/.config/opencode/skills` | Agent definitions `mode: "subagent"` | Yes: summaries + `experimental.session.compacting` hook | Plugin storage (SQLite-backed); no built-in cross-session memory product observed |
| Claude Code | CLAUDE.md (project/user/org); reads AGENTS.md in place | Yes | Yes; subagents can have own auto memory `agent-memory/<name>/` | Yes; CLAUDE.md + auto memory survive compaction | Auto memory (Claude-written notes, types user/feedback/project/reference; MEMORY.md first 200 lines or 25KB loaded); API memory tool + context editing |
| Codex | AGENTS.md global `~/.codex/AGENTS.md` + repo | Yes: `~/.agents/skills`, `.agents/skills` | Yes | Yes: `/responses/compact` returns opaque `encrypted_content`; auto via `auto_compact_limit` | Memories toggled with `/memories` (inject / generate / off) |
| Cursor | Rules: `.cursor/rules/*.mdc`, user rules, team rules, AGENTS.md | Skills dir observed locally | Yes (hook fields `subagent_type`, `agent_transcript_path`) | `preCompact` hook | No documented Memories feature in 2026; old page redirects to Rules |
| API side (Anthropic) | - | - | - | Server-side compaction `compact_20260112` | Memory tool `memory_20250818`: client-side `/memories` file ops; storage, expiry, path-traversal are the app's responsibility |

## C. Prior art: memory products and frameworks

| System | Storage model | Bitemporal | Provenance / trust | Expiry | Portable export | Local vs hosted | OSS | Maturity |
|---|---|---|---|---|---|---|---|---|
| **Mem0** | LLM-extracted facts in SQL (source of truth) + vector + entity store; per-memory history; graph platform-only | No (temporal reasoning/decay Platform-only; OSS ADD-only) | Metadata + entity IDs; no trust model | `expiration_date` TTL (platform) | API `get_all`; standard DBs | OSS self-host + platform | OSS core (license unverified) | Established, widely integrated |
| **Letta / MemGPT** | In-context memory blocks (XML, char limits) + archival vector DB + files (MemFS) + conversation search | No; blocks are last-write-wins, documented | No trust model | No TTL documented | Not verified | OSS + Letta Cloud | Yes | Established framework/product |
| **Zep / Graphiti** | Temporal knowledge graph (episodes -> entities -> facts) on a graph DB | **Yes** - `t_valid/t_invalid`, `t'_created/t'_expired`; contradiction invalidates, never deletes | Non-lossy episode provenance; no trust scoring | Invalidation instead of TTL | Not verified | OSS Graphiti + hosted Zep | Graphiti OSS | Research paper + product |
| **supermemory** | Vector-graph DB; extracted memories + user profiles; namespaces | Not claimed | Source passages returned; no trust model | Auto-forgetting; contradiction resolution | Not verified | Hosted; free local binary (engine closed) | SDKs/plugins OSS; engine not | Commercial, active |
| **cognee** | Three stores: relational (documents/chunks/provenance), vector, graph; session + permanent memory; API `remember/recall/improve/forget` | Not established (versioned metadata) | Provenance in relational store; no trust tier | `forget` op | Not verified | Self-host default + cloud | Apache-2.0 | Active OSS |
| **LangMem** | SDK over any store; namespaces; semantic/episodic/procedural; collections vs profiles | No | Metadata only | No | Backing store | Local library / platform | Yes | SDK |
| **MemoryOS** | Hierarchical short/mid/long-term; FIFO chains; segmented pages | No | No | FIFO eviction | Not verified | Research code | Repo exists | EMNLP 2025 paper |
| **A-MEM** | Zettelkasten notes with keywords/tags/links; memory evolution rewrites neighbours | No | Content + timestamp | No | Not verified | Research code | Repo exists | NeurIPS 2025 paper |
| **MemOS** | `MemCube` over parametric/activation/plaintext memory | No | Governance metadata | Lifecycle governance claimed | Not verified | Research + product | Unverified | Paper/product |
| **MCP memory server** | Local knowledge graph: entities, observations, active-voice relations | No timestamps | No | No | `read_graph` JSON | Local stdio | Yes | Reference impl |
| **Anthropic memory tool** | Client-side directory under `/memories`, six file ops | No (app may add) | No; app responsible for filtering | App responsibility | Plain files | Wherever app stores | SDK helpers OSS | GA |
| **UMP (Universal Memory Protocol)** | Portable record: kind, body, scope, time, lifecycle, relations, provenance, consent, integrity | Bi-temporal `valid_at` at L2 | Provenance + consent + signed records at L3 | Lifecycle fields | Yes: `*.ump.json` / `*.ump.md`, MCP/HTTP/file bindings | `~/.ump/memory.ump.json` reference server | Apache-2.0 | New: single author, 34 stars, 2026-06-04 |
| **Newer ones** | **Honcho** (peer modelling, Postgres+pgvector, AGPL), **Memobase** (profiles + time-aware events, Apache-2.0), **memU** (markdown memory FS), **ByteRover** (markdown context tree), **Hindsight** (KG + `reflect`), **Mnemosyne** (local SQLite FTS5), **Memori** (trace capture) | Mostly not claimed | Mostly not | Mostly not | Varies | Mixed | Several | Mostly young |

## D. Protocols / standards

| Item | Status | Details |
|---|---|---|
| **MCP spec** | Current version **2026-07-28** | Server features: resources, prompts, tools; client feature: elicitation. Sampling, roots and logging deprecated (SEP-2577), functional >= 12 months. Stateless, self-contained requests with per-request capability negotiation (`server/discover`); `extensions` capability. Resource subscriptions via `subscriptions/listen`. |
| **Memory in MCP** | Not standardized | SEP-2342 "Memory Interchange Format" was **closed**; maintainers said MCP should not standardize memory until the ecosystem converges (discussion #2687). Memory rides over ordinary tools/resources today. |
| **UMP** | v0.1 announced 2026-06-06; repo says Stable v1.0 | Six ops `capabilities/recall/remember/get/revise/forget` (+feedback, subscribe); five kinds (semantic/episodic/procedural/working/identity); conformance L0-L3 (L2 = revise/forget, bi-temporal `valid_at`, provenance, scope/consent; L3 = signed integrity, capability tokens, injection-resistant rehydration). |
| **neo4j-labs/agent-memory-tck** | Neo4j Labs experimental | 189 executable TCK scenarios; Bronze/Silver/Gold/Platinum tiers; cross-language clients. Vendor-specific data model, not a neutral standard. |

## E. Public benchmarks

| Benchmark | What it measures | Known validity / gaming issues |
|---|---|---|
| **LoCoMo** | Very long-term conversational memory: 10 conversations, ~600 turns / 16K tokens / up to 32 sessions; QA (single-hop, multi-hop, temporal, open-domain, adversarial), event-graph summarization, multimodal dialog generation | QA scored by token-F1 partial match; synthetic LLM-generated dialogues; only 10 conversations; scoring-target choice flips rankings (raw vs source vs canonical evidence changes nDCG on 83-94% of queries). |
| **LongMemEval** | Five abilities: information extraction, multi-session reasoning, temporal reasoning, knowledge updates, abstention | Synthetic conversations; MemDelta shows reported gains conflate memory method with model/embedding/retrieval changes (embedding swap alone +/-6.2pp; agent self-memory 42% < basic retrieval 47%); scoring-target sensitivity; reliability can drop 16-20pp as irrelevant sessions accumulate. |
| **MemBench** | Factual + reflective memory; participation vs observation; effectiveness, efficiency, capacity | Self-reported metrics; not independently audited to my knowledge. |
| **P-Mem** | **Correction: P-Mem is not a benchmark.** It is *Provenant Memory*, the system in "MoM: Memory of Memory" (typed provenance graph, active frontier, supersede/contest/revoke). It reports stale-answer rate (19.4%->10.9% on LongMemEval-s) and revision-chain recovery (100% vs 25%). The benchmark it names is **MemoryAgentBench**. Preference-benchmark candidates: PrefEval (ICLR 2025), PersonaMem-v2. | n/a |
| **PersonaMem-v2** | Implicit personalization: 1,000 simulated interactions, 300+ scenarios, 20k+ preferences, 128k contexts | Frontier models 33-55%; static vs dynamic and stereotype bias affect scores; authors' own memory model wins (self-evaluation risk). |

## Explicit unknowns

1. Cursor's exact transcript path/format.
2. Current status of Cursor Memories in shipped versions (conflicting secondary reports).
3. Codex CLI hook wiring and transcript path (not installed locally; docs only).
4. Licenses of Mem0, Graphiti/Zep, MemoryOS, A-MEM, UMP server details.
5. Whether opencode hooks fire reliably in every path (docs describe deterministic admission; not measured).
6. UMP adoption beyond its single author and whether its conformance suite is independent.
7. Gemini CLI / Factory / other harnesses: boundary surfaces not investigated.
8. Export portability for Letta, supermemory, Zep, cognee, MemoryOS, A-MEM.
9. MCP memory server's on-disk file path/format.
10. Exact `cleanupPeriodDays` default and retention behaviour per harness.

## What this implies for our protocol

1. **The boundary model is validated, but the adapter surface is larger than four harnesses.** Every major harness exposes session-start, prompt-submit, pre/post-tool, pre-compact, stop and subagent-stop equivalents, and every one can invoke a local binary. Names differ per harness, so the per-harness profile file is mandatory.
2. **Transcript heterogeneity is the real ingester cost.** Claude Code and Codex write JSONL; opencode writes SQLite; Cursor hides its path. The durable backstop must be per-harness; hooks stay the real-time path.
3. **Bitemporality differentiates among products, not among specs.** Zep/Graphiti ships it; UMP names it at L2. Treat UMP as the closest protocol prior art and differentiate on trust-by-channel authority, the rung ladder, the eval standard, and a working reference implementation.
4. **No surveyed product has a trust taxonomy.** The "untrusted input is data forever" rule is unoccupied space.
5. **Prior-art urgency:** UMP (2026-06) already uses `remember/recall/revise/forget`, bitemporality and conformance levels. The moat must lean on the eval standard and measured stale/poison metrics - the protocol vocabulary is no longer novel by itself.
6. **Benchmark choice must be adversarial, not leaderboard-chasing.** LongMemEval and LoCoMo are scoring-target sensitive and confounded; none measures revocation, trust, or cross-harness handoff. Our eval must add those, with fixed embeddings and baselines.
