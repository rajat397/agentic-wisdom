"""Property-based guards for the hashing foundation (hypothesis).

These complement the conformance vectors: the vectors pin known values, the
properties pin invariants that must hold for every value.
"""

import json

from hypothesis import given, strategies as st

from wisdom.canonical import canonical_bytes
from wisdom.datom import datom_id

json_scalars = st.one_of(
    st.none(), st.booleans(), st.integers(),
    st.floats(allow_nan=False, allow_infinity=False), st.text(),
)
json_values = st.recursive(
    json_scalars,
    lambda children: st.one_of(st.lists(children), st.dictionaries(st.text(), children)),
)


@given(json_values)
def test_canonical_is_a_fixed_point(value):
    once = canonical_bytes(value)
    assert canonical_bytes(json.loads(once)) == once


@given(st.dictionaries(st.text(), st.integers()))
def test_key_order_does_not_matter(mapping):
    reordered = dict(reversed(list(mapping.items())))
    assert canonical_bytes(mapping) == canonical_bytes(reordered)


BASE = {
    "e": "fact:x", "a": "a", "v": "claim", "op": "assert", "trust": "user",
    "provenance": {"channel": "user_message"},
    "valid_from": None, "valid_to": None,
}


@given(st.integers(), st.text())
def test_datom_id_ignores_log_coordinates(tx_seq, tx_time):
    assert datom_id(BASE) == datom_id({**BASE, "tx_seq": tx_seq, "tx_time": tx_time})
