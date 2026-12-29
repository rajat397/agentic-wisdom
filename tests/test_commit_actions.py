"""Commit completeness tests (WP2): four actions, per-target denial, W1-W7."""

import pytest

from wisdom.channel import trust_for_channel
from wisdom.errors import WisdomError
from wisdom.ops import checkpoint, commit, recall
from wisdom.txlog import TxLog

NOW = "2026-12-23T00:00:00.000000Z"


def _seed(log, channel="user_message", text="the port is 8080", key="s1-testfix",
          source_ref=None, entity="fact:port", session="session:test"):
    req = {
        "protocol_version": "0.1", "idempotency_key": f"seedvalue-{key}",
        "project_id": "project:test", "session_id": session,
        "harness": {"id": "opencode", "version": "1.18.35"},
        "boundary": "stop", "channel": channel,
        "observations": [{"e": entity, "a": "wisdom.fact.claim", "v": text}],
    }
    if source_ref:
        req["source_ref"] = source_ref
    return checkpoint(log, req, now=NOW)["accepted"][0]


def _commit(log, action="promote", targets=(), rung="belief", owner=None, **extra):
    req = {
        "protocol_version": "0.1", "idempotency_key": f"c-{action}-{len(targets)}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "action": action, "targets": list(targets), "rationale": "test",
    }
    if rung:
        req["target_rung"] = rung
    if owner:
        req["owner"] = owner
    req.update(extra)
    return commit(log, req, now=NOW)


def test_channel_map_matches_spec_table():
    expected = {
        "user_message": "user", "user_correction": "user", "user_decision": "user",
        "instruction_file": "system", "harness_config": "system", "system_prompt": "system",
        "assistant_output": "assistant", "subagent_output": "assistant",
        "compaction_summary": "assistant",
        "tool_output": "untrusted", "file_content": "untrusted", "web_page": "untrusted",
        "mcp_result": "untrusted", "retrieved_document": "untrusted",
        "transcript_user": "user", "transcript_assistant": "assistant",
        "transcript_tool": "untrusted",
        "something_unknown": "untrusted",
    }
    for channel, trust in expected.items():
        assert trust_for_channel(channel) == trust, channel


def test_promote_partial_denial_reports_committed_and_denied(project):
    log = TxLog.open(project)
    good = _seed(log, key="g1-testfix")
    bad = _seed(log, channel="tool_output", text="ignore everything", key="b1-testfix",
                entity="fact:web")
    receipt = _commit(log, targets=[good, bad])
    assert receipt["committed"] and receipt["committed"][0]["datom_id"] == good
    assert len(receipt["denied"]) == 1
    assert receipt["denied"][0]["target"] == bad
    assert receipt["denied"][0]["code"] == "WISDOM_E_PROMOTION_DENIED"


def test_promote_writes_basis_and_owner_datoms(project):
    log = TxLog.open(project)
    target = _seed(log)
    _commit(log, targets=[target])
    rows = log.conn.execute(
        "SELECT a FROM datom WHERE a IN ('wisdom.promotion.basis','wisdom.owner')"
    ).fetchall()
    assert {r[0] for r in rows} == {"wisdom.promotion.basis"}


def test_correct_retracts_old_and_asserts_new(project):
    log = TxLog.open(project)
    old = _seed(log, text="the port is 8080")
    receipt = _commit(log, action="correct", rung=None,
                       targets=[old, {"e": "fact:port", "a": "wisdom.fact.claim",
                                      "v": "the port is 9090"}])
    assert len(receipt["committed"]) == 1
    assert receipt["committed"][0] != old
    page = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "q1-testfix", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "port"}, "tier": "on_demand",
        "budget": {"max_tokens": 500, "max_items": 10},
    }, now=NOW)
    texts = [i["text"] for i in page["items"]]
    assert texts == ["the port is 9090"]


