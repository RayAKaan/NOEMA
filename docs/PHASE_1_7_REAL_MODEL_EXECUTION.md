# Phase 1.7 — Real-model host qualification and execution readiness

**Branch:** `phase-0.85-real-model`
**Base commit:** `092830d` — *docs(process): Phase 1.6.3 Super Plan Mode adoption*
**Plan executed:** `docs/planning/plans/super-plan-mode-1794994200.md` (resumed; gate answered as
**option 4 — Accept Phase 1 only**, i.e. Stage A)
**Rules applied:** `docs/engineering/NOEMA_PLANNING_RULES.md`

## Status at a glance

| Stage | Tasks | State |
|---|---|---|
| **A — no hardware required** | A1, A2, A3, A4, A5, A6 | **DONE** — implemented, tested, gated |
| **B — the user's Windows machine** | B1, B2 | **BLOCKED** — requires the machine this session cannot reach |
| **C — the evidence run** | C1–C6 | **BLOCKED** — stops at approval gate G-1 (weights) and G-2 (torch) |

**Phase 1.7 is not complete, and is not claimed to be.** Real-model execution remains unverified:
`adapters/hf_hooks.py` has never run against real weights, its measured coverage is still 0 %, and
23 of the 42 pinned mypy errors are still in that file. What this phase has done is make the next
step a measurement instead of a guess.

---

## 1. Task-by-task

### A1 — probe layer · **DONE**
`experiments/real_model/verify_windows_host.py` (new, 470 lines, stdlib only).

Probes: platform + Windows build (`winreg`), CPU, memory (`GlobalMemoryStatusEx` on Windows,
`/proc/meminfo` on Linux, `sysctl`+`vm_stat` on macOS), page file / commit limit, GPU
(`nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version,compute_cap`), interpreter and
virtualenv, `torch` (version, CUDA build, `cuda.is_available()`, device name, compute capability),
`transformers`, Hugging Face cache roots (`HF_HUB_CACHE`, `HUGGINGFACE_HUB_CACHE`, `HF_HOME`,
default, `%LOCALAPPDATA%`) with measured bytes for `models--gpt2`, and free disk.

Every probe is `try`-guarded and returns `{"known": false, "reason": …}` rather than raising or
defaulting to something that reads like a pass. **No download, no install, no system change**, and
the only subprocesses are queries (`nvidia-smi`, `sysctl`, `vm_stat`).

**Evidence:** run against this Linux sandbox — verdict `FAIL`, exit code 3, `0.95 GiB` available of
`1.94 GiB` total, no GPU, `torch` absent, `transformers` absent, `gpt2` absent from every cache root.

### A2 — policy layer and report · **DONE**
`band_for()` / `evaluate()` (pure) and `render()` / `main()` in the same file.

The brief's four bands, applied to **available** RAM: `<4 GiB` FAIL, `4–6` restricted,
`6–8` conditional, `≥8` preferred. `evaluate()` is a pure function over a dict, which is what makes
A3 possible. Exit codes: `0` PASS/CONDITIONAL, `3` FAIL, `2` usage — the same convention as
`experiments/laya/verify_host.py`. `--json` writes the full record; `--reserve-mb` lets a caller
judge headroom after the OS and the editor have taken their share.

### A3 — policy tests with synthetic hosts · **DONE**
`tests/unit/test_verify_windows_host.py` (new, 27 tests, no hardware, runs in CI job A).

Covers: every band boundary pinned individually (0.94 / 3.99 / 4.0 / 5.5 / 6.0 / 7.99 / 8.0 / 15.4
GiB); **installed RAM never substituted for available RAM** (16 GiB total with 3 GiB free is a FAIL);
unmeasurable memory is CONDITIONAL, never a FAIL and never a PASS; absent GPU is a warning with no
verdict change; a 1650-class 3 500 MiB free is "comfortable for a 124M model"; 800 MiB free is
flagged short of the 2 048 MiB assumption; missing `torch`/`transformers` become **G-2 approvals
without failing the host**; CPU-only torch is recorded as measured; absent weights become a **G-1
approval with a size**; present weights remove it; an exhausted page file is a warning and not a
FAIL; the JSON record round-trips with unknown probes; `--reserve-mb` moves a verdict across a band
boundary (9 GiB passes, 9 GiB less 2 GiB reserved does not); negative reserve is a usage error;
FAIL exits 3 and PASS/CONDITIONAL exit 0.

### A4 — `HOST_QUALIFICATION.md` · **DONE**
The two-command Windows procedure, a table of what each command reads/writes/installs (nothing), how
to read the verdict, the arithmetic behind the 4 GiB floor (500 MB weights + 250 MB runtime, from
`docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md`), what to do on FAIL (re-measure **once** with the machine
idle; not retry until it passes), and what is *not* allowed to fix a FAIL. The results table is
deliberately **blank** — a pre-filled table would be a fabricated measurement.

