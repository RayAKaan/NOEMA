"""A model-free stand-in for the LAYA decision service, built from the pinned release's own app.

Why this exists: the pinned service is `laya[serve]` 0.5.6, and the only way to check NOEMA's
adapter against it is to run *that* code. Importing it needs no weights — `create_app(router=...)`
accepts an injected router — so a fake checkpoint can be seated in a real `laya.router.Router`
and the real FastAPI app can serve the real `/health` and `/v1/systemone` routes over a socket.
Everything except the forward pass is upstream's: request validation, the size and surrogate
limits, the auth check, the JEV projection, `Server-Timing`, and the 503 admission gate.

What it is not: a measurement. A stub answers instantly from a table, so any latency or accuracy
produced against it describes the plumbing, not LAYA. Every number that involves this file is
labelled `rehearsal` where it is reported, and `experiments/laya/rehearse.py` never writes a
result file.

Usage (from the repository root, with `laya` importable):

    PYTHONPATH=.venv-laya/lib/python3.13/site-packages \\
        python3 experiments/laya/stub_service.py --port 8731 --alias english
    PYTHONPATH=.venv-laya/lib/python3.13/site-packages \\
        python3 experiments/laya/stub_service.py --port 8731 --delay-ms 40 --mode truncate
    PYTHONPATH=.venv-laya/lib/python3.13/site-packages \\
        python3 experiments/laya/stub_service.py --port 8731 --oracle \\
            experiments/laya/interaction_intent_independent.jsonl

Modes, all of them contract states the adapter must survive:

    choice     a well-formed choice answer (default)
    truncate   the same, with `usage.truncated` set and `state_tokens_dropped > 0`
    abstain    an answer carrying `abstain: true` (a Vega-engine field, sent on purpose)
    empty      a service with no checkpoint resident (`loaded: []`)
    busy       every decision answered 503, as the admission gate does under load
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

QUESTION_ID = "interaction_intent"


def _require_laya() -> None:
    try:
        import laya.serve  # noqa: F401
    except Exception as exc:  # pragma: no cover - environment guard
        raise SystemExit(
            "stub: `laya` is not importable from this interpreter.\n"
            "      install the pinned release first (services/laya/requirements.lock), or run with\n"
            "      PYTHONPATH=.venv-laya/lib/python3.13/site-packages\n"
            f"      ({type(exc).__name__}: {exc})")


# --------------------------------------------------------------------------- answers
def choice_answer(label: str, labels: Sequence[str], *, top: float = 0.82,
                  abstain: bool = False) -> dict[str, Any]:
    """A Jev-shaped answer. `top` is the mass on `label`; the rest is spread evenly.

    Not a distribution a model produced — a fixed, reproducible shape so a rehearsal run is
    deterministic and any variation in the harness is the harness's own.
    """
    others = [name for name in labels if name != label]
    rest = (1.0 - top) / len(others) if others else 0.0
    answer: dict[str, Any] = {
        "type": "choice",
        "choice": label,
        "probabilities": {label: round(top, 4), **{name: round(rest, 4) for name in others}},
        "confidence": round(top, 4),
        "answer_confidence": round(top, 4),
    }
    if abstain:
        answer["abstain"] = True
    return answer


def oracle_answer(state: Mapping[str, Any], table: Mapping[str, str],
                  labels: Sequence[str]) -> dict[str, Any]:
    """Answer with the dataset's own label for this request, when there is one.

    This is how a rehearsal gets a *non-trivial* answer stream without weights: the label comes
    from the dataset, so the harness's scoring path is exercised with both hits and misses. It
    proves nothing about LAYA and the table is keyed by `user_request`, which the taxonomy
    deliberately allows to carry two labels across states (see `validate()` in build_dataset),
    so a request with more than one expected label yields a miss no model could avoid.
    """
    request = str(state.get("user_request", ""))
    label = table.get(request)
    if label is None:
        return choice_answer(labels[0], labels, top=0.5)
    return choice_answer(label, labels)


# --------------------------------------------------------------------------- fake router
class FakeCheckpoint:
    """The two attributes the service reads off a resident agent."""

    def __init__(self, alias: str, revision: str | None) -> None:
        self.model_id = alias
        self.model_id_or_path = alias
        self.subfolder = None
        self.device = "cpu"           # `agent_device` accepts a string; see its docstring
        self.revision = revision


def build_router(*, alias: str, revision: str | None, answer_for: Callable[[Mapping[str, Any]],
                                                                        dict[str, Any]],
                 resident: bool = True, delay_s: float = 0.0,
                 busy: bool = False, truncate: bool = False) -> Any:
    """A real `laya.router.Router` with a fake checkpoint seated in it.

    `predict` is replaced, not the router class: `Router.loaded`, `loaded_revisions`, `resolve`
    and every health accessor stay upstream's own code.
    """
    _require_laya()
    from laya.router import Router

    router = Router(device="cpu")
    if resident:
        checkpoint = FakeCheckpoint(alias, revision)
        router._agents = {alias: checkpoint}      # noqa: SLF001 - the service reads these
        router._order = [alias]

    def predict(state: Any, questions: Mapping[str, Any], model: str | None = None,
                **kwargs: Any) -> dict[str, Any]:
        if busy:
            raise _busy()
        if not resident:
            raise _nothing_resident()
        if delay_s:
            time.sleep(delay_s)
        question_ids = list(questions) if isinstance(questions, Mapping) else []
        answers = {}
        for question_id in question_ids:
            if question_id == QUESTION_ID:
                answers[question_id] = answer_for(state if isinstance(state, Mapping) else {})
            else:
                answers[question_id] = choice_answer(question_ids[0], [question_id])
        dropped = 137 if truncate else 0
        usage = {"input_tokens": 0, "output_tokens": 0, "state_tokens": dropped,
                 "state_tokens_used": 0, "state_tokens_dropped": dropped,
                 "truncated": bool(truncate)}
        result: dict[str, Any] = {"model": model or alias, "answers": answers, "usage": usage}
        result["routing"] = {"stub": True, "rehearsal": True}
        return result

    router.predict = predict                       # type: ignore[method-assign]

    if busy:
        def _raise_busy(*_args: Any, **_kwargs: Any) -> Any:
            raise _busy()
        router.predict = _raise_busy              # type: ignore[method-assign]
    return router


def _nothing_resident() -> Exception:
    """What a service with no checkpoint answers a decision: it cannot serve one.

    The real service would try to load the alias and, offline with no cache, fail; refusing is
    the same fact without the download attempt.
    """
    from fastapi import HTTPException
    return HTTPException(status_code=503, detail="no checkpoint resident")


def _busy() -> Exception:
    """The exception upstream's admission gate raises when the server is at capacity."""
    from fastapi import HTTPException
    return HTTPException(status_code=503, detail="server busy, try again later",
                         headers={"Retry-After": "1"})


