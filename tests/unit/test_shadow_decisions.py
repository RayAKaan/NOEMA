"""Phase 1.13 — the classifier gets a user, and no authority."""
from __future__ import annotations

import pytest

from core.decision.shadow import (
    DecisionMode,
    ModePolicy,
    PolicyRefused,
    ShadowLog,
    apply_nothing,
    observe,
)


class Result:
    def __init__(self, intent="ask", confidence=0.72):
        self.intent = intent
        self.confidence = confidence
        self.alternatives = (("ask", 0.72), ("branch", 0.21))
        self.provider = "deterministic_v3"
        self.model_version = "v3"


def test_disabled_records_nothing():
    assert observe("hello", lambda p: Result()) is None


def test_suggest_mode_is_refused_with_a_reason():
    with pytest.raises(PolicyRefused) as excinfo:
        ModePolicy(DecisionMode.SUGGEST)
    assert "will not be" in str(excinfo.value)
    assert excinfo.value.context["requested"] == "suggest"


def test_an_unknown_mode_is_refused():
    with pytest.raises(PolicyRefused):
        ModePolicy("autonomous")


def test_shadow_mode_records_without_applying():
    decision = observe("make it weirder", lambda p: Result(), policy=ModePolicy("shadow"))
    assert decision is not None
    assert decision.applied is False
    assert decision.as_dict()["applied"] is False
    assert "not applied" in decision.as_dict()["label"]


def test_the_record_measures_latency():
    ticks = iter([0.0, 0.007])
    decision = observe("x", lambda p: Result(), policy=ModePolicy("shadow"),
                       clock=lambda: next(ticks))
    assert decision.latency_ms == pytest.approx(7.0)


def test_a_failing_classifier_becomes_a_recorded_fallback():
    def boom(prompt):
        raise RuntimeError("provider down")

    decision = observe("x", boom, policy=ModePolicy("shadow"))
    assert decision.fallback is True
    assert decision.fallback_reason == "RuntimeError"
    assert decision.intent == "unavailable"


def test_an_absent_classifier_is_also_recorded():
    decision = observe("x", None, policy=ModePolicy("shadow"))
    assert decision.fallback and "no classifier" in decision.fallback_reason


def test_a_noema_error_keeps_its_code():
    from core.errors import NoemaError

    def boom(prompt):
        raise NoemaError("bad", why="x")

    decision = observe("x", boom, policy=ModePolicy("shadow"))
    assert decision.fallback_reason == "NOEMA_ERROR"


def test_the_shadow_never_changes_execution_state():
    decision = observe("x", lambda p: Result(), policy=ModePolicy("shadow"))
    state = {"plan": "A", "routing": "compiler"}
    assert apply_nothing(state, decision) == state


def test_the_log_payload_carries_the_disclosure():
    log = ShadowLog(mode=ModePolicy("shadow"))
    log.record(observe("x", lambda p: Result(), policy=log.mode))
    payload = log.as_payload()
    assert payload["count"] == 1
    assert payload["mode"]["applies_decisions"] is False
    assert "did not act" in payload["disclosure"]


def test_the_disabled_mode_is_the_default():
    assert ModePolicy().requested is DecisionMode.DISABLED
    assert ModePolicy().enabled is False
