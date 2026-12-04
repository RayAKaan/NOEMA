# Completion ledger — project-wide

Companion to `docs/IMPLEMENTATION_DEFERRED_WORK.md` (the detailed handoff). This file answers
one question per phase: **how much of it is done, and what is the evidence?**

Vocabulary, used strictly: **IMPLEMENTED** (code exists) · **TESTED** (a test in this tree ran
and passed here) · **VERIFIED** (observed in the running product, server *and* browser) ·
**UNVERIFIED** · **BLOCKED** · **NOT_IMPLEMENTED**.

No row in this file is VERIFIED. This environment has no FastAPI, no browser and no
TypeScript toolchain, so nothing has been observed running as a product.

## Suite state (last run, whole tree)

```
$ python3 -m pytest -q
913 passed, 37 skipped in 30.22s

$ cd web && npx tsc --noEmit -p tsconfig.json          # exit 0
$ cd web && npm run build && npm run build:single      # exit 0
$ node --test /tmp/deepLink.test.mjs                   # 20 pass, 0 fail
```

Progression: 881 → 890 → **912**. This pass adds 22 executed checks (9 frontend type/structure,
9 load-harness accounting, 4 backup CLI) and changes no existing result. 37 skips are unchanged
and remain attributable to the skip-policy table above.

Before this batch the same command produced 2 failed + 4 errors during collection, because
optional dependencies were imported unconditionally. Those were infrastructure failures
masquerading as regressions; they are now skips with reasons (see "Skip policy" below).

## Phase by phase

