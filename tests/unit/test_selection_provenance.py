"""Selection provenance: a highlight is not a token checkpoint unless it can be proven one.

The failure this file guards against is a plausible wrong answer. Re-tokenising a highlight
would *always* produce ids, and the ids would usually be right — which is exactly why no test
of the happy path would catch the case where they are not. So most of these tests are refusals.
"""

from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config
from core.selection import (
    MAX_IDS,
    OUT_OF_RANGE,
    TEXT_MISMATCH,
    UNALIGNED,
    UNVERIFIABLE,
    VERIFIED,
    classify,
    classify_reality,
    token_offsets,
)


def char_decode(ids):
    """A decoder whose token boundaries are exactly the character boundaries."""
    return "".join(chr(i) for i in ids)


# ------------------------------------------------------------------ boundaries
def test_offsets_cover_every_boundary_and_the_end():
    offsets = token_offsets([ord(c) for c in "abcd"], char_decode)
    assert offsets == [0, 1, 2, 3, 4]
    assert len(offsets) == 5


def test_offsets_are_computed_from_prefixes_not_from_the_whole_sequence():
    # Each token contributes three characters.
    ids = [0, 1, 2]
    spans = {0: "aaa", 1: "bbb", 2: "ccc"}

    def decode(seq):
        return "".join(spans[i] for i in seq)

    assert token_offsets(ids, decode) == [0, 3, 6, 9]


def test_a_decoder_that_does_not_extend_its_prefixes_is_refused():
    # Reverse decoding: every prefix is *not* a prefix of the next one.
    assert token_offsets([1, 2, 3], lambda ids: "".join(str(i) for i in reversed(ids))) is None


def test_no_decoder_is_a_refusal_not_a_guess():
    assert token_offsets([1, 2, 3], None) is None


def test_sequence_longer_than_the_cap_is_refused():
    ids = list(range(MAX_IDS + 1))
    assert token_offsets(ids, lambda seq: "x" * len(seq)) is None


def test_a_decoder_that_raises_is_refused():
    def boom(ids):
        raise RuntimeError("detokeniser unavailable")

    assert token_offsets([1, 2], boom) is None


# ------------------------------------------------------------------ verdicts
def three_letter_tokens():
    spans = {10: "abc", 11: "def", 12: "ghi"}
    return [10, 11, 12], {v: k for k, v in spans.items()}, (
        lambda seq: "".join(spans[i] for i in seq))


def test_a_range_on_boundaries_is_verified():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=3, end=6, selection_text="def",
                 decode=decode, base_offset=7, continuable=True)
    assert v["status"] == VERIFIED
    assert v["token_start"] == 1 and v["token_end"] == 2
    assert v["absolute_token_start"] == 8 and v["absolute_token_end"] == 9
    assert v["token_count"] == 1
    assert v["actions"]["inspect_tokens"] is True


def test_a_verified_range_that_does_not_end_the_sequence_cannot_be_continued():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=0, end=3, selection_text="abc",
                 decode=decode, continuable=True)
    assert v["status"] == VERIFIED
    assert v["at_end"] is False
    assert v["actions"]["continue_at_selection"] is False
    # The Reality itself is still continuable — at its end, which the label must say.
    assert v["actions"]["continue_from_reality"] is True
    assert v["actions"]["explore_as_prompt"] is True


def test_a_verified_range_ending_the_sequence_is_the_continuation_point():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=6, end=9, selection_text="ghi",
                 decode=decode, continuable=True)
    assert v["at_end"] is True
    assert v["actions"]["continue_at_selection"] is True


def test_a_range_inside_a_token_is_unaligned_and_says_where_the_boundaries_are():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=4, end=5, selection_text="e",
                 decode=decode)
    assert v["status"] == UNALIGNED
    assert v["nearest"] == {"token_start": 1, "token_end": 2}
    assert v["actions"]["inspect_tokens"] is False
    assert v["actions"]["explore_as_prompt"] is True


def test_screen_text_that_disagrees_with_the_record_is_a_mismatch():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=0, end=3, selection_text="not the same",
                 decode=decode)
    assert v["status"] == TEXT_MISMATCH
    assert v["actions"]["inspect_tokens"] is False


def test_offsets_outside_the_text_are_refused():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=0, end=99, selection_text="abc",
                 decode=decode)
    assert v["status"] == OUT_OF_RANGE


def test_a_record_without_decoded_text_is_unverifiable():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text=None, start=0, end=3, selection_text="abc", decode=decode)
    assert v["status"] == UNVERIFIABLE
    assert v["actions"]["inspect_tokens"] is False


def test_a_record_without_ids_is_unverifiable():
    v = classify(ids=[], text="abc", start=0, end=3, selection_text="abc",
                 decode=char_decode)
    assert v["status"] == UNVERIFIABLE


def test_whitespace_only_selection_offers_nothing():
    ids, _, decode = three_letter_tokens()
    v = classify(ids=ids, text="abcdefghi", start=3, end=6, selection_text="   ",
                 decode=decode)
    # "   " is not the stored text, so this is a mismatch — and even if it were, a blank
    # highlight must not be offered as a prompt.
    assert v["actions"]["explore_as_prompt"] is False


def test_mid_sequence_fork_is_never_offered():
    ids, _, decode = three_letter_tokens()
    for start, end in ((0, 3), (3, 6), (6, 9)):
        v = classify(ids=ids, text="abcdefghi", start=start, end=end,
                     selection_text="abcdefghi"[start:end], decode=decode, continuable=True)
        assert v["actions"]["fork_at_selection"] is False


# ------------------------------------------------------------------ a real Reality
@pytest.fixture()
def reality():
    adapter = FakeModel()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                     engine="cpu"))
    m = engine.model_identity()
    cfg = Config(model_id=m.id, model_revision=m.revision, tokenizer_hash=m.tokenizer_hash,
                 precision="float32")
    run = engine.run(BranchRequest(conversation_id="c1", prompt="the harbour at dusk",
                                   config=cfg, max_new_tokens=6))
    return adapter, run.reality


def test_classifying_against_a_stored_reality_uses_its_own_ids(reality):
    adapter, r = reality
    text = r.text or ""
    v = classify_reality(r, start=0, end=len(text), selection_text=text,
                         decode=adapter.decode)
    assert v["status"] == VERIFIED
    assert v["token_count"] == len(r.token_history.generated_ids)
    assert v["absolute_token_start"] == r.prompt_len
    assert v["absolute_token_end"] == r.token_history.total_len
    assert v["actions"]["continue_at_selection"] is True
    assert v["reality_id"] == r.reality_id


def test_a_partial_selection_of_a_stored_reality_is_verified_but_not_a_continuation(reality):
    adapter, r = reality
    text = r.text or ""
    v = classify_reality(r, start=0, end=len(text) - 1, selection_text=text[:-1],
                         decode=adapter.decode)
    assert v["status"] == VERIFIED
    assert v["actions"]["continue_at_selection"] is False


def test_a_highlight_that_is_not_the_stored_text_is_not_trusted(reality):
    adapter, r = reality
    v = classify_reality(r, start=0, end=3, selection_text="zzz", decode=adapter.decode)
    assert v["status"] == TEXT_MISMATCH
