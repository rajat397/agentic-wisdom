# Findings (compact, graded)

Legend: H = read the primary source directly; M = read a summary/secondary.

- **R1 (H, docs/01):** Ten irreducible constraints; minimal architecture = append-only
  bitemporal log, rebuildable indexes, pager, write gate, leases, handoff, forget. The
  design is forced, not chosen. Bottleneck ranking: integration > visible value >
  undesigned protocol > scorer cost > language.
- **R2 (H, docs/02 + installed plugin types):** Integration unit is a boundary event,
  not a command. opencode currently exposes `event` (bus, incl. `session.idle`),
  `chat.message`, `tool.execute.before/after`, `experimental.session.compacting`,
  `experimental.compaction.autocontinue`, `permission.ask`. Hook names are volatile;
  verify at adapter build.
- **R3 (H, docs/03):** Datom fields fixed; log wins over indexes; trust by channel;
  three rungs; three delivery tiers (brief ~200-300 tokens, recall ~2k, handoff);
  five ops; SQLite WAL single writer + leases; TTL by trust class; crypto-shred +
  redaction datoms; portability via SQLite + JSONL.
- **R4 (H, docs/04):** Measured predecessor facts: 69 memories across six projects;
  7 user-provenance events; 36 modules / 6421 LOC; suite does not finish in 600 s;
  reranker ~1.3 GB / ~30 s boot (documented, not re-measured here). These are the only
  measured facts about the problem space we have. Nothing about the new plane is
  measured yet.
- **R5 (H, docs/05):** Ten open questions, each with cheapest decisive test and kill
  signal; Q6/Q7/Q8 gate the spec.
- **R6 (H, docs/06):** D2-D5 fix boundary-first, datom log, trust-by-channel, five ops;
  D6 defers language; D8/D9 set the category ambition and spec-first deliverable;
  P1-P4 pending with defaults yes.
- **R7 (H, docs/07):** Authority layer framing; the vocabulary to standardize; moat
  order: standard > eval > data gravity > compliance > community.
- **R8 (H, docs/08):** R0 now: spec + eval definitions + Python/SQLite opencode slice +
  dogfood. Gates and kill signals per rung.
- **R9 (H, reference note):** Ten agent requirements; handoff beats transcript;
  isolation by default; ontologies are derived views, never the store; MCP as
  precedent for neutral protocol victory.
- **R10 (from knowledge, no fetch):** MCP = JSON-RPC 2.0 + capability negotiation +
  tools/resources/prompts; JSON Schema 2020-12; JCS for canonical JSON; RFC 2119
  normative keywords; JSONL for streaming exchange.
- **Unknowns that matter:** tokenizer choice for budgets; real TTL values; ranking
  weights; whether the ladder matters; whether cross-harness reuse happens. All are
  recorded as assumed defaults with falsifiers (spec §17).
