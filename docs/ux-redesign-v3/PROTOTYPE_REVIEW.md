# NOEMA v3 — Prototype review

Status: review completed against the three prototype directions. Decision: **Direction C — Editorial Research**, refined with two interaction details from the other directions.

Screenshots: `docs/ux-redesign-v3/research/screenshots/prototype-*.png`.

## 1. Review method

Each direction was opened in the prototype lab at 1440×1000 and 390×844. The same mock data and the same primary flow were used:

1. Open the primary surface.
2. Write a continuation prompt.
3. Generate a continuation.
4. Open the map/genealogy.
5. Inspect the selected reality.
6. Compare two realities.
7. Branch from the selected reality.
8. Continue from a selected reality.

Automated checks covered route rendering, generation, map/inspect/compare navigation, branch creation, unnamed buttons, duplicate IDs, visible focus, and mobile horizontal overflow. Visual review covered hierarchy, identity, density, state legibility, and responsive behavior.

## 2. Scorecard

Scores are 1–5. They are comparative, not absolute.

| Criterion | A — Precision | B — Spatial | C — Editorial |
|---|---:|---:|---:|
| First-run comprehension | 4 | 3 | 5 |
| Primary flow continuity | 4 | 4 | 4 |
| Trust / state legibility | 5 | 4 | 5 |
| Provenance discoverability | 4 | 4 | 5 |
| Power discovery | 5 | 4 | 3.5 |
| Keyboard-first use | 5 | 4 | 3.5 |
| Accessibility / focus / targets | 4 | 3 | 4 |
| Responsive credibility | 4 | 3 | 4 |
| Distinct identity | 3.5 | 5 | 5 |
| Feature retention risk | 5 | 4 | 4.5 |
| **Total (50)** | **44.5** | **38** | **43** |

C and A are close. C wins on identity, manuscript-first truth, and provenance. A wins on operational density and keyboard speed. B wins on distinctiveness but carries the highest accessibility and responsive risk.

## 3. Direction A — Precision Instrument

**Strengths**

- The consequence preview is the clearest statement of parent, scope, action, and runtime state in any direction.
- The selected-reality inspector is precise and trustworthy.
- The diff summary is difference-first and readable.
- Keyboard/command posture is credible.
- Production risk is lowest: the layout is closest to the existing shell.

**Weaknesses**

- The map and inspect surfaces are sparse; the shell feels larger than the content.
- It reads as a competent Linear-adjacent tool rather than a NOEMA-specific identity.
- Tertiary metadata is small and low-contrast.
- The manuscript is strong but secondary to the selected-reality operation.

**Screenshot evidence**

- `prototype-a-precision.png` — strong composer/consequence strip; primary action now visible.
- `prototype-precision-map.png` — lineage thread is legible but underfilled.
- `prototype-precision-inspect.png` — summary cards are clear but leave most of the canvas empty.
- `prototype-precision-compare.png` — best technical comparison structure.
- `prototype-precision-mobile.png` — composer now clears the bottom navigation.

**Verdict**

Keep the consequence preview and diff structure as production refinements. Do not select A as the primary direction.

## 4. Direction B — Spatial Instrument

**Strengths**

- The active path is the most memorable spatial idea in the set.
- Direct manipulation of nodes is immediate and satisfying.
- The floating inspector preserves canvas context.
- The dashed comparison link makes the relationship spatial.
- The direction is unmistakably not a generic dashboard.

**Weaknesses**

- At 390px the absolute canvas overflowed horizontally; the thread fallback fixes this but loses spatial richness.
- Selected + compared states compete for the same node border.
- The floating inspector can cover nodes; the canvas needs collision-aware placement in production.
- Small node metadata is hard to read.
- The map can become visually sparse or crowded depending on branch count.
- It is the riskiest direction to make accessible and responsive without a second layout system.

**Screenshot evidence**

- `prototype-b-spatial.png` — active path and node geography are clear after defaulting to map.
- `prototype-spatial-inspect.png` — floating inspector works, but covers the right branch.
- `prototype-spatial-compare.png` — dashed comparison link is effective.
- `prototype-spatial-mobile.png` — thread fallback is legible, but no longer spatial.

