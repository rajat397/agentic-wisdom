"""WP4 S1 RED tests: freshness 5-state (spec 8.10), authority truth table
(8.7/C-208), mandatory payload (10.7), expired exclusion (10.3/11.1)."""
import json

from wisdom.ops import checkpoint, commit, recall
from wisdom.paging import authority_for, freshness_of
from wisdom.txlog import TxLog

NOW = "2026-12-25T00:00:00.000000Z"


def _seed(log, text="the port is 8080", key="s1", entity="fact:port",
          valid_from=None, valid_to=None, channel="user_message",
          session="session:test"):
    obs = {"e": entity, "a": "wisdom.fact.claim", "v": text}
    if valid_from:
        obs["valid_from"] = valid_from
    if valid_to:
        obs["valid_to"] = valid_to
    return checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": f"wp4-seed-{key}",
        "project_id": "project:test", "session_id": session,
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": channel, "observations": [obs],
    }, now=NOW)["accepted"][0]


def _recall(log, text="port", **over):
    req = {
        "protocol_version": "0.1", "idempotency_key": "wp4-recall-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": text}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }
    req.update(over)
    return recall(log, req, now=NOW)


# --- freshness_of: one test per normative row (8.10) ---

def test_freshness_expired_row():
    f = freshness_of("2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z", NOW)
    assert f["state"] == "expired"


def test_freshness_stale_ttl_row():
    f = freshness_of(None, None, NOW, tx_time="2026-01-01T00:00:00Z",
                     ttl_days=90, last_corroboration="2026-01-01T00:00:00Z")
    assert f["state"] == "stale"


def test_freshness_unverified_row():
    f = freshness_of("2026-12-01T00:00:00Z", None, NOW, source_ref="src:x")
    assert f["state"] == "unverified"


def test_freshness_unknown_rows():
    assert freshness_of(None, None, NOW)["state"] == "unknown"
    assert freshness_of("2027-01-01T00:00:00Z", None, NOW)["state"] == "unknown"


def test_freshness_fresh_row_and_precedence():
    f = freshness_of("2026-12-01T00:00:00Z", "2027-06-01T00:00:00Z", NOW)
    assert f["state"] == "fresh"
    # expired outranks unverified; stale outranks unverified
    f = freshness_of("2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z", NOW,
                     source_ref="src:x")
    assert f["state"] == "expired"
    f = freshness_of(None, None, NOW, tx_time="2026-01-01T00:00:00Z",
                     ttl_days=7, source_ref="src:x")
    assert f["state"] == "stale"


# --- authority_for: exact truth table (8.7/C-208) ---

def test_authority_truth_table_exact():
    cases = [
        (("user", "fresh"), {"revoked": True},
         {"verdict": "deny", "reason_codes": ["revoked"], "may_rely": False}),
        (("user", "fresh"), {"conflicted": True},
         {"verdict": "deny", "reason_codes": ["conflicted"], "may_rely": False}),
        (("untrusted", "fresh"), {"rung": "wisdom"},
         {"verdict": "quote_only", "reason_codes": ["untrusted_channel"], "may_rely": False}),
        (("user", "fresh"), {"rung": "observation"},
         {"verdict": "caution", "reason_codes": ["observation_only"], "may_rely": False}),
        (("user", "stale"), {"rung": "belief"},
         {"verdict": "caution", "reason_codes": ["stale"], "may_rely": False}),
        (("user", "unknown"), {"rung": "belief"},
         {"verdict": "caution", "reason_codes": ["unknown_freshness"], "may_rely": False}),
        (("user", "expired"), {"rung": "belief"},
         {"verdict": "caution", "reason_codes": ["expired"], "may_rely": False}),
        (("user", "unverified"), {"rung": "belief"},
         {"verdict": "caution", "reason_codes": ["unverified_source"], "may_rely": False}),
        (("user", "fresh"), {"rung": "wisdom"},
         {"verdict": "rely", "reason_codes": [], "may_rely": True}),
    ]
    for (trust, state), kw, want in cases:
        got = authority_for(trust, state, **kw)
        assert got == want, (trust, state, kw, got)


# --- integration: payload + expired exclusion ---

def test_item_mandatory_payload_fields(project):
    log = TxLog.open(project)
    _seed(log)
    item = _recall(log)["items"][0]
    assert item["derived_summary"] is False  # 10.7 mandatory field
    assert item["freshness"]["tx_time"]
    assert item["freshness"]["age_seconds"] is not None
    assert item["authority"] == {"verdict": "caution",
                                  "reason_codes": ["observation_only"],
                                  "may_rely": False}


def test_expired_excluded_unless_included(project):
    log = TxLog.open(project)
    _seed(log, text="old port value", key="old", entity="fact:oldport",
          valid_from="2026-01-01T00:00:00Z", valid_to="2026-06-01T00:00:00Z")
    _seed(log, text="port value current", key="new", entity="fact:newport",
          valid_from="2026-12-01T00:00:00Z")
    page = _recall(log)
    assert [i["text"] for i in page["items"]] == ["port value current"]
    page2 = recall(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-recall-0002",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "query": {"text": "port"}, "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
        "include": {"expired": True},
    }, now=NOW)
    expired = [i for i in page2["items"] if i["text"] == "old port value"]
    assert len(expired) == 1
    assert expired[0]["freshness"]["state"] == "expired"
    # 8.7 order: observation (row 4) precedes freshness (row 5).
    assert expired[0]["authority"]["reason_codes"] == ["observation_only"]


def test_belief_promotion_reaches_rely(project):
    log = TxLog.open(project)
    tid = _seed(log, valid_from="2026-12-20T00:00:00Z")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-0001",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    item = _recall(log)["items"][0]
    assert item["rung"] == "belief"
    assert item["authority"]["verdict"] == "rely"
    assert item["authority"]["reason_codes"] == []


# --- WP4 S2: ranking (10.3) + dedupe (10.4) ---

def test_ranking_trust_weight_breaks_relevance_tie(project):
    # Identical shape/length -> BM25 ties -> relevance_norm equal -> trust decides.
    log = TxLog.open(project)
    _seed(log, text="port alpha one two three four", key="assistant1",
          entity="fact:a1", channel="assistant_output")
    _seed(log, text="port beta one two three four", key="user1",
          entity="fact:u1", channel="user_message")
    page = _recall(log)
    assert [i["text"] for i in page["items"]] == [
        "port beta one two three four", "port alpha one two three four"]


def test_shingle_dedupe_collapses_near_duplicates(project):
    log = TxLog.open(project)
    base = "port " + " ".join(f"w{i}" for i in range(19))
    _seed(log, text=base, key="dup1", entity="fact:d1")
    _seed(log, text=base + " extra", key="dup2", entity="fact:d2")
    page = _recall(log)
    assert len(page["items"]) == 1


def test_conflict_sides_never_collapse(project):
    log = TxLog.open(project)
    _seed(log, text="port value alpha beta gamma delta epsilon zeta", key="c1")
    _seed(log, text="port value alpha beta gamma delta epsilon zeta!", key="c2")
    page = _recall(log)
    assert len(page["items"]) == 2
    assert all(i["authority"]["verdict"] == "deny" for i in page["items"])


# --- Deferred-item completions: corroboration scan + source checks (8.10) ---

def _seed_at(log, text, key, entity, now, when, source_ref=None):
    req = {
        "protocol_version": "0.1", "idempotency_key": f"wp4-{key}",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": entity, "a": "wisdom.fact.claim", "v": text}],
    }
    if source_ref:
        req["source_ref"] = source_ref
    return checkpoint(log, req, now=when)["accepted"][0]


def test_corroboration_defeats_ttl_stale(project):
    log = TxLog.open(project)
    old = "2026-08-01T00:00:00.000000Z"
    tid = _seed_at(log, "port corroborated fact", "corr1", "fact:corr", NOW, old)
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-corr",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=old)
    # Independent user assert of the same value, different source_ref (8.10a).
    _seed_at(log, "port corroborated fact", "corr2", "fact:corr", NOW, NOW,
             source_ref="src:independent")
    # Delivery-level oracle is indirect (identical text dedupes to one item);
    # assert on the scan directly: candidate's last corroboration is Dec.
    from wisdom.ops import _corroboration_map, effective_trusts
    cand_seq, cand_tt = log.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t ON t.tx_seq = d.tx_seq"
        " WHERE d.id = ?", (tid,)).fetchone()
    cand = {"did": tid,
            "content": {"e": "fact:corr", "a": "wisdom.fact.claim",
                        "v": "port corroborated fact"},
            "provenance": {"source_ref": "src:candidate",
                           "harness_id": "opencode",
                           "channel": "user_message", "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": cand_seq}
    corr, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                 set(), set(), None, None, {cand_seq: cand_tt})
    assert corr[tid] == NOW


def test_source_check_clears_unverified(project):
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced fact", "src1", "fact:src", NOW, NOW,
                   source_ref="src:x")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-src",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    item = _recall(log)["items"][0]
    assert item["freshness"]["state"] == "unverified"
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-srccheck-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": True}}],
    }, now=NOW)
    item = _recall(log)["items"][0]
    assert item["freshness"]["state"] == "fresh"
    assert item["authority"]["verdict"] == "rely"


# --- WP4 review fixes (adversarial findings 1-10) ---

def test_cursor_expiry_from_request_clock(project):
    # exp must derive from request now, not a pinned past valid_time.
    log = TxLog.open(project)
    for i in range(2):
        _seed(log, text=f"port item {i}", key=f"ce{i}", entity=f"fact:ce{i}",
              valid_from="2025-01-01T00:00:00Z")
    page1 = _recall_raw(log, query={"text": "port"},
                        as_of={"valid_time": "2026-01-01T00:00:00Z"},
                        budget={"max_tokens": 2000, "max_items": 1})
    assert page1["cursor"]
    page2 = _recall_raw(log, idempotency_key="wp4-recall-9101",
                        query={"text": "port"},
                        as_of={"valid_time": "2026-01-01T00:00:00Z"},
                        budget={"max_tokens": 2000, "max_items": 1},
                        cursor=page1["cursor"])
    assert len(page2["items"]) == 1


