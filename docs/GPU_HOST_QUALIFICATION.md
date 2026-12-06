# GPU host qualification and Qwen2.5 bring-up (2026-12-06)

This records what was measured on the host, what was installed, and what the real-model
adapter actually did. It is an evidence document: every number below came from a command in
this session, and the JSON records are kept under `experiments/real_model/results/`.

## 1. Verdict

| Stage | Verdict | Available RAM | Commit headroom |
|---|---|---|---|
| Before cleanup | FAIL | 0.56 GiB, then 0.23 GiB | 1.0 GiB, then 0.42 GiB |
| After cleanup | CONDITIONAL, restricted band (4-6 GiB) | 5.41 GiB | 12.33 GiB |
| Before model load | CONDITIONAL, restricted band (4-6 GiB) | 5.27 GiB | 11.32 GiB |

CONDITIONAL is the repository's sanctioned "one model at a time, with the numbers recorded"
band. The real-model run proceeded on that basis. The host was never described as PASS.

## 2. Host

| Field | Value |
|---|---|
| OS | Windows 11 (release 11, 10.0.26200); edition string reports "Windows 10 Pro 25H2 (build 26200)" |
| CPU | AMD64, 8 logical processors |
| RAM | 15.93 GiB total |
| Page file | `G:\pagefile.sys`, 26,624 MB allocated, system-managed; 41.93 GiB total commit limit |
| GPU | NVIDIA GeForce GTX 1650, 4,096 MiB, 3,100 MiB free at final probe |
| Driver | 591.86 |
| Compute capability | 7.5 (Turing, sm_75) |
| Disk | `H:` 125.8 GiB free (135.1 GB decimal) at the final probe |

The first qualification run failed because the machine had 0 MB available and ~40 GB
committed with only ~18 GB attributable to visible processes. Closing duplicate MCP servers,
trimming idle working sets, stopping the NOEMA launcher, and closing named applications
recovered the headroom above 4 GiB. No reboot was required, and no process outside the ones
named in the session was terminated.

## 3. Environment installed

Created as a separate virtual environment so the working `.venv` was not modified:

| Package | Version |
|---|---|
| Python | 3.12.10 |
| pip | 26.3 |
| torch | 2.14.1+cu126 |
| transformers | 5.26.0 |
| accelerate | 1.16.0 |
| bitsandbytes | 0.50.2 |
| huggingface_hub | 2.6.0 |
| safetensors | 0.8.0 |
| numpy | 2.5.5 |
| tokenizers | 0.23.3 |
| pytest | 9.0.3 |

`python -m bitsandbytes` reported `SUCCESS!` with CUDA 12.6 and highest compute capability
(7, 5). `torch.cuda.is_available()` is true, bf16 is reported supported, and the GPU showed
3,295 MiB free before any model allocation.

`use_kernels=False` is required. transformers 5.26 otherwise tries to fetch a
`kernels-community/rotary` kernel even with `HF_HUB_OFFLINE=1`; the load fails with
"Version 2 ... is not available in the local cache". The adapter and the smoke test both pass
this flag.

## 4. Model

| Field | Value |
|---|---|
| Model | `Qwen/Qwen2.5-1.5B` (base) |
| Resolved revision | `8faed761d45a263340a0528343f099c05c9a4323` |
| Weights | `model.safetensors`, 2,944.4 MB |
| Cache | `H:\noema-model-cache` (`HF_HOME`) |
| Layers | 28 |
| Hidden size | 1,536 |
| Attention heads / KV heads | 12 / 2 (GQA) |
| Context window | 131,072 |
| Quantisation | NF4 4-bit, double quantisation, fp16 compute |

