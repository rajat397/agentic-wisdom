# PROGRAM-STATE

Durable checkpoint. Read this first at session start; update it at the end.

## Current phase

R1 of [08-roadmap.md](08-roadmap.md): portability is real. R0 slice complete
(five ops, CLI, adapter live on opencode, 45 conformance guards).
Public repo: https://github.com/rajat397/agentic-wisdom (Pages live).

## Current task

R0 reference slice **started** (2026-12-23). Plan: [13-R0-slice-plan.md](13-R0-slice-plan.md).
Code in `wisdom/` (Python, stdlib, SQLite+FTS5), TDD one failing test at a time:
- `wisdom/canonical.py` - canonical JSON: key sort, NFC, JCS number forms, UTF-16 key order (4 tests).
- `wisdom/datom.py` - content-addressed datom id; matches the spec vector `sha256:5de825e6...` (2 tests).
- `wisdom/txlog.py` - append-only SQLite log with hash chain, contiguous `tx_seq`, tamper detection over stored bytes, duplicate no-op, derived FTS5 view with digest-verified rebuild (4 tests).
- `wisdom/errors.py`, `wisdom/channel.py`, `wisdom/ops.py` - typed error codes, trust by channel (unknown fails closed); all five ops: `checkpoint`, `recall` (budgeted paging, mandatory payload, tier/rung filtering, conflict detection), `commit` (the ladder: untrusted never promoted, assistant needs independent corroboration, wisdom needs an owner), `handoff` (six-field artifact, content-addressed, budget-gated), `forget` (redaction purges the FTS view, idempotent receipts) (10 tests).
- `wisdom/paging.py` - rank/render/fit into a token budget (`approx:chars/4`), freshness R0 subset, authority verdicts.
- `wisdom/cli.py` + `__main__.py` - JSON stdin/stdout contract, exit codes 0/2/3; `init`, `checkpoint`, `recall`, `ingest` (3 tests).
- `wisdom/ingest.py` - read-only opencode transcript ingester, idempotent per session (1 test).
- `tests/test_properties.py` - hypothesis property guards (canonical fixed point, key-order invariance, datom id ignores log coordinates).
- **1126 tests; adversarial loop STOPPED after R257 by operator decision 2026-12-31 (R-3 amended: P3 pin gaps are recorded residuals; reopen on live P0/P1/P2 or external evidence); WP7 live evidence captured R258** (130 pre-WP3b + WP3b/WP4/WP5/WP5b/WP6/WP7/WP8/WP9 additions; per-package counts in docs/25). **WP9 landed 2026-12-25**: delivery_audit v2 (assigned/exposed/decision/outcome/page/verdict/freshness), exposure ack + outcome linkage (`record-outcome` admin verb, not a sixth op), hook injection marks exposure, §20.3 measure counters with explicit `unavailable` set. Deferred batch also closed same day: legacy-DB v_hash upgrade, redacted-blob export exclusion, dry-run heal guard, TS pid/structured-output fixes. **WP8 landed 2026-12-25**: MCP stdio server (5 tools + 4 resource templates, C-901/902/903, no-network C-904 pinned), admin CLI (`serve`/`rebuild`/`profile install|remove`/`adapter install`), harness profiles with wisdom-min validation (C-712/C-103). **WP5b approved+landed 2026-12-25**: per-value encryption at rest (stdlib HMAC-stream cipher, per-datom DEK wrapped under `.wisdom/keys/master.key`, one-time migration on open); `shred` and `redact` now destroy keys — sealed ciphertext remains, plaintext does not; receipts drop the interim limitation for those modes. **WP5 landed 2026-12-25** (interim path (b) per DD-1): forget selectors beyond datom_ids (entity/attribute/older_than/blob_hashes), legal holds (partial receipt C-310; sole-held `WISDOM_E_LEGAL_HOLD` C-504), shred honest-partial (not shreddable without key material), §11.4 verification in receipts (chain/FTS/canary; failure = `WISDOM_E_PARTIAL` naming locations), rebuild + incremental FTS purge on retract too (resurrection fixed), export scrubs redacted payloads w/ verify exemption (C-502), `ttl_sweep` entry point. Encryption-at-rest (WP5b) subsequently approved+landed (see above). **WP4 landed 2026-12-25** (S1–S3): five-state freshness (§8.10: expired/stale/unverified/unknown/fresh; TTL observation 7d/belief 90d), exact §8.7 authority truth table (C-208, incl. `may_rely`), mandatory payload (`derived_summary`, freshness `tx_time`/`age_seconds`), expired excluded unless `include.expired`, §10.3 ranking (relevance_norm × rung/trust/fresh weights − dup penalty, datom-id tie-break), §10.4 shingle dedupe (conflict sides never collapse), query selectors + `trust_min` + `as_of_valid` exclusion, tier/budget required, per-item cap, §9.9 envelope reserve, cursor v2 `{query_hash, watermark, offset, page_id, exp}` with legacy `{q,o}` accept. Shortcuts recorded in code: corroboration scan and offline source-check registry deferred (own `tx_time` / any cited source = unverified); plumbing meta-datoms never delivered. **WP3b landed 2026-12-25**: the WP3 adversarial fixes are now actually in code — exact `protocol_version`, harness version, checkpoint boundary, `as_of` validation, endorse envelope/project, import binding + datom hardening, commit rationale, forget `reason_code`/expire≠redact/`dry_run`, cursor advance, ingest project guard (spec-grounded corrections in docs/25 WP3b entry; `shred` semantics defer to WP5/DD-1). Same-day adversarial review (PARTIAL: 2 P1/3 P2/3 P3) fixed TDD-first: expire `now` default, ingest/commit 16 KiB producer contract, import binds only on success + manifest `project_id` required, type guards, dry_run validation. **WP7 code landed 2026-12-25** (Claude hooks install consent-gated, pending): hook identity line + empty-brief (fallback removed), SubagentStart background injection, PostToolUse untrusted capture, opencode task-spawn/tool capture, claude-code wiring doc + A→B→A demo script. `wisdom` installed (`pip --user -e`), opencode plugin installed at `~/.config/opencode/plugins/wisdom-opencode.ts` (auto-loaded, no config edit), adapter documented in `adapters/opencode/`.
- **Live dogfood running**: the adapter primed a 4-item brief in a real session and checkpoints task state. First dogfood bug found and fixed TDD: raw prompt text is FTS5 syntax (commas, parentheses) and crashed every recall; `fts_query()` now tokenizes and quotes.

