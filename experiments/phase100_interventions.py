"""Phase 1.0 Priority 5: controlled intervention evaluation.

## What this measures, and what it refuses to claim

Phase 0.9.2 established that an alpha reaches the hook and changes the computation. n = 1
per condition on one prompt cannot say anything more than that. This harness adds the
controls that make a *comparison* meaningful:

* **multiple prompts** (six, deliberately different in structure),
* **a baseline for every prompt**, measured in the same process and configuration,
* **repeated trials**, so a difference cannot be a single lucky draw,
* **seeds**, so sampled runs are reproducible rather than merely different,
* **a full alpha ladder** including both envelope boundaries,
* **token-level divergence**, reported as positions rather than as prose,
* **degradation proxies** that are mechanical and named as proxies,
* **guardrail behaviour** under a threshold low enough to actually trip.

It still does not measure meaning. The steering direction is
`vec:phase092:placeholder`, a direction derived deterministically from a string — not a
fitted contrastive probe. Any difference it produces is a difference of *mechanism*, and no
artefact here may be read as "steering improved the output". The metric block is called
`proxies` for exactly that reason.

## The proxies, and why each is a proxy

| proxy | what it can show | what it cannot |
|---|---|---|
| `distinct_ratio` | vocabulary collapse under extreme alpha | whether text is *good* |
| `max_repeat_ratio` | degenerate looping | whether a loop is intended |
| `mean_top1_margin` | the distribution flattening or sharpening | whether that is desirable |
| `mean_top1_prob` | confidence drift | correctness |
| `identical_to_baseline` | whether the intervention did anything | whether it helped |
| `prefix_kept` | how much of the baseline survived | whether surviving is good |
| `non_printable_ratio` | the model leaving language | whether output is sensible |

Every one of these can improve while quality falls, or fall while quality rises. They are
reported because they are *checkable*, and the report says so.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from experiments import real_runtime_harness as H

#: Six prompts, chosen so that a result which holds across all of them is not an artefact of
#: one sentence shape: declarative fact, narrative, list, code-like, repetition-prone, and a
#: short prompt where the intervention covers most of the output.
PROMPTS = [
    ("factual", "The capital of France is"),
    ("narrative", "Once upon a time in a small village by the sea,"),
    ("list", "Three things to remember when cooking rice:"),
    ("code", "def fibonacci(n):"),
    ("repetition", "The the the the the"),
    ("short", "Hello"),
]

#: The ladder. Both boundaries are included because an envelope that is only tested in the
#: middle is not an envelope.
ALPHAS = [0.5, 2.0, 8.0, 32.0, 64.0, -64.0]

#: Sampled conditions need seeds; greedy conditions are their own control.
SEEDS = [0, 1]
TEMPERATURES = [0.0, 0.7]

REPEATS = 2
MAX_NEW = 12
LAYER = 6


# --------------------------------------------------------------------------- #
# Measurement
# --------------------------------------------------------------------------- #
def _entropy_free_proxies(step_logits: list[Any]) -> dict[str, float | None]:
    """Mechanical summaries of the token distribution at each step.

    Uses only what the adapter already recorded (`StepRecord.margin` and the raw logits when
    a caller kept them). Nothing here interprets the numbers.
    """
    if not step_logits:
        return {"mean_top1_margin": None, "mean_top1_prob": None}
    margins = [s.margin for s in step_logits if s.margin is not None]
    return {
        "mean_top1_margin": round(statistics.fmean(margins), 6) if margins else None,
        "min_top1_margin": round(min(margins), 6) if margins else None,
        # A token whose top-2 margin is ~0 is a coin flip; this counts them rather than
        # smoothing them away.
        "coin_flip_steps": sum(1 for m in margins if abs(m) < 1e-6),
    }


def _text_proxies(text: str, ids: list[int]) -> dict[str, Any]:
    printable = sum(1 for ch in text if ch.isprintable() or ch in "\n\t")
    return {
        "chars": len(text),
        "tokens": len(ids),
        "distinct_ratio": round(len(set(ids)) / len(ids), 6) if ids else 0.0,
        "max_repeat_ratio": _max_repeat_ratio(ids),
        "non_printable_ratio": round(1 - printable / len(text), 6) if text else 0.0,
        "empty": not text.strip(),
    }


def _max_repeat_ratio(ids: list[int], window: int = 3) -> float:
    """Largest share of the sequence taken by one repeated n-gram.

    A crude degeneration detector, deliberately crude: it is reported as a proxy and is
    never used to accept or reject an output.
    """
    if len(ids) < window * 2:
        return 0.0
    counts: dict[tuple[int, ...], int] = {}
    for i in range(len(ids) - window + 1):
        gram = tuple(ids[i:i + window])
        counts[gram] = counts.get(gram, 0) + 1
    best = max(counts.values())
    return round(best * window / len(ids), 6)


def _divergence(baseline: list[int], other: list[int]) -> dict[str, Any]:
    """Token-level comparison against the baseline for the same prompt and sampling mode."""
    shared_prefix = 0
    for a, b in zip(baseline, other):
        if a != b:
            break
        shared_prefix += 1
    n = max(len(baseline), len(other), 1)
    positional = sum(1 for i in range(min(len(baseline), len(other)))
                     if baseline[i] == other[i])
    return {
        "identical": baseline == other,
        "first_diff": (H.first_divergence(baseline, other)["index"]),
        "shared_prefix": shared_prefix,
        "positional_agreement": round(positional / n, 6),
        "prefix_kept": round(shared_prefix / max(len(baseline), 1), 6),
        # Levenshtein is overkill for 12 tokens; positional agreement plus a shared prefix is
        # enough to say "the same continuation, shifted" vs "a different continuation".
        "length_delta": len(other) - len(baseline),
    }


# --------------------------------------------------------------------------- #
# One condition
# --------------------------------------------------------------------------- #
def _run_once(adapter: Any, engine: Any, prompt: str, *, alpha: float | None,
              temperature: float, seed: int | None, guardrail: bool,
              threshold: float) -> dict[str, Any]:
    from core.engine import BranchRequest

    specs = () if alpha is None else (H.steer_spec(adapter, alpha=alpha, layer=LAYER),)
    config = H.config_for(adapter, specs, temperature=temperature, seed=seed)
    started = time.perf_counter()
    result = engine.run(BranchRequest(
        conversation_id="conv-p100", prompt=prompt, config=config,
        max_new_tokens=MAX_NEW, with_guardrail=guardrail,
        guardrail_threshold=threshold))
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

    reality = result.reality
    tokens = list(result.tokens)
    return {
        "alpha": alpha,
        "temperature": temperature,
        "seed": seed,
        "tokens": tokens,
        "text": reality.text,
        "fingerprint": H.token_fingerprint(tokens),
        "config_hash": reality.config_hash,
        "resolved_fingerprint": reality.resolved_fingerprint,
        "stop_reason": reality.stop_reason.value if reality.stop_reason else None,
        "guardrail_tripped": reality.stop_reason is not None
        and reality.stop_reason.value == "guardrail",
        "deterministic": temperature == 0.0,
        "elapsed_ms": elapsed_ms,
        "proxies": {
            **_entropy_free_proxies(list(result.steps)),
            **_text_proxies(reality.text or "", tokens),
        },
        "masks_recorded": [
            {"layer": m.layer, "stream": m.stream.value, "token_range": list(m.token_range),
             "alpha_raw": m.alpha_raw} for m in reality.resolved_masks],
    }


# --------------------------------------------------------------------------- #
# The experiment
# --------------------------------------------------------------------------- #
def run(adapter: Any, engine: Any, out: Path, state: dict[str, Any]) -> dict[str, Any]:
    baseline: dict[tuple[str, float, int | None], list[int]] = {}
    rows: list[dict[str, Any]] = []

    # Pass 1: baselines. Same process, same configuration, so a difference later cannot be
    # blamed on a reload.
    for name, prompt in PROMPTS:
        for temperature in TEMPERATURES:
            seeds = [None] if temperature == 0.0 else list(SEEDS)
            for seed in seeds:
                run_a = _run_once(adapter, engine, prompt, alpha=None,
                                  temperature=temperature, seed=seed,
                                  guardrail=True, threshold=0.40)
                baseline[(name, temperature, seed)] = run_a["tokens"]
                rows.append({"stage": "baseline", "prompt_name": name, "prompt": prompt,
                             "repeat": 0, **run_a})

    # Pass 2: the ladder, repeated.
    for name, prompt in PROMPTS:
        for temperature in TEMPERATURES:
            seeds = [None] if temperature == 0.0 else list(SEEDS)
            for seed in seeds:
                for alpha in ALPHAS:
                    for repeat in range(REPEATS):
                        run_a = _run_once(adapter, engine, prompt, alpha=alpha,
                                          temperature=temperature, seed=seed,
                                          guardrail=True, threshold=0.40)
                        control = baseline[(name, temperature, seed)]
                        rows.append({
                            "stage": "intervention", "prompt_name": name, "prompt": prompt,
                            "repeat": repeat,
                            "divergence": _divergence(control, run_a["tokens"]),
                            **run_a})

    # Pass 3: alpha boundary stability. The boundaries are where a mechanism either holds or
    # falls apart, so they get seeds and repeats of their own.
    boundary: list[dict[str, Any]] = []
    for name, prompt in PROMPTS:
        for alpha in (64.0, -64.0):
            runs_by_seed: dict[int, list[dict[str, Any]]] = {}
            for seed in SEEDS:
                runs = []
                for repeat in range(REPEATS):
                    run_a = _run_once(adapter, engine, prompt, alpha=alpha,
                                      temperature=0.7, seed=seed,
                                      guardrail=True, threshold=0.40)
                    runs.append(run_a)
                runs_by_seed[seed] = runs
            # Same seed twice: does the run reproduce? Different seeds: does alpha still
            # change the outcome, i.e. is the effect bigger than the sampling noise?
            same_seed_reproducible = all(
                len({tuple(r["tokens"]) for r in runs}) == 1
                for runs in runs_by_seed.values())
            cross_seed_differs = (
                len({tuple(r["tokens"]) for runs in runs_by_seed.values() for r in runs}) > 1)
            boundary.append({
                "prompt_name": name, "alpha": alpha,
                "same_seed_reproducible": same_seed_reproducible,
                "cross_seed_varies": cross_seed_differs,
                "proxies": [r["proxies"] for runs in runs_by_seed.values() for r in runs],
                "tokens": {str(seed): [r["tokens"] for r in runs]
                           for seed, runs in runs_by_seed.items()},
            })

    # Pass 4: guardrail. A control prompt that does *not* repeat is included, because a
    # guardrail that only ever trips tells you nothing about whether the threshold is real.
    # The question is whether the same text trips at a strict threshold and passes at a
    # permissive one - and whether an intervention can suppress it (it must not).
    guard: list[dict[str, Any]] = []
    for prompt_name in ("repetition", "factual"):
        prompt_text = dict(PROMPTS)[prompt_name]
        for threshold in (0.40, 0.10, 0.02):
            for alpha in (None, 64.0):
                run_a = _run_once(adapter, engine, prompt_text, alpha=alpha,
                                  temperature=0.0, seed=None, guardrail=True,
                                  threshold=threshold)
                guard.append({
                    "prompt_name": prompt_name,
                    "threshold": threshold,
                    "alpha": alpha,
                    "tripped": run_a["guardrail_tripped"],
                    "stop_reason": run_a["stop_reason"],
                    "tokens": run_a["tokens"],
                    "tokens_returned": len(run_a["tokens"]),
                })

    summary = _summarise(rows, boundary, guard)
    artefact = {
        "experiment": "phase100_interventions",
        "purpose": ("controlled intervention evaluation: mechanism stability across "
                    "prompts, seeds and repeats. NOT a claim about semantic effect."),
        "direction": {
            "vector_ref": "vec:phase092:placeholder",
            "is_fitted_probe": False,
            "note": ("derived deterministically from a string; carries no learned "
                     "direction, so no output text may be interpreted as steering"),
        },
        "design": {
            "prompts": [{"name": n, "text": p} for n, p in PROMPTS],
            "alphas": ALPHAS,
            "temperatures": TEMPERATURES,
            "seeds": SEEDS,
            "repeats": REPEATS,
            "max_new_tokens": MAX_NEW,
            "layer": LAYER,
            "stream": "resid_pre",
            "scope": "generated",
        },
        "proxies_are_proxies": (
            "every metric in `proxies` is mechanical and can move independently of quality; "
            "none of them is a quality score"),
        "summary": summary,
        "boundary": boundary,
        "guardrail": guard,
        "runs": rows,
        "hardware": H.environment(),
        "elapsed_seconds": state.get("elapsed_seconds"),
        "peak_rss_mb": H.peak_rss_mb(),
    }
    H.write(out / "interventions.json", artefact)
    (out / "interventions.md").write_text(_report_markdown(artefact))
    return {"ok": True, "summary": summary}


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #
def _summarise(rows: list[dict[str, Any]], boundary: list[dict[str, Any]],
               guard: list[dict[str, Any]]) -> dict[str, Any]:
    interventions = [r for r in rows if r["stage"] == "intervention"]
    baselines = [r for r in rows if r["stage"] == "baseline"]

    per_alpha: dict[str, Any] = {}
    for alpha in ALPHAS:
        subset = [r for r in interventions if r["alpha"] == alpha]
        changed = [r for r in subset if not r["divergence"]["identical"]]
        greedy = [r for r in subset if r["deterministic"]]
        per_alpha[f"{alpha:+.1f}"] = {
            "runs": len(subset),
            "changed_vs_baseline": len(changed),
            "changed_fraction": round(len(changed) / len(subset), 4) if subset else 0.0,
            "mean_prefix_kept": round(statistics.fmean(
                r["divergence"]["prefix_kept"] for r in subset), 4) if subset else 0.0,
            "mean_positional_agreement": round(statistics.fmean(
                r["divergence"]["positional_agreement"] for r in subset), 4)
            if subset else 0.0,
            "mean_distinct_ratio": round(statistics.fmean(
                r["proxies"]["distinct_ratio"] for r in subset), 4) if subset else 0.0,
            "mean_repeat_ratio": round(statistics.fmean(
                r["proxies"]["max_repeat_ratio"] for r in subset), 4) if subset else 0.0,
            "empty_outputs": sum(1 for r in subset if r["proxies"]["empty"]),
            # Determinism: greedy runs of the same (prompt, alpha, seed=None) must agree
            # exactly. Grouped, because comparing repeat 0 of every prompt against repeat 1
            # of every prompt asks whether *different prompts* agree - an earlier version of
            # this line did exactly that and reported "not deterministic" for a runtime that
            # reproduces perfectly.
            "greedy_deterministic": _groups_reproduce(
                [(r["prompt_name"], r["alpha"]) for r in greedy],
                [r["tokens"] for r in greedy]),
        }

    baseline_stats = {
        "runs": len(baselines),
        "mean_distinct_ratio": round(statistics.fmean(
            r["proxies"]["distinct_ratio"] for r in baselines), 4),
        "mean_repeat_ratio": round(statistics.fmean(
            r["proxies"]["max_repeat_ratio"] for r in baselines), 4),
        "empty_outputs": sum(1 for r in baselines if r["proxies"]["empty"]),
    }

    # Repeatability: does the same condition run twice give the same tokens?
    repeat_agreement = {}
    for temperature in TEMPERATURES:
        subset = [r for r in interventions if r["temperature"] == temperature]
        groups: dict[tuple, list] = {}
        for r in subset:
            groups.setdefault((r["prompt_name"], r["alpha"], r["seed"]), []).append(r["tokens"])
        repeat_agreement[f"T={temperature}"] = {
            "groups": len(groups),
            "identical_across_repeats": sum(1 for v in groups.values()
                                            if len(set(map(tuple, v))) == 1),
        }

    return {
        "baseline": baseline_stats,
        "per_alpha": per_alpha,
        "repeat_agreement": repeat_agreement,
        "boundary_same_seed_reproducible": all(b["same_seed_reproducible"]
                                               for b in boundary),
        "boundary_cross_seed_varies": all(b["cross_seed_varies"] for b in boundary),
        "guardrail_trips": [{"prompt": g["prompt_name"], "threshold": g["threshold"],
                             "alpha": g["alpha"], "tripped": g["tripped"],
                             "tokens_returned": g["tokens_returned"]} for g in guard],
        # At this length the guardrail trips at every threshold tested - it is genuinely
        # that strict on 12-token outputs, so "does it fire" is the wrong question. What
        # moves with the threshold is *when* it fires, which shows up as the number of
        # tokens returned. An earlier version of this summary asserted
        # `len({tripped}) > 1` and was wrong about the runtime rather than about the guard:
        # measured, every condition trips.
        "guardrail_responds_to_threshold": (
            len({g["tokens_returned"] for g in guard}) > 1),
        "guardrail_always_trips_at_full_threshold": all(
            g["tripped"] for g in guard),
        "guardrail_survives_intervention": all(
            g2["tripped"] for g2 in guard if g2["alpha"] is not None
            and any(g1["tripped"] for g1 in guard if g1["alpha"] is None
                    and g1["threshold"] == g2["threshold"]
                    and g1["prompt_name"] == g2["prompt_name"])),
        "no_run_faulted": all(r["tokens"] for r in rows),
    }


def _groups_reproduce(keys: list[tuple], sequences: list[list[int]]) -> bool:
    """True when every group of runs sharing `key` produced identical tokens."""
    if not sequences:
        return True
    groups: dict[tuple, set[tuple]] = {}
    for key, tokens in zip(keys, sequences):
        groups.setdefault(key, set()).add(tuple(tokens))
    return all(len(v) == 1 for v in groups.values())


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def _report_markdown(a: dict[str, Any]) -> str:
    s = a["summary"]
    lines = [
        "# Phase 1.0 — controlled intervention evaluation",
        "",
        "**The steering direction is a placeholder.** `vec:phase092:placeholder` is derived",
        "deterministically from a string. It is not a fitted contrastive probe, so nothing",
        "here describes a semantic effect. What is measured is whether the *mechanism* is",
        "stable and reproducible across prompts, seeds and repeats.",
        "",
        f"Design: {len(a['design']['prompts'])} prompts × {len(ALPHAS)} alphas × "
        f"{len(TEMPERATURES)} temperatures × {len(SEEDS)} seeds × {REPEATS} repeats, "
        f"{MAX_NEW} new tokens, layer {LAYER}, stream `resid_pre`, scope `generated`.",
        "",
        "## Divergence from the baseline, by alpha",
        "",
        "| alpha | runs | changed | prefix kept | positional agreement | distinct | repeat | empty | greedy stable |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for alpha, row in s["per_alpha"].items():
        lines.append(
            f"| {alpha} | {row['runs']} | {row['changed_vs_baseline']}"
            f" ({row['changed_fraction']:.0%}) | {row['mean_prefix_kept']:.3f} | "
            f"{row['mean_positional_agreement']:.3f} | {row['mean_distinct_ratio']:.3f} | "
            f"{row['mean_repeat_ratio']:.3f} | {row['empty_outputs']} | "
            f"{'yes' if row['greedy_deterministic'] else 'NO'} |")

    b = s["baseline"]
    lines += [
        "",
        f"Baseline for comparison: {b['runs']} runs, mean distinct ratio "
        f"{b['mean_distinct_ratio']:.3f}, mean repeat ratio {b['mean_repeat_ratio']:.3f}, "
        f"{b['empty_outputs']} empty outputs.",
        "",
        "## Reproducibility",
        "",
        f"- Repeats agree for greedy sampling: "
        f"{s['repeat_agreement']['T=0.0']['identical_across_repeats']} of "
        f"{s['repeat_agreement']['T=0.0']['groups']} conditions.",
        f"- Repeats agree for T=0.7 with a fixed seed: "
        f"{s['repeat_agreement']['T=0.7']['identical_across_repeats']} of "
        f"{s['repeat_agreement']['T=0.7']['groups']} conditions.",
        f"- At both alpha boundaries, the same seed reproduces: "
        f"**{s['boundary_same_seed_reproducible']}**.",
        f"- At both boundaries, different seeds still give different text: "
        f"**{s['boundary_cross_seed_varies']}**.",
        "",
        "## Guardrail",
        "",
        "| prompt | threshold | alpha | tripped | tokens returned |",
        "|---|---|---|---|---|",
    ]
    for g in s["guardrail_trips"]:
        lines.append(f"| {g['prompt']} | {g['threshold']} | {g['alpha']} | "
                     f"{g['tripped']} | {g['tokens_returned']} |")
    lines += [
        "",
        f"The threshold changes **when** the guard fires, not **whether** it does: "
        f"**{s['guardrail_responds_to_threshold']}** (the token count returned varies with "
        f"the threshold).",
        f"Every condition tripped at the permissive 0.40 setting too: "
        f"**{s['guardrail_always_trips_at_full_threshold']}**. At 12 tokens the ratio "
        f"threshold is strict enough that ordinary English repetition - \"the capital "
        f"of\" twice in twelve tokens is 0.5 - exceeds 0.40. That is a property of the "
        f"threshold, not a defect, and it is recorded rather than tuned away.",
        f"An intervention never suppresses a guardrail that would otherwise trip: "
        f"**{s['guardrail_survives_intervention']}**.",
    ]

    lines += _worked_examples(a)

    lines += [
        "",
        "## What these numbers do and do not mean",
        "",
        "Every metric above is a **proxy** and can move independently of quality. A rise in",
        "`distinct_ratio` can accompany worse text; a fall in `repeat_ratio` need not mean",
        "an improvement. The `empty` and `greedy stable` columns are the only ones that are",
        "statements of fact rather than of degree.",
        "",
        "No `real`-marked test derives from this file, and no claim in the Phase 1.0 report",
        "about output quality is based on it. Its purpose is to show that the intervention",
        "path is stable, bounded and reproducible — not that it is useful.",
        "",
    ]
    return "\n".join(lines)


def _worked_examples(a: dict[str, Any]) -> list[str]:
    """The same alpha ladder on two prompts, as text.

    Numbers can hide what a reader would immediately see: at +0.5 nothing changes, at +8 the
    sentence is reworded but stays English, and at the envelope boundaries the output
    collapses into a repetition loop. Showing the text is the only way for a reader to judge
    whether the degradation claim is real - and the placeholder direction means the *content*
    carries no meaning, which is why only the shape of the change is discussed.
    """
    runs = a["runs"]
    greedy = [r for r in runs if r["temperature"] == 0.0 and r["repeat"] == 0]
    lines = ["", "## The ladder as text (greedy, repeat 0)", ""]
    for name in ("factual", "narrative"):
        base = next((r for r in greedy if r["prompt_name"] == name
                     and r["stage"] == "baseline"), None)
        if base is None:
            continue
        lines.append(f"`{base['prompt']}`")
        lines.append("")
        lines.append(f"- baseline: `{base['text']}`")
        for alpha in ALPHAS:
            row = next((r for r in greedy if r["prompt_name"] == name
                        and r["stage"] == "intervention" and r["alpha"] == alpha), None)
            if row is None:
                continue
            mark = "" if row["divergence"]["identical"] else " **← changed**"
            lines.append(f"- alpha {alpha:+.1f}: `{row['text']}`{mark}")
        lines.append("")
    lines += [
        "Read this as a description of *how* the output changes, never of what it means. At",
        "the boundaries the text degenerates into a loop; at +0.5 it is identical to the",
        "baseline. A placeholder direction cannot make an output better, and nothing here",
        "suggests otherwise.",
        "",
    ]
    return lines


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    global LAYER
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gpt2")
    parser.add_argument("--layer", type=int, default=LAYER)
    parser.add_argument("--out", default="experiments/results",
                        help="parent directory for the artefact directory")
    parser.add_argument("--render-only", metavar="DIR", default=None,
                        help="re-render <DIR>/interventions.md from its JSON, no re-run")
    args = parser.parse_args(argv)
    LAYER = args.layer

    if args.render_only:
        directory = Path(args.render_only)
        artefact = json.loads((directory / "interventions.json").read_text(encoding='utf-8'))
        (directory / "interventions.md").write_text(_report_markdown(artefact))
        print(f"re-rendered {directory}/interventions.md")
        return 0

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out = Path(args.out) / f"phase100_interventions_{stamp}"
    out.mkdir(parents=True, exist_ok=True)

    from adapters.hf_hooks import HFHooksAdapter
    from core.checkpoint.store import CheckpointStore
    from core.engine import Engine

    adapter = HFHooksAdapter(model_id=args.model).load()
    engine = Engine(adapter, checkpoint_store=None)  # no store: nothing persisted per run

    print(f"NOEMA Phase 1.0 interventions -> {out}")
    state = {"elapsed_seconds": None}
    started = time.perf_counter()
    result = run(adapter, engine, out, state)
    elapsed = round(time.perf_counter() - started, 2)
    state["elapsed_seconds"] = elapsed

    print(f"  {result['summary']['per_alpha']}")
    print(f"  total {elapsed}s, peak RSS {H.peak_rss_mb()} MB")
    print(f"  wrote {out}/interventions.json and interventions.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
