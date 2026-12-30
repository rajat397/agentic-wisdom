"""WP12 RED tests: distribution prep (docs/24 §WP12).

server.json must be valid MCP-registry shape bound to this package;
one-command opencode install must work from an installed wheel (not
only a dev checkout), be reversible, and leave the harness untouched.
"""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-25T00:00:00.000000Z"


def _cli(*args, inp=None, env=None, cwd=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, "-m", "wisdom", *args], check=False,
                          input=inp, text=True, capture_output=True,
                          env=e, cwd=cwd)


def _pyproject_version():
    import re
    text = (ROOT / "pyproject.toml").read_text()
    return re.search(r'^version = "([^"]+)"', text, re.M).group(1)


def test_server_json_valid():
    doc = json.loads((ROOT / "server.json").read_text())
    # Live registry ServerDetail requires name/description/version (verified
    # against the pinned schema 2026-12-26; fields bound here, no network).
    assert doc["$schema"] == (
        "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json")
    assert doc["version"] == _pyproject_version()
    assert doc["name"] == "io.github.rajat397/agentic-wisdom"
    assert 1 <= len(doc["description"]) <= 100
    assert doc["repository"]["url"] == "https://github.com/rajat397/agentic-wisdom"
    assert doc["repository"]["source"] == "github"
    (pkg,) = doc["packages"]
    assert pkg["registryType"] == "pypi"
    assert pkg["identifier"] == "wisdom"
    assert pkg["version"] == _pyproject_version()
    assert pkg["transport"]["type"] == "stdio"


def test_contributing_and_awesome_seed():
    contrib = (ROOT / "CONTRIBUTING.md").read_text()
    assert "pytest" in contrib
    assert "docs/09" in contrib
    awesome = (ROOT / "awesome-wisdom" / "README.md").read_text()
    assert awesome.startswith("# Awesome Wisdom")
    assert "https://github.com/rajat397/agentic-wisdom" in awesome
    assert "## Contents" in awesome


def test_inpackage_adapter_copy_matches_repo_source():
    shipped = ROOT / "wisdom" / "adapters" / "wisdom-opencode.ts"
    source = ROOT / "adapters" / "opencode" / "wisdom-opencode.ts"
    assert shipped.exists()
    assert shipped.read_bytes() == source.read_bytes()


def test_adapter_readme_documents_one_command():
    text = (ROOT / "adapters" / "opencode" / "README.md").read_text()
    assert "wisdom adapter install opencode" in text
    assert "wisdom adapter remove opencode" in text


def test_one_command_install_opencode_reversible(project, tmp_path):
    home = tmp_path / "home"
    cfg = home / ".config" / "opencode"
    cfg.mkdir(parents=True)
    sentinel = cfg / "opencode.json"
    sentinel.write_text('{"plugin": []}\n')
    dest = cfg / "plugins" / "wisdom-opencode.ts"

    proj = tmp_path / "proj"
    proj.mkdir()
    assert _cli("init", "--project", str(proj)).returncode == 0

    r = _cli("adapter", "install", "opencode", "--dest", str(dest))
    assert r.returncode == 0, r.stderr
    assert "WisdomOpencode" in dest.read_text()

    # Session brief substrate: checkpoint a fact, fresh-session recall sees it.
    from wisdom.ops import checkpoint, recall
    from wisdom.txlog import TxLog
    log = TxLog.open(proj)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp12-brief-001",
        "project_id": "project:test", "session_id": "session:a",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:wp12", "a": "wisdom.fact.claim",
                          "v": "one-command install works"}],
    }, now=NOW)
    from wisdom.paging import freshness_of  # noqa: F401  (import sanity)
    out = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "wp12-brief-002",
        "project_id": "project:test", "session_id": "session:b",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "session_start", "query": {"text": "install"},
        "tier": "on_demand", "budget": {"max_tokens": 2000, "max_items": 50},
    }, now=NOW)
    log.close()
    assert "one-command install works" in json.dumps(out)

    # Remove: plugin gone, harness config byte-identical, project log removed.
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest))
    assert r.returncode == 0, r.stderr
    assert not dest.exists()
    assert sentinel.read_text() == '{"plugin": []}\n'
    remaining = sorted(str(p.relative_to(cfg)) for p in cfg.rglob("*") if p.is_file())
    assert remaining == ["opencode.json"]


