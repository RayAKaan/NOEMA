# Visual regression gate

Local, deterministic screenshots of the shipped web client, compared against the retained
baselines in `tests/visual/baseline/`.

## Commands

```powershell
cd H:\noema
npm --prefix web run build:single
python tools/visual_regression.py
```

Exit code 0 means every surface matched. Exit code 1 prints each failing surface, the
changed-pixel percentage, the diff bounding box, geometry changes, overflow and overlap.

To refresh baselines after an intentional, reviewed visual change:

```powershell
python tools/visual_regression.py --update
python tools/visual_regression.py          # prove the new baseline is reproducible
```

`--update` never runs automatically after a failure. It refuses to write baselines when the
capture has horizontal overflow or an important element overlap.

## What is captured

| Scenario | State |
|---|---|
| `compose-empty` | Fresh manuscript, no generations |
| `compose-populated` | Two deterministic generations |
| `explore` | Genealogy workspace |
| `graph` | Provenance graph, no selection |
| `inspect` | Provenance graph with the inspector open on a Reality |
| `compare` | Comparison with two recorded Realities resolved |
| `settings` | Settings modal |
| `mobile-390` | Populated manuscript at 390x844 |
| `error-1440` | The notice produced by a failed branch request |

## Determinism

- Chromium, viewport 1440x900 (phone 390x844), device scale factor 1.
- Reduced motion, light colour scheme, `en-US`, UTC.
- Animations and transitions are disabled, the caret is hidden, fonts are awaited, and scroll
  positions are reset before every capture.
- The visual API entrypoint (`tools/visual_api.py`) assigns deterministic Reality ids so graph
  layout tie-breaks do not move between runs.
- Visible per-run values are normalised: conversation ids, Reality ids, short id suffixes and
  creation timestamps. The conversation crumb is also masked.
- Nothing else is masked. Labels, counts, states, relations, token ranges and configuration
  hashes stay visible and are compared.

## Comparison and tolerances

- Per-channel difference threshold: 8.
- Maximum changed pixels: 0.10 % of the image.
- Baseline geometry tolerance: 2 CSS px for tracked elements.
- Horizontal overflow (`documentElement.scrollWidth > innerWidth + 1`) is always a failure.
- Important overlap (rail/main, topbar/workspace, main/dock) is always a failure.
- The tracked geometry selectors are listed in `tools/visual_regression.py`.

## Artefacts and review procedure

Temporary files are written under `.tmp/phase7-visual/`:

- `actual/` - this run's screenshots (do not treat as a baseline).
- `diff/` - the actual image with changed pixels highlighted in red.
- `comparison.json` - pixel and geometry results.
- `api.log`, `web.log` - server logs from the run.

For any failure:

1. Open the baseline, actual and diff images together.
2. Decide whether the change is intentional and correct, or a regression.
3. If it is a regression, fix the source; do not update the baseline.
4. If it is intentional, inspect the affected surfaces at desktop and phone widths, run the
   relevant browser/axe tests, then run `--update` and a comparison.
5. Never keep a baseline change that has not been reviewed.
