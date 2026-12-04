"""Checkpoint artefact contract and store.

The point of these tests is not that bytes round-trip. It is that **incompatible bytes are
refused with a specific reason**, because a checkpoint restored into the wrong context is the
same silent error the compiler prevents, one layer lower where the compiler cannot see it.
"""
from __future__ import annotations

import pytest

from core.checkpoint.contract import (
    CacheDType,
    CheckpointArtifact,
    CheckpointKind,
    CheckpointMeta,
    CheckpointState,
    KVShape,
    ModelCompat,
    RuntimeCompat,
    content_digest,
    context_digest,
)
from core.checkpoint.store import (
    CheckpointStore,
    FileArtifactBackend,
    InMemoryArtifactBackend,
)
from core.errors import CheckpointExpired, CheckpointIncompatible

MODEL = ModelCompat(id="gpt2", revision="main", weight_hash="w:abc",
                    tokenizer_hash="t:abc", precision="float32")
OTHER_MODEL = ModelCompat(id="gpt2", revision="main", weight_hash="w:DIFFERENT",
                          tokenizer_hash="t:abc", precision="float32")
RUNTIME = RuntimeCompat(adapter="hf_hooks", version="0.1.0", engine="transformers",
                        engine_version="5.23.0", device_class="cpu")
GPU_RUNTIME = RuntimeCompat(adapter="hf_hooks", version="0.1.0", engine="transformers",
                            engine_version="5.23.0", device_class="cuda")
KV = KVShape(layers=12, heads=12, head_dim=64, seq_len=31, dtype=CacheDType.F32)
PROMPT = (11, 22, 33, 44, 55)


def meta(**overrides) -> CheckpointMeta:
    base = dict(
        checkpoint_id="ck_1",
        reality_id="r_1",
        token_position=31,
        config_fingerprint="sha256:cfg1",
        context_digest=context_digest(PROMPT),
        content_digest="",
        model=MODEL,
        runtime=RUNTIME,
        kv=KV,
        created_at=1000.0,
        expires_at=2000.0,
    )
    base.update(overrides)
    return CheckpointMeta(**base)


def expectations(**overrides):
    base = dict(model=MODEL, runtime=RUNTIME, config_fingerprint="sha256:cfg1",
                context_digest=context_digest(PROMPT), token_position=31, now=1500.0)
    base.update(overrides)
    return base


# ============================================================ happy path
def test_metadata_round_trips_through_dict():
    m = meta(content_digest="sha256:deadbeef")
    payload = m.as_dict()
    assert payload["identity_digest"] == m.identity_digest()
    assert payload["retention"] in ("within_ttl", "pinned")


def test_identity_excludes_the_checkpoint_id():
    """Re-saving the same cache under a new id must not look like new content."""
    a = meta(checkpoint_id="ck_1", content_digest="sha256:same")
    b = meta(checkpoint_id="ck_2", content_digest="sha256:same")
    assert a.identity_digest() == b.identity_digest()


def test_identity_changes_with_every_material_field():
    base = meta(content_digest="sha256:x").identity_digest()
    variants = [
        meta(content_digest="sha256:y"),
        meta(model=OTHER_MODEL, content_digest="sha256:x"),
        meta(runtime=GPU_RUNTIME, content_digest="sha256:x"),
        meta(token_position=30, content_digest="sha256:x"),
        meta(config_fingerprint="sha256:cfg2", content_digest="sha256:x"),
        meta(context_digest=context_digest((9, 9)), content_digest="sha256:x"),
        meta(kv=KVShape(layers=12, heads=12, head_dim=64, seq_len=31,
                        dtype=CacheDType.BF16), content_digest="sha256:x"),
    ]
    for variant in variants:
        assert variant.identity_digest() != base


def test_restore_check_accepts_a_matching_request():
    meta(content_digest="sha256:x").check_restore(**expectations())


def test_restore_allows_a_shorter_requested_position():
    """Restoring fewer tokens than the cache holds is valid: use a prefix of it."""
    meta(content_digest="sha256:x").check_restore(**expectations(token_position=10))


# ============================================================ each refusal, with its reason
def test_model_change_is_refused():
    with pytest.raises(CheckpointIncompatible, match="model or tokenizer"):
        meta(content_digest="sha256:x").check_restore(**expectations(model=OTHER_MODEL))


def test_config_fingerprint_change_is_refused():
    with pytest.raises(CheckpointIncompatible, match="config fingerprint"):
        meta(content_digest="sha256:x").check_restore(
            **expectations(config_fingerprint="sha256:other"))


def test_context_change_is_refused():
    with pytest.raises(CheckpointIncompatible, match="different prompt"):
        meta(content_digest="sha256:x").check_restore(
            **expectations(context_digest=context_digest((1, 2, 3))))


def test_position_beyond_the_cache_is_refused():
    with pytest.raises(CheckpointIncompatible, match="exceeds the cached"):
        meta(content_digest="sha256:x").check_restore(**expectations(token_position=99))


def test_kv_shape_change_is_refused():
    wrong = KVShape(layers=12, heads=12, head_dim=64, seq_len=31, dtype=CacheDType.F16)
    with pytest.raises(CheckpointIncompatible, match="KV shape or dtype"):
        meta(content_digest="sha256:x").check_restore(**expectations(kv=wrong))


def test_runtime_change_is_refused_by_default():
    with pytest.raises(CheckpointIncompatible, match="runtime differs"):
        meta(content_digest="sha256:x").check_restore(**expectations(runtime=GPU_RUNTIME))


def test_runtime_change_can_be_permitted_when_inexactness_is_acceptable():
    meta(content_digest="sha256:x").check_restore(
        **expectations(runtime=GPU_RUNTIME, require_exact_runtime=False))


