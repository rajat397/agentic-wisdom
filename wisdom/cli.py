"""Command-line contract: one JSON request on stdin, one JSON document out."""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

from .canonical import canonical_bytes
from .errors import EXIT_CODES, INVALID_REQUEST, STORAGE, WisdomError
from .ops import checkpoint, commit, endorse, forget, handoff, recall
from .txlog import TxLog

_EXIT_CODES = EXIT_CODES


def _parser():
    parser = argparse.ArgumentParser(prog="wisdom")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create the project log")
    init.add_argument("--project", required=True)
    for name in ("checkpoint", "recall", "commit", "handoff", "forget"):
        op = sub.add_parser(name)
        op.add_argument("--project", required=True)
        op.add_argument("--session")
        op.add_argument("--json", action="store_true")
    me = sub.add_parser("measure", help="aggregate dogfood evidence from the log")
    me.add_argument("--project", required=True)
    me.add_argument("--since", default=None)
    bn = sub.add_parser("bench", help="run a wisdom-bench scenario")
    bn.add_argument("--project", required=True)
    bn.add_argument("--scenario", required=True)
    hk = sub.add_parser("hook", help="harness lifecycle hook entry (stdin JSON)")
    hk.add_argument("harness")
    hk.add_argument("event")
    ex = sub.add_parser("export", help="export the log to a directory")
    ex.add_argument("--project", required=True)
    ex.add_argument("--out", required=True)
    im = sub.add_parser("import", help="import an export (owner only)")
    im.add_argument("--project", required=True)
    im.add_argument("--from", dest="src", required=True)
    im.add_argument("--role", default="user")
    im.add_argument("--principal", default="user:unknown")
    im.add_argument("--session", default="session:cli")
    vf = sub.add_parser("verify", help="verify an export directory offline")
    vf.add_argument("path")
    en = sub.add_parser("endorse", help="owner endorsement of imported datoms")
    en.add_argument("--project", required=True)
    en.add_argument("--session", default="session:cli")
    en.add_argument("--principal", default="user:unknown")
    en.add_argument("--role", default="user")
    en.add_argument("--datom", action="append", required=True)
    en.add_argument("--class", dest="cls", default=None)
    en.add_argument("--json", action="store_true")
    ing = sub.add_parser("ingest", help="read a harness transcript into the log")
    ing.add_argument("--project", required=True)
    ing.add_argument("--db", default="~/.local/share/opencode/opencode.db")
    ing.add_argument("--limit", type=int, default=None)
    ing.add_argument("--source-project", default=None, help="project whose sessions to read (default: --project)")
    sv = sub.add_parser("serve", help="MCP stdio server (spec 14.2)")
    sv.add_argument("--mcp", required=True, choices=["stdio"])
    sv.add_argument("--project", required=True)
    rb = sub.add_parser("rebuild", help="rebuild derived views from the log")
    rb.add_argument("--project", required=True)
    pf = sub.add_parser("profile", help="install/remove a harness profile")
    pf_sub = pf.add_subparsers(dest="profile_action", required=True)
    for _act in ("install", "remove"):
        _pp = pf_sub.add_parser(_act)
        _pp.add_argument("name")
        _pp.add_argument("--project", required=True)
    ro = sub.add_parser("record-outcome", help="link delivered datoms to a decision outcome")
    ro.add_argument("--project", required=True)
    ro.add_argument("--session", required=True)
    ro.add_argument("--datom", action="append", required=True)
    ro.add_argument("--decision", required=True)
    ro.add_argument("--outcome", required=True, choices=["changed", "unchanged"])
    rex = sub.add_parser("record-exposure", help="mark delivered datoms exposed (admin)")
    rex.add_argument("--project", required=True)
    rex.add_argument("--session", required=True)
    rex.add_argument("--datom", action="append", required=True)
    ad = sub.add_parser("adapter", help="install harness adapters")
    ad_sub = ad.add_subparsers(dest="adapter_action", required=True)
    _ai = ad_sub.add_parser("install")
    _ai.add_argument("harness")
    _ai.add_argument("--dest", default=None)
    _ai.add_argument("--force", action="store_true")
    _ar = ad_sub.add_parser("remove")
    _ar.add_argument("harness")
    _ar.add_argument("--dest", default=None)
    _ar.add_argument("--force", action="store_true")
    cf = sub.add_parser("conformance", help="conformance registry runner (WP13)")
    cf_sub = cf.add_subparsers(dest="conformance_action", required=True)
    cf_sub.add_parser("list")
    _cv = cf_sub.add_parser("verify")
    _cv.add_argument("--root", default=".")
    return parser


