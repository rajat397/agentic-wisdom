# Research plan - protocol spec v0.1

Intent: a publishable, language-neutral, conformance-testable protocol spec that
turns the design record (docs/01-08 + reference note) into a contract an outside
implementer can build against, with every claim labelled measured/assumed/hypothesis.

| ID | Question | Sources / keywords | Status |
|---|---|---|---|
| R1 | What constraints force the architecture? | docs/01; stateless agent, finite context, bitemporal, untrusted input, multi-writer | done |
| R2 | Which harness boundary events exist and what do they carry? | docs/02; opencode installed plugin types (`chat.message`, `tool.execute.before/after`, `experimental.session.compacting`, `event`, `session.idle`), SDK event types | done |
| R3 | What is the truth model, trust model, paging model, concurrency model? | docs/03; datom EAVT + valid_time + tx_time, derived indexes, wisdom ladder | done |
| R4 | What is the predecessor evidence (what is actually measured)? | docs/04; 69 memories / 6 projects, 7 user-provenance events, 1.3 GB reranker, suite timeout | done |
| R5 | Which questions gate the spec and what kills each? | docs/05 Q1-Q10, kill signals | done |
| R6 | Which decisions are already made, pending, or rejected? | docs/06 D1-D10, P1-P4, R1-R3 | done |
| R7 | What is the product thesis and vocabulary we must define? | docs/07; authority layer, provenance/freshness/trust, revocation, handoff, paging | done |
| R8 | What gates the rungs? | docs/08 R0-R4 gates and kill signals | done |
| R9 | What do agents actually need (the 10 requirements) and what storage lesson applies? | docs/reference/kodand-agent-feedback.md; exactness boundary, ownership, isolation, portability | done |
| R10 | What prior art constrains wire format and conformance style? | MCP (JSON-RPC, tools/resources), JSON Schema 2020-12, RFC 8785 JCS, RFC 2119, JSONL | done (from knowledge; no network needed) |

Limiting factor identified: **specification honesty** - the risk that the spec
invents numbers or presents targets as measurements. Mitigated by the label
discipline and the claims ledger (Appendix E).