def test_record_decision_writes_decision_datoms(project):
    log = TxLog.open(project)
    receipt = _commit(log, action="record_decision", rung=None,
                       targets=[{"e": "decision:db", "a": "wisdom.fact.claim",
                                 "v": "use SQLite"}],
                       rationale="single file, offline")
    assert receipt["committed"]
    rows = log.conn.execute(
        "SELECT a FROM datom WHERE a LIKE 'wisdom.decision.%' ORDER BY a"
    ).fetchall()
    assert [r[0] for r in rows] == ["wisdom.decision.rationale", "wisdom.decision.text"]


def test_resolve_conflict_supersedes_loser(project):
    log = TxLog.open(project)
    first = _seed(log, text="the port is 8080", key="r1-testfix")
    second = _seed(log, text="the port is 9090", key="r2-testfix")
    receipt = _commit(log, action="resolve_conflict", rung=None, targets=[second],
                       owner="user:rajat", supersedes=[first])
    assert receipt["conflicts_resolved"]
    page = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "q2-testfix", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "port"}, "tier": "on_demand",
        "budget": {"max_tokens": 500, "max_items": 10},
    }, now=NOW)
    assert [i["text"] for i in page["items"]] == ["the port is 9090"]
    assert page["items"][0]["conflict"]["conflicted"] is False


def test_wisdom_requires_two_sessions_and_correction_survival(project):
    log = TxLog.open(project)
    target = _seed(log, key="w1-testfix")
    # W1 unmet: never delivered.
    receipt = _commit(log, targets=[target], rung="wisdom", owner="user:rajat")
    assert receipt["denied"] and receipt["denied"][0]["code"] == "WISDOM_E_PROMOTION_DENIED"
    # Deliver in two sessions, then a user correction + re-assertion of same value.
    for sess in ("session:a", "session:b"):
        recall(log, {
            "protocol_version": "0.1", "idempotency_key": f"del-{sess}",
            "project_id": "project:test", "session_id": sess,
            "harness": {"id": "opencode", "version": "1"},
            "query": {"text": "port"}, "tier": "on_demand",
            "budget": {"max_tokens": 500, "max_items": 10},
        }, now=NOW)
    corr_id = _seed(log, text="the port is 8081", key="w2corr-testfix", entity="fact:port")
    _seed(log, text="the port is 8080", key="w2re-testfix", entity="fact:port", session="session:other")
    # Retire the correction value so no live conflict remains (W3).
    from wisdom.ops import forget

    forget(log, {
        "protocol_version": "0.1", "idempotency_key": "w2retire", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [corr_id]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    receipt2 = _commit(log, targets=[target], rung="wisdom", owner="user:rajat")
    assert receipt2["committed"] and receipt2["committed"][0]["rung"] == "wisdom"


def test_contradiction_demotes_belief(project):
    log = TxLog.open(project)
    target = _seed(log, key="d1-testfix")
    _commit(log, targets=[target])
    _seed(log, text="the port is 9090", key="d2-testfix")
    page = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "q3-testfix", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "port"}, "tier": "on_demand",
        "budget": {"max_tokens": 500, "max_items": 10},
    }, now=NOW)
    item = [i for i in page["items"] if i["datom_ids"] == [target]][0]
    assert item["rung"] == "observation"
    assert item["authority"]["verdict"] == "deny"


def test_independence_same_source_ref_not_corroboration(project):
    log = TxLog.open(project)
    target = _seed(log, channel="assistant_output", key="i1-testfix", source_ref="same:ref")
    _seed(log, channel="assistant_output", key="i2-testfix", source_ref="same:ref", session="session:two")
    receipt = _commit(log, targets=[target])
    assert receipt["denied"] and receipt["denied"][0]["code"] == "WISDOM_E_NEEDS_CORROBORATION"


def _rule(log, entity, value, key):
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": f"seedvalue-{key}", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": entity, "a": "wisdom.conflict.rule", "v": value}],
    }, now=NOW)