**Done since:** tier/rung filtering, conflict detection, delivery audit, `wisdom measure` (log stats, trust/channel mix, rungs, tokens by tier).

`as_of_tx` bitemporal projection done: retracts/redactions are bounded by the queried prefix, and as-of queries scan the log directly (the FTS view reflects current erasure).

Durable idempotency receipts done (replay returns the byte-identical receipt, key reuse with a different payload is rejected, receipts survive restart).

Cursor paging done (HMAC-signed cursors in `meta.cursor_secret`, resume without repeats, tampered cursor rejected).

Conformance guards done: kill-9 durability, transaction atomicity, secret screening at the write boundary (provider-shaped keys blocked), recall read-only.

**The one-week gate is not a 7-day wait:** it needs sessions, not sunrises. The retrospective half runs now on backfilled logs; the prospective week runs as a background process while we continue R1 (Claude Code adapter, portability demo) and pull the eval runner forward. Distribution plan: [14-distribution-and-adoption.md](14-distribution-and-adoption.md).

**Dogfood target - needs correction:** `/home/rajat/development` has **0** opencode sessions. Real sessions: `/home/rajat/Documents/Default Project` 1051, `/home/rajat` 393, `/home/rajat/agentic-memory-workspace` 53. A first real-trace ingest (36 sessions / 80 parts, read-only) into `/tmp/opencode/wisdom-traces` worked and recall returns real transcript text.

