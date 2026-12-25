# Portability demo: A → B → A (R1 gate evidence script)

Goal (docs/08 R1 gate): one real cross-harness reuse, zero lost updates.
This scripted run exercises the portable paths end-to-end (opencode-named
writes → export → import → Claude-named hook reads). Run from repo root:

```bash
set -e
DEMO=$(mktemp -d)
mkdir -p "$DEMO/a" "$DEMO/b"

# A (opencode-named): seed a belief and promote it.
python3 - <<PY
import sys
sys.path.insert(0, ".")
from wisdom.ops import checkpoint, commit
from wisdom.txlog import TxLog
log = TxLog.open("$DEMO/a")
tid = checkpoint(log, {
    "protocol_version": "0.1", "idempotency_key": "demo-seed-0001",
    "project_id": "project:demo", "session_id": "session:demo",
    "harness": {"id": "opencode", "version": "1"},
    "boundary": "stop", "channel": "user_message",
    "observations": [{"e": "fact:port", "a": "wisdom.fact.claim",
                      "v": "the staging port is 8443"}],
}, now="2026-12-25T00:00:00.000000Z")["accepted"][0]
commit(log, {
    "protocol_version": "0.1", "idempotency_key": "demo-commit-001",
    "project_id": "project:demo", "session_id": "session:demo",
    "harness": {"id": "opencode", "version": "1"},
    "action": "promote", "targets": [tid], "target_rung": "belief",
    "rationale": "demo",
}, now="2026-12-25T00:00:00.000000Z")
PY

# Export from A, verify offline, import into B (owner-only, D11).
wisdom export --project "$DEMO/a" --out "$DEMO/exp"
wisdom verify "$DEMO/exp"
wisdom import --project "$DEMO/b" --from "$DEMO/exp" \
  --role owner --principal user:you --session session:imp

# B (claude-named): the hook injects the brief across the harness move.
echo '{"cwd":"'"$DEMO/b"'","session_id":"s1","prompt":"port"}' \
  | wisdom hook claude-code SessionStart

# Measure both logs: same belief present, no lost updates (LU=0).
wisdom measure --project "$DEMO/a"
wisdom measure --project "$DEMO/b"
```

Expected: the SessionStart injection contains "the staging port is 8443"
(capped at assistant trust until endorsed in B), and both `measure`
outputs show the same datom counts. Record the transcript here after a
live run; do not edit expected output by hand.
