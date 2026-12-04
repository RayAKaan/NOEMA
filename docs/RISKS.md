# NOEMA — Risk Register

Scored L (likelihood) × I (impact), 1–5. Owner-less rows are not allowed; every risk has a
mitigation and a tripwire that tells us it has materialised.

---

## Tier 1 — could end the product

### R-1. Steering is not reliable enough to be a product feature
**L=4, I=5.** Measured: 3/6 prompts anti-steerable or inert on GPT-2 small; 2/5 on
Qwen2.5-0.5B; effect magnitudes vary ~3× for the same vector (R3). External work agrees.
**Mitigation:** controls ship only with measured reliability cards (ADR-005, ADR-009); the
product's promise does not depend on steering (fan-out, forking and provenance do); Phase 1
is explicitly designed to be able to conclude "no control qualifies".
**Tripwire:** Phase 1 validation: fewer than 1 direction reaching ≥70 % positive slope on
≥20 prompts.
**If it materialises:** ship a fan-out/branching product with no Everyday controls. Still
differentiated, still honest, loses the "control the model's mind" pitch.

### R-2. Silent cache corruption ships and destroys trust
**L=3, I=5.** Measured to be easy to get wrong (exp2 B). The wrong answer is fluent and
plausible; only provenance distinguishes it.
**Mitigation:** ADR-003 + ADR-011; the compiler is built first and unit-tested against a fake
adapter; CI runs the A/B contracts on every adapter; `cache_lineage` is persisted and shown.
**Tripwire:** any Reality whose stored text differs from a from-scratch replay under its own
recorded configuration, in greedy mode.

### R-3. Degeneration at moderate settings makes the product feel broken
**L=4, I=4.** Measured: fluent output becomes repeated foreign tokens or pure whitespace at
raw α ≈ 48–64 depending on layer (R4). Users will find this in minutes if the slider is free.
**Mitigation:** discrete strength steps capped at the validated envelope; guardrail derived
from data (R4: rule with 0 FP on the labelled sample); pause-and-explain UX rather than
silent truncation.
**Tripwire:** guardrail FP rate > 5 % or FN rate > 10 % on production-like traffic.

### R-4. Compute cost makes fan-out uneconomic
**L=3, I=5.** A 4-way fan-out is 4× decode. MIA needs an H100-class card and reserves a
4 GiB aperture (R8). No GPU benchmarks exist yet, so pricing is unknown.
**Mitigation:** short-first fan-out (generate ~40 tokens, continue on demand); shared prefill;
cheap fork-forward caching; Phase 1 must produce tokens/s and $/1k-tokens before any pricing
page exists.
**Tripwire:** measured cost per fan-out > the price a Pro user will pay at target margin.

---

## Tier 2 — could cost months

### R-5. Production adapter cannot do per-step, per-sequence intervention
**L=3, I=4.** NNsight documents `tracer.iter[slice]` and MIA documents steering, but neither
was verified here (no GPU). Per-*sequence* coefficients in one batch (needed for fan-out) are
an open question (`MODEL_COMPATIBILITY.md` §5 Q4).
**Mitigation:** Phase 1 Q1–Q6 are blocking questions; the HF adapter remains the certified
fallback for a small private beta; the adapter interface keeps intervention state
per-sequence so a capable backend can slot in.
**Tripwire:** adapter cannot express per-sequence α at batch > 1.

### R-6. The visual direction cannot be recovered, and a new one is rejected
**L=4, I=3.** No screenshots or design files exist in this workspace (§0 of the graph spec).
**Mitigation:** an explicit, provisional interpretation is documented with its rationale and
a named open disagreement (O-1). Ratify before UI implementation.
**Tripwire:** stakeholder review reveals a conflicting existing identity.

### R-7. Process-global intervention state leaks between tenants
**L=3, I=4.** Measured in raw transformers: patching `ALL_ATTENTION_FUNCTIONS` affects every
concurrent forward pass (R12). A privacy/correctness hazard in a multi-tenant service.
**Mitigation:** attention interventions run in a separate worker pool until per-request
dispatch is proven; the compiler treats global-state adapters as single-tenant; Phase 6
security review covers this explicitly.
**Tripwire:** any cross-request effect observed in load testing.

### R-8. Version brittleness in upstream frameworks
**L=4, I=3.** TransformerLens v4 removed `HookedTransformer.from_pretrained`; MIA pins vLLM
0.32.0 + torch 2.13.0; NNsight's vLLM integration is at 0.6 with recent changes.
**Mitigation:** pin everything; the HF adapter is framework-light and stays the oracle;
capability registry records exact versions and CI re-runs certification on upgrades.
**Tripwire:** certification run fails after a dependency bump.

