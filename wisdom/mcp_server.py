"""MCP stdio server (spec 14.2): the same five ops over JSON-RPC stdio.

One project per server process (`wisdom serve --mcp stdio --project P`).
Tools dispatch to the identical ops functions and request documents as the
CLI (C-902 parity); WisdomError maps to a JSON-RPC error whose data carries
{wisdom_code, retriable, details} (C-903). Standard-library only: newline-
delimited JSON-RPC 2.0 on stdin/stdout, diagnostics to stderr.
"""

import base64
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote

from . import ops as _ops
from .canonical import reject_nonfinite_constant, strict_float
from .errors import PROJECT_NOT_FOUND, STORAGE, TARGET_NOT_FOUND, WisdomError
from .txlog import TxLog

_SCHEMAS = Path(__file__).parent / "schemas"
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
_EXPORT_CACHE = {}  # signature digest -> manifest text (export resource cache)

_TEMPLATES = [
    ("wisdom://{project}/brief", "the current always-loaded brief", "text/plain"),
    ("wisdom://{project}/datom/{id}", "one datom rendered with metadata", "application/json"),
    ("wisdom://{project}/blob/{sha256}", "exact blob content", "application/octet-stream"),
    ("wisdom://{project}/export/{snapshot_id}", "a portable export manifest", "application/json"),
]


def _load_schema(op):
    # Loud failure by design: a missing schema at boot must not silently
    # downgrade tools/list (WP8 review F5). $refs are inlined so the served
    # schemas are standalone for MCP clients.
    doc = json.loads((_SCHEMAS / f"{op}.json").read_text(encoding="utf-8"))
    defs = json.loads((_SCHEMAS / "defs.json").read_text(encoding="utf-8"))["$defs"]

    def resolve(node, seen=()):
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith(
                    ("defs.json#/$defs/", "#/$defs/")):
                name = ref.rsplit("/", 1)[-1]
                base = resolve(defs[name], seen + (name,)) if name not in seen else {}
                merged = dict(base)
                for k, v in node.items():
                    if k != "$ref":
                        merged[k] = resolve(v, seen)
                return merged
            return {k: resolve(v, seen) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(x, seen) for x in node]
        return node

    return resolve(doc)


class _Gone(Exception):
    pass


def _send(payload):
    try:
        sys.stdout.write(json.dumps(payload, ensure_ascii=True) + "\n")
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        raise _Gone() from None


def _reply(mid, result):
    _send({"jsonrpc": "2.0", "id": mid, "result": result})


