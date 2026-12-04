# NOEMA — Updated Roadmap (post-Phase 0.5)

Supersedes `ROADMAP.md` for sequencing. `ROADMAP.md` is preserved unchanged as the Phase 0 record;
every material change is listed in §5 with its reason.

---

## 1. What changed and why

| Phase 0 plan | Phase 0.5 | Reason |
|---|---|---|
| Phase 1 = "inference control PoC" on GPU | **Phase 0.75 = foundation on CPU** (compiler, Reality model, fake adapter, API, chat+explore UI) then Phase 1 = GPU certification | The audit showed the correctness-critical work is pure logic and needs no GPU. Serialising it behind GPU rental wastes weeks. |
| Fan-out affordability implied by shared prefill | **Short-first fan-out is the default**; prefill sharing demoted to a minor optimisation | exp8: 93 % of time is decode; prefill saving is 19 % of a small number |
| Composition assumed non-additive, shipped Phase 5 | **Still Phase 5**, but the claim is corrected (it can be additive) and the product rule is "always unmeasured" | exp8 |
| Certification by greedy dose-response | **Sampled multi-seed estimator is normative**; selectivity gate added | exp7/exp7b/exp9 |
| `layer` identifies an intervention site | **`stream` is mandatory**; cross-adapter CI gate | exp10b |
| Attention intervention: "collapses the model" | "biased token becomes an attractor"; prompt-selective bias also unsafe | exp6 |
| Guardrail described as validity protection | Renamed: **repetition guardrail**; explicitly not validity | exp9 showed a control can be semantically wrong while fluent |
| Contract B proven once | Contract B must pass on **a second model, dtype, and batched** before the rule freezes | audit §5 M5 |

Nothing in the product thesis changed. Seven things changed in the engineering.

---

## 2. Phase plan

### Phase 0 — audit & feasibility ✅ complete (+ Phase 0.5 audit ✅)

### Phase 0.75 — Foundation, CPU only  ← **the new immediate step**
**Objective:** build the parts of Slice 0 that do not need a GPU, and prove the correctness core.
**Tasks:** T-A1…T-A8, T-C1, T-C7 (and T-C2/T-C4 against `fakemodel`).
**Acceptance:**
- CN-2…CN-8 pass against `fakemodel`; CN-12 fuzz passes.
- API-1…API-9 pass.
- Chat + Explore + Fork work end-to-end with the fake adapter, streaming, with correct disclosures.
- Reality provenance 1–9 resolvable for a faked generation.
**Does not require:** GPU, rented hardware, or any model download.
**Estimate:** 8–12 days, 1 backend + 1 frontend.

### Phase 1 — GPU certification  (was Phase 1)
**Objective:** prove the runtime and the controls on real hardware.
**Tasks:** T-B3 (first), T-B1, T-B2, T-B4, T-B5, T-B6; then re-run CN-1…CN-12 on the prod adapter.
**Acceptance:** all of
- B-11 per-request isolation passes (else architecture change — see risk R-1 below);
- CN-1 cross-adapter equivalence Δ<1e-3;
- ≥1 control reaching `standard` tier, or a documented conclusion that none does;
- `BENCHMARKS.md` rows B-1…B-9 filled with hardware named;
- fan-out decision rule (`FANOUT_EXECUTION_DESIGN.md` §8) applied and recorded.
**Estimate:** 3–4 weeks + GPU budget.

### Phase 2 — Slice 0 completion
Swap `fakemodel` → prod adapter; finish T-C2…T-C6; run the 13-step E2E on real models.
**Acceptance:** `SLICE_0_PRODUCT_SPEC.md` §7 (all eight criteria).
**Estimate:** 2–3 weeks.

### Phase 3 — Graph experience
One renderer → two → six, only as demanded. Hard-stop on decoration.
**Gate:** users fail to locate a trajectory in the minimal view.

### Phase 4 — Dynamic steering
Schedules, live control, pause/resume. **Gate:** T-B5 proves per-step firing; B-4 overhead <15 %.

### Phase 5 — Composition & discovery
**Gate:** B-3 shows 2–4 specs stable; composition measured per pair; SAE only for discovery.

### Phase 6 — Commercial readiness
Auth, billing, quotas, multi-tenant isolation, monitoring, deployment.
**Gate:** Slice 0 acceptance complete and one external user.

---

## 3. Critical path

```
Phase 0.75 (CPU) ──▶ Phase 1 (GPU) ──▶ Phase 2 (Slice 0) ──▶ Phase 3
        │                   │
        └── T-C7 design ────┘  (design + chat UI proceed during GPU waits)
```

