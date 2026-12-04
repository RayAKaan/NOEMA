# Ownership report

Three inventories. Nothing is moved to OpenCode merely because it was not attempted here.

## A. Completed in this final pass (LM Arena)

| Change | Files | Evidence |
|---|---|---|
| Seven-tab inspector (Overview · Provenance · Generation · Steering · Tokens · Cache · Relations) | `web/src/components/Inspector.tsx`, `web/src/styles/app.css` | tsc exit 0, build 292.30 kB; 12 sections across 7 tabs; WAI-ARIA tablist with roving tabindex; tab remembered across arrangement switches |
| Tokens tab reading the real token history | `Inspector.tsx` (uses `content.prompt_token_ids`, `token_ids`, `start_token`, `end_token`, `prompt_ids_digest`) | field names taken from `types/api.ts` `RealityContent` |
| Steering tab separated from Generation | `core/selection.py` unaffected; inspector surgery | interventions rendered where they are asked about |
| Synchronised comparison scrolling + toggle | `web/src/state/compareScroll.ts`, `web/src/views/CompareView.tsx`, CSS | 5 Node tests |
| Compact mobile arrangement (rail → horizontal strip, dock → sheet) | `app.css` 760px block, `layoutCore.dockOpen`, `DockToggle` in `Shell.tsx`, `App.tsx` | logic tested (dock-sheet parse); rendering unverified |
| Keyboard layer: `?` help dialog, Escape, documented ownership | `web/src/state/shortcuts.ts`, `components/ShortcutHelp.tsx`, `App.tsx` | 7 Node tests incl. "digits belong elsewhere" |
| Graph navigation audited | `graph/GraphCanvas.tsx` | pan/zoom/fit/keyboard already implemented; **no change needed** — corrected in the audit |
| Full documentation refresh | `docs/*` | this file, scope audit, acceptance audit, handoff, manifest, ledgers |

### Decision-gate pass (same session, after the manuscript)

| Change | Files | Evidence |
|---|---|---|
| Status + preview clients and wire types | `lib/api.ts`, `types/api.ts` | tsc |
| Preview surface inside the shadow panel, with proposed/previewed/verdict language | `components/DecisionPreview.tsx`, `styles/app.css` | build |
| Contract tests: no invented fields, wire keys the panel reads, `actionable` false in shadow/disabled, handler touches no store | `tests/architecture/test_decision_preview_contract.py` | 9 tests |

### Manuscript pass (same session, after the above)

| Change | Files | Evidence |
|---|---|---|
| Document model with segment authorship, revision history, digest, export | `core/document.py` | 23 tests |
| Persistence: per-document files, atomic write, read-only mode, corrupt-file reporting | `store/documents.py` | 6 tests incl. interrupted-write recovery |
| API: list/create/get/patch/export | `api/app.py` | 3 contract tests; route execution needs fastapi |
| Manuscript surface (continuous, editable, authorship markers, selection source only where exact) | `components/Manuscript.tsx` | tsc + build |
| COMPOSE view: manuscript + generation + optional Reality thread | `views/ComposeView.tsx`, `App.tsx` | build 299.88 kB |
| Client contract tests (client routes ⊆ served routes) | `tests/architecture/test_document_contract.py` | 3 tests |

## B. Remaining for OpenCode (and why each cannot be done here)

| Item | Why LM Arena cannot | What OpenCode does | Files / commands | Verified by |
|---|---|---|---|---|
| Run the API | `fastapi`/`uvicorn` absent; installing them is a dependency change | `pip install fastapi uvicorn httpx`, start on :8001 | `python3 -m pytest tests/api`; `tools/noema_serve.py` | `tests/api` green; `/api/health` 200 |
| Browser verification of every UI claim | no browser, no Playwright, and installing one is not approved | launch app, execute the 25 workflows, screenshot each arrangement | `npm run dev` or `python3 -m web.static_server` | screenshots + the audit table updated |
| Mid-sequence fork | needs real checkpoint resumability in the HF adapter | implement `fork_at_token` in `core/continuation.py` + adapter, then remove `fork_at_selection: false` | `core/continuation.py`, `adapters/hf_hooks.py`, `api/app.py` | new tests proving token-truncated continuation equals a fresh run of the same prefix |
| Graph performance at 200/500/2000 nodes | needs a browser and a real clock | measure, then memoise/virtualise only if needed | `graph/layout.ts`, `GraphCanvas.tsx` | recorded timings |
| Six-style visual distinctness | needs eyes | confirm each style is a different idiom, not a recolour | `graph/styles.ts`, `graph/layout.ts` | screenshots per style |
| Windows filesystem checks | Linux sandbox | run the storage suite on NTFS; check atomic rename, long paths | `pytest tests/unit/test_packaging.py tests/unit/test_backup_cli.py` | green on Windows |
| Real-model qualification | torch + weights, explicitly forbidden | run with `NOEMA_ADAPTER=hf` where hardware permits | `adapters/hf_hooks.py` | `tests/real` |
| Execute the decision routes for real | `fastapi` is absent, so both routes are exercised only through `core.decision` (9 contract tests) | start the API and call them | `curl -s localhost:8001/api/decision/status`; `curl -s -X POST localhost:8001/api/decision/preview -d '{"user_request":"..."}'` | non-empty status; a preview whose verdict matches the mode |
| Signed-off a11y pass | needs a screen reader | NVDA/VoiceOver run over the workspace | `ShortcutHelp`, `Inspector`, `ResizeHandle` | findings recorded |

## C. Requires the owner's approval

| Decision | Why it needs you |
|---|---|
| Installing `fastapi`, `uvicorn`, `httpx` (small, project-level) | any dependency install is yours to approve |
| Installing a browser + Playwright | heavier environment change; also the only way to convert ~20 rows from UNVERIFIED |
| Enabling the `hf` adapter / downloading weights | explicitly forbidden without approval |
| Whether mid-sequence fork is a product requirement worth the engine work | product decision, not an implementation one |
| Enabling LAYA beyond shadow mode | policy decision, outside the current boundary |
