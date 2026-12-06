"""The engine's checkpoint lifecycle: persist what ran, restore what can be proven.

Phase 0.9.2 found that `core/checkpoint/` was 580 tested lines the engine never called:
`Reality.checkpoint_id` was `null` on every served run, and a branch after a restart could
only recompute. This module is the connection. It is deliberately a separate module rather
than 150 more lines inside `engine.py`, because the failure modes here are about *identity*
(model, tokenizer, config, context) and they deserve their own testable surface.

## The two operations, and what makes each safe

**persist** — after a run, write the cache that the run ended with, under metadata that says
exactly what those bytes are:

    token_position      how many positions the cache covers (prompt + generated)
    context_digest      a digest of *those tokens*, not of the request's prompt
    config_fingerprint  the resolved config hash in force
    model / runtime     the identity of what produced them
    kv                  the measured shape, so a shape change is caught before decode

**restore** — before reuse, prove the bytes still mean what the parent says they mean. The
check is ordered: cheap metadata first, bytes last, and the tensor shapes after that. Any
disagreement raises. The engine turns that into an explicit `cache.reuse_declined` event
with the reason, never a silent recompute that the caller believes was free.

## Why `context_digest` is over `prompt + generated`

`CheckpointMeta.check_restore` compares the digest for equality. The digest therefore has
to be computed over exactly the token sequence the bytes cover. A cache produced by a run of
`prompt` + `generated` covers `prompt + generated`. Computing the digest over the prompt
alone — which is what the Reality field `prompt_ids_digest` holds — would make every restore
fail the moment a single token had been generated, which is every real branch.

The *request* being a prefix of the cached sequence is a separate, later decision: the
compiler's TRUNCATION status, and the engine's crop. Those operate on lengths, and the crop
is exact because a causal model's state at position i depends only on tokens 0..i.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any

from core.checkpoint.contract import (
    CacheDType,
    CheckpointKind,
    CheckpointMeta,
    KVShape,
    ModelCompat,
    RuntimeCompat,
)
from core.checkpoint.contract import (
    context_digest as digest_ids,
)
from core.reality.model import Reality

#: Which cache bytes this adapter prefers, most capable first.
_PREFERENCE = (CheckpointKind.KV_CACHE, CheckpointKind.HIDDEN)


class CheckpointError(Exception):
    """A checkpoint could not be persisted or restored. Carries why, never a bare None."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class Restored:
    """A cache that passed every check, plus the provenance to record it honestly."""

    handle: Any
    kind: CheckpointKind
    token_position: int
    size_bytes: int
    checkpoint_id: str


def cached_token_ids(reality: Reality) -> tuple[int, ...]:
    """The token sequence a Reality's cache covers: prompt then generated.

    This is the sequence `context_digest` is computed over, and the length the compiler
    compares a request against. It is not `prompt_ids`.
    """
    history = reality.token_history
    return tuple(history.prompt_ids) + tuple(history.generated_ids)


def digest_of_cached(reality: Reality) -> str:
    return digest_ids(cached_token_ids(reality))


def _cache_dtype(precision: str) -> CacheDType:
    try:
        return CacheDType(precision)
    except ValueError:
        return CacheDType.F32


def shape_of(adapter: Any, handle: Any) -> KVShape:
    """Measured shape of a live handle, via the adapter when it can measure one."""
    probe = getattr(adapter, "kv_shape", None)
    raw = probe(handle) if callable(probe) else {"layers": 0, "heads": 0, "head_dim": 0,
                                                 "seq_len": 0}
    precision = str(getattr(adapter, "dtype_name", "float32"))
    return KVShape(layers=int(raw.get("layers", 0)), heads=int(raw.get("heads", 0)),
                   head_dim=int(raw.get("head_dim", 0)),
                   seq_len=int(raw.get("seq_len", 0)), dtype=_cache_dtype(precision))


def new_checkpoint_id(reality: Reality) -> str:
    """Named after the *content*, not the run that produced it.

    Two runs of the same prompt under the same config produce byte-identical caches, and the
    artefact backend is content-addressed, so giving them one id is both honest and free:
    the store keeps one file. Including `reality_id` here made the id change on every run
    for identical bytes (found by `test_checkpoint_id_is_stable_for_the_same_content`),
    which would have grown the index without bound on a busy deployment.
    """
    seed = "|".join([
        digest_of_cached(reality),
        reality.config_hash,
        reality.model.id, reality.model.revision, reality.model.weight_hash,
        reality.model.tokenizer_hash, reality.model.precision,
    ])
    return "ckpt_" + hashlib.sha256(seed.encode()).hexdigest()[:24]


def meta_for(reality: Reality, adapter: Any, handle: Any, *, kind: CheckpointKind,
             model_identity: Any, runtime: Any, ttl_seconds: float | None) -> CheckpointMeta:
    """The metadata that describes this cache. Content digest is filled in by the store."""
    now = time.time()
    return CheckpointMeta(
        checkpoint_id=new_checkpoint_id(reality),
        reality_id=reality.reality_id,
        token_position=reality.token_history.total_len,
        config_fingerprint=reality.config_hash,
        context_digest=digest_of_cached(reality),
        content_digest="",  # filled by CheckpointStore.save
        model=ModelCompat(id=model_identity.id, revision=model_identity.revision,
                          weight_hash=model_identity.weight_hash,
                          tokenizer_hash=model_identity.tokenizer_hash,
                          precision=model_identity.precision),
        runtime=RuntimeCompat(adapter=runtime.adapter, version=runtime.version,
                              engine=runtime.engine or "", engine_version=runtime.engine_version or "",
                              device_class=("cuda" if str(runtime.cuda or "").startswith("cuda")
                                            else "cpu")),
        kv=shape_of(adapter, handle),
        kind=kind,
        created_at=now,
        expires_at=None if ttl_seconds is None else now + ttl_seconds,
        pinned=False,
    )


