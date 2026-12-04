"""Phase 1.10 — fan-out planning and execution.

The planner's job is to refuse before anything is spent; the executor's job is to produce real
siblings from a real engine. Both are exercised here against the deterministic fake adapter, so
a green run means the fan-out path works, not that a mock agreed with itself.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.fanout import (
    BudgetExceeded,
    FanoutRefused,
    execute_fanout,
    plan_fanout,
    siblings_of,
)
from core.reality.model import RealityState, RelationType, RuntimeIdentity
from core.schema.intervention import Config

PROMPT = "The quick brown fox jumps over"


@pytest.fixture()
def engine() -> Engine:
    adapter = FakeModel()
    return Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                   engine="cpu"))


def config_for(engine: Engine) -> Config:
    model = engine.model_identity()
    return Config(model_id=model.id, model_revision=model.revision,
                  tokenizer_hash=model.tokenizer_hash, precision="float32",
                  interventions=(), temperature=0.0)


@pytest.fixture()
def root(engine: Engine):
    result = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                      config=config_for(engine), max_new_tokens=6))
    assert result.reality.state is RealityState.COMPLETED
    return result.reality


# ------------------------------------------------------------------ planning
def test_a_fanout_needs_at_least_two_variants(root):
    with pytest.raises(FanoutRefused):
        plan_fanout(root, n=1, temperatures=[0.0, 1.0])


def test_asking_for_n_without_an_axis_is_refused(root):
    """n copies of one request is not a choice, and looks like one."""
    with pytest.raises(FanoutRefused) as excinfo:
        plan_fanout(root, n=3)
    assert "vary" in str(excinfo.value)


def test_the_declared_axes_bound_n(root):
    with pytest.raises(FanoutRefused):
        plan_fanout(root, n=3, temperatures=[0.0, 1.0])


def test_duplicate_variants_are_refused(root):
    with pytest.raises(FanoutRefused):
        plan_fanout(root, temperatures=[1.0, 1.0])


def test_alpha_alone_is_a_valid_axis_set(root):
    plan = plan_fanout(root, alphas=[-1.0, 0.0, 1.0])
    assert plan.n == 3
    assert [v.axes["alpha"] for v in plan.variants] == [-1.0, 0.0, 1.0]


def test_two_axes_produce_their_product(root):
    plan = plan_fanout(root, alphas=[0.0, 1.0], temperatures=[0.0, 1.0])
    assert plan.n == 4
    assert len({v.signature() for v in plan.variants}) == 4


def test_the_budget_is_checked_before_the_run_and_names_the_shortfall(root):
    with pytest.raises(BudgetExceeded) as excinfo:
        plan_fanout(root, temperatures=[0.0, 0.5, 1.0], max_new_tokens=100, budget=150)
    assert "exceeds" in str(excinfo.value)
    assert excinfo.value.context["shortfall"] > 0


def test_the_price_is_knowable_in_advance(root):
    plan = plan_fanout(root, temperatures=[0.0, 0.5, 1.0], max_new_tokens=10, budget=1000)
    assert plan.worst_case_tokens == plan.prompt_tokens + 30
    assert plan.as_dict()["headroom"] == 1000 - plan.worst_case_tokens


def test_a_plan_cannot_be_built_without_a_parent(root):
    assert plan_fanout(root, temperatures=[0.0, 1.0]).parent_id == root.reality_id


# ----------------------------------------------------------------- execution
class Stub:
    """Wraps the engine and can refuse the nth child, to prove partial fan-out is a state."""

    def __init__(self, engine: Engine, fail_on: int | None = None) -> None:
        self.engine = engine
        self.fail_on = fail_on
        self.calls = 0

    def __call__(self, request):
        self.calls += 1
        if self.fail_on is not None and self.calls == self.fail_on:
            from core.errors import NoemaError

            class Boom(NoemaError):
                code = "ENGINE_ERROR"

            raise Boom("refused by the stub")
        return self.engine.run(request)


def test_a_fanout_produces_real_siblings(root, engine):
    plan = plan_fanout(root, temperatures=[0.0, 0.5, 1.0], max_new_tokens=6)
    outcome = execute_fanout(plan, parent=root, base_config=config_for(engine),
                             run=Stub(engine), prompt=PROMPT)
    assert outcome.complete
    assert len(outcome.realities) == 3
    for reality in outcome.realities:
        assert reality.state is RealityState.COMPLETED
        assert reality.relation_type is RelationType.FANOUT
        assert reality.cycle_id == plan.cycle_id
        assert reality.parent_ids == (root.reality_id,)
        assert len(reality.sibling_ids) == 2
        assert reality.reality_id not in reality.sibling_ids


def test_siblings_are_grouped_by_cycle(root, engine):
    plan = plan_fanout(root, temperatures=[0.0, 1.0], max_new_tokens=6)
    outcome = execute_fanout(plan, parent=root, base_config=config_for(engine),
                             run=Stub(engine), prompt=PROMPT)
    groups = siblings_of([root, *outcome.realities])
    assert len(groups) == 1
    assert set(next(iter(groups.values()))) == set(outcome.ids)


def test_distinct_temperatures_produce_distinct_outputs(root, engine):
    """If they did not, the fan-out would be a lie that costs tokens."""
    plan = plan_fanout(root, temperatures=[0.0, 1.5], max_new_tokens=8)
    outcome = execute_fanout(plan, parent=root, base_config=config_for(engine),
                             run=Stub(engine), prompt=PROMPT)
    first, second = (tuple(r.token_history.generated_ids) for r in outcome.realities)
    assert first != second


def test_one_failure_does_not_cancel_the_others(root, engine):
    plan = plan_fanout(root, temperatures=[0.0, 0.5, 1.0], max_new_tokens=6)
    outcome = execute_fanout(plan, parent=root, base_config=config_for(engine),
                             run=Stub(engine, fail_on=2), prompt=PROMPT)
    assert not outcome.complete
    assert len(outcome.realities) == 2
    assert outcome.failures[0]["code"] == "ENGINE_ERROR"
    assert outcome.failures[0]["index"] == 1


def test_children_are_visible_as_they_finish(root, engine):
    plan = plan_fanout(root, temperatures=[0.0, 1.0], max_new_tokens=4)
    seen: list[str] = []
    execute_fanout(plan, parent=root, base_config=config_for(engine), run=Stub(engine),
                   prompt=PROMPT, on_child=lambda r: seen.append(r.reality_id))
    assert len(seen) == 2
