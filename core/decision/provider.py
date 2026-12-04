"""The provider protocol and its loader.

The protocol is the seam that keeps LAYA replaceable. It has four methods, and the two that are
easy to forget matter most:

* `capabilities()` — what this provider *claims* it can do. Nobody verifies these claims at
  runtime; they are used to decide whether to call the provider at all, and they are reported in
  the interface so a claim is visible rather than implied.
* `health()` — whether it is usable *now*. A provider whose model is not downloaded is not
  unhealthy in the medical sense: it is `installed_but_model_missing`, and the interface says
  exactly that instead of showing a red dot.

`load_provider` is the only place names become objects. It is also where "disabled" lives: the
disabled mode returns `None`, which every caller must handle by using the deterministic path. A
disabled provider is not an error and must never raise.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from .contracts import (
    DecisionRequest,
    DecisionResult,
    ProviderCapabilities,
    ProviderHealth,
    Status,
)


@runtime_checkable
class DecisionProvider(Protocol):
    """What a decision provider must implement."""

    name: str

    async def decide(self, request: DecisionRequest) -> DecisionResult:
        ...

    async def health(self) -> ProviderHealth:
        ...

    async def capabilities(self) -> ProviderCapabilities:
        ...

    async def close(self) -> None:
        ...


#: `deterministic` is ruleset v3 (the current baseline). `deterministic_v2` is the frozen Phase 1.4
#: ruleset and `deterministic_v1` the frozen Phase 1.3 one; both stay addressable so every claim about
#: an improvement can be re-run against the exact code that produced the earlier number.
PROVIDER_NAMES = ("deterministic", "deterministic_v2", "deterministic_v1", "laya", "null")


class NullDecisionProvider:
    """A provider that is always unavailable, used as an explicit placeholder.

    It exists so that code paths which must degrade cannot accidentally get a *working* provider:
    asking the null provider always yields `unavailable`, and the orchestrator falls back. It is
    also the honest representation of "the mode is disabled but the caller asked anyway".
    """

    name = "null"

    async def decide(self, request: DecisionRequest) -> DecisionResult:
        return DecisionResult(
            request_id=request.request_id,
            provider=self.name,
            provider_version="0",
            status=Status.UNAVAILABLE,
            reason="the decision provider is disabled or unset",
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(provider=self.name, ready=False, state="disabled",
                              detail="no provider is configured")

    async def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(provider=self.name, version="0", tasks=(),
                                    notes="placeholder; never returns a decision")

    async def close(self) -> None:
        return None


def load_provider(config: Mapping[str, Any] | None) -> DecisionProvider | None:
    """Build a provider from configuration. Returns `None` when the provider is disabled.

    Accepted shapes::

        {"provider": "disabled"}                       -> None
        {"provider": "deterministic"}                  -> DeterministicDecisionProvider (ruleset v3)
        {"provider": "deterministic_v2"}               -> DeterministicV2DecisionProvider (frozen v2)
        {"provider": "deterministic_v1"}               -> DeterministicV1DecisionProvider (frozen v1)
        {"provider": "laya", "base_url": "http://127.0.0.1:8731", ...} -> LayaHTTPDecisionProvider
        {"provider": "null"}                           -> NullDecisionProvider

    An unknown provider name raises rather than silently degrading: a typo in a deployment's
    configuration must not quietly turn a feature off.
    """
    if config is None:
        return None
    name = str(config.get("provider", "disabled")).strip().lower()
    if name in ("disabled", "off", "none"):
        return None

    if name == "deterministic":
        from .providers.deterministic import DeterministicDecisionProvider

        return DeterministicDecisionProvider()

    if name == "deterministic_v2":
        from .providers.deterministic_v2 import DeterministicV2DecisionProvider

        return DeterministicV2DecisionProvider()

    if name == "deterministic_v1":
        from .providers.deterministic_v1 import DeterministicV1DecisionProvider

        return DeterministicV1DecisionProvider()

    if name == "null":
        return NullDecisionProvider()

    if name == "laya":
        from .providers.laya_http import LayaHTTPDecisionProvider

        return LayaHTTPDecisionProvider.from_config(config)

    raise ValueError(f"unknown decision provider {name!r}; expected one of {PROVIDER_NAMES}")