def test_bogus_rung_rejected_at_write_and_ranker_safe(project):
    import pytest as _pt

    from wisdom.errors import WisdomError
    from wisdom.paging import rank_candidates
    log = TxLog.open(project)
    with _pt.raises(WisdomError):
        checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": "wp4-bogus-rung-1",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "fact:x", "a": "wisdom.rung", "v": "bogus"}],
        }, now=NOW)
    cand = {"did": "sha256:" + "0" * 64, "score": 1.0, "delivered": "x",
            "trust": "user", "fresh": {"state": "fresh"}}
    ranked, _ = rank_candidates([(cand, "bogus")], {}, {})
    assert ranked[0][0]["did"] == cand["did"]


def test_reserve_boundary_budget(project):
    import pytest as _pt

    from wisdom.errors import WisdomError
    log = TxLog.open(project)
    _seed(log)
    with _pt.raises(WisdomError) as err:
        _recall_raw(log, query={"text": "port"},
                    budget={"max_tokens": 32, "max_items": 5})
    assert err.value.code == "WISDOM_E_INVALID_BUDGET"
    page = _recall_raw(log, idempotency_key="wp4-recall-9103",
                       query={"text": "port"},
                       budget={"max_tokens": 500, "max_items": 5})
    assert page["budget"]["reserve"] == 64


def test_exact_dedupe_after_hard_filters(project):
    # assistant copy seeds first; trust_min=user must still deliver user copy.
    log = TxLog.open(project)
    _seed(log, text="port identical text", key="dd1", entity="fact:d1",
          channel="assistant_output")
    _seed(log, text="port identical text", key="dd2", entity="fact:d2",
          channel="user_message")
    page = _recall_raw(log, trust_min="user", query={"text": "port"})
    assert [i["provenance"]["channel"] for i in page["items"]] == ["user_message"]


def test_age_seconds_from_last_corroboration():
    f = freshness_of(None, None, NOW, tx_time="2026-01-01T00:00:00Z",
                     last_corroboration="2026-12-20T00:00:00Z", ttl_days=90)
    assert f["age_seconds"] == 5 * 86400


def test_superseded_ids_attached_to_winner(project):
    log = TxLog.open(project)
    first = _seed(log, text="the port is 8080", key="sup1", entity="fact:sp")
    second = _seed(log, text="the port is 9090", key="sup2", entity="fact:sp")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-9100",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "resolve_conflict", "targets": [second],
        "owner": "user:rajat", "supersedes": [first], "rationale": "test",
    }, now=NOW)
    item = _recall(log, text="port")["items"][0]
    assert item["text"] == "the port is 9090"
    assert first in item["datom_ids"]


def test_unknown_trust_uses_normative_code():
    got = authority_for("bogus", "fresh", rung="belief")
    assert got["reason_codes"] == ["untrusted_channel"]


def test_valid_time_unparseable_rejected(project):
    import pytest as _pt

    from wisdom.errors import WisdomError
    log = TxLog.open(project)
    _seed(log)
    with _pt.raises(WisdomError) as err:
        _recall_raw(log, query={"text": "port"},
                    as_of={"valid_time": "not-a-date"})
    assert err.value.code == "WISDOM_E_INVALID_REQUEST"


def test_cursor_legacy_and_watermark(project):
    import pytest as _pt

    from wisdom.errors import WisdomError
    from wisdom.paging import encode_cursor
    log = TxLog.open(project)
    for i in range(3):
        _seed(log, text=f"port legacy {i}", key=f"lg{i}", entity=f"fact:lg{i}")
    secret = log.conn.execute(
        "SELECT value FROM meta WHERE key='cursor_secret'").fetchone()[0]
    for _bad_o in ("1", True, 1.5, -1, ["x"]):
        _forged_o = encode_cursor(secret, {"q": "port", "o": _bad_o})
        with _pt.raises(WisdomError) as _err_o:
            _recall_raw(log, query={"text": "port"}, cursor=_forged_o)
        assert _err_o.value.code == "WISDOM_E_CURSOR"
    legacy = encode_cursor(secret, {"q": "port", "o": 1})
    page = _recall_raw(log, query={"text": "port"}, cursor=legacy)
    assert len(page["items"]) >= 1
    page1 = _recall_raw(log, idempotency_key="wp4-recall-9105",
                        query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 1})
    _seed(log, text="port legacy new", key="lgnew", entity="fact:lgnew")
    page2 = _recall_raw(log, idempotency_key="wp4-recall-9106",
                        query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 50},
                        cursor=page1["cursor"])
    assert all(i["text"] != "port legacy new" for i in page2["items"])


def test_attributes_and_kinds_selectors(project):
    log = TxLog.open(project)
    _seed(log, text="port attr item", key="ak1", entity="fact:ak")
    page = _recall_raw(log, query={"attributes": ["wisdom.fact.claim"]})
    assert [i["text"] for i in page["items"]] == ["port attr item"]
    page = _recall_raw(log, idempotency_key="wp4-recall-9108",
                       query={"kinds": ["session"]})
    assert page["items"] == []


def test_ttl_stale_end_to_end(project):
    log = TxLog.open(project)
    old = "2026-08-01T00:00:00.000000Z"
    tid = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-ttl-seed-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:ttl", "a": "wisdom.fact.claim",
                          "v": "port ageing fact",
                          "valid_from": "2026-08-01T00:00:00Z"}],
    }, now=old)["accepted"][0]
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-9101",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=old)
    item = [i for i in _recall(log)["items"] if i["text"] == "port ageing fact"][0]
    assert item["freshness"]["state"] == "stale"
    assert item["authority"]["reason_codes"] == ["stale"]


# --- WP4 S3: selectors, trust_min, caps, cursor v2, as_of_valid ---

def _recall_raw(log, **over):
    req = {
        "protocol_version": "0.1", "idempotency_key": "wp4-recall-9000",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "tier": "on_demand",
        "budget": {"max_tokens": 2000, "max_items": 50},
    }
    req.update(over)
    return recall(log, req, now=NOW)


def test_selectors_entities_and_rungs(project):
    log = TxLog.open(project)
    a = _seed(log, text="port alpha fact", key="sel1", entity="fact:a")
    _seed(log, text="port beta fact", key="sel2", entity="fact:b")
    page = _recall_raw(log, query={"entities": ["fact:a"]})
    assert [i["text"] for i in page["items"]] == ["port alpha fact"]
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-9000",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [a], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    page = _recall_raw(log, idempotency_key="wp4-recall-9001",
                       query={"rungs": ["belief"]})
    assert [i["text"] for i in page["items"]] == ["port alpha fact"]


def test_query_tier_budget_shape_required(project):
    import pytest as _pt

    from wisdom.errors import WisdomError
    log = TxLog.open(project)
    _seed(log)
    for over in ({"query": {}}, {"query": {"text": "port"}, "tier": None},
                 {"query": {"text": "port"}, "budget": None}):
        with _pt.raises(WisdomError) as err:
            _recall_raw(log, **over)
        assert err.value.code == "WISDOM_E_INVALID_REQUEST", over


def test_trust_min_filter(project):
    log = TxLog.open(project)
    _seed(log, text="port from user", key="tm1", entity="fact:tu")
    _seed(log, text="port from assistant", key="tm2", entity="fact:ta",
          channel="assistant_output")
    page = _recall_raw(log, trust_min="user", query={"text": "port"})
    assert [i["text"] for i in page["items"]] == ["port from user"]


def test_per_item_cap_drops_oversize_item(project):
    log = TxLog.open(project)
    _seed(log, text="port " + "x" * 400, key="cap1", entity="fact:big")
    _seed(log, text="port tiny", key="cap2", entity="fact:small")
    page = _recall_raw(log, query={"text": "port"},
                       budget={"max_tokens": 2000, "max_items": 50,
                               "per_item_max_tokens": 40})
    assert [i["text"] for i in page["items"]] == ["port tiny"]


def test_cursor_v2_expiry_and_query_mismatch(project):
    import pytest as _pt

    from wisdom.errors import WisdomError
    from wisdom.paging import encode_cursor
    log = TxLog.open(project)
    for i in range(3):
        _seed(log, text=f"port item {i}", key=f"cv{i}", entity=f"fact:cv{i}")
    page1 = _recall_raw(log, query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 1})
    assert page1["cursor"]
    secret = log.conn.execute(
        "SELECT value FROM meta WHERE key='cursor_secret'").fetchone()[0]
    payload = encode_cursor(secret, {})  # sanity: helper importable
    from wisdom.paging import decode_cursor
    decoded = decode_cursor(secret, page1["cursor"])
    assert "query_hash" in decoded and "exp" in decoded and "watermark" in decoded
    expired = encode_cursor(secret, {**decoded, "exp": 0})
    with _pt.raises(WisdomError) as err:
        _recall_raw(log, query={"text": "port"}, cursor=expired,
                    budget={"max_tokens": 2000, "max_items": 1})
    assert err.value.code == "WISDOM_E_CURSOR"
    with _pt.raises(WisdomError) as err:
        _recall_raw(log, idempotency_key="wp4-recall-9007",
                    query={"text": "other"}, cursor=page1["cursor"],
                    budget={"max_tokens": 2000, "max_items": 1})
    assert err.value.code == "WISDOM_E_CURSOR"


def test_as_of_valid_excludes_not_yet_valid(project):
    log = TxLog.open(project)
    _seed(log, text="port future fact", key="fv1", entity="fact:future",
          valid_from="2027-06-01T00:00:00Z")
    page = _recall_raw(log, query={"text": "port"},
                       as_of={"valid_time": "2026-12-01T00:00:00Z"})
    assert page["items"] == []
    page = _recall_raw(log, idempotency_key="wp4-recall-9009",
                       query={"text": "port"})
    assert [i["text"] for i in page["items"]] == ["port future fact"]
    assert page["items"][0]["freshness"]["state"] == "unknown"


