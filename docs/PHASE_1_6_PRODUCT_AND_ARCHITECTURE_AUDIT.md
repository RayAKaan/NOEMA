# Phase 1.6 — Complete Product and Architecture Audit

**Audit date:** 2026-11-18
**Repository:** `/home/user/noema`
**Branch:** `phase-0.85-real-model`
**Commit at audit start:** `c67143c` — *feat(host): qualify a machine before any checkpoint is downloaded*
**Working tree at audit start:** clean (`git status --short` empty)
**Auditor's constraint set:** no feature implementation, no weight download, no LAYA execution,
deterministic v3 active and LAYA disabled, Phase 1.2 guarantees untouched, no test weakened.

This document is an *evidence inventory*, not a status narrative. Every claim below is either

* **[M]** measured in this audit (command output, live HTTP exchange, headless-browser measurement), or
* **[C]** read from the code at the cited file and line, or
* **[A]** an assumption, explicitly labelled.

Nothing in this report reuses a number from a previous phase report without saying so. Where a
prior number is quoted it is marked **[prior]** and is not evidence for anything.

---

## 1. Executive summary

NOEMA is in better structural health than its own reporting suggests, and in worse product
health than its test count suggests. The two facts are compatible and both matter.

**What is genuinely solid.** The three-way separation the project claims — a *compiler* that
prices a plan, an *engine* that executes it, and a *Reality* document that records what
happened — exists in code, is enforced by machine-checked invariants (I-1…I-10), and is
observable from outside through a runtime-transparency document that distinguishes planned from
observed, and missing from zero. A live run today confirms it end to end: a continuation was
planned as `reuse` from token 27 of 45, executed by restoring a durable checkpoint written by a
previous process, and reported as `reused` with `agreement` between plan and observation. The
frontend is a real React/TypeScript application with one reducer, capability-driven controls, six
graph idioms that share one data model, and a design system whose text colours were measured
rather than chosen. 659 backend tests and 33 headless-browser tests pass on this host today.

**What is not solid.** The product's central promise — *inference-time control of a language
model, presented honestly* — has never been demonstrated on a trained model in this
environment. The entire real-model adapter (`adapters/hf_hooks.py`, 645 statements) is at **0 %
line coverage**; its 60 tests are all in `tests/real` and cannot collect because `torch` is
absent. The steering control the UI offers is mechanically real (a direction is added to a
residual stream at a chosen layer and token range) but semantically empty: the direction is a
pseudo-random unit vector derived from a hash of the string `vec:ui:L1:resid_pre`
(`adapters/hf_hooks.py:647–670`). Rotating α therefore changes output *reproducibly* and
*without any intended meaning*. The code says so in a docstring; the interface does not.

**The five findings that matter most** (full list in §11):

| # | Finding | Severity |
|---|---|---|
| F1 | Chat and Explore render `(text not loaded)` for every Reality except the selected one — the primary conversational surface cannot display the conversation | High |
| F2 | The steering direction has no semantics; α is presented as "strength" without saying that the direction is arbitrary | High |
| F3 | No streaming, no cancel, no progress: one blocking POST per generation | High |
| F4 | Forking is permanently disabled for any Reality whose prompt text was not recorded by *this browser session* — and that record is never persisted | High |
| F5 | Cache reuse on divergence does not exist: both adapters declare `accepts_prefix_on_config_change=False`, so any prompt or config change rebuilds from token 0 | Medium |

**Readiness rating: 6.5 / 10** — justification in §14.4.

---

## 2. Method and what was actually executed

| Check | Command | Result | Marker |
|---|---|---|---|
| Repo identity | `git log --oneline -1`, `git status --short` | `c67143c`, clean | M |
| Backend suite | `pytest --ignore=tests/real --ignore=tests/browser -o addopts=""` | **659 passed, 1 skipped**, 20.24 s | M |
| Per-directory suites | `pytest tests/<dir>` × 7 | unit 198 · api 27 · decision 321 · integration 96 · property 17 · architecture 0 pass / 1 skip · browser 33 passed | M |
| Browser suite | `pytest tests/browser` (after `playwright install chromium` + `install-deps`) | **33 passed**, 68.86 s | M |
| Real-model suite | `pytest tests/real` | 1 collection **error** (no `torch`); 60 test functions authored | M |
| Coverage | `pytest --cov=core --cov=api --cov=store --cov=adapters` | **79 %** (4 681 stmts, 997 missed); `hf_hooks.py` **0 %** of 645 | M |
| TypeScript | `npx tsc --noEmit` | exit 0, no diagnostics | M |
| Production build | `npx vite build --config vite.single.config.ts` | 48 modules → `noema.js` 232.99 kB (72.22 kB gzip), `noema.css` 30.84 kB (6.60 kB gzip), 904 ms | M |
| Python lint | `ruff check .` (ruff 0.17.6) | **653** findings repo-wide; 218 in shipped code (`core` 176, `adapters` 25, `api` 12, `web` 5, `store` 0) | M |
| Python types | `mypy` (pyproject: strict, `files = [core, adapters]`) | **45 errors in 7 files**, 43 files checked | M |
| Phase-0.75 audit script | `python verify_implementation.py` | **33/35 PASS**, 2 FAIL — both stale expectations (§12.4) | M |
| LAYA preflight | `experiments/laya/verify_preflight.py` | `READY: 21 checks, 0 failed, 1 warnings, 0 skipped` | M |
| Result manifests | `experiments/laya/manifest.py --verify` | `ok: 6 result files match the manifest` | M |
| Live API | uvicorn on :8001, `fakemodel` adapter, `NOEMA_STORE_DIR=/tmp/noema-ui` | 14 routes exercised; 6-node graph built; restart with same store recovered all nodes | M |
| Live UI | static server :8000 + headless Chromium 159 (Playwright) | 13 screenshots captured to `docs/screenshots/phase16/`; layout/geometry measured in-page | M |
| CI | `ls .github/workflows` | **absent** — no CI configuration of any kind | M |

