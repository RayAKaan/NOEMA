# Phase 0.9.1 — stabilisation and release readiness

Continues Phase 0.9. Nothing was redesigned or replaced: the three modes, six styles, inspector,
comparison, interventions, branching and price-then-execute flow are the same implementation,
hardened, measured and documented. **No inference code, API contract or route was changed.**

Status vocabulary: **Implemented** / **Tested-and-passing** / **Implemented-but-not-fully-tested** /
**Blocked** / **Not started**.

---

## 1. Commits

| Commit | Contents |
|---|---|
| `55197cc` | Phase 0.9 baseline: the React/TypeScript UI, rewritten browser suite, static-server security fix, `FRONTEND_GUIDE.md` |
| *(this commit)* | Phase 0.9.1: mobile Explore pane switcher, icon set, type scale, accessibility fixes + measured regression tests, updated docs and screenshots |

Branch `phase-0.85-real-model`.

---

## 2. Stage 1 — securing the baseline

Reviewed the whole working tree before committing anything.

* **Branch / HEAD at start:** `phase-0.85-real-model`, `805c332`; the entire frontend was
  uncommitted.
* **Secrets:** scanned `web/src`, `tests/browser`, `docs/*.md` for embedded keys/tokens; none.
  No `.env`, no credential files. There is no authentication in this product by design.
* **Generated artifacts:** `web/dist/` (bundle + a copy of the fonts) is now git-ignored.
  `node_modules/` was already ignored. The five `.woff2` files are 232 kB of binary; there were
  **three** identical copies (`web/fonts/`, `web/public/fonts/`, `web/dist/fonts/`). The
  hand-maintained `web/fonts/` copy is gone — the static server reads Vite's `public/fonts/`
  instead, and the build copies to `dist/`.
* **Lockfile:** `web/package-lock.json`, `lockfileVersion 3`, 142 packages; `npm ls` and
  `npm install --package-lock-only --dry-run` both report a consistent tree.
* **Security defect found and fixed.** `GET /fonts/..%2f..%2fpackage.json` returned
  `web/package.json` with **200** on a server bound to `0.0.0.0`. Nothing escaped `web/` (the
  resolver clamps at the root), but the working tree — manifests, sources, `node_modules` — was
  reachable over a socket. `web/static_server.py` now serves from an **allow-list**
  (`/`, `/index.html`, `/dist/*`, `/fonts/*`), and the resolver refuses any path that escapes the
  document root. Covered by `tests/unit/test_static_server.py`.
* **Failure mode fixed:** a missing bundle used to produce a 404 and therefore a blank page. It is
  now a `503` whose body is the build command.

Verified before committing: `250 passed, 1 skipped` (CPU suite), `24 passed` (browser, grown from
16 by the new accessibility tests), `tsc --noEmit` clean, `build:single` reproducible.

---

## 3. Stage 2 — the four UX gaps

### A. Mobile Explore navigation — Implemented · Tested-and-passing

Three-pane Explore used to stack on a phone, which put the trajectory graph below two card lists.
Only the selected pane now occupies the viewport, chosen from a segmented control
(Conversation · Siblings · Trajectories, each showing its count).

The control is a real `tablist`: roving `tabindex`, arrow keys, `Home`/`End`, `aria-selected`,
`aria-controls` on each panel. It is rendered **only** below 900 px, where the panes are actually
exclusive — at desktop width all three panes are visible and tab semantics would describe an
interface that does not exist. Selection, graph style, loaded Reality documents and scroll state
all survive a pane change (asserted).

Desktop layout is unchanged except that the trajectory column gained width: the compact inspector
is hidden below 1320 px, so its 268 px now goes to the graph rather than to empty space.

### B. Rail icon system — Implemented · Tested-and-passing

The four modes now have four deliberately different marks on one grid (24×24, 2 px inset), one
stroke weight (1.5 at 24 units → ~1.25 px at the 20 px render), round caps, no fills:

* **Chat** — a speech panel whose tail turns; one line of text.
* **Explore** — the thread on the left, its graph on the right, joined by one edge.
* **Graph** — one origin, three descendants, three recorded edges.
* **Compare** — two equal panels either side of a dashed axis.

Previously Explore and Graph were the same three-connected-nodes idea at different sizes, so the
rail could not be told apart at 20 px. A test asserts the four drawings are distinct and the
stroke weight is uniform, and that every button is ≥ 44×44 with an accessible name. Hover,
active (vermilion rail mark + tint) and `:focus-visible` states are defined; the focus ring was
being clipped by the 56 px column and now isn't.

### C. Typography system — Implemented · Tested-and-passing

A documented scale replaced an ad-hoc ladder of 13 distinct literal sizes (7.5–16.5 px):