def _adapter_source():
    """Plugin source: in-package copy first (wheel), repo checkout second."""
    pkg_dir = Path(__file__).parent
    for cand in (pkg_dir / "adapters" / "wisdom-opencode.ts",
                 pkg_dir.parent / "adapters" / "opencode" / "wisdom-opencode.ts"):
        try:
            _cand_exists = cand.exists()
        except OSError as err:
            raise WisdomError(
                STORAGE, f"adapter source stat failed: {err}") from err
        if _cand_exists:
            return cand
    raise WisdomError(STORAGE, f"adapter source missing: {pkg_dir / 'adapters'}")


def _expanduser_or_storage(_p):
    try:
        return os.path.expanduser(_p)
    except RuntimeError as err:
        raise WisdomError(STORAGE, f"db path expand failed: {err}") from err


def _adapter_dest(args):
    if args.dest is not None:
        if not args.dest or "\x00" in str(args.dest):
            raise WisdomError(
                INVALID_REQUEST, "--dest must be a non-empty path without NUL")
        try:
            str(args.dest).encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(
                INVALID_REQUEST, "--dest must be UTF-8 encodable") from err
        return Path(args.dest)
    try:
        _home = Path.home()
    except RuntimeError as err:
        raise WisdomError(STORAGE, f"home unavailable: {err}") from err
    return _home / ".config" / "opencode" / "plugins" / "wisdom-opencode.ts"


def _request(args):
    try:
        raw = sys.stdin.read()
    except (UnicodeDecodeError, MemoryError) as err:
        raise WisdomError(
            INVALID_REQUEST, f"request is not UTF-8 JSON: {err}") from err
    try:
        from .canonical import reject_nonfinite_constant, strict_float

        req = json.loads(raw, parse_constant=reject_nonfinite_constant,
                         parse_float=strict_float) if raw.strip() else {}
    except (ValueError, RecursionError, MemoryError) as err:
        raise WisdomError(INVALID_REQUEST, f"request is not JSON: {err}") from err
    if not isinstance(req, dict):
        raise WisdomError(INVALID_REQUEST, "request must be a JSON object")
    if getattr(args, "session", None):
        req["session_id"] = args.session
    return req


