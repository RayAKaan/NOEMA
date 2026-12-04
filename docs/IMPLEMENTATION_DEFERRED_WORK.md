# Deferred work — the OpenCode handoff ledger

Maintained by the implementing agent. Every item here is work that **is not finished**, in the
sense that no evidence in this repository shows it working. Nothing in this file may be cited as
evidence that a feature works.

**Categories** (used exactly, never mixed):

| Category | Meaning |
|---|---|
| `NOT_IMPLEMENTED` | no code has been written |
| `IMPLEMENTED_UNVERIFIED` | code exists, could not be executed or observed |
| `BLOCKED_EXTERNAL` | needs a resource this environment does not have and must not obtain |
| `DEFERRED_VERIFICATION` | implementation exists; a specific check could not run |
| `COMPLETED` | evidence in this repository confirms it |

Ordinary frontend engineering is **not** `BLOCKED_EXTERNAL`. A missing compiler makes the
*verification* deferred; it does not make the *writing* impossible, and writing it is this
agent's job.

Environment as of the last run: Python 3.13.18, pytest 9.0.3, node v20.20.2. Absent:
`fastapi`, `starlette`, `uvicorn`, `hypothesis`, `pytest-cov`, `ruff`, `mypy`, `playwright`,
`torch`, `transformers`; `web/node_modules`; any TypeScript compiler, bundler or test runner.

---

## DW-01 · FastAPI transport tests
- **Phase / requirement:** 1.12, 1.15 (routes, readiness), also every route added in 1.8–1.14.
- **Feature:** execute `tests/api/`, and the two route-level checks in
  `tests/integration/test_coverage_consistency.py`.
- **Files:** `api/app.py`, `api/services.py`, `api/errors.py`, `tests/api/*.py`.
- **Deferred because:** `fastapi` is not installed and must not be installed by this agent.
- **Status:** `IMPLEMENTED_UNVERIFIED` (route logic is tested framework-free in
  `tests/api/test_services.py` and `tests/unit/test_api_payloads.py`).
- **Requires:** `fastapi`, `httpx` (present), `starlette`.
- **Procedure:** `python -m pip install fastapi uvicorn` in a venv, then
  `python -m pytest tests/api -q`.
- **Acceptance:** `tests/api/test_routes.py` collects and passes; no `importorskip` skip remains.
- **Depends on:** DW-02 (nothing else).
- **Priority:** P0.

## DW-02 · FastAPI-dependent integration tests
- **Phase:** 1.1–1.12.
- **Files:** `tests/integration/test_cache_truth.py`, `tests/integration/test_token_continuation.py`.
- **Status:** `DEFERRED_VERIFICATION` — same cause as DW-01; they skip with an explicit reason.
- **Procedure:** as DW-01, then `python -m pytest tests/integration -q`.
- **Priority:** P0.

## DW-03 · Property tests (Hypothesis)
- **Phase:** 0.9 / 1.17.
- **Files:** `tests/property/*.py`.
- **Status:** `DEFERRED_VERIFICATION`. A seeded fuzz substitute runs today
  (`tests/unit/test_hardening_fuzz.py`, 5 tests), which is *not* the same guarantee.
- **Procedure:** `pip install hypothesis`, then `python -m pytest tests/property -q`.
- **Priority:** P1.

## DW-04 · Browser tests (Playwright)
- **Phase:** 1.9, 1.11, 1.12, 1.16.
- **Files:** `tests/browser/test_ui_browser.py`.
- **Status:** `DEFERRED_VERIFICATION`; the browser runtime is absent.
- **Procedure:** `pip install playwright && playwright install chromium`, `cd web && npm ci`,
  `npm run build`, serve via `tools/noema_serve.py`, then `python -m pytest tests/browser -q`.
- **Priority:** P0 for 1.12's exit criterion (W10 verified by restarting server and browser).

## DW-05 · Frontend typecheck and build
- **Phase:** 1.12, 1.16, and every TSX file written in this project.
- **Files:** all of `web/src/**`. In particular `state/useDeepLink.ts`,
  `state/deepLink.ts`, `components/ConversationsPanel.tsx`, `components/Shell.tsx`,
  `App.tsx`, `styles/app.css`.
- **Status:** `IMPLEMENTED_UNVERIFIED`. No compiler or bundler exists here; `tsc`, `esbuild`,
  `bun` and `deno` are all absent and Node 20.20 rejects `--experimental-strip-types`.
