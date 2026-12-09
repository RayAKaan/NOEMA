# NOEMA v3 — Concepts

Status: three competing directions for prototype and review. None is approved yet. Each direction must preserve the same product capabilities; they differ in **primary object, composition, interaction model, and identity**, not in feature coverage.

## 0. Shared product truths

All directions must preserve:

- Immutable Realities, content addressing, exact token histories.
- Server-owned continuation; no client-side faking of generation.
- Parent-child truth, branching, alternatives, comparison.
- Real vs simulated runtime, requested/planned/sent/applied/recorded states.
- Tokenizer compatibility refusal; no silent model/tokenizer mismatch.
- Six graph styles as optional lenses.
- Generation controls, sampling, intervention/steering, cache/checkpoints, provenance, diagnostics.
- Search, command palette, settings, onboarding, export, timeline.
- Keyboard access, reduced motion, responsive layouts, accessible names.
- No fabricated provenance, progress, metrics, or model behavior.

Shared user-facing model: **Write → Generate → Map → Inspect → Compare → Branch → Continue**.

Shared internal route IDs may remain `chat`, `explore`, `graph`, `compare`; labels are user-facing.

---

## Direction A — Precision Instrument

### A1. Thesis

> NOEMA is a calm precision instrument for continuing a thought. Every action shows its parent, scope, and consequence before it happens.

This direction treats NOEMA as a professional tool for exact work: fast, keyboard-first, low-chrome, and confident. It is closer to Linear/Raycast/Vercel than to a document editor. The emotional target is **control without coldness**.

### A2. User

- Researchers, writers, and technical users who generate many continuations and compare them.
- Users who prefer keyboard shortcuts and precise property sheets.
- Users who are comfortable with model/runtime vocabulary but do not want it in their face.

### A3. Primary interaction

**Operate on a selected reality.** The user selects a reality or passage, sees a compact consequence preview, and invokes an operation from the composer/command bar. The selected reality is the primary object; the manuscript is the reading surface; the inspector is the property sheet.

### A4. Navigation

- 64px left rail: Write, Map, Inspect, Compare, plus library/search/settings at the bottom.
- Top context strip: manuscript title, current reality title, real/simulated state, save/export.
- Right inspector: 320px property sheet, collapsible, with tabs for Summary, Provenance, Generation, Tokens, Runtime.
- Command palette is the universal entry point.

### A5. Composition

- Three-zone shell: rail / work column / inspector.
- Work column max-width 840px, centered, with a sticky composer at the bottom.
- Hairline dividers, minimal rounding, no floating cards.
- The composer is visually attached to the work column, not a global footer.
- Empty state is a single instruction and one primary action, not a dashboard.

### A6. Palette

| Token | Hex | Use |
|---|---|---|
| `--a-shell` | `#11100E` | App shell / rail |
| `--a-surface` | `#1A1815` | Panels, composer |
| `--a-raised` | `#24211C` | Hover, selected rows |
| `--a-paper` | `#F4EFE6` | Manuscript reading surface |
| `--a-ink` | `#1B1813` | Primary text on paper |
| `--a-muted` | `#8F887C` | Secondary text |
| `--a-rule` | `#3A352D` | Hairlines |
| `--a-accent` | `#D08A4A` | Primary action / active path |
| `--a-accent-strong` | `#F0A35E` | Hover / focus |
| `--a-real` | `#6FBF9A` | Real runtime |
| `--a-simulated` | `#D9B45B` | Simulated runtime |
| `--a-danger` | `#D96A5C` | Error / refusal |

No gradients in the product. Accent is functional, not atmospheric.

### A7. Typography (licensed, self-hosted)

- **Instrument Sans** — UI, labels, buttons. SIL OFL 1.1.
- **Source Serif 4** — manuscript title and reading text. SIL OFL 1.1.
- **IBM Plex Mono** — IDs, hashes, token counts. SIL OFL 1.1.