# --- Review fixes: effective-trust corroboration, gated checks, liveness ---

def test_imported_corroborator_does_not_defeat_stale(tmp_path):
    # Local aged belief + corroborator imported from another log: recorded
    # trust is user but effective is assistant (D12 cap), so it must not
    # refresh freshness (mirrors _corroborated's effective-trust gate).
    from wisdom.portability import export_log, import_export
    old = "2026-08-01T00:00:00.000000Z"
    dst = TxLog.open(tmp_path / "dst")
    tid = checkpoint(dst, {
        "protocol_version": "0.1", "idempotency_key": "wp4-imp-seed-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:imp", "a": "wisdom.fact.claim",
                          "v": "port imported fact",
                          "valid_from": "2026-08-01T00:00:00Z"}],
    }, now=old)["accepted"][0]
    commit(dst, {
        "protocol_version": "0.1", "idempotency_key": "wp4-imp-commit-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=old)
    src = TxLog.open(tmp_path / "src")
    checkpoint(src, {
        "protocol_version": "0.1", "idempotency_key": "wp4-imp-seed-2",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "source_ref": "src:other",
        "observations": [{"e": "fact:imp", "a": "wisdom.fact.claim",
                          "v": "port imported fact"}],
    }, now=NOW)
    out = tmp_path / "exp"
    export_log(src, str(out))
    src.close()
    import_export(dst, str(out), role="owner", principal="user:rajat",
                  session="session:imp")
    from wisdom.ops import _corroboration_map, effective_trusts
    cand_seq, cand_tt = dst.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t ON t.tx_seq = d.tx_seq"
        " WHERE d.id = ?", (tid,)).fetchone()
    cand = {"did": tid,
            "content": {"e": "fact:imp", "a": "wisdom.fact.claim",
                        "v": "port imported fact"},
            "provenance": {"source_ref": None, "harness_id": "opencode",
                           "channel": "user_message", "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": cand_seq}
    corr, _ = _corroboration_map(dst, [cand], effective_trusts(dst),
                                 set(), set(), None, None, {cand_seq: cand_tt})
    assert corr[tid] == cand_tt  # imported corroborator (effective assistant) ignored


def test_assistant_source_check_does_not_clear(project):
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced two", "src2", "fact:src2", NOW, NOW,
                   source_ref="src:y")
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-srccheck-2",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "assistant_output",
        "observations": [{"e": "source:y", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:y", "ok": True}}],
    }, now=NOW)
    item = _recall(log)["items"][0]
    assert item["freshness"]["state"] == "unverified"


def test_retracted_and_future_corroborators_ignored(project):
    from wisdom.ops import _corroboration_map, effective_trusts
    from wisdom.ops import forget as _forget
    log = TxLog.open(project)
    old = "2026-08-01T00:00:00.000000Z"
    tid = _seed_at(log, "port retracted corr", "rc01", "fact:rc", NOW, old)
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-rc1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=old)
    corr = _seed_at(log, "port retracted corr", "rc02", "fact:rc", NOW, NOW,
                    source_ref="src:other")
    cand_seq, cand_tt = log.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t ON t.tx_seq = d.tx_seq"
        " WHERE d.id = ?", (tid,)).fetchone()
    cand = {"did": tid,
            "content": {"e": "fact:rc", "a": "wisdom.fact.claim",
                        "v": "port retracted corr"},
            "provenance": {"source_ref": "src:candidate",
                           "harness_id": "opencode",
                           "channel": "user_message", "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": cand_seq}
    _txmap = {cand_seq: cand_tt}
    # Future corroborator (tx after pinned as_of) does not count.
    got, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                set(), set(), cand_seq, None, _txmap)
    assert got[tid] == cand_tt
    # Live corroborator counts...
    got, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                set(), set(), None, None, _txmap)
    assert got[tid] != cand_tt
    # ...until retracted.
    _forget(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-forget-rc1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "mode": "expire", "reason_code": "ttl",
        "selectors": {"datom_ids": [corr]},
        "authorization": {"principal": "user:rajat", "role": "owner"},
    }, now=NOW)
    _retracted = {log.plain_v(json.loads(r[1]), r[0]) for r in log.conn.execute(
        "SELECT id, v_json FROM datom WHERE op='retract'")}
    got, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                _retracted, set(), None, None, _txmap)
    assert got[tid] == cand_tt


def test_tail_dedupe_across_pages(project):
    log = TxLog.open(project)
    _seed(log, text="port unique alpha fact here", key="td1", entity="fact:td1")
    _shared = "port shared " + " ".join(f"w{i}" for i in range(19))
    _seed(log, text=_shared, key="td2", entity="fact:td2")
    _seed(log, text=_shared + " extra", key="td3", entity="fact:td3")
    seen, cursor, pages = [], None, 0
    while pages < 5:
        page = recall(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp4-tail-{pages:03d}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "query": {"text": "port"}, "tier": "on_demand",
            "budget": {"max_tokens": 2000, "max_items": 1},
            **({"cursor": cursor} if cursor else {}),
        }, now=NOW)
        pages += 1
        seen += [i["text"] for i in page["items"]]
        cursor = page["cursor"]
        if cursor is None:
            break
    assert cursor is None
    # shared pair collapses across the page boundary too
    assert sum(1 for t in seen if t.startswith("port shared")) == 1


def test_tail_dedupe_when_unique_ranks_first(project):
    log = TxLog.open(project)
    _seed(log, text="port wisdom unique fact", key="td9", entity="fact:td9")
    # promote unique to wisdom so greedy picks it first under max_items=1
    from wisdom.ops import commit as _commit
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE e='fact:td9'").fetchone()[0]
    _commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-tail-commit-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [_tid], "target_rung": "wisdom",
        "owner": "user:you", "rationale": "test",
    }, now=NOW)
    _shared = "port shared " + " ".join(f"w{i}" for i in range(19))
    _seed(log, text=_shared, key="td10", entity="fact:td10")
    _seed(log, text=_shared + " extra", key="td11", entity="fact:td11")
    seen, cursor, pages = [], None, 0
    while pages < 6:
        page = _recall(log, "port",
                       idempotency_key=f"wp4-tail2-{pages:03d}",
                       budget={"max_tokens": 2000, "max_items": 1},
                       cursor=cursor)
        pages += 1
        seen += [i["text"] for i in page["items"]]
        cursor = page["cursor"]
        if cursor is None:
            break
    assert sum(1 for t in seen if t.startswith("port shared")) == 1


def test_cursor_t_eval_forgery_rejected(project):
    """Forged t_eval shapes are CURSOR errors; legacy absence resumes (R155 F2)."""
    import pytest as _pt

    from wisdom.errors import WisdomError
    from wisdom.paging import decode_cursor, encode_cursor

    log = TxLog.open(project)
    for i in range(3):
        _seed(log, text=f"port item {i}", key=f"te{i}", entity=f"fact:te{i}")
    page1 = _recall_raw(log, query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 1})
    secret = log.conn.execute(
        "SELECT value FROM meta WHERE key='cursor_secret'").fetchone()[0]
    decoded = decode_cursor(secret, page1["cursor"])
    for _bad in (123, "bogus", ["x"]):
        _forged = encode_cursor(secret, {**decoded, "t_eval": _bad})
        with _pt.raises(WisdomError) as _err:
            _recall_raw(log, query={"text": "port"}, cursor=_forged,
                        budget={"max_tokens": 2000, "max_items": 1})
        assert _err.value.code == "WISDOM_E_CURSOR"
    for _bad_vt in (1, "yes", [], {}):
        _forged_vt = encode_cursor(secret, {**decoded, "vt_mode": _bad_vt})
        with _pt.raises(WisdomError) as _err_vt:
            _recall_raw(log, query={"text": "port"}, cursor=_forged_vt,
                        budget={"max_tokens": 2000, "max_items": 1})
        assert _err_vt.value.code == "WISDOM_E_CURSOR"
    _null_vt = encode_cursor(secret, {**decoded, "vt_mode": None})
    _resumed_null = _recall_raw(
        log, query={"text": "port"}, cursor=_null_vt,
        budget={"max_tokens": 2000, "max_items": 1})
    assert len(_resumed_null["items"]) == 1
    for _field in ("expired_mode", "summaries_mode"):
        for _bad_val in (1, "yes", [], {}):
            _forged_m = encode_cursor(secret, {**decoded, _field: _bad_val})
            with _pt.raises(WisdomError) as _err_m:
                _recall_raw(log, query={"text": "port"}, cursor=_forged_m,
                            budget={"max_tokens": 2000, "max_items": 1})
            assert _err_m.value.code == "WISDOM_E_CURSOR"
        _null_m = encode_cursor(secret, {**decoded, _field: None})
        _resumed_m = _recall_raw(
            log, query={"text": "port"}, cursor=_null_m,
            budget={"max_tokens": 2000, "max_items": 1})
        assert len(_resumed_m["items"]) == 1
    _legacy = {k: v for k, v in decoded.items() if k != "t_eval"}
    _resumed = _recall_raw(
        log, query={"text": "port"},
        cursor=encode_cursor(secret, _legacy),
        budget={"max_tokens": 2000, "max_items": 1})
    assert len(_resumed["items"]) == 1
    log.close()


