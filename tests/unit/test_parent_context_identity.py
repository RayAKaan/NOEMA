"""The parent's context identity must describe the sequence its cache covers.

Phase 1.1's audit found that continuing a conversation from the UI - which sends
`parent prompt + parent generated text`, exactly the cached sequence - was refused as
`context_diverged` and fully recomputed. `Reality.position_ids_digest` is recorded over the
prompt length; the identity handed to the compiler spans every cached position, so at equal
token counts the two digests could never agree, and `compare_context` is right to treat a
differing digest at identical tokens as a divergence.

These tests pin the resolved behaviour at the unit level: the identity is built over the
cached length, and a prompt that really does diverge is still refused.
"""
from __future__ import annotations

from adapters.fakemodel import FakeModel
from core.compiler.context import ContextStatus, compare
from core.compiler.plan import PlanKind
from core.compiler.plan import plan as compile_plan
from core.engine import BranchRequest, Engine
from core.schema.intervention import Config


def engine() -> Engine:
    return Engine(FakeModel())


def cfg(adapter) -> Config:
    caps = adapter.capabilities()
    return Config(model_id=caps["model_id"], model_revision=caps["revision"],
                  tokenizer_hash=adapter.tokenizer_hash, precision=caps["precision"])


def parent(engine_: Engine):
    return engine_.run(BranchRequest(conversation_id="c", prompt="the ocean city",
                                     config=cfg(engine_.adapter), max_new_tokens=5)).reality


def test_the_parent_identity_spans_the_cached_sequence():
    e = engine()
    p = parent(e)
    state = e.parent_state(p)
    assert len(state.context.prompt_ids) == p.token_history.total_len
    assert state.context.prompt_ids == (tuple(p.token_history.prompt_ids)
                                        + tuple(p.token_history.generated_ids))


def test_its_digests_are_scoped_to_that_same_length():
    """The bug in one line: a digest over `prompt_len` labelled as covering `total_len`.

    The comparison has to be made against a request of the *same* length, because these are
    whole-sequence digests: a 14-token request against a 19-token cache is supposed to differ.
    """
    e = engine()
    p = parent(e)
    state = e.parent_state(p)
    same_length = e.context_for("the ocean city" + (p.text or ""), p.conversation_id)

    assert p.token_history.total_len == len(same_length.prompt_ids)
    assert state.context.position_ids_digest == same_length.position_ids_digest, (
        "the parent's identity and a request of the same length must agree on positions, "
        "or `compare` reports a divergence at identical tokens")
    assert state.context.attention_mask_digest == same_length.attention_mask_digest


def test_exact_cached_sequence_compares_as_identical():
    e = engine()
    p = parent(e)
    prompt = "the ocean city" + (p.text or "")
    verdict = compare(e.parent_state(p).context, e.context_for(prompt, p.conversation_id))
    assert verdict.status is ContextStatus.IDENTICAL, (
        f"got {verdict.status.value}: {verdict.detail}")


def test_exact_cached_sequence_plans_a_reuse_with_nothing_to_rebuild():
    e = engine()
    p = parent(e)
    prompt = "the ocean city" + (p.text or "")
    decision = compile_plan(e.parent_state(p), cfg(e.adapter), e.capabilities(),
                            requested_context=e.context_for(prompt, p.conversation_id))
    assert decision.kind is PlanKind.REUSE
    assert decision.coverage.tokens_to_rebuild == 0
    assert decision.coverage.reusable_tokens == p.token_history.total_len


def test_a_prompt_that_shares_only_the_prompt_and_then_differs_diverges():
    """Rescoping the digest must not turn a real divergence into a reuse.

    "the ocean city and the bells" shares the parent's 14-token prompt, but the cache's
    positions 14.. are the *generated text*, which is different text. So the correct verdict
    is DIVERGES from token 14 - not EXTENSION, which would claim the cache continues into
    tokens it never saw.

    The compiler then rebuilds from zero rather than resuming at 14. That is conservative
    rather than wrong - the shared prefix is still valid state, so a safe crop exists and is
    not taken - and it is recorded as a known limitation of this phase rather than changed
    here. Correctness first: a full rebuild cannot produce a wrong answer.
    """
    e = engine()
    p = parent(e)
    verdict = compare(e.parent_state(p).context,
                      e.context_for("the ocean city and the bells", p.conversation_id))
    assert verdict.status is ContextStatus.DIVERGES
    assert verdict.shared_prefix == p.prompt_len


def test_an_unrelated_prompt_is_still_refused():
    e = engine()
    p = parent(e)
    verdict = compare(e.parent_state(p).context, e.context_for("zebra", p.conversation_id))
    assert verdict.status is ContextStatus.UNRELATED