Scale: 12 / 13 / 14 / 16 / 20 / 28 / 40. UI labels sentence case; uppercase only for state chips and micro-labels. No 9px text.

### A8. Spacing

Base unit 4px. Scale: 4, 8, 12, 16, 24, 32, 48. Radii: 4 (inputs), 8 (panels), 12 (sheets). No pill-shaped everything.

### A9. Elevation

- Default: 1px hairline border + subtle inner top highlight.
- Overlays: `0 12px 32px rgba(0,0,0,0.35)`.
- No soft card shadows on the main surface.
- Selected state uses border + background + left rule, not shadow.

### A10. Components

- **Consequence preview strip**: parent, scope, operation, runtime state, what will be sent.
- **Reality row**: title, relation, state, token count, lineage hint.
- **Property sheet**: grouped key/value rows with copy affordances.
- **Segmented view tabs**: Summary / Output / Provenance / Generation / Tokens / Runtime.
- **Diff row**: difference-first, expandable technical detail.
- **Command bar**: scope chips, generate action, advanced disclosure.
- **Drawer**: advanced settings, no modal for routine work.
- **Status chip**: icon + label + color; never color alone.
- **Inline notice**: refusal, simulated state, tokenizer mismatch.

### A11. Icons

Lucide React, 16/18px, 1.75 stroke. Icon + label for primary actions; icon-only controls require tooltip and `aria-label`. Use one icon per concept; no decorative icon rows.

### A12. Motion

- 120–180ms ease-out for state changes.
- Panel slide 180ms; no bounce.
- Generation start: immediate inline pulse on the composer, not a full-screen spinner.
- Branch creation: 160ms line draw + row insertion.
- `prefers-reduced-motion`: instant state changes, no transforms.

### A13. Graph language

- Default: vertical lineage thread with branch ticks, not a full-screen node canvas.
- Nodes: small rounded squares; active path copper; alternatives gray; selected node ring.
- Branch points: fork marker with count; hover reveals alternative title.
- Six styles remain available as lenses in a view menu.
- Graph never replaces the reading surface; it can expand into Map view.

### A14. Responsive behavior

- ≥1200px: rail + work column + inspector.
- 900–1199px: rail + work column; inspector becomes overlay sheet.
- <900px: bottom navigation (Write/Map/Inspect/Compare); inspector full-screen sheet; composer sticky above keyboard.
- No horizontal scrolling for primary content.

### A15. Signature element

**The consequence preview.** A single compact strip above the composer that states: “Continue from *selected passage* · append to manuscript · simulated runtime · 24 tokens.” It makes the server-owned, parent-bound nature of generation visible before the user commits.

### A16. Deliberate sacrifice

- Less spatial delight than Direction B.
- Less editorial warmth than Direction C.
- The map is secondary by default; users who think spatially must open it.

---

## Direction B — Spatial Instrument

### B1. Thesis

> NOEMA is a thinking surface where lineage is spatial and the active path is always visible. You do not read a list of realities; you move through a landscape of continuations.

This direction treats NOEMA as an instrument for exploration: the map is the primary object, the composer is docked to the selected node, and comparison happens in space. The emotional target is **orientation and momentum**.

### B2. User

- Visual thinkers who compare branches and want to see the shape of the search.
- Users who generate many alternatives and need to navigate them spatially.
- Users who value direct manipulation over property sheets.

### B3. Primary interaction

**Move through lineage.** The user selects a node on the map, sees the active path, and generates from that node via a docked composer. Branching creates visible forks. Comparison links two nodes with a dashed relation.

### B4. Navigation

- 56px icon rail: Write, Map, Inspect, Compare.
- Top context bar: manuscript title, active path summary, view lens, zoom/fit.
- Bottom composer dock: always attached to the selected node.
- Floating inspector: appears on selection, dismissible.
- Command palette remains global.

### B5. Composition