def test_rank_candidates_limit_matches_unlimited_order():
    """Limit-greedy prefix == unlimited greedy order (R168 F1)."""
    from wisdom.paging import rank_candidates

    def _cand(did, score, text):
        return ({"did": did, "score": score, "trust": "user",
                 "delivered": text, "fresh": {"state": "fresh"}}, "wisdom")

    _s = " ".join(f"t{_i}" for _i in range(14))
    _a = " ".join([f"t{_i}" for _i in range(13)] + ["u0"])
    _b = " ".join(f"b{_i}" for _i in range(14))
    _z = " ".join(f"z{_i}" for _i in range(14))
    _mk = lambda: [_cand("sha256:s", 100.0, _s), _cand("sha256:a", 90.0, _a),
                   _cand("sha256:b", 60.0, _b), _cand("sha256:z", 0.0, _z)]
    _limited = [c["did"] for c, _ in rank_candidates(_mk(), {}, {}, limit=1)[0]]
    _unlimited = [c["did"] for c, _ in rank_candidates(_mk(), {}, {})[0]]
    assert _limited == _unlimited == ["sha256:s", "sha256:b",
                                      "sha256:a", "sha256:z"]
    _ranked = rank_candidates(_mk(), {}, {})[0]
    _scores = [c["final_score"] for c, _ in _ranked]
    assert _scores == sorted(_scores, reverse=True)
    assert _ranked[2][0]["final_score"] == 0.490909
    assert _ranked[1][0]["final_score"] == 0.6


def test_rank_candidates_iter_lazy_prefix_fast():
    """Lazy greedy prefix of a 2000-match set is fast (R169 F4)."""
    import time

    from wisdom.paging import rank_candidates_iter

    _mk = [({"did": f"sha256:{_i:064x}", "score": float(2000 - _i),
             "trust": "user",
             "delivered": f"memory token{_i % 50} fact number {_i}",
             "fresh": {"state": "fresh"}}, "wisdom") for _i in range(2000)]
    _gen, _state = rank_candidates_iter(_mk, {}, {})
    _t0 = time.time()
    _first = [next(_gen)[0]["did"] for _ in range(8)]
    assert time.time() - _t0 < 1.0
    assert len(set(_first)) == 8


def test_tail_dedupe_reported_counts(project):
    """deduped_items = hits generated producing this page (R170 F2)."""
    log = TxLog.open(project)
    from wisdom.ops import commit as _commit

    _seed(log, text="port wisdom unique fact", key="td9x", entity="fact:td9x")
    _tid = log.conn.execute(
        "SELECT id FROM datom WHERE e='fact:td9x'").fetchone()[0]
    _commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-tail-commit-2",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [_tid], "target_rung": "wisdom",
        "owner": "user:you", "rationale": "test",
    }, now=NOW)
    _shared = "port shared " + " ".join(f"w{i}" for i in range(19))
    _seed(log, text=_shared, key="td10x", entity="fact:td10x")
    _seed(log, text=_shared + " extra", key="td11x", entity="fact:td11x")
    page1 = _recall(log, "port", idempotency_key="wp4-tail3-001",
                    budget={"max_tokens": 2000, "max_items": 1})
    assert page1["budget"]["deduped_items"] == 0
    page2 = _recall(log, "port", idempotency_key="wp4-tail3-002",
                    budget={"max_tokens": 2000, "max_items": 1},
                    cursor=page1["cursor"])
    assert page2["budget"]["deduped_items"] == 1
    assert page2["cursor"] is None
    log.close()


def test_freshness_boundary_equalities():
    """valid_to==now expired; age==ttl stale; valid_from==now fresh (R186 F1)."""
    from wisdom.paging import freshness_of

    _now = "2026-12-23T00:00:00Z"
    _f = freshness_of("2026-01-01T00:00:00Z", _now, _now)
    assert _f["state"] == "expired"
    _f2 = freshness_of("2026-01-01T00:00:00Z", None, "2026-01-08T00:00:00Z",
                       tx_time="2026-01-01T00:00:00Z", ttl_days=7)
    assert _f2["state"] == "stale"
    _f3 = freshness_of(_now, None, _now)
    assert _f3["state"] != "unknown"


def test_as_of_valid_time_equality_included(project):
    """vf == as_of.valid_time is valid (not excluded) (R187 F3)."""
    log = TxLog.open(project)
    _seed(log, text="port boundary fact", key="bnd1", entity="fact:bnd",
          valid_from="2026-12-01T00:00:00Z")
    page = _recall_raw(log, query={"text": "port"},
                       as_of={"valid_time": "2026-12-01T00:00:00Z"})
    assert [i["text"] for i in page["items"]] == ["port boundary fact"]
    assert page["items"][0]["freshness"]["state"] != "unknown"
    log.close()


def test_imported_rung_does_not_corroborate(project, tmp_path):
    """Imported rung eff assistant: leg-(b) does not anchor (R191 F2)."""
    from wisdom.portability import export_log, import_export

    _src = TxLog.open(tmp_path / "srcr")
    checkpoint(_src, {
        "protocol_version": "0.1", "idempotency_key": "wp4-imprung-src",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:imp2", "a": "wisdom.rung",
                          "v": "belief"}],
    }, now="2026-01-05T00:00:00Z")
    _out = tmp_path / "exp-rung"
    export_log(_src, str(_out))
    _src.close()
    dst = TxLog.open(tmp_path / "dstr")
    tid = checkpoint(dst, {
        "protocol_version": "0.1", "idempotency_key": "wp4-imprung-seed",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:imp2", "a": "wisdom.fact.claim",
                          "v": "port rung fact"}],
    }, now="2026-01-01T00:00:00Z")["accepted"][0]
    import_export(dst, str(_out), role="owner", principal="user:demo",
                  session="session:import", now="2026-01-05T00:00:00Z")
    from wisdom.ops import _corroboration_map, effective_trusts

    cand_seq, cand_tt = dst.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t ON t.tx_seq = d.tx_seq"
        " WHERE d.id = ?", (tid,)).fetchone()
    cand = {"did": tid,
            "content": {"e": "fact:imp2", "a": "wisdom.fact.claim",
                        "v": "port rung fact"},
            "provenance": {"source_ref": None, "harness_id": "opencode",
                           "channel": "user_message",
                           "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": cand_seq}
    corr, _ = _corroboration_map(dst, [cand], effective_trusts(dst),
                                 set(), set(), None, None, {cand_seq: cand_tt})
    assert corr[tid] == cand_tt
    dst.close()


def test_rank_trust_weight_uses_effective_trust():
    """Imported candidate ranks at effective (assistant) weight (R192 F2)."""
    from wisdom.paging import rank_candidates

    _cand = [({"did": "sha256:imp", "score": 10.0, "trust": "user",
               "delivered": "memory imported fact",
               "fresh": {"state": "fresh"}}, "wisdom")]
    _ranked, _ = rank_candidates(_cand, {"sha256:imp": "assistant"}, {})
    assert _ranked[0][0]["final_score"] == 0.7


def test_leg_b_user_rung_and_owner_anchor():
    """Local user rung/owner datoms advance corroboration (R192 F3)."""
    import tempfile as _tf
    from pathlib import Path as _P

    from wisdom.ops import _corroboration_map, checkpoint, effective_trusts
    from wisdom.txlog import TxLog

    _log = TxLog.open(_P(_tf.mkdtemp()))
    _jan1 = "2026-01-01T00:00:00Z"
    _jan5 = "2026-01-05T00:00:00Z"

    def _seed(text, entity, when, attr="wisdom.fact.claim", key="x"):
        return checkpoint(_log, {
            "protocol_version": "0.1", "idempotency_key": f"legb-{key}-01",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": entity, "a": attr, "v": text}],
        }, now=when)["accepted"][0]

    for _ent, _attr, _val, _key in (
            ("fact:lb1", "wisdom.rung", "belief", "rung"),
            ("fact:lb2", "wisdom.owner", "user:rajat", "owner")):
        _tid = _seed("port legb fact", _ent, _jan1, key=f"{_key}a")
        _seed(_val, _ent, _jan5, attr=_attr, key=f"{_key}b")
        _seq, _tt = _log.conn.execute(
            "SELECT d.tx_seq, t.tx_time FROM datom d"
            " JOIN tx t ON t.tx_seq = d.tx_seq WHERE d.id = ?",
            (_tid,)).fetchone()
        _cand = {"did": _tid,
                 "content": {"e": _ent, "a": "wisdom.fact.claim",
                             "v": "port legb fact"},
                 "provenance": {"source_ref": None, "harness_id": "opencode",
                                "channel": "user_message",
                                "session_id": "session:test",
                                "actor": "agent:test"},
                 "tx_seq": _seq}
        _corr, _ = _corroboration_map(
            _log, [_cand], effective_trusts(_log), set(), set(), None, None,
            {_seq: _tt})
        assert _corr[_tid] == _jan5
    _log.close()


def test_failed_source_check_marks_stale(project):
    """Latest check failed -> freshness stale (R193 F1)."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced stale", "srcf1", "fact:srcf", NOW, NOW,
                   source_ref="src:x")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-srcf",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-srcfail-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": False}}],
    }, now=NOW)
    item = _recall(log)["items"][0]
    assert item["freshness"]["state"] == "stale"
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-srcpass-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": True}}],
    }, now="2026-12-26T00:00:00Z")
    item2 = _recall(log, idempotency_key="wp4-recall-srcpass")["items"][0]
    assert item2["freshness"]["state"] == "fresh"
    log.close()


def _check_datoms(log, ref, seq):
    def _mk(ok_val, when, tag):
        checkpoint(log, {
            "protocol_version": "0.1", "idempotency_key": f"wp4-{tag}-01",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": f"source:{ref}", "a": "wisdom.source.check",
                              "v": {"source_ref": ref, "ok": ok_val,
                                    "w": tag}}],
        }, now=when)

    for _okv, _when, _tag in seq:
        _mk(_okv, _when, _tag)


def test_failed_check_latest_wins_orderings(project):
    """Latest-by-(time,seq) check outcome drives freshness (R194 F1)."""
    log = TxLog.open(project)
    _seed_at(log, "port sourced order", "ord1", "fact:ord", NOW, NOW,
             source_ref="src:ord")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-ord",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [
            log.conn.execute(
                "SELECT id FROM datom WHERE e='fact:ord'").fetchone()[0]],
        "target_rung": "belief", "rationale": "test",
    }, now=NOW)
    # pass then fail (later time) -> stale
    _check_datoms(log, "src:ord", [
        (True, "2027-01-01T00:00:00Z", "ordpass"),
        (False, "2027-01-02T00:00:00Z", "ordfail")])
    _item = _recall(log, idempotency_key="wp4-recall-ord1")["items"][0]
    assert _item["freshness"]["state"] == "stale"
    # equal-time later-seq pass wins
    _check_datoms(log, "src:ord", [
        (False, "2027-01-03T00:00:00Z", "ordeqfail"),
        (True, "2027-01-03T00:00:00Z", "ordeqpass")])
    _item2 = _recall(log, idempotency_key="wp4-recall-ord2")["items"][0]
    assert _item2["freshness"]["state"] == "fresh"
    # later-seq but earlier-time fail does not override newer-time pass
    _check_datoms(log, "src:ord", [
        (False, "2027-01-02T12:00:00Z", "ordskewfail")])
    _item3 = _recall(log, idempotency_key="wp4-recall-ord3")["items"][0]
    assert _item3["freshness"]["state"] == "fresh"
    log.close()


def test_ok_nonbool_shapes_ignored_unverified(project):
    """ok=1 / ok='yes' checks are ignored, not failures (R194 F2)."""
    log = TxLog.open(project)
    _seed_at(log, "port sourced int", "srcint", "fact:srcint", NOW, NOW,
             source_ref="src:int")
    _check_datoms(log, "src:int", [(1, NOW, "intok")])
    _item = _recall(log, idempotency_key="wp4-recall-int1")["items"][0]
    assert _item["freshness"]["state"] == "unverified"
    _check_datoms(log, "src:int", [("yes", NOW, "yesok")])
    _item2 = _recall(log, idempotency_key="wp4-recall-int2")["items"][0]
    assert _item2["freshness"]["state"] == "unverified"
    log.close()


def test_freshness_failed_precedence_combos():
    """expired > failed-stale > unknown precedence (R194 F4)."""
    from wisdom.paging import freshness_of

    _now = "2026-12-23T00:00:00Z"
    _f = freshness_of("2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z", _now,
                      failed_check=True)
    assert _f["state"] == "expired"
    _f2 = freshness_of("2027-06-01T00:00:00Z", None, _now, failed_check=True)
    assert _f2["state"] == "stale"


def test_failed_check_intra_tx_latest_ordinal_wins(project):
    """Same-tx pass-then-fail: later ordinal wins -> stale (R195 F2)."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced tie", "tie1", "fact:tie", NOW, NOW,
                   source_ref="src:tie")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-tie",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-tie-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [
            {"e": "source:tie", "a": "wisdom.source.check",
             "v": {"source_ref": "src:tie", "ok": True, "w": "p1"}},
            {"e": "source:tie", "a": "wisdom.source.check",
             "v": {"source_ref": "src:tie", "ok": False, "w": "f1"}}],
    }, now=NOW)
    item = _recall(log, idempotency_key="wp4-recall-tie1")["items"][0]
    assert item["freshness"]["state"] == "stale"
    log.close()


