"""The continuation contract, on the stub tokenizer.

`core/continuation.py` decides what token sequence a request will actually run on. Every way
that decision can go wrong is a *refusal with a code*, and this file enumerates them.

The stub adapter's tokenizer is byte-wise lossless (``id = b + 2``), which makes it useless for
demonstrating the round-trip problem but ideal for testing the contract: the ids are exactly
predictable, so a test can assert the precise sequence a continuation resolves to rather than
"something plausible". The lossy side of the story lives in `tests/real`.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.continuation import ContinuationRefused, resolve, sequence_digest
from core.reality.model import (
    ModelIdentity,
    Reality,
    RealityState,
    RelationType,
    RuntimeIdentity,
    StopReason,
    TokenHistory,
)

TOKENIZER = "sha256:tok-test"


def _adapter() -> FakeModel:
    return FakeModel()


def _identity(adapter: FakeModel) -> ModelIdentity:
    caps = adapter.capabilities()
    return ModelIdentity(
        id=caps["model_id"], family="fake", revision=caps["revision"],
        weight_hash=adapter.weight_hash,
        tokenizer_revision=caps.get("tokenizer_revision", caps["revision"]),
        tokenizer_hash=adapter.tokenizer_hash, precision=caps["precision"])


def _reality(adapter: FakeModel, *, prompt: str = "alpha beta", generated: tuple[int, ...] = (),
             state: RealityState = RealityState.COMPLETED,
             tokenizer_hash: str | None = None, model_id: str | None = None,
             revision: str | None = None, conversation: str = "conv-1") -> Reality:
    ident = _identity(adapter)
    if tokenizer_hash is not None or model_id is not None or revision is not None:
        ident = ModelIdentity(
            id=model_id or ident.id, family=ident.family,
            revision=revision or ident.revision, weight_hash=ident.weight_hash,
            tokenizer_revision=ident.tokenizer_revision,
            tokenizer_hash=tokenizer_hash or ident.tokenizer_hash,
            precision=ident.precision)
    return Reality(
        reality_id="r_parent", conversation_id=conversation, turn_index=0, label="parent",
        model=ident, runtime=RuntimeIdentity(adapter="fakemodel", version="1", engine="cpu"),
        config_hash="cfg", resolved_fingerprint="fp",
        token_history=TokenHistory(prompt_ids=tuple(adapter.encode(prompt)),
                                   generated_ids=tuple(generated)),
        sampling_mode="greedy", relation_type=RelationType.ROOT, state=state,
        stop_reason=StopReason.GUARDRAIL if generated else StopReason.LENGTH,
    )


def _resolve(adapter, parent, *, text="", **kw):
    ident = _identity(adapter)
    return resolve(
        parent=parent, new_text=text, adapter=adapter, model_identity=ident,
        tokenizer_hash=ident.tokenizer_hash,
        continuation=kw.pop("continuation", True), **kw)


# --------------------------------------------------------------------------- happy paths
def test_a_continuation_runs_on_the_parents_exact_ids():
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12, 13))
    resolved = _resolve(adapter, parent, text="gamma")

    assert resolved.prompt_ids == list(parent.token_history.all_ids) + adapter.encode("gamma")
    assert resolved.prompt_ids[:parent.token_history.total_len] == list(
        parent.token_history.all_ids)
    assert resolved.token_provenance["source"] == "parent_history+appended_text"
    assert resolved.token_provenance["exact"] is True
    assert resolved.token_provenance["parent_reality_id"] == "r_parent"
    assert resolved.token_provenance["parent_token_count"] == parent.token_history.total_len
    assert resolved.token_provenance["appended_tokens"] == len(adapter.encode("gamma"))


def test_an_empty_append_reuses_the_cached_sequence_verbatim():
    """Continuing with no new text is how a truncated run is extended - §5 case 12."""
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12))
    resolved = _resolve(adapter, parent, text="")

    assert resolved.prompt_ids == list(parent.token_history.all_ids)
    assert resolved.token_provenance["source"] == "parent_history"
    assert resolved.token_provenance["appended_tokens"] == 0


def test_the_sequence_digest_covers_the_whole_sequence_not_the_prompt():
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12))
    resolved = _resolve(adapter, parent, text="gamma")
    assert resolved.token_provenance["sequence_digest"] == sequence_digest(resolved.prompt_ids)
    assert sequence_digest(resolved.prompt_ids) != sequence_digest(parent.token_history.prompt_ids)


def test_text_only_runs_are_recorded_as_inexact():
    """The pre-1.2 path still works, and says what it is."""
    adapter = _adapter()
    resolved = _resolve(adapter, None, text="alpha beta", continuation=False)
    assert resolved.token_provenance["source"] == "text"
    assert resolved.token_provenance["exact"] is False
    assert resolved.prompt_ids == adapter.encode("alpha beta")


def test_a_plain_fork_keeps_its_pre_1_2_meaning():
    """A parent with a prompt and no continuation flag is a fork with *that* prompt.

    Turning it into an append would silently change what every existing client asked for.
    """
    adapter = _adapter()
    parent = _reality(adapter, prompt="alpha beta", generated=(11, 12))
    resolved = _resolve(adapter, parent, text="a different prompt", continuation=False)
    assert resolved.prompt_ids == adapter.encode("a different prompt")
    assert resolved.token_provenance["source"] == "text"
    assert resolved.parent is None


# --------------------------------------------------------------------------- refusals
def test_a_parent_from_another_tokenizer_is_refused():
    adapter = _adapter()
    parent = _reality(adapter, tokenizer_hash="sha256:someone-else")
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="gamma")
    assert caught.value.code == "CONTINUATION_TOKENIZER_MISMATCH"
    assert caught.value.context["parent_tokenizer_hash"] == "sha256:someone-else"


def test_a_parent_from_another_model_is_refused():
    adapter = _adapter()
    parent = _reality(adapter, model_id="not-this-model")
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="gamma")
    assert caught.value.code == "CONTINUATION_MODEL_MISMATCH"


def test_a_parent_from_another_revision_is_refused():
    adapter = _adapter()
    parent = _reality(adapter, revision="some-other-rev")
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="gamma")
    assert caught.value.code == "CONTINUATION_MODEL_MISMATCH"


def test_a_stale_parent_is_refused_when_the_client_says_how_long_it_was():
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12, 13))
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="", expect_parent_token_count=3)
    assert caught.value.code == "CONTINUATION_PARENT_STALE"
    assert caught.value.context["expected"] == parent.token_history.total_len
    assert caught.value.context["supplied"] == 3


def test_a_failed_parent_has_no_trajectory_to_continue():
    adapter = _adapter()
    parent = _reality(adapter, state=RealityState.FAILED)
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="gamma")
    assert caught.value.code == "CONTINUATION_PARENT_UNUSABLE"


def test_a_paused_parent_is_continuable():
    """A guardrail stop leaves the parent paused with a valid history - the normal case."""
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12), state=RealityState.PAUSED)
    resolved = _resolve(adapter, parent, text="gamma")
    assert resolved.prompt_ids[:parent.token_history.total_len] == list(
        parent.token_history.all_ids)


def test_a_cross_conversation_continuation_is_refused():
    adapter = _adapter()
    parent = _reality(adapter, conversation="conv-1")
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="gamma", conversation_id="conv-2")
    assert caught.value.code == "CONTINUATION_WRONG_CONVERSATION"


# --------------------------------------------------------------------------- client ids
def test_client_ids_that_match_the_parent_are_accepted():
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12))
    supplied = list(parent.token_history.all_ids) + adapter.encode("gamma")
    resolved = _resolve(adapter, parent, text="", client_ids=supplied)
    assert resolved.prompt_ids == supplied
    assert resolved.token_provenance["source"] == "request_ids"
    assert resolved.token_provenance["exact"] is True


def test_client_ids_that_disagree_with_the_parent_are_refused_with_the_position():
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12))
    wrong = list(parent.token_history.all_ids)
    wrong[5] = wrong[5] + 1
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="", client_ids=[*wrong, 1, 2])
    assert caught.value.code == "CONTINUATION_TOKEN_SEQUENCE_MISMATCH"
    assert caught.value.context["first_divergence"] == 5


def test_client_ids_shorter_than_the_parent_are_refused():
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12))
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="",
                 client_ids=list(parent.token_history.all_ids)[:-3])
    assert caught.value.code == "CONTINUATION_TOKEN_SEQUENCE_MISMATCH"


def test_ids_and_text_that_disagree_are_refused():
    """Sending both is allowed, but only if they describe the same sequence."""
    adapter = _adapter()
    parent = _reality(adapter, generated=(11, 12))
    ids = list(parent.token_history.all_ids) + adapter.encode("gamma")
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="a completely different tail", client_ids=ids)
    assert caught.value.code == "CONTINUATION_TEXT_IDS_DISAGREE"


def test_client_ids_without_a_parent_are_accepted_as_request_ids():
    """A harness that holds its own sequence may run it, and it is labelled as such."""
    adapter = _adapter()
    resolved = _resolve(adapter, None, text="", client_ids=[5, 6, 7], continuation=False)
    assert resolved.prompt_ids == [5, 6, 7]
    assert resolved.token_provenance["source"] == "request_ids"


# --------------------------------------------------------------------------- bounds
def test_a_continuation_longer_than_the_context_is_refused_before_execution():
    adapter = _adapter()
    parent = _reality(adapter, generated=tuple(range(1, 20)))
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, parent, text="gamma", context_window=10)
    assert caught.value.code == "CONTINUATION_CONTEXT_TOO_LONG"
    assert caught.value.context["context_window"] == 10


def test_negative_or_non_integer_ids_are_refused():
    adapter = _adapter()
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, None, text="", client_ids=[1, -2], continuation=False)
    assert caught.value.code == "CONTINUATION_INVALID_TOKEN"


def test_an_empty_id_sequence_is_refused():
    adapter = _adapter()
    with pytest.raises(ContinuationRefused) as caught:
        _resolve(adapter, None, text="", client_ids=[], continuation=False)
    assert caught.value.code == "CONTINUATION_EMPTY"


# --------------------------------------------------------------------------- provenance
def test_provenance_never_claims_exactness_for_the_text_path():
    adapter = _adapter()
    resolved = _resolve(adapter, None, text="alpha", continuation=False)
    assert resolved.token_provenance["exact"] is False
    assert resolved.token_provenance["source"] == "text"
    # The digest is still recorded: an inexact sequence can still be identified.
    assert resolved.token_provenance["sequence_digest"].startswith("sha256:")
