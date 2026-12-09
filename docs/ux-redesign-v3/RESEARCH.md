# NOEMA v3 — Research

Status: evidence collected 2026-12-07. This document records what was actually observed, how it was observed, and what it implies for NOEMA. It does not treat marketing copy as product evidence.

## 1. Research questions

1. How do best-in-class tools make a **write → generate → inspect → branch** workflow feel legible without exposing implementation detail first?
2. How do they present **lineage, alternatives, and comparison** without reducing the product to a generic node editor?
3. How do they establish **trust and provenance** for machine-generated material?
4. Which **visual systems** feel precise, editorial, or spatial without collapsing into a generic dark SaaS template?
5. What interaction patterns make advanced power **discoverable but not dominant**?
6. Which patterns survive **keyboard-only use, narrow screens, reduced motion, and high information density**?

## 2. Method and evidence standard

- Public marketing/product pages were fetched with `webfetch` and captured with headless Chrome at 1440×1000.
- Captures are stored in `docs/ux-redesign-v3/research/screenshots/`.
- Observations are limited to what is visible in those captures or in fetched public copy. Logged-in product interiors were not available; no claims are made about private screens.
- Reference libraries were used to understand **pattern vocabulary**, not as proof that a pattern works for NOEMA.
- No reference is presented as a recommendation by itself. Each observation is translated into a NOEMA-specific implication and, where relevant, linked to one of the three directions.
- Screenshot capture command pattern:

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" `
  --headless=new --no-sandbox --disable-gpu --hide-scrollbars `
  --virtual-time-budget=6000 --run-all-compositor-stages-before-draw `
  --window-size=1440,1000 `
  --screenshot="H:\noema\docs\ux-redesign-v3\research\screenshots\<name>.png" "<url>"
```

## 3. Sources actually reviewed

### Product references

| Source | URL | Evidence | Access note |
|---|---|---|---|
| Linear | https://linear.app/ | `screenshots/linear-home.png` | Public home page; dark, dense product framing. |
| Raycast | https://raycast.com/ | `screenshots/raycast-home.png` | Public home page; keyboard-first launcher. |
| Notion | https://www.notion.com/ | `screenshots/notion-home.png` | Public home page; document/workspace framing. |
| Figma | https://www.figma.com/ | `screenshots/figma-home.png` | Public home page; canvas/tool-family framing. |
| Arc | https://arc.net/ | `webfetch` only | Public page currently shows a farewell/sunset notice; Arc is being discontinued on 2026-12-22. Treated as historical reference. |
| Stripe | https://stripe.com/ | `screenshots/stripe-home.png` | Public home page; editorial plus gradient identity. |
| Vercel | https://vercel.com/ | `screenshots/vercel-home.png` | Public home page; black/white precision and geometric mark. |
| Resend | https://resend.com/ | fetched copy only | Capture timed out; not used for visual claims. |
| Obsidian | https://obsidian.md/ | `screenshots/obsidian-home.png` | Public home page; local-first knowledge tool. |
| Excalidraw | https://excalidraw.com/ | `screenshots/excalidraw-home.png` | Live app shell; JS-rendered canvas. |
| AFFiNE | https://affine.pro/ | `screenshots/affine-home.png` | Public home page; docs + whiteboard + database. |

### Reference libraries

| Source | URL | Evidence | Access note |
|---|---|---|---|
| Mobbin | https://mobbin.com/ | `screenshots/mobbin-home.png` | Public landing page; library claims 600,000+ shipped screens. Full library requires account. |
| SaaS UI | https://saasui.design/ | `screenshots/saasui-home.png` | Public landing page; claims 3,942 real UI screenshots across 181 products and 22+ pattern types. Some content gated. |
| Refero | https://refero.design/ | `screenshots/refero-home.png` | Public landing page; AI-era design research framing. Full research requires account. |
| Godly | https://godly.website/ | `screenshots/godly-home.png` | Public gallery; inspiration index. |
| Awwwards | https://www.awwwards.com/ | `screenshots/awwwards-home.png` | Public gallery; awards/editorial inspiration. |