def test_imported_failed_check_not_stale(project, tmp_path):
    """Imported unendorsed failed check does not stale recall (R195 F1a)."""
    from wisdom.portability import export_log, import_export

    _src = TxLog.open(tmp_path / "srcc")
    checkpoint(_src, {
        "protocol_version": "0.1", "idempotency_key": "wp4-impchk-src",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:x", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:x", "ok": False}}],
    }, now=NOW)
    _out = tmp_path / "exp-impchk"
    export_log(_src, str(_out))
    _src.close()
    log = TxLog.open(project)
    _seed_at(log, "port sourced imp", "imp1", "fact:imp", NOW, NOW,
             source_ref="src:x")
    import_export(log, str(_out), role="owner", principal="user:demo",
                  session="session:import", now=NOW)
    item = _recall(log, idempotency_key="wp4-recall-imp1",
                   query={"text": "port sourced imp"})["items"][0]
    assert item["freshness"]["state"] != "stale"
    log.close()


def test_post_watermark_failed_check_not_stale_on_resume(project):
    """Fail appended after cursor watermark does not stale resumed page (R195 F1c)."""
    log = TxLog.open(project)
    _seed_at(log, "port alpha fact", "pw-a1", "fact:pw1", NOW, NOW,
             source_ref="src:pw")
    _seed_at(log, "port beta fact", "pw-a2", "fact:pw2", NOW, NOW,
             source_ref="src:pw")
    _page1 = _recall(log, idempotency_key="wp4-recall-pw1",
                     budget={"max_tokens": 2000, "max_items": 1})
    assert _page1["cursor"]
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-pw-fail-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:pw", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:pw", "ok": False}}],
    }, now=NOW)
    _page2 = _recall(log, idempotency_key="wp4-recall-pw2",
                     cursor=_page1["cursor"],
                     budget={"max_tokens": 2000, "max_items": 1})
    assert _page2["items"][0]["freshness"]["state"] != "stale"
    _fresh = _recall(log, idempotency_key="wp4-recall-pw3")
    assert any(i["freshness"]["state"] == "stale" for i in _fresh["items"])
    log.close()


def test_failed_check_ordinal_tamper_still_stale(project):
    """tx_datom ordinal tamper cannot flip intra-tx outcome (R196 F1)."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced tie", "tie2", "fact:tie2", NOW, NOW,
                   source_ref="src:tie2")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-tie2",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-tie2-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [
            {"e": "source:tie2", "a": "wisdom.source.check",
             "v": {"source_ref": "src:tie2", "ok": True, "w": "p1"}},
            {"e": "source:tie2", "a": "wisdom.source.check",
             "v": {"source_ref": "src:tie2", "ok": False, "w": "f1"}}],
    }, now=NOW)
    _rows = log.conn.execute(
        "SELECT datom_id, ordinal FROM tx_datom"
        " WHERE datom_id IN (SELECT id FROM datom"
        " WHERE a='wisdom.source.check') ORDER BY ordinal").fetchall()
    _pass_id, _fail_id = _rows[0][0], _rows[1][0]
    log.conn.execute("DROP TRIGGER IF EXISTS txd_no_update")
    log.conn.execute(
        "UPDATE tx_datom SET ordinal=99 WHERE datom_id=?", (_pass_id,))
    log.conn.execute(
        "UPDATE tx_datom SET ordinal=-1 WHERE datom_id=?", (_fail_id,))
    log.conn.commit()
    item = _recall(log, idempotency_key="wp4-recall-tie2")["items"][0]
    assert item["freshness"]["state"] == "stale"
    log.close()


def test_failed_check_column_flip_still_stale_or_storage(project):
    """Flipped check column a surfaces row -> STORAGE, never evades (R197 F1)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced evade", "evd1", "fact:evd", NOW, NOW,
                   source_ref="src:evd")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-evd",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-evd-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:evd", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:evd", "ok": False}}],
    }, now=NOW)["accepted"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET a='wisdom.fact.claim' WHERE id=?", (_chk,))
    log.conn.commit()
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-evd1")
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_failed_check_garbled_content_storages(project):
    """Garbled failed-check content: STORAGE, never evades (R198 F1)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced garble", "gar1", "fact:gar", NOW, NOW,
                   source_ref="src:gar")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-gar",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-gar-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:gar", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:gar", "ok": False}}],
    }, now=NOW)["accepted"][0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET content='garbage' WHERE id=?", (_chk,))
    log.conn.commit()
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-gar1")
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_failed_check_tx_seq_tamper_storages(project):
    """BLOB/nonexistent tx_seq on failed check: STORAGE (R198 F2)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    for _tag, _seq in (("seqx", "'x'"), ("seqbig", "999999")):
        _pdir = project / _tag
        log = TxLog.open(_pdir)
        tid = _seed_at(log, "port sourced seq", f"{_tag}1", f"fact:{_tag}",
                       NOW, NOW, source_ref=f"src:{_tag}")
        commit(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp4-commit-{_tag}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "action": "promote", "targets": [tid], "target_rung": "belief",
            "rationale": "test",
        }, now=NOW)
        _chk = checkpoint(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp4-{_tag}-check-1",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": f"source:{_tag}",
                              "a": "wisdom.source.check",
                              "v": {"source_ref": f"src:{_tag}",
                                    "ok": False}}],
        }, now=NOW)["accepted"][0]
        for (tn,) in log.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
                " AND tbl_name='datom'").fetchall():
            log.conn.execute(f"DROP TRIGGER {tn}")
        log.conn.execute(
            f"UPDATE datom SET tx_seq={_seq} WHERE id=?", (_chk,))
        log.conn.commit()
        with _pt.raises(WisdomError) as _ei:
            _recall(log, idempotency_key=f"wp4-recall-{_tag}1")
        assert _ei.value.code == "WISDOM_E_STORAGE", _tag
        log.close()


