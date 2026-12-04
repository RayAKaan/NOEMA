"""Typed failures of the decision subsystem.

Each one exists because the alternative is a lie of a specific shape:

* `ProviderUnavailable` — the provider could not be reached at all (not installed, not started,
  model absent, worker dead). Distinct from a provider that answered "I do not know".
* `ProviderTimeout` — a deadline passed. Distinct from unavailable: the request may have been
  executed, so a caller must not retry blindly.
* `InvalidDecisionResponse` — the provider answered with something that is not the contract: bad
  JSON, an unknown label, a candidate that was never offered, a missing field. The response is
  discarded whole; no partially-parsed decision is ever used.
* `DecisionError` — base class, so a caller can catch the family.

None of these subclass `NoemaError`. That is deliberate: a decision failure must never be
catchable by code that is handling engine failures, because the two have nothing to do with each
other and a broad `except NoemaError` around a generation call must not swallow a decision fault.
"""
from __future__ import annotations


class DecisionError(Exception):
    """Base class for the decision subsystem."""

    code = "DECISION_ERROR"

    def __init__(self, detail: str = "", **context: object) -> None:
        super().__init__(detail or self.code)
        self.detail = detail
        self.context = context

    def to_dict(self) -> dict[str, object]:
        return {"code": self.code, "detail": self.detail, "context": self.context}


class ProviderUnavailable(DecisionError):
    code = "DECISION_PROVIDER_UNAVAILABLE"


class ProviderTimeout(DecisionError):
    code = "DECISION_PROVIDER_TIMEOUT"


class InvalidDecisionResponse(DecisionError):
    code = "DECISION_INVALID_RESPONSE"


class ProviderMisconfigured(DecisionError):
    """The provider's own configuration is wrong (bad host, missing checkpoint pin).

    Raised at construction, not per request: a provider that cannot be trusted to talk to the
    right service should not exist as an object at all.
    """

    code = "DECISION_PROVIDER_MISCONFIGURED"
