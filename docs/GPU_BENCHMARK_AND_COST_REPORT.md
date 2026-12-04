# NOEMA — GPU Benchmark and Cost Report

**Status: NOT MEASURED.** No GPU is reachable from this environment.

This document contains (a) exactly what could and could not be measured, (b) the complete
benchmark plan with the decision each measurement controls, (c) a cost *model* with every
coefficient marked unmeasured, and (d) an explicit refusal to produce pricing.

Per the assignment's rules: **no GPU number in this repository is invented.** Any figure that
appears below without a source is labelled `UNMEASURED`.

---

## 1. What was attempted and why it failed

| Attempt | Result |
|---|---|
| `nvidia-smi` in the dev sandbox | not found — no GPU device |
| Cloud GPU provisioning | no credentials or provider access from this environment |
| Developer's GTX 1650 | not network-reachable from this sandbox |
| CPU-only fallback profiling | done (`BENCHMARKS.md`), but CPU numbers **cannot** be extrapolated to GPU: batched prefill, paged KV, and kernel fusion all change the shape of the cost curve, not just its scale |

A CPU measurement of fan-out cost was still useful and produced a *product* conclusion that does
not depend on GPU numbers: prefill is ~7 % of short-form work, so fan-out is ~4× decode and the
lever is **short-first generation**, not prefill sharing (`FANOUT_EXECUTION_DESIGN.md` §3).

---

## 2. Benchmark plan (T-1.1 … T-1.14)

Every row names the decision it controls. A benchmark that controls no decision is not run.

| ID | Measurement | Hardware | Controls |
|---|---|---|---|
| B-1 | Baseline TTFT, tokens/s, p50/p95 at batch 1/4/16 | A10G or L4 (24 GB) | Is the product fast enough to feel like a chat product? |
| B-2 | +1 `activation_steer` spec overhead | same | Is live control affordable at all? |
| B-3 | +2 / +4 specs (composition) | same | Can "combine" ever be offered? |
| B-4 | Per-step schedule overhead | same | Is dynamic steering viable? |
| B-5 | Capture on/off (dense residual, selected layers) | same | Is opt-in capture usable for debugging? |
| B-6 | **4-way fan-out vs sequential** (step-locked and batched) | same | **The fan-out decision rule** (`FANOUT_EXECUTION_DESIGN.md` §8) |
| B-7 | KV reuse hit ratio + wall-clock for fork-forward vs fork-and-revise | same | Is cheap forking real, and what does the UI promise? |
| B-8 | Checkpoint write/restore latency and size | same | Checkpoint retention policy and TTL |
| B-9 | Peak VRAM: model + KV at 2k/8k ctx × fan-out 1/4 | same | Which model class fits which card |
| B-10 | Concurrency: 1/4/16 users, mixed intervention regimes | same | Multi-tenant capacity, per-request isolation |
| B-11 | Per-request isolation under concurrency (does one user's intervention affect another's tokens?) | same | **Blocks production** if unsupported |
| B-12 | Same suite on a second runtime (MIA vs NNsight) | H100 if MIA is pursued | Runtime selection |
| B-13 | A 4B-class model for product quality | 24 GB+ | Model tier choice |
| B-14 | Degeneration guardrail FP rate on code/list prompts | same | Guardrail policy per task type |

**Run order matters:** B-11 before anything is designed around multi-tenancy; B-6 before fan-out
is promised in the product; B-10/B-13 before any pricing exists.

### 2.1 Benchmark harness requirements (must be built, not improvised)

- Fixed prompt set (≥30 prompts, 3 task types, recorded token counts).
- Fixed model revision + weight hash; recorded.
- Warm-up runs excluded; K=5 median and p95 reported (MIA's own methodology, so numbers are
  comparable to their published +3.9–5.6 % TPOT).
- Same-process baselines (kernel tiling confound — `INTERVENTION_VALIDATION_PROTOCOL.md` R6).
- Emit JSON matching the Reality schema's `execution` and `cost` blocks, so results drop straight
  into `BENCHMARKS.md` and into Realities.
- One command per row: `python -m bench.run B-6 --model qwen2.5-0.5b --runtime nnsight-vllm`.

---

## 3. Cost model (structure is real; every coefficient is UNMEASURED)

```
gpu_hourly_usd                       UNMEASURED  (provider-dependent; see §3.1)
tokens_per_second(model, batch)      UNMEASURED  (B-1)
overhead_factor(specs)               UNMEASURED  (B-2/B-3)
kv_bytes_per_token                   computable from architecture, not measured in situ
fanout_parallel_efficiency           UNMEASURED  (B-6)  — the single most important term

cost_per_chat_reply  = (prompt_tokens + gen_tokens) / tokens_per_second / 3600
                       × gpu_hourly_usd × overhead_factor
cost_per_exploration = cost_per_chat_reply × (1 + Σ_siblings gen_tokens_short/gen_tokens)
                       ÷ fanout_parallel_efficiency
```