def test_expired_checkpoint_is_refused():
    with pytest.raises(CheckpointExpired, match="TTL"):
        meta(content_digest="sha256:x").check_restore(**expectations(now=5000.0))


def test_pinned_checkpoint_never_expires():
    """Pinning means "never sweep this", so a pinned entry must not carry a TTL.
    The store clears it on pin(); a pinned meta with a live TTL would still expire."""
    m = meta(content_digest="sha256:x", pinned=True, expires_at=None)
    m.check_restore(**expectations(now=10**9))


def test_metadata_only_checkpoint_carries_no_cache_bytes():
    with pytest.raises(CheckpointIncompatible, match="no cache bytes"):
        meta(content_digest="", kind=CheckpointKind.METADATA_ONLY).check_restore(
            **expectations())


def test_corrupt_checkpoint_is_refused():
    with pytest.raises(CheckpointIncompatible, match="digest verification"):
        meta(content_digest="sha256:x", state=CheckpointState.CORRUPT).check_restore(
            **expectations())


def test_pending_checkpoint_is_refused():
    with pytest.raises(CheckpointIncompatible, match="still being written"):
        meta(content_digest="sha256:x", state=CheckpointState.PENDING).check_restore(
            **expectations())


def test_retention_reason_is_explicit():
    assert meta(expires_at=None).retention_reason(0) == "no_expiry_set"
    assert meta().retention_reason(2500) == "expired"
    assert meta().retention_reason(1500) == "within_ttl"
    assert meta(pinned=True).retention_reason(2500) == "pinned"


# ============================================================ the store
@pytest.fixture()
def store(tmp_path) -> CheckpointStore:
    return CheckpointStore(tmp_path / "ck")


def test_store_round_trips_bytes(store):
    payload = b"kv-bytes-0123456789"
    saved = store.save(meta(), payload)
    assert saved.state is CheckpointState.READY
    assert saved.size_bytes == len(payload)
    assert saved.content_digest.startswith("sha256:")

    loaded = store.load("ck_1", **expectations())
    assert loaded.payload == payload
    loaded.verify()


def test_store_rejects_a_payload_that_does_not_match_its_declared_digest(store):
    with pytest.raises(CheckpointIncompatible, match="declared content digest"):
        store.save(meta(content_digest="sha256:notwhatwethink"), b"payload")


def test_store_detects_corruption_on_read(store):
    payload = b"good-bytes"
    saved = store.save(meta(), payload)
    # Corrupt the artefact underneath the store: overwrite the stored file in place.
    saved.content_digest.split(":", 1)[-1]
    target = store.backend._path(saved.content_digest)
    assert target.exists()
    target.write_bytes(b"tampered")
    with pytest.raises(CheckpointIncompatible):
        store.load("ck_1", **expectations())
    assert store.metadata("ck_1").state is CheckpointState.CORRUPT


def test_store_refuses_incompatible_before_reading_bytes(store):
    """The metadata gate must run first: loading a 30 GB cache then rejecting it is a bug."""
    store.save(meta(), b"bytes")

    class Exploding(InMemoryArtifactBackend):
        def get(self, checkpoint_id):  # type: ignore[no-untyped-def]
            raise AssertionError("bytes were read before the metadata check ran")

    store.backend = Exploding()
    with pytest.raises(CheckpointIncompatible):
        store.load("ck_1", **expectations(model=OTHER_MODEL))


def test_unknown_checkpoint_is_a_typed_error(store):
    with pytest.raises(CheckpointIncompatible, match="unknown checkpoint"):
        store.metadata("ck_missing")


def test_expiry_sweeps_unpinned_entries(store):
    store.save(meta(), b"a")
    store.save(meta(checkpoint_id="ck_2", pinned=True), b"b")
    removed = store.expire(now=5000.0)
    assert removed == ["ck_1"]
    assert store.metadata("ck_2").state is CheckpointState.READY


def test_pin_clears_the_ttl(store):
    store.save(meta(), b"a")
    pinned = store.pin("ck_1")
    assert pinned.pinned is True and pinned.expires_at is None
    store.expire(now=10**9)
    assert store.metadata("ck_1").state is CheckpointState.READY


def test_index_persists_across_a_reopen(tmp_path):
    root = tmp_path / "ck"
    first = CheckpointStore(root)
    first.save(meta(), b"persisted")
    first.close() if hasattr(first, "close") else None

    reopened = CheckpointStore(root)
    loaded = reopened.load("ck_1", **expectations())
    assert loaded.payload == b"persisted"


def test_content_addressed_backend_deduplicates(tmp_path):
    backend = FileArtifactBackend(tmp_path / "art")
    backend.put("a", b"identical")
    backend.put("b", b"identical")
    files = list((tmp_path / "art").rglob("*.bin"))
    assert len(files) == 1, "identical bytes stored twice"


def test_backend_delete_keeps_shared_content(tmp_path):
    backend = FileArtifactBackend(tmp_path / "art")
    backend.put("a", b"identical")
    backend.put("b", b"identical")
    backend.delete("a")
    assert backend.get("b") == b"identical"


def test_counts_and_sizes(store):
    store.save(meta(), b"12345")
    store.save(meta(checkpoint_id="ck_2"), b"678")
    assert store.count() == 2
    assert store.total_bytes() == 8


def test_artefact_verify_rejects_wrong_bytes():
    m = meta(content_digest=content_digest(b"right"))
    artifact = CheckpointArtifact(meta=m, payload=b"wrong")
    with pytest.raises(CheckpointIncompatible, match="does not match"):
        artifact.verify()
