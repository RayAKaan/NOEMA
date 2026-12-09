# NOEMA v3 — Information architecture

Direction: Editorial Research. This document defines surfaces, navigation, flows, state, and deep-link behavior. Internal route IDs may stay stable; labels change.

## 1. Product model

**Write → Generate → Map → Inspect → Compare → Branch → Continue**

- **Write** — manuscript, segments, selection.
- **Generate** — parent-bound continuation, append or branch.
- **Map** — genealogy appendix; active path and alternatives.
- **Inspect** — provenance, generation, tokens, runtime.
- **Compare** — difference-first comparison.
- **Branch** — new alternative from a parent without mutating it.
- **Continue** — select a reality and generate from it.

The product is not a chat transcript. Every generation has a parent and a recorded runtime state.

## 2. Surfaces

| Surface | User-facing label | Internal route | Primary job |
|---|---|---|---|
| Manuscript | Manuscript | `chat` | Write, read, select, generate. |
| Genealogy | Genealogy | `graph` / `explore` | Understand lineage and alternatives. |
| Provenance | Provenance | `inspect` | Inspect exact state, parent, generation record. |
| Comparison | Comparison | `compare` | See what differs and why. |
| Command palette | Search / commands | overlay | Navigate and act without the mouse. |
| Settings | Settings | overlay | Density, motion, theme, landing, graph style, widths, shortcuts, runtime, persistence. |
| Help / onboarding | Help | overlay | Tour, shortcuts, state vocabulary. |

Internal mode IDs remain `chat`, `explore`, `graph`, `compare` where tests depend on them. User-facing labels are never `Compose` / `Explore` / `Inspect` / `Compare` in the new shell except where explicitly retained for test compatibility in hidden attributes.

## 3. Shell

### Wide (≥1200px)

```
┌──────────────────────────────────────────────────────────────┐
│ Top bar: mark · Manuscript · Genealogy · Provenance · Compare │
├──────────────┬───────────────────────────────┬───────────────┤
│ Library      │ Manuscript                    │ Margin        │
│ 232px        │ max 760px reading column      │ 292px         │
│ outline      │ page + segments               │ provenance +  │
│ realities    │                               │ composer      │
└──────────────┴───────────────────────────────┴───────────────┘
```

### Medium (900–1199px)

- Library collapses to a drawer.
- Margin remains 260px.
- Manuscript remains the center.

### Narrow (<900px)

- Single column: manuscript.
- Margin becomes inline provenance below each segment.
- Library and appendices become full-screen sheets.
- Composer is sticky above the bottom navigation.
- Top navigation scrolls horizontally; four primary destinations remain reachable.

## 4. Primary flow

### 4.1 Write and generate

1. User opens Manuscript.
2. User writes in the page or selects an existing passage.
3. Margin composer shows the selected parent and consequence preview.
4. User chooses **Generate** (append) or **Branch** (alternative).
5. New segment appears with a generated tag and margin provenance.
6. Selected reality updates to the new reality.

### 4.2 Inspect

1. User clicks a segment's "provenance" affordance.
2. Provenance appendix opens with the selected reality.
3. Summary: what it is, where it came from, what is safe next.
4. Tabs/sections: Record, Active lineage, Generation record, Runtime.
5. Raw IDs and content address are copyable.

### 4.3 Compare

1. User selects two realities from the comparison appendix (or via command/multi-select).
2. Summary shows shared prefix, first divergence, same parent, equal output.
3. Two columns show the text with token/line-aware highlighting.
4. Technical comparison is expandable.
5. Continue from left/right returns to Manuscript with that parent selected.

### 4.4 Branch

1. User selects a segment or reality.
2. User chooses **Branch**.
3. A new alternative is created under the same parent.
4. Genealogy shows the new fork.
5. Original reality is unchanged.

### 4.5 Continue

1. User selects a reality from manuscript, genealogy, provenance, or comparison.
2. User chooses **Continue** / **Generate**.
3. Composer shows the selected parent and consequence.
4. Generation appends/continues from that parent.

## 5. State model

### Reality states

- **Real** — produced by a real runtime and recorded as such.
- **Simulated** — produced by a mock/prototype runtime; never presented as real.
- **Edited** — text changed by the user; no longer exact model tokens.
- **Refused** — generation refused (tokenizer mismatch, capability, safety, etc.).

### Request lifecycle

Always distinguish:

- **Requested** — controls the user asked for.
- **Planned** — what the compiler intends to send.
- **Sent** — what was actually sent.
- **Applied** — what the runtime reports as applied.
- **Recorded** — what is stored in provenance.

Do not collapse these into a single “applied” badge.

### Selection

- One selected reality at a time for manuscript/margin.
- Two compare targets for comparison.
- Selected state is visible in manuscript, genealogy, and provenance.

## 6. Empty, loading, error, and unavailable states

| State | Behavior |
|---|---|
| Empty manuscript | One instruction + one primary action; no dashboard. |
| Generating | Inline composer state + insertion placeholder; no full-screen spinner. |
| No selection | Margin shows “Select a passage to see its provenance.” |
| No alternatives | Genealogy shows “No branches yet” + Branch action. |
| Simulated runtime | Amber label + plain-language explanation. |
| Real runtime unavailable | Explicit notice; no fake fallback. |
| Tokenizer mismatch | Refusal notice + explanation + next step. |
| Compare incomplete | “Select two realities” with pickers. |
| Search empty | “No results” + suggested actions. |
| Deep link invalid | Recover to Manuscript with a notice; do not silently drop the link. |

## 7. Deep links and persistence

- Keep conversation/reality deep links working.
- Restore the selected reality if it exists; otherwise fall back to the manuscript root and show a notice.
- Persist: theme, density, reduced motion preference, margin width, graph style, landing surface, panel widths.
- Do not persist: transient generation state, unsent draft beyond the documented autosave behavior.
- Do not fabricate a restored reality if the ID is missing.

## 8. Command palette

Commands:

- New manuscript
- Generate from selection / document end
- Branch from selection
- Compare selected with…
- Inspect selected
- Open genealogy
- Search realities / passages
- Toggle margin
- Settings
- Help / shortcuts
- Export

The palette must show the same state vocabulary as the rest of the app.

## 9. Navigation rules

- The top bar is the primary surface switcher.
- The library is for manuscript/outline navigation, not primary mode switching.
- The margin is contextual; it follows selection.
- The command palette is global.
- Do not create a fifth primary destination for settings/help; they are overlays.
- Do not expose raw reality IDs as navigation labels.

## 10. Feature placement

| Capability | Placement |
|---|---|
| Manuscript editing | Manuscript center |
| Generation controls | Margin composer + advanced disclosure |
| Reality list | Library / genealogy |
| Alternatives | Genealogy + margin |
| Compare | Comparison appendix |
| Inspect/provenance | Provenance appendix + margin |
| Steering/diagnostics | Provenance > advanced sections |
| Runtime/checkpoints/cache | Provenance > Runtime |
| Search | Command palette + library search |
| Settings | Overlay |
| Onboarding/help | Overlay |
| Export | Top bar / command palette |
| Timeline | Library / manuscript history |
| Six graph styles | Genealogy view menu |
