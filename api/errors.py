"""Typed error → HTTP status, in one place.

Source of truth: `docs/API_AND_WEBSOCKET_SPEC.md` §9, `…rev3.md` §9.10, §14.10.

Design decisions worth knowing:

1. **One table, not one `if` per route.** Every refusal in NOEMA already carries a stable
   `code`; this module is the only place that decides what status that code becomes. A route
   that invents its own status is a route that will disagree with the next one.
2. **`code` is the wire contract, the number is the transport.** The browser keys its copy off
   `code`, so the mapping can change without breaking a client, and the tests assert both.
3. **Read-only and not-ready are 503, never 500.** They are states of the deployment, not
   defects in the request, and a client should be able to tell the difference.
4. **Unknown errors do not leak.** An unexpected exception becomes a 500 with a generic code;
   the exception text goes to the log, not to the response, because it can contain a path.
"""
from __future__ import annotations

from typing import Any

from core.errors import NoemaError

#: `code` → HTTP status. Anything absent is a 500 with a generic body.
STATUS_BY_CODE: dict[str, int] = {
    # ---- request shape -------------------------------------------------------
    "SCHEMA_INVALID": 422,
    "INVARIANT_VIOLATION": 422,
    "CAPABILITY_UNSUPPORTED": 422,
    "CONTINUATION_PARENT_REQUIRED": 422,
    "CONTINUATION_EMPTY": 422,
    "CONTINUATION_PARENT_IDENTITY": 422,
    "CONTINUATION_PARENT_STALE": 422,
    "CONTINUATION_SEQUENCE_MISMATCH": 422,
    "CONTINUATION_TEXT_IDS_DISAGREE": 422,
    "CONTINUATION_WRONG_CONVERSATION": 422,
    "CONTINUATION_OUT_OF_BOUNDS": 422,
    "CONTINUATION_PARENT_UNUSABLE": 422,
    # ---- storage and checkpoint states --------------------------------------
    # `CACHE_INVALIDATED` is documented as a disclosure rather than a request failure, but if it
    # ever reaches a route it is a conflict, not a 500: the caller asked for a reuse that cannot
    # be honoured and can act on being told so.
    "CACHE_INVALIDATED": 409,
    "CHECKPOINT_EXPIRED": 410,
    "CHECKPOINT_INCOMPATIBLE_DETAILED": 409,
    "INVALID_TRANSITION": 409,
    "BACKUP_FAILED": 500,
    "RESTORE_REFUSED": 409,
    # ---- phase 1.10 / 1.9 refusals ------------------------------------------
    "FANOUT_REFUSED": 422,
    "BUDGET_EXCEEDED": 422,
    "DUPLICATE_REQUEST": 409,
    "RUN_CANCELLED": 409,
    "STEERING_CLAIM_REFUSED": 422,
    "DECISION_MODE_REFUSED": 422,
    # ---- conflicts that resolve by looking, not by retrying blindly ----------
    "DUPLICATE_REQUEST": 409,
    "ATTEMPT_IN_FLIGHT": 409,
    "ATTEMPT_UNCERTAIN": 409,
    "ATTEMPT_NOT_RETRYABLE": 409,
    "RETRY_PLAN_CHANGED": 409,
    "RETRY_SEQUENCE_CHANGED": 409,
    "MODEL_MISMATCH": 409,
    "PLAN_CHANGED": 409,
    "CHECKPOINT_INCOMPATIBLE": 409,
    # ---- missing things ------------------------------------------------------
    "RETRY_PARENT_MISSING": 404,
    "CONVERSATION_NOT_FOUND": 404,
    # ---- deployment states ---------------------------------------------------
    "STORE_READ_ONLY": 503,
    "STORE_NOT_READY": 503,
    "STORE_DIR_UNAVAILABLE": 503,
    "MIGRATION_BLOCKED": 503,
    # ---- budgets and limits --------------------------------------------------
    "BUDGET_EXCEEDED": 429,
    "GUARDRAIL_TRIPPED": 422,
}

_DEFAULT_STATUS = 500
_SAFE_UNKNOWN = {"code": "INTERNAL_ERROR", "detail": "an unexpected error occurred"}


def status_for(error: BaseException) -> int:
    """The HTTP status for this exception. Never raises."""
    if isinstance(error, NoemaError):
        return STATUS_BY_CODE.get(error.code, _DEFAULT_STATUS)
    return _DEFAULT_STATUS


def payload_for(error: BaseException) -> dict[str, Any]:
    """The response body: a stable `code`, a human `detail`, and the context fields.

    Context is included on purpose — `expected`/`received`/`parent` are what let the browser
    explain a refusal — but only for typed NOEMA errors. An untyped exception carries paths
    and stack fragments, so it is reduced to a generic body.
    """
    if not isinstance(error, NoemaError):
        return dict(_SAFE_UNKNOWN)
    body: dict[str, Any] = {"code": error.code, "detail": error.detail}
    if error.context:
        body["context"] = {k: v for k, v in error.context.items()}
    return body


class StoreNotReady(NoemaError):
    """The store is open read-only (degraded) and this route would write to it."""

    code = "STORE_NOT_READY"


class ConversationNotFound(NoemaError):
    code = "CONVERSATION_NOT_FOUND"
