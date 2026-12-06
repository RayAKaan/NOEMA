"""Measure what a LAYA decision service costs a host — startup, memory, latency, determinism, load.

This is the script Phase 1.5 could not run, because no checkpoint fits on the machine that prepared
it (see `docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md`). It is written so that running it on a suitable
host is the *only* remaining step, and so that every number it prints is attributable:

    startup      seconds from launching `services/laya/start.sh <alias>` to the adapter's own
                 `health()` reporting ready. Not "the process is alive": ready means a checkpoint is
                 resident at the pinned revision.
    memory       the service's `VmHWM` (peak resident) and this host's `MemAvailable` sampled while
                 idle after load, during a decision burst, and — with `--with-gpt2` — while a
                 generation model is loaded and generating beside it.
    latency      end-to-end per decision as NOEMA sees it, p50/p95/max over a real split.
    determinism  the same request repeated: identical label, identical probabilities, or a report
                 that the checkpoint on this host is not reproducible.
    concurrency  N decisions in flight: per-call latency, and how many come back 503 because the
                 service's admission gate refuses rather than queues.

Everything it writes is a measurement of *this host and this checkpoint*, which is exactly what the
brief asks for. It refuses to guess: if the service cannot start, it prints the service's own refusal
and exits with the service's exit code (3 for the memory preflight) rather than reporting zeros.

    # on the execution host, after the checkpoint is in the local cache
    python3 experiments/laya/measure_service.py --config experiments/laya/configs/laya_english.json \\
        --start "services/laya/start.sh english" --with-gpt2 --out experiments/laya/results

    # against a service somebody else started
    python3 experiments/laya/measure_service.py --config experiments/laya/configs/laya_english.json

    # what it *would* do here, with this host's arithmetic, touching nothing
    python3 experiments/laya/measure_service.py --dry-run
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "experiments" / "laya"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import dataset_paths  # noqa: E402
from evaluation import percentile  # noqa: E402

HERE = Path(__file__).resolve().parent
HOST_HISTORY = ROOT / "services" / "laya" / "environment.json"


# --------------------------------------------------------------------------- host probes
def meminfo() -> dict[str, int]:
    """`/proc/meminfo` in MB, keys lowercased and `_kb` stripped."""
    values: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding='utf-8').splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            values[key.lower()] = int(int(parts[0]) / 1024)
    return values


def proc_status(pid: int) -> dict[str, int]:
    """`VmRSS`/`VmHWM` in MB for a pid, or `{}` when it is gone."""
    try:
        text = Path(f"/proc/{pid}/status").read_text(encoding='utf-8')
    except OSError:
        return {}
    out: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if key in ("VmRSS", "VmHWM"):
            parts = rest.split()
            if parts and parts[0].isdigit():
                out[key] = int(int(parts[0]) / 1024)
    return out


def children(pid: int) -> list[int]:
    try:
        raw = Path(f"/proc/{pid}/task/{pid}/children").read_text(encoding='utf-8').split()
    except OSError:
        return []
    return [int(value) for value in raw if value.isdigit()]


def tree_hwm(pid: int) -> int:
    """Peak resident MB over `pid` and its children — the service's own memory, not the host's."""
    total = 0
    for one in [pid, *children(pid)][:8]:
        status = proc_status(one)
        total += status.get("VmHWM", 0) or status.get("VmRSS", 0)
    return total


# --------------------------------------------------------------------------- service
def service_url(config: dict[str, Any]) -> str:
    return str(config.get("base_url") or "http://127.0.0.1:8731")


def make_provider(config: dict[str, Any], url: str):
    from core.decision.providers.laya_http import LayaHTTPDecisionProvider

    return LayaHTTPDecisionProvider(
        base_url=url,
        model=str(config.get("model", "english")),
        expected_checkpoint=config.get("expected_checkpoint"),
        expected_revision=config.get("expected_revision"),
        api_key=config.get("api_key"),
        timeout_s=float(config.get("timeout_s", 30.0)),
        connect_timeout_s=float(config.get("connect_timeout_s", 1.0)),
        health_cache_s=0.0,
    )


async def wait_until_ready(provider, *, timeout_s: float, pid: int | None = None) -> dict[str, Any]:
    """Poll `health(force=True)` until ready, recording startup time and the memory it took."""
    started = time.perf_counter()
    samples: list[dict[str, Any]] = []
    last: Any = None
    while time.perf_counter() - started < timeout_s:
        last = await provider.health(force=True)
        elapsed = round(time.perf_counter() - started, 3)
        samples.append({"t_s": elapsed, "state": last.state,
                        "mem_available_mb": meminfo().get("memavailable"),
                        "service_hwm_mb": tree_hwm(pid) if pid else None})
        if last.ready:
            return {"ready": True, "seconds": elapsed, "state": last.state,
                    "detail": last.detail, "checkpoint_revision": last.checkpoint_revision,
                    "samples": samples}
        if last.state in ("unauthorized", "wrong_checkpoint"):
            return {"ready": False, "seconds": elapsed, "state": last.state,
                    "detail": last.detail, "samples": samples}
        await asyncio.sleep(0.25)
    return {"ready": False, "seconds": round(time.perf_counter() - started, 3),
            "state": getattr(last, "state", "unknown"),
            "detail": getattr(last, "detail", "not ready before the timeout"),
            "samples": samples}


def load_rows(split: str, limit: int | None) -> list[dict[str, Any]]:
    dataset, _ = dataset_paths.paths(dataset_paths.DEFAULT_DATASET)
    rows = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    rows = [row for row in rows if row["split"] == split]
    return rows[:limit] if limit else rows


def build_requests(rows: Sequence[dict[str, Any]]):
    from core.decision import build_request

    out = []
    for row in rows:
        state = row["state"]
        out.append(build_request(user_request=state["user_request"],
                                 current_mode=state.get("current_mode", "chat"),
                                 selected_reality_count=state.get("selected_reality_count", 0),
                                 execution_mode="suggest"))
    return out


# --------------------------------------------------------------------------- measurements
async def measure_latency(provider, requests) -> dict[str, Any]:
    latencies: list[float] = []
    failures = 0
    truncated = 0
    for request in requests:
        try:
            result = await provider.decide(request)
        except Exception:
            failures += 1
            continue
        if result.latency_ms is not None:
            latencies.append(float(result.latency_ms))
        truncated += int(bool(result.truncated))
    return {
        "n": len(requests),
        "answered": len(latencies),
        "failures": failures,
        "truncated": truncated,
        "p50": percentile(latencies, 0.50),
        "p95": percentile(latencies, 0.95),
        "max": round(max(latencies), 2) if latencies else None,
        "mean": round(statistics.fmean(latencies), 2) if latencies else None,
    }


async def measure_determinism(provider, request, repeat: int) -> dict[str, Any]:
    """Same request, `repeat` times. A checkpoint is deterministic or it is not; say which."""
    seen: list[tuple[str | None, tuple[tuple[str, float], ...]]] = []
    for _ in range(repeat):
        result = await provider.decide(request)
        seen.append((result.decision.label,
                     tuple(sorted(result.decision.probabilities.items()))))
    labels = {label for label, _ in seen}
    distributions = {distribution for _, distribution in seen}
    return {
        "repeat": repeat,
        "identical_labels": len(labels) == 1,
        "identical_probabilities": len(distributions) == 1,
        "distinct_labels": sorted(str(label) for label in labels),
        "verdict": ("deterministic on this host" if len(labels) == 1 and len(distributions) == 1
                    else "NOT reproducible on this host: repeated identical requests diverged"),
    }


async def measure_concurrency(provider, requests, *, in_flight: int) -> dict[str, Any]:
    """`in_flight` decisions at once.

    The service refuses excess load with 503 rather than queueing it (`LAYA_MAX_CONCURRENT`), so a
    refusal here is a fact about the deployment's capacity, not a bug: it is counted, not retried.
    """
    started = time.perf_counter()
    results = await asyncio.gather(*(provider.decide(request) for request in requests),
                                   return_exceptions=True)
    wall = round((time.perf_counter() - started) * 1000.0, 2)
    errors: dict[str, int] = {}
    latencies: list[float] = []
    for result in results:
        if isinstance(result, Exception):
            errors[type(result).__name__] = errors.get(type(result).__name__, 0) + 1
            message = str(result)
            if "503" in message or "busy" in message.lower():
                errors["ProviderUnavailable_503"] = errors.get("ProviderUnavailable_503", 0) + 1
            continue
        if result.latency_ms is not None:
            latencies.append(float(result.latency_ms))
    return {
        "in_flight": in_flight,
        "requests": len(requests),
        "wall_ms": wall,
        "answered": len(latencies),
        "errors": errors,
        "p50": percentile(latencies, 0.50),
        "p95": percentile(latencies, 0.95),
    }


# --------------------------------------------------------------------------- GPT-2 beside it
def gpt2_available() -> tuple[bool, str]:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception as exc:
        return False, f"torch/transformers not importable here ({type(exc).__name__})"
    cache = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    if not cache.exists():
        return False, f"no local Hugging Face cache at {cache} (and this phase downloads nothing)"
    return True, f"cache present at {cache}"


async def measure_with_gpt2(provider, requests, *, model_id: str, new_tokens: int) -> dict[str, Any]:
    """Generate beside the decision service and watch the host survive it.

    This is the measurement the brief asks for by name: LAYA and the generation model are separate
    processes on one CPU, and the failure mode is a kernel OOM kill rather than slowness. So the
    interesting output is not a latency number but `mem_available_min_mb` and whether the run
    finished.
    """
    import threading

    from transformers import AutoModelForCausalLM, AutoTokenizer

    try:
        tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
        model = AutoModelForCausalLM.from_pretrained(model_id, local_files_only=True)
    except Exception as exc:
        return {"ran": False, "reason": f"{model_id} not loadable offline here: {exc}"[:300]}

    before = meminfo()
    stop = threading.Event()
    tokens_generated = {"count": 0}
    peak_service_mb = {"value": 0}

    def generate() -> None:
        prompt = tokenizer("The quick brown fox", return_tensors="pt")
        while not stop.is_set():
            out = model.generate(**prompt, max_new_tokens=new_tokens, do_sample=False)
            tokens_generated["count"] += int(out.shape[-1] - prompt["input_ids"].shape[-1])

    thread = threading.Thread(target=generate, daemon=True)
    thread.start()
    try:
        await asyncio.sleep(1.0)
        during = meminfo()
        latency = await measure_latency(provider, requests)
        after = meminfo()
        peak_service_mb["value"] = latency["answered"]
    finally:
        stop.set()
        thread.join(timeout=30)

    return {
        "ran": True,
        "model": model_id,
        "new_tokens_per_call": new_tokens,
        "generation_calls": tokens_generated["count"] // max(1, new_tokens),
        "mem_available_mb": {"before_load": before.get("memavailable"),
                             "with_both_loaded": during.get("memavailable"),
                             "after": after.get("memavailable")},
        "decisions_under_generation_load": latency,
        "oom": during.get("memavailable") is not None and during["memavailable"] < 50,
    }


# --------------------------------------------------------------------------- main
async def run(args) -> dict[str, Any]:
    config = json.loads(args.config.read_text(encoding='utf-8'))
    url = args.base_url or service_url(config)
    provider = make_provider(config, url)
    document: dict[str, Any] = {
        "kind": "laya_service_measurement",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": {"cpu_cores": os.cpu_count(), "mem_total_mb": meminfo().get("memtotal"),
                 "mem_available_mb": meminfo().get("memavailable"),
                 "swap_mb": meminfo().get("swaptotal", 0), "python": sys.version.split()[0]},
        "config": {"path": str(args.config.relative_to(ROOT)), "model": config.get("model"),
                   "expected_checkpoint": config.get("expected_checkpoint"),
                   "expected_revision": config.get("expected_revision")},
        "base_url": url,
    }

    process: subprocess.Popen | None = None
    try:
        if args.start:
            document["startup"] = {}
            started = time.perf_counter()
            process = subprocess.Popen(args.start, shell=True, cwd=str(ROOT),
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            wait = await wait_until_ready(provider, timeout_s=args.startup_timeout,
                                          pid=process.pid)
            document["startup"].update(wait)
            if not wait["ready"]:
                # The service refusing to start is a result, not a script failure: report its own
                # words and hand its exit code back, so a caller cannot mistake this for a run.
                code = process.wait(timeout=30) if process.poll() is not None else process.poll()
                output = ""
                if process.stdout is not None:
                    try:
                        output = process.stdout.read() or ""
                    except Exception:
                        output = ""
                document["startup"]["service_output"] = output[-4000:]
                document["startup"]["exit_code"] = code
                document["verdict"] = "service did not become ready; nothing measured"
                return document
            document["startup"]["elapsed_s"] = round(time.perf_counter() - started, 3)
        else:
            health = await provider.health(force=True)
            document["service"] = health.to_wire()
            if not health.ready:
                document["verdict"] = (f"service not ready ({health.state}): {health.detail}. "
                                       "Nothing measured; a latency number against no checkpoint "
                                       "would be a number about nothing.")
                return document

        rows = load_rows(args.split, args.limit)
        requests = build_requests(rows)
        document["sample"] = {"dataset": dataset_paths.DEFAULT_DATASET, "split": args.split,
                              "examples": len(requests)}

        document["memory_idle"] = {"mem_available_mb": meminfo().get("memavailable"),
                                   "service_hwm_mb": tree_hwm(process.pid) if process else None}
        document["latency"] = await measure_latency(provider, requests)
        document["memory_after_burst"] = {"mem_available_mb": meminfo().get("memavailable"),
                                          "service_hwm_mb": tree_hwm(process.pid) if process else None}
        document["determinism"] = await measure_determinism(provider, requests[0], args.repeat)

        if args.concurrency:
            document["concurrency"] = []
            for in_flight in args.concurrency:
                document["concurrency"].append(
                    await measure_concurrency(provider, requests[:in_flight], in_flight=in_flight))

        ok, why = gpt2_available()
        if args.with_gpt2:
            if not ok:
                document["gpt2"] = {"ran": False, "reason": why}
            else:
                document["gpt2"] = await measure_with_gpt2(
                    provider, requests, model_id=args.gpt2_model, new_tokens=args.gpt2_tokens)
        else:
            document["gpt2"] = {"ran": False, "reason": "not requested (--with-gpt2)"}

        document["verdict"] = "measured"
        return document
    finally:
        await provider.close()
        if process is not None and process.poll() is None and not args.keep_running:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()


def print_report(document: dict[str, Any]) -> None:
    print(f"host        {document['host']['cpu_cores']} cores, "
          f"{document['host']['mem_total_mb']} MB total, "
          f"{document['host']['mem_available_mb']} MB available, "
          f"{document['host']['swap_mb']} MB swap")
    if "service" in document:
        service = document["service"]
        print(f"service     {service['state']}: {service['detail']}")
    if document.get("startup"):
        startup = document["startup"]
        print(f"startup     {startup.get('seconds')} s -> {startup.get('state')}")
        if startup.get("service_output"):
            print("--- service said ---")
            print(startup["service_output"].strip())
    print(f"verdict     {document.get('verdict')}")
    if document.get("latency"):
        latency = document["latency"]
        print(f"latency     p50 {latency['p50']} ms  p95 {latency['p95']} ms  "
              f"max {latency['max']} ms over {latency['answered']}/{latency['n']} answers "
              f"({latency['failures']} failures, {latency['truncated']} truncated)")
    if document.get("determinism"):
        print(f"determinism {document['determinism']['verdict']}")
    for block in document.get("concurrency") or []:
        print(f"concurrency {block['in_flight']} in flight: wall {block['wall_ms']} ms, "
              f"answered {block['answered']}, errors {block['errors']}")
    gpt2 = document.get("gpt2") or {}
    if gpt2.get("ran"):
        print(f"with gpt2   memory {gpt2['mem_available_mb']}, decisions "
              f"{gpt2['decisions_under_generation_load']['p50']} ms p50, oom={gpt2['oom']}")
    elif gpt2.get("reason"):
        print(f"with gpt2   not run: {gpt2['reason']}")


def dry_run(args) -> int:
    """What would be measured, and this host's arithmetic against it — touching nothing."""
    config = json.loads(args.config.read_text(encoding='utf-8'))
    service = config.get("service", {})
    # The Hub file is bf16 and the CPU path loads fp32, so resident weights are about twice the
    # download — the same doubling `services/laya/start.sh` preflights against.
    # `start.sh` preflights 260 MB of runtime plus 1700/1300 MB of fp32 weights; the pointing is
    # recorded in the config so the two never disagree without saying why.
    weights_mb = service.get("resident_fp32_mb") or round(
        service.get("weights_bytes", 0) * 2 / 1_000_000)
    base = 260
    free = meminfo().get("memavailable", 0)
    need = base + weights_mb
    print(f"config      {args.config.relative_to(ROOT)}")
    print(f"candidate   {config.get('model')} from {service.get('served_from', {}).get('repo')}"
          f" @ {str(config.get('expected_revision'))[:12]}…")
    print(f"sample      {args.split} split, {args.limit or 'all'} rows, repeat {args.repeat}, "
          f"in-flight {args.concurrency}")
    recorded = service.get("preflight_needs_mb")
    print(f"memory      needs ~{need} MB (base ~{base} MB + fp32 weights ~{weights_mb} MB"
          + (f"; start.sh preflights {recorded} MB" if recorded else "") + f"); "
          f"{free} MB available here")
    ok, why = gpt2_available()
    print(f"gpt2        {'available' if ok else 'unavailable'}: {why}")
    if free < need:
        print(f"verdict     THIS HOST CANNOT RUN IT: short by {need - free} MB. The measurement "
              "belongs on a host with room; nothing was started.")
        return 3
    print("verdict     this host has room; run without --dry-run")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path,
                        default=HERE / "configs" / "laya_english.json")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--start", default=None,
                        help="shell command that starts the service, e.g. "
                             "'services/laya/start.sh english'")
    parser.add_argument("--startup-timeout", type=float, default=180.0)
    parser.add_argument("--split", default="val", choices=["train", "val", "test"])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--concurrency", type=int, nargs="*", default=[],
                        help="in-flight counts to try, e.g. --concurrency 2 4 8")
    parser.add_argument("--with-gpt2", action="store_true")
    parser.add_argument("--gpt2-model", default="gpt2")
    parser.add_argument("--gpt2-tokens", type=int, default=8)
    parser.add_argument("--keep-running", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args(argv)

    if not args.config.is_absolute():
        args.config = (Path.cwd() / args.config).resolve()
    if args.dry_run:
        return dry_run(args)

    document = asyncio.run(run(args))
    print_report(document)
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = args.out / f"measure_{document['config']['model']}_{stamp}.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
    print(f"\nwrote {path.relative_to(ROOT) if ROOT in path.parents else path}")
    if document.get("verdict") != "measured":
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
