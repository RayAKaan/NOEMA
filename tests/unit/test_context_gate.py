"""R-04 — prompt-context gating.

The gap this closes: before Phase 0.85 the compiler compared interventions position by
position but never checked that the requested token sequence was the sequence the cache was
built from. A caller could pair a new prompt with an old parent and receive a plan describing
only the intervention diff, plus a Reality whose recorded lineage was false.

Each mandated scenario from the Phase 0.85 brief is covered, plus the cases that make the
gate safe rather than merely present.
"""
from __future__ import annotations

import pytest

from core.compiler.context import (
    ContextIdentity,
    ContextStatus,
    common_prefix,
    compare,
    digest_ids,
)
from core.compiler.plan import (
    ActiveMask,
    CacheRelation,
    Capabilities,
    ParentState,
    PlanKind,
    Reason,
    plan,
)
from core.schema.intervention import Config, InterventionSpec, Stream

CAPS = Capabilities.unrestricted()
TOK = "tok:v1"
CONV = "conv-A"
PROMPT = (11, 22, 33, 44, 55)


def spec(alpha: float = 0.5) -> InterventionSpec:
    return InterventionSpec(
        label="perspective", kind="activation_steer",
        target={"model_family": "m", "layers": [4], "stream": "resid_pre",
                "positions": {"scope": "all", "applies_at": "every_step"}},
        alpha=alpha, vector_ref="vec:perspective",
        provenance={"source": "test"})


def cfg(*specs: InterventionSpec) -> Config:
    return Config(model_id="m", model_revision="r1", tokenizer_hash=TOK,
                  precision="bfloat16", interventions=tuple(specs))


def ctx(ids=PROMPT, tokenizer=TOK, conversation=CONV, position=None, mask=None):
    return ContextIdentity.of(
        ids, tokenizer_hash=tokenizer, conversation_id=conversation,
        position_ids_digest=position or "", attention_mask_digest=mask or "")


def parent_state(*, prompt=PROMPT, conversation=CONV, tokenizer=TOK,
                 specs: tuple = (), T: int = 40) -> ParentState:
    specs = specs or (spec(),)
    masks = tuple(
        ActiveMask(layer=lay, stream=Stream.RESID_PRE, token_range=(0, min(T, len(prompt))),
                   alpha_raw=s.alpha, intervention_id=s.identity_hash)
        for s in specs for lay in s.target.layers)
    return ParentState(
        cached_tokens=T, prompt_len=len(prompt), active_masks=masks,
        active_specs=tuple(specs), model_id="m", model_revision="r1",
        tokenizer_hash=tokenizer, precision="bfloat16",
        context=ctx(prompt, tokenizer, conversation))


# ============================================================ the six mandated scenarios
def test_identical_prompt_reuses():
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.REUSE


def test_changed_prompt_recomputes_from_the_divergence():
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((11, 22, 33, 99, 99)))
    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == 3
    # The divergence is at 3; execution still restarts at 0 because a changed prompt is a
    # changed configuration for the cache. The coverage block names the relation.
    assert out.from_token == 0
    assert out.coverage.relation is CacheRelation.DIVERGED
    assert Reason.CONTEXT_DIVERGED in out.reasons


def test_changed_inner_token_recomputes_from_the_first_difference():
    """A prompt that still shares a prefix is a divergent branch, not an unrelated one."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((11, 99, 33, 44, 55)))
    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == 1
    assert out.from_token == 0
    assert Reason.CONTEXT_DIVERGED in out.reasons


def test_prompt_sharing_no_tokens_is_refused_not_recomputed():
    """Semantics worth pinning: "diverges at 0" would imply the cache has some value here.
    It does not — this is a different prompt, and calling it a branch would be a false
    lineage claim in the Reality record."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((99, 22, 33, 44, 55)))
    assert out.kind is PlanKind.REJECT
    assert Reason.CONTEXT_UNRELATED in out.reasons


def test_changed_token_sequence_is_detected():
    """Same length, same prefix, different tail: still a different prompt."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((11, 22, 33, 44, 77)))
    assert out.kind is PlanKind.RECOMPUTE
    assert out.analysis_from_token == 4
    assert out.from_token == 0


def test_changed_tokenizer_is_refused_not_recomputed():
    """Token indices are not comparable across tokenizers, so no recompute point is
    meaningful. This must be a refusal, not a guess."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx(tokenizer="tok:v2"))
    assert out.kind is PlanKind.REJECT
    assert Reason.TOKENIZER_CHANGED in out.reasons


