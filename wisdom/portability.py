"""Portability: export, offline verify, owner-only import (spec 14.6, D11/D12).

An export is a directory: manifest.json, log.jsonl (one envelope per line with
datoms expanded inline plus the recorded tx_digest), and blobs/sha256/.

Verification recomputes every datom id and tx digest from the inline content,
checks the prev_tx chain, tx_seq contiguity, manifest counts/head, datom
schema and blob hashes. Import validates every datom up front (schema plus
secret screening) before appending anything, then re-sequences locally:
datoms keep their content-addressed ids, original coordinates go to the
envelope's parent_tx, newly imported datoms are marked in the same
transaction, and blobs are copied in. Effective trust stays capped at
`assistant` until an owner endorsement (D12).
"""

import hashlib
import json
import re
import shutil
from pathlib import Path

from .canonical import canonical_bytes, reject_nonfinite_constant, strict_float
from .channel import TRUST_ORDER, trust_rank
from .datom import datom_id
from .errors import INVALID_REQUEST, PROJECT_NOT_FOUND, STORAGE, UNAUTHORIZED, WisdomError
from .scope import find_secret
from .txlog import GENESIS, _decode_text, _parse_ts, normalize_now, tx_digest, utc_now


def _read_regular_bytes(path):
    """Read a regular file only (R88 F5): symlinks/FIFOs are typed STORAGE."""
    import stat as _stat

    try:
        _mode = Path(path).lstat().st_mode
    except (OSError, MemoryError) as err:
        raise WisdomError(STORAGE, f"unreadable artifact: {err}") from err
    if not _stat.S_ISREG(_mode):
        raise WisdomError(STORAGE, f"non-regular artifact file: {path}")
    try:
        return Path(path).read_bytes()
    except (OSError, MemoryError) as err:
        raise WisdomError(
            STORAGE, f"artifact unreadable: {err}") from err


def _clear_dest_file(path):
    """Unlink symlink/non-regular dest files; refuse directories (R90 F3)."""
    import stat as _stat

    try:
        _mode = Path(path).lstat().st_mode
    except FileNotFoundError:
        return
    except (OSError, MemoryError) as err:
        raise WisdomError(
            STORAGE, f"dest stat failed: {err}") from err
    if _stat.S_ISDIR(_mode):
        raise WisdomError(STORAGE, f"dest is a directory: {path}")
    if not _stat.S_ISREG(_mode):
        try:
            Path(path).unlink()
        except (OSError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"dest unlink failed: {err}") from err


def _clear_dest_dir(path):
    """Unlink symlink/non-dir dest dirs; refuse regular-file dirs (R90 F3)."""
    import stat as _stat

    try:
        _mode = Path(path).lstat().st_mode
    except FileNotFoundError:
        return
    except (OSError, MemoryError) as err:
        raise WisdomError(
            STORAGE, f"dest stat failed: {err}") from err
    if _stat.S_ISLNK(_mode) or not _stat.S_ISDIR(_mode):
        if _stat.S_ISREG(_mode):
            raise WisdomError(STORAGE, f"dest is not a directory: {path}")
        try:
            Path(path).unlink()
        except (OSError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"dest unlink failed: {err}") from err


def _loads_strict(text):
    """Strict JSON for untrusted export files: no NaN/Infinity (R20 F4)."""
    try:
        return json.loads(text, parse_constant=reject_nonfinite_constant,
                          parse_float=strict_float)
    except (ValueError, TypeError, RecursionError, MemoryError) as err:
        raise WisdomError(
            STORAGE, f"corrupt export JSON: {err}") from err

_OPS = ("assert", "retract", "redact")
_REQUIRED = ("e", "a", "v", "op", "trust", "provenance")


def _is_scrubbed_original(d):
    # Export-scrubbed assert: payload replaced by tombstone shape (WP5b interim).
    return (isinstance(d, dict) and d.get("op") == "assert"
            and isinstance(d.get("v"), dict)
            and d["v"].get("redacted") is True
            and isinstance(d["v"].get("original_id"), str))

def _safe_repr(value):
    try:
        return repr(value)[:80]
    except Exception:  # noqa: BLE001 - repr itself is the failure mode
        return f"<{type(value).__name__}>"


def _secret_shape_hit(value):
    """Iterative secret scan over keys+values+nested containers (R44 F3):
    stack-based so hostile nesting cannot exhaust the call stack."""
    stack = [value]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            if find_secret(cur):
                return True
        elif isinstance(cur, dict):
            stack += list(cur.keys()) + list(cur.values())
        elif isinstance(cur, list):
            stack += cur
    return False


