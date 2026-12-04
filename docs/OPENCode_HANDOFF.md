# NOEMA — OpenCode handoff

Written 2026-11-18 in the Arena/LM-Arena sandbox (Linux x86_64, Node 20.20.2, npm 10.8.2,
Python 3.13). The owner works on Windows. Everything below is stated as either *executed here*
or *not executed here*; nothing is inferred from a previous report.

## 1. Project overview

NOEMA is a steerable writing-and-exploration instrument over a transformer's residual stream.
Every generation is a **Reality**: an immutable record with its own server-owned token history,
provenance, cache decision, priced plan and executed plan. The interface is a workspace of three
arrangements (COMPOSE / EXPLORE / INSPECT) over one continuous application — not a chat client.

Baseline this archive continues from: branch `phase-0.85-real-model`, commit `38bbfc4`.

## 2. What changed in this pass (summary)

| Area | Change | Status |
|---|---|---|
| Selection provenance (backend) | new `core/selection.py`; `POST /api/reality/{id}/selection`; 19 tests | IMPLEMENTED + TESTED |
| Selection actions (frontend) | `state/selection.ts`, `components/SelectionActions.tsx`, `data-select-source` on the Reality body | IMPLEMENTED + TESTED (compiles/builds; not rendered here) |
| Manuscript document model + store + API | `core/document.py`, `store/documents.py`, `PATCH /api/documents/{id}` | IMPLEMENTED + TESTED (23 tests) |
| Manuscript surface + COMPOSE view | `Manuscript.tsx`, `ComposeView.tsx` | IMPLEMENTED, render unverified |
| Composer seeding | `composerSeed` in the store; "explore as a prompt" path | IMPLEMENTED |
| Workspace arrangements | `state/layoutCore.ts`, `state/layout.ts`, `components/ResizeHandle.tsx`, header switch, Alt+1/2/3 | IMPLEMENTED + TESTED (8 Node tests) |
| Resizable, persisted layout | CSS custom properties on `.shell`; localStorage `noema.layout.v1`; reset | IMPLEMENTED + TESTED |
| Reality timeline | `state/timeline.ts`, `components/RealityTimeline.tsx`, mounted in graph/explore | IMPLEMENTED + TESTED (7 Node tests) |
| Temperature control | added last pass; still present and tested | TESTED |
| Inspector in the field arrangement | graph mode dock renders `Inspector` before `ControlSurface` | IMPLEMENTED |
| Seven-tab inspector | Overview · Provenance · Generation · Steering · Tokens · Cache · Relations, WAI-ARIA tablist, roving tabindex, tab remembered across arrangements | IMPLEMENTED, render unverified |
| Comparison sync scroll | `state/compareScroll.ts` + toggle in `CompareView` | IMPLEMENTED + TESTED (5 tests) |
| Compact mobile arrangement | 760px block: rail → horizontal strip, dock → sheet with `DockToggle` | IMPLEMENTED, render unverified |
| Keyboard layer + in-app reference | `state/shortcuts.ts`, `components/ShortcutHelp.tsx` (`?`, Escape) | IMPLEMENTED + TESTED (7 tests) |

Full file list: `docs/CHANGE_MANIFEST.md`.

## 2b. The manuscript (this pass)

COMPOSE is now a document, not a thread. The architecture:

```
core/document.py        segments, authorship transitions, revisions, digest, export
store/documents.py      one JSON file per document, atomic write, read-only mode
PATCH /api/documents/{id}   append(user|generated) · edit · remove · rename
web/src/state/document.ts   fetch/save queue; server is the authority on attribution
web/src/components/Manuscript.tsx   the continuous surface
web/src/views/ComposeView.tsx       manuscript + generation + optional Reality thread
```

**The rule the whole design turns on:** editing a `generated` segment makes it `edited` and the
server **drops its `token_span`**. The characters are no longer the model's tokens, so no exact
continuation may be offered from them. Typing the original characters back restores `generated`
and the span, because the characters really are the model's again. `append` with
`kind: "generated"` sends only a Reality id — the server copies that Reality's own text and span,
so a client cannot paste text and claim the model wrote it. This is enforced in
`core/document.py` and covered by `tests/unit/test_document_store.py` (23 tests).

## 2c. The decision gate (this pass)