### A5 — `EXECUTION_RUNBOOK.md` · **DONE**
Qualified host → evidence artefacts: the weight question, the dependency question, the environment
variables the Windows run must set (from A6), `pytest tests/real`, a triage table for the seven
failure modes the first real run is most likely to hit, and the artefact hand-back list.

Two commands in it were wrong in the first draft and were corrected against the repository, not
guessed: the harness runner is `python -m experiments.run_phase092` (not
`experiments.real_runtime_harness`, which is a library with no CLI), and `--stages A` is the cheap
smoke test before the full `ABCDEF`. Both were verified with `--help` here.

### A6 — Windows portability audit · **DONE (read-only, nothing fixed)**
`experiments/real_model/PORTABILITY_FINDINGS.md`. Four findings, each with `file:line`:

| # | Finding | Where |
|---|---|---|
| F1 | `os.replace` over an open destination fails on Windows (`WinError 32`); the real-model lifecycle test deliberately builds a second store over the same directory | `core/checkpoint/store.py:72-77, 88-94, 147-154`; `store/reality_store.py:100-106` |
| F2 | `os.fsync` maps to `_commit` on Windows — OS buffer, not media — so the durability claim is weaker on NTFS than on ext4 | the same five `os.fsync` calls |
| F3 | `NOEMA_STORE_DIR` defaults to `/tmp/noema-store`, which on Windows is `\tmp\noema-store` on the current drive; `mkdir(parents=True)` there normally needs elevation. Not caught by tests, which all pass an explicit `tmp_path` | `api/app.py:204`; `store/reality_store.py:52` |
| F4 | checkpoints default under the store dir, so a OneDrive-synced store reintroduces F1 through the sync client's handles | `api/app.py:211-213` |

The audit also records what it did **not** find (path separators, case sensitivity, long paths,
encoding, SQLite journal mode), so an absence is distinguishable from a gap in checking. Fixes are
out of scope by the plan's own rule R5; the runbook carries the three environment settings that
avoid F1/F3/F4 instead.

---

## 2. Files changed

**Added (7):**

| Path | Lines | What |
|---|---|---|
| `experiments/real_model/__init__.py` | 0 | package marker |
| `experiments/real_model/verify_windows_host.py` | 470 | probes + policy + report (A1, A2) |
| `experiments/real_model/HOST_QUALIFICATION.md` | 165 | Windows procedure (A4) |
| `experiments/real_model/EXECUTION_RUNBOOK.md` | 185 | qualified host → artefacts (A5) |
| `experiments/real_model/PORTABILITY_FINDINGS.md` | 120 | persistence audit (A6) |
| `tests/unit/test_verify_windows_host.py` | 230 | 27 policy tests (A3) |
| `docs/PHASE_1_7_REAL_MODEL_EXECUTION.md` | this file | phase report |

**Modified:** `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md`, `CHANGELOG.md` (status only).

**Not touched:** no product code (`core/`, `api/`, `adapters/`, `store/`, `web/`), no existing test,
no fixture, no CI workflow, no pinned baseline, no `o`pencode integration.

## 3. Commands executed

```bash
# A1/A2 — the tool, against this Linux sandbox (a smoke test, NOT a qualification of the user's PC)
python experiments/real_model/verify_windows_host.py                       # verdict FAIL, exit 3
python experiments/real_model/verify_windows_host.py --json /tmp/host_report.smoke.json
python -m experiments.real_model.verify_windows_host --help

# A3 — the policy tests
python -m pytest tests/unit/test_verify_windows_host.py -o addopts="" -p no:cacheprovider -q

# A5 — verifying the documented commands exist and mean what the runbook says
python -m experiments.run_phase092 --help

# lint / types / baseline for the new code
ruff check experiments/real_model tests/unit/test_verify_windows_host.py
python tools/quality_baseline.py check

# regression, all eight gates
bash tools/ci_local.sh
```

Nothing else was executed. No `pip install`, no `huggingface-cli`, no model load, no `pytest
tests/real`, no inference of any kind.

## 4. Test results

| Suite | Result |
|---|---|
| `tests/unit/test_verify_windows_host.py` (new) | **27 passed** |
| CPU suite (`tests` minus `tests/real`, `tests/browser`) | **702 passed, 1 skipped** (was 675/1; +27) |
| Browser suite | **40 passed** |
| Verifier | **35/35** |
| ruff (shipped + tests) | **0 findings**; new files clean on first check after fixes |
| ruff (`experiments/`, pinned) | **147 → 147** — the new file adds none |
| mypy | **42 pinned, 42 now** — unchanged |
| Coverage floors | 91.3 % executed / 78.8 % total — unchanged (the new module is tooling, outside the measured set) |
| **`tools/ci_local.sh` (all eight gates)** | **PASS A–H** |

Two defects were found and fixed **inside the new code** during A1, both real:

1. **A Python 3.11 syntax error** — `render()` used multi-line conditional expressions inside
   f-string replacement fields, which only became legal in 3.12 (PEP 701). The repository's CI runs a
   3.11 leg; `ruff` (target `py311`) caught it as `invalid-syntax` and the conditionals were hoisted
   into helpers before the f-strings.
