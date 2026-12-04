# NOEMA — Model & Runtime Compatibility

**This document is mostly empty on purpose.** A capability matrix filled in from
documentation rather than measurement is exactly the "fake controls" failure mode in §10.7.
The rows below are marked with what is actually known and how.

Legend: **[M]** measured here · **[D]** verified from upstream docs/source · **[?]** unknown,
must be tested before any UI shows it.

---

## 1. Runtime × capability

| Capability | HF + raw hooks | NNsight (local) | NNsight + vLLM | MIA (vLLM-Hook) | llama.cpp |
|---|---|---|---|---|---|
| residual stream read/write | **[M] yes** (GPT-2, Qwen2.5) | **[D] yes** | **[D] yes** | **[D] yes** | [?] no practical path |
| per-layer α | **[M] yes** | **[D] yes** | **[D] yes** | **[D] yes** (config method `add_vector`) | no |
| attention score bias (pre-softmax) | **[M] yes** (global impl swap) | **[D] yes** | **[D] yes** (Q/K envoys) | **[D] yes** (Q/K capture; score capture TP=1) | no |
| attention probability capture | **[M] yes** | **[D] yes** | **[D] yes** | **[D] yes** | no |
| logit bias / observation | **[M] yes** | **[D] yes** | **[D] `vllm.logits`** | **[?]** | [?] |
| mid-generation per-step intervention | **[M] yes** (manual loop) | **[D] yes** | **[D] `tracer.iter[slice]`** | **[D] yes** (schedules via probes) | no |
| KV checkpoint / restore | **[M] yes** (DynamicCache crop) | **[D] yes** | **[?]** (paged KV + async) | **[?]** | [?] |
| cache reuse after retroactive edit | **[M] NO** — silently wrong (R5) | must be enforced by compiler | same | same | n/a |
| continuous batching | no | no | **[D] yes** | **[D] yes** | yes |
| CUDA graphs preserved under intervention | n/a | n/a | **[?]** | **[D] yes** | n/a |
| measured overhead | **[M] +1.3 %** (CPU, hooks re-attached per step; worst case) | [?] | [?] | **[D] +3.7–5.6 % TPOT** | n/a |
| per-request intervention isolation | **[M] NO** — process-global patch (R12) | **[?]** | **[?]** | **[D]** multi-client server path exists | n/a |

**Consequence:** the HF adapter is the only one I can currently certify, and it cannot serve
multi-tenant traffic. Every [?] is a Phase 1 test, not an assumption.

---

## 2. Model × capability (what the product may offer)

| Model | Licence | Steerable | Safe α envelope (this model) | Notes |
|---|---|---|---|---|
| GPT-2 small (124M) | MIT | **[M] yes, unreliable** | KL ≥ 5 already at α=5 | research/CI only; not a product model |
| Qwen2.5-0.5B-Instruct | Apache-2.0 | **[M] yes, unreliable** | fluent ≤ ~α_spec mid; degenerate by raw α=64 (R4) | **[M]** verified chat; candidate small tier |
| Qwen3-4B | Apache-2.0 | [?] | [?] | candidate primary (ungated, permissive) |
| OLMo-3-7B-Instruct | Apache-2.0 | [?] | [?] | candidate for fully-open provenance |
| Gemma 3 4B IT | Gemma terms, **gated** | [?] | [?] | excluded from core until legal review (ADR-004) |
| Pythia | Apache-2.0 | [?] | [?] | research instrument only |

---

## 3. Model selection criteria (brief §8.3) and how each was applied

| Criterion | How it was assessed |
|---|---|
| Quality | not assessed here — requires the model to be usable at product quality; Qwen3-4B and OLMo-3-7B are the candidates, untested in this sandbox (>1.5B does not fit 2 GB) |
| Licence / commercial terms | **[D]** HF API: Qwen2.5-0.5B, Qwen3-4B, OLMo-3 Apache-2.0 and ungated; Gemma gated with custom terms |
| Architecture transparency | Qwen2/Llama-style and OLMo are documented and supported by all four frameworks; GPT-2 only as a CI fixture |
| Intervention accessibility | **[M]** residual stream at every block is uniformly accessible in HF; attention access requires the eager impl or a framework |
| Runtime compatibility | **[D]** MIA ships a validated `Qwen2-1.5B-Instruct` config, which is evidence the Qwen path is exercised upstream |
| VRAM | 0.5B bf16 ≈ 1.0 GB **[M]**; 4B bf16 ≈ 8 GB + KV + 4 GiB MIA aperture → ≥ 16 GB card; 7B → ≥ 24 GB, H100 for MIA path |
| Context length | deferred; not a differentiator for exploration |
| Inference speed | **[M]** CPU-only: Qwen2.5-0.5B ~6.5 s / 40 tokens. No GPU number exists yet. |
| Tooling | **[D]** all four frameworks support Qwen; SAE coverage exists (gemma-scope, Qwen SAEs via SAELens) — irrelevant while SAEs are deferred |

**Decision:** primary family **Qwen**; secondary **OLMo**; **Gemma excluded** from the core
path; **Pythia and GPT-2** are research/CI fixtures and are never shown in the product.

---

## 4. The registry is generated, not written

The compatibility matrix is produced by a harness, not by hand:

```
for model in candidates:
  for adapter in adapters:
    load → prefill → decode(4 tokens)
    apply each intervention kind at each layer
    measure KL vs baseline, degeneration signals, ms/token
    run the guardrail derivation (R4 procedure)
    write capability row + validation record
```

CI fails if a model/adapter pair is advertised in the product without a row. This is the
enforcement mechanism for §8.4's "the frontend must never display controls that the selected
model/runtime cannot support" — the frontend's control list is derived from this table, so it
is impossible to add a control that has no measured row.

---

## 5. Open compatibility questions (must be answered in Phase 1)

1. Does NNsight's vLLM backend support **KV checkpoint/restore** and cache reuse with the
   same semantics as HF's `DynamicCache.crop`? (blocking for cheap forking)
2. Is NNsight's intervention **per-request isolated** under concurrent traffic, or does it
   share the process-global hazard I found in raw transformers?
3. What is the real overhead of 2 and 4 simultaneous specs (the brief's composition case)?
4. Does MIA's steering support **per-sequence** coefficients (fan-out needs different α per
   sibling in one batch), or one config per request?
5. On a 16 GB card (T4/4060Ti class), what is the largest model where a 4-way fan-out still
   fits with a 2048-token context?
6. Do Qwen3-4B / OLMo-3-7B show the same degeneration cliff shape as Qwen2.5-0.5B, and at
   what normalised α?

Until these are answered, the product supports **one** model, **one** adapter, and a
deliberately small control catalogue.