`GET /api/decision/status` and `POST /api/decision/preview` now have clients and a surface
(`components/DecisionPreview.tsx`, rendered inside `ShadowPanel`). The panel shows the
subsystem's mode, policy, provider readiness and fallback from the server's own status payload;
the preview runs one decision cycle over the state the user describes and renders the gate's
verdict and reasons.

Three properties are tested in `tests/architecture/test_decision_preview_contract.py`:
the client sends only fields `DecisionPreviewBody` accepts; the wire keys the panel reads exist
in `Outcome.to_wire()`; and `actionable` is **false** in `shadow` and `disabled` modes. The
handler is asserted, by reading it, to touch no store, engine, attempt log or checkpoint.

## 3. Frontend architecture

```
web/src
  App.tsx              shell: rail, resize handles, workspace by mode, timeline, selection bar
  components/          Shell (rail/topbar/notice/shortcuts), ControlSurface (α + params),
                       SteeringPanel, Inspector, ShadowPanel, FanoutPanel, GraphFilters,
                       ComparisonDetail, RuntimePanel, RealityCard, ConversationsPanel,
                       ResizeHandle, SelectionActions, RealityTimeline, icons
  views/               ComposeView (manuscript), ChatView (Reality thread), ExploreView,
                       GraphView, CompareView
  graph/               GraphCanvas, primitives, layout (6 positioners), styles (6 ids)
  state/               store.tsx (single reducer + async actions), selection.ts, layout.ts,
                       layoutCore.ts (pure), timeline.ts (pure), deepLink.ts, useDeepLink.ts,
                       realityGraph.ts, useBranchStream.ts
  lib/api.ts           every /api client; lib/api.ts also holds ApiError/Refusal
  types/api.ts         wire types
  styles/              tokens.css (mirrors web/design_tokens.py), app.css, fonts.css
```

State model: one `StoreProvider` reducer. `mode` (chat/explore/graph/compare) is the primary
surface; **arrangement** is a persisted layout preset that selects a surface and a dock width.
Selection and context live in the store, so switching cannot lose them.

Build: `npm run build` (hashed assets into `web/dist`) and `npm run build:single` (IIFE
`dist/noema.js` + `dist/noema.css`, which `web/index.html` loads). There is no `dist/index.html`
by design — `tools/noema_serve.py::resolve_static_root()` handles both layouts.

## 4. Backend architecture

`api/app.py` (routes) → `api/services.py` (behaviour) → `core/*` (engine, compiler, continuation,
compare, fanout, runtime, steering, reality, selection) → `store/*` (reality_store, conversations,
attempts, migration, backup) → adapters (`adapters/fakemodel.py`, `adapters/hf_hooks.py`).

### Exact-token guarantees (unchanged, and re-checked)

`core/continuation.py::resolve()` remains the only place a prompt id sequence is built. It
validates identity (model id/revision/tokenizer hash), parent staleness, and context bounds, and
it refuses with a stable code. The new selection endpoint **cannot** weaken this: it never
tokenises the selection and never produces ids. It only decodes ids the store already holds.

### The new endpoint

```
POST /api/reality/{reality_id}/selection
body: { "start": int, "end": int, "text": "<the highlighted string>" }
200:  SelectionVerdict (see core/selection.py)
```

Statuses: `verified_span`, `unaligned`, `text_mismatch`, `out_of_range`, `unverifiable`.
`actions.continue_at_selection` is true only for a verified span that ends on the last token,
because the engine's only exact continuation is an append at the end of a stored sequence.
`actions.fork_at_selection` is always false: `fork_at_token` is recorded on a Reality but no
endpoint accepts it as an input. Do not add a mid-sequence fork without implementing it in
`core/continuation.py` first.

## 5. Parameter inventory (source of truth: `docs/design/NOEMA_PARAMETER_INVENTORY.md`)

Sent on every branch: `alpha`, `layer`, `stream`, `temperature` (`Config.temperature`,
`Ge(ge=0.0)`, **no upper bound**; the UI's 2.00 is the control's limit and says so), `guardrail`
→ `guardrail_threshold`, `maxNewTokens` → `max_new_tokens`.
Not exposed: `top_p` (no field in `BranchConfig`), `seed` (fan-out only).

## 6. Storage

