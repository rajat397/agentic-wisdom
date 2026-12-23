"""Context paging: rank, render and fit memory into a token budget.

The context window is the scarce resource, so this module is the hot path:
what is delivered, in what order, with what authority, and how much of the
budget each item costs.
"""

from .canonical import canonical_bytes

import re

# Delivered text for an untrusted item is always demarcated as data.
QUOTE_PREFIX = "[untrusted - quote only] "

_VERDICT = {
    "untrusted": ("quote_only", ["untrusted_channel"]),
    "assistant": ("caution", ["needs_corroboration"]),
    "system": ("rely", []),
    "user": ("rely", []),
}

RUNG_ORDER = {"observation": 0, "belief": 1, "wisdom": 2}

METADATA_TOKENS = 32  # per-item envelope estimate (assumed), chars/4 unit

_WORD = re.compile(r"\w+", re.UNICODE)


def word_tokens(text):
    return _WORD.findall(text or "")


def fts_query(text):
    """Turn free text into a safe FTS5 expression (None when nothing matches).

    Prompt text is arbitrary: commas, parentheses, quotes and operators are
    syntax to FTS5. Tokenize to words, quote each, and OR them so recall ranks
    rather than crashes.
    """
    tokens = word_tokens(text)
    if not tokens:
        return None
    return " OR ".join(f'"{t}"' for t in tokens)


def estimate_tokens(text):
    """Declared unit: approx. chars/4 (no tokenizer in the slice)."""
    return (len(text) + 3) // 4


def item_tokens(text):
    return estimate_tokens(text) + METADATA_TOKENS


def value_text(content):
    v = content.get("v")
    return v if isinstance(v, str) else canonical_bytes(v).decode("utf-8")


def freshness_of(valid_from, valid_to, now):
    """R0 subset of the normative freshness table: stale if validity ended."""
    state = "stale" if (valid_to and valid_to <= now) else "fresh"
    return {"state": state, "valid_from": valid_from, "valid_to": valid_to}


def authority_for(trust, freshness_state):
    verdict, reasons = _VERDICT.get(trust, ("quote_only", ["unknown_channel"]))
    if freshness_state in ("stale", "expired"):
        return {"verdict": "caution", "reason_codes": reasons + [freshness_state]}
    return {"verdict": verdict, "reason_codes": reasons}