def _out(document):
    # ensure_ascii=True: surrogate-bearing echoes (e.g. denied targets)
    # escape as \udXXX instead of crashing print (R24 F1).
    # BrokenPipe: dup devnull over stdout and return silently so a
    # completed op does not traceback through a closed pipe (R85 F5).
    try:
        print(json.dumps(document, ensure_ascii=True))
        sys.stdout.flush()
    except OSError:
        try:
            _fd = os.open(os.devnull, os.O_WRONLY)
            os.dup2(_fd, sys.stdout.fileno())
        except OSError:
            pass


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        # WISDOM_NOW is validated only for commands that consume it (R4 F7):
        # hook/serve/init/etc. ignore the env entirely (hook stays fail-open).
        pinned_now = os.environ.get("WISDOM_NOW") or None
        if pinned_now and args.command in (
                "checkpoint", "recall", "commit", "handoff", "forget",
                "endorse", "import", "bench", "ingest",
                "record-outcome", "record-exposure"):
            import datetime as _dt

            try:
                _dt.datetime.fromisoformat(pinned_now.replace("Z", "+00:00"))
            except ValueError:
                raise WisdomError(
                    INVALID_REQUEST,
                    f"WISDOM_NOW is not an ISO timestamp: {pinned_now!r}")
        if args.command == "init":
            log = TxLog.open(args.project)
            log.close()
            _out({"status": "ok", "project": str(args.project)})
            return 0
        if args.command == "conformance":
            from .conformance import registry_document, verify_registry

            if args.conformance_action == "list":
                _out({"status": "ok", **registry_document()})
                return 0
            ok, problems = verify_registry(Path(args.root))
            _out({"status": "ok" if ok else "error", "problems": problems})
            return 0 if ok else 1
        if args.command == "bench":
            from .bench import run_scenario

            try:
                import stat as _stat
                if not _stat.S_ISREG(Path(args.scenario).lstat().st_mode):
                    raise OSError("non-regular scenario file")
                if str(args.scenario).lower().endswith(".jsonl"):
                    from .bench.metrics import load_scenario_jsonl

                    scenario = load_scenario_jsonl(args.scenario)
                else:
                    from .bench.metrics import _reject_constant, _strict_float

                    scenario = json.loads(
                        open(args.scenario, encoding="utf-8").read(),
                        parse_constant=_reject_constant,
                        parse_float=_strict_float)
            except OSError as err:
                raise WisdomError(STORAGE, f"cannot read scenario: {err}")
            except (ValueError, TypeError, AttributeError, RecursionError,
                    MemoryError) as err:
                raise WisdomError(INVALID_REQUEST,
                                  f"malformed scenario: {err}")
            try:
                _bench_result = run_scenario(
                    scenario, args.project, now=pinned_now)
            except (ValueError, MemoryError) as err:
                # Bench corrupt-data family -> typed CLI error (R77 F2)
                raise WisdomError(
                    STORAGE, f"corrupt bench data: {err}") from err
            _out({"status": "ok", **_bench_result})
            return 0
        if args.command == "verify":
            from .portability import verify_export

            report = verify_export(args.path)
            _out({"status": "ok" if report["ok"] else "error", **report})
            return 0 if report["ok"] else 2
        if args.command == "hook":
            from .hook import main as hook_main

            return hook_main(args.harness, args.event)
        if args.command == "serve":
            from .mcp_server import serve_stdio

            return serve_stdio(args.project)
        if args.command == "profile":
            from .profiles import install_profile, remove_profile

            if args.profile_action == "install":
                dest = install_profile(args.project, args.name)
                _out({"status": "ok", "profile": args.name, "path": str(dest)})
            else:
                removed = remove_profile(args.project, args.name)
                _out({"status": "ok", "profile": args.name, "removed": removed})
            return 0
        if args.command == "adapter":
            import shutil as _shutil

            if args.harness != "opencode":
                raise WisdomError(INVALID_REQUEST,
                                  f"no adapter for harness {args.harness!r}")
            _dest = _adapter_dest(args)
            # Idempotent remove: nothing installed -> ok without needing the
            # plugin source (which a damaged install may not have).
            _dest_absent = False
            if args.adapter_action == "remove":
                try:
                    _dest.lstat()
                except FileNotFoundError:
                    _dest_absent = True
                except ValueError as err:
                    raise WisdomError(
                        INVALID_REQUEST, f"adapter dest invalid: {err}") from err
                except OSError as err:
                    raise WisdomError(
                        STORAGE, f"adapter dest stat failed: {err}") from err
            if _dest_absent:
                _out({"status": "ok", "harness": "opencode",
                      "dest": str(_dest), "removed": False})
                return 0
            try:
                if args.adapter_action == "install":
                    # Dest-policy guards precede source load (R180 F1,
                    # mirroring the remove branch ordering).
                    if _dest.is_symlink() and not args.force:
                        raise WisdomError(INVALID_REQUEST,
                                          "refusing to overwrite a symlink dest (pass --force)")
                    if (_dest.exists() and not _dest.is_symlink()
                            and not _dest.is_file() and not args.force):
                        raise WisdomError(INVALID_REQUEST,
                                          "refusing non-regular dest (pass --force)")
                    _src = _adapter_source()
                    if (_dest.exists() and not _dest.is_symlink() and not args.force
                            and _dest.read_bytes() != _src.read_bytes()):
                        raise WisdomError(INVALID_REQUEST,
                                          "refusing to overwrite differing file (pass --force)")
                    if _dest.is_symlink() or (_dest.exists()
                                              and not _dest.is_file()):
                        _dest.unlink()  # --force: replace link/FIFO itself, never its target
                    _dest.parent.mkdir(parents=True, exist_ok=True)
                    _shutil.copy2(_src, _dest)
                    _out({"status": "ok", "harness": "opencode", "dest": str(_dest)})
                else:  # remove: undo install, never touch a differing file or a link target
                    if _dest.is_symlink() and not args.force:
                        raise WisdomError(INVALID_REQUEST,
                                          "refusing to remove a symlink dest (pass --force)")
                    elif (_dest.exists() and not _dest.is_symlink()
                            and not _dest.is_file() and not args.force):
                        raise WisdomError(INVALID_REQUEST,
                                          "refusing to remove non-regular dest (pass --force)")
                    elif (not args.force
                            and _dest.read_bytes()
                            != _adapter_source().read_bytes()):
                        raise WisdomError(INVALID_REQUEST,
                                          "refusing to remove differing file (pass --force)")
                    else:
                        _dest.unlink()
                        _out({"status": "ok", "harness": "opencode",
                              "dest": str(_dest), "removed": True})
            except ValueError as err:
                raise WisdomError(
                    INVALID_REQUEST, f"adapter dest invalid: {err}") from err
            except MemoryError as err:
                raise WisdomError(
                    STORAGE, f"adapter {args.adapter_action} failed: {err}") from err
            except OSError as err:
                raise WisdomError(STORAGE, f"adapter {args.adapter_action} failed: {err}") from err
            return 0
        log = TxLog.open(args.project)
        if args.command == "export":
            from .portability import export_log

            _out(export_log(log, args.out))
            return 0
        if args.command == "import":
            from .portability import import_export

            _out(import_export(log, args.src, role=args.role,
                                 principal=args.principal, session=args.session,
                                 now=pinned_now))
            return 0
        if args.command == "endorse":
            bound = log.get_meta("project_id") or f"project:{Path(args.project).name or 'local'}"
            try:
                for _v in list(args.datom or []) + \
                        ([args.cls] if args.cls is not None else []):
                    str(_v).encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "endorse arguments must be UTF-8 encodable") from err
            req = {"protocol_version": "0.1", "targets": args.datom, "role": args.role,
                   "principal": args.principal, "session_id": args.session,
                   "harness": {"id": "cli", "version": "0.1"},
                   "idempotency_key": "endorse:" + hashlib.sha256(
                       canonical_bytes({"t": args.datom, "c": args.cls})).hexdigest()[:24],
                   "project_id": bound}
            if args.cls is not None:
                req["class"] = args.cls
            _out(endorse(log, req, now=pinned_now))
            return 0
        if args.command == "measure":
            from .measure import measure as measure_fn

            _out({"status": "ok", **measure_fn(log, since=args.since)})
            return 0
        if args.command == "record-exposure":
            from .ops import record_exposure

            _out({"status": "ok", **record_exposure(
                log, args.session, args.datom)})
            return 0
        if args.command == "record-outcome":
            from .ops import record_outcome

            _out({"status": "ok", **record_outcome(
                log, args.session, args.datom, args.decision, args.outcome)})
            return 0
        if args.command == "rebuild":
            _lease_rb = log.acquire_lease("rebuild", ttl_seconds=30)
            try:
                log.rebuild_views(lease_token=_lease_rb)
            finally:
                log.release_lease(_lease_rb)
            _vh = log.conn.execute(
                "SELECT CAST(built_from_head AS BLOB) FROM view_head WHERE view='fts'"
            ).fetchone()
            _vh_val = _vh[0] if _vh else "GENESIS"
            if isinstance(_vh_val, (bytes, bytearray)):
                try:
                    _vh_val = bytes(_vh_val).decode("utf-8")
                except UnicodeDecodeError as err:
                    raise WisdomError(
                        STORAGE,
                        f"corrupt built_from_head: {err}") from err
            _out({"status": "ok", "log_head": log.head(),
                    "view_head": _vh_val,
                    "view_digest": log.view_digest()})
            return 0
        if args.command == "ingest":
            from .ingest import ingest

            _out({"status": "ok", **ingest(
                log,
                _expanduser_or_storage(args.db),
                project_dir=args.source_project or args.project,
                limit=args.limit,
                now=pinned_now,
            )})
            return 0
        request = _request(args)
        dispatch = {"checkpoint": checkpoint, "recall": recall, "commit": commit,
                    "handoff": handoff, "forget": forget}
        result = (dispatch[args.command](log, request, now=pinned_now)
                  if pinned_now else dispatch[args.command](log, request))
        _out(result)
        # Receipt status drives the exit code (§14.3: denied=3,
        # partial=5), matching MCP isError for non-ok statuses (R139 F2).
        return {"denied": 3, "partial": 5}.get(
            result.get("status") if isinstance(result, dict) else None, 0)
    except WisdomError as err:
        _out({"status": "error", "error": {
            "code": err.code, "message": err.message,
            "retriable": err.retriable, "details": err.details,
        }})
        return _EXIT_CODES.get(err.code, 2)
    except OSError as err:
        _out({"status": "error", "error": {
            "code": "WISDOM_E_STORAGE", "message": str(err),
            "retriable": True, "details": {},
        }})
        return _EXIT_CODES.get("WISDOM_E_STORAGE", 2)
    except sqlite3.Error as err:
        _out({"status": "error", "error": {
            "code": "WISDOM_E_STORAGE", "message": str(err),
            "retriable": True, "details": {},
        }})
        return _EXIT_CODES.get("WISDOM_E_STORAGE", 2)
