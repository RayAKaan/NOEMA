"""Context compatibility (R-04).

A plan is a claim about a *prefix*. The compiler already compares interventions position by
position, but until Phase 0.85 it never checked that the requested token sequence was the
same sequence the cache was built from. Pairing a new prompt with an old parent therefore
produced a plan that described only the intervention diff — and a Reality whose recorded
lineage was false.

This module makes the check explicit, mandatory, and precise:

    identical prompt        -> context is compatible
    prompt is an extension  -> compatible up to the shared prefix; dirty from there
    prefix diverges at k    -> incompatible beyond k; recompute from k
    wholly different prompt -> not a branch at all; refuse
    different tokenizer     -> refuse (different token space: indices are not comparable)
    different conversation  -> refuse (the lineage claim would be false)

The comparison is done on token ids, never on text. Two different strings can share a
token prefix and vice versa; only ids are meaningful to a KV cache.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum


class ContextStatus(str, Enum):
    """Outcome of comparing a requested context against a cached one."""

    IDENTICAL = "identical"
    EXTENSION = "extension"          # requested prompt extends the cached prompt
    TRUNCATION = "truncation"        # requested prompt is a prefix of the cached sequence
    DIVERGES = "diverges"            # shared prefix, then different tokens
    UNRELATED = "unrelated"          # nothing shared: not a branch
    TOKENIZER_CHANGED = "tokenizer_changed"
    CONVERSATION_CHANGED = "conversation_changed"
    UNVERIFIED = "unverified"        # a digest exists but the ids to compare were not supplied


@dataclass(frozen=True)
class ContextIdentity:
    """Everything needed to decide whether a cached prefix belongs to this request.

    `prompt_ids` is optional: a Reality loaded from a store may carry only the digest. When
    the ids are present the comparison is exact and can report where divergence starts. When
    they are absent and the digests disagree we must refuse rather than guess — an
    unverifiable reuse is exactly the class of defect this phase exists to remove.
    """

    prompt_ids: tuple[int, ...] = ()
    prompt_ids_digest: str = ""
    tokenizer_hash: str = ""
    conversation_id: str = ""
    position_ids_digest: str = ""
    attention_mask_digest: str = ""

    def __post_init__(self) -> None:
        if self.prompt_ids and not self.prompt_ids_digest:
            object.__setattr__(self, "prompt_ids_digest", digest_ids(self.prompt_ids))

    @classmethod
    def of(
        cls,
        prompt_ids: tuple[int, ...] | list[int],
        *,
        tokenizer_hash: str = "",
        conversation_id: str = "",
        position_ids_digest: str = "",
        attention_mask_digest: str = "",
    ) -> ContextIdentity:
        ids = tuple(int(i) for i in prompt_ids)
        return cls(
            prompt_ids=ids,
            prompt_ids_digest=digest_ids(ids),
            tokenizer_hash=tokenizer_hash,
            conversation_id=conversation_id,
            position_ids_digest=position_ids_digest,
            attention_mask_digest=attention_mask_digest,
        )

    @property
    def has_digest(self) -> bool:
        return bool(self.prompt_ids_digest)


@dataclass(frozen=True)
class ContextVerdict:
    """The result of a comparison, with the recompute point when there is one."""

    status: ContextStatus
    shared_prefix: int = 0
    recompute_from: int | None = None
    detail: str = ""

    @property
    def compatible(self) -> bool:
        return self.status in (ContextStatus.IDENTICAL, ContextStatus.EXTENSION,
                               ContextStatus.TRUNCATION)

    @property
    def refuse(self) -> bool:
        """True when the request is not a branch of the parent at all."""
        return self.status in (
            ContextStatus.UNRELATED,
            ContextStatus.TOKENIZER_CHANGED,
            ContextStatus.CONVERSATION_CHANGED,
            ContextStatus.UNVERIFIED,
        )


def digest_ids(ids: tuple[int, ...] | list[int]) -> str:
    text = ",".join(str(int(i)) for i in ids)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def common_prefix(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    """Length of the longest common prefix. Pure, total, no allocation beyond the walk."""
    limit = min(len(a), len(b))
    index = 0
    while index < limit and a[index] == b[index]:
        index += 1
    return index


def compare(
    cached: ContextIdentity | None,
    requested: ContextIdentity | None,
) -> ContextVerdict:
    """Decide whether `requested` may build on `cached`. Never guesses.

    Ordering matters: tokenizer first (a different token space makes index comparison
    meaningless), then conversation (a cross-conversation branch is a false lineage claim),
    then the token comparison itself.
    """
    if cached is None:
        return ContextVerdict(ContextStatus.UNVERIFIED, detail="no cached context to compare")

    if requested is None:
        # A parent exists, so a context check is mandatory. Absence of evidence is not
        # permission: refuse rather than reuse something unverified.
        return ContextVerdict(
            ContextStatus.UNVERIFIED,
            detail="a parent reality requires an explicit context identity")

    if (cached.tokenizer_hash and requested.tokenizer_hash
            and cached.tokenizer_hash != requested.tokenizer_hash):
        return ContextVerdict(
            ContextStatus.TOKENIZER_CHANGED,
            detail=(f"tokenizer {requested.tokenizer_hash} != cached "
                    f"{cached.tokenizer_hash}: token indices are not comparable"))

    if (cached.conversation_id and requested.conversation_id
            and cached.conversation_id != requested.conversation_id):
        return ContextVerdict(
            ContextStatus.CONVERSATION_CHANGED,
            detail=(f"conversation {requested.conversation_id} != cached "
                    f"{cached.conversation_id}: this would not be the parent's branch"))

    # Position ids and the attention mask are *whole-sequence* digests, so they necessarily
    # differ whenever a prompt merely grows. Comparing them before the token sequences made
    # every legitimate continuation look like a divergence: measured, "the ocean city" ->
    # "the ocean city and the bells" returned DIVERGES from 0 instead of EXTENSION from 14,
    # so the product could never reuse a prefix and "continue" always paid a full prefill.
    # With token ids present, those two are the ground truth; the digests are only
    # informative when the tokens are identical and some other input changed (padding, an
    # explicit position offset). Without ids, the conservative digest check stands.
    both_have_ids = bool(cached.prompt_ids and requested.prompt_ids)
    digest_only_check = not both_have_ids

    if digest_only_check and (cached.position_ids_digest and requested.position_ids_digest
                              and cached.position_ids_digest != requested.position_ids_digest):
        return ContextVerdict(
            ContextStatus.DIVERGES,
            shared_prefix=0,
            recompute_from=0,
            detail="position ids differ: the cached positions are not these positions")

    if digest_only_check and (cached.attention_mask_digest and requested.attention_mask_digest
                              and cached.attention_mask_digest != requested.attention_mask_digest):
        return ContextVerdict(
            ContextStatus.DIVERGES,
            shared_prefix=0,
            recompute_from=0,
            detail="attention mask differs: the cache was computed over different visible text")

    # -- token level ------------------------------------------------------- #
    if both_have_ids:
        shared = common_prefix(cached.prompt_ids, requested.prompt_ids)
        if shared == len(requested.prompt_ids) == len(cached.prompt_ids):
            # Same tokens: now a differing position/mask digest *is* a real change, because
            # sequence length cannot explain it.
            if (cached.position_ids_digest and requested.position_ids_digest
                    and cached.position_ids_digest != requested.position_ids_digest):
                return ContextVerdict(
                    ContextStatus.DIVERGES, shared_prefix=0, recompute_from=0,
                    detail="position ids differ at identical tokens: these are not the "
                           "cached positions")
            if (cached.attention_mask_digest and requested.attention_mask_digest
                    and cached.attention_mask_digest != requested.attention_mask_digest):
                return ContextVerdict(
                    ContextStatus.DIVERGES, shared_prefix=0, recompute_from=0,
                    detail="attention mask differs at identical tokens: the cache was "
                           "computed over different visible text")
            return ContextVerdict(ContextStatus.IDENTICAL, shared_prefix=shared)
        if shared == len(cached.prompt_ids) and len(requested.prompt_ids) > shared:
            return ContextVerdict(
                ContextStatus.EXTENSION,
                shared_prefix=shared,
                recompute_from=shared,
                detail="the prompt extends the cached one; cached tokens remain valid")
        if shared == len(requested.prompt_ids) < len(cached.prompt_ids):
            # The cache holds *more* than this request asks about: the cached sequence is
            # `prompt + generated`, and the caller sent only the prompt (a fork from an
            # earlier point, or a re-run of the same prompt). Every position the request
            # covers is cached state for exactly those tokens, so the cache may be cropped
            # and continued. Reporting DIVERGES here made the product decline to reuse in
            # the commonest branch the UI produces, and a caller that ignored the verdict
            # and reused anyway decoded from the wrong position (traced on GPT-2: child
            # tokens began [262, 4141, ...] instead of [262, 3139, ...]).
            return ContextVerdict(
                ContextStatus.TRUNCATION,
                shared_prefix=shared,
                recompute_from=shared,
                detail=("the cache covers more tokens than this prompt; the cached prefix "
                        "is still valid and will be cropped"))
        if shared == 0:
            return ContextVerdict(
                ContextStatus.UNRELATED,
                shared_prefix=0,
                detail="the prompts share no tokens: this is not a branch of the parent")
        return ContextVerdict(
            ContextStatus.DIVERGES,
            shared_prefix=shared,
            recompute_from=shared,
            detail=f"the prompts agree on the first {shared} tokens, then diverge")

    # -- digest only ------------------------------------------------------- #
    if cached.prompt_ids_digest and requested.prompt_ids_digest:
        if cached.prompt_ids_digest == requested.prompt_ids_digest:
            return ContextVerdict(
                ContextStatus.IDENTICAL,
                detail="prompt digests match (token ids unavailable for a prefix scan)")
        return ContextVerdict(
            ContextStatus.UNVERIFIED,
            detail=("prompt digests differ and token ids are unavailable, so no safe "
                    "recompute point can be computed"))

    if not cached.has_digest:
        return ContextVerdict(
            ContextStatus.UNVERIFIED,
            detail="the cached reality recorded no prompt identity")

    return ContextVerdict(
        ContextStatus.UNVERIFIED,
        detail="the request supplied no prompt identity to compare")
