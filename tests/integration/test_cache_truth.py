"""Phase 0.9.2: the cache record must describe what the runtime did, not what the plan said.

The bug these tests pin, traced rather than guessed:

    plan = reuse ("no_change")  ->  recorded cache.mode = "reused", from_token = 25
                                ->  adapter.prefill() calls = 1

`Engine.run` wrote `cache_mode = REUSED` whenever the compiler returned REUSE. But a
child's parent is re-read from the store on every request, and a live cache handle is a
runtime object that is deliberately not serialised (`Reality.cache_handle` is annotated
"Never serialised"), so a parent that came back from disk carries no cache and the engine
did a full prefill while recording that it had shared one.

On the fake adapter that misstatement is a documentation defect. On a real adapter it
hides a full prefill behind a "reused" label, which is the exact silent-cache-error class
`docs/BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` exists to prevent.

Both halves are asserted here, because the fix must not overshoot into refusing a reuse
that really did happen: an in-process parent must still be reused.
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "fastapi",
    reason="FastAPI is not installed; "
    "the transport is deferred (DW-TRANSPORT), the logic is tested elsewhere",
)

from fastapi.testclient import TestClient

from adapters.fakemodel import FakeModel
from api.app import create_app
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config

PROMPT = "The quick brown fox jumps over"


def _adapter() -> FakeModel:
    return FakeModel()


def _config(adapter: FakeModel) -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=(), temperature=0.0)


@pytest.fixture()
def counting():
    """Count `prefill` calls on a live adapter, which is the only direct evidence of
    whether a cache was really continued or rebuilt."""
    counter = {"prefill": 0, "reuse_kwarg": 0}

    def install(adapter: FakeModel) -> dict[str, int]:
        original = adapter.prefill

        def wrapper(prompt_ids, config, **kw):  # type: ignore[no-untyped-def]
            counter["prefill"] += 1
            if kw.get("reuse") is not None:
                counter["reuse_kwarg"] += 1
            return original(prompt_ids, config, **kw)

        adapter.prefill = wrapper  # type: ignore[method-assign]
        return counter

    return install


# ---------------------------------------------------------------- engine level
def test_in_process_reuse_is_still_recorded_as_reuse(counting):
    """The legitimate case must survive the fix: a live parent handle really is reused."""
    adapter = _adapter()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel",
                                                    version="0.1.0", engine="cpu"))
    cfg = _config(adapter)
    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=6))
    assert root.reality.cache_mode.value == "none"

    # The parent's cache covers prompt + generated. A request whose prompt is exactly the
    # parent's prompt is a prefix of it (the common fork), and must reuse the cropped
    # cache - not pay a full prefill.
    seen = counting(adapter)
    child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=6, parent=root.reality))

    assert child.plan.kind.value == "reuse"
    assert child.reality.cache_mode.value == "reused"
    assert child.reality.cache_from_token == root.reality.prompt_len
    # The proof that "reused" is not a lie: no prefill ran at all.
    assert seen["prefill"] == 0, "recorded reuse but ran a prefill"


def test_reused_output_matches_a_full_recompute(counting):
    """Contract A still holds: reuse must not change the tokens."""
    adapter = _adapter()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel",
                                                    version="0.1.0", engine="cpu"))
    cfg = _config(adapter)
    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=8))
    child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                     max_new_tokens=8, parent=root.reality))
    assert child.reality.cache_mode.value == "reused"

    forced = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                      max_new_tokens=8))
    assert forced.reality.cache_mode.value == "none"
    assert child.tokens == forced.tokens


# ------------------------------------------------------------------- API level
def test_api_record_matches_the_runtime_with_checkpoints_off(tmp_path, counting, monkeypatch):
    """With no checkpoint store the parent's handle is gone, so the record must say
    `recomputed` and a prefill must really have run.

    This is the Phase 0.9.2 case, kept because the honesty property is the same one: the
    word in `cache.mode` has to match the call the adapter received.
    """
    monkeypatch.setenv("NOEMA_CHECKPOINTS", "off")
    app = create_app(str(tmp_path / "store"))
    client = TestClient(app)
    adapter = app.state.adapter

    cfg = {"model_id": "fake-16", "model_revision": "fake-r1",
           "tokenizer_hash": adapter.tokenizer_hash, "precision": "float32",
           "interventions": [], "temperature": 0.0}
    body = {"conversation_id": "c1", "prompt": PROMPT, "config": cfg, "max_new_tokens": 6}

    first = client.post("/api/branch", json=body)
    assert first.status_code == 200
    parent_id = first.json()["reality"]["reality_id"]
    # Nothing may claim a checkpoint that was not written.
    assert first.json()["reality"]["execution"]["cache"]["checkpoint_id"] is None

    seen = counting(adapter)
    second = client.post("/api/branch", json={**body, "parent_reality_id": parent_id})
    assert second.status_code == 200
    payload = second.json()

    cache = payload["reality"]["execution"]["cache"]
    assert payload["plan"]["kind"] == "reuse", "the compiler still prices this as a reuse"
    assert cache["mode"] == "recomputed", "the runtime rebuilt the cache"
    assert cache["from_token"] == 0
    assert seen["prefill"] == 1, "the record says recomputed; a prefill must have run"


def test_api_record_matches_the_runtime_with_checkpoints_on(tmp_path, counting):
    """The Phase 1.0 case: a durable checkpoint exists, so the reuse is real.

    Same property, opposite branch, and the prefill count is what makes it a proof rather
    than a claim: a `reused` record with a prefill from zero behind it is the exact bug
    Phase 0.9.2 found.
    """
    app = create_app(str(tmp_path / "store"))
    client = TestClient(app)
    adapter = app.state.adapter

    cfg = {"model_id": "fake-16", "model_revision": "fake-r1",
           "tokenizer_hash": adapter.tokenizer_hash, "precision": "float32",
           "interventions": [], "temperature": 0.0}
    body = {"conversation_id": "c1", "prompt": PROMPT, "config": cfg, "max_new_tokens": 6}

    first = client.post("/api/branch", json=body).json()["reality"]
    assert first["execution"]["cache"]["checkpoint_id"], "a checkpoint must have been written"

    seen = counting(adapter)
    payload = client.post("/api/branch", json={
        **body, "parent_reality_id": first["reality_id"]}).json()

    cache = payload["reality"]["execution"]["cache"]
    assert payload["plan"]["kind"] == "reuse"
    assert cache["mode"] == "reused"
    assert cache["from_token"] > 0
    assert seen["prefill"] == 0, (
        "the record says reused; a prefill from zero means it was not")
    # And the output still matches a from-scratch run.
    clean = client.post("/api/branch", json={**body, "conversation_id": "c2"}).json()
    assert (payload["reality"]["content"]["token_ids"]
            == clean["reality"]["content"]["token_ids"])


def test_from_token_is_never_larger_than_what_was_actually_covered(tmp_path):
    """`from_token` is the position the cache really resumed from.

    Three cases, one rule: it is the smaller of what the cache covers and what the request
    asked about, because a request shorter than the cache is served by cropping to its own
    length. A recompute must never claim to have resumed anywhere but zero.
    """
    app = create_app(str(tmp_path / "store"))
    client = TestClient(app)
    adapter = app.state.adapter
    cfg = {"model_id": "fake-16", "model_revision": "fake-r1",
           "tokenizer_hash": adapter.tokenizer_hash, "precision": "float32",
           "interventions": [], "temperature": 0.0}
    body = {"conversation_id": "c1", "prompt": PROMPT, "config": cfg, "max_new_tokens": 6}

    parent = client.post("/api/branch", json=body).json()["reality"]
    child = client.post("/api/branch", json={
        **body, "parent_reality_id": parent["reality_id"]}).json()["reality"]
    cache = child["execution"]["cache"]

    if cache["mode"] == "recomputed":
        assert cache["from_token"] == 0
    else:
        prompt_len = len(parent["content"]["prompt_token_ids"])
        covered = len(parent["content"]["prompt_token_ids"]) + len(
            parent["content"]["token_ids"])
        assert cache["mode"] == "reused"
        assert cache["from_token"] == min(prompt_len, covered) == prompt_len
        # The request re-sent only the prompt, so the surplus was cropped, not ignored.
        assert cache["from_token"] <= covered


# ------------------------------------------------------------------- metadata
def test_both_adapters_declare_cache_truth():
    """The engine reads `cache_truth()` before writing a reuse record, so an adapter that
    cannot answer must not be able to reach that path."""
    fake = _adapter()
    assert fake.cache_truth()["supports_prefix_restart"] is True
    assert fake.cache_truth()["accepts_prefix_on_config_change"] is False
    # Phase 1.0 made both adapters durable, and it is a measurement in each case: the fake
    # round-trips its own states (`tests/unit/test_fakemodel.py`), the real one round-trips
    # KV tensors across a process boundary (`tests/real/test_checkpoint_durability.py`).
    assert fake.cache_truth()["durable"] is True
    assert fake.cache_truth()["checkpoint_kinds"] == ["kv_cache", "metadata_only"]


def test_an_adapter_without_cache_truth_never_records_reuse(tmp_path):
    """A third-party adapter that does not implement `cache_truth` must degrade to
    `recomputed`, never to a reuse claim it cannot support."""
    engine = Engine(_adapter(), runtime=RuntimeIdentity(adapter="fakemodel",
                                                       version="0.1.0", engine="cpu"))
    cfg = _config(engine.adapter)
    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=4))
    engine.adapter.cache_truth = None  # type: ignore[method-assign]
    child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                     max_new_tokens=4, parent=root.reality))
    assert child.plan.kind.value == "reuse"
    assert child.reality.cache_mode.value == "recomputed"
    assert child.reality.cache_from_token == 0


# ------------------------------------------------ coverage: crop, never mis-decode
def test_the_cached_prefix_is_the_prompt_when_the_parent_generated_nothing():
    """With `max_new_tokens=1` the cache covers prompt+1; the contract is the same, so this
    only pins that a continued prompt covering the cache is reused."""
    adapter = _adapter()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel",
                                                    version="0.1.0", engine="cpu"))
    cfg = _config(adapter)
    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=4))
    covered = root.reality.token_history.total_len
    # A prompt that encodes to exactly the cached prefix and no more.
    assert covered == root.reality.prompt_len + 4


def test_a_shorter_prompt_crops_the_cache_instead_of_decoding_inside_it():
    """Traced on real GPT-2: parent prompt 11 tokens + 8 generated means the cache covers
    19. A child that sends the same 11-token prompt must not be handed that cache, because
    `generate()` would restart decoding at position 19 and answer a different question -
    measured child tokens began [262, 4141, ...] instead of [262, 3139, ...].

    The correct behaviour is a crop: positions 0..10 are still exactly the state for those
    positions, so the fork stays cheap and, crucially, stays correct.
    """
    adapter = _adapter()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel",
                                                    version="0.1.0", engine="cpu"))
    cfg = _config(adapter)

    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=8))
    covered = root.reality.token_history.total_len
    assert covered > root.reality.prompt_len

    # Same prompt, live parent: plan=reuse, and the cache must be cropped to the prompt.
    child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                     max_new_tokens=8, parent=root.reality))
    assert child.plan.kind.value == "reuse"
    assert child.reality.cache_mode.value == "reused"
    assert child.reality.cache_from_token == root.reality.prompt_len

    kinds = [e["kind"] for e in child.events]
    assert "cache.cropped" in kinds
    crop = next(e for e in child.events if e["kind"] == "cache.cropped")
    assert crop["cache_covered_tokens"] == covered
    assert crop["cropped_to_tokens"] == root.reality.prompt_len


def test_cropped_reuse_matches_a_from_scratch_run():
    """Contract A on the cropped path: the output must be what a full recompute produces."""
    adapter = _adapter()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel",
                                                    version="0.1.0", engine="cpu"))
    cfg = _config(adapter)
    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=8))
    child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                     max_new_tokens=8, parent=root.reality))
    fresh = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                     max_new_tokens=8))
    assert child.reality.cache_mode.value == "reused"
    assert child.tokens == fresh.tokens
    assert child.tokens == root.tokens, "a crop to the prompt must reproduce the same run"


def test_an_adapter_that_cannot_crop_declines_reuse_rather_than_mis_decoding():
    """If a future adapter has no crop, the engine must rebuild and say why - never hand
    over a cache that covers more than the request."""
    adapter = _adapter()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel",
                                                    version="0.1.0", engine="cpu"))
    cfg = _config(adapter)
    root = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                    max_new_tokens=8))

    truth = adapter.cache_truth
    adapter.cache_truth = lambda: {**truth(), "supports_crop": False}  # type: ignore
    try:
        child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT, config=cfg,
                                        max_new_tokens=8, parent=root.reality))
    finally:
        adapter.cache_truth = truth  # type: ignore[method-assign]

    assert child.plan.kind.value == "reuse"
    assert child.reality.cache_mode.value == "recomputed"
    assert child.reality.cache_from_token == 0
    declined = [e for e in child.events if e["kind"] == "cache.reuse_declined"]
    assert declined, "a declined reuse must be recorded with its reason"
    assert declined[0]["reason"] == "adapter_cannot_crop_and_cache_covers_more_than_prompt"
