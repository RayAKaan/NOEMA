# Phase 0.85 — GPU experiment plan and cost approval request

**Status:** proposal only. **No GPU has been rented. Nothing has been spent.**
**Blocking:** every number below is an estimate derived from CPU measurement, published
specifications, and arithmetic. None of them is a benchmark result.

---

## 1. Why the CPU work cannot answer the remaining questions

The CPU foundation is now verified: per-request isolation holds (B-11, 8/8), cache correctness
is established on two models (B-2), and 254 tests pass. What CPU measurement *cannot* produce:

| Question | Why CPU cannot answer it |
|---|---|
| B-1 TTFT / tokens per second | Two cores has no relationship to GPU scheduling; there is no batching to measure |
| B-2 batched cache correctness | batched execution does not exist yet; it is a GPU-era code path |
| B-6 fan-out economics | the whole question is whether concurrent siblings share a forward pass |
| Cost per exploration | requires a real tokens/second number and a real price |

The developer's GTX 1650 is not a candidate: 4 GB VRAM cannot hold the models under test with
KV cache, it has no bfloat16 tensor-core path comparable to the target class, and measurements
from it would not transfer to a production choice.

## 2. Proposed configuration (smallest economical)

| Item | Choice | Rationale |
|---|---|---|
| Instance | **1 × NVIDIA L4 (24 GB), g6.xlarge-class** | cheapest class that holds Qwen2.5-0.5B/1.5B *and* GPT-2 with KV headroom at 2k context; Ada-generation bf16 |
| Fallback | 1 × A10G (24 GB) | same VRAM, older generation; only if L4 is unavailable |
| Not proposed | A100/H100 | 10–30× the price for a model that does not need it |
| OS image | CUDA 12.x, PyTorch 2.4+ | must match `torch 2.15.0` CPU pin for dtype behaviour |
| Models | GPT-2 small (124 M), Qwen2.5-0.5B-Instruct (0.49 B) | smallest pair that answers the architecture question; 1.5B optional if VRAM allows |
| Precision | bf16 primary, fp16 secondary | B-2 showed precision changes cache-divergence behaviour, so both are measured |

### Expected VRAM (arithmetic, not measurement)

| Component | Qwen2.5-0.5B bf16 | GPT-2 small fp32 |
|---|---|---|
| Weights | ~1.0 GB | ~0.5 GB |
| KV cache, 1 seq × 2k ctx | 24 layers × 2 × 2 × 14 × 64 × 2048 ≈ 0.29 GB | ~0.15 GB |
| KV cache, batch 16 × 2k | ~4.7 GB | ~2.4 GB |
| Activations + overhead | ~1.5 GB | ~1.0 GB |
| **Peak, batch 16** | **~7.5 GB** | **~4.0 GB** |

24 GB is comfortable and leaves room for the 4-way fan-out case. **This is why the L4 is the
smallest proposal that does not measure the wrong thing** — a 16 GB card would fit batch 16 of
one model but not the comparison.

## 3. What will be run, and the exact exit criteria

Each item has a pre-registered pass/fail so the result cannot be rationalised afterwards.

### G-1 · B-1 baseline performance (≈20 min)
* TTFT p50/p95 and tokens/s at batch 1, 4, 16; 3 prompt lengths; 200 samples each.
* **Exit criterion:** produces a number for every (batch, length) cell, or an explicit OOM.
  No target threshold — this measures, it does not judge.

### G-2 · B-2 batched cache correctness (≈25 min)
* Batched decode vs per-sequence recompute, batch 4 and 16, bf16 and fp16.
* **Exit criterion:** every sequence in the batch produces the same tokens as its solo run, or
  the divergence is characterised (position, margin) as in the CPU B-2 result. **The compiler's
  cache rules are frozen only if this passes in bf16.**

### G-3 · B-2b intervention overhead (≈20 min)
* 0/1/2/4 concurrent `activation_steer` specs; overhead factor on TTFT and tokens/s.
* **Exit criterion:** overhead factor reported with a confidence interval; a factor > 3× is a
  product-level finding, not a failure of the experiment.

### G-4 · B-6 fan-out (≈40 min) — the commercially decisive one
* 4 sibling trajectories: sequential vs concurrent; shared-prefix prefill; short-first
  scheduling; step-locked vs batched.
* Measure TTFT, total wall time, tokens/s, peak VRAM, KV memory, cost per exploration,
  failure/cancellation behaviour.
* **Exit criterion:** the pre-registered decision rule in `FANOUT_EXECUTION_DESIGN.md` §8 is
  applied mechanically. **No claim that fan-out is cheaper will be made before this number
  exists**, and if the number says it is not cheaper, that is the finding.

### G-5 · B-11 on GPU (≈15 min)
* Re-run the 8 isolation experiments on the real device, because the CPU result was established
  with a thread-scoped lock and GPU execution may schedule differently.
* **Exit criterion:** zero cross-request contamination, 5 concurrent × 2 rounds. **A failure
  here blocks all GPU work**: it means the execution boundary does not hold where it matters.

**Total GPU time budget: ~2 hours including setup, model download, and one re-run of anything
that fails.** Provisioning 3 hours as headroom.

## 4. Estimated cost

| Item | Rate (indicative, on-demand) | Hours | Cost |
|---|---|---|---|
| 1 × L4 24 GB (g6.xlarge) | ~$0.80 / hr | 3 | **~$2.40** |
| Model downloads (GPT-2, Qwen2.5-0.5B) | free (HF) | — | $0 |
| Egress / storage | negligible | — | ~$0.10 |
| **Total requested** | | | **< $5** |

Pricing is indicative and must be confirmed against the provider's live rate at booking; the
figure above is the approval ceiling, not a quote. **I am requesting approval for at most
$10 and 4 hours**, which leaves one full re-run margin.

## 5. What will *not* be done

* No GPU spend before this approval.
* No A100/H100, no multi-GPU, no reserved instances.
* No production inference serving; no load test beyond batch 16.
* No claim about fan-out economics, or about cost per exploration, until G-4 reports.
* No durable GPU checkpoint support will be claimed: `checkpoint_kinds` stays
  `["hidden", "metadata_only"]` until a real runtime restores a KV cache across a process.

## 6. Order and abort conditions

```
G-5 (isolation on GPU)  ──fail──▶ stop; redesign the execution boundary; do not spend further
   │ pass
G-1 (baseline) ─▶ G-2 (batched cache) ──fail──▶ cache rules stay unfrozen; document divergence
   │ pass
G-3 (overhead) ─▶ G-4 (fan-out) ─▶ decision rule applied, not rationalised
```

Every step writes its raw output to `experiments/results/` before any interpretation, so the
analysis can be redone from the artefacts.

## 7. What approval would let me report that I cannot report today

* A real TTFT and tokens/s number for the proposed configuration.
* Whether batched execution preserves per-sequence correctness (`Contract A`/`B` on the
  required configs), which is the last unfrozen input to the compiler's cache rules.
* Whether 4-way fan-out is cheaper or more expensive than sequential exploration — the single
  most important unknown in the commercial case.
* Whether per-request isolation holds on GPU, where the scheduling model differs from the CPU
  thread model that established it.

**Awaiting approval before any spend.**
