# PHASE 0.75 STATUS — CPU Foundation

**Status date:** 2026-11-18
**Suite:** `python3 -m pytest tests/ -q` → **157 passed, exit 0** · audit `verify_implementation.py`: **28/28 PASS**
**GPU:** not used. Not rented. Nothing in this document is a GPU measurement.

Legend — **Implemented** (code exists, no test) · **Tested-passing** (acceptance criteria
pass) · **Partial** (implemented, acceptance incomplete) · **Blocked** · **Not started**

---

## 1. Track status

| Track | Status | Evidence |
|---|---|---|
| **A — Core specs & schemas** | **Tested-passing** | `core/schema/intervention.py`, 34 tests |
| **B — Reality Engine** | **Tested-passing** | `core/reality/{model,invariants,graph}.py`, `store/reality_store.py`, 27 tests |
| **C — Intervention Compiler** | **Tested-passing** | `core/compiler/plan.py`, 38 unit + 8 property tests |
| **D — Fake adapter** | **Tested-passing** | `adapters/fakemodel.py`, 23 tests |
| **E — Repetition guardrail** | **Tested-passing** | `core/guards/repetition.py`, 3 direct + 3 integration tests |
| **F — API & frontend foundation** | **Partial** | `api/app.py` (27 contract tests), `web/index.html` (built and served, **not** covered by an automated browser test) |

Track F is marked Partial for one specific reason, not a general caveat: the web client was
verified by driving the HTTP API through its proxy and by parsing its JavaScript, but there is
no headless-browser test asserting rendered DOM. That is the remaining gap.

---

## 2. Acceptance criteria

### Track A — schemas
| Criterion | Status | Where |
|---|---|---|
| Versioned intervention spec | ✅ | `SPEC_VERSION = "2.0"`, `spec_version: Literal["2.0"]` |
| **Mandatory `target.stream`** | ✅ | missing stream raises; `test_missing_stream_is_rejected` |
| Runtime capability declarations | ✅ | `Capabilities`, `GET /api/capabilities` |
| Validation/rejection of unsupported controls | ✅ | compiler `REJECT` + 422 with reason |
| Deterministic round-trip | ✅ | `test_spec_round_trips_through_json_exactly` |
| Version-compatibility tests | ✅ | pinned literal; `test_schema_version_is_pinned_and_enforced` |
| Typed errors with stable codes | ✅ | `core/errors.py` |

### Track B — Reality Engine
| Criterion | Status |
|---|---|
| Identity + metadata, ancestry, generation state, checkpoint metadata, intervention config, model/runtime provenance, token history, execution status, retention | ✅ |
| All invariants I-1 … I-10 executable | ✅ |
| Invalid transitions rejected | ✅ |
| Failed / interrupted generations represented | ✅ |
| Persistence + reconstruction | ✅ (exact round-trip; invariants re-checked after reload) |
| Checkpoint expiry & compatibility gates | ✅ in the compiler; ⚠️ **no checkpoint artefact store** (metadata only) |

### Track C — Compiler
| Criterion | Status | Note |
|---|---|---|
| Reuse / recompute-from-k / full recompute / reject | ✅ | four outcomes, all reachable |
| Accounts for additions | ✅ | `intervention_added` |
| Accounts for **removals** | ✅ | `intervention_removed`; exp2 Contract B class |
| Strength, schedule, target stream, layer/position | ✅ | all in the position-wise comparison |
| Model + tokenizer compatibility | ✅ | `model_changed`, `tokenizer_changed` |
| Runtime + checkpoint provenance | ✅ | `checkpoint_incompatible`, `checkpoint_expired` |
| Context (prompt prefix) | ⚠️ **Partial** | `prompt_ids_digest` is recorded and compared by the engine, but a *changed prompt with a reused parent* is not yet a compiler gate — see RISKS R-04 |
| Never silent invalid reuse | ✅ | fuzzed: 250 examples against an independent oracle |
| Explains decisions | ✅ | disclosure sentences emitted by the compiler, not the UI |
| Deterministic | ✅ | digest equality across runs and across a store round-trip |
| Property + contract tests | ✅ | 8 properties, 35 contracts |

### Track D — Fake adapter
| Criterion | Status |
|---|---|
| Baseline + token-by-token generation | ✅ |
| Checkpoints / branching / cache-state simulation | ✅ (cache handles; durable checkpoints **not started**) |
| **Simulated cache invalidation failures reproducing Contract B** | ✅ `cache_mode_decayed`, `contract_violation` |
| Intervention simulation | ✅ residual addition; logit bias |
| Determinism | ✅ greedy and seeded-sampled |
| Never cite fake results as real-model performance | ✅ `simulated` flag on every payload; `gpu_ms` null |

