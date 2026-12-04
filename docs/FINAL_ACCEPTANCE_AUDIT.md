# Final acceptance audit — 2026-11-18 (post-completion pass)

Statuses: **IMPLEMENTED AND TESTED** · **IMPLEMENTED BUT UNVERIFIED** · **PARTIALLY IMPLEMENTED** ·
**NOT IMPLEMENTED** · **BLOCKED**.

Environment of record: Linux x86_64 sandbox, no browser, no `fastapi`. "TESTED" means an
executed test here. Nothing in this document is called visually verified, because nothing was.

## A. Executed verification (complete list)

```
python3 -m pytest                    → 967 passed, 37 skipped, 0 failed
npx tsc --noEmit -p tsconfig.json    → exit 0
npm run build                        → app 303.6 kB (gzip 92.6) + css
npm run build:single                 → noema.js 303.64 kB (gzip 92.57), noema.css
node --test deepLink.test            → 20 pass
node --test layout.test              →  9 pass
node --test timeline.test            →  7 pass
node --test shortcuts.test           →  7 pass
node --test compareScroll.test       →  5 pass
```
Skipped (37, all named): `tests/real/*` (torch), `tests/property/*` (hypothesis), `tests/api/*`
(fastapi), `tests/browser/*` (playwright), `tests/integration/test_cache_truth`,
`tests/integration/test_token_continuation`, `tests/integration/test_coverage_consistency.py`,
`tests/decision/integration/test_laya_adapter.py`.

## B. Requirements against the full product

| # | Requirement | Status | Implementation | Tests | Limitation |
|---|---|---|---|---|---|
| 1 | Exact-token continuation | IMPLEMENTED AND TESTED | `core/continuation.py` | suite | — |
| 2 | Selection is not a checkpoint unless proven | IMPLEMENTED AND TESTED | `core/selection.py`, `POST /api/reality/{id}/selection` | 19 | route itself unexecuted (no fastapi) |
| 3 | Contextual selection actions | IMPLEMENTED BUT UNVERIFIED | `SelectionActions.tsx`, `state/selection.ts` | compiles/builds | never rendered |
| 4 | Explore-selection-as-prompt | IMPLEMENTED AND TESTED (reducer) | `composerSeed` | via store | not rendered |
| 5 | Three arrangements | IMPLEMENTED AND TESTED | `state/layoutCore.ts` | 9 | — |
| 6 | Arrangements preserve selection/context | IMPLEMENTED BUT UNVERIFIED | store-global state + `rememberedTab` | — | not observed |
| 7 | Resizable rail + dock, persisted, keyboard | IMPLEMENTED AND TESTED (arithmetic, persistence) | `ResizeHandle.tsx`, `layout.ts` | 9 | pointer path not exercised |
| 8 | Reset layout | IMPLEMENTED | header `reset`, dbl-click, Enter | — | not observed |
| 9 | Writing canvas (document-first) | **IMPLEMENTED BUT UNVERIFIED** | `Manuscript.tsx`, `ComposeView.tsx`, `core/document.py` | 23 + 3 | never rendered |
| 10 | Authorship at segment level | **IMPLEMENTED AND TESTED** | `core/document.py` kinds + span dropping | 23 | UI marker unrendered |
| 11 | Steering: α, temperature, guardrail, max tokens, layer, stream | IMPLEMENTED AND TESTED | `ControlSurface.tsx` | suite | — |
| 12 | No control for an unsupported setting | IMPLEMENTED AND TESTED | inventory + code | — | `top_p`, single-branch `seed` NOT EXPOSED |
| 13 | Effective configuration visible | IMPLEMENTED BUT UNVERIFIED | Inspector → Generation | — | not rendered |
| 14 | Reality field, six styles | IMPLEMENTED BUT UNVERIFIED | `graph/*` | — | never rendered |
| 15 | Graph navigation (pan/zoom/fit/keyboard/search/filter) | IMPLEMENTED BUT UNVERIFIED | `GraphCanvas` (pan/zoom/fit/keyboard), `GraphFilters` (search/filter) | — | minimap not built (not justified at current sizes) |
| 16 | Graph performance 200/500/2000 | **BLOCKED** | — | — | needs a browser |
| 17 | Timeline | IMPLEMENTED AND TESTED (logic) | `timeline.ts`, `RealityTimeline.tsx` | 7 | not rendered |
| 18 | Fan-out | IMPLEMENTED BUT UNVERIFIED | `FanoutPanel`, `core/fanout.py` | suite | 3 axes only |
| 19 | Comparison + synchronised scrolling | IMPLEMENTED BUT UNVERIFIED | `CompareView`, `compareScroll.ts` | 5 | panes not rendered |
| 20 | Seven-tab inspector | IMPLEMENTED BUT UNVERIFIED | `Inspector.tsx` | — | not rendered |
| 21 | Provenance distinctions | IMPLEMENTED AND TESTED | `token_provenance`, verdicts | 19 | — |
| 22 | Token history visible | IMPLEMENTED BUT UNVERIFIED | Inspector → Tokens | — | not rendered |
| 23 | Cache inspection | IMPLEMENTED BUT UNVERIFIED | `RuntimePanel` | — | — |
| 24 | Shadow recorded-not-applied | IMPLEMENTED BUT UNVERIFIED | `ShadowPanel` | — | not rendered |
| 24b | Decision preview + status in the UI | IMPLEMENTED AND TESTED (contract) | `DecisionPreview.tsx`, `getDecisionStatus`, `previewDecision` | 9 | route execution blocked |
| 25 | Conversations (rename/hide/export/resume) | IMPLEMENTED BUT UNVERIFIED | `ConversationsPanel`, `/api/conversations*` | deep-link 20 | not observed |
| 26 | Keyboard layer, no conflicts | IMPLEMENTED AND TESTED (ownership) | `shortcuts.ts`, `ShortcutHelp.tsx` | 7 | not observed |
| 27 | Accessibility | PARTIALLY IMPLEMENTED | ARIA tabs, `separator`, focus restore | — | no screen-reader pass |
| 28 | Responsive 1920→390 | IMPLEMENTED BUT UNVERIFIED | 760px compact block | — | no viewport test |
| 29 | No dead controls / fabricated data | IMPLEMENTED (audited) | — | — | every new control wired |
| 30 | Backend completeness | see `FINAL_SCOPE_AUDIT.md` | — | 932 | mid-sequence fork NOT IMPLEMENTED by decision |

