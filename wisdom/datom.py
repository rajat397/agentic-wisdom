"""Datom identity: content-addressed ids over canonical content.

A datom's id covers exactly what the belief *is* - never where it sits in the
log - so the same claim from the same provenance has one identity forever.
"""

import hashlib

from .canonical import canonical_bytes
from .errors import STORAGE, WisdomError

DOMAIN = b"wisdom-datom-v1\n"

# Assigned by the log, not part of the claim.
_EXCLUDED = ("id", "tx_seq", "tx_time")


def datom_id(datom):
    """Return ``sha256:<hex>`` for a datom's content."""
    content = {k: v for k, v in datom.items() if k not in _EXCLUDED}
    try:
        canon = canonical_bytes(content)
    except (ValueError, TypeError, OverflowError, RecursionError,
                                        MemoryError) as err:
        raise WisdomError(
            STORAGE, f"corrupt datom content: {err}") from err
    return "sha256:" + hashlib.sha256(DOMAIN + canon).hexdigest()