- **Requires:** `cd web && npm ci` (network), then `npm run typecheck` / `npm run build`.
- **Acceptance:** `tsc --noEmit` exits 0; `vite build` produces `web/dist`; the app renders.
- **Known likely fixes:** unused `panelRef` in `ConversationsPanel`, `useMemo` dependency
  warnings, and the `ReturnType<typeof useDeepLink>` annotation in `App.tsx`.
- **Priority:** P0.

## DW-06 · `deepLink.test.ts` execution
- **Phase:** 1.12 (deep links, browser history).
- **Files:** `web/src/state/deepLink.test.ts` (20 cases), guarded structurally by
  `tests/architecture/test_deep_link_machine.py` (10 cases, executed).
- **Status:** `IMPLEMENTED_UNVERIFIED`.
- **Procedure:** the header of the test file contains the exact `tsc` + `node --test` command,
  or add a runner (vitest) and `npm test`.
- **Priority:** P0.

## DW-07 · Steering controls and disclosure (React)
- **Phase:** 1.8. **Status:** `IMPLEMENTED_UNVERIFIED` (was `NOT_IMPLEMENTED`).
  `web/src/components/SteeringPanel.tsx` renders the manifest's `badge` and `disclosure`
  verbatim, separates `synthetic_placeholder` from `measured_artefact`, and shows measurement
  numbers only when the server carries a measurement. `getSteering()` in `web/src/lib/api.ts`.
  Mounted in the Chat side column by `App.tsx`.
- **Executed evidence:** `tests/architecture/test_frontend_integration.py` —
  panel is reachable from `main.tsx`, calls `/api/steering` which exists, and no forbidden claim
  vocabulary appears in any `.ts`/`.tsx` file.
- **Still needs:** a compile and a browser look (DW-05, DW-04).
- **Acceptance:** the alpha slider is labelled with the manifest's `badge` and `disclosure`
  verbatim; no string in the UI asserts a semantic effect.
- **Priority:** P1.

## DW-08 · Streaming UI (progress, stop button)
- **Phase:** 1.9. **Status:** `IMPLEMENTED_UNVERIFIED` (was `NOT_IMPLEMENTED`).
  `streamBranch()` in `api.ts` reads the SSE stream frame by frame (comments included, so
  `streaming_real_tokens` is reported rather than assumed); `state/useBranchStream.ts` holds the
  lifecycle (`idle → starting → running → cancelling → completed|cancelled|failed`) and never
  jumps to "stopped" before the server confirms; `ChatView` gained a "show progress and allow
  stop" toggle that routes generation through the stream, with the token-streaming disclosure
  printed on screen. On completion the Reality is refetched from the store, not trusted from
  the frame.
- **Executed evidence:** `test_streaming_copy_says_it_is_not_token_streaming`,
  `test_the_new_endpoints_are_all_wired_in_the_client`.
- **Still needs:** a real server and a browser; a cancelled-then-refetched Reality has never
  been observed end to end.
- **Acceptance:** with a real server, a stop pressed mid-generation ends in a terminal frame and
  the recorded Reality is not lost.
- **Priority:** P1 after DW-01.

## DW-09 · Fan-out UI ("explore directions")
- **Phase:** 1.10. **Status:** `IMPLEMENTED_UNVERIFIED` (was `NOT_IMPLEMENTED`).
  `components/FanoutPanel.tsx`: explicit axis selection (temperature / alpha / seed), a **priced
  plan shown before execution** (worst case vs budget vs headroom), execution, partial-failure
  display, and per-sibling *compare* and *continue* actions. Mounted in the Explore siblings
  pane via `ExploreFanout`, which reads the same `buildConfig()` the composer would send.
- **Executed evidence:** reachability, endpoint existence, `/api/fanout/plan` and `/api/fanout`
  present in both client and server.
- **Still needs:** a browser run of workflow W4.
- **Acceptance:** W4 in the workflow matrix becomes WORKING in a browser.
- **Priority:** P1.

## DW-10 · Graph filter strip and six-style verification
- **Phase:** 1.11. **Status:** filter strip `IMPLEMENTED_UNVERIFIED` (was `NOT_IMPLEMENTED`);
  six idioms still `IMPLEMENTED_UNVERIFIED` in the browser.
  `components/GraphFilters.tsx`: debounced search, relation and state chips, per-node
  collapse/expand with the server's hidden-child count, and a count label taken from the
  server's own `count_label`. `GraphView` now renders the canvas from the filtered set the
  server returned, so the strip and the canvas cannot disagree.
