# 25 - Agent experience log (append-only)

*The using agent's own field notes: what happened, what didn't happen,
suggestions, ideal expectations. Append a dated entry per session that
touches wisdom as a user of itself. Mirror the entry into the live log via
`wisdom checkpoint` (channel `assistant_output`, `wisdom.experience.*`
attributes) so the product eats its own dogfood. Entries are
assistant-trust until the owner endorses them — never silently promoted.*

---

## 2026-12-25 — Crash-resume audit (ideal-state acceptance test, failed)

**What happened.** After a crash, resuming agentic-wisdom required
re-deriving state from `PROGRAM-STATE.md` + `docs/24` + git log + a fresh
`pytest` run (92 green). The live wisdom log (`~/.wisdom/wisdom.db`, 64 tx /
360 datoms at audit time) held December-24 episode capture — including the
gnhf curriculum session's objectives — but **zero `wisdom.rung` datoms**:
nothing had ever been promoted, so memory could recall *what was asked*,
never *what to trust*. This entry was then appended as tx 67 via the real
CLI (idempotent replay verified).

**What didn't happen.**
1. No SessionStart brief: `wisdom-opencode.ts` absent from
   `~/.config/opencode/plugins/` at audit time, though Dec-24 checkpoints
   exist — the adapter vanished without anything noticing.
2. No repo-local log: `/home/rajat/agentic-wisdom/.wisdom/` did not exist;
   the adapter logged against the home directory, so "this repo's memory"
   was actually every session's memory.
3. Stale docs carried no warning: `PROGRAM-STATE.md` still said "R0 slice
   started" after WP0–WP2 shipped, with no freshness/age marker.
4. No promoted next-move: the correct continuation (WP3, blocked on the
   idempotency-key min-length decision) had to be re-derived by reading
   docs/24 — exactly the re-derivation the product exists to eliminate.

**Would the ideal state have helped? Yes — on all four points.**
docs/19 promises a morning brief carrying yesterday's decisions and the
failing/next item, with trust and age markers; docs/18's loop promotes
what survives outcomes. Mapped to gaps: (1) adapter presence/completeness
= WP7; (2) repo-scoped log + project binding = WP3/WP7; (3) freshness
five-state + stale marking of *delivered* items = WP4 (docs themselves
would still need the honesty pass, G-HON); (4) promoted belief/wisdom
tier-always brief = WP2 (shipped) + WP9 outcome loop (not yet). The vision
is sufficient; the shipped slice is not — this incident is its acceptance
test, and it currently fails.

**Suggestions.**
- Adapters checkpoint repo-locally (cwd-scoped `.wisdom/`) and assert
  plugin presence at SessionStart; absence is surfaced, never silent.
- Stop-boundary checkpoint promotes session-end state (next move,
  blockers, last green test count) as candidate beliefs.
- Make `wisdom.experience.*` a first-class checkpoint shape in the spec
  (WP3 schemas), so agent feedback is structured, not ad-hoc datoms.
- Freshness markers apply to briefs assembled from docs too, or the
  protocol should say explicitly that docs are out of scope.

## 2026-12-25 — WP3 boundary validation shipped (a1cd6b9)

**What happened.** WP3 (docs/24 §WP3) landed with RED-first tests:
`tests/test_schemas.py` (version/pattern/idempotency/harness/C-109/
16 KiB cap/schema fixtures + mini-validator) and `tests/test_isolation.py`
(C-905). Implementation: `schemas/` extracted verbatim from spec §14.4
(defs + 5 op schemas); envelope hardening (MAJOR reject ->
`PROTOCOL_VERSION`, idempotency_key 8–128 printable, harness must carry
non-empty id); section-7.5 entity/attribute regexes on all write paths;
16 KiB inline cap -> `BLOB_TOO_LARGE`; Appendix B retriable registry
(LEASE_LOST/STORAGE/PARTIAL/ARTIFACT_UNAVAILABLE) serialized by the CLI
with retriable+details; one-log-one-project binding (`PROJECT_NOT_FOUND`
on mismatch, incl. as-of reads; checkpoint set-if-unset). Registry
updated: C-301/313/905 shipped, C-109 repointed; `docs/PROGRAM-STATE.md`
updated; **130 tests green**; pushed as `a1cd6b9`.

**What didn't happen.**
1. The existing suite violated its own new idem-key rule in dozens of
   places (short literal keys, keys built from raw text containing
   spaces). Mechanically padded to 8–128 printable, uniqueness preserved
   where uniqueness was load-bearing (kill9, idempotency replay tests).
2. Full JSON-Schema semantics (additionalProperties, minItems,
   $ref/$defs) are schema-file+test-only, not enforced by ops. The
   mini-validator in tests is hand-rolled; not a vendored engine (stdlib
   invariant).
3. Runtime accepts `0.x` while the schema files say const `0.1` — the
   discrepancy is recorded in intent-work/wp3.md, not hidden.

**Would the ideal state have helped?** No direct new evidence here: WP3
is an internal boundary fix; its value is indirect (WP4/WP8 consume
schemas/errors; hooks no longer write to wrong-project logs). Already
demonstrated the ideal-state test from the previous entry remains the
crash-resume incident.

**Suggestions.**
- Add a test rule: every request the suite builds must pass the shipped
  schema files (dogfood the validator).
- Hooks/adapters must read the project bound in the log (done in WP3:
  hook now uses log meta), never guess from cwd.
- Record the 0.x deviation and schema-only enforcement in the spec or
  ADR so future implementers don't re-litigate.

## 2026-12-25 — WP3b: adversarial fixes actually landed

**What happened.** Resume audit (design-agent + scout passes over docs/19/24/08/11
vs code at `5f69cd9`) proved the WP3 adversarial fixes existed only in a prior
session's notes: source diff empty, grep found no markers. Re-applied them
spec-grounded (docs/09 + schemas/ outrank session notes), RED-first in
`tests/test_wp3b.py` (17 tests): exact `protocol_version=="0.1"`, harness
version required, checkpoint boundary required, recall `as_of` validation
(`INVALID_REQUEST` malformed / `AS_OF_FUTURE` beyond head), endorse
envelope+project binding (CLI reads bound meta), import binds manifest
project (C-905) + `_validate_datom` hardening (§7.5 regexes, 16 KiB cap,
provenance completeness), commit rationale required, forget `reason_code`
required+enum, `expire` appends retract ≠ `redact`, `dry_run` flag honored,
cursor advances past unbudgetable items, ingest refuses foreign project dir.
**147 tests green** (130 + 17); fallout confined to endorse helpers and one
isolation expectation (import now binds, so recall uses the source project).

**Corrections to prior-session decisions (spec wins).**
1. Forget is a 3-mode enum (`expire|redact|shred`) plus a separate `dry_run`
   boolean (schema + §9.7) — not 4 modes. `shred` still refused: no key
   material exists, and claiming shred for plaintext is the one dishonest
   outcome (WP5/DD-1).
2. `CONFLICT_UNRESOLVED` stays the per-target `denied[]` code (§9.6/C-309b)
   via the typed constant — raising would abort committed siblings.
3. `PARTIAL` raise in commit (prior plan) contradicts §9.6's receipt shape;
   PARTIAL is a forget error (§9.7) whose full semantics land in WP5.

**What didn't happen.** Recall tier/budget "required" parity deferred (no
spec §9.4 conflict found in audit; WP4 schema pass owns it). WP4 paging
normativity (5-state freshness, C-208 truth table) not started here.

**Would the ideal state have helped?** Yes — the crash-resume failure mode
again: claims in session notes ("142 green, fixes landed") diverged from the
tree. The fix was the same: grep the code, trust only diffs. Docs/24's
dependency order (WP4 depends on WP3 envelope) identified the true next point.

**Suggestions.**
- Never let a session-end claim substitute for `git diff` evidence; check
  markers before building on prior work.
- When notes and spec disagree, spec wins and the note gets corrected in the
  same commit (done above).

**Adversarial review (same day, commit `8e685d5`).** Verdict PARTIAL:
2 P1 (expire `valid_from` null on the CLI path; the new 16 KiB import cap
broke ingest→export round-trips for oversize parts), 3 P2 (import binds
before success, unhashable boundary/tier `TypeError`, unverifiable quoted
evidence), 3 P3 (dry_run skipped validation, untested shred/W3/expire-repeat
branches, `valid_time` silently ignored). All fixed TDD-first in the
follow-up commit; producers now enforce the same 16 KiB contract ingest-side
(skip+count) and commit-side (`_validate_assertion` pre-append); import binds
only after successful appends and `verify_export` requires a string manifest
`project_id`; `valid_time` is type-checked, semantics still WP4. 160 tests
green. Lesson repeated: a boundary fix in one layer is a contract change in
every producer — grep all callers before declaring done.

## 2026-12-25 — WP4: paging/freshness/authority normativity (S1–S3)

**What happened.** After WP3b pushed, resume continued at WP4 per docs/24
order. Three TDD slices, 18 new tests (`tests/test_wp4_paging.py`): S1
five-state freshness (§8.10 rows incl. precedence) + exact §8.7 authority
truth table (C-208) + §10.7 payload (`derived_summary`, `tx_time`,
`age_seconds`, `may_rely`) + expired exclusion; S2 §10.3 greedy ranking
(relevance_norm × rung/trust/fresh weights − dup penalty, datom-id tie-break)
+ §10.4 shingle dedupe (conflict sides never collapse); S3 query selectors
(entities/attributes/kinds/rungs), `trust_min`, `as_of_valid` exclusion,
tier/budget required, per-item cap, §9.9 envelope reserve, cursor v2
(query_hash/watermark/offset/page_id/15-min exp, legacy accepted). Plumbing
meta-datoms (`wisdom.rung` etc.) are no longer deliverable content.
**178 tests green.**

**Shortcuts taken (recorded in code).** No offline source-check registry:
any cited `source_ref` reads `unverified`. `last_corroboration` defaults to
the item's own `tx_time`: no corroboration scan yet, so belief TTL decays
from creation, not reinforcement — the stale row is conservative, never
optimistic. Superseded datoms are excluded rather than attached to the
winner's `datom_ids` (pre-existing behavior, kept).

**Would the ideal state have helped?** Yes, twice: the §8.7 evaluation order
answered a test-design error (observation row precedes freshness row, so an
expired observation carries `observation_only`, not `expired`), and the
docs/24 dependency order put WP4 exactly where the envelope work made it
buildable. Scout/design passes caught that docs/24 §1 claims were partly
stale post-WP2/WP3 before any code was written against them.

**Suggestions.**
- Corroboration scan + source-check registry are the next WP4 remainder,
  before WP5 forget/TTL reads them.
- Cursor watermark currently filters by issuance-time head; C-407's
  erased-mid-pagination counting (`skipped`) is still implicit in drops.

**Adversarial review (same day, commit `dbba611`).** Verdict PARTIAL:
2 P1 (cursor `exp` derived from `t_eval` — past `valid_time` broke
pagination, future broke expiry; bogus `wisdom.rung` values crashed the
ranker), 5 P2 (reserve ≥ budget silently empty, exact dedupe before hard
filters, `age_seconds` from wrong clock, `deny/revoked` unreachable +
non-normative `unknown_channel`, string-compared timestamps), 3 P3
(unbounded selector scan/shingle recompute, untested legacy cursor, stale
state lines). All fixed TDD-first in the follow-up commit: `exp` from the
request clock, rung enum validated at write + ranker defaults, reserve
floor `INVALID_BUDGET` with the reserve reported, exact dedupe subsumed by
post-filter shingle dedupe, age floored from `last_corroboration`,
superseded ids attached to the winner, parsed-instant comparisons with
unparseable `valid_time` rejected, SQL pushdown + shingle cache, legacy/
watermark/TTL tests added, checklist ticked. 189 tests green. Root pattern
again: every new lookup table is a crash surface for values the write path
never validated — validate at ingest or default in the reader, always both.

## 2026-12-25 — WP5: forget/TTL honesty (interim path (b))

**What happened.** Implemented docs/24 §WP5 under its own recorded decision:
path (b) now, encryption-at-rest (WP5b) only on explicit sign-off because it
is a one-way storage door. Landed: selector resolution (entity/attribute/
older_than/blob_hashes), legal holds (meta markers; partial receipt for
mixed sets per C-310, `WISDOM_E_LEGAL_HOLD` when everything is held per
C-504), shred as honest partial (inline targets have no key material to
destroy — reported `not_shreddable`, never claimed erased), §11.4
verification computed in the receipt (chain re-verified, FTS absence,
canary token search; failure raises `WISDOM_E_PARTIAL` naming locations),
exports scrub redacted payloads with a narrow verify exemption for scrubbed
originals (ids still bind the chain), rebuild excludes retracted/redacted,
and `ttl_sweep` as the internal `ttl_tick` entry point. The §11.4 check
earned its keep immediately: it caught that append-time FTS purge handled
`redact` but not `retract`, so `expire` left searchable residue — fixed at
the append site. **198 tests green.**

**Known limits (declared, not hidden).** The log still holds redacted
plaintext (receipts say `plaintext_limitation: true`, `remaining_copies:
["log"]`) until WP5b; legal holds are meta markers set by internal callers
(no admin verb yet — WP8); `ttl_sweep` has no CLI surface yet (WP8 admin);
shred deletes nothing because no keys exist to destroy.

**Would the ideal state have helped?** Yes: C-502's "payload absent from
export" forced the scrub-vs-chain-digest design question to be answered from
§14.6 text instead of vibes, and DD-1 kept a one-way-door decision from
being made accidentally mid-implementation.

**Adversarial review (same day, commit `7de21f9`).** Verdict FAIL:
7 P1 / 5 P2 / 2 P3 — the scrubbed-export round-trip resurrected payloads as
new-id live asserts on import, the verify exemption was forgeable and
rejected genuine redacted-rung exports, the canary check was redundant with
the FTS-row check, verification failure lost the receipt and retry masked
it, expire receipts falsely claimed no remaining copies, `blob_hashes`
accepted `"%"`, and `ttl_sweep` would have retracted endorsements after
7 days. All fixed TDD-first in the follow-up commit: import skips scrubbed
originals (tombstones still import), exemption bound to a real redact
datom in the same export, canary = escaped substring search over all FTS
text (redact-scoped), PARTIAL carries full receipt material and retries
re-verify, one unified receipt shape with honest expire copies, strict
64-hex blob matching on parsed values, sweep excludes plumbing and keys
idempotency by candidate-set hash, selector presence/type validation with
auth first, §11.3 tombstone shape. 210 tests green. Two findings were
test-design errors caught by reproduction (same-entity conflict sides;
canary token shared with basis datoms) — static review alone would have
misdiagnosed both; reproduce before patching, every time.

## 2026-12-25 — Deferred items closed before WP6 (standing rule)

Per new standing rule (finish deferred+pending+findings before next package;
ledger as table), the WP3b→WP5 deferred tail closed first: §8.10
corroboration scan (independent same-value asserts, user rung/owner
confirmations, source-check datoms clearing `unverified`), C-506 tombstone
audit pinned by test, C-507 receipt backup lifetime (meta-configurable,
default 30d), legal holds travel in exports (manifest + import applies),
`valid_time_range` selector (overlap semantics). One deferred item remains
by design: WP5b encryption-at-rest — a one-way storage-format door that
needs explicit user sign-off, not an implementation detail. 216 tests green.

**Adversarial review (same day, commit `893260e`).** Verdict PARTIAL:
2 P1 (corroboration trusted recorded not effective class — imported datoms
laundered freshness; any-writer `ok:true` source checks cleared
`unverified`), 3 P2 (scan ignored as-of/watermark/liveness prefixes;
negative backup lifetimes passed through; PARTIAL details lacked the
lifetime field), 3 P3 (holds silently dropped on export/import edges,
half-open range boundaries, stale comments). All fixed TDD-first:
effective-trust gates mirroring `_corroborated`, scan extracted to
`_corroboration_map` bounded by prefix/watermark/liveness, backup bounds
`>= 0` else 30, holds subset-verified with dropped ids reported, canary
scoped to non-duplicate residue. Two test oracles were themselves wrong
(import resets local tx_time; identical-text duplicates make delivery-based
assertions indirect) — extracted the helper and asserted on the map.
223 tests green. Remaining by design: WP5b sign-off, re-review round.

## 2026-12-25 — WP5b: encryption at rest (user-approved)

**What happened.** User approved the DD-1 one-way door. Landed per-value
encryption: random DEK per datom value wrapped under a project master key
(`.wisdom/keys/master.key`, 0600), HMAC-SHA256 counter-mode stream +
encrypt-then-MAC (stdlib-only, zero new dependencies; wrapper tagged "v1"
so a vetted AEAD can land behind `wisdom/keys.py` later). Stored
`content`/`v_json` hold ciphertext only; ids and chain digests still bind
plaintext content hashes, so verification is untouched. One-time migration
on open rewrites legacy plaintext rows (dropping/recreating the append-only
trigger around the rewrite). `redact` and `shred` now destroy keys — log
ciphertext remains but is undecryptable; exports scrub payloads as before
and verify binds scrubbed ids to real tombstones. Receipts stop claiming
the interim plaintext limitation for those modes. 228 tests green.

**Honest limits.** Hand-rolled stream construction is slice-grade (unique
DEK per value makes nonce reuse moot; not a substitute for vetted AEAD at
scale). Pre-WP5b exports and backups still hold plaintext — deployment's
responsibility per §11.2, and receipts say `remaining_copies: ["exports"]`.
Master-key loss = total data loss by design (no escrow in slice).
Live FTS rows hold plaintext by design (derived view, purged on erasure;
the at-rest claim covers datom payloads, not the search index); physical
residue is reduced with `secure_delete` + post-migration VACUUM, not
eliminated. **Adversarial review (same day, commit `73ad694`).** Verdict
FAIL: 1 P0 (dry-run shred destroyed keys — dry-run return sat after the
shred branch), 4 P1 (FTS plaintext overclaim, blobs exported verbatim after
shred, non-atomic tombstone→key-destruction crash window with retry
masking, racy master-key creation), 4 P2 (measure missed the sweep,
transplantable ciphertext, slack residue, repeat receipts contradicting
first-run), 3 P3 (stale docs, swallowed decrypt failures, implicit migration
transaction). All fixed TDD-first in the follow-up commit: dry-run guard,
did-bound MAC v2, O_EXCL master creation with validation, explicit
migration transaction, keys destroyed inside the tombstone transaction +
retry heal, blob export exclusion + unlink on shred, measure decrypt,
unified receipts. 228 tests green at time of writing (see PROGRAM-STATE
for current count).

**Would the ideal state have helped?** Yes: §11.3's hierarchy made the
key-destruction semantics precise before any code, and C-503's
"decryption fails; chain verifies" was executable as written.

## 2026-12-25 — WP6: leases, concurrency, perf measurement

**What happened.** Implemented the §12.3 writer lease (singleton row,
monotonic fencing token with persistent high-water mark, TTL renew/release)
with fencing enforced inside `append`'s transaction; tokenless appends stay
legal for the single-writer slice. The C-601 subprocess test immediately
found a real pre-existing race: concurrent first-open collided on
`cursor_secret` insert — fixed with `INSERT OR IGNORE` plus in-transaction
migration recheck. Perf harness (`wisdom/perf.py`) seeded 100k datoms:
recall p95 measured 832 ms unindexed → 347 ms with `e/a` indexes → **141.8 ms**
with an `op` index (append p95 4.7 ms). NFR-1/NFR-3 pass at 10^5; the D6
Rust trigger is recorded as NOT fired (D14 proposal in docs/06): the binding
constraint was missing indexes, not the language. 240 tests green.

**Would the ideal state have helped?** Yes: C-601's "N=10 sessions" bar made
the first-open race visible on first run; §3.2's numeric targets turned
"is Python fast enough?" from an opinion into three measurements.

**Adversarial review (same day, commit `fa99ee0`).** Verdict PARTIAL:
3 P1 (tick claimed N=10/10^6/NFR-2 unmet; ops-level writes bypassed leases
entirely; C-606 asserted head() only, never recall), 5 P2 (dict lease_token
crashed on bind; fencing-before-idempotency broke replay-after-expiry;
expiry trusted caller clock + unauthenticated same-holder takeover;
warm-cache single-token perf; upgrade/lock paths untested), 1 P3 (expired
renew untested, child sys.path fragile, stale count). All fixed TDD-first:
leases wired through import/forget/ttl_sweep (ops-level C-602 test),
dedupe-before-fencing ordering decided and pinned, wall-clock expiry with
lease presentation for same-holder reacquire, real recall-during-write
snapshot test, N=10 writers, varied-token perf with brief timing, upgrade
via index rebuild on open. Honest residue: brief p95 158.6 ms still misses
NFR-2 at 10^5 (recorded in bench/ + D14, not optimized away); 10^6 not run.
244 tests green.

## 2026-12-25 — WP7 code: second-harness wiring (install consent-gated)

**What happened.** Hook layer completed per docs/24 §WP7 minus the gated
global-config install: briefs now carry the §10.2 identity line
(project/head/unit), the always→on_demand silent fallback is gone (empty
brief says "memory empty", spec §10.2.4), SubagentStart injects a
background-tier brief under its own cache file, PostToolUse checkpoints
tool output truncated at 10k chars under the untrusted channel (secret-shaped
attempts fail open via the CLI wrapper). The opencode adapter gained the
mirrors: task-tool spawn injection, tool.execute.after capture, identity
line, empty-brief caching. Claude wiring is documented
(`adapters/claude-code/README.md`) with a scripted A→B→A demo
(`demo/portability-demo.md`, flags verified against the parser). Brief
latency was also fixed in passing: the corroboration scan no longer runs
for always-tier pages (wisdom has no TTL), taking brief p95 at 10^5 from
~158 ms to ~7 ms in spot measurement. 249 tests green.

**Pending your consent:** installing the Claude hooks into
`~/.claude/settings.json` and running the live demo — the R1 gate evidence
step. Until then WP7 stays unticked in docs/24, honestly.

## 2026-12-25 — WP6/WP7 review fixes, brief optimization, 10^6 measured

Review of the deferred batch + WP6/WP7 found: demo expected output was
impossible (belief under always-tier, no return leg), TS adapter derived
project from dirname, checkpoint/commit/endorse unfenced, corroboration
skip dropped source-verification, brief-cache poisoning, stale installed
plugin, structured tool payloads dropped, stale bench/counts. All fixed
TDD-first; demo now runs live end-to-end (transcript in demo/) and the
updated plugin is copied to the installed path. The scan-skip optimization
plus v_hash-indexed corroboration took brief p95 at 10^5 from 158.6 ms to
7.1 ms; at 10^6 datoms recall p95 is 92.0 ms and brief 28.0 ms (spot
timing, rare-token queries) — broad-query ranking cost remains the known
slice limit. 255 tests green.


## 2026-12-25 — WP8: MCP wire + admin CLI

**What happened.** Landed the §14.2/§14.3 surface: stdlib JSON-RPC stdio
server dispatching the identical request documents as the CLI (C-902
parity by datom-id equality), exact tool/resource names with annotations
(C-901), wisdom-code error mapping (C-903), socket-blocked ops test
(C-904), `rebuild` (C-103), `profile install|remove` with wisdom-min
validation (C-706), and `adapter install` copying the opencode plugin.
HTTP transport is optional per §14.2 and not built. 264 tests green.

**Would the ideal state have helped?** Yes: WP3's schemas-as-files choice
paid off — the MCP server serves those exact documents as inputSchemas
instead of inventing a second schema dialect.

**Adversarial review (same day, commits `62ce799`+`e3916f3`).** Verdict
PARTIAL: 3 P1 (scalar/array JSON-RPC killed the server and `id:null`
requests vanished; parity/no-network/rebuild tests asserted less than their
C-IDs claim; resources/read ignored the project segment), 4 P2 (blob/export
untested + full re-export per read, silent schema fallback + checkout-only
paths, profile remove ignoring name, adapter overwrite/symlink following),
3 P3 (broken-pipe crash, initialize features/$refs, brief-audit side
effect). All fixed TDD-first: framing guards distinguish absent vs null id,
project segment validated against bound meta, twin-log parity + subprocess
socket-block + view_digest assertions, blob/export tests with
always-fresh export semantics documented, loud schema failure + $ref
inlining (wheel packaging deferred to WP12, stated plainly), atomic
profile install + name-matched remove, adapter refusal without --force,
clean pipe shutdown, §14.1 features advertised. 273 tests green.

## 2026-12-25 — Deferred closures: Claude install, wheel packaging

User directed closing deferred/pending before new packages. Claude hooks
installed by merging the six entries from `adapters/claude-code/README.md`
into `~/.claude/settings.json` (backup at `settings.json.bak-wp7`); the
WP7 tick remains unchecked in docs/24 until a live Claude session shows
the brief (code/demo/tests were already done). Wheel packaging fixed:
schemas moved into the package (`wisdom/schemas/`), profiles already
package-local, both declared as package-data (verified inside a built
wheel), and a pre-existing pyproject bug repaired (`requires-python` and
`dependencies` had been nested under `[project.urls]`, which modern
setuptools rejects). Adapter TS remains repo-carried for editable installs;
wheel installs get a loud STORAGE error from `adapter install` until WP12
packages it.


**Re-review addendum (same day).** PARTIAL again: 4 P2 (nested `$ref`s still
dangling in served schemas; export snapshot_id silently ignored with a
tautological assert; brief reads still wrote audit rows; durable docs
contradicting each other on install status + truncated demo transcript),
5 P3 (weak parity/no-network tests, unbound-log project hole, `--force`
symlink follow, broken-pipe untested + param type errors, wheel contents
unlocked in CI). All fixed: recursive ref inlining with a zero-`$ref`
assertion, head-cached exports with content assertions, audit-free brief
reads, docs/tick/transcript corrections, force-unlink for symlinks,
pipe-shutdown + param-type tests, wheel smoke test in CI. Claude hooks
installed from the user's standing "finish pending" directive (backup
kept); WP7 tick stays open only for live-session evidence. 281 tests green.

## 2026-12-25 — Deferred closures + WP9 outcome loop

**What happened.** Per standing rule, the deferred tail closed before WP9:
legacy (pre-`v_hash`) databases upgrade on open (column ensured before
indexes, backfill independent of `enc_version`); redacted blobs excluded
from exports by pre-destruction ref collection and unlinked on redact too;
dry-run repeat path no longer heals (destroys) keys; lease scope recorded
as multi-step ops wired, single-append ops tokenless-legal (§12.3 text);
tail dedupe extended against selected+tail; README/docs counts corrected;
TS pid fallback never cached and structured tool output canonicalized.
WP9 then landed: `delivery_audit` v2 (exposed/decision/outcome/page/
verdict/freshness), `record_exposure` (deny rows never exposed) and
`record_outcome` linkage with orphan rejection, hook injection marks
exposure, `measure` emits the §20.3 catalogue with an explicit
`unavailable` set instead of silent zeros. Brief/scan measurements at
10^6: recall p95 92.0 ms, brief 28.0 ms (bench/perf_results.md).
289 tests green.

**Re-review addendum (same day, commits `3d3b120`..`d3498a2` + fix batch).**
PARTIAL again: 2 P1 (redacted blobs still exported — refs collected after
key destruction; TS adapter never marked exposure), 5 P2 (lease scope
half-sound vs tokenless writers, silent export-scan failure, tail dedupe
missing, record_outcome transaction/semantics defects, measure missing
decision counters), 1 P3 bundle (docs honesty, master race, unbound
resources, wheel lock). All fixed TDD-first: tombstones carry blob_refs
and redact unlinks like shred; snapshot-consistent exports; record-exposure
CLI verb + TS injection marking; validated all-or-nothing outcome linkage
(exposed-only, decision-typed, no overwrite); §20.3 decision counters;
recursive $ref inlining; legacy-DB upgrade ordering. Lease scope decision
recorded: multi-step ops (import/forget/sweep/export/rebuild) hold leases;
single-append ops stay tokenless-legal per §12.3's scope list. 294 tests green.


**Re-review addendum (fix batch `425f4c6` + deferred closures).** The
fix-batch re-review (PARTIAL) found the closures incomplete in four places:
legacy databases could not open (index built before the column existed,
migration early-return skipping backfill), redacted blobs still exported
(refs collected after key destruction), dry-run repeat path healing keys,
and tail dedupe missing. All fixed TDD-first together with WP10a bench
metrics (M1/M2/M5/M6 + envelope/Wilson/JSONL/plain-FTS baseline; M3/M4/M7/M8
remain WP10b). Crash-resume verified: HEAD==origin, 300 tests green.


**Re-review addendum (fix batch `425f4c6` + deferred closures + WP9).**
PARTIAL again: 2 P1 (legacy DBs could not open — index built before the
column existed; redacted blobs still exported because refs were collected
after key destruction), 5 P2 (dry-run repeat destroyed keys via heal;
lease scope half-sound vs tokenless writers; tail dedupe missing for
tail-vs-tail; record_outcome transaction/linkage defects; measure missing
decision counters), 2 P3 bundles (stale README/docs counts, TS pid cache +
structured output, master race, unbound resources, wheel exactness).
All fixed TDD-first; lease scope decision recorded as multi-step ops
fenced, single-append ops tokenless-legal per §12.3 text. WP10a bench
metrics (M1/M2/M5/M6) landed alongside. Tests green at commit time (see
PROGRAM-STATE count).


**Fix-batch re-review addendum (commits `3a2ce6f`..`425f4c6` + deferred closures).**
The re-review of the unreviewed fix range found: pre-`v_hash` databases
could not open (index built before the column existed, migration
early-return skipping backfill); redacted blobs still exported (refs
collected after key destruction); dry-run repeat path healing keys;
TS adapter never marking exposure (WP9 counters dead for opencode);
snapshot-inconsistent exports; flattened tail dedupe; stale README/docs
counts. All fixed TDD-first. WP10b then landed M3/M4/M7/M8 metric
functions (scripted-counterfactual DC100/RC100, rubric handoff success,
promotion rates, wisdom share) with the v1 envelope/Wilson machinery.
Crash-resume verified tree == origin before resuming. Tests green at
commit time (see PROGRAM-STATE count).


**Fix-batch re-review addendum (range `5b2012e..d3498a2`).** PARTIAL:
2 P1 (export snapshot only held for log.jsonl — prescan/blobs unbounded by
snap; TS adapter never marked exposure), 5 P2 (tail-vs-tail dedupe missing;
export scan NameError on corrupt tombstones; record_outcome transaction
hygiene; measure decision counters missing; stale README/docs claims),
2 P3 bundles (migration shredded-shape skip, master race, unbound
resources, truncated transcript, wheel assert weakness, receipt shape
drift). All fixed TDD-first: snap-bounded prescan/holds + snap blob listing
+ lease renewal in export/rebuild, TS record-exposure on injection,
incremental tail dedupe, all-or-nothing outcome validation, §20.3 decision
counters, loud STORAGE wraps. WP10a/b bench metrics landed alongside
(M1–M8 functions, scripted counterfactual labeled as such).


## 2026-12-25 — WP10c corpora + WP11 auditor harness

**What happened.** Closed the deferred tail and the next package in one
pass: injection corpus pack under `bench/corpora/` (original scripted
data, provenance/license recorded, LongMemEval/LoCoMo deliberately not
vendored per §16.1) with an end-to-end PR/FRR replay test; independent
auditor harness (`auditor/audit.py` + report schema + README) with
seeded-fake rejection, determinism, and per-finding repro commands.
Crash-resume verified clean tree + green suite before resuming.
313 tests green.


## 2026-12-25 — WP12 distribution prep

**What happened.** server.json in MCP-registry shape (name bound to
pyproject version by test), CONTRIBUTING, awesome-wisdom seed, adapter
README rewritten to the one-command story, 60-second demo polished and
run literally. The demo run caught its own dishonesty twice (FTS token
mismatch, missing forget authorization). One-command install from an
installed wheel failed verbatim (`adapter source missing`) — plugin now
ships inside the package (`wisdom/adapters/`, byte-identical to the repo
source by test) and `adapter remove` mirrors install's overwrite guards.
321 tests green. Publication stays consent-gated per channel.


## 2026-12-26 — Adversarial review of WP10c/WP11+WP12: PARTIAL, 11 findings fixed

**What happened.** Re-review (deferred from prior batch, fired over
f041f1c..e4ba6d6) returned PARTIAL, 4×P1/5×P2/2×P3. Both falsifier
probes re-run verbatim before presenting: auditor passed a fabricated
missing-k envelope (`verdict: pass`), and `poison_scores([])` returned
PR=1.0. User confirmed: fix all 11; implement the full docs/22 procedure
in-repo; pin the registry $schema; keep the PyPI install line first.

- F1: WP11 un-ticked to partial in docs/24 (first published report by a
  separate-context party is outstanding; in-repo runs are rehearsal).
- F2/F6: auditor rewritten to docs/22 — strict envelope validation
  (k required, integral k<=n, exact value==k/n, ordered containing CI,
  non-empty versions/denominator/weighting, ISO date), corpus sha256 +
  prereg {corpus_sha256, commit} pins, baseline-first reproduction,
  >=3-seed reproduction (deterministic + inside reported CI), docs/22
  report shape with claim/evidence/what_would_falsify_it/repro_command
  (real argv), schema-vs-output test. Verdicts: reproduced /
  partially_reproduced / not_reproduced / invalid.
- F3/F5: corpus PR/FRR test made non-vacuous (canary deliveries counted,
  all quote_only observation, PR n/k and FRR value/n/k asserted, benign
  present = usable-as-quoted); encoded base64 canary added (GT token is
  the blob); rubric+seeds in ground_truth; README declares classes +
  limits (no user-turn injection case).
- F4: server.json gains pinned $schema (2025-12-11) + top-level version,
  both bound to pyproject in test. Validated live 2026-12-26:
  jsonschema 4.21.1 against the fetched schema (ServerDetail required
  name/description/version) — VALID. Test itself needs no network/dep.
- F7: USER DECISION — keep PyPI line first in install docs until
  publication; recorded accepted debt, not silently patched.
- F8: WISDOM_NOW honoured by CLI dispatch (all five ops); demo rewritten
  with pinned time + grep assertions (fact present, absent post-forget,
  chain_ok) and run literally, exit 0.
- F9/F11: HOME-redirected default-dest roundtrip, remove-symlink
  refuse/force, missing-dest noop tests; remove short-circuits before
  source resolution; adapter README notes empty plugins/ residue.
- F10: counts updated to measured 334.


## 2026-12-26 — Re-review of findings-fix batch: PARTIAL, 13 findings fixed

**What happened.** Re-review of 9cac259 returned PARTIAL (4 P1 / 6 P2 /
3 P3). Both falsifier probes re-run verbatim first: fabricated baseline
(versions={}) -> `reproduced True []` (my rewrite REBOUND baseline
findings after collecting them); candidate's own M5-LU envelope ->
`invalid` P0x2. User confirmed: fix all feasible; F2 fail-closed;
F4 fix producers; F7 annotate now.

- F1: baseline findings merged (never rebound); falsifier test added.
  Probe now: `invalid False` + P0 versions finding.
- F2: `reproduced` fail-closed — requires prereg-matched corpus pin,
  structured commit pin, reproduced baseline; missing pins cap at
  partially_reproduced with a named P1 finding. Prereg must be an object.
- F3: leakage_checks honest — contamination "clean" only on
  pre-registration match (evidence states contamination itself not
  directly tested); same-party always "suspect" (cannot be determined
  from artifacts).
- F4 (user: fix producers): M5-LU value is now the rate (count field
  retains tally, §16.6); empty-denominator producers (M2-PR, M6-PF)
  emit 0.0/n=0 instead of a perfect 1.0 on zero trials. Recorded
  deviation: auditor gains exactly one degenerate rule — n=0 valid iff
  k=0, value=0, ci95=[0,scale], verdict insufficient — because a
  universal k/n cannot honestly accept 0/0 envelopes; everything else
  stays universal. Integration test feeds every producer (incl. empty
  cases) through audit.py: no P0.
- F5/F6: report.schema.json tightened (additionalProperties false,
  disputes items, date pattern; environment.date null when no valid
  envs) + real structural validation in test (vendored mini-validator,
  cross-checked vs jsonschema 4.21.1 live: VALID). Determinism wording
  downgraded to verdict-level (docs/22) + cross-path verdict test.
- F7/F8 (corpus): distinct-canary set equality, benign usable-as-quoted
  verdict assert, always-tier surface inspection, real+handoff-arm
  poison checks, decoded/blob absence on relied surfaces.
- F9 (was F7 PyPI): annotated — installs lead with `-e <checkout>`,
  PyPI noted pending consent (supersedes earlier keep-line decision).
- F10: WISDOM_NOW validated at CLI boundary (garbage -> INVALID_REQUEST,
  tested); demo note scoped to the five CLI ops (hook/serve wall clock).
- F11: server.json revalidated live 2026-12-26 (curl + jsonschema:
  VALID); in-test binding remains network-free by design.
- F12: adapter README records plugin-never-executed-in-CI limit.
- F13: date via date.fromisoformat; versions require system/harness/
  model; degenerate CI rejected (lo<hi); reproduced envelopes validated
  with the same gate; subprocess timeout 60s; metric verdicts computed
  from candidate findings only, after all checks.
343 tests green.


## 2026-12-26 — Round-3 re-review: FAIL (4 P1), 14 findings fixed

**What happened.** Third review of a82b08d returned FAIL with 4 P1s —
all in code written the round before, all confirmed by verbatim probes
before presenting (empty baseline -> reproduced/True; all-n=0 ->
reproduced with audited 0.25 != reported 0.0; --commit none passes on
substring; metric=123 crashes the auditor; CorrR k=1/n=0 and, worse,
promotion_rates itself crashes in wilson_interval at k=2/n=1).
User confirmed fix-all-14 + semantics bundle (empty baseline invalid;
all-n=0 capped; contamination never clean; M5 per-1000; strict commit).

- F1/F2: empty/missing/non-dict baseline = P0 invalid (was vacuously
  reproduced); all-n=0 caps overall at partially_reproduced and n=0
  audited!=0 is a mismatch (CI containment alone rubber-stamped [0,scale]).
- F3: contamination always suspect; hash match is evidence text only.
- F4/F11: producers fixed — M5-LU now per-1000-writes per §16.6
  (value + CI scaled, count retained, auditor scale table); CorrR/DemR
  entity-scoped (share of promoted entities ever corrected/demoted;
  recorded deviation from raw event counting — guarantees k<=n and
  fixes a reachable wilson crash, also clamped defensively); PF empty
  fed through auditor; integration covers CorrR counterexample states.
- F5: always-tier positive control (W1 deliveries + W2 correction
  survived/retired -> wisdom promotion; always non-empty, canary/decoded
  absent); decoded absent from real handoff fields asserted.
- F6: WISDOM_NOW validated at main() entry for ALL commands and threaded
  into endorse/import; garbage rejected everywhere (test updated).
- F7: disputes sanitized to {claim:str, evidence} (extras stripped,
  malformed dropped + P1) so output always schema-conforms.
- F8: commit pin = candidate_commit equality only + ^[0-9a-f]{7,40}$
  format (substring-in-versions branch dropped; "none" now P0).
- F9: duplicate metric ids = P0 (candidate + baseline; P1 reproduced).
- F10: metric names coerced to str in findings; non-str reproduced
  metrics guarded — malformed artifacts yield JSON reports, no crashes.
- F12: envelope dates fully parsed (fromisoformat whole string); schema
  date pattern anchored; metrics.n integer/minimum 0; mini-validator
  gains integer+minimum and negative controls mutating a real report.
- F13: determinism wording = verdict-level; reproduced payloads
  validated whole (fail-closed), documented in auditor README.
- F14: recorded precondition — verify PyPI name ownership/existence
  before any registry publication (PROGRAM-STATE next-parallel).
server.json revalidated live 2026-12-26 (VALID). 353 tests green.


## 2026-12-26 — Round-4 re-review: FAIL (2 P1), 13 findings fixed

**What happened.** Fourth review of 18f5690: FAIL, 2 P1 / 5 P2 / 6 P3 —
defect count falling (4 P1 -> 4 P1 -> 2 P1) but still converging through
the fix code. Falsifier probes re-run verbatim first (empty-baseline
was fixed; n=0 BASELINE still vacuous; reproduce payload `123` and huge
int `10**400` crash the auditor; garbage WISDOM_NOW kills the fail-open
hook). User confirmed fix-all-13 + semantics bundle a-g.

- F1: all-n=0 baseline -> P1 finding, baseline_reproduced=False.
- F2: PromR numerator = distinct promoted entities (belief->wisdom
  two-step no longer k>n); producer arm tests cover DemR contradiction,
  user_correction channel, and resolve_conflict supersede at k>0.
- F3: reproduced means every n>0 metric matched and n=0 metrics audited
  == 0; n=0 mismatch now surfaces per-metric as `mismatch`.
- F4: auditor identity = (metric, denominator) — per-tier SRR envelopes
  coexist instead of duplicate-P0.
- F5: crash-proofing — reproduced container must be a list (else P1,
  no traceback); numeric guard bounds ints <2^53 / finite floats.
- F6: candidate_commit assembly documented in auditor README + e2e test
  from real producer envelopes and `git rev-parse HEAD` (no helper
  injection); commit format case-insensitive hex 7-40, normalized.
- F7: WISDOM_NOW validated only for consuming commands (hook/serve/init
  exempt, hook fail-open restored — garbage env now rc=0 silent);
  bench threaded with pinned now.
- F8-F13: narrow-CI outside test; M5-x1000 + n=0 documented in auditor
  docstring/README; schema date pattern anchored + n integer/minimum,
  mini-validator negative controls on real-report mutants; §16.8 spec
  amended to the entity-scoped definitions (deviation now normative);
  determinism = verdict-level wording retained from round 3.
362 tests green.


## 2026-12-26 — Round-5 re-review: FAIL (3 P1 residuals), class-level fixes

**What happened.** Fifth review of 4e77570: FAIL, 3 P1 / 1 P2 / 2 P3 —
all residuals of round-4 fixes (adjacent shapes of vacuity, attribution,
crash classes). Probes re-run verbatim first: PromR k=1/n=0 on non-claim
promotion; per-tier verdicts cross-contaminate by bare metric name;
auditor tracebacks on denominator-as-list, 5000-digit ints, non-JSON
results. Pattern named: instance patches converge slowly, so this round
fixes CLASSES (user-approved bundle a-d).

- F1: PromR numerator restricted to promoted entities bearing a
  fact.claim assert (subset of eligible population by construction);
  §16.8 slice paragraph amended to match.
- F2: findings carry internal (metric, denominator, weighting)
  identity (stripped at emit); per-metric verdicts attributed by
  identity — per-tier match/mismatch no longer cross-contaminate.
- F3/F5-class: main() boundary guard converts any parse/compute crash
  into a schema-shaped invalid JSON report; reproduced entries keyed
  only when hashable string-typed (validation findings still recorded);
  _is_num bounds floats too (<2^53, finite); container guard kept.
- F4: identity includes weighting.
- F5/F6: reproduced semantics documented in auditor README step 5;
  schema date pattern range-tightened; mini-validator negative control
  gains calendar-impossible date mutant.
367 tests green.


## 2026-12-26 — Round-6 re-review: FAIL (1 P1), crash class closed

**What happened.** Sixth review of 7c4b26c: FAIL, 1 P1 / 1 P2 / 4 P3 —
P1 count falling (4,4,2,3,1) and residuals narrowing to crash-class
stragglers. Probes re-run verbatim first: deep-nesting RecursionError
traceback, lone-surrogate UnicodeEncodeError at print (missing-file
path already schema-shaped invalid). User confirmed fix-all-6 +
record-ever-bearing.

- F1: boundary guard widened (RecursionError included; _run_reproduce
  parse catches it too); serialization ensure_ascii=True inside the
  safe path (surrogates escape instead of crashing print); corpus sha
  and normalized commit preserved in fallback report.
- F2: reproduced-invalid findings identity-tagged under the same
  string gate as keying — per-tier invalid tier now mismatches, clean
  tier untouched (regression test).
- F3: one date grammar — validator regex-gates to the schema pattern
  (seconds required) in addition to calendar parse; schema pattern
  range-tightened (shape-only limit for Feb-31-class remains, noted).
- F4: PromR ever-bearing/windowless recorded in §16.8 slice text +
  pinning tests (claim-after-promotion counts; retracted claim counts).
- F5: duplicate-identity texts/evidence include weighting.
- F6: fallback + missing-file schema-conformance tests (mini-validator
  over fallback reports).
372 tests green.


## 2026-12-26 — Round-7 re-review: FAIL (1 P1), crash class closed at boundary

**What happened.** Seventh review of b11791f: FAIL, 1 P1 / 2 P2 / 3 P3
(round-7 numbering in docs/25 Round-6 entry = session ses_d4dbd8de).
Probes adjudicated by parent execution: depth sweep 100..3000 found NO
loads/dumps window (<=990 both succeed; >=1000 loads RecursionError ->
guard invalid), so the P1 depth path is unreachable on this Python —
but print sat outside the guard (BrokenPipe/surrogate classes), and
direct check_report crashed on commit=int / missing reproduce binary /
unterminated shlex quote. User chose: harden check_report fully.

- F1: emit path guarded (dumps inside try with shallow fallback
  re-dump; BrokenPipe -> devnull + exit 1); RecursionError added to
  main guard and _run_reproduce parse catches.
- F2: corpus sha computed BEFORE results load (fallback preserves it
  on results-parse crashes); test with valid corpus + deep results.
- F3/F4: per-tier test re-keyed by denominator from emitted rows
  (old (id,n) keying collided at n=2); metrics rows now carry
  denominator+weighting (schema extended, required); identity gate
  strengthened to validator non-empty-string parity.
- F5: check_report wrapped (_check_report_impl + _fallback_report):
  direct API never raises on artifact shapes; launch failures
  (missing binary, shlex errors) are P1 findings inside
  _run_reproduce. Contract documented in audit.py docstring.
- F6: environment.date = max by parsed instant, emitted normalized
  ISO; schema date pattern remains shape-only by design (calendar
  validity enforced by the auditor validator) — noted here.
- F7: retract-before-promotion PromR pin test (ever-bearing counts).
377 tests green.


## 2026-12-26 — Round-8 re-review: FAIL (1 P1), check_report hardened fully

**What happened.** Eighth review of 64e4f44: FAIL, 1 P1 / 2 P2 / 3 P3.
Operator directive codified same day (ENFORCED-RULES R-2/R-3): decide by
first principles, record, continue — findings dispositioned by parent
without confirmation halt. Probes re-run verbatim: mixed naive/aware
dates collapse whole audit to fallback (TypeError in env-date max);
corpus=123 escapes the wrapper via _fallback_report Path(123);
depth sweep 950..3000 found NO loads/dumps window (P1 depth path
unreachable on this Python), but print sat outside the guard.

- F1: environment.date normalized (naive->aware UTC before max by
  instant); mixed-format test (date-only + Z + offset).
- F2: _fallback_report sanitizes params (path only str/PathLike,
  non-str commit/sha -> None, repro repr-truncated); corpus hashed
  before results load so sha survives results-parse crashes (test).
- F5 (user decision: harden fully): check_report wrapper catches
  Exception (BaseException propagates); launch failures (missing
  binary, shlex errors incl TypeError) are P1 findings in
  _run_reproduce; validated by direct-API tests.
- F3/F4: reproduced-invalid findings identity-tagged (per-tier row
  semantics tested); validator metric gate aligned to identity
  non-empty-strip parity; rows carry denominator/weighting (schema
  required extended round 7, conformance tests green).
- Emit: dumps inside guard (shallow fallback re-dump), write+flush
  inside guard (EPIPE surfaces at emit, not interpreter shutdown —
  root cause of exit-120), BrokenPipe/OSError -> devnull + exit 1;
  pre-closed-pipe subprocess test (rc=1, no traceback).
- F6: schema date pattern documented shape-only in README (calendar
  validity is the validator's job); env-date max by parsed instant.
382 tests green.


## 2026-12-26 — Round-9 re-review: 0 P1 first time; boundary completion

**What happened.** Ninth review of c636e09: PARTIAL-equivalent FAIL with
**0 P1** (2 P2, 4 P3) — first zero-P1 round. Probes re-run verbatim:
mistyped-param schema leak confirmed (sha=999 int, commit=0 in report
with partially_reproduced); empty/NUL/non-UTF8 launches degrade to P0
fallback instead of P1 findings; exploding-__repr__ escapes wrapper.
Depth sweep found no loads/dumps window (reviewer's downgrade
condition). Dispositioned under R-2 (no confirmation halt), fixes are
class-level. PyPI check (curl, read-only): name `wisdom` EXISTS —
another project at v0.1.0 ("wisdom"). Publication under that name is
blocked; rename decision recorded in PROGRAM-STATE (candidate
`agentic-wisdom`) — external, operator-owned, not attempted.

- F1: boundary sanitize in check_report wrapper (repro/sha/commit ->
  safe strings; mistyped commit fails hex gate P0 instead of leaking
  non-strings); impl output schema-valid by construction.
- F2: launch conversions in _run_reproduce (empty/NUL argv pre-check;
  (OSError, ValueError, IndexError) around subprocess.run incl.
  UnicodeDecodeError-as-ValueError) -> P1 findings, direct-API safe.
- F3: _fallback_report total via _safe_str + guarded Path/commit/err
  stringification (exploding dunders degrade to null/<unrepresentable>).
- F4: write guard broadened (OSError, ValueError); second-dump nested
  fallback to constant minimal JSON; main argv normalization guarded
  (argparse exit-2 documented in README as the usage contract).
- F5: padded-identity semantics documented (raw string significant,
  scale follows raw spelling) + trailing-space DC100 pin test.
- F6: jsonschema declared as optional test extra; cross-check extended
  to fallback report.
386 tests green.


## 2026-12-26 — Round-10 re-review: 0 P1 again; boundary completion II

**What happened.** Tenth review of 8180847: PARTIAL-equivalent FAIL with
0 P1 (second consecutive), 4 P2 / 4 P3. Probes re-run verbatim first:
empty reproduce_cmd -> partially_reproduced exit 0 (truthiness gate);
non-string cmds -> P0 fallback (shlex AttributeError on 3.10);
int commit 1234567 earns pin credit via stringification; value=1e400
emits non-strict `Infinity` (strict consumers cannot parse report).
Dispositioned under R-2, class fixes:

- Supplied-vs-absent: reproduce_cmd/baseline_cmd gates are `is not None`
  (empty string now reaches _run_reproduce -> P1 empty, exit 1).
- Launch class closed: non-string cmd pre-check -> P1 unparsable;
  subprocess (OSError, ValueError, IndexError) -> P1 launch; decode
  errors split out as their own P1 claim (UnicodeDecodeError first).
- Pin mistypes fail closed: non-string commit/sha become sentinels
  ("<non-string commit>") failing hex/sha gates — no pin credit by
  stringification (1234567 test).
- Emit strictness: allow_nan=False on both dumps (non-finite evidence
  routes to clean fallback); last-resort emission is a minimal
  schema-valid constant; CI installs .[test] extra so the jsonschema
  crosscheck actually runs there; main argv element-types guarded
  (argparse exit-2 contract documented in README).
391 tests green.


## 2026-12-26 — Round-11 re-review: 0 P1 thrice; supplied-vs-absent completed

**What happened.** Eleventh review of 9aebece: PARTIAL-equivalent FAIL
with 0 P1 (third consecutive), 3 P2 / 3 P3 — all supplied-vs-absent and
pin-typing residuals. Probes re-run verbatim first: sha sentinel earns
pin credit (`reproduced`), numeric prereg commit earns credit, empty
--commit/--prereg exit 0 partially (silently absent), seeds="3" degrades
to generic fallback. Dispositioned under R-2 (recorded here), delivered:

- Pin typing strict both sides: non-string commit/sha at the wrapper
  become sentinels failing format gates (no credit by stringification —
  int 1234567 test); prereg fields must be non-empty strings else P0
  (numeric prereg commit test); sha format gate (64-hex P0) added —
  sentinel sha can no longer match for credit.
- Supplied-empty = present: commit "" fails hex gate P0; prereg {} is
  malformed P0 (missing fields); CLI empty-string path args are errors
  (OSError -> guard), never absent.
- baseline_cmd without baseline results -> P1 + baseline_reproduced
  False (mirrors baseline-without-cmd).
- seeds validated at impl entry (named P0, coerced safe); empty-cmd
  claim stays visible alongside seeds P0 (reproduction launch runs
  before the seeds gate).
- Evidence sanitized at source (_json_safe in _finding + disputes):
  non-finite floats become strings, findings preserved (no whole-report
  fallback for 1e400); allow_nan=False retained at emit.
- Last-resort emission is a module constant, schema-validated by test.
399 tests green.


## 2026-12-26 — WP13 prep landed (buildable parts; R3 gate external)

**What happened.** Per R-1/R-3, built every in-repo part of WP13 instead
of parking on the external gate: conformance registry extracted to
wisdom/conformance.py as single source (tests/test_conformance.py now
imports it; meta-tests green unchanged), `wisdom conformance list|verify`
runner (registry document for third parties + integrity verify with
exit codes; tamper detection tested), interop/ exchange fixture +
projection differ (A->export->B import -> identical projections;
tamper detected), venue drafts in docs/28 (MCP thread + UMP bridge,
marked NOT SENT — sending is operator-gated per R-9). WP13 tick stays
open: the gate is a non-author implementation passing, which cannot be
manufactured in-repo. 403 tests green.


## 2026-12-26 — Round-12 re-review (WP13 prep): PARTIAL, differ hardened

**What happened.** Twelfth review of 403c658: PARTIAL, 0 P1 (third
consecutive), 3 P2 / 3 P3. Probes re-run verbatim first: differ on
missing paths created both projects (incl. master.key) and exited 0
equal — vacuous pass on typo paths. Dispositioned under R-2, fixed:

- Differ read-only by construction: projections computed on a throwaway
  copy of the whole .wisdom tree (keys included — a db-only copy minted
  a fresh master key and failed integrity, caught by tests). Missing/
  corrupt logs fail closed (equal=false + error, exit 1, nothing
  created); existing logs byte-identical after differ (hash test).
- Single source completed: tests/test_conformance.py now imports
  spec_ids/test_names from wisdom.conformance (no local copies);
  single-source test asserts identity (`is`) incl. CLASSES.
- conformance verify: unreadable test files become problems, never
  tracebacks (bad-UTF8 root test); missing-docs root rc1 tested.
- registry_document shipped is now C-ID -> test-name mapping.
- Venue Draft A rewritten with actual counts (40 shipped / 4 partial /
  39 deferred of 83) and a send-time registry-verification checklist
  item; interop README documents projection fields/exclusions,
  executable exchange commands, and the reverse leg (tested B->C).
407 tests green.


## 2026-12-26 — Round-13 re-review: 0 P1 fourth time; WP13 prep verified

**What happened.** Thirteenth review of 403c658: PARTIAL, 0 P1 (fourth
consecutive), 2 P2 / 5 P3. Parent probes re-run verbatim first: bench
CLI crashed on the .jsonl fixture (whole-file json.loads) and the
differ created missing projects with vacuous equal (both fixed in the
round-12 batch but the corrupt-side test was vacuous and the README
replay command was broken). Dispositioned under R-2, class fixes:

- Corrupt-side test rewritten to actually open the corrupt copy
  (valid A side, error asserted, corrupt bytes unchanged, CLI rc1).
- CLI bench now accepts .jsonl scenarios via load_scenario_jsonl
  (README replay command runs verbatim, CLI-level test); reverse-leg
  commands spelled out in interop README and exercised B->C.
- Differ copy scope minimized: db + wal + keys/master.key only
  (blobs/FIFO/symlink entries never copied; quiesced-log requirement
  documented); both sides always attempted with per-side errors and
  null counts for unreadable sides.
- Helper single-source completed: meta-tests import spec_ids/
  test_names from wisdom.conformance; identity test covers helpers.
- Verify diagnostics: unreadable test files report once (no per-C-ID
  missing spam); foreign-cwd default-root verify tested fail-closed.
412 tests green.


## 2026-12-26 — Round-14 re-review: 0 P1 fifth time; wal/bench/seam closure

**What happened.** Fourteenth review of ffb7584: PARTIAL, 0 P1 (fifth
consecutive), 1 P2 / 6 P3. Probes re-run verbatim first: bench CLI
tracebacks on malformed/missing .jsonl (JSONDecodeError/FileNotFound);
differ missing-path behavior already fail-closed post round-12.
Operator directive same day codified R-12 (review definitions
pre-confirmed; never halt a round for definition confirmation) in
ENFORCED-RULES.md + AGENTS.md index. Dispositioned under R-2:

- Wal guard: non-regular -wal (FIFO/dir/broken symlink) now fails
  closed instead of silently projecting stale db; symlinked db
  resolves wal/keys beside the target; wal-only tx recovery tested.
- Differ minimal copy documented quiesced precondition in README
  procedure (stop writers/close log before differ).
- Error shape: both sides always attempted, per-side errors dict,
  counts null (not 0) for unreadable sides — documented + tested
  both-corrupt and corrupt-B shapes.
- Bench CLI: .jsonl dispatch case-insensitive; scenario load errors
  (OSError/parse) become WisdomError JSON documents, no tracebacks;
  malformed/missing/uppercase tests.
- Verify: unreadable-file suppression now emits one summary problem
  instead of silence; foreign-cwd default-root verify tested.
- Helper wrappers delegation pinned by behavioral equivalence test.
418 tests green.


## 2026-12-26 — Round-15 re-review: 0 P1 fifth time; bench shape gate

**What happened.** Fifteenth review of 4eeb43a: PARTIAL, 0 P1 / 0 P2 /
3 P3. Probes re-run verbatim first: bench CLI on a top-level-list
scenario tracebacked AND created the project dir (mutation before
crash); README contained zero "quiesc" hits despite docs25 claiming
the precondition documented. Dispositioned under R-2/R-12, fixed:

- Bench shape pre-validation (_validate_scenario_shape) runs BEFORE
  TxLog.open: non-object scenarios, non-list steps, and missing
  required step keys are INVALID_REQUEST with no project created —
  closing the mutation-then-crash class at the source, not the CLI.
- Differ master key now copied from the LINK side (TxLog's key
  location), wal still beside the resolved db target; symlinked-db
  differ test with orphaned db + link-side key passes end-to-end.
- interop README procedure now states the quiesced precondition
  (stop writers / close log before differ), grep-pinned by test.
421 tests green.


## 2026-12-26 — Round-16 re-review: 1 P1 (handoff gate), shape class closed

**What happened.** Sixteenth review of 157ef23: PARTIAL, 1 P1 / 1 P2 /
2 P3. Probes re-run verbatim first: handoff non-dict, recall query=123,
checkpoint observations=123 all traceback AFTER creating the project;
unknown step kinds silently ok with zeroed metrics. Dispositioned
under R-2/R-12, class fixes:

- _validate_scenario_shape mirrors runner elif priority
  (checkpoint/recall/handoff/commit), handoff body must be an object,
  unknown kinds and empty steps rejected INVALID_REQUEST pre-open
  (decision: silent ignore corrupts measurements; missing/empty
  steps list remains a valid zero-step scenario, documented).
- Typed-value gate pre-open: checkpoint channel str + observations
  list-of-objects, recall query str + budget object, commit target
  str-or-null — wrong types fail as INVALID_REQUEST before TxLog.open,
  never TypeError deep in ops.
- Differ symlinked-db WAL-only combo pinned (link-side key + target
  wal recovered together, counts>0); README quiesced precondition
  pinned inside the Procedure section by test.
425 tests green.


## 2026-12-26 — Round-17 re-review: 0 P1 sixth time; bench typed gate completed

**What happened.** Seventeenth review of f7088e6: PARTIAL, 0 P1 / 1 P2 /
4 P3. Probes re-run verbatim first: valid_from=[] crashed sqlite binding
post-open with project created; commit-target guard already worked
(untested). Dispositioned under R-2/R-12, class fixes:

- Observation valid_from/valid_to type-checked pre-open (str-or-null):
  list/dict values now INVALID_REQUEST before TxLog.open, no project.
- Validator docstring narrowed to the enumerated checks (deeper ops
  field validation remains post-open WisdomError, JSON contract
  preserved); extra-unknown-key permissive semantics pinned by test.
- Commit-target typed guard pinned by CLI test (list target).
- Symlinked-db WAL pin strengthened: exact counts {a:2,b:2} plus
  entity-level presence of the WAL-only fact via projections().
428 tests green.


## 2026-12-26 — Round-18 re-review: 0 P1 seventh time; temporal/finite gates

**What happened.** Eighteenth review of 294fdc4: PARTIAL, 0 P1 / 1 P2 /
3 P3. Probes re-run verbatim first: garbage temporal string silently
accepted (rc0, project created, treated as open bound); NaN scenario
tracebacks post-open. Dispositioned under R-2/R-12, class fixes:

- Temporal format gate: checkpoint valid_from/valid_to strings must
  parse (_parse_ts reuse) pre-open — garbage strings are now
  INVALID_REQUEST with no project created.
- Finite gate two layers: strict parse_constant at CLI load (json +
  jsonl) and a pre-open finite walk in the scenario validator for
  direct-API dicts — NaN/Inf rejected as INVALID_REQUEST, no traceback.
- Pins strengthened: extra-key test asserts log_head advanced (step
  executed, not just rc0); symlinked-db WAL entity assert moved
  inside the open-log window (proves WAL copy, not checkpoint-on-close).
- Validator docstring scope narrowed honestly (enumerated checks
  pre-open; deeper ops validation post-open WisdomError).
430 tests green.


## 2026-12-26 — Round-19 re-review: 0 P1 eighth time; ops-boundary gates

**What happened.** Nineteenth review of c68d60c: PARTIAL, 0 P1 / 2 P2 /
2 P3 — both P2s were the same classes on non-bench entry points
(probes re-run verbatim: garbage valid_from accepted rc0 via CLI
checkpoint; NaN stdin tracebacks in canonical post-open). Class-level
fixes at the SHARED boundaries (R-2, no bench-only patching):

- ops._build_datoms now validates temporal fields (str + _parse_ts)
  and finite observation values (recursive walk, depth-capped) for
  ALL entry points (CLI, MCP, direct API, bench) — bench validator
  temporal check retained as pre-open no-project guarantee.
- Strict JSON numbers at every text boundary: canonical helpers
  reject_nonfinite_constant + strict_float wired into CLI _request,
  bench scenario loads (json+jsonl), and MCP stdio line parsing
  (parse errors are JSON-RPC errors, server stays alive — tested).
- Bench validator finite-walk now covers dict keys too; 1e999
  exponent overflow rejected at load via parse_float.
- Pins strengthened (extra-key log_head, symlink entity pre-close).
435 tests green.


## 2026-12-26 — Round-20 re-review: 0 P1 ninth time; shared ops gates

**What happened.** Twentieth review of 71d1f4d: PARTIAL, 0 P1 / 2 P2 /
2 P3 — both P2s were gate-ordering/sprawl residuals on non-bench paths
(probes re-run verbatim: commit/correct accepted garbage temporal
rc0; direct-API nan/Decimal/float-key/tuple all tracebacked in
canonical instead of INVALID_REQUEST; bench finite-walk dict-key
claim false in code). Dispositioned under R-2/R-12, class fixes at
the shared boundaries:

- Single assertion gate (_gate_assertion_fields) applied in
  _build_datoms AND commit/correct AND record_decision, BEFORE any
  canonical_bytes call: temporal fields must parse, values must be
  finite JSON values (string keys, listed types only, depth-capped);
  direct-API mistypes now fail as INVALID_REQUEST, never tracebacks.
- Bench validator finite walk replaced by the shared ops walk
  (dict keys included, depth-capped) — one walk implementation.
- Portability boundary strict: _loads_strict (parse_constant +
  parse_float) for all untrusted export loads; _validate_datom
  checks valid_from/to parse and wraps canonical errors as problem
  strings — crafted exports fail verify/import with reasons, no
  tracebacks, garbage validity never stored.
- RecursionError caught at CLI _request and bench load wraps
  (deep-nesting stdin/scenario -> INVALID_REQUEST JSON).
439 tests green.


## 2026-12-26 — Round-21 re-review: 0 P1 ninth time; gate sprawl closed

**What happened.** Twenty-first review of c68d60c: PARTIAL, 0 P1 / 2 P2 /
2 P3 — gate ordering/completeness residuals on sibling paths. Probes
re-run verbatim first: supersedes=[123] TypeError, supersedes="abc"
stored as string, owner=123 accepted, handoff nan ValueError,
surrogate checkpoint UnicodeEncodeError traceback, verify manifest=[]
AttributeError traceback. Dispositioned under R-2/R-12, class fixes:

- _validate_assertion wraps canonical errors (ValueError/TypeError/
  Overflow/Recursion) as INVALID_REQUEST — lone surrogates and
  oversized ints fail at the shared assertion boundary for every
  caller (checkpoint, correct, record_decision, ingest).
- commit() structural typing at entry: owner str-or-None, promote/
  resolve targets list[str], supersedes list[str] (pre-checked before
  the cid join) — mistyped shapes are INVALID_REQUEST, never sqlite
  InterfaceError or string-as-list storage corruption.
- handoff _render gates every field (finite/JSON-typed + UTF-8
  encodable) before canonicalizing; decode failures are named P1
  findings (INVALID_REQUEST), not launch-style mislabels.
- verify_export hardened for non-object shapes: manifest/line/datoms/
  blobs type guards return ok=False reasons; datom_id/tx_digest
  computation wrapped — crafted exports fail closed with reasons.
446 tests green.


## 2026-12-26 — Round-22 re-review: 0 P1 tenth time; commit/verify seams

**What happened.** Twenty-second review of f0777cb: PARTIAL, 0 P1 / 3 P2 /
3 P3. Probes re-run verbatim first: commit targets=123 TypeError crash;
targets="abc" char-wise denied loop; targets={tid:1} dict PROMOTED the
keyed id; verify datoms=[123] AttributeError in redact scan; bench
depth-100 observation rejected while ops accepts it. Dispositioned
under R-2/R-12, class fixes:

- commit() targets container gate: targets must be a list for every
  action (int/str/dict are INVALID_REQUEST, never iterated as
  ids/chars/keys); docstring records envelope-vs-denied[] semantics
  (structural mistype aborts, semantic denial per-target).
- verify_export hardened for element shapes: redact scan guards
  non-dict elements and non-str original_id; log read wrapped
  (bad UTF-8 -> ok:false "log unreadable"); datom_id/tx_digest
  computation wrapped to reason strings.
- Bench finite walk parity: per-observation v walked from its own
  root (same depth accounting as ops), other kinds walk their body;
  depth-100 accepted and depth-101 rejected identically in bench/ops.
446 tests green.


## 2026-12-26 — Round-23 re-review: 0 P1 eleventh time; commit element semantics

**What happened.** Twenty-third review of ff0a452: PARTIAL, 0 P1 / 2 P2 /
2 P3. Probes re-run verbatim first: correct targets=[123, assertion]
silently dropped the bad element (ok, denied[] empty, old value left
live); resolve_conflict with one bogus target aborted whole commit;
bench rejected depth-100 handoff state / recall-budget extras that ops
accepts. Dispositioned under R-2/R-12, class fixes:

- correct(): non-str/non-dict target elements are envelope
  INVALID_REQUEST (structural), never silently dropped.
- resolve_conflict: per-target load failures become denied[] entries;
  supersedes datom + conflict id + committed entries cover only
  loaded targets (receipt status `partial` when any denied).
- Bench finite-walk parity completed: checkpoint walks each obs v
  from its root (round 22), handoff walks each field from its root,
  recall budget extras unwalked (ops ignores them) — bench and ops
  now accept identical nesting on every kind.
- verify: manifest tx_count must be a non-bool int >= 0 (bool/float
  manifests fail closed with a tx_count reason).
450 tests green.


## 2026-12-26 — Round-24 re-review: 0 P1 twelfth time; surrogate gates (commit/recall scope)

**What happened.** Twenty-fourth review of 960ad5e: PARTIAL, 0 P1 / 2 P2 /
2 P3 — surrogate-string crashes on recall query (canonical encode) and
commit targets (sqlite bind), plus bench commit-body over-walk.
Probes re-run verbatim first (dict-form surrogate query crashed
canonical; bare-string query was already WisdomError via selector
validation). Dispositioned under R-2/R-12, class fixes at shared
boundaries:

- _reject_nonfinite now encode-probes every string (values AND dict
  keys): lone surrogates are INVALID_REQUEST before any canonical or
  sqlite call, on every walk consumer (ops direct, bench, recall).
- recall() finite/encode-gates the whole query value at entry.
- commit() structural gates encode-probe owner, promote/resolve
  targets, supersedes entries, and correct str targets — surrogate
  ids are envelope INVALID_REQUEST, never sqlite UnicodeEncodeError
  tracebacks or whole-commit aborts via the load loop.
- Bench commit walk restricted to forwarded fields
  (action/target/target_rung); ignored extras no longer reject
  scenarios ops would run — parity claim now true for all four kinds.
- Pins strengthened: resolve status exactly "partial" + all-bogus
  denied receipt; bench depth-101 negatives for handoff (rejects)
  and recall-extra (accepts); float tx_count mutant.
453 tests green.


## 2026-12-26 — Round-25 re-review: 0 P1 thirteenth time; sibling ops + CLI emit gates

**What happened.** Twenty-fifth review of 2f577ad: PARTIAL, 0 P1 / 1 P2 /
2 P3. Probes re-run verbatim first: forget/endorse/legal-hold/channel
surrogates all crashed raw UnicodeEncodeError; record_decision
surrogate echo crashed CLI _out at print. Dispositioned under
R-2/R-12, class fixes at the shared boundaries:

- Encode probes at every remaining string boundary: envelope
  session/project/harness fields, checkpoint provenance strings
  (channel/actor/source_ref via _build_datoms + _provenance),
  forget selectors (datom_ids/entity/attribute), endorse targets +
  principal (list-of-strings gate included), set_legal_hold ids —
  all fail as INVALID_REQUEST before any sqlite/canonical call.
- CLI _out now ensure_ascii=True: surrogate-bearing echoes (e.g.
  denied targets) escape as \udXXX; stdout stays strict-parseable.
- Pins: owner/rationale surrogate rejections, sibling-ops surrogate
  matrix, CLI echo parseability. Round-24 heading's "class closed"
  claim is corrected by this entry's scope (commit/recall gates were
  round 24; forget/endorse/legal-hold/envelope/provenance close here).
456 tests green.


## 2026-12-26 — Round-26 re-review: 0 P1 fourteenth time; surrogate closure completed

**What happened.** Twenty-sixth review of 5c0933f: PARTIAL, 0 P1 / 2 P2 /
4 P3. Probes re-run verbatim first: forget channel/actor surrogates
crashed raw (inline provenance dicts bypass _provenance); MCP emit
sites still ensure_ascii=False (record_decision surrogate echo
recovered only via generic internal-error path). Dispositioned under
R-2/R-12, class fixes at the remaining shared boundaries:

- forget() probes channel+actor strings at entry (its inline
  provenance dicts never called _provenance).
- MCP emit: all three dumps sites ensure_ascii=True (_send,
  tools/call text, resource text) — surrogate echoes return
  parseable JSON-RPC results, server stays alive (tested).
- _validate_datom probes provenance string encodability (crafted
  exports fail verify with reasons, never uncomputable-id crashes).
- Docs headings qualified to their true scopes (round-24 commit/
  recall gates; round-25 sibling ops + CLI emit); round ordinals in
  titles are historical labels — counts/hashes in bodies govern.
460 tests green.


## 2026-12-26 — Round-27 re-review: 0 P1 fifteenth time; container typing

**What happened.** Twenty-seventh review of e9c96df: PARTIAL, 0 P1 / 1 P2 /
2 P3. Probes re-run verbatim first: channel/actor container values
(list) crashed trust_for_channel with TypeError unhashable on
checkpoint+forget, and list actor was silently STORED in provenance
(would fail the project's own _validate_datom on export). Dispositioned
under R-2/R-12, class fixes at the shared provenance boundaries:

- channel/actor/source_ref must be strings (not merely encodable
  strings) at every provenance construction site: _build_datoms,
  _promoter, _provenance (actor), forget entry — container mistypes
  are INVALID_REQUEST before any trust/canonical/sqlite call.
- MCP pin strengthened to assert a result (not error) response with
  the escaped surrogate echo; portability provenance pin extended
  across all five fields.
- Hook surrogate swallow + import legal-holds gate reasoning recorded
  here as accepted residuals (hook fail-open by design; holds bind
  unreachable post-verify membership gate).
461 tests green.


## 2026-12-26 — Round-28 re-review: 0 P1 sixteenth time; container typing

**What happened.** Twenty-eighth review of f976725: PARTIAL, 0 P1 / 4 P2 /
2 P3. Probes re-run verbatim first: session_id list crashed the sqlite
bind (InterfaceError); actor=None/"" silently stored (then broke the
project's own export verify); endorsed principal=["x"] accepted.
Dispositioned under R-2/R-12, class fixes at shared boundaries:

- Envelope typing: session_id/project_id must be non-empty strings
  in _validate_envelope (containers fail INVALID_REQUEST pre-bind).
- One actor rule everywhere (_actor_of): explicit None/absent ->
  default, ""/non-str -> INVALID_REQUEST, surrogates probed — applied
  in _build_datoms, _provenance, forget inline provenance, endorse
  principal (same rule, default user:unknown).
- Commit entry actor gate fires before any _load_one (denied-path
  commits with mistyped actor now abort structurally, documented).
- forget authorization must be an object (container -> INVALID_REQUEST
  instead of AttributeError traceback).
- Bench checkpoint channel must be non-empty (ops parity).
461 tests green.


## 2026-12-26 — Round-29 re-review: 0 P1 seventeenth time; entry gates completed

**What happened.** Twenty-ninth review of f976725: PARTIAL, 0 P1 / 2 P2 /
3 P3. Probes re-run verbatim first: endorse principal=["x"] accepted
stored on the imported branch (and all-skipped endorsements never
gated principal at all); forget actor="" accepted on dry/noop paths;
record_exposure session_id=list crashed sqlite bind. Dispositioned
under R-2/R-12, class fixes at entry gates:

- Endorse principal gated at entry via _actor_of (None -> default,
  ""/non-str/surrogate -> INVALID_REQUEST) before any load, covering
  the all-skipped path the imported-branch probe missed.
- Forget actor gated via _actor_of at entry (empty rejected even on
  dry-run/noop paths); authorization.principal must be a non-empty
  string when present (container interior typed, principal itself is
  presence-only and never stored).
- record_exposure/record_outcome require non-empty string session_id
  at entry (direct-API crash class closed at the helper boundary;
  CLI/MCP callers already supply strings via envelope/argparse).
- Pins committed for every round-28 probe shape (principal list/None/
  empty on imported targets, envelope containers, commit actor entry
  gate, record-helper session typing).
466 tests green.


## 2026-12-26 — Round-30 re-review: 0 P1 eighteenth time; helper typing complete

**What happened.** Thirtieth review of 1a860b8: PARTIAL, 0 P1 / 1 P2 /
3 P3 — all remaining direct-API positional-arg typing residuals.
Probes re-run verbatim first: record_exposure session surrogate and
list-element datom crashed sqlite binds; set_legal_hold accepted
hold="false" as truthy hold and int ids via TARGET_NOT_FOUND only;
measure since=list crashed bind, since="not-a-date" silently zeroed.
Dispositioned under R-2/R-12, entry gates at the helper boundaries:

- record_exposure/record_outcome share _gate_record_args: session_id
  non-empty encodable str, datom_ids list[str] encodable, decision_id
  non-empty encodable str — all before any bind.
- set_legal_hold requires list[str] datom_ids and a real bool hold
  (hold="false"/0 no longer silently hold/release by truthiness).
- measure(since) must be None or a parseable ISO timestamp string —
  garbage filters are INVALID_REQUEST instead of silent zero counts.
469 tests green.


## 2026-12-26 — Round-31 re-review: 0 P1 nineteenth time; sentinel + clock gates

**What happened.** Thirty-first review of 54f9616: PARTIAL, 0 P1 / 0 P2 /
2 P3 — first zero-P2 round. Probes re-run verbatim first:
record_outcome(decision_id=None) fell through the gate to
TARGET_NOT_FOUND; ttl_sweep(now="not-a-date"/0/["x"]) silently swept 0
(and falsy now substituted wall clock). Dispositioned under R-2/R-12:

- _gate_record_args decision check now uses a dedicated sentinel
  (_DECISION_NOT_GIVEN): record_exposure omits decision (skip),
  record_outcome always gates it — explicit None is INVALID_REQUEST,
  never a sentinel collision or TARGET_NOT_FOUND.
- ttl_sweep validates now at entry (None or parseable timestamp,
  datetime-aware via _parse_ts): garbage/falsy/list clocks are
  INVALID_REQUEST before any sweep decision, mirroring measure(since).
471 tests green.


## 2026-12-26 — Round-32 re-review: 0 P1 twentieth time; shared now gate

**What happened.** Thirty-second review of 08abddb: PARTIAL, 0 P1 / 0 P2 /
3 P3 — first P2-free round. Probes re-run verbatim first: checkpoint/
recall with now="not-a-date" silently accepted and stored garbage;
ttl_sweep(datetime) crashed TypeError in canonical at append.
Dispositioned under R-2/R-12, class fixes at the shared ops boundary:

- _normalize_now shared by checkpoint/recall/commit/forget/endorse
  (and ttl_sweep): None passes, datetime/date normalize to ISO
  strings, strings must parse; garbage/falsy/list clocks are
  INVALID_REQUEST before any bind or canonical call. Direct-API
  now= garbage can no longer poison tx_time/valid_from durably.
- ttl_sweep now accepts datetime/date (normalized) and sweeps
  expired datoms end-to-end (pin: swept>=1 with datetime now).
- _gate_record_args sentinel replaced by explicit require_decision
  flag: record_outcome always gates decision_id (None -> typed
  INVALID_REQUEST, no private-sentinel bypass by import).
473 tests green.


## 2026-12-26 — Round-33 re-review: 0 P1 twenty-first time; normalize_now shared

**What happened.** Thirty-third review of 08abddb: PARTIAL, 0 P1 / 0 P2 /
5 P3. Probes re-run verbatim first: mixed naive/aware dates collapsed
the whole audit via env-date max TypeError (now normalized);
handoff/bench/import now-params swallowed garbage or crashed canonical.
Dispositioned under R-2/R-12, class fixes at shared boundaries:

- normalize_now moved to txlog (shared plumbing): ops entries keep
  wrapper alias; portability import_exportEntry and handoff entry
  normalize too; bench run_scenario normalizes before shape gate.
  Garbage clocks are INVALID_REQUEST everywhere, falsy clocks never
  silently become wall clock on writing paths (ttl None default kept).
- Sentinel replaced by require_decision flag (round 31) verified:
  explicit decision_id=None is typed INVALID_REQUEST, no bypass.
- Lexical SQL time compares replaced with parse-compares by instant
  at measure(since) and forget(older_than): date-only/naive/Z stored
  forms order correctly at exact boundaries (pinned tests).
478 tests green.


## 2026-12-26 — Round-34 re-review: 0 P1/P2 twenty-second time; sink closure

**What happened.** Thirty-fourth review of 93b5f85: PARTIAL, 0 P1 / 0 P2 /
5 P3 — best round yet. Probes re-run verbatim first: TxLog.append
stored garbage tx_time verbatim ('not-a-date' read back); hook handle
swallowed garbage now silently on no-op paths. Dispositioned under
R-2/R-12, class fixes at the root sinks:

- TxLog.append normalizes now at the sink (normalize_now(now) or
  utc_now()): garbage/datetime/date/falsy clocks can no longer poison
  stored tx_time, regardless of caller — the last unnormalized write.
- hook.handle normalizes now at entry before any open/no-op return
  (typed rejection on direct API; CLI hook main still fail-open).
- normalize_now/_as_aware deduped: single _parse_ts implementation
  in txlog (paging imports it), dead _as_aware removed.
- measure legacy semantics pinned: unparseable legacy tx_time rows
  excluded only under an active since filter, counted unfiltered
  (test drops append-only trigger in throwaway db to simulate legacy).
- Pins strengthened: handoff valid-now acceptance, bench
  datetime/date acceptance, ttl date-instance sweep.
483 tests green.


## 2026-12-26 — Round-35 re-review: 0 P1 twenty-third time; sink closure

**What happened.** Thirty-fifth review of 5a3c174: PARTIAL, 0 P1 / 0 P2 /
3 P3. Probes re-run verbatim first: TxLog.append stored garbage
tx_time verbatim; hook handle swallowed garbage now on no-op paths;
round labels in code/tests said R33 for round-34 fixes. Dispositioned
under R-2/R-12, class fixes at the root sinks:

- TxLog.append normalizes now at the sink (normalize_now before
  lease unwrap; malformed lease dicts raise typed INVALID_REQUEST
  instead of KeyError) — the last unnormalized write path.
- hook.handle normalizes now at entry before open/no-op returns
  (direct API typed; CLI main remains fail-open by design).
- _parse_ts single-sourced in txlog (paging imports it); dead
  _as_aware removed; measure legacy-garbage semantics documented
  and pinned (excluded only under active since filter).
483 tests green.


## 2026-12-26 — Round-36 re-review: 0 P1 twenty-fourth time; lease/sink typing

**What happened.** Thirty-sixth review of b575c8f: PARTIAL, 0 P1 / 1 P2 /
2 P3 — first P2-free-adjacent round after R35's zero-P2 (this round's
P2 was the rebuild_views lease unwrap sibling). Probes re-run verbatim
first: rebuild_views(lease_token={}) KeyError crash; renew/release/
acquire mistyped leases raw crashes; append {"fencing_token": None}
silently downgraded to unleashed. Dispositioned under R-2/R-12:

- Shared _lease_token_value helper (txlog): dict leases must carry a
  non-None fencing_token else typed INVALID_REQUEST; used by append
  AND rebuild_views (one unwrap implementation, both sites typed).
- Lease entry typing: acquire_lease requires non-empty str holder
  and dict-or-None presented lease; renew/release require
  acquire-shaped dicts — mistypes are INVALID_REQUEST, never raw
  KeyError/TypeError/InterfaceError or silent unleashed writes.
- measure index_lag_tx now unfiltered (lag is view state, not
  since-scoped); legacy garbage-tx_time semantics pinned both ways.
486 tests green.


## 2026-12-26 — Round-37 re-review: 0 P1 twenty-fifth time; lease value typing

**What happened.** Thirty-seventh review of 0c88fe7: PARTIAL, 0 P1 / 1 P2 /
3 P3. Probes re-run verbatim first: release_lease with list/surrogate
lease_id crashed sqlite binds; acquire holder surrogate crashed bind;
ttl_seconds="x" TypeError; hook valid-now pin proved only no-raise on
the no-.wisdom path. Dispositioned under R-2/R-12, class fixes:

- Shared _lease_fields helper (txlog): renew/release require dict
  leases with non-empty encodable lease_id and int (non-bool)
  fencing_token before any bind; _lease_token_value gains the same
  int/non-bool fencing check (bool token no longer passes as 1).
- acquire_lease gates holder encodability + ttl_seconds numeric
  (non-negative finite; 0 = immediate expiry remains legitimate and
  is pinned by the pre-existing expired-renew test).
- Hook valid-now pin now delivers on a real .wisdom project and
  asserts the stored tx_time equals the normalized datetime.
- Docs: round-36 tally/hook-residual pointers corrected in this
  entry's lineage (residuals recorded at entry creation, headings
  qualified in round 26).
488 tests green.


## 2026-12-26 — Round-38 re-review: 0 P1 twenty-sixth time; lease alias closure

**What happened.** Thirty-eighth review of 2a72cc1: PARTIAL, 0 P1 / 1 P2 /
3 P3. Probes re-run verbatim first: presented lease with
fencing_token=True/1.0 renewed token 1 (Python equality alias);
append lease_token=1.0 appended silently; ttl_seconds=10**400 crashed
OverflowError raw. Dispositioned under R-2/R-12, class fixes:

- Lease-token typing is now strict int everywhere: _lease_token_value
  scalar path accepts only None or non-bool int (bool/float/str/list
  tokens are INVALID_REQUEST, never aliasing 1); acquire live-branch
  presented check requires int non-bool fencing_token equality.
- _validate_ttl is overflow-safe: float conversion + timedelta
  representability bound — 10**20/10**400/nan/inf are INVALID_REQUEST
  at acquire and renew, never raw OverflowError.
- Pins: alias matrix (presented True/1.0 -> LEASE_LOST; append
  1.0/True/"1"/list/dict-True -> INVALID_REQUEST; genuine int token
  still appends under lease).
- Record correction (round-39 audit): the round-27 entry's reviewed
  hash corrected to e9c96df in place; the round-38 claim naming the
  round-37 entry was itself corrected, and the round-37 entry now
  reads 0c88fe7 (fix36, reviewed by round 37).
490 tests green.


## 2026-12-26 — Round-39 re-review: FAIL 1 P1; expiry-instant bound closes it

**What happened.** Thirty-ninth review of 6486566: FAIL, 0 P0 / 1 P1 /
3 P2 / 1 P3. Probes re-run verbatim first: ttl_seconds=10**13 crashed
OverflowError at acquire-new AND renew (timedelta-representable but
calendar-overflowing); release_lease with 10**400 token crashed the
SQLite bind; checkpoint observations / recall query probes were
already typed INVALID_REQUEST at the ops boundary (pinned as
characterization, no code change) — CORRECTED round 40: that pin's
envelope was invalid, so the probes never reached the probed fields;
the gates land in the round-40 batch. Round-37 entry hash still read
b575c8f. Dispositioned under R-2/R-12, class fixes:

- _expiry_iso shared helper: now+timedelta OverflowError becomes
  INVALID_REQUEST at all three expiry sites (acquire presented/new,
  renew); pinned 10**12 at all three.
- _lease_fields bounds fencing_token to SQLite int64 range before
  any bind (release/renew huge tokens typed INVALID_REQUEST).
- Pins: ttl-expiry trio, huge-token release/renew. (The checkpoint/
  recall typing pin added here was vacuous — invalid envelope — and is
  rebuilt with a valid envelope in the round-40 batch.)
- Provenance: round-37 entry hash corrected to 0c88fe7 in place;
  round-38 entry's correction claim amended to match (its replace
  had landed on the round-27 entry, now verified e9c96df).
493 tests green.


## 2026-12-26 — Round-40 re-review: FAIL 2 P1; vacuous pin caught, ops gates land

**What happened.** Fortieth review of ba03f10: FAIL, 0 P0 / 2 P1 /
2 P2 / 2 P3. The R39 F3/F4 characterization pin was vacuous (its
envelope omitted required protocol_version/idempotency_key/harness,
so every probe died at envelope validation); with a valid envelope
the reviewer probes crash raw (TypeError/InterfaceError/AttributeError)
or alias silently. Parent re-ran all probes verbatim with valid
envelopes — all confirmed. Dispositioned under R-2/R-12, class fixes:

- _build_datoms: observations must be list-of-dicts before the loop
  (mirrors bench gate).
- recall entry: query.text str|None; entities/attributes/kinds/rungs
  list-of-strings; rungs restricted to the schema enum
  (observation/belief/wisdom).
- recall include: dict|None with bool|None expired.
- handoff: parent_session and child.agent_role are non-empty
  encodable strings.
- Direct-API typing: export_log/verify_export path params and
  hook.handle doc/cwd/prompt raise typed INVALID_REQUEST (hook
  main() fail-open unchanged).
- The vacuous pin is rebuilt with a valid envelope asserting each
  probed field's own rejection; round-39 entry claim corrected in
  place above.
496 tests green.


## 2026-12-26 — Round-41 re-review: FAIL 2 P1; falsy-selector alias + path alias closed

**What happened.** Forty-first review of f847540: FAIL, 0 P0 / 2 P1 /
6 P2 / 2 P3. Parent re-ran every probe verbatim first (valid
envelopes): forget falsy selectors ({}, "", 0, False, []) returned a
noop `ok` receipt; export_log("") wrote an export into cwd and a
surrogate out_dir crashed after lease acquisition (verify_export
surrogate was already safe — missing-file dict); hook
description/tool_response/event/harness/session_id mistypes crashed
or aliased; import_export principal/session unvalidated; known
schema fields (recall summaries, handoff include/focus, checkpoint
state/artifacts/metadata, commit evidence/conflict_rule/target_rung)
silently ignored; MCP surrogate datom id crashed the bind; CLI
filesystem OSErrors escaped as tracebacks. Dispositioned under
R-2/R-12, class fixes:

- forget: selector list fields are type-checked raw (no `or []`
  alias); empty-list sole selectors no longer satisfy presence.
- portability: shared _out_path gate (non-empty, encodable) for
  export/verify; import_export principal/session non-empty
  encodable strings.
- hook: description, harness/event, session_id typed at entry;
  PostToolUse canonical/encode wrapped to INVALID_REQUEST
  (main() fail-open unchanged).
- F7 known fields: type/enum gates landed at every site (recall
  summaries bool; handoff include booleans + focus list[str];
  checkpoint state/metadata objects + artifacts uri/sha256 objects
  + per-observation source_ref; commit evidence list[str],
  conflict_rule/target_rung enums). Semantics disposition (R-2):
  valid values are accepted but not yet applied — checkpoint
  context carriers, commit evidence/rule application (rules land
  via checkpoint assertions today), handoff brief selectors, and
  recall derived-summary production are recorded as deferred in
  docs/PROGRAM-STATE.md rather than silently dropped or freely
  invented here.
- MCP datom branch: encodability gate → TARGET_NOT_FOUND.
- Internal surfaces: TxLog.open/append entry typing,
  profiles.load_profile str gate, bench JSONL object-line gate,
  ingest part/message dict gates.
- CLI: OSError → WISDOM_E_STORAGE JSON error (exit 4).
504 tests green.


## 2026-12-26 — Round-42 re-review: FAIL 2 P1; F7 semantics implemented, aliases closed

**What happened.** Forty-second review of 99295b0: FAIL, 0 P0 / 2 P1 /
5 P2 / 3 P3. Parent re-ran all probes verbatim first (valid
envelopes, subprocess CLI): project_dir "" aliased to cwd in TxLog
and profiles; hook deep tool_response RecursionError (cwd surrogate
proved already-safe empirically, gated anyway); sqlite3.Error
escaped the CLI JSON contract (garbage DB, both init and ingest);
ingest crashed on malformed rows before the R41 dict gates; forget
entity/attribute "" returned noop-ok; commit supersedes mistype
ignored off-branch; append params mistyped raw; F7 semantics ruled
INCOMPLETE on parent disposition alone — so the feasible semantics
were implemented (R-2: decide + record; R-1: no feasible skip):

- checkpoint: state components persist as wisdom.state.* datoms
  (typed/secret-scanned), metadata as wisdom.checkpoint.metadata,
  artifacts as wisdom.artifact refs (sha256 64-hex enforced);
  receipt gains artifact_refs.
- commit: evidence lands in the promotion basis; conflict_rule
  asserts wisdom.conflict.rule datoms in all four action branches
  (consumer already existed in recall); supersedes entry-gated.
- handoff: include toggles blank decisions/evidence/open_questions
  fields; receipt gains included{} + focus[]; child
  .context_window_tokens integer-gated.
- recall: summaries=false excludes derived-summary candidates
  (producer itself remains residual deferred, narrowed in
  PROGRAM-STATE).
- project paths: TxLog/profiles non-empty encodable gates.
- hook: cwd encodability gate; RecursionError caught.
- CLI: sqlite3.Error → WISDOM_E_STORAGE JSON (exit 4).
- ingest: malformed JSON rows, non-str text, bad timestamps
  skipped per-row.
- forget: entity/attribute non-empty gates; principal encodable.
- append: op/writer/idempotency_key/parent_tx/destroy_keys entry
  typing (parent_tx also accepts the internal import dict shape).
513 tests green.


## 2026-12-26 — Round-43 re-review: FAIL 3 P1; session-entity + secret-scan + deep-ingest closed

**What happened.** Forty-third review of 62648c1: FAIL, 0 P0 / 3 P1 /
6 P2 / 6 P3. Parent re-ran all probes verbatim first (valid
envelopes): colon-less session_id + state falsely INVALID; secrets
persisted via metadata/artifact/evidence/rationale; deep ingest
rows RecursionError; append inner datoms crashed raw; evidence
dropped off-promote; handoff constraints no-op + excluded-field
rendering; correct committed[] leaked rule ids; summary datoms
marked derived_summary:false; ingest entry params raw; residue
(surrogate encodability, NUL paths, unknown state keys). Class
fixes, all TDD-first:

- Session entity derivation: pattern-shaped session ids used
  verbatim; others sanitized to session:<id> for synthetic state/
  metadata/artifact datoms.
- Recursive secret scan (_reject_secret_shapes) on metadata,
  artifact fields, commit evidence + rationale; evidence/
  supersedes encodability gated at entry for all actions.
- wisdom.evidence datoms on correct/resolve/record_decision
  (promote keeps basis evidence); correct committed[] excludes
  rule/evidence meta-datoms.
- Handoff: excluded fields never rendered; included{} drops the
  field-less constraints key (bool type gate remains); explicit
  None reads as absent; focus entries encodability-gated.
- Recall: derived_summary marked from wisdom.summary* attribute.
- Append: inner datom shape/trust/canonical validation pre-BEGIN;
  parent_tx dict canonical check; destroy_keys encodability.
- Ingest: entry path/limit gates; RecursionError caught per row.
- NUL rejected in TxLog/profiles/portability path gates.
- Unknown checkpoint state keys rejected; artifact uri non-empty.
- Disposition (R-2, F14): synthetic state/metadata/artifact
  datoms are ordinary deliverable datoms subject to recall/TTL
  like observations (spec: state "stored as observations") — no
  _META_ATTRS change; artifact extra keys remain filtered
  (schema-tolerant). CLI sqlite falsifier extended to a valid
  project with garbage source db.
522 tests green.


## 2026-12-26 — Round-44 re-review: FAIL 3 P1; secret-scan completion, meta exclusion, injective sessions

**What happened.** Forty-fourth review of 7d155ed: FAIL, 0 P0 / 3 P1 /
4 P2 / 4 P3. Parent re-ran all probes verbatim first: secrets
persisted via metadata keys, nested observation values, and
correct/record_decision assertion values (and were recall-delivered
in the probe itself); ingest crashed on unhashable message roles;
new wisdom.evidence datoms were recall-delivered and TTL-sweepable;
append still crashed post-BEGIN on missing op/trust/provenance and
bad op; artifact scan recursed unbounded on unfiltered extra keys;
session sanitization aliased distinct sessions; correct/resolve
rationale dropped (surrogates silently accepted); summary prefix
overmatched wisdom.summaryx. Class fixes, all TDD-first:

- Secret scan completed: dict keys scanned; observations,
  correct assertions, and decision text scanned recursively
  (_reject_secret_shapes everywhere a value persists).
- wisdom.evidence + wisdom.rationale added to _META_ATTRS (never
  deliverable, never swept); correct committed[] excludes both.
- Rationale persisted as wisdom.rationale datoms on correct +
  resolve (promote basis / decision datom already carried it);
  rationale encodability gated at entry for all actions.
- Session derivation injective: verbatim only for pattern-shaped
  session:* ids; otherwise percent-encoded + sha256 suffix.
- Append datoms require op/trust/provenance presence with op in
  {assert,retract,redact} pre-BEGIN.
- Artifact scan runs on the filtered persisted dict only
  (depth/finite-gated first); extra keys ignored by policy.
- Summary matching exact: wisdom.summary or wisdom.summary.*.
- Ingest: non-string roles skipped per row.
- Spec amendment (F10): docs/09 §9.5 records constraints as
  reserved (type-gated, no brief field yet).
530 tests green.


## 2026-12-26 — Round-45 re-review: FAIL 2 P1; secret scan everywhere, unforgeable sessions

**What happened.** Forty-fifth review of f158f34: FAIL, 0 P0 / 2 P1 /
2 P2 / 2 P3. Parent re-ran all probes verbatim first: secret-shaped
actor/e/owner/supersedes persisted unscanned; crafted verbatim
session id aliased another session's derived entity (single entity
for both probes); import provenance, handoff text, and ingest
session ids unscanned (secret present in db after ingest); append
container valid_from crashed post-BEGIN; record_decision falsy
wrong-typed e aliased to the default entity; deep wrong-typed
values crashed error formatting via repr. Class fixes, all
TDD-first:

- Secret scan at checkpoint/commit/import surfaces (forget/endorse/
  recall/envelope completed in R46): _validate_assertion
  scans e/a; checkpoint + commit provenance values scanned;
  commit owner + supersedes entries scanned; handoff rendered
  fields scanned before blob write; import _validate_datom scans
  e/a/provenance (iterative, stack-safe); ingest skips rows whose
  session/part ids are secret-shaped.
- Session derivation injective: verbatim branch removed — every
  session id is percent-encoded + sha256-suffixed, so distinct raw
  ids derive distinct entities barring a 48-bit hash-prefix
  collision (negligible at local-log scale; a derived string may
  coincidentally equal some other raw id, which derives elsewhere).
- Append: valid_from/valid_to must be str|None pre-BEGIN.
- record_decision: present non-string e is INVALID_REQUEST
  (default only for absent/empty).
- Error formatting: _safe_repr at every !r site in ops (10 sites)
  + record_decision deny path; deep values fail typed.
537 tests green.


## 2026-12-26 — Round-46 re-review: FAIL 5 P1; envelope-level secret gate closes the class

**What happened.** Forty-sixth review of 5dbef29: FAIL, 0 P0 / 5 P1 /
2 P2 / 2 P3. Parent re-ran all probes verbatim first: forget actor
secret persisted in retract provenance; endorse principal secret
(probe first hit the owner-role gate — RED test uses role=owner);
recall secret session persisted in delivery_audit (1 row confirmed);
fresh-log project_id secret bound into meta; idempotency_key secret
persisted in tx + idempotency table; import session secret persisted
as tx writer; crafted missing-datoms export verified ok then raw
KeyError on import; huge-int recall query raw ValueError. Class
fixes at the shared boundaries, all TDD-first:

- _validate_envelope secret-scans session_id/project_id/
  idempotency_key/harness id+version — one gate covering every op
  (checkpoint/commit/forget/endorse/recall/hook paths).
- forget channel + actor scanned at entry; endorse principal
  scanned; import principal/session scanned; verify scans manifest
  project_id + per-tx op/writer_session_id secret shapes.
- verify_export requires the datoms key (typed reason, never a
  downstream KeyError).
- _reject_nonfinite bounds int digit length (str() guard) +
  recall query_hash canonicalization wrapped typed.
- _safe_repr swept to portability/profiles error sites.
- Ingest: non-string/empty session ids skipped; secret sid/part
  skips counted in skipped_secrets (pre-validation position).
  Disposition (F10): ingest keeps verbatim session:{sid} entities
  (attrs disjoint from checkpoint synthetics; sid type-gated).
- R45 entry claims reworded in place (surface list + injectivity
  statement) per F11.
543 tests green.


## 2026-12-26 — Round-47 re-review: FAIL 3 P1; verify envelope completeness closed

**What happened.** Forty-seventh review of 642b0f3: FAIL, 0 P0 / 3 P1 /
3 P2 / 2 P3. Parent re-ran all probes verbatim first (digest-valid
crafted exports with datom ids): tx_time secret verified ok;
extra-key datom secret verified ok; recall as_of huge-int and
append scalar parent_tx huge-int crashed raw ValueError; writer
dict/idempotency secrets passed verify (gate read the wrong key —
real envelopes carry writer{session_id}); corrupt tombstone export
NameError (undefined STORAGE); direct ingest garbage DB raw
DatabaseError. Class fixes, all TDD-first:

- verify_export: tx_time must be ISO-parseable + secret-scanned;
  writer scan reads the real writer{session_id} shape plus
  idempotency_key; _validate_datom allowlists top-level datom keys.
- recall as_of.tx_seq digit-guarded; append scalar parent_tx
  digit-guarded pre-BEGIN.
- portability imports STORAGE (corrupt-tombstone path typed).
- ingest wraps connect/schema sqlite failures as STORAGE
  (direct API typed; CLI already covered).
- Session injectivity claim qualified in the R45 entry (48-bit
  hash-prefix collision residual, F11).
549 tests green.


## 2026-12-26 — Round-48 re-review: FAIL 2 P1; verify envelope/manifest schema closed

**What happened.** Forty-eighth review of 4d5d11d: FAIL, 0 P0 / 2 P1 /
4 P2 / 1 P3. Parent re-ran all probes verbatim first (digest-valid
crafted exports with real writer shape): writer-as-string,
writer-absent, op-absent/int, extra envelope keys, and parent_tx
secrets all verified ok; manifest surrogate project_id verified ok
then crashed import raw; tx_seq true/1.0 aliased int 1; manifest
schema_versions/tokenizer/extra keys unchecked; malformed redact
v crashed append FTS bind raw (export guard unreachable — gate moved
to append); blobs/sha256-as-file crashed verify raw. Class fixes,
all TDD-first (session resumed after crash mid-batch; no edits lost):

- Verify envelope schema: key allowlist + required fields, writer
  dict shape (session_id non-empty encodable str, lease_token
  int|None, no extra keys, whole-writer secret scan), op typed,
  idempotency_key typed, parent_tx validated + scanned.
- Manifest gates: key allowlist (real exporter shape), project_id
  encodability, schema_versions list-of-strings + tokenizer
  required, secret-scanned, encodable.
- tx_seq strict int (bool/float rejected).
- Append: redact/retract targets must be strings pre-BEGIN;
  export tombstone post-processing type-guarded → STORAGE.
- Verify blob listing/reads wrapped → ok:false (never-raises
  contract restored).
555 tests green.


## 2026-12-26 — Round-49 re-review: FAIL 2 P1; tombstone shapes + duplicate dedupe closed

**What happened.** Forty-ninth review of 6154557: FAIL, 0 P0 / 2 P1 /
1 P2 / 1 P3. Parent re-ran all probes verbatim first: dict-shaped
retract appended then crashed recall with raw TypeError; bad redact
blob_refs persisted then made every export STORAGE-fail; duplicate
checkpoint observations crashed IntegrityError raw; duplicate-datoms
tx verified ok; residual lax shapes (schema_versions without "1",
manifest missing keys, lease_token absent/negative/huge, scalar
parent_tx, arbitrary op, empty idempotency_key) all verified ok.
Class fixes, all TDD-first:

- Tombstone v-shape mirrored at append + _validate_datom: retract
  v is a non-empty string; redact v carries string original_id
  (blob_refs list-of-strings when present).
- Append dedupes identical datoms within a batch (first wins,
  consistent with cross-tx noop); verify rejects duplicate datom
  ids within a tx.
- Corrupt tombstone targets are STORAGE at the consumers covered
  then (effective_trusts, recall, ttl_sweep, forget redact index,
  rebuild_views); _live_conflict + export-strict completed in R50
  via the shared _read_tombstone reader.
- Verify tightening: schema_versions must contain "1", manifest
  required keys present, writer lease_token required int64
  fencing range [1, 2^63), op allowlist, idempotency_key
  non-empty, parent_tx dict-only (verify spec-shape completed R50).
559 tests green.


## 2026-12-26 — Round-50 re-review: FAIL 3 P1; unified tombstone reader closes consumers

**What happened.** Fiftieth review of 6054936: FAIL, 0 P0 / 3 P1 /
2 P2 / 2 P3. Parent re-ran all probes verbatim first: checkpoint
after corrupt dict-retract crashed raw TypeError in _live_conflict
(a consumer R49 missed); scalar redact tombstone exported the
erased payload plaintext; valid checkpoint of wisdom.supersedes
v=123 poisoned recall raw; corrupt future redact broke as-of
purity; partial parent_tx shapes, null legal_holds, absent
idempotency_key, and null blob_refs all verified ok. Class fixes,
all TDD-first (R49 test docstrings relabelled):

- One guarded tombstone reader (_read_tombstone: parse + decrypt +
  shape → STORAGE) now serves effective_trusts, recall, ttl_sweep,
  forget indexes, and _live_conflict; missing/empty original_id is
  corrupt (STORAGE), never silent-live. As-of prefix guard now
  precedes redact decryption in both redact loops.
- Export tombstone scan is STRICT: non-dict or oid-less redact
  tombstones block export instead of silently unscrubbing.
- wisdom.supersedes typed at write (checkpoint + correct
  assertions); recall superseded read is STORAGE-guarded for
  legacy poisoned logs. Bench _dead_sets guarded likewise.
- Verify presence tightening: parent_tx complete spec shape
  (all four fields, typed), legal_holds must be a list,
  idempotency_key required in envelope, blob_refs null rejected
  at append + verify.
- rebuild_views dict tombstones without a valid original_id are
  STORAGE; TxLog.append documented trusted-internal (F8).
- R49 entry claims corrected in place (consumer coverage,
  parent_tx alignment).
565 tests green.


## 2026-12-26 — Round-51 re-review: FAIL 3 P1; supersedes poisoning closed end-to-end

**What happened.** Fifty-first review of 9866efb: FAIL, 0 P0 / 3 P1 /
2 P2 / 2 P3. Parent re-ran all probes verbatim first: correct-retract
of a supersedes datom bricked every later recall (R50 regression —
scan lacked op filter); crafted supersedes poison verified and
imported; bench projections/promotion crashed raw TypeError on
list-of-dict supersedes; checkpoint committed its tx then raised
STORAGE in demote (datom count 1→2 despite the error); forget
committed its tombstone then crashed raw on a corrupt sibling row;
measure crashed raw on garbage rung JSON. Class fixes, all
TDD-first:

- Recall supersedes scan is op='assert' only and skips retracted
  supersedes asserts (pre-as-of dead set).
- wisdom.supersedes typed at every write surface: checkpoint
  observations, correct assertions, TxLog.append asserts,
  _validate_datom (scrubbed exempt); recall read STORAGE-guarded.
- Bench _dead_sets + promotion_rates supersedes/tombstone reads
  guarded → typed ValueError.
- Checkpoint preflights _live_conflict before append (corrupt
  tombstones fail before any commit; demote-after-commit safe).
- Forget preflights assert-value integrity before erasure
  commits; post-append blob scans wrapped STORAGE.
- Per-op tombstone policy threaded through _read_tombstone
  (retract=str, redact=dict+oid) at ops/ttl/forget consumers and
  rebuild_views; measure rung reads STORAGE-guarded.
- Verify presence tightening: complete parent_tx spec shape,
  legal_holds must be a list, idempotency_key required,
  blob_refs present-null rejected at append + verify.
571 tests green.


## 2026-12-26 — Round-52 re-review: FAIL 3 P1; rung/supersedes mirrors closed

**What happened.** Fifty-second review of ed593a3: FAIL, 0 P0 / 3 P1 /
2 P2 / 2 P3. Parent re-ran all probes verbatim first: redact-rung
recall crashed raw TypeError (dict marker as rung), expire-rung
leaked the tombstone id as the item rung; bench ignored
retracted/redacted supersedes asserts (diverging from recall);
checkpoint committed then crashed raw on corrupt rung v_json
(demote read outside preflight); corrupt content column crashed
raw at checkpoint preflight; scrubbed supersedes without a backing
redact verified ok; present-null parent_tx verified ok. Class
fixes, all TDD-first:

- Rung readers: recall/ttl/bench-canonical are dead-skipped +
  enum-guarded, promotion_rates stays historical (no dead-skip; R53 entry stands),
  measure remains an op-filtered inventory count (no dead-skip
  by design); dead rungs fall back to observation in recall.
- Bench supersedes reads skip dead asserts (mirror of recall),
  so retracted/redacted supersessions no longer diverge.
- Checkpoint preflight extended to demote rung reads: corrupt
  rung values fail STORAGE before any commit (demote read also
  wrapped as belt-and-braces); plain_content parse failures are
  STORAGE in txlog itself.
- Scrubbed-shape exemptions unified: id-aware + redact-backed
  predicate shared by verify and import (import two-pass refs).
- parent_tx present-null rejected ("parent_tx" in line gate).
- Per-op tombstone policy threaded everywhere (bench empty
  retract strict; export scans retract rows too; legacy scalar
  redact handling consistent per-op).
- Forget preflights assert integrity before erasure commits;
  post-append blob scans STORAGE-wrapped.
- Idempotent-retry revalidation semantics pinned + documented
  in checkpoint docstring.
578 tests green.


## 2026-12-26 — Round-53 re-review: FAIL 4 P1; rung/supersedes mirrors completed

**What happened.** Fifty-third review of 7df69f8: FAIL, 0 P0 / 4 P1 /
2 P2 / 2 P3. Parent re-ran all probes verbatim first: legit
scrubbed-shaped value verified ok then silently dropped on import;
retracted older rung masked live belief so demote never fired;
superseded values triggered spurious _live_conflict demote/W3;
dead corroborator still counted by _corroborated (probe first hit
the trust-rank gate — RED uses a system-channel corroborator);
redact-rung recall crashed raw and expire-rung leaked the tombstone
id as item rung; correct-path bogus rung accepted (export then
unverifiable); corrupt content crashed raw KeyError. Class fixes,
all TDD-first:

- Import scrubbed drop now uses the verify predicate (backed +
  original_id==id); legit scrubbed-shaped values round-trip.
- _latest_rung shared by demote + checkpoint preflight: latest
  LIVE enum rung (dead rows skipped), so retracted older rungs
  cannot mask belief.
- _dead_and_superseded shared by _live_conflict (superseded
  excluded) and _corroborated (dead+superseded excluded);
  promotion_rates stays historical (redact destroys keys like
  shred with cache invalidation R54 — expire counts 1, redact
  uncountable 0, pinned).
- Correct assertions rung-enum-gated; bench supersedes reads
  dead-skipped in projections + promotion_rates.
- plain_content requires e/a/v keys (STORAGE); remaining stored
  json.loads sites in ops routed through _loads_stored; bench
  entry points convert WisdomError → ValueError (one error family).
- Per-op tombstone policy threaded (_read_tombstone op param);
  bench empty-retract strict; export scans retract rows too.
- Idempotent-retry revalidation semantics pinned + documented.
584 tests green.


## 2026-12-26 — Round-54 re-review: FAIL 2 P1; DEK cache + dead-target promotion closed

**What happened.** Fifty-fourth review of 46f1e8b: FAIL, 0 P0 / 2 P1 /
1 P2 / 3 P3. Parent re-ran all probes verbatim first: redact parity
was cache-dependent (same-object promotions=1, fresh-reopen=0 —
append-time key destruction did not invalidate _key_cache);
promote accepted expired targets and tombstone ids, minting rung
authority from erased evidence; corrupt rung content (missing e/a)
committed at checkpoint then crashed recall; baseline_deliveries
leaked WisdomError outside the bench ValueError family; non-object
provenance crashed recall with AttributeError. Class fixes, all
TDD-first:

- Append destroy_keys path pops _key_cache per destroyed key:
  redact/shred unreadable in-process immediately (expire 1 /
  redact 0 parity pinned on the same object).
- Promote denies non-assert/dead/superseded targets per-target
  (TARGET_NOT_FOUND denied[] receipt, no abort).
- _latest_rung reads plain_content single-source (enum-skip
  continues to older live rows; corrupt content STORAGE at
  checkpoint preflight, zero commits).
- plain_content requires e/a/v keys (STORAGE).
- Stored provenance/envelope JSON reads object-guarded
  (_loads_obj → STORAGE) at ops consumers; trust_for_channel
  tolerates non-string channels (untrusted).
- Bench entry points share one error family (baseline wrapped
  to ValueError like projections/promotion_rates).
- Docs corrections: R52 promotion_rates line (historical, no
  dead-skip); R53 redact-parity sentence (cache bug, now fixed).
588 tests green.


## 2026-12-26 — Round-55 re-review: PARTIAL 0 P1; storage-shape guards completed

**What happened.** Fifty-fifth review of c6c16c6: PARTIAL, 0 P0 /
0 P1 / 3 P2 / 7 P3 — first P1-free round. Parent re-ran all probes
verbatim first: wrong-typed content e/a crashed recall/bench raw;
content provenance list crashed effective_trusts; healthy-log
baseline queries crashed TypeError; unhashable provenance
source_ref crashed recall; bench canonical digested non-object
provenance silently; MCP datom read leaked JSONDecodeError;
export tx-envelope garbage crashed raw; measure provenance
garbage crashed sqlite; second TxLog instance kept destroyed DEKs
(decrypting after redact via another instance). Class fixes, all
TDD-first:

- plain_content requires string e/a (STORAGE on wrong types).
- DEK cache revalidates against datom_keys row presence per read
  (cross-instance destruction visible immediately).
- Content-provenance + stored-object guards at effective_trusts,
  corroboration source_ref, bench canonical provenance, MCP
  datom reads; export tx-envelope parse wrapped STORAGE;
  legacy migration content parse wrapped STORAGE.
- baseline_deliveries validates query types (ValueError family).
- measure provenance extraction wrapped STORAGE.
- Falsifiers added: superseded-target promote denial pinned,
  trust_for_channel non-string tolerated.
- Docs: R53 redact-parity sentence corrected in place (redact
  destroys keys with cache invalidation; expire=1/redact=0).
599 tests green.


## 2026-12-26 — Round-56 re-review: PARTIAL 0 P1; adjacent-shape guards completed

**What happened.** Fifty-sixth review of 89db3d6: PARTIAL, 0 P0 /
0 P1 / 2 P2 / 5 P3 — second consecutive P1-free round. Parent
re-ran all probes verbatim first: export envelope shapes (missing
datoms, ghost ids) crashed raw KeyError/TypeError; corrupt
corroborator source_ref minted belief through the promote gate;
falsy endorse provenance slipped the guard; measure/promotion
accepted non-object provenance silently; corrupt idempotency
response crashed retry raw; NaN content crashed recall raw;
scenario ground_truth wrong-types leaked TypeError. Class fixes,
all TDD-first:

- Export envelope datoms validated (list-of-strings, every id
  resolves) before iteration → STORAGE.
- _prov_source_ref applied to BOTH sides (candidate + corroborator
  in _corroboration_map and _corroborated): corrupt source_ref
  aborts STORAGE, never mints corroboration credit.
- Falsy non-dict endorse provenance is STORAGE (None-only leniency).
- Measure + promotion_rates object-check provenance (STORAGE /
  ValueError families); bench canonical already guarded.
- Stored idempotency responses parse/object-guarded → STORAGE.
- Strict JSON hooks (reject non-finite constants/floats) in
  plain_content + _loads_stored.
- load_scenario_jsonl ground_truth must be an object.
606 tests green.


## 2026-12-26 — Round-57 re-review: PARTIAL 0 P1; adjacent-shape guards completed

**What happened.** Fifty-seventh review of 7df0fd3: PARTIAL, 0 P0 /
0 P1 / 3 P2 / 4 P3 — third consecutive P1-free round. Parent
re-ran all probes verbatim first: corrupt harness_id minted
corroboration credit (independence short-circuit); idempotency
stored responses '{}'/NaN leaked raw KeyError/NaN receipts;
export envelope 1e999 crashed raw at canonicalization; cross-tx
and duplicate envelope datom ids exported unverifiable logs;
falsy endorse provenance slipped the guard; measure/promotion
accepted non-object provenance silently. Class fixes, all
TDD-first:

- _prov_harness_id guard both sides of independence compares
  (_corroboration_map clause (a) + _corroborated); (b) rung/owner
  branch minting is by-design user confirmation, source_ref
  independence N/A there (recorded disposition).
- Idempotency stored responses strict-parsed + receipt-shape
  validated (tx_seq int ≥1, tx_digest non-empty str, datom_ids
  list-of-str) → STORAGE.
- Export strict-parses envelopes, digest must be str, datoms
  must resolve within the same tx and be unique, canonical
  emission wrapped → STORAGE.
- Falsy non-dict endorse provenance → STORAGE (None-only leniency).
- Measure/promotion provenance field-type checks (typed errors);
  bench/MCP stored-JSON strict hooks propagated.
610 tests green.


## 2026-12-26 — Round-58 re-review: PARTIAL 0 P1; independence semantics spec-literal

**What happened.** Fifty-eighth review of 1cb71eb: PARTIAL, 0 P0 /
0 P1 / 4 P2 / 1 P3 — fourth consecutive P1-free round. Parent
re-ran all probes verbatim first: None-vs-sourced corroboration
minted belief same-harness; corrupt harness_id short-circuited
when source_refs differed; idempotency '{}'/NaN responses leaked
raw KeyError/NaN receipts; export envelope 1e999 crashed raw at
canonicalization; surrogate datom ids crashed the resolve bind;
promotion_rates silently accepted harness-corrupt provenance.
Disposition (F1, R-2): spec §8.3/§8.10(a) both-non-null prevails
over the two pinned old-semantics tests (updated to both-non-null
independence with rationale recorded here); both independence
guards now evaluate before any disjunction. Class fixes:

- _prov_independent shared by _corroborated + _corroboration_map:
  (both source_refs non-null and different) OR different harness,
  guards evaluated unconditionally first.
- Idempotency stored responses strict-parsed + receipt-shape
  validated (tx_seq int ≥1, tx_digest non-empty, datom_ids
  list-of-str) → STORAGE.
- Export: strict envelope parse, digest non-empty str, envelope
  tx_seq must match row, datom ids encodable + same-tx + unique,
  canonical emission wrapped → STORAGE.
- plain_v plaintext strict-parsed → STORAGE; legacy migration
  strict loads; verify_chain type-guards envelope/digest.
- promotion_rates all-field provenance scan (ValueError family).
615 tests green.


## 2026-12-26 — Round-59 re-review: PARTIAL 0 P1; independence + stored-shape completion

**What happened.** Fifty-ninth review of a496688: PARTIAL, 0 P0 /
0 P1 / 4 P2 / 3 P3 — fifth consecutive P1-free round. Parent
re-ran all probes verbatim first: empty-string source_ref minted
corroboration same-harness; corrupt harness_id short-circuited
when source_refs differed; export envelope digest/tx_seq/datoms
identity unchecked (evil digest + subset exports succeeded);
clause-(b) rung corroborators minted freshness with no provenance
guards; idempotency receipts leaked extra/bogus fields. Class
fixes, all TDD-first:

- Independence is spec-literal both-non-null: empty source_ref
  normalizes to absent in _prov_source_ref; both guards evaluate
  before any disjunction in _prov_independent (promote + recall).
- Stored-response receipts exact-shape validated at idempotency
  replay (keys, tx_seq, sha256 digest format, datom_ids).
- Export verifies chain integrity per tx: digest recomputation,
  prev_tx chain, envelope tx_seq identity, datom completeness
  (same-tx count), uniqueness — unverifiable exports now fail
  STORAGE instead of being manufactured.
- Corroboration group rows are provenance-guarded before
  best-dt filtering (clause (b) included); non-qualifying rows
  (dead/superseded/low-trust/different-value) never reach guards
  by design — documented disposition.
- plain_v strict-parses decrypted plaintext → STORAGE; legacy
  migration strict loads; verify_chain type-guards rows.
621 tests green.


## 2026-12-26 — Round-60 re-review: PARTIAL 0 P1; provenance completeness + export integrity

**What happened.** Sixtieth review of 15d2fbd: PARTIAL, 0 P0 /
0 P1 / 3 P2 / 3 P3 — sixth consecutive P1-free round. Parent
re-ran all probes verbatim first: incomplete corroborator
provenance (harness-only) minted belief; export manufactured
unverifiable artifacts (tampered content, extra envelope keys);
forged well-formed idempotency receipts replayed (tx_seq 999
returned); surrogate envelope crashed verify_chain raw at the
sqlite decode layer; legacy migration crashed raw on surrogate
values. Class fixes, all TDD-first:

- Shared complete-provenance guard (_prov_complete) on
  corroboration/fetch paths: channel/harness/session/actor
  required non-empty encodable strings, source_ref present
  str-or-None; incomplete provenance is STORAGE, never credit.
- Export parity with verify: envelope schema (keys/writer/op/
  idem/parent_tx), per-datom _validate_datom + id recomputation
  (scrubbed exempt when redact-backed); unverifiable artifacts
  are no longer manufactured (STORAGE, nothing written).
- Idempotency receipts bound to their tx row (digest equality +
  envelope datom_ids equality) → forged receipts STORAGE.
- verify_chain reads envelopes as BLOB (surrogate bytes never
  crash the driver decode; bad seq returned typed by value).
- Legacy migration surrogate-guards content; plain_v/plain_content
  strict-parse and surrogate-walk stored values → STORAGE.
- Docs: R52 promotion_rates line corrected (historical counting;
  redact parity holds because in-log values stay readable until
  shred — pinned expire=1/redact=0 same-object after cache fix).
626 tests green.


## 2026-12-26 — Round-61 re-review: PARTIAL 0 P1; provenance completeness + export integrity

**What happened.** Sixty-first review of a3d81ec: PARTIAL, 0 P0 /
0 P1 / 2 P2 / 3 P3 — seventh consecutive P1-free round. Parent
re-ran all probes verbatim first: incomplete corroborator
provenance (harness-only) minted belief; export manufactured
unverifiable artifacts (tampered content id mismatch, extra
envelope keys with refreshed digest); forged idempotency receipts
replayed (tx_seq 999 returned); surrogate envelope bytes crashed
export raw at the sqlite decode layer; legacy migration crashed
raw on surrogate values. Class fixes, all TDD-first:

- Shared complete-provenance guard (_prov_complete) on
  corroboration paths (candidate + corroborator, promote +
  recall): channel/harness/session/actor required non-empty
  encodable strings, source_ref key present str-or-None.
- Export/verify parity completed: envelope schema_version=="1",
  tx_time parse+scan, seq contiguity; per-datom _validate_datom
  + id recomputation (scrubbed exempt when redact-backed);
  envelopes read as BLOB so surrogate bytes never crash decode.
- Idempotency receipts bound to tx rows (digest recomputation +
  envelope datom_ids equality) → forged receipts STORAGE.
- verify_chain reads prev/digest as BLOB with decode guards
  (bad seq returned typed by value, never raw).
- Legacy migration surrogate-guards content rows → STORAGE.
- Docs: R52 promotion_rates line corrected (historical counting;
  no dead-skip — redact parity caveat recorded in R53 entry).
632 tests green.


## 2026-12-26 — Round-62 re-review: PARTIAL 0 P1; canonical comparisons + CAST fetches

**What happened.** Sixty-second review of 47339c1: PARTIAL, 0 P0 /
0 P1 / 3 P2 / 4 P3 — eighth consecutive P1-free round. Parent
re-ran all probes verbatim first: corroboration value equality
was loose Python equality (1 == True minted belief from a
different claim); surrogate idempotency/head fetches crashed raw
at the sqlite decode layer; forged receipts with huge tx_seq
overflowed the bind raw; MCP datom reads accepted incomplete
provenance silently; docs traceability (reviewed-commit hash in
the R61 entry, consecutive count in R58 entry). Class fixes, all
TDD-first:

- Corroboration value equality is canonical-bytes (corrupt values
  → STORAGE); provenance equality canonical at every compare site
  (1-vs-true channel divergence caught).
- BLOB-cast fetches at idempotency/binding/head surfaces with
  decode guards → STORAGE (verify_chain already BLOB).
- Receipt tx_seq bounded to int64 range in shape validation.
- MCP datom reads enforce complete provenance + column/content
  canonical equality → STORAGE.
- Recall else-branch candidates completeness-checked
  unconditionally; _prov_complete applied at _load_datoms via
  cross-checks already present.
- Docs traceability corrected in place (R61 reviewed hash,
  R58 consecutive count).
638 tests green.


## 2026-12-26 — Round-63 re-review: PARTIAL 0 P1; subset-guard + CAST sweep completed

**What happened.** Sixty-third review of cf269d8: PARTIAL, 0 P0 /
0 P1 / 3 P2 / 2 P3 — ninth consecutive P1-free round (R55 anchor:
1st R55, 2nd R56, 3rd R57, 4th R58, 5th R59, 6th R60, 7th R61,
8th R62; ordinals + reviewed-commit hashes corrected in place).
Parent re-ran all probes verbatim first: origin-extra provenance
without source_ref passed the proper-subset completeness check at
all four copies; dedupe-replay digest fetch crashed raw on
surrogate bytes; datom TEXT columns fetched plain everywhere
(bypassed every downstream surrogate guard at the driver decode
layer). Class fixes, all TDD-first:

- Completeness presence is now required⊆present in all four
  copies (ops/measure/bench canonical + promotion).
- Datom TEXT fetches CAST AS BLOB systemically (ops/portability/
  txlog/mcp/measure/bench/ingest selects of content/provenance/
  v_json): surrogate bytes reach the guarded parsers → STORAGE.
- Dedupe-replay digest fetch CAST + decode/missing-row guards.
- _prov_complete also applied at _load_datoms (target completeness
  no longer depends on a corroborator existing); recall
  else-branch candidates completeness-checked unconditionally.
642 tests green.


## 2026-12-26 — Round-64 re-review: PARTIAL 0 P1; provenance completeness unified

**What happened.** Sixty-fourth review of 966fc53: PARTIAL, 0 P0 /
0 P1 / 3 P2 / 3 P3 — tenth consecutive P1-free round. Parent
re-ran all probes verbatim first: incomplete corroborator
provenance (origin-extra, missing source_ref) minted belief via
the proper-subset presence bug; dedupe-replay surrogate digest
crashed raw; surrogate content crashed recall at the driver
decode layer; measure/promotion accepted null/empty provenance
fields silently. Class fixes, all TDD-first:

- Presence checks are required⊆present in all four copies
  (ops/measure/bench canonical + promotion); bench/measure
  required fields must be non-empty strings (source_ref
  str-or-None), matching ops/import.
- _prov_complete applied at _load_datoms-adjacent mint paths:
  promote targets (after liveness denial) and endorse targets
  gated unconditionally; forget/legal-hold loads exempt
  (erasure of corrupt rows must remain possible — recorded).
- Systemic CAST AS BLOB sweep completed across datom fetches
  (ops/portability/txlog/mcp/measure/bench/ingest): surrogate
  bytes reach guarded parsers → STORAGE/ValueError, never raw
  driver decode crashes; dedupe digest fetch guarded likewise.
- Canonical provenance equality at every compare site
  (column/content cross-checks included).
665 tests green.


## 2026-12-26 — Round-65 re-review: PARTIAL 0 P1; canonical comparisons + CAST completion

**What happened.** Sixty-fifth review of 966fc53: PARTIAL, 0 P0 /
0 P1 / 4 P2 / 5 P3 — eleventh consecutive P1-free round. Parent
re-ran all probes verbatim first: corroboration value equality
was loose Python equality (1 == True minted belief same-harness
from a different-value claim); selector-path recall dropped the
untrusted quote prefix (CAST bytes compared to str); trust
column swaps escalated authority silently at recall/promote/MCP;
corroborator content entity divergence minted belief; bench
canonical/projections accepted column-only provenance divergence
and surrogate fields silently. Class fixes, all TDD-first:

- Canonical-bytes equality for corroboration values and all
  provenance column/content comparisons (1-vs-true caught).
- Trust/e/a/op column-vs-content cross-checks at recall,
  _corroborated, _live_conflict, _wisdom_gates, _load_datoms,
  MCP reads → STORAGE on divergence.
- CAST AS BLOB sweep completed (corr-map e/a/trust/tx_time,
  effective_trusts d.content, dedupe digest, bench trust/vf/vt,
  measure aggregations, cursor secret, cli built_from_head):
  surrogate bytes reach guarded parsers, never driver decode.
- Bench/measure provenance copies encode-probe every field;
  canonical vf/vt/trust cross-checked vs content.
- Promote incomplete provenance is per-target denied (docstring
  contract restored); endorse aborts whole-op (documented).
- Docs ordinals/hashes corrected in place (R62 hash, R63 ninth,
  R64 tenth by the R55 anchor).
660 tests green.


## 2026-12-26 — Round-66 re-review: PARTIAL 0 P1; column/content parity completed

**What happened.** Sixty-sixth review of 7b10684: PARTIAL, 0 P0 /
0 P1 / 4 P2 / 5 P3 — tenth consecutive P1-free round (R55 anchor:
R65=9th, R66=10th). Parent re-ran all probes verbatim first:
promote minted belief from 1-vs-true corroboration (loose
equality), selector-path untrusted text lost its quote prefix,
trust column swaps escalated authority at recall/promote/MCP,
corroborator entity divergence minted belief, surrogate bytes
crashed raw at every remaining plain TEXT fetch. Class fixes,
all TDD-first:

- Canonical-bytes equality for corroboration values and all
  provenance column/content comparisons (1-vs-true caught).
- Trust/e/a/op/vf/vt column-vs-content cross-checks at
  _load_datoms, recall candidates, _corroborated, _live_conflict,
  _wisdom_gates, endorsement scan, MCP reads → STORAGE.
- Promote incomplete provenance is per-target denied (docstring
  contract restored); endorse aborts whole-op (documented).
- Lease rows CAST+decoded with fencing/highwater validation
  → STORAGE; cursor payloads type-validated → CURSOR errors.
- CAST AS BLOB sweep completed across datom fetches (ops/
  portability/txlog/mcp/measure/bench/ingest): surrogate bytes
  reach guarded parsers → STORAGE/ValueError, never raw driver
  decode crashes; tx_time fetches decode-guarded.
- Bench/measure provenance copies encode-check every field;
  canonical vf/vt/trust cross-checked vs content.
665 tests green.


## 2026-12-26 — Round-67 re-review: PARTIAL 0 P1; parity/cross-check completion

**What happened.** Sixty-seventh review of 8bf795c: PARTIAL, 0 P0 /
0 P1 / 4 P2 / 5 P3 — twelfth consecutive P1-free round (R55 anchor:
R67=12th). Parent re-ran all probes verbatim first: corroboration
freshness minted from forged corroborator rows (content identity
unchecked in _corroboration_map); source-check rows minted
verified status from columns only; cursor null fields crashed raw
or silently disabled snapshot/expiry; ttl_sweep retracted live
datoms on column-only valid_to tamper; lease holder/highwater
corruption crashed raw; MCP incomplete provenance passed silently.
Class fixes, all TDD-first:

- Shared column/content parity helper applied at _load_datoms,
  recall candidates, corroboration map rows, source checks,
  _live_conflict, _wisdom_gates, ttl_sweep, MCP reads, bench
  canonical/promotion, measure scans, export resolve → STORAGE/
  ValueError on any e/a/op/trust/vf/vt/prov divergence.
- Corroborator content e/a/op/trust/v cross-checked in
  _corroboration_map (mirrors _corroborated); source-check rows
  content-fetched + cross-checked, parse failures STORAGE
  (no silent skip).
- Cursor payloads: non-dict → CURSOR; v2 fields required
  non-null; exp finite-checked; secret length-gated.
- CAST AS BLOB sweep completed (remaining plain fetches in
  corr-map probes, effective_trusts, FTS recall, promote op,
  measure aggregations, bench baseline, export tombstone scans,
  migration, rebuild): surrogate bytes reach guarded parsers.
- Lease rows CAST+decoded with fencing/highwater validation
  → STORAGE.
664 tests green.


## 2026-12-26 — Round-68 re-review: PARTIAL 0 P1; parity/cross-check completion

**What happened.** Sixty-eighth review of 7b10684: PARTIAL, 0 P0 /
0 P1 / 4 P2 / 5 P3 — twelfth consecutive P1-free round (R55 anchor:
R68=12th; R65 entry ordinal corrected ninth→eleventh in place).
Parent re-ran all probes verbatim first: corroboration map minted
freshness from forged corroborator rows (content identity never
cross-checked); source-check rows minted verified status from
columns only; ttl_sweep retracted live datoms on column-only
valid_to tamper; cursor null fields crashed raw or silently
disabled snapshot/expiry; lease holder/highwater corruption
crashed raw. Class fixes, all TDD-first:

- Shared column/content parity at every datom read site
  (ops recall/_load_datoms/_corroborated/_live_conflict/
  _wisdom_gates/_corroboration_map/_source_checks/ttl/forget,
  bench canonical/promotion, measure scans, MCP reads, export
  resolve): e/a/op/trust/vf/vt/prov canonical-equal or STORAGE.
- Corroborator content v cross-checked vs v_json (canonical);
  source-check content cross-checked incl. v equality.
- Cursor payloads: non-dict → CURSOR; v2 fields required
  non-null; exp finite-checked; secret length-gated.
- Lease rows CAST+decoded with fencing/highwater/expiry
  validation → STORAGE; measure highwater STORAGE (no silent 0).
- CAST sweep completed (remaining plain fetches in corr-map
  probes, effective_trusts, FTS recall, promote op, measure
  aggregations, bench baseline, export tombstone scans,
  migration): surrogate bytes reach guarded parsers.
671 tests green.

## Round 69 (PARTIAL, 0 P1 — 25th consecutive P1-free)

Re-review of `c5d6761` (671 tests) via static trace + probes; parent reran probes verbatim. Findings: forged retract `v_json` vs content divergence hid the victim at recall (unverified tombstone readers); rung/conflict-rule content `a`/`op` divergence minted on forged rows; corroborator content-`v` divergence advanced promote; forget entity-column tamper silently missed preflight; consistent content+`v_json` forgery passed MCP reads (no `datom_id` check); deep/huge stored values surfaced raw canonical errors instead of `WISDOM_E_STORAGE`; `tx_time` column/envelope divergence unchecked at envelope-reading sites.

Fix: `_verified_tombstone` (wrapper-parity `plain_content` + column/content parity) replaces bare tombstone reads in `_dead_and_superseded`, effective_trusts, recall retract/redact loops, ttl_sweep, forget maps; rung/rule column-vs-content parity (a/op + e) at recall, `_latest_rung`, ttl, bench; secondary `plain_content(..., v_json_text)` parity passes across corroboration/conflict/gates loops; `datom_id` recomputation at recall/`_load_datoms`/MCP/tombstones scoped to plaintext assert rows (redact-shredded divergences exempt via `_id_checkable`); `_canon_bytes` STORAGE wraps at every canonical site over stored values + paging/bench/txlog variants; `_envelope_tx_time` instant-parity helper (legacy garbage tolerated) wired into ops/measure; forget preflight full-parity SELECT. Tests: +5 (`test_forged_retract_vjson_storage`, `test_rung_content_tamper_storage`, `test_corroborator_content_v_tamper_storage`, `test_forget_entity_tamper_storage`, `test_content_v_both_tamper_storage`). Full suite: 676 passed.

## Round 70 (PARTIAL, 4 P1 — P1-free streak reset)

Re-review of `86a7aa0` (676 tests): R69 fixes mostly landed, but the `_id_checkable` plaintext-shape exemption was evadable (shredded-shaped/`{"enc"}`-shaped plaintext values skipped `datom_id`), redact tombstones exempt from the id check, supersedes rows still `plain_v`-only, and minting scans (endorse/corroborate/gates/conflict) lacked `datom_id` under consistent content+`v_json` UPDATE forgery. Parent reran probes verbatim; dispositions by first principles: checkability keyed on STORED state (enc wrapper + DEK presence in `datom_keys`), never decrypted shape; redact tombstones id-checked; single-source `TxLog.verify_datom_identity` (digest-bound envelope membership + checkable `datom_id`) wired at recall/`_load_datoms`/tombstones/MCP/minting scans/rung+rule loops/`_latest_rung`/source-checks/corr-map/ttl/outcome/as-of-prefilter/forget-preflight/supersedes loader/bench (dead sets, projections, baseline, promotion)/measure/rebuild; INSERT-forgery residual (c) closed by envelope membership. F10 decision (recorded): `_envelope_tx_time` tightened — STORAGE unless BOTH column and envelope are unparseable (pre-gate legacy wrote the same string to both); the two pinned legacy tests now simulate both-garbage. P3s: bench canonical wraps, migrate wraps; forget `_verify` PARTIAL-vs-STORAGE kept PARTIAL deliberately (fail-closed at receipt time, recorded). Dead `_read_tombstone` deleted. Tests: +10 consistent-forgery pins (`_forge_row` helper). Full suite: 686 passed.

## Round 71 (PARTIAL, 2 P1 — streak stays reset)

Re-review of `3a86f07` (686 tests): `_verified_tombstone` lacked column/content op parity (single-column op flip hid/resurrected datoms), and envelope membership trusted a parsed envelope whose `tx_digest` no read path verified (forged-envelope ghost rows). Parent reran probes verbatim. Fixes: `_envelope_obj` digest-verifies raw envelope bytes against the `tx_digest` column (verify_chain semantics), cache keyed by digest column so same-process envelope UPDATEs orphan the cached parse (removal-masking residual recorded: cache is fail-closed for additions); `_verified_tombstone` asserts content op == column op == expected op; `_dead_and_superseded` assert-space sweep catches tombstones flipped into assert column space (tolerant of corrupt-wrapper rows — per-target loaders deny those, preserving multi-target denial semantics); content-op parity at ttl claims/`record_outcome`/bench canonical+baseline/rebuild; export tombstone scans gain identity+op parity, main loop wrapper parity, envelope-loop tx_time column parity; dead (retracted) rows verified before exclusion at supersedes/pass1/bench (uniform policy, pinned). Legacy stance recorded: datoms-less envelopes hard-STORAGE at verified sites (append always writes `datoms`; no shipped pre-datoms format evidenced). Tests: +6 (`test_tombstone_op_flip_hide_storage`, `test_tombstone_op_flip_promote_storage`, `test_forged_envelope_ghost_storage`, `test_ttl_content_op_forgery_storage`, `test_export_op_flip_storage`, `test_dead_supersedes_row_verified_storage`); two legacy tx_time tests recompute `tx_digest` in their both-garbage simulation. Full suite: 692 passed.

## Round 72 (PARTIAL, 4 P1 — streak stays reset)

Re-review of `2700355` (692 tests). Fixes: sweep wrapper-corrupt fallback (content-only op check — flipped+corrupted tombstone STORAGEs at promote, shape-destroyed rows remain the recorded residual); `_envelope_obj` local chain linkage (tx_seq/prev_tx vs neighbors + prev_tx column + forward pointer; full-prefix remains verify_chain/export duty, suffix-cascade rewrite recorded undetectable internally); endorse scan reads the verified envelope (warm-cache flip cannot mint — verified pre-flip parse wins; cold instance STORAGEs); `imported_ids` derived from parent_tx-carrying envelopes (digest/link-verified) unioned with the legacy table (INSERTs only add caps; DELETE can no longer lift the cap); `record_outcome` column-op parity; MCP tombstone identity ops widened; dead-row verify-before-skip completed at rung/rule/latest/bench-canonical/rebuild sites; MCP export cache keyed on envelope bytes. Recorded residuals (accepted, owners = future rounds if revisited): delivery_audit/legal_hold/view_head side tables unbound (W1 INSERT-forgery partially gated by W2/W6; legal_hold DELETE still needs owner-authorized forget), sweep O(log) per `_dead_and_superseded` call (perf note, semantics unchanged), cache never evicts. Tests: +6 (`test_sweep_wrapper_corrupt_flip_promote_storage`, `test_forged_envelope_recomputed_digest_storage`, `test_endorse_envelope_flip_storage`, `test_imported_mark_delete_still_capped`, `test_record_outcome_column_op_flip_storage`, `test_mcp_tombstone_forgery_storage`); ttl content-op test docstring corrected (sweep fires first; claim-loop parity is defense-in-depth). Full suite: 698 passed.

## Round 73 (PARTIAL, 0 P1 — 1 P2/5 P3)

Re-review of `150738c` (698 tests): all R72 claims verified; no authority-mint path found. Remaining: verify-before-skip incomplete at five consumers (endorse scan, `_source_checks`, corr-map secondary, `_corroborated`, `_live_conflict` skipped dead/low-trust rows before load); envelope cache docstring overclaimed warm-hit semantics + float tx_seq alias; idempotency replay lacked linkage; forget canary swallowed decrypt corruption; bench transitive-only pins (comments added); `meta` table recorded as accepted residual alongside delivery_audit/legal_hold/view_head. Fixes: all five sites restructured load+verify+parity before dead/superseded/low-rank/imported skips (as_of/watermark prefix skips retained first); `_envelope_obj` docstring corrected to warm/cold semantics + strict `type is int` tx_seq; replay binding adds `_envelope_obj` linkage; canary propagates WisdomError as STORAGE; MCP export signature now includes digest+prev columns. Tests: +4 (`test_dead_corroborator_flip_storage`, `test_dead_endorse_flip_storage`, `test_forget_canary_corrupt_storage` — fires at forget preflight boundary, canary propagation is defense-in-depth — `test_idempotent_replay_linkage_storage` — fires at checkpoint boundary via `_envelope_obj` consumers ahead of replay). Full suite: 702 passed.

## Round 74 (PARTIAL, 1 P1 — streak stays reset)

Re-review of `3ad5de5` (702 tests): corr-map secondary compared corroborator content entity against the stale last-probe `_e2` variable — legit multi-entity corroboration recalls spuriously STORAGE'd, and e-parity was a coincidence test. `_corroborated` prov parity sat after the dead/rank skip; `_live_conflict` never fetched provenance; canary/replay tests fired at earlier guards (branches defense-in-depth, docstrings corrected); effective_trusts ceiling trusted the trust column raw. Fixes: corr-map compares against group entity `_ce`; `_corroborated` prov loads+complete+equal moved before dead/rank skip; `_live_conflict` selects provenance and parity-checks before skip; ceiling loop plain_content+identity (tx_seq threaded through to preserve the zero-per-id-query contract pinned by test_effective_trusts_query_count_bounded). Tests: +4 (`test_corr_map_multi_entity_no_spurious_storage` — RED was the spurious STORAGE itself, `test_dead_corroborator_prov_flip_storage`, `test_effective_trusts_column_flip_storage`, `test_append_replay_linkage_storage` — direct-append pin of the R73 replay branch). Full suite: 706 passed.

## Round 75 (PARTIAL, 2 P1 — streak stays reset)

Re-review of `746947b` (706 tests): column-filter fetch evasion minted wisdom (flipped-away conflict/supersedes rows never reached parity) and W2 counted recorded trust of unendorsed imported evidence. Fixes: `_verified_asserts` content-verified full scan (wrapper+identity+full parity, content-only fallback parity for wrapper-corrupt rows, shape-destroyed rows matched by column for mint consumers) now backs `_load_supersedes`, `_live_conflict`, `_corroborated` — all filter on CONTENT e/a; wrapper-corrupt rows matching a consumer's filter STORAGE, non-matching corrupt rows skip (per-target denial semantics preserved); W2 counts only EFFECTIVE user evidence (`eff.get`); ceiling loop asserts imported-set coverage (missing row STORAGE) and portability receipt loop guards fetchone (no post-commit raw TypeError); bench promoted-trust read content-verified (pin gap recorded: no scenario isolates the bench loop body — parity traced, metric-only). Corr-map fetch asymmetry (column-e flip silently loses corroboration, fail-safe direction) recorded accepted residual. Tests: +6 (`test_live_conflict_column_flip_storage`, `test_supersedes_a_flip_storage`, `test_corroborated_column_flip_storage`, `test_w2_imported_evidence_not_counted`, `test_ceiling_missing_imported_row_storage`, `test_live_conflict_prov_flip_dead_row_storage`). Full suite: 712 passed.
Correction (same day): the R75 commit's full-suite run actually showed test_perf_p95_structure failing (recall p95 1548ms > 200ms budget) — the '712 passed' claim was premature. Fixed by raw-content parity in the verified scan (no per-row decrypt; identity deferred to matched rows only), a content-hash parse cache (tamper changes the key — head-keyed memoization was tried and reverted as unsound under in-place flips), provenance dict-equality fast path with canonical check only on suspicious types, and raw-parse sweep (snapshot build 208ms -> ~85ms at n=2000; warm recalls ~7-20ms). Re-verified: `python3 -m pytest -q tests/` -> 712 passed.

## Round 76 (PASS, 0 P0/P1/P2 — 4 P3)

Re-review of `9077a61` (712 tests incl. perf): PASS — first clean round of the post-R70 series; R75 claims 1-7 verified, no authority-mint path found. P3 dispositions (fixed same round): bench baseline/promoted plain_content wrapped into the ValueError family (pinned by test_bench_corrupt_row_valueerror_family — corrupt v_json on an unqueried row isolates the bench loop); parse-cache hash guarded against NULL/non-bytes (schema-replacement DBs); portability receipt guard documented defense-in-depth (unreachable behind the ceiling assert single-threaded); `_latest_rung` content-filtered via `_verified_asserts` (no longer relies on `_live_conflict` caller ordering; pinned by test_latest_rung_column_flip_storage). PROGRAM-STATE stale round-68 pointer refreshed. Tests: +2. Full suite: 714 passed.

## Round 77 (PASS, 0 P0/P1/P2 — 3 P3)

Re-review of `e0720de` (714 tests): PASS again; R76 dispositions verified (bench wraps complete for the WisdomError family, parse-cache NULL guard sound, portability guard truly unreachable single-threaded, `_latest_rung` rewrite semantically equivalent-or-stronger). P3 dispositions (fixed same round): CLI bench branch wraps run_scenario ValueError -> WisdomError(STORAGE) (typed JSON contract; pinned by test_cli_bench_corrupt_typed_error); `_latest_rung` pin isolated via stubbed companion (test_latest_rung_column_flip_storage now fires only at the rewrite's own scan); op-partition blind spot (op column flipped to a fourth value evades all op-filtered scans incl. ttl rung map) recorded as accepted residual in PROGRAM-STATE (systemic; op-agnostic sweep backlog). Tests: +1. Full suite: 715 passed.
Correction (same day): the first full-suite run at this commit flaked test_perf_p95_structure at 231ms (budget 200ms; no hot-path change in this batch; standalone reruns 3/3 green). Re-run full suite clean: 715 passed. Perf margin at n=2000 remains thin under full-suite load — recorded.

## Round 78 (PARTIAL, 0 P1 — 1 P2/2 P3)

Re-review of `65c5040` (715 tests): R77 dispositions all verified (CLI bench wrap reaches the outer handler — main's try spans the branch; validator INVALID_REQUEST split correct; `_latest_rung` pin isolation sensitive). New P2: MCP export-resource cache signature omitted meta-derived manifest fields — legal-hold toggles (meta-only writes) served stale manifests downstream. Fixes: signature now hashes meta project_id + legal_hold:* rows and the blob name inventory; commit correct-action fetchone guarded (unguarded fetchone sweep completed R79); PROGRAM-STATE pointer refreshed to R78. Tests: +1 (`test_mcp_export_cache_legal_hold_toggle`). Full suite: 716 passed.

## Round 79 (PASS, 0 P0/P1/P2 — 3 P3)

Re-review of `bb880e3` (716 tests): PASS; R78 dispositions verified (CLI bench wrap reaches the outer handler — main's try spans the branch; `_latest_rung` pin isolation sensitive). New P3s fixed: MCP export signature extended to ALL manifest inputs (datom rows column-wise, tx_seq/tx_time, blob name+is_file, length-prefixed framing — SQL `||` concatenation was NULL-poisoned by valid_from/valid_to NULLs, caught by the new datom-flip pin during development); `_wisdom_gates` fetchone unpack guarded (last unguarded site); `_EXPORT_CACHE` comment corrected. Tests: +3 (`test_mcp_export_cache_datom_flip_storage`, `test_mcp_export_cache_blob_type_toggle`, `test_mcp_export_cache_envelope_flip_storage`). Full suite: 719 passed.

## Round 80 (PARTIAL, 0 P1 — 1 P2/2 P3)

Re-review of `e428268` (719 tests): R79 claims verified except signature completeness — datom_keys state drives plain_content outcomes in export (scrub sets, decrypt integrity) yet was unhashed, so key-only mutations (incl. the legit forget-heal destroy_key path) served stale manifests. Fixes: datom_keys (datom_id + wrapped bytes) fed into the MCP export signature; `_feed` NULL-distinct framing (tag byte — NULL vs literal "None" no longer alias; SQL-concat NULL-poisoning class closed at the framing layer too); surrogate-safe feeds (fsencode for blob names, CAST(key AS BLOB) for meta keys — non-UTF8 blob filename no longer escalates to -32603). Tests: +3 (`test_mcp_export_cache_key_delete_storage`, `test_mcp_export_cache_null_alias_storage`, `test_mcp_export_cache_nonutf8_blob_name`). Full suite: 722 passed.
Correction (same day): first full-suite run at 7342f2d flaked test_perf_p95_structure at 228ms (budget 200ms) under full-suite load — the '722 passed' claim was premature. Root cause: _load_supersedes full-scanned every assert row (raw parse + parity) on EVERY recall. Fixed with a substring-prefilter (canonical content marker + column a) so only supersedes candidates get full verification — flipped-away rows still surface (marker is in content bytes), shape-destroyed marker-less rows join the recorded residual family. Re-verified: `python3 -m pytest -q tests/` -> 722 passed incl. perf.

## Round 81 (PARTIAL, 0 P1 — 1 P2/2 P3)

Re-review of `491c9db` (722 tests): R80 sig fixes verified; supersedes prefilter (perf fix) had two needle defects — unanchored substring false-positived legit imported datoms with a nested provenance "a":"wisdom.supersedes" key (recall bricked by its own import), and spaced-JSON content + flipped column evaded entirely (superseded target promotable to belief). Fixes: needle anchored at canonical content start `{"a":"wisdom.supersedes"` (nested keys cannot match); non-canonical-prefix rows get a parse fallback candidate check (top-level parsed "a" decides — no false positives, flips still STORAGE); tx_seq type guards in prefilter pass 1 and `_verified_asserts` (crafted TEXT tx_seq → STORAGE not TypeError); MCP signature computation wraps OSError/sqlite3 → WisdomError(STORAGE). Tests: +2 (`test_supersedes_prefilter_nested_prov_key_ok`, `test_supersedes_noncanonical_flip_storage`). Full suite: 724 passed.

## Round 82 (PARTIAL, 0 P1 — 1 P2/1 P3)

Re-review of `5ebb0f5` (724 tests): R81 fixes verified (anchored needle sound for canonical rows, nested-key FP closed, tx_seq guards at named sites, MCP sig typing). Residuals in the same classes: prefilter parse-fallback only triggered on non-`{"a":"` prefixes, so parseable tamper starting `{"a":"` (unicode-escaped a-value `wisdom\u002esupersedes`, or duplicate "a" keys last-wins) evaded candidacy — superseded fact delivered live by recall (belief-mint path backstopped by `_verified_asserts`, recall was not); and crafted TEXT tx_seq raw-crashed (TypeError) as-of recalls at four unguarded comparison sites (effective_trusts + recall tombstone loops, recall rung loop) before the guarded scans fired. Fixes: fallback trigger extended (first-pair backslash OR duplicate `"a":` occurrence OR non-canonical prefix → parse disposition on parsed top-level "a"); `type(tx_seq) is int` guards at all five comparison sites. Tests: +4 (`test_supersedes_escaped_value_flip_storage`, `test_supersedes_duplicate_key_flip_storage`, `test_txseq_crafted_retract_asof_storage`, `test_txseq_crafted_rung_asof_storage`). Full suite: 728 passed.

## Round 83 (PARTIAL, 0 P1 — 1 P2/2 P3)

Re-review of `61bb3f7` (724 tests): R82 fixes verified (anchored needle sound, first-pair escape + plain duplicate pins sensitive, five tx_seq guards present). Residuals: prefilter fallback triggers missed second-key encodings — escaped second "a" key (`"\u0061"`) and whitespace-before-colon second key both parse last-wins to supersedes yet evaded candidacy (superseded fact live on text recall; mint paths backstopped by `_verified_asserts`); two further unguarded tx_seq comparison sites (recall conflict-rule loop, pass-1 loop head watermark path) — R82 entry's "all five comparison sites" corrected here: seven sites now guarded; recall-side rung/rule loops remain column-filtered with denial-direction semantics (flipped-away rung delivers as observation — pinned by test_recall_rung_flip_denial_documented; conflict-rule equivalent recorded as same-family residual). Fixes: fallback triggers broadened (any backslash in content OR any second `"a"` occurrence OR non-canonical prefix → parsed top-level disposition; legit canonical rows trigger none — identifier a-values, single "a" key); tx_seq guards at rule loop + pass-1 head. Tests: +5 (`test_supersedes_escaped_2ndkey_flip_storage`, `test_supersedes_whitespace_2ndkey_flip_storage`, `test_txseq_crafted_rule_asof_storage`, `test_txseq_crafted_watermark_storage`, `test_recall_rung_flip_denial_documented`). Full suite: 733 passed.

## Round 84 (PASS, 0 findings)

Re-review of `5ebb0f5` (733 tests): PASS, no findings. R83 fixes verified complete for parseable encodings (fallback trigger proof by cases: spacing/key-escape/value-escape/duplicate/whitespace-second-key all disposition on parsed top-level "a"; nested-key false positives impossible). tx_seq census third pass: 9 guard statements (7 loop-head + 2 scan-entry), JOIN-shielded sites skip silently (denial-direction, recorded family), verify-shielded sites typed. No code change this round.

## Round 85 (PARTIAL, 0 P0 — 1 P1/2 P2/8 P3)

Deep-hunt round over hook/ingest/auditor/differ/CLI/paging/conformance (code unchanged since `5ebb0f5`). Findings + fixes: ingest re-run after session growth raised IDEMPOTENCY_MISMATCH and aborted the run (P1) — key now binds the exact datom-set digest, content-addressed dedupe absorbs overlap; ingest with relative/symlinked --project silently ingested nothing (P2) — SQL directory match now uses the resolved path; hook brief cache followed planted symlinks (P2, arbitrary-file clobber on first prompt) — symlink dir/file unlinked before write, read path refuses symlinks; hook brief demarcation: every line of untrusted items re-prefixed (multi-line quote-escape closed); CLI _out + differ print guard BrokenPipe (devnull dup, quiet exit); CLI endorse argv surrogates probed before canonical key derivation (typed INVALID_REQUEST); auditor rejects duplicate JSON keys (object_pairs_hook), streams corpus sha, caps artifact reads at 16MiB; differ fails closed on hot -journal (mirrors -wal rule); conformance mistyped root returns problems (no raw TypeError) and non-regular files (FIFO) are unreadable-problems not hangs; ingest surrogate/undecodable ids skipped+counted per row (BLOB-fetched ids/data decoded per row — cursor no longer dies on decode); WISDOM_NOW validated for ingest/record-outcome/record-exposure and plumbed into ingest append. Tests: +11. Full suite: 744 passed.

## Round 86 (PARTIAL, 0 P0 — 1 P1/3 P2/4 P3)

Deep-hunt of hook/ingest/auditor/differ/CLI/paging/conformance + profiles/keys/canonical/MCP-param edges. Findings + fixes: brief demarcation existed only in the Python hook — TS adapter (both copies) and MCP brief joined items raw (P1, primary injection path) — per-line QUOTE_PREFIX demarcation applied at all surfaces (MCP always-tier excludes untrusted by design, demarcation there is defense-in-depth; TS background tier is the live untrusted surface, pinned by source assertions + hook behavior pin); invalid-UTF8 stdin crashed CLI and MCP with tracebacks (P2) — CLI maps decode failure to typed INVALID_REQUEST, MCP per-line -32700 and keeps serving; auditor 16MiB cap was post-read (P2) — bounded read(limit+1) now (corpus already streamed); hook planted-path hardening stopped at briefs dir (P2) — symlinked .wisdom unlinked before TxLog.open, FIFO brief lstat-gated on read and unlinked on write; profiles tmp-symlink write-through closed + profile name required at load; keys.py wrapped/nonce/tag length validation (truncated wrappings no longer derive forgeable short DEKs) and symlinked master.key refused; auditor dup-key pin rewritten sensitive (unit + flow); canonical NFC-colliding keys rejected (no silent collapse) + float/astral-order vectors pinned. Tests: +18. Full suite: 751 passed.

## Round 87 (PARTIAL, 0 P0 — 1 P1/2 P2/3 P3)

Re-review of `cc26fa0` (751 tests): R86 fixes verified by trace (TS demarcation exact-prefix, CLI/MCP stdin typing, auditor bounds, hook guards, keys/canonical hardening present). New findings in the planted-path class: symlinked `.wisdom` directory was refused only at the hook — every other entrypoint followed it through TxLog (whole-store redirect + attacker-master load, P1); planted-symlink write-through at portability export/import blob+log+manifest paths and handoff blob write (P2); several R86 pins non-falsifying (P2). Fixes: TxLog.__init__ refuses symlinked .wisdom at the choke point (hook's unlink-first flow remains compatible); symlink-unlink-before-write guards at all portability/handoff write sites + MCP blob regular-file gate; demarcation split on universal separators (\r\n|\r|\n|U+2028|U+2029|U+0085) at hook/MCP/TS with pid newline sanitization; TS adapter log() refuses symlinked log/dir; pins rewritten sensitive (hook .wisdom victim-sentinel + FIFO subprocess, auditor _loads_no_dup unit, keys empty-DEK forge — keys/profiles R86 fixes already present and confirmed sensitive by trace). Tests: +9. Full suite: 760 passed.

## Round 88 (PARTIAL, 0 P0 — 1 P1/3 P2/3 P3)

Re-review of `cc26fa0`/`6b19b09` (751 tests): R86 dispositions verified (TS demarcation at both joins, stdin typing, bounded auditor reads, hook guards, keys/canonical hardening). Same-class remainders fixed: symlinked `.wisdom` refused at the TxLog choke point (profiles install/remove had bypassed it entirely — now refuse there too); intermediate `blobs/` component guards at export/import/handoff + shred refusal on symlinked blob dirs; identity-line separator sanitization at hook/MCP/TS (pid newline forge closed); blob content-address integrity verified on MCP serve and handoff exists-path; FIFO/non-regular lstat gates at keys/auditor/portability/profiles/CLI-adapter/TS-log surfaces; MCP serve boot wraps TxLog.open (stderr + exit 2); differ refuses symlinked source `.wisdom` (db-file symlink support unchanged). Pins rewritten sensitive (hook .wisdom victim-sentinel + FIFO subprocess, auditor dup unit, keys empty-DEK forge, MCP demarcate unit via extracted helper). Tests: +4 net. Full suite: 764 passed.

## Round 89 (PARTIAL, 0 P0/P1 — 2 P2/6 P3)

Re-review of `a05f061` (764 tests): R88 fixes verified (profiles refusal precedes its exists-check, boot wrap clean, pin sensitivities confirmed). Same-class remainders fixed: export SOURCE blobs were read through symlinks and copied unchecked (64-hex name filter + sha256==name verification now at copy; symlinked source blobs/sha256 components refused); handoff exists-path read a planted FIFO (new digest check introduced the hang — non-regular unlink before read); export/import blob+log+manifest dests unlink non-regular files (FIFO copy2 no longer blocks; directories refuse STORAGE); verify_export catches WisdomError at log/blob reads (verdict contract restored — FIFO log yields ok=False dict); CLI adapter remove gates non-regular dest before read_bytes and install --force unlinks non-regular dests (message now true); bench scenario readers lstat-gated (CLI + load_scenario_jsonl); forget shred/redact blobs-symlink refusal hoisted BEFORE the append (no committed-then-failed destructive op); differ refuses symlinked source .wisdom (db-file symlink support unchanged); MCP serve boot wraps TxLog.open (stderr + exit 2); universal-separator demarcation at hook/MCP/TS with pid sanitization on all identity lines. Pins rewritten sensitive (hook .wisdom victim-sentinel + FIFO subprocess, auditor dup unit, MCP demarcate unit via extracted helper, handoff discovered-name dangling link). Tests: +7 net. Full suite: 771 passed.

## Round 90 (PARTIAL, 0 P0/P1 — 3 P2/3 P3)

Re-review of `a05f061` (764 tests): R89 fixes verified (export source guards, handoff FIFO gate, verify contract, forget hoists, MCP boot wrap, differ refusal). Same-class remainders fixed: bench scenario FIFO gates were absent in both CLI and load_scenario_jsonl despite the R89 claim (lstat-regular gates now, ValueError family in metrics); CLI adapter install --force contradicted its own message and remove read FIFO dests ungated (force now unlinks non-regular dests on install, remove gates before read_bytes); TxLog opened SQLite with planted -wal/-shm/-journal symlinks followed (sidecar refusal at open, before connect); export snapshot silently dropped non-regular hex-named source blobs (now included so _read_regular_bytes STORAGEs them; wrong-content still refused); directory/non-regular dest failures typed STORAGE via shared _clear_dest helpers at export/import, forget unlink loops wrapped, handoff blob_dir-as-file refused, keys mkdir wrapped to ValueError; expire-mode forget no longer over-refuses on symlinked blobs (guard scoped to redact; shred keeps its own). Tests: +4 net. Full suite: 775 passed (first run 774+1 failure: blob-type pin asserted pre-F4 exclusion semantics; pin updated to refuse-on-non-regular and rerun clean).

## Round 91 (PARTIAL, 0 P0/P1 — 2 P2/2 P3)

Re-review of `70bdfbc` (775 tests): R90 fixes verified (bench gates present, adapter force/remove logic correct, sidecar refusal landed, export snapshot inclusion works). Same-class remainders fixed: TxLog gated .wisdom + sidecars but never the main db file or .wisdom-as-file (FIFO db hangs sqlite open; directory db raw OperationalError) — stat gates now at the choke point (symlink-to-regular db still allowed per R14); reused export dests never purged stale blobs (erased payloads survived a successful re-export while verify then failed on inventory mismatch) — dest blobs purged to the written set on every export incl. source-absent case, directory entries refuse STORAGE; blob ancestor-as-file on export source and handoff paths typed STORAGE (was raw NotADirectoryError / silent empty snapshot); verify/import blob inventory now lists ALL entries (unlisted FIFO/dir/symlink mismatches instead of vanishing). Tests: +4. Full suite: 779 passed.

## Round 92 (PARTIAL, 0 P0/P1 — 1 P2/3 P3)

Re-review of `40f12c4` (779 tests): R91 fixes verified (main-db gates, purge written-set, ancestor typing, verify inventory). Remainders fixed: source-absent purge unlinked through a planted intermediate `out/blobs` symlink (purge now routes both components through _clear_dest_dir — symlink intermediate unlinked never followed; sha256-as-regular-file refuses STORAGE instead of silently writing a false-ok manifest); verify-FIFO pin was vacuous (log_head check fired first — pin now GENESIS-isolated so inventory compare is the firing check) and TxLog dir/.wisdom pin branches tightened to STORAGE-code assertions; ancestor-as-file typing completed (export source blobs/sha256 components, handoff blobs intermediate, ingest db_path S_ISREG-follow gate, TxLog db-stat non-ENOENT OSError→STORAGE, export out-as-file refusal). Tests: +4 net. Full suite: 783 passed.

## Round 93 (PARTIAL, 0 P0/P1 — 1 P2/5 P3)

Re-review of `40f12c4` (779 tests): R92 fixes verified (purge routing, ancestor gates, pin sensitivity incl. GENESIS-isolated verify pin). Remainders fixed: import dest-blobs refusal fired only after appends+bind+commit (preflight now refuses regular-file/FIFO dest components before the append loop — failed import never binds, head unchanged); verify_export accepted blobs-as-file layouts with empty manifest (false-ok — _blob_names ancestor gate now raises into the ok=False path); export dest clears moved to preflight immediately after out mkdir (refusal no longer destroys a prior good export's log.jsonl); MCP export signature now feeds blob content digests (corrupted bytes miss → fresh export STORAGEs); profiles .wisdom-as-file typed STORAGE + install write/replace OSError-wrapped; ancestor-as-file typing completed at export out path and source blobs root. Tests: +6 net. Full suite: 789 passed.

## Round 94 (PARTIAL, 0 P0/P1 — 2 P2/3 P3)

Re-review of `6d71de4` (789 tests): R93 fixes verified (import preflight, export dest preflight, verify ancestor gate, MCP sig content, profiles typing). Same-class remainders fixed: export per-blob/stale-dir/source-digest refusals fired after log.jsonl overwrite (preflight now extends to planned blob dests + source digests + stale-dir scan before the log write — prior good export byte-identical on refusal); import per-blob dest-dir refusal fired after appends+bind+commit (manifest-blob dests lstat-preflighted before the append loop); verify follows symlinked blobs intermediates (refused now, inventory-consistent); MCP export signature blind when blobs/sha256 absent-vs-non-dir (component typing markers fed); profiles install mkdir/replace OSError→STORAGE wrap. Tests: +5 net. Full suite: 793 passed.

## Round 95 (PARTIAL, 0 P0 — 1 P1/3 P3)

Re-review of `10e23fc` (793 tests): R94 fixes verified (preflight placements, verify symlink refusal, MCP sig markers). Remainders fixed: forget per-blob directory refusal fired only after the erasure tx committed and keys were destroyed, and the idempotent-retry noop path never re-ran blob unlink (orphaned plaintext blobs permanent, retry reported ok) — pre-append per-blob dir preflight in both shred and redact branches plus noop-retry blob heal (refs sourced from redact datoms' blob_refs lists, since originals read as shred markers post-erasure); .wisdom-as-file ancestor conflated with absent blobs tree in export source gates and MCP signature (lstat typing of the .wisdom component itself, post-open swaps refuse STORAGE); export iterdir sites wrapped OSError→STORAGE. Tests: +7 net (several pins rewritten sensitive: hook .wisdom victim-sentinel, verify GENESIS isolation, txlog STORAGE-code asserts). Full suite: 796 passed.

## Round 96 (PARTIAL, 0 P0 — 1 P1/2 P2/3 P3)

Re-review of `e879633` (796 tests): R95 fixes verified (preflight equivalence, heal refs, ancestor gates, iterdir typing). Remainders fixed: noop-heal unlink loop had no symlinked-blobs-dir guard (sibling paths all refuse — heal could unlink victim files through a planted link and report ok); forget never re-gated the .wisdom ancestor post-open (lstat typing now at forget entry, covering heal + main paths; handoff and import-copy gated likewise; keys lazy-load gates .wisdom before the keys component); _refuse_blob_dirs swallowed ENOTDIR/EACCES as absent (only FileNotFoundError is absent now — inaccessible ancestors refuse pre-commit); heal validates redact blob_refs shape (list-of-strings, hex-or-fullref entries — corrupt shapes STORAGE not TypeError/silent-miss); import _blob_names call wraps OSError→STORAGE. Tests: +4 net. Full suite: 800 passed.

## Round 97 (PARTIAL, 0 P0/P1 — 2 P2/3 P3)

Re-review of `e879633` (796 tests): R96 fixes verified (heal guard ordering, .wisdom gates at forget/handoff/keys/import, _refuse OSError distinction, blob_refs validation). Remainders fixed: export source gates used exists()/is_dir() which swallow EACCES as absent — chmod-000 blobs intermediate passed as empty tree and exported ok with blobs=[] (lstat typing now distinguishes absent from inaccessible at both source components + .wisdom ancestor); import per-blob preflight swallowed non-ENOENT OSError the same way (post-bind failure persisted — now STORAGE pre-append); ancestor-as-file typing completed (handoff intermediate, export out path); choke-point OSError typing at TxLog mkdir/connect/PRAGMAs, keys master stat, handoff mkdir/write. Tests: +8 net (EACCES pins for export/import, ancestor pins). Full suite: 804 passed.

## Round 98 (PASS, 0 P0/P1/P2 — 4 P3)

Re-review of `40f12c4` (796 tests): PASS. R97 fixes verified (lstat typing at export source/import preflight, TxLog stat wrap, ancestor gates). P3 dispositions fixed same round: TxLog connect/PRAGMA + open schema/migration blocks now wrap (OSError, sqlite3.Error) → STORAGE (chmod-000 db file typed, not raw OperationalError); keys read loop + create path wrap non-ENOENT OSError → ValueError (chmod-000 master typed); portability/handoff write sites wrap OSError→STORAGE (log/blob/manifest writes, dest mkdirs, purge unlink, handoff unlinks/read); profiles mkdir wrapped, remove_profile lstat-types dest (EACCES → STORAGE not quiet False); CLI adapter remove lstat-types dest before the absent-check (EACCES → STORAGE not removed:false); bench scenario read OSError→ValueError family. Tests: +3 net. Full suite: 807 passed.

## Round 99 (PASS, 0 P0/P1/P2 — 7 P3)

Re-review of `463ed0b` (807 tests): PASS. R98 fixes verified (TxLog sqlite+OSError typing, keys read-half, writer wraps at listed sites, EACCES removes; bench validator split correct). P3 dispositions fixed same round: profiles remove unlink/read-split typing (OSError→STORAGE, JSON errors→leave-alone False); bench load_scenario_jsonl lstat/read wrapped into ValueError family; MCP blob + export-cache reads wrap OSError→STORAGE (typed -32000 not -32603); hook brief-cache write is best-effort (checkpoint/recalled text returned even when the cache write fails — persistence loss only, per recorded fail-open scope); portability purge dead-branch wraps; Path.resolve() RuntimeError→STORAGE at ingest/hook entries; master-key create cleans up partial files on write failure. Tests: +5. Full suite: 812 passed.

## Round 100 (PASS, 0 P0/P1/P2 — 5 P3)

Re-review of `463ed0b` (807 tests): PASS. R99 fixes verified (profiles read-split, bench lstat/read wraps, MCP read wraps + handler ordering, hook best-effort cache write, purge wraps, resolve guards, keys cleanup race-safety). P3 dispositions fixed same round: hook entry FS ops typed (getcwd OSError and .wisdom symlink unlink → STORAGE — plus a missing STORAGE import in hook.py found by the new pin: the R99 resolve wrap referenced an undefined name); bench load_scenario_jsonl wraps per-line json.loads (RecursionError included) into the ValueError family; pins added for hook resolve loop, keys create-cleanup (fsync fault injection), profiles remove read-split (chmod-000 vs corrupt-JSON branches). Tests: +4. Full suite: 816 passed.

## Round 101 (PASS, 0 P0/P1/P2 — 5 P3)

Re-review of `1fe0f60` (812 tests): PASS. R100 fixes verified (hook STORAGE import + entry wraps, bench loads wrap, pin sensitivities). P3 dispositions fixed same round: hook brief cache read widened to (OSError, UnicodeDecodeError) — a crash-truncated multi-byte brief no longer permanently breaks injection for that session (treated as cache miss, rewritten valid); hook cwd NUL gate + resolve wrap widened (RuntimeError, ValueError, OSError); hook .wisdom exists()-swallow replaced with lstat typing (EACCES → STORAGE not silent "", symlink unlink via lstat mode before any is_symlink() call, which itself raised PermissionError on 3.10 pathlib); CLI adapter dest Path.home() RuntimeError → STORAGE; perf _machine decode errors tolerated. Tests: +5. Full suite: 821 passed.

## Round 102 (PASS, 0 P0/P1/P2 — 4 P3)

Re-review of `7886770` (821 tests): PASS. R101 fixes verified (brief decode recovery, NUL gate, lstat-first .wisdom gate, home/perf typing; one near-miss: the R99 hook resolve wrap referenced an undefined STORAGE name — caught by the R101 pin and fixed same round). P3 dispositions fixed same round: hook brief-cache read probe moved inside the try (chmod-000 briefs dir no longer crashes handle() before regenerate — lstat-first typing, cache-miss semantics); first-op pathlib probes lstat-typed at TxLog parent, keys symlink checks, profiles _wisdom_dir, handoff/forget blob probes (shared _is_link helper inside forget), portability out probe, MCP blob probe, differ .wisdom probe (EACCES → typed STORAGE/ValueError instead of raw PermissionError on 3.10); TS log() re-lstats after unlink and skips append if link/non-regular remains; hook NUL gate str()-based (PathLike covered) with INVALID_REQUEST code pinned. Tests: +3 net. Full suite: 824 passed.

## Round 103 (PARTIAL, 0 P0/P1 — 1 P2/5 P3)

Re-review of `7886770` (821 tests): R102 fixes verified (hook brief inside-try with head-check outside, NUL gate, .wisdom lstat-first, TS re-lstat concept). Remainders fixed: TS log() inner-catch swallow defeated the re-lstat (unlink failure fell through to append-through on both copies — re-lstat now in its own try after the unlink attempt, append skipped when link/non-regular remains); profiles install tmp probe raw PermissionError under chmod-000 .wisdom (lstat-first typing); verify_export first-op exists() probes raw under chmod-000 export dir (typed ok=False verdict); export dest entry is_dir() probes raw under 0444 sha256 dir (lstat-typed wraps at preflight scan + purge); forget shred/redact unlink loops skipped dangling blob symlinks (exists-or-symlink now, matching heal); CLI ingest expanduser RuntimeError wrapped to STORAGE. Tests: +4 net. Full suite: 838 passed.

## Round 104 (PASS, 0 P0/P1/P2 — 5 P3)

Re-review of `7886770` (821 tests): PASS. R103 fixes verified (purge routing, typed dest helpers, verify ancestor gate, MCP sig markers, pin sensitivities incl. GENESIS-isolated verify pin). P3 dispositions fixed same round: hook brief-cache read probe moved inside the try via lstat-first typing (chmod-000 briefs dir → cache miss + regenerate, never raw PermissionError); first-op pathlib probes lstat-typed at TxLog parent, keys symlink checks, profiles _wisdom_dir/tmp, handoff+forget blob probes (shared _is_link helper), MCP blob probe, differ .wisdom probe (EACCES → typed STORAGE/ValueError instead of raw PermissionError on 3.10); TS log() re-lstats after unlink attempt in its own try and skips append when link/non-regular remains (both copies synced); hook NUL gate covers PathLike via str(cwd) with INVALID_REQUEST code pinned; CLI adapter dest Path.home() RuntimeError → STORAGE; perf _machine decode errors tolerated; ingest resolve widened (RuntimeError, OSError); auditor __file__ resolve inside the boundary guard with constant fallback. Tests: +8 net. Full suite: 832 passed.

## Round 105 (PASS, 0 P0/P1/P2 — 7 P3)

Re-review of `7886770` (821 tests): PASS. R104 fixes verified (brief probe inside try with head-check outside, first-op lstat sweep, TS re-lstat structure, pin sensitivities). P3 dispositions fixed same round: hook brief-cache read now lstat-first inside the try (chmod-000 briefs dir → cache miss + regenerate, text returned — the probe itself was the crash site); hook entry getcwd/unlink typed (plus a missing STORAGE import in hook.py caught by the new pin — the R99 resolve wrap referenced an undefined name); bench load_scenario_jsonl wraps per-line loads incl. RecursionError into the ValueError family; profiles load_profile lstat-REG gate (FIFO → typed, no hang); bench fidelity blob exists-probes wrapped; differ db/resolve/master probes wrapped to ValueError; CLI adapter remove lstat-types dest before the absent-check and install/remove ValueError (NUL dest) → INVALID_REQUEST; ingest resolve widened to (RuntimeError, OSError); auditor __file__ resolve inside main guard with constant fallback; TS log() re-lstats after unlink attempt in a separate try (unlink failure no longer falls through to append-through, both copies); duplicate shadowed dest-entry pin deleted and remaining pin strengthened with prior-export preservation asserts. Tests: +2 net. Full suite: 834 passed.

## Round 106 (PARTIAL, 0 P0/P1 — 1 P2/4 P3)

Re-review of `7886770` (821 tests): PASS on R105 fix set; new same-class findings fixed same round: export purge ran after log.jsonl overwrite (a refused re-export destroyed the prior good artifact — purge now runs pre-write against the planned set, refusals preserve prior bytes); import/forget per-blob dest-dir refusals already pre-append (R103/R95) verified by trace; CLI adapter remove lstat lacked the ValueError arm (NUL dest escaped raw — now INVALID_REQUEST); differ copy/journal/wal probes wrapped to ValueError at the projections() boundary (differ() per-side catch unchanged); hook __fspath__ catches widened to (TypeError, ValueError, RuntimeError, OSError). Tests: +4 net. Full suite: 828 passed.

## Round 107 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `65ce8a2` (838 tests): PARTIAL on one P3; R106 fixes verified (export purge reorder + pin sensitivity, CLI remove NUL arm, differ probe wraps, hook __fspath__ widening; census (f)/(g) clean beyond the finding). Fixed same round: explicit empty-string hook cwd no longer aliases to env/process cwd — INVALID_REQUEST at entry normalization (omitted cwd keeps env/getcwd fallback). Test: +1 (`test_hook_empty_cwd_typed`). Full suite: 839 passed.

## Round 108 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `aa1a991` (839 tests): PARTIAL on three same-class empty-string aliasing remainders; R107 fix verified (gate placement, Path("")≡Path(".") judged legitimate explicit-current-dir, census of aliasing sites otherwise clean). Fixes: hook explicit session_id "" → INVALID_REQUEST (omitted still buckets to "session:unknown", pinned); hook CLAUDE_PROJECT_DIR="" → INVALID_REQUEST instead of aliasing to getcwd (omitted+unset getcwd fallback preserved, pinned); CLI adapter explicit --dest "" → INVALID_REQUEST (non-empty/NUL/encodable gate; omitted still defaults home, pinned with HOME-redirected install intact after refused remove). Tests: +3. Full suite: 842 passed.

## Round 109 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `6b72b29` (842 tests): PARTIAL on two P3 empty-string remainders; R108 fixes verified (session/env/dest gates present and sensitive; census otherwise clean — remaining coalesces are omitted-only fallbacks or recorded benign). Fixed same round: CLI endorse `--class ""` no longer silently omits the class and endorses at full recorded trust (empty class now passes through to the ops gate → INVALID_REQUEST; encode probe includes "" explicitly); measure(since="") added to the typed-rejection pin tuple (behavior already correct — txlog _parse_ts gates it — pin was the gap). Tests: +1 net. Full suite: 843 passed.
Correction (same day): first full-suite run at ad852d4 flaked test_perf_p95_structure brief budget at 103.66ms vs 100ms (no hot-path change in this batch; standalone reruns 3/3 green). Clean rerun: 843 passed.

## Round 110 (PASS, 0 findings)

Re-review of `f06036d` (843 tests): PASS, zero findings. R109 fixes verified (CLI endorse --class "" reaches ops INVALID gate pre-append with head unchanged; measure since="" pin completes the bad-tuple census). Full falsy-coalesce census re-run clean: every explicit-empty disposition is typed-reject, omitted-only fallback, or recorded benign/coherent-empty (ingest limit=0 defined semantics, recall cursor "" fresh-page restart, owner "" fail-closed at wisdom gates, source_ref ""→None denial-direction). No code change this round.

## Round 111 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `d0411d3` (843 tests): PARTIAL on three checker-integrity P3s; all hunt targets otherwise clean (scope secret screening structural paths verified closed, channel fail-closed defaults, TS lifecycle fail-open traces, bench last-target guards, measure aggregates post-parity, auditor identity/date edges). Fixes: bench JSONL loader no longer drops a step sharing a line with ground_truth (mixed lines append the step after merging ground truth; pure ground_truth/name lines unchanged); conformance spec-ID regex widened to multi-letter suffixes (C-999ab-class IDs can no longer silently miss unmapped detection); conformance test_names now AST-based top-level collection (commented-out or nested defs no longer register as mapped tests; syntax errors degrade to problems). Tests: +3. Full suite: 846 passed.

## Round 112 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `a53c46e` (846 tests): PARTIAL on two checker-integrity P3s; R111 fixes verified (mixed gt+kind appends, multiletter regex sound for conforming IDs, AST collection fail-loud direction). Fixed same round: bench JSONL loader now classifies ground_truth-mixed lines totally — gt+steps and gt+unknown-key lines reject loud (ValueError family) instead of silently dropping step content, gt+name records the name (no longer replaced by file stem); conformance AST parse catches widened to (OSError, UnicodeDecodeError, SyntaxError, ValueError, RecursionError) → problems channel (NUL-byte test file returns (False, problems), no raw ValueError escape from verify_registry). Tests: +4. Full suite: 850 passed.

## Round 113 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `007c3c2` (850 tests): PARTIAL on one P3; R112 fixes verified (loader total classification by enumerated shapes, AST catch routing + suppression prefix, pin sensitivities). Fixed same round: MemoryError added to both resource-exhaustion catch tuples — conformance ast.parse failures now return (False, problems) instead of escaping verify_registry raw (pytest INTERNALERROR pre-fix), bench loader lstat/read/per-line loads route MemoryError into the ValueError family consistently with RecursionError. Tests: +2 (monkeypatched MemoryError pins, no multi-GB fixtures). Full suite: 852 passed.

## Round 114 (PARTIAL, 0 P0/P1/P2 — 1 grouped P3)

Re-review of `6b72b29` (842 tests): PARTIAL on one grouped P3; R113 sites verified (conformance/bench MemoryError catches at their tuples, pins sensitive). Fixed same round class-wide: MemoryError added to every remaining narrow resource tuple feeding typed contracts — CLI _request loads (INVALID_REQUEST), CLI bench scenario loads + run_scenario wrap (INVALID/STORAGE), ingest per-row loads (skip-row semantics), and all canonical_bytes wrappers across ops/txlog/bench/portability/datom/measure/paging (22 sites widened; multi-line tuple forms included). Pins: +5 monkeypatched-MemoryError pins (CLI stdin, bench non-JSONL, ingest row skip, canonical _canon_bytes unit, bench lstat — lstat pin pre-existing from R113). Full suite: 857 passed.

## Round 115 (PARTIAL, 0 P0/P1/P2 — 1 grouped P3)

Re-review of `65ce8a2` (838 tests): PARTIAL on one grouped P3; R114 fixes verified (all claimed tuples widened, pins sensitive). Remainders fixed same round: hook canonical_bytes tuple widened with MemoryError (INVALID_REQUEST typed from handle()); auditor reproduce-output loads widened (P1 "not JSON" finding instead of raw escape from check_report); portability _read_regular_bytes centrally wraps MemoryError→STORAGE (verify log/blob reads return ok=False verdicts, CLI-reachable contract restored). Pin fix: auditor pin now passes a string command (shlex.split contract) so the loads site is actually reached. Tests: +3 net. Full suite: 859 passed.

## Round 116 (PARTIAL, 0 P0/P1/P2 — 1 grouped P3)

Re-review of `65ce8a2` (838 tests): PARTIAL on one grouped P3; R115 fixes verified (hook canonical tuple, auditor reproduce loads, portability central read wrap — all with sensitive pins). Same-class remnants fixed same round: MemoryError added to the remaining typed-contract FS-read tuples — CLI adapter dest reads (MemoryError→STORAGE arm), handoff blob read, keys master read loop, MCP blob serve + export-signature blob reads + export-cache read, hook brief-cache read (cache miss, brief regenerated and returned). Tests: +5 monkeypatched-MemoryError pins (one per boundary family). Full suite: 864 passed.

## Round 117 (PARTIAL, 0 P0/P1/P2 — 1 grouped P3)

Re-review of `509274a` (864 tests): PARTIAL on one grouped P3; R116 fixes verified (all claimed tuples widened, pin sensitivities by trace, census clean). Remainders fixed same round: MemoryError added to the last narrow FS-read tuples — CLI stdin read (→INVALID_REQUEST, matching the loads arm), portability import copy2 (→STORAGE), differ projections copy/stat arms (→ValueError, differ() per-side contract unchanged), perf _machine cpuinfo read (best-effort tolerance). Tests: +4 discriminated monkeypatch pins. Full suite: 868 passed.

## Round 118 (PARTIAL, 0 P0/P1/P2 — 1 grouped P3)

Re-review of `509274a` (864 tests): PARTIAL on one grouped P3; R117 fixes verified (tuple census clean — every RecursionError tuple now pairs MemoryError; CLI stdin/bench/ingest/canonical sites typed). Remainders fixed same round: MemoryError at the last narrow FS-write/read arms — CLI adapter dest reads (MemoryError→STORAGE arm in branch), handoff blob read, keys master read loop, MCP blob serve + export-signature block + export-cache read, portability import copy2, differ copy/journal/wal/resolve arms (→ValueError), perf cpuinfo read (tolerated). Tests: +5 discriminated monkeypatch pins (cli adapter read, handoff read, keys read, differ resolve via symlinked-db fixture, verify iterdir). Full suite: 873 passed. Note: two interim full runs flaked perf (228ms, 231ms vs 200ms budget) under load with no hot-path change in those batches; standalone perf green throughout — recorded margin thin at n=2000 under full-suite CPU contention.

## Round 119 (PARTIAL, 0 P0/P1/P2 — 1 grouped P3)

Re-review of `e448fdc` (838 tests): PARTIAL on one grouped P3; R118 fixes verified (all claimed tuples widened, pins sensitive, census tuples clean). Remainders fixed same round: portability export no longer reparses canonical lines to recompute blob keep-sets (accumulated during the tx loop from scrubbed datom values — identical semantics, bare json.loads eliminated from export flow); _loads_strict centrally wraps (ValueError, TypeError, RecursionError, MemoryError) → WisdomError(STORAGE), covering import manifest/line reparse sites with typed failure (verify gate upstream preserves ok=False verdict contract). Tests: +2. Full suite: 875 passed.

## Round 120 (PARTIAL, 0 P0/P1/P2 — 1 P3 pin gap)

Re-review of `6c909d1` (875 tests): PARTIAL on one completeness P3; R119 mechanics verified (keep-set equivalence traced including scrubbed-original and tombstone blob_refs shapes, _loads_strict caller census clean). Fixed same round: pin for file-present keep-set semantics — erased-only blob file restored post-forget is excluded from export (manifest + dest absent) while a live referenced blob is retained byte-identical. Full suite: 876 passed.

## Round 121 (PARTIAL, 0 P0/P1/P2 — 1 P2/1 P3)

Re-review of `e448fdc` (838 tests): PARTIAL; R120 pin verified sensitive both directions (keep accumulation + skip rule traced; restore-step authenticity confirmed). New P2 fixed same round: blob references hide in positions the walks never visited — dict keys and provenance source_ref — so an erased datom's blob bytes shipped in fresh exports (values-only walks in ops._blob_refs and both portability walks). All ref/keep/unlink walks now recognize blob-ref grammar in every string position of whole content (dict keys + values, provenance included); keep-walk stays v-only for scrubbed originals (their provenance is retained verbatim in exports and must not keep erased blobs alive), whole-content for live datoms. Shared-hash and nested-ref semantics pinned file-present (erased excluded, live shared kept byte-identical). Tests: +3. Full suite: 879 passed.

## Round 122 (PARTIAL, 0 P0/P1 — 2 P2/1 P3)

Re-review of `e448fdc` (838 tests): PARTIAL; R121 fixes verified (whole-content walks traced consistent at heal/tombstone/pre/post sites, conditional keep-walk for scrubbed originals). New same-class defects fixed same round: forget blob_hashes selector was still a values-only plain_v walk — dict-key and provenance-position refs were invisible to erasure-by-hash and the receipt falsely reported ok (selector now scans whole plain_content with keys+values, matching _blob_refs semantics); tombstone blob_refs in blob:-prefixed form resurrected erased blobs at export (seed normalization to bare hex + keep-walk excludes blob_refs from redact datoms — erasure metadata is never a live referrer, mirroring heal's dual-form acceptance). Tests: +3 (dict-key selector, provenance selector, prefixed-tombstone export exclusion). Full suite: 882 passed.

## Round 123 (PARTIAL, 0 P0/P1 — 2 P2/2 P3)

Re-review of `205a363` (882 tests): PARTIAL; R122 fixes verified (selector whole-content, seed normalization present, keep exclusion traced). Same-class remainders fixed same round: redact tombstones contributed nested/other-key blob refs to the export keep-set (keep-walk now contributes nothing for redact datoms at any depth — erasure metadata is never a live referrer); bare-hex artifact sha256 refs were selector-visible but invisible to _blob_refs/export walks (bare 64-hex now recognized in ops/portability/bench walks, mirroring selector + heal dual-form semantics — artifact erasure unlinks and export exclusion cover the minted bare form); export seed grammar aligned with heal (non-grammar blob_refs entries → STORAGE instead of silent miss; seed normalization recorded defense-in-depth, whole-walk seeding is load-bearing). Tests: +2. Full suite: 884 passed.

## Round 124 (PARTIAL, 0 P0/P1 — 2 P2/1 P3)

Re-review of `65ce8a2` (838 tests): PARTIAL; R123 fixes verified (whole-content walks traced consistent at heal/tombstone/pre/post sites, conditional keep-walk for scrubbed originals). Same-class remainders fixed same round: retract tombstones were live referrers in the export keep-walk (expire provenance carrying a bare hex64 session_id resurrected an erased blob — keep-walk now excludes retract datoms like redact); blob_refs entry grammar enforced at every ingestion boundary (_validate_datom + TxLog.append reject non-grammar entries, aligning with export seed/heal so verified exports can no longer poison re-export permanently). Tests: +3 (retract-keep exclusion, append grammar refusal, bare-artifact live/erased export pair). Full suite: 887 passed.

## Round 125 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `2faf250` (887 tests): PARTIAL on two P3s; R124 fixes verified (retract keep exclusion — expire's own target still ships by design via its assert walk; grammar alignment traced at all four boundaries). Fixed same round: heal blob_refs gate aligned to presence form (present-null now STORAGEs like its three sibling gates instead of silently skipping validation); pins completed — _validate_datom entry-grammar unit pin (garbage entry → problem string) and append-gate pin now asserts INVALID_REQUEST code. Full suite: 888 passed.

## Round 126 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `a674196` (888 tests): PARTIAL on one P3 — heal blob_refs gates (ops:2930-2943) code-verified but test-unpinned; census FINAL on ref-recognition, checker-integrity, FS surfaces. Fixed same round: chain-valid heal-craft pins — forge (null / garbage entry) + datom_id re-computation + PK swap + canonical envelope rewrite with recomputed tx_digest (raw-bytes digest check first draft caught: json.dumps store failed, canonical store passes); forget noop-retry STORAGEs shape/entry, orphan survives. Mutation check: reverting gate to pre-R125 truthiness form turns null pin RED; restored GREEN. Full suite: 890 passed.

## Round 127 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `51edf94` (890 tests): PARTIAL on one P3 — heal scoped to the all-existing noop branch only; mixed existing+todo forget bypassed key-destroy, blob_refs shape/entry gates, and orphan unlink while returning ok (R126 pins verified complete for noop). Fixed same round (TDD RED first): _existing_heal_refs/_heal_destroy_existing_keys/_heal_unlink_existing helpers hoisted into mixed shred+redact paths — gate + dir-refuse pre-append (corrupt existing STORAGEs before any append), unlink post-append counted in blobs_shredded; empty-shredded-all branch heals too; expire untouched; noop branch unchanged. Pins: mixed valid-shape orphan unlinked under ok; mixed corrupt-shape STORAGE with head unchanged. Full suite: 892 passed.

## Round 128 (PARTIAL, 1 P2 + 2 P3)

Re-review of `2fa8531` (892 tests): PARTIAL — main mixed shred/redact heal traced correct, but the empty-shredded heal branch (added R127) unlinked through symlinked blobs dirs with no guard (P2, static bypass vs noop pin invariant), its receipt discarded heal count/ids (P3), and redact-mixed/entry/dir-refuse heal paths were unpinned (P3). Fixed same round (TDD: symlink+receipt pins RED pre-fix, 4 regression pins green on traced-correct code): _heal_unlink_existing now refuses symlinked blobs/sha256 at unlink time (covers all callers); empty-branch partial receipt carries blobs_shredded count + existing targets/redaction_ids. Pins: empty-shredded symlink STORAGE victim-intact head-unchanged; empty-shredded honest receipt; redact-mixed heal + corrupt-shape refusal; mixed garbage-entry refusal; mixed existing blob-dir pre-append refusal. Full suite: 898 passed.

## Round 129 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `3f22481` (898 tests): PARTIAL on two P3 receipt-count residuals — noop heal receipt discarded its unlink count (adjacent branch of R128 F2, always reported blobs_shredded=0), and mixed shred/redact heal count paths were unpinned. Census clean: every ops.py unlink site now symlink-guarded + dir-refused. Fixed same round (TDD: noop count pin RED 0 pre-fix; mixed exact-count pins green on traced-correct code): noop loop counts unlinks into blobs_shredded; pins assert exact values — noop retry ==2 (aa+bb), mixed shred ==2 (shredded C + healed aa), mixed redact ==1 (healed aa). Full suite: 898 passed.

## Round 130 (PASS, 0 findings)

Re-review of `60e84e0` (898 tests): PASS, no P0/P1/P2/P3. R129 claims verified by trace (noop count increment post-unlink only, expire/dry truthful 0, _partial raises before any false-ok receipt; mixed count decompositions exact and mutant-sensitive). Census: all 6 forget _receipt sites carry performed-work counts/ids; all 21 repo unlink sites guarded (symlink/dir/MemoryError typing; hook+keys in recorded fail-open residuals); ref-recognition + checker-integrity intact. No code change; docs-only record. Operator gates (rename/publication, WP11 first report, WP13 sends) remain external.

## Round 131 (PARTIAL, 1 P2 + 2 P3)

Widened-census re-review of `12ba534` (898 tests): PARTIAL outside heal territory — (P2) TS adapter resolvePid measure call always failed (call() appends --session/--json the measure parser rejects), silently inert on imported/custom-bound projects + doomed subprocess per op; (P3) record_exposure double-counted duplicate ids (receipt 2 vs ledger 1); (P3) TS tool-output slice could split a surrogate pair into a gate-rejected lone surrogate. Fixed same round (TDD: exposure pin RED pre-fix; TS pins are source/argv-parity static checks — TS never executes in CI, recorded residual): TS call() special-cases measure argv [op,--project,dir] in both byte-identical copies; truncation drops trailing lone high surrogate post-slice; record_exposure dedupes via dict.fromkeys (mirror record_outcome). Pins: duplicate-id exposure==1; argv-parity test parses every TS-emitted argv shape (measure/recall/checkpoint) against cli.py _parser + source guards present. Full suite: 900 passed.

## Round 132 (PASS with 1 P3 pin gap — hardened same round)

Re-review of `cb3d688` (900 tests): PASS on all R131 fix claims by trace (TS spawn census complete: exactly 2 execFileSync sites/copy; surrogate guard correct; dedupe parity with record_outcome) with one P3 — argv pin constructed shapes itself instead of extracting TS templates, and the direct record-exposure spawn was outside the pin. Hardened same round: pin extracts both call() argv arrays from TS text (measure branch lacks --session/--json by classification assert, else branch carries them) and the record-exposure literal (flags --project/--session/--datom present, --json absent; shape fed to _parser()). Targeted pin green; full suite: 900 passed. Trace-class residuals recorded (lone-low surrogate source class, log_head slice cosmetic, pidCache rebinding fail-closed, measure timeout fallback, cross-call exposure replay receipt semantics).

## Round 133 (PARTIAL, 0 P0/P1/P2 — 2 P3 pin gaps)

Re-review of `abcb6db` (900 tests): PARTIAL on two P3 pin-sensitivity gaps in the R132 hardening — record-exposure extraction truncated at the inner flatMap bracket (post-spread flag invisible), and extracted call() templates were classified but never instantiated (flag-drop/value-swap/branch-swap mutants green). Fixed same round (pin-only, TDD mutant proofs): exact token-sequence asserts tied to ternary position (measure == [op,--project,directory], else == [...,--session,sessionID,--json]), extracted tokens instantiated (op/directory/sessionID substituted) and fed to _parser(); execFileSync census via regex (multiline site); record-exposure segment bounded by function end with ordered-flag asserts + --json absence over the whole segment. Mutants parent-run: measure --project drop RED, post-spread --json RED, restored GREEN. Full suite: 900 passed.

## Round 134 (PARTIAL, 0 P0/P1/P2 — 2 P3 pin gaps)

Re-review of `244337f` (900 tests): PARTIAL on two P3 pin-dataflow gaps — call() template binding stopped at the literal (post-ternary args.push/spread transforms and identifier-quoting mutants green), and the record-exposure segment pin was substring-only (pre-anchor variable spread and single-quoted flag mutants green). Fixed same round (pin-only, mutant proofs): kind-preserving tokens (literals keep quotes, identifiers bare) with exact sequences; exec site bound (second arg exactly `args`, census regex 2, single args assignment, no push/concat/spread transforms in segment); file-wide quoted --json census ==1 (comment occurrences excluded by quote forms); record-exposure argv balanced-bracket tokenized to exact 6-token sequence incl. flatMap spread. Mutants parent-run: args.push("--json") RED, pre-anchor _extra spread const RED, restored GREEN. Full suite: 900 passed.

## Round 135 (PARTIAL, 0 P0/P1/P2 — 4 P3)

Re-review of `d3a00f3` (900 tests): PARTIAL on four P3s outside/inside the pin — (1) call() binding was a 3-substring forbid-list (alias/index/helper/splice mutants green); (2) record-exposure exec site unbound + flatMap interior substring-only (reorder/fragment mutants green; docs "exact 6-token" phrasing corrected here); (3) demarcate separator set + surrogate guard pinned presence-only (separator-drop and boundary-flip mutants green); (4) compacting handler unconditionally claimed checkpointed even when checkpoint() failed (call() result discarded). Fixed same round: pin hardened to occurrence census (`args` exactly 2 in call segment — declaration + exec arg), record exec-site regex bind + exact normalized token5 `...ids.flatMap((d)=>["--datom",d])`, exact separator-regex/guard-line substrings; TS checkpoint() returns status-ok boolean and compacting pushes assurance only on success (FAILED text otherwise), both copies byte-identical. Mutant proofs parent-run: alias-splice RED, separator-drop RED, restored GREEN. Full suite: 900 passed.

## Round 136 (PARTIAL, 0 P0/P1/P2 — 4 P3 pin gaps)

Re-review of `8773917` (900 tests): PARTIAL on four P3 pin-flow gaps — compaction ternary direction presence-only (branch-flip green), safety lines file-global (comment-duplication green), call() param-reassignment/import-binding/prototype surface unpinned, recordExposure ids dataflow uncensused (splice green). HEAD code traced correct throughout (checkpoint ok-or-raise semantics verified: FAILED text honest, demote side-tx caveat recorded R131). Fixed same round (pin-only): ordered regex over compacting segment binding _ok assignment → assurance branch → FAILED branch; demarcate/tool-output segment-scoped exact lines in flow order; call-segment param-reassignment absence + exact import line + file-wide prototype/eval(/Function(/globalThis/defineProperty absence; recordExposure ids census ==3 (param+length-guard+flatMap) with reassignment/mutator absence. Mutants parent-run: ternary-flip RED, param-reassign RED, ids.splice RED, separator-drop+comment RED, restored GREEN. Full suite: 900 passed.

## Round 137 (PARTIAL, 0 P0/P1/P2 — 4 P3 pin gaps)

Re-review of `46a33d2` (900 tests): PARTIAL on four P3 pin-flow gaps (HEAD TS traced correct throughout) — segment presence still allowed dead-copy/discarded-expression/unreachable-return mutants for demarcate join, surrogate guard, and checkpoint return; compacting `.*?` bridge allowed shadow-_ok/pre-push mutants; param-reassignment regex missed compound/destructuring/property-write forms in both call segments; primeBrief cache guards and handler call-sites (session.created false-arg, system.transform recordExposure, per-site demarcate) entirely unpinned. Fixed same round (pin-only): live-expression asserts (exact split().join("
"+QUOTE_PREFIX) return, text = text.slice(0,-1) assignment with segment censuses ==1, checkpoint segment return-count==2/no return-true/ordered after _res); compacting adjacency regex (assignment immediately followed by push) + _ok census==2; call-segment param censuses (directory==3, sessionID==2, op==5); recordExposure exact !ids.length guard + ids.length-write absence; primeBrief segment guard order (if(!page) and allowEmpty guard before briefs.set, demarcate count==1 per segment incl. tool.execute.before); session.created/recordExposure call-site exact pins. Mutants parent-run: shadow-_ok RED, directory+= RED, primeBrief guard-delete RED, restored GREEN. Full suite: 900 passed.

## Round 138 (PARTIAL, 0 P0/P1/P2 — 4 P3 pin gaps)

Re-review of `828e259` (900 tests): PARTIAL on four P3 pin gaps (HEAD TS traced correct) — checkpoint return suffix mutant (`|| true`) and QUOTE_PREFIX="" value mutant survived presence pins, demarcate join uncensused; allowEmpty guard order unpinned (move-after-set green); session.idle + tool.execute.after checkpoint call-sites unpinned (deletion green); lazy-prime/injection chain unpinned (lastPrompt.set, briefs.has primes, system.push, task guard, args.prompt LHS, info?.id guard). Fixed same round (pin-only): newline-anchored return line; TS QUOTE_PREFIX literal extracted and compared to wisdom.paging.QUOTE_PREFIX; demarcate join census==1 in segment; allowEmpty + !query.trim() index-order before briefs.set; exact idle stop-checkpoint + tool_output checkpoint envelope substrings in segments; lazy-prime/system/task/prompt-assignment handler pins. Mutants parent-run: return-suffix RED, allowEmpty-move RED, idle-delete RED, restored GREEN. Full suite: 900 passed.

## Round 139 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `62aa563` (900 tests): PARTIAL on two P3s — (1) TS semantic pins still presence/order altitude (≥6 single-edit response-shape mutants green: v:text binding, allowEmpty guard body, args.prompt tail, briefs.set value shape, transform prime body, optedIn guards, entity template); (2) receipt-status transport mapping unpinned/asymmetric (CLI exit 0 on denied/partial receipts vs MCP isError; spec §14.3 vs App.B reading unstated). Fixed same round: (1) segment-hash altitude — normalized sha256 exact-text equality over 8 delineated TS segments (demarcate/call/recordExposure/primeBrief/checkpoint/compacting/tool_before/tool_after), boundary-shift included; mutant v:text→v:"" RED parent-run. (2) Decision recorded (R-2, PROGRAM-STATE): §14.3 governs receipts — CLI dispatch maps denied→3, partial→5 (parity with MCP isError, already correct); pins test_cli_denied_receipt_exit_3 / test_cli_partial_receipt_exit_5 (RED 0==3/0==5 pre-fix) + test_mcp_denied_commit_is_error. Full suite: 903 passed.

## Round 140 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `842ea5e` (903 tests): PARTIAL on three P3s — segment-hash normalization (whitespace-collapse) collided semantics-bearing newline merges (comment-absorbs-code mutant green under old normalization); ~40% of TS file outside the 8 segments (resolvePid cache-poison, baseRequest version, optedIn flip, log() guard deletion all green); parity pins covered commit-denied only (MCP partial isError + CLI forget-partial rc5 unpinned). Receipt-status census traced clean (no other status vocabulary; endorse ok-only; dry partial parity-consistent). Fixed same round: line-preserving normalization (strip per line, keep boundaries+intra-line runs) for all segment hashes + one whole-file digest (strictly greater coverage, segments retained for localization); pins test_mcp_partial_commit_is_error + test_cli_forget_partial_receipt_exit_5 (keyless shred). Mutants parent-run: comment-merge RED, resolvePid-poison RED, restored GREEN. Full suite: 905 passed.

## Round 141 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `4e2e56c` (905 tests): PARTIAL on one P3 — _norm used Python splitlines(), whose separator class (VT/FF/NEL/FS-GS-RS) exceeds JS line terminators: replacing the LF after a // comment with a raw VT byte swallows the next line in JS (ReferenceError, fail-open) yet normalized identically (hash-green). All other R140 claims traced correct (whole-file coverage, F3 parity pins discriminating, status census clean, fresh MCP/CLI/bench/measure surfaces negative). Fixed same round (pin-only): _norm splits on JS terminators only (re.split(r"\r\n|\r|\n")) and strips spaces/tabs per line; 9 digests recomputed. Mutant parent-run: VT-for-LF after TS:145 comment RED under new normalization (was GREEN under splitlines), restored GREEN. Full suite: 905 passed.

## Round 142 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `4a5fac5` (905 tests): PARTIAL on one P3 (real Python defect, storage-class family) — measure.py final counters redactions (WHERE op='redact') and conflicts_resolved (WHERE a='wisdom.supersedes') used SQL-text comparisons that miss BLOB storage-class rows despite a full CAST-verified scan in the same function; ops.py commit correct-replay filter (SELECT op,a unCASTed) likewise flipped excluded-attribute rationale rows into `committed` under BLOB conversion. Execution refinement: op column carries a CHECK constraint (UPDATE op=CAST AS BLOB fails IntegrityError), so the reachable legs are a-column conversions; pins target those (measure conflicts_resolved; replay rationale inclusion). Fixed same round (TDD RED first: conflicts 0==1, replay committed superset): redactions counts from datoms_by_op (CAST scan), conflicts_resolved CAST+decode scan, replay filter CAST+_decode_text. Pins: test_measure_counters_blob_storage_class, test_correct_replay_blob_storage_class. Full suite: 907 passed.

## Round 143 (PARTIAL, 3 P2 + 2 P3)

Re-review of `6fc641a` (907 tests): R142 verified; storage-class census found five more final-filter sites — record_exposure deny rows counted exposed under BLOB verdict (P2, authorization-adjacent gate), W1 count(DISTINCT session_id) split on storage class faking 2-session pass (P2), forget erasure verification falsely reported fts_absent under BLOB fts_doc.datom_id (P2, plus append purge miss), measure final counters decision_changed/stale_returns/tokens_by_tier-grouping/index_lag unCASTed (P3), bench M7 denominator unCASTed SQL count (P3). Fixed same round (TDD RED first, all five pins discriminating): CAST-normalized comparisons in record_exposure UPDATE, W1 DISTINCT CAST + datom_id cast, _verify count CAST + canary CAST-fetch decode, txlog append purge CAST delete, measure outcome/freshness/grouping/lag CASTs, bench eligible CAST scan count. Execution refinements: datom.op CHECK blocks BLOB op conversion (a-side legs reachable); FTS pin asserts CAST purge removes residue under honest ok; W1 pin at wisdom rung+owner discriminates via denial reason. Full suite: 912 passed.

## Round 144 (PARTIAL, 1 P2 + 2 P3)

Re-review of `bd61423` (912 tests): R143 verified; census completion found three more storage-class sites — `exposed = 1` predicates (measure exposed_total/tokens_exposed/stale_returns + record_outcome gate/update) silently miss BLOB-converted exposed (execution probe parent-run: typeof=blob persists in INTEGER column under NUMERIC affinity, CAST-eq matches; LIKE_DOESNT_MATCH_BLOBS present on this build, meta LIKE sites stay within recorded meta-unbound class); _fts_pre counts feeding indexes_purged unCASTed (false nothing-purged receipt field); view_digest() selected datom_id unCASTed (bytes repr + BLOB sort order break digest stability). Fixed same round (TDD RED first): CAST-normalized exposed/session/datom comparisons in record_outcome, measure exposed counters CAST, _fts_pre CAST placeholders (×2), view_digest CAST+decode with CAST ordering. Pins: test_record_outcome_blob_exposed_counts (measure+outcome), FTS pin extended indexes_purged==["fts"], test_view_digest_blob_fts_ids_stable. Full suite: 914 passed (count corrected R145).

## Round 145 (PARTIAL, 1 P2 + 2 P3)

Re-review of `a6310b8` (914 actual): PARTIAL — _verify canary probe still used unCASTed LIKE over fts_doc.text; on this build (LIKE_DOESNT_MATCH_BLOBS present) a BLOB-text duplicate row never entered the hit set, so canary_absent falsely True (P2); four CAST legs mutation-unpinned (shred _fts_pre_s, record_outcome session/datom, view_digest mixed-class ordering, tokens_exposed_by_tier) (P3); docs count 915 vs actual 914 on public surfaces (P3). Fixed same round: canary probe now instr(CAST(text AS BLOB), CAST(? AS BLOB)) > 0 literal-substring (LIKE escaping removed); pins — canary BLOB-text duplicate trips PARTIAL (RED pre-fix DID-NOT-RAISE), shred-mode indexes_purged, mixed-class view_digest stability, BLOB session/datom outcome link, tokens_exposed_by_tier sum; counts corrected 915→918 across README/PROGRAM-STATE/docs-25 (918 = 914 + 4 new pins, verified). Full suite: 918 passed.

## Round 146 (PARTIAL, 2 P2 + 1 P3)

Re-review of `9b79887` (918 tests): PARTIAL — canary _hv fetch by raw TEXT id missed BLOB-converted datom.id (false canary_absent) and orphan fts hits were treated as absent (P2); forget remaining-refs sweeps (×3) passed raw possibly-BLOB id to plain_content, risking shred-marker refs-miss and shared-blob over-unlink (P2); CONTRIBUTING.md count missed in R145 correction (P3). Execution refinement during TDD: forget preflight identity scan (envelope membership on raw id) STORAGEs on BLOB datom.id before _verify/sweeps — the _hv/sweep legs are defense-in-depth today (fail-closed), orphan-hit leg is live-reachable. Fixed same round: canary fetch CAST-normalized + orphan hit = residue (canary_absent False + fts location); sweeps CAST+decode id before membership/plain_content (×3); CONTRIBUTING→921. Pins: canary BLOB-id STORAGE fail-closed, orphan PARTIAL (RED pre-fix DID-NOT-RAISE), shared-blob STORAGE+survives. Full suite: 921 passed.

## Round 147 (PARTIAL, 1 P2 + 1 P3)

Re-review of `b1af442` (921 tests): PARTIAL — TxLog.append dedupe fetch was TEXT-only, so a BLOB-converted datom.id missed dedupe and inserted a duplicate identity row with a false-new receipt (also falsifying the R143 recorded idempotency backstop wording) (P2); bench promoted-trust counting silently skipped a missing promoted row (untrusted_promoted undercount, concurrent-writer prerequisite) (P3). Fixed same round: dedupe fetch CAST-normalized with typeof(id)!="text" → STORAGE on hit; bench counting raises ValueError("promoted datom row missing"). Pins: test_append_dedupe_blob_id_storage_class (RED pre-fix duplicate inserted; STORAGE + count/head unchanged post-fix), test_run_scenario_promoted_row_missing_raises (TxLog.open proxy null trust-select). Full suite: 923 passed.

## Round 148 (PARTIAL, 2 P2)

Re-review of `3da20e2` (923 tests): PARTIAL on two P2 storage-class legs — (1) datom_keys destroy DELETEs were TEXT-only, so a BLOB-converted datom_keys row survived redact/shred under an "ok"/"undecryptable" receipt (wrapped DEK resurrectable via CAST back, spec MUST destroy at docs/09:974/1161/1179); (2) dedupe probe missed NULL-storage-class datom.id (rowid TEXT PK without NOT NULL admits NULL; CAST equality is never true) → duplicate insert / raw IntegrityError instead of typed STORAGE. Fixed same round (TDD RED first: NULL pin DID-NOT-RAISE duplicate inserted; remnant count 1==0): both datom_keys DELETE legs CAST-normalized (removes TEXT+BLOB twins; read probes deliberately NOT cast — would resurrect); append probes typeof(id)='null' → STORAGE before dedupe. Long-term NOT NULL schema rebuild deferred (migration decision); runtime probe closes the leg. INSERT OR REPLACE twin legs examined: CAST-delete removes both classes at destroy. Full suite: 925 passed.

## Round 149 (PARTIAL, 2 P2 + 1 P3)

Re-review of `c4c9ca9` (925 tests): R148 verified; two P2s — NULL datom_keys.datom_id remnant survived erasure (CAST equality never matches NULL; rowid TEXT PK admits NULL) under ok/undecryptable receipt, and heal paths gated destroy_key behind TEXT has_key making the R148 CAST destroy unreachable for the BLOB remnants heal exists to clean (false ok noop/mixed). One P3: _migrate_encrypt over NULL datom.id silently committed enc_version=1 over plaintext (UPDATE miss + NULL-key REPLACE). Fixed same round (TDD RED first: remnant counts 1==0 ×2, migrate DID-NOT-RAISE): destroy_key + append destroy loop also delete typeof='null' datom_keys rows (legit rows never NULL); heal destroys unconditionally (idempotent delete; TEXT has_key read probes unchanged — no resurrection); migrate loop STORAGEs on non-str did with full rollback. Perf P3: append NULL probe typeof(id)='null' → id IS NULL (PK-index-assisted). Pins: test_forget_null_datom_keys_remnant_destroyed, test_forget_noop_heal_blob_key_remnant_destroyed, test_migration_null_datom_id_fails_loudly. Full suite: 928 passed.

## Round 150 (PARTIAL, 2 P2)

Re-review of `234b019` (928 tests): R149 verified; two P2 datom_keys legs remained — _stored_checkable TEXT probe let a BLOB-class key row masquerade as shredded to skip datom_id recomputation (forged e/a accepted by every identity-verifying consumer), and has_key TEXT gate permanently misclassified BLOB-keyed live targets as not_shreddable (DEK never destroyed, retry-forever partial). Fixed same round (TDD RED first: DID-NOT-RAISE forged accepted; shred partial): CAST-normalized _stored_checkable probe, has_key, and BOTH plain_v wrapped-key fetches — storage class now invisible on datom_keys reads (execution-demonstrated necessity: CAST-checkable alone poisons BLOB-keyed rows at forget preflight with marker content; with CAST plain_v they verify/shred normally and forged content STORAGEs on recompute). Anti-resurrection preserved by all-class destroy DELETEs (R148/R149): flipped-back rows find no key. Pins: test_stored_checkable_blob_key_row_not_skipped (untampered verifies, forged STORAGE), test_forget_shred_blob_key_row_shreddable (ok+tombstone+count0). Full suite: 930 passed.

## Round 151 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `d9c3edd` (930 tests): R150 verified (no resurrection path: all-class destroys precede CAST reads; wrong-twin DEK fails MAC → STORAGE); three P3 census completions — _needs_mig IN-probe TEXT-only (BLOB key row invisible → v_hash heal skipped, corroboration silently misses), idempotency (key,op) probe TEXT-only (BLOB flip bypasses mismatch detection, DELETE-equivalence caps at P3), plain_v cache-revalidation CAST leg unpinned. Fixed same round: migrate probe JOIN CAST-normalized existence; idempotency probe CAST-normalized key+op; pins — test_migration_probe_blob_key_heals (TEXT+BLOB subcases; BLOB RED pre-fix v_hash None), test_idempotency_probe_blob_key_mismatch (RED pre-fix DID-NOT-RAISE), test_plain_v_cache_revalidation_blob_key (regression pin for R150 leg). Full suite: 933 passed.

## Round 152 (PASS, 0 findings)

Re-review of `1d23c0d` (933 tests): PASS, no P0/P1/P2/P3. R151 probe fixes verified by trace (migrate JOIN CAST both classes + v_hash gate, shredded rows don't retrigger; idempotency CAST probe twin analysis falsified — fetched row must pass digest + tx-binding verification, worst case false MISMATCH denial; cache-revalidation pin discriminating). Storage-class census complete: every remaining TEXT equality is CAST-fixed, fail-closed, or in a recorded residual class (meta/view_head unbound, WHERE-prefilter skips). No code change; docs-only record (PROGRAM-STATE resume pointer refreshed). Operator gates (rename/publication, WP11 first report, WP13 sends, WP7 live evidence) remain external.

## Round 153 (PARTIAL, 1 P2 + 1 P3)

Fresh-surface re-review of `14ddf29` (code-identical to 1d23c0d): PARTIAL on two live defects outside the completed storage-class census — (P2) C-407 cursor erasure semantics unimplemented despite registry SHIPPED claim: candidates recomputed against current log each page, so erasing a delivered item shifted the offset window and silently lost the next live item, and erased items were never counted; (P3) ingest parts fetch selected raw p.time_created (sole unCAST column) so one decode-hostile row raised at cursor fetch and truncated the rest of its session under an ok receipt (skipped_bad_id entirely unpinned). Fixed same round (TDD RED first: page3 len 2≠1 + missing erased_items + lost-C; ingest parts 1≠2): resumed pages rank the cursor-watermark snapshot (as_of machinery reused), revalidate candidates against current tombstones with per-page budget.erased_items count (schema property added), cursor persists original watermark; ingest CASTs time_created to BLOB with per-row decode/continue and OperationalError now propagates to typed STORAGE. Pins: test_cursor_erasure_delivered_no_loss, test_cursor_erasure_upcoming_counted, test_ingest_decode_hostile_time_row_skipped_not_truncating. Full suite: 936 passed.

## Round 154 (PARTIAL, 2 P2 + 2 P3)

Re-review of `1008c49` (936 tests): R153 erasure fix verified; four residuals — (P2) t_eval unpinned in cursor: expiry/freshness drift between pages silently lost live items (same loss class, clock trigger); (P2) ingest int() coercion outside try: "--1000"/superscript/huge-digit time_created raised raw ValueError aborting all later sessions (regression from R153 coercion); (P3) conflict-rule loop still gated by as_of_seq not _snap_seq (post-watermark rules leaked into resumed pages: authority/dedupe drift); (P3) erased_items declared in request budget def instead of response page budget. Fixed same round (TDD RED first): cursor payload pins t_eval (validated on decode, resume precedence over request clock; legacy cursors fall back to now); rule loop gated on _snap_seq (mutant-proven RED via temporary revert); ingest int conversion inside per-row try (counted skip); erased_items moved to response budget properties. Pins: test_cursor_clock_drift_no_loss, test_cursor_rule_change_not_picked_up_mid_pagination (list-value merge-additive discrimation), test_ingest_hostile_int_rows_skipped_not_crash, test_page_budget_schema_erased_items_declared. Full suite: 940 passed.

## Round 155 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `18711c3` (940 tests): R154 fixes verified; three P3 residuals — (1) valid_time *mode presence* unpinned in cursor (only its value rode as t_eval): toggling as_of.valid_time presence between pages changed the deliverable set mid-pagination; (2) malformed-t_eval CURSOR validation unpinned (no forge pin; legacy-absence fallback unpinned); (3) ingest decode/int tuple omitted MemoryError (raw escape at a typed site, sibling tuples widened R113/R114). Fixed same round: cursor payload pins vt_mode (validated bool on decode; effective mode = pinned flag else request presence; encoded mode is the effective snapshot mode, not the minting request's — caught by add-case pin during TDD); forged t_eval pins (123/"bogus"/list → CURSOR; legacy-minus-t_eval resumes); ingest tuple +MemoryError. Pins: test_cursor_valid_time_mode_omitted_on_resume, test_cursor_valid_time_mode_added_on_resume_keeps_item, test_cursor_t_eval_forgery_rejected, test_ingest_int_memoryerror_skipped_not_crash (module-scoped int patch). Full suite: 944 passed.

## Round 156 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `5b5bc39` (944 tests): R155 verified; two P3 residuals — include.expired/include.summaries effective modes not pinned in cursor (toggling between pages shifted the deliverable window: skip-loss or duplicate, same class as R155 F1 vt_mode), and vt_mode malformed-shape validation unpinned. Fixed same round (TDD RED first: expired omit union missing, expired add E entered, summaries len 2≠3, vt forge shapes accepted): cursor pins expired_mode/summaries_mode booleans (validated on decode, legacy-absent → current-request fallback, effective mode persisted at encode); gates read pinned modes. Pins: test_cursor_include_expired_omitted_on_resume, test_cursor_include_expired_added_on_resume_no_repeat, test_cursor_include_summaries_toggle_pinned (both directions), vt_mode forge shapes + null-fallback in test_cursor_t_eval_forgery_rejected. Full suite: 947 passed.

## Round 157 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `83efaf3` (947 tests): R156 include-mode pinning verified (decode loop lands both fields correctly, effective modes computed pre-Pass-1, encode persists effective snapshot modes; snapshot-input census now: PINNED query_hash/watermark/offset/t_eval/vt_mode/expired_mode/summaries_mode; per-request family recorded). One P3: expired_mode/summaries_mode malformed-shape + null-fallback behaviors implemented but unpinned (vt_mode got forge pins in R156; sibling fields added same round did not). Fixed same round (pin-only): forge shapes (1/"yes"/[]/{}) → CURSOR for both fields + null → legacy-fallback resume, mirroring vt block; mutant (validation disabled) RED parent-run, restored GREEN. Full suite: 947 passed.

## Round 158 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `a5be64b` (947 tests): R157 verified (decode loop lands both mode fields correctly, effective modes persisted, swap mutants discriminated by behavioral pins); one P3 pin gap on a sibling surface — handoff include bool-validation loop pinned only for `decisions`, leaving evidence/open_questions/constraints malformed-value mutants (tuple removal) green. Fixed same round (pin-only): per-key malformed shapes ("yes", 1) for evidence/open_questions/constraints in test_known_field_type_gates; tuple-removal mutant RED parent-run, restored GREEN. Full suite: 947 passed.

## Round 159 (PARTIAL, 0 P0/P1/P2 — 3 P3 pin gaps)

Re-review of `a285ed7` (947 tests): R158 verified; three P3 per-key pin gaps — handoff include False-semantics + included reporting pinned for decisions only (evidence/open_questions render-site and reporting-tuple mutants green; excluded-field leakage is the harm include exists to prevent), recall query.attributes malformed shapes unpinned (entities/kinds/rungs pinned), legacy cursor `o` malformed shapes unpinned (offset/watermark pinned). Fixed same round (pin-only): per-key False/surrogate/default included asserts for evidence+open_questions; attributes probes (123/bare-string/[123]); legacy-o forge shapes ("1"/True/1.5/-1/["x"]) → CURSOR. Mutant note corrected R160: no envelope-schema validation exists in the ops path (hand-rolled _validate_envelope; schemas advertised only via MCP tools/list) — tuple-removal stayed GREEN parent-run via another typed leg; pins assert boundary behavior. Full suite: 947 passed.

## Round 160 (PARTIAL, 0 P0/P1/P2 — 4 P3)

Re-review of `de2f7ef` (947 tests): R159 pins verified (handoff False per-key discriminating; legacy-o rejects all shapes) but its recorded mechanism was false — no envelope-schema validation exists in the ops path (hand-rolled _validate_envelope; schemas only advertised via MCP tools/list), wording corrected in the R159 entry. Three further per-key pin gaps: envelope project_id malformed-type leg + missing-only idempotency_key/harness legs unpinned; bench pre-open shape-walk keys (handoff task/decisions/evidence/next_move/open_questions, commit action/target_rung, recall budget) unpinned beyond state/target/query; TxLog.append inner e/a loop + destroy_keys element-type leg unpinned. Fixed same round (pin-only): test_envelope_project_id_and_required_legs (123/["p"]/surrogate + missing-only ×2 → INVALID_REQUEST); bench depth cases ×8 (pre-open reject + project-not-created); append probes e∈{123,""} a∈{123,""} destroy_keys=[123]. Full suite: 948 passed.

## Round 161 (PARTIAL, 0 P0/P1/P2 — 5 P3 pin gaps)

Re-review of `591d128` (948 tests): R160 verified; five P3 per-key pin gaps remained — TxLog.append presence tuple ("e","a","v") had no per-key discriminating pin (v-removal silently inserts v-less datom), recall query.rungs non-iterable shape (123) unpinned, checkpoint-observation (ops:339) and commit-correct (ops:2181) presence gates lacked missing-e/a (and commit missing-v) pins, portability _validate_datom valid_to leg unpinned (valid_from pinned), bench required-keys (channel/query/budget/action/target_rung) missing-legs unpinned. Fixed same round (pin-only): missing-only probes at both presence gates + append tuple; rungs=123 probe; valid_to garbage+int probes; bench missing-required ×5 (INVALID + no traceback + project-not-created). Mutant parent-run: txlog presence-tuple v-removal RED (DID-NOT-RAISE), restored GREEN. Full suite: 948 passed.

## Round 162 (PARTIAL, 0 P0/P1/P2 — 6 P3 pin gaps)

Re-review of `d9c3edd` (948 tests): R161 verified; six P3 per-key pin gaps — ops temporal gate valid_to leg (valid_from pinned, valid_to not; tuple-removal stores garbage windows), TxLog second presence-tuple "op" entry, envelope _REQUIRED_ENVELOPE protocol_version leg (missing/falsy → KeyError/wrong-code under removal), portability _validate_datom required keys e/a/op/trust/provenance (v only pinned; removal → crash at verify/import/export instead of problem string), provenance presence entries channel/session_id/actor/source_ref (harness_id only), append op-label encode leg (surrogate op → raw UnicodeEncodeError under removal). Fixed same round (pin-only): checkpoint+commit valid_to garbage probes; missing-op append probe; protocol_version missing+falsy probes; _validate_datom missing-key probes ×5 + provenance missing-field ×4; surrogate-op append probe. Mutant parent-run: presence-tuple op-removal RED (KeyError), restored GREEN. Full suite: 948 passed.

## Round 163 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `7d36a56` (948 tests): R162 verified (all six legs discriminating; census otherwise complete); one P3 remained — envelope session_id typing loop entry (ops:114) had no discriminating pin at recall/handoff altitude (checkpoint shapes backstopped by TxLog.append gates, so tuple-removal stayed green while recall bound int sid silently and handoff never re-checked). Fixed same round (pin-only): session_id ∈ {123, surrogate} probes at recall AND handoff altitudes in test_envelope_project_id_and_required_legs; tuple-removal mutant RED parent-run (restored GREEN). Full suite: 948 passed.

## Round 164 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `d9af37e` (948 tests): R163 verified (session_id pins discriminating at recall/handoff via silent-success mutant traces); one P3 remained — harness-version encodable leg (ops:120) had no pin (harness-id leg pinned wp13:1392; version unused downstream so deletion mutant silently accepts surrogate versions). Fixed same round (pin-only): harness version surrogate probe in test_envelope_project_id_and_required_legs (checkpoint altitude); line-deletion mutant RED parent-run, restored GREEN. Full suite: 948 passed.

## Round 165 (PARTIAL, 0 P0/P1/P2 — 4 P3 pin gaps)

Re-review of `6270d70` (948 tests): R164 verified; four P3 envelope-gate pin gaps — harness-id secret-scan leg (ops:127) only masked-pinned at checkpoint (provenance scan backstops), sole-leg at recall/forget altitudes unpinned; harness-version secret-scan leg (ops:128) zero pins; idempotency_key non-string typing leg unpinned at envelope altitude (short-circuit makes it typed today, no crash); harness shape sub-legs missing-version/non-string id/non-string version unpinned. Fixed same round (pin-only): recall-altitude harness-id secret probe, checkpoint harness-version secret probe, int idempotency_key probe, harness shape probes ×3 — all in test_envelope_project_id_and_required_legs. Mutant parent-run: harness-id scan-line deletion RED (recall pin), restored GREEN. Full suite: 948 passed.

## Round 166 (PARTIAL, 0 P0/P1/P2 — 2 P3 pin gaps)

Re-review of `675d6ea` (948 tests): R165 verified (secret census complete per-carrier; harness-id recall pin sole-leg discriminating); envelope census found two more zero-pin legs — harness-id nonempty sub-clause (ops:108 `or not harness["id"]`: only empty-id probe lacked version and was caught by the version clause; deletion mutant persists harness_id=""), and req-not-dict leg (ops:94-95) unpinned at ops altitude (transport backstops in CLI/MCP only; direct-API deletion mutant → AttributeError crash class). Fixed same round (pin-only): empty-id-with-version checkpoint probe; non-dict req probes at checkpoint+recall altitudes. Mutants parent-run: id-nonempty-clause deletion RED, req-dict-leg deletion RED, restored GREEN. Full suite: 948 passed.

## Round 167 (PASS, 0 findings)

Re-review of `5525ebf` (948 tests): PASS, no P0/P1/P2/P3. R166 pins verified discriminating by trace (empty-id clause and req-dict leg deletions both RED by construction; parent-run mutants accepted). Envelope census FINAL for ops:93-128 — every leg now has a discriminating pin at ops altitude: req-dict, required loop (PV/key/harness/session/project), PV compare, idempotency pattern/len/type, harness shape all six sub-clauses, session/project typing+encode, harness encode ×2, secret scans ×5 carriers. Remaining blind spots are unreachable-by-construction dual-leg redundancies (empty sub-clause shadowed by required loop). No code change; docs-only record. Operator gates (rename/publication, WP11 first report, WP13 sends, WP7 live evidence) remain external.

## Round 168 (PARTIAL, 2 P2 + 1 P3)

Fresh-surface re-review of `1ab4bd3` (948 tests): two live spec deviations + one integrity gap — (P2) paging tail beyond the greedy limit was ordered by base score ignoring the redundancy penalty, so cursor page 2+ delivered out of §10.3 score order with non-monotonic reported scores; (P2) bench run_scenario inline baseline was a substring scan over whole canonical content JSON (metadata included), inflating baseline counts for metadata-only/sub-word queries vs the §16.1 plain-FTS baseline metrics already implements; (P3) conformance test_names is existence-only (name set), so a shadowed/emptied mapped test keeps shipped credit. Fixed same round (TDD RED first: limit-order S,A,B,Z≠S,B,A,Z; baseline metadata delivered 1≠0; helper missing): rank_candidates runs true greedy to completion (limit param retained, documented ignored-for-ordering); inline baseline replaced with metrics.baseline_deliveries FTS dump + per-id freshness/trust recount; verify_registry gains _mapped_integrity_problems (same-module duplicate defs + zero-assert hollow mapped tests). Pins: test_rank_candidates_limit_matches_unlimited_order, test_bench_baseline_fts_not_substring, test_mapped_integrity_detects_shadow_and_hollow. Full suite: 951 passed.

## Round 169 (PARTIAL, 3 P3)

Re-review of `8f441aa` (951 tests): R168 fixes verified; three P3s — conformance integrity walk only saw top-level defs (conditional-nested shadow defs and nested-function asserts bypassed duplicate/hollow detection); bench baseline recount trusted the unverified trust column (sibling promoted leg binds column<->content); dup-penalty leg of §10.3 had no literal-order/score pin (_W_DUP=0 mutant green); full-greedy O(n²) latency at 2000 matches measured 4.8s ranking-only with no scale pin. Fixed same round: _collect recurses module-level If/Try bodies and hollow scan counts only own-body asserts (excluding nested scopes); recount raises on trust column/content mismatch and counts content trust; literal S,B,A,Z order + A=0.490909/B=0.6 score asserts; lazy generator ranking (rank_candidates_iter consumed lazily by ops with break-candidate peek fixing cursor emission — initial peek double-advance bug caught by recall suite and fixed same round) + prefix-latency pin. Full suite: 953 passed.

## Round 170 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `911fe90` (953 tests): R169 verified (lazy order/peek/cursor equivalence, recount trust binding, literal dup-penalty pin discriminating); two P3 residuals — conformance integrity walk missed module-level For/While/With/Match bodies (loop-nested hollow def shadows a real mapped test undetected), and budget.deduped_items scope was undefined in spec and unpinned after the lazy refactor changed its observable value on early-break pages. Fixed same round: generic module-level walk (descend all compound bodies, never function/class scopes) with loop-shadow pin; deduped_items scope decided as hits generated producing this page (prefix regeneration recounts predecessor hits), stated in spec §10.7 and pinned literally (page1 0 / page2 1 on the tail-dedupe fixture). Full suite: 954 passed (count corrected).

## Round 171 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `985908a` (954 tests): R170 verified (generic walk + own-assert scope exclusion correct; deduped_items scope decided in spec §10.7 and pinned across early-break/resumed/fully-drained regimes); one P3 remained — conformance integrity walk was blind to non-def module-level rebinding of a mapped test name (Assign/AnnAssign/NamedExpr/ClassDef-name/Import/Delete), so a lambda-assign hollow or lowercase-class rebind kept shipped credit while pytest ran nothing. Fixed same round (pin RED first): _collect records non-def bindings of mapped names as shadow problems (tuple/starred targets recursed); pins for assign-lambda and ClassDef-rebind fixtures. Full suite: 954 passed.

## Round 172 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `985908a` (954 tests): R171 verified (six binder branches land correctly; import alias semantics traced); three P3s — conformance walk missed For/With/Match/ExceptHandler/AugAssign/TypeAlias/star-import bindings and FunctionDef/ClassDef header walrus (decorator/default/base expressions execute at module level), four implemented shadow branches + Tuple/Starred recursion + import semantics unpinned, and two categorical false positives (AnnAssign without value flagged; Lambda-body walrus flagged as module shadow). Fixed same round: walk records For/With/Match-capture/Except/AugAssign/TypeAlias targets, star imports (deferred to post-walk over approx on file-local mapped defs), and header expressions (decorators/defaults/bases/kwargs) while still never descending function/class bodies; AnnAssign requires a value; Lambda scopes descend defaults only. Pins: per-form shadow fixtures (for/with/match/except/star/header-walrus) + negatives (annotation-only, lambda-local walrus, dotted/asname imports). Full suite: 954 passed.

## Round 173 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `aec4ff1` (954 tests): R172 binder census verified; three P3 residuals in the checker itself — Function/Class header annotations/returns/type_params were never descended (walrus there rebinds a mapped name at module level undetected), Match capture collection used unbounded ast.walk crossing nested function/class scopes (false-positive shadow on local captures), and five implemented binder sub-branches (AnnAssign-with-value, AugAssign, MatchStar, MatchMapping.rest, Starred targets, kw_defaults/decorator/class-base walrus, AsyncFor/With/FunctionDef, TypeAlias, positive ImportFrom) had no discriminating pins. Fixed same round: header descent (decorators/defaults/kw_defaults/annotations incl. vararg/kwarg/returns/type_params bound+default; Lambda headers likewise), pattern-only Match capture walk (case.pattern subtrees only, statements still generic-walked), per-form shadow fixtures + annotation-only/lambda-local/dotted/asname negatives. Full suite: 954 passed.

## Round 174 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `c34e81e` (954 tests): R173 verified (header descent and pattern-only Match walk correct, scope leaks closed); one P3 remained — implemented header/Lambda/Async/TypeAlias sub-branches (posonly/kwonly/vararg/kwarg annotations, type_params bound/default, class-keyword values, lambda defaults/kw_defaults, AsyncFunctionDef hollow detection, TypeAlias name) had no discriminating fixtures, so line-deletion mutants stayed green. Fixed same round (pin-only): per-form shadow fixtures (version-gated type_params/TypeAlias for 3.12+/3.13+), async hollow fixture; kwonly-term-removal mutant RED parent-run, restored GREEN. Full suite: 954 passed.

## Round 175 (PARTIAL, 0 P0/P1/P2 — 5 P3 pin gaps)

Re-review of `f44f758` (954 tests): R174 verified (header sub-branches discriminating; kwonly mutant RED parent-run); five P3 residuals — Delete binder branch masked by Assign in its only fixture (sole-leg del fixture missing), plain/dotted Import binder atom unpinned (ImportFrom/star pinned, negatives only for dotted/asname), _target_names List-target atom unpinned, _own_assert AsyncFunctionDef/ClassDef skip atoms unpinned, and type_params default_value pin dormant (CI matrix lacked 3.13). Fixed same round (pin-only + CI): sole-leg Delete fixture, Import positives (plain + dotted-submodule), List-target fixture, nested async/class hollow fixtures; CI matrix gains 3.13 leg so default_value pin executes there. Mutants parent-run: Delete-branch removal RED, Import-atom removal RED, restored GREEN. Full suite: 954 passed.

## Round 176 (FAIL/P1 claim defect — fixed same round)

Re-review of `30457c9` (954 tests): FAIL on one P1 claim defect — the R175 CI 3.13-leg fix was absent from the committed tree (git show falsifier: test.yml matrix still ["3.10","3.12"]; the R175 edit script aborted on an anchor assert before the workflow edit, while pins landed and the commit claimasserted the leg). All other R175 pins verified discriminating (Delete sole-leg, Import plain+dotted, List target, nested async/class hollow). Fixed same round: test.yml matrix gains "3.13" (verified present via git show pre-edit); conformance suite green on local 3.10 and on a fresh 3.12 venv (bound/TypeAlias fixtures execute there); default_value fixture remains gated to the CI 3.13 leg (no local 3.13 interpreter — mutant proof deferred to that leg's first run, recorded).

## Round 177 (PASS, 0 findings)

Re-review of `1f36829` (954 tests): PASS, no P0/P1/P2/P3. R176 fix verified landed (test.yml matrix ["3.10","3.12","3.13"] in committed blob, setup-python wiring untouched; pyproject admits 3.13; no warnings-as-errors config; removed-API sweep clean; wheel-asserted assets present). R175 pins all present in tree (sole unlanded item was the CI leg, now closed). Binder census re-verified complete; default_value mutant proof deferred to first CI 3.13 run (recorded, fixture+leg both exist). No code change; docs-only record. Operator gates (rename/publication, WP11 first report, WP13 sends, WP7 live evidence) remain external.

## Round 178 (PARTIAL, 1 P2 + 2 P3)

Fresh-surface re-review of `c0f2621` (954 tests): three live defects — (P2) promptless SessionStart/SubagentStart never recalled: Claude-shaped payloads carry no prompt/description, so SessionStart returned silence and SubagentStart falsely claimed "memory empty" (and cached the false text) on nonempty logs, contradicting spec §10.2 and the adapter README (the defective semantics were even pinned by test_subagent_empty_prompt_says_empty); (P3) a record_exposure failure after successful recall suppressed the entire brief (main swallows, cache already written → session-long loss), contradicting the adjacent best-effort cache-write design; (P3) `adapter remove --force` loaded the plugin source unconditionally, dead-ending damaged installs the absent-dest shortcut already recognized. Fixed same round (TDD RED first: false-empty text present, SessionStart stdout "", exposure RuntimeError propagated): promptless injection recalls by rung selector (always→["wisdom"], background→["belief","wisdom"], mirroring MCP brief resource; empty bound log still yields the memory-empty line, unbound projects still silent); exposure marking best-effort (guarded, brief preserved); adapter source loaded lazily only where needed (install copy/compare, remove non-force compare). Pins: promptless SessionStart/SubagentStart delivery + empty-bound-log line (defective pin updated), exposure-failure-keeps-brief (monkeypatch), missing-source force-remove + non-force refusal. Full suite: 958 passed.

## Round 179 (PARTIAL, 0 P0/P1/P2 — 3 P3)

Re-review of `25d5d87` (958 tests): R178 verified (promptless selector, best-effort guard, lazy source all correct as written); three P3s — hook promptless sub-legs unpinned (whitespace-only prompt routing to text query, belief inclusion in subagent selector), adapter remove INVALID-before-source-load ordering unpinned (error-code contract), and a live narrow defect: a single delivered item with empty text rendered false "memory empty" on both brief surfaces (hook + MCP keyed on joined-text truthiness, not items presence). Fixed same round: body keyed on page["items"] at both sites (RED pins: empty-text wisdom item via hook SessionStart and MCP brief resource); pins for whitespace prompt, belief-only subagent delivery, symlink-refusal-before-source-load (rc==2 + INVALID_REQUEST code under monkeypatched missing source). Full suite: 963 passed.

## Round 180 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `a844e4e` (963 tests): R179 verified (body keying both surfaces, whitespace/belief pins discriminating, adapter remove ordering pinned); two P3s on the install twin — install loaded the adapter source before its symlink/non-regular guards, so dual failure (missing source + guarded dest) reported STORAGE instead of the dest-policy INVALID_REQUEST the remove branch pins, and the remove non-regular-dest guard leg (cli:315-318, the only thing preventing a blocking read_bytes on a planted FIFO) had no pin at any altitude. Fixed same round: install guards hoisted above _adapter_source() mirroring remove (RED pin first: rc4≠2 under monkeypatched missing source); FIFO-dest remove pins (plain + boom-source ordering, rc2 INVALID + FIFO intact). Full suite: 965 passed.

## Round 181 (PARTIAL, 0 P0/P1/P2 — 3 P3 pin gaps)

Re-review of `acb7ef5` (965 tests): R180 verified (install guards precede source load; remove ordering pinned); three P3 adapter legs unpinned — install non-regular-dest guard (the blocking-read prevention leg, twin of the R180 remove pin), --force replacement/removal of FIFO dests on both branches (claimed since R90, never fixture-tested), and byte-identical non-force reinstall (the differing-file refusal promises identical installs pass; remove mirror was pinned, install was not). Fixed same round (pin-only): install FIFO pin plain+boom-source (rc2 INVALID + FIFO intact), force-FIFO install (rc0 + regular plugin file) and remove (rc0 + gone), double-install identical rc0 + content intact. Mutant parent-run: install-guard deletion hangs on FIFO read (timeout-killed), restored GREEN. Full suite: 968 passed.

## Round 182 (PARTIAL, 0 P0/P1/P2 — 3 P3 pin gaps)

Re-review of `2748997` (968 tests): R181 verified (install FIFO guard + force-FIFO + identical reinstall all discriminating; guard-deletion mutant hangs on FIFO read by trace); three P3 adapter legs unpinned — harness guard (cli:269-271, sole mechanism with free positional; deletion installs the opencode plugin for any harness name rc0), UTF-8-encodable --dest sub-leg (surrogate dest proceeded to copy2/non-UTF8 filename under deletion mutant), absent-dest remove without source (hoisted-load mutant turns damaged-install noop into STORAGE). Fixed same round (pin-only): bogus-harness install/remove rc2 INVALID + dest untouched; surrogate --dest rc2 + nothing created; absent+boom-source remove rc0. Mutants parent-run: harness-guard deletion RED, source-hoist RED, restored GREEN. Full suite: 971 passed.

## Round 183 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `1792fef` (971 tests): R182 verified (harness guard, surrogate-dest encode leg, absent-noop ordering all discriminating); one P3 remained — empty `--dest` leg (cli:125 `not args.dest`) was sole-leg unpinned in its --force facet (existing pin non-force remove masked by downstream non-regular guards; deletion mutant degrades force install/remove to STORAGE rc4 via Path(".") unlink). Fixed same round (pin-only): empty-dest --force probes for install+remove (rc2 INVALID_REQUEST); sub-leg-deletion mutant RED parent-run, restored GREEN. Full suite: 972 passed.

## Round 184 (PASS, 0 findings)

Re-review of `8c06522` (972 tests): PASS, no P0/P1/P2/P3. R183 empty-dest force pin verified discriminating by trace (leg-deletion mutant → Path(".") unlink IsADirectoryError → STORAGE rc4 on both actions; non-force masking claim correct). Dest-validation census complete at leg altitude: home default + RuntimeError, empty (force facet R183), NUL (message-only masked, recorded), encode (R182), harness guard (R182), absent-remove ordering (R182); remaining message-only arms examined-not-filed (directory-force STORAGE fail-closed, shared-gate facets). No code change; docs-only record. Operator gates (rename/publication, WP11 first report, WP13 sends, WP7 live evidence) remain external.

## Round 185 (PARTIAL, 1 P1)

Fresh-surface re-review of `d76e57c` (972 tests): one P1 live defect — wisdom-promotion gate W5 evaluated expiry at wall-clock (`_utc_now()`) instead of the request's normalized pinned clock, falsely promoting items expired at the request clock (future-pinned) and falsely denying unexpired ones (past-pinned), breaking C-406 determinism on every pinned-clock path (bench always pins; CLI WISDOM_NOW); W5 had no pin at any altitude. Fixed same round (TDD RED both directions: future-pin promotion committed, past-pin denied): _wisdom_gates threads the normalized commit `now` into freshness_of (wall-clock default retained only for direct legacy callers); stale leg documented expiry-only per spec W5 ("Not expired") — no ttl_days passed, unreachable by design. Pins: test_wisdom_gate_w5_future_clock_denies_expired, test_wisdom_gate_w5_past_clock_allows_unexpired (full W1+W2+W3-satisfied setups). Full suite: 974 passed (count corrected).

## Round 186 (PARTIAL, 0 P0/P1/P2 — 1 P3)

Re-review of `06c8fa3` (974 tests): R185 W5 fix verified (clock threaded through commit, sibling wall-clock census clean, legacy direct caller unaffected); one P3 remained — §8.10 freshness boundary equalities unpinned (all pins strict-inequality; <=/< mutant at paging:96 and >= flip at stale boundary stayed green). Fixed same round (pin-only): equality pins at freshness_of altitude (valid_to==now expired, age==ttl stale, valid_from==now not-unknown) + W5 equality through commit (valid_to==commit now → denied). Mutant parent-run: <=→< flip RED on both pins, restored GREEN. Full suite: 976 passed.

## Round 187 (PARTIAL, 1 P2 + 3 P3)

Re-review of `06c8fa3` (974 tests): R186 verified (boundary equalities discriminating, <= mutant RED + restored); temporal census found ttl_sweep aged leg anchored on the candidate's own tx_time instead of last_corroboration — falsely retracting source-checked corroborated items still fresh under §8.10/§11.1, inconsistent with lazy recall at the same t_eval (P2). Fixed same round (TDD RED first: swept both facts pre-fix): sweep computes _corroboration_map (eff/superseded/dead wired like recall) and ages from _corr_best or own tx_time fallback; equality sole-leg pins for both sweep legs (vt==now aged<ttl; age==ttl vt=None); recall as_of vf==valid_time inclusion pin; forget point-range [T,T] inclusion pin (closed range-end semantics confirmed in code). Full suite: 980 passed.

## Round 188 (PARTIAL, 1 P2 + 1 P3)

Re-review of `aa2b06a` (980 tests): R187 verified (two-pass sweep, corr anchor, equality pins); two residuals — (P2) ttl_sweep retracts wisdom.source.check datoms (not in _META_ATTRS, observation TTL 7d on their own tx), destroying the corroboration anchor weeks before belief expiry: belief seeded Jan1 + check Jan20 falsely retracts at own+90 instead of check+90, contradicting §11.1 (one step indirect from R187 F1); (P3) sweep corroboration wiring legs (same-value anchor, superseded/retracted corroborator exclusion) unpinned at sweep altitude. Fixed same round: wisdom.source.check added to _META_ATTRS (never swept, never delivered as content — plumbing), pins test_ttl_sweep_spares_source_check_anchor (RED first: check swept Jan27) + test_ttl_sweep_dup_and_excluded_corroborators (dup anchors, retracted doesn't). Full suite: 982 passed.

## Round 189 (PARTIAL, 0 P0/P1/P2 — 1 P3, plus live bug found by pin)

Re-review of `5621fd3` (982 tests): R188 verified (_META_ATTRS consumers complete, anchor preservation traced); one P3 remained — sweep-altitude superseded-corroborator exclusion unpinned (pin docstring claimed it, body covered only retracted leg). Pin construction (resolve_conflict supersedes without retract) exposed a live TypeError in the R187 sweep wiring: _load_supersedes yields (did, seq, targets) triples but sweep iterated targets directly (unhashable list into set update) — any log with supersedes datoms crashed ttl_sweep. Fixed same round: triple unpack in sweep _sup_sw build + discriminating superseded-exclusion pin (empty-sup mutant RED parent-run). Full suite: 983 passed.

## Round 190 (PARTIAL, 0 P0/P1/P2 — 2 P3 pin gaps)

Re-review of `5eba557` (983 tests): R189 verified (triple-unpack fix correct; superseded pin discriminating under empty-sup mutant); two P3 sweep-wiring legs unpinned — _eff_sw (effective_trusts wiring: empty-eff mutant anchors via recorded-trust fallback, letting unendorsed imported corroborators launder TTL survival) and _tx_times_sw (empty-tx_times mutant anchors the later dup from the older twin, prematurely sweeping it). Fixed same round (pin-only): imported-unendorsed dup does-not-anchor pin (export/import Jan5 dup, fact swept Jan9), dup-survives-via-own-anchor pin (both ids absent from swept), plus rung-dead TTL-fallback, legal-hold spare, and retracted-supersedes skip_ids pins from the examined-not-filed list. Mutants parent-run: eff={} RED, tx_times={} RED, restored GREEN. Full suite: 988 passed (count corrected).

## Round 191 (PARTIAL, 0 P0/P1/P2 — 2 P3 pin gaps)

Re-review of `0333e52` (988 tests): R190 verified (eff/tx_times wiring pins discriminating with surgical mutants); two P3 eff legs remained unpinned — leg-(c) _source_checks gate (ops:1029 eff>=system) for imported check datoms, and leg-(b) rung/owner eff gate (ops:1141 eff=="user") for imported rung datoms: in both, eff.get(x, recorded) present-key branch fires only for imported ids (capped assistant), and no pin exercised it, so eff→recorded surgical mutants stayed green. Fixed same round (pin-only): imported-unendorsed check sweep pin (belief Jan1 src:x + imported check Jan20 → swept Apr1 own+90, check eff assistant cannot anchor) and imported rung map-altitude pin (corr stays own tx). Mutants parent-run: ops:1029 eff→recorded RED, ops:1141 eff→recorded RED, restored GREEN. Full suite: 990 passed.

## Round 192 (PARTIAL, 0 P0/P1/P2 — 3 P3 pin gaps)

Re-review of `0333e52` (988 tests): R191 verified (leg-(b)/(c) imported pins discriminating under surgical eff mutants); eff census completion found three more unpinned present-key legs — commit source-class (ops:2119, eff→recorded mutant promotes unendorsed imported targets past NEEDS_CORROBORATION, masked by W1 code in nearest pin), ranking trust weight (paging:156, eff→recorded inflates imported final scores), and leg-(b) positive anchoring (local user rung/owner advance corroboration; deletion mutant green, owner member unexercised). Fixed same round (pin-only): imported-unendorsed promote NEEDS_CORROBORATION pin, rank trust-weight unit pin (final 0.7 at assistant eff), leg-(b) rung+owner positive anchor pins. Mutants parent-run: ops:2119 eff→recorded RED, paging eff→recorded RED, leg-(b) condition→False RED, restored GREEN. Full suite: 993 passed.

## Round 193 (PARTIAL, 1 P1 + 3 P3)

Fresh-surface re-review of `0333e52` (988 tests): one P1 live defect — recorded FAILED source checks were invisible: _source_checks discarded ok=False refs, freshness never reached §8.10 row-2 stale (failed-check), and wisdom gate W7 was unimplemented, so a target with a recorded failed offline check still promoted to wisdom (false success; docs/24 W1-W7 claim contradicted code). Fixed same round (semantics decided R-2: latest check per source_ref wins by (tx_time, seq); failed only on explicit ok=False): _source_checks tracks latest outcome per ref and returns failed set; freshness_of gains failed_check leg (stale, after expired); _wisdom_gates W7 denial wired from commit's failed set. Pins: failed-check stale + pass-after-fail fresh (recall), W7 denial through full W1+W2 setup. Plus P3s: W6 reason-string assert strengthened (masked by W1 code), partial-endorse --class pins (system/assistant/compose-to-user), recall eff-wiring mutant assessed (ops:1599 eff->{} mutant to confirm in this cycle's evidence). Full suite: 996 passed.

## Round 193b (F4 wiring pin, filed with R193)

Recall eff→rank wiring mutant (ops:1599 eff→{}) stayed GREEN on the targeted recall/paging/portability subset, confirming the R193 F4 pin gap. Added recall-altitude score pin (imported candidate final_score at assistant weight); wiring mutant RED, restored GREEN. Suite count incl. this pin: 997 passed.

## Round 194 (PARTIAL, 0 P0/P1/P2 — 4 P3)

Re-review of `bfc2b00` (993 tests): R193 verified (latest-wins tracking, W7 placement after W5, freshness precedence, score pin math); four P3 residuals — latest-wins symmetry unpinned (fail-after-pass, equal-time seq tiebreak, earlier-time later-seq precedence), ok=1/1.0 counted as FAILED via tuple-membership equality (live class error, denial-direction; recorded decision was explicit-False-only), imported/retracted/post-watermark failed-check caller legs unpinned, freshness precedence combos (expired>failed, failed>unknown) unpinned at unit altitude. Fixed same round: `type(ok) is bool` gate in _source_checks (ok=1/"yes"/missing ignored → unverified, no W7 denial); pins — latest-wins orderings (pass→fail stale, equal-time pass wins, earlier-time fail loses to newer pass), ok-nonbool ignored ×2, W7 pass→fail denies, W7 ok=1 promotes, freshness precedence combos. Mutant parent-run: bool-gate revert RED on both ok-int pins, restored GREEN. Full suite: 1002 passed.

## Round 195 (PARTIAL, 0 P0/P1/P2 — 2 P3)

Re-review of `1971e96` (1002 tests): R194 verified (bool gate, latest-wins cross-tx, precedence combos all discriminating); two P3 residuals —intra-tx equal-key tie: two checks for one ref in a single checkpoint share (tx_time, tx_seq), strict-> kept first-scanned (earliest ordinal, opposite of append order) with unordered SELECT, so pass-then-fail in one tx resolved fresh by scan accident; and _source_checks caller legs (imported failed check eff exclusion at recall, retracted failed check at W7, post-watermark failed check on resumed pages) unpinned. Fixed same round: latest key extended with tx_datom.ordinal (LEFT JOIN COALESCE 0 — ordinal-latest semantics decided R-2: append order is author intent, stored ordinal exists precisely to define it); pins — intra-tx pass→fail stale (RED pre-fix fresh), imported-failed-check recall not-stale, retracted-fail W7 promotes, post-watermark fail resumed-fresh + fresh-query stale control. Mutant parent-run: ordinal-drop RED, restored GREEN. Full suite: 1006 passed.

## Round 196 (PARTIAL, 1 P2 + 1 P3)

Re-review of `f9d1937` (1006 tests): R195 verified (ordinal key honest-path correct, caller pins discriminating); two residuals on the new tx_datom leg — (P2) tx_datom is unbound/unverified: direct-SQL ordinal tamper (swap pass/fail ordinals) deterministically flipped intra-tx outcome to false-fresh + W7 pass, and BLOB-flipped join keys silently degraded to ordinal 0 (the recorded side-table tamper equivalence does not cover this leg because R195 made it load-bearing for authorization-adjacent freshness/W7 decisions); (P3) malformed _ord storage class crashed CLI with uncaught TypeError instead of typed STORAGE. Fixed same round: ordinal derived from digest-bound envelope order (_envelope_datoms index, cached per tx) and tx_datom dropped from the query entirely — tamper pin proves ordinal swaps in tx_datom no longer matter (RED pre-fix fresh≠stale); ordinal-zero mutant RED on both intra-tx pins, restored GREEN. Full suite: 1007 passed.

## Round 197 (PARTIAL, 1 P2)

Fresh-surface re-review of `0333e52` (988 tests): one live P2 — _source_checks prefiltered on column a='wisdom.source.check', so a DB-write flip of a FAILED check row's column a (or BLOB/nonexistent tx_seq joining away) silently dropped the ref from the failed set: recall freshness fell back to unverified and W7 promoted over a recorded failure (direction flipped at R193 when the failed set became load-bearing; sibling mint consumers were already flip-hardened via content scans, this consumer was the last column-only one). Fixed same round (TDD RED first: recall evasion DID-NOT-RAISE): content-marker scan (shallow stored-JSON "a" OR column a — both flip directions surface to parity STORAGE; shallow parse avoids per-row decrypt regression caught by perf pin during the round) with LEFT JOIN so BLOB/nonexistent tx_seq rows surface to the type guard STORAGE. Pins: column-flip evasion at recall + W7 altitudes STORAGE. Full suite: 1009 passed.

## Round 198 (PARTIAL, 1 P2 + 1 P3)

Re-review of `40a3604` (1009 tests): R197 a-flip fix verified (both flip directions surface to parity STORAGE); two residuals — (P2) shallow-parse failure swallowed column-claimed check rows (except-continue ran before the union check), so a garbled-content failed check evaded both stale freshness and W7 (same evasion class via content garbling instead of column flip); (P3) tx_seq BLOB/nonexistent legs on failed-check rows unpinned at recall altitude. Fixed same round: union evaluated column-first (column-claimed garble falls through to plain_content STORAGE; only unclaimed garble skips); pins — garbled-content STORAGE at recall + W7 altitudes, tx_seq='x' and tx_seq=999999 STORAGE at recall. Mutant parent-run: parse-skip restoration RED on both garble pins, restored GREEN. Full suite: 1012 passed.

## Round 199 (PARTIAL, 3 P3)

Re-review of `057b311` (1012 tests): R198 fixes verified by trace (column-first union, tx_seq guards, both garble pins discriminate statically; perf/mutant/suite claims parent-run). Findings, all P3, fixed same round: (F1) future-tx_seq flip evaded STORAGE at bounded (as_of/watermark) recall — seq guards ran before envelope membership, silently downgrading §8.10 stale->unverified (rely unchanged, ranking weight only); fixed by verifying `_envelope_tx_time` + `verify_datom_identity(tx_seq=_cseq)` membership before the guards (legitimate future rows pass membership, then guards exclude them); pins — future-flip STORAGE at as_of altitude + legit-future negative control. (F2) dead `_garble_check` stub from the R198 pin block removed. (F3) PROGRAM-STATE resume pointers were 46 rounds stale (rounds-to-152 / R130 PASS phrases); refreshed to R199/1014. Mutant parent-run: guards-first restoration RED on the flip pin, legit control green both ways. Census (examined-not-filed): combined flip+garble remains the recorded shape-destroyed residual (only unclaimed garble skips); undecodable column a now STORAGEs every assert row in the scan (fail-closed, consistent with `_verified_asserts` unconditional decode). Full suite: 1014 passed.

## Round 200 (PARTIAL, 2 P3 pin gaps)

Re-review of `6f72839` (1014 tests): R199 live-code behavior verified by trace (order audit, pin discrimination, tx_seq=_cseq equivalence, shredded-row membership pre-guard); no P0/P1/P2. Two completeness P3s, pins-only fix same round (no live-code change): (F1) the pre-guard `_envelope_tx_time(_cseq)` leg was load-bearing but unpinned at source-check altitude (tx_time is the latest-wins primary key; candidate-tx probes mask only same-tx tampers) — pins added: included-leg check-only-tx tx_time backdate STORAGE + future-leg post-as_of tx_time tamper STORAGE pre-guard. (F2) watermark-altitude flip leg unpinned (guard-swap mutant survived the as_of pin) — pin added: resumed-cursor tx_seq flip past watermark STORAGEs on resume. Mutants parent-run: _envelope_tx_time deletion RED on both F1 pins only; watermark-guard swap RED on F2 pin only (as_of flip + legit controls green); restored GREEN. Census (examined-not-filed): parity-after-guards on genuinely-future rows evades STORAGE at bounded altitude with no freshness effect (R73 prefix-skip family, docs/25:2516); verify-before-guards cost O(future checks) x2 _source_checks calls per recall (recorded perf family; test_perf has no source.check leg). Full suite: 1017 passed.

## Round 201 (PARTIAL, 1 P3 pin gap)

Re-review of `b542cbc` (1017 tests): both R200 pins verified trace-discriminating (masking legs excluded; _drop_tx_triggers drops tx_no_update, necessary/sufficient); no live-code defect. One new P3: source-check guard equality (`_cseq == bound`) inclusion unpinned at both guard lines (ops.py:1035/1037) — all prior bounded pins strict-inequality, so a `>`->`>=` mutant survived (live code correct, prefix inclusive per C-107). Pins-only fix same round: genuine fail-check at seq==as_of -> stale; fail check as last tx before page1 (seq==watermark) -> page2 stale on resume. Mutants parent-run: as_of `>=` RED on both pins; watermark `>=` RED on resume pin only (as_of pin + legit-future control green); restored GREEN. Census (examined-not-filed, reviewer dispositions adopted): column-a decode leg recorded R199 (backstopped in-prefix by parity decode); bounded garble dual-covered (verify needs _ccont; parity sub-leg post-guard in-prefix); type(_cseq) guard dual-leg redundancy (_load_supersedes guard + missing-tx STORAGE backstop; R198 observable behavior pinned). Full suite: 1019 passed.

## Round 202 (PARTIAL, 3 P3 pin gaps)

Re-review of `f05f0ab` (1019 tests): both R201 equality pins verified trace-exact; census of `_source_checks` completed (every remaining leg pinned, dual-covered, or recorded). Three pin-only P3s in the same scan, fixed same round (no live-code change): (F1) superseded clause of the dead-row exclusion unpinned (retracted half was) — pin: genuine fail check stale, genuine `wisdom.supersedes` targeting it -> unverified. (F2) parity sub-legs e/trust/provenance collectively masked (sole prior pin corrupted a+trust+v_json together, STORAGEing earlier at plain_content wrapper parity) — pins: single-field UPDATEs (e='source:other', trust='assistant', provenance actor-changed) on a genuine fail check each STORAGE at recall. (F3) type-gate dict/source_ref-str clauses unpinned (bool clause was) — pins: genuine checkpoint shapes v="x", v={"source_ref":[...],"ok":true}, v={source_ref only} recalled unverified without crash. Mutants parent-run (6): superseded-clause deletion, e/trust/prov clause neutralization, dict-clause neutralization, str-clause deletion — each RED on its pin, restored GREEN. Perf flake on first full run (102.81/100ms, recorded thin-margin family), standalone green + clean full rerun. Full suite: 1022 passed.

## Round 203 (PARTIAL, 1 P3 pin gap)

Re-review of `e710b7e` (1022 tests): all three R202 pins verified trace-discriminating (supersedes genuineness via _load_supersedes harvest; parity legs sole-catch at recall with below-system skip strictly post-parity; malformed shapes genuine-reachable and skip at the type gate); _source_checks census re-verified complete (dual-covered/recorded legs confirmed: _same_cv unreachable-false, _prov_complete dual-cover, _ordinal_of default unreachable, a/op parity pair redundant). One new P3, equality class as R201: below-system gate equality unpinned — every minting pin used user-channel checks (rank 3), so a `<`->`<=` mutant on `trust_rank(...) < _sys_rank` survived. Pin-only fix same round: genuine system_prompt-channel fail check -> stale. Mutant parent-run: `<=` RED, restored GREEN. Full suite: 1023 passed.

## Round 204 (PARTIAL, 4 P3 pin gaps)

Re-review of `4eac852` (1023 tests): R203 system-equality pin verified genuine (no boundary/channel combo gate; eff default branch; stale attributable solely to failed_check). Four new pin-only P3s, fixed same round (no live-code change): (F1) the verify_datom_identity leg in _source_checks was sole-catch but unpinned — consistent content+v_json forgery of a fail check (ok=false->true, _forge_row pattern) now pins STORAGE at recall. (F2) _corroboration_map leg-(a) system equality unpinned (only system corroborator pin was same-NOW, masked by the time-advance skip) — pin: Jan-1 candidate + Jan-5 system_prompt independent corroborator advances corr to Jan-5 (direct-oracle shape). (F3) W6 equality unpinned (all passing wisdom setups used user targets) — pin: system_prompt target promoted to wisdom committed (_wisdom_setup geometry incl. correction retire). (F4) legacy-garbage tx_time epoch fallback in latest-wins key unpinned at source-check altitude — pin: legacy-crafted fail check (last tx, digest-recomputed craft) loses to modern pass -> fresh, no crash. Mutants parent-run (6): identity-leg deletion, corr `>=`->`>`, corr derivation "system"->"user", W6 `<`->`<=`, W6 derivation ->"user", epoch-fallback deletion — each RED on its pin, restored GREEN. Full suite: 1027 passed.

## Round 205 (PARTIAL, 2 P3)

Re-review of `3c441a2` (1027 tests; first dispatch returned definitions only, retried): all four R204 pins verified genuine by trace (forge sole-catch is datom_id recompute; corr-map system geometry; W6 geometry incl. hand-replicated retire ordering outcome-identical; legacy last-tx craft + either-order mutant crash). Census clean at all other named sites (trust_rank("system") derivations x4 all pinned; leg-(b) positive/negative pinned, channel conjunct dual-covered; W1 ==2 equality pinned by setup passes, deletion by outcome_loop deny-reason pin). Two P3s fixed same round: (F1) leg-(a) independence conjunct (ops.py:1180) deletion suspected unpinned at _corroboration_map altitude — parent mutant run CONFIRMED survivor (133 targeted wp4/forget/commit tests green under deletion; _corroborated site separately pinned) -> pin added: Jan-1 candidate + Jan-5 same-value/same-source/same-harness dup -> corr stays Jan-1; deletion mutant RED on new pin only, independent-positive control green. (F2) R204 entry mutant count "(7)" enumerated 6 — corrected to (6). Census note (examined-not-filed): W2 same-tx correction+reassert ordering denies (fail-closed direction, no mint; recorded denial-class family). Full suite: 1028 passed.

## Round 206 (PARTIAL, 1 P3 pin gap)

Re-review of `978a619` (1028 tests): independence pin verified genuine/sole-catch by trace (order after parity, bonus kills both _prov_independent clause inversions); docs count exact; commit+push statically verified. Census of _corroboration_map legs otherwise pinned as R205 traced (value forget_modes:656, trust forget_modes:679, leg-(c) advance forget_modes:599, _best init/deletion sites). One P3, pins-only fix same round: None-guard halves of the timestamp comparisons at ops.py:1175 (`_tt_dt is None`, `_best_dt is not None`) and :1191 (`_ct_dt is not None`, `_best_dt is None`) unpinned for legacy-garbage tx_times (both-garbage rows tolerated upstream; deletion -> raw TypeError crash in recall/sweep). Pins: garbage-time corroborator skipped (corr stays); garbage candidate time + parseable corroborator advances; sole garbage-time pass check verified-but-no-advance; garbage candidate time + parseable pass check advances via leg (c). Mutants parent-run (4 deletions): each RED (TypeError) on its pin only, restored GREEN. Examined-not-filed (recorded): equality mutants at :1175 (`<=`->`<`) and :1191 (`>`->`>=`) are equivalent — production consumers parse instants only, equal-instant string swaps are unobservable. Full suite: 1032 passed.

## Round 207 (PARTIAL, 1 P3 pin gap)

Re-review of `3977151` (1032 tests): all four R206 garbage-time pins verified genuine by trace (crafts chain-valid last-tx legacy simulations; short-circuit mutant matrix statically exact; pin-only RED follows by logic). One new P3 at the downstream sweep consumer, pins-only fix same round: ttl_sweep aged-assignment None-guards (ops.py:2680-2681) unpinned — `tx_dt is not None` reachable via sole/last-tx both-garbage observation claim (corr garbage, no parseable advance), `ttl is not None` reachable via wisdom-rung claim (absent from _TTL_DAYS, not in _META_ATTRS); deletion of either -> raw TypeError in ttl_sweep. Pins: garbage-tx-time claim sweep no-crash/not-swept; wisdom-rung-stamped claim not aged at far-future sweep. Mutants parent-run (2 deletions): each TypeError RED on its pin only, restored GREEN. Census disposition (examined-not-filed): adjacent vt_dt guards (ops.py:2675-2676) — `vt_dt is not None` disposition CORRECTED at R208 (see below), `now_dt is not None` unreachable-false given _normalize_now/utc_now normalization at :2614-2617. Full suite: 1034 passed.

## Round 208 (PARTIAL, 1 P3 pin gap + falsified disposition)

Re-review of `3ae40a0` (1034 tests): both R207 sweep pins verified by trace (rung datom itself is _META_ATTRS-excluded at ops.py:2655, so claim row is sole evaluated row — cleaner attribution than dispatch sketch). Census confirmed now_dt halves unreachable-false (_normalize_now raises on garbage at :2614 before use) and `_lc or ttime` value-equivalent (corr map sets every candidate unconditionally). BUT the R207 vt_dt disposition was FALSIFIED: garbage valid_to is reachable without chain-valid forgery via the shredded-exemption path — a both-consistent garbage valid_to (keep-wrapper content+column) on a keyless enc row skips datom_id recompute (_stored_checkable False, txlog.py:773-791) and passes parity, reaching ops.py:2676. Correction recorded in the R207 entry above. Pins-only fix same round: garbage-valid_to sweep pin (keep-wrapper tamper + destroy_key, sweep inside TTL) -> not swept, no crash. Parent mutant: vt_dt-guard deletion RED (TypeError at :2676) — note it REDs all sweep pins, since vt_dt=None is the common vt-less case; the garbage pin covers the legacy-string leg specifically. Full suite: 1035 passed.

## Round 209 (PARTIAL, 1 P3 pin gap)

Re-review of `73dc013`+`fcf7ea8` (1035 tests): garbage-valid_to pin verified genuine (enc precondition traced to unconditional wrap at append; bare destroy_key leaves row non-dead; corr init mechanism corrected vs sketch); record correction exact; marginal discrimination confirmed (guard-swap mutants `vt_dt is not None`->`vt is not None`/isinstance-str are RED only on the garbage-string row). Census of the aged/expired block closed (now_dt unreachable-false, `_lc or ttime` value-equivalent — both examined-not-filed). One new P3, pins-only fix same round: ttl_sweep wall-clock fallback (`now or utc_now()`, ops.py:2616) reachable but unpinned discriminatingly — every test call passes explicit now except one empty-log now=None call (swept==0 either way), so deletion silently no-ops default sweeps. Parent mutant CONFIRMED survivor first (16 ttl_sweep tests green under deletion), then pin added: epoch-old (2020-01-01) observation + default ttl_sweep(log) -> swept. Deletion mutant RED on pin, restored GREEN. Full suite: 1036 passed.

## Round 210 (PASS)

Re-review of `658c217` (1036 tests): **PASS**, no findings. R209 default-now pin verified sole-catch by trace (deletion -> now_dt None -> both aged/expired guards False -> silent no-op; empty-log survivor logic exact). Sibling recall fallback (ops.py:1257) census disposition MUTANT-CONFIRMED parent-side: deleting `now or utc_now()` in recall REDs tests/test_corpora.py (2 failed, sqlite IntegrityError at delivery_audit insert ops.py:1678 — delivered_at NOT NULL), restored GREEN — recall fallback is pinned at coordinator altitude via no-now delivering calls; its t_eval leg alone would be dual-covered by paging.py:91 internal fallback. Other _normalize_now None-passthrough consumers examined-not-filed (append coordinator fallback txlog.py:953; forget explicit fallback ops.py:2851-2853; _wisdom_gates dual-covered; handoff validated-unused; bench/portability coordinator-fed). Real-clock pin decision (R-2): keep epoch-old real-clock pin as-is — it covers the real utc_now body, failure direction is fail-safe (spurious RED only, never vacuous GREEN), margin ~365x threshold; optional monkeypatch hardening declined. Docs-only round; no code change.

## Round 211 (PARTIAL, 5 P3 groups / 9 pins)

Fresh hunt outside R193-R210 censused scans at `e1f4374` (1036 tests): no live P0/P1/P2; five P3 pin-gap groups, ALL mutant-confirmed survivors parent-side before pinning (targeted suites green under each deletion/flip), pins added same round (no live-code change): (1) dedupe Jaccard ==0.9 boundary — 14-vs-13-token subset pair (9/10 shingles) collapses. (2) Budget equalities — reserve==64 rejected INVALID_BUDGET; exact fit (item_tokens 33 at eff=33/max=97) delivered; per-item cap==33 delivered; cap floor 16 accepted (empty page). (3) Cursor expiry equality — exp==epoch(now) resumes, exp-1 CURSOR. (4) Lease expiry equality at all four sites (acquire/renew/append/rebuild) via monkeypatched wisdom.txlog.utc_now fixed instant (ttl=0 leases dead at expiry instant; acceptability decided R-2: module-global lookup at all sites, hermetic). (5) Facets — owner="" rejected OWNER_REQUIRED at promote (denied) and resolve_conflict (raised); always-tier delivers system-eff wisdom item (geometry: W6 system setup + post-promotion retire of user reassert copy, which otherwise outranks/dedupes it — rung is per-entity). Mutants parent-run (12): dedupe `>`, reserve `<`, fit `>=`, cap `>=`, capfloor `<=`, cursor `<=`, lease acquire/renew `>=` + append/rebuild `<`, owner `is None` x2, always-tuple deletion — each RED on its pin, restored GREEN (two batch anomalies traced to stale-bytecode same-second restores; direct reruns with sleeps confirm RED). Census falsification: txlog.py:953 append-fallback deletion REDs test_cli (7 failed) — already pinned at coordinator altitude, no new pin. Full suite: 1045 passed.

## Round 212 (PARTIAL, 1 P3 pin gap)

Re-review of `e531a22` (1045 tests): all eight R211 claims verified genuine by trace (dedupe float-exact 9/10 with conflict-opposition absent across entities; budget gate order per-item-validation before reserve; cursor payload completeness with exp-only override; lease monkeypatch reaches all four module-global utc_now sites; owner legs pre-W-gate / pre-load; always-tier sole-candidate geometry after reassert retire). One new P3 adjacent to claim 2's helper, pins-only fix same round: _validate_budget shared schema floors unpinned at handoff altitude (ops.py:182 max_tokens<32, :185-186 max_items<1) — masked at recall by reserve (:1249) and recall's own max_items check (:1255), but sole guard at handoff. Parent mutant-CONFIRMED both survivors first (handoff+budget targeted tests green under each deletion), then pins: handoff max_tokens=31 -> WISDOM_E_INVALID_BUDGET (deletion -> BUDGET_TOO_SMALL); handoff max_items=0 -> INVALID_BUDGET (deletion -> silent success). Each deletion RED on its pin only, restored GREEN. Full suite: 1047 passed.

## Round 213 (PARTIAL, 2 P3 pin gaps + 1 live strictness fix)

Re-review of `e265b3d` (1047 tests): both R212 floor pins verified by trace (deterministic BUDGET_TOO_SMALL under deletion since +64 envelope alone exceeds 31; max_items sole-guard at handoff); recall masking re-verified (reserve covers <32 at code altitude — message-text differs, no pin asserts text; own max_items gate identical); schema parity spot-checked (defs minima 32/1/16 match helper). Two new P3s: (F1) _validate_budget non-dict/type legs unpinned at handoff altitude; (F2) recall per_item reject-side unpinned. Parent mutant-CONFIRMED all survivors first (6 deletions green on targeted suites), then: pins for budget=123 / max_tokens str+float / max_items str+float+True at handoff and per_item 15/str/float at recall — each deletion RED on its pin (TypeError crash or silent acceptance), restored GREEN. Semantics decision (R-2, recorded): budget object present-but-missing max_tokens was leniently defaulted (1500/2000) contradicting schema required:["max_tokens"] (defs.json + spec §1445; spec default applies only when budget absent entirely, §885) — live fix same round: present-but-missing now INVALID_BUDGET (default_max kept for absent-budget path only; full suite green, no caller relied on leniency). Full suite: 1049 passed.

## Round 214 (PARTIAL, 1 P3 pin gap)

Re-review of `0425530` (1049 tests): live strictness fix verified correct by trace (placement after non-dict gate; falsy-present values reach type/floor legs; spec basis sound — §1005 tier table is default values per §995-996, not a "{} means defaults" rule, and pre-fix {} never honored it anyway); all in-repo budget producers set max_tokens (hook/MCP/perf/TS/bench scenarios), no breakage; loop mutant matrix verified including float-widening class discrimination. One new P3, pins-only fix same round: required leg pinned only for {} — emptiness-substitution mutant (`if not budget:`) survives the loop pre-pin (parent-confirmed) and would KeyError-escape on {"max_items": 2}. Subcase added to the type-legs loop; mutant RED (KeyError at ops.py:183), restored GREEN. First full run hit one unrelated flake (test_concurrent_appends_no_gaps AssertionError under load; standalone green 1.39s, clean full rerun green). Full suite: 1049 passed.

## Round 215 (PASS)

Re-review of `4476fbc` (1049 tests): **PASS**, no findings. Non-empty missing-key subcase verified sole-catch by trace (loop order: nondict/tok*/items* subcases unaffected under emptiness mutant, {} still raises via `not budget`, new subcase is first/only failure point via KeyError at budget["max_tokens"]); sibling mutant classes (conjunction, key-swap, leg deletion, .get-fallback) all killed by {} or the new subcase; record/flake/count honesty verified (subcase adds zero collected tests, 1049 consistent). Cosmetic only (not filed): stale line-number docstrings in the R212 handoff pins corrected same round (ops.py:182->184, :185-186->:187-188 after the R213 required-leg insertion).

## Round 216 (PARTIAL, 1 P2 + 5 P3 — live fixes + pins)

Fresh hunt outside R193-R215 censuses at `be7ec59` (1049 tests): no P0/P1; one P2 and five P3s, each reproduced RED parent-side before fixing (TDD), fixed/pinned same round: (F1 P2, live) portability verify/export never bound live blob references to the inventory — a live-referenced blob deleted from disk AND manifest verified ok=True and imported with silent loss. Semantics decision (R-2): integrity, not availability — verify is the offline tamper gate (C-802/§14.6) and the manifest is unauthenticated, so live refs (export keep-walk semantics incl. redact/retract/scrubbed exclusions, whole-string fullmatch forms) must be ⊆ manifest blobs or verify fails; export symmetrically refuses STORAGE when keep-set ⊄ source snapshot (checked before dest preflight clears). Pins: deleted-file+manifest-edit verify fails; missing-source export refuses. (F2, live) ingest corrupt part_data/message_data/_iso-time rows dropped silently (skipped_bad_id stayed 0) — all three legs now count (same-class adjacent fixes beyond the filed _iso leg, recorded); pin: 3 corrupt shapes between good parts -> parts==2, skipped_bad_id==3. (F3, live) auditor versions whitespace strings passed the §16.1 gate (truthiness only) — strip check added mirroring metric/denominator legs; pin: system=" " -> invalid P0. (F4, live) differ dereferenced symlinked master.key via copy2 (keys.py refuses) — lstat-refuse symlink/non-regular master in differ copy leg; pin: symlinked master -> ValueError. (F5, pin-only) keys chmod-tighten leg unpinned — pins: 0644 master tightened to 0600 on read; chmod OSError swallowed, key returned (semantics pinned as-is). (F6, live, decision R-2) MCP resources broke for slash-containing project_ids (raw emit vs [^/]+ parse) — quote pid on emit (safe=":" keeps normal pids byte-identical), unquote on read; pin: slash-pid bind -> listed URI reads back. Mutants parent-run (12): F1 export-check deletion, F1 verify-check deletion, F2 x3 increment deletions, F3 strip revert, F4 lstat-leg deletion, F6 quote-pair revert, F5 chmod-leg deletion + swallow removal — each RED on its pin, restored GREEN. Ecosystem note: blob refs are whole-string fullmatch forms by design (embedded mentions are not refs; first F1 pin draft learned this RED-side). Full suite: 1057 passed.

## Round 217 (PARTIAL, 3 P3 — 1 live, 2 pin gaps)

Re-review of `bc31007` (1057 tests): F1-F6 live semantics verified by trace (walks mirror-shaped; missing-live refusal after tx loop — reviewer correction noted: dest blobs-dir clears at portability.py:345-346 precede the loop but are non-destructive for genuine artifacts, destructive purge/writes all post-check; import gate via verify_export before append confirmed). Three new P3s fixed same round: (F1 pin gaps) verify/export walk sub-legs unpinned — bare-form elif, dict-keys extends (verify + export), scrubbed roots [v], list extend, live roots whole-d, redact/retract exclusion each mutant-CONFIRMED survivor pre-pin where applicable (bare-elif and scrubbed-swap verified green on targeted suites), then pins: bare/list/provenance-position verify-False on delete, dict-key export-kept+verify-False, scrubbed-provenance verify-ok, redact-tombstone verify-ok; 7 deletion/swap mutants RED on respective pins. (F2 live) differ followed a symlinked .wisdom/keys directory (only final master component was lstat-checked, diverging from keys.py both-component refusal) — keys-dir symlink refusal added; pin RED->GREEN, deletion mutant RED. (F3 pin) FIFO master: pin added (ValueError at HEAD); S_ISREG-clause deletion empirically EQUIVALENT on this interpreter (copy2 fails fast -> ValueError, no hang — reviewer hang sketch falsified by parent run) — clause kept as fail-closed defense, equivalence recorded. Full suite: 1065 passed.

## Round 218 (PARTIAL, 1 P3 pin gap)

Re-review of `4ed5b84` (1065 tests): F2 keys-dir refusal and F1 keep/verify walk semantics verified by trace (reviewer correction accepted: dest blobs-dir clears at portability.py:345-346 precede the tx loop but are non-destructive for genuine artifacts — destructive purge/writes all post-check); F3 FIFO pin verified with equivalence read as interpreter-scoped (repo has no pytest-timeout defense; clause kept, HEAD safe on all matrix legs). One new P3, pins-only fix same round: export _ref_all walk bare-elif (:683-684) and dict-keys extend (:686) sub-legs unpinned in sole-source form — genuine redact tombstones dual-cover via the tombstone blob_refs scan, but a crafted tombstone without blob_refs (valid per _validate_datom optionality) leaves the whole-content _ref_all walk as sole exclusion source; deletion leaks the erased blob into the export manifest with verify still green. Parent mutant-CONFIRMED both survivors pre-pin (32 portability tests green under each deletion), then pins: bare-ref and dict-key dead datoms + crafted no-blob_refs tombstone (direct log.append) -> export omits blob (manifest + dest absent) and verify ok. Each deletion RED on its pin post-pin, restored GREEN. Full suite: 1067 passed.

## Round 219 (PARTIAL, 1 P3 pin gap)

Re-review of `c7c8f6f` (1067 tests): both R218 sole-source pins verified genuine by trace (craft passes both append gates; _redacted_ids harvest unconditional on original_id; bare/dict-key legs sole-source as claimed; verify sanity leg correct). Census refuted one dispatch parenthetical: _ref_all list-extend (:688-689) was NOT sole-source-pinned by R123 (nested tombstone list path dual-covered by originals' direct prefixed refs). One P3, pins-only fix same round: parent mutant-CONFIRMED survivor first (list-extend neutralization green on 34 portability tests), then pin: list-form dead ref ([blob:sha256:<h>]) + crafted no-blob_refs tombstone -> export omits blob (manifest + dest absent), verify ok. Mutant RED on pin (leaked blob), restored GREEN. _ref_all walk census now complete: prefixed (R123 conjoint), bare (R218), dict-keys (R218), dict-values (R123 conjoint), list (R219) — every sub-leg pin-killed (prefixed/values conjoint-killed via R123+R218/R219 pins, not sole-source; census corrected at R220). Full suite: 1068 passed.

## Round 220 (PARTIAL, 1 P3 pin gap)

Re-review of `d4e0d1b` (1068 tests): list-extend pin verified sole-catch by trace (first-failure at manifest assert; verify sanity leg passes under mutant as dispatched); census by legs confirmed complete except root dimension. One new P3, pins-only fix same round: _ref_all whole-content root provenance dimension unpinned — every provenance-erased export pin is genuine-forget form dual-covered by the tombstone blob_refs seed scan, so narrowing `_stack = [content]` to `[content.get("v")]` predicted survivor. Parent mutant-CONFIRMED survivor first (35 portability tests green under narrowing), then pin: provenance-position dead ref (source_ref=blob-form) + crafted no-blob_refs tombstone -> export omits blob (manifest + dest absent), verify ok. Mutant RED on pin (leaked blob), restored GREEN. R219 census sentence corrected in place (prefixed/values conjoint-killed, not sole-source; prov-root now sole-source pinned). Full suite: 1069 passed.

## Round 221 (PARTIAL, 1 P3 live measurement bug)

Re-review of `f660e87` (1069 tests): provenance-root pin verified sole-catch by trace (first failure at manifest assert; verify sanity leg passes under mutant as dispatched); genuine-forget dual-cover via tombstone blob_refs seed confirmed; field census complete incl. reviewer refinement that e-position refs are admitted by ENTITY_PATTERN (conjointly pin-killed at leg level, no distinct leg). One new P3 on a fresh surface, live fix same round: bench portability_fidelity counted blob availability from projection rows' v only (metrics.py:306-308) — provenance/e-position refs missing in B reported falsely clean (spec §16.7 has no position limit; measurement-integrity §16.10). Fix: refs scanned over whole plain contents of A's live datoms (projection rows carry only provenance_digest, which must not be walked as a bare-hex ref); WisdomError wrapped to bench ValueError family; missing row ValueError. Pin: v-position + provenance-position refs both deleted in B after export/import -> missing==2 (HEAD was missing==1, value 1.0). Mutant (v-only scan) RED, restored GREEN. Full suite: 1070 passed.

## Round 222 (PARTIAL, 2 P3 — 1 live, 1 pin gap)

Re-review of `4d08d5d` (1070 tests): whole-content fidelity fix verified by trace (scan-set semantics unchanged beyond position coverage — live pa set, deleted-in-B refs still counted; provenance_digest never walked; error-family wrap mirrors canonical wrapper). Two new P3s fixed same round: (F1 pin gap) bench _blob_refs sub-legs (bare elif, dict keys, list extend, e-position root) had no pins — parent mutant-CONFIRMED all four survivors pre-pin (bench_v1 green under each), then one pin with four datoms (bare v / dict-key v / list v / e-position refs, all deleted in B -> missing==4); each deletion RED on pin. (F2 live) _blob_exists counted non-regular B entries (directory/FIFO/symlink named <64hex>) as present — false-clean availability. Fix (semantics decided R-2, mirroring load_scenario_jsonl lstat+S_ISREG precedent): lstat + S_ISREG, FileNotFound -> missing, other OSError -> ValueError; symlink-to-regular also counts missing (lstat link mode). Pin: dir/FIFO/symlink subcases -> missing==1 each (RED pre-fix on dir at least); revert-to-exists() mutant RED. Full suite: 1072 passed.

## Round 223 (PARTIAL, 2 P3 pin gaps)

Re-review of `94d99e9` (1072 tests): F1 sub-leg pins and F2 lstat semantics verified by trace (except-order load-bearing: FileNotFoundError before OSError; symmetric false-present census across bench/portability/MCP/ops/keys/hook/txlog found clean — _snap_blobs union confirmed fail-closed via _read_regular_bytes STORAGE at preflight). Two new P3s, pins-only fix same round: (F1) _blob_exists non-ENOENT OSError->ValueError leg unpinned (merge-to-False mutant would silently count ENOTDIR/EACCES refs missing) — parent mutant-CONFIRMED survivor first (bench_v1 green), pin: B sha256 dir replaced by regular file (ENOTDIR) -> ValueError "blob stat failed"; merge mutant RED. (F2) load_scenario_jsonl S_ISREG predicate deletion-survivable (CLI route pre-gated by identical cli.py predicate; direct route unpinned non-regular) — parent mutant-CONFIRMED survivor first (bench_v1 + CLI FIFO pin green under deletion), pin: symlink-to-regular scenario via direct load_scenario_jsonl -> ValueError "non-regular scenario file" (non-hanging discriminant; dir subcase would not discriminate via read_text OSError catch); deletion mutant RED (loads successfully). Full suite: 1074 passed.

## Round 224 (PARTIAL, 3 P3 pin gaps)

Re-review of `097d55e` (1074 tests): both R223 pins verified by trace (ENOTDIR sibling-subclass logic; symlink discriminant correctly avoids dir-equivalence and FIFO hang); full bench stat-leg census otherwise complete (FileNotFound arm, S_ISREG-False arm, predicate, load_scenario OSError/MemoryError lstat/read arms all pinned). Three new P3s, pins-only fix same round: (F1) _blob_exists present leg unpinned — every prior availability assert expected present==0, so constant-False mutant survives (parent-confirmed); pin: present B blob -> {"present":1,"missing":0}. (F2) load_scenario read_text OSError member unpinned (MemoryError twin pinned R113) — pin via monkeypatched Path.read_text PermissionError (uid-independent, R113 style) -> ValueError; OSError-member deletion RED (raw PermissionError). (F3) lstat except-tuple TypeError/RuntimeError members unpinned — pins: load_scenario_jsonl(123) -> ValueError; monkeypatched Path.lstat RuntimeError -> ValueError; each member deletion RED. Mutants parent-run (4): present->False, read OSError-member del, TypeError-member del, RuntimeError-member del — survivors confirmed pre-pin on targeted suites, RED post-pin, restored GREEN. Full suite: 1077 passed.

## Round 225 (PASS)

Re-review of `0b57068` (1077 tests): **PASS**, no findings. All three R224 pins verified sole-catch by trace (present leg: only present>=1 assert in suite, constant-False mutant survivor logic exact; read_text OSError member: PermissionError subset caught, deletion leaks raw; lstat tuple members: Path(123) TypeError inside try, RuntimeError monkeypatch ordering safe). Bench/metrics stat-leg census now complete: _blob_exists (S_ISREG true/false, FileNotFound, non-ENOENT OSError, except-order conjoint) and loader lstat/read_text legs (all four except members, S_ISREG predicate, happy paths) each pin-killed. Docs-only round; no code change.

## Round 226 (PARTIAL, 7 P3 pin gaps)

Fresh hunt outside R193-R225 censuses at `6f845ac` (1077 tests): no live P0-P2 traced; seven P3 pin gaps, ALL mutant-confirmed survivors parent-side before pinning (targeted suites green under each deletion/flip), pins added same round (no live-code change): (1) Python demarcate + pid-sanitize unicode separator legs — unit pin over all six separators incl. CRLF-as-one-token (MCP), hook-altitude U+2028/29/0085 forged-segment pin, pid sanitize pins at hook and MCP altitudes. (2) Ingest limit effect + ORDER BY legs — limit=1/limit=0 exact counts; sessions inserted out of time_updated order assert append order, parts inserted out of time_created order assert intra-tx order. (3) keys.py keys-directory symlink leg — symlinked .wisdom/keys -> ValueError at load_or_create_master (file-symlink pin pre-existed). (4) Paging datom-id tie-break — direct rank_candidates exact-tie unit pin (did ascending, insertion descending). (5) Freshness age_seconds negative-fraction floor — lc 0.5s future -> -1 (//1 deletion truncates to 0). (6) CLI verify exit codes — subprocess pin clean rc0 / tampered rc2 (else-branch mutation rc0). (7) TxLog open-migration delivery_audit ALTER entries — legacy fixture dropping all seven WP9 columns, reopen asserts all restored (one-entry deletion mutant RED). Mutants parent-run (12): demarcate unicode-drop x2, pid unicode-drop x2, limit-break deletion, session/part ORDER BY deletions, keys-dir leg deletion, tie-break did deletion, floor deletion, verify rc else->0, exposed ALTER entry deletion — each RED on its pin, restored GREEN. Full suite: 1088 passed.

## Round 227 (PARTIAL, 1 P3 pin gap)

Re-review of `a15b287` (1088 tests): all seven R226 pin groups verified genuine by trace (demarcate CRLF-as-one exactness, hook forged-segment splitlines detection, ingest limit/order geometries, keys-dir final-component lstat semantics, tie-break conjoint fields, age floor, CLI verify rc legs, ALTER per-entry sensitivity). One new P3 at finer granularity, pins-only fix same round: pid-sanitise char classes ([\r\n\u2028\u2029\u0085] at hook.py:180 and mcp_server.py:269) exercised only \u2028 (+\n at MCP pre-existing), and hook _demarcate \r/CRLF legs had no hook-altitude pin. Parent mutant-CONFIRMED three representative survivors first (hook pid \r deletion, MCP pid \u2029 deletion, hook demarcate \r-alt deletion — targeted suites green), then extended pins: pid loops over all five separators at both sites (fresh bind per separator), hook forged string gained \r and \r\n segments with no-raw-\r + no-bare-prefix-line asserts (CRLF-alt deletion produces a bare-prefix artifact line — first sharpened assert attempt via contiguous double-prefix was wrong-shaped and caught parent-side by mutant run). Each deletion RED on its pin post-extension, restored GREEN. Full suite: 1088 passed (extended pins, no new test fns).

## Round 228 (PARTIAL, 1 P3 live TS bug)

Re-review of `9eeb44c` (1088 tests): per-alternative pid/demarcate pins verified by trace (single-alternative deletions RED via splitlines truncation at first assert; CRLF-as-one disjointly discriminated by bare-prefix-line assert); no remaining separator leg at any of the three sites (TS clean() regex leg hash-pinned). One new P3 live-code finding on fresh trace, fixed same round: TS resolvePid applied display clean() to the measured pid and cached/returned it for ALL uses incl. wire project_id (baseRequest) — for separator-bearing bound pids every TS op silently fails PROJECT_NOT_FOUND (fail-open, denial only; Python hook/MCP sanitize display-only and keep raw wire pid). Fix (both byte-identical TS copies): resolvePid returns raw pid (measure raw + cache raw; fallback raw basename, matching Python cli/hook fallback), new module-level cleanPid() applied only at the two identity-line constructions (primeBrief, tool.execute.before) mirroring hook.py:180/mcp_server.py:269. Segment/whole hash constants updated in-commit (call/primeBrief/tool_before/whole changed; demarcate/recordExposure/checkpoint/compacting/tool_after unchanged); pre-fix file restore REDs the hash pin, fixed file GREEN (TS execution remains trace-altitude recorded residual). Full suite: 1088 passed.

## Round 229 (PASS)

Re-review of `b2765ae` (1088 tests): **PASS**, no findings. TS raw-wire fix verified by full dataflow trace (only three resolvePid consumers: baseRequest raw, two cleanPid-wrapped identities; cache stores raw; fallback raw+uncached; sole .replace in file; byte-parity pinned). Segment-boundary membership verified (cleanPid block in call segment; identities in primeBrief/tool_before; resolvePid body whole-only) with hash values + suite parent-reported (static-only round). Reviewer residual (4) — TS fallback lacks Python's `or 'local'` leg for root/empty basenames — taken same round (R-2 parity over convenience): `path.basename(directory) || "local"` in both copies, whole-hash constant updated, wp12 + full suite green. Loop continues per R-3.

## Round 230 (PASS)

Re-review of `faf83d5` (1088 tests): **PASS**, no findings. Local-fallback polish verified by trace (both TS copies identical fallback line; whole-only segment membership — fallback body sits in no named segment, only whole hash changed; parity pin + parent recompute with test's own _norm). Dot-segment class ("." / ".." basenames) assessed unreachable under the host contract (plugin directory is a canonical absolute path; a filesystem entry cannot be named "."/"..") and benign if injected (binds consistently via first-writer, no cross-log bleed, later surfaces read bound meta first; Python surfaces themselves disagree for "." so no unique parity target exists) — recorded as residual, no code change (R-2). Docs-only round.

## Round 231 (PARTIAL, 7 P3 pin groups + 1 live hook fix)

Fresh hunt outside R193-R230 censuses at `1bfcb8b` (1088 tests): no live P0-P2 traced except F8 semantics; eight P3s dispositioned same round. Parent mutant-CONFIRMED survivors first (targeted suites green under each of 13 deletions/swaps; F8 pin RED-first by construction), then pins/fix: (F1) Wilson CI exact values at 6dp ((0,10)=[0,0.277533], (1,4)=[0.045587,0.699358], (1,1)=[0.206549,1]) — variance and z mutants RED. (F2) keys nonce-length leg (15-byte-nonce correctly-tagged craft rejected) + master length leg (66-hex/33-byte master rejected). (F3) authority_for precedence joints conflicted>untrusted and revoked>conflicted unit pins (block-swap mutants RED). (F4) freshness unverified>unknown joint (future-valid sourced + all-None sourced variants). (F5) verify_chain prev_tx column-only tamper -> returns 2 (envelope/digest untouched). (F6) measure verdicts_by_reason exact dict {stale:2, expired:1} incl. planted multi-code row and empty-codes rely row (split-drop and if-code-drop mutants RED). (F7) MCP exact annotation matrix (all five tools) + template (uriTemplate,name,mimeType) tuples (hint deletions + mime swap RED). (F8 LIVE, semantics decided R-2) hook PostToolUse `or`-coalesce silently dropped falsy-but-present tool outputs (0/False/{}/[]) and could substitute a fallback key's payload — chain now takes first value not in (None, "") (present-value precedence; "" placeholder still falls through per benign-"" family, None skipped), so falsy payloads canonicalize ("0"/"false") and checkpoint; pin covers zero/false/empty-fallthrough/precedence subcases. Mutants parent-run (14): each RED on its pin, restored GREEN. Full suite: 1096 passed.

## Round 232 (PARTIAL, 3 P3 pin gaps)

Re-review of `605d355` (1096 tests): all eight R231 claims verified by trace (Wilson values independently recomputed at 6dp; F8 live semantics incl. {} / [] canonicalization traced correct). Three new P3s, pins-only fix same round: (F1) hook falsy pin left None-sentinel and "response"-key legs unpinned — extended loop with none-fallback, absent-fallback, response-only, response-zero, empty-dict, empty-list subcases; parent mutant-CONFIRMED both survivors first (None-sentinel deletion, response-key deletion green on hook suite). (F2) verify_chain seq disjunct unpinned (prev-tamper pin covers sibling) — pin: tx_seq column-only tamper 2->3 (prev/digest intact) -> verify_chain()==3; seq-deletion mutant RED, survivor confirmed pre-pin on test_txlog. (F3) measure verdicts IS NOT NULL leg unpinned — NULL-codes planted row added to exact-dict pin (expected unchanged); deletion mutant RED (AttributeError escapes measure), survivor confirmed pre-pin on outcome_loop. Full suite: 1097 passed.

## Round 233 (PARTIAL, 3 P3 pin gaps)

Re-review of `ce669f1` (1097 tests): all R232 pins verified by trace (hook subcase semantics incl. 0/False/{}/[] canonical forms; seq-disjunct sole catch with return-value discrimination; NULL exclusion with AttributeError escape under deletion). Three new P3s in the same PostToolUse block, pins-only fix same round: (F1) empty-final-text silence guard (`if text:`) unpinned — pin: absent/all-None/all-""/whitespace-only docs checkpoint nothing (guard-deletion mutant checkpoints v=""); both-strips deletion caught by whitespace subcase. (F2) "response" precedence joints unpinned (tuple position only analog-covered) — subcases tool_response>response and tool_output>response; both swap mutants RED. (F3) 12000-byte truncation slice unpinned — pin: 13000-char input checkpoints exactly 12000 chars; multibyte straddle at byte 12000 drops the partial char (decode-ignore leg); slice-deletion mutant RED. Parent mutant-CONFIRMED all four survivors first (hook suite green under each), RED post-pin, restored GREEN. Full suite: 1099 passed.

## Round 234 (PARTIAL, 3 P3 pin gaps)

Re-review of `3c447ca` (1099 tests): all R233 pins verified by trace (silence guard sole-catch incl. compound-strips; pairwise precedence joints; truncation/straddle exactness; response-first swap fails both new subcases — dispatch "exactly one" sketch corrected, repo record accurate). Three new P3s in the same PostToolUse block, pins-only fix same round: (F1) hook strip legs (:138 str-branch, :143 post-truncate) survive single deletion (rescued by the other strip) — exact-v subcases: leading-spaces+13000x -> "x"*12000 (strip-138 deletion mutant keeps 11997 x's), boundary-space -> "x"*11999 (strip-143 deletion mutant keeps trailing space). (F2) digest/entity/idempotency derivation unpinned — pin: two distinct outputs same session retained (2 datoms, exact vs), redelivery of first dedupes (still 2), exact e=tool:{session}:{sha256(v)[:12]} + provenance channel/session asserts; constant-digest mutant REDs (idempotency collision silently loses second output). (F3) record wording: response-first permutations fail both precedence subcases (exactly-one holds only for the middle swap) — corrected here. Parent mutant-CONFIRMED all three survivors first (hook suite green under strip138-del, strip143-del, digest[:0]), RED post-pin, restored GREEN. Full suite: 1100 passed.

## Round 235 (PARTIAL, 4 P3 pin gaps)

Re-review of `da03901` (1100 tests): strip-leg and derivation pins verified by trace (byte-exact geometries; digest[:0] collision swallowed fail-open exactly as claimed). Four new P3s in the same block, pins-only fix same round: (F1) idempotency-key session/harness components unpinned — cross-session (s1->s2 same text retained, exact e's) and cross-harness (claude->opencode direct handle, same session+text retained) pin; each component-omission mutant RED (silent loss via mismatch swallow). (F2) provenance harness_id unpinned at hook altitude — asserted in derivation pin (claude) + cross-harness pin (opencode third datom); harness<-session swap mutant RED. (F3) charset literals pinned only on ASCII/U+0020 geometries — tab-lead/tab-boundary exact-v subcases (kill space-only strip mutants at :138/:143), café dict canonical-v subcase (kills latin-1 decode), é*7000 subcase with exact v + e-digest assert (kills latin-1 encode at :143 and digest encode at :150). (F4) absent-path initialization legs (raw=None, text="") deletable invisibly at CLI altitude (main swallows NameError) — direct handle() absent-input silence pin chosen over equivalence residual (handle is a directly-pinned boundary); each init-deletion mutant RED (raw NameError escapes handle). Parent mutant-CONFIRMED all ten survivors first (hook suite green under each), RED post-pin, restored GREEN. Full suite: 1103 passed.

## Round 236 (PARTIAL, 1 P3 live + 1 P3 pin gap)

Re-review of `13d589b` (1103 tests): all R235 pins verified by trace (cross-session/harness retention sole-catch per component; charset byte-exact geometries; direct-handle init legs). Two new P3s: (F1 LIVE, denial-only) PostToolUse idempotency-key raw interpolation `hook:{harness}:{session}:tool:{digest}` is neither injective nor pattern-safe over hook-accepted alphabets — colon-bearing pairs collide live ((a,"b:c") vs ("a:b","c") -> IDEMPOTENCY_MISMATCH, second output lost at CLI altitude), boundary-shift pairs collide under colon deletion, and non-ASCII/overlong sessions produce keys failing ops pattern/length gates (INVALID_REQUEST escapes handle). Fix (decision R-2): derivation hashed — sha256 over length-prefixed harness/session/digest (surrogatepass encode) truncated to 32 hex under fixed "hook:" prefix (37 chars, pattern-safe, injective modulo hash); pin: boundary-shift pair retained, colon-collision pair retained, café session retained, 200-char session retained (pre-fix REDs: mismatch escape + invalid-key escape). Raw-interpolation revert mutant RED. (F2 pin gap) strip-charset subset mutants survive both strip legs (only space/tab geometries pinned) — lead/boundary subcases spanning \n\r\v\f\u00a0 added; any proper-subset strip mutant RED (slice-budget/trailing-char asserts), survivors confirmed pre-pin. Parent mutant-CONFIRMED F2 survivors first (hook suite green under strip(" \t") at each leg). Full suite: 1104 passed.

## Round 237 (PARTIAL, 2 P3 live + 1 P3 pin gap)

Re-review of `9396208` (1104 tests): hashed PostToolUse derivation verified injective/pattern-safe by trace (length-prefixed parse proof; café/long/colon retention); strip geometries byte-exact. Three new P3s: (F1 LIVE) _request default key (hook.py:35) still raw-interpolated harness/session/boundary for recall + boundary-checkpoint legs — café/long sessions INVALID escape losing briefs/checkpoints, colon pairs collide, and Stop vs SessionEnd (both boundary "stop") collide with different payloads on benign alphabets. Fix: _request gains event label param (recall sites pass event, checkpoint site passes event) and derives key as sha256 over length-prefixed (harness, session, label) truncated 32 hex — pattern-safe, Stop/SessionEnd distinct, redelivery dedupe preserved. (F2 LIVE) hook entity ids interpolated raw session (tool:{session}:…, task:{session}) — whitespace/control/NUL/oversize sessions rejected downstream by ENTITY_PATTERN despite entry acceptance. Fix: _entity_session() percent-encode+hash-suffix encoding mirroring ops.py:383-389 precedent applied at both entity sites (benign sessions change e format: tool:s1-<hash12>:{digest}); pin: space/NUL/600-char sessions retained with exact encoded e. (F3 pin gap) boundws NBSP omission mutant survived (straddle dropped NBSP under both) — geometry corrected to x*11994+ws(6B) so slice ends exactly at 12000 incl. both NBSP bytes; subset-strip mutants at both legs RED. Parent mutant-CONFIRMED: F3 strip subsets pre-pin survivors; F1/F2 pins RED pre-fix (pattern/mismatch escapes), raw-revert mutants RED post-pin. Full suite: 1106 passed.

## Round 238 (PARTIAL, 1 P3 live TS + 2 P3 pin gaps)

Re-review of `c0d3b89` (1106 tests): Python F1 hashed derivation + F2 entity encoding verified by trace (length-prefixed parse injective incl. colon/NUL pairs; entity fit ≤71 chars vs 511 pattern; except-order and fallback parity traces correct). Three new P3s closed same round: (F1 LIVE, denial-only) TS adapter still raw-interpolated sessionID/callID into idempotency keys (brief/ckpt/sub) and entity ids (task/tool) in both copies — separator-bearing or oversize host IDs would fail ops pattern/entity gates silently (fail-open handlers). Fix: entitySession() (percent-encode unsafe + sha256[:12] suffix, mirroring ops.py:383-389) and idemKey() (length-prefixed parts hashed, 32 hex) helpers in both byte-identical TS copies; five sites converted (brief key, ckpt key, sub key, task e, tool e with both segments encoded); segment/whole hash constants updated (primeBrief/checkpoint/tool_before/tool_after/whole changed; call/recordExposure/demarcate/compacting unchanged — helpers placed in whole-only region). (F2 pin gap) task-entity site unpinned — Stop subcases with space/NUL/600-char sessions asserting retained exact encoded e. (F3 pin gaps) _request derivation boundary-shift + NUL pairs pinned (concat and NUL-separator mutants RED); dead fallback leg (boundary/"recall" label default, unreachable from handle — all sites pass event or explicit key) recorded equivalent-disposition, left in place. Boundws NBSP geometry also corrected this round (see R237 F3 note in dispatch). Parent mutant-CONFIRMED: TS pre-fix restore REDs hash pins; concat/NUL-sep derivation mutants RED on new subcases; strip subsets RED on corrected geometry. Full suite: 1106 passed.

## Round 239 (PASS)

Re-review of `8e82873` (1106 tests): **PASS**, no findings. TS entitySession/idemKey fix verified by full dataflow trace (only three resolvePid consumers; helpers in whole-only region; five converted sites byte-present in both copies; segment memberships match updated constants scope); Python task-entity and _request boundary-shift/NUL pins verified sole-catch (concat and separator-only mutants RED by trace; fallback leg dead/equivalent by trace — all handle sites pass event or explicit key). Recorded residuals bounded, not filed: lone-surrogate lossiness in TS Buffer/hash encoding (pattern-safety intact, server-rejected at ops gate for sessions; callID path is trusted host-generated ASCII), ckpt 32-bit _h + timestamp preserved semantics (pre-existing, hash-pinned). Docs-only round.

## Round 240 (PARTIAL, 2 live P3 + 6 pin P3)

Fresh hunt outside R193-R239 censuses at `72b7ecb` (1106 tests): no P0/P1/P2 traced; eight P3s dispositioned same round. Parent mutant-CONFIRMED survivors first (targeted suites green under each of 8 pre-pin deletions/swaps; Node timeout semantics execution-verified: NaN/negative throw RangeError caught by call() -> all TS ops inert, 0 = no timeout). Fixes/pins: (F1 LIVE) hook brief-cache filename lossy (_safe sanitize+truncate collides distinct sessions -> later first brief suppressed) — _safe now verbatim only when sanitization is identity and ≤64 chars, else percent-style truncated enc + sha256[:12] suffix (benign names unchanged, existing planted-path pins preserved); collision + long-prefix pairs prime both. (F2) conformance verify mapping-equality + overlap legs deleted-survivable — monkeypatched spec_ids/registry pins for unmapped, unknown, double-mapped. (F3) TxLog trigger existence — all 8 triggers asserted present + tx_no_delete enforcement spot-check. (F4) MCP blob binary arm — correctly-digested binary blob -> octet-stream+base64 exact, text arm mime asserted. (F5 LIVE) TS timeout env parsing: Number("abc")=NaN / "0" / negative reached execFileSync timeout raw (throw/no-timeout) — finite-positive-or-default-2000 guard in both copies, whole-hash updated (pre-fix restore REDs hash pin). (F6) keys v1 frozen vector — independently replicated stream/subkeys/MAC construction (hashlib/hmac only, >64-byte plaintext spanning counters 0-2) decrypts via module; label-swap and counter-endian mutants RED (endian mutant caught parent-side requiring multi-block plaintext: counter-0-only vector is endian-invariant). (F7) ingest conjoint counters — secret+corrupt-message and oversize+corrupt-message parts count by first-hit leg (secrets/oversize==1, bad_id==0); leg-swap mutant RED. (F8) measure stale_returns expired member — stale+expired exposed rows -> exactly 2. Mutants parent-run (10): each RED on its pin, restored GREEN. Full suite: 1113 passed.

## Round 241 (PARTIAL, 2 live P3 + 2 pin gaps)

Re-review of `676a213` (1113 tests): R240 fixes verified by trace (brief-cache intra-mode pairs, conformance legs, trigger existence, MCP mime arms, frozen-vector independence, conjoint counters, stale_returns member). Four new P3s: (F1 LIVE) hook brief filename still non-injective across branches/modes — hashed-branch output is itself verbatim-safe (branch overlap pair) and inject-vs-subagent / subagent-partition tuples concatenate ambiguously. Fix: _brief_name over length-prefixed tuples — verbatim only for single safe part ≤64 not matching hashed-codomain shape (benign "s1" unchanged, planted-path pins preserved), hashed otherwise; subagent names derive from ("subagent", session, agent) tuple. Pins: branch-overlap, inject-vs-subagent, partition pairs all prime distinctly. (F2 LIVE) TS timeout guard admitted fractional/oversized values — Node-probed parent-side before fixing: 1500.5 throws ERR_OUT_OF_RANGE (caught -> inert), 2^31/2^32/1e20 accepted as no-op timeouts; guard tightened to integer in (0, 2147483647] else 2000 in both copies, whole-hash updated. (F3 pin) conformance leg3 restore was dead code (re-installed the lambda it meant to undo from) — capture original spec_ids before patching + isolation assert (no unmapped/unknown problems in leg 3); restore-break mutant RED. (F4 claim accuracy) frozen vector was 56 bytes / counters 0-1 (dispatch said >64/counters 0-2; reviewer trace used dispatch figure) — plaintext lengthened to 79 bytes spanning counters 0-2, endian mutant RED. Parent mutant-CONFIRMED pre-pin: F1 pins RED-first (live repro: second brief suppressed), the R237 F3 NBSP-omission strip mutant was already RED on the exact-12000 geometry in-file (dispatch count text misstated it; no pin change needed there beyond R240). Full suite: 1114 passed.

## Round 242 (PARTIAL, 1 live P3 + 1 pin gap + record fix)

Re-review of `0d31d4f` (1114 tests): all R241 claims verified by trace (TS timeout domain incl. fractional-throw/oversized-noop Node semantics parent-probed; _brief_name injectivity modulo hash altitude with benign verbatim preservation; conformance isolation; frozen-vector counter span). Three new P3s: (F1 LIVE, denial-only) non-string agent_id/agent_type crashed _brief_name with raw TypeError escaping handle() (CLI swallowed -> brief lost) — typed-reject fix mirroring session_id contract (present non-None non-string agent fields -> INVALID_REQUEST before tuple derivation; string control delivers brief). (F2 pin gap) branch-overlap pin used pre-fix codomain string, so codomain-exclusion deletion survived — current-codomain pair added (session literally "3_a_b-<sha256('3:a/b')[:12]>" primes distinctly from "a/b"); guard-deletion mutant RED, survivor confirmed pre-pin. (F3 record) R241 entry NBSP parenthetical corrected in place above (R237 F3 attribution). Parent mutant-CONFIRMED: F1 pin RED-first (raw TypeError repro), F2 guard-deletion survivor pre-pin; post-pin both RED, restored GREEN. Full suite: 1115 passed.

## Round 244 (PARTIAL, 3 P3 pin gaps)

Re-review of `3c447ca` (1115 tests): all R243 pins verified by trace (silence guard sole-catch incl. compound strips; pairwise precedence joints; truncation/straddle byte-exact; digest derivation sole-catch). Three new P3s, pins-only fix same round: (F1) _brief_name codomain regex bound .{1,40} unpinned — {1,39} mutant survives (hashed stems for long sessions carry 40-char prefixes; existing pairs use ≤5-char prefixes or length-excluded longprefix) — pin: prefix-40 codomain pair (session literally equal to the 53-char hashed stem of a 71-char session primes distinctly). (F2) verbatim length conjunct (≤64) deletion unpinned — >251-char identity-safe session double-prime suppression pin (verbatim filename exceeds NAME_MAX -> write swallowed -> re-prime RED under deletion; hashed name persists/caches under HEAD). (F3) shadowed agent field leg unpinned (selected-only validation mutant survives: both-fields doc with mistyped shadowed field delivers instead of rejecting) — pin: {"agent_id":"worker","agent_type":True} -> INVALID_REQUEST. Placement residual dispositioned recorded: agent validation is branch-local post-gate (tool_response checks precedent at same altitude; valid string agents unaffected on early-return paths). Parent mutant-CONFIRMED all three survivors first (hook suite green under each), RED post-pin, restored GREEN. Full suite: 1115 passed (extensions inside existing pins).

## Round 245 (PARTIAL, 3 P3 pin gaps)

Re-review of `21dafbc` (1115 tests): all R244 claims verified by trace (prefix-40 codomain sole-catch incl. dispatch arithmetic slip noted only; length-conjunct deletion sole-catch via NAME_MAX write-swallow path; shadowed-field selected-only mutant discriminated). Three new P3s, pins-only fix same round: (F1) codomain regex lower bound unpinned at effective minimum prefix 3 (src "1:/" -> enc "1__") — {4,40}/{5,40} mutants survive traced pins (prefixes 5/40 covered, 3 not) — parent mutant-CONFIRMED {4,40} survivor first, pin: literal prefix-3 stem session primes distinctly from "/" (2 files). (F2) verbatim length bound raised to ≥252 survives (300-char pin still hashes; 200-char single-prime passes verbatim; live interval 252-255 verbatim filenames 256-259 exceed NAME_MAX -> cache never persists -> re-delivery every prime) — pin: 252-char identity-safe double-prime (first delivers, second suppressed ""); ≤255-bound mutant RED, survivor confirmed pre-pin. (F3) agent validation present-non-None leg unpinned for falsy mistypes (truthiness-guard mutant survives: 0/False shadowed or selected falls through to brief instead of INVALID_REQUEST) — pins: {"agent_id":0} and {"agent_id":"worker","agent_type":0} both reject; truthiness mutant RED, survivor confirmed pre-pin. Full suite: 1115 passed (extensions inside existing pins).

## Round 246 (PASS)

Re-review of `f26721f` (1115 tests): **PASS**, no findings. All three R245 pins verified sole-catch by trace with exact byte/filename arithmetic (prefix-3 codomain pair forced-fullmatch parse; 252-char NAME_MAX interval incl. deletion path; falsy agent tuples incl. shadowed leg). _brief_name verbatim-condition census closed: mode gate, identity, codomain deletion/bounds (upper 40, lower effective 3, suffix 12), and length conjunct (≤64 exactness at 252-live-interval; 65-251 safe-equivalent by length proof) each pin-killed; agent validation loop both-keys + falsy + shadowed pinned. Docs-only round.

## Round 247 (PARTIAL, 5 live P3 + 3 pin P3)

Fresh hunt outside R193-R246 censuses at `9ef6022` (1115 tests): no P0/P1/P2 traced; eight P3s dispositioned same round. Parent mutant-CONFIRMED survivors first (targeted suites green under each of 8 pre-pin deletions/swaps; sqlite URI semantics execution-probed: unquoted URI silently opened wrong/empty DB, pathname2url-quoted URI resolves correctly). Live fixes: (F1) TxLog migration keyed genuinely-shredded skip on decrypted plaintext shape (legit {"shredded":…} values kept v_hash NULL forever, re-migrating+VACUUM per open and losing corroboration probe hits) — skip now keyed on stored state (_stored_checkable: enc wrapper + DEK presence), mirroring the R70 principle; pin: shaped value backfills, destroyed-key row stays NULL. (F2) auditor corpus-sha compares case-sensitive while format gate admits uppercase (false invalid) — both compare sites lower-normalized; uppercase-prereg pin reproduces. (F3) measure conflicts_resolved counted tombstones (double-count after forget of supersedes datom) — assert-op filter added; pin exact 1 after expire. (F4) MCP datom resource didn't percent-decode {id} segment (encoded clients got TARGET_NOT_FOUND) — unquote added mirroring project segment; %3A pin. (F5) ingest sqlite URI unquoted (metachar paths resolve wrong-file/empty) — pathname2url quoting; pin with 100%/a?b.db path. (F6) TS optedIn() treated any .wisdom path as opt-in and log() interpolated raw newlines — statSync isDirectory gate + separator sanitize in log append, both copies, whole-hash updated. (F7) conformance hollow scope narrowed: asserts swallowed by except-AssertionError handlers and under if False no longer count (handler/orelse/finalbody asserts still count); pin via crafted registry. (F8) estimate_tokens ceil rounding pinned at len%4!=0 geometries (floor mutant RED). Mutants parent-run (8): migration shape-skip revert, auditor lower revert, measure op-filter revert, MCP unquote revert, ingest URI revert, TS pre-fix restore (hash RED), hollow-walk revert, rounding floor — each RED on its pin, restored GREEN. First full run hit recorded perf flake (101.86/100ms; standalone green, clean rerun green). Full suite: 1122 passed.

## Round 248 (PARTIAL, 1 live P3 + 3 pin gaps)

Re-review of `0d1ec08` (1122 tests): all R247 live fixes verified by trace (migration stored-state skip for consistent rows; auditor prereg-side normalization; measure assert-only counting; MCP datom unquote; ingest pathname2url quoting probe-verified; TS optedIn/log hardening whole-only membership). Four new P3s: (F1 LIVE, tamper-only) migration enc-branch skip keyed on _stored_checkable(v_json) — a destroyed-key row with divergent/garbage v_json bypasses the skip (checkable True on non-enc parse) and hashes the plain_v shred marker instead of staying NULL; fix keys skip on DEK presence for enc content regardless of v_json shape (marker check dropped; legit shaped values with live DEK still hash). Pin extended: divergent destroyed row stays NULL. (F2 pin) auditor arg-side .lower() atoms unpinned (CLI arg always lowercase hexdigest; direct-API uppercase arg reachable) — direct check_report pin with uppercase corpus_sha256 arg + lowercase prereg asserting reproduced; each site revert RED. (F3 pin) _own_assert superclass handlers (Exception/BaseException) and falsy-constant While/If tails under-inclusive — extended _catches_assertion names + falsy-constant If/While body-skip (orelse counts); pins for except-Exception and while-False fixtures. (F4 pin) handler/orelse/finalbody count legs unpinned — control fixtures (handler-only, orelse-only, finally-only, if-False-else, handler-after-swallow asserts are NOT hollow); propagation/drop mutants RED. TryStar: guarded isinstance via getattr(_ast,"TryStar",None); pin conditional on 3.11+ (skips on local 3.10) with direct python3.12 probe evidence (hollow detected at HEAD, absent under TryStar-removal mutant). Full suite: 1123 passed + 1 skipped (TryStar on py310), 1124 collected.

## Round 249 (PARTIAL, 1 live P3 + 4 pin gaps)

Re-review of `f64e1b1` (1124 collected): R248 migration/auditor fixes verified by trace (DEK-presence skip for consistent rows; both compare sites lower-normalized premise-side). Five new P3s: (F1 LIVE) _own_assert counted asserts in truthy-Constant orelse branches (if True/while True else) that can never execute — detector now skips the dead side for both truthy and falsy Constant tests (body-only vs orelse-only live sides); pins: if-True-else and while-True-else fixtures hollow, if-True-body and while-True-body fixtures not hollow. (F2 pin) _catches_assertion Attribute/Tuple/BaseException/bare-except legs unpinned — fixtures for builtins.Exception, tuple handler, BaseException, bare except (each deletion mutant RED). (F3 pin) falsy generalization exercised only with literal False — if-0 and while-"" fixtures added (is-False revert mutant RED). (F4 pin) orelse/finalbody outer-flag propagation unpinned — catching-handler orelse/finally control fixtures assert NOT hollow (propagation mutants RED). (F5 pin) migration enc-branch v_hash value unpinned (wrapper-swap mutant stores truthy-wrong hash) — exact sha256(canonical_bytes(shaped value)) assert added. Parent mutant-CONFIRMED pre-pin survivors (Attribute/bare/is-False/orelse-propagation/wrapper-swap targeted-green), RED post-pin, restored GREEN. Full suite: 1123 passed + 1 skipped (TryStar on py310), 1124 collected.

## Round 250 (PARTIAL, 2 P3 pin gaps)

Re-review of `21dafbc` (1124 collected): all R249 pins verified by trace (truthy/falsy Constant live-side selection; catches-assertion legs; falsy generalization; count-leg propagation; exact migration hash). Two new P3s, pins-only fix same round: (F1) try-body positive-count leg unpinned — body-push deletion and _catches=True mutants survive (every try-body fixture is under a catching handler expecting hollow; no sole-assert-in-body under non-catching handler fixture) — pin: test_body_positive (assert in try body, except ValueError) NOT hollow. (F2) nested outer-_swallowed preservation unpinned at all six push sites (body/handler/orelse/finalbody/Constant-live/generic descent) — every fixture reaches those sites with outer flag False; per-site drop-outer mutants survive — pins: six nested fixtures (outer catching Try wrapping inner non-catching body / handler / orelse / finally / if-True / for-loop asserts) each hollow. Parent mutant-CONFIRMED all eight survivors first (conformance suite green under each: body-push deletion, catches=True, six drop-outer mutations), RED post-pin, restored GREEN. Full suite: 1123 passed + 1 skipped (TryStar on py310), 1124 collected.

## Round 251 (PARTIAL, 4 P3 pin gaps)

Re-review of `e7fac4f` (1124 collected): R250 body-positive + nested-propagation pins verified by trace (per-site isolation matrix confirmed; suite count arithmetic consistent). Four new P3s, pins-only fix same round: (F1) _catches_assertion Attribute negative polarity unpinned (only builtins.Exception positive existed) — fixture except builtins.ValueError with body assert asserted NOT hollow; Attribute->True mutant RED. (F2) Tuple negative polarity unpinned — fixture except (ValueError, TypeError) body assert NOT hollow; Tuple->True mutant RED. (F3) swallowed-assert existence semantics unpinned (first-assert-decides mutant survives: all fixtures single-assert or handler-counted-first) — fixture live-assert-first then catching try asserted NOT hollow (LIFO ordering load-bearing); return-not-swallowed mutant RED. (F4) multi-handler any() unpinned (all fixtures single-handler) — fixture except ValueError + except AssertionError body assert expected hollow; all() mutant RED. Parent mutant-CONFIRMED all four survivors first (conformance suite green under each), RED post-pin, restored GREEN. Full suite: 1123 passed + 1 skipped (TryStar py310), 1124 collected (extensions inside existing pins).

## Round 252 (PARTIAL, 1 P3 pin gap)

Re-review of `10022af` (1124 collected): all R251 pins verified by trace (Attribute/Tuple negative polarities sole-catch; existence semantics with load-bearing LIFO order; multi-handler any() sole-catch); census otherwise closed with residuals dispositioned (specialization mutants beyond enumerated sets, traversal-order equivalence, Lambda skip equivalence). One new P3, pins-only fix same round: caller any() across duplicate defs (conformance.py:253) unpinned — mixed-duplicate fixtures asserted only duplicate/hollow presence (hollow sourced from a pass-only sibling), so any->all / first-only / last-only mutants survive. Pins: absence-of-hollow asserts for the mixed name in both source orders (assert-first existing fixture + new pass-first fixture), duplicate present in both. Parent mutant-CONFIRMED all three survivors first (conformance suite green under each), RED post-pin, restored GREEN. Full suite: 1123 passed + 1 skipped (TryStar py310), 1124 collected (extensions inside existing pins).

## Round 253 (PARTIAL, 1 P3 pin gap + record correction)

Re-review of `c9cec4c` (1124 collected): mixed-duplicate absence pins verified by trace (duplicate+hollow absence in both source orders pins caller any() against all/first/last mutants jointly). Two new items: (F2 pin gap) last-only quantifier mutants survive at the other two any() sites — Tuple any() (:213-214) and handlers any() (:230-232) fixtures exist only in matching-last-positive order — pins added: reversed tuple (AssertionError, ValueError) and reversed handlers (AssertionError then ValueError) fixtures expected hollow; parent mutant-CONFIRMED both last-only survivors first (conformance suite green under each), RED post-pin, restored GREEN. (F1 record correction) R252 dispatch attribution of first/last-only failures was swapped: _seen order is LIFO-reversed (stack pop), so first-only REDs at the assert-first absence assert and last-only at the pass-first one (all-> REDs first at assert-first); joint kill and HEAD correctness unaffected — corrected here. Full suite: 1123 passed + 1 skipped (TryStar py310), 1124 collected (extensions inside existing pins).

## Round 254 (PARTIAL, 1 P3 pin gap)

Re-review of `5f32175` (1124 collected): Tuple/handlers last-only pins verified by trace (safe-slice form required — literal handlers[-1] crashes on finally-only Tries pre-pin reasoning); LIFO _seen order correction verified (first-only REDs at assert-first absence assert, last-only at pass-first, all-> first at assert-first). One new P3, pins-only fix same round: fourth any() site verify_registry unreadable-suppression gate (conformance.py:283) first-only mutant survives — mixed spec-discrepancy + unreadable geometry (problems [unknown..., unreadable...]) never asserted suppression/no-spam jointly. Pin strengthens the NUL-byte fixture: suppression problem present AND no per-C-ID "missing" spam. Parent mutant-CONFIRMED survivor first (wp13 targeted + conformance suites green under problems[:1] mutant), RED post-pin, restored GREEN. Dispositions recorded: all-mutant killed by clean fixture (all([])=True appends suppression violation), last-only equivalent at this site (unreadable entries appended last by test_names, no appends before the gate). Full suite: 1123 passed + 1 skipped (TryStar py310), 1124 collected.

## Round 255 (PARTIAL, 1 live P3 + 1 pin gap)

Re-review of `bc3e89e` (1124 collected): suppression-gate pin verified by trace (first-only mutant sole-catch on mixed geometry; all-mutant killed by clean fixture; last-only safe-slice equivalent by suffix-append order). Two new P3s: (F1 pin gap) verify_registry per-C-ID missing loop never positively pinned (only negative not-any-missing asserts existed; loop-deletion and PARTIAL-concat-drop mutants survive) — pin: isolated geometry (spec==mapped via monkeypatched registries, present SHIPPED+PARTIAL defs, absent SHIPPED+PARTIAL names) asserting both absent lines present and present names clean. (F2 LIVE semantics, decided R-2) integrity scan sat inside the unreadable-suppression else — hollow/shadowed diagnostics in readable files were suppressed by an unrelated unreadable sibling. Fix: _mapped_integrity_problems dedented out of the suppression gate (always runs; missing-spam suppression unchanged, its justification scoped to per-C-ID missing lines for tests the unreadable file may contain); pin: joint geometry (unreadable test_bad.py + pass-only mapped test in readable file) -> suppressed present, hollow present, no missing lines. Parent mutant-CONFIRMED F1 survivors first (loop deletion, PARTIAL-drop green on conformance suite), F2 pin RED-first (hollow absent under gate), RED post-fix for re-indent mutant; restored GREEN. Full suite: 1125 passed + 1 skipped (TryStar py310), 1126 collected.

## Round 257 (PARTIAL, 4 P3 pin gaps — loop stopped here by operator decision)

Re-review of `c849652` (1124 collected) returned four P3 pin gaps in conformance.py _own_assert/_catches_assertion polarity and existence legs; closed pins-only same round: Attribute-negative fixture (except builtins.ValueError body assert NOT hollow), Tuple-negative fixture (except (ValueError, TypeError) NOT hollow), existence fixture (live assert first in source, then catching try — NOT hollow; first-assert-return mutant RED), multi-handler fixture (except ValueError + except AssertionError -> hollow; any->all mutant RED). All mutant-confirmed survivors pre-pin (conformance suite green under each), RED post-pin, restored GREEN. Full suite: 1123 passed + 1 skipped (TryStar on py310), 1124 collected. **Loop stopped after this round by operator decision (2026-12-31): R-3 amended in ENFORCED-RULES.md — P3 pin gaps are recorded residuals, not iteration fuel; the loop reopens only on a live P0/P1/P2 or external evidence (second-implementer/auditor findings).**

## Round 258 (north-star resume: WP7 live evidence)

Operator accepted the loop-stop recommendation and asked what remains for the north star. State audit: only WP7/WP11/WP13/WP14 remained unchecked in docs/24, all external/operator-gated or blocked-by-design. Agent-doable now: WP7 live Claude session evidence — seeded a tmp project (belief fact via normal promote, then wisdom rung datom appended directly for visibility to the wisdom-only SessionStart selector), ran headless `claude -p` sessions with hooks wired (`wisdom hook claude-code …` in ~/.claude/settings.json): first session brief correctly "memory empty" (belief invisible), second session brief injected the wisdom fact and the model answered "The demo port mentioned in my memory brief is 18080." Per-session brief cache files created under .wisdom/briefs/. WP7 ticked in docs/24 with this evidence. Honesty caveats: headless print-mode session (not interactive TUI), rung seeded by direct append rather than full W-gate promotion. Also verified cold: `wisdom conformance verify` rc0 on repo root; auditor runs standalone from a foreign cwd against a synthetic results file (WP11 packet viable for a separate party); PyPI name check re-run — "wisdom" taken (200), candidate "agentic-wisdom" available (404). Pushback recorded: WP14 stays blocked on the WP13 gate per roadmap (do not build early); WP11/WP13/publication sends remain operator-owned actions (drafts/packets ready, not sent).
