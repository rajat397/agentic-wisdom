"""Canonical JSON encoding (JCS subset).

The log hashes canonical bytes, so this module is the root every datom id and
transaction digest depends on. Rules are added test-first as the spec's
hash-stability vectors require them.
"""

import json
import math
import unicodedata
from decimal import Decimal


def reject_nonfinite_constant(c):
    """json parse_constant hook: NaN/Infinity literals are not valid JSON here."""
    raise ValueError(f"non-finite JSON constant: {c}")


def strict_float(s):
    """json parse_float hook: exponent overflow to inf is rejected at load."""
    v = float(s)
    if not math.isfinite(v):
        raise ValueError(f"non-finite JSON number: {s}")
    return v


def _normalize(value):
    """Apply NFC to every string (keys included); leave other JSON types alone."""
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        _out = {}
        for k, v in value.items():
            _nk = _normalize(k)
            if _nk in _out:
                # NFC-colliding keys would silently collapse (R86 F8)
                raise ValueError(f"NFC-colliding object keys: {_nk!r}")
            _out[_nk] = _normalize(v)
        return _out
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    return value


def _number(value):
    """Format a JSON number the way JCS (ECMAScript Number::toString) does."""
    if isinstance(value, bool):
        raise TypeError("bool is not a number")
    if isinstance(value, int):
        # Exact integers are kept exact; the spec forbids exact quantities as
        # JSON numbers beyond 2^53, so a larger int is a caller error, not ours
        # to round silently.
        return str(value)
    if not math.isfinite(value):
        raise ValueError("non-finite numbers are not valid JSON")
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    t = Decimal(repr(abs(value))).as_tuple()
    digits = list(t.digits)
    exp = t.exponent
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exp += 1
    k = len(digits)
    n = exp + k
    ds = "".join(str(d) for d in digits)
    if k <= n <= 21:
        out = ds + "0" * (n - k)
    elif 0 < n <= 21:
        out = ds[:n] + "." + ds[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + ds
    else:
        mantissa = ds[0] + ("." + ds[1:] if k > 1 else "")
        out = mantissa + "e" + ("+" if n - 1 >= 0 else "-") + str(abs(n - 1))
    return sign + out


def _serialize(value):
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, list):
        return "[" + ",".join(_serialize(v) for v in value) + "]"
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str):
                raise TypeError("JSON object keys must be strings")
        # JCS orders keys by UTF-16 code units, which differs from code-point
        # order only for characters outside the BMP.
        keys = sorted(value, key=lambda s: s.encode("utf-16-be"))
        return "{" + ",".join(
            json.dumps(k, ensure_ascii=False) + ":" + _serialize(value[k]) for k in keys
        ) + "}"
    raise TypeError(f"not a JSON type: {type(value).__name__}")


def canonical_bytes(value):
    """Encode a JSON value to the canonical bytes used for hashing."""
    return _serialize(_normalize(value)).encode("utf-8")
