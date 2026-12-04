"""Phase 1.0 experiment runner: `python3 -m experiments.run_phase100 --model gpt2`.

Runs the Phase 0.9.2 stages unchanged (they are the regression baseline) plus the three
stages Phase 1.0 adds, and writes a machine-readable manifest with the git state, weight
hashes, hardware and per-stage results.

    A  generation          B  interventions       C  cache/compiler
    D  guards/interventions E  durable checkpoints F  reality comparison
    G  coverage accounting  H  second architecture (structural, random weights)

Design rules carried over from 0.9.2, all of them consequences of the brief:

* **Record failures, do not retry.** A stage that raises is written as `{"ok": false}`, the
  traceback is kept, and the run continues, so the artefact set shows what did not work.
* **No network.** The adapter loads with `local_files_only=True`.
* **No quality claims.** Every number is mechanical: did tokens match, did the cache get
  reused, did the plan agree with the runtime.
* **Comparable baselines.** Same prompt, same `max_new_tokens`, greedy decoding.

Stage H is marked `structural`. It builds Qwen2 in process with random weights because the
trained checkpoint does not fit on this host, so it validates the adapter *contract* and
nothing about behaviour.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from experiments import phase092_stages as stages
from experiments.real_runtime_harness import (
    environment,
    model_file_digests,
    peak_rss_mb,
    write,
)

ALL_STAGES = "ABCDEFGH"

#: What each stage is evidence for. Printed into the README so a reader can tell a
#: regression check from a new capability.
STAGE_PURPOSE = {
    "A": "generation runs on real weights",
    "B": "an intervention reaches the hook at the requested alpha",
    "C": "the compiler's cache decision matches what the runtime did",
    "D": "guards and refusals behave",
    "E": "a checkpoint persists, survives a store round-trip, restores and continues",
    "F": "two realities compare honestly",
    "G": "coverage is priced accurately and reused prefixes are exact",
    "H": "a second architecture satisfies the adapter contract (structural only)",
}


class Runner:
    def __init__(self, out: Path, manifest: dict, adapter: Any, engine: Any) -> None:
        self.out, self.manifest = out, manifest
        self.adapter, self.engine = adapter, engine
        self.state: dict[str, Any] = {}

    def stage(self, name: str, enabled: bool) -> None:
        if not enabled:
            self.manifest["stages"][name] = {"ok": None, "skipped": True,
                                             "purpose": STAGE_PURPOSE.get(name, "")}
            return
        print(f"  stage {name} ...", end="", flush=True)
        t0 = time.perf_counter()
        try:
            artefact = getattr(stages, f"stage_{name.lower()}")(
                self.adapter, self.engine, self.out, self.state)
            self.state.update(artefact.pop("_state", {}))
            self.manifest["stages"][name] = {
                "ok": bool(artefact.get("ok")),
                "seconds": round(time.perf_counter() - t0, 2),
                "purpose": STAGE_PURPOSE.get(name, ""),
                "artefact": f"{name}.json" if (self.out / f"{name}.json").exists()
                else None,
            }
            print(f" ok={'y' if artefact.get('ok') else 'n'} "
                  f"({self.manifest['stages'][name]['seconds']}s)")
        except Exception as exc:  # noqa: BLE001 - recorded, not retried
            detail = f"{type(exc).__name__}: {exc}"
            self.manifest["stages"][name] = {
                "ok": False, "error": detail, "purpose": STAGE_PURPOSE.get(name, ""),
                "seconds": round(time.perf_counter() - t0, 2)}
            self.manifest["failures"].append({"stage": name, "error": detail,
                                              "traceback": traceback.format_exc()})
            write(self.out / f"{name}_FAILED.json",
                  {"error": detail, "traceback": traceback.format_exc()})
            print(f" FAILED: {detail}")
        write(self.out / "manifest.json", self.manifest)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Phase 1.0 real-runtime experiment")
    ap.add_argument("--model", default="gpt2")
    ap.add_argument("--revision", default="main")
    ap.add_argument("--dtype", default="float32")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--out", default="experiments/results")
    ap.add_argument("--max-new-tokens", type=int, default=12)
    ap.add_argument("--stages", default=ALL_STAGES, help=f"subset of {ALL_STAGES}")
    args = ap.parse_args(argv)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) / f"phase100_{args.model.replace('/', '_')}_{stamp}"
    out.mkdir(parents=True, exist_ok=True)

    print(f"NOEMA Phase 1.0 experiment -> {out}")
    env = environment()
    print(f"  hardware: {env['cpu_count']} vCPU, {env['ram_total_mb']} MB, "
          f"gpu={env['gpu']['available']}")
    print(f"  torch {env['torch']}, transformers {env['transformers']}")

    manifest: dict[str, Any] = {
        "phase": "1.0",
        "purpose": ("establish that NOEMA persists and restores what it advertises, prices "
                    "cache coverage accurately, branches correctly after a restart, and "
                    "reproduces on local CPU"),
        "environment": env,
        "params": {"model_id": args.model, "revision": args.revision,
                   "dtype": args.dtype, "device": args.device,
                   "max_new_tokens": args.max_new_tokens,
                   "prompt": stages.PROMPT, "decoding": "greedy",
                   "stages": args.stages},
        "weights": model_file_digests(args.model, args.revision),
        "stages": {},
        "failures": [],
        "compute_policy": {
            "gpu": False, "cloud": False, "paid": False,
            "weights": "local cache only (local_files_only=True)",
        },
    }

    started = time.perf_counter()

    # Written before the model loads: an OOM kill sends SIGKILL, so no `except` runs and the
    # directory would otherwise stay empty. Phase 1.0's own Qwen attempt was killed that way.
    manifest["status"] = "loading"
    write(out / "manifest.json", manifest)

    try:
        adapter, engine = stages.make_engine(
            args.model, revision=args.revision, dtype_name=args.dtype, device=args.device)
    except Exception as exc:  # noqa: BLE001 - a missing model is a finding, not a crash
        detail = f"{type(exc).__name__}: {exc}"
        manifest["failures"].append({"stage": "load", "error": detail,
                                     "traceback": traceback.format_exc()})
        manifest["ok"] = False
        manifest["status"] = "load_failed"
        write(out / "manifest.json", manifest)
        print(f"FAILED to load {args.model}: {exc}")
        return 2

    caps = adapter.capabilities()
    manifest["adapter"] = {
        "class": type(adapter).__name__,
        "is_simulated": adapter.is_simulated,
        "capabilities": {k: (sorted(v, key=str) if isinstance(v, (tuple, frozenset)) else v)
                         for k, v in caps.items()},
        "cache_truth": adapter.cache_truth(),
        "weight_hash": adapter.weight_hash,
        "tokenizer_hash": adapter.tokenizer_hash,
        "model_config": {"layers": caps.get("layer_count"),
                         "hidden": caps.get("hidden_size"),
                         "heads": caps.get("heads"),
                         "kv_heads": caps.get("kv_heads"),
                         "vocab": caps.get("vocab_size"),
                         "positional_encoding": caps.get("positional_encoding"),
                         "architecture_verified": caps.get("architecture_verified")},
    }
    print(f"  adapter {type(adapter).__name__}: {caps['model_id']} "
          f"({caps.get('layer_count')}L, {caps.get('hidden_size')}d) "
          f"simulated={adapter.is_simulated}")

    runner = Runner(out, manifest, adapter, engine)
    for name in ALL_STAGES:
        runner.stage(name, name in args.stages)

    manifest["elapsed_seconds"] = round(time.perf_counter() - started, 2)
    manifest["peak_rss_mb"] = peak_rss_mb()
    manifest["ok"] = not manifest["failures"]
    manifest["status"] = "complete"
    write(out / "manifest.json", manifest)
    _write_readme(out, manifest)
    print(f"\n  peak RSS {manifest['peak_rss_mb']} MB")
    if manifest["failures"]:
        print(f"  {len(manifest['failures'])} failure(s) recorded - see manifest.json")
        return 1
    return 0


def _write_readme(out: Path, manifest: dict) -> None:
    """A summary generated from the JSON so it cannot drift from the evidence."""
    env = manifest["environment"]
    lines = [
        "# Phase 1.0 real-runtime experiment",
        "",
        f"Generated {env['captured_at']} by `experiments/run_phase100.py`.",
        "Every number below is read from the JSON artefacts beside this file.",
        "",
        "## Runtime",
        "",
        f"- Model: `{manifest['params']['model_id']}` @ `{manifest['params']['revision']}`"
        f" ({manifest['params']['dtype']}, {manifest['params']['device']})",
        f"- Adapter: `{manifest['adapter']['class']}`, "
        f"simulated = `{manifest['adapter']['is_simulated']}`",
        f"- Weights: {_fmt_weights(manifest['weights'])}",
        f"- Tokenizer hash: `{manifest['adapter']['tokenizer_hash']}`",
        f"- Hardware: {env['cpu_count']} vCPU, {env['ram_total_mb']} MB RAM, "
        f"GPU available = {env['gpu']['available']}",
        f"- Software: python {env['python']}, torch {env['torch']}, "
        f"transformers {env['transformers']}",
        f"- Git: `{env['git']['head'][:12]}` on `{env['git']['branch']}`"
        f"{' (dirty)' if env['git']['dirty'] else ''}",
        "- Compute policy: CPU only, no cloud, no paid infrastructure, weights from the "
        "local cache.",
        "",
        "## Stage results",
        "",
        "| stage | what it is evidence for | ok | seconds |",
        "|---|---|---|---|",
    ]
    for name, info in manifest["stages"].items():
        lines.append(f"| {name} | {info.get('purpose', '')} | {info.get('ok')} | "
                     f"{info.get('seconds', '-')} |")
    if manifest["failures"]:
        lines += ["", "## Failures (recorded, not retried)", ""]
        for f in manifest["failures"]:
            lines.append(f"- **{f['stage']}**: {f['error']}")
    lines += [
        "",
        "## What this establishes",
        "",
        "The adapter executes real weights; the compiler's decisions reach execution; cache",
        "coverage is priced in positions and matches what the runtime did; a checkpoint",
        "written by one engine object is restored by another over the same directory and",
        "continues to output identical to a clean recomputation; refusals are typed.",
        "",
        "## What it does not establish",
        "",
        "- Nothing about output quality. One prompt per condition, greedy decoding, and no",
        "  quality metric anywhere in these artefacts.",
        "- Nothing about behaviour on trained Qwen2 weights. Stage H constructs the",
        "  architecture with random weights: the contract holds, the text is meaningless.",
        "",
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n")
    print("  wrote README.md")


def _fmt_weights(weights: dict) -> str:
    files = weights.get("files") or {}
    if not files:
        return "not recorded"
    parts = [f"`{name}` {info['sha256'][:19]}… ({info['bytes'] / 1e6:.0f} MB)"
             for name, info in files.items()]
    return f"snapshot `{weights.get('resolved_snapshot')}`, " + ", ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
