# PHASE 0.85 — Real Model Integration & Execution Verification

**Branch:** `phase-0.85-real-model` · **Baseline:** `091ccb2` (Phase 0.75, 157 tests)
**Head:** `ebb48a3` · **Date:** 2026-11-18 · **CPU only. No GPU was rented. Nothing was spent.**

Test suite: **254 tests** (was 157) · `verify_implementation.py`: **35/35 PASS**

---

## 1. Headline

The foundation was preserved and extended, not replaced. Real GPT-2 small and Qwen2.5-0.5B now
run through a reference adapter, and **the things that were claimed to work on paper have now
been made to work by execution — which is how eight defects surfaced, four of them serious.**

Three findings matter more than the feature list:

1. **Interventions leaked across concurrent requests.** A baseline request emitted another
   request's steered output, reproducibly. The output was plausible and its provenance
   honestly said "no intervention" — a wrong answer with a trustworthy receipt. Fixed with
   thread-scoped hooks plus a per-instance forward lock; isolation now passes 8/8 experiments.
2. **The browser's primary action was broken.** `Generate` returned 422 on every click,
   because `/api/capabilities` withheld two fields the client needs. All 157 pre-existing tests
   drove the API directly and built their own requests, so none of them could see it. Found by
   the first headless-browser test.
3. **Cache correctness is sound at float32 and near the noise floor at bfloat16**, and the
   one divergence measured in bf16 happened at a top-2 margin of *exactly* 0.0 — a decision
   the precision cannot represent, not a bug in the reuse logic.

## 2. What is implemented, tested, and true

| Area | Status | Evidence |
|---|---|---|
| `hf_hooks` adapter (GPT-2 small) | **Tested and passing** | 24 real tests |
| `hf_hooks` adapter (Qwen2.5-0.5B, bf16) | **Tested and passing** | B-2 run |
| Token-by-token generation, deterministic greedy | **Tested and passing** | reproducibility tests |
| Seed-reproducible sampling | **Tested and passing** | `test_seeded_sampling_reproducible` |
| Residual activation access, 5 streams (GPT-2) / 4 (Qwen) | **Tested and passing** | measured at load |
| Intervention execution against real tensors | **Tested and passing** | α·d exact to 0.0000 / 4e-05 |
| Per-request isolation | **Tested and passing** | B-11, 8/8, 0 leaked hooks |
| Checkpoint creation, forward-only branching | **Tested and passing** | B-11 exp 6 |
| Cache correctness, single sequence | **Tested and passing** | B-2, 0/30 divergences fp32 |
| Cross-dtype restore refusal | **Tested and passing** | both models |
| Headless-browser UI coverage | **Tested and passing** | 12 Playwright tests |
| Prompt-context gate (R-04) | **Tested and passing** | 26 unit tests, 6 audit checks |
| Checkpoint contract + store | **Tested and passing** | 30 tests |
| Durable GPU checkpoint (KV) | **Not started** — and not claimed | `checkpoint_kinds` excludes it |
| Batched / continuous-batched cache | **Blocked** — no batched execution exists | documented in `B2` §7 |
| B-6 fan-out economics | **Not started** — requires GPU approval | no claim made |
| WebSocket transport | **Not started** — not required for correctness | see §6 |
| GPU throughput / VRAM / cost | **Not started** — approval requested | `PHASE_0_85_GPU_PLAN.md` |

## 3. Defects found by executing (not by reading)

Full detail in `IMPLEMENTATION_LOG.md` §3b (D-15 … D-23).

| # | Defect | Why it mattered |
|---|---|---|
| D-15 | Hooks used local tensor indices | Interventions silently never fired during cached decode |
| D-16 | Capture hook registered before intervention hook | Measured Δ of 0.0 while the model *was* steered |
| D-17 | `logits_for_prompt` one position past the end | Scoped specs never intersected the forward pass |
| D-18 | Cache length double-counted | 20 reported for 13 positions |
| D-19 | B-11 counted the library's own hooks | A leak gate that fires on every run gets ignored |
| D-20 | `prefill` discarded `reuse`/`from_position` | Contract-B guards were unreachable; silent full recompute |
| D-21 | Checkpoint clone produced an **empty** cache | Forking would have silently lost all prompt context |
| D-22 | **Concurrent requests contaminated each other** | A baseline request emitted the intervention's output |
| D-23 | **Generate button 422 for every click** | The product's primary action did not work |

## 4. Isolation (B-11) — the gate that had to pass first

`experiments/lab/b11_isolation.py` → `experiments/results/b11_isolation.json`, exit 0.

| Experiment | Result |
|---|---|
| 1. Sequential, different strengths | stable, 0 hooks after |
| 2. Different target layers | no backward contamination (L6→L2 = 0.0); forward propagation expected (L2→L6 = 2.47) |
| 3. **Concurrent §2 threads** | 5 requests × 2 rounds, **0 mismatches**, 0 hooks after |
| 4. Cancellation midway | cancelled, 0 leaked hooks, next request unaffected |
| 5. Failure during execution | raised, 0 leaked hooks, recovered |
| 6. Cache aliasing via `clone()` | independent caches, shared cache untouched |
| 7. Repeated after removal | bit-identical to the original baseline |
| 8. Cross-config cache reuse | refused on different strength **and** different prefix; allowed on identical |

