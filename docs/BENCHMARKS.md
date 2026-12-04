# NOEMA — Benchmarks

**Hardware honesty first.** Every number below was measured on the machine described in
§1. None of it is a production serving number. `docs/ROADMAP.md` Phase 1 requires these to be
re-measured on a GPU before any performance claim reaches product copy.

---

## 1. Test environment (as measured)

| Item | Value |
|---|---|
| CPU | Intel Xeon @ 2.60 GHz, **2 vCPU** |
| RAM | ~2 GB (1.98 GB reported) |
| GPU | **none** |
| OS | Debian GNU/Linux 13 (trixie) |
| Python | 3.13.18 |
| torch | 2.15.0+cpu |
| transformers | 5.23.0 |
| Models | GPT-2 small (124 M, fp32), Qwen2.5-0.5B-Instruct (bf16) |
| Decoding | greedy, sequence ≤ 40 tokens |

Implication: **architectural questions are settled; throughput questions are not.** A 2-vCPU
CPU box is a valid scientific instrument for "does this intervention change the output and in
what direction", and an invalid one for "how fast will this be for users".

---

## 2. Load and generation

| Measurement | Value | Source |
|---|---|---|
| GPT-2 small load (cold, incl. download) | 14.6 s | `smoke.py` |
| GPT-2 small load (warm) | ~3 s | repeated runs |
| GPT-2 generate 16 tokens greedy | 0.78 s (~20 tok/s) | `smoke.py` |
| Qwen2.5-0.5B load (bf16, cold) | 23.5 s | `experiments/logs/qwen_probe.log` |
| Qwen2.5-0.5B generate 40 tokens bf16 | 6.5 s (~6.2 tok/s) | `qwen2.5_chat_probe` |
| Qwen2.5-0.5B decode with per-step hook attach | ~200–230 ms/token | `exp5` (24-token runs) |
| Peak RAM, Qwen 0.5B bf16 + torch | fits in <2 GB with headroom | observed |

The 200 ms/token figure is dominated by per-step hook re-attachment (a prototype shortcut) and
CPU bf16 matmuls. It is **not** an intervention overhead figure.

---

## 3. Intervention effect (quality, not speed)

GPT-2 small, layer 8, contrastive direction, 20 tokens greedy, 6 contrast pairs:

| α | mean KL vs baseline | max KL | top-1 flips |
|---|---|---|---|
| 0.0 | 0.0000 | 0.00 | 0/20 |
| 2.0 | 0.0263 | 0.35 | 1/20 |
| 5.0 | 5.9903 | 11.87 | 19/20 |
| 10.0 | 7.1492 | 17.96 | 19/20 |
| 20.0 | 7.5205 | 20.58 | 19/20 |
| 2 layers (6+8), α=8 | 7.6964 | — | 19/20 (40 hook fires) |

Attention score bias, same setup:

| Intervention | mean KL | flips | note |
|---|---|---|---|
| +3 on all keys | **3.9e-08** | 0/20 | softmax shift-invariance — float noise, output byte-identical |
| +5 on prompt tokens 1–3 | 5.3778 | 20/20 | immediate degenerate repetition |
| +20 on prompt tokens 1–3 | 11.1508 | 20/20 | same, worse |

Logit bias (ban " because"/" due"/" when"): KL 4.5062, 15/20 flips, banned tokens never
emitted. Windowed to steps 0–3: KL 4.4957, same flips.

---

## 4. Branch cost (the number that matters commercially)

GPT-2 small, 34-token sequences, CPU:

| Path | Time | Notes |
|---|---|---|
| prefill only | 0.111 s | |
| full regeneration (22 tokens) | 1.126 s | prefill + 22 decode steps |
| cached fork (10 tokens after fork at 12) | 0.448 s | **2.5× faster** |

**Interpretation: the speedup ratio does not transfer.** On batched GPU serving, prefill is
cheap relative to decode and batching amortises it, so the reuse win shrinks. What *does*
transfer is the correctness requirement (exp2 Contracts A/B). Treat 2.5× as proof that a win
exists, not as the size of the win.

---

## 5. Intervention overhead

| Configuration | ms/token | vs baseline |
|---|---|---|
| baseline | 53.8 | — |
| single steer spec, hooks re-attached per step | 54.5 | **+1.3 %** |

Caveats, both directions:
- **Over-states** engineering cost: production attaches hooks once per request and mutates
  coefficients (this prototype re-registers every step).
- **Under-states** serving cost: interventions can prevent fused/paged attention kernels from
  being used, which is a much larger effect on a GPU.

Reference for the GPU case: IBM MIA reports **+3.9 % to +5.6 %** TPOT for steering at
1–16 req/s, holding to 64 req/s, with CUDA graphs preserved (R8, their measurement on
vLLM 0.29/V2 runner, H100). That is the number to plan against until we measure our own.

---

## 6. Reliability (quality) — measured, not estimated

Dose-response slope per prompt (positive = intervention moves output in the intended
direction). GPT-2 small L8, 6 prompts, α ∈ {0,2,4,8,12,16}:

| Statistic | Value |
|---|---|
| mean slope | +0.0174 |
| prompts with slope ≤ 0 | **3 of 6** |
| score range across α, per prompt | 0.06 → 1.61 |

