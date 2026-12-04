# Phase 1.3 — Upstream audit and local feasibility (P0/P1)

**Status:** audit complete. **Feasibility on this host: negative, and measured rather than assumed.**
Nothing was downloaded and nothing was installed into NOEMA's environment: a LAYA service was
never started here, because the arithmetic in §4 says it would be killed by the kernel, and the
brief forbids retrying that.

This document is the "short model-comparison report before selecting the implementation
candidate" that §2.3 asks for. It also states plainly which candidate *cannot* be evaluated on
this machine, so that no later number in this phase can be mistaken for evidence about it.

---

## 1. What was inspected, and what version

| item | value |
|---|---|
| repository | `github.com/NandhaKishorM/laya` |
| latest stable release | **v0.5.6**, tag commit `309f865eb2373ffaf1b9e375f30496841492d7b0`, published 2026-11-27 |
| PyPI package | `laya==0.5.6` (wheel 0.5 MB, sdist 1.5 MB; published 2026-11-27T14:15:09Z) |
| Python requirement | `>=3.10` (this host: 3.13.18) |
| licence | **Apache-2.0**, package *and* published weights |
| separate noncommercial package | `vegaml-learn` 0.20.1 — PolyForm Noncommercial 1.0.0. **Not installed, not imported, not a dependency.** |
| API surface inspected | the *installed* 0.5.6 source (`laya/agent.py`, `laya/vega.py`, `laya/serve.py`, `laya/revisions.py`, `laya/router.py`), not an older README |

### Dependency chain of the pinned release

`laya==0.5.6` requires `torch>=2.0.0`, `transformers>=4.48.0`, `safetensors>=0.4.0`,
`huggingface_hub>=0.20.0`, `numpy>=1.20.0`, **`vegaml>=0.18.0`**, `cryptography>=41`, and
`fastapi`/`uvicorn` only under the `[serve]` extra. `vegaml==0.20.1` in turn requires
`torch>=2.4`, `transformers>=5.17`.

Two consequences worth recording:

* **`vegaml` is a hard dependency, not an extra.** The Vega engine ships *inside* the Apache-2.0
  `laya` package. The separately licensed package is `vegaml-learn` (continuous learning:
  `Learner`, `Escalator`, `vllm_teacher`), which this phase does not install and does not need.
  So using `laya.Agent()` — the new engine — is licence-clean; using `laya.Learner` is not.
* The pins are satisfied by this host's existing CPU toolchain (`torch 2.15.0+cpu`,
  `transformers 5.24.1`), so a **separate venv with `--system-site-packages` gives full package
  isolation with no second 2 GB torch download**. That is what was done:
  `/home/user/.venv-laya`, containing exactly `laya 0.5.6`, `vegaml 0.20.1`, `cryptography 50.0.2`.

## 2. The four candidates

| # | candidate | what it actually is | checkpoint | params | weights file | context |
|---|---|---|---|---|---|---|
| A | new Vega-backed engine | `laya.Agent()` / `vegaml=True`: a **frozen decoder reader** (default `0.8B`) plus a decision engine | `nandakishorm/vega-U` and larger readers | ≥0.8B reader | not inspected further | 73k tokens claimed |
| B | classic English | `laya.Agent("convaiinnovations/laya")` / `vegaml=False` — ModernBERT-large encoder with decision heads | `convaiinnovations/laya`, reviewed SHA `55cf4c4e…3851` | 421M | `model.safetensors` **842.6 MB** (bf16 on the Hub) | 512 |
| C | typed-decisions | same architecture fine-tuned on four typed-decision workflows | `convaiinnovations/laya-typed-decisions`, reviewed SHA `1a793eb5…34e3` | 421M | **842.6 MB** | 1024 |
| D | multilingual | mmBERT-base encoder, 100+ languages | `convaiinnovations/laya-multilingual`, reviewed SHA `e4e9ddf2…63a67` | 322M | **643.8 MB** | 1024 (8k with `max_len`) |

