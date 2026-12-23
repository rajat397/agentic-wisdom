# 13 - R0 reference slice plan

Provenance: `design-agent` plan, 2026-12-23, reviewed and preflighted by the
parent. Defaults confirmed by the user ("go"): Python 3 + sqlite3 + FTS5
(stdlib only), opencode first, FTS5 only (no vector/model/daemon/UI), no MCP,
no import/export, dogfood target `/home/rajat/development`.

## Preflight results (measured 2026-12-23)

| Check | Result |
|---|---|
| FTS5 in python3.12 | ok, sqlite 3.53.1 |
| FTS5 in python3.10 / python3 | ok, sqlite 3.37.2 |
| opencode version | 1.18.35 |
| opencode transcript | `~/.local/share/opencode/opencode.db` (3.7 GB, live WAL) |
| `session` columns | `id, project_id, workspace_id, parent_id, slug, directory, path, title, version, ..., time_created, time_updated` |
| `message` columns | `id, session_id, time_created, time_updated, data` - **content is JSON in `data`**, not separate role/text columns |
| `part` columns | `id, message_id, session_id, time_created, time_updated, data` - **type/text live in `data` JSON** |

The ingester therefore parses `data` JSON; column names are pinned above and
must be re-verified if opencode is upgraded.

## Module layout

```
pyproject.toml            stdlib-only package, python >= 3.10
wisdom/__init__.py        PROTOCOL_VERSION
wisdom/errors.py          WisdomError + Appendix B registry + exit codes
wisdom/canonical.py       NFC + canonical JSON (JCS subset)
wisdom/datom.py          Datom input, id computation, regexes
wisdom/txlog.py          SQLite init, append_tx (hash chain), head, verify, FTS view, idempotency
wisdom/channel.py        channel -> trust class; effective_trust (D11/D12); endorsement lookup
wisdom/authority.py      conflict detection, freshness, authority verdict
wisdom/paging.py         filter, rank, dedupe, evict, token accounting, page render
wisdom/ops.py            the five operations
wisdom/profile.py        harness profile load/validate (wisdom-min)
wisdom/ingest.py         read-only opencode.db ingester
wisdom/cli.py            five ops + init/rebuild, JSON stdin/stdout, exit codes
adapters/opencode/       thin TS plugin + profile + install README
tests/                   pytest, one file per module
```

No interface layer, no plugin system, no vector module, no MCP module, no
export module in the slice.

## Storage

One DB per project: `<project>/.wisdom/wisdom.db` (WAL, synchronous=FULL,
busy_timeout=5000); blobs in `.wisdom/blobs/sha256/<hex>`.

Core tables: `meta`, `tx` (tx_seq, tx_time, prev_tx, tx_digest, envelope,
op, writer_session_id, lease_token, idempotency_key), `datom` (id = content
hash, tx_seq, e, a, v_json, valid_from/to, op assert|retract|redact, trust,
provenance), `tx_datom`, `idempotency`, `fts_doc` + FTS5 `fts` (external
content, triggers), `view_head`, `delivery_audit`.

DDL triggers enforce: append-only (no UPDATE/DELETE on truth tables),
contiguous `tx_seq`, prev-link shape. Code enforces: canonical hashing,
provenance completeness, trust ceiling, bitemporal projection, conflicts,
authority/freshness, budgets, redaction/FTS purge ordering, idempotency
payload digest, secret screening, pinned-clock determinism.

## Five ops (R0 surface)

CLI: `wisdom <op> --project <dir> --session <id> --json`, one JSON request on
stdin, one JSON response on stdout, diagnostics on stderr.

- `checkpoint`: boundary + channel + state + observations + artifacts ->
  Receipt (accepted/rejected datom ids, artifact refs, log head).
- `recall`: query selectors + tier + budget + trust_min + as_of + cursor ->
  Page (all §10.7 mandatory fields per item: trust, effective_trust,
  authority verdict + reason codes, provenance, freshness, conflict,
  source refs, score, rank reasons, text).
- `handoff`: parent session + child role + task + budget -> artifact ref +
  six-field brief (state/open_questions always `caution`, never `rely`).
- `commit`: promote | correct | resolve_conflict | record_decision, enforcing
  the trust rules and W1-W7 wisdom preconditions.
- `forget`: expire | redact (shred out of R0), selectors + authorization
  (owner or user) -> receipt. No crypto-shredding in the slice.

