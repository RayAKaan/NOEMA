"""End-to-end: compiler decision -> execution -> Reality record, cross-checked.

This is the test that would have caught exp2's Contract B defect before it became a
published finding. Its structure is deliberate:

    reality_under(plan)  is called twice — once letting the engine act,
    once forcing a full recompute — and the two are compared.

If the compiler ever authorises a reuse that is not behaviour-preserving, the two runs
differ. If it authorises a reuse that *is* behaviour-preserving, they match, and the reuse
was genuinely free.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.reality.graph import RealityGraph
from core.reality.invariants import check_all
from core.reality.model import RealityState, RelationType, StopReason
from core.schema.intervention import Config, InterventionSpec


def engine() -> Engine:
    return Engine(FakeModel())


def spec(layer: int = 0, stream: str = "resid_pre", alpha: float = 0.6,
         scope: str = "generated", label: str = "steer") -> InterventionSpec:
    return InterventionSpec(
        label=label, kind="activation_steer",
        target={"model_family": "fake", "layers": [layer], "stream": stream,
                "positions": {"scope": scope, "applies_at": "every_step"}},
        alpha=alpha, vector_ref=f"vec:{label}:{layer}:{stream}:{alpha}",
        provenance={"source": "integration"})


def config(*specs: InterventionSpec, temperature: float = 0.0) -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash,
                  precision="float32", interventions=tuple(specs),
                  temperature=temperature)


PROMPT = "Once upon a time there was a system"


# ============================================================ happy path
def test_root_generation_produces_a_complete_reality():
    e = engine()
    result = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                 config=config(spec()), max_new_tokens=12))
    r = result.reality
    assert r.state is RealityState.COMPLETED
    assert r.stop_reason is StopReason.LENGTH
    assert len(r.token_history.generated_ids) == 12
    assert r.text == e.adapter.decode(list(r.token_history.generated_ids))


def test_reality_satisfies_every_applicable_invariant():
    e = engine()
    r = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                            config=config(spec()), max_new_tokens=8)).reality
    ran = check_all(r, tokenizer=e.adapter, plan_kind="recompute")
    assert {"I-1", "I-2", "I-3", "I-4", "I-8", "I-10"} <= set(ran)


def test_resolved_masks_carry_stream_and_layer():
    """I-3 + ADR-013: a mask without a stream point is not a mask."""
    e = engine()
    r = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                            config=config(spec(layer=2, stream="resid_post")),
                            max_new_tokens=4)).reality
    assert len(r.resolved_masks) == 1
    mask = r.resolved_masks[0]
    assert mask.stream.value == "resid_post"
    assert mask.layer == 2
    assert mask.token_range[0] == r.prompt_len


def test_fingerprint_detects_post_hoc_config_editing():
    from core.errors import InvariantViolation
    from core.reality.model import ResolvedMask
    from core.schema.intervention import Stream

    e = engine()
    r = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                            config=config(spec()), max_new_tokens=4)).reality
    injected = ResolvedMask(intervention_id="injected", layer=3, stream=Stream.MLP_OUT,
                           token_range=(0, 2), alpha_raw=9.0, applies_at="every_step")
    tampered = (*r.resolved_masks, injected)
    r.resolved_masks = tampered
    with pytest.raises(InvariantViolation, match="I-4"):
        check_all(r, tokenizer=e.adapter)


# ============================================================ the core proof
def test_authorised_reuse_is_behaviour_preserving():
    """Contract A, end to end: if the compiler says REUSE, the output must be identical
    to a forced full recompute. This is the assertion that makes the compiler trustworthy.
    """
    e = engine()
    cfg = config(spec(alpha=0.6))

    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                               max_new_tokens=10))
    assert root.plan.kind.value == "recompute"

    # A child asking for exactly the same configuration: the compiler should reuse.
    child = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                parent=root.reality, relation=RelationType.CONTINUATION,
                                max_new_tokens=10))
    assert child.plan.kind.value == "reuse"
    assert child.reality.cache_mode.value == "reused"

    # Force a fresh run of the same request: the tokens must match exactly.
    forced = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                 max_new_tokens=10))
    assert child.tokens == forced.tokens, (
        "cache reuse changed the output; the compiler's guarantee is false")


def test_strength_change_regenerates_and_differs():
    """Contract B: a changed alpha must produce different text AND be recorded as such."""
    e = engine()
    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                               config=config(spec(alpha=0.6)), max_new_tokens=10))
    child = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                config=config(spec(alpha=3.0)), parent=root.reality,
                                relation=RelationType.FORK, max_new_tokens=10))
    assert child.plan.kind.value == "recompute"
    assert child.reality.cache_mode.value == "recomputed"
    assert child.tokens != root.tokens


def test_future_only_edit_reuses_prefix_without_changing_it():
    """The legitimate cheap branch: an intervention that starts after the cached tokens."""
    e = engine()
    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                               config=config(), max_new_tokens=10))
    T = root.reality.token_history.total_len

    later = InterventionSpec(
        label="late", kind="activation_steer",
        target={"model_family": "fake", "layers": [1], "stream": "resid_pre",
                "positions": {"scope": "span", "span": [T + 2, T + 20],
                              "applies_at": "every_step"}},
        alpha=2.0, vector_ref="vec:late", provenance={"source": "integration"})

    child = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                config=config(later), parent=root.reality,
                                relation=RelationType.FORK, max_new_tokens=10))
    assert child.plan.kind.value == "reuse"
    assert child.reality.cache_mode.value == "reused"


# ============================================================ graph operations
def test_fork_and_sibling_display():
    e = engine()
    g = RealityGraph()
    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                               max_new_tokens=6))
    g.add(root.reality)

    a = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                            config=config(spec(alpha=0.5)), parent=root.reality,
                            relation=RelationType.FORK, label="gentle", max_new_tokens=6))
    b = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                            config=config(spec(alpha=2.5)), parent=root.reality,
                            relation=RelationType.FORK, label="strong", max_new_tokens=6))
    g.add(a.reality)
    g.add(b.reality)

    sibs = g.siblings(a.reality.reality_id)
    assert [s.reality_id for s in sibs] == [b.reality.reality_id]
    assert g.lineage(a.reality.reality_id)[0].reality_id == root.reality.reality_id
    g.validate()


def test_forking_never_mutates_the_parent():
    """Branch isolation: a child is added to the graph, never merged into its ancestor.

    Phase 1.6.2 added this because the existing fork test asserted the *shape* of the resulting
    family (siblings, lineage) but never that the parent came out of the operation byte-identical.
    A fork that quietly rewrote the parent's cache record would still have passed it.
    """
    e = engine()
    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                               max_new_tokens=6)).reality
    before = root.as_dict()
    parent_generated = tuple(root.token_history.generated_ids)
    parent_checkpoint = root.checkpoint_id

    g = RealityGraph()
    g.add(root)
    first = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                config=config(spec(alpha=0.5)), parent=root,
                                relation=RelationType.FORK, max_new_tokens=6)).reality
    second = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                                 parent=root, relation=RelationType.FORK,
                                 max_new_tokens=6)).reality
    g.add(first)
    g.add(second)

    assert root.as_dict() == before, "a fork changed the parent Reality"
    assert tuple(root.token_history.generated_ids) == parent_generated
    assert root.checkpoint_id == parent_checkpoint
    # And the two children are separate records, not views of one.
    assert len({root.reality_id, first.reality_id, second.reality_id}) == 3
    assert first.parent_ids == (root.reality_id,)
    assert second.parent_ids == (root.reality_id,)


def test_compare_reports_the_real_divergence_point():
    e = engine()
    g = RealityGraph()
    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                               max_new_tokens=8))
    g.add(root.reality)
    same = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                               parent=root.reality, relation=RelationType.FORK,
                               max_new_tokens=8))
    g.add(same.reality)
    diff = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                               config=config(spec(alpha=4.0)), parent=root.reality,
                               relation=RelationType.FORK, max_new_tokens=8))
    g.add(diff.reality)

    identical = g.compare(root.reality.reality_id, same.reality.reality_id)
    assert identical["same_config"] is True
    assert identical["divergence_token"] is None

    changed = g.compare(root.reality.reality_id, diff.reality.reality_id)
    assert changed["same_config"] is False
    assert "config.config_hash" in changed["differing_fields"]


def test_ancestry_cycle_is_rejected():
    e = engine()
    g = RealityGraph()
    root = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                               max_new_tokens=4)).reality
    g.add(root)
    child = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                                parent=root, relation=RelationType.FORK,
                                max_new_tokens=4)).reality
    g.add(child)

    # Forge a cycle: root now claims child as parent.
    root.parent_ids = (child.reality_id,)
    from core.errors import InvariantViolation
    with pytest.raises(InvariantViolation, match="I-5"):
        g.validate()


# ============================================================ failures are records
def test_failed_generation_is_stored_with_a_fault():
    from core.reality.model import FaultKind

    class Exploding(FakeModel):
        def generate(self, *a, **kw):  # type: ignore[no-untyped-def]
            raise RuntimeError("simulated runtime failure")

    e = Engine(Exploding())
    result = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                 config=config(), max_new_tokens=4))
    r = result.reality
    assert r.state is RealityState.FAILED
    assert r.fault is not None and r.fault.kind is FaultKind.RUNTIME
    assert "simulated runtime failure" in r.fault.detail
    assert r.replayable().value == "unavailable"
    check_all(r)


def test_guardrail_trip_pauses_and_is_recorded():
    """A repetition collapse must stop the run, be recorded, and never be described as a
    quality judgement."""
    e = engine()
    result = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                                 max_new_tokens=40, guardrail_threshold=0.10,
                                 with_guardrail=True))
    r = result.reality
    assert r.guardrail_records, "guardrail produced no records"
    assert all(rec["scope"] == "repetition_only" for rec in r.guardrail_records)
    assert all("note" in rec for rec in r.guardrail_records)


def test_rejected_plan_creates_a_rejected_reality_not_an_error():
    e = engine()
    # attn_scores is not supported by the fake model.
    bad = InterventionSpec(
        label="attn", kind="attention_score_bias",
        target={"model_family": "fake", "layers": [0], "stream": "attn_scores"},
        alpha=1.0, provenance={"source": "integration"})
    result = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                 config=config(bad), max_new_tokens=4))
    assert result.plan.kind.value == "reject"
    assert result.reality.state is RealityState.REJECTED
    assert result.plan.disclosures


# ============================================================ simulated labelling
def test_simulated_results_are_labelled():
    """Nothing produced by the fake adapter may be presentable as model behaviour."""
    e = engine()
    result = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                 config=config(), max_new_tokens=4))
    assert result.simulated is True
    assert result.reality.model.family == "fake"
    assert result.reality.cost.gpu_ms is None, "fake runs must not report timings as real"


def test_reality_round_trips_through_dict():
    e = engine()
    r = e.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=config(),
                            max_new_tokens=5)).reality
    payload = r.as_dict()
    import json
    text = json.dumps(payload)                      # must be JSON-serialisable
    assert len(text) > 100
    assert json.loads(text)["schema_version"] == "2.0"
    assert payload["content"]["text"] == r.text
