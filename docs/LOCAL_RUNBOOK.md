# NOEMA Local Runbook (Windows)

This is the short path from a checkout to a running app, plus where the data lives and what to do
when it will not start. It describes the **shipped default**: the deterministic `fakemodel`
provider. No weights, GPU, network, or API key are needed.

## 1. Prerequisites

- Windows 10/11 with PowerShell 5.1 or newer.
- Python 3.12 (the project venv is `.venv`; `requirements-ci.txt` is the pinned set).
- Node.js 20+ and npm — only to build the browser bundle.
- Disk: the store grows with Realities. Keep it on a drive with space (`H:` here). The default
  store is `H:\noema\data`, not the repository.

## 2. One-time setup

```powershell
cd H:\noema
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
cd web
npm ci
npm run build:single
cd ..
```

`build:single` produces `web/dist/noema.js` and `web/dist/noema.css`, which the launcher checks
for before starting.

## 3. Launch

```powershell
cd H:\noema
.\noema.ps1
```

If PowerShell blocks the script:

```powershell
powershell -ExecutionPolicy Bypass -File .\noema.ps1
```

Options (passed through to `tools/noema_launch.py`):

| Flag | Default | Meaning |
|---|---|---|
| `--open` | off | open the browser once `/api/health` answers |
| `--store <dir>` | `H:\noema\data` | where Realities, documents and logs are persisted |
| `--api-port <n>` | `8001` | FastAPI/uvicorn port (loopback only) |
| `--web-port <n>` | `8000` | static server + `/api` proxy port |

Equivalent direct invocation:

```powershell
.\.venv\Scripts\python.exe tools\noema_launch.py --store H:\noema\data --open
```

The launcher starts both processes, waits on the **proxied** `http://127.0.0.1:8000/api/health`
(not an arbitrary sleep), then prints the URL, adapter, model, store and log directory.

## 4. What a healthy start looks like

```
NOEMA is running
  open:    http://127.0.0.1:8000
  adapter: fakemodel (fake-16)  [simulated]
  store:   H:\noema\data
  logs:    H:\noema\data\logs
  stop:    press Ctrl+C
```

Open the URL. The shell shows a **Simulated model** chip. Type in the composer, press **Generate**,
and the server's own text is appended to the manuscript as a generated segment. Reloading the page
keeps it. The Graph mode draws the stored Realities.

## 5. Stop

Press **Ctrl+C** in the launcher window. It terminates the web server and the API, waits up to ten
seconds each, then force-kills if needed. Verify both ports are closed if in doubt:

```powershell
Get-NetTCPConnection -LocalPort 8000,8001 -ErrorAction SilentlyContinue
```

## 6. Where data lives and how to back it up

- Store: `--store` (default `H:\noema\data`).
- Logs: `<store>\logs\api.log` and `<store>\logs\web.log`.
- The store is plain files; copying it while NOEMA is stopped is a valid backup.

Use the backup tool for a manifest and verification:

```powershell
# stop NOEMA first
.\.venv\Scripts\python.exe tools\noema_backup.py backup --store H:\noema\data --to H:\noema-backups\snapshot-2026-12-06
.\.venv\Scripts\python.exe tools\noema_backup.py verify --from H:\noema-backups\snapshot-2026-12-06
```

Restore into a destination (it refuses a non-empty store unless `--force`):

```powershell
.\.venv\Scripts\python.exe tools\noema_backup.py restore --from H:\noema-backups\snapshot-2026-12-06 --store H:\noema\restored
```