| Phase | Requirement | Status | Files | Executed evidence |
|---|---|---|---|---|
| 1.6.1 | Product loop sweep | COMPLETE (pre-existing) | — | suite passes |
| 1.6.2 | Quality gates / CI | PARTIALLY — ruff & mypy absent | `pyproject.toml` | gate config unexercised (DW-20) |
| 1.7 | Real-model host qualification | BLOCKED EXTERNAL | — | DW-16, DW-17 |
| 1.8 | Steering: validated direction **or** recorded exploratory decision | IMPLEMENTED, TESTED (decision path) | `core/steering/claims.py`, `api/services.py::steering_payload` | `tests/unit/test_steering_claims.py` 22 pass; ADR-020 |
| 1.8 | Steering controls + provenance in the UI | IMPLEMENTED, UNVERIFIED | `web/src/components/SteeringPanel.tsx` | static: reachable, endpoint exists, no forbidden claim vocabulary |
| 1.9 | Streaming, cancellation, progress — server | IMPLEMENTED, TESTED | `core/streaming.py` | `test_streaming.py` 13 + `test_streaming_transport.py` 6 |
| 1.9 | Streaming transport | IMPLEMENTED, UNVERIFIED | `POST /api/branch/stream`, `/api/runs/{id}/cancel` | DW-01 |
| 1.9 | Real token streaming | BLOCKED EXTERNAL | — | DW-13 |
| 1.9 | Streaming UI: progress, stop, disclosure | IMPLEMENTED, UNVERIFIED | `state/useBranchStream.ts`, `lib/api.ts:streamBranch`, `ChatView` | static: disclosure copy present; lifecycle state machine in source |
| 1.10 | Fan-out: plan, price, execute, siblings | IMPLEMENTED, TESTED | `core/fanout.py` | `test_fanout.py` 14 pass |
| 1.10 | Fan-out routes | IMPLEMENTED, UNVERIFIED | `POST /api/fanout`, `/plan` | `test_api_payloads.py` |
| 1.10 | Explore fan-out action: price, run, siblings | IMPLEMENTED, UNVERIFIED | `components/FanoutPanel.tsx` | static: reachable, `/api/fanout` + `/plan` wired |
| 1.11 | Graph search, filter, collapse, budget | IMPLEMENTED, TESTED | `core/reality/graphview.py` | `test_graphview.py` 16 pass, incl. 200/500/2000-node budget |
| 1.11 | Graph route with filters | IMPLEMENTED, UNVERIFIED | `GET /api/graph/{id}` | payload tested; transport deferred |
| 1.11 | Filter strip + collapse, server-driven | IMPLEMENTED, UNVERIFIED | `components/GraphFilters.tsx`, `views/GraphView.tsx` | static: 6 styles present, endpoint wired |
| 1.12 | Storage, migration, startup gate, retry, conversations, read-only | IMPLEMENTED, TESTED | `store/*`, `core/retry.py`, `api/services.py` | 19 + 11 pass; read-only write refusal proven |
| 1.12 | Deep links + conversation state | IMPLEMENTED, TESTED (structure) | `web/src/state/useDeepLink.ts`, `deepLink.ts`, `store.tsx` | `test_deep_link_machine.py` 10 pass; behaviour unexecuted (DW-06) |
| 1.12 | Frontend compiles and builds | **TESTED** | `web/src/**`, `web/tests/deepLink.test.ts` | `tsc --noEmit` exit 0; `vite build` exit 0 (57 modules); 20/20 deep-link tests executed |
| 1.13 | Shadow decisions, refused suggest mode | IMPLEMENTED, TESTED | `core/decision/shadow.py` | `test_shadow_decisions.py` 13 pass; ADR-021 |
| 1.13 | Shadow decision panel | IMPLEMENTED, UNVERIFIED | `components/ShadowPanel.tsx` | static: "not applied" rendered; no write verb in the file |
| 1.14 | Content comparison (tokens, text, deltas) | IMPLEMENTED, TESTED | `core/compare.py` | `test_compare.py` 13 pass |
| 1.14 | Compare view rendering content | IMPLEMENTED, UNVERIFIED | `components/ComparisonDetail.tsx` | static: no ranking vocabulary in rendered copy |
| 1.14 | LAYA evaluation | BLOCKED EXTERNAL | — | DW-15 |
| 1.15 | One-command serve, auth rule | IMPLEMENTED, TESTED | `tools/noema_serve.py` | `test_packaging.py` (serve group) |
| 1.15 | Backup / restore with digests | IMPLEMENTED, TESTED | `store/backup.py`, `tools/noema_backup.py` | `test_packaging.py` 8 + `test_backup_cli.py` 4 |
| 1.15 | Readiness vs liveness | IMPLEMENTED, TESTED | `api/readiness.py` | `test_packaging.py` (readiness group) |
| 1.15 | Structured logs, request ids | IMPLEMENTED, TESTED | `core/observability.py` | `test_packaging.py` (logs group) |
| 1.16 | Export containment (workflow I) | IMPLEMENTED, TESTED | `core/export.py` | `test_export.py` 11 pass |
| 1.16 | §17 polish rows dependent on 1.8 | BLOCKED by 1.8 | — | DW-14 |
| 1.17 | Fuzz schema + store (seeded) | IMPLEMENTED, TESTED | `tests/unit/test_hardening_fuzz.py` | 5 pass, 400 payloads |
| 1.17 | Property tests (Hypothesis) | DEFERRED VERIFICATION | `tests/property/*` | DW-03 |
| 1.17 | Load test harness | IMPLEMENTED, TESTED (harness); execution DEFERRED | `tools/load_test.py` | `tests/unit/test_load_test.py` 9 pass |
| 1.17 | Threat model | COMPLETE (document) | `docs/THREAT_MODEL.md` | 12 threats mapped to tests |
| 1.18 | Version agreement + changelog | IMPLEMENTED, TESTED | `core/version.py`, `CHANGELOG.md` | `test_version_consistency.py` 4 pass |
| 1.18 | Release | BLOCKED by policy (no tag/push/deploy authorised) | `docs/RELEASE_CHECKLIST.md` | DW-18 |

## Interface batch (DW-07 … DW-12)

Nine files were written and mounted: `SteeringPanel`, `ShadowPanel`, `FanoutPanel`,
`GraphFilters`, `ComparisonDetail`, `state/useBranchStream`, plus `api.ts` clients for steering,
streaming (SSE reader), cancellation, fan-out, graph filtering, shadow and comparison; and
`store.tsx` gained a `refresh` action so a fan-out reaches the graph.

**None of it is verified as a running interface.** What *is* executed is
`tests/architecture/test_frontend_integration.py` (9 tests): every `/api/...` path the client
calls exists in `api/app.py`; every `.tsx`/`.ts` file is reachable from `main.tsx` (this caught
`GenerationBar.tsx` as inert — it was deleted rather than counted as a feature); the six graph
idioms are six; streaming copy says it is not token streaming; the shadow panel renders
"recorded, not applied" and contains no write verb; the comparison panel contains no ranking
vocabulary once comments are stripped.

## Tests added in this batch

