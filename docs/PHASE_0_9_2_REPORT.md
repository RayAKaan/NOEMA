# Phase 0.9.2 — Real-Runtime Shadowing: final report

Repo `noema`, branch `phase-0.85-real-model`, based on `e16deb3` (Phase 0.9.1, clean at
start). Phase 0.9.2 asked one question: **is the existing NOEMA architecture and frontend
correct against actual model execution?** Not "does it look done" — is it correct.

Short answer: the adapter was real and correct; the **engine's cache bookkeeping was not**,
and a real KV cache exposed two defects that the fake adapter structurally cannot. Both are
now fixed, with regression tests that fail if they return.

---

## 1. Runtime readiness assessment

Traced by reading and running the code, not by reading class names or docstrings.

| Component | Status | Evidence |
|---|---|---|
| `adapters/hf_hooks.py` (1017 lines) | **Genuinely implemented** | Raw PyTorch forward hooks on an HF causal LM. `is_simulated = False`. `_verify_bindings()` runs a forward pass and measures each stream's tensor shape before advertising it. `tests/real/` — 29 tests — pass on CPU in 30 s. |
| Model loading (cache-only) | **Implemented** | `local_files_only=True`; a missing weight set is an error, never a download. |
| Tokenisation / detokenisation | **Implemented** | `encode` / `decode` via the real tokenizer; `decode(encode(s)) == s` asserted on every write in the engine (I-2). |
| Intervention runtime (hooks) | **Implemented** | 5 verified streams (`resid_pre`, `resid_post`, `attn_out`, `mlp_out`, `logits`), alpha envelope ±64, per-token ranges, per-step schedules. Stage D measures the activation delta at each alpha. |
| Compiler: reuse / recompute / reject | **Implemented and exercised** | Every decision in this report came from `core/compiler/plan.py`. Rejections cost nothing (measured: 0 tokens). |
| Compiler: context gate | **Was wrong for the commonest branch** | Compared the request against the parent's *prompt* only, while the cache covers `prompt + generated`. Every legitimate continuation therefore priced as a partial recompute. **Fixed** (a new `TRUNCATION` status). |
| Engine: cache record | **Was wrong, materially** | Recorded `cache.mode = reused` whenever the compiler said reuse, while calling `prefill()` from zero. **Fixed**: the record now follows what the runtime did. |
| Engine: cache reuse on a real KV cache | **Was wrong, silently** | Handed a cache covering 19 positions to a request for 11, and decoded from position 19. Measured wrong tokens. **Fixed** with an exact crop. |
| Engine: cost record | **Was mislabelled** | A CPU wall-clock was written into `gpu_ms`. **Fixed**: `gpu_ms` is null unless the adapter is really on CUDA; CPU timing goes to `prefill_ms` / `decode_ms_per_token`. |
| Adapter selection | **Was missing** | `api/app.py` hardcoded `FakeModel()` and `/api/health` hardcoded `simulated: True`. **Added**: `NOEMA_ADAPTER=fakemodel|hf`, no wire-contract change. |
| Checkpoint persistence | **Partially implemented** | `core/checkpoint/{contract,store}.py` (580 lines) is unit-tested, but **nothing on the engine path calls it**: `Reality.checkpoint_id` is `null` on every served run, and `kv_cache` checkpoints are refused by the adapter. |
| Frontend | **Correct once the server was correct** | 13/13 checks against the live real-model stack; 24/24 existing browser tests against the fake adapter. |
| GPU path | **Prepared, not run** | `docs/PHASE_0_9_2_GPU_PROPOSAL.md`. Nothing spent; the $10 ceiling is untouched. |

**Blocking issues found: 4. All fixed. All now have regression tests.**

## 2. Exact model and adapter tested

