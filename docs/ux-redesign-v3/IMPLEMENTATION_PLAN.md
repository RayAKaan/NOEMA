# NOEMA v3 — Implementation plan

Direction: Editorial Research. This plan moves from the approved prototype to the production app without breaking backend contracts, the single-file build, or existing test selectors.

## 0. Preconditions

- Prototype lab: `design-lab/ux-v3/` (Vite + React + TypeScript).
- Prototype commands: `npm run dev`, `npm run build`, `npm run typecheck` from that directory.
- Production app: `web/`; build with `npm --prefix web run build:single`.
- Worktree is dirty; no destructive git operations.
- Backend/reality semantics are immutable.

## 1. Phase summary

| Phase | Goal | Status |
|---|---|---|
| 1 | Research + reference analysis | Complete |
| 2 | Three concepts + prototypes | Complete |
| 3 | Prototype review + direction selection | Complete |
| 4 | Production design tokens + shell | Complete |
| 5 | Manuscript + margin + composer | Complete |
| 6 | Genealogy + provenance + comparison | Complete — inline marked diff from recorded opcodes |
| 7 | Command/accessibility/responsive | Complete — command-palette parity + scripted a11y audit |
| 8 | Verification + docs + cleanup | In progress |

## 2. Phase 4 — Production tokens and shell

### Files

- `web/src/styles/tokens.css`
- `web/src/styles/app.css`
- `web/src/components/Shell.tsx`
- `web/src/App.tsx`

### Steps

1. Audit current dirty changes in `Shell.tsx`, `App.tsx`, and `app.css`; keep behavioral fixes, discard Concept A visual overrides intentionally.
2. Add editorial tokens (paper, ink, oxblood, forest, amber, violet, rules, spacing, motion).
3. Rebuild shell layout: top bar + library / manuscript / margin.
4. Preserve internal view routing (`chat`, `explore`, `graph`, `compare`) and command palette hooks.
5. Keep selectors used by tests; add compatibility classes where needed.
6. Verify no backend/API changes.

### Exit criteria

- App renders with paper/ink system.
- Navigation labels are Manuscript, Genealogy, Provenance, Comparison.
- `#compose-input`, `button[aria-label="Inspect"]`, `Go to Compare`, compare selectors still work.
- `npm --prefix web run typecheck` passes.

## 3. Phase 5 — Manuscript, margin, composer

### Files

- `web/src/views/ComposeView.tsx`
- `web/src/components/Manuscript.tsx`
- `web/src/components/Inspector.tsx`
- `web/src/components/ControlSurface.tsx`
- `web/src/components/InstrumentDock.tsx`
- new: `ConsequencePreview.tsx`, `SegmentMargin.tsx`, `MarginPanel.tsx` (or co-located equivalents)

### Steps

1. Make the manuscript the primary surface: paper background, 19px Newsreader body, ≤66ch measure, segment numbers.
2. Add per-segment margin provenance: written/generated/edited tag, short ID, provenance link.
3. Move composer into the margin with a consequence preview (parent, action, runtime, max tokens).
4. Keep append vs branch explicit.
5. Move temperature/max tokens/layer/stream behind “Advanced controls”.
6. Preserve generation states: requested/planned/sent/applied/recorded.
7. Add sticky mobile generation affordance above bottom navigation.
8. Keep `#compose-input` and generation keyboard behavior.

### Exit criteria

- Write → Generate → new segment → margin provenance works.
- Branch creates an alternative without mutating the parent.
- Mobile composer is never occluded.
- Simulated/real/edited states are visible and text-labeled.

## 4. Phase 6 — Genealogy, provenance, comparison

### Files

- `web/src/views/ExploreView.tsx`
- `web/src/views/GraphView.tsx`
- `web/src/graph/GraphCanvas.tsx`
- `web/src/views/CompareView.tsx`
- `web/src/components/Inspector.tsx`
- `web/src/components/FanoutPanel.tsx`
- `web/src/components/SteeringPanel.tsx`
- `web/src/components/ShadowPanel.tsx`

### Steps

1. Make Genealogy the default reading appendix: vertical rule, numbered realities, active path, indented alternatives.
2. Keep six graph styles as optional lenses in a view menu; keep SVG engine.
3. Add active-path highlight and branch count.
4. Restructure Provenance: Summary → Record → Active lineage → Generation → Runtime → Steering/diagnostics.
5. Restructure Comparison: difference-first summary → two columns → expandable technical comparison.
6. Use token/line-aware diff where possible; avoid naive word diff highlighting entire paragraphs.
7. Preserve compare selectors and URLs.
8. Preserve fanout, steering, shadow, cache/checkpoint, runtime agreement.