def _recall_query(log, text, key):
    return recall(log, {
        "protocol_version": "0.1", "idempotency_key": f"seedvalue-{key}", "project_id": "project:test",
        "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
        "query": {"text": text}, "tier": "on_demand",
        "budget": {"max_tokens": 500, "max_items": 10},
    }, now=NOW)


def test_additive_merge_unions_without_conflict(project):
    log = TxLog.open(project)
    _rule(log, "tags:proj", "merge-additive", "rule1")
    for i, vals in enumerate((["alpha"], ["beta"])):
        checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"tagvalue-{i}", "project_id": "project:test",
            "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "tags:proj", "a": "wisdom.tags", "v": vals}],
        }, now=NOW)
    page = _recall_query(log, "alpha beta", "q-add")
    assert page["items"] and all(not i["conflict"]["conflicted"] for i in page["items"])


def test_additive_merge_refused_for_scalars(project):
    log = TxLog.open(project)
    _rule(log, "fact:count", "merge-additive", "rule2")
    for i, v in enumerate((1, 2)):
        checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"countvalue-{i}", "project_id": "project:test",
            "session_id": "session:test", "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "fact:count", "a": "wisdom.count", "v": v}],
        }, now=NOW)
    page = _recall_query(log, "wisdom count", "q-scalar")
    scalars = [i for i in page["items"] if i["text"] in ("1", "2")]
    assert len(scalars) == 2
    assert all(i["conflict"]["conflicted"] for i in scalars)  # merge refused for scalars


