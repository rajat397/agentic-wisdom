"""MCP stdio server (spec 14.2): the same five ops over JSON-RPC stdio.

One project per server process (`wisdom serve --mcp stdio --project P`).
Tools dispatch to the identical ops functions and request documents as the
CLI (C-902 parity); WisdomError maps to a JSON-RPC error whose data carries
{wisdom_code, retriable, details} (C-903). Standard-library only: newline-
delimited JSON-RPC 2.0 on stdin/stdout, diagnostics to stderr.
"""

import base64
import json
import re
import sys
import tempfile
from pathlib import Path

from . import ops as _ops
from .errors import TARGET_NOT_FOUND, WisdomError
from .txlog import TxLog

_SCHEMAS = Path(__file__).parent.parent / "schemas"
_TOOLS = {
    "wisdom_checkpoint": ("checkpoint", {"idempotentHint": True}),
    "wisdom_recall": ("recall", {"readOnlyHint": True}),
    "wisdom_handoff": ("handoff", {"idempotentHint": True}),
    "wisdom_commit": ("commit", {"idempotentHint": True}),
    "wisdom_forget": ("forget", {"destructiveHint": True, "idempotentHint": True}),
}
_DESCRIBE = {
    "wisdom_checkpoint": "capture state/artifacts at a boundary",
    "wisdom_recall": "budgeted retrieval with authority metadata",
    "wisdom_handoff": "fresh-context brief artifact",
    "wisdom_commit": "promote / correct / resolve / record decision",
    "wisdom_forget": "expire / redact / shred",
}
_TEMPLATES = [
    ("wisdom://{project}/brief", "the current always-loaded brief", "text/plain"),
    ("wisdom://{project}/datom/{id}", "one datom rendered with metadata", "application/json"),
    ("wisdom://{project}/blob/{sha256}", "exact blob content", "application/octet-stream"),
    ("wisdom://{project}/export/{snapshot_id}", "a portable export manifest", "application/json"),
]


def _load_schema(op):
    try:
        return json.loads((_SCHEMAS / f"{op}.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - schema load is best-effort at boot
        return {"type": "object"}


def _reply(mid, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}) + "\n")
    sys.stdout.flush()


def _error(mid, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": err}) + "\n")
    sys.stdout.flush()


def _wisdom_error(mid, err):
    _error(mid, -32000, str(err), {
        "wisdom_code": err.code, "retriable": err.retriable,
        "details": err.details})


def serve_stdio(project_dir):
    log = TxLog.open(project_dir)
    schemas = {op: _load_schema(op) for op, _ in _TOOLS.values()}
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:  # noqa: BLE001 - parse errors are JSON-RPC errors, not crashes
                _error(None, -32700, "parse error")
                continue
            mid = msg.get("id")
            method = msg.get("method") or ""
            params = msg.get("params") or {}
            if mid is None:
                continue  # notification: no response (notifications/initialized)
            try:
                if method == "initialize":
                    _reply(mid, {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}, "resources": {}},
                        "serverInfo": {"name": "wisdom", "version": "0.1.0"},
                    })
                elif method == "ping":
                    _reply(mid, {})
                elif method == "tools/list":
                    _reply(mid, {"tools": [
                        {"name": name, "description": _DESCRIBE[name],
                         "inputSchema": schemas[op], "annotations": ann}
                        for name, (op, ann) in _TOOLS.items()]})
                elif method == "tools/call":
                    name = params.get("name")
                    args = params.get("arguments")
                    if name not in _TOOLS or not isinstance(args, dict):
                        _error(mid, -32602, "invalid tool call params")
                        continue
                    op = _TOOLS[name][0]
                    fn = getattr(_ops, op)
                    result = fn(log, args)
                    _reply(mid, {
                        "content": [{"type": "text",
                                     "text": json.dumps(result, ensure_ascii=False)}],
                        "structuredContent": result,
                        "isError": False,
                    })
                elif method == "resources/templates/list":
                    _reply(mid, {"resourceTemplates": [
                        {"uriTemplate": u, "name": n, "mimeType": m}
                        for u, n, m in _TEMPLATES]})
                elif method == "resources/list":
                    pid = log.get_meta("project_id") or "project:local"
                    _reply(mid, {"resources": [
                        {"uri": f"wisdom://{pid}/brief",
                         "name": "the current always-loaded brief",
                         "mimeType": "text/plain"}]})
                elif method == "resources/read":
                    _reply(mid, {"contents": [_read_resource(log, params.get("uri") or "")]})
                else:
                    _error(mid, -32601, f"method not found: {method}")
            except WisdomError as err:
                _wisdom_error(mid, err)
            except Exception as err:  # noqa: BLE001 - keep server alive; no stack leaks
                print(f"wisdom mcp: {err!r}", file=sys.stderr)
                _error(mid, -32603, "internal error")
    finally:
        log.close()
    return 0


def _read_resource(log, uri):
    m = re.fullmatch(r"wisdom://([^/]+)/(.+)", uri)
    if not m:
        raise WisdomError(TARGET_NOT_FOUND, f"bad resource uri {uri!r}")
    rest = m.group(2)
    if rest == "brief":
        pid = log.get_meta("project_id") or "project:local"
        page = _ops.recall(log, {
            "protocol_version": "0.1", "idempotency_key": "mcp-brief-0001",
            "project_id": pid, "session_id": "session:mcp",
            "harness": {"id": "mcp", "version": "1"},
            "query": {"rungs": ["wisdom"]}, "tier": "always",
            "budget": {"max_tokens": 300, "max_items": 8},
        })
        identity = (f"[wisdom brief] {pid} head:{log.head()[:12]} "
                    f"unit:approx:chars/4")
        body = "\n".join(i["text"] for i in page["items"]) or "memory empty"
        return {"uri": uri, "mimeType": "text/plain", "text": f"{identity}\n{body}"}
    if rest.startswith("datom/"):
        did = rest[len("datom/"):]
        row = log.conn.execute(
            "SELECT content, trust, provenance, tx_seq FROM datom WHERE id = ?",
            (did,)).fetchone()
        if row is None:
            raise WisdomError(TARGET_NOT_FOUND, did)
        content = log.plain_content(row[0], did)
        doc = {"id": did, "e": content.get("e"), "a": content.get("a"),
               "v": content.get("v"), "trust": row[1],
               "provenance": json.loads(row[2]), "tx_seq": row[3],
               "valid_from": content.get("valid_from"),
               "valid_to": content.get("valid_to"), "op": content.get("op")}
        return {"uri": uri, "mimeType": "application/json",
                "text": json.dumps(doc, ensure_ascii=False)}
    if rest.startswith("blob/"):
        sha = rest[len("blob/"):]
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise WisdomError(TARGET_NOT_FOUND, f"bad blob id {sha!r}")
        path = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256" / sha
        if not path.exists():
            raise WisdomError(TARGET_NOT_FOUND, f"blob {sha} not found")
        raw = path.read_bytes()
        try:
            return {"uri": uri, "mimeType": "text/plain",
                    "text": raw.decode("utf-8")}
        except UnicodeDecodeError:
            return {"uri": uri, "mimeType": "application/octet-stream",
                    "blob": base64.b64encode(raw).decode("ascii")}
    if rest.startswith("export/"):
        from .portability import export_log
        with tempfile.TemporaryDirectory() as td:
            export_log(log, td)
            manifest = (Path(td) / "manifest.json").read_text(encoding="utf-8")
        return {"uri": uri, "mimeType": "application/json", "text": manifest}
    raise WisdomError(TARGET_NOT_FOUND, f"unknown resource {uri!r}")