Not executed, and why: `tests/real` (no torch, no weights — forbidden this phase), LAYA
inference (no host, per Phase 1.5), any multi-user or load test (no harness), and visual
regression diffing (no baseline capture in the repo).

---

## 3. Repository and architecture map

~**20 600 LOC** of tracked Python/TypeScript/CSS under `api adapters core store web`.

```
api/          2 files   591 LOC   HTTP surface — 14 routes, app factory
adapters/     3 files  1 922 LOC  fakemodel (518) + hf_hooks (1 404) + __init__
core/        40 files  9 252 LOC  compiler, engine, Reality model/graph/invariants,
                                  continuation, checkpoints, runtime transparency,
                                  guardrails, decision subsystem (14 files)
store/        1 file     318 LOC  SQLite index + JSON documents + event log
web/       ~30 files  ~5 000 LOC  React 18 + TS 5.9 client, static server, design tokens
experiments/ 48 files 12 143 LOC  frozen experiment + LAYA harness (not shipped)
tests/        8 dirs            659 executable + 33 browser + 60 real-model (blocked)
services/laya/                   pinned environment, start/health scripts (not run)
docs/         49 files           34 ADRs + 15 phase reports + specs
```

### 3.1 Component table

| Component | Files | Responsibility | Status | Limitation | Tests | Concern |
|---|---|---|---|---|---|---|
| HTTP API | `api/app.py` (591) | 14 routes, adapter selection, digest-confirmed writes, CORS | Working | No auth, no CORS allow-list, no streaming | 27 api + 33 browser | Single 591-line module; any client can read any Reality |
| Compiler | `core/compiler/plan.py` (717), `context.py` (256) | Prices reuse/recompute/reject; emits digest + human disclosure; capability gate | Working, 98 % cov | Cannot reuse across divergence (§11 F5) | property 17 + integration | `from_token` semantics differ from the phase-0.75 script (§12.4) |
| Engine | `core/engine.py` (745) | Executes a confirmed plan against one adapter; writes one Reality | Working, 97 % cov | Blocking, single-pass, no cancellation | 96 integration | 745-line `run()` is the hottest file in the repo |
| Adapter — stub | `adapters/fakemodel.py` (518) | Deterministic byte-token model with a real KV-cache analogue | Working, 89 % cov | Token-exactness of reuse deliberately unprovable (caveat in `verify_reuse`) | heavy | Its outputs are meaningless text; correctly labelled everywhere |
| Adapter — real | `adapters/hf_hooks.py` (1 404) | GPT-2/Qwen hook installation, streams, schedules, cache restore | **Unexecuted here** | 0 % coverage; needs torch + weights | 60 tests, all blocked | The product's core claim rests on untested-here code |
| Reality model | `core/reality/model.py` (571) | State machine, fingerprints, replayability, cost, masks | Working, 94 % cov | — | unit + integration | — |
| Invariants | `core/reality/invariants.py` (183) | I-1…I-10 machine checks | Working, 77 % cov | — | integration | Coverage of `check_all` is uneven |
| Graph model | `core/reality/graph.py` (178) | Ancestry, siblings, depths, cycle detection | Working, 79 % cov | — | unit | — |
| Continuation | `core/continuation.py` (331) | Resolves a parent's *stored token ids* and appends new text | Working, 99 % cov | Requires the parent document to exist | integration | — |
| Checkpoints | `core/checkpoint/{contract,store,lifecycle}.py` (842) | Durable KV blobs, metadata contract, expiry/corruption states | Working, 86–99 % cov | `hidden` restore not implemented (correctly never advertised restorable) | integration | Restore path exercised by real-model tests only for GPT-2 |
| Transparency | `core/runtime/transparency.py` (528) | Builds the runtime document: planned vs actual, token provenance, agreement, verification | Working, 91 % cov | Verification of exactness only meaningful with a real model | integration (18) | Best-designed module in the repo |
| Guardrails | `core/guards/repetition.py` (157) | Token-id repetition detector; crops cache | Working, 81 % cov | Repetition only — says so everywhere | unit + integration | — |
| Store | `store/reality_store.py` (318) | SQLite index + per-Reality JSON + append-only events | Working, 95 % cov | Default path `/tmp/noema-store` is ephemeral | 96 integration | No migration story for the SQLite schema |
| Decision subsystem | `core/decision/**` (14 files, ~2 900 LOC) | Intent classification: v1/v2/v3 rulesets + LAYA HTTP adapter + policy + records | Implemented, **disabled by default**, **no UI** | LAYA never evaluated | 321 | Two unrelated things are called "decision" (§6) |
| Frontend shell | `web/src/{App,main}.tsx`, `Shell.tsx` (324) | Rail, top bar, notice strip, shortcuts | Working | Digits 1–4 inert in Graph mode | 33 browser | — |
| State | `web/src/state/store.tsx` (642), `realityGraph.ts` (418) | One reducer; graph model; branch/verify actions | Working | Only the selected Reality's document is fetched (§11 F1) | browser | `prompts` not persisted though depended on (§11 F4) |
| Views | `ChatView` 248, `ExploreView` 290, `GraphView` 176, `CompareView` 341 | Four modes | Working | Compare omits generated text | browser | — |
| Graph canvas | `web/src/graph/{layout 704, primitives 472, GraphCanvas 371, styles}` | Six layouts, one SVG, zoom/pan/keyboard | Working | No search, no filtering, no minimap; wheel-zoom traps page scroll | browser | Label collision unhandled in Orbital (§11 F17) |
| Design system | `styles/{tokens 216, app 1 476, fonts 56}`, `design_tokens.py` (111) | Tokens, type scale, WCAG-measured colours | Working | Light theme absent (deliberate) | browser (contrast) | 1 476-line stylesheet, one file |
| Static server | `web/static_server.py` (217) | Serves allow-listed files, proxies `/api/*` | Working | Development-grade (single-threaded HTTP) | browser | — |

