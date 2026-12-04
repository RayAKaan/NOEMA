# Phase 0.9 — NOEMA UI implementation report

Frontend implementation of the six-style Reality graph workspace against the **existing**
backend. Branch `phase-0.85-real-model`, HEAD `805c332`. All frontend work is **uncommitted**
(see "Working tree" at the end).

Status vocabulary, per the standing instruction: **Implemented** / **Tested-and-passing** /
**Implemented-but-not-fully-tested** / **Blocked** / **Not started**.

---

## 1. Files created / modified

### Created (all new, under `web/`)

| Path | Lines | What it is |
|---|---|---|
| `web/src/types/api.ts` | 356 | Hand-written wire types for every response the UI reads. Field names are the server's own. |
| `web/src/lib/api.ts` | 205 | The single API client: `request<T>`, `ApiError`/`Refusal`, getters, `priceBranch`, `executeBranch`, `runBranch`. |
| `web/src/state/realityGraph.ts` | 418 | The one shared typed graph model + `toRealityGraph()`, `normaliseDetails()`, ancestry/children/siblings helpers. |
| `web/src/state/store.tsx` | 500 | `useReducer` store, `useStore()`, `useSelectedDetails()`. Style, selection and mode survive data reloads. |
| `web/src/components/Shell.tsx` | 197 | Rail, top bar, notices, mode shortcuts. |
| `web/src/components/RealityCard.tsx` | 136 | One Reality: label, state chips, intervention tag, text, cache/tokens/config/fingerprint readouts. |
| `web/src/components/Inspector.tsx` | 302 | Identity / model / configuration / interventions / execution / validation / guardrail / cost, plus the `not provided` vs empty distinction. |
| `web/src/components/ControlSurface.tsx` | 274 | The only intervention controls the backend supports: alpha dial, layer, stream, guardrail, max-new-tokens, plus "what will be sent". |
| `web/src/components/icons.tsx` | 91 | Rail marks. |
| `web/src/graph/layout.ts` | 704 | Six layouts over one `GraphNode[]`, six edge vocabularies, ancestry/alpha weighting. |
| `web/src/graph/primitives.tsx` | 465 | `NodeMarker` + per-style `Backdrop`. |
| `web/src/graph/GraphCanvas.tsx` | 367 | One SVG renderer, zoom/pan/fit/centre, keyboard traversal, the graph bar. |
| `web/src/graph/styles.ts` | 72 | The six-style registry: id, label, symbol, **what it encodes**, description. |
| `web/src/views/ChatView.tsx` | 213 | Calm thread + composer. |
| `web/src/views/ExploreView.tsx` | 150 | Conversation · siblings · trajectories. |
| `web/src/views/GraphView.tsx` | 176 | Immersive graph: style selector, canvas, selection panel. |
| `web/src/views/CompareView.tsx` | 247 | Backend-diffed comparison of two Realities. |
| `web/src/styles/tokens.css` | 161 | Palette, type scale, `.mono` / `.mono-plain` / `.mono-value`, reduced-motion block. |
| `web/src/styles/app.css` | 1246 | All layout and component CSS. |
| `web/src/styles/fonts.css` | 48 | Five self-hosted `@font-face` rules. |
| `web/src/App.tsx`, `src/main.tsx` | 81 / 14 | Mode switch + mount. |
| `web/vite.config.ts`, `vite.single.config.ts` | — | Dev server (proxy `/api` → 127.0.0.1:8001) and the IIFE build the static server loads. |
| `web/tsconfig.json`, `web/package.json` | — | `strict: true`, `noEmit`; Vite 5 / React 18 / TS 5.6. |
| `web/fonts/*.woff2`, `web/public/fonts/*` | — | Newsreader, Inter, IBM Plex Mono — no third-party runtime dependency. |

### Modified