The model was downloaded with `local_files_only` semantics afterwards: every load in this
document ran with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` and succeeded, so nothing
was fetched at load time.

## 5. Measured execution

### Raw transformers smoke test

`experiments/real_model/smoke_qwen25.py`, JSON in
`experiments/real_model/results/smoke_qwen25_20261206T165102Z.json`:

| Metric | Value |
|---|---|
| Load (cold) | 75.193 s |
| First 16-token decode (cold) | 45.716 s (0.35 tok/s) |
| Parameter dtype reported | float16 |
| VRAM after load | 1,100 MB allocated, 2,140.8 MB free |
| Output | coherent (" the lazy dog. ...") |

The first decode includes CUDA module/kernel setup. A warm-repeat diagnostic measured:

| Metric | Value |
|---|---|
| Load (warm disk cache) | 46.83 s |
| First 1-token call | 7.83 s |
| 4 tokens | 0.66 s (6.03 tok/s) |
| 8 tokens | 0.70 s (11.51 tok/s) |
| 8 tokens, sampled | 0.67 s (11.87 tok/s) |
| GPU during decode | 2,055 MHz, 58-62% utilisation, ~30 W |

Steady-state throughput on this card is therefore **~11.5-12 tok/s**, not 0.35 tok/s. The
cold number is a real cost and is reported rather than hidden.

### NOEMA adapter path

`experiments/real_model/results/adapter_qwen25_20261206T170313Z.json`:

| Metric | Value |
|---|---|
| `family` | `qwen2` |
| `quantization` | `nf4_4bit_double` |
| `architecture_verified` | true |
| Supported streams | `attn_out`, `logits`, `mlp_out`, `resid_post`, `resid_pre` |
| `attn_scores` | unsupported (SDPA cannot return weights) |
| Zero-intervention output equals raw `model.generate` | true |
| Alpha = 0 output equals baseline | true |
| `resid_pre` steer at alpha = 2 changes output | true, first divergence at generated token 1 |
| Cache position after 6 prompt + 8 generated tokens | 14 |
| VRAM allocated / reserved | 1,108.5 / 1,148.0 MB |
| Baseline 8-token decode (cold) | 3.309 s |
| Warm steer decode | 0.96 s; alpha-zero decode 0.94 s |

The adapter is therefore not merely loading Qwen2.5: its intervention hook reaches the
documented stream, a zero alpha is inert, and a non-zero alpha changes the continuation.

### Structural second-architecture tests

`tests/architecture/test_second_architecture.py` was run under `.venv-gpu` after caching the
GPT-2 tokenizer files only (no GPT-2 weights): **22 passed** in 12.85 s. This covers the
in-process GPT-2 and Qwen2 layouts, grouped-query attention, tuple attention outputs, and
the cache/checkpoint contract on both architectures.

## 6. What was not done

- No CPU fallback was used to claim GPU success. The GPU path is the only path measured here.
- No model was loaded before the host reached the CONDITIONAL band.
- No weights were downloaded to `C:`; `HF_HOME` and `PIP_CACHE_DIR` point at `H:`.
- No `trust_remote_code=True` was used; Qwen2.5 is native to transformers.
- `attn_scores` is not advertised on Qwen2 under SDPA, and no attempt was made to fake it.
- The 0.5B control model was not downloaded in this session.

## 7. Reproduction

```powershell
# environment
$env:PIP_CACHE_DIR = "H:\pip-cache"
$env:HF_HOME = "H:\noema-model-cache"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:NOEMA_MODEL_ID = "Qwen/Qwen2.5-1.5B"
$env:NOEMA_MODEL_REVISION = "8faed761d45a263340a0528343f099c05c9a4323"

# qualification (read-only)
.\.venv-gpu\Scripts\python.exe experiments\real_model\verify_windows_host.py `
  --model "Qwen/Qwen2.5-1.5B" --json experiments\real_model\results\host_report.json

# raw model
.\.venv-gpu\Scripts\python.exe experiments\real_model\smoke_qwen25.py

# structural Qwen/GPT-2 wiring
.\.venv-gpu\Scripts\python.exe -m pytest tests\architecture\test_second_architecture.py `
  -q -o addopts="" -p no:cacheprovider
```

To launch the API against Qwen2.5 on this host:

```powershell
$env:NOEMA_ADAPTER = "hf"
$env:NOEMA_MODEL_ID = "Qwen/Qwen2.5-1.5B"
$env:NOEMA_MODEL_REVISION = "8faed761d45a263340a0528343f099c05c9a4323"
$env:NOEMA_DEVICE = "cuda:0"
$env:NOEMA_DTYPE = "float16"
$env:NOEMA_LOAD_IN_4BIT = "1"
```

## 8. Artefacts

- `experiments/real_model/results/host_report.before.json` - FAIL, 0.56 GiB
- `experiments/real_model/results/host_report.retry.json` - FAIL, 0.23 GiB
- `experiments/real_model/results/host_report.after_cleanup.json` - CONDITIONAL, 4.55 GiB
- `experiments/real_model/results/host_report.after_task_cleanup.json` - CONDITIONAL, 5.41 GiB
- `experiments/real_model/results/host_report.pre_load.json` - CONDITIONAL, 5.27 GiB
- `experiments/real_model/results/smoke_qwen25_20261206T165102Z.json`
- `experiments/real_model/results/adapter_qwen25_20261206T170313Z.json`