### Existing NOEMA evidence

- Current product screenshots: `docs/screenshots/ux-redesign/01-compose-empty.png`, `02-compose-generated.png`, `03-explore.png`, `04-inspect.png`, `05-compare.png`, `12-advanced-configuration.png`, `23-tablet-layout.png`.
- Prior audit: `docs/ux-redesign-v2/UX_AUDIT.md`.
- Current code reality: React 18 + Vite + TypeScript, custom CSS, SVG graph, `cmdk`, `lucide-react`.

## 4. Findings by research area

### 4.1 First-run comprehension and navigation

**Observed**

- Linear’s public page leads with a compact product frame and issue-density language rather than a generic “AI” claim. Navigation is small, horizontal, and low-chrome.
- Raycast leads with a single promise (“Your shortcut to everything”) and a launcher metaphor. The product story is one surface, not a suite tour.
- Notion leads with a document/workspace metaphor and a large product frame that shows hierarchy, search, and team context.
- Figma leads with a canvas and a family of tools; the canvas is the identity, not a dashboard.
- NOEMA’s current shell exposes mode labels, reality IDs, runtime badges, and control panels simultaneously. Prior audit already found that navigation names and exposed internals make first use hard.

**Implication**

- NOEMA needs a stable four-part model that can be explained in one sentence: **Write, Map, Inspect, Compare**.
- Current internal route IDs may stay (`chat`, `explore`, `graph`, `compare`) but user-facing labels must be plain.
- The first screen should show one primary action and one visible artifact. Advanced runtime, cache, steering, and token detail belong behind progressive disclosure.
- Direction A should use a compact, keyboard-first shell. Direction B should make the map the spatial anchor. Direction C should make the manuscript the anchor.

### 4.2 Composer and generation entry

**Observed**

- Raycast’s entire identity is “one input, immediate result.” The input is visually central and the launcher is framed as fast, ergonomic, reliable.
- Notion places “Search or ask” inside a document/workspace context, making the prompt feel like part of knowledge work rather than a separate chat product.
- Excalidraw puts tools in a centered floating toolbar and keeps the canvas empty until the user acts.
- NOEMA’s current composer is below the manuscript, visually secondary, and surrounded by technical buttons (`REALITY THREAD`, `ALTERNATIVES`, `OPEN FIELD`, `ADVANCED`). The parent is described as “CONTINUE FROM BAC755BD.”

**Implication**

- The composer must be a first-class surface, not a footer afterthought.
- The continuation parent must be described in human terms (“Continuing from the selected passage / the end of this draft / a branch”) with the raw ID available only on demand.
- Generation should preview consequence: what text will be sent, which parent will be continued, whether it will branch or append, and which runtime is real vs simulated.
- Direction A: command-bar composer with inline scope chips. Direction B: composer docked to the canvas with a visible parent node. Direction C: composer embedded in the manuscript margin like an editorial instruction.

### 4.3 Lineage, branching, and alternatives

**Observed**

- Linear’s density works because relationships are encoded in lists, labels, and compact metadata rather than a giant graph.
- Obsidian shows a graph beside a document, but the graph is an auxiliary view; the note remains readable.
- Excalidraw makes spatial relationships direct and manipulable, but it is a drawing tool, not a provenance browser.
- AFFiNE explicitly merges docs, whiteboards, and databases; the promise is “write, draw, plan” in one workspace.
- NOEMA’s current Explore/Inspect graph is technically capable (six styles, pan/zoom, selection) but labels such as “TRAJECTORIES,” “SIBLINGS,” and “OPEN FIELD” are opaque. The graph in the current screenshots is sparse and visually subordinate to chrome.

**Implication**

