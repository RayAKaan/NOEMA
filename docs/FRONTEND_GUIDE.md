# NOEMA frontend — install, build and run

The frontend half of NOEMA: a Vite + React + TypeScript client for the FastAPI
inference-control backend in the repository root. It renders the three modes (Chat, Explore,
Graph), the six graph styles, the Inspector, Comparison, intervention controls and the
price-then-execute branching flow.

Everything below was executed on the commits named in `docs/PHASE_0_9_1_REPORT.md`.

---

## 1. Requirements

| Tool | Version used | Notes |
|---|---|---|
| Node | 20.20.2 | Vite 5 needs Node ≥ 18 |
| npm | 10.8.2 | `npm ci` reproduces `web/package-lock.json` exactly |
| Python | 3.13 | backend and the static server use the stdlib only |

No global installs, no CDN, no third-party font origin: the three type families are vendored as
`.woff2` in `web/public/fonts/`.

---

## 2. Install and build

```bash
cd web
npm ci                # exact install from the lockfile
npm run typecheck     # tsc --noEmit; must print nothing
npm run build:single  # → dist/noema.js + dist/noema.css (+ dist/fonts/)
```

`web/dist/` is **not committed** (see `web/.gitignore`). It is generated from `web/src/`, and a
stale bundle in git is how a fixed defect reappears on somebody else's machine. If it is missing,
the static server answers `503` with this exact instruction instead of serving a blank page.

Two build targets, one source tree:

| Command | Output | Served by |
|---|---|---|
| `npm run build:single` | `dist/noema.js` (IIFE, ~216 kB / 68 kB gzip), `dist/noema.css` (~27 kB) | `web/static_server.py` via `web/index.html` |
| `npm run build` | hash-named module build under `dist/assets/` + `dist/manifest.json` | a normal static host (immutable caching) |

---

## 3. Run the backend and the frontend together

Two processes, one origin. The browser only ever talks to the static server, which proxies
`/api/*` to the API.

```bash
# terminal 1 — backend (port 8001)
python3 -m uvicorn api.app:app --host 127.0.0.1 --port 8001

# terminal 2 — frontend (port 8000), after `npm run build:single`
python3 -m web.static_server --port 8000 --api http://127.0.0.1:8001
# → http://127.0.0.1:8000
```

`web/static_server.py` binds `0.0.0.0` by default so a sandbox preview can reach it; pass
`--host 127.0.0.1` to keep it local. It serves **only** `/`, `/index.html`, `/dist/*` and
`/fonts/*`, from an allow-list. A request for `/package.json`, `/src/main.tsx` or a path-traversal
variant is a plain 404 (see §7).

### Development with hot reload

```bash
cd web && npm run dev     # Vite on 0.0.0.0:5173, /api proxied to 127.0.0.1:8001
```

Both modes proxy `/api`, so no CORS configuration is needed either way.

### Isolation

`NOEMA_STORE_DIR` points the backend's persistence elsewhere. The browser suite sets it to a
`tmp_path`, so tests never touch a developer's Realities.

---

## 4. Tests, and what actually passes

```bash
python3 -m pytest tests/ --ignore=tests/browser   # 250 passed, 1 skipped
python3 -m pytest tests/browser                   # 24 passed
cd web && npx tsc --noEmit                        # 0 errors
```

The browser suite starts its own API (`uvicorn` on a free port) and its own static server, and
drives the **built** bundle — the same artifact that ships. It skips cleanly when Playwright or a
Chromium binary is unavailable, so the CPU suite is never broken by a missing browser.

What the 24 browser tests cover, grouped:

* **Function** — capabilities publish what the client needs; one generation renders one card with
  cache/tokens/config/fingerprint; simulated output labelled in the top bar and on every card;
  busy state; plan notice quotes the compiler's decision; two turns, two cards; graph draws and
  the inspector opens; continuation reports reuse/recompute; sibling compare reports
  `differing`/`divergence`; a refusal creates no phantom card; six styles keep an identical
  node-id set; selection survives a mode change; digits do one thing per mode; no horizontal
  overflow at 390 px.
* **Capability honesty** — no creativity/intelligence/attention/semantic control exists; every
  rendered control is a subset of `/api/capabilities`.
* **Accessibility (measured, not asserted from memory)** — every rendered text node ≥ 4.5:1
  against its composited background in all four modes; SVG graph captions ≥ 4.5:1 on the canvas;
  pointer targets ≥ 24×24 (WCAG 2.2 SC 2.5.8) and ≥ 44×44 at phone width; keyboard-only
  generation and mode switching; graph markers reachable by Tab with a visible focus ring and
  Enter-selecting the focused marker; the Explore pane switcher is a real tablist with roving
  tabindex, arrows, Home/End, and preserves state across panes; the four rail marks are four
  distinct drawings at one stroke weight.

Unit tests also assert the static server's allow-list, the 503-on-missing-bundle behaviour, and
that `tokens.css` agrees with `web/design_tokens.py`.

---

## 5. How the six graph styles work

One model, six interpretations. `src/state/realityGraph.ts` turns any `/api/graph/{id}` response
into a single typed `RealityGraph`; every layout is a pure function of that same `GraphNode[]`, so
switching style cannot change the data — a browser test asserts the node-id set is identical
across all six.

