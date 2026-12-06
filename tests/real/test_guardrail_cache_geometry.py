"""A guardrail stop must not leave a cache covering more positions than the run recorded.

Found in Phase 1.1 through the new runtime panel, which prints a checkpoint's
`token_position` next to its measured KV geometry. On a real run they disagreed — 17 vs 29 —
because the adapter decodes the whole `max_new_tokens` window and the engine then truncates
the *stored* token list at the guardrail trip. The cache kept state for tokens the Reality
never stored, and `persist` wrote those bytes labelled with the shorter length.

Two reasons that matters:

* the checkpoint described itself incorrectly, and a reader comparing `token_position` with
  the serialized geometry would (rightly) conclude one of them was lying;
* a child inheriting that handle holds KV for tokens no document contains, so its prefill
  would either be appended after them - conditioning on text this branch never produced -
  or cropped to a length the metadata does not describe.

The fix crops the handle to the recorded length, which is exact by causality: position i's
state depends only on tokens 0..i. This file checks the geometry, the event that reports the
crop, and that the cropped checkpoint is still restorable and extensible afterwards.
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "torch",
    reason="PyTorch is not installed and must not be; real-model checks are BLOCKED_EXTERNAL (DW-EXTERNAL)")


from adapters.hf_hooks import HFHooksAdapter
from core.checkpoint.store import CheckpointStore
from core.engine import BranchRequest, Engine
from core.reality.model import RelationType, RuntimeIdentity
from core.schema.intervention import Config

pytestmark = pytest.mark.real

PROMPT = "The ocean city and the bells"
MAX_NEW = 24
THRESHOLD = 0.4


@pytest.fixture(scope="module")
def adapter() -> HFHooksAdapter:
    try:
        return HFHooksAdapter(model_id="gpt2").load()
    except Exception as exc:  # noqa: BLE001 - missing weights are a skip
        pytest.skip(f"gpt2 not available locally: {exc}")


def _engine(adapter, tmp_path) -> Engine:
    return Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="0.1.0",
                                                  engine="cpu"),
                  checkpoint_store=CheckpointStore(tmp_path / "checkpoints"),
                  checkpoint_ttl_seconds=86_400.0)


def _config(adapter) -> Config:
    return Config(model_id="gpt2", model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=(), temperature=0.0)


def _guarded_run(engine, adapter, *, parent=None, prompt=PROMPT):
    return engine.run(BranchRequest(
        conversation_id="c-guard", prompt=prompt, config=_config(adapter),
        max_new_tokens=MAX_NEW, with_guardrail=True, guardrail_threshold=THRESHOLD,
        parent=parent,
        relation=RelationType.FORK if parent else RelationType.ROOT))


def test_a_guardrail_stop_crops_the_cache_to_what_the_run_stored(adapter, tmp_path):
    engine = _engine(adapter, tmp_path)
    result = _guarded_run(engine, adapter)
    reality = result.reality

    assert reality.gen_tokens < MAX_NEW, "the guardrail did not trip; nothing to check"
    assert reality.token_history.total_len == reality.prompt_len + reality.gen_tokens

    handle = reality.cache_handle
    assert handle is not None
    assert handle.position == reality.token_history.total_len, (
        f"the cache covers {handle.position} positions but the run stored "
        f"{reality.token_history.total_len}")

    crop_events = [e for e in result.events if e["kind"] == "cache.cropped_to_record"]
    assert len(crop_events) == 1, "the crop happened but was not recorded"
    event = crop_events[0]
    assert event["cropped_to_tokens"] == reality.token_history.total_len
    assert event["cache_covered_tokens"] > event["cropped_to_tokens"]


def test_the_persisted_checkpoint_agrees_with_its_own_geometry(adapter, tmp_path):
    engine = _engine(adapter, tmp_path)
    reality = _guarded_run(engine, adapter).reality
    assert reality.checkpoint_id

    meta = engine.checkpoint_store.metadata(reality.checkpoint_id)
    assert meta.token_position == reality.token_history.total_len
    # The shape is measured off the tensors; the position off the document. They must agree,
    # and before the crop they did not.
    assert meta.kv.seq_len == meta.token_position, (
        f"metadata says {meta.token_position} positions, the serialized cache holds "
        f"{meta.kv.seq_len}")


def test_a_cropped_checkpoint_is_still_restorable_and_decodes_exactly(adapter, tmp_path):
    """The crop must not cost resumability, and the restored state must still be exact.

    Done at the adapter level rather than through `Engine.run`, because the engine takes a
    prompt *string* and this test must not depend on whether a guardrail-stopped generation
    re-tokenises to the ids it came from (it often does not: a trailing newline splits into a
    different merge - a separate, documented limitation). Here the ids are exact, so the only
    thing under test is the restored KV.
    """
    engine = _engine(adapter, tmp_path)
    parent = _guarded_run(engine, adapter).reality
    ids = list(parent.token_history.all_ids)
    config = _config(adapter)

    # Restore through the store, exactly as the engine does after a restart.
    from core.checkpoint import lifecycle as checkpoints

    restored = checkpoints.restore(
        engine.checkpoint_store, parent, adapter,
        checkpoint_id=parent.checkpoint_id, config_hash=parent.config_hash,
        model_identity=engine.model_identity(), runtime=engine.runtime)
    handle = restored.handle
    assert handle.position == len(ids), (
        f"restored cache covers {handle.position} positions, the run stored {len(ids)}")

    tail = adapter.encode(" of the harbour rang")
    extended_ids = ids + tail
    resumed = adapter.prefill(extended_ids, config, reuse=handle, from_position=len(ids))
    clean = adapter.prefill(extended_ids, config)

    import torch

    probe = adapter.encode(" the")
    with torch.no_grad():
        out_resumed = adapter._model(torch.tensor([probe], device=adapter.device),
                                    past_key_values=resumed.past_key_values, use_cache=True)
        out_clean = adapter._model(torch.tensor([probe], device=adapter.device),
                                   past_key_values=clean.past_key_values, use_cache=True)
    resumed_logits = out_resumed.logits[0, -1]
    clean_logits = out_clean.logits[0, -1]
    assert int(resumed_logits.argmax()) == int(clean_logits.argmax()), (
        "the restored-and-extended cache disagrees with a clean prefill of the same ids")
    # Not bit-identical - float accumulation order differs between one long prefill and a
    # resumed one - but close enough that the argmax is stable. The token-level equality
    # check lives in the engine-level tests, which use the product's own comparator.
    assert float((resumed_logits - clean_logits).abs().max()) < 5e-2