| File | Count | What it defends |
|---|---|---|
| `tests/unit/test_packaging.py` | 33 | serve plan, auth refusal, readiness, log redaction, backup/restore integrity |
| `tests/unit/test_export.py` | 11 | filename escape, fence escape, simulated-output labelling |
| `tests/unit/test_hardening_fuzz.py` | 5 | schema and store survive random input |
| `tests/architecture/test_version_consistency.py` | 4 | three artifacts agree on one version |
| **total** | **53** | |

Cumulative in this project: 881 executed assertions passing, 0 failing, 37 skipped with reasons.

## Skip policy (what changed in this batch)

`pytest.importorskip(...)` now guards every module that needs optional infrastructure, and the
guard is placed **before** the optional import, with a reason string that names the deferred item:

| Group | Dependency | Reason recorded |
|---|---|---|
| `tests/api/*` | fastapi | "FastAPI is not installed; the transport is deferred (DW-TRANSPORT)" |
| `tests/real/*` | torch | "PyTorch is not installed and must not be; real-model checks are BLOCKED_EXTERNAL" |
| `tests/property/*` | hypothesis | "property tests are DEFERRED_VERIFICATION (DW-PROPERTY)" |
| `tests/browser/*` | playwright | "browser checks are DEFERRED_VERIFICATION (DW-BROWSER)" |
| `tests/integration/{cache_truth,token_continuation}` | fastapi | as above |
| `tests/integration/test_coverage_consistency.py` (2 cases) | fastapi | "the route half of this check is deferred" |

No assertion was weakened, no test was deleted, and no exception was converted into a skip. The
ordinary unit and integration tests still run and still fail loudly: the suite's remaining
skips are 37 of 918 collected, all attributable to the table above.

## What is genuinely blocked, and by what

| ID | Blocked on | Who can unblock |
|---|---|---|
| DW-13, DW-14, DW-15, DW-16 | qualified GPU host, approved weights, explicit approval for the LAYA artefacts | the user |
| DW-17 | a Windows machine | the user |
| DW-01, DW-02, DW-03, DW-04, DW-05, DW-20 | installed dependencies (not installable by this agent) | the user or OpenCode, in a venv |
| DW-18 | authorisation to tag/push/deploy | the user |

Everything else in this ledger is ordinary engineering that could be done here and **was** done,
or that remains unwritten and is listed honestly in DW-07 … DW-12 and DW-19.

---

## Workflow audit (this pass)

Each row was traced in source from the interface to persistence and back. **Traced** means the
whole path exists and is wired; it does not mean it has been observed running.

| # | Workflow | Path | Verdict |
|---|---|---|---|
| 1 | Create a Reality | `ChatView.submit` → `store.branch` → `priceBranch`/`executeBranch` → `POST /api/branch` → `compile_plan` → `Engine.run` → `RealityStore.put` → graph refetch | Traced; the price→digest→execute contract is enforced client-side |
| 2 | Continue from exact parent tokens | `continueFromParent: true` → `core.continuation.resolve` → parent's stored ids → `BranchRequest.prompt_ids` | Traced; Phase 1.2 tests own the guarantee |
| 3 | Fork | same path, `relation: "fork"` | Traced |
| 4 | Fan-out | `FanoutPanel` → `/api/fanout/plan` → `/api/fanout` → `execute_fanout` → siblings share `cycle_id` | Traced; backend TESTED (14 tests), UI unverified |
| 5 | Steering provenance | `SteeringPanel` → `getSteering` → `/api/steering` → `DirectionRegistry` (ADR-020) | Traced; payload TESTED |
| 6 | Shadow decisions | `ShadowPanel` → `/api/decision/shadow` → `ShadowLog.as_payload` | Traced; component contains no write verb (static check) |
| 7 | Graph search/filter/collapse | `GraphFilters` → `getGraphView` → `/api/graph/{id}?…` → `build_view` | Traced; backend TESTED (16 tests) |
| 8 | Six styles | `GraphView` → `actions.setStyle` → `computeLayout` → six distinct positioners | Verified statically: 6 ids ↔ 6 layout functions, no sharing |
| 9 | Compare content | `ComparisonDetail` → `getComparison` → `/api/compare` → `core.compare.compare` | Traced; backend TESTED (13 tests) |
| 10 | Cancel and keep the Reality | composer toggle → `streamBranch` → `/api/branch/stream` → `RunRegistry` → `run.cancelled{published}` | Traced; lifecycle TESTED (13), UI unverified |
| 11 | Conversations, reload, restore | `ConversationsPanel` + `useDeepLink` → `/api/conversations*` → `ConversationStore` | Traced; deep-link machine TESTED structurally |
| 12 | Export, backup, restore | `ConversationsPanel` export → `/api/conversations/{id}/export`; `tools/noema_backup.py` → `store/backup.py` | Export TESTED (11); backup CLI TESTED (4) |

