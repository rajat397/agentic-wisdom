"""Secret screening at the write boundary.

Memory is long-lived, so a credential that enters it outlives its session.
The detectors are shape-based (provider key formats), and matching is
fail-closed: a detected secret blocks the whole write.
"""

import re

DETECTORS = [
    ("anthropic", re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}")),
    ("openai", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("aws", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github", re.compile(r"\bghp_[A-Za-z0-9]{36}\b")),
]


def find_secret(text):
    """Return the detector name of the first secret shape found, else None."""
    if not isinstance(text, str):
        return None
    for name, pattern in DETECTORS:
        if pattern.search(text):
            return name
    return None
