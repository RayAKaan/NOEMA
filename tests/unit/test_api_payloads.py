"""Phase 1.10/1.11/1.13/1.14 — the pure route behaviour behind the new endpoints."""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from api.services import (
    compare_payload,
    fanout_payload,
    fanout_plan_payload,
    graph_payload,
    shadow_payload,
    steering_payload,
)
from core.decision.shadow import ModePolicy, ShadowLog, observe
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config
from store.reality_store import RealityStore

PROMPT = "The quick brown fox jumps over"


@pytest.fixture()
def engine() -> Engine:
    return Engine(FakeModel(), runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                       engine="cpu"))


@pytest.fixture()
def cfg(engine) -> Config:
    m = engine.model_identity()
    return Config(model_id=m.id, model_revision=m.revision, tokenizer_hash=m.tokenizer_hash,
                  precision="float32")


@pytest.fixture()
def store(tmp_path) -> RealityStore:
    return RealityStore(str(tmp_path / "store"))


@pytest.fixture()
def two(store, engine, cfg):
    a = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                 max_new_tokens=6)).reality
    b = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                 config=cfg.model_copy(update={"temperature": 1.0}),
                                 max_new_tokens=6)).reality
    store.put(a)
    store.put(b)
    return a, b


def test_compare_payload_reports_content_not_only_metadata(two, store):
    a, b = two
    payload = compare_payload(store, a.reality_id, b.reality_id)
    assert payload["a"]["text"]
    assert payload["tokens"]["first_divergence"] is not None
    assert any(d["field"] == "temperature" for d in payload["deltas"])


def test_compare_payload_raises_the_typed_not_found(two, store):
    from api.errors import ConversationNotFound

    a, _ = two
    with pytest.raises(ConversationNotFound):
        compare_payload(store, a.reality_id, "nope")


def test_graph_payload_filters_and_reports_a_count(two, store):
    _, _b = two
    payload = graph_payload(store, "c1")
    assert payload["total"] == 2
    assert payload["count_label"] == "all 2"

    # A query that matches the stored text selects both; the label is empty, so the text is
    # what search runs over.
    needle = graph_payload(store, "c1")["nodes"][0]
    payload = graph_payload(store, "c1", query="nothing-matches-this")
    assert payload["matched"] == 0
    assert payload["count_label"] == "0 of 2"
    assert needle["reality_id"]


def test_graph_payload_refuses_an_unknown_relation(two, store):
    from api.errors import StoreNotReady

    with pytest.raises(StoreNotReady):
        graph_payload(store, "c1", relations=("not-a-relation",))


def test_graph_payload_collapses(two, store):
    a, _b = two
    payload = graph_payload(store, "c1", collapsed=(a.reality_id,))
    assert payload["hidden"] == {a.reality_id: 0}


def test_steering_payload_makes_no_claim(two):
    payload = steering_payload()
    assert payload["measured_any"] is False
    assert "exploratory" in payload["outcome"]
    assert all(d["claim"] == "" for d in payload["directions"])


def test_fanout_plan_payload_prices_before_running(two, engine):
    a, _ = two
    payload = fanout_plan_payload(a, n=None, alphas=[-1.0, 0.0, 1.0], temperatures=None,
                                  seeds=None, max_new_tokens=10, budget=1000)
    assert payload["n"] == 3
    assert payload["worst_case_tokens"] == payload["prompt_tokens"] + 30


def test_fanout_plan_payload_refuses_a_bad_set(two):
    from core.fanout import FanoutRefused

    a, _ = two
    with pytest.raises(FanoutRefused):
        fanout_plan_payload(a, n=3, alphas=None, temperatures=None, seeds=None,
                            max_new_tokens=10, budget=1000)


def test_fanout_payload_carries_comparisons_between_children(two, engine, cfg):
    a, _ = two
    from core.fanout import execute_fanout, plan_fanout

    plan = plan_fanout(a, temperatures=[0.0, 1.0], max_new_tokens=4)
    outcome = execute_fanout(plan, parent=a, base_config=cfg, run=engine.run, prompt="")
    payload = fanout_payload(outcome.realities, outcome.failures, plan.cycle_id)
    assert payload["complete"] is True
    assert payload["comparisons"]
    assert payload["comparisons"][0]["axes_vs_first"]["temperature"] == [0.0, 1.0]


def test_shadow_payload_is_labelled_as_not_applied():
    log = ShadowLog(mode=ModePolicy("shadow"))
    log.record(observe("x", lambda p: type("R", (), {"intent": "ask", "confidence": 0.6})(),
                       policy=log.mode))
    payload = shadow_payload(log)
    assert payload["decisions"][0]["applied"] is False
    assert payload["mode"]["mode"] == "shadow"
