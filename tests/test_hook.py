"""Hook command tests: inject once per session, checkpoint at boundaries, fail open."""

import json
import subprocess
import sys

from wisdom.ops import checkpoint
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _run(event, doc):
    return subprocess.run(
        [sys.executable, "-m", "wisdom", "hook", "claude", event],
        input=json.dumps(doc), text=True, capture_output=True,
    )


def _seed(project):
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "hook-seed",
        "project_id": "project:test", "session_id": "seed",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim",
                          "v": "memory paging keeps the context small"},
                         {"e": "fact:demo", "a": "wisdom.rung", "v": "wisdom"}],
    }, now=NOW)
    return log


def test_prompt_submit_injects_brief_once(project):
    log = _seed(project)
    doc = {"cwd": str(project), "session_id": "s1", "prompt": "memory"}
    first = _run("UserPromptSubmit", doc)
    assert first.returncode == 0
    assert "memory paging keeps the context small" in first.stdout
    second = _run("UserPromptSubmit", doc)
    assert second.stdout == ""  # one brief per session


def test_stop_checkpoints_and_prints_nothing(project):
    log = _seed(project)
    before = log.conn.execute("SELECT count(*) FROM tx").fetchone()[0]
    r = _run("Stop", {"cwd": str(project), "session_id": "s1"})
    assert r.returncode == 0 and r.stdout == ""
    after = log.conn.execute("SELECT count(*) FROM tx").fetchone()[0]
    assert after == before + 1


def test_not_opted_in_does_nothing(project):
    r = _run("UserPromptSubmit", {"cwd": str(project), "session_id": "s1", "prompt": "memory"})
    assert r.returncode == 0 and r.stdout == ""
    assert not (project / ".wisdom").exists()


def test_brief_identity_line_present(project):
    _seed(project)
    r = _run("UserPromptSubmit", {"cwd": str(project), "session_id": "s1", "prompt": "memory"})
    assert "project:test" in r.stdout
    assert "head:" in r.stdout
    assert "unit:approx:chars/4" in r.stdout


def test_tier_always_empty_brief_says_empty_not_fallback(project):
    # Seeded observation without promotion: always tier is wisdom-only, so
    # the brief must say empty (never silently fall back to on_demand).
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "hook-seed-empty",
        "project_id": "project:test", "session_id": "seed",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo", "a": "wisdom.fact.claim",
                          "v": "memory observation only"}],
    }, now=NOW)
    r = _run("UserPromptSubmit", {"cwd": str(project), "session_id": "s1", "prompt": "memory"})
    assert r.returncode == 0
    assert "memory empty" in r.stdout
    assert "memory observation only" not in r.stdout


def test_subagent_start_injects_background_brief(project):
    _seed(project)
    r = _run("SubagentStart", {"cwd": str(project), "session_id": "s1", "prompt": "memory"})
    assert r.returncode == 0
    assert "memory paging keeps the context small" in r.stdout


def test_post_tool_use_checkpoints_untrusted(project):
    log = _seed(project)
    r = _run("PostToolUse", {"cwd": str(project), "session_id": "s1",
                             "tool_response": "tool result zebra output"})
    assert r.returncode == 0 and r.stdout == ""
    row = log.conn.execute(
        "SELECT trust FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert row is not None and row[0] == "untrusted"


def test_post_tool_use_secret_fails_open(project):
    log = _seed(project)
    r = _run("PostToolUse", {"cwd": str(project), "session_id": "s1",
                             "tool_response": "token sk-ant-" + "x" * 40})
    assert r.returncode == 0
    (n,) = log.conn.execute(
        "SELECT count(*) FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert n == 0


def test_post_tool_use_structured_payload(project):
    log = _seed(project)
    r = _run("PostToolUse", {"cwd": str(project), "session_id": "s1",
                             "tool_response": {"stdout": "structured zebra result",
                                               "exit": 0}})
    assert r.returncode == 0
    (n,) = log.conn.execute(
        "SELECT count(*) FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert n == 1


def test_session_id_sanitized_for_brief_path(project):
    _seed(project)
    r = _run("UserPromptSubmit", {"cwd": str(project), "session_id": "../evil",
                                  "prompt": "memory"})
    assert r.returncode == 0
    assert not (project / "evil.txt").exists()
    assert (project / ".wisdom" / "briefs").exists()


def test_brief_regenerates_when_head_moves(project):
    log = _seed(project)
    doc = {"cwd": str(project), "session_id": "s1", "prompt": "memory"}
    first = _run("UserPromptSubmit", doc)
    assert "memory paging" in first.stdout
    second = _run("UserPromptSubmit", doc)
    assert second.stdout == ""  # head unchanged: still cached
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "hook-seed-2",
        "project_id": "project:test", "session_id": "seed2",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:demo2", "a": "wisdom.fact.claim",
                          "v": "memory second fact"},
                         {"e": "fact:demo2", "a": "wisdom.rung", "v": "wisdom"}],
    }, now=NOW)
    third = _run("UserPromptSubmit", doc)
    assert "memory" in third.stdout  # head moved: regenerated