def _validate_datom(d, redact_refs=None):
    # Return an error string, or None when the datom is schema-valid (spec
    # 7.5 entity/attribute patterns, 16 KiB inline cap, provenance complete).
    # Scrubbed-shape exemptions require a backing redact tombstone when
    # redact_refs is supplied (verify/import paths); None (direct calls)
    # keeps the shape-only exemption.
    if not isinstance(d, dict):
        return "datom is not an object"
    _scrubbed_exempt = (_is_scrubbed_original(d)
                        and (redact_refs is None
                             or (isinstance(d.get("v"), dict)
                                 and d["v"].get("original_id") == d.get("id")
                                 and d.get("id") in redact_refs)))
    for field in _REQUIRED:
        if field not in d:
            return f"datom missing {field}"
    if set(d) - {"e", "a", "v", "valid_from", "valid_to", "op", "trust",
                 "provenance", "id"}:
        return "datom has unknown keys"
    if d["op"] not in _OPS:
        return f"invalid op {_safe_repr(d['op'])}"
    if d["trust"] not in TRUST_ORDER:
        return f"invalid trust {_safe_repr(d['trust'])}"
    if d["op"] == "retract" and (not isinstance(d["v"], str) or not d["v"]):
        return "invalid retract target"
    if d["op"] == "redact":
        if not isinstance(d["v"], dict) \
                or not isinstance(d["v"].get("original_id"), str) \
                or not d["v"].get("original_id"):
            return "invalid redact target"
        _refs = d["v"].get("blob_refs")
        if "blob_refs" in d["v"] and (not isinstance(_refs, list)
                or not all(isinstance(r, str) for r in _refs)):
            return "invalid redact blob_refs"
        if "blob_refs" in d["v"] and not all(
                re.fullmatch(r"[0-9a-f]{64}", r)
                or re.fullmatch(r"blob:sha256:[0-9a-f]{64}", r)
                for r in _refs):
            return "invalid redact blob_refs entry"
    if not isinstance(d["e"], str) or not re.fullmatch(
            r"^[a-z][a-z0-9+.-]*:[^\s\x00-\x1f]{1,511}$", d["e"]):
        return "invalid entity id"
    if not isinstance(d["a"], str) or not re.fullmatch(
            r"^[a-z][a-z0-9]*(\.[a-z0-9_-]+)+$", d["a"]):
        return "invalid attribute"
    if _secret_shape_hit(d["e"]) or _secret_shape_hit(d["a"]):
        return "secret-shaped content"
    if (d["a"] == "wisdom.rung" and d["op"] == "assert"
            and not _scrubbed_exempt
            and d["v"] not in ("observation", "belief", "wisdom")):
        return "invalid rung value"
    if (d["a"] == "wisdom.supersedes" and d["op"] == "assert"
            and not _scrubbed_exempt
            and (not isinstance(d["v"], list)
                 or not all(isinstance(x, str) for x in d["v"]))):
        return "invalid supersedes value"
    for _vf in ("valid_from", "valid_to"):
        _vv = d.get(_vf)
        if _vv is not None and (not isinstance(_vv, str)
                                or _parse_ts(_vv) is None):
            return f"invalid {_vf}"
    try:
        _vbytes = canonical_bytes(d["v"])
    except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
        return f"value is not canonicalizable: {err}"[:160]
    if len(_vbytes) > 16 * 1024:
        return "inline value exceeds 16 KiB; register as artifact"
    prov = d["provenance"]
    if not isinstance(prov, dict):
        return "provenance must be an object"
    for field in ("channel", "harness_id", "session_id", "actor", "source_ref"):
        if field not in prov:
            return f"provenance missing {field}"
    for field in ("channel", "harness_id", "session_id", "actor"):
        if not isinstance(prov[field], str) or not prov[field]:
            return f"provenance {field} must be a non-empty string"
        try:
            prov[field].encode("utf-8")
        except UnicodeEncodeError:
            return f"provenance {field} is not UTF-8 encodable"
    if prov["source_ref"] is not None and not isinstance(prov["source_ref"], str):
        return "provenance source_ref must be a string or null"
    if isinstance(prov["source_ref"], str):
        try:
            prov["source_ref"].encode("utf-8")
        except UnicodeEncodeError:
            return "provenance source_ref is not UTF-8 encodable"
    if _secret_shape_hit(prov):
        return "secret-shaped content"
    try:
        text = d["v"] if isinstance(d["v"], str) else _vbytes.decode("utf-8")
    except (ValueError, TypeError, UnicodeDecodeError):
        return "value is not decodable"
    if find_secret(text):
        return "secret-shaped content"
    return None


def _blob_names(out):
    blob_dir = Path(out) / "blobs" / "sha256"
    import stat as _stat_v

    for _comp in (blob_dir.parent, blob_dir):
        try:
            _cmode = _comp.lstat().st_mode
        except OSError:
            continue
        if _stat_v.S_ISLNK(_cmode):
            raise WisdomError(
                STORAGE, "symlinked blobs directory in export")
    if not blob_dir.exists():
        _root = blob_dir.parent
        try:
            _root.lstat()
        except OSError:
            return []
        raise WisdomError(
            STORAGE, "blobs path is not a directory")
    # ALL entries (R91 F4): unlisted non-regular entries must mismatch
    # manifest inventory, not vanish from it.
    return sorted(p.name for p in blob_dir.iterdir())


def _project_id(log):
    return log.get_meta("project_id", "project:local") if hasattr(log, "get_meta") else "project:local"


def _out_path(out_dir):
    """Export/verify path gate (R40 F2): non-empty encodable path only —
    "" never aliases to cwd, surrogates never crash raw."""
    if not isinstance(out_dir, (str, Path)) or not str(out_dir) \
            or "\x00" in str(out_dir):
        raise WisdomError(INVALID_REQUEST,
                          "out_dir must be a non-empty path")
    try:
        str(out_dir).encode("utf-8")
    except UnicodeEncodeError as err:
        raise WisdomError(INVALID_REQUEST,
                          "out_dir must be UTF-8 encodable") from err
    return Path(out_dir)