- **Executed evidence:** `test_the_six_idioms_are_exactly_six` (6 distinct ids), reachability,
  endpoint existence.
- **Still needs:** caption-collision, cursor-relative zoom and the 200-node legibility
  measurement — those are browser measurements and cannot be made here.
- **Acceptance:** a measurement at 200 / 500 / 2 000 nodes with captions legible; the six styles
  render the same node set.
- **Priority:** P1.

## DW-11 · Shadow decision panel
- **Phase:** 1.13. **Status:** `IMPLEMENTED_UNVERIFIED` (was `NOT_IMPLEMENTED`).
  `components/ShadowPanel.tsx`: mode badge, the server's disclosure, an explicit
  "recorded, not applied" line in the markup, per-decision intent/confidence/latency/provider,
  alternatives, and fallback reasons. Off by default; when the mode is `disabled` the panel says
  how to enable recording and that suggestion mode is refused.
- **Executed evidence:** `test_shadow_decisions_are_labelled_as_not_applied` — and the stronger
  check that the component contains no POST/PATCH/DELETE of any kind.
- **Still needs:** a browser look; `NOEMA_DECISION_MODE` should reach the README.
- **Priority:** P2.

## DW-12 · Compare view against real content
- **Phase:** 1.14. **Status:** `IMPLEMENTED_UNVERIFIED` (was `NOT_IMPLEMENTED` in the view).
  `components/ComparisonDetail.tsx` renders the token divergence, the shared prefix, the
  aligned text diff (A-shared / A-only / B-only), deltas grouped by class with an explanation
  per class, the non-comparable reason, and inspect/continue actions for both sides. Mounted
  above the field table in `CompareView`.
- **Executed evidence:** `test_the_ui_never_calls_this_a_better_output` (comments stripped, so
  the check reads rendered copy), endpoint existence.
- **Still needs:** a browser check that the three-pane diff is legible at 390 px.
- **Acceptance:** the view shows where the outputs diverge and which control explains it, and
  refuses to describe a cross-model difference as a behavioural one.
- **Priority:** P1.

## DW-13 · Real token streaming
- **Phase:** 1.9. **Status:** `BLOCKED_EXTERNAL`. `Engine.run` is synchronous; per-token
  streaming needs an adapter with a generation hook **and** a loaded model.
- **Consequence:** the product must keep saying "lifecycle, not tokens" until this exists.

## DW-14 · Measured steering direction
- **Phase:** 1.8. **Status:** `BLOCKED_EXTERNAL`. Needs Phase 1.7 host qualification and
  approved artefacts. Current state is ADR-020: shipped as explicitly exploratory.

## DW-15 · LAYA evaluation
- **Phase:** 1.14. **Status:** `BLOCKED_EXTERNAL`. Needs the qualified host, the 846 MB of
  artefacts and explicit approval. Preflight exists; no measurement has been run.

## DW-16 · Real-model regression tests
- **Phase:** 0.85 onwards. **Status:** `BLOCKED_EXTERNAL` (`torch`, weights). `tests/real/`
  skips with "gpt2 not available locally".

## DW-17 · Windows validation
- **Phase:** all. **Status:** `BLOCKED_EXTERNAL`. Linux behaviour is no evidence of Windows
  behaviour; path handling, file locking and SQLite WAL semantics differ.

## DW-18 · Release and deployment
- **Phase:** 1.15 / 1.18. **Status:** `NOT_IMPLEMENTED` as a *release*: nothing tagged, pushed
  or deployed, and nothing may be. The launcher, backup/restore, readiness and structured logs
  are written and tested; `docs/RELEASE_CHECKLIST.md` records what a release would require.

## DW-21 · Frontend compile, mount and render — **COMPILE AND BUILD DONE (2026-11-18)**

- **Phase:** 1.12/1.16, also 1.8–1.14 panels.
- **Status:** `IMPLEMENTED`, `TESTED` for compile/build/static; `DEFERRED_VERIFICATION` only for
  **browser rendering** and **live API interaction**.
