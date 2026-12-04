"""The interaction orchestrator: the only place the three modes exist.

`disabled` — nothing is called. The deterministic path runs, as it always did.
`shadow`   — the provider is asked *in addition to* the deterministic path, its answer is recorded,
             and **nothing else changes**. Not a hint, not an auto-fill: the record is the output.
`sign-off` — `suggest`: a validated recommendation is returned for the interface to show, the user
             confirms or dismisses it, and NOEMA acts only on that confirmation.

The orchestrator never touches a Reality, a token history, a cache plan or a checkpoint. Its
entire output is a `DecisionResult`, a `PolicyVerdict` and a record. That is the architecture
diagram's "policy gate" edge, and nothing downstream of it is implemented here on purpose.

Failure handling is uniform and boring, which is the point:

* provider raises / times out / answers garbage → the deterministic provider answers instead and
  the outcome says `fallback_used=True` with the provider's error attached;
* the policy gate rejects the answer → the verdict says why, and in `suggest` mode the interface
  simply shows nothing;
* the deterministic provider itself cannot answer (it cannot fail: it is rules) → no exception
  path exists.

A decision failure must never propagate into generation. That is enforced here by catching
`Exception` from the provider — deliberately broad, because the alternative is that a new provider
bug becomes a 500 on a chat request.
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from .contracts import DecisionRequest, DecisionResult, Status
from .errors import DecisionError
from .policy import PolicyConfig, PolicyVerdict, evaluate
from .provider import DecisionProvider
from .records import DecisionRecord, DecisionRecordStore


class Mode(str, Enum):
    DISABLED = "disabled"
    SHADOW = "shadow"
    SUGGEST = "suggest"

    @classmethod
    def parse(cls, value: str | None) -> Mode:
        if value is None or value == "":
            return cls.DISABLED
        try:
            return cls(str(value).strip().lower())
        except ValueError:
            raise ValueError(
                f"unknown decision mode {value!r}; expected one of "
                f"{[m.value for m in cls]}") from None


@dataclass(frozen=True)
class Outcome:
    """One decision cycle's full result. `suggestion` is what the UI may show, if anything."""

    request_id: str
    mode: Mode
    result: DecisionResult
    verdict: PolicyVerdict
    fallback_used: bool
    provider_error: str | None = None
    deterministic_label: str | None = None

    @property
    def actionable(self) -> bool:
        """Only `suggest` mode may ever produce something the user is asked to confirm."""
        return self.mode is Mode.SUGGEST and self.verdict.actionable

    def to_wire(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "mode": self.mode.value,
            "result": self.result.to_wire(),
            "verdict": self.verdict.to_wire(),
            "fallback_used": self.fallback_used,
            "provider_error": self.provider_error,
            "deterministic_label": self.deterministic_label,
            "actionable": self.actionable,
        }


