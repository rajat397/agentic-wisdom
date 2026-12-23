"""Typed errors with the protocol's stable codes (Appendix B subset)."""


class WisdomError(Exception):
    def __init__(self, code, message="", retriable=False):
        self.code = code
        self.message = message
        self.retriable = retriable
        super().__init__(f"{code}: {message}" if message else code)


INVALID_REQUEST = "WISDOM_E_INVALID_REQUEST"
TRUST_ESCALATION = "WISDOM_E_TRUST_ESCALATION"
