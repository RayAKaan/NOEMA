# Change manifest

## 2026-12-07 UX redesign update (feature/ux-redesign)

- Shell/navigation redesigned: persistent library rail + Compose/Explore/Inspect destinations; Compare is contextual (reachable via command palette/selection flows). Old top-bar arrangement switch and `Alt+1/2/3` arrangement shortcuts removed; destination shortcuts are `1-4`.
- New UI components: `CommandPalette.tsx` (cmdk), `SettingsPanel.tsx`, `Onboarding.tsx`, `RealityContextMenu.tsx`, `InstrumentDock.tsx`, `ui.tsx`; preferences persisted (`web/src/state/preferences.ts`).
- Dependencies added in `web/`: `cmdk@1.1.1`, `lucide-react@1.88.0` (see `docs/UX_OPEN_SOURCE_COMPONENT_AUDIT.md`).
- Comparison text diff now renders two columns from the backend's recorded `difflib` opcodes: shared text stays plain and only changed spans are marked, replacing the concatenated shared/A-only/B-only blocks while keeping that markup as a fallback for servers without opcodes.
- Verification (latest pass): `npm run typecheck`, `npm run build:single`, 54 bundled Node tests, `tests/browser/test_ui_current.py` (10 passed), and full non-real pytest (no failures). Source files normalized to UTF-8/LF after earlier CRLF drift.
- Still not fully complete per mission: automated axe-core/CI a11y gate, legacy browser unique-coverage migration, visual regression gate, real-model runtime verification, collapsible desktop margin, genealogy clustering beyond ~50 realities, and full `app.css` consolidation.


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
web/src/state/selection.ts               highlight â†’ offsets â†’ server verdict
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
| `api/app.py` | the selection route (also carries earlier uncommitted work â€” read the diff, do not blind-overwrite) |
| `web/src/components/Inspector.tsx` | rewritten around seven tabs; interventions split into a Steering tab; new Tokens tab |
| `web/src/views/CompareView.tsx` | two independently scrolling panes with a synchronised-scroll toggle |
| `web/src/state/layoutCore.ts` | `dockOpen` (the mobile dock sheet), parsed and serialised |
| `web/src/state/layout.ts` | `toggleDock()` |
| `web/src/components/Shell.tsx` | `DockToggle` (narrow screens only) |
| `web/src/App.tsx` | `data-dock`, help dialog wiring, `?`/Escape handling; COMPOSE now renders `ComposeView` |
| `api/app.py` | `GET/POST /api/documents`, `GET/PATCH /api/documents/{id}`, `GET â€¦/export` |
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
3. **Deep links are untouched** â€” the arrangement is not in the snapshot. If OpenCode puts the
   arrangement in the URL later, it must extend `state/deepLink.ts` **and** its 20 tests.
4. **Do not** make the selection endpoint return token ids for an unverified highlight. The
   refusals are what keep Phase 1.2 honest.

### 2026-12-07 final completion pass
- Bug fix: web/src/state/document.ts deep-link/conversation manuscript load race fixed with loadTokenRef stale-load guards.
- Evidence: 	ests/browser/test_ui_current.py now 10 passing (added deep-link restore, 6 graph styles, compare flow). Scripted Playwright QA .tmp/final_ux_qa.py = 26/26 pass.
- Verification: non-real-model pytest groups all pass (unit/store/api/architecture/decision/property/integration/browser; see docs/UX_IMPLEMENTATION_REPORT.md). 	ests/real blocked by unavailable HuggingFace model/cache in this env (2 errors).
- Remaining strict-gate gaps: full axe-core/focus audit + exhaustive manual edge-case matrix, legacy browser unique-coverage migration, pp.css consolidation, automated visual diff gate, real-model runtime verification.

### 2026-12-09 Phase 7 release-readiness pass
- Graph: `/api/graph/{conversation_id}` now uses one schema on the filtered and unfiltered paths; node payloads carry the legacy `id` alias plus graphview fields, and deterministic branch clusters use `cycle_id`, then parent signature, then recorded sibling fallback. `GraphView` exposes cluster focus.
- Accessibility: axe-core 4.10.2 is a dev-only gate over nine surfaces. Fixed the manuscript scroll region, invalid `<dl>` grouping, contrast failures, and sub-24px fan-out/timeline targets. Compare tables and facts now wrap instead of overflowing.
- Legacy browser migration: all 40 tests in `tests/browser/test_ui_browser.py` are dispositioned in `docs/ux-redesign-v3/PHASE_7_LEGACY_BROWSER_MIGRATION.md` (27 ported, 10 covered, 3 adapted, 0 obsolete); the legacy file was retired.
- Visual regression: `tools/visual_regression.py` plus `tools/visual_api.py` capture nine deterministic surfaces against `tests/visual/baseline/`; procedure in `tests/visual/README.md`.
- CSS cleanup: 139 source lines, 4,712 source bytes, 53 rules and 3 `!important` declarations removed; built CSS fell from 109,691 to 105,970 bytes with zero visual change.
- Persistence: `store/reality_store.py` serialises its shared SQLite connection; `tests/store/test_reality_store_threads.py` is the concurrency regression. The unreproduced document PATCH 404 remains a documented residual risk.
- Real runtime: Qwen2.5-1.5B 4-bit smoke and HFHooksAdapter verification passed on the GTX 1650; records are under `experiments/real_model/results/`.
- Verification: Python 1,117 passed / 28 skipped; Node 68 passed; browser 42 passed; axe 9 surfaces passed; visual 9/9 at 0.000 %; typecheck and `build:single` pass.
- Added: `docs/ux-redesign-v3/PHASE_7_RELEASE_ASSESSMENT.md`, `docs/ux-redesign-v3/PHASE_7_LEGACY_BROWSER_MIGRATION.md`, `tests/visual/`, `tools/visual_regression.py`, `tools/visual_api.py`, `tests/store/test_reality_store_threads.py`, `web/tests/realityGraph.test.ts`.
- Deleted: `tests/browser/test_ui_browser.py` (superseded; audit trail retained).
- Modified: `api/app.py`, `core/reality/graphview.py`, `store/reality_store.py`, `web/src/state/realityGraph.ts`, `web/src/types/api.ts`, `web/src/views/GraphView.tsx`, `web/src/components/Manuscript.tsx`, `web/src/components/Inspector.tsx`, `web/src/styles/app.css`, `editorial.css`, `tokens.css`, `web/package.json`, `web/package-lock.json`, `tests/browser/test_ui_current.py`, `tests/unit/test_graphview.py`, `tests/api/test_api_contract.py`, `web/tests/timeline.test.ts`, and the Phase 7 documentation files.
- No commit, push, reset or clean was performed.