| Step | Size | Role |
|---|---|---|
| `--fs-micro` | 8.5px | uppercase chrome: rail labels, column heads, keys. Never a sentence. |
| `--fs-label` | 9.5px | chips, small buttons |
| `--fs-data` | 10.5px | `.mono-value`: ids, hashes, alphas, counts |
| `--fs-data-lg` | 12px | inspector values that must be read, not scanned |
| `--fs-ui` | 13px | `.mono-plain`: interface prose, sans |
| `--fs-read` | 14.5px | card prose |
| `--fs-lead` | 15.5px | panel/card headings |
| `--fs-body` | 16.5px | `.prose`: model output, serif |

Every literal `font-size` in `app.css` was folded onto a token; the count of literals is now
**zero**. The floor is 8.5 px and deliberate — it was 7.5 px in the rail and in graph captions,
below the size at which "COMPARE" and "CHAT" separate in greyscale. Text that a reader must
actually read (model output, interface prose, graph captions at 10 px) sits well above the floor.
Newsreader / Inter / IBM Plex Mono are unchanged and still self-hosted.

### D. Accessibility — Implemented · Tested-and-passing (for the measured criteria)

An actual audit, scripted rather than eyeballed, at 1440×900 and 390×844.

**Contrast — 84 distinct failures found, now 0.** The dimmest text step (`--text-ghost`) measured
**2.01:1** and the one above it (`--text-faint`) **3.43:1**; between them they carried the rail's
own labels, column counts, field keys, inspector hints and graph captions. "not provided" — a
state the Inspector exists to distinguish — was **2.69:1**. The primary button's white-on-vermilion
label was **3.64:1**. Public tokens were raised (and `web/design_tokens.py`, the documented source
of truth, updated with them and now asserted against the CSS by a unit test):

| Token | Was | Now | On `--bg` |
|---|---|---|---|
| `--text-ghost` | `#4A423B` | `#847E74` | 4.91:1 |
| `--text-faint` | `#6E645C` | `#8C867C` | 5.48:1 |
| `--refused` (text) | `#B33A2B` | `#CF5B48` | 4.6:1 |
| `--simulated` | `#8C6BA8` | `#9D7FB8` | 5.2:1 |
| `.primary` label | `#fff` | `--bg` | 5.44:1 on the fill |

Graph captions are measured separately against the canvas: 12.77 / 7.48 / 5.58 / 7.04 : 1.

**Touch and pointer targets.** WCAG 2.2 SC 2.5.8 was failing in eight places: ghost action buttons
106×20, layer/stream segments 28×20, range sliders 274×18, the composer checkbox 11×11, the graph
viewport buttons 26×26, the compact style picker 22×22, the notice dismiss 14×14, the rail's
"new" control 32×32. All are now ≥ 24×24 with a pointer, and ≥ 44×44 at phone width (where a
finger is the input). Measured again after the change: zero failures in either configuration.

**Focus.** Every interactive element has `:focus-visible`; graph markers — SVG `<g role="button">`,
which receive no default outline — get an explicit white ring on their own geometry. Keyboard-only
pass verified: Tab reaches the composer, Enter generates, digits switch mode (and switch *style*
inside Graph, asserted in both directions), Tab reaches a marker, Enter selects *that* marker,
`+`/`−` zoom, `0` fits.

**Semantics.** The SVG is `role="group"`, not `role="img"`: Chromium exposes the markers as buttons
through it either way, but the container should not claim to be a picture. Each marker's accessible
name carries id, label, state and steering alpha. Landmarks: `nav` for the rail, `header` for the
top bar, `section`/`aside` per pane, `role="alert"` on notices.

**Reduced motion.** `prefers-reduced-motion: reduce` drives every transition and animation to
1 µs — verified by measurement, not by reading the stylesheet.

**Not done, and not claimed:** no screen-reader session (the tree was inspected via Chromium's
accessibility API, which is not the same thing), no 400 % zoom / reflow audit, no audit of
generated output at length. See §7.

---

## 4. Stage 3 — interaction and failure-state audit

Walked against the real backend (`uvicorn` + `static_server.py`), not a mock.

