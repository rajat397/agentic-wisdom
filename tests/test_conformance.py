"""Conformance registry (WP1): every spec section-15 C-ID is shipped, partial, or
explicitly deferred to an owning work package. Pending never renders as pass:
the meta-tests below fail if a C-ID is unmapped, double-mapped, or mapped to a
test that does not exist.
"""

import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-23T00:00:00.000000Z"

from wisdom.conformance import CLASSES, DEFERRED, PARTIAL, SHIPPED
from wisdom.conformance import spec_ids as _spec_ids_fn
from wisdom.conformance import test_names as _test_names_fn


def _spec_ids():
    return _spec_ids_fn(ROOT)


def _test_names():
    return _test_names_fn(ROOT)


def test_every_c_id_mapped_exactly_once():
    spec = set(_spec_ids())
    mapped = set(SHIPPED) | set(PARTIAL) | set(DEFERRED)
    assert mapped == spec, f"unmapped={sorted(spec - mapped)} unknown={sorted(mapped - spec)}"
    assert not (set(SHIPPED) & set(PARTIAL) & set(DEFERRED))
    assert len(SHIPPED) + len(PARTIAL) + len(DEFERRED) == len(spec)


def test_mapped_tests_exist():
    names = _test_names()
    for cid, test_name in list(SHIPPED.items()) + [(k, v[0]) for k, v in PARTIAL.items()]:
        assert test_name in names, f"{cid} -> {test_name} missing"


def test_claim_classes_are_defined():
    assert CLASSES == {"core": "ABCD", "profile": "G", "extended": "EFH", "wire": "I"}
    def klass(cid):
        return "ABCDEFGHI"[int(cid[2]) - 1]

    core_shipped = [c for c in SHIPPED if klass(c) in "ABCDG"]
    assert len(core_shipped) >= 20


def test_harness_simulator_fires_boundaries_within_deadline(project):
    """C-703 shape: scripted boundary events complete inside the hook deadline."""
    from wisdom.hook import handle
    from wisdom.ops import checkpoint
    from wisdom.txlog import TxLog

    log = TxLog.open(project)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "sim-seed",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:sim", "a": "wisdom.fact.claim", "v": "memory inside deadline"},
                         {"e": "fact:sim", "a": "wisdom.rung", "v": "wisdom"}],
    }, now=NOW)
    log.close()

    start = time.monotonic()
    injected = handle("claude", "UserPromptSubmit",
                      {"cwd": str(project), "session_id": "sim-1", "prompt": "memory"},
                      now=NOW)
    silent = handle("claude", "Stop",
                    {"cwd": str(project), "session_id": "sim-1"}, now=NOW)
    elapsed = time.monotonic() - start
    assert "memory inside deadline" in injected
    assert silent == ""
    assert elapsed < 2.0  # hook deadline (spec 13.4)