| Style | Encodes | How the geometry earns that claim |
|---|---|---|
| Organic | ancestry as branching growth | origin at the crown, depth downward, subtree-proportional angular spread, per-node lean hashed from the id (deterministic) |
| Orbital | depth as radial distance | root at the centre; one dashed ring per generation that actually has nodes |
| Topographical | ancestry as nested contours | one labelled band per real generation (`DEPTH n`), nested per-node contours strongest at the shallowest depth |
| Constellation | relationships as a point field | depth-ordered, subtree-ordered point field, straight recorded edges, no decorative field |
| Architectural | hierarchy as strict rows | one row per generation, one ruled guide per generation, sibling-order-staggered orthogonal elbows |
| Fluid | continuation as flow | continuous curves from the origin, so a shared prefix reads as one line and a divergence as a split |

Rules the renderers obey:

* **No invented structure.** Nothing is drawn for a generation with no nodes; no placeholder
  branches, no decorative "unexplored" paths.
* **Everything means something.** Marker radius and warmth encode measured steering strength
  (`alpha_raw`); the ring encodes selection; contours encode depth. Decorative backdrops that
  implied structure were removed (a 56-dot star field, four sine-shaped flow strokes).
* **Deterministic.** No `Math.random()`; a node's position is a pure function of the graph.
* **Legible at any size.** The canvas measures itself, passes real pixels to the layout, and
  reserves caption clearance (`LABEL_CLEARANCE`) from the caption's own height.

Code: `src/graph/layout.ts` (positions, edge vocabulary, ancestry sets), `src/graph/primitives.tsx`
(marker + per-style backdrop), `src/graph/GraphCanvas.tsx` (one SVG, zoom/pan/fit/keyboard).

---

## 6. API contracts in use

The client uses the backend's **existing** routes with their existing meanings. There is no
`/api/v1` layer, no renamed concept and no fabricated route.

| Route | Method | Purpose |
|---|---|---|
| `/api/health` | GET | connection chip; `simulated` / adapter name |
| `/api/capabilities` | GET | model identity; bounds and supported sets for every control |
| `/api/conversation` | POST | first generation |
| `/api/conversation/{id}` | GET | thread and turn list |
| `/api/reality/{id}` | GET | full document → Inspector, node details, Compare cells |
| `/api/reality/{id}/siblings` | GET | Explore → Siblings |
| `/api/graph/{id}` | GET | the shared graph model |
| `/api/graph` | GET | graph index |
| `/api/compare?a=&b=` | GET | structural diff of two Realities |
| `/api/branch` | POST | price (`dry_run: true`) then execute with the echoed digest |

Wire types are hand-written in `src/types/api.ts` and match the server field-for-field. An absent
field renders as `not provided`, which is visually distinct from an empty value; the UI never
substitutes a default and presents it as a reading.

The Control Surface is generated from `/api/capabilities`, so a layer, stream or alpha bound the
adapter does not support cannot be offered — `mp_out` is shown as *not offered*, not as a disabled
control. A browser test asserts rendered controls ⊆ `/api/capabilities`.

**Refusal path.** `dry_run` returns `kind: reject` with HTTP 200 for a plan the compiler will not
apply. Executing that plan returns 422 `CAPABILITY_UNSUPPORTED` whose detail carries the
compiler's own sentence. The client shows that sentence and creates no node; the server's refusal
record is not drawn as a Reality.

---

## 7. Runtime limitations

* **The model is simulated.** The only adapter is `adapters/fakemodel.py`; the API reports
  `simulated: true`. Nothing here validates the UI against a real model's output.
* **No checkpoints.** `execution.cache.checkpoint_id` is `null` on the fake adapter, so the
  Inspector prints *not provided* and replay availability follows the server.
* **No live steering.** The runtime cannot change an intervention mid-generation, so no such
  control exists.
* **No streaming.** Transport is request/response HTTP; WebSockets are out of scope for this phase.
* **No auth, no multi-tenancy.** One local process, one store directory.
* **Native `<select>` in Compare.** Two labelled pickers; a native control was chosen over a
  custom listbox for keyboard and screen-reader behaviour. It is the plainest visual element in
  the product.
* **Static server is single-purpose.** Allow-listed paths only, no range requests, no compression.
  It exists to serve this client beside the API, not to be a production web server.

---

## 8. Known technical debt

1. `/api/compare` returns differing field *paths* but not per-side values, so Compare fetches both
   Reality documents to fill its table (two extra requests).
2. Graph captions use a fixed 112 px hit/plate width; a label truncates at 22 characters rather
   than wrapping.
3. The type scale is in px, not rem, because the graph renders into an SVG measured in CSS pixels
   and a root font-size change would desynchronise markers from the layout that reserves room for
   them. Consequence: browser text-size preferences act on `.prose` and `.mono-plain` but not on
   the monospace chrome.
4. `web/public/fonts/` is the single source; `web/dist/fonts/` is a build copy of it.
5. No bundle-size or performance budget in CI; the bundle is measured by eye (~68 kB gzip).
6. The selector-based screenshot script is not committed; screenshots are captured ad hoc. A
   committed runner would make the §10 evidence reproducible.
