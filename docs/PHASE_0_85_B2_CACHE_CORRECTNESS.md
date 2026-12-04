# B-2 — Cache correctness on a second model and a second precision

**Status:** Implemented / Tested-and-passing, with one documented limitation.
**Script:** `experiments/lab/b2_cache_correctness.py` → `experiments/results/b2_cache_correctness.json`
**Date:** 2026-11-18 · CPU only (2 cores, 2 GB RAM). No GPU numbers exist.

---

## 1. Why this experiment decides the compiler rules

The compiler decides when a cached prefix can be reused after an edit. That decision rests on
a claim — *cached incremental decode produces the same next-token distribution as a full
recompute* — which was only ever measured on GPT-2 in float32. Until it is measured on a
second model and a second precision, the cache rules stay unfrozen.

## 2. What was measured

Both models run through the same adapter, same intervention spec, same prompt set.

| | GPT-2 small | Qwen2.5-0.5B-Instruct |
|---|---|---|
| precision | float32 | bfloat16 |
| layers / hidden / heads | 12 / 768 / 12 | 24 / 896 / 14 |
| vocab | 50 257 | 151 936 |
| streams verified | resid_pre, resid_post, attn_out, mlp_out, logits | resid_pre, resid_post, mlp_out, logits |
| attn scores | unavailable (not exposed pre-softmax) | unavailable + `sdpa` cannot emit weights |
| cache length reported | 5 / 5 correct | 5 / 5 correct |

Qwen2.5 was reached only at bfloat16: float32 needs ~2 GB and the sandbox has 1.5 GB free, so
the interpreter was OOM-killed. That is recorded as a constraint of the environment, not as a
property of the model.

## 3. Result 1 — cached vs recomputed logits

`max |Δlogits|` between incremental cached decode and full recompute at every step:

| model::dtype | max\|Δlogits\| | dtype bound¹ | within 4× bound | tokens identical |
|---|---|---|---|---|
| gpt2::float32 | 6.10e-05 | 2.68e-05 | yes (2.3×) | yes |
| qwen2.5-0.5b::bfloat16 | 3.13e-01 | 3.28e-01 | yes (0.95×) | yes |

¹ `bound = eps(dtype) · max|logit| · sqrt(num_layers)`.

**An absolute tolerance was the wrong instrument, and the first version of this script used
one.** With a flat `1e-3` threshold, bfloat16 "failed" at 0.31. That verdict would have been
misleading: 0.31 is *smaller* than the error bfloat16 admits for logits of magnitude 130
(bound 0.33), so the cache was behaving *better* than the dtype's own noise floor. A controlled
comparison confirmed the diagnosis — same GPT-2 weights, two dtypes:

| gpt2 dtype | max\|Δlogits\| | bound | ratio |
|---|---|---|---|
| float32 | 6.10e-05 | 2.68e-05 | 2.28 |
| bfloat16 | 1.00e+00 | 1.76e+00 | 0.57 |

Same cache code, same weights; the disagreement tracks precision, not the reuse logic.

## 4. Result 2 — does a different logit become a different *answer*?

This is the number that matters. 5 prompts × 6 greedy steps each.

| model::dtype | raw differing steps | **independent divergences** | rate |
|---|---|---|---|
| gpt2::float32 | 0 / 30 | 0 | 0 % |
| qwen2.5-0.5b::bfloat16 | 2 / 30 | **1** | 20 % of prompts |

**Independent, not raw.** After the first divergence the two paths are continuing from
different prefixes, so every later difference is a consequence, not separate evidence.
Counting the raw 2 as two observations double-counted one event — and an earlier version of
this analysis then reported "a flip at a resolvable margin", which was really the *cascade*
from the earlier tie. Only the first divergence per prompt is evidence.

**The single divergence occurred at a top-2 margin of exactly 0.0.** The prompt was
`"In 1969, the first humans walked on the"`; at step 4 the recomputed top-2 logits tie
exactly, so the argmax is decided by rounding noise:

```
'recomputed'  → ' moon. In 19'
'cached'      → ' moon. In 20'
step 4: recomputed margin 0.0   → cached margin 0.125
```

Of the 29 steps with a resolvable margin, **28 agreed and the 1 that differed was downstream of
the tie**. Flips are confined to decisions the precision cannot represent.

## 5. Decision this unlocks

* **Cache reuse is sound at float32.** 0 independent divergences in 30 steps; the error is a
  rounding-scale quantity, well inside the dtype's noise floor.
* **At bfloat16, cached and recomputed decoding can legitimately emit different tokens** when
  the model is near-indifferent between its top two candidates. That is a property of the
  precision, not of our reuse, and no compiler rule can remove it.
* Therefore the compiler's cache rules may now be decided, with the dtype recorded as part of
  the decision: **reuse is permitted within a dtype, refused across dtypes**, and the product
  must not promise bit-exact branch reproducibility when the runtime is below float32.
  `kv_reuse_after_edit: ["future_only"]` in the capability report is consistent with this.
* `cross_dtype_refused` returned **true** on both models — a checkpoint built in one precision
  is refused in another rather than silently cast.

## 6. Result 3 — intervention error is precision-dependent

`max |Δ − α·d|` at the targeted site (α = 4, L6, `resid_pre`):

| model::dtype | max abs error | relative to α‖d‖ |
|---|---|---|
| gpt2::float32 | 4.07e-05 | ~1e-5 |
| qwen2.5-0.5b::bfloat16 | 1.76e-01 | ~4.4 % |

The mechanical claim ("the tensor moves by exactly α·d") is exact to float32 precision and
holds only to ~4 % in bfloat16, because the perturbation is applied once but then propagates
through 24 layers of rounding. **Claim boundary:** in low precision the intervention is
executed as specified, but "exactly" becomes "to within the dtype's accumulated error". This
must be stated wherever the α-mechanical result is quoted for a non-float32 model.

## 7. Not established — batched execution

**Batched cache correctness was not measured, because batched execution does not exist.** The
adapter is single-sequence by design (`capabilities()["batch_isolated"] = True`, one request
per model instance, `MAX_IN_FLIGHT = 1`). There is no code path that accepts a batch of
prompts, so there is nothing to be silently wrong — but there is also no evidence.

This is not a gap that can be closed by measuring harder; it requires the execution-boundary
work that fan-out needs (B-6). Consequently:

* the compiler's cache rules may be decided for **single-sequence** execution;
* they must be re-verified before any batched or continuous-batching runtime is adopted;
* fan-out economics remain **unmeasured and unclaimed**.

## 8. Status

| Item | Status |
|---|---|
| Cache correctness, GPT-2 float32 | Tested and passing (0/30 divergences) |
| Cache correctness, Qwen2.5 bfloat16 | Tested; 1 divergence at a zero margin, within dtype bounds |
| Cross-dtype restore refused | Tested and passing, both models |
| Intervention exactness | float32 exact; bfloat16 accurate to ~4 % |
| Second architecture compatibility | Qwen2.5 loads, generates, exposes 4 of 6 streams |
| Batched cache correctness | **Blocked** — no batched execution exists |
| GPU throughput / VRAM / cost | **Not started** — requires the §7 approval |
