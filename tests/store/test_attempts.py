"""Phase 1.12 T3/T4: durable attempts, retry identity, startup reconciliation.

Spec: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §9.4-§9.9.

The tests that matter are the crash windows: they are simulated by writing the exact partial
state a crash would leave (a `running` row with and without a persisted Reality, and a record
file the index does not know about), which is deterministic and needs no second process.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.errors import InvalidTransition
from core.schema.intervention import Config
from store.attempts import (
    AttemptInFlight,
    AttemptStatus,
    AttemptStore,
    AttemptUncertain,
    DuplicateAttempt,
    UncertainReason,
    attempt_key,
)
from store.reality_store import RealityStore


def config() -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
                  interventions=())


def engine() -> Engine:
    return Engine(FakeModel())


def request_kwargs(engine_obj: Engine, *, conversation: str = "c1") -> dict:
    """The fields §9.4 records, taken from a real resolved request."""
    result = engine_obj.run(BranchRequest(conversation_id=conversation, prompt="hello world",
                                          config=config(), max_new_tokens=4))
    reality = result.reality
    return {
        "conversation_id": conversation,
        "prompt_ids": reality.token_history.prompt_ids,
        "prompt_text": "hello world",
        "config_json": config().model_dump_json(),
        "label": "",
        "max_new_tokens": 4,
        "relation": "root",
        "guardrail_threshold": 0.4,
        "with_guardrail": True,
        "continuation": False,
        "model_id": "fake-16",
        "model_revision": "fake-r1",
        "tokenizer_hash": FakeModel().tokenizer_hash,
        "precision": "float32",
        "plan_digest": "digest-1",
    }, reality


@pytest.fixture()
def rig(tmp_path):
    engine_obj = engine()
    kwargs, reality = request_kwargs(engine_obj)
    store = RealityStore(tmp_path)
    attempts = AttemptStore(tmp_path)
    yield tmp_path, store, attempts, kwargs, reality
    attempts.close()
    store.close()


# ------------------------------------------------------------------ identity
def test_attempt_key_is_stable_and_order_independent():
    material = {"conversation_id": "c", "prompt_ids": [1, 2, 3], "label": "",
                "max_new_tokens": 4, "relation": "root", "config_json": "{}",
                "parent_reality_id": None, "parent_token_count": None,
                "guardrail_threshold": 0.4, "with_guardrail": True, "continuation": False,
                "model_id": "m", "model_revision": "r", "tokenizer_hash": "t",
                "precision": "float32"}
    shuffled = dict(reversed(list(material.items())))
    assert attempt_key(material) == attempt_key(shuffled)


def test_attempt_key_changes_with_the_request():
    base = {"conversation_id": "c", "prompt_ids": [1, 2], "label": "", "max_new_tokens": 4,
            "relation": "root", "config_json": "{}", "parent_reality_id": None,
            "parent_token_count": None, "guardrail_threshold": 0.4, "with_guardrail": True,
            "continuation": False, "model_id": "m", "model_revision": "r",
            "tokenizer_hash": "t", "precision": "float32"}
    assert attempt_key(base) != attempt_key({**base, "max_new_tokens": 5})
    assert attempt_key(base) != attempt_key({**base, "prompt_ids": [1, 3]})


def test_allow_duplicate_salts_the_key():
    base = {"conversation_id": "c", "prompt_ids": [1], "label": "", "max_new_tokens": 4,
            "relation": "root", "config_json": "{}", "parent_reality_id": None,
            "parent_token_count": None, "guardrail_threshold": 0.4, "with_guardrail": True,
            "continuation": False, "model_id": "m", "model_revision": "r",
            "tokenizer_hash": "t", "precision": "float32"}
    assert attempt_key(base) != attempt_key(base, allow_duplicate=True, now=1.0)


def test_a_retry_key_can_never_collide_with_the_attempt_it_retries(rig):
    """The retry is field-identical to its original; only the salt keeps them apart."""
    _, _, attempts, kwargs, _ = rig
    original = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(original.attempt_id, now=101.0)
    attempts.mark_failed(original.attempt_id, kind="ENGINE_ERROR", now=102.0)

    retry = attempts.create(**kwargs, retry_of_attempt_id=original.attempt_id, now=103.0)

    assert retry.attempt_key != original.attempt_key
    assert attempts.get(original.attempt_id).retried_by_attempt_id == retry.attempt_id
    assert retry.retry_of_attempt_id == original.attempt_id


# ------------------------------------------------------------------ lifecycle
def test_the_attempt_is_committed_before_the_run_starts(rig):
    path, _, attempts, kwargs, _ = rig
    created = attempts.create(**kwargs, now=100.0)
    # A second connection sees it immediately: the row is durable, not pending.
    other = AttemptStore(path)
    try:
        assert other.get(created.attempt_id).status is AttemptStatus.CREATED
    finally:
        other.close()


def test_a_duplicate_request_is_refused(rig):
    _, _, attempts, kwargs, _ = rig
    attempts.create(**kwargs, now=100.0)
    with pytest.raises(DuplicateAttempt) as excinfo:
        attempts.create(**kwargs, now=100.1)
    assert excinfo.value.code == "DUPLICATE_REQUEST"


def test_the_full_happy_path_transitions(rig):
    _, _, attempts, kwargs, reality = rig
    attempt = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(attempt.attempt_id, now=101.0)
    done = attempts.mark_succeeded(attempt.attempt_id, reality.reality_id, now=102.0)

    assert done.status is AttemptStatus.SUCCEEDED
    assert done.reality_id == reality.reality_id
    assert done.retryable is False
    assert attempts.by_reality(reality.reality_id).attempt_id == attempt.attempt_id


def test_a_faulted_run_is_recorded_as_failed_and_is_retryable(rig):
    _, _, attempts, kwargs, reality = rig
    attempt = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(attempt.attempt_id, now=101.0)
    failed = attempts.mark_failed(attempt.attempt_id, kind="ENGINE_ERROR", detail="boom",
                                  reality_id=reality.reality_id, now=102.0)
    assert failed.status is AttemptStatus.FAILED
    assert failed.fault_kind == "ENGINE_ERROR"
    assert failed.retryable is True


def test_a_settled_attempt_cannot_transition_again(rig):
    _, _, attempts, kwargs, reality = rig
    attempt = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(attempt.attempt_id, now=101.0)
    attempts.mark_succeeded(attempt.attempt_id, reality.reality_id, now=102.0)
    with pytest.raises(InvalidTransition):
        attempts.mark_failed(attempt.attempt_id, kind="LATE")


def test_retry_is_refused_while_an_earlier_attempt_is_unsettled(rig):
    _, _, attempts, kwargs, _ = rig
    original = attempts.create(**kwargs, now=100.0)
    with pytest.raises(AttemptInFlight):
        attempts.create(**kwargs, retry_of_attempt_id=original.attempt_id, now=101.0)

    attempts.mark_running(original.attempt_id, now=102.0)
    with pytest.raises(AttemptInFlight):
        attempts.create(**kwargs, retry_of_attempt_id=original.attempt_id, now=103.0)


def test_a_retry_of_an_uncertain_attempt_needs_a_human(rig):
    _, _, attempts, kwargs, _ = rig
    original = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(original.attempt_id, now=101.0)
    attempts.mark_uncertain(original.attempt_id, UncertainReason.ORPHAN_RECORD, now=102.0)

    with pytest.raises(AttemptUncertain) as excinfo:
        attempts.create(**kwargs, retry_of_attempt_id=original.attempt_id, now=103.0)
    assert excinfo.value.code == "ATTEMPT_UNCERTAIN"


def test_an_attempt_is_retried_at_most_once(rig):
    _, _, attempts, kwargs, _ = rig
    original = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(original.attempt_id, now=101.0)
    attempts.mark_failed(original.attempt_id, kind="ENGINE_ERROR", now=102.0)
    attempts.create(**kwargs, retry_of_attempt_id=original.attempt_id, now=103.0)

    with pytest.raises(AttemptInFlight):
        attempts.create(**kwargs, retry_of_attempt_id=original.attempt_id, now=104.0)


# -------------------------------------------------------------- reconciliation
def test_a_created_row_that_never_ran_becomes_a_retryable_failure(rig):
    path, _, attempts, kwargs, _ = rig
    attempt = attempts.create(**kwargs, now=100.0)

    outcomes = attempts.reconcile(realities_root=path, now=200.0)

    assert [o.reason for o in outcomes] == ["PROCESS_EXIT_BEFORE_START"]
    record = attempts.get(attempt.attempt_id)
    assert record.status is AttemptStatus.FAILED
    assert record.retryable is True


def test_a_run_that_persisted_before_the_status_update_is_adopted(rig):
    """Crash window 6: the record exists in the index, so nothing is regenerated."""
    path, store, attempts, kwargs, reality = rig
    store.put(reality)
    attempt = attempts.create(**kwargs, now=reality.created_at - 1)
    attempts.mark_running(attempt.attempt_id, now=reality.created_at - 0.5)

    outcomes = attempts.reconcile(realities_root=path, now=200.0)

    assert outcomes[0].reason == "ADOPTED"
    assert outcomes[0].adopted_reality_id == reality.reality_id
    record = attempts.get(attempt.attempt_id)
    assert record.status is AttemptStatus.SUCCEEDED
    assert record.reality_id == reality.reality_id


def test_a_run_that_persisted_nothing_is_a_retryable_failure(rig):
    path, _, attempts, kwargs, _ = rig
    attempt = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(attempt.attempt_id, now=101.0)

    outcomes = attempts.reconcile(realities_root=path, now=200.0)

    assert outcomes[0].reason == "PROCESS_EXIT_BEFORE_PERSIST"
    record = attempts.get(attempt.attempt_id)
    assert record.status is AttemptStatus.FAILED
    assert record.retryable is True


def test_the_put_gap_leaves_an_orphan_and_is_never_auto_adopted(rig):
    """Crash window 6b: the file was renamed into place, the index row was not written."""
    path, store, attempts, kwargs, reality = rig
    store.put(reality)
    attempt = attempts.create(**kwargs, now=reality.created_at - 1)
    attempts.mark_running(attempt.attempt_id, now=reality.created_at - 0.5)
    store._db.execute("DELETE FROM realities WHERE reality_id = ?", (reality.reality_id,))
    store._db.commit()

    outcomes = attempts.reconcile(realities_root=path, now=200.0)

    assert outcomes[0].status == "uncertain"
    assert outcomes[0].reason.startswith("ORPHAN_RECORD")
    record = attempts.get(attempt.attempt_id)
    assert record.uncertain_reason == UncertainReason.ORPHAN_RECORD.value
    assert record.retryable is False, "an orphan may already hold the user's output"


def test_two_possible_matches_are_reported_as_ambiguous(rig):
    path, store, attempts, kwargs, reality = rig
    duplicate = engine().run(BranchRequest(conversation_id="c1", prompt="hello world",
                                           config=config(), max_new_tokens=4)).reality
    store.put(reality)
    store.put(duplicate)
    assert reality.prompt_len == duplicate.prompt_len
    attempt = attempts.create(**kwargs, now=min(reality.created_at, duplicate.created_at) - 1)
    attempts.mark_running(attempt.attempt_id, now=100.0)

    outcomes = attempts.reconcile(realities_root=path, now=200.0)

    assert outcomes[0].reason == "AMBIGUOUS_MATCH"
    record = attempts.get(attempt.attempt_id)
    assert record.status is AttemptStatus.UNCERTAIN
    assert record.retryable is False


def test_reconciliation_is_idempotent(rig):
    path, _, attempts, kwargs, _ = rig
    attempt = attempts.create(**kwargs, now=100.0)
    attempts.reconcile(realities_root=path, now=200.0)
    before = attempts.get(attempt.attempt_id)

    assert attempts.reconcile(realities_root=path, now=300.0) == []
    assert attempts.get(attempt.attempt_id).status is before.status


def test_in_flight_and_unresolved_lists(rig):
    _, _, attempts, kwargs, _ = rig
    running = attempts.create(**kwargs, now=100.0)
    attempts.mark_running(running.attempt_id, now=101.0)
    uncertain = attempts.create(**kwargs, allow_duplicate=True, now=102.0)
    attempts.mark_running(uncertain.attempt_id, now=103.0)
    attempts.mark_uncertain(uncertain.attempt_id, UncertainReason.AMBIGUOUS_MATCH, now=104.0)

    assert [r.attempt_id for r in attempts.in_flight()] == [running.attempt_id]
    assert len(attempts.unresolved()) == 2
    assert attempts.in_flight("other-conversation") == ()


def test_the_record_carries_the_attempt_identity_fields(rig):
    _, _, attempts, kwargs, _ = rig
    attempt = attempts.create(**kwargs, now=100.0)
    payload = attempt.as_dict()
    for key in ("attempt_id", "conversation_id", "parent_reality_id", "prompt_len", "label",
                "status", "retryable", "plan_digest"):
        assert key in payload
    assert payload["prompt_len"] == len(kwargs["prompt_ids"])
    assert "prompt_text" not in payload, "the recorded prompt is not echoed to the UI"
