"""WP8 RED tests: MCP surface (C-901/902/903), no-network (C-904)."""
import json
import subprocess
import sys

import pytest

from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"
REQ = {
    "protocol_version": "0.1", "idempotency_key": "mcp-test-0001",
    "project_id": "project:test", "session_id": "session:test",
    "harness": {"id": "opencode", "version": "1"},
    "boundary": "stop", "channel": "user_message",
    "observations": [{"e": "fact:mcp", "a": "wisdom.fact.claim", "v": "mcp parity fact"}],
}


class _Client:
    def __init__(self, project):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "wisdom", "serve", "--mcp", "stdio",
             "--project", str(project)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self._id = 0

    def call(self, method, params=None):
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def notify(self, method):
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


@pytest.fixture
def client(project):
    TxLog.open(project).close()
    c = _Client(project)
    init = c.call("initialize", {"protocolVersion": "2024-11-05",
                                 "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
    assert "result" in init
    c.notify("notifications/initialized")
    yield c
    c.close()


def test_mcp_lists_exact_tools_and_resources(client):
    tools = client.call("tools/list")["result"]["tools"]
    names = [t["name"] for t in tools]
    assert names == ["wisdom_checkpoint", "wisdom_recall", "wisdom_handoff",
                     "wisdom_commit", "wisdom_forget"]
    by_name = {t["name"]: t for t in tools}
    assert by_name["wisdom_recall"]["annotations"]["readOnlyHint"] is True
    assert by_name["wisdom_forget"]["annotations"]["destructiveHint"] is True
    assert by_name["wisdom_checkpoint"]["annotations"]["idempotentHint"] is True
    for t in tools:
        assert t["inputSchema"]["required"], t["name"]
    templates = client.call("resources/templates/list")["result"]["resourceTemplates"]
    uris = [t["uriTemplate"] for t in templates]
    assert uris == ["wisdom://{project}/brief", "wisdom://{project}/datom/{id}",
                    "wisdom://{project}/blob/{sha256}",
                    "wisdom://{project}/export/{snapshot_id}"]


def test_mcp_checkpoint_recall_parity(project, client):
    r = client.call("tools/call", {"name": "wisdom_checkpoint", "arguments": REQ})
    assert "error" not in r, r
    cli = subprocess.run(
        [sys.executable, "-m", "wisdom", "checkpoint", "--project", str(project),
         "--session", "session:test", "--json"],
        input=json.dumps({**REQ, "idempotency_key": "mcp-test-cli1"}),
        text=True, capture_output=True, check=False)
    assert cli.returncode == 0, cli.stderr
    # Same content-addressed datom via both transports: the CLI write lands
    # second on the same log, so it is a no-op (accepted=[]) over the MCP id.
    mcp_ids = r["result"]["structuredContent"]["accepted"]
    log_ids = {row[0] for row in TxLog.open(project).conn.execute(
        "SELECT id FROM datom WHERE e = 'fact:mcp'")}
    assert set(mcp_ids) <= log_ids


def test_mcp_error_carries_wisdom_code(client):
    bad = {**REQ, "protocol_version": "9.9"}
    r = client.call("tools/call", {"name": "wisdom_checkpoint", "arguments": bad})
    assert r["error"]["data"]["wisdom_code"] == "WISDOM_E_PROTOCOL_VERSION"
    r2 = client.call("tools/call", {"name": "wisdom_nope", "arguments": {}})
    assert r2["error"]["code"] == -32602


def test_mcp_resource_reads(project, client):
    r = client.call("tools/call", {"name": "wisdom_checkpoint", "arguments": REQ})
    did = r["result"]["structuredContent"]["accepted"][0]
    brief = client.call("resources/read", {"uri": "wisdom://project:test/brief"})
    assert "error" not in brief, brief
    text = brief["result"]["contents"][0]["text"]
    assert "memory empty" in text  # observation rung: always-tier brief is empty
    one = client.call("resources/read", {"uri": f"wisdom://project:test/datom/{did}"})
    assert "mcp parity fact" in one["result"]["contents"][0]["text"]


def test_no_network_ops_path(project, monkeypatch):
    import socket

    from wisdom.ops import checkpoint, recall

    class _Blocked(socket.socket):
        def __init__(self, *a, **kw):
            raise OSError("network blocked by C-904 test")

    monkeypatch.setattr(socket, "socket", _Blocked)
    log = TxLog.open(project)
    checkpoint(log, REQ, now=NOW)
    page = recall(log, {
        **{k: REQ[k] for k in ("protocol_version", "project_id", "session_id", "harness")},
        "idempotency_key": "mcp-test-0002", "query": {"text": "parity"},
        "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)
    assert page["items"]