**Broken connections found and fixed:** two — the streaming route's duplicate-run path (500
instead of 409) and the six unmapped error codes. Both were reachable only by reading the
route/table against each other, which is what the new architecture tests now do.

## Completion estimate

**Estimate, not a measurement.** Of the work this environment can perform: the backend, storage,
core logic and test suite are complete (912 executed assertions, 0 failures). The interface is
written and mounted but unbuilt; that is the largest single block of unverified work.

| Area | Estimated complete | Basis |
|---|---|---|
| Core engine, compiler, continuation, cache correctness | ~100 % | executed tests |
| Storage, migration, retry, read-only, backup | ~100 % | executed tests |
| API behaviour (services layer) | ~95 % | logic tested; transport never executed |
| API routes as HTTP | ~70 % written, 0 % executed | FastAPI absent |
| Interface source | ~85 % written, 0 % compiled | no toolchain |
| Browser behaviour | 0 % observed | no browser |
| Real-model / LAYA / Windows | 0 % | blocked |

A single number across all of that would be a fiction; 912/949 tests passing says nothing about
the 37 skipped groups or about the 8 000 lines of TypeScript that no compiler has read.

---

## DW-21 execution record (2026-11-18)

**Environment disclaimer, stated once and plainly:** these commands ran in a **Linux sandbox**
(`Linux 6.1.189+ x86_64`, Node v20.20.2, npm 10.8.2), *not* on the Windows machine. TypeScript
typechecking and Vite bundling are platform-neutral, so the compile and build results transfer;
they are **not** evidence of Windows behaviour, and no browser was involved.

| Step | Command | Result |
|---|---|---|
| Dependencies | `npm ci --no-audit --no-fund` | 70 packages from the lockfile, exit 0, no version changes |
| Typecheck | `npx tsc --noEmit -p tsconfig.json` | **exit 0** after 6 fixes |
| Hash build | `npm run build` | 57 modules, 272.39 kB js / 40.75 kB css, exit 0 |
| Single-file build | `npm run build:single` | `dist/noema.js` 272 696 B, `dist/noema.css` 40 763 B, exit 0 |
| Deep-link tests | `node --test` (esbuild bundle) | **20 pass, 0 fail** |
| Static serve | `python3 -m web.static_server --port 8123` | `/` 200, bundle 200, css 200, font 200, traversal 404 |
| API | `python3 -c "import api.app"` | `ModuleNotFoundError: No module named 'fastapi'` → `/api/health` 502 |

**Defects fixed in this record:** the six TypeScript diagnostics above, plus one integration
defect found by running the static server — `tools/noema_serve.py` treated `--web-dist web/dist`
as the static root, but `index.html` is committed at `web/` and references `/dist/noema.js`.
The launcher now resolves the directory that actually contains the entry point, with a
regression test (`test_the_static_root_is_where_index_html_actually_is`).

**What is still not verified:** the application rendering, every one of the twelve workflows in a
browser, responsive layout at 390 px, and graph legibility at 200 nodes. These need a browser
and a running API; neither exists here.

## Redesign Phase 0 — spec and one parameter defect (2026-11-18)

Environment: **Linux sandbox**, Node v20.20.2 / npm 10.8.2 — not the owner's Windows machine.

| Item | Status | Evidence |
|---|---|---|
| Phase 0 documents (`docs/design/`, 7 files) | IMPLEMENTED | files present |
| Parameter inventory from source | IMPLEMENTED | every row traced to store/wire/schema |
| `temperature` control added (was sent, unreachable) | TESTED | `tsc` exit 0; `build:single` 273.32 kB |
| Redesign shell (3 arrangements, resizable) | NOT_IMPLEMENTED | see WORKSPACE_ARCHITECTURE gaps |
| Browser review loop | DEFERRED_VERIFICATION | no browser in this environment |

Executed: `npx tsc --noEmit -p tsconfig.json` → exit 0 ·
`npm run build:single` → dist/noema.js 273.32 kB (gzip 83.65), css 40.75 kB ·
`python3 -m pytest` → see suite result below.

