# Execution runbook — qualified host to evidence artefacts (Phase 1.7, task A5)

**Preconditions, in order.** Do not skip a step because the previous one looked fine:

1. `HOST_QUALIFICATION.md` was run and produced `host_report.json` with verdict **PASS** or
   **CONDITIONAL**. A `FAIL` stops here.
2. This file's §1 (the weight question) has been answered **explicitly, in writing** by the person
   who owns the machine.
3. §2 (dependencies) is resolved, or the run is explicitly CPU-only with no torch present — in which
   case nothing below can run, because the adapter needs torch to exist at all.

Every command in this file is one of the tasks in
`docs/planning/plans/super-plan-mode-1794994200.md` Stage C. Nothing here is run by CI, and none of it
is run by the phase that wrote it.

---

## 0. What "the evidence run" means

Not "the model works". The artefacts prove, mechanically:

* a real KV cache was captured, persisted, reloaded into a **new** process object, and restored;
* a continuation ran on the parent's **exact token ids**, not on re-tokenised text;
* reuse was preceded by a real reuse decision, and the output matched a full recompute;
* interventions reached the layer and stream they named, with the α that was asked for;
* a fork left its parent byte-identical.

Output quality is **not** in scope and no artefact in this repository claims it
(`experiments/real_runtime_harness.py`, rule 2).

## 1. The weight question (approval gate G-1)

`HFHooksAdapter.load()` calls `from_pretrained(..., local_files_only=True)`. **The product cannot
download anything** — this is structural, not policy. So the question is only ever:

> Are GPT-2's weights already in this machine's Hugging Face cache?

Check first — `host_report.json` already answers it:

```powershell
py -3 -c "import json;r=json.load(open('host_report.json'));print(r['hf_cache'])"
```

If `present: true`, skip to §2. If `present: false`:

| Property | Value |
|---|---|
| Model | `gpt2` — GPT-2 small, 124M parameters |
| Licence | **MIT** (OpenAI's release; ungated, no account required) |
| Revision | `main` at time of download — **record the resolved commit SHA** in the report |
| Download size | **≈ 548 MB** of safetensors weights + ≈ 2 MB config/tokenizer (`--exclude` the duplicate `pytorch_model.bin`) |
| Disk after | ≈ 550 MB in the HF cache |
| Resident when loaded | ≈ 500 MB fp32 weights + ≈ 250 MB runtime (CPU), or ≈ 500 MB VRAM + a CUDA context of a few hundred MB (GPU) |
| Network | `huggingface.co` only |

The command, **if and only if it is approved**:

```powershell
# approval gate G-1 — do not run until the user says yes, in those words
py -3 -m pip install --user "huggingface_hub[cli]"   # only if `hf` is not already available
hf download gpt2 --include "*.json" "*.txt" "*.safetensors" --exclude "pytorch_model.bin"
```

Afterwards, re-run the qualification probe and keep the new `host_report.json`: it now proves which
bytes landed, at which path, with a timestamp. `python -m experiments.real_model.verify_windows_host
--json host_report.after-download.json`.

**If refused:** Stage C does not run. The phase still delivers qualification, tooling and the
documented gap — which is a result, not a failure.

## 2. Dependencies (approval gate G-2)

`adapters/hf_hooks.py` imports `torch` and `transformers` at call time (`_torch()` /
`_transformers()`), so their *absence* is a clean skip, never an import error.

```powershell
py -3 -c "import torch, transformers; print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), transformers.__version__)"
```

| Situation | Action |
|---|---|
| Both present, `cuda_available` is `True` | nothing to install; note the versions |
| Both present, CUDA `False` | run on CPU (`NOEMA_DEVICE=cpu`); record the driver/CUDA build mismatch |
| Missing | **gate G-2**: create a *new* virtual environment; never modify an existing working one |

```powershell
# approval gate G-2 — a new venv, isolated from whatever is already there
py -3 -m venv .venv-real
.\.venv-real\Scripts\python -m pip install --upgrade pip
.\.venv-real\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu121
.\.venv-real\Scripts\python -m pip install "transformers>=5,<6" pytest
```

Choose the CUDA wheel from the **compute capability measured in `host_report.json`** (a GTX 1650 is
`7.5`, which every current CUDA wheel supports), not from a guess. If the driver is older than the
wheel expects, take the older wheel — do **not** update the driver in this phase (gate G-3).

## 3. The environment the run needs (from the portability audit)

Three findings from `PORTABILITY_FINDINGS.md` change what the commands must set:

```powershell
$env:NOEMA_STORE_DIR       = "C:\noema-run\store"     # F3: /tmp/noema-store is not a Windows path
$env:NOEMA_CHECKPOINTS      = "on"                     # default; the checkpoint tests need it
$env:NOEMA_ADAPTER          = "hf"
$env:NOEMA_MODEL_ID         = "gpt2"
$env:NOEMA_DEVICE           = "cuda"                   # or "cpu" if §2 said CUDA is unavailable
$env:NOEMA_DTYPE            = "float32"                # first run: fp16 is a second measurement
$env:HF_HUB_OFFLINE         = "1"                      # prove nothing is fetched mid-run
$env:TRANSFORMERS_OFFLINE   = "1"
```

`C:\noema-run\store` must be **local and not synced** (no OneDrive, no network share): F1 (Win32
sharing violations) and F4 (sync clients holding handles) both come from there.

## 4. Run the real-model suite

```powershell
cd <path>\to\noema
py -3 -m pytest tests/real -o addopts="" -p no:cacheprovider -q -rfEs
```

Expected shape: every module in `tests/real/` runs (none may be skipped — a skip here means the
weights or torch are not visible to *that* interpreter, which is a setup finding).

Record: the passed/failed count, and every failure verbatim.

### Triage table

| Symptom | Likely cause | What to do |
|---|---|---|
| `pytest.skip: gpt2 not available locally` | weights not in *this* interpreter's cache (different user/HF_HOME) | re-check §1 with the same interpreter |
| `PermissionError: [WinError 32]` | F1 — `os.replace` over an open file | record it; continue with other files; do not loop |
| `TypeError: from_pretrained() got an unexpected keyword 'dtype'` | transformers too old for the adapter's call | install a `transformers>=5` build; record the version |
| `RuntimeError: ... not compiled with CUDA` | CPU-only wheel | run §4 again with `NOEMA_DEVICE=cpu` and record both results |
| `torch.OutOfMemoryError` | VRAM exhausted | **stop.** Do not retry in a loop. Re-run on CPU, or record the limit |
| hook never received an α | adapter defect | record with the test name; **out of scope to fix** (gate G-4) |
| output differs from a clean recompute | cache/continuation defect | record; this is the invariant the phase exists to test |

Every one of those, except the first two, is a *product* finding. Phase 1.7 records it. Fixing it
needs a scope approval under `NOEMA_PLANNING_RULES.md` §6.

## 5. Produce the evidence artefacts

Reuse the harness that already exists — do not write a second one. The runner is
`experiments/run_phase092.py`; `experiments/real_runtime_harness.py` is its library (it has no CLI of
its own, which is why the module docstring's `-m experiments.real_runtime` line is stale):

```powershell
py -3 -m experiments.run_phase092 --model gpt2 --device cuda --dtype float32 `
    --max-new-tokens 12 --out experiments\results
```

`--stages ABCDEF` is the default; `--stages A` is the cheap smoke test that proves the model loads
and generates before committing to the full set. `--revision main` is the default and should be
replaced with the SHA recorded in §1.

It writes `experiments/results/phase092_<model>_<timestamp>/` containing `manifest.json`,
`A_generation.json`, `B_identity.json`, `C_branching.json`, `D_interventions.json`,
`E_checkpoints.json`, `F_comparison.json` and a generated `README.md`.

The harness has one rule worth restating because it is the whole value of this phase: **no fabricated
execution.** If a stage cannot run, its artefact records the exception and `ok: false`. An artefact
is never edited afterwards.

## 6. What to hand back

1. `host_report.json` (before and, if §1 ran, after download).
2. The pytest output, verbatim, including skips.
3. `experiments/results/phase092_gpt2_<timestamp>/` — unedited.
4. The resolved `gpt2` commit SHA, the torch/transformers/CUDA versions, and the driver version.
5. Anything from the triage table that happened.

Those five things are the phase report's §"measured" material. Everything else is a claim.
