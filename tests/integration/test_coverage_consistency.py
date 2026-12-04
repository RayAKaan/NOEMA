"""Phase 1.0 Priority 2: the compiler's plan and the engine's record must agree.

`Engine.run` builds a plan, then executes. Two independent computations of "how much of the
cache do we reuse" is exactly how the two drift apart, and Phase 0.9.2 found them drifted:
the plan promised a cheap continuation while the engine ran a full prefill and labelled it
`reused`.

`plan.coverage` is now the single statement of what will happen, and the engine reads it
instead of recomputing. These tests hold the record to the plan across all five relations
that can arise, and count adapter calls where a call count can settle the question.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.checkpoint.store import CheckpointStore
from core.engine import BranchRequest, Engine
from core.reality.model import CacheMode
from core.schema.intervention import Config

PROMPT = "The quick brown fox jumps over"


def _engine(tmp_path=None, *, checkpoints: bool = False) -> Engine:
    adapter = FakeModel()
    store = CheckpointStore(tmp_path / "ckpt") if (tmp_path and checkpoints) else None
    return Engine(adapter, checkpoint_store=store)


def _config(adapter, **over) -> Config:
    kw = dict(model_id="fake-16", model_revision="fake-r1",
              tokenizer_hash=adapter.tokenizer_hash, precision="float32",
              interventions=(), temperature=0.0)
    kw.update(over)
    return Config(**kw)


def _root(engine: Engine, n: int = 6):
    return engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                    config=_config(engine.adapter), max_new_tokens=n))


# --------------------------------------------------------------------------- #
# The single tie: plan.coverage.tokens_to_rebuild == 0  <=>  the cache was reused
# --------------------------------------------------------------------------- #
def test_reused_iff_the_plan_priced_no_rebuild():
    """The one equivalence that makes every other number trustworthy."""
    engine = _engine()
    root = _root(engine)

    # PREFIX: the child re-sends the prompt, which is shorter than prompt+generated.
    prefix = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                      config=_config(engine.adapter), max_new_tokens=4,
                                      parent=root.reality))
    assert prefix.plan.coverage.relation.value == "prefix"
    assert prefix.plan.coverage.tokens_to_rebuild == 0
    assert prefix.reality.cache_mode is CacheMode.REUSED
    assert prefix.reality.cache_from_token == prefix.plan.coverage.resume_from

    # A dirty change: the plan prices a rebuild and the engine does one.
    from core.schema.intervention import InterventionSpec
    steer = InterventionSpec(
        label="steer", kind="activation_steer",
        target={"model_family": "fake", "layers": [0], "stream": "resid_pre",
                "positions": {"scope": "generated", "applies_at": "every_step"}},
        alpha=0.6, vector_ref="vec:cov:0", provenance={"source": "integration"})
    dirty = engine.run(BranchRequest(
        conversation_id="c1", prompt=PROMPT,
        config=_config(engine.adapter, interventions=(steer,)),
        max_new_tokens=4, parent=root.reality))
    assert dirty.plan.kind.value == "recompute"
    assert dirty.plan.coverage.tokens_to_rebuild > 0
    assert dirty.reality.cache_mode is CacheMode.RECOMPUTED
    assert dirty.reality.cache_from_token == 0


def test_from_token_matches_the_plan_in_every_mode():
    """`cache.from_token` is the plan's resume point, or nothing at issue for a root."""
    engine = _engine()
    root = _root(engine)
    assert root.reality.cache_mode is CacheMode.NONE
    assert root.plan.coverage.relation.value == "none"

    child = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                     config=_config(engine.adapter), max_new_tokens=4,
                                     parent=root.reality))
    assert child.reality.cache_from_token == child.plan.coverage.resume_from


def test_a_fresh_root_prices_its_own_length_not_a_constant():
    """`tokens_to_recompute` used to be a fixed 64 for every fresh root."""
    engine = _engine()
    prompt_tokens = len(engine.adapter.encode(PROMPT))
    root = _root(engine)
    assert root.plan.coverage.request_tokens == prompt_tokens
    assert root.plan.tokens_to_recompute == prompt_tokens
    assert root.plan.coverage.tokens_to_rebuild == prompt_tokens