- Full-bleed canvas with overlays; no permanent three-column frame.
- Left rail is thin; top bar is 48px; bottom dock is 72–96px.
- The active path is the strongest visual line on screen.
- Panels float with 1px borders and backdrop blur; no heavy shadows.
- Empty state is an origin node and one prompt, not a dashboard.

### B6. Palette

| Token | Hex | Use |
|---|---|---|
| `--b-canvas` | `#0B0F10` | Canvas field |
| `--b-grid` | `#131A1B` | Grid / inactive structure |
| `--b-node` | `#1E292B` | Node surface |
| `--b-chalk` | `#E8F0EE` | Primary text |
| `--b-muted` | `#8EA3A0` | Secondary text |
| `--b-rule` | `#2A3637` | Hairlines |
| `--b-accent` | `#4FD1B5` | Active path / primary action |
| `--b-accent-warm` | `#F2C14E` | Selected / comparison |
| `--b-real` | `#8BE0C2` | Real runtime |
| `--b-simulated` | `#F2C14E` | Simulated runtime |
| `--b-danger` | `#FF6B6B` | Error / refusal |

Mineral teal is the navigation color; warm amber is reserved for selection/comparison. No decorative gradients.

### B7. Typography (licensed, self-hosted)

- **Space Grotesk** — UI, node labels, buttons. SIL OFL 1.1.
- **Newsreader** — reading preview and manuscript excerpt. SIL OFL 1.1.
- **IBM Plex Mono** — coordinates, IDs, annotations. SIL OFL 1.1.

Scale: 11 / 12 / 14 / 16 / 20 / 26 / 34. Node labels can be 12–13px but must meet contrast and target-size requirements.

### B8. Spacing

Base unit 4px. Canvas spacing is spatial, not a rigid grid. UI scale: 4, 8, 12, 16, 24, 32. Radii: 2 (nodes), 6 (panels), 10 (dock). Thin geometry; no pill shapes.

### B9. Elevation

- Floating panels: 1px border, backdrop blur, `0 8px 24px rgba(0,0,0,0.28)`.
- Nodes: no shadow; selected node uses a ring + warm accent.
- Active path: 2px line with a subtle glow only on the active segment.
- No stacked cards.

### B10. Components

- **Canvas node**: title, state, token count, branch count, selection ring.
- **Active path**: continuous line from root to current; branch forks visible.
- **Composer dock**: parent chip, scope chips, generate action, advanced disclosure.
- **Floating inspector**: summary first, tabs for provenance/runtime/tokens.
- **View lens menu**: six graph styles, filters, focus mode.
- **Selection tray**: multi-select for compare; shows selected count and actions.
- **Minimap**: optional, low-contrast, bottom-right.
- **Comparison link**: dashed warm line between two nodes.
- **Inline compare panel**: two aligned excerpts with difference markers.

### B11. Icons

Lucide React, 18px, 1.5 stroke. Map-specific controls (zoom, fit, center, lens) use labeled tooltips. No icon-only navigation without accessible names.

### B12. Motion

- 200–280ms spatial continuity for zoom/pan/focus.
- Node focus: scale 1.02 + ring; no bounce.
- Branch creation: line draws from parent to child, 220ms.
- Comparison link: dashed line fades in, 180ms.
- `prefers-reduced-motion`: instant focus changes, no zoom animation.

### B13. Graph language

- Six lenses are first-class but not permanent chrome.
- Default lens: **Thread** (active path with branch ticks).
- Spatial lens: **Constellation** (nodes arranged by lineage depth and branch order).
- Active path: thick teal; alternatives: thin gray; selected: warm ring.
- Branch points: fork glyph with branch count; hover reveals alternative labels.
- Comparison pair: dashed warm link + aligned excerpt panel.
- Graph must remain readable at 20–50 nodes; beyond that, cluster by branch and provide search/filter.

### B14. Responsive behavior