| Path | Change |
|---|---|
| `web/index.html` | Replaced the 1 018-line single-file vanilla UI with a shell that preloads the two display fonts and loads `/dist/noema.css` + `/dist/noema.js`. No Google Fonts. |
| `web/static_server.py` | Unchanged in contract: document root `web/`, proxies `/api/*` upstream, `Cache-Control: no-store`. |
| `tests/browser/test_ui_browser.py` | Rewritten (312 → ~430 lines) for the new UI. 16 tests, all green. |
| `web/design_tokens.py`, `core/`, `api/`, `adapters/` | **Unchanged.** No inference code was touched. |

Total frontend source: **6 423 lines** across 22 files.

---

## 2. Components, by responsibility

Shell / navigation · chat thread + composer · graph workspace · style selector · one renderer
driving six styles · inspector · comparison · intervention controls · API client · shared state.

The renderers consume **one** typed model. `toRealityGraph()` is the only place wire JSON
becomes UI data, so "the layout may change, the data must not" is a property of the code: all
six styles are functions of the same `GraphNode[]` and nothing else.

---

## 3. Six styles over one graph

All six are switchable from Graph (and from Explore's inline picker) and switching preserves
selection, style and loaded details. Each one states what it encodes, and the statement is
checked against `layout.ts` — Organic and Topographical got the most attention:

* **Organic** — origin at the crown, growth downward, subtree-proportional angular spread with a
  stable per-node lean hashed from the id (deterministic, never `Math.random()`).
* **Topographical** — one labelled contour band per **real** generation (`DEPTH 0`, `DEPTH 1`),
  nested depression rings per node, strongest at the shallowest depth.
* **Orbital** — the root at the centre, radial distance = depth, one dashed ring per real depth.
* **Constellation** — a wide point field, straight recorded edges, no decorative star field.
* **Architectural** — strict rows, one ruled guide per real generation, order-staggered elbows.
* **Fluid** — continuous curves from the origin, so a shared prefix reads as one line.

Two things were **removed** during review because they were decoration unrelated to data: the
56-dot "star field" in Constellation (indistinguishable from unexplored nodes) and four
sine-shaped strokes in Fluid (unrelated to any trajectory). The style descriptions were rewritten
to match what the code actually draws.

---

## 4. The 12 interactions (§5)

| # | Interaction | Where | State |
|---|---|---|---|
| 1 | Switch style | Graph selector (1–6), Explore picker | Implemented · Tested-and-passing |
| 2 | Select a Reality | Marker click, keyboard Enter/Space, card click | Implemented · Tested-and-passing |
| 3 | Highlight ancestry | Active path drawn warm/thicker, siblings dimmed (0.62, still legible) | Implemented · Tested-and-passing |
| 4 | Go to parent | Inspector "parent" row + "Continue from here" | Implemented · Tested-and-passing |
| 5 | Inspect configuration | Inspector → Configuration (hash, fingerprint, sampling, seed, max tokens) | Implemented · Tested-and-passing |
| 6 | Inspect interventions | Inspector → Interventions (α, layer, stream, token range, mask digest) | Implemented · Tested-and-passing |
| 7 | Inspect token history | Inspector → Execution (`cache`, `cache from`, steps `top1`/`margin`) + card token counts | Implemented · Tested-and-passing |
| 8 | Branch relationships | Explore → Siblings, `/api/reality/{id}/siblings` | Implemented · Tested-and-passing |
| 9 | Compare siblings | Compare view, `/api/compare` | Implemented · Tested-and-passing |
| 10 | Continue from checkpoint | Composer continuation + Inspector "Continue from here" | Implemented · Tested-and-passing |
| 11 | Zoom / pan | Wheel, drag, `+` / `−`, pointer drag | Implemented · Tested-and-passing |
| 12 | Fit / return to active | `0` fit, `F` centre on selection, `◎` button | Implemented · Tested-and-passing |

Keyboard: `1`–`6` styles in Graph, digits switch mode elsewhere, arrows traverse nodes in
tree order, `+`/`−` zoom, `0` fit, `F` centre, `Enter` open. Focus is visible on every control
including SVG markers (an explicit ring — SVG groups get no default outline).

---

## 5. Endpoints integrated (all real, all verified against the running backend)

| Endpoint | Used for |
|---|---|
| `GET /api/health` | connection chip, `SIMULATED MODEL` / `FAKEMODEL` |
| `GET /api/capabilities` | model identity in the top bar; bounds and supported sets in the Control Surface |
| `POST /api/conversation` | first generation |
| `GET /api/conversation/{id}` | thread, turn list |
| `GET /api/reality/{id}` | full Reality document → Inspector, node details, compare cells |
| `GET /api/reality/{id}/siblings` | Explore → Siblings |
| `GET /api/graph/{id}` | the shared graph model |
| `GET /api/compare?a=&b=` | Compare |
| `POST /api/branch` (dry-run + execute) | priced plan, then branch/replay/continuation |
| `GET /api/graph` | graph index |

**No `/api/v1` layer.** No renames. The five contract routes are used with their existing
meanings, and the two the pasted code assumed (`Bearer` auth, `project.active_generation_id`)
do not exist here and were not invented.

Every visible control maps to a real capability. The Control Surface reads
`/api/capabilities` and renders only what that adapter reports: `supported_layers`,
`supported_streams` (`mp_out` shown as **not offered**, not as a disabled lie),
`alpha_envelope`, `max_repeat_ratio`, `max_new_tokens`. There are **no** creativity, depth,
attention or semantic sliders — a test asserts their absence.

---

## 6. What visual defects were found and fixed

Screenshots were captured, **inspected**, and defects fixed — five rounds:

1. Notice strip overlaid content → moved into normal flow (it also blocked clicks).
2. Graph markers had a 5 px hit area → explicit transparent hit rect spanning dot + caption.
3. Mobile shell had no containment (3 of 4 rail buttons unreachable) → `minmax(0,1fr)` +
   `overflow:hidden`.
4. Floating canvas chrome covered the bottom node row → moved into a `.graph-bar` below the
   drawing; bottom-row clearance derived from the caption height (`LABEL_CLEARANCE`).
5. Reading the six style screenshots found: unreadable captions cut by edges (caption plate),
   grey plates the wrong colour (`--bg` vs the canvas's `--bg-inset`), a caption flipped in the
   wrong direction that printed over the marker, invisible contour/guide strokes, a stray
   matched-pair rectangle in Architectural (elbows landed on one y), and text columns four
   pixels shy of their own metadata. Compare's cells printed 64-char digests into a 330 px
   column; they are now head…tail with `differs @ N`, with the field column width pinned.
6. Mobile: Explore's three panes were squeezed (a Reality card clipped to a 40 px sliver) →
   the stacked panes scroll instead; the desktop trajectory column got 391 → 457 px.

`16 passed` browser suite after every round; the final run is after all of the above.

---

## 7. Tests executed

```
$ python3 -m pytest tests/browser            → 16 passed in 37.28s
$ python3 -m pytest tests/ --ignore=tests/browser → 244 passed in 37.84s
$ npx tsc --noEmit                           → 0 errors
$ npx vite build --config vite.single.config.ts → noema.js 212.61 kB (66.51 kB gzip)
                                                 noema.css 25.84 kB (5.82 kB gzip)
```

Browser tests (real Chromium, real backend, real Vite build): capabilities published; one
generation = one `.reality` card with cache/tokens/config/fingerprint; simulated output labelled
in the top bar *and* on every card; loading state (`…` → `Generate`, composer cleared); plan
notice shows compiler kind (`reuse|recompute|reject`) + token count; two turns = two cards; Graph
draws and the inspector opens; continuation reports reuse/recompute; sibling compare reports
`differing`/`divergence`; a refusal creates no phantom card; **no** creativity/intelligence/
attention/semantic controls; rendered controls ⊆ `/api/capabilities`; the six styles keep an
identical node-id set; selection survives a mode change; digits do one thing per mode; 390 px has
no horizontal overflow.

Screenshots (§10 — 13 files, `docs/screenshots/`): `01-chat-desktop`, `02-explore-desktop`,
`11…16-graph-{organic,orbital,topographical,constellation,architectural,fluid}`, `21-inspector`,
`22-comparison`, `31-mobile-chat`, `32-mobile-graph`, `33-mobile-explore`.

---

## 8. Split status

### Completed (implemented and verified)

* Three modes, six styles over one graph, the 12 interactions, inspector with
  `not provided` ≠ empty, comparison from the backend diff, intervention controls bounded by
  `/api/capabilities`, responsive layout with no horizontal overflow at 390 px, reduced motion,
  keyboard navigation with visible focus.
* Real/simulated distinction: `SIMULATED MODEL` chip, `FAKEMODEL` chip, `SIMULATED` on every
  card, `simulated` from the wire never overridden.
* Failure honesty: a refusal is shown as a refusal and creates no node; `REPLAY unavailable`
  is printed where the backend says replay is unavailable.
* 244 backend + 16 browser tests, `tsc` clean, build reproducible from `web/`.

### Partially completed

* **Mobile Explore** — the stack now scrolls and every pane is legible, but at 390 px the
  trajectory graph sits below two card lists; a segment control above the stack would be
  better. Currently: usable, not ideal.
* **Rail icon marks** — functional and consistent, but they are geometric marks rather than a
  designed icon set; a deliberate set is still owed.
* **Type scale** — the mono micro-label ladder (7.5–10.5 px) is coherent but was tuned by eye
  against screenshots rather than from a fixed scale with a minimum size.
* **`/api/compare` in the UI** — the response carries no per-side values, so the Compare view
  fetches both Reality documents to fill the table. That is two extra requests the endpoint
  could make unnecessary; the client does not invent values, but this is a UI-side workaround.

### Unverified / not done

* **Durable GPU checkpoints** — the Inspector shows `checkpoint: not provided` because the
  fake adapter has none. Nothing here proves the durable-checkpoint path on a real runtime; the
  standing rule (no claim until a real runtime proves it) is respected.
* **Live steering during generation** — no such capability exists in the runtime, so no such
  control is shown. `per_sequence_interventions`/`batch_isolated` are displayed as capability
  facts only.
* **WebSocket transport** — still HTTP only (open item from Phase 0.85).
* **Fan-out / commercial performance** — untouched; still no claim.
* **Real-model visuals** — every screenshot is the fake adapter. Layout is driven by graph
  shape, not token text, but nobody has looked at this UI over a long real trajectory.
* **Accessibility audit beyond keyboard + focus** — no screen-reader session, no contrast
  measurement against WCAG numbers (the palette is a deliberate choice; it has not been
  audited).

---

## 9. Remaining backend dependencies

1. `GET /api/compare` returning per-side field values (would remove two client round-trips).
2. A durable checkpoint id on a real runtime, so `checkpoint` stops reading `not provided`.
3. A streaming/WebSocket transport if token-by-token rendering is wanted.
4. Abort/cancel semantics for a generation (no control is shown, because none exists).

---

## 10. Working tree

Nothing is committed. `git status`:

```
 M tests/browser/test_ui_browser.py      (rewritten for the new UI)
 M web/index.html                        (1 018-line vanilla UI → Vite shell)
?? web/src/ web/package.json web/package-lock.json web/tsconfig.json
?? web/vite.config.ts web/vite.single.config.ts web/fonts/ web/public/ web/dist/
?? docs/screenshots/
```

`node_modules/` and `dist/` are excluded from workspace snapshots: run `npm install` in `web/`,
then `npm run build:single`, before serving. `web/static_server.py` serves `web/` on
`0.0.0.0:8000` and proxies `/api/*` to the API on `127.0.0.1:8001`.

**No GPU spend.** The Phase 0.85 approval request stands unchanged ($10 ceiling, nothing spent).
