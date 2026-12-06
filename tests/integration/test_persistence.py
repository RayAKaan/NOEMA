"""Track B acceptance: persistence and reconstruction.

The test that matters: a Reality loaded from disk must satisfy every invariant *and* be
byte-identical to what was written. Provenance that cannot survive a restart is not
provenance.
"""
from __future__ import annotations

import json

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.errors import InvalidTransition
from core.reality.invariants import check_all
from core.reality.model import RealityState, RelationType
from core.schema.intervention import Config, InterventionSpec
from store.reality_store import RealityStore, reconstruct


def spec(alpha: float = 0.6, layer: int = 0) -> InterventionSpec:
    return InterventionSpec(
        label=f"s{alpha}", kind="activation_steer",
        target={"model_family": "fake", "layers": [layer], "stream": "resid_pre",
                "positions": {"scope": "generated", "applies_at": "every_step"}},
        alpha=alpha, vector_ref=f"vec:{alpha}:{layer}",
        provenance={"source": "persistence"})


def config(*specs: InterventionSpec) -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
                  interventions=tuple(specs))


@pytest.fixture()
def engine() -> Engine:
    return Engine(FakeModel())


@pytest.fixture()
def store(tmp_path) -> RealityStore:
    s = RealityStore(tmp_path / "store")
    yield s
    s.close()


# ------------------------------------------------------------------ round trip
def test_reality_survives_a_store_round_trip(engine, store):
    r = engine.run(BranchRequest(conversation_id="c1", prompt="hello there",
                                 config=config(spec()), max_new_tokens=6)).reality
    store.put(r)
    loaded = store.get(r.reality_id)

    assert loaded.as_dict() == r.as_dict(), "serialisation lost or altered a field"
    assert loaded.text == r.text
    assert loaded.token_history.generated_ids == r.token_history.generated_ids
    assert loaded.resolved_masks == r.resolved_masks


def test_loaded_reality_passes_invariants(engine, store):
    r = engine.run(BranchRequest(conversation_id="c1", prompt="hello",
                                 config=config(spec()), max_new_tokens=5)).reality
    store.put(r)
    loaded = store.get(r.reality_id)
    ran = check_all(loaded, tokenizer=engine.adapter, plan_kind="recompute")
    assert "I-2" in ran and "I-4" in ran


def test_stream_survives_serialisation(engine, store):
    """ADR-013's mandatory field must not be lost by the storage layer."""
    steering = InterventionSpec(
        label="post", kind="activation_steer",
        target={"model_family": "fake", "layers": [1], "stream": "resid_post",
                "positions": {"scope": "generated", "applies_at": "every_step"}},
        alpha=0.4, vector_ref="vec:post", provenance={"source": "persistence"})
    r = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(steering), max_new_tokens=3)).reality
    store.put(r)
    loaded = store.get(r.reality_id)
    assert loaded.resolved_masks[0].stream.value == "resid_post"


def test_fingerprint_still_matches_after_reload(engine, store):
    r = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(spec()), max_new_tokens=4)).reality
    store.put(r)
    loaded = store.get(r.reality_id)
    check_all(loaded)      # includes I-4


# ------------------------------------------------------------------ immutability
def test_putting_the_same_reality_twice_is_rejected(engine, store):
    r = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(), max_new_tokens=3)).reality
    store.put(r)
    with pytest.raises(InvalidTransition, match="immutable"):
        store.put(r)


def test_index_and_document_agree(engine, store):
    r = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(spec()), max_new_tokens=3)).reality
    store.put(r)
    document = json.loads((store.root / "realities" / f"{r.reality_id}.json").read_text(encoding='utf-8'))
    assert document["reality_id"] == r.reality_id
    assert document["config"]["config_hash"] == r.config_hash


# ------------------------------------------------------------------ queries
def test_conversation_query_is_ordered_by_turn(engine, store):
    root = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                    config=config(), max_new_tokens=3)).reality
    store.put(root)
    child = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                     config=config(spec()), parent=root,
                                     relation=RelationType.FORK, max_new_tokens=3)).reality
    store.put(child)

    turns = store.conversation("c1")
    assert [r.turn_index for r in turns] == [0, 1]
    assert store.children(root.reality_id)[0].reality_id == child.reality_id


def test_by_config_groups_identical_experiments(engine, store):
    cfg = config(spec(alpha=0.5))
    for _ in range(2):
        r = engine.run(BranchRequest(conversation_id="c1", prompt="x", config=cfg,
                                     max_new_tokens=3)).reality
        store.put(r)
    assert len(store.by_config(cfg.config_hash)) == 2


# ------------------------------------------------------------------ events
def test_events_are_appended_and_readable(engine, store):
    result = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                      config=config(), max_new_tokens=3))
    for event in result.events:
        store.append_event(event)
    events = store.events()
    assert events
    assert any(e["kind"].startswith("plan.") for e in events)


# ------------------------------------------------------------------ failures persist
def test_failed_reality_persists_with_its_fault(engine, store):
    class Boom(FakeModel):
        def generate(self, *a, **kw):  # type: ignore[no-untyped-def]
            raise RuntimeError("kaput")

    broken = Engine(Boom())
    r = broken.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(), max_new_tokens=3)).reality
    store.put(r)
    loaded = store.get(r.reality_id)
    assert loaded.state is RealityState.FAILED
    assert loaded.fault is not None and loaded.fault.detail.endswith("kaput")


def test_rejected_reality_persists(engine, store):
    bad = InterventionSpec(
        label="bad", kind="attention_score_bias",
        target={"model_family": "fake", "layers": [0], "stream": "attn_scores"},
        alpha=1.0, provenance={"source": "t"})
    r = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(bad), max_new_tokens=2)).reality
    store.put(r)
    assert store.get(r.reality_id).state is RealityState.REJECTED


# ------------------------------------------------------------------ schema discipline
def test_reconstruct_raises_on_a_missing_field(engine, store):
    """A schema change must fail loudly rather than default a provenance field."""
    r = engine.run(BranchRequest(conversation_id="c1", prompt="x",
                                 config=config(), max_new_tokens=2)).reality
    payload = r.as_dict()
    del payload["model"]["weight_hash"]
    with pytest.raises(KeyError):
        reconstruct(payload)