- ≥1100px: full canvas + floating inspector.
- 800–1099px: canvas + bottom dock; inspector sheet.
- <800px: default to **Thread** view (vertical lineage list) with an optional canvas toggle; composer dock full width; comparison stacks vertically.
- The map is never the only way to understand lineage on mobile.

### B15. Signature element

**The active path.** A persistent luminous thread from the root to the current reality, with visible forks. It makes lineage spatial and memorable without turning the product into a node editor.

### B16. Deliberate sacrifice

- More visual complexity than Direction A.
- Harder to make accessible and responsive.
- The manuscript is not the default primary surface; reading requires a mode switch.

---

## Direction C — Editorial Research

### C1. Thesis

> NOEMA is a research-grade manuscript where every generated sentence carries its lineage as marginalia. Writing is the primary act; generation is an editorial intervention with visible provenance.

This direction treats NOEMA as a document-first instrument for close reading and provenance. The emotional target is **trust, authorship, and calm**.

### C2. User

- Writers, researchers, and editors who care about provenance and exact text.
- Users who read and revise more than they branch.
- Users who want the model/runtime layer available but not dominant.

### C3. Primary interaction

**Write and annotate in the manuscript.** The user writes in the page, generates an insertion from a passage or the document end, and reviews provenance in the margin. Branching opens a genealogy appendix rather than replacing the page.

### C4. Navigation

- Left library/outline column (240px): manuscript title, outline, realities, search.
- Center manuscript column (640–720px).
- Right margin column (280px): provenance notes, generation controls, comparison appendix.
- Top breadcrumb: manuscript / section / selected segment.
- Command palette remains global.

### C5. Composition

- Paper-first layout: parchment surface, ink text, thin rules.
- Three columns on wide screens; single column on narrow screens.
- The manuscript is always the largest visual element.
- Margin notes align to the segment they describe.
- No dashboard, no card grid, no full-bleed canvas by default.

### C6. Palette

| Token | Hex | Use |
|---|---|---|
| `--c-paper` | `#F7F2E8` | Manuscript surface |
| `--c-paper-raised` | `#FBF8F1` | Popovers / inserts |
| `--c-ink` | `#1E1B16` | Primary text |
| `--c-muted` | `#6E675C` | Secondary text |
| `--c-rule` | `#D8CDBE` | Rules / borders |
| `--c-oxblood` | `#7A2E2E` | Primary accent / active |
| `--c-forest` | `#2F5D50` | Real runtime / provenance |
| `--c-amber` | `#B7791F` | Simulated / caution |
| `--c-danger` | `#9B2C2C` | Error / refusal |

No gradients. Accent colors are ink-like, not neon.

### C7. Typography (licensed, self-hosted)

- **Newsreader** — manuscript body, titles, display. SIL OFL 1.1.
- **Inter** — UI, labels, navigation. SIL OFL 1.1.
- **JetBrains Mono** — IDs, hashes, metadata. SIL OFL 1.1.

Scale: 12 / 13 / 14 / 16 / 18 / 24 / 34 / 48. Manuscript body 18–19px, line-height 1.6, measure 66ch. Margin notes 13px.

### C8. Spacing

Base unit 4px. Reading rhythm: 8, 12, 16, 24, 32, 48, 64. Radii: 2 (chips), 4 (inputs), 6 (sheets). No large rounded cards.

### C9. Elevation

- Default: no shadow; 1px rules and paper tone.
- Popovers: subtle `0 6px 18px rgba(30,27,22,0.12)`.
- Generated insertions: tinted paper + left rule, not a floating card.
- Selection: oxblood underline/left rule + background tint, not a glow.

### C10. Components

- **Manuscript page**: title, body, generated segments, edited marks.
- **Segment block**: text + provenance affordance in margin.
- **Margin note**: source, relation, runtime state, expandable lineage.
- **Generation insertion**: inline block with “generated” mark and accept/edit/compare actions.
- **Outline tree**: sections and realities.
- **Library row**: manuscript title, last edited, reality count.
- **Comparison appendix**: full diff, collapsed by default.
- **Provenance chip**: real/simulated/edited, icon + label.
- **Footnote expansion**: full lineage for a segment.