def test_subagent_empty_prompt_says_empty(project):
    _seed(project)
    r = _run("SubagentStart", {"cwd": str(project), "session_id": "s1"})
    assert r.returncode == 0
    assert "memory paging keeps the context small" in r.stdout
    assert "memory empty" not in r.stdout


def test_session_start_promptless_injects_wisdom(project):
    _seed(project)
    r = _run("SessionStart", {"cwd": str(project), "session_id": "s9"})
    assert r.returncode == 0
    assert "memory paging keeps the context small" in r.stdout


def test_session_start_promptless_empty_log_says_empty(project):
    TxLog.open(project).close()  # bound but empty log
    r = _run("SessionStart", {"cwd": str(project), "session_id": "s9"})
    assert r.returncode == 0
    assert "memory empty" in r.stdout


def test_hook_exposure_failure_keeps_brief(project, monkeypatch):
    """record_exposure failure never suppresses the brief (R178 F2)."""
    import wisdom.hook as _hook

    _seed(project)

    def _boom(*a, **k):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr(_hook, "record_exposure", _boom)
    _out = _hook.handle("claude", "UserPromptSubmit",
                        {"cwd": str(project), "session_id": "s1",
                         "prompt": "memory"}, now=NOW)
    assert "memory paging keeps the context small" in _out


def test_session_start_whitespace_prompt_injects_wisdom(project):
    """Whitespace-only prompt still selector-injects (R179 F1a)."""
    _seed(project)
    r = _run("SessionStart", {"cwd": str(project), "session_id": "s9",
                              "prompt": "   "})
    assert r.returncode == 0
    assert "memory paging keeps the context small" in r.stdout


def test_subagent_promptless_injects_belief(project):
    """Promptless SubagentStart delivers belief-rung items (R179 F1b)."""
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "hook-belief-seed",
        "project_id": "project:test", "session_id": "seed",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:bel", "a": "wisdom.fact.claim",
                          "v": "memory belief fact"},
                         {"e": "fact:bel", "a": "wisdom.rung",
                          "v": "belief"}],
    }, now=NOW)
    log.close()
    r = _run("SubagentStart", {"cwd": str(project), "session_id": "s1",
                               "agent_type": "worker"})
    assert r.returncode == 0
    assert "memory belief fact" in r.stdout
    assert "memory empty" not in r.stdout


def test_session_start_empty_text_item_not_false_empty(project):
    """One delivered empty-text wisdom item is not 'memory empty' (R179 F3)."""
    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "hook-empty-seed",
        "project_id": "project:test", "session_id": "seed",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:empty", "a": "wisdom.fact.claim",
                          "v": ""},
                         {"e": "fact:empty", "a": "wisdom.rung",
                          "v": "wisdom"}],
    }, now=NOW)
    log.close()
    r = _run("SessionStart", {"cwd": str(project), "session_id": "s9"})
    assert r.returncode == 0
    assert "[wisdom brief]" in r.stdout
    assert "memory empty" not in r.stdout


