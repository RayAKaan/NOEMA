"""Track C acceptance: the compiler's four decisions, all six change classes, determinism.

Maps to CN-2…CN-8 of `BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` §9 and to the Track C
acceptance list.
"""
from __future__ import annotations

import pytest

from core.compiler.context import ContextIdentity
from core.compiler.plan import (
    ActiveMask,
    Capabilities,
    ParentState,
    PlanKind,
    Reason,
    dirty_sites,
    plan,
)
from core.schema.intervention import Config, InterventionSpec, Stream

CAPS = Capabilities.unrestricted()
PROMPT_LEN = 7


def spec(
    *,
    layer: int = 14,
    stream: str = "resid_pre",
    alpha: float = 0.35,
    scope: str = "generated",
    applies_at: str = "every_step",
    span: list[int] | None = None,
    schedule: dict | None = None,
    kind: str = "activation_steer",
    label: str = "perspective",
) -> InterventionSpec:
    payload = {
        "label": label,
        "kind": kind,
        "target": {"model_family": "qwen2", "layers": [layer], "stream": stream,
                   "positions": {"scope": scope, "applies_at": applies_at,
                                 **({"span": span} if span else {})}},
        "alpha": alpha,
        "provenance": {"source": "caa_contrastive"},
    }
    if kind in ("activation_steer", "activation_ablate", "feature_steer"):
        payload["vector_ref"] = f"vec:{label}:{layer}"
    if schedule is not None:
        payload["schedule"] = schedule
    return InterventionSpec(**payload)


def config(*specs: InterventionSpec, precision: str = "bfloat16") -> Config:
    return Config(model_id="qwen2.5-0.5b", model_revision="rev1",
                  tokenizer_hash="tok1", precision=precision,
                  interventions=tuple(specs))


PROMPT_IDS = (11, 22, 33, 44, 55, 66, 77)


def cache_ids(T: int = 44) -> tuple[int, ...]:
    """The token sequence a cache of `T` positions covers.

    Phase 1.0 made the compiler read the request's length from its context, which exposed
    these fixtures as internally inconsistent: they declared a 44-position cache while the
    request context held 7 ids, so the compiler correctly saw a *prefix* request and planned
    a crop. A cache covering 44 positions has 44 ids behind it - `prompt + generated` - so
    the fixture now says so, and `ctx()` means "continue this branch".
    """
    return tuple(1000 + i for i in range(T))


def ctx(ids: tuple[int, ...] | None = None, tokenizer="tok1", conversation="conv1"):
    """A request context. Defaults to the full cached sequence, i.e. a continuation."""
    return ContextIdentity.of(ids if ids is not None else cache_ids(),
                              tokenizer_hash=tokenizer, conversation_id=conversation)


def ctx_prefix(n: int = 7, tokenizer="tok1", conversation="conv1"):
    """A request context that is a strict prefix of the cache: a fork from an earlier point."""
    return ContextIdentity.of(cache_ids()[:n], tokenizer_hash=tokenizer,
                              conversation_id=conversation)


def parent_state(*, T: int = 44, specs: tuple[InterventionSpec, ...] = (),
                 precision: str = "bfloat16", context=None, **kw) -> ParentState:
    """Build a parent whose recorded masks match `specs` over [0,T), as the store would."""
    masks = []
    for s in specs:
        start, end = s.target.positions.resolve(PROMPT_LEN, T)
        end = min(end, T)
        for layer in s.target.layers:
            if end > start:
                masks.append(ActiveMask(layer=layer, stream=s.target.stream,
                                        token_range=(start, end),
                                        alpha_raw=s.alpha,
                                        intervention_id=s.identity_hash))
    return ParentState(cached_tokens=T, prompt_len=PROMPT_LEN,
                       active_masks=tuple(masks), active_specs=specs,
                       model_id="qwen2.5-0.5b", model_revision="rev1",
                       tokenizer_hash="tok1", precision=precision,
                       context=(context if context is not None
                                else ctx(cache_ids(T))), **kw)