def test_failed_check_future_tx_seq_flip_storages_at_as_of(project):
    """Check tx_seq flipped to a future tx: STORAGE at as_of altitude,
    never a silent stale->unverified downgrade (R199 F1)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced futureflip", "ffuture1", "fact:ff", NOW,
                   NOW, source_ref="src:ff")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-ff1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-ff-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:ff", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:ff", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _chk_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_chk,)).fetchone()[0]
    # Legitimate tx after the check; the flip claims its tx_seq.
    _future = _seed_at(log, "port unrelated future", "ffuture2", "fact:ff2",
                       NOW, NOW)
    _future_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_future,)).fetchone()[0]
    assert _future_seq > _chk_seq
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET tx_seq=? WHERE id=?", (_future_seq, _chk))
    log.conn.commit()
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-ff1",
                as_of={"tx_seq": _chk_seq})
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_future_source_check_legit_excluded_at_as_of(project):
    """Negative control: a genuine post-as_of failed check is excluded
    by the bound (membership passes, then guard skips) (R199 F1)."""
    log = TxLog.open(project)
    _seed_at(log, "port sourced legitfuture", "lfuture1", "fact:lf", NOW, NOW,
             source_ref="src:lf")
    _fact_seq = log.conn.execute(
        "SELECT MAX(tx_seq) FROM datom").fetchone()[0]
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-lf-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:lf", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:lf", "ok": False}}],
    }, now=NOW)
    page = _recall(log, idempotency_key="wp4-recall-lf1",
                   as_of={"tx_seq": _fact_seq})
    _item = [i for i in page["items"]
             if i["text"] == "port sourced legitfuture"][0]
    # Bound excludes the later check: source unverified, not stale.
    assert _item["freshness"]["state"] == "unverified"
    log.close()


def _drop_tx_triggers(log):
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='tx'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")


def test_failed_check_tx_time_tamper_storages(project):
    """Fail-check tx tx_time column tamper: STORAGE (R200 F1 included).

    The tamper backdates the fail key below the pass, so without the
    _envelope_tx_time leg the pass would win and the item read fresh.
    Check-only txs keep candidate tx_time probes from masking it."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced txtime", "txtime1", "fact:tt1", NOW,
                   NOW, source_ref="src:tt")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-tt1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-tt-pass-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:tt", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:tt", "ok": True}}],
    }, now=NOW)
    _fail = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-tt-fail-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:tt", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:tt", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _fail_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_fail,)).fetchone()[0]
    _drop_tx_triggers(log)
    log.conn.execute(
        "UPDATE tx SET tx_time='2025-01-01T00:00:00Z' WHERE tx_seq=?",
        (_fail_seq,))
    log.conn.commit()
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-tt1")
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_future_check_tx_time_tamper_storages_at_as_of(project):
    """Future check-only tx tx_time tamper: STORAGE pre-guard (R200 F1)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    _seed_at(log, "port sourced ttfuture", "ttfuture1", "fact:ttf", NOW,
             NOW, source_ref="src:ttf")
    _fact_seq = log.conn.execute(
        "SELECT MAX(tx_seq) FROM datom").fetchone()[0]
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-ttf-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:ttf", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:ttf", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _chk_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_chk,)).fetchone()[0]
    assert _chk_seq > _fact_seq
    _drop_tx_triggers(log)
    log.conn.execute(
        "UPDATE tx SET tx_time='2025-01-01T00:00:00Z' WHERE tx_seq=?",
        (_chk_seq,))
    log.conn.commit()
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-ttf1",
                as_of={"tx_seq": _fact_seq})
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_failed_check_tx_seq_flip_storages_on_resume(project):
    """Check tx_seq flipped past cursor watermark: STORAGE on resume,
    membership before watermark guard (R200 F2)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    _seed_at(log, "port alpha wmflip", "wmflip-a1", "fact:wm1", NOW, NOW,
             source_ref="src:wm")
    _seed_at(log, "port beta wmflip", "wmflip-a2", "fact:wm2", NOW, NOW,
             source_ref="src:wm")
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-wm-fail-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:wm", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:wm", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _page1 = _recall(log, idempotency_key="wp4-recall-wm1",
                     budget={"max_tokens": 2000, "max_items": 1})
    assert _page1["cursor"]
    _future = _seed_at(log, "port gamma future", "wmflip-a3", "fact:wm3",
                       NOW, NOW)
    _future_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_future,)).fetchone()[0]
    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    log.conn.execute(
        "UPDATE datom SET tx_seq=? WHERE id=?", (_future_seq, _chk))
    log.conn.commit()
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-wm2",
                cursor=_page1["cursor"],
                budget={"max_tokens": 2000, "max_items": 1})
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_failed_check_at_as_of_bound_included_stale(project):
    """Genuine fail check at seq == as_of bound is included (R201 F1).

    Guards are strict `>`: a `>=` mutant would exclude the check and
    downgrade stale -> unverified."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced eqbound", "eqbound1", "fact:eq1", NOW,
                   NOW, source_ref="src:eq")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-eq1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-eq-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:eq", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:eq", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _chk_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_chk,)).fetchone()[0]
    item = _recall(log, idempotency_key="wp4-recall-eq1",
                   as_of={"tx_seq": _chk_seq})["items"][0]
    assert item["freshness"]["state"] == "stale"
    log.close()


def test_failed_check_at_watermark_bound_included_stale_on_resume(project):
    """Fail check as last tx before page1 (seq == watermark) included
    on resume: page2 stale (R201 F1). Either guard flipped to `>=`
    excludes it -> unverified."""
    log = TxLog.open(project)
    _seed_at(log, "port alpha wmequal", "wmequal-a1", "fact:wmq1", NOW, NOW,
             source_ref="src:wmq")
    _seed_at(log, "port beta wmequal", "wmequal-a2", "fact:wmq2", NOW, NOW,
             source_ref="src:wmq")
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-wmq-fail-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:wmq", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:wmq", "ok": False}}],
    }, now=NOW)
    _page1 = _recall(log, idempotency_key="wp4-recall-wmq1",
                     budget={"max_tokens": 2000, "max_items": 1})
    assert _page1["cursor"]
    assert _page1["items"][0]["freshness"]["state"] == "stale"
    _page2 = _recall(log, idempotency_key="wp4-recall-wmq2",
                     cursor=_page1["cursor"],
                     budget={"max_tokens": 2000, "max_items": 1})
    assert _page2["items"][0]["freshness"]["state"] == "stale"
    log.close()


def test_superseded_fail_check_not_stale(project):
    """Genuinely superseded fail check mints nothing (R202 F1).

    Companion to the retracted-half pin: deleting the superseded
    clause of the dead-row exclusion would leave stale."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced supchk", "supchk1", "fact:sup1", NOW,
                   NOW, source_ref="src:sup")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-sup1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-sup-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:sup", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:sup", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _before = _recall(log, idempotency_key="wp4-recall-sup1")
    assert _before["items"][0]["freshness"]["state"] == "stale"
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-sup-supersede-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "fact:sup1", "a": "wisdom.supersedes",
                          "v": [_chk]}],
    }, now=NOW)
    _after = _recall(log, idempotency_key="wp4-recall-sup2")
    assert _after["items"][0]["freshness"]["state"] != "stale"
    log.close()


def test_source_check_parity_single_field_tampers_storage(project):
    """Single-field column tamper on a fail check: STORAGE (R202 F2).

    Each subcase deletes exactly one parity clause's trigger: e,
    trust, provenance."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    for _tag in ("pare", "partrust", "parprov"):
        _pdir = project / _tag
        log = TxLog.open(_pdir)
        tid = _seed_at(log, "port sourced parity", f"parity{_tag}1",
                       f"fact:{_tag}", NOW, NOW, source_ref=f"src:{_tag}")
        commit(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp4-commit-{_tag}",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "action": "promote", "targets": [tid], "target_rung": "belief",
            "rationale": "test",
        }, now=NOW)
        _chk = checkpoint(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp4-{_tag}-check-1",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": f"source:{_tag}",
                              "a": "wisdom.source.check",
                              "v": {"source_ref": f"src:{_tag}",
                                    "ok": False}}],
        }, now=NOW)["accepted"][0]
        for (tn,) in log.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
                " AND tbl_name='datom'").fetchall():
            log.conn.execute(f"DROP TRIGGER {tn}")
        if _tag == "pare":
            log.conn.execute(
                "UPDATE datom SET e='source:other' WHERE id=?", (_chk,))
        elif _tag == "partrust":
            log.conn.execute(
                "UPDATE datom SET trust='assistant' WHERE id=?", (_chk,))
        else:
            _prov_text = bytes(log.conn.execute(
                "SELECT CAST(provenance AS BLOB) FROM datom WHERE id=?",
                (_chk,)).fetchone()[0]).decode("utf-8")
            _prov = json.loads(_prov_text)
            _prov["actor"] = "agent:tampered"
            log.conn.execute(
                "UPDATE datom SET provenance=? WHERE id=?",
                (json.dumps(_prov, sort_keys=True), _chk))
        log.conn.commit()
        with _pt.raises(WisdomError) as _ei:
            _recall(log, idempotency_key=f"wp4-recall-{_tag}1")
        assert _ei.value.code == "WISDOM_E_STORAGE", _tag
        log.close()


def test_malformed_source_check_shapes_ignored(project):
    """Non-dict v / non-str source_ref / missing ok: ignored, no crash
    (R202 F3). Each shape is genuine checkpoint input."""
    for _tag, _v in (("tgnondict", "x"),
                     ("tglistref", {"source_ref": ["src:tg"], "ok": True}),
                     ("tgnook", {"source_ref": "src:tg"})):
        _pdir = project / _tag
        log = TxLog.open(_pdir)
        _seed_at(log, "port sourced malformed", f"mal{_tag}1", f"fact:{_tag}",
                 NOW, NOW, source_ref="src:tg")
        checkpoint(log, {
            "protocol_version": "0.1",
            "idempotency_key": f"wp4-{_tag}-check-1",
            "project_id": "project:test", "session_id": "session:test",
            "harness": {"id": "opencode", "version": "1"},
            "boundary": "stop", "channel": "user_message",
            "observations": [{"e": "source:tg", "a": "wisdom.source.check",
                              "v": _v}],
        }, now=NOW)
        item = _recall(log, idempotency_key=f"wp4-recall-{_tag}1")["items"][0]
        assert item["freshness"]["state"] == "unverified", _tag
        log.close()


def test_system_channel_fail_check_mints_stale(project):
    """System-class (rank == gate) fail check mints stale (R203 F1).

    `<=` mutant at the below-system gate would skip it -> unverified."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced syseq", "syseq1", "fact:sys1", NOW,
                   NOW, source_ref="src:sys")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-sys1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-sys-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "system_prompt",
        "observations": [{"e": "source:sys", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:sys", "ok": False}}],
    }, now=NOW)
    item = _recall(log, idempotency_key="wp4-recall-sys1")["items"][0]
    assert item["freshness"]["state"] == "stale"
    log.close()