### 3.2 Dependency direction (verified by import scan)

`api → core + store + adapters` · `core → (nothing above it)` · `adapters → core.schema + core.errors`
· `web → HTTP only`. `verify_implementation.py` confirms **no** model-library import in
`core`/`api`/`web` [M]. `core/registry/` exists as a package containing only `__init__.py` — a
dead placeholder [C].

---

## 4. Backend audit

### 4.1 The HTTP surface [C, `api/app.py`]

| Route | Method | Behaviour worth noting |
|---|---|---|
| `/api/health` | GET | Adapter, model, precision, engine; `simulated` flag |
| `/api/capabilities` | GET | Single source of truth for what the UI may offer |
| `/api/schema/intervention` | GET | Pydantic JSON-schema of the intervention spec (no drift possible) |
| `/api/branch` | POST | `dry_run` prices; `confirm_plan_digest` executes; `409 PLAN_CHANGED`; `422 CAPABILITY_UNSUPPORTED` |
| `/api/reality/{id}` | GET | Full document |
| `/api/reality/{id}/runtime` | GET | Planned vs actual, token provenance, agreement, verification, events |
| `/api/reality/{id}/verify-reuse` | POST | Re-runs the recorded ids from a root and compares |
| `/api/reality/{id}/siblings` | GET | Real siblings only, never invented |
| `/api/conversation/{id}` | GET | Turn list |
| `/api/compare?a&b` | GET | `differing_fields`, `same_config`, `divergence_token` |
| `/api/graph/{conversation_id}` | GET | Nodes + edges for every renderer |
| `/api/conversation/{id}/replay/{rid}` | GET | Replayability claim + note |
| `/api/decision/status` · `/preview` | GET · POST | Headless intent classification (disabled by default) |

**Absent by construction:** authentication, authorisation, rate limiting, CORS allow-list
(`allow_origins=["*"]`), request-id correlation, structured logging to a sink, streaming of any
kind. For a single-user local tool this is a defensible scope; it is not a deployment posture.

### 4.2 Live exchange, recorded today [M]

```
POST /api/branch  {dry_run:true}  → {"kind":"recompute","from_token":0,"reasons":["fresh_root"],
                                     "tokens_to_recompute":19, "coverage":{...}, "digest":"sha256:2644…"}
POST /api/branch  {confirm_plan_digest:"sha256:2644…"} → reality r_1795…099, turn 0, stop_reason "guardrail"
POST /api/branch  {parent, continue_from_parent:true} → reality r_1795…07d
GET  /api/reality/{id}/runtime →
      planned  reuse  from 27 · extension · 27 reusable / 18 to rebuild · source "checkpoint"
      actual   reused · cache_from_token 27 · restored_from_checkpoint true · restore_source "durable_store"
      agreement · verification null · events (checkpoint.persisted, cache.reused …)
POST /api/reality/{id}/verify-reuse →
      {"verified": false, "first_divergence": 0, "caveat": "… stub adapter …"}
GET  /api/graph/conv-ui → 6 nodes, 5 edges (after restart: same 6 nodes)
```

