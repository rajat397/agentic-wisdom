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
    # Exact annotation matrix + template shapes (R231 F7).
    assert by_name["wisdom_checkpoint"]["annotations"] == {"idempotentHint": True}
    assert by_name["wisdom_recall"]["annotations"] == {"readOnlyHint": True}
    assert by_name["wisdom_handoff"]["annotations"] == {"idempotentHint": True}
    assert by_name["wisdom_commit"]["annotations"] == {"idempotentHint": True}
    assert by_name["wisdom_forget"]["annotations"] == {
        "destructiveHint": True, "idempotentHint": True}
    for t in tools:
        assert t["inputSchema"]["required"], t["name"]
    templates = client.call("resources/templates/list")["result"]["resourceTemplates"]
    uris = [t["uriTemplate"] for t in templates]
    assert uris == ["wisdom://{project}/brief", "wisdom://{project}/datom/{id}",
                    "wisdom://{project}/blob/{sha256}",
                    "wisdom://{project}/export/{snapshot_id}"]
    assert [(t["uriTemplate"], t["name"], t["mimeType"]) for t in templates] == [
        ("wisdom://{project}/brief", "the current always-loaded brief",
         "text/plain"),
        ("wisdom://{project}/datom/{id}", "one datom rendered with metadata",
         "application/json"),
        ("wisdom://{project}/blob/{sha256}", "exact blob content",
         "application/octet-stream"),
        ("wisdom://{project}/export/{snapshot_id}",
         "a portable export manifest", "application/json")]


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


# --- Review-fix RED tests ---

def _seeded_project(tmp_path):
    from wisdom.ops import checkpoint as _cp
    d = tmp_path / "p"
    log = TxLog.open(d)
    _cp(log, {**REQ, "idempotency_key": "seed-mcp-0001"}, now=NOW)
    log.close()
    return d