def _forge_consistent_row(log, did, mutate):
    """Consistent content+v_json+columns forgery keeping the row id
    (R204 F1, _forge_row pattern from test_wp13_prep)."""
    import hashlib as _hl

    from wisdom.canonical import canonical_bytes as _cb

    for (tn,) in log.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND tbl_name='datom'").fetchall():
        log.conn.execute(f"DROP TRIGGER {tn}")
    _raw = log.conn.execute(
        "SELECT CAST(content AS BLOB) FROM datom WHERE id=?", (did,)
    ).fetchone()[0]
    _plain = log.plain_content(_raw, did)
    mutate(_plain)
    log.conn.execute(
        "UPDATE datom SET content=?, v_json=?, v_hash=?, e=?, a=?, op=?,"
        " trust=?, valid_from=?, valid_to=?, provenance=? WHERE id=?",
        (_cb(_plain).decode("utf-8"),
         _cb(_plain.get("v")).decode("utf-8"),
         _hl.sha256(_cb(_plain.get("v"))).hexdigest(), _plain.get("e"),
         _plain.get("a"), _plain.get("op"), _plain.get("trust"),
         _plain.get("valid_from"), _plain.get("valid_to"),
         _cb(_plain.get("provenance")).decode("utf-8"), did))
    log.conn.commit()


def test_forged_consistent_fail_check_storages(project):
    """Consistent content+v_json rewrite ok=false->true: STORAGE via
    datom_id identity leg at source-check altitude (R204 F1)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced forgechk", "forgechk1", "fact:fc1",
                   NOW, NOW, source_ref="src:fc")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-fc1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-fc-check-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:fc", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:fc", "ok": False}}],
    }, now=NOW)["accepted"][0]

    def _flip(_plain):
        _plain["v"] = {**_plain["v"], "ok": True}

    _forge_consistent_row(log, _chk, _flip)
    with _pt.raises(WisdomError) as _ei:
        _recall(log, idempotency_key="wp4-recall-fc1")
    assert _ei.value.code == "WISDOM_E_STORAGE"
    log.close()


def test_system_corroborator_advances_corr_map(project):
    """System-class same-value corroborator counts in leg (a) (R204 F2).

    `>=`->`>` at ops.py:1179 or derivation "system"->"user" at :1089
    would leave corr at the candidate time."""
    from wisdom.ops import _corroboration_map, effective_trusts

    log = TxLog.open(project)
    old = "2026-01-01T00:00:00.000000Z"
    _new = "2026-01-05T00:00:00.000000Z"
    tid = _seed_at(log, "port syscorr fact", "syscorr1", "fact:syscorr",
                   NOW, old)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-syscorr-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "system_prompt",
        "source_ref": "src:syscorr",
        "observations": [{"e": "fact:syscorr", "a": "wisdom.fact.claim",
                          "v": "port syscorr fact"}],
    }, now=_new)
    cand_seq, cand_tt = log.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t"
        " ON t.tx_seq = d.tx_seq WHERE d.id = ?", (tid,)).fetchone()
    cand = {"did": tid,
            "content": {"e": "fact:syscorr", "a": "wisdom.fact.claim",
                        "v": "port syscorr fact"},
            "provenance": {"source_ref": "src:candidate",
                           "harness_id": "opencode",
                           "channel": "user_message",
                           "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": cand_seq}
    corr, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                 set(), set(), None, None,
                                 {cand_seq: cand_tt})
    assert corr[tid] == _new
    log.close()


def test_legacy_fail_check_epoch_fallback_fresh(project):
    """Legacy garbage-tx_time fail check loses to modern pass via the
    epoch fallback key; no crash (R204 F4)."""
    log = TxLog.open(project)
    tid = _seed_at(log, "port sourced legacyfc", "legacyfc1", "fact:leg1",
                   NOW, NOW, source_ref="src:leg")
    commit(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-commit-leg1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "action": "promote", "targets": [tid], "target_rung": "belief",
        "rationale": "test",
    }, now=NOW)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-leg-pass-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:leg", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:leg", "ok": True}}],
    }, now=NOW)
    _fail = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-leg-fail-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:leg", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:leg", "ok": False}}],
    }, now=NOW)["accepted"][0]
    _fail_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_fail,)).fetchone()[0]
    # Legacy craft (test_wp13_prep recipe): garbage column+envelope
    # tx_time, digest recomputed; legacy tx is last (no suffix cascade).
    from wisdom.canonical import canonical_bytes as _cb
    from wisdom.txlog import tx_digest as _tdigest

    log.conn.execute("DROP TRIGGER IF EXISTS tx_no_update")
    _envd = json.loads(bytes(log.conn.execute(
        "SELECT CAST(envelope AS BLOB) FROM tx WHERE tx_seq=?",
        (_fail_seq,)).fetchone()[0]).decode("utf-8"))
    _envd["tx_time"] = "garbage"
    log.conn.execute(
        "UPDATE tx SET tx_time='garbage', envelope=?, tx_digest=?"
        " WHERE tx_seq=?",
        (_cb(_envd).decode("utf-8"), _tdigest(_envd), _fail_seq))
    log.conn.commit()
    item = _recall(log, idempotency_key="wp4-recall-leg1")["items"][0]
    assert item["freshness"]["state"] == "fresh"
    log.close()


def test_same_source_corroborator_does_not_advance_corr_map(project):
    """Same-source/same-harness dup does not count in leg (a) (R205 F1).

    Independence conjunct deletion would advance corr to Jan-5."""
    from wisdom.ops import _corroboration_map, effective_trusts

    log = TxLog.open(project)
    old = "2026-01-01T00:00:00.000000Z"
    _new = "2026-01-05T00:00:00.000000Z"
    tid = _seed_at(log, "port samesrc fact", "samesrc1", "fact:samesrc",
                   NOW, old)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-samesrc-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "source_ref": "src:candidate",
        "observations": [{"e": "fact:samesrc", "a": "wisdom.fact.claim",
                          "v": "port samesrc fact"}],
    }, now=_new)
    cand_seq, cand_tt = log.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t"
        " ON t.tx_seq = d.tx_seq WHERE d.id = ?", (tid,)).fetchone()
    cand = {"did": tid,
            "content": {"e": "fact:samesrc", "a": "wisdom.fact.claim",
                        "v": "port samesrc fact"},
            "provenance": {"source_ref": "src:candidate",
                           "harness_id": "opencode",
                           "channel": "user_message",
                           "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": cand_seq}
    corr, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                 set(), set(), None, None,
                                 {cand_seq: cand_tt})
    assert corr[tid] == old
    log.close()


def _garbage_tx_time(log, seq):
    """Legacy craft: both-sides garbage tx_time, digest recomputed."""
    from wisdom.canonical import canonical_bytes as _cb
    from wisdom.txlog import tx_digest as _tdigest

    log.conn.execute("DROP TRIGGER IF EXISTS tx_no_update")
    _envd = json.loads(bytes(log.conn.execute(
        "SELECT CAST(envelope AS BLOB) FROM tx WHERE tx_seq=?",
        (seq,)).fetchone()[0]).decode("utf-8"))
    _envd["tx_time"] = "garbage"
    log.conn.execute(
        "UPDATE tx SET tx_time='garbage', envelope=?, tx_digest=?"
        " WHERE tx_seq=?",
        (_cb(_envd).decode("utf-8"), _tdigest(_envd), seq))
    log.conn.commit()


def _cand_dict(tid, seq, entity, value, source_ref="src:candidate"):
    return {"did": tid,
            "content": {"e": entity, "a": "wisdom.fact.claim", "v": value},
            "provenance": {"source_ref": source_ref,
                           "harness_id": "opencode",
                           "channel": "user_message",
                           "session_id": "session:test",
                           "actor": "agent:test"},
            "tx_seq": seq}


def test_garbage_corroborator_time_skipped_corr_map(project):
    """Garbage-time corroborator: skipped, corr stays (R206 F1 :1175).

    Deleting `_tt_dt is None or` -> TypeError (None <= datetime)."""
    from wisdom.ops import _corroboration_map, effective_trusts

    log = TxLog.open(project)
    old = "2026-01-01T00:00:00.000000Z"
    _new = "2026-01-05T00:00:00.000000Z"
    tid = _seed_at(log, "port garbcand fact", "garbcand1", "fact:garbc",
                   NOW, old)
    _dup = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-garbc-dup-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "source_ref": "src:other",
        "observations": [{"e": "fact:garbc", "a": "wisdom.fact.claim",
                          "v": "port garbcand fact"}],
    }, now=_new)["accepted"][0]
    _dup_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_dup,)).fetchone()[0]
    _garbage_tx_time(log, _dup_seq)
    cand_seq, cand_tt = log.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t"
        " ON t.tx_seq = d.tx_seq WHERE d.id = ?", (tid,)).fetchone()
    cand = _cand_dict(tid, cand_seq, "fact:garbc", "port garbcand fact")
    corr, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                 set(), set(), None, None,
                                 {cand_seq: cand_tt})
    assert corr[tid] == old
    log.close()


def test_garbage_candidate_time_advances_corr_map(project):
    """Garbage candidate time (_best_dt None): parseable corroborator
    advances (R206 F1 :1175 second half)."""
    from wisdom.ops import _corroboration_map, effective_trusts

    log = TxLog.open(project)
    old = "2026-01-01T00:00:00.000000Z"
    _new = "2026-01-05T00:00:00.000000Z"
    tid = _seed_at(log, "port garbcand2 fact", "garbcand2", "fact:garbd",
                   NOW, old)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-garbd-dup-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "source_ref": "src:other",
        "observations": [{"e": "fact:garbd", "a": "wisdom.fact.claim",
                          "v": "port garbcand2 fact"}],
    }, now=_new)
    cand_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (tid,)).fetchone()[0]
    cand = _cand_dict(tid, cand_seq, "fact:garbd", "port garbcand2 fact")
    corr, _ = _corroboration_map(log, [cand], effective_trusts(log),
                                 set(), set(), None, None,
                                 {cand_seq: "garbage"})
    assert corr[tid] == _new
    log.close()


def test_garbage_pass_check_time_no_advance_corr_map(project):
    """Sole garbage-time pass check: verified, no advance (R206 F1 :1191).

    Deleting `_ct_dt is not None and` -> TypeError (None > datetime)."""
    from wisdom.ops import _corroboration_map, effective_trusts

    log = TxLog.open(project)
    old = "2026-01-01T00:00:00.000000Z"
    _new = "2026-01-05T00:00:00.000000Z"
    tid = _seed_at(log, "port garbpass fact", "garbpass1", "fact:garbp",
                   NOW, old)
    _chk = checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-garbp-chk-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:legc", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:legc", "ok": True}}],
    }, now=_new)["accepted"][0]
    _chk_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (_chk,)).fetchone()[0]
    _garbage_tx_time(log, _chk_seq)
    cand_seq, cand_tt = log.conn.execute(
        "SELECT d.tx_seq, t.tx_time FROM datom d JOIN tx t"
        " ON t.tx_seq = d.tx_seq WHERE d.id = ?", (tid,)).fetchone()
    cand = _cand_dict(tid, cand_seq, "fact:garbp", "port garbpass fact",
                      source_ref="src:legc")
    corr, _srcv = _corroboration_map(log, [cand], effective_trusts(log),
                                     set(), set(), None, None,
                                     {cand_seq: cand_tt})
    assert corr[tid] == old
    assert _srcv.get(tid) is True
    log.close()


def test_garbage_candidate_time_check_advances_corr_map(project):
    """Garbage candidate time + parseable pass check: leg (c) advances
    (R206 F1 :1191 second half)."""
    from wisdom.ops import _corroboration_map, effective_trusts

    log = TxLog.open(project)
    old = "2026-01-01T00:00:00.000000Z"
    _new = "2026-01-05T00:00:00.000000Z"
    tid = _seed_at(log, "port garbchk fact", "garbchk1", "fact:garbe", NOW,
                   old)
    checkpoint(log, {
        "protocol_version": "0.1", "idempotency_key": "wp4-garbe-chk-1",
        "project_id": "project:test", "session_id": "session:test",
        "harness": {"id": "opencode", "version": "1"},
        "boundary": "stop", "channel": "user_message",
        "observations": [{"e": "source:legd", "a": "wisdom.source.check",
                          "v": {"source_ref": "src:legd", "ok": True}}],
    }, now=_new)
    cand_seq = log.conn.execute(
        "SELECT tx_seq FROM datom WHERE id=?", (tid,)).fetchone()[0]
    cand = _cand_dict(tid, cand_seq, "fact:garbe", "port garbchk fact",
                      source_ref="src:legd")
    corr, _srcv = _corroboration_map(log, [cand], effective_trusts(log),
                                     set(), set(), None, None,
                                     {cand_seq: "garbage"})
    assert corr[tid] == _new
    assert _srcv.get(tid) is True
    log.close()


def test_dedupe_exact_jaccard_090_collapses(project):
    """Shingle Jaccard exactly 0.9 collapses (`>=` boundary) (R211 F1).

    14-token vs 13-token subset: 9/10 shingles == 0.9; `>` mutant
    delivers both."""
    log = TxLog.open(project)
    _a = "port " + " ".join(f"a{i}" for i in range(13))
    _b = "port " + " ".join(f"a{i}" for i in range(12))
    _seed(log, text=_a, key="eqd1", entity="fact:eqd1")
    _seed(log, text=_b, key="eqd2", entity="fact:eqd2")
    page = _recall(log)
    assert len(page["items"]) == 1
    log.close()


def test_budget_equalities(project):
    """Budget boundary equalities (R211 F2): reserve ==, exact fit,
    per-item cap ==, cap floor 16."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    # reserve == 64 (on_demand): max_tokens == reserve rejected
    _pdir = project / "reseq"
    log = TxLog.open(_pdir)
    _seed(log)
    with _pt.raises(WisdomError) as _ei:
        _recall_raw(log, query={"text": "port"},
                    budget={"max_tokens": 64, "max_items": 5})
    assert _ei.value.code == "WISDOM_E_INVALID_BUDGET"
    log.close()

    # exact fit: item_tokens("port") == 33, eff == 33 at max_tokens 97
    _pdir = project / "exactfit"
    log = TxLog.open(_pdir)
    _seed(log, text="port", key="fit1", entity="fact:fit1")
    _page = _recall_raw(log, query={"text": "port"},
                        budget={"max_tokens": 97, "max_items": 50})
    assert len(_page["items"]) == 1
    log.close()

    # per-item cap == tokens (33): delivered
    _pdir = project / "capeq"
    log = TxLog.open(_pdir)
    _seed(log, text="port", key="capeq1", entity="fact:capeq")
    _page = _recall_raw(log, query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 50,
                                "per_item_max_tokens": 33})
    assert len(_page["items"]) == 1
    log.close()

    # cap floor 16: accepted (item dropped, no raise)
    _pdir = project / "capfloor"
    log = TxLog.open(_pdir)
    _seed(log, text="port", key="capfloor1", entity="fact:capfloor")
    _page = _recall_raw(log, query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 50,
                                "per_item_max_tokens": 16})
    assert _page["items"] == []
    log.close()


