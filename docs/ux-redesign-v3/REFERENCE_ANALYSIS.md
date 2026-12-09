# NOEMA v3 — Reference analysis

Status: analysis of public evidence collected 2026-12-07. Screenshots live in `docs/ux-redesign-v3/research/screenshots/`.

## 1. Purpose

This document compares the reference set against NOEMA’s actual job and records what each reference contributes to the three design directions. It is deliberately skeptical: marketing pages are not product evidence, and a pattern that works for a landing page may fail inside an inference workspace.

## 2. Comparison matrix

| Reference | Primary metaphor | Density | Chrome | Type character | Color strategy | Useful for | Do not copy |
|---|---|---|---|---|---|---|---|
| Linear | Issue tracker / command center | High | Low | Tight grotesk | Near-black + warm accent | Precision, keyboard power, compact metadata | Unreadable small labels; assuming users know the domain. |
| Raycast | Launcher / shortcut | Low | Minimal | Geometric sans | Black + hot gradient | One-input focus, speed, command discovery | Hero gradient inside the product; single-input model for a branching workspace. |
| Notion | Document / shared brain | Medium | Medium | Neutral sans + document type | White + soft gray | Document-first IA, hierarchy, search-to-ask | Generic block-editor aesthetic; hidden provenance. |
| Figma | Canvas / creative tool | High | Contextual | Neutral sans | White + multicolor mark | Spatial canvas, direct manipulation, tool families | Permanent dense toolbar; node-editor lookalike. |
| Arc (historical) | Browser as spatial workspace | Medium | Low | Humanist sans | Soft gradients | Spatial continuity, calm browser chrome | It is sunsetting; do not cite as current best practice. |
| Stripe | Editorial infrastructure | Medium | Low | Serif/sans contrast | White + saturated ribbon | Editorial hierarchy, one-claim hero, trust | Decorative gradient as product identity. |
| Vercel | Precision infrastructure | Low | Minimal | Geometric sans | Black/white | Restraint, strong monogram, confidence through omission | Empty black page with no product proof. |
| Obsidian | Local-first knowledge graph | Medium | Low | Humanist sans/serif | Near-black + purple | Document + graph adjacency, privacy/ownership | Purple accent as default; graph as decoration. |
| Excalidraw | Hand-drawn canvas | Low | Floating | Hand-drawn sans | White + violet | Canvas calm, direct manipulation, minimal persistent chrome | Hand-drawn metaphor for exact token provenance. |
| AFFiNE | Merged docs/whiteboard/db | Medium | Medium | Geometric sans | Off-white + blue | Multi-surface workspace framing, document proof | Claiming three paradigms without a clear primary. |
| Mobbin | Shipped-screen library | High | Low | Bold grotesk | White + embedded color | Pattern vocabulary, real-screen grounding | Treating screenshots as validated UX research. |
| SaaS UI | Pattern gallery | High | Low | Bold grotesk | Dark + hot pink | Pattern taxonomy, search-first browsing | Card-grid gallery inside the product. |
| Refero | AI-era research surface | Low | Low | Display serif | Black + violet | Editorial research tone, task-first prompt | Chat/research UI as the product itself. |
| Godly | Visual inspiration index | High | Low | Neutral | White + colorful thumbnails | Visual ambition, composition variety | Moodboard density without workflow. |
| Awwwards | Awards gallery | High | Low | Editorial | High image density | Craft benchmarks, motion inspiration | Award-bait effects that harm usability. |

## 3. Reference-by-reference analysis

### 3.1 Linear

**What is visible**

- Near-black field, small horizontal navigation, a single product frame, minimal marketing copy.
- Dense interface language: issue rows, labels, activity, keyboard/AI workflow cues.
- Warm accent used sparingly against cool grays.

**Why it works**

- The product looks operational, not decorative. Density is justified by a clear unit of work.
- The chrome recedes because the content has strong hierarchy.
- Keyboard-first framing signals expert speed without requiring the user to understand internals.

**Relevance to NOEMA**