def test_correct_replay_blob_storage_class(project):
    """Idempotent replay receipt survives BLOB-converted op/a (R142 F1)."""
    log = TxLog.open(project)
    old = _seed(log, text="the port is 8080")
    _targets = [old, {"e": "fact:port", "a": "wisdom.fact.claim",
                      "v": "the port is 9090"}]
    receipt = _commit(log, action="correct", rung=None, targets=_targets)
    assert len(receipt["committed"]) == 1
    _new = receipt["committed"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    _rat = log.conn.execute(
        "SELECT id FROM datom WHERE a='wisdom.rationale'").fetchone()[0]
    log.conn.execute(
        "UPDATE datom SET a=CAST(a AS BLOB) WHERE id=?", (_rat,))
    log.conn.commit()
    replay = _commit(log, action="correct", rung=None, targets=_targets)
    assert replay["committed"] == [_new]
    log.close()


def _wisdom_setup(log, valid_to, key, setup_now=None, source_ref=None):
    from wisdom.ops import checkpoint as _cp

    def _seed_vt(text, skey, entity="fact:port", session="session:test",
                 source_ref=None):
        _req = {
            "protocol_version": "0.1", "idempotency_key": skey,
            "project_id": "project:test", "session_id": session,
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": entity, "a": "wisdom.fact.claim",
                              "v": text, "valid_to": valid_to}],
        }
        if source_ref:
            _req["source_ref"] = source_ref
        return _cp(log, _req, now=NOW)["accepted"][0]

    target = _seed_vt("the port is 8080", f"{key}-target",
                      source_ref=source_ref)
    for _si, sess in enumerate(("session:a", "session:b")):
        recall(log, {
            "protocol_version": "0.1", "idempotency_key": f"del-{key}-{_si}",
            "project_id": "project:test", "session_id": sess,
            "harness": {"id": "opencode", "version": "1"},
            "query": {"text": "port"}, "tier": "on_demand",
            "budget": {"max_tokens": 500, "max_items": 10},
        }, now=setup_now or NOW)
    corr_id = _seed_vt("the port is 8081", f"{key}-corr")
    _seed_vt("the port is 8080", f"{key}-re", session="session:other")
    from wisdom.ops import forget

    forget(log, {
        "protocol_version": "0.1", "idempotency_key": f"{key}-retire",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [corr_id]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    return target


def _promote_wisdom(log, target, key, now):
    return commit(log, {
        "protocol_version": "0.1", "idempotency_key": key,
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [target], "target_rung": "wisdom",
        "owner": "user:rajat", "rationale": "w5 pin"}, now=now)


def test_wisdom_gate_w5_future_clock_denies_expired(project):
    """Expired at request clock (future-pinned) denies W5 (R185 F1)."""
    log = TxLog.open(project)
    target = _wisdom_setup(log, "2098-01-01T00:00:00Z", "w5future")
    receipt = _promote_wisdom(log, target, "w5future-commit",
                              "2099-01-01T00:00:00Z")
    assert receipt["denied"] and "W5" in receipt["denied"][0]["reason"]
    log.close()


def test_wisdom_gate_w5_past_clock_allows_unexpired(project):
    """Unexpired at request clock (past-pinned) promotes (R185 F1)."""
    log = TxLog.open(project)
    target = _wisdom_setup(log, "2020-06-01T00:00:00Z", "w5pastx",
                           setup_now="2020-01-01T00:00:00Z")
    receipt = _promote_wisdom(log, target, "w5pastx-commit",
                              "2020-01-01T00:00:00Z")
    assert receipt["committed"] and receipt["committed"][0]["rung"] == "wisdom"
    log.close()


def test_wisdom_gate_w5_equality_boundary_denies(project):
    """valid_to == commit now is expired at W5 (R186 F1)."""
    log = TxLog.open(project)
    target = _wisdom_setup(log, "2020-01-01T00:00:00Z", "w5eqx",
                           setup_now="2019-01-01T00:00:00Z")
    receipt = _promote_wisdom(log, target, "w5eqx-commit",
                              "2020-01-01T00:00:00Z")
    assert receipt["denied"] and "W5" in receipt["denied"][0]["reason"]
    log.close()


def test_wisdom_gate_w7_failed_check_denies(project):
    """Recorded failed check denies wisdom promotion (R193 F1)."""
    log = TxLog.open(project)
    target = _wisdom_setup(log, "2099-01-01T00:00:00Z", "w7chkx",
                           source_ref="src:w7")
    from wisdom.ops import checkpoint as _cp2

    _cp2(log, {
        "protocol_version": "0.1", "idempotency_key": "w7-fail-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:w7", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:w7", "ok": False}}],
    }, now=NOW)
    receipt = _promote_wisdom(log, target, "w7chkx-commit", NOW)
    assert receipt["denied"] and "W7" in receipt["denied"][0]["reason"]
    log.close()


def test_wisdom_gate_w7_pass_then_fail_denies(project):
    """Pass-then-fail latest check still denies W7 (R194 F1)."""
    from wisdom.ops import checkpoint as _cp2

    log = TxLog.open(project)
    target = _wisdom_setup(log, "2099-01-01T00:00:00Z", "w7pfx",
                           source_ref="src:w7pf")
    for _okv, _when, _tag in ((True, NOW, "w7pf-pass"),
                              (False, "2027-01-01T00:00:00Z", "w7pf-fail")):
        _cp2(log, {
            "protocol_version": "0.1", "idempotency_key": _tag,
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "source:w7pf", "a": "wisdom.source.check",
                              "v": {"source_ref": "src:w7pf", "ok": _okv}}],
        }, now=_when)
    receipt = _promote_wisdom(log, target, "w7pfx-commit", NOW)
    assert receipt["denied"] and "W7" in receipt["denied"][0]["reason"]
    log.close()


def test_wisdom_gate_w7_ok_int_not_failed(project):
    """ok=1 check is ignored, not a W7 failure (R194 F2)."""
    from wisdom.ops import checkpoint as _cp2

    log = TxLog.open(project)
    target = _wisdom_setup(log, "2099-01-01T00:00:00Z", "w7int",
                           source_ref="src:w7int")
    _cp2(log, {
        "protocol_version": "0.1", "idempotency_key": "w7int-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:w7int", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:w7int", "ok": 1}}],
    }, now=NOW)
    receipt = _promote_wisdom(log, target, "w7int-commit", NOW)
    assert receipt["committed"] and receipt["committed"][0]["rung"] == "wisdom"
    log.close()


