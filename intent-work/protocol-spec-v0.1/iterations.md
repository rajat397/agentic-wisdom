# Iterations

## Pass 1 - frame and structure
Read docs 01-08 + reference note + README + PROGRAM-STATE. Extracted intent,
mapped the 12 requested deliverables onto the design-doc skeleton. Decision: the
protocol core is normative, the design record (alternatives/ADRs/rollout) follows
it, appendices carry catalogs. Limiting factor: honesty of numbers.

## Pass 2 - architecture and mechanisms
Grounded the opencode profile against the installed plugin type definitions
(`chat.message`, `tool.execute.before/after`, `experimental.session.compacting`,
`event` bus with `session.idle`). Resolved the hard mechanisms: datom identity by
canonical content hash; tx hash chain; bitemporal as-of queries; effective-trust
lattice with min-of-support; ownership conflict rules; redaction datom +
crypto-shredding; lease fencing tokens; deterministic paging.

## Pass 3 - adversarial self-audit against the 66 invariants
Checked: trade-offs documented with alternatives (yes, §21 + ADRs); quantified NFRs
(targets labelled, not measured); failure matrix consistent with durability claims
(fsync-before-ack, fail-closed trust, fail-open availability only for the session);
measurement integrity (exposure vs assignment, production weighting, shape-over-
content in portability); reversibility labels on ADRs; criteria with baseline/
target/date; vision trace complete; cost arithmetic shown from assumed unit sizes.

Residuals (explicitly deferred in the doc): tokenizer choice, TTL/ranking defaults,
multi-host sync, vector view details. All listed in §17 / Appendix D with owners.
