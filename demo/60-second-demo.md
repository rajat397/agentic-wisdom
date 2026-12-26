# 60-second demo: a fresh session that already knows

The magic (docs/18): session B starts knowing what session A learned —
and can prove what it may rely on. Precondition: `wisdom` on PATH
(`python3 -m pip install --user -e <checkout>` — not yet published on
PyPI; publication pending per-channel consent). Run from
anywhere; uses a throwaway project. The script asserts its own claims
(fact present after recall, absent after forget) and exits nonzero if
any step lies.

```bash
set -euo pipefail
DEMO=$(mktemp -d)
export WISDOM_NOW=2026-12-25T00:00:00.000000Z

# 0:00 — one hidden directory, reversible
wisdom init --project "$DEMO"

# 0:10 — session A learns a fact at its stop boundary
echo '{
  "protocol_version": "0.1",
  "idempotency_key": "demo-001",
  "project_id": "project:demo",
  "session_id": "session:a",
  "harness": {"id": "opencode", "version": "1"},
  "boundary": "stop", "channel": "user_message",
  "observations": [{"e": "fact:deploy", "a": "wisdom.fact.claim",
                    "v": "deploy happens on Fridays at 15:00 UTC"}]
}' | wisdom checkpoint --project "$DEMO" --json > "$DEMO/ck.json"

# 0:30 — session B, no transcript, recalls it as its opening brief
echo '{
  "protocol_version": "0.1",
  "idempotency_key": "demo-002",
  "project_id": "project:demo",
  "session_id": "session:b",
  "harness": {"id": "opencode", "version": "1"},
  "boundary": "session_start", "query": {"text": "deploy"},
  "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50}
}' | wisdom recall --project "$DEMO" --json > "$DEMO/recall1.json"
grep -q "deploy happens on Fridays at 15:00 UTC" "$DEMO/recall1.json"
grep -q "$WISDOM_NOW" "$DEMO/recall1.json"
echo "brief ok: fresh session recalled session A's fact, time pinned"

# 0:45 — and it can be taken back, with a receipt
echo '{
  "protocol_version": "0.1",
  "idempotency_key": "demo-003",
  "project_id": "project:demo",
  "session_id": "session:b",
  "harness": {"id": "opencode", "version": "1"},
  "boundary": "user_message", "channel": "user_message",
  "mode": "redact", "dry_run": false,
  "reason_code": "user_request",
  "authorization": {"principal": "user:demo", "role": "owner"},
  "selectors": {"entity": "fact:deploy"}
}' | wisdom forget --project "$DEMO" --json > "$DEMO/forget.json"
grep -q '"status": "ok"' "$DEMO/forget.json"

# 0:50 — recall now excludes it
echo '{
  "protocol_version": "0.1",
  "idempotency_key": "demo-004",
  "project_id": "project:demo",
  "session_id": "session:b",
  "harness": {"id": "opencode", "version": "1"},
  "boundary": "session_start", "query": {"text": "deploy"},
  "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50}
}' | wisdom recall --project "$DEMO" --json > "$DEMO/recall2.json"
if grep -q "deploy happens on Fridays" "$DEMO/recall2.json"; then
  echo "FAIL: redacted fact still returned" >&2; exit 1
fi
echo "forget ok: redacted fact excluded, receipt issued"

# 0:55 — your own numbers
wisdom measure --project "$DEMO" | grep -q '"chain_ok": true'
echo "demo ok ($DEMO)"
```

Notes:

- `WISDOM_NOW` pins time for consuming CLI commands (checkpoint/recall/
  commit/handoff/forget/endorse/import/bench; deterministic demo) and is
  validated for those commands only. Hook and MCP-serve paths ignore the
  env entirely (wall clock, fail-open); real runs omit it.
- Undo everything: `rm -rf "$DEMO"`. Nothing outside it was touched.
- The cross-harness version of this story (opencode writes, Claude reads)
  is `demo/portability-demo.md`.
