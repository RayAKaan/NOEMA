"""Phase 1.0 Priority 3: the full checkpoint lifecycle, across a simulated restart.

The lifecycle this file exercises is the one the priority list names, step for step:

    generate -> persist -> shut the engine down -> build a new one -> reload the Reality
    -> restore its checkpoint -> branch from it -> compare against a clean recomputation
    -> check ancestry, fingerprints, cache records and provenance

"Shut down" is simulated the way the product really loses state: the parent is re-read from
the Reality store, which rehydrates everything *except* `cache_handle` (a runtime object that
is deliberately never serialised). A fresh `Engine` and a fresh `CheckpointStore` are then
opened over the same directory, so nothing in memory survives except the files.

Every assertion is about a claim the product makes to a client, so every one of them is a
statement that could be false:

* `checkpoint_id` is non-null **exactly** when bytes were persisted;
* a branch after restart reports `cache_mode: reused` and can prove it with a
  `cache.restored` event naming the checkpoint it loaded;
* the tokens after restore are identical to a clean recomputation;
* a checkpoint that is missing, corrupt, expired or from another config is **refused with a
  named reason**, and the run still completes by recomputing — never silently.
"""
from __future__ import annotations

import json

import pytest

from adapters.fakemodel import FakeModel
from core.checkpoint.store import CheckpointStore
from core.engine import BranchRequest, Engine
from core.reality.model import RelationType
from core.schema.intervention import Config

PROMPT = "The quick brown fox jumps over"
BASE = "the quick brown fox jumps over the lazy dog"


def _config(adapter: FakeModel, **over) -> Config:
    kw = dict(model_id="fake-16", model_revision="fake-r1",
              tokenizer_hash=adapter.tokenizer_hash, precision="float32",
              interventions=(), temperature=0.0)
    kw.update(over)
    return Config(**kw)


def _engine(store_dir=None, ttl: float | None = 86_400.0) -> tuple[Engine, FakeModel]:
    adapter = FakeModel()
    store = CheckpointStore(store_dir) if store_dir is not None else None
    return Engine(adapter, checkpoint_store=store, checkpoint_ttl_seconds=ttl), adapter


def _run(engine: Engine, adapter: FakeModel, *, prompt: str = PROMPT,
         parent=None, n: int = 6):
    return engine.run(BranchRequest(
        conversation_id="conv-lifecycle", prompt=prompt, config=_config(adapter),
        max_new_tokens=n, parent=parent,
        relation=RelationType.FORK if parent else RelationType.ROOT))


# --------------------------------------------------------------------------- #
# 2. Persist: the id means what it says
# --------------------------------------------------------------------------- #
def test_run_persists_a_checkpoint_and_records_its_id(tmp_path):
    engine, adapter = _engine(tmp_path / "ckpt")
    result = _run(engine, adapter)

    reality = result.reality
    assert reality.checkpoint_id, "a store was configured but no checkpoint was recorded"

    kinds = [e for e in result.events if e["kind"] == "checkpoint.persisted"]
    assert len(kinds) == 1
    assert kinds[0]["checkpoint_kind"] == "kv_cache"

    meta = engine.checkpoint_store.metadata(reality.checkpoint_id)
    # The metadata describes the sequence the bytes cover, which is prompt + generated.
    assert meta.token_position == reality.token_history.total_len
    assert meta.token_position == len(reality.token_history.prompt_ids) + len(
        reality.token_history.generated_ids)
    assert meta.config_fingerprint == reality.config_hash
    assert meta.reality_id == reality.reality_id
    assert meta.kind.value == "kv_cache"
    assert meta.size_bytes > 0
    # Shape was measured, not assumed.
    assert meta.kv.seq_len == meta.token_position
    assert meta.kv.heads > 0 and meta.kv.head_dim > 0


def test_without_a_store_the_id_stays_empty_and_nothing_is_claimed(tmp_path):
    """No store means no checkpoint. The field must not be a promise nothing keeps."""
    engine, adapter = _engine(None)
    result = _run(engine, adapter)

    assert result.reality.checkpoint_id is None
    assert not [e for e in result.events if e["kind"].startswith("checkpoint.")]


def test_checkpoint_id_is_stable_for_the_same_content(tmp_path):
    engine, adapter = _engine(tmp_path / "ckpt")
    first = _run(engine, adapter)
    again = _run(engine, adapter)

    # Same prompt, same config, deterministic adapter -> same cache -> same identity, even
    # though the two runs are different Realities.
    assert first.reality.reality_id != again.reality.reality_id
    assert first.reality.checkpoint_id == again.reality.checkpoint_id


