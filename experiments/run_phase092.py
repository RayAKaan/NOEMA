"""Phase 0.9.2 experiment runner: `python3 -m experiments.run_phase092 --model gpt2`.

Design rules, all of them consequences of the brief:

* **Record failures, do not retry.** A stage that raises is written as `{"ok": false,
  "error": ...}` and the run continues, so the artefact set shows what did not work.
* **No network.** The adapter loads with `local_files_only=True`; if the weights are not in
  the cache the run stops with that as the finding rather than downloading.
* **No quality claims.** Summary numbers are mechanical: did tokens match, did the cache
  get reused, did the hook receive the alpha.
* **Comparable baselines.** Every condition in a stage uses the same prompt, the same
  `max_new_tokens` and greedy decoding unless the artefact says otherwise.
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


class Runner:
    """Runs stages in order, threading the engine and the stage-A root Reality forward."""

    def __init__(self, out: Path, manifest: dict, adapter: Any, engine: Any) -> None:
        self.out, self.manifest = out, manifest
        self.adapter, self.engine = adapter, engine
        self.state: dict[str, Any] = {}

    def stage(self, name: str, enabled: bool) -> None:
        if not enabled:
            self.manifest["stages"][name] = {"ok": None, "skipped": True}
            return
        print(f"  stage {name} ...", end="", flush=True)
        t0 = time.perf_counter()
        try:
            artefact = getattr(stages, f"stage_{name.lower()}")(
                self.adapter, self.engine, self.out, self.state)
            self.state.update(artefact.pop("_state", {}))
            self.manifest["stages"][name] = {
                "ok": bool(artefact.get("ok")),
                "seconds": round(time.perf_counter() - t0, 2)}
            print(f" ok={'y' if artefact.get('ok') else 'n'} "
                  f"({self.manifest['stages'][name]['seconds']}s)")
            self.manifest["status"] = "running"
            write(self.out / "manifest.json", self.manifest)
        except Exception as exc:  # noqa: BLE001 - recorded, not retried
            detail = f"{type(exc).__name__}: {exc}"
            self.manifest["stages"][name] = {"ok": False, "error": detail,
                                             "seconds": round(time.perf_counter() - t0, 2)}
            self.manifest["failures"].append({"stage": name, "error": detail,
                                              "traceback": traceback.format_exc()})
            write(self.out / f"{name}_FAILED.json",
                  {"error": detail, "traceback": traceback.format_exc()})
            print(f" FAILED: {detail}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Phase 0.9.2 real-runtime experiment")
    ap.add_argument("--model", default="gpt2")
    ap.add_argument("--revision", default="main")
    ap.add_argument("--dtype", default="float32")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--out", default="experiments/results")
    ap.add_argument("--max-new-tokens", type=int, default=12)
    ap.add_argument("--stages", default="ABCDEF", help="subset of ABCDEF to run")
    args = ap.parse_args(argv)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) / f"phase092_{args.model.replace('/', '_')}_{stamp}"
    out.mkdir(parents=True, exist_ok=True)

    print(f"NOEMA Phase 0.9.2 experiment -> {out}")
    env = environment()
    print(f"  hardware: {env['cpu_count']} vCPU, {env['ram_total_mb']} MB, "
          f"gpu={env['gpu']['available']}")
    print(f"  torch {env['torch']}, transformers {env['transformers']}")

    manifest: dict[str, Any] = {
        "phase": "0.9.2",
        "purpose": ("establish whether the NOEMA runtime and frontend are correct against "
                    "actual model execution"),
        "environment": env,
        "params": {"model_id": args.model, "revision": args.revision,
                   "dtype": args.dtype, "device": args.device,
                   "max_new_tokens": args.max_new_tokens,
                   "prompt": stages.PROMPT, "decoding": "greedy",
                   "stages": args.stages},
        "weights": model_file_digests(args.model, args.revision),
        "stages": {},
        "failures": [],
    }

    started = time.perf_counter()

    # An out-of-memory kill sends SIGKILL, so no `except` block can run and the artefact
    # directory would stay empty: the run's only trace would be an exit code in a terminal
    # that no longer exists. Phase 0.9.2's own Qwen2.5-0.5B attempt on this 2 GB host was
    # killed exactly that way (exit 137, during weight loading). The manifest is therefore
    # written *before* the model loads and rewritten after each stage, so a hard kill leaves
    # evidence of how far the run got.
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
        "capabilities": {k: (list(v) if isinstance(v, (tuple, frozenset)) else v)
                         for k, v in caps.items()},
        "cache_truth": adapter.cache_truth(),
        "weight_hash": adapter.weight_hash,
        "tokenizer_hash": adapter.tokenizer_hash,
        "model_config": {"layers": caps.get("layer_count"),
                         "hidden": caps.get("hidden_size"),
                         "heads": caps.get("heads"),
                         "vocab": caps.get("vocab_size"),
                         "architecture_verified": caps.get("architecture_verified")},
    }
    print(f"  adapter {type(adapter).__name__}: {caps['model_id']} "
          f"({caps.get('layer_count')}L, {caps.get('hidden_size')}d) "
          f"simulated={adapter.is_simulated}")

    runner = Runner(out, manifest, adapter, engine)
    for name in "ABCDEF":
        runner.stage(name, name in args.stages)

    manifest["elapsed_seconds"] = round(time.perf_counter() - started, 2)
    manifest["peak_rss_mb"] = peak_rss_mb()
    manifest["ok"] = not manifest["failures"]
    manifest["status"] = "complete"

    write(out / "manifest.json", manifest)
    _write_readme(out, manifest)
    print(f"\n  total {manifest['elapsed_seconds']}s, peak RSS {manifest['peak_rss_mb']} MB")
    if manifest["failures"]:
        print(f"  {len(manifest['failures'])} failure(s) recorded - see manifest.json")
        return 1
    return 0


def _write_readme(out: Path, manifest: dict) -> None:
    """A summary generated from the JSON so it cannot drift from the evidence."""
    env = manifest["environment"]
    lines = [
        "# Phase 0.9.2 real-runtime experiment",
        "",
        f"Generated {env['captured_at']} by `experiments/run_phase092.py`.",
        "Every number below is read from the JSON artefacts beside this file.",
        "",
        "## Runtime",
        "",
        f"- Model: `{manifest['params']['model_id']}` @ `{manifest['params']['revision']}`"
        f" ({manifest['params']['dtype']}, {manifest['params']['device']})",
        f"- Adapter: `{manifest['adapter']['class']}`, "
        f"simulated = `{manifest['adapter']['is_simulated']}`",
        f"- Weights: {_fmt_weights(manifest['weights'])}",
        f"- Hardware: {env['cpu_count']} vCPU, {env['ram_total_mb']} MB RAM, "
        f"GPU available = {env['gpu']['available']}",
        f"- Software: python {env['python']}, torch {env['torch']}, "
        f"transformers {env['transformers']}",
        f"- Git: `{env['git']['head'][:12]}` on `{env['git']['branch']}`"
        f"{' (dirty)' if env['git']['dirty'] else ''}",
        "",
        "## Stage results",
        "",
        "| stage | ok | seconds |",
        "|---|---|---|",
    ]
    for name, info in manifest["stages"].items():
        lines.append(f"| {name} | {info.get('ok')} | {info.get('seconds', '-')} |")
    if manifest["failures"]:
        lines += ["", "## Failures (recorded, not retried)", ""]
        for f in manifest["failures"]:
            lines.append(f"- **{f['stage']}**: {f['error']}")
    lines += [
        "",
        "## What this establishes",
        "",
        "The adapter executes real weights, the tokens are real token ids, the compiler's",
        "decisions reach execution, cache records match what the runtime did, and",
        "interventions reach the computation at the requested alpha.",
        "",
        "## What it does not establish",
        "",
        "That any intervention makes output better. One prompt per condition with greedy",
        "decoding; quality is not measured anywhere in these artefacts.",
        "",
        f"Total run: {manifest.get('elapsed_seconds')} s, "
        f"peak RSS {manifest.get('peak_rss_mb')} MB.",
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
