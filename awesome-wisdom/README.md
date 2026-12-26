# Awesome Wisdom

A curated list of wisdom implementations, tools, and research: portable,
auditable memory for AI agents — what an agent may rely on, on whose
authority, until when, and how it was taken back.

> Seed list. Publication to the public awesome lists is consent-gated
> (docs/24 §WP12); entries land here first.

## Contents

- [Reference implementations](#reference-implementations)
- [Harness adapters](#harness-adapters)
- [Evaluation](#evaluation)
- [Research](#research)
- [Contributing](#contributing)

## Reference implementations

- [agentic-wisdom](https://github.com/rajat397/agentic-wisdom) - Protocol,
  reference implementation, and eval standard: bitemporal belief log with
  provenance/trust/expiry/revocation, five ops (checkpoint, recall, handoff,
  commit, forget), MCP stdio server, offline-verified portability.
  Python, stdlib-only, Apache-2.0.

## Harness adapters

- In-tree adapters ship with the reference implementation under
  `adapters/` (opencode plugin; Claude Code hooks). One-command install:
  `wisdom adapter install opencode`.

## Evaluation

- wisdom-bench (in-tree, `bench/`): decision-value metrics M1–M8 with an
  independent auditor harness (`auditor/`) that can say "no" to published
  numbers. Numbers without an auditor are marketing.

## Research

- The design record lives in the reference repo's `docs/` (constraints,
  harness boundaries, gap map, trajectory evidence). Link additions here
  with a one-line why.

## Contributing

PRs welcome: one entry per PR, link + one-line description, alphabetical
within a section. Implementations must state which protocol version they
target (currently `0.1`, see `docs/09-protocol-spec.md` in the reference
repo).
