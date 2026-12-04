"""Phase 1.2 on real weights: a continuation runs on the exact parent sequence.

The claim this file exists to establish is narrow and behavioural:

> A continuation that names its parent produces the *same tokens* as a clean recomputation of
> the same sequence, and it does so while reusing the cached prefix.

That matters because the pre-1.2 path rebuilt the prompt as text. GPT-2's tokenizer does not
always round-trip, so "the same tokens" was not guaranteed, and the measured consequence was a
full rebuild (see `test_a_lossy_round_trip_no_longer_costs_the_cache`).

The mechanism that makes the claim true — absolute positions on a resumed cache — was fixed in
Phase 1.1 and is pinned by `tests/real/test_continuation_extends_the_cache.py`. This file is
about the *identity of the input*, and it deliberately compares outputs rather than inspecting
the input twice: the sequence is asserted directly, and the answer is compared to a run that
never had a cache.
"""
from __future__ import annotations

import pytest

from adapters.hf_hooks import HFHooksAdapter
from core.continuation import ContinuationRefused, resolve
from core.engine import BranchRequest, Engine
from core.reality.model import CacheMode, RelationType, RuntimeIdentity
from core.runtime.transparency import verify_reuse
from core.schema.intervention import Config

pytestmark = pytest.mark.real

# Chosen because a guardrail stop on this prompt ends the text with "\n\n", which is the
# documented lossy round-trip: decode -> encode loses a token.
PROMPT = "The ocean city and the bells"
TAIL = " of the harbour rang"


@pytest.fixture(scope="module")
def adapter() -> HFHooksAdapter:
    try:
        return HFHooksAdapter(model_id="gpt2").load()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"gpt2 not available locally: {exc}")


@pytest.fixture(scope="module")
def engine(adapter) -> Engine:
    return Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="0.1.0",
                                                 engine="cpu"))


def _config(adapter: HFHooksAdapter) -> Config:
    return Config(model_id="gpt2", model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=(), temperature=0.0)


def _parent(engine: Engine, adapter: HFHooksAdapter):
    """A Reality that stops on the guardrail, leaving text that does not re-tokenise."""
    return engine.run(BranchRequest(
        conversation_id="c-tok", prompt=PROMPT, config=_config(adapter),
        max_new_tokens=24, with_guardrail=True, guardrail_threshold=0.4,
        relation=RelationType.ROOT)).reality


def _continue(engine, adapter, parent, text: str, *, n: int = 8):
    ident = engine.model_identity()
    resolved = resolve(
        parent=parent, new_text=text, adapter=adapter, model_identity=ident,
        tokenizer_hash=ident.tokenizer_hash, continuation=True,
        context_window=adapter.context_window)
    return engine.run(BranchRequest(
        conversation_id="c-tok", prompt=text, config=_config(adapter),
        max_new_tokens=n, parent=parent, relation=RelationType.FORK,
        with_guardrail=False, prompt_ids=resolved.prompt_ids,
        token_provenance=resolved.token_provenance)).reality


# --------------------------------------------------------------------------- the claim
def test_an_exact_continuation_reuses_the_whole_cache(adapter, engine):
    parent = _parent(engine, adapter)
    child = _continue(engine, adapter, parent, TAIL)

    parent_ids = list(parent.token_history.all_ids)
    assert list(child.token_history.prompt_ids)[:len(parent_ids)] == parent_ids
    assert child.cache_mode is CacheMode.REUSED
    assert child.cache_from_token == len(parent_ids)
    coverage = (child.executed_plan or {})["coverage"]
    assert coverage["relation"] == "extension"
    assert coverage["reusable_tokens"] == len(parent_ids)
    assert child.token_provenance["source"] == "parent_history+appended_text"


def test_a_continued_run_matches_a_clean_recomputation_token_for_token(adapter, engine):
    parent = _parent(engine, adapter)
    child = _continue(engine, adapter, parent, TAIL)

    record = verify_reuse(engine, child)
    assert record["verified"] is True, (
        f"a token-exact continuation diverges from a clean recomputation at generated token "
        f"{record['first_divergence']}: recorded {record['recorded_tokens']}, "
        f"clean {record['clean_tokens']}")
    assert record["recorded_tokens"] == record["clean_tokens"]


def test_a_lossy_round_trip_no_longer_costs_the_cache(adapter, engine):
    """The documented defect, end to end.

    Reconstructing the prompt as text loses a token here, so the text path prices a full
    rebuild. The same continuation by id reuses every cached position. Both are measured in the
    same run, so the difference cannot be an artefact of different state.
    """
    parent = _parent(engine, adapter)
    parent_ids = list(parent.token_history.all_ids)
    as_text = PROMPT + parent.text

    assert adapter.encode(as_text)[:len(parent_ids)] != parent_ids, (
        "this prompt no longer round-trips lossily, so the case it demonstrates is gone; "
        "pick another one rather than deleting the test")

    # The old shape: text in, full rebuild out.
    legacy = engine.run(BranchRequest(
        conversation_id="c-tok", prompt=as_text + TAIL, config=_config(adapter),
        max_new_tokens=8, parent=parent, relation=RelationType.FORK,
        with_guardrail=False)).reality
    assert legacy.cache_mode is not CacheMode.REUSED
    assert (legacy.executed_plan or {})["coverage"]["relation"] == "diverged"
    assert (legacy.executed_plan or {})["coverage"]["reusable_tokens"] == 0

    # The contract: ids in, cache reused, and the same answer a clean run gives.
    exact = _continue(engine, adapter, parent, TAIL)
    assert exact.cache_mode is CacheMode.REUSED
    assert (exact.executed_plan or {})["coverage"]["reusable_tokens"] == len(parent_ids)
    assert verify_reuse(engine, exact)["verified"] is True


