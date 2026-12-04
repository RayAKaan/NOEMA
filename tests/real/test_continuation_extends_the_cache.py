"""A resumed cache covers *part* of the prompt: the tail must actually be prefilled.

Phase 1.1 made the UI's continuation reuse its parent's cache. Turning that on exposed two
defects in the adapter's resume path, both of which this file pins down. Neither is visible
without a real model: on the stub, hidden state is a function of the prompt length, so a
wrongly resumed decode produces different-looking numbers that mean nothing.

1. `generate(cache=...)` cloned the cache and decoded without prefilling the prompt tokens
   the cache did *not* cover. `_last_logits` then cropped to `cache_len - 1` and fed
   `prompt_ids[-1]` there, so the uncovered tail was dropped and the last token sat at the
   wrong absolute position. The run reported `reused` and produced text no clean
   recomputation would produce.
2. `HFCheckpoint.context_digest` was stamped over the prompt while `position` counts the
   whole cached sequence, so Contract B's prefix check compared a short digest with a long
   slice. Every resume of a decoded *live handle* failed its own check with
   `CacheInvalidated` - a failed run, not a recompute - which is why live-handle reuse only
   ever worked at exactly the prompt length.

The check that catches both is the product's own: `verify_reuse`, which re-runs the same
prompt from a clean cache and compares tokens.
"""
from __future__ import annotations

import pytest

from adapters.hf_hooks import HFHooksAdapter, _ctx_digest
from core.engine import BranchRequest, Engine
from core.reality.model import CacheMode, RelationType, RuntimeIdentity
from core.runtime.transparency import verify_reuse
from core.schema.intervention import Config

pytestmark = pytest.mark.real

PROMPT = "The ocean city and the bells"
TAIL = " of the harbour rang"
MAX_NEW = 12


@pytest.fixture(scope="module")
def adapter() -> HFHooksAdapter:
    try:
        return HFHooksAdapter(model_id="gpt2").load()
    except Exception as exc:  # noqa: BLE001 - missing weights are a skip
        pytest.skip(f"gpt2 not available locally: {exc}")


@pytest.fixture()
def engine(adapter) -> Engine:
    return Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="0.1.0",
                                                 engine="cpu"))


def _config(adapter: HFHooksAdapter, interventions=()) -> Config:
    return Config(model_id="gpt2", model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=interventions, temperature=0.0)


def _continuation_prompt(adapter, parent) -> str:
    """Exactly what the UI sends: the parent's prompt plus its generated text, plus a tail.

    Built through `decode(all_ids)` so the request's tokenisation reproduces the cache
    rather than re-tokenising a string that may round-trip differently - a separate,
    already-documented limitation.
    """
    return adapter.decode(list(parent.token_history.all_ids)) + TAIL


def test_an_extended_cache_is_token_identical_to_a_clean_prefill(adapter, engine):
    parent = engine.run(BranchRequest(
        conversation_id="c-ext", prompt=PROMPT, config=_config(adapter),
        max_new_tokens=MAX_NEW, relation=RelationType.ROOT)).reality

    child = engine.run(BranchRequest(
        conversation_id="c-ext", prompt=_continuation_prompt(adapter, parent),
        config=_config(adapter), max_new_tokens=MAX_NEW, parent=parent,
        relation=RelationType.FORK)).reality

    # The plan chose to keep the cache and rebuild only the tail...
    assert child.cache_mode is CacheMode.REUSED
    assert child.cache_from_token == parent.token_history.total_len
    assert child.gen_tokens > 1, "nothing was generated, so nothing was compared"

    # ...so the record must say the reuse really happened, and the product's own verifier must
    # find the reused answer identical to one produced from a clean cache.
    record = verify_reuse(engine, child)
    assert record["verified"] is True, (
        f"reused output differs from a clean recomputation at generated token "
        f"{record['first_divergence']}: recorded {record['recorded_tokens']}, "
        f"clean {record['clean_tokens']}")
    assert record["first_divergence"] is None
    assert record["recorded_tokens"] == record["clean_tokens"]


def test_an_extended_cache_matches_under_an_active_intervention(adapter, engine):
    """The same equivalence with a steer applied to every generated step.

    The intervention is not decoration: it changes the logits at every decode step, so a
    position or mask that is off by one in the resumed path shows up here even when the
    unsteered run happens to agree.
    """
    spec = {
        "label": "ui", "kind": "activation_steer",
        "target": {"model_family": "gpt2", "layers": [1], "stream": "resid_pre",
                   "positions": {"scope": "generated", "applies_at": "every_step"}},
        "alpha": 0.6, "vector_ref": "vec:ui:L1:resid_pre",
        "provenance": {"source": "ui_control_surface"},
    }
    parent = engine.run(BranchRequest(
        conversation_id="c-ext-int", prompt=PROMPT,
        config=_config(adapter, [spec]), max_new_tokens=MAX_NEW,
        relation=RelationType.ROOT)).reality
    child = engine.run(BranchRequest(
        conversation_id="c-ext-int", prompt=_continuation_prompt(adapter, parent),
        config=_config(adapter, [spec]), max_new_tokens=MAX_NEW, parent=parent,
        relation=RelationType.FORK)).reality

    assert child.cache_mode is CacheMode.REUSED
    record = verify_reuse(engine, child)
    assert record["verified"] is True, (
        f"a steered continuation diverges from a steered clean recomputation at "
        f"{record['first_divergence']}")


def test_a_decoded_handle_describes_the_whole_sequence_it_holds(adapter, engine):
    """`context_digest` must cover what `position` counts, or Contract B cannot be checked."""
    parent = engine.run(BranchRequest(
        conversation_id="c-digest", prompt=PROMPT, config=_config(adapter),
        max_new_tokens=MAX_NEW, relation=RelationType.ROOT)).reality

    handle = parent.cache_handle
    assert handle is not None
    assert handle.position == parent.token_history.total_len > parent.prompt_len
    assert handle.context_digest == _ctx_digest(list(parent.token_history.all_ids)), (
        "the handle's digest is scoped to the prompt while its position counts the whole "
        "cached sequence; Contract B compares this field against a full-sequence slice")
