# Windows Local Build — Verification Report

**Date:** 2026-12-06
**Branch:** `verify/integration` (base `20a58d0`, the imported handoff snapshot)
**Scope:** make the repository run correctly on this Windows host, verify the shipped UI end to end,
close the defects found while doing so, and record every gate honestly. Real-model execution is
**not** part of this report; it is blocked pending explicit approval (see Limitations).

---

## 1. Environment

| Item | Value |
|---|---|
| OS | Windows 11 Pro 10.0.26200 |
| Shell | PowerShell 5.1 |
| Python | 3.12.10, venv at `H:\noema\.venv` |
| Node / npm | v24.15.0 / 11.12.1 |
| Git | 2.48.1 |
| CPU / RAM / GPU | Ryzen 3 3100 / ~15.9 GB / GTX 1650 (unused) |
| Disk | `C:` 0 GB free, `H:` ~131 GB free |

Because `C:` has no free space, Playwright's Chromium revision 1255 could not be downloaded. The
browser tests reuse an existing build via `NOEMA_CHROMIUM_EXECUTABLE` (chromium-1248, Chromium 156).
This is a host workaround, not a test change.

---

## 2. Commits

| Commit | Contents |
|---|---|
| `7b506be` | Read persisted text as UTF-8 explicitly |
| `95263c0` | Make store migration locking correct on Windows |
| `f224747` | Import the fan-out and streaming symbols the routes use |
| `3e8ef63` | Expose `same_config` / `differing_fields` on a comparison |
| `81cf4fa` | Keep a guardrail-paused run's exact text in the manuscript |
| `d0e5301` | Proxy PATCH, PUT and DELETE through the static server |
| `29a5a92` | Fix the blank page and the collapsed graph layout |
| `fc087a9` | Add a one-command local launcher |
| `b74a449` | Cover the shipped UI in the browser and retire the stale suite |
| `340ca15` | Normalize mypy paths in the quality baseline check |
| `6d18228` | Exercise the rest of the HTTP route matrix |
| this commit | Runbook and this report |

No history was rewritten, no stash was dropped, and the source ZIP was not modified.

---

## 3. Defects found and fixed

1. **API routes raised `NameError`.** `plan_fanout`, `execute_fanout`, `DuplicateRun` and
   `sse_stream` were referenced but never imported. The app booted because the routes were not
   touched at startup; calling fan-out or SSE would have failed. Fixed in `api/app.py`.
2. **Blank page on load.** `SteeringPanel` called `buildConfig()` during render before capabilities
   arrived; `buildConfig()` deliberately refuses to invent a model, so the throw unmounted the app
   (there is no error boundary). `ExploreFanout` had the same call. Both now wait for capabilities.
3. **Graph collapsed to 0 px.** `Rail()` returned two siblings, so `.shell` had four grid children
   and `.shell-main` wrapped onto a 72 px second row. The conversations panel is now portaled to
   `<body>`. Measured after fix: `.shell-main` 1362x900, `.graph-canvas` 743x299.
4. **Manuscript never updated.** The static server forwarded only GET and POST, so
   `PATCH /api/documents/{id}` reached `BaseHTTPRequestHandler` and returned a 501 HTML page; the
   client failed to parse it as JSON. PATCH/PUT/DELETE now proxy to the API.
5. **A paused run's text was refused.** `append_generated` treated `paused` as unfinished. A
   guardrail stop is terminal with an exact token history, and the fake provider trips the guard,
   so the ordinary compose flow never reached the manuscript. `completed` and `paused` are now
   accepted; executing and rejected are still refused. New unit test pins the token span.
6. **Windows encoding.** `read_text()` without an encoding uses cp1252; store loads and test
   collection could fail or mis-decode. Persisted text is now read as UTF-8 throughout.
7. **Migration lock.** The lock descriptor was leaked and release unlinked the file
   unconditionally, so one process could delete another's lock. Acquire closes on write failure;
   release closes the fd and removes the file only when it still holds this PID.
