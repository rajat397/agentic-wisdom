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

# C-ID -> existing test function that asserts the behaviour today.
SHIPPED = {
    "C-102": "test_chain_detects_tamper",
    "C-104": "test_append_assigns_contiguous_tx_seq",
    "C-105": "test_duplicate_datom_is_noop",
    "C-106": "test_kill9_durability",
    "C-108": "test_datom_id_matches_spec_vector",
    "C-109": "test_missing_provenance_inputs_rejected",
    "C-110": "test_transaction_atomicity",
    "C-201": "test_untrusted_never_promoted",
    "C-202": "test_assistant_needs_corroboration",
    "C-205": "test_unknown_channel_fails_closed",
    "C-202b": "test_independence_same_source_ref_not_corroboration",
    "C-203": "test_correct_retracts_old_and_asserts_new",
    "C-206": "test_conflict_surfaced",
    "C-207": "test_additive_merge_unions_without_conflict",
    "C-207b": "test_additive_merge_refused_for_scalars",
    "C-212": "test_contradiction_demotes_belief",
    "C-209": "test_secret_screening",
    "C-301": "test_schema_fixtures_accept_reject_exactly",
    "C-302": "test_idempotent_replay",
    "C-302b": "test_receipt_survives_restart",
    "C-303": "test_idempotency_mismatch",
    "C-304": "test_checkpoint_trust_ceiling",
    "C-306": "test_recall_read_only",
    "C-307": "test_handoff_six_fields",
    "C-308": "test_handoff_budget_too_small",
    "C-311": "test_forget_idempotent",
    "C-313": "test_every_appendix_b_code_has_exit_and_retriable",
    "C-401": "test_recall_respects_budget",
    "C-402": "test_recall_mandatory_payload",
    "C-403": "test_tier_always_is_wisdom_only",
    "C-407": "test_cursor_resume",
    "C-407b": "test_cursor_tampered",
    "C-605": "test_imported_trust_capped_until_endorsed",
    "C-605b": "test_import_requires_owner",
    "C-605c": "test_endorse_errors",
    "C-703": "test_harness_simulator_fires_boundaries_within_deadline",
    "C-801": "test_c801_reexport_and_parent_tx",
    "C-802": "test_verify_detects_tamper",
    "C-805": "test_imported_trust_capped_until_endorsed",
    "C-905": "test_project_isolation_canary",
}

# Partial coverage: a test exists but does not yet assert the full normative
# procedure. Owners finish them in the named WP.
PARTIAL = {
    "C-103": ("test_fts_rebuild_digest", "WP8"),        # digest = fts_doc rows, not FTS internals
    "C-107": ("test_as_of_tx_sees_retracted_item", "WP4"),  # as_of_tx only, not as_of_valid/(t,s)
    "C-210": ("test_untrusted_renders_quote_only", "WP4"),  # no page nonce yet
    "C-309": ("test_wisdom_requires_owner", "WP2"),     # W1-W7 incomplete
}

# Deferred to owning work packages (docs/24).
DEFERRED = {
    "C-101": "WP1", "C-204": "WP10", "C-208": "WP4", "C-211": "WP4", "C-305": "WP3", "C-309b": "WP2", "C-310": "WP5",
    "C-312": "WP7", "C-314": "WP5", "C-315": "WP3",
    "C-404": "WP4", "C-405": "WP4", "C-406": "WP4", "C-408": "WP4",
    "C-409": "WP4", "C-410": "WP4",
    "C-501": "WP5", "C-502": "WP5", "C-503": "WP5", "C-504": "WP5",
    "C-505": "WP5", "C-506": "WP5", "C-507": "WP5",
    "C-601": "WP6", "C-602": "WP6", "C-603": "WP6", "C-604": "WP6", "C-606": "WP6",
    "C-701": "WP8", "C-702": "WP8", "C-704": "WP7", "C-705": "WP1", "C-706": "WP8",
    "C-803": "WP13", "C-804": "WP1",
    "C-901": "WP8", "C-902": "WP8", "C-903": "WP8", "C-904": "WP8",
}

CLASSES = {"core": "ABCD", "profile": "G", "extended": "EFH", "wire": "I"}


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