**The execution boundary is now one in-flight forward per model instance**
(`HFHooksAdapter.MAX_IN_FLIGHT = 1`), enforced by a per-instance lock, not merely documented.
The honest cost: concurrency is serialised per model instance. That is why fan-out economics
remain an open question rather than an assumption.

## 5. Intervention validation — four claims kept separate

| Claim | Verdict | Evidence |
|---|---|---|
| **Mechanical execution** | **Yes** | at α=4, L6, `resid_pre`: per-position ‖Δ‖ = α exactly, max\|Δ − α·d\| = 0.0000 over all prompt positions (4.07e-05 in fp32 float ops; 0.176 in bf16) |
| **Measurable output change** | **Yes** | logit and distribution shift, dose–response monotone in α |
| **Desired behavioural effect** | **Not tested** | no behavioural hypothesis was specified or measured |
| **Quality improvement** | **Not claimed** | nothing supports it |

Two boundaries recorded in the test file, because they are easy to overclaim:

* The **null control** (equal-norm random direction) *also* moves the logits. A logit shift
  alone is therefore **not** evidence of a targeted effect.
* Lower layers are bit-identical (Δ == 0.0 exactly) when a later layer is steered, while
  downstream layers move — the direction of propagation is forward only.

`scope="generated"` legitimately does not move the first generated token: those logits are
produced at a *prompt* position. This is documented semantics, not a defect.

## 6. Release gates (§9)

| Gate | Status |
|---|---|
| R-04 fixed | **Pass** |
| Browser tests pass | **Pass** — 12 tests, mutation-checked |
| Real HF generation works | **Pass** — GPT-2 and Qwen2.5 |
| Intervention execution verified against actual tensors | **Pass** |
| Per-request isolation established | **Pass** — CPU. GPU re-run pending (G-5) |
| Contracts A and B on required configs | **Partial** — single sequence passes; batched configs blocked |
| Truthful capability reporting | **Pass** — `family` was hardcoded and is now measured; `checkpoint_kinds` excludes unproven KV durability |
| Provenance reflects real execution | **Pass** |
| No CPU regressions | **Pass** — 254 tests, 35/35 audit |
| Remaining unsupported functionality documented | **Pass** |

**WebSocket transport: not implemented, and deliberately not.** The brief made it conditional
("if needed for real streaming/control lifecycle"). Generation is currently a single
request/response; the browser shows a busy state and then the completed branch. Nothing in the
product requires token-level streaming yet, and adding a transport before the runtime emits
token events would create a second untested path. REST is preserved and fully covered. Live
steering controls remain absent, as instructed, because the runtime supports interventions only
per request, not mid-generation.

## 7. Answer to the question asked: is NOEMA ready for the complete Slice 0?

**Not yet — and the remaining gap is now small, specific, and known.**

*Chat*, *Explore*, *sibling comparison*, *fork from a checkpoint*, *continue*, and *provenance
inspection* all work end-to-end in a real browser against real execution, with the simulated/real
distinction visible. What is missing is not architecture:

1. **GPU-verified numbers** (B-1, B-2 batched, B-6) — needs the §7 approval; ~$2.40, ~2 hours.
2. **Batched cache correctness**, which requires batched execution to exist at all.
3. **Fan-out economics** — may be a later commercial gate, but must not be claimed verified
   until measured. If the GPU result says fan-out is *not* cheaper, that changes the product
   shape for Explore and should be learned before Slice 0 is called complete.
4. **Durable GPU checkpoints** remain unproven and unclaimed. Branching is in-process only.

Nothing on that list requires redesigning what exists.

## 8. Artefacts

| Path | Contents |
|---|---|
| `adapters/hf_hooks.py` | Reference adapter; thread-scoped hooks, forward lock, measured capabilities |
| `tests/real/test_hf_hooks_interventions.py` | 24 tests: mechanical claims, dose–response, null control |
| `tests/real/test_hf_hooks_isolation.py` | 5 regression tests for the contamination defect |
| `tests/browser/test_ui_browser.py` | 12 Playwright tests over the rendered UI |
| `experiments/lab/b11_isolation.py` | 8 isolation experiments, exit 0 = no leaked hooks |
| `experiments/lab/b2_cache_correctness.py` | Cache vs recompute, flip rate, dtype bounds |
| `experiments/results/b11_isolation.json` | Raw isolation results |
| `experiments/results/b2_cache_correctness.json` | Raw cache results |
| `docs/PHASE_0_85_B2_CACHE_CORRECTNESS.md` | Cache correctness analysis and the cache-rule decision |
| `docs/PHASE_0_85_GPU_PLAN.md` | GPU spec, exit criteria, cost, **approval request** |
| `IMPLEMENTATION_LOG.md` §3b | D-15 … D-23 |

## 9. Corrections to earlier claims

* Phase 0.75's audit passed a "no torch dependency" check only because `adapters/hf_hooks.py`
  did not exist yet. The check now scans `core/`, `api/`, `web/` and the fake adapter, and
  separately asserts that `core/` never imports the real-model adapter (35/35).
* The cached-recompute agreement previously quoted as "4.58e-05" was measured on one prompt in
  float32. It is now a per-step figure over several prompts, and the *token-level* consequence
  is reported separately — because a logit delta is not the product-relevant quantity.
