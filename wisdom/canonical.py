"""Canonical JSON encoding (JCS subset).

The log hashes canonical bytes, so this module is the root every datom id and
transaction digest depends on. Rules are added test-first as the spec's
hash-stability vectors require them.
"""

import json
import unicodedata


def _normalize(value):
    """Apply NFC to every string (keys included); leave other JSON types alone."""
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {_normalize(k): _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    return value


def canonical_bytes(value):
    """Encode a JSON value to the canonical bytes used for hashing."""
    return json.dumps(
        _normalize(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
