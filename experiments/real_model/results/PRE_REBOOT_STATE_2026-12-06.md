# Pre-reboot state snapshot - 2026-12-06 21:07 +05:30

Recorded before the planned reboot. Nothing was committed, reset, stashed or deleted.
All project files, logs and the new GPU virtual environment are on disk under `H:\noema`.

## 1. Git state (preserved, uncommitted)

- Repository: `H:\noema`
- Branch: `phase/full-remediation`
- Working tree: 57 files changed, 439 insertions, 381 deletions, plus untracked audit/results files.
- No commit, amend, reset, checkout or stash was performed for this snapshot.
- The earlier `git stash@{0}` (`wip-windows-baseline-fixes`) is untouched.

## 2. Quality gates at snapshot time

- `ruff check core api adapters store services web tests verify_implementation.py` -> All checks passed.
- `mypy --no-error-summary` -> no output (0 errors; was 42).
- `ci/quality-baseline.json` recorded: ruff=147, mypy=0.
- Targeted pytest subset covering the type-fix sites: 301 passed.
- CI browser job edited to build the bundle, assert `dist/noema.js`/`dist/noema.css`, and
  preflight `/api/health`, `/`, `/dist/noema.js`, `/dist/noema.css` before Playwright.

## 3. Memory / commit (the blocking finding)

Measured with `GlobalMemoryStatusEx` and `Get-Counter`:

| Metric | Value |
|---|---|
| Available physical RAM | 0 MB (0.23 GiB at probe time) |
| Total physical RAM | 15.93 GiB |
| Committed bytes | 40,046.9 MB |
| Commit limit | 42,933.5 MB |
| Available commit | ~0 MB |
| Process working-set sum | 13.77 GiB |
| Process private-commit sum | 17.55 GiB |
| Unaccounted commit | ~22 GiB |

`Memory Compression` was 1.2 GiB working set and `Cache Bytes` was 119 MB, confirming pressure.
The gap between process private commit (17.55 GiB) and total committed (40.0 GiB) is not explained
by visible user processes; a reboot is the intended way to clear it.

Page file (system-managed, on G:):

| Field | Value |
|---|---|
| Name | `G:\pagefile.sys` |
| Allocated | 26,624 MB |
| Current usage | 6,019 MB |
| Peak usage | 7,190 MB |
| InitialSize / MaximumSize | system-managed (no explicit Win32_PageFileSetting) |

Disks at snapshot:

| Drive | Free | Size |
|---|---|---|
| C: | 0 GB | 222.56 GB |
| G: | 175.57 GB | 683.59 GB |
| H: | ~135.9 GB | - |

## 4. GPU (measured)

- NVIDIA GeForce GTX 1650, 4,096 MiB VRAM, ~2,877 MiB free.
- Driver 591.86, compute capability 7.5 (Turing, sm_75).
- CUDA is usable by the driver; torch is not installed yet, so `torch.cuda.is_available()` is
  still unreported.

## 5. Host qualification result

- `experiments/real_model/results/host_report.before.json`: verdict FAIL (0.56 GiB available).
- `experiments/real_model/results/host_report.retry.json` (`--reserve-mb 0`): verdict FAIL
  (0.23 GiB available). Page file and GPU warnings recorded in both files.
- Per the repository's own gate, no model was loaded and no weights were downloaded.

## 6. Running processes relevant to NOEMA / MCP

| PID | Command |
|---|---|
| 53664 | `H:\noema\.venv\Scripts\python.exe H:\noema\tools\noema_launch.py --open` |
| 34840 | `...\Python312\python.exe H:\noema\tools\noema_launch.py --open` |
| 40492 | `H:\noema\.venv\Scripts\python.exe -m uvicorn api.app:create_app --factory --host 127.0.0.1 --port 8001` |
| 53460 | `H:\noema\.venv\Scripts\python.exe web/static_server.py --port 8000 --api http://127.0.0.1:8001` |
| 39464 | OpenAI Codex host-daemon (node) |
| 14140, 19912, 2440, 8872 | `python H:\OcularAudio-MCP\ocular_audio_mcp.py` |

None of these were terminated. They will stop with the reboot.

## 7. Installation and model-cache state

- New isolated environment: `H:\noema\.venv-gpu`
  - Python 3.12.10, pip 26.3.
  - No torch, transformers, accelerate, bitsandbytes, huggingface_hub or safetensors installed yet.
- Working environment `H:\noema\.venv` unchanged (no torch).
- `PIP_CACHE_DIR=H:\pip-cache` was used; the pip cache is on H:.
- `H:\noema-model-cache` does not exist yet; no Qwen weights were downloaded.
- Default HF cache on C: still contains no Qwen weights.

## 8. No active install or write operation

At snapshot time no pip/uv installer was running; the only Python processes are the NOEMA launcher,
its uvicorn/static servers, and the unrelated MCP daemons listed above. This file is the last write
performed before the reboot.

## 9. Post-reboot checklist (as directed)

1. Re-run `experiments/real_model/verify_windows_host.py --model Qwen/Qwen2.5-1.5B` and keep the JSON.
2. Record available/total commit, physical RAM, page-file capacity and GPU status.
3. Verify the NVIDIA driver and the GTX 1650 compute capability (expected 7.5).
4. Install the CUDA PyTorch stack into `H:\noema\.venv-gpu` only if qualification passes.
5. Download the approved Qwen2.5 weights (to `H:\noema-model-cache`) only after checking disk space.
6. Do not load the model until memory and GPU qualification pass.

If commit availability is still critically low after reboot, stop and diagnose the page file,
system commit usage and persistent memory-consuming processes. Do not bypass the gate, force a
model load, or fall back to CPU silently.
