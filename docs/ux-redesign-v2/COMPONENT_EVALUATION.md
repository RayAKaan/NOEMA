# Component evaluation

## Adopted / kept
| Candidate | Purpose | Licence | Decision | Why |
|---|---|---|---|---|
| Existing React 18 + Vite + TypeScript + custom CSS | app/runtime | project/MIT ecosystem | Keep | Already integrated; lowest risk; redesign is IA/visual. |
| cmdk (^1.1.1) | command palette | MIT | Keep | Already used; accessible/searchable; no duplicate. |
| lucide-react (^1.88.0) | icons | ISC | Keep | Already used; replace only where clearer labels needed. |
| Existing SVG GraphCanvas | graph/map rendering | in-repo | Keep for now | 6 styles + selection/context menu already wired; React Flow/Cytoscape would risk semantics/weight and require migration. Benchmark: existing passes 6-style browser test and real node counts. |
| react-resizable-panels (candidate) | panel resizing | MIT | Do not adopt now | Current ResizeHandle/layout works; adding dependency adds little. |

## Evaluated, not adopted now
| Candidate | Purpose | Licence | Commercial | Maint. | React/API | Bundle/perf | Verdict |
|---|---|---|---|---|---|---|---|
| shadcn/ui | component patterns | MIT | OK | active | copy-paste/Radix/Tailwind patterns | low runtime but migration cost high | Not adopt wholesale; borrow patterns only. |
| @base-ui/react (MUI Base UI) | accessible primitives | MIT | OK | active | React primitives | moderate | Good future option; not needed for current scope. |
| Adobe React Spectrum | accessible components | Apache-2.0 | OK | active | React, opinionated styling | heavier | Too opinionated/heavy for NOEMA identity. |
| React Flow (xyflow) | node graph UI | MIT | OK | very active | React-first | moderate; DOM nodes | Not adopted: would replace proven SVG 6-style system and risk behavior. |
| Cytoscape.js | graph analysis/render | MIT | OK | active | canvas/DOM lib | moderate-heavy | Not adopted: imperative model mismatches current React/SVG. |
| graphology | graph data structure | MIT | OK | active | framework-agnostic | small | Not needed; backend/store already owns graph. |
| Lexical | rich text editor | MIT | OK | active | React | moderate | Not adopted: manuscript needs immutable generated segments/provenance, not rich-text editing model. |
| Tiptap | rich text editor | MIT (core) | OK | active | React/ProseMirror | moderate | Not adopted: risk to provenance/exact-text semantics. |
| Motion | animation | MIT | OK | active | React | moderate | Not adopted; CSS + reduced-motion sufficient. |
| TanStack Virtual | virtualization | MIT | OK | active | React hooks | small | Not needed at current list sizes. |

## Notes
- No new runtime deps added for this redesign pass. Existing deps reused.
- Graph benchmark decision: keep SVG GraphCanvas because it preserves 6 styles, keyboard selection, hit targets, and real node/edge semantics with zero migration risk.
