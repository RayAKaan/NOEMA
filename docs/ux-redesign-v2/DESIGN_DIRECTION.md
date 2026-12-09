# Design direction

## Chosen direction: "Generative Cartography / Editorial Drafting Table"
A warm dark editorial manuscript surface paired with a lighter-contrast navigational map language. The user writes on paper-like darkness; generation lineage is shown as a map/field with human labels and clear selected path.

## Why this wins
- Makes the core loop legible: Write (manuscript) -> Generate -> Map (branches) -> Inspect/Compare.
- Preserves NOEMA identity (warm charcoal/copper) but removes dashboard-card clutter.
- Supports both everyday users and expert inspection through progressive disclosure.

## Concepts

### Concept A (selected)
- Left rail: brand + Write/Map/Inspect/Compare + current manuscript/library + search/settings/help.
- Write: large manuscript, clear "You wrote"/"Generated continuation" markers, composer explains continuation target, primary Generate button, secondary Branch/Advanced settings.
- Right context panel: selected generation summary + small map preview.
- Map/Inspect/Compare become focused workspaces.
- Pros: best learnability, preserves manuscript centrality, low implementation risk.
- Cons: less radical visually than B.

### Concept B (not selected)
- Light "field notes" aesthetic with stronger document/editor feel.
- Pros: readable, calm.
- Cons: weaker fit with existing dark graph/runtime identity; higher token/CSS churn; risks losing NOEMA's distinctive instrument feel.

## Evaluation (1-5)
| Criterion | A | B |
|---|---:|---:|
| Learnability | 5 | 4 |
| Visual distinctiveness | 4 | 3 |
| Information hierarchy | 5 | 4 |
| Feature accessibility | 5 | 3 |
| Graph usability | 4 | 3 |
| Manuscript readability | 5 | 5 |
| Technical discoverability | 4 | 3 |
| Accessibility | 4 | 4 |
| Implementation risk (lower=better) | 4 | 2 |
| NOEMA identity fit | 5 | 3 |
| **Total** | **45** | **34** |

## Implementation rules from this direction
- Rename visible destinations to Write/Map/Inspect/Compare; keep internal mode IDs.
- Remove duplicate reality lists; keep one library/list pattern.
- Make composer explain target: "Continue from selected generation" vs "Start a new manuscript".
- Move advanced controls behind "Advanced settings" / Inspect sections; keep all capabilities.
- Human labels first; IDs/hashes copyable secondary.
- Keep 6 graph styles, but present as "Map style" with plain descriptions.
- Keep real/simulated/runtime/refusal truth labels.
