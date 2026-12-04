# NOEMA — Fan-Out Execution Design

**The claim under test:** four sibling trajectories from one verified starting state can be
produced cheaply enough to be the product's signature action.

**Status:** architecture chosen; **the affordability claim is UNMEASURED** (no GPU available).
This document separates what was measured on CPU from what must be measured on GPU, and gives
the decision rule for each outcome.

---

## 1. What fan-out must actually do

```
                ┌──── prompt prefill (shared) ────┐
   R_root ──────┤                                 │
                └──┬────────┬────────┬────────┬───┘
                   │        │        │        │
              baseline   config A  config B  config C
              (α=0)      (steer)   (logit)   (temp 0.9)
                   │        │        │        │
                4 independent decode streams, different intervention state per stream
```

Requirements, in priority order:
1. **Same verified starting state** — identical prompt tokens, identical model revision,
   identical prefill. Otherwise comparison is confounded (a product-correctness requirement, not
   an optimisation).
2. **Comparable latency across siblings** — an unfair schedule makes the fastest sibling look
   best by artifact.
3. **Per-sequence intervention state** — each stream has its own specs, α, schedule cursor and
   guardrail window.
4. **Cancellable individually** — a guardrail trip on one sibling must not pause the others.
5. **Affordable** — measured $ per 4-way exploration.

---

## 2. Options compared

| # | Architecture | How it works | Verdict |
|---|---|---|---|
| 1 | Sequential | 4 full generations, one after another | **Reject as default.** 4× wall-clock, no shared anything. Keep as the *fallback* when a runtime cannot batch or isolate interventions. |
| 2 | Concurrent independent requests | 4 separate HTTP requests to a serving engine | **Reject.** 4× prefill (the prompt is re-encoded 4 times); no guarantee of the same starting state; unbounded queue skew. |
| 3 | Shared weights, independent processes | 4 workers, one model each | **Reject.** 4× VRAM for the same weights; violates "never load a model per branch". Only viable if interventions require hard process isolation (which, per the process-global-hook finding, one class of intervention does — see §5). |
| 4 | **Shared-prefix prefill + per-sequence KV** | one prefill, KV copied/extended per sibling, decode independently | **Selected for the prototype.** Simple, exactly correct, measured on CPU. |
| 5 | **Continuous batching with per-sequence intervention state** | siblings in one batch; step loop applies each sequence's specs | **Selected for production.** Best throughput; depends on the runtime exposing per-sequence intervention state (unverified). |
| 6 | Branch scheduler with checkpointing | fan-out from a *mid-stream* checkpoint rather than the root | **Needed for "explore from here"**, not for root fan-out. Uses the same §4 cache rules. |

**Decision:** prototype on (4), production on (5), automatic fallback to (1) when the selected
runtime reports `per_sequence_interventions: false` or `batch_isolated: false`.
Architecture (2) is banned: it silently violates requirement 1.

---

## 3. What was measured (CPU, GPT-2 small, 8 tokens × 4 siblings)

From `exp8_composition_and_fanout.py`:

| Path | Total | Per sibling |
|---|---|---|
| Shared prefill, 4 streams | **1.684 s** | 0.421 s |
| 4 independent runs | 2.089 s | 0.522 s |
| **Saving** | **19.4 %** | |

Breakdown of the shared path: prefill 0.112 s, decode 1.572 s. So **93 % of the time is decode**,
and the prefill saving is only ~19 % of total — exactly what you expect when decode dominates.

**Interpretation, stated carefully:**
- Sharing prefill is worth something, and it is *bounded* by the prefill fraction. At 8 generated
  tokens the prefill is large relative to decode; at 200 tokens the saving shrinks toward zero.
- Therefore **the "explore" action's cost is essentially 4× decode**, and the prefill sharing is
  a minor optimisation, not the enabling mechanism.
- **The real lever is not prefill sharing. It is short-first fan-out**: generate ~40 tokens per
  sibling, let the user pick, then continue only the chosen one. That is a product design choice
  with a 5× cost reduction at equal perceived value, and it needs no new technology.

This is a change of emphasis from the Phase 0 plan, which implied shared-prefix reuse was the
economic enabler. It is not. `SLICE_0_PRODUCT_SPEC.md` §5 now specifies short-first fan-out as
the default interaction.

---

## 4. GPU design (to be validated by T-1.13)

```
GPU worker (one process, one model, pinned revision)
├── weight residency: single copy, shared by all sequences
├── paged KV pool
│     ├── shared prompt blocks (copy-on-write prefix per sibling)
│     └── per-sequence append-only blocks
├── batch scheduler
│     ├── admission: max_sequences_per_user, priority classes
│     ├── grouping: fan-out siblings enter the batch together (fairness)
│     └── preemption: guardrail trip -> pause sequence, free slots, retain KV
└── per-sequence intervention state
      ├── specs (already compiled + validated)
      ├── schedule cursor
      └── guardrail rolling window
```

