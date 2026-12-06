"""Track C property tests: the compiler is fuzzed against an independent oracle.

The property that matters is not "the code runs". It is:

    **No silent invalid reuse, ever.**

Formally: if `plan()` returns REUSE, then for every cached position and every site, the
interventions in force are identical to what the requested config would apply. Any other
outcome is acceptable — recomputing unnecessarily is merely expensive; reusing incorrectly
is the defect that produced exp2 Contract B.

The oracle below is written independently of `core.compiler.plan` (it re-derives coverage
from the spec objects directly) so that a bug in the compiler's own helper cannot hide
itself in the test.
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "hypothesis",
    reason="Hypothesis is not installed; property tests are DEFERRED_VERIFICATION (DW-PROPERTY)")

from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from core.compiler.context import ContextIdentity
from core.compiler.plan import (
    ActiveMask,
    Capabilities,
    ParentState,
    PlanKind,
    Reason,
    plan,
)
from core.schema.intervention import Config, InterventionSpec, Stream

pytest.importorskip(
    "hypothesis",
    reason="Hypothesis is not installed; property tests are recorded as DEFERRED_VERIFICATION (DW-02)")



CAPS = Capabilities.unrestricted()
PROMPT_LEN = 5
PROMPT_IDS = (3, 1, 4, 1, 5)
CTX = ContextIdentity.of(PROMPT_IDS, tokenizer_hash="t1", conversation_id="c1")


def ctx_of(T: int) -> ContextIdentity:
    """The request context that re-sends exactly what a cache of `T` positions covers.

    A cache covering T positions has T token ids behind it (prompt + generated), so a
    request carrying only PROMPT_LEN ids is a *prefix* request and is now priced as a crop.
    Using the full sequence keeps the property "ask for what was built, get reuse" about
    reuse rather than about coverage.
    """
    return ContextIdentity.of(tuple(10 + i for i in range(T)), tokenizer_hash="t1",
                              conversation_id="c1")
STREAMS = ["resid_pre", "resid_post", "mlp_out"]
LAYERS = [0, 1, 2]


# ---------------------------------------------------------------- builders
def build_spec(identity: int, *, layer: int = 1, stream: str = "resid_pre",
               alpha: float = 0.3, start: int = 5, end: int = 40) -> InterventionSpec:
    return InterventionSpec(
        label=f"i{identity}",
        kind="activation_steer",
        target={"model_family": "fake", "layers": [layer], "stream": stream,
                "positions": {"scope": "span", "span": [start, end],
                              "applies_at": "every_step"}},
        alpha=alpha,
        vector_ref=f"vec:{identity}",
        provenance={"source": "property_test"},
    )


def build_parent(specs: tuple[InterventionSpec, ...], T: int) -> ParentState:
    masks = []
    for s in specs:
        start, end = s.target.positions.resolve(PROMPT_LEN, T)
        end = min(end, T)
        if end <= start:
            continue
        for layer in s.target.layers:
            masks.append(ActiveMask(layer=layer, stream=s.target.stream,
                                    token_range=(start, end), alpha_raw=s.alpha,
                                    intervention_id=s.identity_hash))
    return ParentState(cached_tokens=T, prompt_len=PROMPT_LEN,
                       active_masks=tuple(masks), active_specs=specs,
                       model_id="fake", model_revision="r1",
                       tokenizer_hash="t1", precision="bfloat16", context=ctx_of(T))


def build_config(specs: tuple[InterventionSpec, ...]) -> Config:
    return Config(model_id="fake", model_revision="r1", tokenizer_hash="t1",
                  precision="bfloat16", interventions=specs)


def oracle_force(specs, T: int):
    """Independent re-derivation of "which interventions act at each position".

    Returns a function position -> frozenset of (identity, alpha).
    """
    def at(position: int) -> frozenset:
        active = set()
        for s in specs:
            start, end = s.target.positions.resolve(PROMPT_LEN, max(PROMPT_LEN, position + 1))
            if start <= position < end:
                step = max(0, position - PROMPT_LEN)
                active.add((s.identity_hash, round(s.alpha_for_step(step), 9)))
        return frozenset(active)
    return at


# ---------------------------------------------------------------- properties
@settings(max_examples=250, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    parent_specs=st.lists(st.tuples(st.integers(0, 3), st.sampled_from(STREAMS),
                                    st.integers(0, 2),
                                    st.floats(0.0, 1.0)),
                          max_size=3),
    requested_specs=st.lists(st.tuples(st.integers(0, 3), st.sampled_from(STREAMS),
                                       st.integers(0, 2),
                                       st.floats(0.0, 1.0)),
                             max_size=3),
    T=st.integers(PROMPT_LEN, 40),
)
def test_no_silent_invalid_reuse(parent_specs, requested_specs, T):
    """The product's core promise, as a machine-checked property."""
    old = tuple(build_spec(i, stream=s, layer=lay, alpha=a) for i, (i, s, lay, a) in
                enumerate(parent_specs))
    new = tuple(build_spec(i + 10, stream=s, layer=lay, alpha=a) for i, (i, s, lay, a) in
                enumerate(requested_specs))

    parent = build_parent(old, T)
    cfg = build_config(new)
    result = plan(parent, cfg, CAPS, requested_context=ctx_of(parent.cached_tokens))

    if result.kind is PlanKind.REUSE:
        old_at = oracle_force(old, T)
        new_at = oracle_force(new, T)
        for position in range(T):
            assert old_at(position) == new_at(position), (
                f"silent invalid reuse at token {position}: "
                f"old={old_at(position)} new={new_at(position)}")
    else:
        # Any non-reuse decision must be justified by an actual difference, or by a gate.
        gates = {Reason.PRECISION_CHANGED, Reason.MODEL_CHANGED,
                 Reason.TOKENIZER_CHANGED, Reason.CHECKPOINT_EXPIRED,
                 Reason.CHECKPOINT_INCOMPATIBLE, Reason.UNSUPPORTED_KIND,
                 Reason.UNSUPPORTED_STREAM, Reason.UNSUPPORTED_LAYER,
                 Reason.REUSE_FORBIDDEN_BY_ADAPTER, Reason.FRESH_ROOT}
        if not (set(result.reasons) & gates):
            old_at = oracle_force(old, T)
            new_at = oracle_force(new, T)
            assert any(old_at(p) != new_at(p) for p in range(T)), (
                f"recomputed without any difference; reasons={result.reasons}")