def test_an_exact_continuation_with_no_new_text_resumes_at_the_end(adapter, engine):
    """§5 case 1: unchanged ids. The cache already covers the request exactly."""
    parent = _parent(engine, adapter)
    child = _continue(engine, adapter, parent, "")

    assert child.token_history.prompt_ids == parent.token_history.all_ids
    assert child.cache_mode is CacheMode.REUSED
    assert child.cache_from_token == parent.token_history.total_len
    coverage = (child.executed_plan or {})["coverage"]
    assert coverage["relation"] == "exact"
    assert coverage["tokens_to_rebuild"] == 0


# --------------------------------------------------------------------------- boundaries
@pytest.mark.parametrize("case,tail", [
    ("trailing_newline", " delta\n\n"),
    ("leading_whitespace", "   delta"),
    ("unicode", " délta 日本語 façade"),
    ("emoji", " 🜁 delta"),
    ("special_tokens", " <|endoftext|> delta"),
])
def test_boundary_text_appends_without_disturbing_the_prefix(adapter, engine, case, tail):
    parent = _parent(engine, adapter)
    parent_ids = list(parent.token_history.all_ids)
    child = _continue(engine, adapter, parent, tail)

    assert list(child.token_history.prompt_ids)[:len(parent_ids)] == parent_ids, (
        f"{case}: the prefix changed")
    assert child.prompt_len > len(parent_ids), f"{case}: the tail did not tokenise"
    assert child.cache_mode is CacheMode.REUSED, f"{case}: the cached prefix was not reused"
    assert child.cache_from_token == len(parent_ids)


def test_the_context_window_is_enforced_before_execution(adapter, engine):
    """GPT-2 publishes n_ctx = 1024, so a continuation beyond it is refused, not truncated."""
    parent = _parent(engine, adapter)
    ident = engine.model_identity()
    ids = list(parent.token_history.all_ids) + [0] * (adapter.context_window + 10)
    with pytest.raises(ContinuationRefused) as caught:
        resolve(parent=parent, new_text="", adapter=adapter, model_identity=ident,
                tokenizer_hash=ident.tokenizer_hash, continuation=True,
                client_ids=ids, context_window=adapter.context_window)
    assert caught.value.code == "CONTINUATION_CONTEXT_TOO_LONG"
    assert adapter.context_window == 1024


def test_a_continuation_of_a_restored_checkpoint_is_still_token_exact(adapter, engine, tmp_path):
    """§5 case 10: restore, then continue by id — the sequence survives the store."""
    from core.checkpoint.store import CheckpointStore

    store = CheckpointStore(tmp_path / "checkpoints")
    persist_engine = Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="0.1.0",
                                                             engine="cpu"),
                            checkpoint_store=store, checkpoint_ttl_seconds=86_400.0)
    parent = _parent(persist_engine, adapter)
    assert parent.checkpoint_id

    fresh = Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="0.1.0",
                                                   engine="cpu"),
                   checkpoint_store=store, checkpoint_ttl_seconds=86_400.0)
    child = _continue(fresh, adapter, parent, TAIL)

    assert child.cache_mode is CacheMode.REUSED
    assert child.cache_from_token == parent.token_history.total_len
    assert verify_reuse(fresh, child)["verified"] is True


def test_a_branch_from_an_older_reality_does_not_borrow_its_siblings_tokens(adapter, engine):
    """§6: the branch's prefix is the parent it names, not the newest run in the graph."""
    root = _parent(engine, adapter)
    first = _continue(engine, adapter, root, " one")
    second = _continue(engine, adapter, root, " two")

    third = _continue(engine, adapter, first, " three")
    first_ids = list(first.token_history.all_ids)
    second_ids = list(second.token_history.all_ids)
    third_ids = list(third.token_history.prompt_ids)

    assert third_ids[:len(first_ids)] == first_ids
    assert third_ids[:len(second_ids)] != second_ids
    assert third.token_provenance["parent_reality_id"] == first.reality_id
    assert third.cache_from_token == len(first_ids)


def test_a_continuation_after_a_guardrail_stop_uses_the_stored_tokens(adapter, engine):
    """§5 case 12: the discarded tail is *not* in the sequence a continuation inherits."""
    parent = _parent(engine, adapter)
    assert parent.stop_reason.value == "guardrail"

    # The cache was cropped to the stored length in Phase 1.1; the ids a continuation gets must
    # match that length exactly, or the resumed state and the sequence disagree.
    handle = parent.cache_handle
    assert handle.position == parent.token_history.total_len

    child = _continue(engine, adapter, parent, TAIL)
    assert child.cache_from_token == parent.token_history.total_len
    assert verify_reuse(engine, child)["verified"] is True