Memory model to be measured, not assumed:

```
VRAM = weights(model, dtype)
     + KV(seq_len, n_layers, n_kv_heads, head_dim, dtype, batch)
     + activations(peak, batch) + framework overhead
     + capture aperture (if the MIA plugin is used: 4 GiB default, tunable)
```

Worked example to be *filled in with measurements*, not guessed:

| Component | 1 sequence | 4 siblings |
|---|---|---|
| weights, Qwen3-4B bf16 | ≈8 GB | ≈8 GB (shared) |
| KV, 2048 ctx, 4 siblings | ≈0.3 GB | ≈1.2 GB |
| activations + overhead | ~1–2 GB | ~2–3 GB |
| **total** | **≈10 GB** | **≈12 GB** |

The table is a **budget, not a measurement**. The decision it supports: a 16 GB card plausibly
holds a 4B model with 4 siblings at 2k context; a 24 GB card gives headroom; an 8 GB card does
not. T-1.13 must confirm before any sizing decision.

---

## 5. The isolation problem (unmeasured, potentially blocking)

Measured in Phase 0 (R12) and re-confirmed here: patching
`transformers.modeling_utils.ALL_ATTENTION_FUNCTIONS` is **process-global**. If two sequences in
one process need different attention interventions, they corrupt each other.

Consequences for fan-out:
- **Residual-stream interventions** attach per-module hooks. Hooks fire for every sequence in a
  batch, so per-sequence α requires the worker to know which sequence is being computed at hook
  time. In plain HF this is not exposed; in vLLM it is (sequence ids are available to the
  runner). **Unverified for NNsight/MIA.**
- **Attention interventions** may be unusable in a shared batch at all until per-request
  dispatch is proven. Mitigation: a separate worker pool for attention interventions, accepting
  that attention-heavy configs cannot fan out cheaply.

**Product rule until measured:** fan-out configurations in Slice 0 use **only
residual-stream and logit-space interventions** (the two surfaces verified in this audit), never
attention interventions. This is enforced by the capability registry, not by discipline.

---

## 6. Failure and degradation behaviour

| Situation | Behaviour |
|---|---|
| Runtime reports `per_sequence_interventions: false` | fan-out degenerates to N sequential runs; UI shows "exploring takes longer" and reduces sibling count to 2 |
| Batch cannot hold 4 siblings | schedule in two batches of 2; **record the batch composition in each Reality** so a difference caused by kernel tiling is attributable |
| One sibling trips the guardrail | pause that sibling only; mark it; keep the other three |
| One sibling errors | return the other 3 + an explicit failure node; never silently drop |
| User abandons mid-fan-out | cancel in-flight siblings, keep completed ones |
| Adapter dies | siblings restart from the last committed token under the §4 rules; the user is told |

---

## 7. Cost model (structure now, numbers later)

```
cost_per_exploration = prefill_cost(prompt_tokens)
                     + Σ_siblings [ decode_cost(tokens_per_sibling) × gpu_seconds_per_token ]
                     + overhead(runtime, batch_size)
```

With short-first fan-out (default) `tokens_per_sibling ≈ 40`, and continuation adds cost only for
the sibling the user keeps. So:

```
E[cost] ≈ prefill + 4 × 40 × gpu_s_per_token + P(continue) × remaining × gpu_s_per_token
```

**Every term except the multipliers is UNMEASURED.** `GPU_BENCHMARK_AND_COST_REPORT.md` holds
the measurement plan and an explicit statement that no pricing follows from it yet.

---

## 8. Decision rule (written before the data, so the data cannot be cherry-picked)

After T-1.13, choose by this table:

| Measured 4-sibling wall-clock vs sequential | Decision |
|---|---|
| ≤ 0.4× | Continuous batching is the product's economic engine. Ship 4-way fan-out by default. |
| 0.4–0.7× | Ship 4-way, but keep short-first fan-out default and cap siblings at 4. |
| 0.7–0.9× | Cap at 3 siblings; treat fan-out as a premium action; investigate alternative runtimes. |
| > 0.9× | Batching is not working. Reduce to 2 siblings or 1 "compare" action, and re-examine the runtime choice before Phase 2. |
| per-sequence interventions unsupported | Re-plan the product around *sequential* exploration with checkpoints. Still viable; much less compelling. |

That last row is the one to watch. It is a plausible outcome and it would change the product's
shape rather than its principle.
