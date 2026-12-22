# 12 - Adversarial review of spec v0.1

Provenance: `adversarial-reviewer` subagent, 2026-12-23, against docs/09 at
commit 05c18b4. The reviewer read docs/01-11 and the full spec, edited
nothing. Parent has NOT acted on these findings; user confirmation is
pending.

## Definitions used

- **correctness:** (a) internally consistent; (b) faithful to the evidence
  discipline (no invented numbers); (c) consistent with docs/01-03 and the
  verified facts in docs/10; (d) every conformance test has a runnable
  procedure and a pass criterion.
- **completeness:** (a) all 12 R0 deliverables; (b) five ops fully specified;
  (c) normative trust taxonomy; (d) paging policy with budgets and mandatory
  payload; (e) concrete opencode profile; (f) every wisdom-bench metric with
  an exact procedure.

The reviewer accepted both, with one amendment for (d): "runnable" should
also require that any external fixture a test names (vectors, backup policy)
is identified.

## Verdict: PARTIAL

The artifact is real and substantially complete (12 deliverables, 32 H2
sections, 76 conformance tests, no benchmark numbers smuggled in). Four P1
defects and a set of P2 gaps keep it from PASS.

## P0

None.

## P1

1. **§7.4 `live at (t, s)` - the retract clause misses the `tx_seq ≤ s` bound.**
   A retract appended after `s` can change the answer for `as_of_tx(s)`,
   contradicting "a pure function of the log prefix [1..s]". Fix: "no
   `retract` targeting it with `tx_seq ≤ s` has `valid_from ≤ t`", and say the
   target id travels in the retract datom's `v`.
2. **Freshness has no normative computation rule.** `freshness.state`
   (fresh/unverified/stale/expired/unknown) is mandatory and drives the
   authority verdict, but nothing defines how a state is assigned. Fix: one
   normative subsection with precedence (expired if expires_at or valid_to
   elapsed; stale if TTL since corroboration elapsed or offline source check
   failed; unverified if no check available; unknown if bounds unknown and no
   TTL; else fresh).
3. **Import is a trust-laundering path.** C-805 requires import to preserve
   recorded trust, so a crafted export containing `trust: user` datoms
   becomes highest-trust memory. Fix: owner authorization plus an import
   provenance class; effective authority capped until re-endorsed, or
   import documented as a restore-equivalent trust act and added to the
   threat model.
4. **Handoff mandatory fields contradict the background-tier rung rule.**
   `state` and `open_questions` are stored as observations, but the handoff
   tier allows only belief/wisdom. Fix: apply the tier rule to recall pages
   only; handoff state/open_questions are observations with `caution`
   authority, never `rely`.

## P2 (summary)

5. Meta-datoms (retract/redact) missing from the belief-state projection and
   conflict detection; retract target id unspecified.
6. Authority `reason_codes` not enumerated (C-208 requires exact matches).
7. `WISDOM_E_ARTIFACT_UNAVAILABLE` used but unregistered in Appendix B.
8. No error-code -> exit-code mapping, so C-903 cannot be evaluated.
9. §10.7 mandatory payload disagrees with §14.4 schema `required` lists.
10. M8 (promotion/correction ratio) has no procedure.
11. C-108 (hash vectors unpublished) and C-507 (backup policy undefined) are
    not runnable as written.
12. Ranking inputs `relevance_norm` and `redundancy` are undefined.
13. Four MUST NFRs are tested only in non-default conformance classes.
14. opencode profile omits subagent spawn, which §13.4 and R0 require; the
    "task tool invocation" mechanism is not in docs/10.
15. Corroboration independence self-contradictory; the negative case is
    untested.
16. Min-of-support contradicts promotion over untrusted evidence; C-211
    scope unclear.
17. Export/import chain and time-axis semantics undefined (digest
    recomputation, tx_seq preservation).
18. `shred` cannot erase inline values while implying erasure.
19. Normative-scope declaration leaves §15-§17 unclassified.
20. "Each MUST has a conformance test" not true for several rules (missing
    C-202b, C-207b, C-407b, C-302b, C-309b or weaken the claim).
21. `commit` actions have no normative effect definitions (correct/expire).

## P3 (summary)

22. §10.10 cites OD-3 for the tokenizer; it is OD-1.
23. §9.1 requires `op`/`request_time`; no schema includes them.
24. recall idempotency key: prose optional vs schema required.
25. §9.9 background trust cell contradicts itself.
26. `authorization.role` enum vs "owner or user only".
27. §1 cites Q3/Q10 for adoption; D2/Q8 are the right pointers.
28. §1 CLI example does not match the §14.3 contract.
29. Clock pinning for determinism (I10/C-406) unstated.
30. `source_ref` duplicated (provenance vs top-level).

## Reviewer's top three to fix first

F1 (retract bound) -> F2 (freshness rule) -> F3 (import trust). F4 next.

## Residual unknowns from the review

- The commit itself was not inspected (no shell in that session); the
  working tree was.
- Conformance is unexecutable (no suite, no code); pass criteria judged from
  text only.
- Harness hook reliability remains unknown (docs/10 unknown 5).
- Whether a pinned clock suffices for I10 is an implementation choice.
- External claims were sampled, not exhaustively re-fetched; all sampled
  ones matched docs/10 or the local install.
