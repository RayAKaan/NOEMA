"""Phase 1.11 — search, filter, collapse, and a measured budget."""
from __future__ import annotations

import copy

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.reality.graphview import (
    BUDGET_MS,
    Collapse,
    GraphFilter,
    assert_budget,
    benchmark,
    build_view,
    fold,
    matches,
    peak_alpha,
    time_view,
)
from core.reality.model import RelationType, RealityState, RuntimeIdentity
from core.schema.intervention import Config

PROMPT = "The quick brown fox jumps over"


@pytest.fixture(scope="module")
def realities():
    engine = Engine(FakeModel(), runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                         engine="cpu"))
    model = engine.model_identity()
    cfg = Config(model_id=model.id, model_revision=model.revision,
                 tokenizer_hash=model.tokenizer_hash, precision="float32")
    out = []
    parent = None
    for i in range(12):
        result = engine.run(BranchRequest(conversation_id="c1", prompt=f"{PROMPT} {i}",
                                          config=cfg, max_new_tokens=4, parent=parent,
                                          label=f"turn {i}"))
        if i == 2:
            parent = result.reality   # a small tree, not a chain
        else:
            parent = None
        out.append(result.reality)
    return out


def test_fold_ignores_accents_and_case():
    assert fold("Ética") == fold("etica")
    assert fold("Ä") == "a"


def test_filter_by_text_matches_label_and_body(realities):
    view = build_view(realities, criteria=GraphFilter(query="TURN 3"))
    assert view.matched == 1
    assert view.nodes[0]["label"] == "turn 3"


def test_filter_by_relation(realities):
    view = build_view(realities, criteria=GraphFilter(relations=frozenset({RelationType.ROOT})))
    assert all(n["relation"] == "root" for n in view.nodes)
    assert view.matched == sum(1 for r in realities if r.relation_type is RelationType.ROOT)


def test_filter_by_state_excludes_nothing_that_completed(realities):
    view = build_view(realities, criteria=GraphFilter(states=frozenset({RealityState.COMPLETED})))
    assert view.matched == len(realities)


def test_an_unsteered_conversation_reports_zero_alpha(realities):
    assert all(peak_alpha(r) == 0.0 for r in realities)
    view = build_view(realities, criteria=GraphFilter(steered_only=True))
    assert view.matched == 0
    assert view.nodes == []


def test_the_count_label_says_all_when_nothing_is_filtered(realities):
    assert build_view(realities).count_label == f"all {len(realities)}"


def test_the_count_label_says_of_when_a_filter_is_active(realities):
    view = build_view(realities, criteria=GraphFilter(query="turn 1"))
    assert view.count_label == f"{view.matched} of {len(realities)}"


def test_matches_is_pure(realities):
    before = copy.deepcopy(realities[0])
    matches(realities[0], GraphFilter(query="turn"))
    assert realities[0].reality_id == before.reality_id


def test_collapse_hides_descendants_and_reports_a_count(realities):
    parent = next(r for r in realities if r.parent_ids)
    root = parent.parent_ids[0]
    view = build_view(realities, collapse=Collapse(collapsed=frozenset({root})))
    ids = {n["reality_id"] for n in view.nodes}
    assert root in ids
    assert parent.reality_id not in ids
    assert view.hidden[root] >= 1


def test_a_collapsed_node_stays_visible(realities):
    """Folding must not be a way to lose work."""
    root = realities[0].reality_id
    view = build_view(realities, collapse=Collapse(collapsed=frozenset({root})))
    assert root in {n["reality_id"] for n in view.nodes}


def test_edges_only_join_visible_nodes(realities):
    view = build_view(realities)
    visible = {n["reality_id"] for n in view.nodes}
    for edge in view.edges:
        assert edge["from"] in visible and edge["to"] in visible


def test_fanout_siblings_are_visible_in_the_node_payload():
    engine = Engine(FakeModel(), runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                         engine="cpu"))
    model = engine.model_identity()
    cfg = Config(model_id=model.id, model_revision=model.revision,
                 tokenizer_hash=model.tokenizer_hash, precision="float32")
    from core.fanout import execute_fanout, plan_fanout

    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=4)).reality
    plan = plan_fanout(root, temperatures=[0.0, 1.0], max_new_tokens=4)
    outcome = execute_fanout(plan, parent=root, base_config=cfg, run=engine.run, prompt=PROMPT)
    view = build_view([root, *outcome.realities])
    siblings = [n for n in view.nodes if n["sibling_ids"]]
    assert len(siblings) == 2
    assert all(len(n["sibling_ids"]) == 1 for n in siblings)


def test_the_view_is_json_ready(realities):
    import json

    json.dumps(build_view(realities).as_dict())


# ------------------------------------------------------------------ budget
def _synthetic(n: int):
    """n realities, cheap to build: the measurement is of the view, not of generation."""
    engine = Engine(FakeModel(), runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                         engine="cpu"))
    model = engine.model_identity()
    cfg = Config(model_id=model.id, model_revision=model.revision,
                 tokenizer_hash=model.tokenizer_hash, precision="float32")
    base = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=2)).reality
    out = []
    for i in range(n):
        clone = copy.copy(base)
        clone.reality_id = f"r_{i:05d}"
        clone.label = f"node {i}"
        clone.turn_index = i
        clone.parent_ids = (f"r_{i - 1:05d}",) if i else ()
        out.append(clone)
    return out


def test_the_server_side_view_holds_its_budget_at_every_documented_size():
    realities = _synthetic(2000)
    measurements = benchmark(realities)
    assert [m.nodes for m in measurements] == [_ for _ in BUDGET_MS if _ <= 2000]
    assert_budget(measurements)


def test_a_query_does_not_change_the_cost_class():
    realities = _synthetic(500)
    plain = time_view(realities)
    searched = time_view(realities, criteria=GraphFilter(query="node 4"))
    assert searched < plain * 8 + 20.0


def test_building_a_view_does_not_mutate_a_reality():
    realities = _synthetic(5)
    build_view(realities)
    assert realities[0].reality_id == "r_00000"