def test_adapter_remove_refuses_differing_file(project, tmp_path):
    dest = tmp_path / "plugins" / "wisdom-opencode.ts"
    dest.parent.mkdir(parents=True)
    dest.write_text("// user edits\n")
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest))
    assert r.returncode != 0
    assert dest.read_text() == "// user edits\n"
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest), "--force")
    assert r.returncode == 0, r.stderr
    assert not dest.exists()


def test_cli_wisdom_now_pins_time(project):
    """WISDOM_NOW env must pin request time (demo determinism claim, F8)."""
    pinned = "2026-12-25T00:00:00.000000Z"
    env = {"WISDOM_NOW": pinned}
    assert _cli("init", "--project", str(project), env=env).returncode == 0
    ck = json.dumps({
        "protocol_version": "0.1", "idempotency_key": "wp12-now-001",
        "project_id": "project:test", "session_id": "session:a",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:now", "a": "wisdom.fact.claim",
                          "v": "pinned time fact"}],
    })
    r = _cli("checkpoint", "--project", str(project), "--json", inp=ck, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    rq = json.dumps({
        "protocol_version": "0.1", "idempotency_key": "wp12-now-002",
        "project_id": "project:test", "session_id": "session:b",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "pinned"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    })
    r = _cli("recall", "--project", str(project), "--json", inp=rq, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    out = json.loads(r.stdout)
    assert out["as_of"]["request_now"] == pinned, out["as_of"]


def test_adapter_install_default_dest_roundtrip(project, tmp_path):
    """One-command path: no --dest, HOME redirected (F9)."""
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home)}
    dest = home / ".config" / "opencode" / "plugins" / "wisdom-opencode.ts"
    r = _cli("adapter", "install", "opencode", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WisdomOpencode" in dest.read_text()
    r = _cli("adapter", "remove", "opencode", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not dest.exists()


def test_adapter_remove_symlink_guards(project, tmp_path):
    target = tmp_path / "real.ts"
    target.write_text("// own file\n")
    link = tmp_path / "wisdom-opencode.ts"
    link.symlink_to(target)
    r = _cli("adapter", "remove", "opencode", "--dest", str(link))
    assert r.returncode != 0
    assert link.is_symlink() and target.read_text() == "// own file\n"
    r = _cli("adapter", "remove", "opencode", "--dest", str(link), "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not link.exists() and not link.is_symlink()
    assert target.read_text() == "// own file\n"


def test_adapter_remove_missing_dest_is_noop(project, tmp_path):
    dest = tmp_path / "plugins" / "wisdom-opencode.ts"
    r = _cli("adapter", "remove", "opencode", "--dest", str(dest))
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["removed"] is False


def test_cli_wisdom_now_garbage_rejected(project):
    # Validated only for consuming commands; init/hook ignore the env (R4 F7).
    env = {"WISDOM_NOW": "not-a-time"}
    r = _cli("init", "--project", str(project), env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    r = _cli("hook", "claude", "UserPromptSubmit", inp="{}", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WISDOM_E" not in r.stdout
    ck = json.dumps({
        "protocol_version": "0.1", "idempotency_key": "wp12-nowbad-1",
        "project_id": "project:test", "session_id": "session:a",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:now", "a": "wisdom.fact.claim", "v": "x"}],
    })
    r = _cli("checkpoint", "--project", str(project), "--json", inp=ck, env=env)
    assert r.returncode != 0
    assert json.loads(r.stdout)["error"]["code"] == "WISDOM_E_INVALID_REQUEST"


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory):
    dist = tmp_path_factory.mktemp("dist")
    r = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", ".", "--no-deps",
         "-w", str(dist)], capture_output=True, text=True, cwd=str(ROOT),
        check=False)
    assert r.returncode == 0, r.stderr[-500:]
    return sorted(dist.glob("*.whl"))[-1]


def test_wheel_ships_adapter_ts(built_wheel):
    names = zipfile.ZipFile(built_wheel).namelist()
    assert any(n.endswith("wisdom/adapters/wisdom-opencode.ts") for n in names), names


def test_installed_wheel_adapter_install_works(built_wheel, tmp_path):
    target = tmp_path / "site"
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--no-deps", "--target",
         str(target), str(built_wheel)],
        capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr[-500:]
    dest = tmp_path / "plugins" / "wisdom-opencode.ts"
    env = {"PYTHONPATH": str(target)}
    # cwd outside the repo: proves resolution does not depend on a checkout.
    r = subprocess.run(
        [sys.executable, "-m", "wisdom", "adapter", "install", "opencode",
         "--dest", str(dest)],
        capture_output=True, text=True, check=False, env={**os.environ, **env},
        cwd=str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WisdomOpencode" in dest.read_text()


def test_ts_adapter_argv_accepted_by_cli_parsers():
    """Every argv shape the TS call() emits parses in cli.py (R131 F1/F3)."""
    import re
    from pathlib import Path as _P

    from wisdom.cli import _parser

    _src = (_P(__file__).resolve().parent.parent
            / "adapters" / "opencode" / "wisdom-opencode.ts").read_text()
    assert 'op === "measure"' in _src
    assert "0xd800" in _src and "0xdbff" in _src
    _ops = sorted(set(re.findall(r'call\(directory, "(\w+)"', _src)))
    assert {"measure", "recall", "checkpoint"} <= set(_ops)
    _parser_obj = _parser()
    for _op in _ops:
        if _op == "measure":
            _argv = [_op, "--project", "/tmp/proj"]
        else:
            _argv = [_op, "--project", "/tmp/proj",
                     "--session", "session:t", "--json"]
        _parser_obj.parse_args(_argv)  # SystemExit here = argv drift
    # Extracted-template parity (R132 F1, R133 F1/F2, R134 F1/F2): argv
    # arrays as written in TS, exact kind-tagged token sequences tied to
    # ternary position, bound to the exec site (no post-ternary transform).
    def _tokens(_text):
        # Kind-preserving tokens: literals keep their double quotes,
        # identifiers stay bare (quote-flipping a token must RED).
        return [t.strip() for t in _text.split(",") if t.strip()]

    def _instantiate(_toks, _op):
        _subst = {"op": _op, "directory": "/tmp/proj",
                  "sessionID": "session:t"}
        return [_subst.get(t, t.strip('"')) for t in _toks]

    _tern = re.search(
        r'op === "measure"\s*\?\s*\[([^\]]*)\]\s*:\s*\[([^\]]*)\]', _src)
    assert _tern is not None
    _measure_toks, _else_toks = _tokens(_tern.group(1)), _tokens(_tern.group(2))
    assert _measure_toks == ["op", '"--project"', "directory"]
    assert _else_toks == ["op", '"--project"', "directory",
                          '"--session"', "sessionID", '"--json"']
    _parser_obj.parse_args(_instantiate(_measure_toks, "measure"))
    _parser_obj.parse_args(_instantiate(_else_toks, "recall"))
    # Dataflow binding: exec site consumes bare `args`, no transforms.
    assert len(re.findall(r"execFileSync\(\s*CLI", _src)) == 2
    _call_seg = _src[_src.index("function call("):
                     _src.index("function resolvePid")]
    assert re.search(r"execFileSync\(\s*CLI,\s*args\s*,", _call_seg)
    # Occurrence census (R135 F1): `args` appears exactly twice in the
    # segment (const declaration + exec argument); any alias, helper
    # call, or index transform adds an occurrence and REDs.
    assert len(re.findall(r"\bargs\b", _call_seg)) == 2
    # File-wide --json census across quote forms (only the else branch).
    assert (_src.count('"--json"') + _src.count("'--json'")
            + _src.count("`--json`")) == 1
    # Record-exposure: balanced-bracket tokenization of the literal.
    def _top_tokens(_text, _start):
        _depth, _parts, _cur, _quote = 0, [], "", None
        for _ch in _text[_start:]:
            if _quote:
                _cur += _ch
                if _ch == _quote:
                    _quote = None
                continue
            if _ch in "\"'":
                _quote = _ch
            elif _ch in "[(":
                _depth += 1
            elif _ch in "])":
                _depth -= 1
                if _depth == 0:
                    if _cur.strip():
                        _parts.append(_cur.strip())
                    return _parts
            elif _ch == "," and _depth == 1:
                _parts.append(_cur.strip())
                _cur = ""
                continue
            _cur += _ch
        raise AssertionError("unbalanced record-exposure argv")

    assert re.search(r'execFileSync\(CLI, \["record-exposure"', _src)
    _re_toks = _top_tokens(_src, _src.index('["record-exposure"'))
    assert _re_toks[:5] == ['["record-exposure"', '"--project"', "directory",
                            '"--session"', "sessionID"]
    assert len(_re_toks) == 6
    assert re.sub(r"\s+", "", _re_toks[5]) == \
        '...ids.flatMap((d)=>["--datom",d])'
    # Segment-scoped flow pins (R136 F1-F4): presence is not wiring.
    _dem_seg = _src[_src.index("function demarcate"):
                    _src.index("function log(")]
    assert r"split(/\r\n|\r|\n|\u2028|\u2029|\u0085/)" in _dem_seg
    _tool_seg = _src[_src.index('"tool.execute.after"'):]
    _pos = [_tool_seg.index(_s) for _s in
            ("text.charCodeAt(text.length - 1)",
             "_lc >= 0xd800 && _lc <= 0xdbff",
             "text.slice(0, -1)")]
    assert _pos == sorted(_pos)
    assert 'return _res?.status === "ok"' in _src
    _comp_seg = _src[_src.index('"experimental.session.compacting"'):
                     _src.index('"tool.execute.before"')]
    assert re.search(
        r'const _ok = checkpoint\(directory, input\.sessionID, "pre_compact"\)'
        r'.*?push\(_ok\s*\?\s*"wisdom: task state was checkpointed[^"]*"'
        r'\s*:\s*"wisdom: checkpoint of task state before compaction FAILED',
        _comp_seg, re.S)
    # Param-reassignment + import/tamper surface (R136 F3).
    assert not re.search(r"\b(directory|sessionID|op)\s*=[^=]", _call_seg)
    assert 'import { execFileSync } from "node:child_process"' in _src
    for _bad in ("prototype", "eval(", "Function(", "globalThis",
                 "defineProperty"):
        assert _bad not in _src
    # recordExposure dataflow census (R136 F4).
    _rec_seg = _src[_src.index("function recordExposure"):
                    _src.index("function primeBrief")]
    assert len(re.findall(r"\bids\b", _rec_seg)) == 3
    assert not re.search(r"\b(ids|directory|sessionID)\s*=[^=]", _rec_seg)
    for _m in ("splice", "push", "pop", "shift", "unshift", "sort",
               "reverse"):
        assert f"ids.{_m}(" not in _rec_seg
    # Live-expression pins (R137 F1): wired expressions, not substrings.
    assert r'text.split(/\r\n|\r|\n|\u2028|\u2029|\u0085/).join("\n" + QUOTE_PREFIX)' in _dem_seg
    assert "text = text.slice(0, -1)" in _tool_seg
    assert _tool_seg.count("text.slice(0, -1)") == 1
    assert _tool_seg.count("text.charCodeAt(text.length - 1)") == 1
    _ck_seg = _src[_src.index("function checkpoint("):
                   _src.index("export const WisdomOpencode")]
    assert _ck_seg.count("return") == 2
    assert "return true" not in _ck_seg
    assert _ck_seg.index("const _res = call") < \
        _ck_seg.index('return _res?.status === "ok"')
    # Compacting adjacency + _ok census (R137 F2).
    assert re.search(
        r'const _ok = checkpoint\(directory, input\.sessionID, "pre_compact"\)'
        r'\s*output\.context\.push\(_ok\s*\?\s*"wisdom: task state was checkpointed[^"]*"'
        r'\s*:\s*"wisdom: checkpoint of task state before compaction FAILED',
        _comp_seg, re.S)
    assert len(re.findall(r"\b_ok\b", _comp_seg)) == 2
    # Param-token censuses (R137 F3) + ids.length guard (R137 F3/F4).
    assert len(re.findall(r"\bdirectory\b", _call_seg)) == 3
    assert len(re.findall(r"\bsessionID\b", _call_seg)) == 2
    assert len(re.findall(r"\bop\b", _call_seg)) == 5
    assert "if (!ids.length) return" in _rec_seg
    assert not re.search(r"ids\.length\s*(\+\+|--|=[^=])", _rec_seg)
    # primeBrief guards + handler call-sites (R137 F4).
    _pb_seg = _src[_src.index("function primeBrief"):
                   _src.index("function checkpoint(")]
    assert "if (!page) return" in _pb_seg
    assert "!items.length && !allowEmpty" in _pb_seg
    assert _pb_seg.index("if (!page) return") < _pb_seg.index("briefs.set")
    assert _pb_seg.count("demarcate(i.text)") == 1
    _tb_seg = _src[_src.index('"tool.execute.before"'):
                   _src.index('"tool.execute.after"')]
    assert _tb_seg.count("demarcate(i.text)") == 1
    assert 'primeBrief(directory, info.id, info.title ?? "", false)' in _src
    assert _src.count("recordExposure(directory, sessionID, brief.ids)") == 1
    # Segment-hash altitude (R139 F1): normalized exact-text equality per
    # delineated segment; legitimate edits update hashes in-commit.
    import hashlib as _hl

    def _norm(_text):
        # Line-preserving (R140 F1), JS-terminator-only split (R141 F1):
        # splitlines() also splits on VT/FF/NEL/FS-GS-RS, which JS does
        # not treat as line terminators — those bytes must stay visible
        # to the hash. Strip spaces/tabs per line only.
        return "\n".join(
            _line.strip(" \t")
            for _line in re.split(r"\r\n|\r|\n", _text)).strip(" \t")

    def _seg_hash(_a, _b=None):
        _i = _src.index(_a)
        _text = _src[_i:] if _b is None else _src[_i:_src.index(_b, _i)]
        return _hl.sha256(_norm(_text).encode()).hexdigest()

    assert {
        "demarcate": _seg_hash("function demarcate", "function log("),
        "call": _seg_hash("function call(", "function resolvePid"),
        "recordExposure": _seg_hash("function recordExposure",
                                    "function primeBrief"),
        "primeBrief": _seg_hash("function primeBrief",
                                "function checkpoint("),
        "checkpoint": _seg_hash("function checkpoint(",
                                "export const WisdomOpencode"),
        "compacting": _seg_hash('"experimental.session.compacting"',
                                '"tool.execute.before"'),
        "tool_before": _seg_hash('"tool.execute.before"',
                                '"tool.execute.after"'),
        "tool_after": _seg_hash('"tool.execute.after"'),
        "whole": _hl.sha256(_norm(_src).encode()).hexdigest(),
    } == {
        "demarcate": "be30f9ecdf111c1c633830a28ae253a8a129032bf71ce34efc88f62b30e08eda",
        "call": "20c4f1d7f881a68a217c123a5845902ba1fc1ff198524c2ff4f2289c27a46039",
        "recordExposure": "b94201c93d56a2129f21967a7968e676df672f4fb5b3729850753f6e367cd07e",
        "primeBrief": "58aea49e5bfe32769abdd5a77f93dad8d8eb22621c2e8158d8ed16a7ab165a36",
        "checkpoint": "a4150206ddcae7bdecc83a3611a9054244fb5da3e7a9ae310b4ebce8e08adf81",
        "compacting": "1c465f6635dbc47ce04d8691c1b6148757d87b74a3b924a2b13ceaecacfd46ae",
        "tool_before": "83e683c3451f7046452e23e0da9bf21bb232266f2cc5011e59657075c9b23ab6",
        "tool_after": "a93cd261e79d239537684fb30f7dcba7546aee77478075a8ee2d85a607aa21ef",
        "whole": "7e1abce333ecf945b33eb4021857c68252b71ffc43a1fa75d693f8eed0340685",
    }
    # Anchored lines + parity + handler wiring (R138 F1-F4).
    assert 'return _res?.status === "ok"\n' in _ck_seg
    from wisdom.paging import QUOTE_PREFIX as _QP

    _ts_qp = re.search(r'const QUOTE_PREFIX = "([^"]*)"', _src).group(1)
    assert _ts_qp == _QP
    assert _dem_seg.count(
        r'text.split(/\r\n|\r|\n|\u2028|\u2029|\u0085/).join("\n" + QUOTE_PREFIX)') == 1
    assert _pb_seg.index("!items.length && !allowEmpty") < \
        _pb_seg.index("briefs.set")
    assert _pb_seg.index("if (!query.trim()) return") < \
        _pb_seg.index("briefs.set")
    assert 'if (id) checkpoint(directory, id, "stop")' in _src
    assert 'checkpoint(directory, input.sessionID, "tool_output", "tool_output", [' in _tool_seg
    assert '"wisdom.tool.output"' in _tool_seg
    assert "lastPrompt.set(input.sessionID, text)" in _src
    assert "if (!briefs.has(input.sessionID)) primeBrief(directory, input.sessionID, text)" in _src
    assert "if (!briefs.has(sessionID))" in _src
    assert _src.count("output.system.push(brief.text)") == 1
    assert 'if (input?.tool !== "task") return' in _tb_seg
    assert "args.prompt = " in _tb_seg
    assert "if (info?.id) primeBrief" in _src
    _parser_obj.parse_args(
        ["record-exposure", "--project", "/tmp/proj",
         "--session", "session:t", "--datom", "datom:x"])


def test_adapter_remove_force_without_source(project, tmp_path, monkeypatch):
    """--force remove needs no adapter source (R178 F3)."""
    import wisdom.cli as _cli_mod
    from wisdom.errors import WisdomError

    def _boom():
        raise WisdomError("WISDOM_E_STORAGE", "adapter source missing")

    monkeypatch.setattr(_cli_mod, "_adapter_source", _boom)
    dest = tmp_path / "plug.ts"
    dest.write_text("installed copy")
    rc = _cli_mod.main(["adapter", "remove", "opencode",
                        "--dest", str(dest), "--force"])
    assert rc == 0
    assert not dest.exists()
    dest.write_text("differing copy")
    rc2 = _cli_mod.main(["adapter", "remove", "opencode",
                         "--dest", str(dest)])
    assert rc2 != 0
    assert dest.exists()


def test_adapter_remove_symlink_invalid_before_source(project, tmp_path,
                                                      monkeypatch, capsys):
    """Non-force symlink refusal precedes source load (R179 F2)."""
    import json as _json

    import wisdom.cli as _cli_mod
    from wisdom.errors import WisdomError

    def _boom():
        raise WisdomError("WISDOM_E_STORAGE", "adapter source missing")

    monkeypatch.setattr(_cli_mod, "_adapter_source", _boom)
    _target = tmp_path / "victim.ts"
    _target.write_text("victim")
    dest = tmp_path / "plug.ts"
    dest.symlink_to(_target)
    rc = _cli_mod.main(["adapter", "remove", "opencode",
                        "--dest", str(dest)])
    assert rc == 2
    assert _json.loads(capsys.readouterr().out)["error"]["code"] == \
        "WISDOM_E_INVALID_REQUEST"
    assert dest.is_symlink()


def test_adapter_install_symlink_invalid_before_source(tmp_path, monkeypatch,
                                                       capsys):
    """Install symlink refusal precedes source load (R180 F1)."""
    import json as _json
    import os as _os

    import wisdom.cli as _cli_mod
    from wisdom.errors import WisdomError

    def _boom():
        raise WisdomError("WISDOM_E_STORAGE", "adapter source missing")

    monkeypatch.setattr(_cli_mod, "_adapter_source", _boom)
    _victim = tmp_path / "victim.ts"
    _victim.write_text("victim")
    dest = tmp_path / "plug.ts"
    dest.symlink_to(_victim)
    rc = _cli_mod.main(["adapter", "install", "opencode",
                        "--dest", str(dest)])
    assert rc == 2
    assert _json.loads(capsys.readouterr().out)["error"]["code"] == \
        "WISDOM_E_INVALID_REQUEST"
    assert dest.is_symlink() and _victim.read_text() == "victim"


def test_adapter_remove_nonregular_dest_refused(project, tmp_path, monkeypatch):
    """FIFO dest: non-force remove refuses INVALID, source or not (R180 F2)."""
    import json as _json
    import os as _os

    import wisdom.cli as _cli_mod
    from wisdom.errors import WisdomError

    dest = tmp_path / "fifo.ts"
    _os.mkfifo(dest)
    rc = _cli_mod.main(["adapter", "remove", "opencode",
                        "--dest", str(dest)])
    assert rc == 2
    assert dest.exists()

    def _boom():
        raise WisdomError("WISDOM_E_STORAGE", "adapter source missing")

    monkeypatch.setattr(_cli_mod, "_adapter_source", _boom)
    rc2 = _cli_mod.main(["adapter", "remove", "opencode",
                         "--dest", str(dest)])
    assert rc2 == 2
    assert dest.exists()


def test_adapter_install_nonregular_dest_refused(tmp_path, monkeypatch, capsys):
    """FIFO dest refuses install INVALID before source load (R181 F1)."""
    import json as _json
    import os as _os

    import wisdom.cli as _cli_mod
    from wisdom.errors import WisdomError

    dest = tmp_path / "fifo.ts"
    _os.mkfifo(dest)
    rc = _cli_mod.main(["adapter", "install", "opencode",
                        "--dest", str(dest)])
    assert rc == 2
    assert _json.loads(capsys.readouterr().out)["error"]["code"] == \
        "WISDOM_E_INVALID_REQUEST"
    assert dest.exists()

    def _boom():
        raise WisdomError("WISDOM_E_STORAGE", "adapter source missing")

    monkeypatch.setattr(_cli_mod, "_adapter_source", _boom)
    rc2 = _cli_mod.main(["adapter", "install", "opencode",
                         "--dest", str(dest)])
    assert rc2 == 2
    assert dest.exists()


def test_adapter_force_fifo_both_branches(tmp_path):
    """--force replaces/removes FIFO dests (R181 F2)."""
    import os as _os

    import wisdom.cli as _cli_mod

    dest = tmp_path / "fifo.ts"
    _os.mkfifo(dest)
    rc = _cli_mod.main(["adapter", "install", "opencode",
                        "--dest", str(dest), "--force"])
    assert rc == 0
    assert dest.is_file() and not dest.is_symlink()
    assert "wisdom" in dest.read_text()[:200].lower()
    _os.unlink(dest)
    _os.mkfifo(dest)
    rc2 = _cli_mod.main(["adapter", "remove", "opencode",
                         "--dest", str(dest), "--force"])
    assert rc2 == 0
    assert not dest.exists()


def test_adapter_install_identical_reinstall_ok(tmp_path):
    """Byte-identical reinstall non-force succeeds (R181 F3)."""
    import wisdom.cli as _cli_mod

    dest = tmp_path / "plug.ts"
    _argv = ["adapter", "install", "opencode", "--dest", str(dest)]
    assert _cli_mod.main(_argv) == 0
    _before = dest.read_bytes()
    assert _cli_mod.main(_argv) == 0
    assert dest.read_bytes() == _before


def test_adapter_bogus_harness_refused(tmp_path, capsys):
    """Unknown harness refused before any dest action (R182 F1)."""
    import json as _json

    import wisdom.cli as _cli_mod

    dest = tmp_path / "plug.ts"
    rc = _cli_mod.main(["adapter", "install", "bogus",
                        "--dest", str(dest)])
    assert rc == 2
    assert _json.loads(capsys.readouterr().out)["error"]["code"] == \
        "WISDOM_E_INVALID_REQUEST"
    assert not dest.exists()
    rc2 = _cli_mod.main(["adapter", "remove", "bogus",
                         "--dest", str(dest)])
    assert rc2 == 2
    assert not dest.exists()


def test_adapter_surrogate_dest_refused(tmp_path, capsys):
    """Lone-surrogate --dest refused typed, nothing created (R182 F2)."""
    import json as _json

    import wisdom.cli as _cli_mod

    rc = _cli_mod.main(["adapter", "install", "opencode",
                        "--dest", str(tmp_path / "plug\udcff.ts")])
    assert rc == 2
    assert _json.loads(capsys.readouterr().out)["error"]["code"] == \
        "WISDOM_E_INVALID_REQUEST"
    assert list(tmp_path.iterdir()) == []


def test_adapter_remove_absent_without_source(tmp_path, monkeypatch):
    """Absent-dest remove is a noop even without plugin source (R182 F3)."""
    import wisdom.cli as _cli_mod
    from wisdom.errors import WisdomError

    def _boom():
        raise WisdomError("WISDOM_E_STORAGE", "adapter source missing")

    monkeypatch.setattr(_cli_mod, "_adapter_source", _boom)
    dest = tmp_path / "absent.ts"
    rc = _cli_mod.main(["adapter", "remove", "opencode",
                        "--dest", str(dest)])
    assert rc == 0
    assert not dest.exists()


def test_adapter_empty_dest_force_refused(project, tmp_path, capsys):
    """Empty --dest refused even with --force (R183 F1)."""
    import json as _json

    import wisdom.cli as _cli_mod

    for _action in ("install", "remove"):
        rc = _cli_mod.main(["adapter", _action, "opencode",
                            "--dest", "", "--force"])
        assert rc == 2
        assert _json.loads(capsys.readouterr().out)["error"]["code"] == \
            "WISDOM_E_INVALID_REQUEST"