R0 tier budgets: always 300 tokens / 8 items (wisdom rung only, system+user
trust); on-demand 2000 / 50; handoff 1500. Token unit: declared
`approx:chars/4` with the spec's 2x safety factor.

## Ordered TDD tests

1-15: canonical key sort; NFC; number forms; datom id against the spec vector
(`sha256:5de825e6...`); id excludes tx coordinates; contiguous tx_seq; hash
chain links; tamper detection at the exact tx; duplicate datom no-op;
provenance required; transaction atomicity; checkpoint trust ceiling; unknown
channel fails closed; FTS rebuild digest equality; recall budget.

16-38: mandatory payload; always-tier restrictions; pinned-clock determinism;
authority truth table; freshness states; untrusted never promoted; assistant
needs corroboration; wisdom needs owner; idempotent replay; idempotency
mismatch; bitemporal as_of_tx; recall read-only; dedupe; eviction; cursor
resume; handoff six fields; handoff budget-too-small; forget redact purges
FTS; forget idempotent; ingest fixture; CLI JSON round-trip; secret
screening; kill -9 durability.

Out of scope for this slice: erasure classes (C-501..507 beyond the redaction
shape), leases/import/endorse/verify (F, H), network (I), full G.

## Opencode adapter (thin)

Plugin `adapters/opencode/wisdom-opencode.ts` in opencode's Bun process,
shelling out to `wisdom` with a 2000 ms deadline, try/catch always.

| Boundary | Verified mechanism | Adapter action |
|---|---|---|
| session start | bus `session.created` | prime `recall` always-tier, cache brief |
| injection | `experimental.chat.system.transform` | append cached brief to `output.system` |
| prompt submit | `chat.message` | optional on-demand recall with the prompt |
| pre-compact | `experimental.session.compacting` | `checkpoint pre_compact` (never blocks) |
| stop | bus `session.idle` | `checkpoint stop` |
| session end | bus `session.deleted` | final checkpoint, drop caches |
| tool output | `tool.execute.after` | hash output -> artifact; text stays data |
| subagent spawn | `tool.execute.before` (tool == "task"; mechanism unverified) | `handoff`; log-and-continue if not injectable |
| permission | `permission.ask` | pass-through in R0 |

Project directory comes from the plugin factory input, never from event
payloads. Adapter log: `~/.local/share/wisdom/opencode-adapter.log`.

## Dogfood gate (one week, /home/rajat/development)

Accept if: at least one of (a) a boundary loss recovered from the log or
(b) re-discovery demonstrably avoided on the no-plane day, AND hooks fired
>= 90%, AND the brief influenced at least one agent action (cited).
Measure: tokens per tier, decision-changing recalls (>= 3), stale returns
(0 with `rely`), handoff success (>= 1), corrections (>= 1), hook reliability.
Kill if: zero decision-relevant difference, hooks unreliable, or the brief
never influenced anything.

## Ambiguities and the defaults chosen

1. Token unit: `approx:chars/4`, enforced with the 2x safety factor.
2. Duplicate-only transaction: no new tx; return the original receipt.
3. Text indexed by FTS: `a + " " + v` (string) or canonical JSON of `v`; artifacts excluded.
4. Cursor: HMAC-SHA256 over base64url JCS payload with a 32-byte secret in `meta`; 15-minute lifetime.
5. `checkpoint.state` writes: entity `task:<session>`, `wisdom.task.state`, `wisdom.task.next_move`, `wisdom.task.open_questions` - observation rung.
6. No rung datom = observation.
7. `index_head` = `view_head['fts']`; mismatch with log head = degraded.
8. `tx_time` = UTC RFC 3339, microseconds, `Z`.
9. Conflict id = `conflict:` + 16 hex of SHA-256 over sorted side datom ids.
10. C-103 digest = SHA-256 over ordered `(datom_id, text)` of `fts_doc` (documented deviation; FTS b-tree internals are not a stable digest target).
11. `forget` on an already-retracted target = no-op receipt naming the same targets.

## Top risks

1. Hook volatility or ignored injection (verify with a nonce end-to-end; treat failure as the kill signal).
2. Char/4 token estimate overshoot (declared unit + 2x safety + report chars and tokens).
3. Live 3.7 GB transcript with WAL (read-only URI, busy timeout, watermark batches; hooks stay the real-time path).
4. Scope creep across five ops (build order log -> checkpoint -> recall -> authority/paging -> commit/forget/handoff -> CLI -> adapter -> ingester; cutline: if the adapter is unstable by day 4, dogfood via ingester + CLI only).
