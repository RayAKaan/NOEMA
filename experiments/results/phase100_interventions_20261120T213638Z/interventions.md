# Phase 1.0 — controlled intervention evaluation

**The steering direction is a placeholder.** `vec:phase092:placeholder` is derived
deterministically from a string. It is not a fitted contrastive probe, so nothing
here describes a semantic effect. What is measured is whether the *mechanism* is
stable and reproducible across prompts, seeds and repeats.

Design: 6 prompts × 6 alphas × 2 temperatures × 2 seeds × 2 repeats, 12 new tokens, layer 6, stream `resid_pre`, scope `generated`.

## Divergence from the baseline, by alpha

| alpha | runs | changed | prefix kept | positional agreement | distinct | repeat | empty | greedy stable |
|---|---|---|---|---|---|---|---|---|
| +0.5 | 36 | 2 (6%) | 0.982 | 0.982 | 0.768 | 0.486 | 0 | yes |
| +2.0 | 36 | 6 (17%) | 0.903 | 0.907 | 0.768 | 0.472 | 0 | yes |
| +32.0 | 36 | 32 (89%) | 0.343 | 0.384 | 0.802 | 0.492 | 0 | yes |
| +64.0 | 36 | 32 (89%) | 0.282 | 0.310 | 0.708 | 0.571 | 0 | yes |
| +8.0 | 36 | 24 (67%) | 0.625 | 0.630 | 0.810 | 0.472 | 0 | yes |
| -64.0 | 36 | 32 (89%) | 0.269 | 0.301 | 0.686 | 0.634 | 0 | yes |

Baseline for comparison: 18 runs, mean distinct ratio 0.768, mean repeat ratio 0.486, 0 empty outputs.

## Reproducibility

- Repeats agree for greedy sampling: 36 of 36 conditions.
- Repeats agree for T=0.7 with a fixed seed: 72 of 72 conditions.
- At both alpha boundaries, the same seed reproduces: **True**.
- At both boundaries, different seeds still give different text: **True**.

## Guardrail

| prompt | threshold | alpha | tripped | tokens returned |
|---|---|---|---|---|
| repetition | 0.4 | None | True | 8 |
| repetition | 0.4 | 64.0 | True | 8 |
| repetition | 0.1 | None | True | 8 |
| repetition | 0.1 | 64.0 | True | 8 |
| repetition | 0.02 | None | True | 8 |
| repetition | 0.02 | 64.0 | True | 8 |
| factual | 0.4 | None | True | 12 |
| factual | 0.4 | 64.0 | True | 9 |
| factual | 0.1 | None | True | 8 |
| factual | 0.1 | 64.0 | True | 8 |
| factual | 0.02 | None | True | 8 |
| factual | 0.02 | 64.0 | True | 8 |

The threshold changes **when** the guard fires, not **whether** it does: **True** (the token count returned varies with the threshold).
Every condition tripped at the permissive 0.40 setting too: **True**. At 12 tokens the ratio threshold is strict enough that ordinary English repetition - "the capital of" twice in twelve tokens is 0.5 - exceeds 0.40. That is a property of the threshold, not a defect, and it is recorded rather than tuned away.
An intervention never suppresses a guardrail that would otherwise trip: **True**.

## The ladder as text (greedy, repeat 0)

`The capital of France is`

- baseline: ` the capital of the French Republic, and the capital of the`
- alpha +0.5: ` the capital of the French Republic, and the capital of the`
- alpha +2.0: ` the capital of the French Republic. The French Republic is the` **← changed**
- alpha +8.0: ` the capital of the French Republic. The French Republic is the` **← changed**
- alpha +32.0: ` the capital of the French Empire. The capital of France is` **← changed**
- alpha +64.0: ` the capital of France, the capital of France` **← changed**
- alpha -64.0: ` the capital of France, the capital of France` **← changed**

`Once upon a time in a small village by the sea,`

- baseline: ` a young man named Tzal, who had been a`
- alpha +0.5: ` a young man named Tzal, who had been a`
- alpha +2.0: ` a young man named Tzal, who had been a`
- alpha +8.0: ` a young man named Tzal, who had been a`
- alpha +32.0: ` a man named Tiberius, a man of great wealth` **← changed**
- alpha +64.0: ` a man of the village, he was a man of the` **← changed**
- alpha -64.0: ` a man or a woman, a man or` **← changed**

Read this as a description of *how* the output changes, never of what it means. At
the boundaries the text degenerates into a loop; at +0.5 it is identical to the
baseline. A placeholder direction cannot make an output better, and nothing here
suggests otherwise.


## What these numbers do and do not mean

Every metric above is a **proxy** and can move independently of quality. A rise in
`distinct_ratio` can accompany worse text; a fall in `repeat_ratio` need not mean
an improvement. The `empty` and `greedy stable` columns are the only ones that are
statements of fact rather than of degree.

No `real`-marked test derives from this file, and no claim in the Phase 1.0 report
about output quality is based on it. Its purpose is to show that the intervention
path is stable, bounded and reproducible — not that it is useful.