`store/reality_store.py` (one file per Reality, atomic writes), `store/conversations.py`
(summaries, rename/hide/export), `store/attempts.py` (attempt/retry state machine),
`store/migration.py` (schema versions), `store/backup.py` (backup/restore with validation).
Layout preferences are **client-side only** (localStorage) and are not part of the store.

## 7. Build and test instructions

```bash
# python
python3 -m pytest                       # 932 passed, 37 skipped (executed here)
# frontend
cd web && npm ci                        # lockfile unchanged; 70 packages
npx tsc --noEmit -p tsconfig.json       # exit 0 (executed here)
npm run build                           # hashed assets
npm run build:single                    # dist/noema.js + dist/noema.css
# node tests (esbuild is already a devDependency; no new packages)
npx esbuild tests/deepLink.test.ts --bundle --platform=node --format=esm --outfile=/tmp/dl.mjs && node --test /tmp/dl.mjs
npx esbuild tests/layout.test.ts   --bundle --platform=node --format=esm --outfile=/tmp/l.mjs  && node --test /tmp/l.mjs
npx esbuild tests/timeline.test.ts --bundle --platform=node --format=esm --outfile=/tmp/t.mjs  && node --test /tmp/t.mjs
# serve
python3 -m web.static_server --port 8123        # needs the API on :8001 for /api
```

## 8. Environment requirements

* Python 3.11+ (3.13 here), `pydantic` present. **`fastapi`, `starlette`, `uvicorn`,
  `hypothesis`, `torch`, `playwright` are NOT installed in this sandbox**; the API cannot be
  imported here (`ModuleNotFoundError: No module named 'fastapi'`), which is why `tests/api/*`,
  `tests/property/*`, `tests/real/*` and `tests/browser/*` skip (37 skips, all named).
* Node 20+, npm 10+. `npm ci` works offline from the committed lockfile.
* Windows notes: the store uses `pathlib` (no POSIX-only calls); avoid symlinks; the launcher
  accepts both `web` and `web/dist` as the static root; long paths are not used.

## 9. Known limitations and blocked work (explicit)

| Item | State |
|---|---|
| Browser rendering of anything in this pass | **BLOCKED** — no browser in this sandbox |
| The 25 acceptance workflows end-to-end | NOT EXECUTED (needs the API + a browser) |
| Route-level execution of `POST /api/reality/{id}/selection` | NOT EXECUTED (`fastapi` missing); its logic is unit-tested through `core/selection.py` |
| Tabbed inspector | IMPLEMENTED (7 tabs) — not rendered here |
| Graph pan/zoom/fit/keyboard | PRESENT in `graph/GraphCanvas.tsx`; not verified here. Minimap not built. |
| Graph perf at 200/500/2000 nodes | UNMEASURED |
| Comparison synchronized scrolling | NOT VERIFIED |
| Mobile 390px compact arrangement | IMPLEMENTED in source (horizontal rail, dock sheet); not verified |
| Shadow/LAYA | unchanged, still shadow-only, still behind its policy gate |
| Fan-out | unchanged; three axes only (temperature/alpha/seed) |

## 10. Exact remaining actions for OpenCode

1. `pip install fastapi uvicorn httpx` and run `python3 -m pytest tests/api` — the selection and
   document routes are the first things to execute for real.
2. Start the API + `tools/noema_serve.py`, open a browser, and run the 25 workflows in
   `docs/FINAL_ACCEPTANCE_AUDIT.md`. Take the screenshots that do not exist yet.
3. Verify the two new interactions visually: the selection bar (drag-select inside a Reality
   body) and the resize handles (rail and dock, pointer and keyboard).
4. The source-level build-out is now done: inspector tabs, comparison sync, compact layout and
   the keyboard layer all exist. What is left is execution and whatever the browser reveals —
   see `docs/FINAL_SCOPE_AUDIT.md` and `docs/OWNERSHIP_REPORT.md` §B.
5. Do not "fix" the selection endpoint into a tokenising one. Its refusals are the feature.
6. Execute the manuscript end to end: create a document, generate, edit a generated segment and
   confirm the marker flips to `edited` and the selection bar stops offering a continuation.
7. Mid-sequence fork is deliberately absent: `fork_at_selection` is false and
   `docs/FINAL_SCOPE_AUDIT.md` explains the exact engine mechanism that would be needed.