## B2. The manuscript

| Requirement | Status | Implementation | Tests |
|---|---|---|---|
| Continuous manuscript surface | IMPLEMENTED BUT UNVERIFIED | `Manuscript.tsx` | — |
| Segment authorship (generated / edited / user) | IMPLEMENTED AND TESTED | `core/document.py` | 23 |
| Editing destroys exact-token provenance | IMPLEMENTED AND TESTED | `edit_segment` drops the span | explicit test |
| Reverting to generated characters restores it | IMPLEMENTED AND TESTED | `edit_segment` restore branch | explicit test |
| Generation appends a segment from the Reality | IMPLEMENTED BUT UNVERIFIED | `ComposeView` → `PATCH append generated` | route unexecuted |
| Document persistence + atomic write + read-only | IMPLEMENTED AND TESTED | `store/documents.py` | 6 |
| Export keeps provenance markers | IMPLEMENTED AND TESTED | `export_text` | 1 |
| Selection inside the manuscript | IMPLEMENTED BUT UNVERIFIED | `data-select-source` only on exact segments | — |
| Revision history | IMPLEMENTED AND TESTED | `history` entries per op | 2 |

## C. The 25 user workflows

**None executed end-to-end.** The API cannot start (no `fastapi`) and there is no browser. Each
workflow's code path is listed in `docs/OPENCode_HANDOFF.md` §9. This is the single largest
verification gap in the project, and it is environmental, not architectural.

## D. Verdict

Frontend and backend source are complete enough that OpenCode need not invent architecture or
write ordinary missing components; the inspector, comparison sync, keyboard layer and compact
layout that were outstanding at the start of this pass now exist. What remains is execution:
start the API, open a browser, run the workflows, and fix the defects that only a rendered
application reveals.
