# NOEMA — Implementation Task Breakdown

Slice 0 broken into tasks that are **independently verifiable**. A task is done when its tests
pass, not when its code exists.

**Ordering principle:** correctness and the Reality model before UI; UI before visual polish;
GPU-dependent work behind a clear gate so that everything else can proceed without it.

**Complexity:** S ≤ 1 d, M ≤ 3 d, L ≤ 1 wk, XL > 1 wk (one engineer, familiar codebase).

---

## Track A — Foundation (no GPU required, can start now)

### T-A1. Package scaffold + CI
- **Objective:** repo skeleton per `SLICE_0_TECHNICAL_DESIGN.md` §1, lint, type-check, test runner.
- **Deps:** none. **Files:** `pyproject.toml`, `tests/`, `.github/workflows/ci.yml`.
- **Approach:** `ruff` + `mypy --strict` on `core/` only; `pytest`; forbid `torch` imports in `core/`
  via an import-linter rule.
- **Acceptance:** CI green on empty suite; import-linter fails if `core` imports torch/adapters.
- **Tests:** meta-test asserting the import rule. **Complexity:** S. **Parallel:** yes, unblocks all.
- **Risk:** low.

### T-A2. Intervention spec schema + codegen
- **Objective:** versioned JSON Schema for specs including **mandatory `target.stream`**; TS types
  generated in CI.
- **Deps:** T-A1. **Files:** `core/registry/schemas/intervention.schema.json`, `web/src/types/` (gen).
- **Acceptance:** schema rejects a spec without `stream`; rejects unknown kinds; codegen diff is a
  CI failure. **Tests:** property tests (Hypothesis) over valid/invalid specs.
- **Complexity:** M. **Parallel:** yes. **Risk:** schema churn — mitigate by versioning from day 1.

### T-A3. Reality model + invariants
- **Objective:** dataclasses, serialisation, and I-1…I-10 as executable assertions.
- **Deps:** T-A2. **Files:** `core/reality/{model.py,invariants.py}`.
- **Acceptance:** every invariant has a failing test case; `decode(token_ids)==text` check exists.
- **Tests:** unit + property (random Reality documents). **Complexity:** M. **Parallel:** yes.

### T-A4. ★ Intervention Compiler
- **Objective:** `plan()` per `BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` §4, including `old_mask`
  removal dirtiness, stream-point loop, schedule dirtiness, and `disclosures`.
- **Deps:** T-A2, T-A3. **Files:** `core/compiler/{plan.py,mask.py,cost.py}`.
- **Acceptance:** CN-2…CN-8 pass against `fakemodel`; every plan path returns typed disclosures.
- **Tests:** the entire CN suite (see `TESTING_STRATEGY.md`), incl. CN-12 fuzz.
- **Complexity:** L. **Parallel:** no — this is the critical path and the core IP.
- **Risk:** **high** — this is where a silent-reuse bug would live. Mitigation: property test
  asserting "Recompute iff any position < T is dirty", for random edits.

### T-A5. Fake runtime adapter
- **Objective:** deterministic adapter implementing `RuntimeAdapter`, recording every intervention
  it is asked to apply; can simulate cache-reuse bugs on demand.
- **Deps:** T-A1. **Files:** `adapters/fakemodel.py`.
- **Acceptance:** deterministic across runs; records (layer, stream, mask, α, step) per decode;
  `--simulate-stale-cache` reproduces the exp2 Contract B failure for CN-3.
- **Complexity:** M. **Parallel:** yes (parallel with T-A4; they meet at the protocol).
- **Risk:** the fake becoming the spec by accident — mitigate: the HF adapter is the oracle.

### T-A6. Capability registry + ControlCard store
- **Objective:** measured capability matrix; generated, never hand-edited; control cards with
  tier, reliability, selectivity, envelope, failure text.
- **Deps:** T-A2. **Files:** `core/registry/{capabilities.py,cards.py}` + Postgres tables.
- **Acceptance:** a model with no validation run has **no** controls in its payload (API-1).
- **Tests:** snapshot per model. **Complexity:** M. **Parallel:** yes.