Sizes are from the Hub API (`?blobs=true`), not from documentation. The combined repo
`convaiinnovations/laya` is 2.37 GB in total because it bundles all three checkpoints in
subfolders; **only the requested one is downloaded** by the loader.

The reviewed SHAs come from `laya/revisions.py::PINNED_REVISIONS` in 0.5.6 — upstream's own
opt-in pins — and are *older* than the Hub HEADs at audit time
(`246177e5`, `d5018892`, `814e3248`). Pinning to the reviewed SHA is the correct choice for
reproducibility, and it is what `services/laya/configuration.example.json` does.

## 3. Which candidate would suit NOEMA (on merit, before hardware)

* **A (Vega, 0.8B reader)** is the richest: `abstain`, `unbound`, `prediction_set`, `route` — the
  four signals the brief's §10 asks to inspect. It is also a decoder reader of ≥0.8B parameters,
  i.e. ≥3.2 GB resident at fp32, plus the engine. It is not evaluable on this host under any
  configuration, and its latency at 0.8B on 2 CPU cores would be an order of magnitude beyond the
  2 s decision deadline the interface would need.
* **B (classic English, 421M)** is the intended first target for `choice` questions: single
  forward pass, 512-token context, English-only, no conformal machinery. Upstream's own benchmark
  shows the base encoder at **0.362** accuracy on typed-decision workflows versus **0.766** for the
  fine-tuned C — which is precisely why this phase builds NOEMA's own dataset instead of trusting
  that number either way.
* **C (typed-decisions)** is fine-tuned on *other* workflows (invoice processing, security
  incidents, agent traces). Its advantage may not transfer to NOEMA's interaction intents, and its
  vendor context (1024) is irrelevant at our request lengths. Second choice after B, to be
  measured rather than assumed.
* **D (multilingual, 322M)** is the lightest and is the only candidate with any chance of fitting
  here (§4). NOEMA's interaction intents are English, so D's advantage is not obviously relevant —
  but if *any* candidate is to be evaluated on this machine it is D.

**Selected candidate for the first evaluation: B (`convaiinnovations/laya`, classic English), with
D as the fallback if memory forces a smaller checkpoint.** A is deferred until a host with ≥ 8 GB
can run it; it is the only candidate with the abstention/conformal signals, so it is deferred, not
rejected.

## 4. Feasibility on this host — the arithmetic, measured

Environment (before loading anything):

| fact | measured |
|---|---|
| CPU cores | **2** |
| RAM total / available | **1982 MB / 1485 MB**, **no swap** |
| GPU | none |
| RSS after `import laya` | **35 MB** |
| RSS after `import laya, torch, transformers` | **244 MB** |
| bf16 CPU fast path (`torch.cpu._is_avx512_bf16_supported()`) | **False** |

The critical fact is the dtype. The Hub stores the encoders in bf16 (842.6 MB for 421M
parameters), but on CPU the pinned release runs **fp32**: `laya/agent.py` sets
`self.dtype = torch.float32` off CUDA, with bf16 autocast only as an explicit opt-in
(`LAYA_CPU_AMP=bf16`) that does not shrink the resident weights. So:

| candidate | resident weights (fp32) | + stack | need | available | fits |
|---|---|---|---|---|---|
| A, 0.8B reader | ~3200 MB | 244 MB | ~3450 MB | 1485 MB | **no** |
| B, 421M | 1684 MB | 244 MB | ~1930 MB | 1485 MB | **no** |
| C, 421M | 1684 MB | 244 MB | ~1930 MB | 1485 MB | **no** |
| D, 322M | 1288 MB | 244 MB | ~1530 MB | 1485 MB | **no** (by ~45 MB, before activations) |

And that is *before* NOEMA's generation model is running. GPT-2 in `uvicorn` costs ~700 MB RSS in
a second process; with LAYA resident the two together exceed the machine's total RAM by a wide
margin and there is no swap to absorb it.

This is encoded, not just written down: `services/laya/start.sh` computes the same arithmetic from
`/proc/meminfo` and **refuses to start**, printing the numbers and three options. Its output on
this host:

```
start: english needs ~1960 MB resident; 1499 MB available
start: refusing to start.
  ...
  Nothing is downloaded and nothing is started.
```

**Consequences (the brief's rule: do not retry OOM, do not download to make a test pass):**

1. No LAYA checkpoint was downloaded. Weight SHA-256s are therefore recorded as `null` in
   `services/laya/environment.json` with the command to fill them in later — a hash of bytes
   nobody fetched would be fabrication.
2. P1 ("isolated local feasibility experiment") is complete **as a measurement and a verdict**,
   not as a model run. What is missing is only the smoke test on weights.
3. P4's client side (adapter, timeouts, readiness, revision pin, offline enforcement) is
   implemented and verified against a stub that speaks the pinned release's wire contract; the
   server side cannot be run here.
4. **P5 (shadow) and P6 (task-specific validation) are therefore limited to the deterministic
   provider.** Suggestion mode (P7) must not be enabled on the strength of numbers this phase
   could not produce, and the brief's §18 says as much: if the target cannot be met, stay in
   shadow mode or reject the integration.

## 5. What would unblock it

Exact requirements, so that a decision to proceed is a decision about facts:

| need | amount |
|---|---|
| free RAM for candidate D | ≥ 1.6 GB **in addition** to NOEMA's generation model (≈ 2.4 GB total) |
| free RAM for candidate B/C | ≥ 2.0 GB additional (≈ 2.8 GB total) |
| free RAM for candidate A | ≥ 3.6 GB additional (≈ 4.5 GB total) |
| disk | 0.65 GB (D) / 0.85 GB (B or C) per checkpoint, plus the existing 526 MB HF cache |
| network | one-time download from the Hub, unauthenticated, then `HF_HUB_OFFLINE=1` |
| acquisition command | `HF_HUB_OFFLINE=0 .venv-laya/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('convaiinnovations/laya', revision='55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851')"` |
| then | record `sha256sum` of `model.safetensors` in `environment.json`, start with `services/laya/start.sh english`, verify with `healthcheck.sh`, evaluate with `experiments/laya/evaluation.py --provider laya --config …` |

The decision required from the user was **not** to spend money (no cloud, no GPU) but whether to
acquire ~0.65 GB of weights that cannot be loaded on this host.

**Decision taken (2026-11-28): do not acquire them.** No checkpoint is downloaded, no further load
is attempted, and LAYA is recorded as *implemented, pinned and explicitly unevaluated*. Nothing in
`services/laya/` changes as a result — `start.sh` already refuses with the arithmetic above rather
than half-starting — but the report must not imply a measurement that does not exist.

**Explicitly deferred, not rejected:** a quantised / ONNX path. It is a separate research task with
its own feasibility and calibration work; shipping an 8-bit encoder whose abstention threshold was
never measured would violate the same rule that keeps suggestion mode off.

## 6. Upstream limitations taken as warnings, not as facts

Recorded because §2.2 asks for them, and because each one shaped a test or a policy default:

* **Uncalibrated probabilities are over-confident.** Hence
  `PolicyConfig(min_confidence=…)` raises unless `calibrated=True`, and the gate prefers
  `route`/`abstain` over any numeric confidence.
* **Base vs fine-tuned differ enormously** (0.362 vs 0.766 on typed-decisions). Hence a NOEMA
  dataset rather than an upstream benchmark as the yardstick.
* **`noul` and `score` are wording-sensitive.** This phase uses `choice` only.
* **`unbound` fired on 71 % of normal rows in upstream's own measurement**, so it cannot be used
  as a router on its own; the adapter reports it and the gate treats it as a refusal.
* **`choice` has a token budget ceiling** for high-cardinality questions; the taxonomy is 11
  labels, far below it, and the adapter refuses more options than the taxonomy defines.
* **Classic checkpoints truncate a long state** and report it in `usage`; the adapter carries
  `truncated` through and the gate refuses a decision made on a truncated state rather than
  acting on half an input.