- Direction A should borrow the **compact metadata + strong hierarchy + one accent** approach.
- NOEMA’s unit of work is not an issue; it is a reality/segment. The equivalent of Linear’s issue row is a **reality row** with a human title, a short state, and a lineage hint.
- Do not copy Linear’s tiny uppercase labels. NOEMA has more state distinctions and needs larger, clearer vocabulary.

### 3.2 Raycast

**What is visible**

- Full-bleed black field, oversized central claim, hot red/pink gradient ribbon, one primary download action.
- Product framed as a launcher: one input, extensions, speed.

**Why it works**

- The promise is singular and memorable.
- The gradient is a brand signature, not a UI system.
- The launcher metaphor makes the interaction model obvious before the user sees the product.

**Relevance to NOEMA**

- Direction A can borrow the **one-input focus** and command-first posture.
- NOEMA cannot be a single-input launcher: generation always has a parent, a scope, and a consequence. The composer must show those.
- Do not use a decorative gradient in the product. The accent should encode action/state, not mood.

### 3.3 Notion

**What is visible**

- White field, black display type, a large product frame showing sidebar, page title, search, and inline content.
- Copy frames Notion as a “shared brain” for teams and agents.
- Search/ask is embedded in the workspace, not presented as a separate chat product.

**Why it works**

- The document is the proof object.
- Hierarchy is visible: workspace → page → content → inline action.
- The product feels calm because the page carries the complexity.

**Relevance to NOEMA**

- Direction C should borrow the **document as proof object** and the idea that asking/generating is part of the document context.
- NOEMA’s manuscript should show generated segments, edits, and provenance in-place, not in a separate debug pane.
- Do not copy the generic block-editor aesthetic. NOEMA’s document has token-exact segments and immutable realities; that needs a distinct visual grammar.

### 3.4 Figma

**What is visible**

- White field, black type, multicolor Figma mark, a large central product frame with a canvas-like composition.
- Copy: “Build with the full-stack creative canvas.”
- Navigation exposes product families (design, dev, motion, etc.).

**Why it works**

- The canvas is the identity. The chrome is a frame, not the product.
- Spatial arrangement communicates relationships without a legend.
- The multicolor mark provides recognition without coloring the UI.

**Relevance to NOEMA**

- Direction B should borrow **canvas calm and direct manipulation**.
- NOEMA’s map is not a design canvas; it is a lineage surface. The active path and branch points must be more legible than Figma’s freeform objects.
- Do not copy the permanent toolbar. NOEMA’s graph controls should be contextual and secondary.

### 3.5 Arc (historical)

**What is visible**

- Public page is a farewell/sunset notice; Arc is being discontinued on 2026-12-22.
- Historically, Arc framed the browser as a spatial, calm workspace with strong chrome reduction.

**Why it matters**

- It is a useful historical reference for **spatial continuity** and **calm chrome**, but it is not a current product recommendation.
- A design that depends on Arc-like novelty without operational clarity would be risky.

**Relevance to NOEMA**

- Direction B can borrow the idea of a persistent spatial context, but must not rely on novelty.
- The map must remain legible after the novelty wears off.

### 3.6 Stripe

**What is visible**

- White field, large editorial headline, serif/sans mix, saturated gradient ribbon, precise grid, social proof.
- One claim, one supporting paragraph, one primary action.

**Why it works**

- Editorial hierarchy creates trust.
- The gradient is contained to a brand surface; the UI language remains precise.
- The page does not try to explain every product at once.

**Relevance to NOEMA**

- Direction C can borrow **editorial hierarchy and serif/sans contrast**.
- Direction A can borrow **one-claim discipline** for empty states and onboarding.
- Do not use a gradient ribbon as the product identity. NOEMA’s trust comes from provenance, not atmosphere.

### 3.7 Vercel

**What is visible**

- Black field, white type, a single geometric monogram, short supporting labels, minimal navigation.
- Confidence through omission.

**Why it works**

- The identity is recognizable from one mark and one typeface.
- The page does not compete with the product.

**Relevance to NOEMA**

- Direction A should borrow **restraint and strong monogram/type pairing**.
- NOEMA needs more operational proof than Vercel’s landing page; the product surface must carry the detail.
- Do not make the app a black void with no hierarchy.

### 3.8 Obsidian

**What is visible**

