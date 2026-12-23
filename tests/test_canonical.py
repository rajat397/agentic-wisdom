"""Canonical JSON (JCS subset) tests - the foundation every hash depends on."""

from wisdom.canonical import canonical_bytes


def test_canonical_sorts_keys():
    assert canonical_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}'


def test_canonical_nfc():
    # JCS requires Unicode NFC: "e" + combining acute must equal the precomposed form.
    assert canonical_bytes({"s": "e\u0301"}) == canonical_bytes({"s": "\u00e9"}) == b'{"s":"\xc3\xa9"}'

