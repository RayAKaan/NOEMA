"""The evaluation-only hybrid: its rule, its fallback, and what it refuses to hide.

These are unit tests with two hand-written arms, so nothing here depends on a dataset, a model or
the LAYA service. What is being pinned down is the *combination policy* — the part that would
otherwise be a claim ("the hybrid is better") with no code behind it.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "experiments" / "laya") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "laya"))

import hybrid as hybrid_module  # noqa: E402

from core.decision import build_request  # noqa: E402
from core.decision.contracts import (  # noqa: E402
    Decision,
    DecisionResult,
    ProviderCapabilities,
    ProviderHealth,
    Status,
)
from core.decision.errors import ProviderMisconfigured, ProviderUnavailable  # noqa: E402
from core.decision.taxonomy import LABELS  # noqa: E402


def run(coroutine):
    return asyncio.run(coroutine)


def request(text: str = "and the other one?"):
    return build_request(user_request=text, current_mode="chat",
                         selected_reality_count=0, execution_mode="suggest")


class Arm:
    """A provider that always answers the same thing, or always fails."""

    def __init__(self, name: str, label: str | None, *, status: Status = Status.SUGGESTED,
                 fail: Exception | None = None, confidence: float = 0.9,
                 latency_ms: float = 1.0) -> None:
        self.name = name
        self.label = label
        self.status = status
        self.fail = fail
        self.confidence = confidence
        self.latency_ms = latency_ms
        self.calls = 0

    async def decide(self, req):
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        return DecisionResult(
            request_id=req.request_id, provider=self.name, provider_version="test",
            status=self.status,
            decision=Decision(label=self.label, confidence=self.confidence,
                              probabilities={self.label: self.confidence} if self.label else {}),
            latency_ms=self.latency_ms)

    async def health(self):
        return ProviderHealth(provider=self.name, ready=True, state="ready", detail="test arm")

    async def capabilities(self):
        return ProviderCapabilities(provider=self.name, version="test",
                                    tasks=("interaction_intent",), max_options=len(LABELS))

    async def close(self):
        return None


def make(primary, secondary, **kwargs):
    return hybrid_module.HybridDecisionProvider(primary, secondary, **kwargs)


# --------------------------------------------------------------------------- the rule
def test_the_primary_answers_and_the_secondary_is_not_consulted():
    primary, secondary = Arm("v3", "continue_chat"), Arm("laya", "clarify")
    provider = make(primary, secondary)

    result = run(provider.decide(request()))

    assert result.decision.label == "continue_chat"
    assert result.provider == "hybrid"
    assert hybrid_module.arm_of(result) == "primary"
    assert secondary.calls == 0, "asking LAYA when v3 already named an operation is not the rule"


def test_the_secondary_is_consulted_only_on_a_deferred_label():
    primary, secondary = Arm("v3", "other"), Arm("laya", "compare_realities")
    provider = make(primary, secondary)

    result = run(provider.decide(request()))

    assert secondary.calls == 1
    assert result.decision.label == "compare_realities"
    assert hybrid_module.arm_of(result) == "secondary"
    assert "hybrid_secondary_answered" in result.warnings
    assert provider.counts["secondary"] == 1


def test_a_secondary_that_agrees_changes_nothing_but_is_recorded():
    primary, secondary = Arm("v3", "other"), Arm("laya", "other")
    provider = make(primary, secondary)

    result = run(provider.decide(request()))

    assert result.decision.label == "other"
    assert hybrid_module.arm_of(result) == "primary"
    assert "hybrid_secondary_also_said:other" in result.warnings


def test_latency_is_the_sum_of_what_was_actually_asked():
    primary, secondary = Arm("v3", "other", latency_ms=2.0), Arm("laya", "clarify", latency_ms=30.0)
    provider = make(primary, secondary)

    assert run(provider.decide(request())).latency_ms == 32.0

    primary_idle = make(Arm("v3", "continue_chat", latency_ms=2.0), Arm("laya", "clarify"))
    assert run(primary_idle.decide(request())).latency_ms == 2.0


# --------------------------------------------------------------------------- fallback
def test_an_unavailable_secondary_leaves_the_primary_answer_standing():
    primary = Arm("v3", "other")
    secondary = Arm("laya", "clarify", fail=ProviderUnavailable("service down"))
    provider = make(primary, secondary)

    result = run(provider.decide(request()))

    assert result.decision.label == "other", "a hybrid must never be worse than its baseline"
    assert hybrid_module.arm_of(result) == "primary"
    assert "hybrid_secondary_failed:ProviderUnavailable" in result.warnings
    assert provider.counts["secondary_failed"] == 1


def test_a_refusal_is_not_overruled():
    """`clarify` is a refusal to identify an operation; a second model must not undo it.

    Widening the rule to "ask LAYA whenever v3 is unsure" is a policy change with its own
    measurement, not a default.
    """
    primary = Arm("v3", "clarify", status=Status.SUGGESTED)
    secondary = Arm("laya", "branch_from_reality")
    provider = make(primary, secondary)

    result = run(provider.decide(request()))

    assert secondary.calls == 0
    assert result.decision.label == "clarify"


def test_an_abstaining_primary_is_not_second_guessed():
    primary = Arm("v3", None, status=Status.ABSTAINED)
    secondary = Arm("laya", "clarify")
    provider = make(primary, secondary)
    assert run(provider.decide(request())).decision.label is None
    assert secondary.calls == 0


def test_defer_on_is_a_parameter_not_a_hidden_default():
    primary, secondary = Arm("v3", "clarify"), Arm("laya", "compare_realities")
    provider = make(primary, secondary, defer_on=("clarify",))

    assert run(provider.decide(request())).decision.label == "compare_realities"
    assert provider.defer_on == ("clarify",)


# --------------------------------------------------------------------------- configuration
def test_configuration_builds_both_arms_through_the_product_loader():
    provider = hybrid_module.HybridDecisionProvider.from_config({
        "primary": {"provider": "deterministic"},
        "secondary": {"provider": "laya", "base_url": "http://127.0.0.1:8731",
                      "model": "english"},
    })
    assert provider.primary.name == "deterministic"
    assert provider.secondary.name == "laya"
    assert provider.defer_on == ("other",)


def test_an_arm_that_is_disabled_is_refused_rather_than_half_built():
    with pytest.raises(ProviderMisconfigured):
        hybrid_module.HybridDecisionProvider.from_config(
            {"primary": {"provider": "deterministic"}, "secondary": {"provider": "disabled"}})


def test_the_health_report_names_the_arm_that_is_missing():
    provider = make(Arm("v3", "other"),
                    Arm("laya", None, fail=None))
    provider.secondary.health = _failing_health
    health = run(provider.health())
    assert health.ready is True, "the primary is the baseline; losing the addition is not a failure"
    assert "health_failed:RuntimeError" in health.detail


async def _failing_health():
    raise RuntimeError("boom")


def test_capabilities_do_not_claim_what_only_the_secondary_does():
    provider = make(Arm("v3", "other"), Arm("laya", "clarify"))
    caps = run(provider.capabilities())
    assert caps.tasks == ("interaction_intent",)
    assert "evaluation-only" in caps.notes
    assert caps.version == "test+test"
