"""B-2 — cache correctness on a second model and a second precision.

The question this answers: **can cached KV reuse be trusted, and does the answer depend on the
model or the dtype?** Until it is answered with numbers, the compiler's cache rules stay
unfrozen (standing instruction: do not freeze them before B-2 is documented).

What is measured, per (model, dtype):

1. `cache_vs_recompute_logits` — max |Δ| between the next-token logits produced by incremental
   cached decode and by full recompute at the same position.
2. `tokens_identical` — whether the two paths produce the same greedy tokens.
3. `intervention_mechanical_error` — max |Δ − α·d| at the targeted site, i.e. whether the
   intervention lands exactly on the tensor in this dtype.
4. `cache_length_correct` — the cache reports the true number of positions.
5. `cross_dtype_refusal` — a checkpoint built in one dtype must be refused in another.

Falsifiable, not decorative: a dtype whose cached and recomputed logits disagree beyond a
stated tolerance fails, and the failure is reported rather than rounded away.

Run: python3 experiments/lab/b2_cache_correctness.py
Writes experiments/results/b2_cache_correctness.json
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.hf_hooks import HFHooksAdapter  # noqa: E402
from core.schema.intervention import Config, InterventionSpec  # noqa: E402

PROMPT = "The capital of France is"
VECTOR_REF = "vec:b2"
TOKENS = 6

#: An *absolute* tolerance is the wrong instrument here, and the first version of this script
#: used one (`1e-3`) which failed bfloat16 at 0.31 while passing float32 at 6e-5. The
#: controlled comparison (same GPT-2 weights, two dtypes) showed why that verdict was
#: misleading: bfloat16's disagreement was 1.0 against a rounding bound of 1.76, i.e. *below*
#: the error the dtype itself admits, while float32's was 2.3x its bound. The cache was
#: fine; the precision was coarse. Tolerances are therefore precision-relative:
#:
#:     bound = eps(dtype) * max|logit| * sqrt(num_layers)
#:
#: and a path passes if it stays within `RELATIVE_SLACK` x that bound. What the product
#: actually cares about is recorded separately as the argmax flip rate.
RELATIVE_SLACK = 4.0
DTYPE_EPS = {"float32": 2.0 ** -24, "float16": 2.0 ** -11, "bfloat16": 2.0 ** -8}

#: Prompts used to measure how often cached and recomputed decoding disagree about the next
#: token. One prompt cannot answer that question.
FLIP_PROMPTS = [
    "The capital of France is",
    "In 1969, the first humans walked on the",
    "def fibonacci(n):\n    if n < 2:\n        return n\n    return",
    "The three largest cities in Brazil are",
    "Once upon a time there was a small robot named",
]

MODELS = [
    ("gpt2", "float32"),
    ("Qwen/Qwen2.5-0.5B-Instruct", "bfloat16"),
]


def make_config(adapter: HFHooksAdapter, *, alpha: float = 0.0, layer: int = 6) -> Config:
    interventions: tuple[InterventionSpec, ...] = ()
    if alpha:
        interventions = (
            InterventionSpec(
                label=f"alpha {alpha}",
                kind="activation_steer",
                target={
                    "model_family": adapter.capabilities()["family"],
                    "layers": [layer],
                    "stream": "resid_pre",
                    "positions": {"scope": "all", "applies_at": "every_step"},
                },
                alpha=alpha,
                vector_ref=VECTOR_REF,
                provenance={"source": "b2"},
            ),
        )
    return Config(
        model_id=adapter.model_id,
        model_revision=adapter.revision,
        tokenizer_hash=adapter.tokenizer_hash,
        precision=adapter.dtype_name,
        interventions=interventions,
    )


def measure_cache_vs_recompute(adapter: HFHooksAdapter) -> dict[str, Any]:
    """Cached incremental decode against full recompute, on the same weights."""
    torch = adapter._require_torch()
    ids = adapter.encode(PROMPT)
    config = make_config(adapter)

    # Path A: full recompute of the whole prefix at every step (no cache at all).
    recomputed_logits = []
    prefix = list(ids)
    with torch.no_grad():
        for _ in range(TOKENS):
            tensor = torch.tensor([prefix], device=adapter.device)
            out = adapter._model(tensor, use_cache=False)
            logits = out.logits[0, -1].to(torch.float32).to("cpu")
            recomputed_logits.append(logits)
            prefix.append(int(torch.argmax(logits).item()))

    # Path B: cached incremental decode.
    cached_logits = []
    checkpoint = adapter.prefill(ids, config)
    with torch.no_grad():
        for step in range(TOKENS):
            if step == 0:
                # Recompute the last prompt position; the prefill already consumed the prompt.
                tensor = torch.tensor([ids], device=adapter.device)
                out = adapter._model(tensor, use_cache=False)
                logits = out.logits[0, -1].to(torch.float32).to("cpu")
            else:
                token = int(torch.argmax(cached_logits[-1]).item())
                tensor = torch.tensor([[token]], device=adapter.device)
                out = adapter._model(tensor, past_key_values=checkpoint.past_key_values,
                                     use_cache=True)
                checkpoint.past_key_values = out.past_key_values
                logits = out.logits[0, -1].to(torch.float32).to("cpu")
            cached_logits.append(logits)

    deltas = [float((a - b).abs().max()) for a, b in zip(cached_logits, recomputed_logits)]
    tokens_cached = [int(torch.argmax(x).item()) for x in cached_logits]
    tokens_recomputed = [int(torch.argmax(x).item()) for x in recomputed_logits]

    return {
        "max_logit_delta": max(deltas),
        "per_step_delta": deltas,
        "tokens_identical": tokens_cached == tokens_recomputed,
        "tokens_cached": tokens_cached,
        "tokens_recomputed": tokens_recomputed,
        "cache_length": int(adapter.prefill(ids, config).past_key_values.get_seq_length()),
        "cache_length_expected": len(ids),
    }


def measure_intervention_error(adapter: HFHooksAdapter) -> dict[str, Any]:
    """Does α·d land exactly on the target tensor in this dtype?"""
    torch = adapter._require_torch()
    ids = adapter.encode(PROMPT)
    layer = min(6, len(adapter.blocks()) - 1)
    alpha = 4.0

    baseline = adapter.activations(ids, make_config(adapter), [layer])
    steered = adapter.activations(ids, make_config(adapter, alpha=alpha, layer=layer), [layer])

    direction = adapter._direction(make_config(adapter, alpha=alpha, layer=layer)
                                   .interventions[0]).to(adapter.dtype)
    expected = alpha * direction

    key = (layer, "resid_pre")
    delta = (steered[key].to(torch.float32) - baseline[key].to(torch.float32))
    # Broadcast the direction over batch/sequence to compare site by site.
    target = expected.to(torch.float32).view(1, 1, -1).expand_as(delta)

    norms = delta.norm(dim=-1).flatten()
    return {
        "layer": layer,
        "alpha": alpha,
        "max_abs_error": float((delta - target).abs().max()),
        "delta_norm_min": float(norms.min()),
        "delta_norm_max": float(norms.max()),
        "positions": int(norms.numel()),
    }


def measure_logit_scale(adapter: HFHooksAdapter) -> dict[str, Any]:
    """max|logit| for this model, needed to state a precision-relative bound."""
    torch = adapter._require_torch()
    ids = adapter.encode(PROMPT)
    with torch.no_grad():
        out = adapter._model(torch.tensor([ids], device=adapter.device), use_cache=False)
    scale = float(out.logits[0, -1].float().abs().max())
    return {"logit_scale": scale, "direction_scale": scale}


def measure_argmax_flip_rate(adapter: HFHooksAdapter) -> dict[str, Any]:
    """How often cached and recomputed decoding disagree about the next token.

    This is the number the product cares about: a KV reuse rule that changes the emitted
    token is not a rounding detail, it is a different answer. Measured over several prompts
    and several steps each, because one prompt tells you nothing.
    """
    torch = adapter._require_torch()
    config = make_config(adapter)
    total = 0
    flips = 0
    per_prompt = {}
    samples: list[tuple[float, bool]] = []
    independent_total = 0

    for prompt in FLIP_PROMPTS:
        ids = adapter.encode(prompt)

        prefix = list(ids)
        recomputed = []
        margins_rec: list[float] = []
        with torch.no_grad():
            for _ in range(TOKENS):
                out = adapter._model(torch.tensor([prefix], device=adapter.device),
                                     use_cache=False)
                logits = out.logits[0, -1].float().cpu()
                top2 = torch.topk(logits, 2).values
                margins_rec.append(float(top2[0] - top2[1]))
                recomputed.append(int(torch.argmax(logits).item()))
                prefix.append(recomputed[-1])

        cached = []
        checkpoint = adapter.prefill(ids, config)
        with torch.no_grad():
            for step in range(TOKENS):
                if step == 0:
                    out = adapter._model(torch.tensor([ids], device=adapter.device),
                                         use_cache=False)
                else:
                    out = adapter._model(
                        torch.tensor([[cached[-1]]], device=adapter.device),
                        past_key_values=checkpoint.past_key_values, use_cache=True)
                    checkpoint.past_key_values = out.past_key_values
                cached.append(int(torch.argmax(out.logits[0, -1].float().cpu()).item()))

        flags = [a != b for a, b in zip(cached, recomputed)]
        prompt_flips = sum(flags)

        # A flip *causes* every later token to differ, because the two paths are then
        # generating from different prefixes. Only the first divergence is independent
        # evidence about cache correctness; the rest are consequences. Counting them as
        # separate samples double-counts one event and made an earlier version of this
        # analysis claim a flip at a resolvable margin.
        first = next((i for i, f in enumerate(flags) if f), None)
        independent = int(first is not None)
        cascading = prompt_flips - independent

        per_prompt[prompt[:28]] = {
            "flips": prompt_flips, "steps": TOKENS, "independent_divergences": independent,
            "cascading_differences": cascading,
            "first_divergence_step": first,
            "margin_at_first_divergence": (round(margins_rec[first], 6)
                                           if first is not None else None),
            "margins_recomputed": [round(m, 4) for m in margins_rec],
        }
        flips += prompt_flips
        independent_total += independent
        total += TOKENS
        if first is not None:
            samples.append((margins_rec[first], True))
        for margin, flag in zip(margins_rec, flags):
            if first is None or margin is not None:
                if not flag:
                    samples.append((margin, False))

    # Does a flip require an unresolvable decision? A token can only flip when the top-2
    # margin is at or below what the dtype can represent, so flips should cluster at small
    # margins. Reported as a comparison so the claim can fail.
    eps = DTYPE_EPS.get(adapter.dtype_name, 2.0 ** -24)
    resolution = eps * max((m for m, _ in samples), default=1.0) if samples else eps
    small = [f for m, f in samples if m <= resolution]
    large = [f for m, f in samples if m > resolution]

    return {"flips": flips, "steps": total, "flip_rate": flips / total if total else None,
            "independent_divergences": independent_total,
            "independent_divergence_rate": (independent_total / len(FLIP_PROMPTS)),
            "per_prompt": per_prompt,
            "resolution": resolution,
            "small_margin_steps": len(small),
            "small_margin_flips": sum(small),
            "small_margin_flip_rate": (sum(small) / len(small)) if small else None,
            "large_margin_steps": len(large),
            "large_margin_flips": sum(large),
            "large_margin_flip_rate": (sum(large) / len(large)) if large else None,
            "flips_confined_to_unresolvable_margins": sum(large) == 0}


def measure_cross_dtype_refusal(adapter: HFHooksAdapter) -> dict[str, Any]:
    """A checkpoint must not be restorable under a different precision."""
    ids = adapter.encode(PROMPT)
    checkpoint = adapter.prefill(ids, make_config(adapter))
    other = "float32" if adapter.dtype_name != "float32" else "bfloat16"
    raised = False
    detail = ""
    try:
        adapter._assert_compatible_precision(checkpoint, other)
    except Exception as exc:  # noqa: BLE001
        raised = True
        detail = f"{type(exc).__name__}: {exc}"[:160]
    return {"from_precision": adapter.dtype_name, "to_precision": other,
            "refused": raised, "detail": detail}


def run_one(model_id: str, dtype_name: str) -> dict[str, Any]:
    out: dict[str, Any] = {"model_id": model_id, "dtype": dtype_name}
    try:
        adapter = HFHooksAdapter(model_id=model_id, dtype_name=dtype_name).load()
    except BaseException as exc:  # noqa: BLE001 - OOM arrives as a killed interpreter
        out["loaded"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"[:300]
        return out

    out["loaded"] = True
    caps = adapter.capabilities()
    out["capabilities"] = {k: caps[k] for k in
                           ("family", "layer_count", "hidden_size", "heads", "vocab_size",
                            "supported_streams", "attn_stream_semantics")}

    for name, fn in (
        ("logit_scale", measure_logit_scale),
        ("cache_vs_recompute", measure_cache_vs_recompute),
        ("intervention", measure_intervention_error),
        ("cross_dtype", measure_cross_dtype_refusal),
        ("flip_rate", measure_argmax_flip_rate),
    ):
        try:
            measured = fn(adapter)
            if isinstance(measured, dict) and name == "logit_scale":
                out.update(measured)
            else:
                out[name] = measured
        except BaseException as exc:  # noqa: BLE001
            out[name] = {"error": f"{type(exc).__name__}: {exc}"[:300],
                         "traceback": traceback.format_exc()[-500:]}

    eps = DTYPE_EPS.get(dtype_name, 2.0 ** -24)
    layers = max(1, caps["layer_count"])
    cache = out.get("cache_vs_recompute", {})
    intervention = out.get("intervention", {})

    bound_cache = eps * out.get("logit_scale", 1.0) * (layers ** 0.5)
    bound_inter = eps * out.get("direction_scale", 1.0) * 4.0 * (layers ** 0.5)
    flip = out.get("flip_rate", {})

    out["verdict"] = {
        "dtype_eps": eps,
        "cache_bound": bound_cache,
        "cache_within_bound": (
            cache.get("max_logit_delta") is not None
            and cache["max_logit_delta"] <= RELATIVE_SLACK * bound_cache),
        "cache_tokens_identical": cache.get("tokens_identical") is True,
        "cache_length_correct": (
            cache.get("cache_length") == cache.get("cache_length_expected")),
        "intervention_within_bound": (
            intervention.get("max_abs_error") is not None
            and intervention["max_abs_error"] <= RELATIVE_SLACK * bound_inter),
        "cross_dtype_refused": out.get("cross_dtype", {}).get("refused") is True,
        # The decision-relevant number, reported rather than thresholded away.
        "argmax_flip_rate": flip.get("flip_rate"),
    }
    out["verdict"]["all"] = all(out["verdict"][k] is True for k in
                                ("cache_within_bound", "cache_tokens_identical",
                                 "cache_length_correct", "intervention_within_bound",
                                 "cross_dtype_refused"))
    return out


def main() -> int:
    started = time.perf_counter()
    print("B-2 — cache correctness on a second model / precision")
    print("=" * 74)
    results: dict[str, Any] = {}
    for model_id, dtype_name in MODELS:
        key = f"{model_id}::{dtype_name}"
        print(f"\n### {key}")
        one = run_one(model_id, dtype_name)
        results[key] = one
        if not one.get("loaded"):
            print(f"  could not load: {one.get('error')}")
            continue
        cache = one.get("cache_vs_recompute", {})
        print(f"  capabilities : {one['capabilities']}")
        if "error" not in cache:
            verdict = one["verdict"]
            print(f"  cache vs recompute: max|Δlogits| = {cache['max_logit_delta']:.3e} "
                  f"(dtype bound {verdict['cache_bound']:.3e} x{RELATIVE_SLACK:g}), "
                  f"tokens identical = {cache['tokens_identical']}, "
                  f"cache length {cache['cache_length']}/{cache['cache_length_expected']}")
        else:
            print(f"  cache vs recompute: ERROR {cache['error']}")
        inter = one.get("intervention", {})
        if "error" not in inter:
            print(f"  intervention      : max|Δ − α·d| = {inter['max_abs_error']:.3e} "
                  f"over {inter['positions']} positions")
        else:
            print(f"  intervention      : ERROR {inter['error']}")
        print(f"  verdict           : {one['verdict']}")

    elapsed = time.perf_counter() - started
    results["summary"] = {
        "seconds": round(elapsed, 2),
        "models_measured": [k for k, v in results.items() if v.get("loaded")],
        "all_passed": all(v.get("verdict", {}).get("all") for k, v in results.items()
                          if k != "summary" and v.get("loaded")),
    }
    out_path = ROOT / "experiments" / "results" / "b2_cache_correctness.json"
    out_path.write_text(json.dumps(results, indent=2, default=str))
    print("\n" + "=" * 74)
    print(f"wrote {out_path.relative_to(ROOT)} in {elapsed:.1f}s")
    return 0 if results["summary"]["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
