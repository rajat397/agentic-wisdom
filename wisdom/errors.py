"""Typed errors with the protocol's stable codes (Appendix B subset)."""


class WisdomError(Exception):
    def __init__(self, code, message="", retriable=False):
        self.code = code
        self.message = message
        self.retriable = retriable
        super().__init__(f"{code}: {message}" if message else code)


INVALID_REQUEST = "WISDOM_E_INVALID_REQUEST"
TRUST_ESCALATION = "WISDOM_E_TRUST_ESCALATION"
PROMOTION_DENIED = "WISDOM_E_PROMOTION_DENIED"
NEEDS_CORROBORATION = "WISDOM_E_NEEDS_CORROBORATION"
OWNER_REQUIRED = "WISDOM_E_OWNER_REQUIRED"
TARGET_NOT_FOUND = "WISDOM_E_TARGET_NOT_FOUND"
BUDGET_TOO_SMALL = "WISDOM_E_BUDGET_TOO_SMALL"
UNAUTHORIZED = "WISDOM_E_UNAUTHORIZED"
IDEMPOTENCY_MISMATCH = "WISDOM_E_IDEMPOTENCY_MISMATCH"
CURSOR = "WISDOM_E_CURSOR"
SECRET_BLOCKED = "WISDOM_E_SECRET_BLOCKED"