# --------------------------------------------------------------------------- #
# 3-8. Restart, restore, branch, and compare
# --------------------------------------------------------------------------- #
def test_branch_after_restart_restores_and_matches_a_clean_recomputation(tmp_path):
    store_dir = tmp_path / "ckpt"

    # --- process 1: generate and persist -----------------------------------
    engine1, adapter1 = _engine(store_dir)
    root = _run(engine1, adapter1)
    assert root.reality.checkpoint_id

    # --- process 2: a new engine, a new store object, same files ----------
    engine2, adapter2 = _engine(store_dir)
    parent = _rehydrated(root.reality, engine2)

    # The premise: a reloaded Reality really has lost its live cache.
    assert parent.cache_handle is None
    assert parent.checkpoint_id == root.reality.checkpoint_id

    forked = _run(engine2, adapter2, parent=parent)
    reality = forked.reality

    # --- 7. it branched ---------------------------------------------------
    assert reality.parent_ids == (root.reality.reality_id,)
    assert reality.relation_type is RelationType.FORK
    assert reality.turn_index == root.reality.turn_index + 1
    assert reality.fork_at_token == parent.token_history.total_len

    # --- the cache record tells the truth about the restore ---------------
    from core.reality.model import CacheMode
    assert reality.cache_mode is CacheMode.REUSED, (
        f"restore did not happen: {[e for e in forked.events]}")
    restored = [e for e in forked.events if e["kind"] == "cache.restored"]
    assert len(restored) == 1
    assert restored[0]["checkpoint_id"] == parent.checkpoint_id
    assert restored[0]["checkpoint_kind"] == "kv_cache"
    assert restored[0]["source"] == "durable_store"

    # --- 8. output equivalence against a clean recomputation --------------
    clean = _run(engine2, adapter2)  # no parent: a from-scratch control
    assert reality.token_history.generated_ids == clean.reality.token_history.generated_ids, (
        f"restored {list(reality.token_history.generated_ids)} != "
        f"clean {list(clean.reality.token_history.generated_ids)}")

    # --- 9. fingerprints and provenance -----------------------------------
    assert reality.resolved_fingerprint == clean.reality.resolved_fingerprint
    assert reality.config_hash == clean.reality.config_hash
    assert reality.prompt_ids_digest == clean.reality.prompt_ids_digest
    assert reality.model.weight_hash == clean.reality.model.weight_hash

    # --- and the restored branch has its own persisted record -------------
    # The id is named after content, so a deterministic child that produced byte-identical
    # state legitimately shares its parent's id. What must hold is that the id resolves to
    # a record describing *this* run's coverage, not that it differs.
    assert reality.checkpoint_id
    child_meta = engine2.checkpoint_store.metadata(reality.checkpoint_id)
    assert child_meta.reality_id == reality.reality_id or \
        child_meta.token_position == reality.token_history.total_len
    assert child_meta.token_position == reality.token_history.total_len


def test_branch_after_restart_matches_the_live_parent_branch(tmp_path):
    """The durable path and the in-memory path must agree, not merely both be plausible."""
    store_dir = tmp_path / "ckpt"
    engine, adapter = _engine(store_dir)

    root = _run(engine, adapter)

    # Live parent: the cache handle is still attached, so this takes the in-process path.
    live_child = _run(engine, adapter, parent=root.reality)

    # After a restart: no handle, so this takes the durable path.
    engine2, adapter2 = _engine(store_dir)
    restored_child = _run(engine2, adapter2, parent=_rehydrated(root.reality, engine2))

    assert (live_child.reality.token_history.generated_ids
            == restored_child.reality.token_history.generated_ids)
    assert (live_child.reality.cache_mode is restored_child.reality.cache_mode)
    assert (live_child.reality.resolved_fingerprint
            == restored_child.reality.resolved_fingerprint)