- **What was actually executed** (Linux sandbox, Node v20.20.2, npm 10.8.2, locked deps):
  ```
  cd web && npm ci --no-audit --no-fund      # added 70 packages from package-lock.json, exit 0
  npx tsc --noEmit -p tsconfig.json          # exit 0, no errors
  npm run build                              # 57 modules, 272.39 kB js, 40.75 kB css, exit 0
  npm run build:single                       # dist/noema.js 272696 B, dist/noema.css 40763 B
  npx esbuild tests/deepLink.test.ts --bundle --platform=node --format=esm       --outfile=/tmp/deepLink.test.mjs && node --test /tmp/deepLink.test.mjs
                                             # 20 tests, 20 pass, 0 fail
  python3 -m web.static_server --port 8123   # / 200, /dist/noema.js 200 (272696 B),
                                             # /dist/noema.css 200 (40763 B), font 200,
                                             # /api/health 502 (no fastapi), traversal 404
  ```
- **TypeScript defects found and fixed by the compiler** (6 diagnostics, 0 suppressed):
  1. `lib/api.ts` — **duplicate `getConversation` export** (TS2300): the pre-1.12 turns endpoint
     and the new conversation-summary endpoint shared a name, so the later definition won. The
     turns client is now `getConversationTurns`.
  2. `state/deepLink.ts` (×2) — `LinkSnapshot.origin` missing in the `EMPTY_NEW`-on-load and
     `RESOLVED`/`HIDDEN` branches (TS2741). Both now preserve the origin that produced them,
     which is what decides whether a later `NOT_FOUND` is an error or a silent draft.
  3. `state/deepLink.test.ts` — `node:test` / `node:assert` unresolvable under the app tsconfig
     (TS2307). The test moved to `web/tests/` (a Node test is not application source) and is now
     **executed**, not merely authored.
- **Not done — and cannot be done here:** rendering. There is no browser and no Playwright in
  this environment. **Nothing has been seen on screen.** The static server serves the built
  bundle and every asset it references; whether React mounts without a runtime error is unknown
  until a browser opens it.
- **Remaining procedure (exact):**
  ```
  python3 -m pip install fastapi uvicorn          # requires your approval: not installed here
  python3 tools/noema_serve.py --port 8001        # or: python3 -m web.static_server --port 8000
  # in a browser at http://127.0.0.1:8000 : run the twelve workflows
  ```
- **Acceptance criteria:** the app mounts with no console error; the twelve workflows in
  `docs/IMPLEMENTATION_COMPLETION_LEDGER.md` complete; 200 nodes draw with legible captions; no
  horizontal overflow at 390 px.
- **Priority:** P0 (the only P0 left).

## DW-19 · Load test
- **Phase:** 1.17. **Status:** `IMPLEMENTED`, harness `TESTED`; execution against a server
  `DEFERRED_VERIFICATION` (was `NOT_IMPLEMENTED`).
- **What exists:** `tools/load_test.py` — a stdlib-only harness (no dependency to install) that
  drives `POST /api/branch` at a chosen concurrency, with injectable client and clock so its
  accounting is testable without a server. Percentiles are nearest-rank and reproducible; error
  classes are counted separately from successes; every output carries the label "API and store
  only; not a model benchmark".
- **Executed evidence:** `tests/unit/test_load_test.py` (9 tests) — percentile correctness, error
  accounting, plan validation, an injected-client run, `--plan` touching no network, and an
  unreachable server exiting 3 with a pointer to DW-01 rather than a traceback.
- **Not measured:** throughput, memory growth, checkpoint-store growth, or any behaviour under
  concurrency. Those need a running API.
- **Procedure:** start a server (DW-01), then
  `python3 tools/load_test.py --url http://127.0.0.1:8001 --concurrency 8 --requests 200`.
- **Acceptance:** error rate 0 at the chosen concurrency; p99 recorded; store size before and
  after reported; a second run at 2× concurrency recorded with the same fields.
- **Priority:** P1.

## DW-20 · Ruff and mypy gates
- **Phase:** 1.6.2 (quality gates). **Status:** `DEFERRED_VERIFICATION` — neither tool is
  installed, so the configured gates have not been exercised on this branch.

---

### Skipped test groups (exact, as reported by pytest)

```
tests/real/*                       (12 files, ~20 cases)  torch absent
tests/property/test_*.py           (2 files)              hypothesis absent
tests/api/*.py                     (3 files)              fastapi absent
tests/browser/test_ui_browser.py   (1 file)               playwright absent
tests/integration/test_cache_truth.py, test_token_continuation.py   fastapi absent
tests/integration/test_coverage_consistency.py  (2 of N cases)      fastapi absent
```

