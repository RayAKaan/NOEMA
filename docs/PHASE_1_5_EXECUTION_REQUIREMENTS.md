# Phase 1.5 — what a host needs to execute this, exactly

This is the hardware and software requirement for running the three LAYA candidates and the hybrid
that Phase 1.5 prepared. It exists so that the execution happens on a machine that can hold the
checkpoint rather than on this one, and so that "we need more RAM" is replaced by a number somebody
can check before starting.

**This machine cannot run it.** 1 982 MB total, ~1 450 MB available, 0 MB swap, 2 cores, no GPU.
Every candidate needs more than that; `services/laya/start.sh` refuses with the arithmetic and
`experiments/laya/measure_service.py --dry-run` returns exit 3 with the shortfall.

---

## 1. The arithmetic, per process

LAYA runs **fp32 on CPU** (`laya/agent.py` sets `dtype=torch.float32` off CUDA), while the Hub files
are bf16 — so resident weights are about **twice the download**. This is the single most
mis-estimated number in planning this phase.

| candidate | params | Hub file (bf16) | resident fp32 | runtime (python+torch+transformers+laya) | **total resident** |
|---|---|---|---|---|---|
| `english` | 421M ModernBERT-large | 842.6 MB | ~1 685 MB | ~260 MB | **~1 945 MB** (`start.sh` preflights 1 960) |
| `typed-decisions` | 421M ModernBERT-large | 842.6 MB | ~1 685 MB | ~260 MB | **~1 945 MB** (1 960) |
| `multilingual` | 322M mmBERT-base | 643.8 MB | ~1 288 MB | ~260 MB | **~1 548 MB** (1 560) |

Measured on this machine for the runtime term: `import laya` alone 268 ms / 39 MB; with
torch + transformers 244 MB (Phase 1.3). The 260 MB preflight figure is that plus slack.

### Plus the generation model, if both are resident on one host

The brief's fifth item is a **concurrent GPT-2 + LAYA** measurement, so both are resident:

| process | resident fp32 | notes |
|---|---|---|
| LAYA `english` | ~1 945 MB | one checkpoint, `LAYA_MAX_LOADED=1` |
| GPT-2 (124M) | ~500 MB weights + ~250 MB runtime | the model NOEMA defaults to (`NOEMA_MODEL_ID=gpt2`) |
| NOEMA backend (uvicorn) | ~200 MB | imports both worlds' client code, not their models |
| **total** | **~2 900 MB** | before any file cache, agent, or editor |

Peak is not the sum of the peaks: torch releases, Python holds freed arena memory, and the kernel
reclaims file cache. Plan on **1.3×** the steady total for the peak during load, so **~3.8 GB**.

## 2. Host requirements

| | minimum | recommended | why |
|---|---|---|---|
| **RAM** | **4 GB free** (not total) | **8 GB** | 3.0 GB steady + load peak ~1.3× on the 4 GB tier; 8 GB leaves room for the OS, a browser and the file cache |
| swap | 2 GB | 4 GB | a cushion, not a plan: swapping an fp32 encoder makes p95 latency meaningless, so a run that swaps should be reported as such, not quoted |
| CPU cores | 2 | 4 | `LAYA_THREADS=1` by default so generation keeps a core; a concurrency measurement needs a third core to be about the service rather than about the host |
| CPU flags | AVX2 | AVX-512 | torch's CPU kernels; without AVX2 an fp32 encoder is 3–10× slower |
| GPU | **not needed** | not needed | the whole phase is CPU-only by constraint; a GPU would change what is being measured |
| disk | 2 GB free | 4 GB free | 0.85 GB per 421M checkpoint (0.65 GB multilingual) + the bundle's other subfolders are *not* downloaded + the repo + result files |
| network | one-time: 846 MB per 421M candidate, 678 MB multilingual (exact bytes in `services/laya/environment.json`) | same | `HF_HUB_OFFLINE=1` after acquisition; nothing else in the phase reaches the network |
| OS / python | Linux, Python ≥ 3.10 | Python 3.13.18 (what was verified) | `laya` requires ≥ 3.10; the pins were exercised on 3.13.18 |
| ROS-free | any | — | nothing here needs a specific distro |

A 4 GB VM **does not** satisfy the concurrent GPT-2 + LAYA row: that row needs ~3.8 GB peak on its
own. Run the LAYA-only measurements on 4 GB, and the co-residency row on 8 GB.

## 3. Software, exactly

```sh
# 1. interpreter, isolated but reusing the system CPU torch if one is present
python3 -m venv --system-site-packages ~/.venv-laya
~/.venv-laya/bin/pip install -r services/laya/requirements.lock    # laya 0.5.6, vegaml 0.20.1,
                                                                   # cryptography 50.0.2,
                                                                   # fastapi 0.165.0, uvicorn 0.54.0
~/.venv-laya/bin/python -c "import laya, torch, transformers; print(laya.__version__)"
# -> 0.5.6 with torch>=2.0, transformers>=4.48; the lock's comment lists what must be present
```

`laya` requires `torch>=2.0.0`, `transformers>=4.48.0`, `safetensors>=0.4.0`,
`huggingface_hub>=0.20.0`, `numpy>=1.20.0`, `vegaml>=0.18.0`, `cryptography>=41`. `vegaml-learn`
(PolyForm Noncommercial) is **not** installed and is **not** needed: the Vega engine ships inside the
Apache-2.0 `laya` package; only `laya.Learner` lives in the noncommercial one, and nothing here uses
it.

## 4. Acquisition, once, with the pin

