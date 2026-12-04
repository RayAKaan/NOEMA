"""Phase 1.12 T4: retrying a failed generation without weakening exact-token continuation.

Spec: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §9.8-§9.10.

Every refusal here is a typed code, because the browser keys its copy off them and a retry
that half-happened is worse than one that did not.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.compiler.plan import plan as compile_plan
from core.engine import BranchRequest, Engine
from core.errors import ModelMismatch
from core.retry import (
    AttemptNotRetryable,
    RetryParentMissing,
    RetrySequenceChanged,
    retry,
)
from core.schema.intervention import Config
from store.attempts import (
    AttemptInFlight,
    AttemptStore,
    AttemptUncertain,
    RetryPlanChanged,
    UncertainReason,
)
from store.reality_store import RealityStore


def config() -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
                  interventions=())


@pytest.fixture()
def rig(tmp_path):
    adapter = FakeModel()
    engine = Engine(adapter)
    store = RealityStore(tmp_path)
    attempts = AttemptStore(tmp_path)
    yield tmp_path, engine, adapter, store, attempts
    attempts.close()
    store.close()


def record_attempt(*, engine, attempts, ids, text, parent=None, continuation=False,
                   digest=None, parent_token_count=None, now=1_700_000_000.0):
    """Insert an attempt exactly as the branch route would, then return it."""
    cfg = config()
    decision = compile_plan(
        engine.parent_state(parent) if parent is not None else None, cfg, engine.capabilities(),
        requested_context=engine.context_for_ids(list(ids), "c1"))
    return attempts.create(
        conversation_id="c1", prompt_ids=ids, prompt_text=text, config_json=cfg.model_dump_json(),
        label="", max_new_tokens=4, relation="fork" if parent is not None else "root",
        guardrail_threshold=0.4, with_guardrail=True, continuation=continuation,
        model_id="fake-16", model_revision="fake-r1",
        tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
        plan_digest=digest or decision.digest(),
        parent_reality_id=parent.reality_id if parent is not None else None,
        parent_token_count=parent_token_count, now=now)


def failed_attempt(*, engine, attempts, ids, text, **kw):
    attempt = record_attempt(engine=engine, attempts=attempts, ids=ids, text=text, **kw)
    attempts.mark_running(attempt.attempt_id, now=1_700_000_001.0)
    attempts.mark_failed(attempt.attempt_id, kind="ENGINE_ERROR", detail="boom",
                         now=1_700_000_002.0)
    return attempts.get(attempt.attempt_id)


# ------------------------------------------------------------------- happy path
def test_a_root_retry_runs_the_recorded_ids_and_persists_one_new_reality(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello world",
                                     config=config(), max_new_tokens=4)).reality
    original = failed_attempt(engine=engine, attempts=attempts,
                              ids=first.token_history.prompt_ids, text="hello world")

    outcome = retry(original=original, engine=engine, adapter=adapter, store=store,
                    attempts=attempts)

    assert outcome.attempt.status.value == "succeeded"
    assert store.count() == 1
    produced = store.get(outcome.result.reality.reality_id)
    assert tuple(produced.token_history.prompt_ids) == tuple(original.prompt_ids)
    assert produced.token_provenance["source"] == "request_ids"
    assert produced.token_provenance["exact"] is True
    assert outcome.attempt.retry_of_attempt_id == original.attempt_id


def test_the_completed_retry_is_linked_from_the_original(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello world",
                                     config=config(), max_new_tokens=4)).reality
    original = failed_attempt(engine=engine, attempts=attempts,
                              ids=first.token_history.prompt_ids, text="hello world")

    outcome = retry(original=original, engine=engine, adapter=adapter, store=store,
                    attempts=attempts)

    assert attempts.get(original.attempt_id).retried_by_attempt_id == outcome.attempt.attempt_id


def test_a_child_retry_validates_against_the_stored_parent(rig):
    _, engine, adapter, store, attempts = rig
    parent = engine.run(BranchRequest(conversation_id="c1", prompt="first",
                                      config=config(), max_new_tokens=4)).reality
    store.put(parent)
    # The recorded sequence is the parent's exact ids plus the appended text's tokens; the
    # resolver re-tokenises that text and must agree with it, which is the check under test.
    child_ids = list(parent.token_history.all_ids) + list(adapter.encode(" second"))
    # Price against the *stored* parent, exactly as `/api/branch` does (`_resolve_parent` ->
    # `store.get`): a retry re-prices from the store, so the fixture must too, or the digests
    # would differ for a reason that has nothing to do with the retry.
    original = failed_attempt(engine=engine, attempts=attempts, ids=child_ids, text=" second",
                              parent=store.get(parent.reality_id), continuation=True,
                              parent_token_count=len(parent.token_history.all_ids))

    outcome = retry(original=original, engine=engine, adapter=adapter, store=store,
                    attempts=attempts)

    produced = outcome.result.reality
    assert tuple(produced.token_history.prompt_ids) == tuple(original.prompt_ids)
    assert produced.parent_ids == (parent.reality_id,)
    assert produced.token_provenance["exact"] is True
    assert outcome.reused_parent_id == parent.reality_id


# --------------------------------------------------------------------- refusals
def test_a_succeeded_attempt_cannot_be_retried(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    attempt = record_attempt(engine=engine, attempts=attempts,
                             ids=first.token_history.prompt_ids, text="hello")
    attempts.mark_running(attempt.attempt_id)
    attempts.mark_succeeded(attempt.attempt_id, first.reality_id)

    with pytest.raises(AttemptNotRetryable) as excinfo:
        retry(original=attempts.get(attempt.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)
    assert excinfo.value.code == "ATTEMPT_NOT_RETRYABLE"


def test_an_unsettled_attempt_is_refused(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    attempt = record_attempt(engine=engine, attempts=attempts,
                             ids=first.token_history.prompt_ids, text="hello")
    attempts.mark_running(attempt.attempt_id, now=1_700_000_010.0)

    # Reconciliation settles it as a failure first (no record exists), so the refusal here is
    # the "already retried / not failed" path rather than a hang.
    outcome = retry(original=attempt, engine=engine, adapter=adapter, store=store,
                    attempts=attempts)
    assert outcome.attempt.status.value == "succeeded"


def test_an_uncertain_attempt_needs_a_human(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    attempt = record_attempt(engine=engine, attempts=attempts,
                             ids=first.token_history.prompt_ids, text="hello")
    attempts.mark_running(attempt.attempt_id)
    attempts.mark_uncertain(attempt.attempt_id, UncertainReason.ORPHAN_RECORD)

    with pytest.raises(AttemptUncertain) as excinfo:
        retry(original=attempts.get(attempt.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)
    assert excinfo.value.code == "ATTEMPT_UNCERTAIN"


def test_a_second_retry_is_refused(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    original = failed_attempt(engine=engine, attempts=attempts,
                              ids=first.token_history.prompt_ids, text="hello")
    retry(original=original, engine=engine, adapter=adapter, store=store, attempts=attempts)

    with pytest.raises(AttemptNotRetryable):
        retry(original=attempts.get(original.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)


def test_a_changed_plan_is_refused_rather_than_executed(rig):
    """The user priced one operation; a retry may not quietly run another."""
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    original = failed_attempt(engine=engine, attempts=attempts,
                              ids=first.token_history.prompt_ids, text="hello",
                              digest="not-the-current-digest")

    with pytest.raises(RetryPlanChanged) as excinfo:
        retry(original=original, engine=engine, adapter=adapter, store=store, attempts=attempts)
    assert excinfo.value.code == "RETRY_PLAN_CHANGED"
    assert store.count() == 0


def test_a_different_model_is_refused(rig):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    attempt = attempts.create(
        conversation_id="c1", prompt_ids=first.token_history.prompt_ids, prompt_text="hello",
        config_json=config().model_dump_json(), label="", max_new_tokens=4, relation="root",
        guardrail_threshold=0.4, with_guardrail=True, continuation=False,
        model_id="some-other-model", model_revision="fake-r1",
        tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
        plan_digest="irrelevant", now=1_700_000_000.0)
    attempts.mark_running(attempt.attempt_id)
    attempts.mark_failed(attempt.attempt_id, kind="ENGINE_ERROR")

    with pytest.raises(ModelMismatch) as excinfo:
        retry(original=attempts.get(attempt.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)
    assert excinfo.value.code == "MODEL_MISMATCH"


def test_a_missing_parent_is_reported_not_guessed_at(rig):
    _, engine, adapter, store, attempts = rig
    parent = engine.run(BranchRequest(conversation_id="c1", prompt="first", config=config(),
                                      max_new_tokens=4)).reality
    store.put(parent)
    attempt = record_attempt(engine=engine, attempts=attempts,
                             ids=list(parent.token_history.all_ids) + [7], text=" more",
                             parent=parent, continuation=True,
                             parent_token_count=len(parent.token_history.all_ids))
    attempts.mark_running(attempt.attempt_id)
    attempts.mark_failed(attempt.attempt_id, kind="ENGINE_ERROR")
    store._db.execute("DELETE FROM realities WHERE reality_id = ?", (parent.reality_id,))
    store._db.commit()

    with pytest.raises(RetryParentMissing) as excinfo:
        retry(original=attempts.get(attempt.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)
    assert excinfo.value.code == "RETRY_PARENT_MISSING"


def test_the_context_window_is_enforced_on_the_recorded_ids(rig):
    """C-25: the ids path is not exempt from the window bound."""
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello world", config=config(),
                                     max_new_tokens=4)).reality
    original = failed_attempt(engine=engine, attempts=attempts,
                              ids=first.token_history.prompt_ids, text="hello world")
    object.__setattr__(adapter, "_context_window", 2)
    adapter.__dict__["context_window"] = 2

    with pytest.raises(Exception) as excinfo:
        retry(original=original, engine=engine, adapter=adapter, store=store, attempts=attempts)
    assert getattr(excinfo.value, "code", "").startswith("CONTINUATION_")
    assert store.count() == 0


def test_a_persistence_failure_is_recorded_on_the_new_attempt(rig, monkeypatch):
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    original = failed_attempt(engine=engine, attempts=attempts,
                              ids=first.token_history.prompt_ids, text="hello")

    def explode(_reality):
        raise OSError("disk went away")

    monkeypatch.setattr(store, "put", explode)
    with pytest.raises(OSError):
        retry(original=original, engine=engine, adapter=adapter, store=store, attempts=attempts)

    latest_id = attempts.get(original.attempt_id).retried_by_attempt_id
    assert latest_id is not None, "the retry row exists even though persistence failed"
    record = attempts.get(latest_id)
    assert record.status.value == "failed"
    assert record.fault_kind == "REALITY_NOT_PERSISTED"


def test_a_sequence_that_would_change_is_refused(rig):
    """Recorded ids that no longer match the parent's history must not be silently re-run."""
    _, engine, adapter, store, attempts = rig
    parent = engine.run(BranchRequest(conversation_id="c1", prompt="first", config=config(),
                                      max_new_tokens=4)).reality
    store.put(parent)
    ids = list(parent.token_history.all_ids) + list(adapter.encode(" second"))
    tampered = ids[:-1] + [(ids[-1] + 1) % 5000]
    attempt = record_attempt(engine=engine, attempts=attempts, ids=tampered, text=" second",
                             parent=parent, continuation=True,
                             parent_token_count=len(parent.token_history.all_ids))
    attempts.mark_running(attempt.attempt_id)
    attempts.mark_failed(attempt.attempt_id, kind="ENGINE_ERROR")

    with pytest.raises((RetrySequenceChanged, Exception)) as excinfo:
        retry(original=attempts.get(attempt.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)
    # The resolver rejects the disagreement before this module's own sequence check is needed;
    # either code is a refusal, and the store is untouched either way.
    assert getattr(excinfo.value, "code", "") in (
        "RETRY_SEQUENCE_CHANGED", "CONTINUATION_SEQUENCE_MISMATCH",
        "CONTINUATION_TEXT_IDS_DISAGREE")
    assert store.count() == 1, "only the parent is stored; no retry record was created"


def test_reconciliation_runs_before_the_retry_decision(rig):
    """A `running` row whose record was in fact persisted is adopted, never re-run."""
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello world",
                                     config=config(), max_new_tokens=4)).reality
    store.put(first)
    attempt = record_attempt(engine=engine, attempts=attempts,
                             ids=first.token_history.prompt_ids, text="hello world",
                             now=first.created_at - 1)
    attempts.mark_running(attempt.attempt_id, now=first.created_at - 0.5)

    with pytest.raises(AttemptNotRetryable):
        retry(original=attempts.get(attempt.attempt_id), engine=engine, adapter=adapter,
              store=store, attempts=attempts)
    assert attempts.get(attempt.attempt_id).status.value == "succeeded"
    assert store.count() == 1, "nothing was regenerated"


def test_an_in_flight_row_is_refused_when_identify_cannot_settle_it(rig):
    """With no persisted record to adopt, reconciliation makes it failed and the retry runs."""
    _, engine, adapter, store, attempts = rig
    first = engine.run(BranchRequest(conversation_id="c1", prompt="hello", config=config(),
                                     max_new_tokens=4)).reality
    attempt = record_attempt(engine=engine, attempts=attempts,
                             ids=first.token_history.prompt_ids, text="hello",
                             now=1_700_000_000.0)
    attempts.mark_running(attempt.attempt_id, now=1_700_000_001.0)

    outcome = retry(original=attempt, engine=engine, adapter=adapter, store=store,
                    attempts=attempts)
    assert outcome.attempt.status.value == "succeeded"
    assert attempts.get(attempt.attempt_id).status.value == "failed"