- Near-black field, purple accent, humanist sans, a note editor next to a graph view, tags and links visible.
- Copy: “Sharpen your thinking,” “private thoughts.”

**Why it works**

- The note remains the primary object; the graph is adjacent context.
- Privacy/ownership is a trust claim, not a feature list.
- The graph is visually calm, not a neon node editor.

**Relevance to NOEMA**

- Direction C should borrow **document + graph adjacency** and the idea that lineage is context, not the main event.
- Direction B can borrow the **calm graph texture**.
- Do not copy the purple accent or the local-first positioning; NOEMA’s trust is about immutable realities and exact provenance.

### 3.9 Excalidraw

**What is visible**

- White canvas, centered floating tool strip, minimal persistent chrome, hand-drawn visual language, violet accent.
- The empty state is the canvas itself.

**Why it works**

- The toolset is small and visible; the canvas is uncluttered.
- Direct manipulation is the interaction model.

**Relevance to NOEMA**

- Direction B should borrow **canvas calm and a small, contextual tool strip**.
- NOEMA’s map needs more semantic structure than a freeform canvas: active path, branch points, selected reality, comparison targets.
- Do not use a hand-drawn metaphor for exact token provenance; it would undermine precision.

### 3.10 AFFiNE

**What is visible**

- Off-white field, black display type, blue accent, “Write, Draw, Plan, All at Once. With AI.”
- Product frame shows a document (“This is your Second Brain”).

**Why it works**

- It promises convergence but still shows a document as the proof object.
- The blue accent is functional and consistent.

**Relevance to NOEMA**

- Direction B can borrow the **multi-surface ambition** but must choose a clear primary surface.
- NOEMA’s convergence is not docs + whiteboards + databases; it is writing + generation + lineage + inspection.
- Do not let the product become a bundle of unrelated surfaces.

### 3.11 Mobbin

**What is visible**

- White field, bold headline with embedded app icons, “Where teams and agents find designs that work.”
- Claims 600,000+ shipped screens, new every week.
- Public page is a library landing, not the library itself.

**Why it matters**

- Confirms that real shipped screens are the dominant reference currency.
- The gallery framing is useful for pattern vocabulary, but it is not evidence of usability.

**Relevance to NOEMA**

- Use Mobbin-style real-screen discipline when evaluating NOEMA’s own screens, but do not import the gallery UI.
- NOEMA’s design docs should cite actual product states, not moodboard fragments.

### 3.12 SaaS UI

**What is visible**

- Near-black field, white type, hot pink/red accent, search-first gallery.
- Claims 3,942 real UI screenshots, 181 products, 22+ pattern types, 40+ categories.
- Public page exposes pattern taxonomy (onboarding, pricing, empty states, dashboards, command palettes).

**Why it matters**

- Confirms the value of a **pattern taxonomy** for auditing coverage.
- The search-first gallery is a research tool, not a product pattern for NOEMA.

**Relevance to NOEMA**

- Use the taxonomy to check NOEMA’s state coverage: empty, loading, error, partial, simulated, unavailable, refused, edited.
- Do not build a gallery inside NOEMA.

### 3.13 Refero

**What is visible**

- Black field, display serif, muted gray body, violet accent.
- “Design Research for the AI Era.” A task input with “Research mode,” web apps, iOS apps, styles.
- Public page is a research prompt, not the research library.

**Why it matters**

- Demonstrates an editorial, task-first research tone.
- The serif display + dark field is a strong identity move, but the product is still a search/research surface.

**Relevance to NOEMA**

- Direction C can borrow the **editorial serif display + restrained dark field** for high-level surfaces.
- Do not turn NOEMA into a research chat. The manuscript and lineage are the product.

### 3.14 Godly

**What is visible**

- White gallery, dense masonry of visual websites, small utility chrome, colorful thumbnails.
- The gallery is the product.

**Why it matters**

- Shows how much visual ambition is possible without a complex shell.
- Also shows the risk of moodboard density without workflow.

**Relevance to NOEMA**

- Use Godly for composition and craft benchmarks, not for IA.
- NOEMA’s product surface should be calmer and more task-directed than a gallery.

### 3.15 Awwwards

**What is visible**

- Editorial gallery, high image density, awards framing, small utility chrome.

