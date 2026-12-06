"""Exact token continuation (Phase 1.2).

## The problem this exists to remove

Before this module, every continuation was a *text* round-trip:

    parent prompt text + parent generated text  ->  encode()  ->  prompt ids

which is only equal to the parent's cached ids when the tokenizer happens to round-trip. It
often does not. Measured on GPT-2 (`The ocean city and the bells`, guardrail stop, text ending
`"of people.\\n\\n"`): 25 cached ids, 24 re-encoded ids. The compiler then reported `diverged`
and rebuilt from token 0 — correct behaviour for the ids it was given, and a full prefill for
a continuation that had a perfectly valid cache.

So the sequence a continuation runs on is now taken from the parent's own record, and the
client's text is only ever *appended* to it.

## The contract

A continuation names a parent Reality. The server reads that Reality's stored token history
and builds

    prompt_ids = parent.token_history.all_ids + encode(new_text)

`parent.token_history.all_ids` is the exact sequence the parent's cache was built over: prompt
ids plus the generated ids that survived any guardrail truncation. Nothing is reconstructed.

## Who may supply ids

Three sources, in order of preference, and every one of them is checked:

1. **Server-side history** (`source = "parent_history"` or `"parent_history+appended_text"`) -
   ids read from the store. Preferred by construction; the client sends no array.
2. **Client ids** (`source = "request_ids"`) - allowed because a caller may legitimately run a
   continuation whose text it cannot reproduce (a proxy that holds ids, an evaluation
   harness). They are *not* trusted: they must begin with the parent's exact sequence, carry
   the same tokenizer and model identity, and stay inside the model's context window. Any
   violation is a typed refusal, never a silent reinterpretation.
3. **Text only** (`source = "text"`) - the pre-Phase-1.2 path, still supported so old clients
   keep working. It is recorded as `exact: False` and the UI is required to say so.

## What is deliberately *not* done here

* No prefix-divergent reuse. If a request's ids diverge from the parent's, the plan comes back
  `recompute` and the cache is dropped from token 0. Reusing a shared prefix is provable in
  principle (positions `0..k` do not depend on tokens after `k`), but proving it here means
  proving it against the *intervention masks* as well, and this phase is about identity, not
  about taking that risk.
* No interpretation of `new_text`. Appending text tokenises it with the live tokenizer, and
  that is the only place text is trusted at all - because those tokens have no stored
  counterpart to disagree with.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from core.errors import NoemaError


class ContinuationRefused(NoemaError):
    """A typed, pre-execution refusal. The caller turns `code` into a wire error.

    Every subclass of the failures this module can raise ends up here, so a caller cannot
    accidentally let a `KeyError` or a bare `ValueError` escape as a 500: an inconsistent
    continuation is a *refusal with a reason*, not a crash.
    """

    def __init__(self, code: str, detail: str, **extra: Any) -> None:
        # `context` is `NoemaError`'s own carrier and already travels in `to_dict`, so the
        # extra fields go there rather than into a second dict with a second name.
        super().__init__(detail, **extra)
        self.code = code

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "detail": self.detail, **self.context}


# -- provenance --------------------------------------------------------------- #
def sequence_digest(ids: Any) -> str:
    """A stable digest of a token sequence.

    Truncated like the other digests in the product (`sha256:` + 32 hex chars) so it can sit
    beside `prompt_ids_digest` in a document without inventing a second convention, but note
    this one covers the **whole** sequence (prompt + generated), which is what ancestry is
    about. `prompt_ids_digest` covers the prompt only.
    """
    text = ",".join(str(int(i)) for i in ids)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def provenance_of(
    *,
    source: str,
    exact: bool,
    prompt_ids: Any,
    tokenizer_hash: str,
    model_id: str,
    model_revision: str,
    parent_reality_id: str | None = None,
    parent_token_count: int | None = None,
    appended_tokens: int = 0,
) -> dict[str, Any]:
    """The block stored on the Reality. Scalars only: it is evidence, not an input."""
    return {
        "source": source,
        "exact": bool(exact),
        "parent_reality_id": parent_reality_id,
        "parent_token_count": parent_token_count,
        "appended_tokens": int(appended_tokens),
        "prompt_tokens": len(list(prompt_ids)),
        "tokenizer_hash": tokenizer_hash,
        "model_id": model_id,
        "model_revision": model_revision,
        "sequence_digest": sequence_digest(prompt_ids),
    }


@dataclass
class Resolved:
    """What a continuation will actually run on. Every field is derived, none is guessed."""

    prompt_ids: list[int]
    token_provenance: dict[str, Any]
    parent: Any | None = None
    appended_text_tokens: list[int] = field(default_factory=list)


# -- resolution --------------------------------------------------------------- #
def resolve(
    *,
    parent: Any | None,
    new_text: str,
    adapter: Any,
    model_identity: Any,
    tokenizer_hash: str,
    continuation: bool = False,
    client_ids: list[int] | None = None,
    expect_parent_token_count: int | None = None,
    context_window: int | None = None,
    conversation_id: str | None = None,
) -> Resolved:
    """Build the exact prompt id sequence for one continuation.

    Raises `ContinuationRefused` with a stable `code` for every way this can fail. The
    ordering of the checks matters: identity first (a tokenizer mismatch makes every later
    comparison meaningless), then staleness, then the sequence itself, then bounds.

    `continuation` is what makes `new_text` mean "append" instead of "the whole prompt". It
    is a property of the *request*, not of the parent's existence: `POST /api/branch` with a
    parent and a prompt has always meant "fork with this prompt", and quietly turning that
    into an append would change the meaning of every existing client's request. Only an
    explicit flag changes it.
    """
    model_id = str(getattr(model_identity, "id", ""))
    model_revision = str(getattr(model_identity, "revision", ""))

    # ---- 1. text-only path (pre-Phase-1.2 clients, and plain forks) ---------
    if client_ids is None and not (continuation and parent is not None):
        ids = list(adapter.encode(new_text))
        return Resolved(
            prompt_ids=ids,
            token_provenance=provenance_of(
                source="text", exact=False, prompt_ids=ids,
                tokenizer_hash=tokenizer_hash, model_id=model_id,
                model_revision=model_revision),
            parent=None)

    # ---- 2. client-supplied ids without a parent ----------------------------
    if parent is None and client_ids is not None:
        _check_bounds(client_ids, context_window)
        if not client_ids:
            raise ContinuationRefused(
                "CONTINUATION_EMPTY", "the request carried an empty token sequence")
        return Resolved(
            prompt_ids=list(client_ids),
            token_provenance=provenance_of(
                source="request_ids", exact=True, prompt_ids=client_ids,
                tokenizer_hash=tokenizer_hash, model_id=model_id,
                model_revision=model_revision))

    if parent is None:  # pragma: no cover - section 1 returns when client_ids is None
        raise ContinuationRefused(
            "CONTINUATION_PARENT_REQUIRED", "a continuation needs a stored parent Reality")

    # ---- 3. a continuation of a stored Reality ------------------------------
    _check_parent_identity(parent, tokenizer_hash=tokenizer_hash, model_id=model_id,
                           model_revision=model_revision)
    if conversation_id is not None and parent.conversation_id != conversation_id:
        # Not fatal - a branch may deliberately cross into another conversation - but a
        # cross-conversation continuation is much more likely to be a client bug, so it is
        # refused unless the caller is explicit. The API passes the request's own id here.
        raise ContinuationRefused(
            "CONTINUATION_WRONG_CONVERSATION",
            f"parent {parent.reality_id} belongs to conversation "
            f"{parent.conversation_id!r}, the request names {conversation_id!r}",
            parent_reality_id=parent.reality_id)

    _check_parent_usable(parent)

    parent_ids = list(parent.token_history.all_ids)
    if not parent_ids:
        raise ContinuationRefused(
            "CONTINUATION_EMPTY_PARENT",
            f"parent {parent.reality_id} recorded no tokens to continue from")

    if expect_parent_token_count is not None and int(expect_parent_token_count) != len(parent_ids):
        raise ContinuationRefused(
            "CONTINUATION_PARENT_STALE",
            f"the request expected the parent to hold {int(expect_parent_token_count)} tokens "
            f"but it holds {len(parent_ids)}; re-read the parent before continuing",
            expected=len(parent_ids), supplied=int(expect_parent_token_count),
            parent_reality_id=parent.reality_id)

    appended = list(adapter.encode(new_text)) if new_text else []

    if client_ids is not None:
        # The client's array is authoritative only if it *agrees* with the parent for the
        # length of the parent. Anything else is an attempt (deliberate or accidental) to
        # continue from a sequence this server never stored.
        _check_prefix(client_ids, parent_ids, parent)
        if new_text:
            expected = list(client_ids)
            tail = appended
            if expected[len(parent_ids):] != tail:
                raise ContinuationRefused(
                    "CONTINUATION_TEXT_IDS_DISAGREE",
                    "the request carried both ids and text, and the text tokenises to "
                    "different ids than the ones supplied after the parent's sequence",
                    parent_reality_id=parent.reality_id,
                    supplied_tail=list(expected[len(parent_ids):])[:32],
                    text_tail=tail[:32])
        prompt_ids = list(client_ids)
        _check_bounds(prompt_ids, context_window)
        source = "request_ids"
        exact = True
        appended_count = len(prompt_ids) - len(parent_ids)
    else:
        prompt_ids = parent_ids + appended
        _check_bounds(prompt_ids, context_window)
        source = "parent_history+appended_text" if appended else "parent_history"
        exact = True
        appended_count = len(appended)

    return Resolved(
        prompt_ids=prompt_ids,
        token_provenance=provenance_of(
            source=source, exact=exact, prompt_ids=prompt_ids,
            tokenizer_hash=tokenizer_hash, model_id=model_id,
            model_revision=model_revision,
            parent_reality_id=parent.reality_id,
            parent_token_count=len(parent_ids),
            appended_tokens=appended_count),
        parent=parent,
        appended_text_tokens=appended)


# -- checks ------------------------------------------------------------------- #
def _check_parent_identity(parent: Any, *, tokenizer_hash: str, model_id: str,
                           model_revision: str) -> None:
    """The parent's sequence is only meaningful under the tokenizer that produced it."""
    if parent.model.tokenizer_hash != tokenizer_hash:
        raise ContinuationRefused(
            "CONTINUATION_TOKENIZER_MISMATCH",
            f"parent {parent.reality_id} was tokenised with "
            f"{parent.model.tokenizer_hash}, this runtime has {tokenizer_hash}; its ids do not "
            f"mean the same thing here",
            parent_tokenizer_hash=parent.model.tokenizer_hash,
            runtime_tokenizer_hash=tokenizer_hash,
            parent_reality_id=parent.reality_id)
    if parent.model.id != model_id:
        raise ContinuationRefused(
            "CONTINUATION_MODEL_MISMATCH",
            f"parent {parent.reality_id} was produced by {parent.model.id!r}, this runtime "
            f"serves {model_id!r}",
            parent_model_id=parent.model.id, runtime_model_id=model_id,
            parent_reality_id=parent.reality_id)
    if parent.model.revision != model_revision:
        raise ContinuationRefused(
            "CONTINUATION_MODEL_MISMATCH",
            f"parent {parent.reality_id} was produced at revision "
            f"{parent.model.revision!r}, this runtime serves {model_revision!r}",
            parent_revision=parent.model.revision, runtime_revision=model_revision,
            parent_reality_id=parent.reality_id)


