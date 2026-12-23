"""Datom identity tests - content-addressed ids from the spec's vectors."""

from wisdom.datom import datom_id

VECTOR_5 = {
    "a": "wisdom.fact.claim",
    "e": "fact:demo",
    "op": "assert",
    "provenance": {
        "actor": "user:rajat",
        "channel": "user_message",
        "harness_id": "opencode",
        "session_id": "session:demo",
        "source_ref": None,
    },
    "trust": "user",
    "v": "SQLite is embedded",
    "valid_from": None,
    "valid_to": None,
}

VECTOR_5_ID = "sha256:5de825e62b21f210594f03d758ca3d04d3baa3311b840c5cfb920202d5b98ddf"


def test_datom_id_matches_spec_vector():
    assert datom_id(VECTOR_5) == VECTOR_5_ID


def test_datom_id_excludes_tx_coordinates():
    # The same claim at a different log position keeps one identity.
    first = datom_id({**VECTOR_5, "tx_seq": 1, "tx_time": "2026-12-23T00:00:00.000000Z"})
    later = datom_id({**VECTOR_5, "tx_seq": 99, "tx_time": "2026-12-24T12:00:00.000000Z"})
    assert first == later == VECTOR_5_ID