def test_post_tool_use_falsy_values_checkpointed(project):
    """Falsy-but-present tool_response values checkpoint; "" placeholder
    still falls through (R231 F8)."""
    for _tag, _doc_extra, _expect in (
            ("zero", {"tool_response": 0}, "0"),
            ("false", {"tool_response": False}, "false"),
            ("empty_then_real", {"tool_response": "",
                                  "tool_output": "real output"},
             "real output"),
            ("zero_precedence", {"tool_response": 0,
                                  "tool_output": "other output"}, "0"),
            ("none_fallback", {"tool_response": None,
                                "tool_output": "real output"},
             "real output"),
            ("absent_fallback", {"tool_output": "real output"},
             "real output"),
            ("response_only", {"response": "response output"},
             "response output"),
            ("response_zero", {"response": 0}, "0"),
            ("empty_dict", {"tool_response": {}}, "{}"),
            ("empty_list", {"tool_response": []}, "[]"),
            ("tr_over_response", {"tool_response": "TR", "response": "R"},
             "TR"),
            ("to_over_response", {"tool_output": "TO", "response": "R"},
             "TO")):
        _pdir = project / _tag
        log = _seed(_pdir)
        r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                                 **_doc_extra})
        assert r.returncode == 0 and r.stdout == "", _tag
        _row = log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
            " FROM datom WHERE a='wisdom.tool.output'").fetchone()
        assert _row is not None, _tag
        assert log.plain_content(_row[1], _row[0], _row[2])["v"] == _expect, _tag
        log.close()


def test_post_tool_use_empty_final_text_silence(project):
    """Empty final text checkpoints nothing (R233 F1 silence guard)."""
    for _tag, _extra in (
            ("absent", {}),
            ("all_none", {"tool_response": None, "tool_output": None,
                          "response": None}),
            ("all_empty", {"tool_response": "", "tool_output": "",
                           "response": ""}),
            ("whitespace", {"tool_response": "   "})):
        _pdir = project / _tag
        log = _seed(_pdir)
        r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                                 **_extra})
        assert r.returncode == 0 and r.stdout == "", _tag
        (n,) = log.conn.execute(
            "SELECT count(*) FROM datom WHERE a='wisdom.tool.output'"
        ).fetchone()
        assert n == 0, _tag
        log.close()


def test_post_tool_use_truncation_12000(project):
    """Tool text truncated to 12000 bytes, straddle-safe (R233 F3)."""
    log = _seed(project)
    r = _run("PostToolUse", {"cwd": str(project), "session_id": "s1",
                             "tool_response": "x" * 13000})
    assert r.returncode == 0 and r.stdout == ""
    _row = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert _row is not None
    assert log.plain_content(_row[1], _row[0], _row[2])["v"] == "x" * 12000
    log.close()

    _pdir = project / "straddle"
    log = _seed(_pdir)
    r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                             "tool_response": "x" * 11999 + "\u00e9"
                             + "y" * 100})
    assert r.returncode == 0 and r.stdout == ""
    _row = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert _row is not None
    assert log.plain_content(_row[1], _row[0], _row[2])["v"] == "x" * 11999
    log.close()

    _pdir = project / "strip138"
    log = _seed(_pdir)
    r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                             "tool_response": "   " + "x" * 13000})
    assert r.returncode == 0 and r.stdout == ""
    _row = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert _row is not None
    assert log.plain_content(_row[1], _row[0], _row[2])["v"] == "x" * 12000
    log.close()

    _pdir = project / "strip143"
    log = _seed(_pdir)
    r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                             "tool_response": "x" * 11999 + " " + "y" * 100})
    assert r.returncode == 0 and r.stdout == ""
    _row = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert _row is not None
    assert log.plain_content(_row[1], _row[0], _row[2])["v"] == "x" * 11999
    log.close()


def test_post_tool_use_sequential_distinct_and_redelivery(project):
    """Distinct outputs retained, redelivery dedupes (R234 F2)."""
    import hashlib

    log = _seed(project)
    for _text in ("first zebra output", "second zebra output",
                  "first zebra output"):
        r = _run("PostToolUse", {"cwd": str(project), "session_id": "s1",
                                 "tool_response": _text})
        assert r.returncode == 0 and r.stdout == "", _text
    _rows = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output' ORDER BY rowid").fetchall()
    assert len(_rows) == 2
    _conts = [log.plain_content(r[1], r[0], r[2]) for r in _rows]
    assert [c["v"] for c in _conts] == ["first zebra output",
                                        "second zebra output"]
    _dg = hashlib.sha256(b"first zebra output").hexdigest()[:12]
    assert _conts[0]["e"] == (
        f"tool:s1-{hashlib.sha256(b's1').hexdigest()[:12]}:{_dg}")
    assert _conts[0]["provenance"]["channel"] == "tool_output"
    assert _conts[0]["provenance"]["session_id"] == "s1"
    assert _conts[0]["provenance"]["harness_id"] == "claude"
    log.close()


