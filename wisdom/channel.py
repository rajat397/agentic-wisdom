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
