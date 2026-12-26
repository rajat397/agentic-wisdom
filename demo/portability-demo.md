# Portability demo: A → B → A (R1 gate evidence script)

Goal (docs/08 R1 gate): one real cross-harness reuse, zero lost updates.
opencode-named writes in A → export → import into B → owner endorsement
(imported trust is capped at assistant until endorsed, D12) → Claude-named
hook injects the always-tier brief in B → B writes a new fact → export →
import back into A → A recalls it. Run from repo root:

```bash
set -e
DEMO=$(mktemp -d)
mkdir -p "$DEMO/a" "$DEMO/b"
NOW=2026-12-25T00:00:00.000000Z

python3 - <<PY
import sys
sys.path.insert(0, ".")
from wisdom.ops import checkpoint, commit, forget, recall
from wisdom.txlog import TxLog

log = TxLog.open("$DEMO/a")
NOW = "$NOW"
def seed(text, key, sess="session:demo"):
    return checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": key,
        "project_id": "project:demo", "session_id": sess,
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:port", "a": "wisdom.fact.claim", "v": text}],
    }, now=NOW)["accepted"][0]

tid = seed("the staging port is 8443", "demo-seed-001")
# W1: deliver in two sessions. W2: user correction + re-assertion.
for sess in ("session:a", "session:b"):
    recall(log, {
        "protocol_version": "0.1", "idempotency_key": f"demo-del-{sess[-1]}",
        "project_id": "project:demo", "session_id": sess,
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "staging"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)
corr = seed("the staging port is 9000", "demo-seed-002")
seed("the staging port is 8443", "demo-seed-003", sess="session:other")
forget(log, {
    "protocol_version": "0.1", "idempotency_key": "demo-forget-001",
    "project_id": "project:demo", "session_id": "session:demo",
    "harness": {"id": "opencode", "version": "1"},
    "mode": "expire", "reason_code": "ttl",
    "selectors": {"datom_ids": [corr]},
    "authorization": {"principal": "user:you", "role": "owner"},
}, now=NOW)
receipt = commit(log, {
    "protocol_version": "0.1", "idempotency_key": "demo-commit-001",
    "project_id": "project:demo", "session_id": "session:demo",
    "harness": {"id": "opencode", "version": "1"},
    "action": "promote", "targets": [tid], "target_rung": "wisdom",
    "owner": "user:you", "rationale": "demo",
}, now=NOW)
assert receipt["committed"], receipt
print("A: promoted to wisdom")
PY

wisdom export --project "$DEMO/a" --out "$DEMO/exp"
wisdom verify "$DEMO/exp"
wisdom import --project "$DEMO/b" --from "$DEMO/exp" \
  --role owner --principal user:you --session session:imp

python3 - <<PY
import sys
sys.path.insert(0, ".")
from wisdom.ops import checkpoint, endorse
from wisdom.txlog import TxLog
log = TxLog.open("$DEMO/b")
(did,) = log.conn.execute(
    "SELECT id FROM datom WHERE e='fact:port' AND a='wisdom.fact.claim'"
    " ORDER BY tx_seq DESC LIMIT 1").fetchone()
_ids = [r[0] for r in log.conn.execute(
    "SELECT id FROM datom WHERE e='fact:port' AND a='wisdom.fact.claim'")]
endorse(log, {
    "protocol_version": "0.1", "idempotency_key": "demo-endorse-001",
    "project_id": "project:demo", "session_id": "session:imp",
    "harness": {"id": "claude-code", "version": "1"},
    "targets": _ids, "role": "owner", "principal": "user:you",
})
checkpoint(log, {
    "protocol_version": "0.1", "idempotency_key": "demo-seed-b-001",
    "project_id": "project:demo", "session_id": "session:b",
    "harness": {"id": "claude-code", "version": "1"},
    "boundary": "stop", "channel": "user_message",
    "observations": [{"e": "fact:timeout", "a": "wisdom.fact.claim",
                      "v": "the staging timeout is 30s"}],
}, now="$NOW")
print("B: endorsed + wrote timeout fact")
PY

echo '{"cwd":"'"$DEMO/b"'","session_id":"s1","prompt":"staging"}' \
  | wisdom hook claude-code SessionStart

wisdom export --project "$DEMO/b" --out "$DEMO/exp2"
wisdom import --project "$DEMO/a" --from "$DEMO/exp2" \
  --role owner --principal user:you --session session:imp2
python3 - <<PY
import sys
sys.path.insert(0, ".")
from wisdom.txlog import TxLog
log = TxLog.open("$DEMO/a")
(n,) = log.conn.execute(
    "SELECT count(*) FROM datom WHERE e='fact:timeout'").fetchone()
assert n == 1, n
print("return leg ok: timeout fact present in A")
PY
wisdom measure --project "$DEMO/a"
wisdom measure --project "$DEMO/b"
echo "DEMO_DIR=$DEMO"
```

Expected:
- `A: promoted to wisdom`
- verify output `ok: true`
- SessionStart injection contains `the staging port is 8443`
- Final `measure` on A shows the timeout fact imported back (datoms grow,
  no lost updates: every A-side datom still present).

## Recorded run

Live run 2026-12-25 (key lines):

```
A: promoted to wisdom
{"status": "ok", "ok": true, "bad_tx": null, "txs": 5, "head": "sha256:fbfd354c2032d4596b67c0eb2863b5540c31b196ae0992d7ba5823dc6618bb2e"}
B: endorsed + wrote timeout fact
[wisdom brief] project:demo head:sha256:abe1f unit:approx:chars/4
the staging port is 8443{"status": "ok", "txs": 7, "out": "/tmp/tmp.NIkKLw1pt4/exp2"}
return leg ok: timeout fact present in A
{"status": "ok", "project_id": "project:demo", "log": {"txs": 7, "datoms": 12, "head": "sha256:0e6389ed330c47156253b2e6258b9e1be6629bf4ad9206a766f3dafe7694666d", "chain_ok": true}, "datoms_by_trust": {"user": 9, "assista
{"status": "ok", "project_id": "project:demo", "log": {"txs": 7, "datoms": 12, "head": "sha256:abe1fcb286b68c6a09b4abd82f10e4faff752e5216a3957aee12e8d302c9d86d", "chain_ok": true}, "datoms_by_trust": {"user": 9, "assista
```
