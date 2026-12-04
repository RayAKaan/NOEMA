"""Phase 1.0 Priority 3, on the real model: persist, restart, restore, branch, compare.

`tests/integration/test_checkpoint_lifecycle.py` runs the same lifecycle on the fake adapter,
which is fast and covers every branch. This file runs it on **GPT-2 with a real KV cache**,
because the fake cannot fail in the ways a real cache fails: its state is a pure function of
(tokens, position), so a restore that lost or misaligned positions would still produce
plausible output. A real `DynamicCache` restored into the wrong shape, the wrong dtype or the
wrong layer order decodes from state that does not belong to the text.

The lifecycle, step for step:

    1 generate -> 2 persist -> 3 shut the engine down -> 4 build a new one
    -> 5 reload the Reality -> 6 restore its checkpoint -> 7 branch
    -> 8 compare against a clean recomputation -> 9 check ancestry and provenance

Step 3 is real here: `Engine` and `CheckpointStore` are new objects, and the parent Reality
is rehydrated through `RealityStore`, which is what drops `cache_handle`.

Also covered: a checkpoint kind the adapter deliberately does not support, and a store that
is simply not configured.
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: no torch means no real weights, which is the approved state of this
# environment (DW-EXTERNAL).
pytest.importorskip("torch", reason="PyTorch is not installed and must not be; real-model checks are BLOCKED_EXTERNAL")

import pytest

from adapters.hf_hooks import HFHooksAdapter
from core.checkpoint.store import CheckpointStore
from core.engine import BranchRequest, Engine
from core.reality.model import CacheMode, RelationType, RuntimeIdentity
from core.schema.intervention import Config

pytestmark = pytest.mark.real

PROMPT = "The capital of France is"
MAX_NEW = 5


@pytest.fixture(scope="module")
def adapter() -> HFHooksAdapter:
    try:
        return HFHooksAdapter(model_id="gpt2").load()
    except Exception as exc:  # noqa: BLE001 - missing weights are a skip
        pytest.skip(f"gpt2 not available locally: {exc}")


def _runtime() -> RuntimeIdentity:
    return RuntimeIdentity(adapter="hf_hooks", version="0.1.0", engine="cpu")


def _engine(adapter: HFHooksAdapter, tmp_path=None) -> Engine:
    store = CheckpointStore(tmp_path / "checkpoints") if tmp_path is not None else None
    return Engine(adapter, runtime=_runtime(), checkpoint_store=store,
                  checkpoint_ttl_seconds=86_400.0)


def _config(adapter: HFHooksAdapter, **over) -> Config:
    kw = dict(model_id="gpt2", model_revision="main",
              tokenizer_hash=adapter.tokenizer_hash, precision="float32",
              interventions=(), temperature=0.0)
    kw.update(over)
    return Config(**kw)


def _run(engine: Engine, adapter: HFHooksAdapter, *, parent=None, n: int = MAX_NEW):
    return engine.run(BranchRequest(
        conversation_id="conv-real-lifecycle", prompt=PROMPT,
        config=_config(adapter), max_new_tokens=n, parent=parent,
        relation=RelationType.FORK if parent else RelationType.ROOT))


def _rehydrated(reality):
    """Round-trip through the store: the live cache handle does not survive this."""
    import tempfile

    from store.reality_store import RealityStore

    with tempfile.TemporaryDirectory() as tmp:
        store = RealityStore(tmp)
        store.put(reality)
        return store.get(reality.reality_id)


# --------------------------------------------------------------------------- #
def test_real_run_persists_a_kv_checkpoint_with_measured_shape(adapter, tmp_path):
    engine = _engine(adapter, tmp_path)
    result = _run(engine, adapter)

    reality = result.reality
    assert reality.checkpoint_id, "a store was configured but nothing was persisted"

    meta = engine.checkpoint_store.metadata(reality.checkpoint_id)
    assert meta.kind.value == "kv_cache"
    assert meta.token_position == reality.token_history.total_len
    # Measured off the tensors, not read from the config: a shape guard derived from the
    # thing it guards is circular.
    assert meta.kv.layers == 12
    assert meta.kv.heads == 12
    assert meta.kv.head_dim == 64
    assert meta.kv.seq_len == meta.token_position
    assert meta.kv.dtype.value == "float32"
    # Bytes must agree with the geometry: layers x 2 (K and V) x heads x seq x head_dim
    # x 4 bytes, plus a small JSON header. A payload that is orders of magnitude smaller
    # would be a metadata record wearing a cache's name.
    expected = meta.kv.layers * 2 * meta.kv.heads * meta.token_position * meta.kv.head_dim * 4
    assert expected <= meta.size_bytes <= expected + 8192, (
        f"{meta.size_bytes} bytes for a geometry that implies {expected}")


def test_real_branch_after_restart_matches_a_clean_recomputation(adapter, tmp_path):
    # 1-2: generate and persist.
    engine1 = _engine(adapter, tmp_path)
    root = _run(engine1, adapter)
    assert root.reality.cache_mode is CacheMode.NONE

    # 3-4: a new engine and a new store object over the same directory.
    engine2 = _engine(adapter, tmp_path)
    assert engine2 is not engine1
    assert engine2.checkpoint_store is not engine1.checkpoint_store

    # 5: reload the Reality - this is where the live handle is lost.
    parent = _rehydrated(root.reality)
    assert parent.cache_handle is None
    assert parent.checkpoint_id == root.reality.checkpoint_id

    # 6-7: restore and branch.
    forked = _run(engine2, adapter, parent=parent)
    reality = forked.reality

    assert reality.cache_mode is CacheMode.REUSED
    restored_events = [e for e in forked.events if e["kind"] == "cache.restored"]
    assert len(restored_events) == 1
    assert restored_events[0]["checkpoint_kind"] == "kv_cache"
    assert restored_events[0]["source"] == "durable_store"
    assert reality.cache_from_token == forked.plan.coverage.resume_from

    # 8: output equivalence against a clean recomputation in this process.
    clean = _run(engine2, adapter)
    assert (reality.token_history.generated_ids
            == clean.reality.token_history.generated_ids), (
        f"restored {list(reality.token_history.generated_ids)} != "
        f"clean {list(clean.reality.token_history.generated_ids)}")
    assert reality.text == clean.reality.text

    # 9: ancestry, fingerprints, provenance.
    assert reality.parent_ids == (root.reality.reality_id,)
    assert reality.relation_type is RelationType.FORK
    assert reality.turn_index == 1
    assert reality.fork_at_token == parent.token_history.total_len
    assert reality.resolved_fingerprint == clean.reality.resolved_fingerprint
    assert reality.config_hash == clean.reality.config_hash
    assert reality.model.weight_hash == clean.reality.model.weight_hash
    assert reality.prompt_ids_digest == clean.reality.prompt_ids_digest
    assert reality.checkpoint_id


def test_real_restore_is_identical_to_the_live_in_process_reuse(adapter, tmp_path):
    """The durable path must not merely be plausible; it must equal the fast path."""
    engine = _engine(adapter, tmp_path)
    root = _run(engine, adapter)

    live = _run(engine, adapter, parent=root.reality)          # live handle path

    engine2 = _engine(adapter, tmp_path)
    durable = _run(engine2, adapter, parent=_rehydrated(root.reality))

    assert live.reality.cache_mode is CacheMode.REUSED
    assert durable.reality.cache_mode is CacheMode.REUSED
    assert (live.reality.token_history.generated_ids
            == durable.reality.token_history.generated_ids)
    assert live.reality.resolved_fingerprint == durable.reality.resolved_fingerprint


def test_real_fork_from_an_earlier_point_crops_the_restored_cache(adapter, tmp_path):
    """A shorter prompt than the cache covers: restore, crop, and stay exact."""
    engine = _engine(adapter, tmp_path)
    root = _run(engine, adapter, n=6)
    covered = root.reality.token_history.total_len
    assert covered > len(root.reality.token_history.prompt_ids)

    engine2 = _engine(adapter, tmp_path)
    parent = _rehydrated(root.reality)
    forked = _run(engine2, adapter, parent=parent, n=4)

    assert forked.plan.coverage.relation.value == "prefix"
    assert forked.reality.cache_mode is CacheMode.REUSED
    assert forked.reality.cache_from_token == len(
        parent.token_history.prompt_ids)
    cropped = [e for e in forked.events if e["kind"] == "cache.cropped"]
    assert len(cropped) == 1
    assert cropped[0]["cache_covered_tokens"] == covered

    clean = _run(engine2, adapter, n=4)
    assert (forked.reality.token_history.generated_ids
            == clean.reality.token_history.generated_ids)


# --------------------------------------------------------------------------- #
# Deliberately unsupported kinds and the unconfigured store
# --------------------------------------------------------------------------- #
def test_real_adapter_refuses_a_metadata_only_restore(adapter, tmp_path):
    """The kind that carries no bytes must be refused rather than silently empty."""
    from core.errors import CapabilityUnsupported

    engine = _engine(adapter, tmp_path)
    root = _run(engine, adapter)

    with pytest.raises(CapabilityUnsupported):
        adapter.load_checkpoint(b"", kind="metadata_only")

    # And persisting metadata_only yields no bytes, so nothing can be restored from it.
    assert adapter.save_checkpoint(root.reality.cache_handle, kind="metadata_only") == b""


def test_real_hidden_checkpoint_restores_identity_but_not_a_cache(adapter, tmp_path):
    """`hidden` is a supported kind, and what it supports is deliberately partial."""
    engine = _engine(adapter, tmp_path)
    root = _run(engine, adapter)
    handle = root.reality.cache_handle

    payload = adapter.save_checkpoint(handle, kind="hidden")
    restored = adapter.load_checkpoint(payload, kind="hidden")
    assert restored.position == handle.position
    assert restored.config_hash == handle.config_hash
    # The honest limit: no KV state, so it cannot continue a branch.
    assert restored.past_key_values is None


def test_real_engine_without_a_store_claims_no_checkpoint(adapter):
    engine = _engine(adapter, None)
    result = _run(engine, adapter)
    assert result.reality.checkpoint_id is None
    assert not [e for e in result.events if e["kind"].startswith("checkpoint.")]


# --------------------------------------------------------------------------- #
# Phase 1.1 — verification on a cache-consistent runtime
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def real_engine():
    from adapters.hf_hooks import HFHooksAdapter
    from core.engine import Engine
    from core.reality.model import RuntimeIdentity

    adapter = HFHooksAdapter(model_id="gpt2").load()
    return Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="1.0",
                                                   engine="cpu"))


def _cfg_for(adapter):
    from core.schema.intervention import Config

    caps = adapter.capabilities()
    return Config(model_id=caps["model_id"], model_revision=caps["revision"],
                  tokenizer_hash=adapter.tokenizer_hash, precision=caps["precision"])


def test_verify_reuse_confirms_a_continuation_on_real_weights(real_engine):
    """`verify_reuse` on GPT-2: the reused prefix must give what a clean prefill gives.

    This is the assertion the stub cannot make. `FakeModel` derives its hidden state from the
    prompt length, so a reused continuation cannot reproduce a clean recomputation of a
    longer prompt; the real model has no such dependence, which is why this test exists at
    the `real` level and reports a caveat everywhere else.
    """
    from core.engine import BranchRequest
    from core.reality.model import RelationType
    from core.runtime.transparency import verify_reuse

    cfg = _cfg_for(real_engine.adapter)
    parent = real_engine.run(BranchRequest(conversation_id="v1", prompt="The capital of France is",
                                           config=cfg, max_new_tokens=6))
    prompt = "The capital of France is" + (parent.reality.text or "")
    child = real_engine.run(BranchRequest(
        conversation_id="v1", prompt=prompt, config=cfg, max_new_tokens=6,
        parent=parent.reality, relation=RelationType.FORK))

    assert child.reality.cache_mode.value == "reused", (
        "continuing with exactly the cached sequence must reuse it")
    record = verify_reuse(real_engine, child.reality)
    assert record["caveat"] is None, "a real adapter needs no stub caveat"
    assert record["verified"] is True, (
        f"reused output diverged from a clean recomputation at "
        f"{record['first_divergence']}: {record['recorded_tokens']} != {record['clean_tokens']}")
    assert record["cost"]["extra_generations"] == 1


def test_a_continuation_sending_exactly_the_cache_reuses_it_on_real_weights(real_engine):
    """The Phase 1.1 regression, on real weights.

    Before the fix this planned `recompute` with `tokens_to_rebuild = 11` and reused nothing,
    so every "continue conversation" in the UI paid a full prefill.
    """
    from core.compiler.plan import PlanKind
    from core.compiler.plan import plan as compile_plan
    from core.engine import BranchRequest

    cfg = _cfg_for(real_engine.adapter)
    parent = real_engine.run(BranchRequest(conversation_id="v2", prompt="The capital of France is",
                                           config=cfg, max_new_tokens=6))
    prompt = "The capital of France is" + (parent.reality.text or "")

    decision = compile_plan(real_engine.parent_state(parent.reality), cfg,
                            real_engine.capabilities(),
                            requested_context=real_engine.context_for(prompt, "v2"))
    assert decision.kind is PlanKind.REUSE
    assert decision.coverage.relation.value == "exact"
    assert decision.coverage.tokens_to_rebuild == 0
    assert decision.coverage.reusable_tokens == parent.reality.token_history.total_len
