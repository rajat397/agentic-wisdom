# 60-second demo: a fresh session that already knows

The magic (docs/18): session B starts knowing what session A learned —
and can prove what it may rely on. Precondition: `wisdom` on PATH
(`python3 -m pip install --user wisdom`, or `-e` a checkout). Run from
anywhere; uses a throwaway project.

```bash
set -e
DEMO=$(mktemp -d)
NOW=2026-12-25T00:00:00.000000Z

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
}' | NOW="$NOW" wisdom checkpoint --project "$DEMO" --json

# 0:30 — session B, no transcript, recalls it as its opening brief
echo '{
  "protocol_version": "0.1",
  "idempotency_key": "demo-002",
  "project_id": "project:demo",
  "session_id": "session:b",
  "harness": {"id": "opencode", "version": "1"},
  "boundary": "session_start", "query": {"text": "deploy"},
  "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50}
}' | NOW="$NOW" wisdom recall --project "$DEMO" --json
# -> the payload contains "deploy happens on Fridays at 15:00 UTC",
#    with provenance, trust, and freshness attached.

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
}' | NOW="$NOW" wisdom forget --project "$DEMO" --json
# -> receipt lists the redacted datom; a recall now excludes it.

# 0:55 — your own numbers
wisdom measure --project "$DEMO"
```

Notes:

- `NOW` demonstrates deterministic time; real runs omit it (wall clock).
- Undo everything: `rm -rf "$DEMO"`. Nothing outside it was touched.
- The cross-harness version of this story (opencode writes, Claude reads)
  is `demo/portability-demo.md`.