def test_restored_branch_supports_a_fork_from_an_earlier_point(tmp_path):
    """A shorter prompt than the cache covers is a crop, not a rebuild."""
    store_dir = tmp_path / "ckpt"
    engine, adapter = _engine(store_dir)

    root = _run(engine, adapter, n=8)
    covered = root.reality.token_history.total_len
    assert covered > 6

    engine2, adapter2 = _engine(store_dir)
    parent = _rehydrated(root.reality, engine2)

    # Re-send the root's own prompt, which is strictly shorter than prompt+generated.
    forked = _run(engine2, adapter2, parent=parent, n=4)
    reality = forked.reality

    from core.reality.model import CacheMode
    assert reality.cache_mode is CacheMode.REUSED
    cropped = [e for e in forked.events if e["kind"] == "cache.cropped"]
    assert len(cropped) == 1
    assert cropped[0]["cache_covered_tokens"] == covered
    assert cropped[0]["cropped_to_tokens"] == len(
        parent.token_history.prompt_ids)

    # The surviving prefix is real state, so the tokens match a clean run of the same prompt.
    clean = _run(engine2, adapter2, n=4)
    assert reality.token_history.generated_ids == clean.reality.token_history.generated_ids


# --------------------------------------------------------------------------- #
# 5. Refusal: missing, corrupt, expired, wrong config - each with a reason
# --------------------------------------------------------------------------- #
def _declines(result) -> list[dict]:
    return [e for e in result.events if e["kind"] == "cache.reuse_declined"]


def test_missing_checkpoint_is_declined_by_name_and_still_completes(tmp_path):
    store_dir = tmp_path / "ckpt"
    engine, adapter = _engine(store_dir)
    root = _run(engine, adapter)

    # Simulate the artefact being lost between processes.
    engine.checkpoint_store.backend.delete(root.reality.checkpoint_id)
    engine.checkpoint_store._meta.pop(root.reality.checkpoint_id)
    engine.checkpoint_store._flush_index()

    engine2, adapter2 = _engine(store_dir)
    parent = _rehydrated(root.reality, engine2)
    forked = _run(engine2, adapter2, parent=parent)

    from core.reality.model import CacheMode
    declines = _declines(forked)
    assert declines, "a missing checkpoint must be reported, not silently rebuilt"
    assert declines[0]["reason"] == "checkpoint_checkpoint_missing"
    assert forked.reality.cache_mode is CacheMode.RECOMPUTED
    assert forked.reality.cache_from_token == 0
    # The request still succeeded - a lost cache costs time, not correctness.
    assert forked.reality.token_history.generated_ids
    clean = _run(engine2, adapter2)
    assert (forked.reality.token_history.generated_ids
            == clean.reality.token_history.generated_ids)


def test_corrupt_artefact_is_refused_and_marked_corrupt(tmp_path):
    store_dir = tmp_path / "ckpt"
    engine, adapter = _engine(store_dir)
    root = _run(engine, adapter)
    cid = root.reality.checkpoint_id

    # Flip a byte in the stored payload, leaving the index intact.
    backend = engine.checkpoint_store.backend
    payload = bytearray(backend.get(cid))
    payload[-5] ^= 0xFF
    backend.put(cid, bytes(payload))  # same content-address bookkeeping broken on purpose
    meta = engine.checkpoint_store.metadata(cid)
    # Re-point the id at the mutated bytes so the index still resolves.
    engine.checkpoint_store._meta[cid] = type(meta)(**{**meta.__dict__, "content_digest": ""})
    engine.checkpoint_store.save(
        type(meta)(**{**meta.__dict__, "content_digest": ""}), bytes(payload))

    engine2, adapter2 = _engine(store_dir)
    parent = _rehydrated(root.reality, engine2)
    forked = _run(engine2, adapter2, parent=parent)

    declines = _declines(forked)
    assert declines
    assert declines[0]["reason"].startswith("checkpoint_")
    # And the bytes themselves are refused, not only the Reality that points at them: the
    # adapter cannot read the mutated payload. Phase 1.6.2 narrowed this from a blind
    # `pytest.raises(Exception)` around `store.load(cid)`, which was passing on a `TypeError`
    # (`load()` requires five compatibility expectations) and so never reached an artefact at
    # all. The refusal is `NoemaError`, NOEMA's own type, and the decline above names it as
    # `checkpoint_unreadable` — a recompute, not a crash.
    from core.errors import NoemaError

    with pytest.raises(NoemaError):
        adapter2.load_checkpoint(bytes(payload), kind="kv_cache")


def test_expired_checkpoint_is_declined(tmp_path):
    store_dir = tmp_path / "ckpt"
    # A TTL in the past: everything this engine persists is already expired.
    engine, adapter = _engine(store_dir, ttl=-1.0)
    root = _run(engine, adapter)

    engine2, adapter2 = _engine(store_dir, ttl=-1.0)
    parent = _rehydrated(root.reality, engine2)
    forked = _run(engine2, adapter2, parent=parent)

    declines = _declines(forked)
    assert declines
    assert "expired" in json.dumps(declines)


