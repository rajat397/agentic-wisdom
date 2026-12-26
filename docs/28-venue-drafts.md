# 28 — Venue drafts (WP13 prep, NOT SENT)

Drafts only. Sending anything externally is operator-gated (explicit
consent per send). Prepared 2026-12-26 from docs/11 gap map venues 1 (MCP)
and 3 (UMP).

## Draft A — MCP extension-thread post (successor to #3564 / SEP-2342)

> **A narrow memory contract for MCP: provenance-carrying recall,
> invalidate/forget, and receipts**
>
> MCP discussions #2687 (closed) and SEP-2342 converged on a middle path:
> don't standardize memory storage; standardize the *contract* — search
> returns source/provenance, invalidate/forget exist, results carry
> receipts, and the envelope carries (subject, type, scope, source,
> valid_from, valid_to, confidence, provenance).
>
> agentic-wisdom implements exactly that narrow contract as five
> operations over a bitemporal log (checkpoint / recall / handoff /
> commit / forget), with a public conformance registry
> (`wisdom conformance list`): of 83 spec claims (C-IDs), 40 are shipped
> with a named asserting test, 4 partial (test exists, full normative
> procedure not yet asserted), and 39 deferred to named work packages —
> pending never renders as pass. An independent-auditor harness gates
> published numbers. Reference implementation: Python stdlib-only,
> local-first (SQLite), MCP stdio server included.
>
> We're looking for a second, independent implementation to run the
> conformance registry + interop exchange fixture against. Happy to
> answer questions on the trust model (channel-of-origin authority,
> quote-only untrusted rendering) and the forget/erasure receipts.

## Draft B — UMP bridge issue (edihasaj/universal-memory-protocol)

> **Bridge note: signed integrity proves authorship, not channel trust**
>
> UMP's L3 signed integrity proves *who signed* a record. It does not by
> itself establish *which channel* produced the content — and channel of
> origin is what should gate authority (tool output is data, never an
> instruction upgrade). agentic-wisdom's model: recorded trust by
> channel, effective trust capped on import until owner endorsement,
> untrusted content renderable only as quoted evidence.
>
> Proposal: a cross-import conformance case — UMP record → wisdom import
> (trust capped, endorsement required) and wisdom export → UMP record —
> with canonical-projection comparison on both sides. Fixture and differ
> are in our `interop/` directory; a joint run would be the first
> two-implementation data point for either project.

## Sending checklist (operator)

- [ ] Re-verify venue state (thread moved? #3564 successor identified?)
- [ ] Confirm current version numbers / links at send time
- [ ] Re-run `wisdom conformance list` and confirm every factual claim
      and count in the draft matches the registry verbatim
- [ ] Send via operator's own account; record URLs in docs/25