def test_malformed_messages_do_not_kill_server(project):
    TxLog.open(project).close()
    proc = subprocess.Popen(
        [sys.executable, "-m", "wisdom", "serve", "--mcp", "stdio",
         "--project", str(project)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        for raw in ("42", '"x"', "[]", "null", "{}"):
            proc.stdin.write(raw + "\n")
            proc.stdin.flush()
            if raw == "{}":
                continue  # {} has no id key -> notification-shaped, no reply due
            line = proc.stdout.readline()
            msg = json.loads(line)
            assert msg["error"]["code"] == -32600, (raw, msg)
        proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": None, "method": "ping"}) + "\n")
        proc.stdin.flush()
        msg = json.loads(proc.stdout.readline())
        assert msg["id"] is None and "result" in msg
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)


def test_resource_project_mismatch_rejected(project, client):
    r = client.call("tools/call", {"name": "wisdom_checkpoint", "arguments": REQ})
    did = r["result"]["structuredContent"]["accepted"][0]
    bad = client.call("resources/read",
                      {"uri": f"wisdom://project:other/datom/{did}"})
    assert bad["error"]["data"]["wisdom_code"] == "WISDOM_E_PROJECT_NOT_FOUND"


def test_blob_and_export_resources(project, client, tmp_path):
    import hashlib as _hl

    client.call("tools/call", {"name": "wisdom_checkpoint", "arguments": REQ})

    blob_dir = project / ".wisdom" / "blobs" / "sha256"
    blob_dir.mkdir(parents=True, exist_ok=True)
    h = _hl.sha256(b"hello blob").hexdigest()
    (blob_dir / h).write_bytes(b"hello blob")
    r = client.call("resources/read", {"uri": f"wisdom://project:test/blob/{h}"})
    assert r["result"]["contents"][0]["text"] == "hello blob"
    exp = client.call("resources/read",
                      {"uri": "wisdom://project:test/export/anything"})
    manifest = json.loads(exp["result"]["contents"][0]["text"])
    assert manifest["project_id"] == "project:test"
    assert "log_head" in manifest


def test_parity_twin_logs_recall(project, tmp_path):
    from wisdom.ops import checkpoint as _cp
    a_dir, b_dir = tmp_path / "a", tmp_path / "b"
    for d in (a_dir, b_dir):
        log = TxLog.open(d)
        _cp(log, {**REQ, "idempotency_key": "seed-parity-01"}, now=NOW)
        log.close()
    # CLI recall on A
    cli = subprocess.run(
        [sys.executable, "-m", "wisdom", "recall", "--project", str(a_dir),
         "--session", "session:test", "--json"],
        input=json.dumps({
            **{k: REQ[k] for k in ("protocol_version", "project_id", "session_id", "harness")},
            "idempotency_key": "parity-recall-1", "query": {"text": "parity"},
            "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50}}),
        text=True, capture_output=True, check=False)
    assert cli.returncode == 0, cli.stderr
    cli_page = json.loads(cli.stdout)
    # MCP recall on B via a fresh client bound to b_dir
    c = _Client(b_dir)
    try:
        c.call("initialize", {"protocolVersion": "2024-11-05",
                              "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
        c.notify("notifications/initialized")
        r = c.call("tools/call", {"name": "wisdom_recall", "arguments": {
            **{k: REQ[k] for k in ("protocol_version", "project_id", "session_id", "harness")},
            "idempotency_key": "parity-recall-1", "query": {"text": "parity"},
            "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50}}})
    finally:
        c.close()
    mcp_page = r["result"]["structuredContent"]
    assert [i["text"] for i in mcp_page["items"]] == [i["text"] for i in cli_page["items"]]
    assert mcp_page["page_id"] == cli_page["page_id"]


def test_server_no_network_subprocess(project):
    code = (
        "import socket\n"
        "class _B(socket.socket):\n"
        "    def __init__(self, *a, **k): raise OSError('blocked')\n"
        "socket.socket = _B\n"
        "from wisdom.mcp_server import serve_stdio\n"
        f"serve_stdio({str(project)!r})\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", code],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, cwd=str(project.parent.parent))
    try:
        proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "wisdom_checkpoint", "arguments": REQ}}) + "\n")
        proc.stdin.flush()
        msg = json.loads(proc.stdout.readline())
        assert "error" not in msg, msg
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)


def _all_refs(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref":
                yield v
            yield from _all_refs(v)
    elif isinstance(node, list):
        for x in node:
            yield from _all_refs(x)


def test_tools_schemas_are_standalone(client):
    tools = client.call("tools/list")["result"]["tools"]
    for t in tools:
        assert list(_all_refs(t["inputSchema"])) == [], t["name"]


def test_unbound_log_rejects_resource_project(project, client):
    r = client.call("resources/read", {"uri": "wisdom://project:anything/brief"})
    assert r["error"]["data"]["wisdom_code"] == "WISDOM_E_PROJECT_NOT_FOUND"


def test_brief_read_does_not_write_audit(project, tmp_path):
    from wisdom.ops import checkpoint as _cp
    log = TxLog.open(project)
    _cp(log, {**REQ, "idempotency_key": "brief-audit-001",
              "observations": [{"e": "fact:brief", "a": "wisdom.fact.claim",
                                "v": "brief audit fact"},
                               {"e": "fact:brief", "a": "wisdom.rung",
                                "v": "wisdom"}]}, now=NOW)
    (before,) = log.conn.execute("SELECT count(*) FROM delivery_audit").fetchone()
    log.close()
    c = _Client(project)
    try:
        c.call("initialize", {"protocolVersion": "2024-11-05",
                              "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
        c.notify("notifications/initialized")
        r = c.call("resources/read", {"uri": "wisdom://project:test/brief"})
        assert "brief audit fact" in r["result"]["contents"][0]["text"]
    finally:
        c.close()
    log2 = TxLog.open(project)
    (after,) = log2.conn.execute("SELECT count(*) FROM delivery_audit").fetchone()
    assert after == before


def test_export_resource_content(project, client):
    from wisdom.ops import checkpoint as _cp
    log = TxLog.open(project)
    _cp(log, {**REQ, "idempotency_key": "exp-res-00001"}, now=NOW)
    log.close()
    r = client.call("resources/read",
                    {"uri": "wisdom://project:test/export/snap1"})
    manifest = json.loads(r["result"]["contents"][0]["text"])
    assert manifest["project_id"] == "project:test"
    assert manifest["tx_count"] >= 1


def test_broken_pipe_clean_exit(project):
    proc = subprocess.Popen(
        [sys.executable, "-m", "wisdom", "serve", "--mcp", "stdio",
         "--project", str(project)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)
    proc.stdin.write(json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n")
    proc.stdin.flush()
    assert json.loads(proc.stdout.readline())["result"] == {}
    proc.stdout.close()  # client disconnects mid-session
    proc.stdin.write(json.dumps(
        {"jsonrpc": "2.0", "id": 2, "method": "ping"}) + "\n")
    proc.stdin.flush()
    rc = proc.wait(timeout=10)
    assert rc == 0
    assert "Traceback" not in proc.stderr.read()


def test_invalid_param_types(client):
    r = client.call("tools/call", {"name": ["x"], "arguments": {}})
    assert r["error"]["code"] == -32602
    r = client.call("resources/read", {"uri": 123})
    assert r["error"]["code"] == -32602


def test_resources_list_unbound_empty(project, client):
    r = client.call("resources/list")
    assert r["result"]["resources"] == []


def test_mcp_denied_commit_is_error(client):
    """Denied commit receipt maps to MCP isError (R139 F2)."""
    _req = {**REQ, "channel": "tool_output"}
    r = client.call("tools/call", {"name": "wisdom_checkpoint",
                                   "arguments": _req})
    assert r["result"]["isError"] is False
    tid = r["result"]["structuredContent"]["accepted"][0]
    r2 = client.call("tools/call", {"name": "wisdom_commit", "arguments": {
        "protocol_version": "0.1", "idempotency_key": "mcp-deny-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "exit pin"}})
    assert r2["result"]["structuredContent"]["status"] == "denied"
    assert r2["result"]["isError"] is True


def test_mcp_partial_commit_is_error(client):
    """Partial commit receipt maps to MCP isError (R140 F3)."""
    r = client.call("tools/call", {"name": "wisdom_checkpoint",
                                   "arguments": REQ})
    tid = r["result"]["structuredContent"]["accepted"][0]
    r2 = client.call("tools/call", {"name": "wisdom_commit", "arguments": {
        "protocol_version": "0.1", "idempotency_key": "mcp-part-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid, "datom:bogus"],
        "target_rung": "belief", "rationale": "parity pin"}})
    assert r2["result"]["structuredContent"]["status"] == "partial"
    assert r2["result"]["isError"] is True


def test_mcp_brief_empty_text_item_not_false_empty(client):
    """Empty-text wisdom item: brief does not claim memory empty (R179 F3)."""
    r = client.call("tools/call", {"name": "wisdom_checkpoint", "arguments": {
        **REQ, "idempotency_key": "mcp-empty-0001",
        "observations": [{"e": "fact:empty", "a": "wisdom.fact.claim",
                          "v": ""},
                         {"e": "fact:empty", "a": "wisdom.rung",
                          "v": "wisdom"}]}})
    assert r["result"]["isError"] is False
    brief = client.call("resources/read",
                        {"uri": "wisdom://project:test/brief"})
    text = brief["result"]["contents"][0]["text"]
    assert "[wisdom brief]" in text
    assert "memory empty" not in text


def test_mcp_resources_read_slash_project_id(project):
    """Slash-containing project_id: advertised brief URI reads (R216 F6).

    List emits the pid segment raw today, so the advertised URI can
    never re-parse to the bound pid."""
    TxLog.open(project).close()
    c = _Client(project)
    try:
        c.call("initialize", {"protocolVersion": "2024-11-05",
                              "capabilities": {},
                              "clientInfo": {"name": "t", "version": "0"}})
        c.notify("notifications/initialized")
        _req = {**REQ, "idempotency_key": "mcp-slash-bind-1",
                "project_id": "project:a/b"}
        _r = c.call("tools/call", {"name": "wisdom_checkpoint",
                                   "arguments": _req})
        assert "result" in _r, _r
        _listed = c.call("resources/list")["result"]["resources"]
        _uri = _listed[0]["uri"]
        _read = c.call("resources/read", {"uri": _uri})
        assert "result" in _read, _read
        assert _read["result"]["contents"]
    finally:
        c.close()


def test_mcp_demarcate_all_separators_unit():
    """_brief_demarcate covers all six separators, CRLF as one (R226 F1)."""
    from wisdom.mcp_server import _brief_demarcate
    from wisdom.paging import QUOTE_PREFIX as QP

    _inp = QP + "a\r\nb\rc\nd\u2028e\u2029f\u0085g"
    _exp = (QP + "a" + "\n" + QP + "b" + "\n" + QP + "c" + "\n" + QP
            + "d" + "\n" + QP + "e" + "\n" + QP + "f" + "\n" + QP + "g")
    assert _brief_demarcate(_inp) == _exp


def test_mcp_brief_pid_unicode_separator_sanitized(project):
    """Pid separators sanitized in brief identity line (R226 F1,
    per-alternative loop R227 F1)."""
    from urllib.parse import quote

    from wisdom.mcp_server import _read_resource
    from wisdom.ops import checkpoint

    for _i, _sep in enumerate(("\r", "\n", "\u2028", "\u2029", "\u0085")):
        _log = TxLog.open(project / f"pidsep{_i}")
        _pid = f"project:a{_sep}b"
        checkpoint(_log, {**REQ, "idempotency_key": f"mcp-piduni-{_i}",
                          "project_id": _pid}, now=NOW)
        _uri = f"wisdom://{quote(_pid, safe=':')}/brief"
        _out = _read_resource(_log, _uri)
        _identity = _out["text"].splitlines()[0]
        assert "project:a_b" in _identity, repr(_sep)
        assert _sep not in _identity, repr(_sep)
        _log.close()


def test_mcp_blob_resource_binary_and_text_mime(project, client):
    """Binary blob -> octet-stream+base64; text blob -> text/plain (R240 F4)."""
    import base64
    import hashlib

    client.call("tools/call", {"name": "wisdom_checkpoint",
                               "arguments": REQ})
    _bdir = project / ".wisdom" / "blobs" / "sha256"
    _bdir.mkdir(parents=True, exist_ok=True)
    _raw = b"\xff\xfe\x00binary"
    _h = hashlib.sha256(_raw).hexdigest()
    (_bdir / _h).write_bytes(_raw)
    _r = client.call("resources/read",
                     {"uri": f"wisdom://project:test/blob/{_h}"})
    _c = _r["result"]["contents"][0]
    assert _c["mimeType"] == "application/octet-stream"
    assert _c["blob"] == base64.b64encode(_raw).decode("ascii")
    _ht = hashlib.sha256(b"hello blob").hexdigest()
    (_bdir / _ht).write_bytes(b"hello blob")
    _r2 = client.call("resources/read",
                      {"uri": f"wisdom://project:test/blob/{_ht}"})
    _c2 = _r2["result"]["contents"][0]
    assert _c2["mimeType"] == "text/plain"
    assert _c2["text"] == "hello blob"


def test_mcp_datom_resource_percent_encoded_id(project, client):
    """Percent-encoded datom id segment resolves (R247 F4)."""
    r = client.call("tools/call", {"name": "wisdom_checkpoint",
                                   "arguments": REQ})
    did = r["result"]["structuredContent"]["accepted"][0]
    enc = did.replace(":", "%3A")
    got = client.call("resources/read",
                      {"uri": f"wisdom://project:test/datom/{enc}"})
    assert "result" in got, got
    raw = client.call("resources/read",
                      {"uri": f"wisdom://project:test/datom/{did}"})
    assert got["result"]["contents"][0]["text"] == \
        raw["result"]["contents"][0]["text"]