- NOEMA should not copy a node-editor aesthetic. Lineage is a **reading aid**, not a wiring diagram.
- The map must answer three questions at a glance: where am I, what came before, what else exists from the same parent.
- Alternatives should be shown as comparable continuations, not as an undifferentiated sibling list.
- Direction A: lineage as a compact vertical thread with inline branch markers. Direction B: lineage as a spatial map with a clear active path. Direction C: lineage as marginalia and a collapsible genealogy appendix.
- All directions must preserve the existing six graph styles as optional lenses, not as the default mental model.

### 4.4 Comparison and diff

**Observed**

- Stripe’s public page uses a strong editorial hierarchy: a single claim, a short supporting paragraph, a direct action, then social proof. It does not dump every product capability at once.
- Figma’s canvas framing implies side-by-side comparison by spatial arrangement, but the public page does not show a diff UI.
- NOEMA’s current Compare screen is a dense table of runtime fields, fingerprints, intervention strings, and provenance. It is accurate but reads like a debug report.
- Prior audit: Compare exists but is not naturally discoverable.

**Implication**

- Compare should open with the **human difference** first: same prefix, first divergence, what changed, what stayed identical, and what that means.
- Technical fields should be available in a second layer, grouped by “Output,” “Model/runtime,” “Intervention,” “Cache,” and “Lineage.”
- Comparison must be reachable from selection, multi-select, and command palette, not only from a nav item.
- Direction A: diff as a precise inspector with tabs. Direction B: comparison as two aligned panels on the map. Direction C: comparison as a margin note with a full appendix.

### 4.5 Inspection, provenance, and trust

**Observed**

- Vercel’s public page uses extreme restraint: black field, white type, one geometric mark, short supporting labels. Confidence comes from omission, not ornament.
- Linear’s dark product framing implies precision and speed; detail is present but compressed.
- Notion’s public frame shows a document with inline context and a visible collaborator/activity layer.
- Obsidian foregrounds privacy and local ownership (“private thoughts”), which is a trust claim, not a feature list.
- NOEMA’s current Inspect screen puts identity fields, model IDs, token counts, runtime, control surface, and graph legend on one screen. The user has to parse implementation vocabulary before understanding the state.

**Implication**

- Trust in NOEMA must come from **explicit state distinctions**, not from visual polish alone: real vs simulated, requested vs planned vs sent vs applied vs recorded, immutable vs edited.
- The Inspector should lead with a plain-language summary: what this reality is, where it came from, what produced it, and what is safe to do next.
- Provenance should be copyable and inspectable, but not the first thing a new user sees.
- Direction A: inspector as a precise property sheet. Direction B: inspector as a selection-bound floating panel. Direction C: inspector as footnotes and a provenance appendix.

### 4.6 Canvas and spatial tools

**Observed**

- Figma’s canvas is the product; chrome recedes to thin bars and contextual controls.
- Excalidraw’s live shell uses a centered tool strip, a nearly empty canvas, and minimal persistent chrome. The canvas is legible because the toolset is small.
- AFFiNE promises merged docs, whiteboards, and databases, but its public hero still uses a document frame as the proof object.
- NOEMA’s graph already supports six styles, keyboard selection, context menus, and filters. Replacing it with React Flow/Cytoscape would risk semantics and migration cost.

**Implication**

- Direction B should borrow **canvas calm and direct manipulation**, not Figma’s full tool density.
- The map needs one obvious active path, one clear selected node, and branch markers that read at a glance.
- Keep the existing SVG graph engine; redesign its visual language and surrounding controls.
- Avoid a permanent left toolbar of six graph styles. Style selection belongs in a view menu or inspector.
- Direction B must still work as a reading surface, not only as a diagram.

### 4.7 Document-first editing and reading

**Observed**

- Notion’s product frame shows a page, a sidebar, search, and inline context. The document is the primary object.
- Obsidian shows a note with tags, links, and a graph view beside it. Reading and linking are visually adjacent.
- AFFiNE’s “Write, Draw, Plan” hero puts a document frame under the claim, even though it also sells whiteboards and databases.
- NOEMA’s current manuscript is visually strong (serif title, generous line height) but the rest of the screen undermines it with dense instrumentation.

