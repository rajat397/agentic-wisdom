"""Canonical JSON (JCS subset) tests - the foundation every hash depends on."""

from wisdom.canonical import canonical_bytes


def test_canonical_sorts_keys():
    assert canonical_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}'


def test_canonical_nfc():
    # JCS requires Unicode NFC: "e" + combining acute must equal the precomposed form.
    assert canonical_bytes({"s": "e\u0301"}) == canonical_bytes({"s": "\u00e9"}) == b'{"s":"\xc3\xa9"}'


def test_canonical_numbers():
    assert canonical_bytes({"n": 10, "m": 1.5}) == b'{"m":1.5,"n":10}'
    # Exact quantities travel as decimal strings and are never reformatted.
    assert (
        canonical_bytes({"v": "12345678901234567890.0001", "u": "007"})
        == b'{"u":"007","v":"12345678901234567890.0001"}'
    )


def test_canonical_integral_float():
    # JCS/ECMAScript prints an integral double without a trailing ".0".
    assert canonical_bytes({"x": 1.0}) == b'{"x":1}'