## Product implementation pass (2026-11-18) — selection provenance, workspace, timeline

Environment: Linux sandbox, no browser, no fastapi. Executed: pytest 932 passed / 37 skipped ·
tsc exit 0 · build:single 285.42 kB · Node tests 20 + 8 + 7.

| Item | Status | Evidence |
|---|---|---|
| Selection provenance endpoint + verdicts | IMPLEMENTED AND TESTED | `core/selection.py`, 19 tests |
| Selection action surface | IMPLEMENTED, UNVERIFIED (render) | `SelectionActions.tsx`, builds |
| Composer seeding / explore-as-prompt | IMPLEMENTED AND TESTED (reducer) | store + ChatView |
| Three arrangements + resizable dock/rail | IMPLEMENTED AND TESTED (logic) | `layoutCore.ts`, 8 tests |
| Layout persistence + reset + keyboard | IMPLEMENTED AND TESTED (persistence) | Node tests |
| Reality timeline | IMPLEMENTED AND TESTED (logic) | `timeline.ts`, 7 tests |
| Temperature control | TESTED | previous pass, still green |
| Tabbed inspector | NOT IMPLEMENTED | five panels in a dock |
| Graph pan/zoom/perf | PARTIAL / UNMEASURED | needs a browser |
| 25 acceptance workflows | NOT EXECUTED | api + browser unavailable |

## Completion pass II (2026-11-18) — inspector tabs, comparison sync, compact layout, keyboard

Executed: pytest 932 passed / 37 skipped · tsc exit 0 · build 292.28 kB · build:single 292.30 kB ·
Node tests 20 + 9 + 7 + 7 + 5 = 48.

| Item | Status | Evidence |
|---|---|---|
| Seven-tab inspector | IMPLEMENTED, render unverified | `Inspector.tsx`; 12 sections, 7 tabs, ARIA tablist |
| Tokens tab over real token history | IMPLEMENTED | `RealityContent` fields |
| Comparison synchronised scrolling | IMPLEMENTED AND TESTED | 5 Node tests on the mapping |
| Compact mobile arrangement | IMPLEMENTED, render unverified | 760px block + `DockToggle` |
| Keyboard layer + reference | IMPLEMENTED AND TESTED | 7 Node tests incl. ownership assertions |
| Graph navigation | PRESENT (pre-existing) | audited, no change needed |
| Mid-sequence fork | NOT IMPLEMENTED (deliberate) | mechanism analysis in `FINAL_SCOPE_AUDIT.md` |

## Completion pass III (2026-11-18) — the manuscript

Executed: pytest **958 passed / 37 skipped** · tsc exit 0 · build 299.85 kB · build:single 299.88 kB.

| Item | Status | Evidence |
|---|---|---|
| Document model, segment authorship, revisions, digest, export | IMPLEMENTED AND TESTED | `core/document.py`, 23 tests |
| Editing generated text drops its token span | IMPLEMENTED AND TESTED | explicit test |
| Reverting to the generated characters restores it | IMPLEMENTED AND TESTED | explicit test |
| Document persistence, atomic write, read-only, corrupted-file reporting | IMPLEMENTED AND TESTED | `store/documents.py` |
| Document API (list/create/get/patch/export) | IMPLEMENTED; route execution BLOCKED (no fastapi) | 3 contract tests |
| Manuscript surface + COMPOSE view | IMPLEMENTED, render unverified | tsc + build |
| Shadow preview UI (`/api/decision/preview`) | NOT IMPLEMENTED — recorded with reason | `docs/OWNERSHIP_REPORT.md` §B |

## Completion pass IV (2026-11-18) — the decision gate

Executed: pytest **967 passed / 37 skipped** · tsc exit 0 · build:single 303.64 kB.

| Item | Status | Evidence |
|---|---|---|
| `GET /api/decision/status` client + surface | IMPLEMENTED AND TESTED (contract) | 9 tests; route execution blocked (no fastapi) |
| `POST /api/decision/preview` client + surface | IMPLEMENTED AND TESTED (contract) | `actionable is False` asserted in shadow/disabled |
| Preview handler proven side-effect free | IMPLEMENTED AND TESTED | static assertion over the handler body |
| Mid-sequence fork | NOT IMPLEMENTED — re-investigated, plan sharpened | `docs/FINAL_SCOPE_AUDIT.md` |