Qwen2.5-0.5B L14, 5 prompts, α ∈ {0,8,16,32,64}:

| Statistic | Value |
|---|---|
| mean slope | +0.0083 |
| prompts with slope ≤ 0 | **2 of 5** |
| score range across α, per prompt | 1.32 → 4.61 |

**These are rejection-grade numbers, not certification-grade.** n=6 and n=5 can tell us
"this is not uniformly reliable"; they cannot tell us "this control is reliable enough to
sell". Phase 1 requires n ≥ 20 across ≥ 3 task types before an Everyday control ships.

---

## 7. Degeneration envelope

Qwen2.5-0.5B-Instruct, 24 greedy tokens, one prompt, raw α:

| Layer | 0 | 16 | 48 | 64 | 96 |
|---|---|---|---|---|---|
| 6 | fluent | fluent | **whitespace collapse** | collapse | token salad |
| 20 | fluent | fluent | fluent | **repeated CJK tokens** | repeated CJK |

Detector separation (hand-labelled, n=10):

| signal | clean | degenerate |
|---|---|---|
| token-id repetition | 0.00 – 0.17 | 0.75 – 0.88 |
| longest repeated subsequence coverage | 0.00 – 0.04 | 0.58 – 0.83 |
| zlib ratio | 0.63 – 0.75 | 0.50 – 0.67 (overlaps — **rejected as a signal**) |

Proposed rule `token_repetition ≥ 0.40`: 5/5 TP, 0 FP on this sample.

---

## 8. What is missing (and blocks pricing)

1. Any GPU measurement at all.
2. tokens/s and TTFT at batch 1/4/16.
3. 4-way fan-out wall-clock and per-sibling latency spread.
4. KV reuse hit ratio under realistic branching.
5. Concurrent-user behaviour with mixed intervention regimes.
6. VRAM footprint of one model + the MIA aperture + a 4-way fan-out at 2k context.
7. Production-adapter overhead for 2 and 4 simultaneous specs.

**No pricing decision should be made until items 1–6 exist.** `RISKS.md` R-4 tracks this.

---

# Phase 0.5 corrections

Appended; the Phase 0 figures above are preserved as measured. Three are annotated because the
interpretation, not the number, was wrong.

## Corrections

| Phase 0 statement | Correction |
|---|---|
| "attention span (1,3) = civilisation" | Span (1,3) is `" main reason"`; `civilisation` is index 4. exp6 re-ran correctly. The KL 5.38 stands; the label does not. |
| "mean KL over 20 greedy steps = intervention strength" | It measures *whether the trajectory diverged*. exp7b: greedy slope 0.240 vs sampled 0.029 — an **8.2×** overstatement. |
| "combination is non-additive" | exp8 measured **additive** (0.819 vs 0.809). Cancellation was exact (−0.0). |
| "uniform attention bias → KL 0.0000" | 3.9e-08 (float noise); output byte-identical. Already corrected in-place above. |

## New CPU measurements (GPT-2 small, greedy unless stated)

**Sensitivity floor** (`exp7`): residual α ∈ {0.001, 0.01, 0.05} → output **identical** to
baseline. α=1 → first divergence at step 9. α=4 → step 1.

**Estimator comparison** (`exp7b`, prompt `"The main reason a civilisation collapses is"`, 6
tokens, layer 8, 8 seeds):

| α | greedy score | sampled mean | sampled SD |
|---|---|---|---|
| 0.0 | −0.760 | 1.618 | 0.897 |
| 2.0 | −0.749 | 1.755 | 0.923 |
| 8.0 | 0.842 | 1.903 | 0.876 |

Effect at α=8: **1.602** nats (greedy) vs **0.285** nats (sampled). Seed SD exceeds the effect.

**Composition** (`exp8`): A (risk@L6, α=4) = +0.819; B (certainty@L10, α=4) = +0.809 on the
risk axis; A+B = **+0.819** (additive to 3 d.p.); B+A identical; opposing same-layer pair = −0.0.

**Fan-out cost** (`exp8`, 4 siblings × 8 tokens, CPU):

| path | total | per sibling |
|---|---|---|
| shared prefill | 1.684 s | 0.421 s |
| independent | 2.089 s | 0.522 s |
| saving | **19.4 %** | |

Prefill 0.112 s vs decode 1.572 s → **93 % of time is decode**. Consequence: short-first fan-out,
not prefill sharing, is the cost lever (ADR-015).

**Selectivity** (`exp9`): 0.35–0.88 across four vectors, mean 0.635; `technical@L6` reverses at
α=8 (target −0.426). Per-vector, not inherent.

**Adapter alignment** (`exp10b`): baselines identical (Δ=0.0); `nnsight post(6)` ≡ `raw pre(7)`
(Δ=0.0); `raw pre(6)` vs `post(6)` (Δ=0.9347). Spec defect → ADR-013.

## Still missing

Unchanged from §8 above and now enumerated with ids in
`GPU_BENCHMARK_AND_COST_REPORT.md` §2 (B-1…B-14). **No GPU number exists. No pricing is
proposed.** The single product decision extracted without a GPU is short-first fan-out.