def test_mapped_integrity_detects_shadow_and_hollow(tmp_path):
    """Duplicate/hollow mapped defs are registry problems (R168 F3)."""
    from wisdom.conformance import _mapped_integrity_problems

    _td = tmp_path / "tests"
    _td.mkdir()
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "def test_chain_detects_tamper():\n"
        "    pass\n"
        "def test_cursor_resume():\n"
        "    pass\n")
    _probs = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper", "test_cursor_resume"})
    assert any("duplicate" in p for p in _probs)
    assert any("hollow" in p for p in _probs)
    assert not any("hollow test test_chain_detects_tamper" in p
                   for p in _probs)
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    pass\n"
        "def test_chain_detects_tamper():\n"
        "    assert True\n")
    _probs6 = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"})
    assert any("duplicate" in p for p in _probs6)
    assert not any("hollow test test_chain_detects_tamper" in p
                   for p in _probs6)
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n")
    assert _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"}) == []
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "if True:\n"
        "    def test_chain_detects_tamper():\n"
        "        pass\n")
    _probs2 = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"})
    assert any("duplicate" in p for p in _probs2)
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    def _h():\n"
        "        assert True\n"
        "    pass\n")
    _probs3 = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"})
    assert any("hollow" in p for p in _probs3)
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "for _x in (1,):\n"
        "    def test_chain_detects_tamper():\n"
        "        pass\n")
    _probs4 = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"})
    assert any("duplicate" in p for p in _probs4)
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "test_chain_detects_tamper = lambda: None\n")
    _probs5 = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"})
    assert any("shadowed" in p for p in _probs5)
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "class test_chain_detects_tamper:\n"
        "    pass\n")
    _probs6 = _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"})
    assert any("shadowed" in p for p in _probs6)
    for _src in (
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "for test_chain_detects_tamper in (lambda: None,):\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "with __import__('contextlib').nullcontext(lambda: None)"
            " as test_chain_detects_tamper:\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "match 1:\n"
            "    case test_chain_detects_tamper:\n"
            "        pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "try:\n"
            "    pass\n"
            "except Exception as test_chain_detects_tamper:\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "test_chain_detects_tamper = lambda: None\n"
            "del test_chain_detects_tamper\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "x, test_chain_detects_tamper = 1, lambda: None\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "from helpers import *\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "def _later(_=(test_chain_detects_tamper := lambda: None)):\n"
            "    pass\n"):
        (_td / "test_x.py").write_text(_src)
        _pp = _mapped_integrity_problems(
            _td, {"test_chain_detects_tamper"})
        assert any("shadowed" in p for p in _pp), _src
    for _src_ok in (
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "test_chain_detects_tamper: object\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "g = lambda: (test_chain_detects_tamper := 1)\n",
            "import x.test_chain_detects_tamper\n"
            "def test_chain_detects_tamper():\n"
            "    assert True\n",
            "from helpers import test_chain_detects_tamper as _alias\n"
            "def test_chain_detects_tamper():\n"
            "    assert True\n"):
        (_td / "test_x.py").write_text(_src_ok)
        assert _mapped_integrity_problems(
            _td, {"test_chain_detects_tamper"}) == [], _src_ok
    for _src2 in (
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "def _later(x: (test_chain_detects_tamper := int)):\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "def _later() -> (test_chain_detects_tamper := int):\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "test_chain_detects_tamper: object = lambda: None\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "test_chain_detects_tamper += 1\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "match 1:\n"
            "    case [*test_chain_detects_tamper]:\n"
            "        pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "match 1:\n"
            "    case {'k': 1, **test_chain_detects_tamper}:\n"
            "        pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "*test_chain_detects_tamper, = (lambda: None,)\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "def _later(*, _=(test_chain_detects_tamper := lambda: None)):\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "@(test_chain_detects_tamper := lambda f: f)\n"
            "def _deco(f):\n"
            "    return f\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "class _C((test_chain_detects_tamper := object)):\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "from helpers import test_chain_detects_tamper\n"):
        (_td / "test_x.py").write_text(_src2)
        _pp2 = _mapped_integrity_problems(
            _td, {"test_chain_detects_tamper"})
        assert any("shadowed" in p for p in _pp2), _src2
    (_td / "test_x.py").write_text(
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "match 1:\n"
        "    case 1:\n"
        "        def _h():\n"
        "            match 1:\n"
        "                case test_chain_detects_tamper:\n"
        "                    pass\n")
    assert _mapped_integrity_problems(
        _td, {"test_chain_detects_tamper"}) == []
    for _src4 in (
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "del test_chain_detects_tamper\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "import test_chain_detects_tamper\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "import test_chain_detects_tamper.sub\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "[test_chain_detects_tamper, _x] = (lambda: None, 1)\n"):
        (_td / "test_x.py").write_text(_src4)
        _pp4 = _mapped_integrity_problems(
            _td, {"test_chain_detects_tamper"})
        assert any("shadowed" in p for p in _pp4), _src4
    for _src5 in (
            "def test_chain_detects_tamper():\n"
            "    async def _h():\n"
            "        assert True\n",
            "def test_chain_detects_tamper():\n"
            "    class _C:\n"
            "        assert True\n"):
        (_td / "test_x.py").write_text(_src5)
        _pp5 = _mapped_integrity_problems(
            _td, {"test_chain_detects_tamper"})
        assert any("hollow" in p for p in _pp5), _src5
    import sys as _sys

    _hdr_cases = [
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "def _later(x: (test_chain_detects_tamper := int), /):\n"
        "    pass\n",
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "def _later(*, x: (test_chain_detects_tamper := int)):\n"
        "    pass\n",
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "def _later(*x: (test_chain_detects_tamper := int)):\n"
        "    pass\n",
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "def _later(**x: (test_chain_detects_tamper := int)):\n"
        "    pass\n",
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "class _C(metaclass=(test_chain_detects_tamper := type)):\n"
        "    pass\n",
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "g = lambda _=(test_chain_detects_tamper := lambda: None): None\n",
        "def test_chain_detects_tamper():\n"
        "    assert True\n"
        "g = lambda *, _=(test_chain_detects_tamper := lambda: None): None\n",
        "async def test_chain_detects_tamper():\n"
        "    pass\n",
    ]
    if _sys.version_info >= (3, 12):
        _hdr_cases += [
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "def _later[T: (test_chain_detects_tamper := int)]():\n"
            "    pass\n",
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "type test_chain_detects_tamper = int\n",
        ]
    if _sys.version_info >= (3, 13):
        _hdr_cases.append(
            "def test_chain_detects_tamper():\n"
            "    assert True\n"
            "def _later[T=(test_chain_detects_tamper := int)]():\n"
            "    pass\n")
    for _src3 in _hdr_cases:
        (_td / "test_x.py").write_text(_src3)
        _pp3 = _mapped_integrity_problems(
            _td, {"test_chain_detects_tamper"})
        assert any("shadowed" in p or "hollow" in p for p in _pp3), _src3


def test_verify_registry_mapping_and_overlap_legs(monkeypatch):
    """Unmapped/unknown/overlap registry problems reported (R240 F2)."""
    from pathlib import Path

    import wisdom.conformance as _conf

    _root = Path(__file__).resolve().parents[1]
    _orig_spec_ids = _conf.spec_ids
    monkeypatch.setattr(_conf, "spec_ids", lambda root: ["C-999999"])
    _ok, _problems = _conf.verify_registry(_root)
    assert not _ok and any("unmapped C-IDs" in _p for _p in _problems)
    monkeypatch.setattr(_conf, "spec_ids", lambda root: [])
    _ok, _problems = _conf.verify_registry(_root)
    assert not _ok and any("unknown C-IDs" in _p for _p in _problems)
    monkeypatch.setattr(_conf, "spec_ids", _orig_spec_ids)
    _k = next(iter(_conf.PARTIAL))
    monkeypatch.setitem(_conf.SHIPPED, _k, "test_whatever")
    _ok, _problems = _conf.verify_registry(_root)
    assert any("mapped more than once" in _p for _p in _problems)
    assert not any("unmapped C-IDs" in _p or "unknown C-IDs" in _p
                   for _p in _problems)


def test_verify_registry_hollow_swallowed_and_dead(tmp_path, monkeypatch):
    """Swallowed/dead asserts are hollow; plain assert is not (R247 F7)."""
    import wisdom.conformance as _conf

    _tests = tmp_path / "tests"
    _tests.mkdir(parents=True)
    (_tests / "test_hollow.py").write_text(
        "def test_swallowed():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_dead():\n"
        "    if False:\n"
        "        assert 1 == 2\n"
        "\n"
        "def test_real():\n"
        "    assert 1 == 1\n"
        "\n"
        "def test_except_exception():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except Exception:\n"
        "        pass\n"
        "\n"
        "def test_while_false():\n"
        "    while False:\n"
        "        assert 1 == 2\n"
        "\n"
        "def test_handler_assert():\n"
        "    try:\n"
        "        raise ValueError('x')\n"
        "    except ValueError:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_orelse_assert():\n"
        "    try:\n"
        "        pass\n"
        "    except ValueError:\n"
        "        pass\n"
        "    else:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_finally_assert():\n"
        "    try:\n"
        "        pass\n"
        "    finally:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_if_false_else():\n"
        "    if False:\n"
        "        assert 1 == 2\n"
        "    else:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_handler_after_swallow():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except AssertionError:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_builtins_exception():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except builtins.Exception:\n"
        "        pass\n"
        "\n"
        "def test_tuple_handler():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except (ValueError, AssertionError):\n"
        "        pass\n"
        "\n"
        "def test_base_exception():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except BaseException:\n"
        "        pass\n"
        "\n"
        "def test_bare_except():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except:\n"
        "        pass\n"
        "\n"
        "def test_if_zero():\n"
        "    if 0:\n"
        "        assert 1 == 2\n"
        "\n"
        "def test_while_empty():\n"
        "    while \"\":\n"
        "        assert 1 == 2\n"
        "\n"
        "def test_orelse_after_catch():\n"
        "    try:\n"
        "        pass\n"
        "    except AssertionError:\n"
        "        pass\n"
        "    else:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_finally_after_catch():\n"
        "    try:\n"
        "        pass\n"
        "    except AssertionError:\n"
        "        pass\n"
        "    finally:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_if_true_else():\n"
        "    if True:\n"
        "        pass\n"
        "    else:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_while_true_else():\n"
        "    while True:\n"
        "        pass\n"
        "    else:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_if_true_body():\n"
        "    if True:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_while_true_body():\n"
        "    while True:\n"
        "        assert 1 == 1\n"
        "\n"
        "def test_body_positive():\n"
        "    try:\n"
        "        assert 1 == 1\n"
        "    except ValueError:\n"
        "        pass\n"
        "\n"
        "def test_nested_body():\n"
        "    try:\n"
        "        try:\n"
        "            assert 1 == 2\n"
        "        except ValueError:\n"
        "            pass\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_nested_handler():\n"
        "    try:\n"
        "        try:\n"
        "            raise ValueError('x')\n"
        "        except ValueError:\n"
        "            assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_nested_orelse():\n"
        "    try:\n"
        "        try:\n"
        "            pass\n"
        "        except ValueError:\n"
        "            pass\n"
        "        else:\n"
        "            assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_nested_finally():\n"
        "    try:\n"
        "        try:\n"
        "            pass\n"
        "        finally:\n"
        "            assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_nested_constant():\n"
        "    try:\n"
        "        if True:\n"
        "            assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_nested_generic():\n"
        "    try:\n"
        "        for _x in [1]:\n"
        "            assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_builtins_value_error():\n"
        "    try:\n"
        "        assert 1 == 1\n"
        "    except builtins.ValueError:\n"
        "        pass\n"
        "\n"
        "def test_tuple_negative():\n"
        "    try:\n"
        "        assert 1 == 1\n"
        "    except (ValueError, TypeError):\n"
        "        pass\n"
        "\n"
        "def test_multi_handler():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except ValueError:\n"
        "        pass\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_live_then_swallowed():\n"
        "    assert 1 == 1\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "\n"
        "def test_tuple_reversed():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except (AssertionError, ValueError):\n"
        "        pass\n"
        "\n"
        "def test_handlers_reversed():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except AssertionError:\n"
        "        pass\n"
        "    except ValueError:\n"
        "        pass\n")
    _orig_spec_ids = _conf.spec_ids
    _spec = ["C-990001", "C-990002", "C-990003", "C-990004", "C-990005",
             "C-990006", "C-990007", "C-990008", "C-990009", "C-990010",
             "C-990011", "C-990012", "C-990013", "C-990014", "C-990015",
             "C-990016", "C-990017", "C-990018", "C-990019", "C-990021",
             "C-990022", "C-990023", "C-990024", "C-990025", "C-990026",
             "C-990027", "C-990028", "C-990029", "C-990030", "C-990031",
             "C-990032", "C-990033", "C-990034", "C-990035", "C-990036"]
    monkeypatch.setattr(_conf, "spec_ids", lambda root: _spec)
    monkeypatch.setitem(_conf.SHIPPED, "C-990001", "test_swallowed")
    monkeypatch.setitem(_conf.SHIPPED, "C-990002", "test_dead")
    monkeypatch.setitem(_conf.SHIPPED, "C-990003", "test_real")
    monkeypatch.setitem(_conf.SHIPPED, "C-990004", "test_except_exception")
    monkeypatch.setitem(_conf.SHIPPED, "C-990005", "test_while_false")
    monkeypatch.setitem(_conf.SHIPPED, "C-990006", "test_handler_assert")
    monkeypatch.setitem(_conf.SHIPPED, "C-990007", "test_orelse_assert")
    monkeypatch.setitem(_conf.SHIPPED, "C-990008", "test_finally_assert")
    monkeypatch.setitem(_conf.SHIPPED, "C-990009", "test_if_false_else")
    monkeypatch.setitem(_conf.SHIPPED, "C-990010", "test_handler_after_swallow")
    monkeypatch.setitem(_conf.SHIPPED, "C-990011", "test_builtins_exception")
    monkeypatch.setitem(_conf.SHIPPED, "C-990012", "test_tuple_handler")
    monkeypatch.setitem(_conf.SHIPPED, "C-990013", "test_base_exception")
    monkeypatch.setitem(_conf.SHIPPED, "C-990014", "test_bare_except")
    monkeypatch.setitem(_conf.SHIPPED, "C-990015", "test_if_zero")
    monkeypatch.setitem(_conf.SHIPPED, "C-990016", "test_while_empty")
    monkeypatch.setitem(_conf.SHIPPED, "C-990017", "test_orelse_after_catch")
    monkeypatch.setitem(_conf.SHIPPED, "C-990018", "test_finally_after_catch")
    monkeypatch.setitem(_conf.SHIPPED, "C-990019", "test_if_true_else")
    monkeypatch.setitem(_conf.SHIPPED, "C-990021", "test_while_true_else")
    monkeypatch.setitem(_conf.SHIPPED, "C-990022", "test_if_true_body")
    monkeypatch.setitem(_conf.SHIPPED, "C-990023", "test_while_true_body")
    monkeypatch.setitem(_conf.SHIPPED, "C-990024", "test_body_positive")
    monkeypatch.setitem(_conf.SHIPPED, "C-990025", "test_nested_body")
    monkeypatch.setitem(_conf.SHIPPED, "C-990026", "test_nested_handler")
    monkeypatch.setitem(_conf.SHIPPED, "C-990027", "test_nested_orelse")
    monkeypatch.setitem(_conf.SHIPPED, "C-990028", "test_nested_finally")
    monkeypatch.setitem(_conf.SHIPPED, "C-990029", "test_nested_constant")
    monkeypatch.setitem(_conf.SHIPPED, "C-990030", "test_nested_generic")
    monkeypatch.setitem(_conf.SHIPPED, "C-990031", "test_builtins_value_error")
    monkeypatch.setitem(_conf.SHIPPED, "C-990032", "test_tuple_negative")
    monkeypatch.setitem(_conf.SHIPPED, "C-990033", "test_multi_handler")
    monkeypatch.setitem(_conf.SHIPPED, "C-990034", "test_live_then_swallowed")
    monkeypatch.setitem(_conf.SHIPPED, "C-990035", "test_tuple_reversed")
    monkeypatch.setitem(_conf.SHIPPED, "C-990036", "test_handlers_reversed")
    _ok, _problems = _conf.verify_registry(tmp_path)
    assert any("hollow test test_swallowed" in _p for _p in _problems)
    assert any("hollow test test_dead" in _p for _p in _problems)
    assert not any("hollow test test_real" in _p for _p in _problems)
    assert any("hollow test test_except_exception" in _p for _p in _problems)
    assert any("hollow test test_while_false" in _p for _p in _problems)
    assert not any("hollow test test_handler_assert" in _p for _p in _problems)
    assert not any("hollow test test_orelse_assert" in _p for _p in _problems)
    assert not any("hollow test test_finally_assert" in _p for _p in _problems)
    assert not any("hollow test test_if_false_else" in _p for _p in _problems)
    assert not any("hollow test test_handler_after_swallow" in _p
                   for _p in _problems)
    assert any("hollow test test_builtins_exception" in _p for _p in _problems)
    assert any("hollow test test_tuple_handler" in _p for _p in _problems)
    assert any("hollow test test_base_exception" in _p for _p in _problems)
    assert any("hollow test test_bare_except" in _p for _p in _problems)
    assert any("hollow test test_if_zero" in _p for _p in _problems)
    assert any("hollow test test_while_empty" in _p for _p in _problems)
    assert not any("hollow test test_orelse_after_catch" in _p
                   for _p in _problems)
    assert not any("hollow test test_finally_after_catch" in _p
                   for _p in _problems)
    assert any("hollow test test_if_true_else" in _p for _p in _problems)
    assert any("hollow test test_while_true_else" in _p for _p in _problems)
    assert not any("hollow test test_if_true_body" in _p for _p in _problems)
    assert not any("hollow test test_while_true_body" in _p
                   for _p in _problems)
    assert not any("hollow test test_body_positive" in _p for _p in _problems)
    assert any("hollow test test_nested_body" in _p for _p in _problems)
    assert any("hollow test test_nested_handler" in _p for _p in _problems)
    assert any("hollow test test_nested_orelse" in _p for _p in _problems)
    assert any("hollow test test_nested_finally" in _p for _p in _problems)
    assert any("hollow test test_nested_constant" in _p for _p in _problems)
    assert any("hollow test test_nested_generic" in _p for _p in _problems)
    assert not any("hollow test test_builtins_value_error" in _p
                   for _p in _problems)
    assert not any("hollow test test_tuple_negative" in _p
                   for _p in _problems)
    assert any("hollow test test_multi_handler" in _p for _p in _problems)
    assert not any("hollow test test_live_then_swallowed" in _p
                   for _p in _problems)
    assert any("hollow test test_tuple_reversed" in _p for _p in _problems)
    assert any("hollow test test_handlers_reversed" in _p
               for _p in _problems)
    assert _orig_spec_ids is not None


def test_verify_registry_hollow_try_star(tmp_path, monkeypatch):
    """except* AssertionError swallows asserts on 3.11+ (R248 F3)."""
    import sys

    import pytest

    if sys.version_info < (3, 11):
        pytest.skip("except* requires Python 3.11+")
    import wisdom.conformance as _conf

    _tests = tmp_path / "tests"
    _tests.mkdir(parents=True)
    (_tests / "test_trystar.py").write_text(
        "def test_try_star():\n"
        "    try:\n"
        "        assert 1 == 2\n"
        "    except* AssertionError:\n"
        "        pass\n")
    monkeypatch.setattr(_conf, "spec_ids", lambda root: ["C-990020"])
    monkeypatch.setitem(_conf.SHIPPED, "C-990020", "test_try_star")
    _ok, _problems = _conf.verify_registry(tmp_path)
    assert any("hollow test test_try_star" in _p for _p in _problems)


def test_verify_registry_missing_loop_legs(tmp_path, monkeypatch):
    """Absent mapped tests reported per leg (R255 F1)."""
    import wisdom.conformance as _conf

    _tests = tmp_path / "tests"
    _tests.mkdir(parents=True)
    (_tests / "test_m.py").write_text(
        "def test_present_shipped():\n"
        "    assert 1 == 1\n"
        "def test_present_partial():\n"
        "    assert 1 == 1\n")
    monkeypatch.setattr(
        _conf, "spec_ids",
        lambda root: ["C-990040", "C-990041", "C-990042", "C-990043"])
    monkeypatch.setattr(_conf, "SHIPPED",
                        {"C-990040": "test_present_shipped",
                         "C-990041": "test_absent_shipped"})
    monkeypatch.setattr(_conf, "PARTIAL",
                        {"C-990042": ("test_present_partial", "x"),
                         "C-990043": ("test_absent_partial", "x")})
    monkeypatch.setattr(_conf, "DEFERRED", {})
    _ok, _problems = _conf.verify_registry(tmp_path)
    assert not _ok
    assert any("C-990041 -> test_absent_shipped missing" in _p
               for _p in _problems)
    assert any("C-990043 -> test_absent_partial missing" in _p
               for _p in _problems)
    assert not any("C-990040" in _p for _p in _problems)
    assert not any("C-990042" in _p for _p in _problems)
    _ok2, _problems2 = _conf.verify_registry(str(tmp_path))
    assert not any("root must be a path" in _p for _p in _problems2)
    assert any("C-990041 -> test_absent_shipped missing" in _p
               for _p in _problems2)


def test_verify_registry_integrity_survives_unreadable(tmp_path, monkeypatch):
    """Integrity runs despite unreadable sibling (R255 F2)."""
    import wisdom.conformance as _conf

    _tests = tmp_path / "tests"
    _tests.mkdir(parents=True)
    (_tests / "test_hollow.py").write_text(
        "def test_hollow_mapped():\n"
        "    pass\n"
        "def test_hollow_mapped2():\n"
        "    pass\n")
    (_tests / "test_bad.py").write_bytes(b"\x00def test_x(): pass\n")
    monkeypatch.setattr(_conf, "spec_ids",
                        lambda root: ["C-990050", "C-990051"])
    monkeypatch.setattr(_conf, "SHIPPED",
                        {"C-990050": "test_hollow_mapped"})
    monkeypatch.setattr(_conf, "PARTIAL",
                        {"C-990051": ("test_hollow_mapped2", "x")})
    monkeypatch.setattr(_conf, "DEFERRED", {})
    _ok, _problems = _conf.verify_registry(tmp_path)
    assert not _ok
    assert any("unreadable test file" in _p for _p in _problems)
    assert any("suppressed" in _p for _p in _problems)
    assert any("hollow test test_hollow_mapped" in _p for _p in _problems)
    assert any("2 mapped-test checks suppressed" in _p for _p in _problems)
    assert not any("missing" in _p for _p in _problems)


def test_verify_registry_integrity_partial_leg(tmp_path, monkeypatch):
    """Hollow PARTIAL-mapped test flagged via integrity (R256 F1)."""
    import wisdom.conformance as _conf

    _tests = tmp_path / "tests"
    _tests.mkdir(parents=True)
    (_tests / "test_m.py").write_text(
        "def test_ok_shipped():\n"
        "    assert 1 == 1\n"
        "def test_hollow_partial():\n"
        "    pass\n")
    monkeypatch.setattr(_conf, "spec_ids",
                        lambda root: ["C-990060", "C-990061"])
    monkeypatch.setattr(_conf, "SHIPPED",
                        {"C-990060": "test_ok_shipped"})
    monkeypatch.setattr(_conf, "PARTIAL",
                        {"C-990061": ("test_hollow_partial", "x")})
    monkeypatch.setattr(_conf, "DEFERRED", {})
    _ok, _problems = _conf.verify_registry(tmp_path)
    assert not _ok
    assert any("hollow test test_hollow_partial" in _p for _p in _problems)
    assert not any("hollow test test_ok_shipped" in _p for _p in _problems)
    assert not any("missing" in _p for _p in _problems)


def test_verify_registry_overlap_deferred_conjuncts(tmp_path, monkeypatch):
    """SHIPPED∩DEFERRED and PARTIAL∩DEFERRED overlaps reported (R256 F2)."""
    import wisdom.conformance as _conf

    for _tag, _shipped, _partial in (
            ("sd", {"C-990070": "test_ok"}, {}),
            ("pd", {}, {"C-990070": ("test_ok", "x")})):
        _root = tmp_path / _tag
        (_root / "tests").mkdir(parents=True)
        (_root / "tests" / "test_ok.py").write_text(
            "def test_ok():\n    assert 1 == 1\n")
        monkeypatch.setattr(_conf, "spec_ids", lambda root: ["C-990070"])
        monkeypatch.setattr(_conf, "SHIPPED", _shipped)
        monkeypatch.setattr(_conf, "PARTIAL", _partial)
        monkeypatch.setattr(_conf, "DEFERRED", {"C-990070": "WPx"})
        _ok, _problems = _conf.verify_registry(_root)
        assert not _ok, _tag
        assert any("mapped more than once" in _p for _p in _problems), _tag
