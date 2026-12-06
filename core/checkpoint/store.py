"""Checkpoint store: metadata index + pluggable byte backend.

Two implementations ship in Phase 0.85:

* `InMemoryArtifactBackend` — deterministic, used by the fake adapter and CI.
* `FileArtifactBackend` — content-addressed files on disk, fsync'd, for the durable path.

What this module deliberately does **not** claim: that a GPU runtime can produce or restore a
real KV cache. It provides the contract and the machinery; the `hf_hooks` adapter in Phase 0.85
implements `CheckpointKind.HIDDEN` and `METADATA_ONLY` and explicitly refuses `KV_CACHE`
until a real runtime proves restore fidelity. `capabilities()` reports exactly that.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from core.checkpoint.contract import (
    CheckpointArtifact,
    CheckpointKind,
    CheckpointMeta,
    CheckpointState,
    content_digest,
)
from core.errors import CheckpointIncompatible


class InMemoryArtifactBackend:
    def __init__(self) -> None:
        self._bytes: dict[str, bytes] = {}

    def put(self, checkpoint_id: str, payload: bytes) -> None:
        self._bytes[checkpoint_id] = payload

    def get(self, checkpoint_id: str) -> bytes:
        if checkpoint_id not in self._bytes:
            raise CheckpointIncompatible(f"no artefact {checkpoint_id} in backend")
        return self._bytes[checkpoint_id]

    def delete(self, checkpoint_id: str) -> None:
        self._bytes.pop(checkpoint_id, None)

    def exists(self, checkpoint_id: str) -> bool:
        return checkpoint_id in self._bytes

    def __len__(self) -> int:
        return len(self._bytes)


class FileArtifactBackend:
    """Content-addressed on disk: `<root>/<content_digest[:2]>/<content_digest>.bin`.

    Content addressing means saving the same cache twice costs one copy, and a corrupted file
    is detected on read rather than silently restored.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        # checkpoint_id -> content digest. Persisted, because a reopened store that cannot
        # map ids to files silently loses every checkpoint (found by test).
        self._index_path = self.root / "backend-index.json"
        self._index: dict[str, str] = {}
        if self._index_path.exists():
            self._index = json.loads(self._index_path.read_text(encoding='utf-8'))

    def _flush(self) -> None:
        fd, tmp = tempfile.mkstemp(dir=str(self.root), suffix=".tmp")
        with os.fdopen(fd, "w") as handle:
            json.dump(self._index, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self._index_path)

    def _path(self, digest: str) -> Path:
        clean = digest.split(":", 1)[-1]
        return self.root / clean[:2] / f"{clean}.bin"

    def put(self, checkpoint_id: str, payload: bytes) -> None:
        digest = content_digest(payload)
        target = self._path(digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, target)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
        self._index[checkpoint_id] = digest
        self._flush()

    def get(self, checkpoint_id: str) -> bytes:
        digest = self._index.get(checkpoint_id)
        if digest is None:
            raise CheckpointIncompatible(f"no artefact {checkpoint_id} in backend")
        path = self._path(digest)
        if not path.exists():
            raise CheckpointIncompatible(f"artefact file vanished for {checkpoint_id}")
        return path.read_bytes()

    def delete(self, checkpoint_id: str) -> None:
        digest = self._index.pop(checkpoint_id, None)
        if digest is None:
            return
        # Content-addressed: only remove the file if no live id refers to it.
        if digest not in self._index.values():
            self._path(digest).unlink(missing_ok=True)
        self._flush()

    def exists(self, checkpoint_id: str) -> bool:
        return checkpoint_id in self._index