@settings(max_examples=150, deadline=None)
@given(
    specs=st.lists(st.tuples(st.sampled_from(STREAMS), st.integers(0, 2),
                             st.floats(0.0, 1.0)), max_size=3),
    T=st.integers(PROMPT_LEN, 40),
)
def test_identical_config_always_reuses(specs, T):
    """Contract A, restated as a property: build a state under X, ask for X, get reuse."""
    built = tuple(build_spec(i, stream=s, layer=lay, alpha=a)
                  for i, (s, lay, a) in enumerate(specs))
    parent = build_parent(built, T)
    result = plan(parent, build_config(built), CAPS, requested_context=ctx_of(parent.cached_tokens))
    assert result.kind is PlanKind.REUSE
    assert result.from_token == T


@settings(max_examples=150, deadline=None)
@given(
    specs=st.lists(st.tuples(st.sampled_from(STREAMS), st.integers(0, 2),
                             st.floats(0.05, 1.0)), min_size=1, max_size=3),
    T=st.integers(PROMPT_LEN + 1, 40),   # needs >=1 generated token for the span to cover
)
def test_dropping_any_intervention_is_never_reuse(specs, T):
    """Removal dirtiness, as a property. This is the exp2 Contract B class of defect."""
    built = tuple(build_spec(i, stream=s, layer=lay, alpha=a)
                  for i, (s, lay, a) in enumerate(specs))
    parent = build_parent(built, T)
    dropped = built[:-1]
    result = plan(parent, build_config(dropped), CAPS, requested_context=ctx_of(parent.cached_tokens))
    assume(any(s.alpha > 0 for s in built))
    assert result.kind is PlanKind.RECOMPUTE
    assert Reason.INTERVENTION_REMOVED in result.reasons