def _error(mid, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    _send({"jsonrpc": "2.0", "id": mid, "error": err})


def _wisdom_error(mid, err):
    _error(mid, -32000, str(err), {
        "wisdom_code": err.code, "retriable": err.retriable,
        "details": err.details})


def serve_stdio(project_dir):
    try:
        schemas = {op: _load_schema(op) for op, _ in _TOOLS.values()}
    except Exception as err:  # noqa: BLE001 - loud boot failure, never silent degradation (F5)
        print(f"wisdom mcp: schema load failed: {err}", file=sys.stderr)
        return 2
    try:
        log = TxLog.open(project_dir)
    except Exception as err:  # noqa: BLE001 - loud boot failure (R88 F6)
        print(f"wisdom mcp: project open failed: {err}", file=sys.stderr)
        return 2
    try:
        for _raw_line in sys.stdin.buffer:
            try:
                line = _raw_line.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    _error(None, -32700, "parse error")
                except _Gone:
                    break
                continue
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line, parse_constant=reject_nonfinite_constant,
                                 parse_float=strict_float)
            except Exception:  # noqa: BLE001 - parse errors are JSON-RPC errors
                try:
                    _error(None, -32700, "parse error")
                except _Gone:
                    break
                continue
            if not isinstance(msg, dict):
                try:
                    _error(None, -32600, "invalid request: expected object")
                except _Gone:
                    break
                continue
            if "id" not in msg:
                continue  # notification: no response due
            mid = msg.get("id")
            method = msg.get("method") or ""
            _p = msg.get("params")
            if _p is not None and not isinstance(_p, dict):
                try:
                    _error(mid, -32602, "invalid params: expected object")
                except _Gone:
                    break
                continue
            params = _p or {}
            try:
                if method == "initialize":
                    _reply(mid, {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}, "resources": {}},
                        "serverInfo": {"name": "wisdom", "version": "0.1.0"},
                        "features": {
                            "wisdom_ops": list(_TOOLS),
                            "wisdom_tiers": ["always", "on_demand", "background"],
                            "wisdom_token_unit": "approx:chars/4",
                            "wisdom_limits": {"inline_cap_bytes": 16384},
                        },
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
                    if not isinstance(name, str) or name not in _TOOLS or not isinstance(args, dict):
                        _error(mid, -32602, "invalid tool call params")
                        continue
                    op = _TOOLS[name][0]
                    fn = getattr(_ops, op)
                    result = fn(log, args)
                    _reply(mid, {
                        "content": [{"type": "text",
                                     "text": json.dumps(result, ensure_ascii=True)}],
                        "structuredContent": result,
                        "isError": result.get("status") not in (None, "ok"),
                    })
                elif method == "resources/templates/list":
                    _reply(mid, {"resourceTemplates": [
                        {"uriTemplate": u, "name": n, "mimeType": m}
                        for u, n, m in _TEMPLATES]})
                elif method == "resources/list":
                    pid = log.get_meta("project_id")
                    _res = ([{"uri": f"wisdom://{quote(pid, safe=':')}/brief",
                             "name": "the current always-loaded brief",
                             "mimeType": "text/plain"}] if pid else [])
                    _reply(mid, {"resources": _res})
                elif method == "resources/read":
                    if not isinstance(params.get("uri"), str):
                        _error(mid, -32602, "invalid params: uri must be a string")
                    else:
                        _reply(mid, {"contents": [_read_resource(log, params["uri"])]})
                else:
                    _error(mid, -32601, f"method not found: {method}")
            except _Gone:
                break
            except WisdomError as err:
                try:
                    _wisdom_error(mid, err)
                except _Gone:
                    break
            except Exception as err:  # noqa: BLE001 - keep server alive; no stack leaks
                print(f"wisdom mcp: {err!r}", file=sys.stderr)
                try:
                    _error(mid, -32603, "internal error")
                except _Gone:
                    break
    except _Gone:
        pass
    finally:
        try:
            _devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(_devnull, sys.stdout.fileno())
        except Exception as _dup_err:  # noqa: BLE001 - shutdown path
            print(f"wisdom mcp: stdout redirect failed: {_dup_err!r}",
                  file=sys.stderr)
        try:
            log.close()
        except Exception as _close_err:  # noqa: BLE001 - shutdown must not mask exit
            print(f"wisdom mcp: log close failed: {_close_err!r}", file=sys.stderr)
    return 0



def _brief_demarcate(_t):
    """Per-line quote prefix for untrusted items (R87 F1/F5, mirrors hook.py):
    every line separator keeps the prefix; non-prefixed items unchanged."""
    from .paging import QUOTE_PREFIX as _QP

    if _t.startswith(_QP):
        return re.sub(r"\r\n|\r|\n|\u2028|\u2029|\u0085",
                      "\n" + _QP, _t)
    return _t