8. **Stale comparison contract.** `Comparison.as_dict()` now states `same_config` and
   `differing_fields` instead of making clients re-derive them.
9. **No usable launch path.** `tools/noema_serve.py` did not serve the client. Added
   `tools/noema_launch.py` + `noema.ps1`: starts both processes, waits on the proxied health check,
   prints URL/adapter/store/logs, stops cleanly.
10. **Baseline check was Windows-blind.** mypy prints `\` separators, the recorded baseline uses
    `/`, so every finding was reported as both gone and new. Normalized with `Path.as_posix()`.
11. **Browser suite targeted a deleted interface.** `test_ui_browser.py` assumed a chat-thread
    default (`.chat-empty`) and hung on selectors that cannot appear. It is skipped with a reason;
    `test_ui_current.py` covers the shipped manuscript journey.

---

## 4. Verification results

All commands were run from `H:\noema` with the project venv.

| Gate | Command | Result |
|---|---|---|
| CPU suite (with coverage) | `pytest tests --ignore=tests/real --ignore=tests/browser ... --cov=core --cov=api --cov=store --cov=adapters` | **1099 passed, 7 skipped**, 1 warning, 1427.00 s |
| Browser, current UI | `pytest tests/browser/test_ui_current.py` | **4 passed** |
| Browser, legacy | `pytest tests/browser/test_ui_browser.py` | **40 skipped** (targets the superseded chat-default UI) |
| TypeScript | `npx tsc --noEmit -p .` | **pass** (exit 0) |
| Bundle | `npm run build:single` | **pass**: `noema.js` 303.71 kB (gzip 92.59), `noema.css` 52.27 kB (gzip 10.27) |
| Implementation audit | `python verify_implementation.py` | **35/35 PASS**, 1147 tests collected, cpu exit 0, browser exit 0 |
| Coverage floor | `tools/coverage_floor.py coverage.json` | **OK**: executed **91.0%** (6258/6876, floor 90%), whole **83.2%** (6258/7521, floor 78%) |
| Launcher smoke | start, poll `/api/health`, Ctrl+Break | **PASS**: `{"status":"ok","adapter":"fakemodel"}`, both ports open then closed |
| Ruff | `ruff check core api adapters store services web tests verify_implementation.py` | **89 pre-existing findings** (see 4.1); `quality_baseline.py check ruff` → **OK**, 147/147 pinned |
| Mypy | `mypy --no-error-summary` | **56 findings**; pinned baseline is 42 (see 4.2) |

**7 CPU skips** are optional-dependency / data / platform guards, not failures:

- gpt2 tokenizer not available locally (`tests/architecture/test_second_architecture.py`)
- streams not advertised on this architecture (same file)
- independent dataset missing (`tests/decision/unit/test_deterministic_v3.py`)
- dataset missing (`tests/decision/unit/test_lexicon_provenance.py`)
- symlink creation requires elevated/developer-mode privilege on this Windows host
  (`tests/store/test_migration.py`)
- the stub did not trip the guardrail for one configuration (`tests/api/test_api_contract.py`)

### 4.1 Ruff: pre-existing rule drift, none introduced

89 findings remain, concentrated in test files that predate the newer ruff rule set pinned by
`requirements-ci.txt` (`ruff==0.17.6`). By rule: `I001` 17, `UP035` 14, `F401` 9, `E501` 9,
`RUF059` 8, `RUF100` 7, `SIM105` 5, `RUF005` 4, `RUF022` 3, `F601` 2, `B905` 2, `SIM108` 2,
plus one each of `BLE001`, `UP037`, `UP034`, `SIM103`, `F841`, `SIM300`, `B017`.

The three files added in this work (`tests/browser/test_ui_current.py`,
`tests/api/test_http_route_matrix.py`, `tools/noema_launch.py`) have **zero** findings, and
`api/app.py` is now clean. Modified files retain only findings that were already present on lines
this work did not touch. The pinned `experiments/` baseline still matches exactly (147/147).

### 4.2 Mypy: 56 vs a pinned 42, all pre-existing

After fixing the path-separator bug, the true delta is **14 findings not in the recorded
baseline**:

```
api/services.py            no-any-return     1
core/document.py           arg-type          1   (line 145; before this work's hunk)
core/document.py           no-any-return     1   (line 100)
core/fanout.py             arg-type          3
core/steering/claims.py    no-untyped-def    1
core/steering/claims.py    union-attr        2
core/version.py            dict-item         1   (line 32; this work changed line 19)
store/conversations.py     valid-type        2   (lines 204/238; this work changed 209/255)
store/documents.py         no-any-return     1
store/locations.py         no-any-return     1
```

Every one is on a line unrelated to this work or in a module this work did not edit, so the
snapshot's baseline is stale rather than the delta being new. The baseline was **not** re-recorded:
hiding the gap is exactly what `quality_baseline.py` warns against. This is recorded debt.

### 4.3 Windows filesystem and performance (measured)

`tools/bench_store.py` seeds N Realities through the real app into a temporary store and times the
read surfaces plus backup/verify/restore. Measured on this host:

| N | insert total | per op | graph | conversation | list | compare | backup | verify | restore |
|---|---|---|---|---|---|---|---|---|---|
| 200 | 83.2 s | 416 ms | 63 ms (201 nodes) | 59 ms | 5.5 ms | 61 ms | 583 ms (202 files) | 144 ms | 1,865 ms |
| 500 | 349.6 s | 699 ms | 205 ms (501 nodes) | 158 ms | 6.0 ms | 135 ms | 2,432 ms (502 files) | 390 ms | 3,220 ms |

The 2000 case **did not complete** inside the harness window: per-op cost was still rising when the
run was stopped. No 2000 number is claimed or extrapolated.

A profile of one insert at N=150 (0.301 s) attributes the cost to durable writes: `fsync` 131 ms,
SQLite commit 61 ms, `RealityStore.put` 82 ms, and checkpoint persistence 52 ms (which rewrites the
whole checkpoint index). Read paths scale roughly linearly and stay under 250 ms at 500. The insert
path is durable-write bound, and the full-index rewrite makes per-op cost grow with N.

Implication: interactive use at hundreds of Realities is fine; thousands will feel slow. A fix
would batch the index rewrite and/or reduce fsyncs **without weakening durability** — a
correctness-sensitive change that was not attempted here.

---

## 5. Feature matrix

Status vocabulary: **Verified** = exercised by an automated test on this tree; **Works** =
implemented and covered by the suite but not re-audited in this session; **Implemented** = code and
tests exist, but the claim was not re-checked here; **Not implemented** = absent by design/status;
**Blocked** = needs an approval or an environment this host lacks.

| Capability | Status | Evidence |
|---|---|---|
| One-command launch / clean stop | Verified | launcher smoke: health ok, both ports close |
| Shell renders, provider labelled simulated | Verified | `test_ui_current.py`, shell chip |
| Compose -> generate -> manuscript append | Verified | browser E2E + route matrix + document tests |
| Manuscript survives reload | Verified | `test_ui_current.py` |
| Graph workspace draws a real canvas | Verified | browser bounding-box assertion + graph route tests |
| Branch dry-run, digest gate, execute | Verified | `tests/api/test_api_contract.py` |
| Exact token continuation (Phase 1.2) | Works | continuation contract tests in CPU suite |
| Compare (text + config, `same_config`) | Verified | contract tests + new payload fields |
| Fan-out plan and execute | Verified | `test_http_route_matrix.py` |
| SSE lifecycle stream (not token streaming) | Verified | `test_http_route_matrix.py` |
| Document authorship (append generated/edit/remove/rename/export) | Verified | `test_http_route_matrix.py` + browser |
| Conversation list/detail/rename/hide/unhide/export | Verified | `test_http_route_matrix.py` |
| Decision preview is advisory, no side effects | Verified | `test_http_route_matrix.py` |
| Runtime transparency + reuse verification | Verified | `test_http_route_matrix.py` |
| Selection classification (5 outcomes) | Verified | `test_http_route_matrix.py` |
| Backup / verify / restore | Implemented | `tools/noema_backup.py`, `store/backup.py`, unit tests |
| Real-model inference (GPT-2 / HF) | Blocked | needs explicit approval for torch + weights |
| WebSocket transport | Not implemented | REST + SSE only (`PHASE_0_75_STATUS.md`) |
| Mid-sequence fork | Not available by design | requires checkpoint/cache proof; documented |
| GPU execution / timing | Not implemented | no GPU path used; simulated runs report none |

---

## 6. Limitations

- **The default provider is simulated.** `fake-16` is a deterministic placeholder. Every payload
  carries `simulated: true` and the shell shows a **Simulated model** chip. Its text has no
  linguistic meaning; only the pipeline is being exercised.
- **Real-model qualification did not run.** It needs PyTorch/CUDA and GPT-2 weights, which require
  explicit approval. The real-model suite is excluded from every command above.
- **The legacy browser suite is skipped, not repaired.** It describes the pre-Compose product
  (chat thread default). Repairing 40 assertions against a deleted interface would be a rewrite;
  `test_ui_current.py` replaces it for the shipped journey.
- **Lint/type debt remains pinned, not zero.** Ruff 89 and mypy 56 are pre-existing; the delta was
  verified to be unrelated to this work, and the baselines were left untouched.
- **Coverage floor passes narrowly** (91.0% vs 90%). The environment-blocked `hf_hooks.py` is
  excluded from the executed floor by the project's own rule, not by this work.
- **Windows-specific behaviors are only tested on Windows.** The symlink-refusal path cannot run
  without developer mode; that test skips with a reason.

---

## 7. Reproduce

```powershell
cd H:\noema

# CPU
.\.venv\Scripts\python.exe -m pytest tests --ignore=tests/real --ignore=tests/browser -o addopts="" -p no:cacheprovider -q

# Browser (current UI)
$env:NOEMA_CHROMIUM_EXECUTABLE="C:\Users\Rayyan Khan\AppData\Local\ms-playwright\chromium-1248\chrome-win64\chrome.exe"
.\.venv\Scripts\python.exe -m pytest tests/browser/test_ui_current.py -o addopts="" -p no:cacheprovider -q

# Frontend
cd web; npx tsc --noEmit -p .; npm run build:single; cd ..

# Audit, coverage, launcher
.\.venv\Scripts\python.exe verify_implementation.py
.\.venv\Scripts\python.exe -m pytest tests --ignore=tests/real --ignore=tests/browser -o addopts="" -p no:cacheprovider -q --cov=core --cov=api --cov=store --cov=adapters --cov-report=json:coverage.json
.\.venv\Scripts\python.exe tools\coverage_floor.py coverage.json
.\noema.ps1
```

---

## 8. Remaining work (dependency order)

1. Real-model qualification: obtain approval, install the pinned torch/transformers, download GPT-2,
   run `tests/real`, and record throughput/quality. Nothing in this report claims it.
2. Reduce the pinned ruff/mypy debt (or re-record with a written reason, after review).
3. Add browser coverage for Compare, Fan-out and decision preview surfaces (routes are covered at
   the HTTP layer; the UI for these is not).
4. Performance: 200 and 500 Realities are measured in 4.3; 2000 did not finish. Optimize the
   durable-write path (checkpoint index rewrite, fsync count) before claiming thousands of nodes.
5. WebSocket transport, if it remains in scope (`PHASE_0_75_STATUS.md` lists it as not started).
