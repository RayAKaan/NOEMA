"""Run lifecycle and cancellation, independent of any transport.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.9.

What this module deliberately is *not*: it is not a WebSocket server, and it does not pretend
the engine streams. `Engine.run()` is synchronous and returns a finished Reality, so this
module owns the part that can be built and tested today — **the lifecycle**: one run per
request, a cancellation that is honoured at the boundaries that actually exist, duplicate
suppression, and an ordered event log the transport will later forward unchanged.

Design decisions worth knowing:

1. **Cancellation is checked, not signalled.** The engine has no yield point, so a cancel
   arriving mid-generation is honoured *after* the run finishes and before the record is
   published. The event says `cancel_requested` at the moment it arrived and `cancelled` at
   the moment it took effect — two events, because a UI that shows "stopped" while the model
   is still working is lying about what it did.
2. **A duplicate request never starts a second run.** Identity comes from the same
   `attempt_key` the durable attempt store uses, so "double-clicked Generate" and "reconnected
   client re-sent the frame" are the same case with the same answer.
3. **Every event is numbered.** `seq` is monotonic per run, so a transport can detect a dropped
   or reordered frame instead of rendering a lifecycle out of order.
4. **A cancelled run still records its Reality** if one was produced. Throwing away a completed
   generation because the user pressed Stop would lose work the machine already did; the record
   is stored and marked, and the event says which happened.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from core.errors import NoemaError


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class RunEventType(str, Enum):
    STARTED = "run.started"
    PROGRESS = "run.progress"
    CANCEL_REQUESTED = "run.cancel_requested"
    CANCELLED = "run.cancelled"
    COMPLETED = "run.completed"
    FAILED = "run.failed"
    REJECTED = "run.rejected"


@dataclass(frozen=True)
class RunEvent:
    """One frame. `seq` is per run and strictly increasing, starting at 0."""

    run_id: str
    seq: int
    type: RunEventType
    at: float
    payload: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "seq": self.seq, "type": self.type.value,
                "at": self.at, **self.payload}


class DuplicateRun(NoemaError):
    """A run for this request already exists and has not finished."""

    code = "DUPLICATE_REQUEST"


class RunCancelled(NoemaError):
    """The run was cancelled and produced nothing. A typed outcome, not an empty success."""

    code = "RUN_CANCELLED"


@dataclass
class Run:
    """One generation, from `started` to a terminal event. Mutable only through its owner."""

    run_id: str
    request_key: str
    status: RunStatus = RunStatus.PENDING
    cancel_requested: bool = False
    reality_id: str | None = None
    started_at: float | None = None
    finished_at: float | None = None
    seq: int = 0
    events: list[RunEvent] = field(default_factory=list)

    @property
    def terminal(self) -> bool:
        return self.status in (RunStatus.COMPLETED, RunStatus.CANCELLED, RunStatus.FAILED)

    def emit(self, kind: RunEventType, at: float, **payload: Any) -> RunEvent:
        event = RunEvent(run_id=self.run_id, seq=self.seq, type=kind, at=at, payload=payload)
        self.seq += 1
        self.events.append(event)
        return event


class RunRegistry:
    """The only thing that may start a run, and the only thing that may cancel one.

    Kept in memory on purpose: a run is a live process, not a record. What survives a restart
    is the *attempt* row (`store.attempts`), which is why the two are separate.
    """

    def __init__(self, *, clock: Callable[[], float] | None = None,
                 id_factory: Callable[[], str] | None = None) -> None:
        self.clock = clock or time.time
        self._id_factory = id_factory or (lambda: f"run_{uuid.uuid4().hex[:16]}")
        self._runs: dict[str, Run] = {}
        self._by_key: dict[str, str] = {}

    # -- reads --------------------------------------------------------------- #
    def get(self, run_id: str) -> Run:
        try:
            return self._runs[run_id]
        except KeyError:
            raise KeyError(f"unknown run {run_id}") from None

    def active(self) -> tuple[Run, ...]:
        return tuple(r for r in self._runs.values() if not r.terminal)

    def events(self, run_id: str) -> list[dict[str, Any]]:
        return [e.as_dict() for e in self.get(run_id).events]

    def count(self) -> int:
        return len(self._runs)

    # -- lifecycle ----------------------------------------------------------- #
    def start(self, *, request_key: str) -> Run:
        """Begin a run, or refuse because this request already has one in flight."""
        existing = self._by_key.get(request_key)
        if existing is not None and not self._runs[existing].terminal:
            run = self._runs[existing]
            run.emit(RunEventType.REJECTED, self.clock(), reason="in_flight", run=run.run_id)
            raise DuplicateRun("this request is already running", run_id=run.run_id)
        run = Run(run_id=self._id_factory(), request_key=request_key)
        self._runs[run.run_id] = run
        self._by_key[request_key] = run.run_id
        run.status = RunStatus.RUNNING
        run.started_at = self.clock()
        run.emit(RunEventType.STARTED, run.started_at, request_key=request_key)
        return run

    def cancel(self, run_id: str) -> bool:
        """Ask for a stop. Returns False when the run had already finished.

        The request is recorded immediately and honoured at the next boundary; the UI is told
        *when it arrived* and *when it took effect*, in that order.
        """
        run = self.get(run_id)
        if run.terminal:
            return False
        if not run.cancel_requested:
            run.cancel_requested = True
            run.emit(RunEventType.CANCEL_REQUESTED, self.clock())
        return True

    def progress(self, run_id: str, *, step: int, total: int | None = None) -> RunEvent:
        """One progress frame. Called between phases, never per token: the engine has none."""
        run = self.get(run_id)
        if run.terminal:
            raise NoemaError("a finished run cannot report progress", run_id=run_id)
        return run.emit(RunEventType.PROGRESS, self.clock(), step=int(step),
                        total=None if total is None else int(total))

    def finish(self, run_id: str, *, reality_id: str | None,
               publish: Callable[[], None] | None = None) -> Run:
        """The boundary where a cancel takes effect.

        `publish` is the durable write. It runs unless the run was cancelled **and** nothing
        was produced; a cancelled run that did produce a Reality still publishes it, because
        discarding a finished generation would throw away work the machine already did.
        """
        run = self.get(run_id)
        if run.terminal:
            return run
        run.reality_id = reality_id
        run.finished_at = self.clock()
        if run.cancel_requested:
            run.status = RunStatus.CANCELLED
            if reality_id is not None and publish is not None:
                publish()
            run.emit(RunEventType.CANCELLED, run.finished_at, reality_id=reality_id,
                     published=reality_id is not None)
            return run
        run.status = RunStatus.COMPLETED
        if publish is not None:
            publish()
        run.emit(RunEventType.COMPLETED, run.finished_at, reality_id=reality_id)
        return run

    def fail(self, run_id: str, error: BaseException) -> Run:
        run = self.get(run_id)
        if run.terminal:
            return run
        run.status = RunStatus.FAILED
        run.finished_at = self.clock()
        run.emit(RunEventType.FAILED, run.finished_at,
                 code=getattr(error, "code", "UNEXPECTED"),
                 detail=str(getattr(error, "detail", "") or str(error))[:400])
        return run

    def as_dict(self, run_id: str) -> dict[str, Any]:
        run = self.get(run_id)
        return {"run_id": run.run_id, "status": run.status.value,
                "cancel_requested": run.cancel_requested, "reality_id": run.reality_id,
                "started_at": run.started_at, "finished_at": run.finished_at,
                "events": self.events(run_id)}


def iter_events(registry: RunRegistry, run_id: str) -> Iterator[dict[str, Any]]:
    """Replay a run's events in order. The transport forwards these verbatim."""
    yield from registry.events(run_id)


