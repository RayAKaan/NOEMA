# NOEMA UX redesign implementation report

**Date:** 2026-12-07
**Branch:** `feature/ux-redesign`
**Evidence:** `docs/screenshots/ux-redesign/`, browser suite, Node layout/shortcut tests, typecheck and single-file build.

## Status

The shell and the four workspaces have been rebuilt around one navigation model:

**Compose / Explore / Inspect** are the primary destinations. **Compare** remains available as a
contextual workspace. The old top-bar arrangement switch and the `Alt+1/2/3` arrangement shortcut
are gone; `1/2/3/4` now map directly to the destinations.

The redesign keeps the existing manuscript, Reality graph, document API, generation API and
honesty rules. No backend behaviour was changed and no dependency was added.

## What changed

### Navigation and shell

* The icon-only 72px rail is replaced by a persistent library rail: brand, `New manuscript`,
  destination navigation, the Reality list for the current conversation, a count and
  `All conversations`.
* The library is context, not a transient overlay, on desktop. The existing conversations dialog
  remains reachable from the rail footer.
* The top bar now names the current destination and derives the sampling label from the actual
  configuration temperature. It no longer hardcodes `greedy`.
* The duplicate arrangement switch was removed. Panel widths remain resizable and persisted.
* The instrument dock is a sheet below 900px and starts closed there. Crossing into the narrow
  breakpoint closes an already-open dock once; a deliberate later open is preserved.

### Compose

* The manuscript is the primary surface with a bounded reading measure and quieter chrome.
* The prompt dock sits at the bottom of the workspace instead of floating under short content.
* The right instrument rail keeps the controls that shape the next run: Control surface, Steering
  and Shadow. The Inspector is no longer duplicated here; the full record belongs to Inspect.
* Plan and observed notices stay visible and honest. The plan notice is now a collapsed summary
  by default and expands to its disclosures, coverage and reasons. The observed execution and
  agreement line remains visible.

### Explore

* The conversation column was removed. The conversation list already lives in the persistent
  library rail; repeating it made Explore a second navigation surface.
* Explore is now two regions: actual siblings/fan-out, and the trajectories field with its style
  picker and caption.
* Narrow screens get a two-pane switcher, defaulting to the trajectories field.

### Inspect

* `GraphView` no longer renders its own aside. There is one field and one Inspector.
* The shell dock holds the selected Reality record and the control surface that produced it.
* The Inspector keeps its seven WAI-ARIA tab sections and roving tabindex.

### Compare

* The unnecessary Inspector dock was removed. Compare is one full-width workspace containing the
  two-Reality pickers, divergence summary, output columns, synchronised scrolling and field table.
* A Compare selection no longer shows an unrelated "Inspector" beside it.

## Responsive verification

Captured at 1440x900, 1024x768 and 390x844. At 390px:

* the bottom rail shows icons **and** labels;
* the dock does not cover the workspace until the reader opens it;
* the Inspect tab strip fits further labels before horizontal scrolling;
* no horizontal document overflow is detected by the browser test.

## Honesty and accessibility retained

* Simulated output is still labelled globally and on generated segments.
* Plan, observed execution and agreement remain separate; no agreement is inferred without the
  server's record.
* Missing values still render as "not provided", never as a fake zero.
* Exact-token continuation, deep links, selection provenance, graph styles and persisted
  configuration are untouched.
* Existing focus rings, reduced-motion rules and target sizes are preserved; the browser suite
  runs against the new DOM.

## Files changed

| File | Change |
|---|---|
| `web/src/components/Shell.tsx` | persistent library rail, destination nav, top bar, contextual Compare, collapsed plan notice, mode shortcuts |
| `web/src/App.tsx` | one dock per relevant workspace; Inspector moved out of Compose and Compare; Explore wide layout |
| `web/src/views/ExploreView.tsx` | conversation column removed; two-pane Explore |
| `web/src/views/GraphView.tsx` | duplicate aside removed |
| `web/src/state/layout.ts` | narrow-dock default/transition; Alt arrangement shortcut removed |
| `web/src/state/layoutCore.ts` | rail and dock limits; destination dock presets |
| `web/src/state/shortcuts.ts` | documented shortcut map updated to Compose/Explore/Inspect/Compare |
| `web/src/styles/app.css` | shell, rail, top bar, Compose, Explore, Inspect, Compare and responsive foundation |
| `web/tests/layout.test.ts` | rail-limit expectations updated |
| `tests/browser/test_ui_current.py` | Inspect label, collapsed plan, Compare dock and narrow-overflow coverage |

## Verification

Executed on this branch:

```text
npm run typecheck                  PASS
npm run build:single               PASS   JS 301.51 kB, CSS 61.05 kB
node layout.test.mjs               PASS   9 tests
node shortcuts.test.mjs            PASS   7 tests
python -m pytest tests/browser/test_ui_current.py -q
                                   PASS   7 tests
```

The browser suite uses the installed Chrome executable through
`NOEMA_CHROMIUM_EXECUTABLE` because the bundled Playwright browser is absent on this machine.

## Deferred, not dropped

These were already absent and remain recorded rather than invented:

* streaming generation, cancel and retry;
* conversation rename/delete;
* graph search beyond the existing filter strip, collapse and minimap;
* a semantic steering-direction library;
* export formats beyond the existing document export;
* automated visual-regression capture in CI.

The stylesheet is still large. The redesign adds a governed block at the end of `app.css` rather
than completing a whole-file CSS refactor; that cleanup is a separate change with its own visual
diff and is not silently claimed here.
