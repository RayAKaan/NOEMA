"""An evaluation-only hybrid of ruleset v3 and a LAYA candidate.

Why this lives in `experiments/` and not in `core/decision/providers/`: NOEMA's product path has
one provider name (`PROVIDER_NAMES`), the API's provider allowlist is fixed, suggestion mode is
off, and no automatic routing exists. A hybrid asked for by the Phase 1.5 brief is a *measuring
instrument* — "what would a deployment that keeps v3 and consults LAYA only where v3 gives up be
worth?" — and the honest place for an instrument nobody has measured is outside the product
surface. `load_provider` still refuses the name `hybrid`, so it cannot be selected by an
environment variable and cannot be reached by accident.

The rule, fixed in advance and not tuned on any held-out data:

    ask v3.  If v3 answers `other` (its "none of these operations" label, and the largest error
    destination in the Phase 1.4.1 report), ask LAYA.  Take LAYA's answer if it is a different
    label; otherwise keep v3's.

`defer_on` is a parameter so an ablation can widen or narrow the deferral, and every row records
which arm answered (`reason = "answered_by:<arm>"`), because a hybrid that silently answers from
one arm and reports the other's reputation is exactly the kind of number this project refuses to
publish.

There is no confidence threshold here on purpose. LAYA's probabilities are uncalibrated
(`PolicyConfig` refuses `min_confidence` unless `calibrated=True`), and a threshold picked before
any measurement would be a number invented to look rigorous. If a calibrated threshold is ever
justified, it is fitted on train/val — never on the test split — and it becomes a config value.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from core.decision.contracts import (
    DecisionRequest,
    DecisionResult,
    ProviderCapabilities,
    ProviderHealth,
    Status,
)
from core.decision.errors import (
    InvalidDecisionResponse,
    ProviderMisconfigured,
    ProviderTimeout,
    ProviderUnavailable,
)
from core.decision.provider import load_provider

#: Labels on which the primary has not identified an operation, so the secondary is worth asking.
DEFAULT_DEFER_ON: tuple[str, ...] = ("other",)

#: Failures of the secondary arm that make the primary's answer stand rather than the run fail.
_SECONDARY_FAILURES = (ProviderUnavailable, ProviderTimeout, InvalidDecisionResponse,
                       ProviderMisconfigured)

ARM_PRIMARY = "primary"
ARM_SECONDARY = "secondary"


class HybridDecisionProvider:
    """v3 first, a model second, and a record of which one answered every row."""

    name = "hybrid"

    def __init__(self, primary: Any, secondary: Any, *,
                 defer_on: Sequence[str] = DEFAULT_DEFER_ON,
                 description: str = "") -> None:
        if primary is None or secondary is None:
            raise ProviderMisconfigured("the hybrid needs both arms; one of them is disabled")
        self.primary = primary
        self.secondary = secondary
        self.defer_on = tuple(defer_on)
        self.description = description
        self.counts: dict[str, int] = {ARM_PRIMARY: 0, ARM_SECONDARY: 0,
                                       "secondary_failed": 0, "deferred": 0}

    # -- construction -------------------------------------------------------- #
    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> "HybridDecisionProvider":
        """Build from a configuration document: `{"primary": {...}, "secondary": {...}}`.

        Each arm is built by the same `load_provider` the product uses, so a config that names
        `deterministic_v2` or `deterministic_v1` as the primary works without special cases.
        """
        primary_config = config.get("primary") or {"provider": "deterministic"}
        secondary_config = config.get("secondary")
        if not isinstance(secondary_config, Mapping):
            raise ProviderMisconfigured("the hybrid's secondary arm is not configured")
        primary = load_provider(primary_config)
        secondary = load_provider(secondary_config)
        if secondary is None:
            raise ProviderMisconfigured("the hybrid's secondary arm is disabled")
        defer_on = config.get("defer_on", DEFAULT_DEFER_ON)
        if isinstance(defer_on, str):
            defer_on = [defer_on]
        for label in defer_on:
            if not isinstance(label, str) or not label.strip():
                raise ProviderMisconfigured("defer_on must hold labels")
        return cls(primary, secondary, defer_on=tuple(defer_on),
                   description=str(config.get("description", "")))

    # -- provider protocol --------------------------------------------------- #
    async def decide(self, request: DecisionRequest) -> DecisionResult:
        first = await self.primary.decide(request)
        if not self._should_defer(first):
            self.counts[ARM_PRIMARY] += 1
            return replace(first, provider=self.name, reason=f"answered_by:{ARM_PRIMARY}")

        self.counts["deferred"] += 1
        try:
            second = await self.secondary.decide(request)
        except _SECONDARY_FAILURES as exc:
            # The secondary is an *addition*. Its absence must not make the decision worse than
            # the baseline it is being compared against, and it must not be invisible either.
            self.counts["secondary_failed"] += 1
            self.counts[ARM_PRIMARY] += 1
            return replace(first, provider=self.name, reason=f"answered_by:{ARM_PRIMARY}",
                           latency_ms=_sum_latency(first, None),
                           warnings=tuple(first.warnings)
                           + (f"hybrid_secondary_failed:{type(exc).__name__}",))

        if second.decision.label is None or second.decision.label in self.defer_on:
            self.counts[ARM_PRIMARY] += 1
            return replace(first, provider=self.name, reason=f"answered_by:{ARM_PRIMARY}",
                           latency_ms=_sum_latency(first, second),
                           warnings=tuple(first.warnings)
                           + (f"hybrid_secondary_also_said:{second.decision.label}",))

        self.counts[ARM_SECONDARY] += 1
        return replace(
            second,
            provider=self.name,
            reason=f"answered_by:{ARM_SECONDARY}",
            latency_ms=_sum_latency(first, second),
            warnings=tuple(dict.fromkeys(tuple(first.warnings) + tuple(second.warnings)
                                         + ("hybrid_secondary_answered",))),
        )

    async def health(self) -> ProviderHealth:
        first = await self.primary.health()
        try:
            second = await self.secondary.health()
            second_state = f"{second.state}" + (f" ({second.detail})" if second.detail else "")
        except Exception as exc:  # a health check must never raise the run away
            second_state = f"health_failed:{type(exc).__name__}"
        ready = bool(first.ready)
        return ProviderHealth(
            provider=self.name,
            ready=ready,
            state=first.state if ready else f"primary_{first.state}",
            detail=(f"primary {first.state}; secondary {self.secondary.name} {second_state}; "
                    f"defers on {list(self.defer_on)}"
                    + (f"; {self.description}" if self.description else "")),
            model_loaded=first.model_loaded,
            checkpoint_revision=first.checkpoint_revision,
        )

    async def capabilities(self) -> ProviderCapabilities:
        first = await self.primary.capabilities()
        second = await self.secondary.capabilities()
        return ProviderCapabilities(
            provider=self.name,
            version=f"{first.version}+{second.version}",
            tasks=tuple(first.tasks),
            max_options=first.max_options,
            probabilities=bool(first.probabilities or second.probabilities),
            abstains=bool(first.abstains or second.abstains),
            prediction_sets=bool(first.prediction_sets or second.prediction_sets),
            requires_model=bool(first.requires_model or second.requires_model),
            checkpoint=first.checkpoint,
            notes=(f"evaluation-only hybrid: {first.provider} first, {second.provider} when the "
                   f"label is in {list(self.defer_on)}; not selectable in the product path"),
        )

    async def close(self) -> None:
        for arm in (self.primary, self.secondary):
            try:
                await arm.close()
            except Exception:  # closing one arm must not strand the other
                pass

    # -- internals ----------------------------------------------------------- #
    def _should_defer(self, result: DecisionResult) -> bool:
        if result.status is not Status.SUGGESTED:
            # A provider that abstained, refused or is unavailable has not left an operation to
            # improve on, and asking a second model to overrule a refusal is a policy change.
            return False
        label = result.decision.label
        return label is not None and label in self.defer_on


def _sum_latency(first: DecisionResult, second: DecisionResult | None) -> float | None:
    parts = [r.latency_ms for r in (first, second) if r is not None and r.latency_ms is not None]
    return round(sum(parts), 2) if parts else None


def arm_of(result: DecisionResult) -> str | None:
    """`primary`/`secondary` when the result says which arm answered, else `None`."""
    reason = result.reason or ""
    if reason.startswith("answered_by:"):
        return reason.split(":", 1)[1] or None
    return None