**Implication**

- Direction C should make the manuscript the primary surface and treat generation as an editorial act.
- Generated segments need clear provenance marks that do not read as debug overlays: a subtle margin rule, a source label, and an inspect affordance.
- Editing a generated segment must visibly change its status from exact tokens to edited text. This is a core trust behavior, not a detail.
- Direction C must avoid becoming a note-taking clone; the model/runtime/provenance layer is what makes it NOEMA.

### 4.8 Visual identity, typography, and color

**Observed**

- Linear: near-black field, low-chroma grays, a single warm accent, tight sans typography, dense but calm.
- Raycast: black field, hot red/pink gradient, oversized geometric sans, one central claim. The gradient is a brand asset, not a UI system.
- Notion: white field, black type, soft gray panels, document photography, restrained color.
- Figma: white field, black type, multicolor brand mark, product-frame imagery.
- Stripe: white field, editorial serif/sans mix, saturated gradient ribbon, precise grid.
- Vercel: black/white, geometric monogram, extreme reduction.
- Obsidian: near-black field, purple accent, humanist sans, serif-ish note title, graph as texture.
- Excalidraw: white canvas, violet accent, hand-drawn visual language, floating tool strip.
- AFFiNE: off-white field, black type, blue accent, document frame.
- Mobbin: white field, black type, colorful app icons embedded in the headline.
- SaaS UI: near-black field, white type, hot pink/red accent, search-first gallery.
- Refero: black field, white serif display, muted gray body, violet accent.
- Godly: white gallery, black type, colorful thumbnails, dense masonry.
- Awwwards: editorial gallery, high image density, small utility chrome.

**Implication**

- NOEMA should not use a generic “AI purple” gradient or a Raycast-style decorative gradient as its product identity.
- A distinctive system can come from **typographic contrast + one functional accent + a strong spatial rule**, not from more color.
- Direction A: warm graphite + pale paper + amber/copper accent; precise sans + serif titles.
- Direction B: cool graphite + mineral teal + chalk; geometric sans + mono annotations.
- Direction C: ink + parchment + oxblood/forest accent; serif body + sans metadata.
- Exact tokens must be defined in `DESIGN_SYSTEM.md`, not inferred from references.

### 4.9 Motion and interaction feedback

**Observed**

- Public marketing pages rarely show interaction states; they show composed stills. This limits direct evidence for motion.
- Excalidraw’s live shell shows immediate tool selection and a stable canvas; the UI does not animate for decoration.
- Raycast’s promise is speed; its visual language implies immediate response.
- NOEMA’s current UI has almost no visible transition language in screenshots; state changes are conveyed by labels and color.

**Implication**

- Motion should communicate **causality**: generation starts, a segment appears, a branch is created, a comparison opens, a panel expands.
- Avoid ambient motion, floating gradients, and decorative parallax in the product.
- Respect `prefers-reduced-motion`; keep all state changes legible without animation.
- Direction A can use fast, spring-like panel transitions. Direction B can use spatial zoom/pan continuity. Direction C can use restrained crossfades and margin reveals.

### 4.10 Responsive and narrow-screen behavior

**Observed**

- Current NOEMA mobile screenshots (`07-compose-390.png`, `08-inspect-390.png`, `20-mobile-compose.png`) show a compressed desktop shell, not a mobile-native information hierarchy.
- Figma/Excalidraw are desktop-first; their public pages do not demonstrate a credible narrow-screen authoring experience.
- Notion’s public frame implies a document-first layout that can collapse navigation.
- Linear’s density would be difficult to preserve on a phone without a different IA.

**Implication**