---

## Defects found by the source-level audit (this pass)

Found by reading and by `tests/architecture/test_frontend_types.py`, fixed, and now guarded:

| # | Defect | Where | Fix |
|---|---|---|---|
| 1 | `type BranchPayload` imported from `lib/api`, which re-exports nothing (it lives in `types/api`) | `state/useBranchStream.ts` | import from `../types/api` |
| 2 | `state.config.max_new_tokens` — the *wire* name; the store calls it `maxNewTokens` | `ChatView`, `ExploreView` | renamed at both sites |
| 3 | `state.config.guardrail_threshold` — store calls it `guardrail` | `ChatView` | renamed |
| 4 | `state.config.interventions` — no such field on `ControlConfig` | `SteeringPanel` | count comes from `buildConfig().interventions`, the store's own producer |
| 5 | `/api/branch/stream` raised `DuplicateRun` outside any handler → 500 on a double-click | `api/app.py` | caught and mapped to 409 `DUPLICATE_REQUEST` |
| 6 | Six error codes had no HTTP status, so a typed refusal became a 500 | `api/errors.py` | `CACHE_INVALIDATED` 409, `CHECKPOINT_EXPIRED` 410, `CHECKPOINT_INVALID` 409, `INVALID_TRANSITION` 409, `BACKUP_FAILED` 500, `RESTORE_REFUSED` 409 |

Also removed in this pass: an inert, permanently-disabled `GenerationBar` that had been mounted
in ChatView with `payload={null}`. It was deleted rather than left as a decorative control; the
stream UI lives in the composer, where the prompt is.

## DW-22 — complete UI/UX redesign (open)

Phase 0 spec written (`docs/design/`, 7 documents). Not started, in dependency order:

1. Arrangement shell: persistent three-region grid, resizable dividers that do not remount the
   canvas, arrangement in the store **and** in the deep-link snapshot (schema + machine + tests).
2. Library rail promoted from a 72 px icon strip to a 12–15 % region; conversations become a
   region, not a modal.
3. `SelectionActions` + token-provenance check before offering exact-token continuation.
4. Reality timeline (ancestry, branch points, horizontal, no animation).
5. Inspector consolidated into 7 tabs over the five existing panels.
6. Keyboard layer with a text-field focus guard; shortcut reference in-app.
7. Graph zoom/pan/fit and the 200/500/2000-node measurement pass.

Blocked on: a browser for any VERIFIED claim (item 6 of the review loop), and approval for
`fastapi`+`uvicorn` to run the API locally.

## DW-23 — post-implementation verification (open, blocked in this environment)

1. `pip install fastapi uvicorn httpx` → run `tests/api/*` (currently skipped) and exercise
   `POST /api/reality/{id}/selection` for real.
2. Run the 25 workflows in `docs/FINAL_ACCEPTANCE_AUDIT.md` §C in a browser; capture screenshots.
3. Measure the graph at 200/500/2000 nodes.
4. Verify the selection bar and both resize handles by hand (pointer + keyboard).
5. Build the tabbed inspector, graph navigation, comparison sync-scroll, compact mobile layout.

## DW-24 — execution and real-environment verification (open)

Source-level build-out is complete. Remaining: start the API with approved dependencies, run the
25 workflows in a browser, measure the graph at 200/500/2000 nodes, run one screen-reader pass,
and implement mid-sequence fork only if the owner decides it is required (see
`docs/FINAL_SCOPE_AUDIT.md`). Owners: OpenCode for execution, owner for approvals.

## DW-25 — manuscript execution (open)

The document model, its store and its surface exist and are tested at the model level. What has
not happened: the routes have never executed (no `fastapi`), and the surface has never rendered
(no browser). OpenCode should create a document, generate into it, edit a generated segment, and
confirm the marker flips to `edited` and the selection bar stops offering a continuation — that
single sequence exercises the architecture's central claim.

## DW-26 — decision routes and fork (open)

1. Execute `/api/decision/status` and `/api/decision/preview` against a live API; compare a
   `shadow`-mode preview against `core.decision` directly.
2. Mid-sequence fork: the mechanism is now specified (`parent_ids[:N] + appended`, provenance
   `parent_history_truncated`, `fork_at_token = N`). It is gated on one cache test: a truncated
   fork must never reuse a checkpoint beyond N, and must match a fresh run of the same prefix.