def test_post_tool_use_cross_session_and_harness_retained(project):
    """Same text across sessions/harnesses retained (R235 F1/F2)."""
    import hashlib

    from wisdom.hook import handle

    log = _seed(project)
    _text = "cross zebra output"
    for _harness, _session in (("claude", "s1"), ("claude", "s2"),
                               ("opencode", "s2")):
        _out = handle(_harness, "PostToolUse",
                      {"cwd": str(project), "session_id": _session,
                       "tool_response": _text})
        assert _out == ""
    _rows = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output' ORDER BY rowid").fetchall()
    assert len(_rows) == 3
    _conts = [log.plain_content(r[1], r[0], r[2]) for r in _rows]
    _dg = hashlib.sha256(_text.encode("utf-8")).hexdigest()[:12]
    _s1 = hashlib.sha256(b"s1").hexdigest()[:12]
    _s2 = hashlib.sha256(b"s2").hexdigest()[:12]
    assert [c["e"] for c in _conts] == [f"tool:s1-{_s1}:{_dg}",
                                        f"tool:s2-{_s2}:{_dg}",
                                        f"tool:s2-{_s2}:{_dg}"]
    assert [_c["provenance"]["harness_id"] for _c in _conts] == [
        "claude", "claude", "opencode"]
    assert [_c["provenance"]["session_id"] for _c in _conts] == [
        "s1", "s2", "s2"]
    log.close()


def test_post_tool_use_charset_literals(project):
    """Tab/non-ASCII geometries pin strip/encode/decode literals (R235 F3)."""
    import hashlib

    _cases = (
        ("tablead", "\t\t" + "x" * 13000, "x" * 12000),
        ("tabbound", "x" * 11999 + "\t" + "y" * 100, "x" * 11999),
        ("leadws", "\n\r\x0b\f\u00a0" + "x" * 13000, "x" * 12000),
        ("boundws", "x" * 11994 + "\n\r\x0b\f\u00a0" + "y" * 100,
         "x" * 11994),
    )
    for _tag, _resp, _expect in _cases:
        _pdir = project / _tag
        log = _seed(_pdir)
        r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                                 "tool_response": _resp})
        assert r.returncode == 0 and r.stdout == "", _tag
        _row = log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
            " FROM datom WHERE a='wisdom.tool.output'").fetchone()
        assert _row is not None, _tag
        assert log.plain_content(_row[1], _row[0], _row[2])["v"] == _expect, _tag
        log.close()

    _pdir = project / "cafe"
    log = _seed(_pdir)
    r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                             "tool_response": {"stdout": "caf\u00e9"}})
    assert r.returncode == 0 and r.stdout == ""
    _row = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert _row is not None
    assert log.plain_content(_row[1], _row[0], _row[2])["v"] == \
        '{"stdout":"caf\u00e9"}'
    log.close()

    _pdir = project / "e-acute"
    log = _seed(_pdir)
    r = _run("PostToolUse", {"cwd": str(_pdir), "session_id": "s1",
                             "tool_response": "\u00e9" * 7000})
    assert r.returncode == 0 and r.stdout == ""
    _row = log.conn.execute(
        "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
        " FROM datom WHERE a='wisdom.tool.output'").fetchone()
    assert _row is not None
    _cont = log.plain_content(_row[1], _row[0], _row[2])
    assert _cont["v"] == "\u00e9" * 6000
    _dg = hashlib.sha256(("\u00e9" * 6000).encode("utf-8")).hexdigest()[:12]
    assert _cont["e"] == (
        f"tool:s1-{hashlib.sha256(b's1').hexdigest()[:12]}:{_dg}")
    log.close()


