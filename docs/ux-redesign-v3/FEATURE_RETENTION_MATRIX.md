# NOEMA v3 — Feature retention matrix

Direction: Editorial Research. Every capability from the current product must remain reachable. “Status” records presence in the production build; the Verification column records how it was checked. `Browser` rows are exercised by `tests/browser/test_ui_current.py` or the Playwright QA script; `Manual` rows still need a human pass.

| # | Capability | Current source | v3 location | Status | Verification |
|---|---|---|---|---|---|
| 1 | Manuscript editing | `ComposeView`, `Manuscript` | Manuscript page | Implemented | Browser/manual |
| 2 | Manuscript title | `ComposeView` | Page header | Implemented | Typecheck/manual |
| 3 | User segments | `Manuscript` | Page segments | Implemented | Browser/manual |
| 4 | Generated segments | `Manuscript` | Page segments with margin provenance | Implemented | Browser/manual |
| 5 | Edited segments | `Manuscript` | Dashed underline + edited tag | Implemented | Manual |
| 6 | Segment provenance markers | `Manuscript` | Margin provenance | Implemented | Browser/manual |
| 7 | Remove segment | `Manuscript` | Segment actions / context menu | Implemented | Manual |
| 8 | Export manuscript | `ComposeView` | Top bar / command palette | Implemented | Browser/manual |
| 9 | Generate from draft | `ComposeView` | Margin composer | Implemented | Browser |
| 10 | Continue from selected | `ComposeView` | Margin composer + consequence preview | Implemented | Browser |
| 11 | Continue from pending/last | `ComposeView` | Parent selector | Implemented | Browser/manual |
| 12 | Branch/fork | `ComposeView` | Branch action | Implemented | Browser/manual |
| 13 | Seeds from selection | `SelectionActions` | Selection-aware composer | Implemented | Manual |
| 14 | Selection action bar | `SelectionActions` | Inline selection affordances | Implemented | Manual |
| 15 | Explore as prompt | `SelectionActions` | Selection → Generate | Implemented | Manual |
| 16 | Verify selection | `SelectionActions` | Provenance appendix | Implemented | Manual |
| 17 | Reality list/library | `Shell` | Library column | Implemented | Browser |
| 18 | Recent realities | `Shell` | Library / genealogy | Implemented | Browser |
| 19 | All conversations | `Shell` | Library | Implemented | Browser |
| 20 | New manuscript | `Shell` | Top bar / library / command | Implemented | Browser |
| 21 | Workspace navigation | `Shell` | Top bar | Implemented | Browser |
| 22 | Alternatives/siblings | `ExploreView` | Genealogy + margin | Implemented | Browser |
| 23 | Fanout experiment | `FanoutPanel` | Genealogy experiment section | Implemented | Manual |
| 24 | Trajectories graph | `GraphView` | Genealogy appendix | Implemented | Browser |
| 25 | Six graph styles | `GraphCanvas` | Genealogy lens menu | Implemented | Browser |
| 26 | Pan/zoom/fit/center | `GraphCanvas` | Genealogy controls | Implemented | Browser/manual |
| 27 | Select/open reality | `GraphCanvas` | Node/row selection | Implemented | Browser |
| 28 | Context menu | `GraphCanvas` | Node/row context menu | Implemented | Manual |
| 29 | Filters | `GraphCanvas` | Genealogy filters | Implemented | Browser/manual |
| 30 | Multi-select compare | `GraphCanvas` | Comparison selection | Implemented | Browser |
| 31 | Compare two realities | `CompareView` | Comparison appendix | Implemented | Browser |
| 32 | Side-by-side outputs | `CompareView` | Two columns | Implemented | Browser |
| 33 | Diff/fields | `CompareView` | Difference-first + technical detail | Implemented | Browser |
| 34 | Compare entry from selection | `SelectionActions` | Segment/selection action | Implemented | Browser |
| 35 | Inspect identity | `Inspector` | Provenance record | Implemented | Browser |
| 36 | Inspect model/runtime | `Inspector`, `RuntimePanel` | Provenance > Runtime | Implemented | Browser/manual |
| 37 | Inspect generation | `Inspector` | Provenance > Generation | Implemented | Browser/manual |
| 38 | Inspect steering | `SteeringPanel` | Provenance > Steering | Implemented | Manual |
| 39 | Inspect tokens | `Inspector` | Provenance > Tokens | Implemented | Manual |
| 40 | Inspect cache | `Inspector` | Provenance > Runtime | Implemented | Manual |
| 41 | Inspect relations | `Inspector` | Provenance > Lineage | Implemented | Browser |
| 42 | Shadow diagnostics | `ShadowPanel` | Provenance > Diagnostics | Implemented | Manual |
| 43 | Provenance record | `Inspector` | Provenance appendix | Implemented | Browser |
| 44 | Control surface | `ControlSurface`, `InstrumentDock` | Margin advanced disclosure | Implemented | Manual |
| 45 | Intervention alpha/layer/stream | `ControlSurface` | Advanced controls | Implemented | Manual |
| 46 | Sampling/limits/repetition guard | `ControlSurface` | Advanced controls | Implemented | Manual |
| 47 | Capability states | `ControlSurface` | Advanced controls | Implemented | Manual |
| 48 | “What will be sent” | `ControlSurface` | Consequence preview | Implemented | Manual |
| 49 | Runtime agreement | `RuntimePanel` | Provenance > Runtime | Implemented | Manual |
| 50 | Checkpoint | `RuntimePanel` | Provenance > Runtime | Implemented | Manual |
| 51 | Cache mode | `RuntimePanel` | Provenance > Runtime | Implemented | Manual |
| 52 | Observed execution | `RuntimePanel` | Provenance > Runtime | Implemented | Manual |
| 53 | Command palette | `CommandPalette` | Global `Cmd/Ctrl+K` | Implemented | Browser |
| 54 | Passage search | `CommandPalette` | Command palette / library | Implemented | Browser |
| 55 | Settings | `SettingsPanel` | Overlay | Implemented | Browser |
| 56 | Density | `SettingsPanel` | Settings | Implemented | Manual |
| 57 | Motion preference | `SettingsPanel` | Settings + CSS media query | Implemented | Manual |
| 58 | Theme | `SettingsPanel` | Settings | Implemented | Browser |
| 59 | Landing surface | `SettingsPanel` | Settings | Implemented | Manual |
| 60 | Default graph style | `SettingsPanel` | Settings | Implemented | Manual |
| 61 | Panel widths | `SettingsPanel` | Settings | Implemented | Manual |
| 62 | Runtime settings | `SettingsPanel` | Settings | Implemented | Manual |
| 63 | Persistence | `SettingsPanel` | Settings | Implemented | Manual |
| 64 | Onboarding tour | `Onboarding` | Help overlay | Implemented | Browser/manual |
| 65 | Shortcut help | `ShortcutHelp` | Help overlay | Implemented | Browser |
| 66 | Deep link restore | hash/session | Manuscript | Preserve | Browser |
| 67 | Conversation restore | hash/session | Manuscript | Preserve | Browser |
| 68 | Error notices | various | Inline notices | Implemented | Manual/browser |
| 69 | Loading states | various | Inline states | Implemented | Browser |
| 70 | Empty manuscript | `ComposeView` | Empty page state | Implemented | Browser |
| 71 | Refused compiler/tokenizer | backend | Refusal notice | Preserve | Manual |
| 72 | Simulated vs real | UI badges | State tags + runtime panel | Preserve | Browser |
| 73 | Requested/planned/sent/applied/recorded | UI copy | Provenance fields | Preserve | Manual |
| 74 | Timeline | timeline view | Library/history | Implemented | Browser |
| 75 | Onboarding “six ideas” | `Onboarding` | Help overlay | Adapt | Manual |
| 76 | Export | `ComposeView` | Top bar/command | Implemented | Browser |
| 77 | Delete/remove | `Manuscript` | Segment actions | Implemented | Manual |
| 78 | Keyboard shortcuts | app | Global | Preserve | Browser |
| 79 | Mobile layout | CSS | Single column + sheets | Implemented | Browser |
| 80 | Reduced motion | CSS | Global | Implemented | Manual |

## High-risk retention areas

| Area | Risk | Mitigation |
|---|---|---|
| Six graph styles | Visual restyle could break style switching | Keep SVG engine and style tests. |
| Compare selectors | Layout changes could break browser tests | Preserve `.workspace--compare`, `.workspace-side`, compare selectors. |
| Composer ID | Margin move could duplicate/remove `#compose-input` | Keep one `#compose-input`; verify count. |
| Deep links | Paper shell could change restore timing | Do not regress `state/document.ts` race fix. |
| Runtime/provenance | Editorial simplification could hide states | Keep explicit fields in Provenance. |
| Advanced controls | Margin disclosure could bury controls | Command palette + visible “Advanced controls”. |
| Onboarding | Label changes could stale the tour | Update copy with new vocabulary. |
| Export | Moving export could break path | Keep top bar and command palette entry. |

## Retention rule

No capability is removed for visual reasons. If a control moves, there must be a discoverable path from the primary surface and a command-palette entry where applicable.