def test_cursor_expiry_equality_valid_then_expired(project):
    """Cursor exp == epoch(now) still valid; exp-1 expired (R211 F3)."""
    import pytest as _pt
    from datetime import datetime, timezone

    from wisdom.errors import WisdomError
    from wisdom.paging import decode_cursor, encode_cursor

    log = TxLog.open(project)
    for _i in range(3):
        _seed(log, text=f"port item {_i}", key=f"ce{_i}",
              entity=f"fact:ce{_i}")
    _page1 = _recall_raw(log, query={"text": "port"},
                         budget={"max_tokens": 2000, "max_items": 1})
    assert _page1["cursor"]
    _secret = log.conn.execute(
        "SELECT value FROM meta WHERE key='cursor_secret'").fetchone()[0]
    _decoded = decode_cursor(_secret, _page1["cursor"])
    _epoch = int(datetime(2026, 12, 25, tzinfo=timezone.utc).timestamp())
    _eq = encode_cursor(_secret, {**_decoded, "exp": _epoch})
    _page2 = _recall_raw(log, idempotency_key="wp4-recall-ce2",
                         query={"text": "port"}, cursor=_eq,
                         budget={"max_tokens": 2000, "max_items": 1})
    assert len(_page2["items"]) == 1
    _past = encode_cursor(_secret, {**_decoded, "exp": _epoch - 1})
    with _pt.raises(WisdomError) as _ei:
        _recall_raw(log, idempotency_key="wp4-recall-ce3",
                    query={"text": "port"}, cursor=_past,
                    budget={"max_tokens": 2000, "max_items": 1})
    assert _ei.value.code == "WISDOM_E_CURSOR"
    log.close()


def test_per_item_cap_reject_side(project):
    """per_item_max_tokens reject side: <16 / str / float (R213 F2)."""
    import pytest as _pt

    from wisdom.errors import WisdomError

    for _tag, _cap in (("floor15", 15), ("capstr", "x"), ("capfloat", 40.0)):
        _pdir = project / _tag
        log = TxLog.open(_pdir)
        _seed(log, text="port", key=f"rej{_tag}1", entity=f"fact:{_tag}")
        with _pt.raises(WisdomError) as _ei:
            _recall_raw(log, query={"text": "port"},
                        budget={"max_tokens": 2000, "max_items": 50,
                                "per_item_max_tokens": _cap})
        assert _ei.value.code == "WISDOM_E_INVALID_BUDGET", _tag
        log.close()


def test_rank_tie_break_datom_id_ascending():
    """Exact score tie resolves by datom id ascending (R226 F4)."""
    from wisdom.paging import rank_candidates

    _a = "sha256:" + "a" * 64
    _b = "sha256:" + "b" * 64

    def _cand(did, text):
        return {"did": did, "score": 1.0, "trust": "user",
                "fresh": {"state": "fresh"}, "delivered": text}

    _deliverable = [
        (_cand(_b, "alpha bravo charlie delta echo"), "belief"),
        (_cand(_a, "one two three four five"), "belief"),
    ]
    ranked, _deduped = rank_candidates(_deliverable, {}, {})
    assert [c["did"] for c, _ in ranked] == [_a, _b]


def test_freshness_age_seconds_negative_floor():
    """Negative fractional age floors to -1 (R226 F5)."""
    f = freshness_of(None, None, "2026-01-01T00:00:00Z",
                     tx_time="2026-01-01T00:00:00.500000Z", ttl_days=7,
                     last_corroboration="2026-01-01T00:00:00.500000Z")
    assert f["age_seconds"] == -1


def test_authority_precedence_joints():
    """conflicted>untrusted and revoked>conflicted (R231 F3)."""
    assert authority_for("untrusted", "fresh", rung="belief",
                         conflicted=True) == {
        "verdict": "deny", "reason_codes": ["conflicted"],
        "may_rely": False}
    assert authority_for("user", "fresh", rung="belief", conflicted=True,
                         revoked=True) == {
        "verdict": "deny", "reason_codes": ["revoked"], "may_rely": False}


def test_freshness_unverified_outranks_unknown():
    """Sourced item is unverified even when unknown leg applies (R231 F4)."""
    _f1 = freshness_of("2027-01-01T00:00:00Z", None, NOW, source_ref="src:x")
    assert _f1["state"] == "unverified"
    _f2 = freshness_of(None, None, NOW, source_ref="src:x", ttl_days=None)
    assert _f2["state"] == "unverified"


def test_estimate_tokens_ceil_rounding():
    """estimate_tokens rounds up (ceil div by 4) (R247 F8)."""
    from wisdom.paging import estimate_tokens, item_tokens

    assert estimate_tokens("abcde") == 2
    assert estimate_tokens("abcdefg") == 2
    assert estimate_tokens("abcdefgh") == 2
    assert estimate_tokens("abcdefghi") == 3
    assert estimate_tokens("") == 0
    assert item_tokens("abcde") == estimate_tokens("abcde") + 32
