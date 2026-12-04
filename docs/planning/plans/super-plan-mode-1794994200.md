# Implementation Plan: Phase 1.7 — Real-Model Host Qualification and Execution Readiness

**Generated:** 2026-11-18T09:30:00+00:00
**Saved to:** `docs/planning/plans/super-plan-mode-1794994200.md`
**Effort Estimate:** L (12 tasks, two of them blocked on the user's Windows machine)
**Risk Level:** Medium — nothing in this plan changes shipped product code, but the phase's whole
point is to find out whether the real path works, and it may not
**Model:** not pinned; the workflow runs on whatever the session has active
**Mode:** planning only. Nothing in this document has been executed. No file outside
`docs/planning/plans/` was written to produce it.

> Produced through `/super-plan-mode` (Super Plan Mode, upstream `51229ea`) with
> `docs/engineering/NOEMA_PLANNING_RULES.md` applied. Every claim below was read out of this
> repository in this session; nothing is inferred from a roadmap that might be stale.

---

## 1. Objective

Establish, with evidence, whether a real Hugging Face model can execute inside NOEMA on the user's
Windows machine (GTX 1650 4 GB, Ryzen 3 3100, 16 GB RAM), and prepare a reproducible, gated
real-model evaluation.

Concretely, at the end of Phase 1.7 either:

* a qualification report exists showing the host **PASS**/**CONDITIONAL**/**FAIL** against measured
  RAM, page file, VRAM, driver and Python/torch state, with the numbers and the timestamps; **and**
* a real-model run of the product path (`core.engine.Engine` + `HFHooksAdapter`, not a mock) has
  produced evidence artefacts on that machine; **or**
* a written, measured account of exactly why it cannot — which is the same value, honestly delivered.

"Phase 1.7 is done" never means "the model works". It means "we know, from measurement, whether it
does".

## 2. Current-state investigation (what already exists)

Read in this session. This section exists because three of the four things a naive plan would build
from scratch are already here.

### 2.1 The real execution path

| Step | Implementation | Real-model coverage today |
|---|---|---|
| Model + tokenizer loading | `adapters/hf_hooks.py::HFHooksAdapter.load` (`.load()` = `AutoTokenizer`/`AutoModelForCausalLM.from_pretrained(..., local_files_only=True)`) | `tests/real/*` — **never executed here**: no torch, no weights |
| Adapter construction | `api/app.py::build_adapter` (`NOEMA_ADAPTER=hf`, `NOEMA_MODEL_ID`, `NOEMA_DEVICE`, `NOEMA_DTYPE`, `NOEMA_MODEL_REVISION`) | `tests/api/test_api_contract.py` covers the fake path only |
| Capability/binding verification | `HFHooksAdapter._verify_bindings`, `blocks()`, `module_for()`, `capabilities()` | `tests/real/test_hf_hooks_interventions.py`, `test_hf_hooks_isolation.py` |
| Hook registration | `_install_hooks`, `_make_pre_hook`, `_make_post_hook`, `_install_attention_bias` | real-model tests exist; not runnable here |
| Prefill | `HFHooksAdapter.prefill` → `_build_cache` | `tests/real/test_continuation_extends_the_cache.py` |
| Generation | `HFHooksAdapter.generate` → `_generate_locked`, `_pick`, `_apply_logit_bias` | `tests/real/test_token_continuation.py`, harness `A_generation.json` |
| Cache capture / reuse | `HFCheckpoint`, `_clone_cache`, `_crop_cache`, `cache_truth()` | `tests/integration/test_cache_truth.py` (fake), `tests/real/*` |
| Continuation | `core/continuation.py` + `HFCheckpoint.truncate` | `tests/real/test_continuation_extends_the_cache.py` |
| Checkpoint creation | `save_checkpoint` (KV bytes + metadata) | `tests/real/test_checkpoint_durability.py` |
| Checkpoint restoration | `load_checkpoint`, `core/checkpoint/lifecycle.py::restore` | `tests/real/test_engine_checkpoint_lifecycle.py` |
| Hook removal / cleanup | `_install_hooks` context managers, `_lock()` | `tests/real/test_hf_hooks_isolation.py` |

**Fact that changes the shape of this phase:** `load()` passes `local_files_only=True`. The adapter
**never downloads anything**. Weight acquisition is therefore a separate, explicitly-gated act
(§9), not a side effect of running tests.

**Second fact:** `tests/real/` skips itself when weights are absent —
`pytest.fixture: HFHooksAdapter(model_id="gpt2").load()` → `pytest.skip(f"gpt2 not available locally: {exc}")`.
So a real run is opt-in by *presence of weights*, never by a flag that could be forgotten.

### 2.2 Tooling that already exists and must be reused, not rebuilt

| Existing | What it gives Phase 1.7 |
|---|---|
| `experiments/real_runtime_harness.py` | Drives `core.engine.Engine` + a real adapter and writes `manifest.json`, `A_generation.json` … `F_comparison.json`, `README.md` under `experiments/results/phase092_<model>_<timestamp>/`. "Mechanical correctness separated from output quality" is already its design rule. **Phase 1.7's evidence run is this harness, not a new one.** |
| `experiments/laya/verify_host.py` | The house style for host qualification: `PASS`/`CONDITIONAL`/`FAIL` policy, `--json <path>` approval record, exit codes, `/proc/meminfo` + cgroup + package probes, and a test suite (`tests/decision/unit/test_verify_host.py`). Phase 1.7's Windows script should mirror its *interfaces* while reading Windows sources. |
| `docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` | The memory arithmetic precedent: GPT-2 (124M) ≈ **500 MB weights + ~250 MB runtime**, fp32-on-CPU being ~2× the download. |
| `docs/PHASE_1_5_HOST_VERIFICATION.md` | The honest-failure precedent: this workspace host is **1 982 MB / 2 vCPU**, which is why nothing was downloaded. |
| `.github/workflows/ci.yml` + `tools/ci_local.sh` | Eight gates, `HF_HUB_OFFLINE=1`, no torch install, `tests/real` excluded by path. Real-model evidence therefore cannot be produced in CI — by design. |
| `docs/PHASE_1_6_2_CI_AND_ENGINEERING_QUALITY_GATES.md` | The baseline the plan is judged against: 675 CPU / 40 browser / 35/35 verifier / ruff 0 / mypy 42 pinned / coverage 91.3 % & 78.8 %. |

### 2.3 What the repository says about the host it would run on

* This workspace: 2 vCPU, 1 982 MB RAM, no GPU, no torch, no weights (`docs/PHASE_1_5_HOST_VERIFICATION.md`).
  **The evidence run cannot happen here** — this is a hard constraint, not an inconvenience.
* The user's machine: Windows, GTX 1650 4 GB, Ryzen 3 3100, 16 GB RAM — *declared*, not measured.
  The brief is explicit that these are hardware specifications, not proof of available memory.

## 3. Gap analysis

| # | Gap | Evidence | Consequence if unaddressed |
|---|---|---|---|
| G1 | No measurement of the Windows host: free RAM, page file, VRAM, driver, CUDA capability | nothing in `experiments/` reads Windows memory or `nvidia-smi` | every plan after this one would quote the brief's numbers as if they were measurements |
| G2 | No Windows-side Python/torch inventory | `requirements-ci.txt` deliberately excludes torch; `services/laya/requirements.lock` pins torch 2.15.0+cpu for a *different* environment | a CUDA-enabled torch is required for the GTX 1650, and nobody has checked what the user actually has |
| G3 | No check for whether GPT-2 weights are already in the user's HF cache | `local_files_only=True` means absence is a skip, not an error | the download decision (approval-gated) would be made blind |
| G4 | `adapters/hf_hooks.py` has 0 % measured coverage and 23 of the 42 pinned mypy errors | Phase 1.6.2 report §5–§6 | the largest unverified surface in the product stays unverified |
| G5 | The Phase 0.9.2 harness has not been run against a real model on this branch | `experiments/results/` holds older artefacts; no Phase 1.6-era evidence exists | "reproducible evaluation" is a claim, not a measurement |
| G6 | No documented execution sequence a user can follow between "qualified host" and "evidence artefacts" | the harness docstring has usage, the docs do not connect the dots | the run would need a session with this conversation in it |
| G7 | `docs/MODEL_COMPATIBILITY.md` marks several rows `[?]` for GPT-2 on CUDA | that file itself | unmeasured claims can leak into UI text later |

Non-gaps, stated so they are not rebuilt: the adapter exists, the checkpoint contract exists, the
tests exist and are written to skip cleanly, the harness exists, the host-qualification *pattern*
exists. This phase measures and documents; it does not re-implement. This plan was revised once after
self-evaluation: task A6 (a Windows portability audit of the persistence layer) and risks R11–R12
were added because the evaluation found the first draft had assumed a Linux-only store path.

## 4. Proposed solution

**A three-stage phase, with a hard stop between each.**

1. **Stage A — readiness artefacts that need no hardware** (writable and testable *here*): a
   cross-platform host-qualification script, its synthetic-fixture tests, the qualification
   runbook, and the execution runbook. No weights, no torch, no network, no GPU.
2. **Stage B — measurement on the user's Windows machine** (the user runs it, or approves this
   session's exact commands): `verify_windows_host.py --json host_report.json`, producing
   `HOST_QUALIFICATION.md` from *measured* values.
3. **Stage C — the evidence run**, gated on two approvals (weights present-or-downloaded; torch
   installed), then `pytest tests/real` + the Phase 0.9.2 harness, with artefacts committed.

The Windows script is written to run **on all three platforms** so that it can be tested here
against synthetic inputs and so that a Linux host can be qualified with the same tool — but its
Windows sources (`ctypes` `GlobalMemoryStatusEx`/`GlobalMemoryStatusEx` page-file counters,
`nvidia-smi` queries, `winreg` build number) are the ones that matter for this phase.

**Rejected alternative:** write the qualification logic as a shell/PowerShell script and have the
user paste its output. Rejected because it cannot be unit-tested in this repository, cannot produce
the `host_report.json` record the brief requires, and would put parsing logic in a document instead
of in code with fixtures.

**Rejected alternative (2):** install torch + `transformers` here and run GPT-2 on this 2 GB VM.
Rejected: no weights, no download approval, ~750 MB + KV cache against a 1 982 MB total with no
swap — it is Phase 1.5's failure mode repeated, and it would produce no evidence about *Windows*,
which is the actual question.

## 5. Architecture impact

**Product code: none.** This phase adds tooling, tests for that tooling, documents and evidence.
The one place it may touch shipped code is if the real run exposes a defect — which is **out of
scope for 1.7** and would require a scope-expansion approval under
`docs/engineering/NOEMA_PLANNING_RULES.md` §6.

| Component | Touched? | How |
|---|---|---|
| `adapters/hf_hooks.py` | read-only in 1.7 | executed for the first time; any defect found is *recorded*, not fixed |
| `api/app.py::build_adapter` | read-only | `NOEMA_ADAPTER=hf` is the supported switch; no change needed |
| `core/*` | untouched | the harness drives the same engine the API does |
| `experiments/real_model/` | **created** | qualification script, fixtures, runbooks |
| `.github/workflows/ci.yml` | untouched | CI still never installs torch; the new script's *tests* run in job A because they need no model |
| `tests/` | **+1 file** | `tests/unit/test_verify_windows_host.py` — pure-function tests over synthetic host dicts |
| `docs/` | **+4 files** | `PHASE_1_7_REAL_MODEL_EXECUTION.md`, `HOST_QUALIFICATION.md`, plus the two runbooks under `experiments/real_model/` |

### Invariants (all 17, stated)

| Invariant | Impact |
|---|---|
| 1–9 (continuation, parent history, isolation, checkpoints, cache, ancestry, transparency, replayability, decision fallback) | **untouched by construction** — no product code changes. Stage C *exercises* 1, 3, 4, 5, 6, 7, 8 on a real cache; their tests are not edited. |
| 10 LAYA disabled | untouched; the run sets no `NOEMA_DECISION_*` variables |
| 11–17 (graph layouts, card content, fork-after-reload, relations, compare, steering disclosure, keyboard) | untouched; the browser suite is not part of this phase |

## 6. Task breakdown

Each task is independently completable and verifiable. Complexity is relative ordering, not a time
estimate.

### Stage A — no hardware required (can be completed and verified in this workspace)

**Task A1 — `experiments/real_model/verify_windows_host.py`: the probe layer** 🟢 High confidence
- Files: `experiments/real_model/__init__.py` (create), `verify_windows_host.py` (create)
- Requirements: read-only; no imports beyond the standard library at module import time; every probe
  returns `None`/`"unknown"` when its source is absent rather than raising; no package installation,
  no subprocess that mutates state, no network.
- Probes: `platform_info()` (Windows version/build via `platform` + `winreg` when present), `cpu()`
  (model, physical/logical cores), `memory()` (total, available, via `ctypes` `GlobalMemoryStatusEx`
  on Windows; `/proc/meminfo` on Linux; `sysctl -n hw.memsize`/`vm_stat` on macOS), `page_file()`
  (Windows commit/page-file totals; `swap` on Linux), `gpu()` (`nvidia-smi
  --query-gpu=name,memory.total,memory.used,driver_version,compute_cap --format=csv,noheader`),
  `python_env()` (`sys.version`, venv detection via `sys.prefix != sys.base_prefix`), `torch_env()`
  (`importlib.util.find_spec("torch")`, then `torch.__version__`, `torch.version.cuda`,
  `torch.cuda.is_available()`, `torch.cuda.get_device_name(0)` — all inside `try`), `transformers_env()`,
  `hf_cache()` (cache root from `HF_HOME`/`HUGGINGFACE_HUB_CACHE`/`~/.cache/huggingface/hub`, plus the
  Windows default, then look for `models--gpt2` and its largest blob size) and `disk_free()`.
- Acceptance: running it on this Linux VM produces a complete report with `"platform": "linux"`, real
  memory numbers, `gpu: null`, `torch: absent`, `hf_cache.gpt2: false`, and **no exception**.
- Tests: none at this layer beyond the acceptance run; the policy layer (A2) is what gets unit tests.
- Risks: `nvidia-smi` absent (handled); `winreg` unavailable off Windows (guarded).

**Task A2 — the policy layer and the report** 🟢 High confidence
- Files: same module: `evaluate(host) -> Verdict`, `main(argv)`.
- Requirements: the brief's thresholds exactly — `<4 GB` FAIL, `4–6 GB` **Restricted**, `6–8 GB`
  **Conditional**, `≥8 GB` **Preferred**; GPU VRAM reported, never assumed sufficient; Python/torch
  facts reported as present/absent with versions; explicit `reasons[]` for any non-PASS; `--json`
  writes `host_report.json` with `generated_at`, `tool_version`, every measured value and the verdict;
  exit codes `0` PASS/CONDITIONAL, `3` FAIL-shortfall (matching `experiments/laya/verify_host.py`),
  `2` usage error.
- Acceptance: `--json` output round-trips; verdict flips correctly across the four memory bands.
- Tests: `tests/unit/test_verify_windows_host.py` (Task A3).
- Risks: threshold semantics at boundaries — pinned by tests.

**Task A3 — unit tests for the policy, with synthetic hosts** 🟢 High confidence
- Files: `tests/unit/test_verify_windows_host.py` (create)
- Requirements: at least: four memory bands; missing GPU; GPU present but VRAM `< 2 GB`; torch absent;
  torch present but CUDA unavailable; weights absent; weights present; page file disabled
  (Windows with no page file = a real FAIL condition for a 500 MB model on a 16 GB machine? — no:
  page file absence is a *warning*, since 16 GB RAM is ample; the test pins it as a warning, not a
  FAIL). These tests import only the pure policy function and pass dicts — **no probing, so they run
  in CI**.
- Acceptance: `pytest tests/unit/test_verify_windows_host.py` green; ruff-clean; mypy-clean (new code)
  or the pinned-baseline check unchanged.
- Risks: none material.

**Task A4 — `experiments/real_model/HOST_QUALIFICATION.md`: the Windows runbook** 🟢 High confidence
- Files: create. Content: preconditions; the exact commands (`py -3 --version`,
  `python -m venv .venv`, `python experiments/real_model/verify_windows_host.py --json
  host_report.json`); what each command *does* and does not change; how to read the verdict; the
  memory arithmetic from `docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` (GPT-2 ≈ 500 MB weights + 250 MB
  runtime) applied to each band; what to do on FAIL (and what *not* to do: no driver changes, no
  page-file surgery without approval); and the "measure, do not assume" rule for the GTX 1650's 4 GB.
- Acceptance: a reader who has never seen this conversation can produce `host_report.json`.
- Risks: drift between the runbook and the script. Mitigation: the runbook quotes the script's own
  `--help` output, and A3 pins the exit codes.

**Task A5 — `experiments/real_model/EXECUTION_RUNBOOK.md`: qualified host → evidence artefacts** 🟢 High confidence
- Files: create. Content: the ordered sequence (weights presence check → **approval gate** →
  weight acquisition *if approved* → torch install *if approved* → `pytest tests/real` → Phase 0.9.2
  harness → artefact locations), the exact commands, the expected runtime/VRAM per step, the
  `NOEMA_ADAPTER=hf` / `NOEMA_MODEL_ID=gpt2` / `NOEMA_DEVICE=cuda|cpu` matrix, and a triage table for
  the failure modes the first real run is most likely to hit (transformers API drift on `dtype=`,
  `DynamicCache` crop support, CUDA dtype mismatch, hook leak between tests, OOM).
- Acceptance: the runbook's sequences are exactly the commands this plan's Stage C names.
- Risks: writing commands nobody has run. Mitigation: every command in it is also a Task in Stage C
  with an explicit owner (user's machine vs this session).

**Task A6 — Windows portability audit of the persistence layer (read-only)** 🟡 Medium confidence
- Files: **none created or changed**; findings go into `docs/PHASE_1_7_REAL_MODEL_EXECUTION.md`
- Why this is in scope: the checkpoint and reality stores are on the real-model execution path, and
  they were written and measured on Linux. Three concrete Windows risks were found while writing
  this plan and none of them is hypothetical:
  1. `core/checkpoint/store.py` and `store/reality_store.py` write with `tempfile.mkstemp` +
     `os.fsync` + `os.replace`. On Windows `os.replace` raises `PermissionError [WinError 32]` when
     the destination is open by another handle — which is exactly what a durability test that
     reopens a store does.
  2. `os.fsync` on Windows flushes to the OS cache but does not force the media, so the durability
     claim that rests on it is weaker on NTFS than on ext4. That is a statement about the platform,
     not a defect, but it must be recorded where the claim is made.
  3. `api/app.py` defaults the store directory to `/tmp/noema-store`, which on Windows resolves to
     `\tmp\noema-store` on the current drive — usually not creatable without elevation. The tests
     pass an explicit `tmp_path`, so the suite will not notice; a human starting the server will.
- Requirements: read, do not fix. Produce a short findings list with file:line references and a
  "what the Stage C run must set" table (`NOEMA_STORE_DIR`, `NOEMA_CHECKPOINTS`).
- Acceptance: the findings exist, each with a line reference, and Stage C's runbook names the
  environment variables that avoid risks 1 and 3.
- Tests: none — this is an audit. Any *fix* is out of scope (§5, risk R5).

### Stage B — requires the user's Windows machine

**Task B1 — run the qualification** 🔴 Low confidence until it runs
- Owner: **the user** (or this session, only if the user runs the commands themselves and pastes the
  output; this session has no access to that machine).
- Steps: `python experiments/real_model/verify_windows_host.py --json host_report.json`, then commit
  `host_report.json`.
- Acceptance: `host_report.json` exists with a real `generated_at`, and `HOST_QUALIFICATION.md` is
  written **from those numbers**, not from the brief's specifications.
- Stop condition: verdict FAIL → Stage C does not happen; the phase delivers the measurement plus the
  shortfall arithmetic, exactly as Phase 1.5 did.
- Risks: the machine's *available* RAM at qualification time is the deciding number, and an editor,
  browser and the OS can eat 4–6 GB of 16 GB.

**Task B2 — write `experiments/real_model/HOST_QUALIFICATION.md`'s results section** 🟡 Medium
- Files: modify the runbook with a results section (verdict, measured table, timestamp, what was
  refused and why).
- Acceptance: every number in the table traces to `host_report.json`.

### Stage C — the evidence run (gated, may be refused)

**Task C1 — establish weight state, then ask** 🟢 High confidence
- Steps: read `host_report.json`'s `hf_cache.gpt2`; if present, record digests and skip C2.
- If absent: **stop and request approval** for `huggingface-cli download gpt2` (≈ 548 MB, MIT,
  ungated). Refusal ends Stage C with the finding recorded.
- Acceptance: an explicit yes/no in the conversation before any byte is fetched.

**Task C2 — (conditional) acquire weights** 🟢 High confidence, gated
- Only after C1's approval. Command documented in the runbook; verify the cache afterwards with the
  same probe, so the record proves what landed.

**Task C3 — (conditional) install a CUDA-enabled torch + transformers** 🟡 Medium, gated
- Only after explicit approval; the user's existing environment must not be silently replaced —
  a fresh venv is created and the *existing* one is left alone. Version choice must match the
  installed driver's CUDA capability (measured in B1), not a guess.
- Acceptance: `torch.cuda.is_available()` is `True` **or** the plan records CPU-only execution as the
  fallback, with the measured reason.

**Task C4 — run `pytest tests/real` on the real adapter** 🟡 Medium
- Command: `pytest tests/real -o addopts="" -p no:cacheprovider -q`, `NOEMA_DEVICE=cuda`, `NOEMA_DTYPE=float32`
  for the first run (fp16 on a 4 GB card is a follow-up measurement, not a first run).
- Acceptance: a pass/fail count with named failures; **no test is edited to make this pass**.
- Risks: this is where real defects surface. Triage per the runbook; fixes require scope approval.

**Task C5 — run the Phase 0.9.2 harness for evidence artefacts** 🟡 Medium
- Command: as in `experiments/real_runtime_harness.py`'s docstring, writing to
  `experiments/results/phase092_gpt2_<timestamp>/`.
- Acceptance: `manifest.json`, `A_generation.json` … `F_comparison.json` and the generated `README.md`
  exist, and every number in them came from the run (the harness's own rule 1).

**Task C6 — `docs/PHASE_1_7_REAL_MODEL_EXECUTION.md`** 🟢 High confidence
- Content: the verdict, the measured table, what ran and what did not, artefact paths, the
  invariant-by-invariant result of the real run (1, 3, 4, 5, 6, 7, 8), and the honest list of what
  remains unverified. Updates `docs/MODEL_COMPATIBILITY.md`'s `[?]` rows **only where measurement
  now exists**, and `docs/NOEMA_FEATURE_INVENTORY.md`'s "real-model execution" row.

### Ordering and dependencies

```
A1 → A2 → A3 ─┬→ A4 ─┬→ B1 → B2 → C1 ─┬→ C2 ─┐
              └→ A5 ─┤                 └───────┴→ C3 → C4 → C5 → C6
        A6 (independent, read-only) ─┘             (A6 informs C4's environment)
```

## 7. Testing strategy, by gate

| Layer | Command | Gate | Applies to |
|---|---|---|---|
| Pure policy logic | `pytest tests/unit/test_verify_windows_host.py` | A | A2/A3 |
| Whole CPU suite (regression) | `pytest tests --ignore=tests/real --ignore=tests/browser` | A | every task |
| Browser suite (must stay green although untouched) | `pytest tests/browser` | B | A3 |
| Lint / types | `ruff check …`, `python tools/quality_baseline.py check` | F, G | all new Python |
| Coverage floors | `python tools/coverage_floor.py coverage.json` | H | new code is covered by A3; the floor must not fall |
| Verifier | `python verify_implementation.py` | E | docs-count checks |
| **Real-model** | `pytest tests/real` on the qualified host | none — CI never runs it | Stage C only |
| End-to-end evidence | `experiments.real_runtime_harness` | none | Stage C only |

`tools/ci_local.sh` runs A–H in one command; it must be green before the phase commits, twice: after
Stage A, and after the documentation tasks.

## 8. Risk register

| # | Risk | L | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Available RAM at qualification is far below 16 GB (browser, IDE, Windows itself) | High | Host lands in *Conditional* or *Restricted* | Qualify with the machine idle; the report records available-not-total; the runbook says to close what can be closed and re-measure once — not to retry until it passes |
| R2 | GTX 1650's 4 GB is *not* enough once CUDA context + fp32 GPT-2 + KV cache are resident | Medium | GPU path fails at the first generation | First run is CPU-capable by design (`NOEMA_DEVICE=cpu` is a valid fallback, slower but memory-safe); VRAM is measured before the model is loaded |
| R3 | The user's torch build is CPU-only | Medium | `torch.cuda.is_available()` false | Recorded as a finding; a CUDA wheel is a gated install (C3), never a silent replacement |
| R4 | `transformers` API drift breaks `from_pretrained(..., dtype=...)` or `DynamicCache` cropping | Medium | `tests/real` fails for version reasons, not NOEMA reasons | Runbook pins a known-good pair; the failure is triaged as environment, not product |
| R5 | The first real run exposes a product defect | Medium | Scope pressure | **Out of scope for 1.7.** Recorded with reproduction; fixing needs approval. This is the phase's most likely scope-creep vector and it is refused in advance |
| R6 | Weight download without approval | Low | Trust, and the brief's rule 2 | `local_files_only=True` means the code cannot download; the only path is the documented, gated `huggingface-cli` command in C2 |
| R7 | Evidence artefacts get hand-edited to look complete | Low | The phase's whole value | Harness rule 1 ("no fabricated execution") is quoted in the runbook; artefacts are committed unedited with their timestamp directory |
| R8 | Page-file arithmetic is mistaken for RAM safety | Medium | A machine classified PASS that then OOMs | Windows page file is recorded as *committed* capacity, never as substitutable for RAM; the verdict uses available physical RAM |
| R9 | The Windows script is only ever tested on Linux synthetic data | Medium | It fails on the machine that matters | Every probe is `try`-guarded and returns "unknown"; `--json` records `"unknown"` explicitly so a silent-failure probe is visible in the report rather than looking like a pass |
| R10 | This session cannot reach the user's machine at all | **Certain** | Stage B/C cannot run here | The plan says so up front; Stage A is the part this session owns, and B/C are written as commands a human runs |
| R11 | `os.replace` fails on Windows when the destination handle is open (`WinError 32`) | Medium | checkpoint/reality durability tests fail on the target machine for a platform reason | Task A6 records it; Stage C sets an explicit store dir and runs the durability tests one file at a time before concluding anything about the adapter |
| R12 | `os.fsync` semantics differ on NTFS; `/tmp/noema-store` is not a Windows path | Medium | a durability claim read literally would be wrong on Windows; the server would not start with defaults | Findings recorded in the phase report next to the claim; the runbook sets `NOEMA_STORE_DIR` explicitly |

## 9. Approval gates

| Gate | Operation | Default if refused |
|---|---|---|
| **G-1** | Download GPT-2 weights (≈ 548 MB) into the user's HF cache | No download; Stage C stops; the phase still delivers qualification + the evidence gap |
| **G-2** | Install a CUDA-enabled `torch` + `transformers` into a new venv on the user's machine | No install; CPU-only execution is attempted if the existing environment already has torch |
| **G-3** | Any change to drivers, page file, or system Python | Not done; recorded as a limitation |
| **G-4** | Any change to `adapters/hf_hooks.py` or other product code | Not done; defects recorded as findings for a later phase |
| **G-5** | Running the harness against a model that writes into `experiments/results/` | Nothing is written; no artefacts |

Acceptance of this plan approves Stage A only. Each gate is asked in the conversation, in its own
terms.

## 10. Completion criteria

Measurable, by name:

1. `experiments/real_model/verify_windows_host.py` exists, runs on this Linux VM and on Windows,
   exits `0`/`3`/`2` per policy, and writes a valid `host_report.json`.
2. `python -m pytest tests/unit/test_verify_windows_host.py` passes, and the whole CPU suite stays at
   **675 passed / 1 skipped** or better with **no test weakened**.
3. `tools/ci_local.sh` passes all eight gates, twice (post-Stage-A and post-docs).
4. `experiments/real_model/HOST_QUALIFICATION.md` exists, and its results table — **when Stage B has
   run** — cites only values from `host_report.json`, with the measurement timestamp.
5. `experiments/real_model/EXECUTION_RUNBOOK.md` exists and its commands match Stage C's tasks
   exactly.
6. Stage C, if approved and reachable: `pytest tests/real` reports a count with named failures, and
   `experiments/results/phase092_gpt2_<timestamp>/` contains `manifest.json`, `A`–`F` and `README.md`.
7. `docs/PHASE_1_7_REAL_MODEL_EXECUTION.md` states the verdict, and `docs/MODEL_COMPATIBILITY.md` /
   `docs/NOEMA_FEATURE_INVENTORY.md` are updated **only** where measurement now exists.
8. No product code changed, no weight downloaded, no package installed, no driver touched — unless
   the corresponding gate was explicitly approved and the approval is quoted in the report.
9. The Windows portability findings from A6 exist with file:line references, and Stage C's runbook
   sets `NOEMA_STORE_DIR` explicitly because of them.

## 11. Rollback strategy

* Stage A is additive: new files under `experiments/real_model/`, one new test file, documents. Roll
  back with `git revert <commit>` — nothing else references them.
* Stage B writes one JSON and edits one document. `git checkout -- experiments/real_model/HOST_QUALIFICATION.md`.
* Stage C writes into `experiments/results/phase092_gpt2_<timestamp>/` — a self-contained directory
  that can be deleted without touching product state; the HF cache is outside the repository and its
  removal is a separate, gated act.
* A defect found in product code during Stage C is **recorded on the phase branch, not fixed**, so
  there is never a half-fix to roll back.
* `master` is never touched; this phase's commits stay on `phase-0.85-real-model`.

## 12. Estimated complexity

| Task | Relative | Blocking dependency |
|---|---|---|
| A1 probe layer | M | — |
| A2 policy + report | S | A1 |
| A3 unit tests | S | A2 |
| A4 qualification runbook | S | A2 |
| A5 execution runbook | S | A1, A4 |
| A6 portability audit | S | A1 (read-only) |
| B1 Windows qualification | S (yours) | A1–A4, **the machine** |
| B2 results section | S | B1 |
| C1 weight state + ask | S | B1 |
| C2 weights (gated) | S | C1 approval |
| C3 torch (gated) | M | C2 or existing torch |
| C4 `pytest tests/real` | M | C3 |
| C5 harness artefacts | M | C4 |
| C6 phase report | S | C4, C5 |

No timescales: the only honest statement is that Stage A is bounded work in this repository, and
Stage B/C are bounded by access to a machine and by two approvals.

---

## Unresolved decisions (the gate is not the only thing waiting on you)

1. **Which model is the 1.7 evidence model?** The repository's default is `gpt2` (124M, MIT, ungated,
   already wired into `tests/real`). `docs/MODEL_COMPATIBILITY.md` lists Qwen2.5-0.5B as a candidate
   small tier, but it is not what the tests use. This plan assumes **gpt2**.
2. **fp16 on the GTX 1650** is a second measurement, not a first run. Confirm that ordering.
3. **Does the Windows machine already have a CUDA-enabled torch?** Nothing in this repository can
   know; the qualification script answers it, and that answer decides whether G-2 is needed at all.
4. **Windows store location.** The default `/tmp/noema-store` is not a Windows path; Stage C must
   set `NOEMA_STORE_DIR` to a real directory. Confirming that is part of A6, not a product change.
5. **Phase 1.7's brief, as supplied in this conversation, is truncated** (it ends mid-sentence at
   "If the"). Stages A–C above are covered; if the missing part adds requirements — a specific
   model, a memory budget, an artefact format — the plan will need one revision pass before Stage A
   is implemented.

---

```
────────────────────────────────────────────
  Plan ready. What would you like to do?

  1  Accept & Build
  2  Reject / Cancel
  3  Modify plan
  4  Accept Phase 1 only  ← (L estimate: Stage A only)
────────────────────────────────────────────
  Enter number (or type the action):
```

*Planning only. No implementation was performed, no weight was downloaded, no dependency installed,
and no product file was modified to produce this document.*
