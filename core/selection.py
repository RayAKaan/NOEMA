"""Selection provenance.

A highlight in a document is *text*. A token checkpoint is *a position in a sequence the
server owns and can prove it still has*. They are not the same thing, and the Phase 1.2
guarantee (the parent's token ids are authoritative and never reconstructed) depends on not
conflating them.

This module answers exactly one question, with no heuristics:

    can this highlighted range be treated as a position in the stored token sequence?

It can answer that only if both offsets land exactly on token boundaries, and the only way to
know where a boundary is, is to decode the sequence the server already stored. So:

  * the selection text is **never re-tokenised** — that is precisely what Phase 1.2 forbids;
  * boundaries are derived from ``decode(ids[:i])`` and the derivation is itself checked
    (each decoded prefix must be a prefix of the next), so a tokenizer that does not behave
    that way produces ``unverifiable`` rather than a plausible wrong answer;
  * the offsets must also agree with the text on screen. If the highlight is not the same
    string as ``full[start:end]``, the screen and the record have diverged and the verdict
    says ``text_mismatch`` instead of silently trusting one of them.

What this module deliberately cannot do: offer a mid-sequence continuation. ``fork_at_token``
is *recorded* on a Reality but it is not an input to any endpoint, so an exact continuation is
only ever available at the end of a stored sequence. ``continue_at_selection`` is therefore
true only when the selection ends on the last token boundary of the Reality.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

__all__ = [
    "MAX_IDS",
    "OUT_OF_RANGE",
    "TEXT_MISMATCH",
    "UNALIGNED",
    "UNVERIFIABLE",
    "VERIFIED",
    "classify",
    "classify_reality",
    "token_offsets",
]

VERIFIED = "verified_span"
UNALIGNED = "unaligned"
TEXT_MISMATCH = "text_mismatch"
OUT_OF_RANGE = "out_of_range"
UNVERIFIABLE = "unverifiable"

#: Prefix decoding is O(n) calls of O(n) work. Above this the endpoint refuses to pretend it
#: verified anything rather than spending the request's time on it.
MAX_IDS = 4096


def token_offsets(ids: Sequence[int], decode: Callable[[list[int]], str] | None,
                  *, limit: int = MAX_IDS) -> list[int] | None:
    """Character offset of every token boundary, or None if it cannot be established.

    Returns a list of ``len(ids) + 1`` offsets, so ``offsets[j]`` is where token ``j`` starts
    and ``offsets[-1]`` is the end of the sequence. The final offset is *not* assumed to equal
    ``len(decode(ids))``: it is computed the same way as every other one, so a tokenizer whose
    whole-sequence decode differs from its prefix decode is caught rather than papered over.
    """
    if decode is None:
        return None
    if len(ids) > limit:
        return None
    if not ids:
        return [0]

    offsets = [0]
    previous = ""
    ids = list(ids)
    try:
        for i in range(1, len(ids) + 1):
            text = decode(ids[:i])
            if not isinstance(text, str) or not text.startswith(previous):
                # A decoded prefix that is not an extension of the previous one means token
                # boundaries are not well defined by this decoder for this sequence.
                return None
            offsets.append(len(text))
            previous = text
    except Exception:  # noqa: BLE001 - a decoder failure is a verdict, not a crash
        return None
    return offsets


def _empty_actions(selection_text: str) -> dict[str, Any]:
    return {
        "inspect_tokens": False,
        "explore_as_prompt": bool(selection_text.strip()),
        "continue_at_selection": False,
        "continue_from_reality": False,
        "fork_at_selection": False,
    }


def classify(
    *,
    ids: Sequence[int],
    text: str | None,
    start: int,
    end: int,
    selection_text: str,
    decode: Callable[[list[int]], str] | None,
    base_offset: int = 0,
    continuable: bool = False,
) -> dict[str, Any]:
    """Classify one highlight against one stored token sequence.

    ``base_offset`` is added to reported token indices so the caller can express them in the
    Reality's absolute sequence rather than in the segment it passed in.
    """
    violations = (_empty_actions(selection_text))
    verdict: dict[str, Any] = {
        "status": UNVERIFIABLE,
        "reason": "not classified",
        "selection": {"start": int(start), "end": int(end), "chars": int(end) - int(start)},
        "token_start": None,
        "token_end": None,
        "absolute_token_start": None,
        "absolute_token_end": None,
        "token_count": None,
        "at_end": False,
        "nearest": None,
        "actions": dict(violations),
        "continuable": bool(continuable),
    }

    if text is None:
        verdict["reason"] = ("this record stores no decoded text, so a highlight cannot be "
                            "compared with its token history")
        return verdict
    if not ids:
        verdict["reason"] = "this record has no stored token ids to compare against"
        return verdict
    if not (0 <= start < end <= len(text)):
        verdict["status"] = OUT_OF_RANGE
        verdict["reason"] = (f"offsets {start}..{end} are outside the stored text "
                             f"(0..{len(text)})")
        return verdict

    offsets = token_offsets(ids, decode)
    if offsets is None:
        verdict["reason"] = (
            "token boundaries for this sequence could not be established from the stored ids; "
            "the selection is text only")
        return verdict

    boundary = {value: index for index, value in enumerate(offsets)}
    start_index = boundary.get(int(start))
    end_index = boundary.get(int(end))

    def _absolute(index: int) -> int:
        return base_offset + index

    if start_index is None or end_index is None:
        floor = max((index for index, value in enumerate(offsets) if value <= start),
                    default=0)
        ceil = next((index for index, value in enumerate(offsets) if value >= end),
                    len(offsets) - 1)
        verdict["status"] = UNALIGNED
        verdict["reason"] = (
            "the highlight starts or ends inside a token, so it is not a token boundary and "
            "cannot be continued from exactly")
        verdict["nearest"] = {"token_start": _absolute(floor), "token_end": _absolute(ceil)}
        return verdict

    if text[start:end] != selection_text:
        verdict["status"] = TEXT_MISMATCH
        verdict["reason"] = (
            "the highlighted text differs from the stored sequence at those offsets; the "
            "screen and the record have diverged and neither is trusted over the other")
        return verdict

    at_end = end_index == len(offsets) - 1
    verdict.update({
        "status": VERIFIED,
        "reason": "both offsets are token boundaries of the stored sequence",
        "token_start": start_index,
        "token_end": end_index,
        "absolute_token_start": _absolute(start_index),
        "absolute_token_end": _absolute(end_index),
        "token_count": end_index - start_index,
        "at_end": at_end,
    })
    verdict["actions"] = {
        "inspect_tokens": True,
        "explore_as_prompt": bool(selection_text.strip()),
        # The only exact continuation the engine offers is an append at the end of a stored
        # sequence. Offering it from the middle of one would be a false label.
        "continue_at_selection": bool(at_end and continuable),
        "continue_from_reality": bool(continuable),
        # `fork_at_token` is recorded, never accepted as input: there is no mid-sequence fork.
        "fork_at_selection": False,
    }
    return verdict


def classify_reality(reality: Any, *, start: int, end: int, selection_text: str,
                     decode: Callable[[list[int]], str] | None) -> dict[str, Any]:
    """Classify a highlight against the generated segment of one Reality.

    The generated segment is what the interface shows as this Reality's own text, and it is the
    only segment whose decoded form the record stores. Token indices are reported in the
    Reality's absolute sequence (``prompt_len + i``) so they line up with
    ``content.start_token`` / ``content.end_token``.
    """
    history = getattr(reality, "token_history", None)
    ids = list(getattr(history, "generated_ids", ()) or ())
    state = getattr(getattr(reality, "state", None), "value", None)
    verdict = classify(
        ids=ids,
        text=getattr(reality, "text", None),
        start=start,
        end=end,
        selection_text=selection_text,
        decode=decode,
        base_offset=int(getattr(reality, "prompt_len", 0) or 0),
        continuable=(state == "completed" and bool(ids)),
    )
    verdict["reality_id"] = getattr(reality, "reality_id", None)
    verdict["base_offset"] = int(getattr(reality, "prompt_len", 0) or 0)
    return verdict