**Done since:** Claude hooks installed + demo live-run (2026-12-25); counterfactual decision-change remains WP9/WP10.

Spec v0.1 is at 2,469 lines / 83 conformance tests after adversarial rounds.
Import trust decided as D11/D12 in [06-decisions.md](06-decisions.md).

Ambition is now a constraint (D8): the artifact is protocol + reference
implementation + eval standard, not a private utility.

## Open questions

- All ten in [05-open-questions.md](05-open-questions.md); Q6, Q7, Q8 gate
  the spec.
- P1-P4 in [06-decisions.md](06-decisions.md) were proceeded on by default
  (ladder, opencode first, Python slice, spec before code).

## Decisions so far

- **Standing rule (2026-12-25): acceptance ledger is a table, always.**
- **Standing rule (2026-12-25): finish deferred + pending + all findings exhaustively before moving to the next work package.**
- Leave kodand alone; new repo `agentic-wisdom`.
- Boundary-first integration; bitemporal truth log; trust by channel;
  five ops; language deferred (Rust only behind named triggers).

## Next move

**WP13 — second implementer** (docs/24 §WP13; externally gated R3 — cannot be completed solo): invitations out, cross-impl exchange lands when it lands. Parallel: adversarial re-review loop (rounds to 257; loop stopped by operator decision — next progress metric is external gates (WP11/WP13/publication), not internal pin rounds; per-round fixes in docs/25); publication decisions (PyPI / MCP registry / awesome-list PRs) per-channel user consent; WP13 invitations are operator-sent (drafts in docs/28) — R3 gate external; PyPI name `wisdom` is TAKEN by another project (v0.1.0 verified 2026-12-26, curl read-only) — publication needs a rename decision (candidate: `agentic-wisdom`) before any upload (F14); live Claude session evidence for WP7 tick. F7 semantics implemented R42 (state/metadata/artifact datoms, evidence in promotion basis, conflict_rule datoms, handoff include toggles + included/focus outputs, summaries exclusion filter). Residual deferred: recall derived-summary producer (no summary generation exists to include/exclude beyond the filter) and artifact payload bytes (checkpoint input carries refs by hash only, stored as refs).

## Resume pointers

- Spec: [09-protocol-spec.md](09-protocol-spec.md) · Review record: [12-spec-adversarial-review.md](12-spec-adversarial-review.md)
- Evidence: [04-evidence-from-kodand.md](04-evidence-from-kodand.md) · Source spec: [reference/kodand-agent-feedback.md](reference/kodand-agent-feedback.md)
- Agent experience log: [25-agent-experience-log.md](25-agent-experience-log.md)
- Predecessor repo: `/home/rajat/kodand` (untouched, dirty tree as of 2026-12-23)
- Accepted residual (R73 F6, recorded 2026-12-28): `meta` side table unbound (project_id enrolment, cursor_secret, lease highwater trust raw values; DB-write adversary can forge cursors / pre-bind project namespace — no mint path; binding into hash chain deferred). Same family: delivery_audit/legal_hold/view_head above.
- Accepted residual (R77 F3, recorded 2026-12-28): op-partition blind spot — a datom whose op COLUMN is flipped to a fourth value (not assert/retract/redact) evades every op-filtered scan (ttl rung map, _verified_asserts, sweep; entity defaults to observation TTL). Systemic; an op-agnostic sweep is backlog, not scheduled. Single-purpose flips (assert<->retract/redact) are caught.

- Receipt-status exit mapping (R139 F2 decision, R-2): spec §14.3 governs receipt statuses — CLI dispatch exits 3 on denied / 5 on partial receipts (parity with MCP isError for non-ok statuses); raised WisdomError mapping (errors.EXIT_CODES) unchanged. Pinned: test_cli_denied_receipt_exit_3, test_cli_partial_receipt_exit_5, test_mcp_denied_commit_is_error.