### Exit criteria

- Genealogy shows active path and alternatives clearly.
- Provenance answers: what is this, where from, what produced it, what is safe next.
- Comparison shows shared prefix, first divergence, same parent, equal output.
- Technical detail remains available but secondary.
- Existing graph style tests pass.

## 5. Phase 7 — Command, accessibility, responsive

### Files

- `web/src/components/CommandPalette.tsx`
- `web/src/components/SettingsPanel.tsx`
- `web/src/components/Onboarding.tsx`
- `web/src/components/ShortcutHelp.tsx`
- CSS tokens and layout files

### Steps

1. Add commands: new manuscript, generate, branch, compare, inspect, genealogy, search, toggle margin, settings, help, export.
2. Ensure every primary action is reachable from `Cmd/Ctrl+K`.
3. Audit focus order, accessible names, tab semantics, and target sizes.
4. Add reduced-motion handling for all transitions.
5. Verify contrast for paper/ink/oxblood and state colors.
6. Implement responsive sheets for library, margin, genealogy, comparison.
7. Ensure no horizontal overflow at 390px.
8. Update onboarding/help copy to the new state vocabulary.

### Exit criteria

- Keyboard-only primary flow works.
- No unnamed icon-only buttons.
- Visible focus on all interactive elements.
- Reduced motion respected.
- 390/768/1024/1440 layouts are credible.

## 6. Phase 8 — Verification and cleanup

### Commands

```powershell
npm --prefix web run typecheck
npm --prefix web run build:single
.\.venv-gpu\Scripts\python.exe -m pytest tests -q -k "not real"
```

Browser tests:

```powershell
.\.venv-gpu\Scripts\python.exe -m pytest tests/browser/test_ui_current.py -q
```

Prototype checks (already passing):

```powershell
python .tmp\ux-v3-check.py
python .tmp\ux-v3-a11y.py
python .tmp\ux-v3-branch.py
```

### Manual checks

- Write → Generate → Map → Inspect → Compare → Branch → Continue.
- Real vs simulated vs edited labels.
- Tokenizer mismatch refusal.
- Deep-link restore and invalid-link fallback.
- Export, timeline, search, settings, onboarding.
- Six graph styles.
- Mobile composer and margin sheet.
- Reduced motion.
- Contrast.

### Cleanup

- Remove or archive rejected Concept A visual overrides after auditing.
- Do not delete v2 docs; mark superseded in v3 docs.
- Keep prototype lab as a design artifact, not part of the production build.
- Update `docs/ux-redesign-v3/IMPLEMENTATION_PLAN.md` status as phases complete.

## 7. Risk register

| Risk | Mitigation |
|---|---|
| Dirty worktree contains conflicting Concept A changes | Audit file-by-file; keep behavioral fixes; replace visual CSS deliberately. |
| Test selector breakage | Preserve selectors/aria-labels; add compatibility classes. |
| Paper theme contrast failures | Token-level contrast check; adjust before broad rollout. |
| Mobile composer occlusion | Sticky bar above bottom nav; verify at 390px. |
| Genealogy scale | Cluster/virtualize beyond ~50 realities; keep list fallback. |
| Graph migration temptation | Keep SVG engine; no React Flow/Cytoscape. |
| Font loading/FOUT | Self-host OFL files; preload; fallback metrics. |
| Single-file build regression | Run `build:single` after each phase; inspect `noema.js|css`. |
| Backend contract drift | No API changes; client-only visual work. |

## 8. Definition of done

- Direction C visual system is implemented across all primary surfaces.
- All required capabilities remain reachable.
- Existing tests pass or documented skips remain unchanged.
- Typecheck and single-file build pass.
- Browser flow passes.
- Accessibility smoke checks pass.
- No fabricated provenance, runtime, progress, or metrics.
- `docs/ux-redesign-v3/` reflects the implemented direction and any deviations.

## 9. Production implementation status

Implemented on branch `feature/ux-redesign` in `web/` (React 18.3.1, Vite, TypeScript, custom CSS). No backend or API contract changes.

### Completed

