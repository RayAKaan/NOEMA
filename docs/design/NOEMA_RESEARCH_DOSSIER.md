# Research dossier — actionables

## Provenance, stated plainly

This environment could not fetch the seven primary sources during this pass (no browsing run was
executed against them), so the principle lines below are the **actionables as stated in the
project brief**, mapped onto concrete NOEMA decisions. They are not quoted from the papers, and
this file does not claim to have read them. The *decisions* column is mine and is grounded in the
repository.

| Source | Principle | NOEMA decision | Status |
|---|---|---|---|
| AI Instruments (CHI 2025) | reification, reflection, grounding | a control is only honest if its effect is inspectable: α stays labelled exploratory, and the inspector separates configured / sent / applied / measured | PARTIAL — inspector exists, measured steering ❌ |
| Cursor 3.x | persistent workspace, tiled panes, session nav | writing canvas must stay mounted while instruments change | NOT_IMPLEMENTED (views are exclusive) |
| Claude artifacts | document-first, selection-based modification, version preservation | selection actions operate on the branch, never rewrite the parent | IMPLEMENTED for branch; selection surface ⚠ limited by token provenance |
| Linear refresh | hierarchy, density, reduced noise | one accent, three text steps, no decorative chrome | IMPLEMENTED (measured contrast) |
| TouchDesigner panes | splits, linked panes, layouts | arrangement switching must preserve selection and scroll | NOT_IMPLEMENTED |
| Ableton | macros, ranges, fine adjustment | radial α + numeric entry + reset exists; mapping/range **not** built | PARTIAL |
| Editors / graph / dataviz / a11y / perf | — | keyboard parity, non-colour state, 200/500/2000-node budgets | keyboard partial, perf UNMEASURED |

The single most important line in this dossier: **the brief's warning not to pretend the engine
supports dynamic instruments is the binding constraint.** NOEMA has one intervention kind
(directional α at a chosen layer/stream) and three fan-out axes. Anything that reads as a
"macro" or a "preset" would be a fiction unless it stores real values.