def test_post_tool_use_absent_direct_handle_silence(project):
    """Direct handle() absent-input silence, no NameError (R235 F4)."""
    from wisdom.hook import handle

    log = _seed(project)
    assert handle("claude", "PostToolUse",
                  {"cwd": str(project), "session_id": "s1"}) == ""
    (n,) = log.conn.execute(
        "SELECT count(*) FROM datom WHERE a='wisdom.tool.output'"
    ).fetchone()
    assert n == 0
    log.close()


def test_post_tool_use_idem_key_components(project):
    """Idempotency key injective + pattern-safe over harness/session
    alphabets (R236 F1)."""
    from wisdom.hook import handle
    from wisdom.txlog import TxLog

    _text = "idem component fact"

    def _count(_pdir):
        _log = TxLog.open(_pdir)
        (n,) = _log.conn.execute(
            "SELECT count(*) FROM datom WHERE a='wisdom.tool.output'"
        ).fetchone()
        _log.close()
        return n

    # Boundary-shift pair: distinct keys must both retain.
    _p1 = project / "boundary"
    TxLog.open(_p1).close()
    for _harness, _session in (("ab", "c"), ("a", "bc")):
        assert handle(_harness, "PostToolUse",
                      {"cwd": str(_p1), "session_id": _session,
                       "tool_response": _text}) == ""
    assert _count(_p1) == 2

    # Colon-bearing components: no live collision.
    _p2 = project / "colon"
    TxLog.open(_p2).close()
    assert handle("a", "PostToolUse",
                  {"cwd": str(_p2), "session_id": "b:c",
                   "tool_response": _text}) == ""
    assert handle("a:b", "PostToolUse",
                  {"cwd": str(_p2), "session_id": "c",
                   "tool_response": _text}) == ""
    assert _count(_p2) == 2

    # Pattern-unsafe session: non-ASCII retains.
    _p3 = project / "cafe"
    TxLog.open(_p3).close()
    assert handle("claude", "PostToolUse",
                  {"cwd": str(_p3), "session_id": "cafe\u00e9-session",
                   "tool_response": _text}) == ""
    assert _count(_p3) == 1

    # Overlong session: derived key stays within ops pattern/length.
    _p4 = project / "long"
    TxLog.open(_p4).close()
    assert handle("claude", "PostToolUse",
                  {"cwd": str(_p4), "session_id": "s" * 200,
                   "tool_response": _text}) == ""
    assert _count(_p4) == 1


def test_hook_request_leg_keys_pattern_safe_and_distinct(project):
    """_request default keys: pattern-safe, collision-free (R237 F1)."""
    from wisdom.hook import handle
    from wisdom.txlog import TxLog

    def _task_contents(_pdir):
        _log = TxLog.open(_pdir)
        _rows = _log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
            " FROM datom WHERE a='wisdom.task.state'").fetchall()
        _out = [_log.plain_content(r[1], r[0], r[2]) for r in _rows]
        _log.close()
        return _out

    for _tag, _sess in (("cafe", "caf\u00e9-session"), ("long", "s" * 200)):
        _pdir = project / _tag
        TxLog.open(_pdir).close()
        _out = handle("claude", "SessionStart",
                      {"cwd": str(_pdir), "session_id": _sess})
        assert _out.startswith("[wisdom brief]"), _tag

    _pdir = project / "colon"
    TxLog.open(_pdir).close()
    assert handle("a", "Stop",
                  {"cwd": str(_pdir), "session_id": "b:c"}) == ""
    assert handle("a:b", "Stop",
                  {"cwd": str(_pdir), "session_id": "c"}) == ""
    assert len(_task_contents(_pdir)) == 2

    _pdir = project / "stopend"
    TxLog.open(_pdir).close()
    assert handle("claude", "Stop",
                  {"cwd": str(_pdir), "session_id": "s1"}) == ""
    assert handle("claude", "SessionEnd",
                  {"cwd": str(_pdir), "session_id": "s1"}) == ""
    _events = sorted(t["v"]["event"] for t in _task_contents(_pdir))
    assert _events == ["SessionEnd", "Stop"]

    # Boundary-shift pair: distinct keys must both retain (R238 F3).
    _pdir = project / "shift"
    TxLog.open(_pdir).close()
    assert handle("ab", "Stop",
                  {"cwd": str(_pdir), "session_id": "c"}) == ""
    assert handle("a", "Stop",
                  {"cwd": str(_pdir), "session_id": "bc"}) == ""
    assert len(_task_contents(_pdir)) == 2

    # NUL-bearing pair: length prefixes disambiguate (R238 F3).
    _pdir = project / "nulpair"
    TxLog.open(_pdir).close()
    assert handle("a\x00b", "Stop",
                  {"cwd": str(_pdir), "session_id": "c"}) == ""
    assert handle("a", "Stop",
                  {"cwd": str(_pdir), "session_id": "b\x00c"}) == ""
    assert len(_task_contents(_pdir)) == 2