`tools/noema_backup.py location --store <dir>` prints the resolved path and whether it exists.

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `port 8000 (web) is already in use` | Another process holds it. Stop it, or pass `--web-port 8010 --api-port 8011`. |
| `the web bundle is missing` | Run `cd web; npm ci; npm run build:single`. |
| Blank page, console 404s | Check `http://127.0.0.1:8000/api/health` and `<store>\logs\api.log`. The static server must proxy `/api` (it now forwards GET, POST, PATCH, PUT, DELETE). |
| Generate does nothing, manuscript unchanged | Look for a non-2xx on `PATCH /api/documents/{id}` in the browser network tab; before the proxy fix this returned a 501 HTML page. |
| Browser tests skip with "chromium unavailable" | Set `NOEMA_CHROMIUM_EXECUTABLE` to an installed `chrome.exe` (this host reuses `...\ms-playwright\chromium-1248\chrome-win64\chrome.exe` because `C:` has no room for revision 1255). |
| `noema: Python environment not found` | Create `.venv` as in section 2. |

## 8. Developer commands

```powershell
# CPU suite (excludes real-model and browser)
.\.venv\Scripts\python.exe -m pytest tests --ignore=tests/real --ignore=tests/browser -o addopts="" -p no:cacheprovider -q

# Browser suite for the shipped UI (legacy test_ui_browser.py is skipped by design)
$env:NOEMA_CHROMIUM_EXECUTABLE="$env:LOCALAPPDATA\ms-playwright\chromium-1248\chrome-win64\chrome.exe"
.\.venv\Scripts\python.exe -m pytest tests/browser/test_ui_current.py -o addopts="" -p no:cacheprovider -q

# Frontend
cd web
npx tsc --noEmit -p .
npm run build:single
cd ..

# Implementation audit (runs both suites, ~13 min)
.\.venv\Scripts\python.exe verify_implementation.py

# Lint and types (baseline-aware)
.\.venv\Scripts\python.exe -m ruff check core api adapters store services web tests verify_implementation.py --output-format concise
.\.venv\Scripts\python.exe -m mypy --no-error-summary
$env:PATH="H:\noema\.venv\Scripts;$env:PATH"; .\.venv\Scripts\python.exe tools\quality_baseline.py check
```

## 9. Real model on the GPU (opt-in)

The default adapter is still `fakemodel`. Real weights use a separate environment
(`.venv-gpu`: torch 2.14.1+cu126, transformers 5.26.0, bitsandbytes 0.50.2) and a separate
cache, and every load runs offline:

```powershell
$env:NOEMA_ADAPTER = "hf"
$env:NOEMA_MODEL_ID = "Qwen/Qwen2.5-1.5B"
$env:NOEMA_MODEL_REVISION = "8faed761d45a263340a0528343f099c05c9a4323"
$env:NOEMA_DEVICE = "cuda:0"
$env:NOEMA_DTYPE = "float16"
$env:NOEMA_LOAD_IN_4BIT = "1"
$env:HF_HOME = "H:\noema-model-cache"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
```

- `NOEMA_ADAPTER=hf` selects `HFHooksAdapter`; `NOEMA_LOAD_IN_4BIT=1` applies NF4 with double
  quantisation. Remove that flag and the model must fit in fp16 whole.
- The adapter forces `use_kernels=False`; without it transformers 5.26 tries to fetch a remote
  rotary kernel and fails offline.
- This host is CONDITIONAL (4-6 GiB band): one model at a time. Run
  `.\.venv-gpu\Scripts\python.exe experiments\real_model\verify_windows_host.py --model Qwen/Qwen2.5-1.5B --json <path>`
  first. Do not load below 4 GiB available, and do not run gpt2 alongside the NOEMA backend.
- Expect ~46-75 s load, ~8 s for the first call, then ~11.5 tok/s decode, ~1.1 GB VRAM.
  `attn_scores` is unavailable on Qwen2 under SDPA by design.
- Full evidence and caveats: `docs/GPU_HOST_QUALIFICATION.md`.

## 10. What "simulated" means

The default adapter is the project's deterministic `fakemodel` (`fake-16`, revision `fake-r1`).
Generation is a placeholder sequence, labelled `simulated: true` on every payload and by the
**Simulated model** chip in the shell. It exercises the full pipeline — planning, token history,
guardrail, documents, graph, comparison — but it is **not** a language model and its text carries
no meaning. Real weights are a separate, explicit opt-in and are not installed by this runbook.
