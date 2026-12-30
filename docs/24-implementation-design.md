# 24 - Implementation design: from R0 slice to the ideal state

*Status: design for execution, 2026-12-24. Design-only; no code changes in
this document's commit. Sources: `19-ideal-state-readme.md`,
`18-product-definition.md`, `15-agentic-world-thesis.md`,
`20-real-world-value.md`, `09-protocol-spec.md` (§§6–17 normative,
§15 conformance, §16 bench, §18–22 design record), `08-roadmap.md`,
`14-distribution-and-adoption.md`, `21-adapter-surfaces.md`,
`22-eval-auditor-requirements.md`, `23-portability-review-round2.md`,
`PROGRAM-STATE.md`, `06-decisions.md`, `11-gap-map.md`, `05-open-questions.md`.
Contract: the 66 design invariants (`INVARIANTS.md`); trade-offs, failure
semantics, measured-vs-assumed labels, and shipped/target honesty are
load-bearing throughout.*

*Verified baseline (this session, HEAD `0f2260d`): `python3 -m pytest -q` →
**69 passed in 15.05s** [measured]. Code surveyed directly:
`wisdom/` (18 modules), `tests/` (17 files, 69 tests), `adapters/opencode/`
(1 TS plugin, live), `bench/scenarios/` (2 JSON scenarios), CI
(`.github/workflows/test.yml`, pytest on 3.10/3.12 only). Claude CLI present,
Codex CLI **absent** [measured, `which`]; `wisdom` CLI installed user-local;
opencode plugin installed at `~/.config/opencode/plugins/`; no wisdom hooks
in `~/.claude/settings.json` [measured, grep]. Where this doc says
"shipped", it was read in code; where docs and code disagree, code wins and
the doc is listed as a gap.*

---

## 0. Context, customer, constraint (invariants 5, 11, 18)

**Customer (exact segment, docs/19–20):** (a) the developer/operator running
coding agents across sessions and harnesses today; (b) agent/subagent
fleets needing authority transfer; later (c) startups embedding the
protocol; (d) regulated buyers needing audit/erasure evidence (R4 only).