### 3.1 The only numbers that are not measurements

These are *published reference points*, quoted so the plan can be sized, and they are
deliberately ranges:

- Rental price for an A10G/L4-class GPU: roughly $0.5–1.5 per GPU-hour at the low end of the
  market as of this writing. **Treat as an assumption to be re-quoted, not a fact.**
- IBM MIA's published steering overhead: **+3.9 % to +5.6 % TPOT** at 1–16 req/s, holding to
  64 req/s at +5.2 % (their H100 measurement, their harness) — cited in `RESEARCH_REGISTER.md`
  R8. This is the one overhead figure with an external source; it is not our measurement and
  applies to MIA, not to NNsight.

### 3.2 Why no pricing is proposed

A price requires: cost per exploration (needs B-6), concurrency capacity (B-10), and a gross
margin assumption that is a business decision, not an engineering one. Two of those three do not
exist. Producing a number now would be inventing a benchmark, which the assignment forbids and
`RISKS.md` R-4 already tracks.

**What can be said today, with confidence:** fan-out cost scales with `gen_tokens × siblings`.
Short-first fan-out (40 tokens × 4) instead of full-length (256 × 4) is a **6.4× reduction in
decode tokens**, independent of hardware. That is the largest cost lever available and it is a
product decision, already adopted in `SLICE_0_PRODUCT_SPEC.md` §5.

---

## 4. VRAM sizing (computed, not measured — and explicitly labelled)

KV bytes per token is computable from architecture and is exact given a config:

```
kv_bytes_per_token = 2 (K and V) × n_layers × n_kv_heads × head_dim × bytes_per_element
```

For illustrative architectures (bf16):

| Model class | layers | kv heads × head_dim | KV bytes/token | KV at 2k ctx |
|---|---|---|---|---|
| 0.5B (GQA, e.g. Qwen2.5-0.5B: 24 L, 2×64) | 24 | 2 × 64 | ≈ 12 KB | ≈ 25 MB |
| 4B (GQA, assump. 36 L, 8×128) | 36 | 8 × 128 | ≈ 147 KB | ≈ 300 MB |
| 7B (GQA, assump. 28 L, 8×128) | 28 | 8 × 128 | ≈ 115 KB | ≈ 235 MB |

Weights: 0.5B ≈ 1.0 GB bf16; 4B ≈ 8 GB; 7B ≈ 14 GB.

**Conclusion that follows from arithmetic alone (safe to state):** at 2k context, KV for a 4-way
fan-out is a few hundred MB — **not** the constraint. The constraint is weights + framework
overhead + (if MIA) the 4 GiB capture aperture. So the sizing question is essentially
"does the model fit, plus ~2–4 GB of headroom", not "does fan-out fit".

**Explicitly not measured:** activation peaks, allocator fragmentation, CUDA-graph memory,
paged-KV block rounding, and the real max batch before OOM. B-9 answers those.

---

## 5. What the developer's GTX 1650 can and cannot do

| Use | Verdict |
|---|---|
| Frontend, design system, graph renderer | yes |
| Backend, API, WebSocket, compiler, tests | yes |
| `fakemodel` adapter, all of `core/` | yes (no GPU needed at all) |
| GPT-2 / 0.5B experiments at batch 1 | marginal; 4 GB VRAM allows 0.5B bf16 (~1 GB) + KV + framework |
| A product-quality model (4B+) | no |
| Batched fan-out benchmarking | no — 4 GB cannot hold the batch |
| Any number that goes in `BENCHMARKS.md` §"GPU" | **no** |

ADR-010 stands: model work runs on rented GPU from Phase 1, and the adapter interface is
network-capable from the first commit so nothing is written against `localhost`.

---

## 6. Reproducibility requirements for when the GPU exists

Every benchmark row must record: GPU model and VRAM, driver + CUDA version, torch/transformers/
engine versions, model id + revision + weight hash, dtype, batch size, sequence lengths, K and
p95 methodology, whether CUDA graphs were enabled, and the harness commit. Without these, a
GPU number is not a measurement — it is an anecdote with decimals.

---

## 7. Bottom line

- **Fan-out affordability: UNRESOLVED.** Decision rule pre-registered
  (`FANOUT_EXECUTION_DESIGN.md` §8) so the result cannot be rationalised after the fact.
- **Pricing: NOT PROPOSED.** Prerequisites listed in §3.2.
- **VRAM sizing: computable and non-binding** at 2k context; weights dominate.
- **One product decision was extracted anyway:** short-first fan-out, worth ~6.4× on decode
  tokens, derived from CPU measurement + arithmetic, requiring no GPU to justify.
- **Blocking item to run first:** B-11 (per-request isolation). If interventions are not isolated
  per request, multi-tenant production is impossible in the proposed shape and the architecture
  changes more than any performance number would.