class DecisionOrchestrator:
    """Holds the provider, the baseline, the policy and the record store."""

    def __init__(
        self,
        *,
        mode: Mode | str = Mode.DISABLED,
        provider: DecisionProvider | None = None,
        fallback: DecisionProvider | None = None,
        policy: PolicyConfig | None = None,
        records: DecisionRecordStore | None = None,
        store_text: bool = False,
    ) -> None:
        self.mode = mode if isinstance(mode, Mode) else Mode.parse(mode)
        self.provider = provider
        self.policy = policy or PolicyConfig()
        self.records = records
        self.store_text = store_text
        if fallback is None:
            from .providers.deterministic import DeterministicDecisionProvider

            fallback = DeterministicDecisionProvider()
        self.fallback = fallback

    # -- capability surface -------------------------------------------------- #
    async def status(self) -> dict[str, Any]:
        """What the interface is allowed to say about this subsystem. Never a guess."""
        payload: dict[str, Any] = {"mode": self.mode.value, "policy": self.policy.name}
        if self.provider is None:
            payload["provider"] = {
                "provider": "none", "ready": False, "state": "disabled",
                "detail": "no decision provider is configured",
            }
            payload["capabilities"] = None
        else:
            payload["provider"] = (await self.provider.health()).to_wire()
            payload["capabilities"] = (await self.provider.capabilities()).to_wire()
        payload["fallback"] = {
            "provider": self.fallback.name,
            "ready": True,
            "detail": "deterministic rules; always available",
        }
        return payload

    # -- the cycle ----------------------------------------------------------- #
    async def decide(self, request: DecisionRequest, *, expected: str | None = None) -> Outcome:
        """Run one decision cycle according to the mode. Never raises for provider trouble."""
        if self.mode is Mode.DISABLED or self.provider is None:
            return await self._disabled(request, expected=expected)

        provider_error: str | None = None
        result: DecisionResult | None = None
        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                self.provider.decide(request), timeout=request.deadline_ms / 1000.0)
        except TimeoutError:
            provider_error = f"timeout after {request.deadline_ms} ms"
        except DecisionError as exc:
            provider_error = f"{exc.code}: {exc.detail}"
        except Exception as exc:  # noqa: BLE001 - a provider bug must not reach generation
            provider_error = f"{type(exc).__name__}: {exc}"

        if result is None:
            result = await self._fallback_result(request)
            verdict = PolicyVerdict(
                status=Status.FALLBACK, label=result.decision.label,
                reasons=(f"provider_failed:{provider_error}",), actionable=False)
            self._record(request, result, verdict, fallback_used=True, error=provider_error,
                         expected=expected)
            return Outcome(
                request_id=request.request_id, mode=self.mode, result=result, verdict=verdict,
                fallback_used=True, provider_error=provider_error,
                deterministic_label=result.decision.label)

        latency = round((time.perf_counter() - started) * 1000.0, 2)
        if result.latency_ms is None:
            # The provider did not time itself; the orchestrator's own measurement is used and
            # labelled as such by its presence. A provider that reports its latency keeps it.
            result = replace(result, latency_ms=latency)
        verdict = evaluate(request, result, self.policy)
        self._record(request, result, verdict, fallback_used=False, expected=expected)
        return Outcome(request_id=request.request_id, mode=self.mode, result=result,
                       verdict=verdict, fallback_used=False)

    async def _fallback_result(self, request: DecisionRequest) -> DecisionResult:
        result = await self.fallback.decide(request)
        return DecisionResult(
            request_id=result.request_id, provider=result.provider,
            provider_version=result.provider_version, status=Status.FALLBACK,
            decision=result.decision, route=result.route, latency_ms=result.latency_ms,
            fallback_used=True, reason=result.reason, warnings=result.warnings)

    async def _disabled_result(self, request: DecisionRequest) -> DecisionResult:
        """The deterministic answer, reported as what it is: an answer, not a failure.

        `Status.FALLBACK` would say a provider was tried and could not be used. With the
        subsystem disabled no provider exists, so the deterministic path *is* the answer; the
        outcome's verdict carries `mode_disabled` so the interface can say why this is not
        advisory.
        """
        result = await self.fallback.decide(request)
        return DecisionResult(
            request_id=result.request_id, provider=result.provider,
            provider_version=result.provider_version, status=result.status,
            decision=result.decision, route=result.route, latency_ms=result.latency_ms,
            fallback_used=False, reason=result.reason, warnings=result.warnings)

    async def _disabled(self, request: DecisionRequest, *, expected: str | None) -> Outcome:
        # `disabled` still produces the deterministic answer, because that is NOEMA's own
        # behaviour and the orchestrator's job is to describe it, not to remove it. What it never
        # does is call a model.
        result = await self._disabled_result(request)
        verdict = PolicyVerdict(status=Status.FALLBACK, label=result.decision.label,
                                reasons=("mode_disabled",), actionable=False)
        self._record(request, result, verdict, fallback_used=False, expected=expected)
        return Outcome(request_id=request.request_id, mode=self.mode, result=result,
                       verdict=verdict, fallback_used=False,
                       deterministic_label=result.decision.label)

    def _record(self, request: DecisionRequest, result: DecisionResult, verdict: PolicyVerdict,
                *, fallback_used: bool, error: str | None = None,
                expected: str | None = None) -> None:
        if self.records is None:
            return
        self.records.append(DecisionRecord.build(
            request=request, result=result, verdict=verdict, fallback_used=fallback_used,
            error=error, store_text=self.store_text, expected=expected))

    async def close(self) -> None:
        with contextlib.suppress(Exception):  # closing must not raise at shutdown
            for provider in (self.provider, self.fallback):
                if provider is not None:
                    await provider.close()