# --------------------------------------------------------------------------- app + server
def build_app(*, alias: str = "english", revision: str | None = None,
              labels: Sequence[str] | None = None, mode: str = "choice",
              delay_ms: float = 0.0, api_key: str | None = None,
              oracle_rows: Sequence[Mapping[str, Any]] | None = None) -> Any:
    """The pinned release's FastAPI app, with a stub checkpoint behind it."""
    _require_laya()
    import os

    from laya import serve

    from core.decision.taxonomy import LABELS

    chosen = list(labels or LABELS)
    table: dict[str, str] = {}
    for row in oracle_rows or ():
        request = str(row.get("state", {}).get("user_request", ""))
        expected = str(row.get("expected", {}).get("interaction_intent", ""))
        if request and expected:
            table.setdefault(request, expected)

    def answer_for(state: Mapping[str, Any]) -> dict[str, Any]:
        base = (oracle_answer(state, table, chosen) if table
                else choice_answer(chosen[0], chosen))
        if mode == "abstain":
            base["abstain"] = True
        return base

    resident = mode != "empty"
    router = build_router(alias=alias, revision=revision, answer_for=answer_for,
                          resident=resident, delay_s=delay_ms / 1000.0, busy=mode == "busy",
                          truncate=mode == "truncate")

    # `create_app` reads the auth key from the environment at call time.
    if api_key is not None:
        os.environ["LAYA_API_KEY"] = api_key
    elif "LAYA_API_KEY" in os.environ:
        del os.environ["LAYA_API_KEY"]
    return serve.create_app(router=router)


@contextmanager
def running_service(app: Any, *, port: int = 0, host: str = "127.0.0.1"):
    """Serve `app` on a real loopback socket for the duration of the block. Yields the base URL."""
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20.0
    while not server.started and time.monotonic() < deadline:
        if not thread.is_alive():
            raise SystemExit("stub: the server thread died during startup")
        time.sleep(0.02)
    if not server.started:
        raise SystemExit("stub: the server did not start within 20 s")
    bound = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://{host}:{bound}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


# --------------------------------------------------------------------------- CLI
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8731)
    parser.add_argument("--alias", default="english",
                        choices=["english", "typed-decisions", "multilingual"])
    parser.add_argument("--revision", default="55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851")
    parser.add_argument("--mode", default="choice",
                        choices=["choice", "truncate", "abstain", "empty", "busy"])
    parser.add_argument("--delay-ms", type=float, default=0.0,
                        help="synthetic inference delay per request")
    parser.add_argument("--api-key", default=None, help="require this bearer token")
    parser.add_argument("--oracle", type=Path, default=None,
                        help="answer with the dataset's own label (rehearsal only)")
    args = parser.parse_args(argv)

    rows = [json.loads(line) for line in args.oracle.read_text(encoding='utf-8').splitlines() if line.strip()] \
        if args.oracle else None
    app = build_app(alias=args.alias, revision=None if args.mode == "empty" else args.revision,
                    mode=args.mode, delay_ms=args.delay_ms, api_key=args.api_key,
                    oracle_rows=rows)
    print(f"stub: serving {args.alias} on http://127.0.0.1:{args.port} "
          f"(mode {args.mode}, delay {args.delay_ms} ms, rehearsal only)")
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