| # | Walkthrough step | Result |
|---|---|---|
| 1 | First conversation and generation | one Realities card, cache/tokens/config/fingerprint shown, plan notice quotes the compiler |
| 2 | Multiple turns | second card, cache `recomputed @N`, `REPLAY` follows the server |
| 3 | Reality selection and ancestry | marker, card and inspector stay in sync; ancestry highlighted, siblings dimmed but legible |
| 4 | All six styles | identical node-id set, each across its own backdrop; no page errors |
| 5 | Inspector details | every field from `/api/reality/{id}`; `not provided` distinct from empty |
| 6 | Intervention configuration | layer/stream/alpha/guardrail/max-tokens all bounded by `/api/capabilities` |
| 7 | Price before execute | `dry_run` notice shows kind, token counts, digest and the compiler's sentence |
| 8 | Branching and continuation | reuse vs recompute reported from the plan; no success shown before the response |
| 9 | Comparison | `differing_fields`, `same_config`, `divergence_token` from the backend; per-side values from the two Reality documents |
| 10 | Refusals and unavailable capabilities | `kind: reject` + 422 `CAPABILITY_UNSUPPORTED` renders the compiler's own sentence; **no phantom node**; `mp_out` shown as *not offered*, never as a disabled control |
| 11 | Network errors / backend disconnection | with `/api/*` aborted the UI reports **API UNREACHABLE**, keeps the composer disabled, and creates nothing — no console errors, no fabricated data |
| 12 | Empty, loading, long output | empty state explains what will happen; busy `…` → `Generate`; a 64-token output wraps inside the card with the composer pinned |

Two ordering checks specific to this phase: a refused plan leaves the card count unchanged, and the
server's refusal record — which exists in the store with a `reality_id` — is **not** drawn as a
Reality. `simulated` is labelled in the top bar, in every card and in the Inspector, from the wire
value, never inferred.

---

## 5. Tests executed

```
python3 -m pytest tests/ --ignore=tests/browser   → 250 passed, 1 skipped in 40.00s
python3 -m pytest tests/browser                   →  24 passed in 58.01s
cd web && npx tsc --noEmit                        →  0 errors
npm run build:single                              →  noema.js 215.69 kB (67.56 kB gzip)
                                                     noema.css  27 kB
```

Suite growth: backend/unit **244 → 250** (static-server allow-list, 503-on-missing-bundle, design
token agreement); browser **16 → 24** (contrast in all four modes, SVG caption contrast, pointer
targets, phone touch targets, keyboard-only operation, marker focus ring + Enter semantics,
Explore tablist semantics and state preservation, icon-set distinctness).

Every accessibility test recomputes a measurement in the browser. None of them asserts a CSS value
from memory.

---

## 6. Screenshots — `docs/screenshots/`

| File | What it shows |
|---|---|
| `01-chat-empty.png` | empty state before the first generation |
| `02-chat-desktop.png` | three turns; plan notice; Control Surface; Inspector |
| `03-explore-desktop.png` | conversation · siblings · trajectories · inspector |
| `11…16-graph-*.png` | organic, orbital, topographical, constellation, architectural, fluid |
| `21-inspector.png` | selection at depth, ancestry path, execution block |
| `22-comparison.png` | two siblings, `same_config: false`, differing fields with `differs @ N` |
| `23-keyboard-focus.png` | keyboard focus ring on a marker |
| `31-mobile-chat-empty.png`, `32-mobile-chat.png` | phone, empty and with a Reality |
| `33-mobile-explore-conversation.png`, `34-mobile-explore-trajectories.png` | the pane switcher in both positions |
| `35-mobile-graph.png` | phone graph workspace |

---

## 7. Blockers, limitations and what is *not* claimed

1. **No real-model validation.** Every screenshot and every test runs the deterministic fake
   adapter. Layout is driven by graph shape rather than token text, but nobody has looked at this
   UI over a long real trajectory. This phase makes no claim about real-model behaviour.
2. **Accessibility is measured, not certified.** Contrast, target sizes, focus visibility, keyboard
   operation, tab semantics and reduced motion are verified with numbers. Not verified: a
   screen-reader session, 400 % zoom reflow, or long-content reading order with a real AT.
   "WCAG 2.2 AA compliant" is therefore **not** claimed.
3. **Durable GPU checkpoints** — the Inspector reads `checkpoint: not provided` because the fake
   adapter has none. Unchanged from Phase 0.85, and no claim is made.
4. **Live steering, streaming/WebSocket, auth, multi-tenancy, fan-out** — out of scope by
   direction; no control or endpoint pretends otherwise.
5. **`/api/compare`** still returns paths without per-side values, so Compare issues two extra
   requests. A backend improvement, not a frontend defect, and the client substitutes nothing.
6. **The iPhone-class viewport is 390×844 only.** No tablet breakpoint was walked in this phase.

---

## 8. Next recommended phase

**Phase 0.9.2 — real-runtime shadowing, then Phase 1.0 readiness.**

The frontend is now reproducible, tested and measured, and the honest gap is that all of it has
only ever rendered the fake adapter's short outputs. The next phase should:

1. Land the approved GPU run (Phase 0.85's $10 ceiling, still unspent) and replay **this UI**
   against a real adapter: long outputs, real token counts, a real `checkpoint_id` so the Inspector's
   execution block can be exercised, and real steering alphas at the envelope edges.
2. Only then decide whether the Inspector's execution/validation sections need different
   affordances for a real runtime.
3. Defer WebSocket streaming, auth and fan-out until there is a measured need.
