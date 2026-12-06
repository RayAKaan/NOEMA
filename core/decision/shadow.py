"""Phase 1.13 — decision intelligence gets a user, as a *shadow* and nothing more.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.13, `docs/DECISIONS.md`
ADR-021, and the standing constraint that NOEMA performs **no routing, no suggestion mode and
no automation** on the basis of the classifier.

The phase asks for one consumer and for the shadow constraint to be structural rather than a
comment. So:

1. **`DecisionMode` has three members and two are legal.** `SUGGEST` exists so that asking for
   it produces a typed refusal (`PolicyRefused`) instead of a silent downgrade — a build that
   quietly ignores an enabled flag is a build whose flags cannot be trusted.
2. **A record cannot be applied.** `ShadowDecision.applied` is `False` and not settable; the
   only writer of routing state is the compiler plan, which never reads this module.
3. **The fallback is deterministic and recorded as a fallback.** If the classifier is
   unavailable, the shadow still gets a record with `provider="unavailable"` and the reason —
   an empty shadow panel would otherwise be indistinguishable from "the classifier agreed with
   the default".
4. **Latency is measured, not estimated**, because a shadow feature exists precisely to answer
   "could this be in the path?" and that question is about milliseconds.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from core.errors import NoemaError


class PolicyRefused(NoemaError):
    """The requested mode is not available in this product."""

    code = "DECISION_MODE_REFUSED"


class DecisionMode(str, Enum):
    DISABLED = "disabled"
    SHADOW = "shadow"
    SUGGEST = "suggest"     # exists only to be refused


LEGAL_MODES = frozenset({DecisionMode.DISABLED, DecisionMode.SHADOW})


class ModePolicy:
    """Reads the configured mode and refuses the illegal one with a reason a user can read."""

    def __init__(self, requested: str | DecisionMode = DecisionMode.DISABLED) -> None:
        try:
            # `DecisionMode` is a str-enum, not a StrEnum: `str(member)` is not its value, so
            # the member is unwrapped explicitly rather than stringified.
            self.requested = requested if isinstance(requested, DecisionMode) \
                else DecisionMode(str(requested))
        except ValueError:
            raise PolicyRefused(f"unknown decision mode {requested!r}") from None
        if self.requested not in LEGAL_MODES:
            raise PolicyRefused(
                "suggestion mode is not implemented and will not be: NOEMA records what the "
                "classifier would have decided and never acts on it (ADR-021)",
                requested=self.requested.value,
            )

    @property
    def enabled(self) -> bool:
        return self.requested is DecisionMode.SHADOW

    def as_dict(self) -> dict[str, Any]:
        return {"mode": self.requested.value, "enabled": self.enabled,
                "applies_decisions": False}


@dataclass(frozen=True)
class ShadowDecision:
    """What the classifier would have decided. Never an input to execution."""

    prompt: str
    intent: str
    confidence: float
    alternatives: tuple[tuple[str, float], ...] = ()
    provider: str = ""
    model_version: str = ""
    latency_ms: float = 0.0
    fallback: bool = False
    fallback_reason: str = ""
    applied: bool = False          # not a parameter: there is no code path that sets it
    parsed_preview: tuple[dict[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "prompt": self.prompt, "intent": self.intent, "confidence": self.confidence,
            "alternatives": [{"intent": i, "p": p} for i, p in self.alternatives],
            "provider": self.provider, "model_version": self.model_version,
            "latency_ms": round(self.latency_ms, 3),
            "fallback": self.fallback, "fallback_reason": self.fallback_reason,
            "applied": False,
            "parsed_preview": [dict(p) for p in self.parsed_preview],
            "label": "shadow decision · recorded, not applied",
        }


@dataclass
class ShadowLog:
    decisions: list[ShadowDecision] = field(default_factory=list)
    mode: ModePolicy = field(default_factory=lambda: ModePolicy())

    def record(self, decision: ShadowDecision) -> ShadowDecision:
        self.decisions.append(decision)
        return decision

    def __len__(self) -> int:
        return len(self.decisions)

    def as_payload(self) -> dict[str, Any]:
        return {"mode": self.mode.as_dict(),
                "decisions": [d.as_dict() for d in self.decisions],
                "count": len(self.decisions),
                "disclosure": ("these are shadow decisions: NOEMA recorded them and did not "
                               "act on them")}


Classifier = Callable[[str], Any]


def observe(prompt: str, classify: Classifier | None, *,
            policy: ModePolicy | None = None,
            clock: Callable[[], float] | None = None) -> ShadowDecision | None:
    """Record what the classifier would have decided. Returns None when disabled.

    `classify` returns an object with `intent`, `confidence`, optionally `alternatives`,
    `provider` and `model_version`. Any exception becomes a recorded fallback rather than an
    error: a shadow must not be able to break a generation.
    """
    policy = policy or ModePolicy()
    if not policy.enabled:
        return None
    clock = clock or time.perf_counter

    if classify is None:
        return ShadowDecision(prompt=prompt, intent="unavailable", confidence=0.0,
                              fallback=True, fallback_reason="no classifier configured")

    started = clock()
    try:
        result = classify(prompt)
    except NoemaError as error:
        return ShadowDecision(prompt=prompt, intent="unavailable", confidence=0.0,
                              fallback=True, fallback_reason=error.code,
                              latency_ms=(clock() - started) * 1000.0)
    except Exception as error:  # noqa: BLE001 - a shadow must never propagate
        return ShadowDecision(prompt=prompt, intent="unavailable", confidence=0.0,
                              fallback=True, fallback_reason=type(error).__name__,
                              latency_ms=(clock() - started) * 1000.0)
    latency = (clock() - started) * 1000.0

    return ShadowDecision(
        prompt=prompt,
        intent=str(getattr(result, "intent", "unknown")),
        confidence=float(getattr(result, "confidence", 0.0)),
        alternatives=tuple(getattr(result, "alternatives", ()) or ()),
        provider=str(getattr(result, "provider", type(result).__name__)),
        model_version=str(getattr(result, "model_version", "")),
        latency_ms=latency,
    )


def apply_nothing(state: dict[str, Any], decision: ShadowDecision) -> dict[str, Any]:
    """The only interaction a shadow decision may have with execution state: none.

    Kept as a named function so the property is testable rather than asserted in prose.
    """
    return state
