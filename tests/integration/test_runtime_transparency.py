"""Phase 1.1 — the runtime-transparency document, and the defects it exposed.

Two jobs:

1. Pin the contract of `core.runtime.transparency`: planned and actual are separate,
   a missing fact is a stated absence, and `verification` is null unless something verified.
2. Keep the continuation regression honest. The audit for this phase found that the exact
   prompt the UI sends when a user continues a conversation was refused by the compiler and
   fully recomputed, because the parent's stored position digest was scoped to its *prompt*
   while the identity handed to the compiler spanned the whole cache. `TestUiContinuationReuses`
   below fails on that defect and passes on the fix.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.compiler.plan import PlanKind
from core.compiler.plan import plan as compile_plan
from core.engine import BranchRequest, Engine
from core.errors import CapabilityUnsupported
from core.reality.model import RelationType
from core.runtime.transparency import (
    describe_checkpoint,
    runtime_document,
    verify_reuse,
)
from core.schema.intervention import Config


# --------------------------------------------------------------------------- fixtures
def make_engine(**kwargs) -> Engine:
    return Engine(FakeModel(), **kwargs)


def config_for(adapter, *, interventions: tuple = (), temperature: float = 0.0) -> Config:
    caps = adapter.capabilities()
    return Config(model_id=caps["model_id"], model_revision=caps["revision"],
                  tokenizer_hash=adapter.tokenizer_hash, precision=caps["precision"],
                  interventions=interventions, temperature=temperature)


def run(engine, prompt: str, *, parent=None, relation=RelationType.ROOT, max_new_tokens=5):
    return engine.run(BranchRequest(
        conversation_id="conv-t", prompt=prompt, config=config_for(engine.adapter),
        max_new_tokens=max_new_tokens, parent=parent,
        relation=relation if parent is not None else RelationType.ROOT))


# --------------------------------------------------------------------------- planned vs actual
class TestPlannedVersusActual:
    def test_the_executed_plan_is_persisted_with_the_reality(self):
        engine = make_engine()
        result = run(engine, "the ocean city")
        plan = result.reality.executed_plan
        assert plan is not None, "a run must record what it was asked to do"
        assert plan["kind"] in ("reuse", "recompute", "reject")
        assert plan["coverage"] is not None
        assert plan["digest"].startswith("sha256:")

    def test_the_plan_survives_a_store_round_trip(self, tmp_path):
        """Without this, a reloaded Reality cannot distinguish planned from actual at all."""
        from store.reality_store import RealityStore

        store = RealityStore(tmp_path / "store")
        engine = make_engine()
        result = run(engine, "round trip")
        store.put(result.reality)

        reloaded = store.get(result.reality.reality_id)
        assert reloaded.executed_plan == result.reality.executed_plan
        assert reloaded.executed_plan["coverage"]["request_tokens"] == (
            result.reality.executed_plan["coverage"]["request_tokens"])

    def test_a_document_written_before_this_phase_loads_with_no_plan(self, tmp_path):
        """`None` means "not recorded". Reconstruct must not invent a plan."""
        from store.reality_store import RealityStore, reconstruct

        store = RealityStore(tmp_path / "store2")
        engine = make_engine()
        result = run(engine, "legacy document")
        store.put(result.reality)

        payload = result.reality.as_dict()
        payload.pop("executed_plan", None)  # as an older writer would have stored it
        old = reconstruct(payload)
        assert old.executed_plan is None
        doc = runtime_document(old, None, [])
        assert doc["planned"]["recorded"] is False
        assert doc["agreement"]["comparable"] is False
        assert "not recorded" in doc["sources"]["planned"]

    def test_actual_is_read_from_the_reality_not_from_the_plan(self):
        """A disagreement must be *reported*, never reconciled away."""
        engine = make_engine()
        result = run(engine, "mismatch probe")

        # Rewrite the persisted plan to claim a reuse that did not happen. The runtime record
        # is untouched, which is the situation this block exists to expose.
        result.reality.executed_plan = {
            "kind": "reuse", "from_token": 4, "reasons": ["no_change"], "disclosures": [],
            "digest": "sha256:" + "0" * 64, "tokens_to_recompute": 0,
            "estimated_cost_ms": 1.0, "analysis_from_token": None,
            "coverage": {"covered_tokens": 4, "request_tokens": 4, "relation": "exact",
                         "resume_from": 4, "tokens_to_rebuild": 0, "reusable_tokens": 4,
                         "crop_from_token": None, "source": "recorded"},
        }
        doc = runtime_document(result.reality, None, [])
        assert doc["actual"]["observed"] == "none"  # a root run touched no cache
        assert doc["agreement"]["agree"] is False
        assert "authoritative" in doc["agreement"]["explanation"]


# --------------------------------------------------------------------------- checkpoint states
class TestCheckpointStates:
    def test_no_checkpoint_is_a_stated_absence(self):
        engine = make_engine()
        result = run(engine, "no store")
        block = describe_checkpoint(result.reality, None, [])
        assert block["state"] == "absent"
        assert block["checkpoint_id"] is None
        assert block["explanation"]  # never a silent blank
        # Every checkpoint state carries `restorable`, so a client never has to guess what an
        # absent key means.
        assert block["restorable"] is False

    def test_a_durable_kv_checkpoint_reports_metadata_and_is_restorable(self, tmp_path):
        from core.checkpoint.store import CheckpointStore

        store = CheckpointStore(tmp_path / "ckpt")
        engine = make_engine(checkpoint_store=store, checkpoint_ttl_seconds=3600.0)
        result = run(engine, "durable cache")

        assert result.reality.checkpoint_id, "the engine must persist a checkpoint when given a store"
        block = describe_checkpoint(result.reality, store, result.events)
        assert block["state"] == "durable_kv_cache"
        assert block["kind"] == "kv_cache"
        assert block["restorable"] is True
        assert block["token_position"] == result.reality.token_history.total_len
        assert block["size_bytes"] > 0
        assert block["model_compatible"] is True
        assert block["config_compatible"] is True
        assert block["recorded_by_engine"] is True

    def test_a_checkpoint_id_with_no_record_is_unavailable_not_absent(self):
        """'absent' and 'lost' are different facts and must not render the same."""
        class FakeStore:
            def has(self, cid):
                return False

        engine = make_engine()
        result = run(engine, "dangling id")
        result.reality.checkpoint_id = "ckpt_deadbeefdeadbeefdeadbeef"
        block = describe_checkpoint(result.reality, FakeStore(), [])
        assert block["state"] == "unavailable"
        assert block["reason"] == "not_in_store"
        assert block["checkpoint_id"] == "ckpt_deadbeefdeadbeefdeadbeef"

    def test_a_metadata_only_checkpoint_is_never_labelled_restorable(self, tmp_path):
        from core.checkpoint.store import CheckpointStore

        store = CheckpointStore(tmp_path / "ckpt")
        engine = make_engine(checkpoint_store=store, checkpoint_ttl_seconds=3600.0)
        result = run(engine, "metadata only")
        meta = store.metadata(result.reality.checkpoint_id)

        from core.checkpoint.contract import CheckpointKind
        store._meta[meta.checkpoint_id] = type(meta)(
            **{**meta.__dict__, "kind": CheckpointKind.METADATA_ONLY})
        block = describe_checkpoint(result.reality, store, result.events)
        assert block["state"] == "metadata_only"
        assert block["restorable"] is False
        assert "not restorable" in block["state_detail"]

    def test_a_hidden_checkpoint_is_serialized_not_resumable(self, tmp_path):
        from core.checkpoint.store import CheckpointStore

        store = CheckpointStore(tmp_path / "ckpt")
        engine = make_engine(checkpoint_store=store, checkpoint_ttl_seconds=3600.0)
        result = run(engine, "hidden state")
        meta = store.metadata(result.reality.checkpoint_id)

        from core.checkpoint.contract import CheckpointKind
        store._meta[meta.checkpoint_id] = type(meta)(
            **{**meta.__dict__, "kind": CheckpointKind.HIDDEN})
        block = describe_checkpoint(result.reality, store, result.events)
        assert block["state"] == "hidden_serialized"
        assert block["restorable"] is False
        # The wording is the point: serialized is not restored.
        assert "restore is not implemented" in block["state_detail"]

    def test_a_persist_failure_is_a_typed_rejection(self):
        engine = make_engine()
        result = run(engine, "persist fails")
        events = [{"kind": "checkpoint.persist_failed", "reality_id": result.reality.reality_id,
                   "reason": "store_unwritable", "detail": "disk on fire"}]
        block = describe_checkpoint(result.reality, None, events)
        assert block["state"] == "rejected"
        assert block["reason"] == "store_unwritable"
        assert block["explanation"] == "disk on fire"


# --------------------------------------------------------------------------- verification
class TestVerification:
    def test_nothing_verifies_a_run_that_reused_nothing(self):
        engine = make_engine()
        result = run(engine, "root run")
        with pytest.raises(CapabilityUnsupported) as exc:
            verify_reuse(engine, result.reality)
        assert "nothing was reused" in str(exc.value)

    def test_verification_runs_and_says_what_it_compared(self):
        engine = make_engine()
        parent = run(engine, "the ocean city")
        prompt = "the ocean city" + (parent.reality.text or "")
        child = engine.run(BranchRequest(
            conversation_id="conv-t", prompt=prompt, config=config_for(engine.adapter),
            max_new_tokens=5, parent=parent.reality, relation=RelationType.FORK))

        assert child.reality.cache_mode.value == "reused", (
            "a continuation that sends exactly the cached sequence must reuse it")
        record = verify_reuse(engine, child.reality)
        assert record["kind"] == "verification.completed"
        assert record["recorded_tokens"] and record["clean_tokens"]
        assert isinstance(record["verified"], bool)
        # The stub cannot answer this question, and says so rather than reporting a bare
        # failure. The GPT-2 equivalent lives in tests/real.
        assert "stub adapter" in (record["caveat"] or "")

    def test_verification_is_reported_only_after_it_ran(self):
        engine = make_engine()
        parent = run(engine, "the ocean city")
        prompt = "the ocean city" + (parent.reality.text or "")
        child = engine.run(BranchRequest(
            conversation_id="conv-t", prompt=prompt, config=config_for(engine.adapter),
            max_new_tokens=5, parent=parent.reality, relation=RelationType.FORK))

        before = runtime_document(child.reality, None, child.events)
        assert before["verification"] is None, (
            "an unverified run must not carry a verification block")

        record = verify_reuse(engine, child.reality)
        after = runtime_document(child.reality, None, [*child.events, record])
        assert after["verification"] is not None
        assert after["verification"]["method"]


# --------------------------------------------------------------------------- the regression
class TestUiContinuationReuses:
    """The defect this phase found, pinned so it cannot come back.

    The UI continues a conversation by sending `parent prompt + parent generated text`, which
    is exactly the sequence the cache covers. That request must reuse the cache. It was
    refused as `context_diverged` and fully recomputed because the parent's stored
    `position_ids_digest` describes only its *prompt*, while the identity given to the
    compiler spans the whole cached sequence, and a differing digest at identical tokens is
    treated as a real divergence.
    """

    def test_the_exact_cached_sequence_is_planned_as_reuse(self):
        engine = make_engine()
        parent = run(engine, "the ocean city")
        prompt = "the ocean city" + (parent.reality.text or "")

        decision = compile_plan(engine.parent_state(parent.reality), config_for(engine.adapter),
                                engine.capabilities(),
                                requested_context=engine.context_for(prompt, "conv-t"))

        assert decision.kind is PlanKind.REUSE, (
            f"plan was {decision.kind.value} "
            f"({[r.value for r in decision.reasons]}); a continuation that reproduces the "
            f"cached sequence must reuse it")
        cov = decision.coverage
        assert cov.relation.value == "exact"
        assert cov.tokens_to_rebuild == 0
        assert cov.reusable_tokens == parent.reality.token_history.total_len
        assert cov.resume_from == parent.reality.token_history.total_len

    def test_the_runtime_resumes_at_the_end_of_the_cache(self):
        """The engine-level half of the fix; token equality is a real-model question.

        `FakeModel` derives its hidden state from the prompt length, so it cannot reproduce a
        clean prefill across different prompt lengths by construction. The GPT-2 equivalent -
        where a reused prefix produces token-identical output - is in tests/real.
        """
        engine = make_engine()
        parent = run(engine, "the ocean city")
        prompt = "the ocean city" + (parent.reality.text or "")
        child = engine.run(BranchRequest(
            conversation_id="conv-t", prompt=prompt, config=config_for(engine.adapter),
            max_new_tokens=5, parent=parent.reality, relation=RelationType.FORK))

        assert child.reality.cache_mode.value == "reused"
        assert child.reality.cache_from_token == parent.reality.token_history.total_len

    def test_a_genuinely_diverged_prompt_is_still_refused_for_reuse(self):
        """The fix must not turn the digest check off — only rescope it."""
        engine = make_engine()
        parent = run(engine, "the ocean city")
        decision = compile_plan(engine.parent_state(parent.reality), config_for(engine.adapter),
                                engine.capabilities(),
                                requested_context=engine.context_for(
                                    "the ocean city and the bells", "conv-t"))
        assert decision.kind is not PlanKind.REUSE
        assert decision.coverage.tokens_to_rebuild > 0


# --------------------------------------------------------------------------- document shape
class TestDocumentShape:
    def test_every_block_names_its_source(self):
        engine = make_engine()
        result = run(engine, "sources")
        doc = runtime_document(result.reality, None, result.events)
        for key in ("planned", "actual", "checkpoint", "verification", "sources", "notes",
                    "agreement", "events"):
            assert key in doc, f"{key} must be present so the client need not infer it"
        for key, value in doc["sources"].items():
            assert isinstance(value, str) and value, f"{key} must name its source"

    def test_events_are_filtered_to_this_reality(self):
        engine = make_engine()
        first = run(engine, "one")
        second = run(engine, "two")
        doc = runtime_document(second.reality, None, [*first.events, *second.events])
        kinds = [e["kind"] for e in doc["events"]]
        assert kinds, "a run must have recorded something"
        # No event may belong to the other reality: they are selected by id, not by order.
        assert all(e.get("reality_id") in (None, second.reality.reality_id)
                   for e in doc["events"])

# --------------------------------------------------------------------------- device metadata
class TestDeviceMetadata:
    """The Reality must not call a GPU run a CPU run.

    `execution.device.class` used to be hardcoded to "cpu" while `runtime.engine` said
    "cuda:0" in the same payload. That is the same class of defect as a hardcoded
    `simulated: True`: a claim about the run that the run itself contradicts.
    """

    def test_a_cuda_runtime_is_not_recorded_as_cpu(self):
        from core.reality.model import RuntimeIdentity

        runtime = RuntimeIdentity(adapter="hf_hooks", version="float16",
                                  engine="cuda:0", cuda="cuda:0")
        engine = Engine(FakeModel(), runtime=runtime)
        result = run(engine, "device metadata")
        assert result.reality.device.class_name == "cuda"
        assert result.reality.device.count == 1
        assert result.reality.runtime.cuda == "cuda:0"
        assert result.reality.as_dict()["execution"]["device"]["class"] == "cuda"

    def test_the_default_cpu_runtime_stays_cpu(self):
        engine = make_engine()
        result = run(engine, "cpu metadata")
        assert result.reality.device.class_name == "cpu"
        assert result.reality.device.count == 0