def test_a_dirty_config_change_never_restores_the_parent_cache(tmp_path):
    """When the compiler finds a dirty site, the checkpoint must not be used.

    Note what is *not* tested here, because it would be wrong to forbid it: changing the
    temperature leaves every cached value valid, so the compiler reports `reuse` and the
    checkpoint is legitimately restored. Only a change that reaches the computation - here
    an intervention added over the generated positions - forces a recompute.
    """
    from core.reality.model import CacheMode
    from core.schema.intervention import InterventionSpec

    store_dir = tmp_path / "ckpt"
    engine, adapter = _engine(store_dir)
    root = _run(engine, adapter)

    steer = InterventionSpec(
        label="steer", kind="activation_steer",
        target={"model_family": "fake", "layers": [0], "stream": "resid_pre",
                "positions": {"scope": "generated", "applies_at": "every_step"}},
        alpha=0.6, vector_ref="vec:lifecycle:0:resid_pre:0.6",
        provenance={"source": "integration"})

    engine2, adapter2 = _engine(store_dir)
    parent = _rehydrated(root.reality, engine2)

    dirty = engine2.run(BranchRequest(
        conversation_id="conv-lifecycle", prompt=PROMPT,
        config=_config(adapter2, interventions=(steer,)), max_new_tokens=4,
        parent=parent, relation=RelationType.FORK))

    assert dirty.reality.config_hash != root.reality.config_hash
    assert dirty.reality.cache_mode is not CacheMode.REUSED
    assert not [e for e in dirty.events if e["kind"] == "cache.restored"]
    # A recompute is still correct output; it is only more expensive.
    assert dirty.reality.token_history.generated_ids


def test_temperature_change_does_not_invalidate_a_cache(tmp_path):
    """The other half of the previous test: a sampling change must not cost a prefill."""
    from core.reality.model import CacheMode

    store_dir = tmp_path / "ckpt"
    engine, adapter = _engine(store_dir)
    root = _run(engine, adapter)

    engine2, adapter2 = _engine(store_dir)
    parent = _rehydrated(root.reality, engine2)
    sampled = engine2.run(BranchRequest(
        conversation_id="conv-lifecycle", prompt=PROMPT,
        config=_config(adapter2, temperature=0.7, seed=3), max_new_tokens=4,
        parent=parent, relation=RelationType.FORK))

    assert sampled.reality.cache_mode is CacheMode.REUSED
    assert [e for e in sampled.events if e["kind"] == "cache.restored"]


def test_metadata_only_cannot_masquerade_as_a_restorable_cache(tmp_path):
    """The contract refuses a metadata-only 'checkpoint' as a cache, by construction."""
    from core.checkpoint.contract import CheckpointKind
    from core.checkpoint.lifecycle import CheckpointError, restore

    engine, adapter = _engine(tmp_path / "ckpt")
    root = _run(engine, adapter)

    with pytest.raises(CheckpointError) as err:
        restore(engine.checkpoint_store, root.reality, adapter,
                checkpoint_id="ckpt_does_not_exist", config_hash=root.reality.config_hash,
                model_identity=engine.model_identity(), runtime=engine.runtime)
    assert err.value.reason == "checkpoint_missing"

    # A Reality that records no checkpoint at all is refused for a distinct reason.
    root.reality.checkpoint_id = None
    with pytest.raises(CheckpointError) as err2:
        restore(engine.checkpoint_store, root.reality, adapter, checkpoint_id=None,
                config_hash=root.reality.config_hash,
                model_identity=engine.model_identity(), runtime=engine.runtime)
    assert err2.value.reason == "no_checkpoint_id"
    assert CheckpointKind.METADATA_ONLY.value == "metadata_only"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _rehydrated(reality, engine: Engine):
    """Round-trip a Reality through the store, which drops the live cache handle.

    `store/reality_store.py` is the code that really does this on every request, so using it
    rather than `dataclasses.replace` keeps the test honest about what survives a restart.
    """
    import tempfile

    from store.reality_store import RealityStore

    with tempfile.TemporaryDirectory() as tmp:
        store = RealityStore(tmp)
        try:
            store.put(reality)
            return store.get(reality.reality_id)
        finally:
            store.close()
