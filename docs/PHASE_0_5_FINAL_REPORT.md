# NOEMA — Phase 0.5 Final Report

Answers the eight questions required by §14 of the assignment. Detail is in the linked documents.

---

## 1. What was independently verified

Reproduced (not merely re-read) — full matrix in `EXPERIMENT_REPRODUCTION_REPORT.md` §2:

- **Cache correctness.** Contract A (future-only fork reuses soundly: cached tokens == from-scratch
  replay) and Contract B (retroactive edit + naive reuse produces fluent text from the *old*
  configuration). Renamed the most important technical fact about this product.
- **Mid-generation honesty.** Switching α at step 8 left tokens 0–7 bit-identical; first visible
  divergence at token 14. The UI claim "earlier text is unchanged" is provable; "instant" is not.
- **Residual steering is real.** α=0 → KL exactly 0.0; α=5 → 19/20 top-1 flips; a sensitivity
  floor exists (α ≤ 0.05 is a bit-identical no-op).
- **Logit-space intervention is real and predictable** (banned tokens never emitted).
- **Attention bias is real and dangerous** — and, corrected, its mechanism is *token echo*.
- **Degeneration cliff + a working repetition detector** (token-id repetition ≥ 0.40: 5 TP / 0 FP
  on a hand-labelled n=10).
- **NNsight 0.8.2 can read and write residual activations on CPU**, and its baseline is
  bit-identical to the raw-hook adapter.

**Claim-by-claim:** `python3 experiments/lab/verify_claims.py` → **27/27 claims verified** against
stored JSON, including 12 new assertions written specifically to test the audit's own conclusions.

## 2. What was disproved or revised

| Phase 0 claim | Status |
|---|---|
| "Combining two vectors never produces additive effects" | **Retracted.** Measured additive (0.819 vs 0.809) and exactly commutative; opposing pair cancels to −0.0. Product rule narrowed, not abandoned (ADR-012). |
| "A greedy dose-response slope measures intervention strength" | **Replaced.** Overstates the effect 8.2×; seed SD (0.9 nats) exceeds the entire α-driven effect (0.285 nats). Sampled multi-seed is now normative (ADR-014). |
| "Span-selective attention bias collapses the model" | **Revised.** It creates a token echo (bias `civilisation` → repeat `civilisation`). And prompt-selective bias is *more* destructive, not less — one span produced `" the 6/1\n\n\n\n…"`. |
| "`layer` identifies an intervention site" | **Disproved.** `resid_post(6) ≡ resid_pre(7)` with Δlogit **0.0**, vs 0.93 for `resid_pre(6)`. `stream` is now mandatory (ADR-013). |
| "The guardrail protects output validity" | **Narrowed.** It detects repetition collapse only. A control can be semantically wrong while fluent — measured: `technical@L6` at α=8 reversed its target effect. |
| "Shared-prefix prefill is the fan-out economic enabler" | **Demoted.** 93 % of fan-out time is decode; prefill sharing saves 19 %. Short-first fan-out is the real lever (ADR-015). |
| Phase 0 experiments resolved models to `main`; used `generate()['scores']` as raw logits; mislabelled an attention span | **All three were defects in my own work.** Fixed, and the protocol now forbids each (R1/R3/R9). |

## 3. What remains uncertain

Honestly enumerated, ranked by what they block:

1. **Any GPU number.** No GPU is reachable. Fan-out affordability, throughput, VRAM peaks and cost
   per exploration are **unmeasured**. `GPU_BENCHMARK_AND_COST_REPORT.md` is a plan with a
   pre-registered decision rule, not a report of results.
2. **Per-request intervention isolation** (B-11). If interventions leak across concurrent requests
   in a shared process — which I *measured* for the raw-transformers attention patch — the
   multi-tenant architecture changes. Must be the first GPU test.
3. **Whether any control can be named.** Selectivity ranged 0.35–0.88 per vector on a 124M model.
   On a product model, unknown. Slice 0 is designed to degrade gracefully to 3 honest differences.
4. **Whether interventions improve answer quality.** Nothing in either phase measures this. Every
   metric is a proxy shift. A null-control comparison (random direction of equal norm) does not
   yet exist — it is the most important missing test in the programme.
5. **Contract B on a second model/dtype/batched run.** Proven once, on one model, fp32, batch 1.
   The compiler rule depends on it generalising.
6. **Per-step intervention on a serving engine.** `tracer.iter[:5]` saved 1 tensor, not 5 — my own
   check failed to demonstrate the primitive.
7. **Composition at scale.** Measured with two vectors, one prompt, one seed.

## 4. What the architecture should be

Unchanged in shape from Phase 0, with three corrections:

```
Browser (React/TS) ── one reality model, one minimal renderer
        │ WS: streaming + control frames (set_alpha present but REFUSED until Phase 4)
NOEMA Core — modular monolith, no torch in core/
  Reality Store · Reality Graph · Registry
  ★ Intervention Compiler  (validity · invalidation · cost · disclosures)
  Generation Coordinator · Repetition Guardrail
  Capability Registry (measured, generated) → adapters
        ├── fakemodel        (CI: no GPU, deterministic, can simulate cache bugs)
        ├── hf_hooks         (dev + correctness oracle; resid_pre)
        └── nnsight_vllm     (prod; stream mapping published; CN-1 gated)
```

Corrections: (a) `target.stream` mandatory and adapters publish a mapping; (b) the compiler also
consults schedules and treats **removal** as dirtiness; (c) attention interventions run in a
separate worker pool, and Slice 0 fan-out uses only residual + logit surfaces — enforced by the
registry, not by discipline.

