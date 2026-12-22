# Direction + acceptance criteria

Chosen approach: one normative protocol document (docs/09-protocol-spec.md v0.1)
organized as: framing -> normative protocol core (concepts, datoms, trust, five ops,
paging, expiry/erasure, concurrency, harness profile, wire) -> conformance list ->
wisdom-bench metric definitions -> open decisions -> design record (failure matrix,
alternatives, rollout, honesty split, ADRs) -> appendices.

Rejected alternatives:
- Writing it as an implementation design doc for the Python slice (freezes an
  undesigned protocol into code; D9 says spec first).
- Writing it as a marketing manifesto (unfalsifiable; contradicts docs/04 lesson).
- Specifying internal storage (violates language-neutrality; only the export format
  and observable semantics are normative).

Acceptance criteria (how I know it is done):
1. All 12 requested deliverables present as sections with substantive content.
2. Every normative rule uses RFC 2119 keywords; every MUST has a conformance test ID.
3. Every number carries a label (measured / assumed / hypothesis) and no benchmark
   number is invented; the only measured numbers are those sourced from docs/04.
4. Trust taxonomy, promotion/demotion, and conflict resolution are total (no state
   left undefined; never silent last-write-wins).
5. Five ops each have inputs, outputs, errors, idempotency, and budget parameters.
6. Paging policy specifies tiers, budgets, ranking, dedupe, eviction, and the
   mandatory recall payload.
7. Erasure reconciles append-only history with deletion (redaction datom +
   crypto-shredding) and stays verifiable.
8. Harness profile is declarative, has a minimum profile, and opencode is the first
   concrete profile (with hook names verified or explicitly marked TBD).
9. Wire surface has MCP definitions + CLI fallback + JSON schemas.
10. Conformance list is numbered and testable; wisdom-bench metrics have exact
    procedures and denominators.
11. Open decisions carry defaults and falsifiers from docs/05.
12. Vision trace shows every source element landed or was consciously omitted;
    honesty split separates today (no code) from target.
