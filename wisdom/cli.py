"""Command-line contract: one JSON request on stdin, one JSON document out."""

import argparse
import json
import os
import sys

from .errors import INVALID_REQUEST, TRUST_ESCALATION, WisdomError
from .ops import checkpoint, commit, forget, handoff, recall
from .txlog import TxLog

_EXIT_CODES = {
    INVALID_REQUEST: 2,
    "WISDOM_E_UNAUTHORIZED": 3,
    TRUST_ESCALATION: 3,
    "WISDOM_E_TARGET_NOT_FOUND": 2,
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
        if args.command == "hook":
            from .hook import main as hook_main

            return hook_main(args.harness, args.event)
        log = TxLog.open(args.project)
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