2. **A wrong test premise** — the `--reserve-mb` test asserted that 9 GiB minus 2 GiB reserved was a
   PASS. It is 7 GiB, which is band 3 (`CONDITIONAL`). The test was corrected to assert the
   boundary-crossing it was always about, rather than the implementation being bent to fit it.

## 5. Windows qualification status

**Not run.** No measurement of the user's machine exists, and none is claimed.

What does exist is the procedure (`HOST_QUALIFICATION.md`) and the tool that produces the record
(`host_report.json`), both verified on Linux where they can be. The plan's Stage B is two commands on
a machine this session cannot reach:

```powershell
py -3 experiments\real_model\verify_windows_host.py --json host_report.json
```

Everything downstream is gated on the verdict it prints. Until it exists, the GTX 1650 / Ryzen 3 3100
/ 16 GB figures remain **specifications**, exactly as the brief said — they are not measurements and
are not treated as any.

## 6. Model-download approval status

**Not requested for action and not performed.** `HFHooksAdapter.load()` is
`local_files_only=True`: the adapter cannot download even if a test wanted it to, so the only path to
weights is an explicit command with an explicit yes.

| Property | Value |
|---|---|
| Model | `gpt2` — GPT-2 small, 124M parameters |
| Licence | **MIT**, ungated, no account required |
| Revision | `main` (record the resolved commit SHA at download time) |
| Download | **≈ 548 MB** safetensors + ≈ 2 MB config/tokenizer; exclude the duplicate `pytorch_model.bin` |
| Resident | ≈ 500 MB fp32 weights + ≈ 250 MB runtime (CPU); ≈ 500 MB VRAM + CUDA context (GPU) |
| Disk after | ≈ 550 MB in the HF cache |
| Network | `huggingface.co` only |
| Gate | **G-1** — awaiting an explicit yes |

The command, unchanged from the runbook, is in §"Approval gate" below. **Nothing has been
downloaded**, and this session has not run it.

## 7. Remaining blockers, in the order they unblock

| # | Blocker | Owner | Unblocks |
|---|---|---|---|
| 1 | Host qualification not run | the user, on the Windows machine | B1 → B2 → all of Stage C |
| 2 | Verdict unknown (PASS / CONDITIONAL / FAIL) | #1 | whether any of Stage C happens |
| 3 | Weights absent (expected) — gate **G-1** | the user's explicit yes → then §6 command | C2, C4, C5 |
| 4 | `torch`/`transformers` absent on that machine, or CPU-only — gate **G-2** | measured by the probe, then approved | C3, C4 |
| 5 | **No real-model execution has ever happened** | #1–#4 | the phase's central claim |
| 6 | `adapters/hf_hooks.py` at 0 % coverage, 23 pinned mypy errors | #5 | Phase 1.7 completion |
| 7 | Windows portability findings F1–F4 | a later phase's approval (gate G-4) | nothing in 1.7 — they are recorded |

## 8. Git

| | |
|---|---|
| Branch | `phase-0.85-real-model` |
| Phase commit | the commit whose body links this report (`git log -1`) |
| Working tree | clean at the end of the phase |
| `master` | untouched |
| Push / force-push | none |

---

## 9. What this phase deliberately did not do

* **No product code changed**, including `adapters/hf_hooks.py` — the four portability findings are
  recorded, not fixed (plan risk R5, gate G-4).
* **No weight downloaded**, no `pip install`, no driver or page-file change (gates G-1, G-2, G-3).
* **No second harness** — `experiments/run_phase092.py` + `experiments/real_runtime_harness.py` are
  the evidence path, and the runbook points at them.
* **No inference run**, no claim about whether the model fits, no OOM retry, no fabricated
  measurement. The results table in `HOST_QUALIFICATION.md` is blank on purpose.
* **No test weakened, no CI gate relaxed, no baseline re-recorded.**

## 10. Approval gate — G-1 (weights)

Presented, not assumed:

```
Model        gpt2  (GPT-2 small, 124M parameters)
Licence      MIT — ungated, no account needed
Revision     main  (record the resolved SHA)
Download     ≈ 548 MB safetensors + ≈ 2 MB config/tokenizer
Resident     ≈ 500 MB fp32 weights + ≈ 250 MB runtime (CPU) / ≈ 500 MB VRAM + CUDA context (GPU)
Disk         ≈ 550 MB in the Hugging Face cache
Network      huggingface.co only
Command      hf download gpt2 --include "*.json" "*.txt" "*.safetensors" --exclude "pytorch_model.bin"
```

It should be run **after** the host qualification says PASS or CONDITIONAL, and only if
`host_report.json` reports `hf_cache.present: false`. Answer "yes, download gpt2" and the runbook
continues from §1; answer anything else and Stage C stops here with this document as the result.

The same gate list applies to G-2 (a CUDA torch in a new venv) — nothing will be installed until that
is approved separately, with the wheel chosen from the compute capability the probe measured.