**Why it matters**

- Confirms that distinctive type, spacing, and motion can create identity.
- Award-bait patterns often harm usability.

**Relevance to NOEMA**

- Borrow craft ambition; reject effects that slow the primary flow.
- NOEMA’s signature element should be functional (lineage/composer/provenance), not decorative.

## 4. Cross-cutting patterns worth adopting

1. **One primary object per screen.** Linear: issue. Notion: page. Figma: canvas. NOEMA: manuscript or selected reality.
2. **Chrome recedes when content has hierarchy.** Use a thin shell, strong type hierarchy, and contextual controls.
3. **One accent, used functionally.** Do not use multiple decorative colors in the product surface.
4. **Progressive disclosure.** Show the human summary first; reveal runtime/cache/token detail on demand.
5. **Keyboard-first entry.** Cmd/Ctrl+K should reach navigation, generation, comparison, and settings.
6. **State vocabulary is part of the visual system.** Real/simulated/edited/selected/refused must be consistent everywhere.
7. **Canvas calm.** If using a spatial surface, keep the toolset small and the active path obvious.
8. **Document proof.** Show the actual artifact, not a generic dashboard.
9. **Editorial hierarchy.** A serif/sans contrast can create identity without extra color.
10. **Restraint builds trust.** Vercel and Stripe show less and earn more confidence; NOEMA should show the right detail at the right time.

## 5. Cross-cutting patterns to reject

- **Generic AI gradient / purple glow.** It signals category, not NOEMA.
- **Decorative node graph.** Lineage must be readable, not a screensaver.
- **Permanent dense toolbar.** It makes the canvas feel like an expert-only tool.
- **Tiny uppercase metadata everywhere.** It looks precise but harms scanning and accessibility.
- **Card-grid dashboard as the primary surface.** NOEMA is a workspace, not a gallery.
- **Chat transcript as the primary model.** NOEMA is not a chat app; generation is continuation over immutable realities.
- **Fake progress or fabricated provenance.** Trust is the product.
- **Hidden advanced controls with no discoverable path.** Power must be findable.
- **Color-only state encoding.** Use label + shape + position as well.
- **Marketing-page effects inside the app.** No parallax, ambient gradients, or award-bait motion in the primary flow.

## 6. Direction mapping

### Direction A — Precision / Native-like

Primary references: Linear, Raycast, Vercel, Stripe (discipline only).

Borrow:
- Compact shell, strong hierarchy, one functional accent.
- Keyboard-first command surface.
- Precise property sheets and diff tabs.
- Restraint in empty and onboarding states.

Avoid:
- Tiny labels, unexplained density, launcher-only mental model.
- Gradient branding inside the product.

### Direction B — Spatial / Instrumental

Primary references: Figma, Excalidraw, AFFiNE, Obsidian (graph adjacency).

Borrow:
- Canvas calm, small contextual tool strip.
- Direct manipulation of lineage nodes.
- Active path and branch markers as the primary spatial grammar.
- Persistent spatial context across selection/inspection.

Avoid:
- Freeform drawing metaphor for exact tokens.
- Permanent toolbar density.
- Node-editor aesthetics with no reading hierarchy.

### Direction C — Editorial / Research

Primary references: Notion, Obsidian, Refero, Stripe (editorial hierarchy).

Borrow:
- Manuscript as the proof object.
- Serif/sans contrast and generous reading measure.
- Marginal provenance and collapsible genealogy.
- Calm, research-grade tone.

Avoid:
- Generic block-editor clone.
- Chat/research UI as the product.
- Hiding the model/runtime layer entirely; NOEMA’s trust depends on it.

## 7. Reference conclusions

- The strongest common lesson is **not** a visual style. It is **one clear primary object plus disciplined disclosure**.
- NOEMA’s identity should come from the relationship between the manuscript, the composer, and the lineage surface — not from a borrowed gradient or card style.
- The three directions are viable because they assign the primary object differently:
  - A: the selected reality / precise operation.
  - B: the spatial lineage / active path.
  - C: the manuscript / editorial record.
- The next step is to define those three directions with full identity tokens and evidence-backed tradeoffs in `CONCEPTS.md`.