def test_post_tool_use_entity_session_encoding(project):
    """Whitespace/control/oversize sessions encode into entity (R237 F2)."""
    import hashlib

    from wisdom.hook import handle
    from wisdom.txlog import TxLog

    def _enc(_sess):
        _e = "".join(
            _ch if _ch.isascii() and (_ch.isalnum() or _ch in "._-")
            else "".join(f"%{b:02X}" for b in _ch.encode("utf-8"))
            for _ch in _sess)[:40] or "unknown"
        _suffix = hashlib.sha256(_sess.encode("utf-8")).hexdigest()[:12]
        return f"{_e}-{_suffix}"

    for _tag, _sess in (("space", "a b"), ("nul", "a\x00b"),
                        ("long", "s" * 600)):
        _pdir = project / _tag
        TxLog.open(_pdir).close()
        _out = handle("claude", "PostToolUse",
                      {"cwd": str(_pdir), "session_id": _sess,
                       "tool_response": "entity encoding fact"})
        assert _out == "", _tag
        _log = TxLog.open(_pdir)
        _rows = _log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
            " FROM datom WHERE a='wisdom.tool.output'").fetchall()
        assert len(_rows) == 1, _tag
        _dg = hashlib.sha256(b"entity encoding fact").hexdigest()[:12]
        _cont = _log.plain_content(_rows[0][1], _rows[0][0], _rows[0][2])
        assert _cont["e"] == f"tool:{_enc(_sess)}:{_dg}", _tag
        _log.close()

    for _tag, _sess in (("stopspace", "a b"), ("stopnul", "a\x00b"),
                        ("stoplong", "s" * 600)):
        _pdir = project / _tag
        TxLog.open(_pdir).close()
        _out = handle("claude", "Stop",
                      {"cwd": str(_pdir), "session_id": _sess})
        assert _out == "", _tag
        _log = TxLog.open(_pdir)
        _rows = _log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
            " FROM datom WHERE a='wisdom.task.state'").fetchall()
        assert len(_rows) == 1, _tag
        _cont = _log.plain_content(_rows[0][1], _rows[0][0], _rows[0][2])
        assert _cont["e"] == f"task:{_enc(_sess)}", _tag
        _log.close()


def test_brief_cache_filename_collisions_prime_both(project):
    """Colliding sanitized session names prime distinct briefs (R240 F1)."""
    from wisdom.hook import handle

    for _tag, _pair in (
            ("slash", ("a/b", "a_b")),
            ("longprefix", ("x" * 70 + "a", "x" * 70 + "b"))):
        _pdir = project / _tag
        log = _seed(_pdir)
        _outs = []
        for _sess in _pair:
            _outs.append(handle("claude", "SessionStart",
                                {"cwd": str(_pdir), "session_id": _sess}))
        assert all(_outs), (_tag, _outs)
        assert all("memory paging" in _o for _o in _outs), (_tag, _outs)
        _files = sorted(p.name for p in
                        (_pdir / ".wisdom" / "briefs").iterdir())
        assert len(_files) == 2, (_tag, _files)
        log.close()


