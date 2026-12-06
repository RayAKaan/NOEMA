"""Phase 1.9: run lifecycle and cancellation, without a transport.

These tests pin the three things a later WebSocket layer must not get wrong: one run per
request, a cancel that is reported when it arrives *and* when it takes effect, and a finished
generation that is not thrown away because the user pressed Stop.
"""
from __future__ import annotations

import pytest

from core.errors import NoemaError
from core.streaming import (
    DuplicateRun,
    RunEventType,
    RunRegistry,
    RunStatus,
    iter_events,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1_700_000_000.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def types(registry: RunRegistry, run_id: str) -> list[str]:
    return [e["type"] for e in registry.events(run_id)]


def test_a_run_starts_with_one_started_event_and_sequence_zero():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k1")
    assert run.status is RunStatus.RUNNING
    assert run.events[0].seq == 0
    assert run.events[0].type is RunEventType.STARTED


def test_sequence_numbers_are_strictly_increasing():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k1")
    registry.progress(run.run_id, step=1, total=3)
    registry.progress(run.run_id, step=2, total=3)
    registry.finish(run.run_id, reality_id="r_1")
    seqs = [e["seq"] for e in registry.events(run.run_id)]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


def test_a_duplicate_request_does_not_start_a_second_run():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    registry.start(request_key="same")
    with pytest.raises(DuplicateRun) as excinfo:
        registry.start(request_key="same")
    assert excinfo.value.code == "DUPLICATE_REQUEST"
    assert registry.count() == 1


def test_the_same_request_may_run_again_once_the_first_has_finished():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    first = registry.start(request_key="same")
    registry.finish(first.run_id, reality_id="r_1")
    second = RunRegistry(clock=Clock(), id_factory=lambda: "run_2")
    run = second.start(request_key="same")
    assert run.status is RunStatus.RUNNING


def test_completion_publishes_and_reports_the_reality():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    published: list[str] = []
    run = registry.start(request_key="k")
    registry.finish(run.run_id, reality_id="r_1", publish=lambda: published.append("r_1"))
    assert published == ["r_1"]
    assert registry.get(run.run_id).status is RunStatus.COMPLETED
    assert types(registry, run.run_id)[-1] == RunEventType.COMPLETED.value


def test_a_cancel_arrives_then_takes_effect_and_says_both():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    assert registry.cancel(run.run_id) is True
    assert types(registry, run.run_id)[-1] == RunEventType.CANCEL_REQUESTED.value
    registry.finish(run.run_id, reality_id=None)
    assert types(registry, run.run_id)[-2:] == [RunEventType.CANCEL_REQUESTED.value,
                                                RunEventType.CANCELLED.value]
    assert registry.get(run.run_id).status is RunStatus.CANCELLED


def test_a_cancelled_run_that_produced_a_reality_still_publishes_it():
    """Stop is not an undo: work the machine already finished is not thrown away."""
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    published: list[str] = []
    run = registry.start(request_key="k")
    registry.cancel(run.run_id)
    registry.finish(run.run_id, reality_id="r_kept", publish=lambda: published.append("r_kept"))
    assert published == ["r_kept"]
    last = registry.events(run.run_id)[-1]
    assert last["type"] == RunEventType.CANCELLED.value
    assert last["published"] is True and last["reality_id"] == "r_kept"


def test_cancelling_a_finished_run_is_a_no_op():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    registry.finish(run.run_id, reality_id="r_1")
    assert registry.cancel(run.run_id) is False
    assert registry.get(run.run_id).status is RunStatus.COMPLETED


def test_cancelling_twice_emits_one_request_event():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    registry.cancel(run.run_id)
    registry.cancel(run.run_id)
    count = types(registry, run.run_id).count(RunEventType.CANCEL_REQUESTED.value)
    assert count == 1


def test_a_failure_is_reported_with_a_code_and_a_bounded_detail():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")

    class Boom(Exception):
        code = "ENGINE_ERROR"
        detail = "x" * 1000

    registry.fail(run.run_id, Boom())
    event = registry.events(run.run_id)[-1]
    assert event["type"] == RunEventType.FAILED.value
    assert event["code"] == "ENGINE_ERROR"
    assert len(event["detail"]) <= 400


def test_progress_after_finish_is_refused():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    registry.finish(run.run_id, reality_id="r_1")
    with pytest.raises(NoemaError):
        registry.progress(run.run_id, step=9)


def test_active_only_lists_unfinished_runs():
    registry = RunRegistry(clock=Clock(), id_factory=iter(["run_1", "run_2"]).__next__)
    first = registry.start(request_key="a")
    registry.start(request_key="b")
    registry.finish(first.run_id, reality_id="r_1")
    assert [r.run_id for r in registry.active()] == ["run_2"]


def test_events_replay_in_order():
    registry = RunRegistry(clock=Clock(), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    registry.progress(run.run_id, step=1, total=1)
    registry.finish(run.run_id, reality_id="r_1")
    replayed = list(iter_events(registry, run.run_id))
    assert [e["seq"] for e in replayed] == [0, 1, 2]
    assert replayed[-1]["type"] == "run.completed"