def persist(store: Any, reality: Reality, adapter: Any, handle: Any, *,
            model_identity: Any, runtime: Any, ttl_seconds: float | None) -> tuple[str, str]:
    """Write the run's final cache. Returns `(checkpoint_id, kind)`.

    Kinds are attempted in order of capability and the *first success* is recorded, so a
    runtime that cannot serialise a KV cache still gets whatever it can honestly store, and
    the metadata says which it was.
    """
    if handle is None:
        raise CheckpointError("no_cache_handle",
                              "the run produced no cache handle to persist")

    caps: Any = getattr(adapter, "capabilities", lambda: {})()
    supported = [CheckpointKind(k) for k in (caps.get("checkpoint_kinds") or [])]
    attempts = [k for k in _PREFERENCE if k in supported]
    if not attempts:
        raise CheckpointError(
            "no_supported_kind",
            f"adapter advertises checkpoint kinds {[k.value for k in supported]}; "
            f"nothing among {[k.value for k in _PREFERENCE]} can be written")

    problems: list[str] = []
    for kind in attempts:
        try:
            payload = adapter.save_checkpoint(
                handle, kind=kind.value, context_digest=digest_of_cached(reality))
            if kind is not CheckpointKind.METADATA_ONLY and not payload:
                raise CheckpointError("empty_payload", f"{kind.value} save produced no bytes")
            meta = meta_for(reality, adapter, handle, kind=kind,
                            model_identity=model_identity, runtime=runtime,
                            ttl_seconds=ttl_seconds)
            stored = store.save(meta, payload)
            return stored.checkpoint_id, kind.value
        except CheckpointError as exc:
            problems.append(f"{kind.value}: {exc.reason}: {exc.detail}")
        except Exception as exc:  # noqa: BLE001 - try the next kind, then report all
            problems.append(f"{kind.value}: {type(exc).__name__}: {exc}")

    raise CheckpointError("all_kinds_failed", "; ".join(problems))


def restore(store: Any, reality: Reality, adapter: Any, *, checkpoint_id: str | None,
            config_hash: str, model_identity: Any, runtime: Any) -> Restored:
    """Load a parent's checkpoint, refusing anything that does not match this request.

    Raises `CheckpointError`: the engine turns that into a named decline.
    """
    if checkpoint_id is None:
        raise CheckpointError(
            "no_checkpoint_id",
            "the parent Reality records no checkpoint, so its cache cannot be restored")
    if not store.has(checkpoint_id):
        raise CheckpointError("checkpoint_missing",
                             f"{checkpoint_id} is not in the checkpoint index")

    expected_ids = cached_token_ids(reality)
    try:
        artifact = store.load(
            checkpoint_id,
            model=ModelCompat(id=model_identity.id, revision=model_identity.revision,
                              weight_hash=model_identity.weight_hash,
                              tokenizer_hash=model_identity.tokenizer_hash,
                              precision=model_identity.precision),
            runtime=RuntimeCompat(adapter=runtime.adapter, version=runtime.version,
                                  engine=runtime.engine or "",
                                  engine_version=runtime.engine_version or "",
                                  device_class=("cuda" if str(runtime.cuda or "").startswith("cuda")
                                                else "cpu")),
            config_fingerprint=config_hash,
            context_digest=digest_ids(expected_ids),
            token_position=len(expected_ids),
            now=time.time(),
        )
    except Exception as exc:
        # Expiry is separated from incompatibility because the remedies differ: an expired
        # checkpoint was valid and is simply too old (renew the TTL or re-persist), while an
        # incompatible one will never become valid. Collapsing them cost a debugging round
        # in Phase 1.0, where the TTL test failed with "incompatible" in the reason.
        from core.errors import CheckpointExpired

        reason = ("checkpoint_expired" if isinstance(exc, CheckpointExpired)
                  else "checkpoint_incompatible")
        raise CheckpointError(reason, f"{type(exc).__name__}: {exc}") from exc

    try:
        handle = adapter.load_checkpoint(
            artifact.payload, kind=artifact.meta.kind.value,
            expect_position=artifact.meta.token_position,
            expect_config_hash=artifact.meta.config_fingerprint,
            expect_context_digest=artifact.meta.context_digest)
        # Three independent statements now agree before a byte reaches the runtime: the
        # store index (`check_restore` against the parent's *covered* tokens), the payload
        # header written at save time, and the position the tensors actually hold.
    except Exception as exc:
        raise CheckpointError("checkpoint_unreadable",
                             f"{type(exc).__name__}: {exc}") from exc

    return Restored(handle=handle, kind=artifact.meta.kind,
                    token_position=artifact.meta.token_position,
                    size_bytes=artifact.meta.size_bytes, checkpoint_id=checkpoint_id)