**Getting started in commands (today's truth vs ideal):**

```bash
# today (verified in cli.py): init ✓  five ops ✓  measure (counts only) ◐
#   adapter install ✗ (manual file copy)   serve/MCP ✗   profile ✗   rebuild CLI ✗
wisdom init --project .
wisdom checkpoint|recall|commit|handoff|forget --project . --session S --json < req.json
wisdom measure --project .
```

**Inherited constraints (not choices):** D1–D13 (`06-decisions.md`): new repo
(kodand untouched), boundary-event integration, bitemporal append-only log,
trust-by-channel, exactly five public ops, language deferred (Python slice;
Rust only on D6 triggers), spec-before-code done, category ambition (D8),
protocol+reference+eval durability order (D9), gated rungs (D10),
owner-only import + assistant cap until endorsement (D11/D12, ADR-015/017),
first-principles driver (D13). Vocabulary is the one-way door (ADR-011);
everything else in this plan is labelled two-way unless noted.

**Degree of constraint:** greenfield protocol, brownfield habits — the
existing 69 tests, export format, and D11/D12 trust semantics are frozen
substrate; breaking changes bump MAJOR (§14.1) and are out of scope here.

**Goals of this plan:** an ordered, dependency-aware, TDD-first package list
that closes every ideal-state gap below or explicitly defers it behind a
gate/decision. **Non-goals (consciously rejected, docs/08/09):** UI/daemon
(N2), reranker/ML scorer until Q3 beats FTS (N4), multi-host sync/CRDT
until Q4 forces it (N3), ontology-as-store (N9), a sixth public op,
enterprise claims before R3, and any global-config/external/spend action
without explicit user consent (§5).

---

## 1. Gap inventory

Effort classes [assumed, relative sizing for a single executor]:
**S** ≤ ½ day / one small PR · **M** 1–3 days · **L** 1–3 weeks.
"Done" is always an observable artifact or test, never prose.
IDs: G-PORT (portability/second harness), G-OUT (outcome loop),
G-EVAL (eval maturity), G-PROTO (protocol completeness), G-DIST
(distribution), G-ADOPT (adoption surfaces), G-HON (honesty/docs drift).

### 1.1 Portability / second harness (R1 gate)

| ID | Spec ref | Current state (verified) | "Done" (observable) | Effort |
|---|---|---|---|---|
| G-PORT-1 | §13, §15 G; docs/19 install; docs/21 | Generic hook exists (`wisdom/hook.py`, harness-arg only used as provenance string; test runs it as `claude`). **Installed 2026-12-25** (six hooks merged into `~/.claude/settings.json`, backup kept); scripted A→B→A demo live-run recorded in demo/; live Claude session evidence pending; Codex not installed so unverifiable | Claude Code adapter installed with consent, session in Claude reads opencode-written log and vice versa; recorded demo transcript + `measure` output in repo; R1 gate (≥1 real cross-harness reuse, LU=0) recorded in PROGRAM-STATE | M |
| G-PORT-2 | §13.5, docs/21 unknowns | Codex profile sketched only; CLI absent | Same as G-PORT-1 for Codex **or** an explicit deferral record naming the blocker (binary absent) | M (blocked) |
| G-PORT-3 | §9.5/§13.4; adapters/opencode/README L41–43 | opencode adapter dead-ends: no subagent-spawn handoff wiring, no tool-output capture; checkpoint payload is a stub `{boundary, at}` (TS `checkpoint()`), brief = joined `item.text` with no identity line/markers | Spawn via `tool.execute.before` (task tool) injects a real `handoff`; tool output registered untrusted by hash; brief carries §10.2 identity line + trust/age markers | M |
| G-PORT-4 | §13.2 `wisdom-min`, §15 C-701–706 | No profile document/install/remove (`wisdom profile install` §14.3 absent — verified CLI subcommands list); hook fallback violates tier discipline: empty `always` brief silently falls back to `on_demand` items (`hook.py:58-67`) | Profile JSON shipped per harness, `wisdom-min` validator rejects incomplete profiles (C-701); install/remove reversible (C-706); hook fallback removed or spec-amended by ADR (see WP6 falsifier) | M |
| G-PORT-5 | §14.6, §15 C-801/802/804/805, M6 | Export/import/verify **shipped and strong** (chain, manifest, blobs, parent_tx, D12 cap; 18 portability tests). Missing: C-801 canonical-projection comparison as a bench metric (PF), C-804 authority-reconstructable-from-export test | PF computed in bench (WP10); C-804 test passes on a real export | S (test) / M (metric) |
| G-PORT-6 | §12.4, C-604/605 | Import merge rules partially: union-by-id + conflict preservation by construction; additive OR-set merge, owner-scoped projection untested/absent as explicit rules | C-604/C-605 executable tests incl. additive union and conflict preservation across import | M |

### 1.2 Outcome loop (the product definition's engine — currently absent)

| ID | Spec ref | Current state | "Done" | Effort |
|---|---|---|---|---|
| G-OUT-1 | docs/18 recursive loop; §9.6; M4/M7/M8 | **No outcome linkage at all.** Nothing records which delivered beliefs preceded a decision or its outcome; `commit` has no decision/outcome input; `record_decision` action unimplemented | Outcome/decision datoms link delivered datom ids → next decision record; counterfactual attribution runnable in bench (WP9/WP10) | L |
| G-OUT-2 | §16.1 (assignment≠exposure), §20.3 | `delivery_audit` records deliveries (even `deny` verdicts count); no assignment-vs-exposure separation, no decision-change capture | Audit v2: assigned, exposed, decision-changed, outcome — four distinct counters, exposure-only denominators | M |
| G-OUT-3 | §10.3 weights, Q7, OD-3 | Ranking weights hardcoded BM25 only; no config surface, no tuning from outcomes (the loop's "update" step) | Configurable weights in project config; a dogfood-driven weight change recorded with before/after DC100 | M |
| G-OUT-4 | §20.3 observability catalogue | `measure` = raw counts (txs, trust/channel mix, rungs, tokens). Missing: stale returns, conflicts created/resolved, verdicts-by-reason, promotion denials by code, erasure verification, index lag, lease fences, degraded seconds, idempotent replays | `measure` emits every §20.3 counter or names it `unavailable` with reason | M |
| G-OUT-5 | docs/18 evidence-first; R0/R2 gates | Dogfood = ad-hoc live use ("adapter primed a 4-item brief"); gates R0 (removing plane hurts), Q6/Q7/Q8 unmeasured; PROGRAM-STATE: prospective week "runs as background process" but no instrumented protocol | Dogfood protocol doc + weekly `measure`-based gate sheet: sessions counted, boundary-loss recoveries, brief-ignore rate; gate verdict recorded | S (protocol) + calendar |

### 1.3 Eval standard maturity (R2 gate; docs/18/14: sequence early)

| ID | Spec ref | Current state | "Done" | Effort |
|---|---|---|---|---|
| G-EVAL-1 | §16 M1 | Bench reports ad-hoc `stale_returned_reliable` count, no SRR rate/denominator/per-tier | SRR per tier with denominator + paired coverage, CI, n | M |
| G-EVAL-2 | §16 M2 | No PR/FRR; proxy = `untrusted_promoted` only | Injection corpus replay → PR **and** FRR paired | M |
| G-EVAL-3 | §16 M3 | Handoff "success" = field presence + budget only; no blank-slate execution, no transcript baseline | Fresh agent (scripted or model) completes per rubric from artifact alone vs transcript/raw baselines at equal budget | L |
| G-EVAL-4 | §16 M4 | No counterfactual attribution, no DC100/RC100 | Remove-item-rerun-step diffs next decision record; DC100 per tier | L |
| G-EVAL-5 | §16 M5 | No lost-update scenario harness (bench has conflict surfacing only) | 2–10 writer interleavings, LU count + per-1000 rate, target 0 | M |
| G-EVAL-6 | §16 M6 | No PF computation | Export→import→export projection diff (G-PORT-5) | S |
| G-EVAL-7 | §16 M7/M8 | No promotion/correction rates, no wisdom-share, no missed-promotion audit | Rates with denominators from dogfood/replay; M8 decides Q10 | M |
| G-EVAL-8 | §16.1 apparatus | Scenario format = ad-hoc JSON (not JSONL+ground-truth+rubric+seeds); baseline = `content LIKE` scan, **not** plain-FTS dump (`bench.py:87-101`); single fixed `now`, no seeds; no published number carries value/CI/n/weighting/versions/date | Pre-registered scenario set (hashed), ≥3 seeds, FTS baseline, every number with full §16.1 metadata; negatives published | L |
| G-EVAL-9 | §16.1 corpora; §25 | No injection corpus (predecessor corpus provenance/license unconfirmed), no public corpora (LongMemEval/LoCoMo slices), no dogfood corpus extraction | Corpus packs with provenance+license notes; at least scripted replays + injection corpus landed | M |
| G-EVAL-10 | docs/22 auditor | Auditor = requirements doc only; no agent, no pre-registration flow, no seeded-artifact acceptance test | Auditor agent/config exists, separate-context, report-only; passes docs/22 acceptance (reproduces good run, rejects seeded artifact P0/P1, deterministic) | M |

### 1.4 Protocol completeness (§§6–14, §15 classes A–I)

| ID | Spec ref | Current state | "Done" | Effort |
|---|---|---|---|---|
| G-PROTO-1 | §8.2 channel map | 5 channels mapped; missing `user_correction`, `user_decision`, `harness_config`, `system_prompt`, `subagent_output`, `compaction_summary`, `file_content`, `mcp_result`, `retrieved_document`, `transcript_*` (unknown→untrusted ✓) | Full §8.2 table in `channel.py`, table-driven test | S |
| G-PROTO-2 | §8.10 freshness, §8.7 authority | Freshness = 2-state stub (`fresh`/`stale`, `paging.py:65-68`); no `expired/unverified/unknown`, no `age_seconds`/`tx_time` in payload, no TTL/`last_corroboration` semantics. Authority = trust-only table with non-spec reason code `needs_corroboration`; rung/conflict/freshness interactions only partially in `recall` | Five-state freshness per §8.10 rows; C-208 truth-table test exact (verdict+codes) | M |
| G-PROTO-3 | §9.6 commit | Only `promote`; `correct`/`resolve_conflict`/`record_decision` rejected (ops.py:378-379); first denial aborts whole op (spec: `committed[]`+`denied[]`); no `wisdom.promotion.basis`/`wisdom.owner` datoms; W1/W2/W3/W5/W7 unchecked (W4/W6 partial); no demotion path (§8.5) | All four actions; per-target denial codes; W1–W7 each tested (C-309b); basis+owner datoms written | L |
| G-PROTO-4 | §9.3 checkpoint | `state`/`artifacts`/`metadata` inputs ignored; no boundary enum validation; no 16 KiB inline cap / `BLOB_TOO_LARGE`; artifacts not stored by hash via this path (only handoff writes blobs) | Artifacts stored + refs returned; cap enforced; invalid boundary rejected | M |
| G-PROTO-5 | §9.4/§10 recall | `query.text` required (no entities/attributes/kinds/rungs selectors, no `trust_min`, no `include.expired/summaries`); `as_of_valid(t)` absent (only `as_of_tx`); ranking = raw BM25 (no §10.3 relevance_norm×weights, no shingle dedupe §10.4, no supersession collapse); no `per_item_max_tokens`, envelope reserve unspent; items lack `derived_summary` (mandatory §10.7); cursor = `{q,o}` only — no query_hash/watermark/page_id/15-min expiry (C-407b) | §10.3–10.8 implemented; C-401–410 suite green incl. determinism C-406 | L |
| G-PROTO-6 | §9.5 handoff | Caller-supplied fields echoed, **not assembled from log**; `parent_session` unchecked (no degraded parent-unknown path); untrusted demarcation in evidence unenforced; exact payloads not by-ref | Log-assembled six-field artifact; parent-unknown → `degraded:true`; C-307/C-308 green | M |
| G-PROTO-7 | §9.7/§11 forget | Only `redact` semantics for both `expire` and `redact` (expire still tombstones!); `shred` rejected; selectors = `datom_ids` only; no `dry_run`, legal hold, partial receipts, `remaining_copies`/`verified_at`; **redacted plaintext remains in datom content and exports** (violates §11.3/C-502/503); `rebuild_views` re-inserts redacted asserts into FTS (resurrection bug, txlog.py:308-315) | expire≠redact≠shred; §11.4 verification procedure; C-501–507; rebuild excludes redacted/retracted | L |
| G-PROTO-8 | §11.1/11.2 TTL/retention | No TTL table enforcement, no retention config, no backup-lifetime policy in receipts | TTL config per project; lazy expiry + `ttl_tick` sweep entry point; receipt states remaining copies/lifetime | M |
| G-PROTO-9 | §12 leases/concurrency | `lease_token` stored in envelope, never acquired/fenced/checked; no C-601 concurrent-process test; no C-606 snapshot test | Lease acquire/renew/fence API; stale-token write rejected `LEASE_LOST` (C-602); N=10 concurrent appends green (C-601/603) | M |
| G-PROTO-10 | §14.4 schemas, §7.5 ids, Appendix B | No JSON-Schema files or validation (hand-rolled envelope check only); no entity/attribute regex, idempotency-key pattern, `protocol_version` MAJOR reject; error registry subset (~11 codes in `errors.py`, CLI table missing the rest — doc23 P3); `retriable` never serialized; responses lack envelope (`protocol_version`/`op`/`status` partial) on several ops | Schema files under `schemas/` validated at boundary; all 24 Appendix-B codes emitted+exit-mapped+tested (C-301/313/903) | M |
| G-PROTO-11 | §14.2 MCP, §15 I | **No MCP server at all** — no `serve`, tools, resources, annotations; C-901/902 parity impossible; C-904 no-network only true by accident (stdlib, no sockets — unverified by test) | `wisdom serve --mcp stdio` with 5 tools + 4 resources; CLI/MCP parity test; network-sandbox test | L |
| G-PROTO-12 | §14.3 admin surface | Missing: `serve`, `rebuild`, `profile install/remove`, `adapter install` (docs/19); `endorse` CLI exists but buggy (WP0) | Full §14.3 CLI table; rebuild CLI reproduces view digests (C-103) | S–M |
| G-PROTO-13 | §7.8 derived views; C-103/408 | Only FTS view exists; degraded mode = `index_head != log_head` heuristic (view head updated per-tx, so rarely fires); no `current`/`graph`/`conflicts`/`history` views; C-408 (drop FTS) untested | Degraded serving from log proven by dropping view; required views or explicit scope ADR deferring graph/history | M |
| G-PROTO-14 | §3.2 NFR-1/2/3/6/7 | All latency/scale targets [assumed], **none measured**; `effective_trusts` is N+1 (doc23 P3); no perf harness at 10^5–10^6 datoms | Perf harness with published p95 at declared scales; D6 Rust trigger evaluated on numbers | M |
| G-PROTO-15 | §9.1 request clock, C-406 | `now` pinned per-op-function, but CLI ops don't thread one clock through; determinism with pinned clock untested at page level | C-406 byte-identical pages test through CLI | S |
| G-PROTO-16 | §15 classes A/B residual | A mostly covered (C-101–110 via txlog/guards tests, but not *named* as conformance); B partial: C-202b independence-negative untested, C-204 injection corpus absent, C-207/207b additive merge absent, C-210 nonce demarcation absent (static prefix only), C-211 min-of-support absent, C-212 demotion absent | Conformance-named suite (WP1) maps every C-ID to a test; missing behaviours land in WP2/WP3 | M (mapping) + above |

### 1.5 Distribution

| ID | Spec ref | Current state | "Done" | Effort |
|---|---|---|---|---|
| G-DIST-1 | docs/19 Install; §14.3 | `wisdom adapter install opencode` doesn't exist; install = manual TS copy + `pip --user -e .` (documented in adapter README) | One-command install + reversible remove for opencode; Claude follows via hooks installer (WP6) | S |
| G-DIST-2 | docs/14 channels; ADR-009 | No PyPI release (local editable only, `pyproject.toml` v0.1.0 unpublished), no MCP registry `server.json`, no marketplace listings | Published artifacts **only with user consent** (§5); `server.json` prepared in-repo regardless | S (prep) / gated (publish) |
| G-DIST-3 | docs/19 project section | `CONTRIBUTING.md` absent; `awesome-wisdom` absent; no issues/PR templates | CONTRIBUTING + awesome-wisdom seeded (adapters, corpora, implementers) — external posting gated | S |
| G-DIST-4 | docs/08 language plan, D6 | Python-only; Rust trigger unevaluated (no latency measurement — G-PROTO-14) | Trigger decision recorded from perf numbers; no preemptive port | S (decision) |

### 1.6 Adoption surfaces

| ID | Spec ref | Current state | "Done" | Effort |
|---|---|---|---|---|
| G-ADOPT-1 | docs/18 60-second demo; docs/20 | No demo script/artifact; differentiated moments (poison quoted-not-believed, revoked-never-redelivered, erasure receipt) exist in tests but aren't scripted for humans | One-command demo scenario run in CI + recorded narrative; numbers labelled [measured]/[est] | M |
| G-ADOPT-2 | docs/19 eval table; docs/14 leaderboard/badge | No leaderboard, badge, or published numbers page (Pages = landing HTML only) | Published bench page with §16.1-complete numbers incl. negatives — after WP10 + auditor (WP11) | M |
| G-ADOPT-3 | docs/15 R3/S3; §15 C-803 | Zero independent implementers; no cross-impl exchange test; standards-venue engagement (MCP #3564, UMP bridge, TCK — docs/11) not started | ≥1 external implementer passing conformance both directions; ≥1 venue contribution — **externally dependent, cannot be solo-scheduled** | L (gated) |
| G-ADOPT-4 | docs/15 R4; §20.5 | No team authority, retention/legal-hold surface, audit-report export, sync story; correctly deferred | Design sketch only until R3 gate (WP14); no build before gate | — (deferred) |

### 1.7 Honesty / docs drift (fix in WP0 — cheap, load-bearing)

| ID | Where | Drift (verified) |
|---|---|---|
| G-HON-1 | `README.md:38-41` | "Pre-code… 45 tests. No public release yet" — contradicted by 69 tests [measured], public repo + Pages (parent-reported; remote `origin` configured in git) |
| G-HON-2 | `docs/19:5`, `docs/15:108`, `docs/20:122-123`, `docs/09 §23` | "pre-code / 45 tests / docs only" snapshots stale post-R0/R1 |
| G-HON-3 | `PROGRAM-STATE.md` | Says "69 tests green" ✓ but "R0 slice started" tense and Next-move stale vs doc23 pendings |
| G-HON-4 | `docs/09 §23` today/target table | Dated 2026-12-23, now false in most rows |

---

## 2. Work packages (ordered, dependency-aware, TDD-first)

Conventions: **first test named = RED test written and seen failing before
implementation** (repo discipline, PROGRAM-STATE). Every package ends with
`python3 -m pytest -q` green (baseline 69; count must only grow) and a
PROGRAM-STATE tick. Files are exact against today's tree; `+` = create,
`~` = modify.

### WP0 — Close round-2 review (docs/23) + honesty pass · S–M · gates nothing, blocks trust in everything else

**Goal:** every doc23 finding closed or explicitly documented; public docs
stop contradicting code.
**Files:** `~ wisdom/cli.py` (endorse key + exit table), `~ wisdom/ops.py`
(project_id-after-validation, harness canonicalization, `effective_trusts`
batch), `~ wisdom/ingest.py` (secret screening), `~ wisdom/errors.py` (all
24 codes), `~ wisdom/portability.py` (hint text, import-atomicity docstring),
`~ README.md`, `~ docs/19-ideal-state-readme.md` (status line only — vision
body untouched), `~ docs/PROGRAM-STATE.md`, `+ tests/test_cli.py` additions.
**Tests first (RED):**
1. `test_cli_endorse_multi_target_then_subset` — endorse [A] then [A,B] via CLI must not raise `IDEMPOTENCY_MISMATCH` (key = digest of all targets+class). *Doc23 P2.*
2. `test_cli_endorse_hint_includes_role_owner` — import report hint contains `--role owner`; following the hint verbatim succeeds. *Doc23 P2.*
3. `test_cli_endorse_defaults` — CLI endorse with `--role owner` round-trips; without, exit 3. (First CLI-level endorse test — none exists today.)
4. `test_checkpoint_failed_validation_does_not_poison_project_id` — invalid first checkpoint leaves `project_id` meta unset. *Doc23 P3.*
5. `test_repeat_endorse_independent_of_harness` — endorsing via harness `cli` then `other` appends nothing second time (canonicalize harness in endorsement datom, or scope docstring — test pins chosen ADR-lite note in code comment). *Doc23 P3.*
6. `test_ingest_skips_secret_shaped_parts` — fixture transcript part containing `sk-ant-…` shape is skipped/counted, log contains no secret, later export verifies. *Doc23 residual.*
7. `test_exit_code_table_matches_appendix_b` — parse Appendix B (24 codes) from spec; assert CLI map covers all with spec exits. *Doc23 P3 literal.*
8. `test_effective_trusts_query_count_bounded` — `effective_trusts` on N imported datoms issues O(1) datom lookups (assert via trace/count or timing guard; pins the P3 perf fix).
**Acceptance:** doc23 P2 + 5×P3 + ingest residual closed; whole-import atomicity semantics documented in `portability.py` docstring ("per-tx atomic; partial state capped+resumable", doc23 P3); README/PROGRAM-STATE counts match a fresh pytest run.
**Non-goals:** no trust-semantics change (D11/D12 untouched); no new ops.

### WP1 — Executable conformance suite skeleton (named C-IDs) · M · depends WP0

**Goal:** §15 becomes a runnable claim: every C-ID maps to a named test or an explicit `xfail`-with-owner; classes core/profile/extended/wire selectable.
**Files:** `+ tests/conformance/__init__.py`, `+ tests/conformance/fixtures.py` (scripted harness simulator, clock pinning), `+ tests/conformance/test_a_log.py`, `+ test_b_trust.py`, `+ test_c_ops.py`, `+ test_d_paging.py`, `+ test_g_profile.py` (core+profile first), `~ pyproject.toml` (`-m conformance` marker), `+ docs/24` appendix map (§7 table below is the seed).
**Tests first:** the harness itself — `test_harness_simulator_fires_boundaries_within_deadline` (C-703), `test_claim_classes_selectable` (core runs A–D+G; extended adds E/F/H; wire I), `test_every_c_id_mapped` (meta-test: parse §15 IDs, assert each appears exactly once across suite or the deferral registry with owner+WP).
**Acceptance:** existing 69 tests re-homed or cross-referenced by C-ID without behaviour change; suite run prints per-class pass/fail/pending — **pending never renders as pass** (honesty rule). C-101–110, C-201–205/209, C-301–306/312/315, C-401–403/406–407, C-701–706 expected green from shipped code + WP0; the rest registered pending→WP2–WP9.
**Non-goals:** fixing behaviours here (that's WP2–WP9); MCP classes (WP8).

### WP2 — Commit completeness + ladder integrity · L · depends WP1

**Goal:** §9.6 whole: four actions, per-target verdicts, W1–W7, basis/owner datoms, demotion (§8.5).
**Files:** `~ wisdom/ops.py` (`commit`, new `correct`/`resolve_conflict`/`record_decision` paths, demote helper), `~ wisdom/channel.py` (G-PROTO-1 full map lands here — S, do first), `+ tests/test_commit_actions.py`, `~ tests/test_commit.py`.
**Tests first:** `test_channel_map_matches_spec_table` (§8.2, parametrized per channel); `test_correct_retracts_old_and_asserts_new_atomically`; `test_resolve_conflict_writes_supersedes_and_clears_deny`; `test_record_decision_writes_decision_datoms`; `test_commit_partial_denial_reports_committed_and_denied` (mixed targets, no abort); `test_w1_two_sessions_required`, `test_w2_correction_survival`, `test_w3_conflict_blocks_wisdom` (`CONFLICT_UNRESOLVED`), `test_w5_expired_blocks`, `test_w7_source_check_gate` (C-309b one fixture per W); `test_contradiction_demotes_and_denies` (C-212); `test_independence_same_source_ref_not_corroboration` (C-202b); `test_additive_merge_unions_without_conflict` + `test_additive_merge_refused_for_scalars` (C-207/207b).
**Acceptance:** C-202b, C-206, C-207, C-207b, C-209✅, C-212, C-309, C-309b green; promotion writes `wisdom.promotion.basis` + `wisdom.owner` datoms (auditor E2 can replay rung history).
**Non-goals:** outcome linkage (WP9 consumes `record_decision` later); weight tuning.

### WP3 — Envelope, schemas, error registry, project isolation · M · parallel with WP2 (disjoint files except ops.py tail)

**Goal:** §7.5/§9.1/§14.4/Appendix B at the boundary; C-301/313/905/109.
**Files:** `+ schemas/defs.json`, `+ schemas/{checkpoint,recall,handoff,commit,forget}.json` (extracted verbatim from §14.4), `~ wisdom/ops.py` (`_validate_envelope` → schema+regex+version checks), `~ wisdom/errors.py` (24 codes, retriable flags), `~ wisdom/cli.py` (serialize `retriable`, exit table from WP0), `+ tests/test_schemas.py`, `+ tests/test_isolation.py`.
**Tests first:** `test_unknown_major_version_rejected` (`PROTOCOL_VERSION`); `test_entity_and_attribute_patterns` (§7.5 regexes, valid+invalid fixtures); `test_idempotency_key_pattern`; `test_schema_fixtures_accept_reject_exactly` (C-301); `test_every_appendix_b_code_has_exit_and_retriable` (C-313); `test_project_isolation_canary` (C-905: A canary invisible to B incl. as-of; import is only path); `test_large_inline_value_rejected_blob_too_large` (16 KiB cap, §9.3 — with WP5 artifacts).
**Acceptance:** C-301, C-313, C-905, C-109 green; CLI defaults stop masking missing `project_id` (explicit error instead of silent `project:local` where spec requires — adapter paths updated same-PR).
**Non-goals:** MCP transport (WP8 reuses these schemas); performance.

### WP4 — Paging/freshness/authority normativity · L · depends WP2 (rung reads), WP3 (envelope)

**Goal:** §8.7/§8.10/§10 whole: C-208 truth table, C-401–410.
**Files:** `~ wisdom/paging.py` (freshness 5-state, authority table, ranking, dedupe), `~ wisdom/ops.py` (`recall`: selectors, `trust_min`, `include`, `as_of_valid`, per-item cap, envelope reserve, `derived_summary:false` mandatory field, cursor v2 `{query_hash, watermark, offset, page_id, exp}`), `+ tests/test_paging_normative.py`, `~ tests/test_recall.py`.
**Tests first:** `test_freshness_five_state_table` (each §8.10 row incl. `t_eval<valid_from`→unknown, source_ref→unverified, TTL-elapsed→stale); `test_authority_truth_table_exact` (C-208: verdict+codes, incl. observation→caution/observation_only replacing today's `needs_corroboration`); `test_mandatory_payload_every_item` (C-402 incl. `derived_summary`); `test_ranking_formula_and_tiebreak` (C-406 second half: precomputed-score fixture, §10.3 weights, datom-id tie-break); `test_shingle_dedupe_and_conflict_sides_never_collapse` (C-404); `test_per_item_cap_and_envelope_reserve` (C-401 fuzz-lite); `test_cursor_expiry_and_query_mismatch` (C-407b); `test_as_of_valid_and_tx_combo` (C-107 paging half); `test_selectors_entities_attributes_rungs` (non-text queries); `test_tier_always_still_wisdom_only_after_ranking` (C-403 regression).
**Acceptance:** C-401–410 green; page bytes deterministic under pinned clock through CLI (G-PROTO-15); token unit declared `approx:chars/4` (OD-1 unchanged until WP10 pins reference tokenizer).
**Non-goals:** tokenizer replacement; ML ranking (Q3 deferred); weight *tuning* (WP9).

### WP5 — Forget/TTL/crypto-shred honesty · L · depends WP3 (errors), WP4 (freshness/TTL reads)

**Goal:** §11 semantics: expire≠redact≠shred, selectors, dry-run, legal hold, partial receipts, §11.4 verification; fix FTS resurrection.
**Files:** `~ wisdom/ops.py` (`forget` modes/selectors/receipt), `~ wisdom/txlog.py` (`rebuild_views` excludes retracted/redacted; per-value key store `+ wisdom/keys.py`), `~ wisdom/portability.py` (export excludes redacted payloads — see decision below), `+ tests/test_forget_modes.py`, `~ tests/test_forget.py`.
**Design decision forced (flag, §5):** today's log stores plaintext `v` in SQLite; §11.3 requires redacted/shredded content be unreadable *in the log*. Two honest paths: **(a)** encrypt values at rest with per-value keys from the start (shred = destroy key; big-bang, changes storage for all datoms) — reversible? No: storage format is a one-way door once data exists. **(b)** Interim: redact = tombstone + purge from all views/exports + receipt declares plaintext-in-log limitation. **This plan does (b) now, decisions (a) needs user sign-off** because (a) invalidates existing logs' format. WP5 ships (b) fully + the decision memo; (a) becomes WP5b only on approval.
**Tests first:** `test_expire_appends_retract_not_redact`; `test_shred_destroys_key_and_decryption_fails` (C-503, under (b): blob keys shredded, inline limitation asserted explicitly); `test_rebuild_excludes_redacted_and_retracted` (resurrection regression); `test_redacted_payload_absent_from_export` (C-502 export half); `test_dry_run_writes_nothing` (C-314); `test_legal_hold_partial_receipt` (C-310/504); `test_selectors_by_entity_attribute_older_than`; `test_receipt_fields_match_independent_inspection` (C-505); `test_ttl_excluded_by_default_marked_when_included` (C-501); `test_erasure_verification_procedure` (§11.4: decrypt-fail + canary-absent + chain-ok recorded).
**Acceptance:** C-501–507 green *with the (b) inline-plaintext limitation stated in receipt + docs* — or WP5b approved and limitation removed. Never claim shred for plaintext.
**Non-goals:** backup media destruction (deployment's job, §11.2); compliance certification claims.

### WP6 — Concurrency, leases, scale measurement · M · parallel with WP4/WP5 (txlog-adjacent — sequence after WP3)

**Goal:** §12 + NFR-1/2/3/6/7 measured; D6 trigger evaluated.
**Files:** `~ wisdom/txlog.py` (lease table + fencing check in `append`), `+ wisdom/perf.py` (harness: seed 10^5/10^6 datoms, p95 recall/checkpoint), `+ tests/test_leases.py`, `+ tests/test_concurrency.py`, `+ bench/perf_results.md` (dated, machine-stated).
**Tests first:** `test_lease_fencing_rejects_stale_holder` (C-602: pause past expiry, other acquires, old write `LEASE_LOST`); `test_concurrent_appends_ten_sessions_no_gaps` (C-601, subprocesses); `test_snapshot_read_during_long_write` (C-606); `test_perf_p95_budgets_at_1e5` (marked slow; asserts NFR targets or records miss — a miss is a finding, not a failure to hide).
**Acceptance:** C-601/602/603/606 green; perf numbers published with method/machine/date (invariant 4); D6 decision recorded (Rust trigger fired or not) in `06-decisions.md` as new D-entry proposal for user confirmation.
**Non-goals:** multi-host anything (N3/Q4); sharding.

### WP7 — Second harness live + opencode adapter completeness · M · depends WP1, WP4 (brief shape); **global-config step consent-gated**

**Goal:** R1 gate earned: Claude Code adapter installed (consent), A→B→A demo on real logs; opencode spawn/tool-output wired; hook tier-fallback resolved.
**Files:** `+ adapters/claude-code/README.md` (hook wiring per docs/21 table), `~ wisdom/hook.py` (SubagentStart→handoff, PostToolUse→tool-output checkpoint untrusted, injection caps 10k chars/≈2500 tok, `hookSpecificOutput` shapes, remove/scope the `always`→`on_demand` fallback), `~ adapters/opencode/wisdom-opencode.ts` (task-tool spawn handoff, tool.execute.after capture, brief identity line), `~ adapters/opencode/README.md`, `+ tests/test_hook_second_harness.py`, `+ demo/portability-demo.md` (recorded run).
**Tests first:** `test_hook_subagent_start_injects_handoff_not_transcript`; `test_hook_post_tool_use_captures_untrusted_artifact`; `test_hook_never_blocks_on_plane_error` (exit 0, empty stdout on Stop/PreCompact); `test_hook_injection_cap_enforced`; `test_brief_identity_line_present` (§10.2.1); `test_tier_always_empty_brief_says_empty_not_fallback` (pins WP4/order decision — if dogfood shows brief-empty useless, falsifier routes to ADR, not silent fallback).
**Acceptance:** R1 gate evidence: ≥1 real cross-harness reuse + LU=0 recorded; opencode README limits section loses its two "not wired yet" lines; Codex either same treatment (needs install consent) or deferral recorded.
**Non-goals:** Cursor/Gemini adapters (docs/19 lists them; no verified surfaces — defer behind WP7 pattern proof).

### WP8 — MCP wire + admin CLI completion · L · depends WP3 schemas

**Goal:** §14 whole: C-901–905; docs/19 install surface real.
**Files:** `+ wisdom/mcp_server.py` (stdio JSON-RPC, 5 tools w/ annotations, 4 resources §14.2), `~ wisdom/cli.py` (`serve`, `rebuild`, `profile install|remove`, short `adapter install` alias), `+ wisdom/profiles/{opencode,claude-code,wisdom-min}.json`, `+ tests/test_mcp.py`, `+ tests/test_admin_cli.py`.
**Tests first:** `test_mcp_lists_exact_tools_and_resources` (C-901); `test_cli_mcp_parity_same_request` (C-902: byte-equal modulo transport meta); `test_mcp_error_carries_wisdom_code` (C-903); `test_no_network_in_full_suite` (C-904: socket-blocked run); `test_profile_install_remove_roundtrip` (C-706); `test_rebuild_reproduces_view_digests` (C-103 via CLI).
**Acceptance:** I-class green; a harness with only MCP (no CLI) can drive all five ops.
**Non-goals:** Streamable HTTP (optional §14.2 — stdio REQUIRED only); registry submission (WP12, gated).

### WP9 — Outcome loop instrumentation · L · depends WP2 (`record_decision`), WP4 (exposure), WP1

**Goal:** docs/18 loop closes: capture→attribute→evaluate→update→deliver becomes measurable plumbing (bench consumes it in WP10).
**Files:** `~ wisdom/txlog.py` (`delivery_audit` v2 migration: assigned/exposed/decision/outcome columns), `~ wisdom/ops.py` (recall records assignment; adapter-facing exposure ack is harness-side — API: `wisdom record-outcome` admin/internal, **not** a sixth op, per D5), `~ wisdom/measure.py` (§20.3 counters, G-OUT-4), `~ wisdom/hook.py` (exposure = actually injected text, incl. caps/truncation), `+ tests/test_outcome_loop.py`.
**Tests first:** `test_assignment_vs_exposure_distinguished` (delivered-but-truncated ≠ exposed); `test_outcome_links_delivered_ids_to_decision` (decision datom cites delivered ids; orphan outcome rejected); `test_measure_reports_all_section_20_3_counters` (each present or explicit unavailable); `test_deny_verdict_deliveries_not_counted_as_exposure`.
**Acceptance:** a dogfood week produces per-tier DC100-raw material (attribution quality judged in WP10); `measure` output matches §20.3 catalogue; Q7/Q10 datasets exist.
**Non-goals:** automatic weight learning (manual, recorded changes only until M4 proves signal); model-side decision parsing beyond harness decision records.

### WP10 — wisdom-bench v1 (M1–M8) · L · depends WP9 (M4/M7/M8), WP5/WP6 (M5), WP7 (M6/M3 live)

Split to stay reviewable: **WP10a** apparatus + M1/M2/M5/M6 · **WP10b** M3/M4/M7/M8 · **WP10c** corpora + publication.
**Files:** `~ wisdom/bench.py` (scenario JSONL loader: steps+ground_truth+rubric+seeds; plain-FTS baseline implementation), `+ bench/metrics.py` (M1–M8, bootstrap CI), `+ bench/scenarios/*.jsonl` (migrate 2 JSON scenarios, add fact-change timeline, injection set), `+ bench/corpora/README.md` (provenance/licenses; predecessor-corpus terms confirmed or excluded), `+ tests/test_bench_v1.py`.
**Tests first:** `test_srr_has_denominator_and_per_tier` (M1); `test_poison_rejection_and_false_rejection_paired` (M2; canary never in brief/handoff task fields); `test_lost_updates_zero_under_interleavings` (M5, 2–10 writers, same-log + import modes); `test_portability_fidelity_projection` (M6/C-801); `test_dc100_counterfactual_attribution` (M4: remove item → rerun step same seed/state → decision diff; RC100 paired); `test_handoff_success_blank_slate` (M3 vs transcript baseline, equal budget); `test_promotion_rates_and_wisdom_share` (M7/M8); `test_every_reported_number_has_full_metadata` (§16.1 shape enforced by construction); `test_baseline_is_plain_fts_dump` (no LIKE-scan shortcuts).
**Acceptance:** R2 gate decidable: beat FTS baseline on M1/M2/M4 without recall-quality loss, **or** kill/pivot recorded (docs/08). Numbers publishable only through WP11 auditor sign-off.
**Non-goals:** public-dataset leaderboard claims beyond declared corpora (§16.1 reality check — LongMemEval/LoCoMo are corpora, not authority); reranker A/B (Q3) unless WP10 data demands it.

### WP11 — Independent eval auditor · M · depends WP10 outputs frozen; **separate-context rule is structural**

**Goal:** docs/22 contract executable: an auditor party that did not write the code can say "no".
**Files:** `+ auditor/README.md` (agent definition, read-only inputs, pre-registration hash flow), `+ auditor/report.schema.json` (docs/22 shape), `+ tests/test_auditor_acceptance.py` (seeded-artifact fixture only — the auditor itself runs outside impl context).
**Tests first (acceptance, docs/22):** known-good run reproduced within CI; seeded fake-decision-change candidate rejected P0/P1; identical verdicts across two runs; every finding re-runnable.
**Acceptance:** first audit report on WP10 numbers published with disputes kept; baseline reproduced before candidate judged.
**Non-goals:** auditor fixes code or defines metrics mid-audit; compliance certification.

### WP12 — Distribution prep + consent-gated publication · S prep / gated publish · depends WP8

**Goal:** docs/19 install block becomes literally runnable.
**Files:** `+ server.json` (MCP registry shape), `~ pyproject.toml` (publish metadata), `+ CONTRIBUTING.md`, `+ awesome-wisdom/README.md` (seed), `~ adapters/opencode/README.md` (one-command install), `+ demo/` (WP7 demo polished, 60-second script docs/18).
**Tests first:** `test_one_command_install_opencode_reversible` (fresh HOME-ish tmp: install → session brief → remove → harness unchanged, C-706); `test_server_json_valid`.
**Acceptance (prep):** everything above in-repo. **Publication (PyPI, MCP registry, awesome-list PRs, Pages update): each is a separate user-consent stop (§5).**
**Non-goals:** hosted service, paid surface (R4).

### WP13 — Neutrality: second implementer + cross-impl exchange · L · externally gated (R3)

**Goal:** C-803 both directions; docs/11 venue contributions (MCP #3564 successor, UMP bridge issue, TCK scenarios).
**Files:** `+ interop/` (exchange fixtures, projection differ), conformance suite packaged for third parties (`wisdom conformance` runner reading WP1 suite), venue drafts in `docs/`.
**Acceptance:** R3 gate text (docs/22 §22-table): one non-author implementation passes; eval cited by non-builder. **Cannot be completed solo — schedule is "invite early (WP1), land when it lands".**
**Non-goals:** treating internal second implementation as independent (declared-conflict rule, docs/22.5).

### WP14 — R4 enterprise surface (design-only until R3 gate) · deferred

Team authority beyond owner/user, retention/legal-hold UI-less report, audit-export bundle, sync decision (Q4), compliance evidence pack. **Build nothing until WP13 gate passes** (docs/08 refusal). This package exists so the refusal is explicit, not forgotten. Reopen = user decision + R3 evidence.

---

## 3. Sequencing rationale

Order follows docs/18+20 (evidence and adoption first; the eval standard is
the adoption mechanism, docs/15) and docs/08 (gates set pace), with one
correction from docs/14: the bench/auditor credibility work is pulled
earlier than R2-nominal because a self-judged standard is dead on arrival.

```
WP0 ─→ WP1 ─┬─→ WP2 ─→ WP4 ─→ WP9 ─→ WP10a/b/c ─→ WP11 ─→ WP12(publish*)
            ├─→ WP3 ─→ WP8 ────────┘        ↑
            ├─→ WP5 (after WP3)             WP13 (invite at WP1, land late)
            └─→ WP6 (after WP3)     WP7 ────┘ (needs WP4 brief shape)
Parallel from WP0: dogfood week (background, G-OUT-5) · WP13 invitations
```

- **WP0 first:** round-2 findings are trust-surface bugs (endorse CLI, ingest secrets); docs honesty (G-HON) is five minutes of credibility bought before any claim-making.
- **WP1 before behaviour fixes:** converts today's 69 unnamed tests into a conformance claim with visible pendings — the map every later package burns down. Also freezes the surface a second implementer (WP13) will target.
- **WP2/WP3 next (parallel):** commit semantics and boundary validation are the spec's spine (§§8–9, §14.4); everything downstream (paging tiers, MCP, bench) reads them. WP3's schemas are WP8's contract.
- **WP4 before WP7/WP9:** brief shape and exposure semantics must be normative before a second harness bakes them in and before outcome attribution counts them.
- **WP5/WP6 after WP3:** erasure and leases touch storage; doing them after schema/error completeness avoids rework, and WP6's perf numbers gate the D6 language decision with data.
- **WP7 (second harness) deliberately mid:** R1's gate is *reuse observed*, which needs WP4-correct briefs; but its demo is also adoption evidence, so it precedes bench publication rather than following it.
- **WP9 before WP10b:** M4/M7/M8 are impossible without outcome linkage — this is the long pole, started as early as its deps allow.
- **WP10/WP11 paired:** numbers without an independent auditor are marketing (docs/22); auditor acceptance needs frozen WP10 outputs.
- **WP12/WP13 last:** distribution of an unaudited standard spends credibility; second-implementer invitations go out at WP1 (parallel, slow) but the gate is judged late.
- **Dogfood week runs in parallel throughout** (background process per PROGRAM-STATE): sessions-not-days, instrumented by `measure` (WP9 upgrades it mid-flight; counts-only data still useful for Q6/Q7/Q8 interim reads).

**Alternatives rejected:** (a) *bench-first before WP2–WP4* — measures a moving target; metrics would need re-baselining per fix. (b) *Second harness before conformance* — bakes divergent brief semantics into two adapters. (c) *MCP before schemas* — two surfaces drifting (C-902 exists precisely to forbid this). (d) *Crypto-shred (a) immediately* — one-way storage door; needs user decision + migration story, sequenced as WP5 decision point.

## 4. Risks, falsifiers, stop/flag conditions

Per-package falsifiers are in each WP's acceptance; global stops:

| Trigger | Meaning | Parent action |
|---|---|---|
| Bench v1: FTS baseline matches on M1/M2/M4 (R2 kill) | Authority plane adds no decision value (docs/20 honest limit) | **Stop + escalate with numbers.** Do not polish scores; options are pivot to eval-only standard or re-scope |
| Dogfood week: removing plane changes nothing measurable (R0 kill) | Boundary integration inert in real work | **Stop + escalate.** Check hooks-fire/brief-ignored causes before any new feature |
| Q8: false-rejection dominates (most useful knowledge untrusted) | Strict quote-only too costly | Spec ADR path (§8.3 endorsement escape hatch) — user decision, changes §8 |
| Q10/M8: wisdom tier never decision-relevant | Ladder is vanity | Collapse-to-two-rungs ADR — user decision (vocabulary is one-way door, ADR-011) |
| Q7/DC100: always-tier never changes decisions | Brief doesn't pay | Change §10.2 (inject less/nothing) — spec change, not silent fallback |
| Ingest/hook finds real secret in dogfood logs | Log poisoned at write boundary | Stop, rotate secret externally, redact path (WP5), review screening coverage — never just delete rows |
| Perf at 10^5 misses NFR-1/2/3 by >2× after WP6 batching | Python/SQLite bound binding | D6 Rust-trigger evaluation → user decision (language is user-flagged, D6) |
| Harness vendor ships portable audited export (R3 kill, docs/15) | Neutral-substrate bet dead; eval may survive | **Escalate.** Re-scope decision is user's |
| 30 days post-release: zero non-author conformance runs (docs/14 falsifier) | Standard not adopted | Report honestly; adoption pivot is a user call |

**Consent gates (parent must ask, never decide alone):** installing hooks
into `~/.claude/settings.json` or Codex config (WP7); any edit outside
`/home/rajat/agentic-wisdom` beyond
the already-installed opencode plugin;
PyPI/MCP-registry/awesome-list publication (WP12); installing Codex;
any spend (APIs, paid corpora, domains); WP5b encryption-at-rest migration;
D6 Rust port; spec changes to §8 trust, §10 tiers, ladder rungs, or
vocabulary (one-way doors); contacting external implementers/venues (WP13)
in the user's name.

## 5. Cross-cutting (invariants 7, 10, 15, 25, 39–40)

- **Failure semantics inherit spec §18 unchanged**; WP5b/WP6/WP7 add rows only by amending §18 in the same PR as behaviour. No silent fail-open: hook/adapter fail-open is *availability* (session continues, logged) and never trust (no cached brief without freshness fields — spec Flow 1).
- **Security:** write-gate screening is pattern-based and will miss secrets (spec honest limit); `measure`/logs carry ids+counters, never content (§20.2); ingest screening extends reach, doesn't close it.
- **Measurement integrity:** exposure-only denominators, production-weighted where dogfood data exists, pre-registered bench sets hashed before runs, negatives kept (§16.10). Gate PASS (pytest) = vocabulary/behaviour compliance, **not** honesty proof — bench claims need WP11.
- **Cost:** zero network on hot paths (invariant NFR-5/C-904 tested in WP8); token budgets are the cost control; no paid dependencies introduced by any WP (stdlib-only preserved unless user approves).
- **Reversibility:** every WP is a small PR revertible independently except WP5b (flagged one-way) and any vocabulary change (ADR-011).

## 6. Decision records (new, proposed by this design)

| ID | Decision | Door | Reopen trigger |
|---|---|---|---|
| DD-1 | WP5 ships redact/purge/verify with declared inline-plaintext limitation; encryption-at-rest (WP5b) needs explicit user approval + log migration plan | WP5 two-way; WP5b one-way | User approves (a), or compliance demand |
| DD-2 | Conformance pendings render as PENDING, never pass/fail-silent (WP1 harness rule) | two-way | never (honesty rule) |
| DD-3 | Hook `always`→`on_demand` fallback removed unless Q7 data + ADR justify (WP7) | two-way | DC100 evidence |
| DD-4 | Outcome recording is admin/internal (`record-outcome`), not a sixth op (D5 preserved) | two-way | harness boundary forces op (D5 reopen) |
| DD-5 | Bench baseline = plain-FTS dump implementation, not LIKE scan (WP10) | two-way | — |

Existing ADRs 001–017 and D1–D13 stand; §24 of the spec is not edited by
this doc.

## 7. One-page execution checklist

Tick per package: RED test seen failing → implementation → full suite green
→ PROGRAM-STATE updated → commit. Baseline: **69 passed, 15.05s** [measured
2026-12-24, HEAD 0f2260d]. **Count only grows; a falling count is a stop.**

- [x] **WP0** Round-2 closure: CLI endorse key+hint+test · exit table = App.B · project_id post-validation · harness-canonical endorse · ingest secret-skip · `effective_trusts` batched · import-atomicity documented · README/PROGRAM-STATE honesty. *Tests: 8 named in WP0.*
- [x] **WP1** Conformance skeleton: C-ID map meta-test · simulator · core/profile classes live, pendings visible. ⛔ never render pending as pass.
- [x] **WP2** Commit whole: 4 actions · per-target denied[] · W1–W7 · basis/owner datoms · demotion · full §8.2 channel map. *C-202b/206/207/207b/212/309/309b.*
- [x] **WP3** Boundary: schema files · regex/version/idem validation · 24 codes+retriable+exits · C-905 isolation · 16 KiB cap. *C-301/313/905/109.* (WP3b landed the adversarial fixes 2026-12-25.)
- [x] **WP4** Paging normative: 5-state freshness · C-208 truth table · §10.3 ranking/dedupe · selectors/as_of_valid/trust_min · cursor v2 · mandatory payload incl. `derived_summary`. *C-401–410.* (S1–S3 + review fixes 2026-12-25; corroboration scan/source-check registry deferred.)
- [x] **WP5** Forget/TTL: expire≠redact (shred per DD-1) · selectors/dry-run/legal-hold/partial · §11.4 verify · rebuild-resurrection fixed · export excludes redacted. *C-501–507.* ⛔ WP5b encryption needs user sign-off. (Interim (b) landed 2026-12-25; C-506 erased-mid-paging counting and C-507 backup lifetime **not implemented** — see docs/25. WP5b approved by user and landed 2026-12-25: per-value encryption at rest, real key destruction on redact/shred.)
- [x] **WP6** Leases+perf: fencing · N=10 concurrent · snapshot reads · p95@10^5/10^6 published · D6 verdict recorded. *C-601/602/603/606.* (Landed 2026-12-25 + review fixes: C-601 at **10 writers**; 10^5 measured — recall p95 16.2ms PASS, brief 7.1ms PASS, append 6.4ms PASS; 10^6 spot-measured — recall 92.0ms PASS, brief 28.0ms PASS; D6 trigger NOT fired — D14 proposal; bench/perf_results.md.)
- [x] **WP7** Second harness: Claude hooks (⛔ consent) · A→B→A demo · opencode spawn+tool-output · brief identity line · fallback resolved (DD-3). *R1 gate evidence.* (Code+tests+demo landed and Claude hooks installed 2026-12-25 (backup kept); live headless Claude session 2026-12-31: SessionStart brief injected the wisdom-rung seeded fact and the model cited port 18080 (brief cache files per session; belief-rung seed correctly invisible to the wisdom-only selector in the first session). Evidence recorded in docs/25 R258.)
- [x] **WP8** MCP+admin: stdio server 5 tools/4 resources · CLI parity · serve/rebuild/profile/adapter-install. *C-901–905/103/706.* (Landed 2026-12-25; HTTP transport optional per §14.2, not built.)
- [x] **WP9** Outcome loop: audit v2 assignment≠exposure · outcome↔decision links · §20.3 measure · Q6/Q7/Q8 interim reads. *(dogfood week runs parallel from WP0)* (Landed 2026-12-25: audit v2 + exposure/outcome linkage + hook exposure marking + §20.3 counters with explicit unavailable set; Q6/Q7/Q8 interim reads remain dogfood-calendar items.)
- [x] **WP10** Bench v1: JSONL+ground-truth apparatus · plain-FTS baseline · M1/M2/M5/M6 (a) · M3/M4/M7/M8 (b) · corpora+licenses (c). *R2 gate decidable.*
 (Landed 2026-12-25: apparatus + M1–M8 metrics with §16.1 envelopes; corpora/publication remain WP10c through WP11 auditor.)
- [ ] **WP11** Auditor: separate-context agent · pre-registration hashes · seeded-artifact acceptance · first report published w/ negatives. ⛔ auditor ≠ implementer. (Partial 2026-12-26: in-repo docs/22 procedure landed — strict §16.1 envelopes (missing-k fabrication rejected P0), corpus/prereg/commit pins, baseline-first ≥3-seed reproduction, docs/22 report shape+schema validated against output; first published report signed by a separate-context party outstanding. Un-ticked on adversarial review F1: acceptance text above requires that report.)
- [x] **WP12** Distribution prep: server.json · CONTRIBUTING · awesome-wisdom seed · 60s demo · one-command install test. ⛔ publication per-channel consent. (Landed 2026-12-25: prep in-repo — server.json (registry shape), CONTRIBUTING, awesome seed, polished 60s demo run literally, one-command install verified from an installed wheel incl. `adapter remove`; found+fixed wheel plugin-source resolution. Publication pending per-channel consent.)
- [ ] **WP13** Neutrality: third-party conformance runner · C-803 both ways · venue drafts. ⛔ external names need consent; gate judged late. (Prep landed 2026-12-26: registry in `wisdom/conformance.py` + `wisdom conformance list|verify` runner, `interop/` fixture+differ+tests, venue drafts in docs/28 (not sent). R3 gate — a non-author implementation passing — remains external/open.)
- [ ] **WP14** R4 enterprise: design-only, blocked on WP13 gate. Do not build early.

## 8. Appendix: conformance-ID → owning WP map (seed for WP1 meta-test)

A (C-101–110): mostly shipped; named-suite WP1; C-103 CLI in WP8.
B: C-201/203/205 shipped; C-202b/207/207b/212 → WP2; C-204 → WP10 corpus;
C-208 → WP4; C-210 nonce → WP4/WP7 brief; C-211 → WP4 (derived datoms).
C: C-302/302b/303/304/306 shipped; C-301/313 → WP3; C-305 artifacts → WP3/WP5;
C-307/308 → WP4/WP7; C-309/309b → WP2; C-310/311/314 → WP5; C-312 → WP7 harness.
D: → WP4. E: → WP5. F: C-601/602/603/606 → WP6; C-604/605/605b/c shipped (endorse CLI bits WP0).
G: → WP1/WP7/WP8. H: C-801/PF → WP10a; C-802/805 shipped; C-803 → WP13; C-804 → WP1/WP10a.
I: → WP8.

**Open questions owned:** Q1–Q10 (spec §17) — Q6/Q7 answered by WP9/dogfood,
Q8 by WP10a, Q10 by WP10b M8, Q2 by WP4/WP5 TTL data, Q3 by WP10 A/B only
if demanded, Q4 by WP6, Q5 by WP10b M3, Q9 by WP7 gate. OD-1 tokenizer
pinned at WP10. Injection-corpus license confirmed in WP10c before any
publication. **Residuals of this design:** effort classes are assumed
relative sizes; Codex/Cursor/Gemini surfaces unverified (binaries absent);
WP5b shape intentionally undecided pending user; WP13 timeline is
externally determined and labelled as such.