### C11. Icons

Lucide React, 16px, 1.5 stroke. Mostly text labels; icons only for familiar actions (search, settings, expand). No decorative icons in the manuscript.

### C12. Motion

- 160–220ms crossfade for mode changes.
- Insertion: 200ms paper tint + margin rule reveal.
- Margin note expansion: 180ms height/opacity.
- No sliding panels except mobile sheets.
- `prefers-reduced-motion`: instant.

### C13. Graph language

- Default: **genealogy appendix** — a vertical rule with small circles for realities, indented branches, and labels.
- Full graph available as an optional “Map” appendix, using the existing six lenses.
- Active segment marked with oxblood rule; alternatives shown as indented siblings.
- The graph is never the default first screen.

### C14. Responsive behavior

- ≥1200px: library + manuscript + margin.
- 900–1199px: library collapses to drawer; margin becomes expandable footnotes.
- <900px: single-column manuscript; provenance inline below each segment; library and compare are full-screen sheets.
- Reading measure remains ≤66ch on all sizes.

### C15. Signature element

**Margin provenance.** Each generated segment carries a thin margin rule and a short source note (“generated from *parent title* · simulated · 24 tokens”) that expands into full lineage. It makes provenance part of reading, not a separate debug screen.

### C16. Deliberate sacrifice

- Less spatial overview than Direction B.
- Less keyboard-command density than Direction A.
- Branching and comparison require an explicit mode switch.

---

## 4. Direction comparison

| Dimension | A — Precision Instrument | B — Spatial Instrument | C — Editorial Research |
|---|---|---|---|
| Primary object | Selected reality | Active path / map | Manuscript |
| Default surface | Work column + inspector | Canvas + dock | Page + margin |
| Emotional target | Control, speed | Orientation, momentum | Trust, authorship |
| Navigation | Rail + context + inspector | Icon rail + floating controls | Library + outline + margin |
| Composer | Command bar | Docked to node | Margin/editorial insertion |
| Lineage default | Vertical thread | Spatial active path | Genealogy appendix |
| Compare | Diff tabs | Linked nodes + aligned excerpts | Comparison appendix |
| Advanced controls | Property sheet + drawer | Floating inspector | Margin disclosure |
| Mobile priority | One job per screen | Thread fallback | Manuscript + inline provenance |
| Distinct risk | Cold / tool-like | Complex / novelty | Slow / document-only |
| Best-fit user | Technical power user | Visual explorer | Writer/researcher |

## 5. Evaluation criteria for prototypes

Each prototype will be reviewed against:

1. **First-run comprehension** — can a new user explain what NOEMA does after 30 seconds?
2. **Primary flow** — Write → Generate → Map → Inspect → Compare → Branch → Continue without dead ends.
3. **Trust** — real/simulated, requested/planned/sent/applied/recorded, exact vs edited are legible.
4. **Provenance** — every generated segment has a discoverable source and lineage.
5. **Power discovery** — advanced controls are findable but not dominant.
6. **Keyboard** — full primary flow reachable without a mouse.
7. **Accessibility** — focus order, contrast, target size, labels, reduced motion.
8. **Responsive** — credible 390px, 768px, 1024px, 1440px behavior.
9. **Identity** — the direction is recognizable without the logo.
10. **Feature retention** — no required capability is lost.

## 6. Non-negotiables across directions

- No fabricated provenance or runtime state.
- No generic AI gradient or decorative node graph.
- No chat-transcript primary model.
- No permanent dense toolbar.
- No color-only state encoding.
- No hidden advanced controls without a discoverable path.
- No feature loss for visual novelty.
- No production migration until one direction passes prototype review.
