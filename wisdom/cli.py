"""Command-line contract: one JSON request on stdin, one JSON document out."""

import argparse
import json
import os
import sys

from .errors import CURSOR, INVALID_REQUEST, TRUST_ESCALATION, WisdomError
from .ops import checkpoint, commit, endorse, forget, handoff, recall
from .txlog import TxLog

_EXIT_CODES = {
    INVALID_REQUEST: 2,
    TRUST_ESCALATION: 3,
    "WISDOM_E_UNAUTHORIZED": 3,
    "WISDOM_E_TARGET_NOT_FOUND": 2,
    "WISDOM_E_PROMOTION_DENIED": 3,
    "WISDOM_E_NEEDS_CORROBORATION": 3,
    "WISDOM_E_OWNER_REQUIRED": 3,
    "WISDOM_E_SECRET_BLOCKED": 3,
    "WISDOM_E_CONFLICT_UNRESOLVED": 3,
    "WISDOM_E_IDEMPOTENCY_MISMATCH": 2,
    "WISDOM_E_BUDGET_TOO_SMALL": 2,
    CURSOR: 2,
}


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
    return parser


def _request(args):
    raw = sys.stdin.read()
    try:
        req = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as err:
        raise WisdomError(INVALID_REQUEST, f"request is not JSON: {err}") from err
    if not isinstance(req, dict):
        raise WisdomError(INVALID_REQUEST, "request must be a JSON object")
    if getattr(args, "session", None):
        req["session_id"] = args.session
    req.setdefault("project_id", "project:local")
    return req


def _out(document):
    print(json.dumps(document, ensure_ascii=False))


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.command == "init":
            log = TxLog.open(args.project)
            log.close()
            _out({"status": "ok", "project": str(args.project)})
            return 0
        if args.command == "bench":
            from .bench import run_scenario

            scenario = json.loads(open(args.scenario, encoding="utf-8").read())
            _out({"status": "ok", **run_scenario(scenario, args.project)})
            return 0
        if args.command == "verify":
            from .portability import verify_export

            report = verify_export(args.path)
            _out({"status": "ok" if report["ok"] else "error", **report})
            return 0 if report["ok"] else 2
        if args.command == "hook":
            from .hook import main as hook_main

            return hook_main(args.harness, args.event)
        log = TxLog.open(args.project)
        if args.command == "export":
            from .portability import export_log

            _out(export_log(log, args.out))
            return 0
        if args.command == "import":
            from .portability import import_export

            _out(import_export(log, args.src, role=args.role,
                                 principal=args.principal, session=args.session))
            return 0
        if args.command == "endorse":
            req = {"targets": args.datom, "role": args.role,
                   "principal": args.principal, "session_id": args.session,
                   "harness": {"id": "cli", "version": "0.1"},
                   "idempotency_key": f"endorse:{args.datom[0][:16]}:{args.cls}",
                   "project_id": "project:local"}
            if args.cls:
                req["class"] = args.cls
            _out(endorse(log, req))
            return 0
        if args.command == "measure":
            from .measure import measure as measure_fn

            _out({"status": "ok", **measure_fn(log, since=args.since)})
            return 0
        if args.command == "ingest":
            from .ingest import ingest

            _out({"status": "ok", **ingest(
                log,
                os.path.expanduser(args.db),
                project_dir=args.source_project or args.project,
                limit=args.limit,
            )})
            return 0
        request = _request(args)
        dispatch = {"checkpoint": checkpoint, "recall": recall, "commit": commit,
                    "handoff": handoff, "forget": forget}
        result = dispatch[args.command](log, request)
        _out(result)
        return 0
    except WisdomError as err:
        _out({"status": "error", "error": {"code": err.code, "message": err.message}})
        return _EXIT_CODES.get(err.code, 2)
