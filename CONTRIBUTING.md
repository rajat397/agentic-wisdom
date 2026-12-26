# Contributing

agentic-wisdom is a protocol, a reference implementation, and an eval
standard. The spec is normative; code that contradicts it is wrong.

## Setup

```bash
python3 -m pip install --user -e .
python3 -m pytest -q tests/
```

Runtime dependencies: **none** (stdlib only, Python ≥3.10). Dev tooling
is pytest. No network on the recall path — that is a protocol property,
not an omission.

## Rules of the road

- **Spec wins.** `docs/09-protocol-spec.md` is the contract; `schemas/`
  (packaged under `wisdom/schemas/`) is its machine form. Change the
  spec first, then the code, then the tests — never the reverse.
- **TDD.** Write the failing test first (RED), confirm it fails for the
  right reason, then the smallest implementation (GREEN), then refactor.
  Test count only grows; a deleted test needs a spec citation.
- **Honesty.** Unmeasured claims are labelled estimates. A limitation
  you know about goes in the code/docs, not in a footnote nobody reads.
- **No secrets in the repo.** Environment variables only.
- Small focused changes; conventional-ish commit messages
  (`feat(WP8): ...`, `fix(F2): ...`).

## Where things live

| Path | What |
|---|---|
| `wisdom/` | reference implementation (ops, txlog, paging, portability, MCP server) |
| `wisdom/schemas/`, `wisdom/profiles/` | normative schemas + harness profiles (shipped in the wheel) |
| `adapters/` | harness boundary mappers (opencode plugin source of truth) |
| `bench/`, `auditor/` | wisdom-bench scenarios/metrics + independent auditor harness |
| `docs/` | design record; `docs/24-implementation-design.md` is the work-package map |
| `tests/` | conformance + package tests (313+ and growing) |

## Second implementations

Welcome — that is the point (docs/24 §WP13). Follow the spec + schemas,
run the conformance suite in `tests/test_conformance.py` against your
implementation, and open an issue with the diff.
