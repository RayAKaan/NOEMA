# Change manifest

Baseline: branch `phase-0.85-real-model`, commit `38bbfc4`. OpenCode should treat this archive as
a working tree **on top of** that commit, not as a replacement for it.

Note on `git status`: this tree carries a large number of uncommitted files from earlier phases
(Phase 1.12 persistence, the graph, fan-out, conversations, the design documents). They are part
of the project even though they are untracked relative to `38bbfc4`. Nothing was deleted.

## Added this pass

```
core/selection.py                        selection provenance (pure, decoder-driven)
api/app.py  +  POST /api/reality/{id}/selection
tests/unit/test_selection_provenance.py  19 tests (5 verdicts, boundaries, real Reality)
web/src/state/layoutCore.ts              pure layout arithmetic (limits, parse, serialise)
web/src/state/layout.ts                  external store, persistence, Alt+1/2/3
web/src/components/ResizeHandle.tsx      pointer + keyboard divider (role=separator)
web/src/state/selection.ts               highlight → offsets → server verdict
web/src/components/SelectionActions.tsx  the selection action surface
web/src/state/timeline.ts                ancestry walk (pure)
web/src/components/RealityTimeline.tsx   the timeline strip
web/tests/layout.test.ts                 8 Node tests
web/tests/timeline.test.ts               7 Node tests
docs/OPENCode_HANDOFF.md                 the handoff
docs/FINAL_SCOPE_AUDIT.md                the 42-area audit + API cross-check + fork analysis
docs/OWNERSHIP_REPORT.md                 LM Arena / OpenCode / owner inventories
web/src/state/compareScroll.ts           synchronised scroll mapping (pure)
web/src/state/shortcuts.ts               key ownership + documented map (pure)
web/src/components/ShortcutHelp.tsx      the in-app keyboard reference
web/tests/compareScroll.test.ts          5 Node tests

DECISION GATE (final pass)
web/src/components/DecisionPreview.tsx        status + preview surface (proposed/previewed/verdict)
tests/architecture/test_decision_preview_contract.py  9 contract tests

MANUSCRIPT (final pass)
core/document.py                         segments, authorship transitions, revisions, export
store/documents.py                       per-document files, atomic write, read-only mode
tests/unit/test_document_store.py        23 tests (authorship, persistence, recovery)
tests/architecture/test_document_contract.py  3 tests (client routes == served routes)
web/src/state/document.ts                manuscript fetch/save queue + segment predicates
web/src/components/Manuscript.tsx        the continuous document surface
web/src/views/ComposeView.tsx            COMPOSE: manuscript + generation + thread toggle
web/tests/shortcuts.test.ts              7 Node tests
docs/FINAL_ACCEPTANCE_AUDIT.md           requirement-by-requirement audit
docs/CHANGE_MANIFEST.md                  this file
docs/design/*.md (7 files)               Phase 0 specification
```

## Modified this pass

| File | Change |
|---|---|
| `web/src/App.tsx` | shell: rail handle, dock handle per docked mode, CSS-variable widths, timeline mount, selection bar mount, `Inspector` in the field arrangement |
| `web/src/components/Shell.tsx` | `ArrangementSwitch` in the header; arrangement shortcuts |
| `web/src/components/RealityCard.tsx` | `data-select-source` on the Reality body (only when its stored text is rendered) |
| `web/src/components/ControlSurface.tsx` | temperature control (previous pass, unchanged here) |
| `web/src/state/store.tsx` | `composerSeed` + `seedComposer` (drops any pending parent) |
| `web/src/views/ChatView.tsx` | consumes the composer seed |
| `web/src/lib/api.ts` | `classifySelection` client |
| `web/src/types/api.ts` | `SelectionVerdict` |
| `web/src/styles/app.css` | token-only styles for the bar, handles, arrangement switch, timeline; grid columns now use `--rail-w` / `--dock-w` |
| `api/app.py` | the selection route (also carries earlier uncommitted work — read the diff, do not blind-overwrite) |
| `web/src/components/Inspector.tsx` | rewritten around seven tabs; interventions split into a Steering tab; new Tokens tab |
| `web/src/views/CompareView.tsx` | two independently scrolling panes with a synchronised-scroll toggle |
| `web/src/state/layoutCore.ts` | `dockOpen` (the mobile dock sheet), parsed and serialised |
| `web/src/state/layout.ts` | `toggleDock()` |
| `web/src/components/Shell.tsx` | `DockToggle` (narrow screens only) |
| `web/src/App.tsx` | `data-dock`, help dialog wiring, `?`/Escape handling; COMPOSE now renders `ComposeView` |
| `api/app.py` | `GET/POST /api/documents`, `GET/PATCH /api/documents/{id}`, `GET …/export` |
| `web/src/lib/api.ts`, `web/src/types/api.ts` | document clients and wire types |
| `web/src/styles/app.css` | manuscript typography, compose prompt strip, decision-gate block |
| `web/src/components/ShadowPanel.tsx` | hosts `DecisionPreview` above the record log |
| `web/src/lib/api.ts`, `web/src/types/api.ts` | decision status/preview clients and wire types |

## Deleted

Nothing.

## Migration considerations

1. **No schema change.** `SelectionVerdict` is computed at read time; no stored Reality gains a
   field. Existing stores open unchanged.
2. **localStorage** gains one key, `noema.layout.v1`. A corrupt value falls back to the default
   desk (tested). Delete the key to reset.
3. **Deep links are untouched** — the arrangement is not in the snapshot. If OpenCode puts the
   arrangement in the URL later, it must extend `state/deepLink.ts` **and** its 20 tests.
4. **Do not** make the selection endpoint return token ids for an unverified highlight. The
   refusals are what keep Phase 1.2 honest.