### T-A7. Repetition guardrail
- **Objective:** rolling token-id repetition window, threshold 0.40, per sequence, with
  task-type policy override.
- **Deps:** none. **Files:** `core/guards/repetition.py`.
- **Acceptance:** reproduces exp5c separation (clean ≤0.17, degenerate ≥0.75) on stored fixtures;
  FP rate measured on a code/list fixture set before enabling for those task types.
- **Complexity:** S. **Parallel:** yes.

### T-A8. Postgres store + immutability trigger
- **Objective:** five tables, append-only realities, recursive ancestry query.
- **Deps:** T-A3. **Files:** `store/postgres.py`, `migrations/`.
- **Acceptance:** UPDATE on a completed Reality raises; ancestry is acyclic. **Complexity:** M.

---

## Track B — GPU-gated (blocked on hardware; each answers a pre-registered question)

### T-B1. Benchmark harness + B-1…B-9
- **Objective:** the harness from `GPU_BENCHMARK_AND_COST_REPORT.md` §2.1 and the first nine rows.
- **Deps:** rented GPU; T-B2. **Acceptance:** JSON artifacts committed to `BENCHMARKS.md` with
  hardware named. **Complexity:** L. **Risk:** medium — harness bugs are easy to miss; mitigate
  with a known-answer test (a fixed model/dtype where a published throughput exists ±20 %).

### T-B2. NNsight + vLLM adapter (prod candidate)
- **Objective:** implement `RuntimeAdapter` on NNsight; report measured capabilities.
- **Deps:** GPU; T-A5 protocol. **Files:** `adapters/nnsight_vllm.py`.
- **Acceptance:** CN-1 equivalence vs HF adapter on a fixed fixture (Δ<1e-3); CN-2/CN-3 pass on
  the adapter; `capabilities()` populated from measurement.
- **Complexity:** XL. **Risk:** **high** — unknown per-sequence isolation. **Answers:** Q1–Q6.

### T-B3. Per-request isolation test (B-11) — **run first**
- **Objective:** two concurrent requests with different interventions; assert no cross-talk.
- **Acceptance:** tokens for request A are bit-identical whether or not request B runs
  concurrently (greedy). **Complexity:** M. **Risk:** if it fails, the architecture changes —
  which is exactly why it runs before anything is built on the assumption.

### T-B4. Checkpoint save/restore across processes
- **Objective:** serialise KV + position ids + RNG; restore in a fresh worker.
- **Acceptance:** CN-7, CN-9, CN-10 pass on the prod adapter. **Complexity:** L.

### T-B5. Per-step intervention via `tracer.iter` (M4)
- **Objective:** prove the dynamic-steering primitive actually fires per step.
- **Acceptance:** N steps → N recorded interventions (the Phase 0 experiment saved 1 of 5 —
  defect 4.6). **Complexity:** M. **Risk:** API semantics may differ from docs (already seen).

### T-B6. Control certification run (M7)
- **Objective:** the full validation battery per `INTERVENTION_VALIDATION_PROTOCOL.md` on a
  product model.
- **Acceptance:** ≥1 control reaching `standard` tier, or a written conclusion that none does.
- **Complexity:** L. **Depends on:** B-1, B-2. **Output:** ControlCards.

---

## Track C — Product surface (needs only Track A)

### T-C1. Chat view + streaming
- **Deps:** T-A3, T-A5, WS protocol. **Acceptance:** stream renders; stop works; reconnect
  reconciles (API-8). **Complexity:** M.

### T-C2. Explore + fan-out
- **Deps:** T-C1, T-A4, T-A6. **Acceptance:** 4 siblings, shared checkpoint id recorded, dropped
  variants rendered, step-locked progress. **Complexity:** L. **Risk:** latency comparability.

### T-C3. Compare
- **Deps:** T-C2. **Acceptance:** mechanical summary generated from config diff (not an LLM);
  no ranking anywhere in the copy. **Complexity:** M.