**Verdict**

Keep the active-path language as an optional genealogy highlight. Do not select B as the primary direction.

## 5. Direction C — Editorial Research

**Strengths**

- The manuscript is unmistakably the primary object.
- Margin provenance is a genuine signature element: it makes trust part of reading.
- The paper/ink/oxblood palette is distinctive without being decorative.
- Newsreader + Inter + JetBrains Mono create a credible editorial identity.
- Provenance, comparison, and genealogy appendices feel like parts of one document system.
- State labels (written/generated/edited, real/simulated) are legible and consistent.
- The direction preserves the product truth: exact tokens are immutable; edits are marked.

**Weaknesses**

- Power discovery is lower; advanced controls live in the margin and can be missed.
- Keyboard-first use is weaker than A; the command palette is not visually represented.
- On mobile, the composer falls below the manuscript; a sticky “continue” affordance is required.
- Genealogy is sparse with only four realities; production must handle larger trees.
- The word-level diff highlights too much when the first word differs; production should use token/line-level diff.
- The top navigation clips at 390px, though it scrolls.

**Screenshot evidence**

- `prototype-c-editorial.png` — strongest first-run identity; manuscript + margin provenance.
- `prototype-editorial-map.png` — calm genealogy appendix; needs scale handling.
- `prototype-editorial-inspect.png` — provenance record reads like a research document.
- `prototype-editorial-compare.png` — comparison appendix is readable; diff granularity needs work.
- `prototype-editorial-mobile.png` — reading is strong; generation action is below the fold.

**Verdict**

**Selected.** Direction C has the clearest NOEMA-specific thesis and the strongest trust story. It needs the following refinements before production.

## 6. Selected direction and refinements

### Primary decision

Adopt **Direction C — Editorial Research** as the production direction.

The product remains manuscript-first: writing, generation, provenance, and comparison are all parts of one research record. The visual system moves from the current dark technical shell to a paper/ink editorial system with a margin provenance apparatus.

### Refinements adopted from other directions

1. **Consequence preview from A.** Add a compact “Continue from / Action / Runtime / Tokens” strip above the margin composer. This fixes C’s biggest weakness: generation consequence was implicit.
2. **Active-path language from B.** In the genealogy appendix, mark the active path with a stronger rule and show alternatives as indented branches. This improves orientation without turning the manuscript into a canvas.

These are refinements to C’s primary object, not a merge of A/B/C into an incoherent hybrid.

### Required production fixes

- Sticky “Continue from this passage” affordance on mobile.
- Token-aware or line-aware diff instead of naive word diff.
- Collapsible margin panel with a visible “Provenance” tab.
- Command palette entry for every primary action (generate, branch, compare, inspect, map).
- Contrast audit for tertiary metadata.
- Larger genealogy handling: virtualize or cluster beyond ~50 realities.
- Preserve all existing test selectors and backend contracts.

## 7. Decision rationale

- NOEMA’s product truth is a manuscript over immutable realities, not a chat transcript or a node editor.
- Direction C makes that truth visible on first load: the page is the product, and provenance is attached to the text.
- Direction A’s precision is valuable but can be absorbed as interaction discipline; its identity is not distinctive enough.
- Direction B’s spatial model is memorable but risky; its best idea (active path) can be retained as an appendix behavior.
- Direction C offers the best balance of identity, trust, accessibility, and production feasibility.

## 8. Open questions for production

- Should the margin be always visible on ≥1200px, or user-collapsible with a persisted preference?
- Should generation insert inline at the selection or append to the document end by default? The brief requires both; the default must be explicit.
- How should the six graph lenses be presented inside the genealogy appendix without turning it into a canvas-first product?
- What is the mobile generation entry point: sticky bar, floating action, or margin sheet?
- Which existing dark-theme components can be restyled versus requiring structural changes?

These are implementation decisions, not reasons to reopen the direction.
