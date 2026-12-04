#!/usr/bin/env python3
"""B-11 — per-request isolation.

The first gate. If concurrent requests can leak interventions, hooks, cache state or
configuration into each other, every other correctness result is unsound and the execution
boundary must be redesigned before proceeding. So this experiment is written to *find*
leakage, not to confirm its absence.

## The threat model, made concrete

A leak can happen through at least four distinct mechanisms, and each gets its own test:

1. **Shared module state** — a hook left registered on a block after a request finishes.
   PyTorch hooks are attached to the module, which is shared by every caller of that model.
2. **Shared cache object** — two branches aliasing one mutable `DynamicCache`.
3. **Configuration bleed** — a request reading another request's `Config`.
4. **Order dependence** — request B's output changing depending on whether A ran first,
   even when B never overlaps A in time.

Concurrency is tested with real threads. On CPU with a single PyTorch model this is
time-sliced rather than truly parallel, which is *sufficient to detect shared-state leaks*
(the failure mode that matters here) but is **not** evidence about GPU stream scheduling.
That distinction is recorded in the report.

Run: python3 experiments/lab/b11_isolation.py
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adapters.hf_hooks import HFHooksAdapter  # noqa: E402
from core.errors import CacheInvalidated  # noqa: E402
from core.schema.intervention import Config, InterventionSpec  # noqa: E402

PROMPT_A = "The capital of France is"
PROMPT_B = "In the beginning there was"
RESULTS: dict[str, object] = {}


def make_cfg(adapter: HFHooksAdapter, *, alpha: float = 0.0, layer: int = 6,
             stream: str = "resid_pre", scope: str = "all",
             prompt_tag: str = "x") -> Config:
    interventions = ()
    if alpha:
        interventions = (InterventionSpec(
            label=f"a{alpha}L{layer}",
            kind="activation_steer",
            target={"model_family": "gpt2", "layers": [layer], "stream": stream,
                    "positions": {"scope": scope, "applies_at": "every_step"}},
            alpha=alpha, vector_ref=f"vec:b11:{prompt_tag}",
            provenance={"source": "b11"}),)
    return Config(model_id="gpt2", model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=interventions)


def count_hooks(adapter: HFHooksAdapter, *, ours_only: bool = True) -> int:
    """Hooks currently registered on the model.

    `ours_only=True` excludes the hooks transformers installs itself for output capturing
    (`transformers.utils.output_capturing`). Counting those as a leak is a false positive:
    the first version reported 24 "leaked hooks" that were all the library's own
    (see IMPLEMENTATION_LOG D-19).
    """
    total = 0
    modules: list[object] = list(adapter.blocks())
    for block in adapter.blocks():
        modules.extend(block.children())
    modules.append(adapter._model)

    for module in modules:
        for registry in ("_forward_hooks", "_forward_pre_hooks"):
            for hook in getattr(module, registry, {}).values():
                if ours_only and getattr(hook, "__module__", "").startswith("transformers"):
                    continue
                total += 1
    return total


def run_one(adapter: HFHooksAdapter, prompt: str, cfg: Config, n: int = 8) -> list[int]:
    ids = adapter.encode(prompt)
    generated, _, _ = adapter.generate(ids, cfg, max_new_tokens=n)
    return generated


# --------------------------------------------------------------------------- #
def exp1_sequential_different_strength(adapter: HFHooksAdapter) -> dict[str, object]:
    """Two requests with different strengths, sequentially. Baseline for everything else."""
    ids_a, ids_b = adapter.encode(PROMPT_A), adapter.encode(PROMPT_B)

    alone_weak = run_one(adapter, PROMPT_A, make_cfg(adapter, alpha=2.0, prompt_tag="weak"))
    alone_strong = run_one(adapter, PROMPT_B, make_cfg(adapter, alpha=8.0, prompt_tag="strong"))

    # Now interleaved: run them in the opposite order and re-check the first.
    run_one(adapter, PROMPT_B, make_cfg(adapter, alpha=8.0, prompt_tag="strong"))
    again_weak = run_one(adapter, PROMPT_A, make_cfg(adapter, alpha=2.0, prompt_tag="weak"))

    return {
        "weak_stable": alone_weak == again_weak,
        "weak": alone_weak,
        "strong": alone_strong,
        "hooks_after": count_hooks(adapter),
    }


def exp2_different_layers(adapter: HFHooksAdapter) -> dict[str, object]:
    """Two requests targeting different layers must not perturb each other's tensor."""
    ids = adapter.encode(PROMPT_A)
    base = adapter.activations(ids, make_cfg(adapter, prompt_tag="none"), [2, 6, 10])

    at6 = adapter.activations(ids, make_cfg(adapter, alpha=8.0, layer=6,
                                           prompt_tag="layer6"), [2, 6, 10])
    at2 = adapter.activations(ids, make_cfg(adapter, alpha=8.0, layer=2,
                                           prompt_tag="layer2"), [2, 6, 10])

    def delta(x, layer):
        return float((x[(layer, "resid_pre")] - base[(layer, "resid_pre")]).abs().max())

    # Interventions propagate *forward* through the network, never backward. So the
    # isolation property is directed, and the first version of this check was wrong: it
    # demanded that steering L2 leave L6 untouched, which is not isolation but a claim that
    # the model has no downstream computation. Measured: L2 -> L6 moves by 2.47 and
    # L6 -> L10 by 1.91 (expected computation); L6 -> L2 is exactly 0.0 (no contamination
    # of an earlier layer).
    return {
        "layer6_moves_6": delta(at6, 6),
        "layer6_moves_2": delta(at6, 2),
        "layer6_moves_10": delta(at6, 10),
        "layer2_moves_2": delta(at2, 2),
        "layer2_moves_6": delta(at2, 6),
        "no_backward_contamination": delta(at6, 2) == 0.0,
        "forward_propagation_expected": delta(at2, 6) > 0.0,
        "isolated": delta(at6, 2) == 0.0 and delta(at6, 6) > 0.0,
    }


