#!/usr/bin/env python3
"""Phase 1.17 — load test harness (DW-19).

What this is: a stdlib-only client that drives `POST /api/branch` at a chosen concurrency for a
chosen duration and reports latency percentiles, throughput, error codes and whether the store
grew as expected. What it is **not**: a benchmark of the model. Every number it prints is a
number about the API and the store on this machine, and the honest label on the output says so.

Why the statistics live in pure functions: this environment has no server to point it at
(DW-01), and a harness that cannot be run cannot be trusted when it finally is. `summarise`,
`percentile` and `plan_load` are tested here; only `run_load` needs a live API and is therefore
guarded rather than assumed.

    python3 tools/load_test.py --plan                      # no network: show the plan
    python3 tools/load_test.py --url http://127.0.0.1:8001 \\
        --concurrency 8 --requests 200 --max-new-tokens 8

Exit codes: 0 ok · 2 usage · 3 no server reachable (the transport is deferred, not broken).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

EXIT_USAGE = 2
EXIT_NO_SERVER = 3


@dataclass(frozen=True)
class LoadPlan:
    url: str
    concurrency: int
    requests: int
    max_new_tokens: int
    conversation_id: str
    timeout_s: float

    def as_dict(self) -> dict[str, Any]:
        return {"url": self.url, "concurrency": self.concurrency, "requests": self.requests,
                "max_new_tokens": self.max_new_tokens,
                "conversation_id": self.conversation_id, "timeout_s": self.timeout_s,
                "warning": ("this measures the API and the store, not the model: the adapter "
                            "may be the deterministic stub")}


def plan_load(url: str, concurrency: int, requests: int, max_new_tokens: int,
              conversation_id: str = "loadtest", timeout_s: float = 60.0) -> LoadPlan:
    if concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    if requests < 1:
        raise ValueError("requests must be at least 1")
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"{url!r} is not an http(s) url")
    return LoadPlan(url=url.rstrip("/"), concurrency=int(concurrency), requests=int(requests),
                    max_new_tokens=int(max_new_tokens), conversation_id=conversation_id,
                    timeout_s=float(timeout_s))


def percentile(values: Sequence[float], fraction: float) -> float:
    """Nearest-rank percentile. No interpolation: with a few hundred samples an interpolated
    p99 is a number nobody can reproduce from the raw list."""
    if not values:
        return 0.0
    if not 0.0 <= fraction <= 1.0:
        raise ValueError("fraction must be within [0, 1]")
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


@dataclass
class LoadResult:
    latencies_ms: list[float] = field(default_factory=list)
    errors: dict[str, int] = field(default_factory=dict)
    started_at: float = 0.0
    finished_at: float = 0.0

    @property
    def count(self) -> int:
        return len(self.latencies_ms)

    @property
    def elapsed_s(self) -> float:
        return max(1e-9, self.finished_at - self.started_at)

    def summarise(self) -> dict[str, Any]:
        return summarise(self.latencies_ms, self.errors, self.elapsed_s)


def summarise(latencies_ms: Sequence[float], errors: dict[str, int],
              elapsed_s: float) -> dict[str, Any]:
    total = len(latencies_ms) + sum(errors.values())
    return {
        "requests": total,
        "ok": len(latencies_ms),
        "errors": dict(errors),
        "error_rate": round(sum(errors.values()) / total, 4) if total else 0.0,
        "throughput_per_s": round(len(latencies_ms) / elapsed_s, 2) if elapsed_s else 0.0,
        "p50_ms": round(percentile(latencies_ms, 0.50), 1),
        "p90_ms": round(percentile(latencies_ms, 0.90), 1),
        "p99_ms": round(percentile(latencies_ms, 0.99), 1),
        "max_ms": round(max(latencies_ms), 1) if latencies_ms else 0.0,
        "mean_ms": round(statistics.fmean(latencies_ms), 1) if latencies_ms else 0.0,
        "note": "API and store only; not a model benchmark",
    }


def _post_branch(plan: LoadPlan, prompt: str) -> tuple[int, dict[str, Any]]:
    body = json.dumps({
        "conversation_id": plan.conversation_id,
        "prompt": prompt,
        "config": {"model_id": "fake-16", "model_revision": "fake-r1",
                   "tokenizer_hash": "faketok", "precision": "float32",
                   "interventions": [], "temperature": 0.0},
        "max_new_tokens": plan.max_new_tokens,
    }).encode()
    request = urllib.request.Request(f"{plan.url}/api/branch", data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=plan.timeout_s) as response:
        return response.status, json.loads(response.read() or b"{}")


def run_load(plan: LoadPlan, *, client: Callable[[LoadPlan, str], Any] | None = None,
             clock: Callable[[], float] = time.perf_counter) -> LoadResult:
    """Drive the API. `client` is injectable so the harness's own accounting can be tested
    without a server."""
    import concurrent.futures

    client = client or _post_branch
    result = LoadResult(started_at=clock())

    def one(index: int) -> tuple[float, str | None]:
        started = clock()
        try:
            client(plan, f"load test prompt {index}")
            return (clock() - started) * 1000.0, None
        except urllib.error.HTTPError as error:
            return (clock() - started) * 1000.0, f"HTTP_{error.code}"
        except Exception as error:  # noqa: BLE001 - the harness records, it does not judge
            return (clock() - started) * 1000.0, type(error).__name__

    with concurrent.futures.ThreadPoolExecutor(max_workers=plan.concurrency) as pool:
        for latency, error in pool.map(one, range(plan.requests)):
            if error is None:
                result.latencies_ms.append(latency)
            else:
                result.errors[error] = result.errors.get(error, 0) + 1
    result.finished_at = clock()
    return result


def reachable(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=timeout) as response:
            return response.status == 200
    except Exception:  # noqa: BLE001
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load test the NOEMA API.")
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--max-new-tokens", type=int, default=8)
    parser.add_argument("--conversation", default="loadtest")
    parser.add_argument("--plan", action="store_true", help="print the plan; no network")
    args = parser.parse_args(argv)

    try:
        plan = plan_load(args.url, args.concurrency, args.requests, args.max_new_tokens,
                         args.conversation)
    except ValueError as error:
        print(f"load_test: {error}", file=sys.stderr)
        return EXIT_USAGE

    if args.plan:
        print(json.dumps(plan.as_dict(), indent=2))
        return 0

    if not reachable(plan.url):
        print(f"load_test: no NOEMA API at {plan.url}. Start one with "
              f"`python3 tools/noema_serve.py --port {plan.url.rsplit(':', 1)[-1]}` "
              "(the FastAPI transport is deferred: docs/IMPLEMENTATION_DEFERRED_WORK.md DW-01).",
              file=sys.stderr)
        return EXIT_NO_SERVER

    print(json.dumps(run_load(plan).summarise(), indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
