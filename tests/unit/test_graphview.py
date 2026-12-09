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
from core.reality.model import RealityState, RelationType, RuntimeIdentity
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
        parent = result.reality if i == 2 else None   # a small tree, not a chain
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


def test_nodes_carry_the_legacy_index_fields_as_well_as_the_graphview_fields(realities):
    node = build_view(realities).nodes[0]
    for key in ("id", "reality_id", "config_hash", "cache_mode", "gen_tokens", "simulated",
                "cycle_id", "sibling_ids", "alpha", "steered", "tokens", "hidden_children"):
        assert key in node


def test_every_visible_node_belongs_to_exactly_one_cluster(realities):
    view = build_view(realities)
    memberships = [nid for cluster in view.clusters for nid in cluster["node_ids"]]
    assert sorted(memberships) == sorted(n["reality_id"] for n in view.nodes)
    assert len(memberships) == len(set(memberships))


def test_a_recorded_cycle_id_takes_precedence_over_parent_fallback(realities):
    members = []
    for i in range(3):
        clone = copy.copy(realities[0])
        clone.reality_id = f"cycle-node-{i}"
        clone.label = f"cycle {i}"
        clone.turn_index = i
        clone.cycle_id = "cycle-42"
        clone.parent_ids = ("shared-parent",)
        members.append(clone)
    view = build_view(members)
    cycles = [c for c in view.clusters if c["kind"] == "cycle"]
    assert len(cycles) == 1
    assert cycles[0]["cycle_id"] == "cycle-42"
    assert cycles[0]["node_ids"] == ["cycle-node-0", "cycle-node-1", "cycle-node-2"]


def test_parent_fallback_clusters_nodes_that_share_a_recorded_parent(realities):
    parent = copy.copy(realities[0])
    parent.reality_id = "shared-parent"
    parent.label = "shared parent"
    parent.turn_index = 0
    parent.cycle_id = None
    parent.parent_ids = ()
    parent.sibling_ids = ()
    members = [parent]
    for reality_id in ("sibling-a", "sibling-b"):
        clone = copy.copy(realities[0])
        clone.reality_id = reality_id
        clone.label = reality_id
        clone.turn_index = 1
        clone.cycle_id = None
        clone.parent_ids = ("shared-parent",)
        clone.sibling_ids = ("sibling-a", "sibling-b")
        members.append(clone)
    clusters = build_view(members).clusters
    siblings = [c for c in clusters if c["kind"] == "parents"]
    assert len(siblings) == 1
    assert siblings[0]["node_ids"] == ["sibling-a", "sibling-b"]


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
    sibling_ids = sorted(n["reality_id"] for n in siblings)
    sibling_clusters = [c for c in view.clusters if c["node_ids"] == sibling_ids]
    assert len(sibling_clusters) == 1
    assert sibling_clusters[0]["kind"] in {"cycle", "parents", "siblings"}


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