The `verified:false` result was investigated rather than reported: it is the **documented stub
limitation**, pinned by `tests/integration/test_runtime_transparency.py:221–226` ("The stub
cannot answer this question, and says so rather than reporting a bare failure") and by
`tests/real/*` asserting `verified is True` on GPT-2. It is not a regression. It does mean the
*reuse-exactness claim is unproven on this host* (see §8, Workflow 9).

### 4.3 Persistence and durability [M + C]

`NOEMA_STORE_DIR` (default `/tmp/noema-store`) holds `index.sqlite3`, `realities/*.json`,
`checkpoints/{checkpoints.json, artifacts/xx/*.bin}`, `events.jsonl`. A process restart with the
same directory recovered a 6-node graph and every Reality document [M]. The default path is
inside `/tmp`: nothing survives a host reboot, and nothing tells the user that. There is no
conversation list, so a second conversation is unreachable once the client forgets its id.

---

## 5. Generation engine and inference-time control

**Pipeline** [C]: `BranchRequest → compile_plan(capabilities, parent, config, context) → Plan(kind, from_token, digest, disclosures) → Engine.run(plan) → adapter.prefill/decode with hooks → Reality`.

**Properties that hold in code and are tested here:**

* The plan is priced before execution and the client must echo its digest; a mismatch is `409`
  (`api/app.py:395–401`). The UI always prices first (`lib/api.ts:1–20`).
* Cache mode is *observed*, never restated: `reused` / `recomputed` / `none` comes from the
  adapter's own report (`core/engine.py:290–470`).
* `I-7` forbids a Reality claiming reuse when the plan did not price reuse [C + tests].
* Guardrail truncation crops the cache to the recorded length rather than telling the cache a
  lie.
* `I-2`: `text == decode(generated_ids)` asserted on every write.
* GPU milliseconds are `null` on CPU rather than zero — absence is not laundered into a number.

**What "steering" actually is.** Four mechanisms exist in the spec (`activation_steer`,
`activation_ablate`, `attention_score_bias`, `logit_bias`) plus two non-mechanisms (`sampling`,
`prompt`) that are *deliberately named* so they cannot be mislabelled. The stub supports three
kinds and three streams; the HF adapter publishes seven streams and refuses any it has not
verified on the architecture. A spec targeting a layer/stream the adapter cannot serve is
**rejected by the compiler**, not silently installed inert.

**The honesty gap.** `vector_ref` is resolved as follows (`adapters/hf_hooks.py:647–670`):

```python
key = spec.vector_ref or spec.identity_hash
generator = torch.Generator(device="cpu").manual_seed(int(sha256(key)[:8], 16))
raw = torch.randn(self._hidden_size, generator=generator)  # normalised unit vector
```

The docstring above it is candid: *"Phase 0.85 has no validated vector library … it is not a
claim that any particular vector produces a desired behaviour."* The interface is not candid.
The control surface says **"strength α"**, draws a dial, and offers an envelope of −64…64 with no
statement that the direction is arbitrary and that α therefore measures *magnitude of an
arbitrary perturbation*, not *amount of a named quality*. A user would reasonably read the
panel as "more philosophical". That reading is false, and nothing on screen corrects it. This is
the largest single honesty defect in the product (§11 F2). It is also cheap to fix — a
sentence, not a subsystem.

**What is absent:** no prompt-level steering control at all (no rewriting, no system-prompt
editing, no few-shot injection); no multi-sample / fan-out generation; no live adjustment during
generation; no token-level logit or bias editor despite the mechanism existing.

---

## 6. Decision intelligence: what is measured, what is architectural

| Claim | Status | Evidence |
|---|---|---|
| Ruleset v3 accuracy **0.8256**, macro F1 0.8253 on the 86-row independent held-out split | **measured** (frozen, read once, Phase 1.4.1) | `[prior]` — not re-run this audit; results frozen in `experiments/results/`, manifest verified [M] |
| Ruleset v2 on the same split: 0.7209 accuracy / 0.7365 macro F1 | **measured**, frozen comparator | `[prior]` + manifest ok [M] |
| v2's 0.8553 was an artefact of having published its own error list | **measured**, and the reason the independent dataset exists | `[prior]` |
| LAYA (three candidates + hybrid) | **never executed anywhere** | no checkpoint loaded; Phase 1.5 established 846 MB download vs ~1 450 MB available [prior] |
| LAYA adapter correctness | **architectural**, audited against the pinned release's serving code | `[prior]`, `docs/PHASE_1_5_ADAPTER_AUDIT.md` |
| Deterministic p95 latency 0.30 ms | measured `[prior]` | not re-measured |
| Suggestion mode / automatic routing | **off, by design** — nothing routes on a classification | `[C]`: no call site in `web/src` |

**The structural fact that matters for the product:** the decision subsystem has **no UI
surface**. `grep -rn "decision" web/src` returns only prose comments. The two `/api/decision/*`
routes are never called by the client, the subsystem defaults to `disabled`, and its output
would not change a single pixel if it worked perfectly. Two unrelated things are called
"decision" in this codebase — the compiler's cache/branch *plan* (which the UI does show, richly)
and the LAYA intent *classifier* (which nothing shows). That naming collision has already
produced confusion in reports and will keep producing it.

---

## 7. Frontend architecture

One `useReducer` store holds `mode`, `graphStyle`, `selectedId`, `compare`, `config`,
`capabilities`, `notice`, `runtime` — and nothing else that matters. Switching mode is an action
that changes `mode` and nothing else, so selection and style survive by construction rather than
by discipline [C: `store.tsx:210–216`]. Backend data is the only source of graph nodes; there is
no `initialNodes`, so a failed request cannot leave a phantom branch on screen.

Data flow: `GET /api/graph/{conversation}` → nodes/edges → per-node `GET /api/reality/{id}` on
selection → inspector. The *narrowing* of the wire type into `RealityDetails` means a field the
UI cannot render cannot be invented [C: `realityGraph.ts:47–78`].

Consequence, and the reason for F1: details are fetched **only for the selected node**
(`store.tsx:428–431`). Every other card therefore renders `(text not loaded)`. Measured on the
live build: **2 of 6** cards showed text after selecting one [M]. In Chat — the mode whose entire
purpose is reading a conversation — five of six cards were empty. This is not a cosmetic defect:
the product's first-run experience is a column of placeholders.

Component inventory and per-screen UX findings are in `docs/NOEMA_UI_UX_AUDIT.md`.

---

## 8. The graph system and the six layouts

One model (`GraphNode[]` + parent edges), one SVG, six positioners
(`web/src/graph/layout.ts:286–545`) and six edge vocabularies. Determinism is real: no
`Math.random()`, organic irregularity comes from an FNV hash of the node id, so switching styles
and back never shuffles the picture.

| Style | Claim in the UI | Verified in code | Live render (6 nodes) |
|---|---|---|---|
| Organic | ancestry as branching growth | tidy-tree slot allocation + per-subtree angles; parent at mean of children | 6 nodes, 0 off-canvas |
| Orbital | depth as radial distance | `radius = rMin + (rMax−rMin)·depth/maxDepth`, elliptical, bounded by pane | 6 nodes, 0 off-canvas; **two captions collided at top-right [M]** |
| Topographical | ancestry as nested contours | per-depth bands + per-node `contourR`; elevation explicitly not encoded | 6 nodes, 0 off-canvas |
| Constellation | relationships as a point field | slot + bounded hash jitter (≤ 40 % of slot spacing) | 6 nodes, 0 off-canvas |
| Architectural | hierarchy as strict rows | rows by depth, children clustered under parent's x, clamped to margins | 6 nodes, 0 off-canvas |
| Fluid | continuation as flow | fan factor `0.55 + 0.45·t`, shared trunk visibly shared | 6 nodes, 0 off-canvas |

Interaction is shared and complete: pointer-drag pan (guarded so a press on a marker selects
instead of panning), wheel zoom clamped 0.4–3.2, `+ − 0 F ↑↓←→ Enter`, buttons for the same, ARIA
`role=group` with a spoken summary, each marker `role=button` with an accessible name including
its α. Browser tests assert marker focus rings, minimum pointer/touch targets, and no horizontal
overflow at 390 px [M: 33/33 pass].

**Gaps.** No search, no filter, no collapse, no minimap; zoom is about the group origin rather
than the cursor, so zooming in walks the picture off-centre; wheel-zoom calls
`preventDefault` unconditionally, so the page cannot be scrolled while the pointer is over the
canvas; caption collision is not detected or resolved; `orderedIds()` is O(n²) via
`out.includes` (irrelevant at 20 nodes, wrong at 2 000).

**Data consistency across styles is genuinely perfect** — the node set, edges, selection,
α-derived radius and ancestry highlight are identical in all six; only geometry and edge
vocabulary change [M: same 6 nodes, same labels, in every style].

---

## 9. UI/UX audit — summary

Full per-screen detail, with file and line references, is in
`docs/NOEMA_UI_UX_AUDIT.md`. Headline judgements:

* **Visual identity: strong.** Warm near-black ground, vermilion/copper accents, mono for
  measured data, serif for prose; nothing decorative pretends to be data. Text colours are
  WCAG-measured in tokens and re-measured by a browser test (all ≥ 4.5:1) [C + M].
* **Honesty affordances: the best part of the product.** `simulated` badge in one place,
  planned-vs-observed strip, "not provided" ≠ empty in every inspector field, "not recorded" in
  the runtime panel, refusal messages quoted from the compiler.
* **Legibility: marginal.** Graph captions are 10 px, chrome is 8.5–10 px uppercase mono; the
  three-row caption under a 5 px marker is hard to read even at 1440×900 [M + screenshot].
* **Flow defect: F1** (empty cards) dominates the first-run experience.
* **Dead and misleading controls** (all verified, none decorative-by-design): the α dial is
  `role="presentation"` and inert on click; the α slider's max is clamped to 8 while the dial
  spans −64…64, so the two readings disagree at the top of the range; digits 1–4 stop switching
  modes once Graph is active; `replay` note says "sampled decoding" for runs that are greedy but
  not `completed`.
* **Missing product affordances:** streaming, cancel/stop, retry, conversation list, search,
  export, settings, keyboard help overlay, dark/light (deliberate), onboarding beyond a single
  empty-state sentence.

---

## 10. Phase 1.2 integrity guarantees — verified against code

| Guarantee | Where | Status |
|---|---|---|
| Continuation sends *text only*; the server resolves the parent's stored ids | `api/app.py:346–377`, `core/continuation.py` | **holds** [M: `token_provenance.source = parent_history+appended_text`, `appended 29 tok`, `prompt 60 tok`] |
| Exact-id path vs re-tokenised path are distinguished, never merged | `_token_block` in `transparency.py:264–297`; UI `TokenBlockView` | **holds** (three states: not recorded / re-tokenised / exact) |
| Cache mode observed, not asserted | `engine.py` + `I-7` | **holds** |
| Checkpoint restore may decline, and declining is a named event | `engine.py` events `cache.reuse_declined`, `cache.cropped`, `cache.cropped_to_record`, `checkpoint.persisted`, `checkpoint.persist_failed` | **holds** [M: events present in live document] |
| Durable restore across process restart | `core/checkpoint/store.py` | **holds** [M: `restored_from_checkpoint: true`, `restore_source: durable_store`] |
| Completed Realities immutable | `I-1` + store guard | **holds** [tests] |
| Provenance complete enough to re-run the same ids | `verify-reuse` | **implemented**, but exactness itself **unproven here** (stub caveat) |
| Reality ancestry acyclic, parents resolve | `I-5` | **holds** [tests] |

No Phase 1.2 guarantee was found broken. One adjacent limit is worth restating: because both
adapters declare `accepts_prefix_on_config_change = False`, a plan resumed after a *change*
always restarts at token 0, so "reuse" means identical, appended, or truncated — never
divergent-prefix reuse (§11 F5).

---

## 11. Findings register

Severity: **H** blocks a workflow, **M** degrades a workflow, **L** polish/correctness.

| # | Sev | Finding | Evidence | Where |
|---|---|---|---|---|
| F1 | H | Chat/Explore show `(text not loaded)` for every unselected Reality | 2/6 cards had text [M] | `web/src/state/store.tsx:428`, `components/RealityCard.tsx:~60` |
| F2 | H | Steering direction is an arbitrary hash-derived vector; UI calls it "strength" | code + docstring [C] | `adapters/hf_hooks.py:647`, `fakemodel.py:51`, `ControlSurface.tsx:205` |
| F3 | H | No streaming, progress or cancel; one blocking POST per generation | no SSE/WS anywhere [C] | `api/app.py:378`, `ChatView.tsx:200` |
| F4 | H | Fork permanently disabled when the parent's prompt text is not in this session; `prompts` never persisted | `prefixKnown` gate + session blob omits `prompts` [C]; UI measured disabled with "PREFIX NOT LOADED" [M] | `ChatView.tsx:130`, `store.tsx:390–405` |
| F5 | M | No divergent-prefix reuse; any change rebuilds from 0 | `plan.py:488`, both adapters `False` [C] | `core/compiler/plan.py` |
| F6 | M | Continuations are recorded as `relation: "fork"`; "continuation" never appears | client always sends `fork` [C]; API accepts others | `ChatView.tsx:186`, `store.tsx:520` |
| F7 | M | Compare shows metadata diffs only — never the two generated texts | `differing_fields` + table [M] | `CompareView.tsx:210–275` |
| F8 | M | Decision subsystem has no UI surface; two unrelated notions of "decision" | grep [M] | `core/decision/**`, `web/src/**` |
| F9 | M | No conversation management; default store under `/tmp` is ephemeral | `app.py:203` [C] | `store.tsx` + `api/app.py` |
| F10 | L | `replay` note calls any non-exact greedy run "sampled decoding" | wrong for `paused`/fault runs [M] | `api/app.py:583–586` |
| F11 | L | α dial inert (`role=presentation`); slider max 8 vs dial ±64 | measured: click changed nothing [M] | `ControlSurface.tsx:143–160, 213–222` |
| F12 | L | Digits 1–4 do not switch modes in Graph mode | measured: mode stayed "Graph" after `4` [M] | `Shell.tsx:useModeShortcuts` |
| F13 | L | Orbital caption collision with 6 nodes | visible in screenshot [M] | `graph/layout.ts:320`, `primitives.tsx` |
| F14 | L | Dead package `core/registry/`; `package.json` description claims a committed bundle that `.gitignore` forbids | [C] | — |
| F15 | L | `verify_implementation.py` reports 2 false failures; nothing runs it | 33/35 [M] | `verify_implementation.py:189` |
| F16 | L | Lint/type discipline unenforced: ruff 218 (shipped), mypy 45 | [M] | whole repo |
| F17 | L | Committed screenshots are stale (Explore's Trajectories pane renders empty there; renders 6 nodes today) | `docs/screenshots/03-explore-desktop.png` vs `phase16/02-explore.png` [M] | docs |

---

## 12. Testing, build and deployment evidence

### 12.1 Executed today, not quoted

| Suite | Passed | Failed | Skipped | Blocked |
|---|---|---|---|---|
| `tests/unit` | 198 | 0 | 0 | — |
| `tests/api` | 27 | 0 | 0 | — |
| `tests/decision` | 321 | 0 | 0 | LAYA paths never hit a real service |
| `tests/integration` | 96 | 0 | 0 | exactness assertions live in `tests/real` |
| `tests/property` | 17 | 0 | 0 | — |
| `tests/architecture` | 0 | 0 | 1 (module-level `importorskip("torch")`) | 8 authored tests |
| `tests/browser` | 33 | 0 | 0 | — (was blocked; see §12.2) |
| `tests/real` | 0 | 1 collection error | 0 | 60 authored tests, no torch |
| **Total executable here** | **692** | **0** | **1 module** | **68 authored tests** |

`[prior]` said "659 passed, 1 skipped" for the same non-real, non-browser scope; today's number
matches exactly, but it is a re-run, not a quotation.

### 12.2 The browser suite now runs

Earlier phases recorded the browser suite as *33 tests skipped — playwright unavailable*. This
audit installed Chromium 159 + system dependencies and executed it: **33 passed in 68.86 s** [M].
The suite is substantive (capabilities/client contract, refusal rendering with no phantom branch,
plan disclosure before and after execution, style switching preserving nodes, WCAG AA scan of
every rendered text node, pointer/touch target minimums, keyboard reachability of every mode,
tablist semantics on mobile, absence of unvalidated sliders). This is the single largest
improvement in verification status since Phase 1.5, and it was previously mis-reported as a gap
that could not be closed.

### 12.3 Coverage

79 % over `core+api+store+adapters` (4 681 statements). Distribution: `compiler/plan` 98 %,
`continuation` 99 %, `engine` 97 %, `checkpoint/contract` 99 %, `transparency` 91 %,
`reality/model` 94 %, `store` 95 %, `decision/providers/deterministic` 95 %,
`decision/providers/deterministic_v1` 65 %, `reality/invariants` 77 %, `guards/repetition` 81 %.
**`adapters/hf_hooks.py`: 0 % of 645 statements.** The uncovered 21 % is not evenly distributed:
it is concentrated exactly where the product's claim lives.

### 12.4 Two false failures in the phase-0.75 script

`verify_implementation.py` reports 33/35. The two failures are artefacts, and both were
investigated rather than waived:

1. *"suite passes — 704 tests, exit 2"*: the script runs the whole suite including `tests/real`,
   which cannot even collect without torch. Environmental, not behavioural.
2. *"R-04: changed prompt recomputes from divergence — recompute@0"*: the assertion expects
   `from_token == 2` for a two-token shared prefix. Since the capability model landed, both
   shipping adapters declare `accepts_prefix_on_config_change = False`
   (`plan.py:488`, `hf_hooks.py:534`, `fakemodel.py:198`) and `tests/integration/test_cache_truth.py:218`
   asserts that falsehood explicitly. The script encodes a pre-capability expectation. It should
   be updated or retired; today it is a source of false alarms and nothing runs it automatically.

### 12.5 Build and deployment

* `tsc --noEmit`: clean.
* `vite build:single`: 232.99 kB JS + 30.84 kB CSS, both small enough that no code-splitting is
  warranted.
* The static server serves an allow-list, proxies `/api/*`, and answers `503` with the build
  command when `dist/` is missing — verified by the browser suite.
* `dist/` is **not** committed (`.gitignore`), which is correct for freshness and contradicts the
  `package.json` description (F14).
* **No CI.** No `.github`, no workflow, no pre-commit hook. Every gate in this section was run by
  hand, which means none of them is enforced on the next commit.

---

## 13. Gap analysis — 13 target capabilities

The thirteen targets used here are the eleven behaviours of the product's own §17 final-product
test (`docs/PRODUCT_REQUIREMENTS.md` §9) plus the two the Phase 1.6 brief adds: session/restart
persistence and local deployment. Stated explicitly so the table is auditable, not assumed.

| # | Capability | State | Complexity to close | Priority |
|---|---|---|---|---|
| 1 | Normal conversational response | **works** on the stub; unproven on a real model | Low (run the host work) | 1 |
| 2 | Influence the *next* generation (steering) | mechanism works, **semantics absent** | High (validated directions) | 2 |
| 3 | Explore a "more scientific" direction | **missing** — no direction library exists | High | 6 |
| 4 | Explore a "more philosophical" direction | **missing** — same | High | 6 |
| 5 | Explore a genuinely different direction (fan-out) | **missing** — no multi-sample generation; "fanout" exists in the relation enum only | Medium | 3 |
| 6 | Adjust controls *while* generating | **missing** — no streaming, no mid-flight control | High (needs streaming first) | 5 |
| 7 | Branch from a chosen point | works, with caveats F4/F5/F6 | Medium | 1 |
| 8 | Combine configurations | **missing** (deferred to a later phase by design) | Medium | 8 |
| 9 | Compare outcomes | works structurally; **cannot see the two outputs side by side** | Low | 1 |
| 10 | Continue the most interesting trajectory | **works and is verified** | — | — |
| 11 | Save the Reality with provenance | works (documents, digests, events, checkpoints) | — | — |
| 12 | Graph navigable across six idioms | **works and is verified**, minus search/collision | Low–Medium | 4 |
| 13 | Session/restart persistence + local deployment | partly: durable store works, `/tmp` default and no conversation list | Low–Medium | 1 |

Priority 1 items are cheap, user-visible, and unblock evaluation of everything else. Priority 2
is the research question that the product exists to answer.

---

## 14. Roadmap review and readiness

### 14.1 What the proposed sequence got right

Phases 1.6→1.18 in the working plan are ordered as *audit → product loop → graph depth → real
model → evaluation → packaging*. That order is correct at the top: nothing should be built on
top of a surface whose first-run state is a column of placeholders, and nothing should be
labelled "verified" before the real-model path has executed once.

### 14.2 What should change

1. **Insert a "P1 sweep" immediately after this audit** (call it 1.6.1). It closes F1, F4, F6,
   F10, F11, F12 and F7 — all are small, all are user-visible, none touches an architecture.
   Two days of work that changes the first-run experience more than any feature phase will.
2. **Promote the real-model execution (currently late) to run in parallel with the P1 sweep**, on
   a machine that can hold the weights. Until `hf_hooks.py` executes once, the product's core
   claim is a code review, and every later phase inherits that risk.
3. **Move "validated steering directions" earlier** than the graph-depth phase. The single
   question a user will ask ("what does α *do*?") currently has no honest answer. Either produce
   one measured direction with a measured effect, or ship the control as an explicitly labelled
   *exploration knob*. Both are legitimate; silence is not.
4. **Keep LAYA last, and keep it framed as an evaluation, not a feature.** The decision
   subsystem needs a UI consumer *before* it needs a better classifier — otherwise 0.8256 versus
   0.72 will change nothing that a user can see.
5. **Add CI to the phase list explicitly.** Every quality number in this report is manual. A
   repository with 692 passing tests and no CI is one careless commit from none of them being
   true.

### 14.3 Blockers

| Blocker | Impact | Owner action |
|---|---|---|
| No host able to load a 1.7 GB-resident checkpoint | real-model execution, reuse exactness, steering evidence | Provision ≥ 4 GB RAM, or accept CPU-only shard runs |
| No validated steering-vector artefact | F2 cannot be closed by wording alone | Decide: label α as exploratory, or invest in directions |
| No decision-subsystem UI consumer | Phase 1.3–1.5 work is invisible | Fold one decision surface into the product loop |
| No CI | Regressions are found by humans | Add a workflow running: pytest, tsc, build, ruff, mypy |

### 14.4 Readiness rating: **6.5 / 10**

*Architecture and integrity (9/10).* The compiler/engine/Reality separation is real, invariants
are machine-checked, the runtime document is the best honesty surface I have seen in a
project of this size, and Phase 1.2's guarantees hold in code and in a live run.

*Verification breadth (7/10).* 692 executable tests pass; the browser suite finally runs; coverage
is 79 % where it can be measured. Deducted for the absence of CI and for 68 authored tests that
cannot run here.

*Product completeness (5/10).* Six of thirteen target capabilities are working; three are missing
outright (fan-out, mid-flight control, combine); the first-run experience is broken by F1; there
is no streaming, no cancel, no conversation list, no search.

*Claim integrity (6/10).* Almost everything the interface says is true and precisely sourced. The
exception is the steering control, which is the one place where the product's central metaphor is
presented with more confidence than the evidence supports.

*Distance to a defensible demonstration (7/10).* One real model, one measured steering direction,
one fixed card list, and streaming would take this product from "impressive scaffolding" to
"something a sceptical researcher would sit through". That is a short list — which is why the
rating is 6.5 and not 4.

---

## 15. Deliverables from this phase

| File | Contents |
|---|---|
| `docs/PHASE_1_6_PRODUCT_AND_ARCHITECTURE_AUDIT.md` | this document |
| `docs/NOEMA_FEATURE_INVENTORY.md` | every feature, with state and evidence |
| `docs/NOEMA_UI_UX_AUDIT.md` | per-screen audit, design system, defects with file:line |
| `docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md` | the ten end-to-end workflows, classified |
| `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` | revised phase sequence 1.6.1 → 1.18 |
| `docs/screenshots/phase16/*.png` | 13 screenshots captured from the running build today |
