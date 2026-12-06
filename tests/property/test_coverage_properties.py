"""Phase 1.0 Priority 2: properties of the compiler's coverage arithmetic.

The bug these pin is a *conservation* bug. Before this phase the compiler priced work from a
single number (`cached_tokens`) and reported `T - first_dirty`, while the engine either
rebuilt from zero or cropped to the request. Three different quantities were called "tokens",
so a plan could promise a cheap continuation and deliver a full prefill — which is precisely
what the UI showed as "RECOMPUTE FROM 17 · 0 TOK" while a 44-token prefill ran.

The properties below are what make the replacement trustworthy, because they hold for every
input rather than for the cases someone thought of:

    P1  every plan carries coverage                     (no plan can omit the numbers)
    P2  reusable + rebuilt == request length            (work is accounted for, not lost)
    P3  resume + rebuilt == request length              (the resume point is consistent)
    P4  reuse implies nothing to rebuild                (a reuse claim costs nothing)
    P5  a crop happens exactly when the request is a strict prefix
    P6  tokens_to_recompute == coverage.tokens_to_rebuild
    P7  coverage is a pure function of the plan inputs
    P8  a reject plans no work at all
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "hypothesis",
    reason="Hypothesis is not installed; property tests are DEFERRED_VERIFICATION (DW-PROPERTY)")

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from core.compiler.context import ContextIdentity
from core.compiler.plan import (
    ActiveMask,
    CacheCoverageOf,
    CacheRelation,
    Capabilities,
    CoverageSource,
    ParentState,
    PlanKind,
    plan,
)
from core.schema.intervention import Config, InterventionSpec

pytest.importorskip(
    "hypothesis",
    reason="Hypothesis is not installed; property tests are recorded as DEFERRED_VERIFICATION (DW-02)")



CAPS = Capabilities.unrestricted()
PROMPT_LEN = 5
STREAMS = ["resid_pre", "resid_post", "mlp_out"]
LAYERS = [0, 1, 2]


def build_spec(identity: int, *, layer: int = 1, stream: str = "resid_pre",
               alpha: float = 0.3, start: int = 5, end: int = 40) -> InterventionSpec:
    return InterventionSpec(
        label=f"i{identity}", kind="activation_steer",
        target={"model_family": "fake", "layers": [layer], "stream": stream,
                "positions": {"scope": "span", "span": [start, end],
                              "applies_at": "every_step"}},
        alpha=alpha, vector_ref=f"vec:i{identity}",
        provenance={"source": "property"})


def build_config(specs=()) -> Config:
    return Config(model_id="fake", model_revision="r1", tokenizer_hash="t1",
                  precision="bfloat16", interventions=specs)


def ids_for(n: int, *, seed: int = 0) -> tuple[int, ...]:
    return tuple(seed * 1000 + i for i in range(n))


def build_parent(specs=(), T: int = 20, *, source: CoverageSource | None = None,
                 verified: int | None = None) -> ParentState:
    masks = []
    for s in specs:
        start, end = s.target.positions.resolve(PROMPT_LEN, T)
        end = min(end, T)
        if end > start:
            for layer in s.target.layers:
                masks.append(ActiveMask(layer=layer, stream=s.target.stream,
                                        token_range=(start, end), alpha_raw=s.alpha,
                                        intervention_id=s.identity_hash))
    coverage = (None if source is None
                else CacheCoverageOf(covered_tokens=T if verified is None else verified,
                                     source=source))
    return ParentState(cached_tokens=T, prompt_len=PROMPT_LEN, active_masks=tuple(masks),
                       active_specs=specs, model_id="fake", model_revision="r1",
                       tokenizer_hash="t1", precision="bfloat16",
                       context=ContextIdentity.of(ids_for(T), tokenizer_hash="t1",
                                                  conversation_id="c1"),
                       cache_coverage=coverage)


def request(n: int, *, prefix_of: int = 20) -> ContextIdentity:
    return ContextIdentity.of(ids_for(n), tokenizer_hash="t1", conversation_id="c1")


SETTINGS = settings(max_examples=200, deadline=None,
                    suppress_health_check=[HealthCheck.function_scoped_fixture])


# --------------------------------------------------------------------------- #
# P1 / P4 / P6 / P8: the base contracts
# --------------------------------------------------------------------------- #
@given(T=st.integers(PROMPT_LEN, 40), n=st.integers(1, 40))
@SETTINGS
def test_every_plan_carries_coverage_and_accounts_for_its_work(T, n):
    """P1, P2, P3, P6 in one place, because they are one statement about one object."""
    parent = build_parent((), T)
    out = plan(parent, build_config(), CAPS, requested_context=request(n))

    assert out.coverage is not None, "P1: every plan states what it will do"
    cov = out.coverage
    assert cov.covered_tokens == T
    assert cov.request_tokens == n

    # P2: nothing is lost or invented.
    assert cov.reusable_tokens + cov.tokens_to_rebuild == n
    # P3: the resume point and the rebuild agree with the request length.
    assert cov.resume_from + cov.tokens_to_rebuild == n
    # P6: the field the UI reads is the field the coverage computed.
    assert out.tokens_to_recompute == cov.tokens_to_rebuild


@given(T=st.integers(PROMPT_LEN, 40))
@SETTINGS
def test_reuse_never_rebuilds_anything(T):
    """P4: if the plan says reuse, the work is zero - that is what reuse means."""
    out = plan(build_parent((), T), build_config(), CAPS,
               requested_context=request(T))
    assert out.kind is PlanKind.REUSE
    assert out.coverage.tokens_to_rebuild == 0
    assert out.tokens_to_recompute == 0
    assert out.coverage.reusable_tokens == out.coverage.request_tokens


@given(T=st.integers(PROMPT_LEN, 40), n=st.integers(1, 40))
@SETTINGS
def test_reject_plans_no_work(T, n):
    """P8: a refusal executes nothing, so it must not price anything."""
    caps = Capabilities(supported_kinds=frozenset({"logit_bias"}),
                        supported_streams=frozenset())
    out = plan(build_parent((), T), build_config((build_spec(0),)), caps,
               requested_context=request(n))
    assert out.kind is PlanKind.REJECT
    assert out.coverage.tokens_to_rebuild == 0
    assert out.tokens_to_recompute == 0
    assert out.from_token is None


# --------------------------------------------------------------------------- #
# P5: the crop rule, stated as an equivalence
# --------------------------------------------------------------------------- #
@given(T=st.integers(PROMPT_LEN, 40), n=st.integers(1, 40))
@SETTINGS
def test_a_crop_happens_exactly_when_the_request_is_a_strict_prefix(T, n):
    out = plan(build_parent((), T), build_config(), CAPS, requested_context=request(n))
    cov = out.coverage

    if n < T:
        assert cov.relation is CacheRelation.PREFIX
        assert cov.crops and cov.crop_from_token == T
        assert cov.resume_from == n
        assert out.kind is PlanKind.REUSE
    elif n == T:
        assert cov.relation is CacheRelation.EXACT
        assert not cov.crops
        assert cov.resume_from == T
    else:
        # The request asks for more than the cache holds. The ids here extend the cached
        # sequence exactly, so this is an EXTENSION: every cached position is still valid
        # and only the surplus is new work, and there is no crop to make.
        #
        # `reusable_tokens == 0` and `tokens_to_rebuild == n` were asserted here until
        # Phase 1.0. They encoded a compiler that priced a full prefill for every
        # extension, so "continue my message" paid for the whole conversation again. The
        # Phase 1.0 coverage stage caught it on the real model: extending a 13-token cache
        # by three tokens was planned as rebuild = 15, reuse = 0.
        assert cov.relation is CacheRelation.EXTENSION
        assert not cov.crops
        assert cov.reusable_tokens == T
        assert cov.resume_from == T
        assert cov.tokens_to_rebuild == n - T
        assert out.kind is PlanKind.REUSE


# --------------------------------------------------------------------------- #
# P7: purity and evidence propagation
# --------------------------------------------------------------------------- #
@given(T=st.integers(PROMPT_LEN, 40), n=st.integers(1, 40))
@SETTINGS
def test_coverage_is_a_pure_function_of_the_inputs(T, n):
    """P7: same inputs, identical coverage - including which evidence it cites."""
    parent = build_parent((), T, source=CoverageSource.LIVE_HANDLE)
    first = plan(parent, build_config(), CAPS, requested_context=request(n))
    second = plan(parent, build_config(), CAPS, requested_context=request(n))

    assert first.coverage.as_dict() == second.coverage.as_dict()
    assert first.digest() == second.digest()
    assert first.coverage.source is CoverageSource.LIVE_HANDLE


@given(T=st.integers(PROMPT_LEN, 40), n=st.integers(1, 40))
@SETTINGS
def test_verified_coverage_shadows_a_stale_recorded_number(T, n):
    """A verified length wins over the parent's own record, and is used for pricing.

    This is the case that a store round-trip creates: the Reality says one thing, the object
    holding the state says another. Pricing against the stale number would be a plan that
    cannot be executed.
    """
    stale = build_parent((), T, source=CoverageSource.LIVE_HANDLE, verified=max(1, T - 3))
    out = plan(stale, build_config(), CAPS, requested_context=request(n))

    assert stale.coverage_tokens == max(1, T - 3) != T
    assert out.coverage.covered_tokens == stale.coverage_tokens
    assert out.coverage.reusable_tokens <= stale.coverage_tokens


def test_coverage_without_evidence_is_labelled_recorded():
    """The source is not decoration: it says how much the number can be trusted."""
    recorded = plan(build_parent((), 20), build_config(), CAPS,
                    requested_context=request(20))
    assert recorded.coverage.source is CoverageSource.RECORDED

    checkpoint = plan(build_parent((), 20, source=CoverageSource.CHECKPOINT),
                      build_config(), CAPS, requested_context=request(20))
    assert checkpoint.coverage.source is CoverageSource.CHECKPOINT


# --------------------------------------------------------------------------- #
# The dirty case: analysis point and resume point are different questions
# --------------------------------------------------------------------------- #
@given(T=st.integers(PROMPT_LEN, 40))
@SETTINGS
def test_a_dirty_site_does_not_claim_to_be_a_resume_point(T):
    """The exact confusion Phase 0.9.2 recorded as an open limitation."""
    old = (build_spec(0, alpha=0.4, start=0, end=40),)
    parent = build_parent(old, T)
    out = plan(parent, build_config(()), CAPS, requested_context=request(T))

    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == 0 or out.analysis_from_token is not None
    # This runtime refuses a prefix across a config change, so it starts at zero.
    assert out.from_token == 0
    assert out.coverage.tokens_to_rebuild == T
    assert out.coverage.reusable_tokens == 0


@given(T=st.integers(PROMPT_LEN, 40))
@SETTINGS
def test_an_adapter_that_can_resume_reports_the_cheaper_truth(T):
    """The same inputs with a capable runtime must price differently, and say so."""
    # Both specs live entirely in the generated region, so the only dirty site is at 12 and
    # the prompt prefix 0..11 is genuinely reusable.
    old = (build_spec(0, alpha=0.4, start=12, end=60),)
    new = (build_spec(1, alpha=0.2, start=12, end=60),)
    parent = build_parent(old, T)

    capable = Capabilities(**{**Capabilities.unrestricted().__dict__,
                              "accepts_prefix_on_config_change": True})
    out = plan(parent, build_config(new), capable, requested_context=request(T))

    if T > 12:
        assert out.from_token == 12
        assert out.coverage.tokens_to_rebuild == T - 12
        assert out.coverage.reusable_tokens == 12
    assert out.coverage.resume_from + out.coverage.tokens_to_rebuild == out.coverage.request_tokens