def _check_parent_usable(parent: Any) -> None:
    """Only a broken parent is unusable.

    A `paused` parent is the *normal* case: a guardrail stop leaves the trajectory paused
    with a valid token history, and continuing from exactly that point is what §5 case 12
    asks for. Refusing it because it is not `completed` would forbid the most common
    continuation in the product.
    """
    state = str(getattr(getattr(parent, "state", None), "value", ""))
    if state in ("failed", "rejected"):
        raise ContinuationRefused(
            "CONTINUATION_PARENT_UNUSABLE",
            f"parent {parent.reality_id} is {state}; there is no completed trajectory to "
            f"continue from",
            parent_reality_id=parent.reality_id, parent_state=state)


def _check_prefix(client_ids: list[int], parent_ids: list[int], parent: Any) -> None:
    """The supplied ids must *start with* the parent's exact sequence."""
    if len(client_ids) < len(parent_ids):
        raise ContinuationRefused(
            "CONTINUATION_TOKEN_SEQUENCE_MISMATCH",
            f"the request supplied {len(client_ids)} ids but the parent holds "
            f"{len(parent_ids)}; a continuation cannot be shorter than the sequence it "
            f"continues",
            parent_reality_id=parent.reality_id, supplied=len(client_ids),
            parent_tokens=len(parent_ids))
    # `strict=False` on purpose: the client may supply fewer ids than the parent stored
    # (a prefix check), and the length difference is meaningful, not an error.
    for index, (given, stored) in enumerate(zip(client_ids, parent_ids, strict=False)):
        if given != stored:
            raise ContinuationRefused(
                "CONTINUATION_TOKEN_SEQUENCE_MISMATCH",
                f"the supplied sequence diverges from parent {parent.reality_id} at token "
                f"{index}: {given} != {stored}",
                parent_reality_id=parent.reality_id, first_divergence=index,
                supplied_token=given, parent_token=stored)


def _check_bounds(ids: list[int], context_window: int | None) -> None:
    if context_window is not None and len(ids) > int(context_window):
        raise ContinuationRefused(
            "CONTINUATION_CONTEXT_TOO_LONG",
            f"the continuation asks for {len(ids)} positions; this model's context is "
            f"{int(context_window)}",
            tokens=len(ids), context_window=int(context_window))
    if any(not isinstance(i, int) or i < 0 for i in ids):
        raise ContinuationRefused(
            "CONTINUATION_INVALID_TOKEN",
            "token ids must be non-negative integers")