### Track E — Guardrail
| Criterion | Status |
|---|---|
| Token-id inspection | ✅ |
| Specified collapse condition (≥ 0.40, exp5c) | ✅ default constant, not a magic number |
| Structured warning | ✅ `GuardResult.as_dict()`, `scope: repetition_only` |
| Cancellation / rejection hook | ✅ `pause` / `abort` / `reject`; engine pauses the Reality |
| Recorded in provenance | ✅ `guardrail.records` in the Reality document |
| Never described as quality/correctness | ✅ class, docstring, wire field and UI copy all say repetition only |

### Track F — API & frontend
| Criterion | Status |
|---|---|
| Chat, streaming token callback, Explore, sibling display, Compare, Fork, future-only continuation, Reality history | ✅ API side |
| Wired to real Reality data even when the model is simulated | ✅ every view reads stored Realities |
| UI never implies a validated production control | ✅ controls render from `/api/capabilities`; simulated badge on all output |
| WebSocket transport | ❌ **Not started** — REST only; the WS frame set in `API_AND_WEBSOCKET_SPEC.md` is unimplemented |
| Automated browser/DOM test | ❌ **Not started** — the gap that makes Track F "Partial" |

---

## 3. Gate status (brief §Gates)

| Gate | Status |
|---|---|
| CN-1 — cross-adapter equivalence | ❌ **Blocked** — needs a real adapter and GPU |
| CN-2 — unchanged config reuses | ✅ |
| CN-3 — retroactive invalidation | ✅ |
| CN-4 — removal dirtiness | ✅ |
| CN-5 — minimal recompute index | ✅ |
| CN-6 — stream sensitivity | ✅ |
| CN-7 — schedule dirtiness | ✅ |
| CN-8 — checkpoint/runtime gates | ✅ |
| CN-9 — fan-out isolation | ❌ **Blocked** — GPU (B-11 first) |
| CN-10 — determinism under batching | ❌ **Blocked** — GPU |
| CN-11 — precision change | ✅ (compiler level) |
| CN-12 — rejection completeness | ✅ |
| API-1 … API-9 | ✅ 27 contract tests |
| Reality invariants | ✅ |
| Ancestry + serialisation | ✅ |
| Frontend integration | ⚠️ manual/live-verified only |

---

## 4. What is deliberately not done

* **No GPU work.** Not started, per instruction. The order when authorised is
  **B-11 → B-1 → B-2 → B-6**; B-11 (per-request isolation) is a prerequisite, not a
  formality.
* **No durable checkpoint artefact store.** `CheckpointMeta` exists and is tested for
  expiry/compatibility; the tensor store behind it does not. Cache handles live in process
  memory only.
* **No WebSocket transport.** REST covers the same operations; the WS contract is unbuilt.
* **No real model adapter.** `hf_hooks` (the oracle) and `nnsight` adapters are not written.
* **No multi-tenant isolation, no auth, no rate limits, no cost accounting.** Out of scope.
* **No intervention catalogue expansion**, per instruction.

---

## 5. Risk register delta

| id | risk | severity |
|---|---|---|
| R-01 | Reuse correctness proven only against the stub; real KV may differ in ways the stub cannot express | **high** — gates the compiler freeze |
| R-02 | No durable checkpoint store: a restart loses all reuse ability | medium |
| R-03 | No browser-automated frontend test; UI regressions would pass CI | medium |
| R-04 | Changed prompt with a reused parent is not yet a compiler gate | medium |
| R-05 | `per_sequence_interventions` / `batch_isolated` are declared by the stub but unverified on any real runtime | **high** for any batched claim |
| R-06 | Guardrail is repetition-only; a control can invert while staying fluent (exp9) | known limitation, surfaced in UI |

---

## 6. Verdict

Phase 0.75's CPU foundation is **built and tested**, with two named exceptions (WS transport,
browser-automated UI tests) and one partial criterion (prompt-context gating). The central
claim — *the system never reuses a cache it cannot justify* — is machine-checked against an
independent oracle over 250 fuzzed configurations, and the failure mode that motivated the
phase (exp2 Contract B) is reproduced and caught in the end-to-end suite.

That claim holds **for the stub adapter**. It is not yet a claim about real transformers.