- **Tokens** — `web/design_tokens.py` and `web/src/styles/tokens.css` now define the Editorial Research palette: paper `#F7F2E8`, ink `#1E1B16`, oxblood `#7A2E2E`, forest `#2F5D50`, amber `#8A5A2B`, simulated violet `#6F5682`, refused `#9B2C2C`; `color-scheme: light`; `--fs-body` 18.5px. The token-agreement test (`tests/unit/test_static_server.py::test_css_tokens_agree_with_the_documented_python_module`) passes.
- **Editorial layer** — new `web/src/styles/editorial.css` imported after `app.css` in `web/src/main.tsx`; implements library/header/manuscript/margin/composer/panels/graph/compare/overlays and responsive rules without removing the legacy stylesheet.
- **IA and copy** — visible modes are Manuscript, Genealogy, Provenance, Comparison. `Provenance` keeps `aria-label="Inspect"`. Rail brand is "Manuscript studio"; section kicker "Sections".
- **Manuscript** — byline and page foot added; segment numbering and margin metadata are CSS-driven; empty state no longer clips at 900px-tall desktop.
- **Composer** — bottom-of-manuscript editorial placement; consequence copy states parent/relation; mobile composer is sticky only in the empty state and flows after content once segments exist; a newly generated segment scrolls into view (fixes 390px occlusion).
- **Graph** — `web/src/graph/primitives.tsx` colors adapted to the paper palette; provenance graph controls restyled to light surfaces.
- **Comparison** — the technical text comparison now renders two columns from the backend's recorded `difflib` opcodes. Shared text stays plain and only the spans that differ are marked, so the reader sees where the outputs part company without a browser-side re-diff or whole-paragraph highlighting. If a server omits opcodes, the panel falls back to the shared/A-only/B-only blocks.

### Command palette and accessibility (Phase 7)

- Palette navigation now uses the editorial IA: Go to Manuscript, Go to Genealogy, Go to Provenance, and Go to Compare (the last kept verbatim for the browser contract test).
- Added a discoverable "Export the manuscript" action that downloads the active document, wired to the same endpoint as the header Export link.
- Fixed literal `\u…` escape sequences in the palette placeholder and footer; they now render as real ellipsis and arrow glyphs.
- Scripted audit over the production build (`.tmp/ux-a11y.py`): 0 unnamed visible interactive elements, 0 targets under 24px after adding a 24px floor to the Export/remove/inspect text controls, all sampled text passes WCAG AA contrast (lowest 5.13:1 for 7.5px metadata), and every tab stop exposes a focus indicator.
- Automated axe-core remains an external/CI follow-up; the scripted audit covers names, target size, contrast, and focus visibility.

### Still open

- Collapsible desktop margin; genealogy clustering beyond ~50 realities.
- `web/src/styles/app.css` is not yet consolidated with `editorial.css`.

### Fonts

Production self-hosts Newsreader, Inter, and IBM Plex Mono from `web/public/fonts/`. The prototype used JetBrains Mono from Google Fonts; production substitutes the already-vendored IBM Plex Mono at the same metadata role (see `DESIGN_SYSTEM.md`).

## 10. Phase 7 release-readiness status (2026-12-09)

**READY WITH LIMITATIONS** - see `PHASE_7_RELEASE_ASSESSMENT.md`.

- Comparison hardening, desktop dock collapse, graph schema parity/clustering, cluster focus,
  axe-core across nine surfaces, legacy browser migration, deterministic visual regression,
  conservative CSS cleanup, and Qwen 4-bit real-runtime verification are complete.
- `tests/browser/test_ui_browser.py` is retired; all 40 tests are accounted for in
  `PHASE_7_LEGACY_BROWSER_MIGRATION.md`.
- The visual gate is `python tools/visual_regression.py`; baselines live in
  `tests/visual/baseline/` and the procedure is in `tests/visual/README.md`.
- Shared SQLite access in `store/reality_store.py` is serialised; the concurrency regression is
  `tests/store/test_reality_store_threads.py`.
- Final gates: Python 1,117 passed / 28 skipped; Node 68 passed; browser 42 passed; axe 9
  surfaces passed; visual 9/9 at 0.000 %; typecheck and `build:single` pass.
- Residual risk: an unreproduced document PATCH 404 is documented in the release assessment.
- `app.css` and `editorial.css` remain separate; consolidation is still open by design.