### T-C4. Fork + continue (with plan disclosure)
- **Deps:** T-A4. **Acceptance:** recompute badge + disclosure shown **before** confirm;
  `confirm_plan_digest` honoured (API-3/API-4). **Complexity:** L. **Risk:** the UI must not let
  users "just press continue" past a recompute disclosure.

### T-C5. Reality history + inspection
- **Deps:** T-A3. **Acceptance:** all nine provenance items resolvable in the UI. **Complexity:** M.

### T-C6. Minimal ancestry renderer
- **Deps:** T-C5. **Acceptance:** edges from store only; layout deterministic; correct at 1 node.
  **Complexity:** M. **Risk:** scope creep into Phase 2 graph work — hard-stop at read-only.

### T-C7. Design tokens + primitives
- **Deps:** none. **Acceptance:** the O-1 typography decision is resolved by reading 600 words in
  both; tokens are the only source of colour/type in the app. **Complexity:** S–M.

---

## Track D — Hardening

### T-D1. E2E acceptance script (the 13 steps)
- **Deps:** C-tracks. **Acceptance:** all 13 pass headless. **Complexity:** M.

### T-D2. Contract test suite (API-1…API-9, CN-1…CN-12)
- **Deps:** A-tracks. **Complexity:** M. **This is the release gate.**

### T-D3. Failure injection
- **Deps:** D2. **Acceptance:** guardrail trip, checkpoint expiry, worker death, budget exceeded —
  each produces the specified typed error and a recorded field, never a silent result.
  **Complexity:** M.

---

## Dependency graph and parallelisation

```
T-A1 ─┬─ T-A2 ─┬─ T-A3 ─┬─ T-A4 ★ ──┬─ T-C4
      │        │        │           │
      ├─ T-A5 ─┘        ├─ T-A6 ────┴─ T-C2 ── T-C3
      │                 └─ T-C1 ── T-C5 ── T-C6
      ├─ T-A7
      └─ T-A8

GPU track (independent, hardware-blocked):
T-B3 (first) ─ T-B1 ─ T-B2 ─┬─ T-B4
                            ├─ T-B5
                            └─ T-B6
```

**Can run fully in parallel:** T-A1/T-A5/T-A7/T-A8 and T-C7 (design) and T-A2→T-A6.
**Critical path:** T-A2 → T-A3 → T-A4 → T-C4. Roughly 8–11 days for one experienced engineer on
`core`, which is why `core` gets built first and by the strongest engineer.
**Serialisation point:** everything in Track C after T-C2 needs T-A4 done.
**Conflict risk:** T-C2 and T-C4 both touch the Explore/fork UI state; assign sequentially or
split by file.

---

## Slice 0 completion checklist (all must hold)

- [ ] CN-1…CN-12 pass; CN-4 and CN-12 specifically (the removal-dirtiness regressions)
- [ ] API-1…API-9 pass
- [ ] E2E 13-step journey passes headless
- [ ] Every rendered control has a resolvable ControlCard (I-9)
- [ ] Every completed Reality satisfies provenance 1–9
- [ ] No fake control exists: `grep -r "prompt.*inject\|simulate.*steer"` in UI code returns nothing
- [ ] `BENCHMARKS.md` has fan-out latency + cost with hardware named (or the row explicitly reads
      "unmeasured — CPU fixture", and Slice 0 is labelled as not-yet-production)
- [ ] Docs updated; every changed conclusion recorded in `DECISIONS.md`, none silently rewritten

**Explicitly not completion criteria:** visual polish, graph beauty, number of controls,
documentation volume.

---

## Post-Slice-0 triggers (do not start early)

| Work | Trigger |
|---|---|
| Continuous batching (T-2.9) | B-6 shows step-locking costs > 2× throughput |
| Six graph renderers | users say they cannot find a trajectory in the minimal view |
| Schedules / live steering | B-4 shows overhead < 15 % and T-B5 proves per-step firing |
| Composition | B-3 shows 2–4 specs are stable |
| Auth/billing | a second real user exists |
| API/SDK | a third party asks, twice |
