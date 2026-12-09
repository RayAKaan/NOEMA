# Phase 7 release assessment

Date: 2026-12-09

Branch: `feature/ux-redesign`

Conclusion: **READY WITH LIMITATIONS**

The required gates pass on the final tree. The limitations are recorded below; none is a known
release-blocking defect. The document-save 404 observed before the SQLite fix has not recurred,
but it was not independently root-caused, so it remains a monitored residual risk rather than a
proven non-issue.

## 1. Legacy browser-test migration

`tests/browser/test_ui_browser.py` contained 40 module-skipped tests against the superseded
chat-default interface. All 40 are accounted for in
`docs/ux-redesign-v3/PHASE_7_LEGACY_BROWSER_MIGRATION.md`:

| Disposition | Count |
|---|---:|
| Ported directly into `test_ui_current.py` | 27 |
| Covered by an existing current test | 10 |
| Ported with a documented adaptation | 3 |
| Obsolete | 0 |

The legacy module was retired after the migration. The report names the replacement test for
every row. Adaptations are limited to product changes that already happened: Explore now has
two panes, the rail's current geometry, and the editorial focus ring. The WCAG 2.2 24 px target
floor is used where the old suite asserted a 44 px design goal; the phone layout is measured
separately.

The migrated assertions run in the current suite, including refusal/no-phantom-segment,
runtime provenance, fork-after-reload, per-card text identity, replay reason, failed-document
retry, keyboard focus, tab semantics, target sizes, SVG caption contrast, and mobile overflow.

## 2. Visual regression

Command:

```powershell
cd H:\noema
npm --prefix web run build:single
python tools/visual_regression.py
```

Procedure and baseline-update policy: `tests/visual/README.md`.

Baselines: `tests/visual/baseline/` (nine PNGs plus `metrics.json`).
Temporary captures and diffs: `.tmp/phase7-visual/`.

Captured surfaces: Compose empty, Compose populated, Explore, Graph, Inspect, Compare,
Settings, mobile at 390 px, and an error notice. Chromium runs at 1440x900 (or 390x844), device
scale factor 1, reduced motion, light scheme, `en-US`, UTC. Reality ids are deterministic through
a visual-only API entrypoint; visible per-run ids and timestamps are normalised; the conversation
crumb is masked. No product content is masked.

Final result:

| Scenario | Changed pixels | Geometry changes | Overflow | Important overlap |
|---|---:|---:|---|---|
| compose-empty | 0.000 % | 0 | none | none |
| compose-populated | 0.000 % | 0 | none | none |
| explore | 0.000 % | 0 | none | none |
| graph | 0.000 % | 0 | none | none |
| inspect | 0.000 % | 0 | none | none |
| compare | 0.000 % | 0 | none | none |
| settings | 0.000 % | 0 | none | none |
| mobile-390 | 0.000 % | 0 | none | none |
| error-1440 | 0.000 % | 0 | none | none |

Tolerance: per-channel delta 8, maximum 0.10 % changed pixels, 2 px geometry tolerance.
Horizontal overflow and the tracked overlap pairs are hard failures.

## 3. CSS cleanup

Only exact duplicates, provably unreferenced selectors, and unnecessary `!important` declarations
were changed. Uncertain rules were left alone. The visual gate was run before and after; every
captured surface remained pixel-identical.

| Measurement | Before | After | Change |
|---|---:|---:|---:|
| Stylesheet source lines | 5,635 | 5,496 | -139 |
| Stylesheet source bytes | 157,920 | 153,208 | -4,712 |
| Selector rules (same counting method) | 1,283 | 1,230 | -53 |
| `!important` declarations | 13 | 10 | -3 |
| Built `noema.css` | 109,691 B | 105,970 B | -3,721 B |

`app.css` itself went from 3,630 to 3,493 lines, 991 to 939 rules, and 8 to 5 `!important`
declarations. Removed groups included the retired arrangement switch, the removed graph side
panel, the removed generation bar, the removed activity-event timeline, and other unreferenced
compose/rail/topbar rules. Four exact duplicate rules were removed; three redundant
`!important` markers were dropped. The remaining `!important` declarations are the reduced-motion
overrides, the responsive selection bar, and the mobile rail-head hide.

## 4. Document PATCH 404/500 investigation

Evidence gathered:

- Repeated full browser runs failed at `PATCH /api/documents/{id}` with 404 or 500 while the
  same test passed in isolation.
- The API log from a failing run recorded:
  `sqlite3.InterfaceError: bad parameter or other API misuse` in
  `store.get()` from `GET /api/reality/{id}/runtime`.