```sh
HF_HUB_OFFLINE=0 ~/.venv-laya/bin/python - <<'EOF'
from huggingface_hub import snapshot_download
# One repository, three subfolders: the service loads every alias from the bundle.
snapshot_download("convaiinnovations/laya",
                  revision="55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851",
                  allow_patterns=["rl_agent_config.json", "model.safetensors",
                                  "tokenizer/*", "encoder/*",
                                  "typed-decisions/*", "multilingual/*"])
EOF
sha256sum ~/.cache/huggingface/hub/models--convaiinnovations--laya/snapshots/*/model.safetensors
```

Pinning one subfolder at a time is what `laya` itself does (`allow_patterns` per alias), so a host
that only needs `multilingual` can fetch `"multilingual/*"` alone and save 0.85 GB. **Record the
`sha256sum`** in `services/laya/environment.json` → `weight_hashes.sha256`, which is `null` today
because those bytes were never on this machine; a fabricated value there would be worse than a null.

The pin must be the **bundle** commit for all three aliases. The standalone repositories
(`convaiinnovations/laya-typed-decisions`, `convaiinnovations/laya-multilingual`) have their own
reviewed SHAs, and asking the bundle for one of them is a load failure — see
`docs/PHASE_1_5_ADAPTER_AUDIT.md` §2.

## 5. Execution order

Each step either passes or says why, and none of them needs a decision from anyone:

```sh
# 0. this host qualifies? (exit 3 = it does not, with the shortfall printed)
python3 experiments/laya/measure_service.py --config experiments/laya/configs/laya_english.json --dry-run

# 1. everything that does not need weights
python3 experiments/laya/verify_preflight.py                     # READY, 0 failed
python3 -m pytest tests/decision -p no:warnings                  # 305 pass here, more with laya installed
PYTHONPATH=~/.venv-laya/lib/python3.13/site-packages \
  python3 experiments/laya/verify_preflight.py                   # adds the pin checks against upstream

# 2. one candidate at a time
services/laya/start.sh english            # refuses (exit 3) or serves on 127.0.0.1:8731
services/laya/healthcheck.sh              # ready loaded=['english'] revisions={'english': '55cf4c4e…'}
python3 experiments/laya/verify_preflight.py --url http://127.0.0.1:8731

# 3. measurements (startup, memory, latency, determinism, concurrency, GPT-2 beside it)
python3 experiments/laya/measure_service.py --config experiments/laya/configs/laya_english.json \
    --start "services/laya/start.sh english" --with-gpt2 --concurrency 2 4 \
    --out experiments/laya/results

# 4. development numbers on the val split (repeatable, no held-out read)
python3 experiments/laya/evaluation.py --provider deterministic --split val --no-write
python3 experiments/laya/evaluation.py --provider laya \
    --config experiments/laya/configs/laya_english.json --split val --no-write
python3 experiments/laya/evaluation.py --provider hybrid \
    --config experiments/laya/configs/hybrid_english.json --split val --no-write

# 5. the held-out read, once, per provider, with a written result
python3 experiments/laya/evaluation.py --provider laya \
    --config experiments/laya/configs/laya_english.json --split test
```

Repeat 2–5 for `typed-decisions` and `multilingual`, changing only the config and the `start.sh`
argument. Stop the service between candidates (`services/laya/stop.sh`): two fp32 encoders do not fit
in the RAM this document asks for.

**The one-way door:** step 5 reads the held-out split. Do it after a candidate's configuration is
frozen, not as a loop. Each candidate gets one read, and the result file is the evidence.

## 6. Time

| step | estimate | basis |
|---|---|---|
| venv + install | 2–5 min | 5 wheels; torch is not downloaded if the system has it |
| download (blocked on approval) | 846.2 MB per 421M candidate, 678.2 MB multilingual, 2.37 GB all three | repository metadata, verified 2026-11-18 (`environment.json` → `download_sizes`) |
| first load / startup | **to be measured** — this is what `measure_service.py --start` records | nothing here has loaded a checkpoint, so no estimate is offered |
| one decision | **to be measured** | expected tens of ms on 2–4 cores for a 512-token encoder, but that is an expectation, not a result |
| one val pass (47 rows) | seconds after load | dominated by per-decision latency |
| one test pass (86 rows) | seconds after load | same |
| the three candidates + hybrid | under an hour excluding download | with three loads, three test reads, one measurement run each |

## 7. What must not happen on that host either

Unchanged from the standing constraints, restated because a fresh host is where they get lost:

* **no weights on the preparation machine** — this one; the constraint is about the machine, and it
  is not lifted by the existence of this document;
* **no ONNX, no quantisation, no `tilelang` fast path** — a different number, not a cheaper one;
* **no calibration metrics claimed for a deterministic provider** — v3 returns no distribution;
* **no suggestion mode, no automatic routing** — `hybrid` is an evaluation provider in
  `experiments/laya/hybrid.py`, it is not in `PROVIDER_NAMES`, and no environment variable selects it;
* **no re-reading the v0.2.0 test split** — its single read was Phase 1.4's;
* **no tuning on the held-out split of the independent dataset** — it has one read, for v3, and a
  LAYA candidate gets one read of its own, after its configuration is frozen;
* **no LAYA performance claim before a real model ran** — including "it is probably about …".

## 8. Go / no-go

| question | answer |
|---|---|
| can Phase 1.5 execute on a 4 GB machine? | **yes**, one checkpoint at a time, LAYA only (no GPT-2 co-residency) |
| on an 8 GB machine? | **yes**, all of it, including the concurrent GPT-2 row |
| on this machine (2 GB)? | **no**, and that is a measured result rather than a preference |
| is anything else missing? | no: configs, pins, lock, schema, harness, hybrid, measurement scripts and preflight all exist and pass — see `docs/PHASE_1_5_REPORT.md` |
