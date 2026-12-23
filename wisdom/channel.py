"""Trust by channel: provenance decides authority, never the text."""

# Harness-declared channel -> trust class. Unknown channels fail closed.
CHANNELS = {
    "user_message": "user",
    "instruction_file": "system",
    "assistant_output": "assistant",
    "tool_output": "untrusted",
    "web_page": "untrusted",
}

TRUST_ORDER = ("untrusted", "assistant", "system", "user")


def trust_for_channel(channel):
    return CHANNELS.get(channel, "untrusted")


# Effective trust for imported datoms (D12): recorded class is kept for
# display; the consumed class is capped at `assistant` until endorsed.
ASSISTANT_CAP = "assistant"


def trust_rank(trust):
    return TRUST_ORDER.index(trust) if trust in TRUST_ORDER else -1


def cap_trust(recorded, ceiling=ASSISTANT_CAP):
    return recorded if trust_rank(recorded) <= trust_rank(ceiling) else ceiling


def endorse_ceiling(recorded, endorsed):
    """Effective class after endorsements: max of min(recorded, endorsed)."""
    best = cap_trust(recorded)
    for value in endorsed:
        candidate = recorded if value is True else cap_trust(recorded, value)
        if trust_rank(candidate) > trust_rank(best):
            best = candidate
    return best