- `RealityStore` shares one SQLite connection across FastAPI worker threads with
  `check_same_thread=False`, but had no serialisation.

Root cause fixed:

- `store/reality_store.py` now holds an `RLock` around schema creation, write transactions, and
  every read/commit/close on the shared connection.
- `tests/store/test_reality_store_threads.py` runs parallel writes and reads on one store and
  asserts no exception and the correct final count.

Outcome:

- The logged 500 has a concrete cause, a fix, and a regression test.
- The document PATCH 404 was not independently reproduced after the fix. Three consecutive full
  browser runs and the final browser run passed, and the visual regression command has passed
  repeatedly with no document or API error in its logs.
- Residual risk: if a document PATCH 404 recurs, it must be treated as a release blocker until
  the document id's origin is traced. It is not classified as harmless.

## 5. Accessibility

Nine axe-core surfaces pass in the current browser suite: Compose, Graph, Settings, command
palette, shortcut help, onboarding tour, mobile Compose, Explore, and Compare. The gate runs
WCAG 2A/AA, 2.1 and 2.2 AA tags and fails on serious or critical violations.

Fixes in this pass:

- `.ms-body` is keyboard-focusable and named.
- Inspector field hints moved inside `<dd>`, so `<dl>` contains valid `<dt>/<dd>` groups.
- Muted chips and library metadata were moved off opacity-based dimming to legible tokens.
- Graph/Compare tables and facts were constrained so long recorded values wrap instead of
  forcing horizontal overflow.
- Fan-out chips, checkbox labels, number input and timeline nodes were raised to the 24 px
  target floor.

Not claimed: a screen-reader session or a full manual WCAG certification. Automated axe is one
gate, not a substitute for assistive-technology testing.

## 6. Test results

| Suite | Result | Change from checkpoint |
|---|---|---|
| Full Python (non-real, non-browser) | **1,117 passed, 28 skipped** | +1 passed: store concurrency regression |
| Node tests | **68 passed, 0 failed** | unchanged |
| TypeScript typecheck | **passed** | unchanged |
| Current browser suite | **42 passed** | +14 journeys since the 28-test checkpoint |
| Axe surfaces | **9 passed** | all nine listed above |
| Visual regression | **9/9 passed at 0.000 %** | new gate |

The 28 Python skips are the existing optional-dependency, data and platform guards. No test was
weakened or skipped to obtain these results.

## 7. Build results

```text
npm run typecheck        exit 0
npm run build:single     exit 0
web/dist/noema.css       105,970 bytes
web/dist/noema.js        411,760 bytes
```

## 8. Qwen real-runtime verification

Executed with `.venv-gpu`, the pinned Qwen2.5-1.5B snapshot, 4-bit NF4 double quantisation, and
the GTX 1650.

- Raw smoke: load 55.444 s; 16 generated tokens in 17.105 s (0.935 tok/s); 1,100 MB allocated;
  coherent continuation `" the lazy dog..."`.
- Adapter verification: `architecture_verified: true`, family `qwen2`, hidden size 1,536,
  28 layers, 2 KV heads, supported streams `attn_out`, `logits`, `mlp_out`, `resid_post`,
  `resid_pre`.
- Adapter equivalence: baseline ids equal raw `model.generate`; alpha 0 equal to baseline;
  alpha 2 changed the continuation. Baseline decode measured 5.04 tok/s.
- Records:
  `experiments/real_model/results/smoke_qwen25_20261208T204132Z.json` and
  `experiments/real_model/results/adapter_qwen2.5-1.5b_20261208T204349Z.json`.

The raw smoke record's `revision_resolved` is null because transformers 5 did not expose the
commit hash; the requested revision was pinned and offline mode was enforced. The adapter
record reports the pinned revision.

## 9. Remaining defects and known limitations

- Residual, unreproduced document PATCH 404 risk (section 4).
- Visual baselines are retained locally in the workspace because this pass may not commit.
- Axe covers serious/critical automated findings, not a full assistive-technology session.
- GPT-2 real-model tests remain blocked by absent weights; Qwen supplies the real-runtime
  evidence.
- The two `npm audit` findings are in the dev dependency tree; `npm audit --omit=dev` reports
  zero production vulnerabilities.
- `app.css` and `editorial.css` remain separate; full consolidation was not part of this
  conservative cleanup.

## 10. Release blockers

None known after the final gates. The residual PATCH risk in section 4 is the condition that
would immediately change this assessment if it recurs.
