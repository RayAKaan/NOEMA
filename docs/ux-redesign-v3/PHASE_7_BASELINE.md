# Phase 7 baseline

Captured 2026-12-08 before Phase 7 implementation. This is evidence, not a plan.

## Repository state

- Repository: `H:\noema`
- Branch: `feature/ux-redesign`
- HEAD: `b68db86`
- Tracked modifications: 34
- Staged changes: 0
- Untracked paths: 516
- Tracked diff: 34 files changed, 3168 insertions(+), 876 deletions(-)
- Existing changes and untracked files were preserved. No reset, clean, checkout/restore,
  formatter, commit, push or merge was run.

## Build and typecheck

Commands:

```powershell
cd H:\noema\web
npm run typecheck
npm run build:single
```

Results:

- Typecheck: passed, exit 0.
- `build:single`: passed, exit 0.
- `web/dist/noema.css`: 108,519 bytes.
- `web/dist/noema.js`: 409,022 bytes.

## Node tests

The repository does not expose a `test` script. Each `web/tests/*.test.ts` file was bundled
with the existing esbuild dependency and run with `node --test`.

| File | Passed | Failed | Skipped |
|---|---:|---:|---:|
| `compareScroll.test.ts` | 5 | 0 | 0 |
| `deepLink.test.ts` | 20 | 0 | 0 |
| `layout.test.ts` | 9 | 0 | 0 |
| `shortcuts.test.ts` | 7 | 0 | 0 |
| `textDiff.test.ts` | 6 | 0 | 0 |
| `timeline.test.ts` | 7 | 0 | 0 |
| **Total** | **54** | **0** | **0** |

## Python tests

Environment: system Python 3.14.4, pytest 9.0.3. The browser and non-browser suites were run
separately so their counts remain distinguishable.

| Command | Tests | Passed | Failed | Errors | Skipped | Time |
|---|---:|---:|---:|---:|---:|---:|
| `python -m pytest tests -q -k "not real and not browser"` | 1073 | 1073 | 0 | 0 | 28 | 755.065 s |
| `python -m pytest tests/browser/test_ui_current.py -q` | 10 | 10 | 0 | 0 | 0 | 75.717 s |
| `python -m pytest tests/browser/test_ui_browser.py -q` | 40 | 0 | 0 | 0 | 40 | 0.142 s |

The 40 legacy browser tests are module-skipped because they target the superseded chat-default
interface. Their migration is a Phase 7 deliverable and is not counted as passing coverage.

## CSS baseline

| File | Lines | Bytes | Rules | `!important` | `@media` |
|---|---:|---:|---:|---:|---:|
| `web/src/styles/app.css` | 3583 | 117,670 | 984 | 8 | 18 |
| `web/src/styles/editorial.css` | 1716 | 28,565 | 267 | 1 | 5 |
| `web/src/styles/tokens.css` | 233 | 8,075 | 25 | 4 | 1 |
| `web/src/styles/fonts.css` | 56 | 1,934 | 0 | 0 | 0 |

All inspected stylesheets use LF line endings with no CRLF or CR bytes.

## Screenshots

Saved under `.tmp/phase7-baseline/`:

- `compose-empty-1440.png`
- `compose-generated-1440.png`
- `genealogy-1440.png`
- `provenance-1440.png`
- `settings-1440.png`
- `command-palette-1440.png`
- `compose-1024.png`
- `compose-768.png`
- `compose-390.png`
- `provenance-390.png`
- `compare-1440.png` — empty picker state; see limitation below
- `compare-390.png` — empty picker state

The populated Compare state was not captured across a server restart: the restarted app opened
a new empty manuscript, so the Compare picker had no selectable Realities. Stage 6 creates
populated comparison baselines inside one browser session.

## Overflow and performance baseline

Measured with the deterministic fake adapter and reduced-motion enabled.

- Compose at 1024: document scroll width 1024, inner width 1024.
- Compose at 768: document scroll width 768, inner width 768.
- Compose at 390: document scroll width 390, inner width 390.
- Empty Compare at 1440: document scroll width 1440, inner width 1440.
- Empty Compare at 390: document scroll width 390, inner width 390.
- Fake generation round-trip: 1.336 s and 1.642 s.
- Compose to Genealogy: 0.674 s including a 0.5 s wait.
- Compose to Provenance: 0.682 s including a 0.5 s wait.
- Navigation timing: DOMContentLoaded 79 ms, load 112 ms.
- Page errors: none.

## Existing accessibility findings

The pre-existing `.tmp/ux-a11y.py` heuristic checker was run with system Python (the
`.venv-gpu` environment does not contain Playwright). It is not an axe-core result.

- Visible interactive controls checked: 38.
- Controls with no accessible name: 0.
- Controls below 24×24 px: 0.
- Sampled text contrast checks: 21/21 passed.
- Keyboard focus sweep: 24 focus stops, all had an outline or box shadow.
- The composer textarea has no outline but does have a visible box shadow on focus.
- The disabled “Export the manuscript” command was correctly reported disabled.
- Page errors: none.

This is a useful baseline, not a substitute for the Stage 4 axe-core gate.

## Runtime and model cache

- GPT-2 snapshot:
  `H:\noema-model-cache\hub\models--gpt2\snapshots\607a30d783dfa663caf39e06633721c8d4cfcd7e`
  - Contains `config.json`, `generation_config.json`, `merges.txt`, `tokenizer.json`,
    `tokenizer_config.json`, `vocab.json` and tokenizer-only files under `onnx/`.
  - Contains no `model.safetensors` or `pytorch_model.bin`.
  - `blobs/` is empty.
  - Therefore GPT-2 real-model tests cannot run offline from this cache.
- Qwen2.5-1.5B snapshot:
  `H:\noema-model-cache\hub\models--Qwen--Qwen2.5-1.5B\snapshots\8faed761d45a263340a0528343f099c05c9a4323`
  - Contains `model.safetensors` at 3,087,467,144 bytes.
  - Contains config, tokenizer, merges and vocabulary files.
  - This is the intended real-runtime verification target.
- `.venv-gpu` Python 3.12.10 has torch 2.14.1+cu126 and transformers 5.26.0; CUDA is reported
  available on the local GTX 1650 with 4096 MiB.
- No model weights were downloaded or modified during baseline capture.

## Baseline limitations

- GPT-2 real tests are blocked by missing weights, not by cache-path configuration.
- The legacy browser suite is skipped at module level and supplies no current coverage.
- The Compare screenshot is empty because the restart did not restore the generated manuscript.
- The existing accessibility script is heuristic and does not exercise axe-core.
- Measurements use the fake adapter and local hardware; they are not real-model timings.