@settings(max_examples=150, deadline=None)
@given(
    a=st.floats(0.05, 1.0),
    b=st.floats(0.05, 1.0),
    T=st.integers(PROMPT_LEN + 1, 40),
)
def test_any_strength_difference_is_dirty_unless_negligible(a, b, T):
    parent = build_parent((build_spec(0, alpha=a),), T)
    result = plan(parent, build_config((build_spec(0, alpha=b),)), CAPS, requested_context=ctx_of(parent.cached_tokens))
    if abs(a - b) < 1e-12:
        assert result.kind is PlanKind.REUSE
    else:
        assert result.kind is PlanKind.RECOMPUTE
        assert Reason.STRENGTH_CHANGED in result.reasons


@settings(max_examples=120, deadline=None)
@given(T=st.integers(PROMPT_LEN, 40), layer=st.integers(0, 2),
       stream=st.sampled_from(STREAMS))
def test_plan_is_pure(T, layer, stream):
    """Same inputs -> identical plan, including disclosures and digest."""
    spec = build_spec(0, layer=layer, stream=stream)
    parent = build_parent((spec,), T)
    cfg = build_config(())
    context = ctx_of(parent.cached_tokens)
    first = plan(parent, cfg, CAPS, requested_context=context)
    second = plan(parent, cfg, CAPS, requested_context=context)
    assert first.as_dict() == second.as_dict()


@settings(max_examples=120, deadline=None)
@given(T=st.integers(PROMPT_LEN, 40))
def test_recompute_index_is_within_the_cache_and_minimal(T):
    """The dirty index is the minimal restart point, and it is always inside the cache.

    Two numbers are asserted, because they answer different questions and Phase 1.0 exists
    partly to stop them being confused:

    * `analysis_from_token` - the first position whose behaviour changed. This is the
      compiler's finding and must be minimal.
    * `from_token` - where execution resumes. It equals the analysis point only if the
      runtime can continue a prefix across a config change; neither shipping adapter can, so
      it is 0. Whichever it is, `from_token` must be a valid restart point.
    """
    old = (build_spec(0, alpha=0.4, start=12, end=40),)
    new = (build_spec(0, alpha=0.4, start=12, end=40), build_spec(1, alpha=0.2, start=20, end=40))
    parent = build_parent(old, T)
    result = plan(parent, build_config(new), CAPS, requested_context=ctx_of(parent.cached_tokens))
    assert 0 <= (result.from_token or 0) <= T
    if T > 20:
        assert result.analysis_from_token == 20
        assert result.from_token == 0
        # The account balances: reused + rebuilt covers the whole request.
        cov = result.coverage
        assert cov.reusable_tokens + cov.tokens_to_rebuild == cov.request_tokens
        assert cov.tokens_to_rebuild == result.tokens_to_recompute
        # And an adapter that *can* continue a dirty prefix reports the cheaper truth.
        capable = Capabilities.unrestricted()
        capable = Capabilities(**{**capable.__dict__,
                                  "accepts_prefix_on_config_change": True})
        cheaper = plan(parent, build_config(new), capable,
                       requested_context=ctx_of(parent.cached_tokens))
        assert cheaper.from_token == 20
        assert cheaper.coverage.tokens_to_rebuild == T - 20


def test_capability_rejection_is_never_a_recompute_excuse():
    """A capability gap must REJECT, not silently recompute around an unsupported control."""
    caps = Capabilities(supported_kinds=frozenset({"logit_bias"}),
                        supported_streams=frozenset(Stream))
    result = plan(None, build_config((build_spec(0),)), caps)
    assert result.kind is PlanKind.REJECT


# ---------------------------------------------------------------- a deliberate bug-hunt
def test_historically_observed_bug_removal_via_scope_change():
    """Regression: changing a spec's position scope from `all` to `generated` removes
    coverage over the prompt. A layer-only comparison misses this."""
    before = InterventionSpec(
        label="x", kind="activation_steer",
        target={"model_family": "fake", "layers": [1], "stream": "resid_pre",
                "positions": {"scope": "all"}},
        alpha=0.3, vector_ref="vec:0", provenance={"source": "t"})
    after = InterventionSpec(**{**before.model_dump(mode="json"),
                                "target": {**before.model_dump(mode="json")["target"],
                                           "positions": {"scope": "generated",
                                                         "applies_at": "every_step"}}})
    parent = build_parent((before,), 30)
    result = plan(parent, build_config((after,)), CAPS, requested_context=ctx_of(parent.cached_tokens))
    assert result.kind is PlanKind.RECOMPUTE
    assert result.from_token == 0, "prompt positions lost their intervention"