def test_changed_conversation_is_refused():
    """Cross-conversation branching would record a false lineage claim."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx(conversation="conv-B"))
    assert out.kind is PlanKind.REJECT
    assert Reason.CONVERSATION_CHANGED in out.reasons


# ============================================================ safety of the gate itself
def test_no_context_supplied_with_a_parent_is_refused():
    """Absence of evidence is not permission."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=None)
    assert out.kind is PlanKind.REJECT
    assert Reason.CONTEXT_UNVERIFIED in out.reasons


def test_unrelated_prompt_is_refused():
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((90, 91, 92)))
    assert out.kind is PlanKind.REJECT
    assert Reason.CONTEXT_UNRELATED in out.reasons


def test_extension_of_the_prompt_keeps_the_shared_prefix():
    """Appending to the prompt is the legitimate 'continue my message' case.

    The cache holds 20 positions (prompt 3 + 17 generated); the request shares only the
    first 3 ids and adds two the cache has never seen. So the honest answer is: reuse 3,
    prefill 2.

    This test previously asserted the opposite - a full rebuild from zero - on the grounds
    that "this runtime cannot continue a prefix whose prompt changed". That reasoning was
    wrong twice over. The cached values at 0..2 *are* valid for these tokens, and cropping
    the cache to 3 before continuing is exactly the operation the adapter supports; the
    constraint that forces a rebuild is a changed *configuration*, not a longer prompt. The
    old expectation was measured against a compiler bug that priced a full prefill for every
    extension, and Phase 1.0's coverage stage found it on the real model: a request
    extending a 13-token cache by three tokens was planned as rebuild = 15, reuse = 0.
    """
    p = parent_state(prompt=(11, 22, 33), T=20)
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((11, 22, 33, 44, 55)))
    assert out.kind is PlanKind.REUSE
    assert out.coverage.relation is CacheRelation.EXTENSION
    assert out.coverage.covered_tokens == 20
    assert out.coverage.request_tokens == 5
    # Resume at the shared prefix, not at min(T, R): the cache's positions 3..19 hold
    # *generated* tokens, not the request's tokens 3..4.
    assert out.coverage.resume_from == 3
    assert out.coverage.reusable_tokens == 3
    assert out.coverage.tokens_to_rebuild == 2
    assert out.from_token == 3
    assert Reason.CONTEXT_EXTENDED in out.reasons


def test_fresh_root_ignores_context():
    """No parent means no cache, so there is nothing to be compatible with."""
    out = plan(None, cfg(spec()), CAPS, requested_context=ctx())
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0


def test_context_gate_runs_before_the_dirty_analysis():
    """A context mismatch must be reported even when the interventions are unchanged —
    otherwise the reason shown to the user would be misleading."""
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((99, 99, 99)))
    assert out.kind is PlanKind.REJECT
    assert out.reasons == (Reason.CONTEXT_UNRELATED,)


def test_identical_interventions_do_not_mask_a_context_change():
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx((*PROMPT[:-1], 99)))
    assert out.kind is PlanKind.RECOMPUTE
    assert Reason.CONTEXT_DIVERGED in out.reasons


def test_disclosure_explains_a_context_refusal():
    p = parent_state()
    out = plan(p, cfg(spec()), CAPS, requested_context=ctx(conversation="other"))
    assert out.disclosures
    assert out.disclosures[0], "a refusal must carry a user-visible explanation"


# ============================================================ position / mask identity
def test_position_id_change_recomputes_from_zero():
    p = ParentState(cached_tokens=40, prompt_len=5, active_masks=(), active_specs=(),
                    model_id="m", model_revision="r1", tokenizer_hash=TOK,
                    precision="bfloat16",
                    context=ctx(position=digest_ids([0, 1, 2, 3, 4])))
    out = plan(p, cfg(), CAPS,
               requested_context=ctx(position=digest_ids([0, 1, 2, 3, 9])))
    assert out.kind in (PlanKind.RECOMPUTE, PlanKind.REJECT)