def exp3_concurrent_threads(adapter: HFHooksAdapter) -> dict[str, object]:
    """The real test: concurrent requests through one model instance.

    Interleaves a baseline with interventions of different strengths and layers, then
    verifies every request's output matches what it produced alone.
    """
    specs = [
        ("baseline", PROMPT_A, make_cfg(adapter, prompt_tag="c0")),
        ("weak_L6", PROMPT_A, make_cfg(adapter, alpha=2.0, layer=6, prompt_tag="c1")),
        ("strong_L6", PROMPT_A, make_cfg(adapter, alpha=8.0, layer=6, prompt_tag="c2")),
        ("strong_L2", PROMPT_A, make_cfg(adapter, alpha=8.0, layer=2, prompt_tag="c3")),
        ("other_prompt", PROMPT_B, make_cfg(adapter, alpha=4.0, layer=6, prompt_tag="c4")),
    ]

    # 1. each request alone
    alone: dict[str, list[int]] = {}
    for name, prompt, config in specs:
        alone[name] = run_one(adapter, prompt, config)

    # 2. all concurrently, twice, to catch order-dependent effects
    results: dict[int, dict[str, list[int]]] = {}
    hook_counts: dict[int, int] = {}
    errors: list[str] = []

    for round_index in range(2):
        barrier = threading.Barrier(len(specs))
        round_out: dict[str, list[int]] = {}

        def worker(name: str, prompt: str, config: Config) -> None:
            try:
                barrier.wait(timeout=60)
                round_out[name] = run_one(adapter, prompt, config)
            except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
                errors.append(f"{name}: {type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=worker, args=item) for item in specs]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=180)
        results[round_index] = round_out
        hook_counts[round_index] = count_hooks(adapter)

    mismatches = []
    for round_index, output in results.items():
        for name, expected in alone.items():
            got = output.get(name)
            if got is None:
                mismatches.append(f"round{round_index}:{name}:missing")
            elif got != expected:
                mismatches.append(f"round{round_index}:{name}:differs")

    return {
        "requests": len(specs),
        "rounds": 2,
        "mismatches": mismatches,
        "errors": errors,
        "hooks_before": hook_counts.get(0, -1),
        "hooks_after_final": count_hooks(adapter),
        "isolated": not mismatches and not errors,
    }


def exp4_cancellation_midway(adapter: HFHooksAdapter) -> dict[str, object]:
    """A request that stops early must leave no hooks and no cache behind."""
    hooks_before = count_hooks(adapter)
    ids = adapter.encode(PROMPT_A)
    cfg = make_cfg(adapter, alpha=8.0, prompt_tag="cancel")

    generated: list[int] = []
    try:
        adapter.generate(ids, cfg, max_new_tokens=64,
                         on_token=lambda i, tok: (_ for _ in ()).throw(
                             KeyboardInterrupt("cancel")) if i == 3 else generated.append(tok))
        cancelled = False
    except KeyboardInterrupt:
        cancelled = True

    hooks_after = count_hooks(adapter)
    # A subsequent normal request must be unaffected.
    after = run_one(adapter, PROMPT_A, make_cfg(adapter, alpha=8.0, prompt_tag="cancel"))
    reference = run_one(adapter, PROMPT_A, make_cfg(adapter, alpha=8.0, prompt_tag="cancel"))

    return {
        "cancelled": cancelled,
        "tokens_before_cancel": len(generated),
        "hooks_before": hooks_before,
        "hooks_after": hooks_after,
        "leaked_hooks": hooks_after - hooks_before,
        "next_request_unaffected": after == reference,
    }


def exp5_failure_during_execution(adapter: HFHooksAdapter) -> dict[str, object]:
    """An exception raised inside a hook must not strand the other hooks."""
    hooks_before = count_hooks(adapter)
    ids = adapter.encode(PROMPT_A)

    bad = InterventionSpec(
        label="bad", kind="activation_steer",
        target={"model_family": "gpt2", "layers": [6], "stream": "resid_pre",
                "positions": {"scope": "all", "applies_at": "every_step"}},
        alpha=4.0, vector=(1.0,) * 768,     # wrong width deliberately? no: correct width
        provenance={"source": "b11"})

    # Force a failure: a layer index the model does not have.
    out_of_range = InterventionSpec(
        label="oor", kind="activation_steer",
        target={"model_family": "gpt2", "layers": [99], "stream": "resid_pre",
                "positions": {"scope": "all", "applies_at": "every_step"}},
        alpha=4.0, vector_ref="vec:oor", provenance={"source": "b11"})

    cfg = Config(model_id="gpt2", model_revision="main",
                 tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                 interventions=(bad,))
    cfg_bad = Config(model_id="gpt2", model_revision="main",
                     tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                     interventions=(out_of_range,))

    raised = False
    try:
        adapter.generate(ids, cfg_bad, max_new_tokens=4)
    except Exception:  # noqa: BLE001 - the point is that something raises
        raised = True

    hooks_after = count_hooks(adapter)
    after = run_one(adapter, PROMPT_A, cfg)
    reference = run_one(adapter, PROMPT_A, cfg)

    return {
        "raised": raised,
        "leaked_hooks": hooks_after - hooks_before,
        "recovered": after == reference,
    }


def exp6_cache_aliasing(adapter: HFHooksAdapter) -> dict[str, object]:
    """Two branches must never share a mutable cache object."""
    ids = adapter.encode(PROMPT_A)
    cfg = make_cfg(adapter, alpha=4.0, prompt_tag="alias")

    shared = adapter.prefill(ids, cfg)
    clone_a = shared.clone()
    clone_b = shared.clone()

    a_tokens, a_cache, _ = adapter.generate(ids, cfg, max_new_tokens=8, cache=clone_a)
    b_tokens, _, _ = adapter.generate(ids, cfg, max_new_tokens=8, cache=clone_b)

    length_after_a = a_cache.past_key_values.get_seq_length()
    shared_length = shared.past_key_values.get_seq_length()

    return {
        "same_cache_object": shared.past_key_values is clone_a.past_key_values,
        "branches_identical": a_tokens == b_tokens,
        "shared_cache_untouched": shared_length == len(ids),
        "branch_cache_grew": length_after_a > shared_length,
        "isolated": (shared.past_key_values is not clone_a.past_key_values
                     and shared_length == len(ids)),
    }


def exp7_after_removal(adapter: HFHooksAdapter) -> dict[str, object]:
    """Repeated requests after an intervention is removed must equal the never-steered run."""
    ids = adapter.encode(PROMPT_A)
    pristine_before = run_one(adapter, PROMPT_A, make_cfg(adapter, prompt_tag="clean"))

    for _ in range(3):
        run_one(adapter, PROMPT_A, make_cfg(adapter, alpha=16.0, prompt_tag="dirty"))

    pristine_after = run_one(adapter, PROMPT_A, make_cfg(adapter, prompt_tag="clean"))

    return {
        "equal": pristine_before == pristine_after,
        "hooks": count_hooks(adapter),
        "tokens": pristine_after,
    }


def exp8_cache_refuses_cross_config_reuse(adapter: HFHooksAdapter) -> dict[str, object]:
    """The guard, exercised on the real adapter: a cache built under one config must not be
    silently reused under another."""
    ids = adapter.encode(PROMPT_A)
    cache = adapter.prefill(ids, make_cfg(adapter, alpha=2.0, prompt_tag="guard"))

    # (a) same config, same prefix -> reuse is permitted
    same_ok = True
    try:
        adapter.prefill(ids, make_cfg(adapter, alpha=2.0, prompt_tag="guard"),
                        reuse=cache, from_position=len(ids))
    except CacheInvalidated:
        same_ok = False

    # (b) different strength -> must raise
    strength_raised = False
    try:
        adapter.prefill(ids, make_cfg(adapter, alpha=9.0, prompt_tag="guard"),
                        reuse=cache, from_position=len(ids))
    except CacheInvalidated:
        strength_raised = True

    # (c) different prompt prefix -> must raise
    #     Reuse `len(ids)` tokens of a cache built from a *different* prompt.
    other_ids = adapter.encode(PROMPT_B)
    other_cache = adapter.prefill(other_ids, make_cfg(adapter, alpha=2.0, prompt_tag="guard"))
    prefix_raised = False
    try:
        adapter.prefill(other_ids[:2] + ids[2:],
                        make_cfg(adapter, alpha=2.0, prompt_tag="guard"),
                        reuse=other_cache, from_position=2)
    except CacheInvalidated:
        prefix_raised = True

    return {
        "same_config_allows_reuse": same_ok,
        "different_strength_raises": strength_raised,
        "different_prefix_raises": prefix_raised,
        "behaves_like_contract_b": strength_raised and prefix_raised and same_ok,
    }


# --------------------------------------------------------------------------- #
def main() -> int:
    print("B-11 — per-request isolation (GPT-2 small, CPU)")
    print("=" * 74)
    t0 = time.perf_counter()
    adapter = HFHooksAdapter(model_id="gpt2").load()
    print(f"loaded {adapter.model_id} weight_hash={adapter.weight_hash[:20]}…")
    print(f"baseline registered hooks: {count_hooks(adapter)}\n")

    experiments = [
        ("1_sequential_different_strength", exp1_sequential_different_strength),
        ("2_different_layers", exp2_different_layers),
        ("3_concurrent_threads", exp3_concurrent_threads),
        ("4_cancellation_midway", exp4_cancellation_midway),
        ("5_failure_during_execution", exp5_failure_during_execution),
        ("6_cache_aliasing", exp6_cache_aliasing),
        ("7_after_removal", exp7_after_removal),
        ("8_cache_refuses_cross_config_reuse", exp8_cache_refuses_cross_config_reuse),
    ]

    # Explicit pass criteria. An earlier version guessed the verdict from whichever of
    # several keys happened to exist, which marked a passing experiment as "CHECK" purely
    # because its result dict used different key names.
    criteria = {
        "1_sequential_different_strength": lambda r: r.get("weak_stable") is True
        and r.get("hooks_after") == 0,
        "2_different_layers": lambda r: r.get("isolated") is True,
        "3_concurrent_threads": lambda r: r.get("isolated") is True and not r.get("mismatches")
        and r.get("hooks_after_final") == 0,
        "4_cancellation_midway": lambda r: r.get("cancelled") is True
        and r.get("leaked_hooks") == 0 and r.get("next_request_unaffected") is True,
        "5_failure_during_execution": lambda r: r.get("raised") is True
        and r.get("leaked_hooks") == 0 and r.get("recovered") is True,
        "6_cache_aliasing": lambda r: r.get("isolated") is True,
        "7_after_removal": lambda r: r.get("equal") is True and r.get("hooks") == 0,
        "8_cache_refuses_cross_config_reuse": lambda r: r.get("behaves_like_contract_b")
        is True,
    }

    failed: list[str] = []
    for name, fn in experiments:
        started = time.perf_counter()
        try:
            outcome = fn(adapter)
        except Exception as exc:  # noqa: BLE001
            outcome = {"error": f"{type(exc).__name__}: {exc}"}
        elapsed = time.perf_counter() - started
        try:
            verdict = bool(criteria[name](outcome))
        except Exception:  # noqa: BLE001
            verdict = False
        RESULTS[name] = {"result": outcome, "seconds": round(elapsed, 3),
                         "passed": verdict}
        if not verdict:
            failed.append(name)
        print(f"[{'OK ' if verdict else 'FAIL'}] {name:<34} {elapsed:6.2f}s  "
              f"{json.dumps(outcome, default=str)[:110]}")

    elapsed = time.perf_counter() - t0
    final_hooks = count_hooks(adapter)
    RESULTS["summary"] = {
        "seconds": round(elapsed, 2),
        "final_hook_count": final_hooks,
        "hook_leak": final_hooks > 0,
        "failed_experiments": failed,
        "isolation_established": final_hooks == 0 and not failed,
        "execution_boundary": "one in-flight forward per model instance "
                              "(HFHooksAdapter.MAX_IN_FLIGHT)",
        "env": {"device": "cpu", "dtype": "float32", "model": adapter.model_id},
    }

    out = ROOT / "experiments" / "results" / "b11_isolation.json"
    out.write_text(json.dumps(RESULTS, indent=2, default=str))
    print("=" * 74)
    print(f"final hook count: {final_hooks}  (must be 0: hooks are per-request)")
    if failed:
        print(f"FAILED: {', '.join(failed)}")
    else:
        print("all 8 isolation experiments passed")
    print(f"wrote {out.relative_to(ROOT)} in {elapsed:.1f}s")
    return 0 if final_hooks == 0 and not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