def export_log(log, out_dir):
    _out_path(out_dir)
    _lease = log.acquire_lease("export", ttl_seconds=30)
    try:
        _snap_seq = log.conn.execute(
            "SELECT COALESCE(MAX(tx_seq), 0) FROM tx").fetchone()[0]
        _blob_src0 = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
        # .wisdom ancestor typing (R95 F2): post-open swap to file/link
        # must not read as "absent blobs tree".
        import stat as _stat_src

        _wdir_src = Path(log.project_dir) / ".wisdom"
        try:
            _wmode = _wdir_src.lstat().st_mode
        except FileNotFoundError:
            _wmode = None
        except (OSError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"source .wisdom stat failed: {err}") from err
        if _wmode is not None and not _stat_src.S_ISDIR(_wmode):
            raise WisdomError(
                STORAGE, "source .wisdom is not a directory")
        _blobs_root_src = _blob_src0.parent
        for _comp in (_blobs_root_src, _blob_src0):
            try:
                _cmode = _comp.lstat().st_mode
            except FileNotFoundError:
                if _comp is _blob_src0:
                    break
                continue
            except (OSError, MemoryError) as err:
                raise WisdomError(
                    STORAGE, f"source blobs stat failed: {err}") from err
            if not _stat_src.S_ISDIR(_cmode):
                raise WisdomError(
                    STORAGE, "source blobs path is not a directory")
        if _blob_src0.parent.is_symlink() or _blob_src0.is_symlink():
            raise WisdomError(
                STORAGE, "refusing symlinked source blobs directory")
        try:
            _snap_blobs = ({p.name for p in _blob_src0.iterdir()
                            if len(p.name) == 64
                            and all(c in "0123456789abcdef" for c in p.name)
                            and (p.is_file() or p.is_symlink() or p.exists())}
                           if _blob_src0.exists() else set())
        except (OSError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"source blobs unreadable: {err}") from err
        out = Path(out_dir)
        try:
            _out_is_link = out.is_symlink()
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"export out stat failed: {_err}") from _err
        if _out_is_link:
            try:
                out.unlink()  # never write through a planted link (R87 F2)
            except (OSError, MemoryError) as _err:
                raise WisdomError(
                    STORAGE, f"export out unlink failed: {_err}") from _err
        elif out.exists() and not out.is_dir():
            raise WisdomError(
                STORAGE, "export out path is not a directory")
        try:
            out.mkdir(parents=True, exist_ok=True)
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"export out dir failed: {_err}") from _err
        # Dest preflight (R93 F3): clear/refuse dest blob dirs BEFORE the
        # log write so a refusal never destroys a prior good export.
        _clear_dest_dir(out / "blobs")
        _clear_dest_dir(out / "blobs" / "sha256")
        _holds = []
        for (_k,) in log.conn.execute(
                "SELECT CAST(key AS BLOB) FROM meta"
                " WHERE key LIKE 'legal_hold:%'"):
            if isinstance(_k, (bytes, bytearray)):
                try:
                    _k = bytes(_k).decode("utf-8")
                except UnicodeDecodeError as err:
                    raise WisdomError(
                        STORAGE, f"corrupt meta key: {err}") from err
            _hid = _k[len("legal_hold:"):]
            if log.conn.execute(
                    "SELECT 1 FROM datom WHERE id = ? AND tx_seq <= ?",
                    (_hid, _snap_seq)).fetchone() is None:
                raise WisdomError(
                    STORAGE,
                    "legal hold references missing datom")
            _holds.append(_hid)
        _holds.sort()
        _redacted_ids = set()
        _ref_all = set()
        _keep_blobs_all = set()
        for _did2, _vtext, _cbody, _cop2 in log.conn.execute(
                "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB), CAST(op AS BLOB) FROM datom WHERE op='retract'"
                " AND tx_seq <= ?", (_snap_seq,)):
            try:
                _rcont = log.plain_content(_cbody, _did2, _vtext)
                log.verify_datom_identity(
                    _did2, _rcont, _vtext, ops=("retract",))
                if _rcont.get("op") != "retract" \
                        or _decode_text(_cop2, "op") != "retract":
                    raise WisdomError(
                        STORAGE,
                        "tombstone column/content op mismatch"
                        " in export scan")
                _rv = _rcont.get("v")
            except WisdomError:
                raise
            except Exception as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt tombstone in export scan: {err}") from err
            if not isinstance(_rv, str) or not _rv:
                raise WisdomError(
                    STORAGE,
                    "corrupt tombstone in export scan: "
                    "retract target malformed")
        for _did9, _vtext, _cbody, _cop9 in log.conn.execute(
                "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB), CAST(op AS BLOB) FROM datom WHERE op='redact' AND tx_seq <= ?",
                (_snap_seq,)):
            try:
                _rcont9 = log.plain_content(_cbody, _did9, _vtext)
                log.verify_datom_identity(
                    _did9, _rcont9, _vtext, ops=("redact",))
                if _rcont9.get("op") != "redact" \
                        or _decode_text(_cop9, "op") != "redact":
                    raise WisdomError(
                        STORAGE,
                        "tombstone column/content op mismatch"
                        " in export scan")
                _pv9 = _rcont9.get("v")
            except WisdomError:
                raise
            except Exception as _err:
                raise WisdomError(STORAGE,
                                  f"corrupt tombstone in export scan: {_err}") from _err
            if not isinstance(_pv9, dict):
                raise WisdomError(
                    STORAGE,
                    "corrupt tombstone in export scan: "
                    "redact shape malformed")
            _refs = _pv9.get("blob_refs")
            if "blob_refs" in _pv9 and (not isinstance(_refs, list)
                    or not all(isinstance(r, str) for r in _refs)):
                raise WisdomError(
                    STORAGE,
                    "corrupt tombstone in export scan: blob_refs malformed")
            for _r in (_refs or []):
                # Normalize blob:-prefixed seed entries to bare hex (R122 F2);
                # non-grammar entries are corrupt (R123 F3, mirrors heal).
                if isinstance(_r, str) and _r.startswith("blob:sha256:") \
                        and len(_r) == len("blob:sha256:") + 64 \
                        and all(c in "0123456789abcdef"
                                for c in _r[len("blob:sha256:"):]):
                    _ref_all.add(_r[len("blob:sha256:"):])
                elif isinstance(_r, str) and len(_r) == 64 \
                        and all(c in "0123456789abcdef" for c in _r):
                    _ref_all.add(_r)
                else:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tombstone in export scan: "
                        "blob_refs entry malformed")
            _oid = _pv9.get("original_id")
            if not isinstance(_oid, str) or not _oid:
                raise WisdomError(
                    STORAGE,
                    "corrupt tombstone in export scan: original_id malformed")
            _redacted_ids.add(_oid)
        lines = []
        _last_digest = "GENESIS"
        _prev_expected = "GENESIS"
        _expected_seq = 1
        for (tx_seq, envelope_raw, digest_raw, _txcol) in log.conn.execute(
            "SELECT tx_seq, CAST(envelope AS BLOB), CAST(tx_digest AS BLOB),"
            " CAST(tx_time AS BLOB)"
            " FROM tx WHERE tx_seq <= ? ORDER BY tx_seq",
            (_snap_seq,)
        ):
            _last_digest = digest_raw
            if isinstance(envelope_raw, (bytes, bytearray)):
                try:
                    envelope_text = bytes(envelope_raw).decode("utf-8")
                except UnicodeDecodeError as err:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx envelope in export: "
                        "envelope malformed") from err
            else:
                envelope_text = envelope_raw
            if isinstance(digest_raw, (bytes, bytearray)):
                try:
                    digest = bytes(digest_raw).decode("utf-8")
                except UnicodeDecodeError as err:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx envelope in export: "
                        "digest malformed") from err
            else:
                digest = digest_raw
            _last_digest = digest
            if not isinstance(digest, str) or not digest:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: digest malformed")
            try:
                envelope = _loads_strict(envelope_text)
            except Exception as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt tx envelope in export: {err}") from err
            if not isinstance(envelope, dict):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: not an object")
            _edat = envelope.get("datoms")
            if not isinstance(_edat, list) or not all(
                    isinstance(x, str) for x in _edat):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: datoms malformed")
            if envelope.get("schema_version") != "1":
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: unknown schema_version")
            _ett = envelope.get("tx_time")
            if not isinstance(_ett, str) or _parse_ts(_ett) is None \
                    or _secret_shape_hit(_ett):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: malformed tx_time")
            if _parse_ts(_decode_text(_txcol, "tx_time")) != _parse_ts(_ett):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: "
                    "tx_time column/envelope mismatch")
            if isinstance(envelope.get("tx_seq"), bool) \
                    or envelope.get("tx_seq") != _expected_seq:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: tx_seq not contiguous")
            if not isinstance(envelope.get("tx_seq"), int) \
                    or isinstance(envelope.get("tx_seq"), bool) \
                    or envelope.get("tx_seq") != tx_seq:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: tx_seq mismatch")
            for _did_chk in _edat:
                try:
                    _did_chk.encode("utf-8")
                except UnicodeEncodeError as err:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx envelope in export: "
                        "datom id malformed") from err
            if len(set(_edat)) != len(_edat):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: duplicate datom id")
            if envelope.get("prev_tx") != _prev_expected:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: chain broken")
            _env_d = {k: v for k, v in envelope.items()
                      if k != "tx_digest"}
            _env_d["datoms"] = _edat
            try:
                _recomputed = tx_digest(_env_d)
            except (ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError) as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt tx envelope in export: {err}") from err
            if _recomputed != digest:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: digest mismatch")
            _cnt = log.conn.execute(
                "SELECT COUNT(*) FROM datom WHERE tx_seq = ?",
                (tx_seq,)).fetchone()[0]
            if _cnt != len(_edat):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: "
                    "datom completeness mismatch")
            # Parity with verify_export envelope schema (R59 F2).
            if set(envelope) - {"schema_version", "tx_seq", "tx_time",
                                "prev_tx", "op", "writer",
                                "idempotency_key", "datoms", "parent_tx"}:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: unknown keys")
            if any(k not in envelope for k in (
                    "schema_version", "tx_seq", "tx_time", "prev_tx",
                    "op", "writer", "datoms", "idempotency_key")):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: missing field")
            _writer = envelope.get("writer")
            if not isinstance(_writer, dict) \
                    or set(_writer) - {"session_id", "lease_token"} \
                    or not isinstance(_writer.get("session_id"), str) \
                    or not _writer["session_id"] \
                    or "lease_token" not in _writer \
                    or (_writer["lease_token"] is not None
                        and (isinstance(_writer["lease_token"], bool)
                             or not isinstance(_writer["lease_token"], int)
                             or not (1 <= _writer["lease_token"]
                                     <= 9223372036854775807))):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: writer malformed")
            try:
                _writer["session_id"].encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: writer malformed") from err
            if envelope.get("op") not in ("checkpoint", "commit",
                                          "endorse", "forget", "import",
                                          "ttl_tick"):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: op malformed")
            _idem = envelope.get("idempotency_key")
            if _idem is not None and (not isinstance(_idem, str)
                                      or not _idem):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: "
                    "idempotency_key malformed")
            if "parent_tx" in envelope:
                _ptx = envelope["parent_tx"]
                _ptx_bad = not isinstance(_ptx, dict) \
                    or set(_ptx) != {"project_id", "tx_seq", "tx_digest",
                                     "tx_time"} \
                    or _secret_shape_hit(_ptx)
                if not _ptx_bad:
                    if not isinstance(_ptx["project_id"], str) \
                            or not _ptx["project_id"]:
                        _ptx_bad = True
                    elif isinstance(_ptx["tx_seq"], bool) \
                            or not isinstance(_ptx["tx_seq"], int) \
                            or _ptx["tx_seq"] < 1:
                        _ptx_bad = True
                    elif not isinstance(_ptx["tx_digest"], str) \
                            or not _ptx["tx_digest"]:
                        _ptx_bad = True
                    elif not isinstance(_ptx["tx_time"], str) \
                            or _parse_ts(_ptx["tx_time"]) is None:
                        _ptx_bad = True
                    else:
                        try:
                            canonical_bytes(_ptx)
                        except (ValueError, TypeError, OverflowError,
                                RecursionError, MemoryError):
                            _ptx_bad = True
                if _ptx_bad:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx envelope in export: "
                        "parent_tx malformed")
            if _secret_shape_hit(envelope.get("op")) \
                    or _secret_shape_hit(_writer) \
                    or _secret_shape_hit(_idem):
                raise WisdomError(
                    STORAGE,
                    "corrupt tx envelope in export: "
                    "secret-shaped envelope field")
            full = []
            for did in _edat:
                _row = log.conn.execute(
                    "SELECT CAST(content AS BLOB), tx_seq,"
                    " CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB),"
                    " CAST(trust AS BLOB), CAST(valid_from AS BLOB),"
                    " CAST(valid_to AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE id = ?",
                    (did,)).fetchone()
                if _row is None or _row[1] != tx_seq:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx envelope in export: "
                        "datom missing or cross-tx")
                (ctext,) = (_row[0],)
                content = log.plain_content(ctext, did, _row[8])
                if _decode_text(_row[2], "entity") != content.get("e") \
                        or _decode_text(_row[3], "attribute") \
                        != content.get("a") \
                        or _decode_text(_row[4], "op") \
                        != content.get("op") \
                        or _decode_text(_row[5], "trust") \
                        != content.get("trust") \
                        or _decode_text(_row[6], "valid_from") \
                        != content.get("valid_from") \
                        or _decode_text(_row[7], "valid_to") \
                        != content.get("valid_to"):
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx envelope in export: "
                        "column/content mismatch")
                _stack = [content]
                while _stack:
                    _o = _stack.pop()
                    if isinstance(_o, str):
                        _m = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", _o)
                        if _m:
                            _ref_all.add(_m.group(1))
                        elif re.fullmatch(r"[0-9a-f]{64}", _o):
                            _ref_all.add(_o)
                    elif isinstance(_o, dict):
                        _stack.extend(_o.keys())
                        _stack.extend(_o.values())
                    elif isinstance(_o, list):
                        _stack.extend(_o)
                content["id"] = did
                if did in _redacted_ids:
                    # Payload scrubbed from exports (keys destroyed at
                    # redact/shred; ciphertext never exported as plaintext).
                    content = {**content,
                               "v": {"redacted": True, "original_id": did}}
                _problem = _validate_datom(content, _redacted_ids)
                if _problem:
                    raise WisdomError(
                        STORAGE,
                        f"export datom invalid: {_problem}")
                if did not in _redacted_ids \
                        and datom_id(content) != did:
                    raise WisdomError(
                        STORAGE,
                        "export datom id mismatch")
                full.append(content)
                if did in _redacted_ids or content.get("op") in ("redact", "retract"):
                    # Scrubbed originals and tombstones are never live
                    # referrers — tombstone blob_refs at any depth is
                    # erasure metadata, never a keep (R123 F1).
                    _kstack = ([content.get("v")] if did in _redacted_ids
                               else [])
                else:
                    _kstack = [content]
                while _kstack:
                    _ko = _kstack.pop()
                    if isinstance(_ko, str):
                        _km = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", _ko)
                        if _km:
                            _keep_blobs_all.add(_km.group(1))
                        elif re.fullmatch(r"[0-9a-f]{64}", _ko):
                            _keep_blobs_all.add(_ko)
                    elif isinstance(_ko, dict):
                        _kstack.extend(_ko.keys())
                        _kstack.extend(_ko.values())
                    elif isinstance(_ko, list):
                        _kstack.extend(_ko)
            line = {**envelope, "datoms": full, "tx_digest": digest}
            try:
                lines.append(canonical_bytes(line).decode("utf-8"))
            except (ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError) as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt tx envelope in export: {err}") from err
            _prev_expected = digest
            _expected_seq += 1
        # Live refs must exist at source (R216 F1): a referenced blob
        # missing from the snapshot would silently drop from the export.
        _missing_live = _keep_blobs_all - set(_snap_blobs)
        if _missing_live:
            raise WisdomError(
                STORAGE,
                f"live blob refs missing from source: "
                f"{sorted(_missing_live)}")
        # Dest preflight (R94 F1): dir/digest refusals BEFORE log write so
        # a refused re-export never destroys the prior good artifact.
        _keep_blobs_pf = _keep_blobs_all
        _planned_blobs = [n for n in sorted(_snap_blobs)
                          if not (n in _ref_all and n not in _keep_blobs_pf)]
        _clear_dest_dir(out / "blobs")
        _dest_blobs_pf = out / "blobs" / "sha256"
        _clear_dest_dir(_dest_blobs_pf)
        _clear_dest_file(out / "log.jsonl")
        _clear_dest_file(out / "manifest.json")
        _blob_src_pf = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
        for _name in _planned_blobs:
            _clear_dest_file(_dest_blobs_pf / _name)
            _sb = _read_regular_bytes(_blob_src_pf / _name)
            if hashlib.sha256(_sb).hexdigest() != _name:
                raise WisdomError(
                    STORAGE, f"source blob {_name} content digest mismatch")
        if _dest_blobs_pf.is_dir():
            try:
                _pf_entries = list(_dest_blobs_pf.iterdir())
            except (OSError, MemoryError) as err:
                raise WisdomError(
                    STORAGE, f"dest blobs unreadable: {err}") from err
            for _entry in _pf_entries:
                try:
                    _entry_is_dir = _entry.is_dir()
                except (OSError, MemoryError) as _err:
                    raise WisdomError(
                        STORAGE, f"dest entry stat failed: {_err}") from _err
                if _entry.name not in _planned_blobs \
                        and _entry_is_dir and not _entry.is_symlink():
                    raise WisdomError(
                        STORAGE,
                        f"stale blob dest is a directory: {_entry}")
        # Purge stale dest blobs (reused --out dir): erased/absent source
        # blobs must not survive a successful re-export (R91 F2).
        # Intermediate components cleared first (R92 F1/F2): a planted
        # out/blobs symlink must not redirect the purge outside dest.
        _clear_dest_dir(out / "blobs")
        _dest_blobs = out / "blobs" / "sha256"
        _clear_dest_dir(_dest_blobs)
        if _dest_blobs.is_symlink():
            try:
                _dest_blobs.unlink()
                _dest_blobs.mkdir(parents=True, exist_ok=True)
            except (OSError, MemoryError) as _err:
                raise WisdomError(
                    STORAGE, f"dest blobs reset failed: {_err}") from _err
        elif _dest_blobs.is_dir():
            try:
                _purge_entries = list(_dest_blobs.iterdir())
            except (OSError, MemoryError) as err:
                raise WisdomError(
                    STORAGE, f"dest blobs unreadable: {err}") from err
            for _entry in _purge_entries:
                if _entry.name not in _planned_blobs:
                    try:
                        _entry_is_dir2 = _entry.is_dir()
                    except (OSError, MemoryError) as _err:
                        raise WisdomError(
                            STORAGE, f"dest entry stat failed: {_err}") from _err
                    if _entry_is_dir2 and not _entry.is_symlink():
                        raise WisdomError(
                            STORAGE,
                            f"stale blob dest is a directory: {_entry}")
                    try:
                        _entry.unlink()
                    except (OSError, MemoryError) as _err:
                        raise WisdomError(
                            STORAGE, f"stale blob purge failed: {_err}") from _err
        _log_dest = out / "log.jsonl"
        _clear_dest_file(_log_dest)
        try:
            _log_dest.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"export log write failed: {_err}") from _err
        _keep_blobs = _keep_blobs_all
        blobs = []
        blob_src = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
        if blob_src.exists():
            dest = out / "blobs" / "sha256"
            _clear_dest_dir(out / "blobs")
            _clear_dest_dir(dest)
            try:
                dest.mkdir(parents=True, exist_ok=True)
            except (OSError, MemoryError) as _err:
                raise WisdomError(
                    STORAGE, f"export dest mkdir failed: {_err}") from _err
            for name in sorted(_snap_blobs):
                if name in _ref_all and name not in _keep_blobs:
                    continue  # referenced only by erased datoms: stays out (11.3)
                _bdest = dest / name
                _clear_dest_file(_bdest)
                _src_bytes = _read_regular_bytes(blob_src / name)
                if hashlib.sha256(_src_bytes).hexdigest() != name:
                    raise WisdomError(
                        STORAGE, f"source blob {name} content digest mismatch")
                try:
                    _bdest.write_bytes(_src_bytes)
                except (OSError, MemoryError) as _err:
                    raise WisdomError(
                        STORAGE, f"export blob write failed: {_err}") from _err
                blobs.append(name)
        _mdest = out / "manifest.json"
        _clear_dest_file(_mdest)
        try:
            _mdest.write_text(json.dumps({
                "project_id": _project_id(log),
                "log_head": _last_digest,
                "tx_count": len(lines),
                "schema_versions": ["1"],
                "tokenizer": "approx:chars/4",
                "blobs": blobs, "legal_holds": _holds,
            }, indent=2) + "\n", encoding="utf-8")
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"manifest write failed: {_err}") from _err
        return {"status": "ok", "txs": len(lines), "out": str(out)}


    finally:
        log.release_lease(_lease)