### R-9. Graph becomes decorative — the "chatbot with a graph" failure
**L=3, I=4.** Explicitly named in the brief as failure.
**Mitigation:** Slice 0 ships the paradigm **without** the graph, so the graph can only ever
be an amplifier; graph acceptance criteria require that every graph action also exists in
Chat (which inverts the usual failure).
**Tripwire:** usability test where users ignore the graph entirely and are still satisfied —
that is a *success*, but it means Phase 3 should shrink.

---

## Tier 3 — manage quietly

| # | Risk | L | I | Mitigation |
|---|---|---|---|---|
| R-10 | Token↔span mapping is surprising (one word → several tokens, byte-level BPE) | 5 | 2 | show token boundaries in Advanced; never promise word-level precision (brief §4.1's own warning) |
| R-11 | SAE work consumes budget with no product value | 3 | 3 | deferred to Phase 5 discovery-only (R9); explicit kill criterion |
| R-12 | Statistical claims overfit to tiny prompt sets | 4 | 3 | n=6/n=5 results are labelled as rejection-grade, not certification-grade |
| R-13 | Reproducibility promises drift into bitwise claims | 3 | 3 | four replay modes; no "exact" label without version equality; tests assert the label logic |
| R-14 | Guardrail over-triggers on legitimately repetitive text (lists, code) | 4 | 2 | token-class-aware thresholds; Phase 1 re-derivation includes code and list prompts |
| R-15 | Dev machine cannot validate anything GPU-related, causing late surprises | 4 | 3 | ADR-010: remote worker from the first commit; Phase 1 GPU budget approved up front |

---

## Assumptions that would invalidate the plan (stated so they can be attacked)

1. Users want **exploration** more than they want **a better single answer**. If false, the
   fan-out core is a feature, not a product.
2. A 4-way fan-out is affordable at a consumer price point. Unmeasured (R-4).
3. At least one perspective direction will pass validation on a product-quality model (R-1).
4. Production serving can do per-sequence intervention at acceptable overhead (R-5).
5. The near-black/vermilion/organic visual language survives contact with a graph of 10 000
   nodes and remains legible (R-6, and Phase 3 performance criteria).

---

# Phase 0.75 implementation risks (appended 2026-11-18)

R-01 … R-06 are new; R-07 records an assumption now partly addressed.

| id | risk | severity | status / mitigation |
|---|---|---|---|
| **R-01** | Cache-reuse correctness is proven only against the stub adapter. Real KV caches may differ in ways the stub cannot express (dtype effects, fused kernels, attention-sink behaviour). | **high** | Contract B must be re-verified on a real model, a second dtype, and batched execution. Order: **B-11 → B-1 → B-2 → B-6**. The compiler rule must not freeze before this. |
| **R-02** | No durable checkpoint artefact store. `CheckpointMeta` exists and its expiry/compatibility gates are tested, but the tensors live in process memory; a restart loses all reuse ability. | medium | Accepted for Phase 0.75. The compiler already handles the absence correctly (recompute, disclosed). |
| **R-03** | No browser-automated frontend test. The web client was verified by driving the HTTP API through its proxy and by parsing its JavaScript, not by asserting rendered DOM. | medium | This is the single reason Track F is "Partial". Add a headless test before any demo. |
| **R-04** | A changed *prompt* with a reused parent is recorded (`prompt_ids_digest`) and compared by the engine, but is not yet a compiler gate. | medium | A caller could pair a new prompt with an old parent and the plan would describe the intervention diff only. Fix before prompts become editable in the UI. |
| **R-05** | `per_sequence_interventions` and `batch_isolated` are declared `true` by the stub and are therefore untested as capabilities. | **high** for any batched claim | B-11 (per-request isolation) is the first GPU task for exactly this reason. No batched claim may be made before it passes. |
| **R-06** | The guardrail detects token-id repetition only. exp9 showed a control whose target effect reversed at α=8 while output stayed fluent; this guardrail reports nothing there. | known limitation | Surfaced in UI copy and in every provenance record (`scope: repetition_only`). Not fixed by design — it is a different detector, not a tuning problem. |
| **R-07** | Assumption "production serving can do per-sequence intervention at acceptable overhead" (previously R-5) is now *partly* exercised: the fake adapter runs per-sequence interventions and the compiler/API plumbing for it is tested. Overhead itself remains **unmeasured**. | high | Distinguish plumbing (implemented) from overhead (unmeasured) in any status statement. |

## Assumptions still unaddressed by Phase 0.75

The four product assumptions listed above the line are unchanged. In particular, "a 4-way
fan-out is affordable at a consumer price point" remains unmeasured, and Phase 0.75 added no
evidence about it: the stub has no cost model, by construction.