Phase 0.75 is new and removes GPU rental from the critical path for ~2 weeks of work. That is the
single biggest schedule change in this revision.

---

## 4. Risks that would re-order the plan

| Risk | Re-order |
|---|---|
| B-11 fails (no per-request isolation) | Phase 1 pivots to a process-per-intervention-regime design; Phase 2 slips; fan-out becomes sequential-first |
| No control reaches `standard` tier | Phase 2 ships 3 honest differences + 1 resample; "Perspective" replaced by a second `logit_bias`; no Everyday steering controls at all |
| B-6 shows fan-out ≤ 0.9× sequential | siblings capped at 2; Explore becomes "Compare two" |
| Contract B fails on the second model/dtype | **stop and fix the compiler before any UI work** — this would invalidate the provenance model |
| GPU rental unavailable | Phase 0.75 continues; Phase 1 blocked; Slice 0 demonstrable only on the fake adapter (a demo, not a product) |

---

## 5. Decision log updates required by this phase

Recorded in `DECISIONS.md` as new ADRs (history preserved, nothing rewritten):

- **ADR-012** — Composition may be additive; product rule is "every combination is an unmeasured
  experiment". *(Corrects the blanket non-additivity claim.)*
- **ADR-013** — `target.stream` is mandatory in every intervention spec; adapters must publish a
  stream mapping; CN-1 is a release gate.
- **ADR-014** — Certification uses the sampled multi-seed estimator; greedy is a screen only;
  selectivity ≥0.60 gates plain-language control names.
- **ADR-015** — Short-first fan-out is the default interaction (40 tokens, then continue).
- **ADR-016** — Slice 0 ships at most two internal interventions; unsupported variants are dropped
  and disclosed, never fabricated.
- **ADR-017** — Phase 0.75 (CPU foundation) precedes Phase 1 (GPU certification).

---

## 6. Deliverables index (all present)

| # | File | Status |
|---|---|---|
| 1 | `docs/PHASE_0_5_EVIDENCE_AUDIT.md` | ✅ |
| 2 | `docs/EXPERIMENT_REPRODUCTION_REPORT.md` | ✅ |
| 3 | `docs/BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` | ✅ |
| 4 | `docs/FANOUT_EXECUTION_DESIGN.md` | ✅ |
| 5 | `docs/INTERVENTION_VALIDATION_PROTOCOL.md` | ✅ |
| 6 | `docs/REALITY_ENGINE_IMPLEMENTATION_SPEC.md` | ✅ |
| 7 | `docs/SLICE_0_PRODUCT_SPEC.md` | ✅ |
| 8 | `docs/SLICE_0_TECHNICAL_DESIGN.md` | ✅ |
| 9 | `docs/API_AND_WEBSOCKET_SPEC.md` | ✅ |
| 10 | `docs/GPU_BENCHMARK_AND_COST_REPORT.md` | ✅ (explicitly unmeasured) |
| 11 | `docs/IMPLEMENTATION_TASK_BREAKDOWN.md` | ✅ |
| 12 | `docs/UPDATED_ROADMAP.md` | ✅ (this file) |

Phase 0 documents updated in place with corrections: `RESEARCH_REGISTER.md` (R13–R18 appended,
R2/R3 annotated), `DECISIONS.md` (ADR-012…017 appended), `BENCHMARKS.md` (corrections noted),
`TECHNICAL_ARCHITECTURE.md` (stream point, adapter gate). Previous findings preserved; no history
rewritten.

---

## 7. Is Slice 0 ready for implementation?

**Yes — with two conditions.**

Ready: the product journey is fully specified with acceptance tests; the Reality model has a
formal schema and machine-checked invariants; cache correctness has a normative rule with a
property test; the task breakdown is ordered with dependencies and parallelisation; the UI is
specified to the level of frames and endpoints; and Phase 0.75 needs no GPU, so work can start
immediately on the strongest machine available — any machine.

Conditions:
1. **Contract B must be re-proven on a second model, a second dtype, and a batched run (T-B4/M5)
   before the compiler rule is frozen.** Everything downstream trusts it.
2. **A decision on O-1 (typography) and on the Engine-room budget** is needed before T-C7 and
   Phase 1 respectively.

Blockers that are *not* conditions for starting: GPU availability (Phase 0.75), model selection
(use Qwen2.5-0.5B as the fixture), and the missing prior design assets (treated as absent; the
visual language is a documented new interpretation).