def verify_export(out_dir):
    """Offline verification: chain, digests, manifest, schema, blobs."""
    out = _out_path(out_dir)
    path = out / "log.jsonl"
    manifest_path = out / "manifest.json"
    try:
        _log_exists = path.exists()
        _man_exists = manifest_path.exists()
    except (OSError, MemoryError) as err:
        return {"ok": False, "bad_tx": None,
                "reason": f"export unreadable: {err}", "txs": 0}
    if not _log_exists:
        return {"ok": False, "bad_tx": None, "reason": "log.jsonl missing", "txs": 0}
    if not _man_exists:
        return {"ok": False, "bad_tx": None, "reason": "manifest.json missing", "txs": 0}
    try:
        manifest = _loads_strict(_read_regular_bytes(manifest_path).decode("utf-8"))
    except Exception as err:
        return {"ok": False, "bad_tx": None, "reason": f"manifest unreadable: {err}", "txs": 0}
    if not isinstance(manifest, dict):
        return {"ok": False, "bad_tx": None, "reason": "manifest is not an object", "txs": 0}
    if not isinstance(manifest.get("project_id"), str) or not manifest["project_id"]:
        return {"ok": False, "bad_tx": None, "reason": "manifest missing project_id", "txs": 0}
    if _secret_shape_hit(manifest["project_id"]):
        return {"ok": False, "bad_tx": None, "reason": "secret-shaped project_id", "txs": 0}
    if set(manifest) - {"project_id", "log_head", "tx_count",
                        "schema_versions", "tokenizer", "blobs",
                        "legal_holds"}:
        return {"ok": False, "bad_tx": None,
                "reason": "manifest has unknown keys", "txs": 0}
    try:
        manifest["project_id"].encode("utf-8")
    except UnicodeEncodeError:
        return {"ok": False, "bad_tx": None,
                "reason": "manifest project_id is not UTF-8 encodable",
                "txs": 0}
    if any(k not in manifest for k in ("project_id", "log_head", "tx_count",
                                        "schema_versions", "tokenizer",
                                        "blobs", "legal_holds")):
        return {"ok": False, "bad_tx": None,
                "reason": "manifest missing required field", "txs": 0}
    _sv = manifest.get("schema_versions")
    if not isinstance(_sv, list) or not _sv or "1" not in _sv \
            or not all(isinstance(x, str) and x for x in _sv) \
            or _secret_shape_hit(_sv):
        return {"ok": False, "bad_tx": None,
                "reason": "manifest schema_versions malformed", "txs": 0}
    _tok = manifest.get("tokenizer")
    if not isinstance(_tok, str) or not _tok or _secret_shape_hit(_tok):
        return {"ok": False, "bad_tx": None,
                "reason": "manifest tokenizer malformed", "txs": 0}
    try:
        _tok.encode("utf-8")
        for _x in _sv:
            _x.encode("utf-8")
    except UnicodeEncodeError:
        return {"ok": False, "bad_tx": None,
                "reason": "manifest field is not UTF-8 encodable", "txs": 0}
    _lh = manifest.get("legal_holds")
    if not isinstance(_lh, list) \
            or not all(isinstance(x, str) for x in _lh):
        return {"ok": False, "bad_tx": None, "reason": "manifest legal_holds malformed", "txs": 0}
    try:
        _log_text = _read_regular_bytes(path).decode("utf-8")
    except (OSError, UnicodeDecodeError, WisdomError) as err:
        return {"ok": False, "bad_tx": None, "reason": f"log unreadable: {err}", "txs": 0}
    lines = [ln for ln in _log_text.splitlines() if ln.strip()]
    _tc = manifest.get("tx_count")
    if not isinstance(_tc, int) or isinstance(_tc, bool) or _tc < 0:
        return {"ok": False, "bad_tx": None, "reason": "manifest tx_count malformed", "txs": len(lines)}
    if _tc != len(lines):
        return {"ok": False, "bad_tx": None, "reason": "manifest tx_count mismatch", "txs": len(lines)}
    _redact_refs = set()
    for _raw in lines:
        try:
            _obj = _loads_strict(_raw)
        except Exception:
            continue
        if not isinstance(_obj, dict):
            continue
        for _d in _obj.get("datoms", []) if isinstance(_obj.get("datoms", []), list) else []:
            if not isinstance(_d, dict):
                continue
            if _d.get("op") == "redact" and isinstance(_d.get("v"), dict):
                _oid = _d["v"].get("original_id")
                if isinstance(_oid, str) and _oid:
                    _redact_refs.add(_oid)
    _all_ids = set()
    _live_refs = set()
    prev = GENESIS
    for index, raw in enumerate(lines, start=1):
        try:
            line = _loads_strict(raw)
        except Exception as err:
            return {"ok": False, "bad_tx": index, "reason": f"malformed: {err}", "txs": index}
        if not isinstance(line, dict):
            return {"ok": False, "bad_tx": index,
                    "reason": "malformed: line is not an object", "txs": index}
        if not isinstance(line.get("tx_seq"), int) \
                or isinstance(line.get("tx_seq"), bool) \
                or line.get("tx_seq") != index:
            return {"ok": False, "bad_tx": index, "reason": "tx_seq not contiguous", "txs": index}
        if line.get("schema_version") != "1":
            return {"ok": False, "bad_tx": index, "reason": "unknown schema_version", "txs": index}
        if "datoms" not in line:
            return {"ok": False, "bad_tx": index,
                    "reason": "malformed: datoms missing", "txs": index}
        _tt = line.get("tx_time")
        if not isinstance(_tt, str) or _parse_ts(_tt) is None \
                or _secret_shape_hit(_tt):
            return {"ok": False, "bad_tx": index,
                    "reason": "malformed: tx_time", "txs": index}
        if set(line) - {"schema_version", "tx_seq", "tx_time", "prev_tx",
                        "op", "writer", "idempotency_key", "datoms",
                        "tx_digest", "parent_tx"}:
            return {"ok": False, "bad_tx": index,
                    "reason": "envelope has unknown keys", "txs": index}
        if any(k not in line for k in ("schema_version", "tx_seq", "tx_time",
                                       "prev_tx", "op", "writer", "datoms",
                                       "tx_digest", "idempotency_key")):
            return {"ok": False, "bad_tx": index,
                    "reason": "envelope missing required field", "txs": index}
        _writer = line.get("writer")
        if not isinstance(_writer, dict) \
                or set(_writer) - {"session_id", "lease_token"} \
                or not isinstance(_writer.get("session_id"), str) \
                or not _writer["session_id"] \
                or "lease_token" not in _writer \
                or (_writer["lease_token"] is not None
                    and (isinstance(_writer["lease_token"], bool)
                         or not isinstance(_writer["lease_token"], int)
                         or not (1 <= _writer["lease_token"]
                                 <= 9223372036854775807))):
            return {"ok": False, "bad_tx": index,
                    "reason": "envelope writer malformed", "txs": index}
        try:
            _writer["session_id"].encode("utf-8")
        except UnicodeEncodeError:
            return {"ok": False, "bad_tx": index,
                    "reason": "envelope writer malformed", "txs": index}
        if line.get("op") not in ("checkpoint", "commit", "endorse",
                                  "forget", "import", "ttl_tick"):
            return {"ok": False, "bad_tx": index,
                    "reason": "envelope op malformed", "txs": index}
        _idem = line.get("idempotency_key")
        if _idem is not None and (not isinstance(_idem, str) or not _idem):
            return {"ok": False, "bad_tx": index,
                    "reason": "envelope idempotency_key malformed",
                    "txs": index}
        _ptx = line.get("parent_tx")
        if "parent_tx" in line:
            _ptx_bad = not isinstance(_ptx, dict) \
                or set(_ptx) != {"project_id", "tx_seq", "tx_digest",
                                  "tx_time"} \
                or _secret_shape_hit(_ptx)
            if not _ptx_bad:
                if not isinstance(_ptx["project_id"], str) \
                        or not _ptx["project_id"]:
                    _ptx_bad = True
                elif isinstance(_ptx["tx_seq"], bool) \
                        or not isinstance(_ptx["tx_seq"], int) \
                        or _ptx["tx_seq"] < 1:
                    _ptx_bad = True
                elif not isinstance(_ptx["tx_digest"], str) \
                        or not _ptx["tx_digest"]:
                    _ptx_bad = True
                elif not isinstance(_ptx["tx_time"], str) \
                        or _parse_ts(_ptx["tx_time"]) is None:
                    _ptx_bad = True
                else:
                    try:
                        canonical_bytes(_ptx)
                    except (ValueError, TypeError, OverflowError,
                            RecursionError, MemoryError):
                        _ptx_bad = True
            if _ptx_bad:
                return {"ok": False, "bad_tx": index,
                        "reason": "envelope parent_tx malformed",
                        "txs": index}
        if _secret_shape_hit(line.get("op")) \
                or _secret_shape_hit(_writer) \
                or _secret_shape_hit(line.get("idempotency_key")):
            return {"ok": False, "bad_tx": index,
                    "reason": "secret-shaped tx envelope field", "txs": index}
        if line.get("prev_tx") != prev:
            return {"ok": False, "bad_tx": index, "reason": "prev_tx mismatch", "txs": index}
        ids = []
        if not isinstance(line.get("datoms", []), list):
            return {"ok": False, "bad_tx": index,
                    "reason": "malformed: datoms is not a list", "txs": index}
        for d in line.get("datoms", []):
            problem = _validate_datom(d, _redact_refs)
            if problem:
                return {"ok": False, "bad_tx": index, "reason": problem, "txs": index}
            _scrubbed = (_is_scrubbed_original(d)
                         and d["v"].get("original_id") == d.get("id")
                         and d.get("id") in _redact_refs)
            try:
                recomputed = d.get("id") if _scrubbed else datom_id(d)
            except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
                return {"ok": False, "bad_tx": index,
                        "reason": f"uncomputable datom id: {err}", "txs": index}
            if not _scrubbed and d.get("id") != recomputed:
                return {"ok": False, "bad_tx": index, "reason": "inline datom id mismatch", "txs": index}
            ids.append(recomputed)
            _all_ids.add(recomputed)
            # Live blob refs (R216 F1): mirror export keep semantics —
            # scrubbed originals walk only their marker v, redact/retract
            # tombstones contribute nothing, live datoms walk whole content.
            if _scrubbed:
                _roots = [d.get("v")]
            elif d.get("op") in ("redact", "retract"):
                _roots = []
            else:
                _roots = [d]
            _wstack = list(_roots)
            while _wstack:
                _wo = _wstack.pop()
                if isinstance(_wo, str):
                    _wm = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", _wo)
                    if _wm:
                        _live_refs.add(_wm.group(1))
                    elif re.fullmatch(r"[0-9a-f]{64}", _wo):
                        _live_refs.add(_wo)
                elif isinstance(_wo, dict):
                    _wstack.extend(_wo.keys())
                    _wstack.extend(_wo.values())
                elif isinstance(_wo, list):
                    _wstack.extend(_wo)
        if len(ids) != len(set(ids)):
            return {"ok": False, "bad_tx": index,
                    "reason": "duplicate datom id in tx", "txs": index}
        envelope = {k: v for k, v in line.items() if k != "tx_digest"}
        envelope["datoms"] = ids
        try:
            _digest = tx_digest(envelope)
        except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
            return {"ok": False, "bad_tx": index,
                    "reason": f"uncomputable tx digest: {err}", "txs": index}
        if _digest != line.get("tx_digest"):
            return {"ok": False, "bad_tx": index, "reason": "digest mismatch", "txs": index}
        prev = line["tx_digest"]
    _lh_all = manifest.get("legal_holds") or []
    if any(h not in _all_ids for h in _lh_all):
        return {"ok": False, "bad_tx": None,
                "reason": "legal_holds references unknown datom", "txs": len(lines)}
    if manifest.get("log_head") != prev:
        return {"ok": False, "bad_tx": None, "reason": "manifest log_head mismatch", "txs": len(lines)}
    try:
        on_disk = _blob_names(out)
    except (OSError, WisdomError, MemoryError) as err:
        return {"ok": False, "bad_tx": None,
                "reason": f"blobs unreadable: {err}", "txs": len(lines)}
    _blobs = manifest.get("blobs", [])
    if not isinstance(_blobs, list) or not all(isinstance(x, str) for x in _blobs):
        return {"ok": False, "bad_tx": None, "reason": "manifest blobs malformed", "txs": len(lines)}
    if sorted(_blobs) != on_disk:
        return {"ok": False, "bad_tx": None, "reason": "blob list mismatch", "txs": len(lines)}
    if not _live_refs <= set(_blobs):
        return {"ok": False, "bad_tx": None,
                "reason": "live blob refs missing from manifest",
                "txs": len(lines)}
    for name in on_disk:
        try:
            actual = hashlib.sha256(
                _read_regular_bytes(out / "blobs" / "sha256" / name)).hexdigest()
        except (OSError, WisdomError) as err:
            return {"ok": False, "bad_tx": None,
                    "reason": f"blobs unreadable: {err}", "txs": len(lines)}
        if actual != name:
            return {"ok": False, "bad_tx": None, "reason": f"blob {name} hash mismatch", "txs": len(lines)}
    return {"ok": True, "bad_tx": None, "txs": len(lines), "head": prev}


