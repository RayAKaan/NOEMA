"""Checkpoint artefact contract.

A checkpoint is the only thing that lets NOEMA continue a branch without re-running prefill.
Getting its *contract* right is more important than getting its storage fast, because a
checkpoint that restores into the wrong context produces exactly the silent error the
compiler exists to prevent — at a layer below where the compiler can see it.

## The separation

    CheckpointMeta      metadata only: identity, ownership, digests, compatibility, limits.
                        Lives in the Reality store. Small, versioned, always readable.
    CheckpointArtifact  the bytes. Lives in an artefact store keyed by content digest.
                        Never loaded unless the metadata check passes.

Nothing here imports torch. The runtime supplies bytes; this module decides whether those
bytes may be used.

## What is recorded, and why each field exists

| field | why it is not optional |
|---|---|
| `checkpoint_id` | stable handle; two ids may share content (see `content_digest`) |
| `reality_id` | ownership: which Reality produced these bytes |
| `token_position` | how much prefix is covered; restore is valid only up to here |
| `config_fingerprint` | the resolved masks in force when the bytes were written |
| `content_digest` | what the bytes actually are; verified on load |
| `model_*` | weights + tokenizer identity: a different artefact is a different cache |
| `runtime_*` | kernels/precision affect values; a foreign runtime is not exact |
| `kv_*` digests | seq length, head count, head dim, dtype — a shape guard |
| `expires_at` / `pinned` | retention: bounded by default, pinnable by the owner |

## Failure behaviour

Every failure is a typed exception carrying the reason, never a `None` and never a silent
fallback to recomputation. The caller (the compiler/engine) decides what to do next; the
artefact store does not get to make that decision quietly.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from core.errors import CheckpointExpired, CheckpointIncompatible, NoemaError


class CacheDType(str, Enum):
    """KV cache element types. Recorded because a cache written in one dtype is not the
    same values as one written in another, even for identical logits."""

    F32 = "float32"
    F16 = "float16"
    BF16 = "bfloat16"
    I8 = "int8"
    Q4 = "q4"


class CheckpointState(str, Enum):
    PENDING = "pending"        # being written
    READY = "ready"            # complete and verified
    CORRUPT = "corrupt"        # digest mismatch on read
    EXPIRED = "expired"
    DELETED = "deleted"


class CheckpointKind(str, Enum):
    KV_CACHE = "kv_cache"        # the real thing: per-layer key/value tensors
    HIDDEN = "hidden"            # residual states only (no keys/values)
    METADATA_ONLY = "metadata_only"   # a placeholder a runtime may upgrade later


@dataclass(frozen=True)
class ModelCompat:
    id: str
    revision: str
    weight_hash: str
    tokenizer_hash: str
    precision: str

    def key(self) -> tuple[str, ...]:
        return (self.id, self.revision, self.weight_hash, self.tokenizer_hash, self.precision)


@dataclass(frozen=True)
class RuntimeCompat:
    adapter: str
    version: str
    engine: str
    engine_version: str
    device_class: str

    def key(self) -> tuple[str, ...]:
        return (self.adapter, self.version, self.engine, self.engine_version, self.device_class)


@dataclass(frozen=True)
class KVShape:
    """Shape guard. A cache with the wrong head count or dtype must never be loaded."""

    layers: int
    heads: int
    head_dim: int
    seq_len: int
    dtype: CacheDType

    def digest(self) -> str:
        text = f"{self.layers}:{self.heads}:{self.head_dim}:{self.seq_len}:{self.dtype.value}"
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


@dataclass(frozen=True)
class CheckpointMeta:
    """Metadata for one checkpoint. Serialisable, versioned, and safe to read without loading
    any tensor bytes."""

    checkpoint_id: str
    reality_id: str
    token_position: int
    config_fingerprint: str
    context_digest: str
    content_digest: str
    model: ModelCompat
    runtime: RuntimeCompat
    kv: KVShape
    kind: CheckpointKind = CheckpointKind.KV_CACHE
    size_bytes: int = 0
    created_at: float = 0.0
    expires_at: float | None = None
    pinned: bool = False
    state: CheckpointState = CheckpointState.READY
    schema_version: str = "1.0"

    # -- identity ---------------------------------------------------------- #
    def identity_digest(self) -> str:
        """Digest of everything that determines *what these bytes mean*.

        Two checkpoints with equal identity digests are interchangeable. `checkpoint_id`
        is deliberately excluded: re-saving the same cache under a new id must not look
        like a different artefact.
        """
        payload = {
            "token_position": self.token_position,
            "config_fingerprint": self.config_fingerprint,
            "context_digest": self.context_digest,
            "content_digest": self.content_digest,
            "model": self.model.key(),
            "runtime": self.runtime.key(),
            "kv": self.kv.digest(),
            "kind": self.kind.value,
            "schema_version": self.schema_version,
        }
        text = "|".join(str(v) for _, v in sorted(payload.items()))
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()

    # -- retention --------------------------------------------------------- #
    def is_expired(self, now: float) -> bool:
        return False if self.expires_at is None else now > self.expires_at

    def retention_reason(self, now: float) -> str:
        if self.pinned:
            return "pinned"
        if self.expires_at is None:
            return "no_expiry_set"
        return "expired" if now > self.expires_at else "within_ttl"

    # -- compatibility ----------------------------------------------------- #
    def check_restore(
        self,
        *,
        model: ModelCompat,
        runtime: RuntimeCompat,
        config_fingerprint: str,
        context_digest: str,
        token_position: int,
        kv: KVShape | None = None,
        now: float = 0.0,
        require_exact_runtime: bool = True,
    ) -> None:
        """Raise if these bytes may not be used for this request.

        Ordered from "meaningless" to "merely imprecise", so the most serious reason is the
        one reported.
        """
        if self.state is CheckpointState.CORRUPT:
            raise CheckpointIncompatible("checkpoint failed digest verification",
                                         checkpoint_id=self.checkpoint_id)
        if self.state in (CheckpointState.DELETED, CheckpointState.EXPIRED):
            raise CheckpointExpired(f"checkpoint is {self.state.value}",
                                    checkpoint_id=self.checkpoint_id)
        if self.state is CheckpointState.PENDING:
            raise CheckpointIncompatible("checkpoint is still being written",
                                         checkpoint_id=self.checkpoint_id)
        if self.is_expired(now):
            raise CheckpointExpired("checkpoint TTL elapsed",
                                    checkpoint_id=self.checkpoint_id,
                                    expires_at=self.expires_at)
        if self.kind is CheckpointKind.METADATA_ONLY:
            raise CheckpointIncompatible(
                "metadata-only checkpoint carries no cache bytes",
                checkpoint_id=self.checkpoint_id)

        if self.model.key() != model.key():
            raise CheckpointIncompatible(
                "model or tokenizer identity differs: token indices are not comparable",
                checkpoint_id=self.checkpoint_id,
                recorded=self.model.key(), requested=model.key())

        if self.config_fingerprint != config_fingerprint:
            raise CheckpointIncompatible(
                "config fingerprint differs: the cache was produced under other masks",
                checkpoint_id=self.checkpoint_id)

        if self.context_digest != context_digest:
            raise CheckpointIncompatible(
                "context digest differs: the cache covers a different prompt",
                checkpoint_id=self.checkpoint_id)

        if token_position > self.token_position:
            raise CheckpointIncompatible(
                f"requested position {token_position} exceeds the cached "
                f"{self.token_position}", checkpoint_id=self.checkpoint_id)

        if kv is not None and kv.digest() != self.kv.digest():
            raise CheckpointIncompatible(
                "KV shape or dtype differs", checkpoint_id=self.checkpoint_id,
                recorded=self.kv.digest(), requested=kv.digest())

        if require_exact_runtime and self.runtime.key() != runtime.key():
            raise CheckpointIncompatible(
                "runtime differs: values are not guaranteed identical across kernels",
                checkpoint_id=self.checkpoint_id,
                recorded=self.runtime.key(), requested=runtime.key())

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "checkpoint_id": self.checkpoint_id,
            "reality_id": self.reality_id,
            "kind": self.kind.value,
            "state": self.state.value,
            "token_position": self.token_position,
            "config_fingerprint": self.config_fingerprint,
            "context_digest": self.context_digest,
            "content_digest": self.content_digest,
            "identity_digest": self.identity_digest(),
            "model": {
                "id": self.model.id, "revision": self.model.revision,
                "weight_hash": self.model.weight_hash,
                "tokenizer_hash": self.model.tokenizer_hash,
                "precision": self.model.precision,
            },
            "runtime": {
                "adapter": self.runtime.adapter, "version": self.runtime.version,
                "engine": self.runtime.engine,
                "engine_version": self.runtime.engine_version,
                "device_class": self.runtime.device_class,
            },
            "kv": {
                "layers": self.kv.layers, "heads": self.kv.heads,
                "head_dim": self.kv.head_dim, "seq_len": self.kv.seq_len,
                "dtype": self.kv.dtype.value, "digest": self.kv.digest(),
            },
            "size_bytes": self.size_bytes,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "pinned": self.pinned,
            "retention": self.retention_reason(self.created_at),
        }


# --------------------------------------------------------------------------- #
# The artefact store interface
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class CheckpointArtifact:
    """The bytes plus the metadata that describes them. Both travel together."""

    meta: CheckpointMeta
    payload: bytes

    def verify(self) -> None:
        actual = "sha256:" + hashlib.sha256(self.payload).hexdigest()[:32]
        if actual != self.meta.content_digest:
            raise CheckpointIncompatible(
                "artefact content digest does not match its metadata",
                expected=self.meta.content_digest, actual=actual)


class ArtifactBackend(Protocol):
    """Storage for checkpoint bytes. Deliberately dumb: put/get/delete by id.

    Implementations may be in-memory (tests), on disk, or object storage. The contract does
    not care, which is what keeps the decision logic testable on CPU.
    """

    def put(self, checkpoint_id: str, payload: bytes) -> None: ...
    def get(self, checkpoint_id: str) -> bytes: ...
    def delete(self, checkpoint_id: str) -> None: ...
    def exists(self, checkpoint_id: str) -> bool: ...


@runtime_checkable
class CheckpointStore(Protocol):
    """Metadata + bytes. The engine talks only to this."""

    def save(self, meta: CheckpointMeta, payload: bytes) -> CheckpointMeta: ...
    def load(self, checkpoint_id: str, **expectations: Any) -> CheckpointArtifact: ...
    def metadata(self, checkpoint_id: str) -> CheckpointMeta: ...
    def expire(self, now: float) -> list[str]: ...


class IncompatibleCheckpoint(NoemaError):
    code = "CHECKPOINT_INCOMPATIBLE_DETAILED"


def content_digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()[:32]


def context_digest(prompt_ids: tuple[int, ...] | list[int]) -> str:
    text = ",".join(str(int(i)) for i in prompt_ids)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]
