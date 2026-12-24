# WP3 intent (intent-driven-build, proportional: in-repo spec is the research source)

Literal: resume ideal-state implementation. Real intent: next dependency-ordered work package from docs/24 §WP3.
Limiting factor: boundary validation — WP4 (paging) and WP8 (MCP) consume envelopes/schemas/errors, so WP3 must land first.
Acceptance criteria (docs/24 WP3):
- C-301 schema fixtures accept/reject exactly (schemas/ files from §14.4; ops validator mirrors them)
- C-313 every Appendix B code has exit + retriable, CLI serializes retriable
- C-905 project isolation canary (incl. as-of); import only cross-project path
- C-109 provenance-mandatory rejects; unknown MAJOR → PROTOCOL_VERSION; §7.5 regexes; idem-key 8–128 printable; 16 KiB inline cap → BLOB_TOO_LARGE
- CLI stops masking missing project_id with project:local
Known deviations (documented, not hidden): runtime accepts 0.x (schema const 0.1); additionalProperties enforced by schema files/tests, not by ops validator; no JSON-Schema engine vendored (stdlib-only invariant) — test-side mini-validator checks fixtures against the shipped schema files.