def test_brief_cache_filename_branch_and_mode_collisions(project):
    """Hashed-branch overlap + inject/subagent pairs prime distinctly
    (R241 F1)."""
    import hashlib

    from wisdom.hook import handle
    from wisdom.txlog import TxLog

    import re as _re

    def re_enc(_src):
        return _re.sub(r"[^A-Za-z0-9._-]", "_", _src)

    def _prime(_pdir, _sess, _agent=None):
        _doc = {"cwd": str(_pdir), "session_id": _sess}
        _ev = "UserPromptSubmit"
        if _agent is not None:
            _ev = "SubagentStart"
            _doc["agent_type"] = _agent
        return handle("claude", _ev, _doc)

    def _files(_pdir):
        return sorted(p.name for p in
                      (_pdir / ".wisdom" / "briefs").iterdir())

    # Branch overlap: raw2 is literally _safe("a/b") hashed output.
    _pdir = project / "branch"
    log = _seed(_pdir)
    _h = hashlib.sha256(b"a/b").hexdigest()[:12]
    _raw2 = f"a_b-{_h}"
    assert _prime(_pdir, "a/b")
    assert _prime(_pdir, _raw2)
    assert len(_files(_pdir)) == 2
    log.close()

    # Inject vs subagent mode pair.
    _pdir = project / "modepair"
    log = _seed(_pdir)
    assert _prime(_pdir, "a-b")
    assert _prime(_pdir, "a", "b")
    assert len(_files(_pdir)) == 2
    log.close()

    # Current-codomain overlap: raw2 is literally the current hashed
    # stem for "a/b" (src "3:a/b" -> enc "3_a_b-<hash12>") (R242 F2).
    _pdir = project / "codomain"
    log = _seed(_pdir)
    _h2 = hashlib.sha256(b"3:a/b").hexdigest()[:12]
    _raw2 = f"3_a_b-{_h2}"
    assert _prime(_pdir, "a/b")
    assert _prime(_pdir, _raw2)
    assert len(_files(_pdir)) == 2
    log.close()

    # Prefix-40 codomain pair: B is literally A's hashed stem (R244 F1).
    _pdir = project / "codomain40"
    _log = _seed(_pdir)
    _sa = "x" * 70 + "a"
    _src_a = f"{len(_sa)}:{_sa}"
    _enc_a = re_enc(_src_a)
    _stem_b = f"{_enc_a[:40]}-{hashlib.sha256(_src_a.encode()).hexdigest()[:12]}"
    assert _prime(_pdir, _sa)
    assert _prime(_pdir, _stem_b)
    assert len(_files(_pdir)) == 2
    _log.close()

    # >251-char identity-safe session: hashed name persists, replay
    # suppressed (R244 F2).
    _pdir = project / "longsafe"
    _log = _seed(_pdir)
    _sess300 = "s" * 300
    assert _prime(_pdir, _sess300)
    assert _prime(_pdir, _sess300) == ""
    _log.close()

    _pdir = project / "long252"
    _log = _seed(_pdir)
    _sess252 = "s" * 252
    assert _prime(_pdir, _sess252)
    assert _prime(_pdir, _sess252) == ""
    _log.close()

    # Prefix-3 codomain pair: B is literal hashed stem of "/" (R245 F1).
    _pdir = project / "codomain3"
    _log = _seed(_pdir)
    _h3 = hashlib.sha256(b"1:/").hexdigest()[:12]
    _raw3 = f"1__-{_h3}"
    assert _prime(_pdir, "/")
    assert _prime(_pdir, _raw3)
    assert len(_files(_pdir)) == 2
    _log.close()

    # Subagent partition pair.
    _pdir = project / "subpart"
    log = _seed(_pdir)
    assert _prime(_pdir, "a-b", "c")
    assert _prime(_pdir, "a", "b-c")
    assert len(_files(_pdir)) == 2
    log.close()


def test_subagent_nonstr_agent_typed_reject(project):
    """Non-string agent_id/agent_type: typed INVALID (R242 F1)."""
    import pytest

    from wisdom import hook
    from wisdom.errors import WisdomError

    log = _seed(project)
    for _extra in ({"agent_id": 123}, {"agent_type": True},
                   {"agent_id": 1.5},
                   {"agent_id": "worker", "agent_type": True},
                   {"agent_id": 0},
                   {"agent_id": "worker", "agent_type": 0}):
        with pytest.raises(WisdomError) as _ei:
            hook.handle("claude", "SubagentStart",
                        {"cwd": str(project), "session_id": "s1", **_extra})
        assert _ei.value.code == "WISDOM_E_INVALID_REQUEST", _extra
    _out = hook.handle("claude", "SubagentStart",
                       {"cwd": str(project), "session_id": "s1",
                        "agent_id": "worker"})
    assert _out.startswith("[wisdom brief]")
    log.close()