def _read_resource(log, uri):
    m = re.fullmatch(r"wisdom://([^/]+)/(.+)", uri)
    if not m:
        raise WisdomError(TARGET_NOT_FOUND, f"bad resource uri {uri!r}")
    _bound = log.get_meta("project_id")
    _seg = unquote(m.group(1))
    if not _bound or _seg != _bound:
        # The URI project segment must name this log (C-905 on the new surface).
        raise WisdomError(PROJECT_NOT_FOUND,
                          f"project {_seg!r} is not this log's project")
    rest = m.group(2)
    if rest == "brief":
        pid = _bound or "project:local"
        page = _ops.recall(log, {
            "protocol_version": "0.1", "idempotency_key": "mcp-brief-0001",
            "project_id": pid, "session_id": "session:mcp",
            "harness": {"id": "mcp", "version": "1"},
            "query": {"rungs": ["wisdom"]}, "tier": "always",
            "budget": {"max_tokens": 300, "max_items": 8},
        }, record_delivery=False)
        _pid_safe = re.sub(r"[\r\n\u2028\u2029\u0085]", "_", pid)
        identity = (f"[wisdom brief] {_pid_safe} head:{log.head()[:12]} "
                    f"unit:approx:chars/4")
        body = ("\n".join(_brief_demarcate(i["text"])
                           for i in page["items"])
                if page["items"] else "memory empty")
        return {"uri": uri, "mimeType": "text/plain", "text": f"{identity}\n{body}"}
    if rest.startswith("datom/"):
        did = unquote(rest[len("datom/"):])
        try:
            did.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(TARGET_NOT_FOUND, "bad datom id") from err
        row = log.conn.execute(
            "SELECT CAST(content AS BLOB), CAST(trust AS BLOB), CAST(provenance AS BLOB), tx_seq, CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(valid_from AS BLOB), CAST(valid_to AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE id = ?",
            (did,)).fetchone()
        if row is None:
            raise WisdomError(TARGET_NOT_FOUND, did)
        content = log.plain_content(row[0], did, row[9])
        log.verify_datom_identity(
            did, content, row[9], ops=("assert", "retract", "redact"))
        try:
            _prov = json.loads(row[2],
                                 parse_constant=reject_nonfinite_constant,
                                 parse_float=strict_float)
        except Exception as err:
            raise WisdomError(
                STORAGE, f"corrupt provenance: {err}") from err
        if not isinstance(_prov, dict):
            raise WisdomError(STORAGE,
                              "corrupt provenance: not an object")
        _ops._prov_complete(_prov)
        if not _ops._prov_equal(content.get("provenance"), _prov):
            raise WisdomError(
                STORAGE, "provenance column/content mismatch")
        _trust_d = row[1]
        if isinstance(_trust_d, (bytes, bytearray)):
            try:
                _trust_d = bytes(_trust_d).decode("utf-8")
            except UnicodeDecodeError as err:
                raise WisdomError(
                    STORAGE, f"corrupt trust: {err}") from err
        if content.get("trust") != _trust_d:
            raise WisdomError(
                STORAGE, "trust column/content mismatch")
        if _ops._decode_text(row[4], "entity") != content.get("e") \
                or _ops._decode_text(row[5], "attribute") \
                != content.get("a") \
                or _ops._decode_text(row[6], "op") \
                != content.get("op") \
                or _ops._decode_text(row[7], "valid_from") \
                != content.get("valid_from") \
                or _ops._decode_text(row[8], "valid_to") \
                != content.get("valid_to"):
            raise WisdomError(
                STORAGE, "column/content mismatch")
        doc = {"id": did, "e": content.get("e"), "a": content.get("a"),
               "v": content.get("v"), "trust": _trust_d,
               "provenance": _prov, "tx_seq": row[3],
               "valid_from": content.get("valid_from"),
               "valid_to": content.get("valid_to"), "op": content.get("op")}
        return {"uri": uri, "mimeType": "application/json",
                "text": json.dumps(doc, ensure_ascii=True)}
    if rest.startswith("blob/"):
        sha = rest[len("blob/"):]
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise WisdomError(TARGET_NOT_FOUND, f"bad blob id {sha!r}")
        path = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256" / sha
        # Regular-file gate: planted symlinks/FIFOs are not served (R87 F2)
        try:
            _bmode = path.lstat().st_mode
        except FileNotFoundError:
            raise WisdomError(TARGET_NOT_FOUND, f"blob {sha} not found") from None
        except OSError as _err:
            raise WisdomError(
                STORAGE, f"blob stat failed: {_err}") from _err
        import stat as _stat_b

        if _stat_b.S_ISLNK(_bmode) or not _stat_b.S_ISREG(_bmode):
            raise WisdomError(TARGET_NOT_FOUND, f"blob {sha} not found")
        try:
            raw = path.read_bytes()
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"blob unreadable: {_err}") from _err
        if hashlib.sha256(raw).hexdigest() != sha:
            raise WisdomError(
                STORAGE, f"blob {sha} content digest mismatch")
        try:
            return {"uri": uri, "mimeType": "text/plain",
                    "text": raw.decode("utf-8")}
        except UnicodeDecodeError:
            return {"uri": uri, "mimeType": "application/octet-stream",
                    "blob": base64.b64encode(raw).decode("ascii")}
    if rest.startswith("export/"):
        # snapshot_id is accepted but reads always export current head in
        # this slice (documented semantics; no snapshot store exists).
        from .portability import export_log
        # Cache keyed on envelope bytes, not the digest column: an
        # envelope-only tamper must not serve a pre-tamper manifest (R72 F10).
        try:
            import hashlib as _hl
            import sqlite3 as _sqlite3
            _sig = _hl.sha256()

            def _feed(_part):
                # Tag byte distinguishes NULL from literal "None" (R80 F2);
                # fsencode keeps surrogateescape names feedable (R80 F3).
                if _part is None:
                    _sig.update(b"\x00")
                    _sig.update((2**64 - 1).to_bytes(8, "big"))
                    return
                _b = bytes(_part) if isinstance(
                    _part, (bytes, bytearray)) else os.fsencode(str(_part))
                _sig.update(b"\x01")
                _sig.update(len(_b).to_bytes(8, "big"))
                _sig.update(_b)

            # Every input export_log derives the manifest from (R79 F1):
            # tx envelopes/digests/seq/time, all datom rows, meta holds +
            # project_id, and blob entries (name + is_file).
            # Columns fed separately (length-prefixed): SQL || concatenation
            # NULL-poisons on valid_from/valid_to NULLs (R79 F1 fix follow-up).
            for _row in log.conn.execute(
                    "SELECT CAST(envelope AS BLOB), CAST(tx_digest AS BLOB),"
                    " CAST(prev_tx AS BLOB), CAST(tx_seq AS BLOB),"
                    " CAST(tx_time AS BLOB) FROM tx ORDER BY tx_seq"):
                for _part in _row:
                    _feed(_part)
            for _row in log.conn.execute(
                    "SELECT CAST(id AS BLOB), CAST(tx_seq AS BLOB),"
                    " CAST(content AS BLOB), CAST(v_json AS BLOB),"
                    " CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB),"
                    " CAST(trust AS BLOB), CAST(valid_from AS BLOB),"
                    " CAST(valid_to AS BLOB), CAST(provenance AS BLOB)"
                    " FROM datom ORDER BY tx_seq, id"):
                for _part in _row:
                    _feed(_part)
            # Meta-derived manifest fields + blob inventory (R78 F1): legal
            # holds and project_id live in meta (no tx), blobs on disk.
            for (_mk, _mv) in log.conn.execute(
                    "SELECT CAST(key AS BLOB), CAST(value AS BLOB) FROM meta"
                    " WHERE key = 'project_id' OR key LIKE 'legal_hold:%'"
                    " ORDER BY key"):
                _feed(_mk)
                _feed(_mv)
            # datom_keys state drives plain_content outcomes in export
            # (scrub sets, decrypt integrity) — hashed like every other
            # manifest input (R80 F1).
            for _row in log.conn.execute(
                    "SELECT CAST(datom_id AS BLOB), CAST(wrapped AS BLOB)"
                    " FROM datom_keys ORDER BY datom_id"):
                for _part in _row:
                    _feed(_part)
            _blob_dir = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
            # Non-dir blobs components change the signature (R94 F4):
            # primed-empty caches must not mask a planted file/FIFO.
            # .wisdom ancestor itself feeds typing too (R95 F2).
            _wdir_sig = Path(log.project_dir) / ".wisdom"
            try:
                import stat as _stat_w

                _wmode = _wdir_sig.lstat().st_mode
                _feed(b"wisdom-dir" if _stat_w.S_ISDIR(_wmode)
                      else b"wisdom-nondir")
            except FileNotFoundError:
                _feed(b"wisdom-absent")
            except OSError:
                _feed(b"wisdom-inaccessible")
            for _comp in (_blob_dir.parent, _blob_dir):
                try:
                    _cmode = _comp.lstat().st_mode
                except OSError:
                    continue
                import stat as _stat_m

                _feed(os.fsencode(str(_comp.name)))
                _feed(b"dir" if _stat_m.S_ISDIR(_cmode) else b"non-dir")
            if _blob_dir.is_dir():
                for _bp in sorted(_blob_dir.iterdir(), key=lambda q: q.name):
                    _feed(os.fsencode(_bp.name))
                    # Content digest: corrupted bytes must miss (R93 F4)
                    if _bp.is_file() and not _bp.is_symlink():
                        _feed(hashlib.sha256(_bp.read_bytes()).hexdigest())
                    else:
                        _feed(b"nonregular")
            _head = _sig.hexdigest()
        except (OSError, _sqlite3.Error, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"corrupt export signature inputs: {_err}") from _err
        _cached = _EXPORT_CACHE.get(_head)
        if _cached is None:
            with tempfile.TemporaryDirectory() as td:
                export_log(log, td)
                try:
                    _cached = (Path(td) / "manifest.json").read_text(encoding="utf-8")
                except (OSError, MemoryError) as _err:
                    raise WisdomError(
                        STORAGE, f"export cache read failed: {_err}") from _err
            _EXPORT_CACHE.clear()
            _EXPORT_CACHE[_head] = _cached
        return {"uri": uri, "mimeType": "application/json", "text": _cached}
    raise WisdomError(TARGET_NOT_FOUND, f"unknown resource {uri!r}")