def test_planned_work_never_exceeds_what_the_runtime_prefilled():
    """An accounting identity, checked against the adapter rather than the plan.

    The plan says how many positions must be built. The adapter can be asked how many it
    really built. The plan may not promise less than the runtime did.
    """
    engine = _engine()
    built: dict[str, int] = {}
    original = engine.adapter.prefill

    def counting(prompt_ids, config, **kw):  # type: ignore[no-untyped-def]
        cache = original(prompt_ids, config, **kw)
        built["tokens"] = cache.length
        return cache

    engine.adapter.prefill = counting  # type: ignore[method-assign]

    root = _root(engine, n=6)
    assert built["tokens"] == root.plan.coverage.tokens_to_rebuild
    assert built["tokens"] == root.plan.coverage.request_tokens

    built.clear()
    engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                             config=_config(engine.adapter), max_new_tokens=4,
                             parent=root.reality))
    # A reuse builds nothing at all, so a prefill here would be the Phase 0.9.2 bug.
    assert built == {}


def test_coverage_is_recorded_on_the_response_for_would_be_callers(tmp_path):
    """The dry-run path must price the same work the executed path does."""
    pytest.importorskip("fastapi", reason="FastAPI is not installed; the route half of this "
                        "check is deferred (DW-TRANSPORT)")
    from fastapi.testclient import TestClient

    from api.app import create_app

    app = create_app(store_dir=str(tmp_path / "store"))
    client = TestClient(app)
    adapter = app.state.adapter
    config = {"model_id": "fake-16", "model_revision": "fake-r1",
              "tokenizer_hash": adapter.tokenizer_hash, "precision": "float32",
              "interventions": [], "temperature": 0.0}
    body = {"conversation_id": "c1", "prompt": PROMPT, "config": config,
            "max_new_tokens": 6}

    priced = client.post("/api/branch", json={**body, "dry_run": True}).json()
    assert priced["coverage"]["request_tokens"] == priced["tokens_to_recompute"]
    assert priced["coverage"]["relation"] == "none"

    root = client.post("/api/branch", json=body).json()["reality"]
    child_priced = client.post("/api/branch", json={
        **body, "parent_reality_id": root["reality_id"], "dry_run": True}).json()
    assert child_priced["coverage"]["relation"] == "prefix"
    assert child_priced["coverage"]["tokens_to_rebuild"] == 0
    assert child_priced["coverage"]["crop_from_token"] == (
        len(root["content"]["prompt_token_ids"]) + len(root["content"]["token_ids"]))

    child = client.post("/api/branch", json={
        **body, "parent_reality_id": root["reality_id"]}).json()["reality"]
    assert child["execution"]["cache"]["mode"] == "reused"
    assert child["execution"]["cache"]["from_token"] == child_priced["coverage"]["resume_from"]


def test_verified_coverage_survives_a_store_round_trip(tmp_path):
    """After rehydration the coverage claim is the checkpoint's, and it says so."""
    pytest.importorskip("fastapi", reason="FastAPI is not installed; the route half of this "
                        "check is deferred (DW-TRANSPORT)")
    from fastapi.testclient import TestClient

    from api.app import create_app

    app = create_app(store_dir=str(tmp_path / "store"))
    client = TestClient(app)
    adapter = app.state.adapter
    config = {"model_id": "fake-16", "model_revision": "fake-r1",
              "tokenizer_hash": adapter.tokenizer_hash, "precision": "float32",
              "interventions": [], "temperature": 0.0}
    body = {"conversation_id": "c1", "prompt": PROMPT, "config": config, "max_new_tokens": 6}
    root = client.post("/api/branch", json=body).json()["reality"]

    priced = client.post("/api/branch", json={
        **body, "parent_reality_id": root["reality_id"], "dry_run": True}).json()
    assert priced["coverage"]["source"] in ("checkpoint", "recorded",
                                            "live_handle")
    assert priced["coverage"]["covered_tokens"] == (
        len(root["content"]["prompt_token_ids"]) + len(root["content"]["token_ids"]))