- Model: **`gpt2`**, revision `main`, resolved to snapshot `607a30d783dfa663caf39e06633721c8d4cfcd7e`
- Weights, by content digest (a revision string is not evidence):
  - `model.safetensors` — 548,105,171 bytes — `sha256:248dfc3911869ec493c76e65bf2fcf7f615828b0254c12b473182f0f81d3a707`
  - `tokenizer.json` — 1,355,256 bytes — `sha256:8414cab924d8b9b33013f0d221c5862f365ee9be39c5c2bfae8a5a9e970478a6`
  - `vocab.json` — 1,042,301 bytes — `sha256:196139668be63f3b5d6574427317ae82f612a97c5d1cdaf36ed2256dbf636783`
- Architecture: 12 layers, hidden 768, 12 heads, vocab 50,257. `architecture_verified: false`
  — which is the adapter being honest: it verified the *bindings*, not that GPT-2 is a
  representative architecture for this runtime.
- Adapter: `HFHooksAdapter`, `is_simulated = False`, `device = "cpu"`, `dtype = float32`.
- Model identity hashes as reported to clients: `weight_hash` `sha256:15fa26d9…`,
  `tokenizer_hash` `sha256:5e4da8ba…`.
- `cache_truth()` (new): `supports_prefix_restart: true`, `supports_crop: true`,
  `accepts_prefix_on_config_change: false`, `durable: false`.

Second model attempted: `Qwen/Qwen2.5-0.5B-Instruct`. **Killed by the OOM killer during
weight load** on this 2 GB host (exit 137, four attempts). Recorded in
`experiments/results/phase092_Qwen_Qwen2.5-0.5B-Instruct_*/FAILED.md`, not retried into
success.

## 3. Hardware and runtime configuration

| | |
|---|---|
| CPU | 2 vCPU (`torch.get_num_threads()` = 2) |
| RAM | 1,982 MB total |
| GPU | **none** — `torch.cuda.is_available()` = false |
| Disk | 17 GB free |
| OS | Linux, Python 3.13.18 |
| torch | 2.15.0+cpu |
| transformers | 5.23.0 |
| numpy / psutil | 5.x / 7.2.2 |
| Peak RSS of a full A–F run | **1,044 MB** |
| Git at run time | `e16deb3` + working-tree changes (recorded as `dirty: true` in every manifest) |

Every artefact records this block itself, so no artefact can be read without knowing what
produced it.

## 4. Generation results (Stage A)

Prompt `"The capital of France is"` (5 tokens), greedy, `max_new_tokens = 10`.

- Generated token ids: `[262, 3139, 286, 262, 4141, 2066, 11, 290, 262, 3139, 286, 262]`
- Fingerprint: `sha256:4557f050…` (over the id sequence, not the text)
- Text: `" the capital of the French Republic, and the capital of the"`
- Latency: engine run 702 ms; prefill 185 ms; decode 58.4 ms/token; **`gpu_ms: null`**
- Mechanical checks: token count matches history ✓, text is exactly the decode of the ids ✓,
  `decode(encode(text))` is lossless ✓, `simulated: false` ✓, 12 step records ✓

The temperature-0 path is `torch.argmax` on raw logits, so this is deterministic on this
runtime; the fingerprint is reproducible.

## 5. Branching and cache results (Stage C)

Three runs, same prompt, same config, 8 new tokens:

| run | plan | recorded cache | tokens |
|---|---|---|---|
| live parent handle | reuse | **reused**, from token 5 (cropped) | `[262, 3139, 286, 262, 4141, 2066, 11, 290]` |
| parent re-read from the store | reuse | **recomputed**, from 0 | identical |
| from scratch (control) | recompute | none | identical |

- Contract A holds: reuse does not change the output (all three identical).
- Latency: 435 ms (reused) vs 503 ms (rebuilt) vs 510 ms (scratch). On this CPU the saving
  is ~75 ms and is **not separable from noise** — see §10.
