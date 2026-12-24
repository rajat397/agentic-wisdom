"""WP4 S1 RED tests: freshness 5-state (spec 8.10), authority truth table
(8.7/C-208), mandatory payload (10.7), expired exclusion (10.3/11.1)."""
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