**Runtime:** HF+raw hooks is the only adapter I can certify today and it cannot serve multi-tenant
traffic. NNsight+vLLM is the production candidate; MIA is the high-throughput alternative behind a
pinned vLLM 0.32 / CUDA-13 / H100 gate. One intervention spec must survive across all of them —
that is what CN-1 protects.

## 5. What should be built first

**Phase 0.75 — CPU foundation, no GPU, start now.** In this order:

1. `core/compiler` (T-A4) — the moat; the only component whose failure is silent and dishonest.
2. `core/reality` + invariants (T-A3) and the spec schema with mandatory `stream` (T-A2).
3. `adapters/fakemodel` (T-A5) — lets all of the above be tested in CI without a GPU.
4. Chat + Explore + Fork UI against the fake adapter (T-C1, T-C2, T-C4).
5. Contract suite CN-1…CN-12 and API-1…API-9 as the release gate (T-D2).

Then, and only then, rent a GPU for B-11 → B-1 → B-2 → B-6. This reordering removes ~2 weeks from
the critical path (ADR-017) because the correctness work never needed a GPU.

## 6. What can be parallelised

- **Immediately, in parallel:** schema+codegen (T-A2), fake adapter (T-A5), guardrail (T-A7), store
  (T-A8), design tokens (T-C7). None depend on the compiler.
- **Critical path, do not parallelise across it:** T-A2 → T-A3 → T-A4 → T-C4.
- **Deliberately serialised:** the GPU track. B-11 must run before B-2 is designed; B-6 before
  fan-out is promised.
- **Safe to overlap:** design work during GPU waits.

## 7. Largest technical risks

| # | Risk | Why it is the largest |
|---|---|---|
| 1 | **Silent cache reuse** | Fluent, plausible, wrong, and it destroys the provenance claim the product is built on. Mitigated by the compiler-first ordering + CN-4 + CN-12 fuzz. |
| 2 | **Per-request isolation fails** | Would force process-per-regime and make fan-out expensive; changes the architecture, not just a number. Test first (B-11). |
| 3 | **No control survives selectivity** | Slice 0 degrades to 3 honest differences; the "shape the generation" pitch weakens to "explore generation". Designed for, not hidden (ADR-016). |
| 4 | **Fan-out is not cheaper than sequential** | Decision rule pre-registered so the result cannot be rationalised (B-6). |
| 5 | **Quality is never demonstrated** | The product can be honest and useless. The null-control test and human preference study are blocking for any "better" claim. |
| 6 | **Contract B fails to generalise** | Would invalidate the invalidation rule itself. Re-run on model 2 / dtype 2 / batch 4 before freezing. |

## 8. Is Slice 0 ready for implementation?

**Yes — with two conditions.**

Ready: 13-step journey with acceptance tests; formal Reality schema with 10 machine-checked
invariants and a retention policy; normative cache-correctness rule with a property test; task
breakdown with dependencies, complexity and parallelisation; API + WebSocket specified to frame
level including the refusal path for unsupported control; UI specified to screen level; and
Phase 0.75 needs **no GPU**, so work begins on any machine today.

Conditions:
1. Contract B re-proven on a second model, a second dtype, and a batched run (T-B4/M5) before the
   compiler rule is frozen.
2. Decisions needed on **O-1** (typography: mono throughout vs mono-labels + editorial body) and on
   **GPU budget** (~100–150 GPU-hours ≈ $150 at A10G rates, an assumption to be quoted, not a fact).

---

## Paths

**Deliverables (12/12 present):** `docs/PHASE_0_5_EVIDENCE_AUDIT.md`,
`EXPERIMENT_REPRODUCTION_REPORT.md`, `BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md`,
`FANOUT_EXECUTION_DESIGN.md`, `INTERVENTION_VALIDATION_PROTOCOL.md`,
`REALITY_ENGINE_IMPLEMENTATION_SPEC.md`, `SLICE_0_PRODUCT_SPEC.md`,
`SLICE_0_TECHNICAL_DESIGN.md`, `API_AND_WEBSOCKET_SPEC.md`,
`GPU_BENCHMARK_AND_COST_REPORT.md`, `IMPLEMENTATION_TASK_BREAKDOWN.md`, `UPDATED_ROADMAP.md`
— all under `/home/user/noema/docs/`. This report: `docs/PHASE_0_5_FINAL_REPORT.md`.

**Experiment commands:**
```bash
cd /home/user/noema/experiments/lab
python3 verify_claims.py                    # 27/27 claims, no model download
python3 exp2_branch_contracts.py            # the critical experiment (~20 s)
python3 exp6_attention_span_audit.py        # corrections to attention claims
python3 exp7b_sampled_dose_response.py      # the estimator correction
python3 exp8_composition_and_fanout.py      # composition + fan-out cost
python3 exp9_cross_contamination.py         # selectivity
python3 exp10b_adapter_alignment.py         # stream-point defect
```

**Raw results:** `experiments/results/*.json` (15 files). **Logs:** `experiments/logs/`.

**Remaining blockers:** (1) no GPU → `GPU_BENCHMARK_AND_COST_REPORT.md` is unmeasured;
(2) no prior NOEMA design assets exist — the visual direction remains a labelled new
interpretation; (3) O-1 typography undecided; (4) GPU budget unapproved.

**Phase 1 has not been started**, per the instruction to complete this review first.
