# NOEMA v3 — Selected design direction

Decision: **Direction C — Editorial Research**, with the consequence preview from A and the active-path marker from B.

## 1. Thesis

> NOEMA is a research-grade manuscript where every generated sentence carries its lineage as marginalia. Writing is the primary act; generation is an editorial intervention with visible provenance.

The interface should feel like a working paper, not a dashboard: paper, ink, rules, margin notes, and a quiet apparatus of provenance. The model is present as a source and a state, never as a spectacle.

## 2. User

- Writers, researchers, and editors who care about exact text and provenance.
- Users who read and revise more than they branch, but still need alternatives and comparison.
- Users who want model/runtime detail available without it dominating the page.

## 3. Primary interaction

**Write and annotate in the manuscript.** The user writes in the page, selects a passage or the document end, and generates an insertion. The margin shows the parent, runtime state, and provenance. Branching opens the genealogy appendix; comparison opens the comparison appendix.

## 4. Navigation

- **Manuscript** — the page and margin.
- **Genealogy** — lineage appendix with active path and alternatives.
- **Provenance** — full record for the selected reality.
- **Comparison** — difference-first appendix.
- Global command palette (`Cmd/Ctrl+K`) for navigation, generation, branch, compare, inspect, and settings.
- Settings, help, and search remain available from the top bar and command palette.

Internal route IDs may remain `chat`, `explore`, `graph`, `compare`; user-facing labels are Manuscript, Genealogy, Provenance, Comparison.

## 5. Composition

- Three columns on wide screens: library/outline (232px), manuscript (max 760px reading column), margin (292px).
- Paper-first surface with thin rules and a readable measure of ≤66ch.
- Margin notes align to the segment they describe.
- Generated insertions are tinted paper blocks with a left rule and an explicit state tag.
- No card grid, no full-bleed canvas by default, no dark technical shell.

## 6. Signature element

**Margin provenance.** Each generated segment carries a thin margin rule and a short source note:

> generated from *Opening note* · simulated · 24 tokens

Expanding it reveals the content address, parent chain, generation record, and runtime state. Provenance becomes part of reading, not a separate debug screen.

## 7. Design principles

1. **The page is the product.** The manuscript is always the largest and most legible element.
2. **Provenance is marginalia, not chrome.** It is attached to the text, visible on demand.
3. **Exactness is visible.** Generated text is marked; edited text is marked differently; neither state is hidden.
4. **Advanced detail is one layer down.** Runtime, cache, tokens, and steering live in the margin/provenance appendix, not in the first read.
5. **Generation is an editorial act.** The composer states parent, action, and consequence before committing.
6. **Calm is functional.** No ambient motion, no gradients, no decorative graph. The interface earns trust through restraint.
7. **Keyboard is a first-class path.** Command palette and shortcuts mirror every primary action.
8. **Accessibility is structural.** Focus, contrast, target size, and reduced motion are part of the system, not a late pass.

## 8. What this direction is not

- Not a Notion clone. The token-level provenance, immutable realities, and runtime states are the product.
- Not a chat app. Generation is continuation from a parent, not a reply in a transcript.
- Not a node editor. Genealogy is a reading appendix; the six lenses are optional.
- Not a dark technical dashboard. The paper surface is deliberate.
- Not a decorative editorial theme. Every rule and margin note has a functional meaning.

## 9. Decision record

- Chosen over A because A’s identity was too close to a Linear-like precision tool and its map/inspect surfaces were underfilled.
- Chosen over B because B’s spatial canvas carried the highest mobile/accessibility risk and could obscure reading.
- Refined with A’s consequence preview to make generation consequence explicit.
- Refined with B’s active-path marker to improve orientation in the genealogy appendix.