# ======================================================================= CN-2: reuse
def test_contract_a_unchanged_config_reuses():
    s = spec()
    p = parent_state(specs=(s,))
    out = plan(p, config(s), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.REUSE
    assert out.from_token == 44
    assert out.tokens_to_recompute == 0


def test_fresh_root_always_recomputes():
    out = plan(None, config(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0
    assert Reason.FRESH_ROOT in out.reasons


def test_empty_parent_recomputes():
    out = plan(ParentState(cached_tokens=0, prompt_len=7), config(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE


# ======================================================================= CN-3: retroactive
def test_contract_b_removal_invalidates_the_prefix():
    """The exp2 Contract B failure: setting alpha to 0 at the fork.

    The cached generated tokens were produced under alpha=0.35, so they no longer
    correspond to the claimed configuration and must be regenerated. Note the recompute
    point is `prompt_len`, not 0: with scope="generated" the prompt prefill ran
    *without* the intervention, so prompt KV is genuinely clean and reusable. That is the
    correct-and-cheap case, and the compiler finds it rather than conservatively
    restarting.
    """
    s = spec(alpha=0.35)
    p = parent_state(specs=(s,))
    out = plan(p, config(), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == PROMPT_LEN
    # Resumes at 0 even though the finding is at PROMPT_LEN: neither adapter accepts a
    # prefix across a config change, so the prefill really does start over.
    assert out.from_token == 0
    assert Reason.INTERVENTION_REMOVED in out.reasons


def test_contract_b_with_all_positions_recomputes_from_zero():
    """exp2's actual setup used positions="all", so the prompt was steered too: dirty at 0."""
    s = spec(alpha=0.35, scope="all")
    p = parent_state(specs=(s,))
    out = plan(p, config(), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0
    assert Reason.INTERVENTION_REMOVED in out.reasons


def test_strength_change_invalidates():
    p = parent_state(specs=(spec(alpha=0.35),))
    out = plan(p, config(spec(alpha=0.55)), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == PROMPT_LEN, "only the generated range is dirty"
    assert out.from_token == 0
    assert Reason.STRENGTH_CHANGED in out.reasons


def test_addition_over_cached_range_invalidates():
    """Adding a logit ban "from now on" still dirties the past (BRANCHING §10, case R3)."""
    p = parent_state(specs=(spec(alpha=0.35),))
    ban = spec(kind="logit_bias", stream="logits", layer=-1, alpha=0.0,
               scope="all", applies_at="every_step", label="ban")
    out = plan(p, config(spec(alpha=0.35), ban), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0, "scope='all' covers the prompt, so the prefix is dirty"


# ======================================================================= CN-4: removal dirtiness
def test_removal_is_dirty_even_when_nothing_is_added():
    p = parent_state(specs=(spec(alpha=0.35),))
    out = plan(p, config(), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert Reason.INTERVENTION_REMOVED in out.reasons


def test_adding_and_removing_the_same_intervention_is_not_dirty():
    """Adding back exactly what was there is a no-op, not a change."""
    s = spec(alpha=0.35)
    p = parent_state(specs=(s,))
    assert plan(p, config(spec(alpha=0.35)), CAPS, requested_context=ctx()).kind is PlanKind.REUSE


def test_removal_across_a_stream_point_move_dirties_both_sites():
    """resid_pre -> resid_post is a different intervention site (exp10b)."""
    pre = spec(stream="resid_pre")
    post = spec(stream="resid_post")
    p = parent_state(specs=(pre,))
    out = plan(p, config(post), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    sites = {(layer, stream) for layer, stream, _ in out.dirty_sites}
    assert (14, Stream.RESID_PRE) in sites       # removed here
    assert (14, Stream.RESID_POST) in sites      # added here


# ======================================================================= future-only
def test_future_only_change_reuses_cache():
    """A spec whose span starts after the cached range cannot affect the cache."""
    p = parent_state(specs=(), T=44)
    out = plan(p, config(spec(scope="span", span=[44, 60])), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.REUSE
    assert out.from_token == 44


def test_generated_scope_on_a_prompt_only_parent_is_not_dirty():
    """Parent cached only the prompt; a generated-scoped spec acts strictly after it."""
    p = parent_state(specs=(), T=PROMPT_LEN)
    # The request re-sends exactly what the cache holds (the prompt), not more: otherwise
    # it is an EXTENSION and the new tokens genuinely have nothing cached.
    out = plan(p, config(spec(scope="generated")), CAPS,
               requested_context=ctx(cache_ids(PROMPT_LEN)))
    assert out.kind is PlanKind.REUSE


# ======================================================================= CN-5: minimal index
def test_recompute_index_is_the_minimum_dirty_position():
    """A spec added at a span starting at 20 must recompute from 20, not from 0."""
    p = parent_state(specs=(), T=44)
    late = InterventionSpec(**{
        **spec(alpha=0.4).model_dump(mode="json"),
        "target": {"model_family": "qwen2", "layers": [14], "stream": "resid_pre",
                   "positions": {"scope": "span", "span": [20, 30],
                                 "applies_at": "every_step"}},
    })
    out = plan(p, config(late), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    # The dirty site is 20. Execution still resumes at 0, because neither adapter can
    # continue a prefix whose configuration changed (Contract B) - so `from_token` is the
    # resume point and `analysis_from_token` is the finding. Charging 24 tokens of rebuild
    # while running a 44-token prefill was the Phase 0.9.2 discrepancy.
    assert out.analysis_from_token == 20
    assert out.from_token == 0
    assert out.coverage.tokens_to_rebuild == 44
    assert out.coverage.reusable_tokens == 0
    assert out.tokens_to_recompute == 44


def test_partial_compatibility_is_not_offered():
    """There is no 'reuse most of the cache'. The plan is a single recompute point."""
    p = parent_state(specs=(spec(alpha=0.35),))
    out = plan(p, config(), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    # Exactly one recompute point is reported, and exactly one is executed.
    assert out.analysis_from_token == PROMPT_LEN
    assert out.from_token == 0
    assert out.coverage.tokens_to_rebuild == out.coverage.request_tokens


# ======================================================================= CN-6: stream sensitivity
def test_stream_change_is_detected():
    p = parent_state(specs=(spec(stream="resid_pre"),))
    same = plan(p, config(spec(stream="resid_pre")), CAPS, requested_context=ctx())
    moved = plan(p, config(spec(stream="resid_post")), CAPS, requested_context=ctx())
    assert same.kind is PlanKind.REUSE
    assert moved.kind is PlanKind.RECOMPUTE


# ======================================================================= schedules
def test_schedule_that_fired_in_the_past_is_dirty():
    sched = {"type": "step_piecewise",
             "segments": [{"from_step": 0, "to_step": 10, "alpha": 0.0},
                          {"from_step": 10, "to_step": None, "alpha": 0.5}]}
    scheduled = spec(schedule=sched)
    p = parent_state(specs=(), T=44, steps_completed=37)
    out = plan(p, config(scheduled), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == PROMPT_LEN
    assert out.from_token == 0


def test_identical_schedule_reuses():
    sched = {"type": "step_piecewise",
             "segments": [{"from_step": 0, "to_step": None, "alpha": 0.2}]}
    s = spec(schedule=sched)
    p = parent_state(specs=(s,), T=44, steps_completed=37)
    out = plan(p, config(s), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.REUSE


# ======================================================================= identity gates
@pytest.mark.parametrize("field,value,reason", [
    ("model_revision", "rev2", Reason.MODEL_CHANGED),
    ("tokenizer_hash", "tok2", Reason.TOKENIZER_CHANGED),
])
def test_identity_mismatch_rejects(field, value, reason):
    p = parent_state(specs=(spec(),))
    cfg = Config(**{**config(spec()).model_dump(), field: value})
    out = plan(p, cfg, CAPS, requested_context=ctx())
    assert out.kind is PlanKind.REJECT
    assert out.reasons[0] is reason


def test_precision_change_recomputes_from_zero():
    p = parent_state(specs=(spec(),), precision="float32")
    out = plan(p, config(spec(), precision="bfloat16"), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0
    assert Reason.PRECISION_CHANGED in out.reasons


# ======================================================================= checkpoint gates
def test_expired_checkpoint_recomputes_and_says_so():
    p = parent_state(specs=(spec(),), checkpoint_expired=True, checkpoint_id="ck_1")
    out = plan(p, config(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert Reason.CHECKPOINT_EXPIRED in out.reasons
    assert any("Rebuilt" in d for d in out.disclosures)


def test_checkpoint_from_another_model_rejects():
    p = parent_state(specs=(spec(),),
                     checkpoint_model_compat=("other-model", "rev9", "tokX", "bf16"))
    out = plan(p, config(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.REJECT
    assert Reason.CHECKPOINT_INCOMPATIBLE in out.reasons


def test_checkpoint_from_another_runtime_recomputes_not_rejects():
    p = parent_state(specs=(spec(),),
                     checkpoint_runtime_compat=("hf_hooks", "0.1"),
                     runtime_compat=("nnsight", "0.8"))
    out = plan(p, config(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0


# ======================================================================= capability gate
def test_unsupported_kind_is_rejected_not_silently_dropped():
    caps = Capabilities(supported_kinds=frozenset({"logit_bias"}),
                        supported_streams=frozenset(Stream))
    out = plan(None, config(spec()), caps)
    assert out.kind is PlanKind.REJECT
    assert out.reasons[0] is Reason.UNSUPPORTED_KIND


def test_unsupported_stream_is_rejected():
    caps = Capabilities(supported_kinds=frozenset({"activation_steer"}),
                        supported_streams=frozenset({Stream.RESID_POST}),
                        supported_layers=frozenset({14}))
    out = plan(None, config(spec(stream="resid_pre")), caps)
    assert out.kind is PlanKind.REJECT
    assert out.reasons[0] is Reason.UNSUPPORTED_STREAM


def test_unsupported_layer_is_rejected():
    caps = Capabilities(supported_kinds=frozenset({"activation_steer"}),
                        supported_streams=frozenset(Stream),
                        supported_layers=frozenset({6, 10}))
    out = plan(None, config(spec(layer=14)), caps)
    assert out.kind is PlanKind.REJECT
    assert out.reasons[0] is Reason.UNSUPPORTED_LAYER


def test_adapter_forbidding_reuse_forces_recompute():
    caps = Capabilities.unrestricted().__class__(
        **{**Capabilities.unrestricted().__dict__, "kv_reuse_after_edit": frozenset()})
    s = spec()
    out = plan(parent_state(specs=(s,)), config(s), caps, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert Reason.REUSE_FORBIDDEN_BY_ADAPTER in out.reasons


# ======================================================================= determinism
def test_planning_is_deterministic():
    p = parent_state(specs=(spec(),))
    cfg = config(spec(alpha=0.9))
    a = plan(p, cfg, CAPS, requested_context=ctx())
    b = plan(p, cfg, CAPS, requested_context=ctx())
    assert a.as_dict() == b.as_dict()
    assert a.digest() == b.digest()


def test_digest_changes_when_the_decision_changes():
    p = parent_state(specs=(spec(),))
    reuse = plan(p, config(spec()), CAPS, requested_context=ctx())
    recompute = plan(p, config(spec(alpha=0.9)), CAPS, requested_context=ctx())
    assert reuse.digest() != recompute.digest()


# ======================================================================= disclosures
def test_every_plan_carries_a_disclosure():
    p = parent_state(specs=(spec(),))
    for cfg in (config(spec()), config(), config(spec(alpha=0.9))):
        out = plan(p, cfg, CAPS, requested_context=ctx())
        assert out.disclosures, f"no disclosure for {out.kind}"
        assert all(isinstance(d, str) and d for d in out.disclosures)


def test_reuse_disclosure_does_not_claim_recomputation():
    p = parent_state(specs=(spec(),))
    out = plan(p, config(spec()), CAPS, requested_context=ctx())
    text = " ".join(out.disclosures).lower()
    assert "rebuild" not in text and "recompute" not in text


def test_recompute_disclosure_names_the_token_or_the_start():
    p = parent_state(specs=(spec(),))
    out = plan(p, config(spec(alpha=0.9)), CAPS, requested_context=ctx())
    text = " ".join(out.disclosures)
    assert "Rebuilt" in text


# ======================================================================= ancestry
def test_inherited_intervention_removal_is_dirty():
    """Forking a fork: the grandparent's intervention is still in force, so removing it
    is a removal, not a no-op."""
    gp_spec = spec(alpha=0.35)
    grandparent = parent_state(specs=(gp_spec,), T=44)
    child = ParentState(cached_tokens=60, prompt_len=7, active_masks=(), active_specs=(),
                        ancestors=(grandparent,), model_id="qwen2.5-0.5b",
                        model_revision="rev1", tokenizer_hash="tok1",
                        precision="bfloat16", context=ctx())
    out = plan(child, config(), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert Reason.INTERVENTION_REMOVED in out.reasons


def test_dirty_sites_reports_one_entry_per_site():
    p = parent_state(specs=(spec(layer=6), spec(layer=14)))
    out = plan(p, config(), CAPS, requested_context=ctx())
    sites = [(layer, stream) for layer, stream, _ in out.dirty_sites]
    assert (6, Stream.RESID_PRE) in sites
    assert (14, Stream.RESID_PRE) in sites
    assert out.analysis_from_token == PROMPT_LEN


def test_dirty_sites_helper_matches_plan_decision():
    """The helper and the plan() path must not drift apart."""
    p = parent_state(specs=(spec(alpha=0.35),))
    cfg = config(spec(alpha=0.5))
    dirty, _reasons = dirty_sites(p, cfg, p.cached_tokens)
    out = plan(p, cfg, CAPS, requested_context=ctx())
    assert bool(dirty) == (out.kind is PlanKind.RECOMPUTE)
    assert out.analysis_from_token == min(dirty.values())


# =================================================== identity vs strength (found by audit)
def test_a_strength_change_is_not_a_different_intervention():
    """Changing alpha alone must keep the same identity, so the change is classified as a
    strength change rather than "removed one thing, added another"."""
    a = spec(alpha=0.35)
    b = spec(alpha=0.90)
    assert a.identity_hash == b.identity_hash
    assert a.spec_hash != b.spec_hash


def test_a_different_vector_reference_is_a_different_intervention():
    """A vector reference that changes is a genuinely different artefact — including the
    case where a caller stupidly embeds alpha in the ref. Identity must follow it, and the
    reason reported must then be add+remove, not a strength change."""
    a = spec(alpha=0.35)
    ref_a = InterventionSpec(**{**a.model_dump(mode="json"),
                                "vector_ref": "vec:perspective:alpha035"})
    ref_b = InterventionSpec(**{**a.model_dump(mode="json"),
                                "vector_ref": "vec:perspective:alpha090"})
    assert ref_a.identity_hash != ref_b.identity_hash

    p = parent_state(specs=(ref_a,), T=44)
    out = plan(p, config(ref_b), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE


def test_position_scope_change_is_a_removal_over_the_prompt():
    """Regression: `all` -> `generated` removes coverage over prompt positions."""
    before = spec(scope="all")
    after = spec(scope="generated")
    p = parent_state(specs=(before,), T=30)
    out = plan(p, config(after), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0