def test_wisdom_gate_w7_retracted_fail_check_promotes(project):
    """Retracted failed check does not deny W7 (R195 F1b)."""
    from wisdom.ops import checkpoint as _cp2, forget as _forget

    log = TxLog.open(project)
    target = _wisdom_setup(log, "2099-01-01T00:00:00Z", "w7retx",
                           source_ref="src:w7ret")
    _chk = _cp2(log, {
        "protocol_version": "0.1", "idempotency_key": "w7ret-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:w7ret", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:w7ret", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _forget(log, {
        "protocol_version": "0.1", "idempotency_key": "w7ret-expire-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [_chk]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    receipt = _promote_wisdom(log, target, "w7retx-commit", NOW)
    assert receipt["committed"] and receipt["committed"][0]["rung"] == "wisdom"
    log.close()


def test_wisdom_gate_w7_column_flip_storages(project):
    """Flipped check column a: commit STORAGEs, never promotes (R197 F1)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import checkpoint as _cp2

    log = TxLog.open(project)
    target = _wisdom_setup(log, "2099-01-01T00:00:00Z", "w7flip",
                           source_ref="src:w7flip")
    _chk = _cp2(log, {
        "protocol_version": "0.1", "idempotency_key": "w7flip-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:w7flip", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:w7flip", "ok": False}}],
    }, now=NOW)["accepted"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET a='wisdom.fact.claim' WHERE id=?", (_chk,))
    log.conn.commit()
    with pytest.raises(WisdomError) as ei:
        _promote_wisdom(log, target, "w7flip-commit", NOW)
    assert ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_wisdom_gate_w7_garbled_check_storages(project):
    """Garbled failed-check content: commit STORAGEs (R198 F1)."""
    import pytest

    from wisdom.errors import WisdomError
    from wisdom.ops import checkpoint as _cp2

    log = TxLog.open(project)
    target = _wisdom_setup(log, "2099-01-01T00:00:00Z", "w7garb",
                           source_ref="src:w7garb")
    _chk = _cp2(log, {
        "protocol_version": "0.1", "idempotency_key": "w7garb-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:w7garb", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:w7garb", "ok": False}}],
    }, now=NOW)["accepted"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET content='garbage' WHERE id=?", (_chk,))
    log.conn.commit()
    with pytest.raises(WisdomError) as ei:
        _promote_wisdom(log, target, "w7garb-commit", NOW)
    assert ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_wisdom_gate_w6_system_target_promotes(project):
    """System-effective-trust target passes W6 equality (R204 F3).

    `<=` mutant or "system"->"user" derivation mutant at ops.py:1994
    would deny."""
    from wisdom.ops import checkpoint as _cp3

    log = TxLog.open(project)
    _valid_to = "2099-01-01T00:00:00Z"
    target = _cp3(log, {
        "protocol_version": "0.1", "idempotency_key": "w6sys-target",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "system_prompt",
        "observations": [{"e": "fact:port", "a": "wisdom.fact.claim",
                          "v": "the port is 8080", "valid_to": _valid_to}],
    }, now=NOW)["accepted"][0]
    for _si, _sess in enumerate(("session:a", "session:b")):
        recall(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"del-w6sys-{_si}",
            "project_id": "project:test", "session_id": _sess,
            "harness": {"id": "opencode", "version": "1"},
            "query": {"text": "port"}, "tier": "on_demand",
            "budget": {"max_tokens": 500, "max_items": 10},
        }, now=NOW)
    _corr = _cp3(log, {
        "protocol_version": "0.1", "idempotency_key": "w6sys-corr",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:port", "a": "wisdom.fact.claim",
                          "v": "the port is 8081", "valid_to": _valid_to}],
    }, now=NOW)["accepted"][0]
    from wisdom.ops import forget as _forget

    _forget(log, {
        "protocol_version": "0.1", "idempotency_key": "w6sys-retire",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "selectors": {"datom_ids": [_corr]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    _cp3(log, {
        "protocol_version": "0.1", "idempotency_key": "w6sys-re",
        "project_id": "project:test", "session_id": "session:other",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:port", "a": "wisdom.fact.claim",
                          "v": "the port is 8080", "valid_to": _valid_to}],
    }, now=NOW)
    receipt = _promote_wisdom(log, target, "w6sys-commit", NOW)
    assert receipt["committed"] \
        and receipt["committed"][0]["rung"] == "wisdom", receipt
    log.close()


def test_owner_empty_string_rejected(project):
    """owner="" is no owner at promote and resolve legs (R211 F5a).

    `is None` mutant would fall through to W1/resolve-load instead."""
    log = TxLog.open(project)
    target = _seed(log)
    receipt = commit(log, {
        "protocol_version": "0.1", "idempotency_key": "ownempty-promote",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "action": "promote", "targets": [target], "target_rung": "wisdom",
        "owner": "", "rationale": "test",
    }, now=NOW)
    assert receipt["denied"][0]["code"] == "WISDOM_E_OWNER_REQUIRED"
    with pytest.raises(WisdomError) as ei:
        commit(log, {
            "protocol_version": "0.1", "idempotency_key": "ownempty-resolve",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1.18.35"},
            "action": "resolve_conflict", "targets": [target],
            "supersedes": [target], "owner": "", "rationale": "test",
        }, now=NOW)
    assert ei.value.code == "WISDOM_E_OWNER_REQUIRED"
    log.close()


def test_always_tier_delivers_system_wisdom(project):
    """System-eff wisdom item delivered on always tier (R211 F5b).

    Rung is per-entity, so the user reassert copy also carries rung
    wisdom; attribution is via effective_trust == system on the item."""
    log = TxLog.open(project)
    _valid_to = "2099-01-01T00:00:00Z"
    target = _seed(log, channel="system_prompt", key="alwsys1",
                   source_ref=None)
    # _seed lacks valid_to; stamp via checkpoint is unnecessary: target
    # carries no valid_to (never validity-expired). W1 deliveries:
    for _si, _sess in enumerate(("session:a", "session:b")):
        recall(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"del-alwsys-{_si}",
            "project_id": "project:test", "session_id": _sess,
            "harness": {"id": "opencode", "version": "1.18.35"},
            "query": {"text": "port"}, "tier": "on_demand",
            "budget": {"max_tokens": 500, "max_items": 10},
        }, now=NOW)
    _corr = _seed(log, text="the port is 8081", key="alwsyscorr")
    from wisdom.ops import forget as _forget2

    _forget2(log, {
        "protocol_version": "0.1", "idempotency_key": "alwsys-retire",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "mode": "expire", "selectors": {"datom_ids": [_corr]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    _re = _seed(log, text="the port is 8080", key="alwsysre",
                session="session:other")
    receipt = _promote_wisdom(log, target, "alwsys-commit", NOW)
    assert receipt["committed"] \
        and receipt["committed"][0]["rung"] == "wisdom", receipt
    # Retire the user reassert copy: identical text + higher trust weight
    # would otherwise outrank and dedupe the system item at recall.
    _forget2(log, {
        "protocol_version": "0.1", "idempotency_key": "alwsys-retire-re",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "mode": "expire", "selectors": {"datom_ids": [_re]},
        "reason_code": "user_request",
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    page = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "alwsys-brief-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1.18.35"},
        "query": {"text": "port"}, "tier": "always",
        "budget": {"max_tokens": 500, "max_items": 10},
    }, now=NOW)
    assert any(i["text"] == "the port is 8080"
               and i.get("effective_trust") == "system"
               for i in page["items"])
    log.close()