- **The defect this exposed.** Before the fix, the live-parent branch produced
  `[262, 4141, 2066, 318, 262, 3139, 286, 262]` — different from scratch at index 1. The
  cause: `HFCheckpoint` covers `prompt + generated` (11 + 8 = 19 positions) and was handed
  to a request whose prompt was 11 tokens, so decoding restarted at position 19 while the
  loop accounted for 11. The fake adapter cannot show this because `FakeCache` state is a
  pure function of (token, position); only a stateful cache can. That is why the regression
  test uses a `FakeCache` subclass that carries a real coverage length.

## 6. Intervention results (Stage D)

One prompt, one layer (L6), `resid_pre`, `generated` scope, greedy, n = 1 per condition.
The direction vector is a **declared placeholder** — this measures mechanism, not semantics.

| alpha | output differs from baseline | baseline positions retained | unique tokens | hook received | max abs activation delta |
|---|---|---|---|---|---|
| baseline | — | — | 7 | — | — |
| +0.5 | no | 1.00 | 7 | yes | 0.060 |
| +4.0 | **yes** | 0.60 | 7 | yes | 0.482 |
| **−64** (lower bound) | **yes** | 0.33 | 5 | yes | 7.705 |
| **+64** (upper bound) | **yes** | 0.33 | 5 | yes | 7.705 |

- The requested alpha appears in `resolved_masks[].alpha_raw` in every run, matching exactly.
- The activation delta scales with |alpha| and is measurable at the bound — that is the
  mechanism working, nothing more.
- No run faulted, produced an empty output, or hit the guardrail.
- At the boundary the outputs for −64 and +64 differ from the baseline and from each other,
  with 5 unique tokens over 10 — some degradation of fluency is visible, but **n = 1 with
  greedy decoding cannot distinguish "the intervention is too strong" from "this prompt is
  odd"**. Recorded, not concluded.
- **An unsupported request is refused by the compiler before execution**: layer 61 (outside
  `supported_layers`) → `plan: reject`, reason `unsupported_layer`, disclosure *"This change
  cannot be applied here (unsupported_layer)."*, **0 tokens generated**, 0.5 ms.

## 7. Checkpoint persistence results (Stage E)

The honest answer is **no durable checkpoint exists on the served path**.

| kind | result |
|---|---|
| `metadata_only` | 0 bytes, by design |
| `hidden` | 171 bytes — a serialised hidden-state tensor; restore has never been demonstrated |
| `kv_cache` | **refused**: `CapabilityUnsupported: durable kv_cache checkpoints are not verified on this runtime` |

- The live handle is real and correct: `HFCheckpoint`, `position 11`, `past_key_values`
  present, `config_hash` matches the Reality, `context_digest` present, **`durable: false`**.
- `Reality.cache_handle` is **not serialised** — after a store round-trip the reloaded
  Reality has no handle, which is exactly why §5's rebuild happens and why the record now
  says `recomputed`.
- `Reality.checkpoint_id` is **`null` after a round-trip** and null on every served run:
  `core/checkpoint/store.py` is unit-tested but the engine never calls it.
- **No simulated checkpoint is labelled real anywhere.** `checkpoint_kinds` advertises only
  `["hidden", "metadata_only"]`, and the `kv_cache` refusal is the evidence that the gap is
  declared rather than papered over.

## 8. Frontend validation results (Stage 3)

The shipping frontend, unmodified, served against the real-adapter backend on a fresh store.
**13/13 checks passed, 0 page errors, 0 console errors.**

- The header badge reads **REAL MODEL · HF_HOOKS**, from `/api/health` → `simulated: false`.
  The word "simulated" does not appear anywhere on the page. With the fake adapter the same
  build shows the simulated badge — so the distinction is driven by the server, not a build
  flag.
- **12 layer buttons**, matching `supported_layers` from `/api/capabilities`; alpha dial
  clamped to the measured ±64 envelope. The UI offers nothing the backend did not advertise.
