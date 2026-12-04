"""Phase 1.9 — the wire format, tested without a framework."""
from __future__ import annotations

import json

from core.streaming import RunRegistry, RunStatus, iter_events, sse_frame, sse_stream


def _run():
    ticks = iter([1.0, 2.0, 3.0, 4.0])
    registry = RunRegistry(clock=lambda: next(ticks), id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    registry.progress(run.run_id, step=1, total=2)
    registry.finish(run.run_id, reality_id="r_1")
    return registry, run


def test_a_frame_has_the_event_name_the_data_line_and_a_blank_line():
    frame = sse_frame({"type": "run.started", "run_id": "run_1", "seq": 0})
    assert frame.startswith("event: run.started\ndata: ")
    assert frame.endswith("\n\n")


def test_the_data_line_is_json_that_parses_back_to_the_event():
    event = {"type": "run.progress", "run_id": "run_1", "seq": 1, "step": 1, "total": 2}
    _, data = sse_frame(event).split("\ndata: ")
    assert json.loads(data.strip()) == event


def test_the_data_line_carries_no_newlines_even_when_a_detail_has_one():
    frame = sse_frame({"type": "run.failed", "detail": "line one\nline two"})
    payload = frame.split("\ndata: ", 1)[1].strip()
    assert "\n" not in payload
    assert json.loads(payload)["detail"] == "line one\nline two"


def test_a_stream_replays_every_event_in_order_and_ends_terminally():
    registry, run = _run()
    frames = list(sse_stream(registry, run.run_id))
    assert len(frames) == 3
    types = [f.split("event: ")[1].split("\n")[0] for f in frames]
    assert types == ["run.started", "run.progress", "run.completed"]


def test_seqs_in_the_stream_match_the_registry():
    registry, run = _run()
    seqs = [json.loads(f.split("\ndata: ")[1])["seq"] for f in sse_stream(registry, run.run_id)]
    assert seqs == [e["seq"] for e in iter_events(registry, run.run_id)]


def test_an_unfinished_run_keeps_the_stream_open_with_a_frame():
    registry = RunRegistry(clock=lambda: 1.0, id_factory=lambda: "run_1")
    run = registry.start(request_key="k")
    frames = list(sse_stream(registry, run.run_id))
    assert frames[-1].startswith("event: run.waiting")
    assert registry.get(run.run_id).status is RunStatus.RUNNING