class CheckpointStore:
    """Metadata in a JSON index; bytes in a backend. Never returns unverified bytes."""

    def __init__(self, root: str | Path, backend: Any | None = None) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._index_path = self.root / "checkpoints.json"
        self._meta: dict[str, CheckpointMeta] = {}
        self.backend = backend if backend is not None else FileArtifactBackend(
            self.root / "artifacts")
        self._load_index()

    # -- index persistence ------------------------------------------------- #
    def _load_index(self) -> None:
        if not self._index_path.exists():
            return
        raw = json.loads(self._index_path.read_text(encoding='utf-8'))
        for payload in raw.get("checkpoints", []):
            meta = _meta_from_dict(payload)
            self._meta[meta.checkpoint_id] = meta

    def _flush_index(self) -> None:
        payload = {"schema_version": "1.0",
                   "checkpoints": [m.as_dict() for m in self._meta.values()]}
        fd, tmp = tempfile.mkstemp(dir=str(self.root), suffix=".tmp")
        with os.fdopen(fd, "w") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self._index_path)

    # -- write -------------------------------------------------------------- #
    def save(self, meta: CheckpointMeta, payload: bytes) -> CheckpointMeta:
        actual = content_digest(payload)
        if meta.content_digest and actual != meta.content_digest:
            raise CheckpointIncompatible(
                "payload does not match the declared content digest",
                declared=meta.content_digest, actual=actual)
        stored = CheckpointMeta(**{**meta.__dict__, "content_digest": actual,
                                   "size_bytes": len(payload),
                                   "state": CheckpointState.READY})
        self.backend.put(stored.checkpoint_id, payload)
        self._meta[stored.checkpoint_id] = stored
        self._flush_index()
        return stored

    # -- read --------------------------------------------------------------- #
    def metadata(self, checkpoint_id: str) -> CheckpointMeta:
        if checkpoint_id not in self._meta:
            raise CheckpointIncompatible(f"unknown checkpoint {checkpoint_id}")
        return self._meta[checkpoint_id]

    def has(self, checkpoint_id: str | None) -> bool:
        """Whether the index knows this id. Used before a restore, so a dangling id in a
        Reality is reported as `checkpoint_missing` rather than as an incompatible one."""
        return checkpoint_id is not None and checkpoint_id in self._meta

    def load(self, checkpoint_id: str, **expectations: Any) -> CheckpointArtifact:
        """Verify compatibility *before* touching bytes, then verify the bytes themselves."""
        meta = self.metadata(checkpoint_id)
        now = float(expectations.pop("now", time.time()))
        meta.check_restore(now=now, **expectations)
        payload = self.backend.get(checkpoint_id)
        artifact = CheckpointArtifact(meta=meta, payload=payload)
        try:
            artifact.verify()
        except CheckpointIncompatible:
            self._meta[checkpoint_id] = CheckpointMeta(
                **{**meta.__dict__, "state": CheckpointState.CORRUPT})
            self._flush_index()
            raise
        return artifact

    # -- retention ---------------------------------------------------------- #
    def expire(self, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now
        removed: list[str] = []
        for cid, meta in list(self._meta.items()):
            if meta.pinned:
                continue
            if meta.is_expired(now):
                self.backend.delete(cid)
                self._meta[cid] = CheckpointMeta(**{**meta.__dict__,
                                                    "state": CheckpointState.EXPIRED})
                removed.append(cid)
        if removed:
            self._flush_index()
        return removed

    def pin(self, checkpoint_id: str, pinned: bool = True) -> CheckpointMeta:
        meta = self.metadata(checkpoint_id)
        updated = CheckpointMeta(**{**meta.__dict__, "pinned": pinned,
                                    "expires_at": None if pinned else meta.expires_at})
        self._meta[checkpoint_id] = updated
        self._flush_index()
        return updated

    def count(self, *, ready_only: bool = True) -> int:
        if not ready_only:
            return len(self._meta)
        return sum(1 for m in self._meta.values() if m.state is CheckpointState.READY)

    def total_bytes(self) -> int:
        return sum(m.size_bytes for m in self._meta.values()
                   if m.state is CheckpointState.READY)


# --------------------------------------------------------------------------- #
def _meta_from_dict(payload: dict[str, Any]) -> CheckpointMeta:
    from core.checkpoint.contract import CacheDType, KVShape, ModelCompat, RuntimeCompat

    return CheckpointMeta(
        checkpoint_id=payload["checkpoint_id"],
        reality_id=payload["reality_id"],
        token_position=int(payload["token_position"]),
        config_fingerprint=payload["config_fingerprint"],
        context_digest=payload["context_digest"],
        content_digest=payload["content_digest"],
        model=ModelCompat(
            id=payload["model"]["id"], revision=payload["model"]["revision"],
            weight_hash=payload["model"]["weight_hash"],
            tokenizer_hash=payload["model"]["tokenizer_hash"],
            precision=payload["model"]["precision"]),
        runtime=RuntimeCompat(
            adapter=payload["runtime"]["adapter"], version=payload["runtime"]["version"],
            engine=payload["runtime"]["engine"],
            engine_version=payload["runtime"]["engine_version"],
            device_class=payload["runtime"]["device_class"]),
        kv=KVShape(
            layers=int(payload["kv"]["layers"]), heads=int(payload["kv"]["heads"]),
            head_dim=int(payload["kv"]["head_dim"]), seq_len=int(payload["kv"]["seq_len"]),
            dtype=CacheDType(payload["kv"]["dtype"])),
        kind=CheckpointKind(payload["kind"]),
        size_bytes=int(payload.get("size_bytes", 0)),
        created_at=float(payload.get("created_at", 0.0)),
        expires_at=payload.get("expires_at"),
        pinned=bool(payload.get("pinned", False)),
        state=CheckpointState(payload.get("state", "ready")),
        schema_version=payload.get("schema_version", "1.0"),
    )