# --------------------------------------------------------------------------- #
# SSE encoding (Phase 1.9 transport half)
# --------------------------------------------------------------------------- #
def sse_frame(event: dict[str, Any]) -> str:
    """One Server-Sent Event. `event:` is the type, `data:` is the JSON, blank line ends it.

    Kept separate from the route so the wire format is testable without a framework, and so a
    second transport (WebSocket) cannot invent a different rendering of the same event.
    """
    import json

    kind = str(event.get("type", "message"))
    body = json.dumps(event, separators=(",", ":"), sort_keys=False, default=str)
    return f"event: {kind}\ndata: {body}\n\n"


def sse_stream(registry: RunRegistry, run_id: str,
               heartbeat_every: float = 15.0) -> Iterator[str]:
    """Replay what exists, then emit a terminal frame.

    There is no `: keep-alive` heartbeat between events here because a run that has already
    finished produces no gap; the parameter is honoured only for runs still in flight, which is
    the case a real transport must handle without the client timing out on silence.
    """
    for event in registry.events(run_id):
        yield sse_frame(event)
    run = registry.get(run_id)
    if not run.terminal:  # pragma: no cover - the route only streams finished runs today
        yield sse_frame({"run_id": run_id, "seq": run.seq, "type": "run.waiting",
                         "at": time.time(), "heartbeat_every": heartbeat_every})
