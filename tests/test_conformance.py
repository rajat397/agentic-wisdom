"""Conformance registry (WP1): every spec section-15 C-ID is shipped, partial, or
explicitly deferred to an owning work package. Pending never renders as pass:
the meta-tests below fail if a C-ID is unmapped, double-mapped, or mapped to a
test that does not exist.
"""

import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-23T00:00:00.000000Z"

from wisdom.conformance import CLASSES, DEFERRED, PARTIAL, SHIPPED



def _spec_ids():
    text = (ROOT / "docs" / "09-protocol-spec.md").read_text()
    section15 = text.split("## 15. Conformance")[1].split("## 16.")[0]
    return sorted(set(re.findall(r"\*\*(C-\d+[a-z]?)\b", section15)))


def _test_names():
    names = set()
    for path in (ROOT / "tests").glob("test_*.py"):
        names.update(re.findall(r"def (test_[a-z_0-9]+)", path.read_text()))
    return names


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