def test_attention_mask_change_recomputes_from_zero():
    p = ParentState(cached_tokens=40, prompt_len=5, active_masks=(), active_specs=(),
                    model_id="m", model_revision="r1", tokenizer_hash=TOK,
                    precision="bfloat16",
                    context=ctx(mask=digest_ids([1, 1, 1, 1, 1])))
    out = plan(p, cfg(), CAPS,
               requested_context=ctx(mask=digest_ids([1, 1, 0, 0, 0])))
    assert out.kind is PlanKind.RECOMPUTE
    assert out.from_token == 0


def test_extension_with_matching_digests_shape_reuses_the_shared_prefix():
    """Regression (Phase 0.85): a *longer* prompt has different whole-sequence digests.

    Position and mask digests hash the entire sequence, so they cannot agree when a prompt
    merely grows. They were checked before the token comparison, which made every legitimate
    continuation report DIVERGES from 0 instead of EXTENSION from the shared prefix — no
    prefix could ever be reused and "continue" always paid a full prefill.
    """
    extended = (*PROMPT, 11, 22, 33)
    cached = ContextIdentity.of(PROMPT, tokenizer_hash=TOK, conversation_id=CONV,
                                position_ids_digest=digest_ids(list(range(len(PROMPT)))),
                                attention_mask_digest=digest_ids([1] * len(PROMPT)))
    requested = ContextIdentity.of(extended, tokenizer_hash=TOK, conversation_id=CONV,
                                   position_ids_digest=digest_ids(list(range(len(extended)))),
                                   attention_mask_digest=digest_ids([1] * len(extended)))
    assert cached.position_ids_digest != requested.position_ids_digest

    verdict = compare(cached, requested)
    assert verdict.status is ContextStatus.EXTENSION
    assert verdict.recompute_from == len(PROMPT)


def test_identical_tokens_with_changed_position_ids_still_diverges():
    """The digest check must still fire when length cannot explain the difference."""
    ids = (1, 2, 3, 4)
    cached = ContextIdentity.of(ids, tokenizer_hash=TOK, conversation_id=CONV,
                                position_ids_digest=digest_ids([0, 1, 2, 3]))
    requested = ContextIdentity.of(ids, tokenizer_hash=TOK, conversation_id=CONV,
                                   position_ids_digest=digest_ids([0, 1, 2, 9]))
    verdict = compare(cached, requested)
    assert verdict.status is ContextStatus.DIVERGES
    assert verdict.recompute_from == 0


# ============================================================ the comparison primitive
@pytest.mark.parametrize("a,b,expected", [
    ((1, 2, 3), (1, 2, 3), 3),
    ((1, 2, 3), (1, 2, 9), 2),
    ((1, 2, 3), (9, 2, 3), 0),
    ((1, 2, 3), (1, 2, 3, 4), 3),
    ((), (1,), 0),
    ((), (), 0),
])
def test_common_prefix(a, b, expected):
    assert common_prefix(a, b) == expected


def test_digest_is_order_sensitive():
    assert digest_ids([1, 2]) != digest_ids([2, 1])


def test_digest_does_not_use_text_concatenation_collisions():
    """`join` with a comma could make [1,23] and [12,3] collide if done carelessly."""
    assert digest_ids([1, 23]) != digest_ids([12, 3])


def test_digest_only_comparison_is_conservative():
    """With no token ids, a digest mismatch must refuse rather than guess a recompute point."""
    cached = ContextIdentity(prompt_ids_digest="sha256:aaa", tokenizer_hash=TOK,
                             conversation_id=CONV)
    requested = ContextIdentity(prompt_ids_digest="sha256:bbb", tokenizer_hash=TOK,
                                conversation_id=CONV)
    verdict = compare(cached, requested)
    assert verdict.status is ContextStatus.UNVERIFIED
    assert verdict.refuse


def test_digest_match_without_ids_is_enough_to_continue():
    cached = ContextIdentity(prompt_ids_digest="sha256:aaa", tokenizer_hash=TOK,
                             conversation_id=CONV)
    requested = ContextIdentity(prompt_ids_digest="sha256:aaa", tokenizer_hash=TOK,
                                conversation_id=CONV)
    assert compare(cached, requested).status is ContextStatus.IDENTICAL
