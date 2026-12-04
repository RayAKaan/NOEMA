"""Typed errors. Every failure in NOEMA has a code; nothing returns a bare 500.

Codes are stable strings — the API surfaces them verbatim (API_AND_WEBSOCKET_SPEC §9) and
the frontend keys copy off them, so a rename is a breaking change.
"""
from __future__ import annotations


class NoemaError(Exception):
    """Base class. `code` is part of the wire contract."""

    code = "NOEMA_ERROR"

    def __init__(self, detail: str = "", **context: object) -> None:
        super().__init__(detail or self.code)
        self.detail = detail
        self.context = context

    def to_dict(self) -> dict[str, object]:
        return {"code": self.code, "detail": self.detail, "context": self.context}


class SchemaError(NoemaError):
    code = "SCHEMA_INVALID"


class CapabilityUnsupported(NoemaError):
    """Requested mechanism is not supported by this model/runtime combination.

    Raised instead of silently no-op-ing. BRANCHING spec §8.
    """

    code = "CAPABILITY_UNSUPPORTED"


class CacheInvalidated(NoemaError):
    """Not an error at the API level: a disclosure. Carried as an exception inside the
    compiler's plan only when a caller insists on reuse that is unsafe."""

    code = "CACHE_INVALIDATED"


class CheckpointIncompatible(NoemaError):
    code = "CHECKPOINT_INCOMPATIBLE"


class CheckpointExpired(NoemaError):
    code = "CHECKPOINT_EXPIRED"


class GuardrailTripped(NoemaError):
    code = "GUARDRAIL_TRIPPED"


class InvalidTransition(NoemaError):
    code = "INVALID_TRANSITION"


class InvariantViolation(NoemaError):
    code = "INVARIANT_VIOLATION"


class BudgetExceeded(NoemaError):
    code = "BUDGET_EXCEEDED"


class ModelMismatch(NoemaError):
    code = "MODEL_MISMATCH"