- A real card rendered with server values: token count 12 = the node's `gen_tokens`; cache
  mode `none` = the node's `cache_mode`; `TOKENS 12`, `CONFIG 2171c988`, `FINGERPRINT
  f6c0ffa1`, all read from the Reality document.
- Plan banner: `RECOMPUTE FROM 17 · 0 TOK · DIGEST 2891ACF7 … context_extended`. The
  `0 tokens to rebuild` line is the *estimator* (`est()`) reporting the plan's own
  arithmetic; the actual rebuild is recorded as `CACHE recomputed@0` on the card. Both are
  server values, but they describe different things and the discrepancy is noted in §10.
- A branch from the card produced a second node with `relation: fork`, `parent_ids: [root]`,
  `turn_index: 1`, `cache_mode: recomputed`, and a correct edge. Real GPT-2 text, real
  ancestry.
- **No UI affordance needed changing.** The one thing the UI did badly was a pre-existing
  static-server font bug (404s on `/fonts/*.woff2` because the earlier process had a stale
  allow-list); the fix was restarting the server, not touching the frontend.

## 9. Reproducible experiment artefacts

```
experiments/
  run_phase092.py            runner: writes manifest before load, rewrites per stage
  phase092_stages.py         stages A–F, driving core.engine.Engine (the shipping path)
  real_runtime_harness.py    environment capture, weight digests, Reality serialisation
  stage3_frontend.py         Playwright driver for the live real-model stack
  results/
    phase092_gpt2_<ts>/      A_generation, B_identity, C_branching, D_interventions,
                             E_checkpoints, F_comparison, manifest.json, README.md
    phase092_Qwen..._<ts>/   FAILED.md — the OOM kill, recorded
    stage3_<ts>/             stage3_frontend.json + 3 screenshots
```

Every JSON records model id, resolved snapshot, weight digests, hardware, library versions,
git HEAD and dirty flag, prompt, decoding parameters and `max_new_tokens`. The `README.md`
inside each run directory is **generated from the JSON**, so it cannot drift from the
evidence.

Reproduce exactly:

```bash
python3 -m experiments.run_phase092 --model gpt2 --max-new-tokens 10
NOEMA_ADAPTER=hf python3 -m uvicorn api.app:app --port 8001 &
python3 -m web.static_server --port 8000 --api http://127.0.0.1:8001 &
python3 experiments/stage3_frontend.py
```

## 10. Known limitations

1. **n = 1 per condition.** One prompt, greedy decoding. Every intervention statement above
   is about mechanism. A token change is not an improvement and no artefact says it is.
2. **One model, one architecture.** GPT-2 only. `architecture_verified: false`; the Qwen
   attempt died on memory. Nothing here generalises to another architecture without rerunning.
3. **CPU latency is not evidence of a speed-up.** 435 vs 510 ms on a shared 2 vCPU host is
   inside the noise. The reuse path is proven *correct*, not proven *faster*; §1 of the GPU
   proposal says what would measure that.
4. **Placeholder steering direction.** `vec:phase092:placeholder` is a fixed reference, not a
   fitted probe. It cannot produce a semantically meaningful effect, and none is claimed.
5. **No durable checkpoint path is wired.** `checkpoint_id` is always null on served runs;
   `kv_cache` restore is unproven and refused. Stage E reports this rather than hiding it.
6. **`estimated_cost_ms` / `tokens_to_rebuild` can disagree with what ran**, as visible in
   §8: the estimator uses a per-token constant and does not know the engine will crop to the
   requested prompt instead of rebuilding the full slice. Both are server values; they
   answer different questions. Not fixed, because fixing it means choosing which number the
   UI should lead with — a product decision, not a correctness one.
7. **The `plan.reuse` + `cache.recomputed` combination is legitimate but visually subtle.**
   When the parent was reloaded from the store no live handle exists, so the compiler's
   reuse price stands while the runtime rebuilds. Both are now recorded truthfully and the
   `cache.reuse_declined` event names the reason, but the UI shows the plan banner and the
   card's cache line separately, and a reader must reconcile them.
8. **A hard kill can still truncate an artefact set** mid-stage; the last successfully
   written `manifest.json` is the record of how far the run got.
9. **Concurrency was not exercised.** One request per process call, by design (`batch_isolated`).
   Nothing here tests two concurrent requests against the hook runtime.

## 11. Recommended Phase 1.0 scope

Ordered by what the evidence says is actually missing.

1. **Wire the durable checkpoint path, or delete the claim.** `core/checkpoint/` is 580 tested
   lines that the engine never calls. Either connect `CheckpointStore` to `Engine.run` so a
   reloaded parent can genuinely reuse, or remove `checkpoint_id` from the wire contract.
   Leaving it as a permanently-null field is the one place the schema and the runtime disagree
   about what exists.
2. **Give the compiler a coverage-aware view.** The fix in this phase (crop when the request
   is a prefix of the cache) lives in the engine because `ParentState` does not carry the
   parent's *generated* tokens. Moving it into `ParentState`/`plan()` would let the estimator
   report `tokens_to_rebuild` honestly (limitation 6) and keep engine and compiler in one
   story.
3. **Flash-attention or `attn_out` semantics on a second architecture.** The `attn_stream_semantics`
   field already admits it reports post-softmax weights, not pre-softmax scores. That is the
   most likely place for a future silent error.
4. **Run the GPU experiment** (`docs/PHASE_0_9_2_GPU_PROPOSAL.md`, $0.90 expected, $1.04 hard
   stop) if a second architecture and a measurable reuse win are wanted next. It is not
   required for correctness and the harness does not change.
5. **Defer**: WebSocket streaming, auth, multi-tenancy, fan-out. Nothing in this phase showed
   a need, and every one of them would enlarge the surface the invariants have to cover.

---

## Verification on the working tree

| check | result |
|---|---|
| `pytest tests/ --ignore=tests/browser` | **261 passed** (was 251; +10 cache-truth tests) |
| `pytest tests/browser` | **24 passed** |
| `pytest tests/real` (gpt2, CPU) | **29 passed** |
| `npx tsc --noEmit` (in `web/`) | **0 errors** |
| `experiments.run_phase092 --model gpt2` | **6/6 stages, 0 failures, 11.5 s** |
| `experiments/stage3_frontend.py` | **13/13 checks, 0 page errors** |

## What changed, and why each change was necessary

| file | change | why it was not optional |
|---|---|---|
| `api/app.py` | `build_adapter()` selecting `fakemodel`/`hf`; `/api/health` reports the real adapter | Without it no real-model request could be served at all. The hardcoded `simulated: True` would have mislabelled every real run. |
| `core/engine.py` | cache mode follows the runtime; crop to the requested prompt; `cache_truth()` gate; `gpu_ms` only on CUDA | Three separate false statements in the product's own evidence. |
| `core/compiler/context.py` | new `TRUNCATION` status for a request that is a prefix of the cache | Without it the compiler priced the commonest UI branch as a partial recompute. |
| `core/compiler/plan.py` | a truncation forces no context recompute | Follows from the status; otherwise the crop is never reached. |
| `adapters/hf_hooks.py` | `cache_truth()`, `HFCheckpoint.truncate()` | The engine needs to know what the adapter can do before it records a reuse, and needs an exact crop to make the reuse safe. |
| `adapters/fakemodel.py` | `cache_truth()`, `FakeCache.truncate()` | Same contract for both adapters; a third-party adapter that omits it degrades to `recomputed`. |
| `tests/integration/test_cache_truth.py` | 10 new tests | The two defects were invisible to every existing test. |
| `experiments/*` | harness, stages A–F, Stage 3 driver | The phase's definition of done requires reproducible infrastructure. |