- Mobile should prioritize one job per screen: write/generate, read lineage, or inspect a selected reality.
- The graph must not be the only way to understand lineage on a phone; provide a list/thread fallback.
- Advanced controls should become full-screen sheets, not squeezed sidebars.
- Comparison on narrow screens should stack differences vertically with a clear “left/right” label.

### 4.11 Keyboard, command, and accessibility

**Observed**

- Raycast is explicitly keyboard-first; the launcher metaphor makes command discovery part of the product.
- Linear’s public framing references keyboard/AI workflows and dense issue navigation.
- NOEMA already has a command palette (`cmdk`) and a shortcut help surface. Prior tests rely on `#compose-input`, `button[aria-label="Inspect"]`, `Go to Compare`, and compare selectors.
- Current screenshots show many small uppercase labels, low-contrast metadata, and icon-only controls.

**Implication**

- Keep and strengthen Cmd/Ctrl+K as the universal entry point for navigation, generation, comparison, and settings.
- Every icon-only control needs an accessible name and a visible tooltip.
- Do not rely on color alone for real/simulated/edited/selected states.
- Minimum target size, visible focus, and reduced-motion behavior must be verified in the prototype and production.
- The HIG reviewer role must audit navigation, focus order, contrast, typography, input, and responsive layout before production sign-off.

## 5. Opportunity map for NOEMA

| Opportunity | Current pain | v3 response |
|---|---|---|
| One-sentence product model | Competing labels and technical chrome | Persistent Write / Map / Inspect / Compare model with plain-language descriptions. |
| Composer as primary | Composer is a footer with cryptic parent label | First-class composer with visible scope, parent, and consequence preview. |
| Lineage as reading aid | Graph is technically rich but semantically opaque | Human-readable lineage summary plus optional graph lenses. |
| Comparison as insight | Compare is a debug table | Difference-first comparison with expandable technical detail. |
| Trust through state | Real/simulated/edited states are buried in labels | Consistent state vocabulary and visual treatment across all surfaces. |
| Progressive disclosure | Advanced controls compete with the main task | Advanced settings in drawers/sheets, with “what will be sent” available on demand. |
| Distinct identity | Dark/orange technical aesthetic is functional but generic | Three evidence-backed directions with different theses, not three skins. |
| Mobile authorship | Desktop shell compressed into 390px | One-job-per-screen mobile flow with list fallback for lineage. |

## 6. Gaps and limitations

- Logged-in Linear, Notion, Figma, Mobbin, SaaS UI, and Refero interiors were not accessible; observations are limited to public pages.
- Arc is being sunset on 2026-12-22; its public page is a farewell notice, so it is used only as a historical reference for spatial/browser-product thinking, not as a live recommendation.
- Resend capture timed out; no visual claims are made.
- Public marketing pages overrepresent hero states and underrepresent error, empty, loading, and dense operational states.
- Exact font families, color tokens, and motion curves were not extracted from reference sites; NOEMA tokens will be defined independently in `DESIGN_SYSTEM.md`.
- Reference libraries are discovery aids, not validated evidence for NOEMA’s specific workflow.

## 7. Research conclusions

1. **Clarity beats density at the first screen.** Linear and Raycast are dense, but each leads with one promise and one surface. NOEMA currently leads with instrumentation.
2. **The manuscript and the composer must be co-primary.** Notion, Obsidian, and AFFiNE all make the document the proof object. NOEMA’s composer is currently subordinate.
3. **Lineage should be readable before it is explorable.** Obsidian’s graph works because the note is still the primary object. NOEMA’s graph should support reading, not replace it.
4. **Trust is a state-design problem.** Vercel and Stripe achieve confidence through restraint; NOEMA must achieve it through explicit real/simulated/edited/provenance states.
5. **A distinctive identity needs a thesis, not a gradient.** The three directions should differ in interaction model and composition, not only color.
6. **Accessibility and keyboard use are product differentiators.** Raycast and Linear demonstrate that power and legibility can coexist; NOEMA already has the command-palette foundation.