def import_export(log, out_dir, *, role, principal, session, now=None):
    """Owner-only import (D11). Validate everything, then append atomically per tx."""
    if role != "owner":
        raise WisdomError(UNAUTHORIZED, "import requires the owner role")
    if not isinstance(principal, str) or not principal \
            or not isinstance(session, str) or not session:
        raise WisdomError(INVALID_REQUEST,
                          "principal and session must be non-empty strings")
    try:
        principal.encode("utf-8")
        session.encode("utf-8")
    except UnicodeEncodeError as err:
        raise WisdomError(INVALID_REQUEST,
                          "principal and session must be UTF-8 encodable") from err
    if _secret_shape_hit(principal) or _secret_shape_hit(session):
        raise WisdomError(INVALID_REQUEST,
                          "principal/session must not be secret-shaped")
    now = normalize_now(now)
    verdict = verify_export(out_dir)
    if not verdict["ok"]:
        raise WisdomError(INVALID_REQUEST, f"export failed verification ({verdict['reason']})")
    out = Path(out_dir)
    manifest = _loads_strict(_read_regular_bytes(out / "manifest.json").decode("utf-8"))
    now = now or utc_now()

    # Up-front validation of every datom before anything is appended, so a
    # malformed export leaves the destination untouched. Appends are per-tx
    # atomic: a mid-loop failure can leave earlier txs imported, but the
    # destination is bound to the manifest project only on full success.
    _log_text = _read_regular_bytes(out / "log.jsonl").decode("utf-8")
    _redact_refs = set()
    for _raw in _log_text.splitlines():
        try:
            _obj = _loads_strict(_raw)
        except Exception:
            continue
        if not isinstance(_obj, dict):
            continue
        for _d in _obj.get("datoms", []) \
                if isinstance(_obj.get("datoms", []), list) else []:
            if isinstance(_d, dict) and _d.get("op") == "redact" \
                    and isinstance(_d.get("v"), dict):
                _oid = _d["v"].get("original_id")
                if isinstance(_oid, str) and _oid:
                    _redact_refs.add(_oid)
    parsed = []
    for raw in _log_text.splitlines():
        if not raw.strip():
            continue
        line = _loads_strict(raw)
        _raw_datoms = line["datoms"]
        for d in _raw_datoms:
            problem = _validate_datom(d, _redact_refs)
            if problem:
                raise WisdomError(INVALID_REQUEST, f"invalid datom in export: {problem}")
        # Scrubbed originals are not live asserts: skip (their redact
        # tombstone still imports and is what purge logic keys on).
        datoms = [{k: v for k, v in d.items() if k != "id"}
                  for d in _raw_datoms
                  if not (_is_scrubbed_original(d)
                          and isinstance(d.get("v"), dict)
                          and d["v"].get("original_id") == d.get("id")
                          and d.get("id") in _redact_refs)]
        parsed.append((line, datoms, len(_raw_datoms)))

    # One log binds one project (C-905): refuse mismatch up front; bind
    # only after all appends succeed, so a failed import never binds.
    manifest_project = manifest.get("project_id")
    bound = log.get_meta("project_id")
    if bound is not None and manifest_project and bound != manifest_project:
        raise WisdomError(PROJECT_NOT_FOUND,
                          f"project {_safe_repr(manifest_project)} is not bound to this log")

    # Dest preflight (R93 F1): blobs component damage is knowable before
    # any append — refuse before mutating/binding.
    _wdir_imp = Path(log.project_dir) / ".wisdom"
    try:
        import stat as _stat_imp

        if not _stat_imp.S_ISDIR(_wdir_imp.lstat().st_mode):
            raise WisdomError(STORAGE, "refusing non-directory .wisdom")
    except FileNotFoundError as _err:
        raise WisdomError(
            STORAGE, "store directory missing") from _err
    except (OSError, MemoryError) as _err:
        raise WisdomError(
            STORAGE, f"store directory stat failed: {_err}") from _err
    _dest_blobs = Path(log.project_dir) / ".wisdom" / "blobs"
    import stat as _stat_ic

    for _comp in (_dest_blobs, _dest_blobs / "sha256"):
        try:
            _cmode_ic = _comp.lstat().st_mode
        except FileNotFoundError:
            continue
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"import dest stat failed: {_err}") from _err
        if not _stat_ic.S_ISLNK(_cmode_ic) \
                and not _stat_ic.S_ISDIR(_cmode_ic):
            raise WisdomError(
                STORAGE, "import dest blobs path is not a directory")
    # Per-blob dest preflight (R94 F2): directory planted at a blob dest
    # refuses before any append/bind (manifest list is verify-pinned).
    import stat as _stat_pf

    for _bname in (manifest.get("blobs") or []):
        if not isinstance(_bname, str):
            continue
        _bp = _dest_blobs / "sha256" / _bname
        try:
            _bmode = _bp.lstat().st_mode
        except FileNotFoundError:
            continue
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"import dest blob stat failed: {_err}") from _err
        if _stat_pf.S_ISDIR(_bmode):
            raise WisdomError(
                STORAGE, f"import dest blob is a directory: {_bname}")
    _lease = log.acquire_lease(f"import:{session}", ttl_seconds=30)
    imported = skipped = 0
    try:
        for line, datoms, _raw_n in parsed:
            if not datoms:
                continue
            _lease = log.renew_lease(_lease, ttl_seconds=30)
            result = log.append(
                op=line.get("op", "import"), lease_token=_lease,
                writer_session_id=session,
                datoms=datoms,
                now=now,
                parent_tx={
                    "project_id": manifest.get("project_id", "project:local"),
                    "tx_seq": line.get("tx_seq"),
                    "tx_digest": line.get("tx_digest"),
                    "tx_time": line.get("tx_time"),
                },
                mark_imported=True,
            )
            new_ids = result.get("datom_ids") or []
            imported += len(new_ids)
            skipped += _raw_n - len(new_ids)
    except WisdomError:
        raise
    except Exception as err:
        raise WisdomError(INVALID_REQUEST, f"import failed: {err}") from err
    finally:
        log.release_lease(_lease)

    if bound is None and manifest_project:
        log.set_meta("project_id", manifest_project)
    _holds_dropped = []
    for _hid in manifest.get("legal_holds") or []:
        if log.conn.execute("SELECT 1 FROM datom WHERE id = ?", (_hid,)).fetchone():
            log.conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, '1')"
                " ON CONFLICT(key) DO NOTHING", (f"legal_hold:{_hid}",))
        else:
            _holds_dropped.append(_hid)
    log.conn.commit()

    # Copy verified blobs into the destination.
    blob_src = out / "blobs" / "sha256"
    if blob_src.exists():
        dest = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
        _blobs_root = dest.parent
        _clear_dest_dir(_blobs_root)
        _clear_dest_dir(dest)
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"import dest mkdir failed: {_err}") from _err
        try:
            _import_blob_names = _blob_names(out)
        except WisdomError:
            raise
        except (OSError, MemoryError) as _err:
            raise WisdomError(
                STORAGE, f"blob inventory failed: {_err}") from _err
        for name in _import_blob_names:
            _bdest2 = dest / name
            _clear_dest_file(_bdest2)
            try:
                shutil.copy2(blob_src / name, _bdest2)
            except (OSError, MemoryError) as _err:
                raise WisdomError(
                    STORAGE, f"blob copy failed: {_err}") from _err

    from .ops import effective_trusts, imported_ids

    eff = effective_trusts(log)
    awaiting_ids = []
    for did in imported_ids(log):
        _rrow = log.conn.execute("SELECT CAST(trust AS BLOB) FROM datom WHERE id = ?", (did,)).fetchone()
        if _rrow is None:
            # Defense-in-depth (R76 F3): effective_trusts above already
            # STORAGEs on any imported-id/datom mismatch single-threaded;
            # retained so this receipt loop never raw-crashes on removal.
            raise WisdomError(
                STORAGE, "imported datom row missing")
        (recorded,) = _rrow
        if isinstance(recorded, (bytes, bytearray)):
            try:
                recorded = bytes(recorded).decode("utf-8")
            except UnicodeDecodeError as err:
                raise WisdomError(
                    STORAGE, f"corrupt trust: {err}") from err
        if trust_rank(eff.get(did, recorded)) < trust_rank(recorded):
            awaiting_ids.append(did)
    return {
        "status": "ok",
        "imported": imported,
        "skipped": skipped,
        "awaiting_endorsement": len(awaiting_ids),
        "holds_dropped": _holds_dropped,
        "awaiting_ids": awaiting_ids,
        "endorse_hint": ("wisdom endorse --project <dir> --role owner "
                         "--principal <you> --datom <id...>") if awaiting_ids else None,
        "log_head": log.head(),
    }
