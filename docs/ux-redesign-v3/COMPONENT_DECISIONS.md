# NOEMA v3 — Component decisions

Direction: Editorial Research. Decisions are constrained by the existing React 18 + Vite + TypeScript + custom CSS stack, the single-file build, and backend/reality semantics.

## 1. Stack decisions

| Area | Decision | Why |
|---|---|---|
| Framework | Keep React 18.3.1 + Vite + TypeScript | No migration benefit; existing tests and build rely on it. |
| Styling | Keep custom CSS; retheme via tokens | Avoid framework migration; preserve selectors and bundle shape. |
| Command palette | Keep `cmdk@^1.1.1` | Already integrated, accessible, and tested. |
| Icons | Keep `lucide-react@^1.88.0` | Already used; no need to replace. |
| Graph | Keep in-repo SVG `GraphCanvas` | Preserves six styles, keyboard selection, hit targets, and node/edge semantics. |
| State | Keep existing store/backend contracts | Redesign is IA/visual, not a data-model rewrite. |
| Build | Keep `npm --prefix web run build:single` | Static server expects `web/dist/noema.js|css`. |

No new runtime dependencies are required for the redesign.

## 2. Component disposition

| Component | Current role | Decision | v3 change | Risk / test |
|---|---|---|---|---|
| `Shell.tsx` | Rail + workspace + inspector | **Adapt** | Rebuild as library / manuscript / margin; keep internal view routing and keyboard hooks. | High. Preserve route IDs and command palette. |
| `ComposeView.tsx` | Composer + manuscript | **Adapt** | Manuscript becomes primary; composer moves to margin with consequence preview. | High. Keep `#compose-input`, generate/branch behavior. |
| `Manuscript.tsx` | Segment rendering | **Adapt** | Paper typography, segment numbering, margin provenance, state tags. | High. Preserve segment/provenance semantics. |
| `Inspector.tsx` / `RuntimePanel.tsx` | Dense property sheet | **Adapt** | Provenance appendix: summary → record → lineage → generation → runtime. | Medium. Keep all fields; group progressively. |
| `GraphView.tsx` / `GraphCanvas.tsx` | Six-style graph | **Adapt** | Genealogy appendix default; active path + alternatives; six lenses in a menu. | Medium. Keep SVG engine and style switching. |
| `ExploreView.tsx` | Siblings/fanout/graph | **Adapt** | Fold alternatives into genealogy; fanout becomes an experiment section in Provenance/Genealogy. | Medium. Preserve fanout controls. |
| `CompareView.tsx` | Dense diff table | **Adapt** | Difference-first summary + two columns + expandable technical comparison. | Medium. Keep compare selectors and URLs. |
| `ControlSurface.tsx` / `InstrumentDock.tsx` | Advanced controls | **Adapt** | Move behind margin “Advanced controls” disclosure; keep all controls. | Medium. Preserve values and capability states. |
| `FanoutPanel.tsx` | Experiment controls | **Adapt** | Genealogy experiment drawer; no primary-screen dominance. | Low/medium. |
| `SteeringPanel.tsx` / `ShadowPanel.tsx` | Expert diagnostics | **Adapt** | Provenance > advanced sections. | Low. Keep recorded-not-applied distinction. |
| `CommandPalette.tsx` | Global actions/search | **Keep + extend** | Add Manuscript/Genealogy/Provenance/Comparison commands; keep `Cmd/Ctrl+K`. | Low. Preserve existing actions. |
| `SettingsPanel.tsx` | Preferences | **Adapt** | Editorial theme tokens; keep density/motion/theme/graph/panel/runtime/persistence. | Low. |
| `Onboarding.tsx` / `ShortcutHelp.tsx` | Tour/help | **Adapt** | Copy and visuals updated to new labels; state vocabulary explained. | Low. |
| `App.tsx` | Route/view switch | **Adapt** | Keep route IDs; add margin/composer integration; preserve selected-generation summary. | High. Dirty worktree already modified. |
| `styles/app.css` | Global styles | **Replace** | Consolidate into tokenized editorial CSS; remove dark Concept A overrides. | High. Dirty v2/Concept A CSS appended. |
| `styles/tokens.css` | Tokens | **Replace** | New paper/ink/oxblood tokens; keep runtime state colors. | Medium. |
| `state/document.ts` | Deep-link/document state | **Keep** | Do not regress race fix. | High. |
| `graph/*` | Graph rendering | **Keep engine** | Retheme; no library migration. | Medium. |

## 3. New components

| Component | Purpose | Notes |
|---|---|---|
| `ManuscriptPage` | Paper surface + segments | Could be a refactor of `Manuscript.tsx`, not a new parallel tree. |
| `SegmentMargin` | Per-segment provenance note | Tag, short ID, “provenance →”. |
| `MarginPanel` | Contextual inspector/composer | Reuses `Inspector`/`ControlSurface` data. |
| `ConsequencePreview` | Parent/action/runtime/tokens strip | New; prevents the “continue from <id>” ambiguity. |
| `GenealogyAppendix` | Reading view of lineage | Reuses graph data and SVG. |
| `ComparisonAppendix` | Difference-first compare | Reuses compare data. |
| `ProvenanceRecord` | Full record | Reuses inspector fields. |
| `StateTag` | Real/simulated/edited/refused label | Shared across surfaces. |
| `LibraryDrawer` | Narrow-screen library | Accessible sheet. |

## 4. What not to adopt

| Candidate | Why not |
|---|---|
| shadcn/ui wholesale | Migration cost; would introduce Tailwind/Radix patterns across the app. |
| React Flow / Cytoscape | Replaces proven SVG graph and risks semantics/behavior. |
| Lexical / Tiptap | Manuscript needs immutable generated segments and exact token provenance, not a rich-text model. |
| Motion library | CSS transitions + reduced motion are sufficient. |
| TanStack Virtual | Current list sizes do not require it; revisit beyond ~50 realities. |
| New icon set | Lucide is already used and adequate. |

## 5. CSS strategy

- Define tokens in `styles/tokens.css`.
- Replace the dark shell with paper/ink/oxblood tokens.
- Delete or quarantine Concept A/V2 CSS overrides after auditing their selectors; do not break tests that rely on class names.
- Keep class names used by browser tests (`workspace--compare`, `.workspace-side`, etc.) where cheap; add new classes rather than renaming everything.
- Use CSS custom properties for density/motion/theme.
- Avoid nested card styles; use rules and paper tones.

## 6. Data and behavior preservation

- Do not alter backend contracts.
- Do not synthesize realities, tokens, or provenance in the client.
- Keep all generation controls and capability states.
- Keep six graph styles.
- Keep compare URLs and selectors.
- Keep deep-link restore.
- Keep export/timeline/search/settings/onboarding.

## 7. Test-selector preservation

Must remain valid:

- `#compose-input`
- `button[aria-label="Inspect"]`
- text `Go to Compare`
- `.workspace--compare`
- `.workspace--compare .workspace-side`
- `.compare-picker select option`

If a label changes, keep the selector/aria-label or add a compatibility affordance. Do not silently break browser tests.

## 8. Dirty worktree handling

- The current worktree contains rejected v2/Concept A changes.
- Do not revert them with destructive git commands.
- Audit each modified file before editing.
- Replace visual CSS intentionally; preserve behavioral changes that are correct (e.g. deep-link race fix).
- Document any discarded visual work in `IMPLEMENTATION_PLAN.md`.
