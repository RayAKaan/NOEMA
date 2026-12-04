# Phase 0.9.2 — GPU experiment proposal (NOT authorised, nothing spent)

Status: **prepared, not run.** The Phase 0.85 ceiling of **$10 remains unspent**. No
instance has been launched, no credits purchased, no account created.

This document exists so the spend can be approved or refused on its merits, with the exact
number stated up front.

---

## 1. What it would establish

The CPU work already establishes that the adapter executes real weights, that tokens are
real, that the compiler's decisions reach execution, that cache records match what the
runtime did, and that interventions reach the computation at the requested alpha.

What it **cannot** establish on a 2 vCPU / 2 GB host:

| question | why CPU cannot answer it | what the GPU run would answer |
|---|---|---|
| Does the reuse path pay off? | GPT-2 on CPU: full prefill ≈ 178 ms, so a cached continuation saves ~100 ms — inside the noise of a shared vCPU. | Reuse vs recompute latency at a scale where the difference is measurable, on a fixed GPU. |
| Does it hold for a model anyone would actually use? | Qwen2.5-0.5B is OOM-killed on this host during load (recorded in `phase092_Qwen.../FAILED.md`). | A ≥1 B model in fp16, which fits in 16 GB VRAM. |
| Do `attn_out` / `mlp_out` interventions behave? | Verified bindings on GPT-2 only; `architecture_verified: false` for anything else. | Binding verification and intervention receipt on a second architecture, on hardware where a forward pass is not the bottleneck. |
| Does the alpha envelope hold at the edges for a large model? | Measured on GPT-2 only, one prompt. | Same probe at α = ±envelope on a model whose activation scale differs by an order of magnitude. |

It would **not** establish anything about output quality. The sample stays small, the
metric stays mechanical, and no artefact would say an intervention improved anything.

## 2. Exact hardware, provider and duration

| item | choice | note |
|---|---|---|
| Provider | RunPod (community cloud) — or Lambda if unavailable | Both bill per second; RunPod is the cheaper of the two for a single short session |
| GPU | **1× RTX 4090 (24 GB)** | Cheapest card that holds a 1–1.5 B model in fp16 with room for KV cache and hook captures |
| Container disk | 20 GB | weights + HF cache |
| Region | EU/any with community availability | |
| Expected wall time | **45–75 min** | see budget below |
| Billing basis | per-second, no committed volume | |

**Why not an H100/A100:** a 0.5–1.5 B model on one forward pass per token needs memory
bandwidth, not tensor cores. A 4090 is ~1 TB/s and roughly a quarter of the hourly price.

## 3. Cost estimate, with the arithmetic shown

Current RunPod community pricing for RTX 4090 is about **$0.34–0.69/hr** depending on
availability and host; the figure below uses **$0.69/hr**, the top of that band, so the
estimate errs high.

| line item | assumption | cost |
|---|---|---|
| GPU pod | 75 min at $0.69/hr | **$0.86** |
| Container disk | 20 GB at ~$0.10/GB/month, 75 min | $0.01 |
| Network (weights download, ~3 GB) | no egress charge on RunPod for this volume | $0.00 |
| **Estimated total** | | **≈ $0.90** |
| **Worst case** (4 h of retries, pricing at the top of the band) | 240 min | **≈ $2.76** |
| **Hard stop** | pod terminated by the harness at 90 min | **≈ $1.04** |

Against the $10 ceiling this is **9–28 %** of the authorised amount, leaving the rest of the
Phase 0.85 budget intact. **Proposed spend: $0.90 expected, $1.04 hard-stopped, from the
existing $10 ceiling. No new money.**

## 4. What would run, in order

1. `python3 -m experiments.run_phase092 --model Qwen/Qwen2.5-1.5B-Instruct --dtype float16 --device cuda`
   — the same A–F harness that just produced the GPT-2 artefacts, unchanged. It writes the
   same artefact schema, so the two runs are directly comparable field by field.
2. A repeat of stage C with `max_new_tokens` raised so prefill and decode are separable in
   time, recording reuse-vs-recompute latency at a scale where the difference is real.
3. `pytest -m real` on the GPU (the isolation and intervention tests are already written and
   currently skip when weights are absent).
4. Download the artefact directory before the pod is destroyed. **Nothing is committed from
   the GPU host**; the artefacts come back as files and are reviewed before they inform any
   claim.

## 5. Guardrails that would be enforced in the harness

- `--hard-stop-minutes 90` — the run terminates itself and prints the artefacts directory.
- A pre-flight check that fails the run if `torch.cuda.is_available()` is false, rather than
  silently falling back to CPU and billing for idle time.
- Every artefact records `device`, `torch.version.cuda`, the GPU name and the fp16 weight
  digests, so a GPU artefact can never be confused with the CPU one.
- `simulated` stays `false`; nothing in this run changes the wire contract.

## 6. What would make me not ask for this

The CPU conclusions are already sufficient for the phase's definition of done
("verified real-runtime integration path, reproducible experiment infrastructure, clear
separation between simulated and real execution, and a GPU experiment ready to run once
authorised"). The GPU run adds *scale and a second architecture*, not *correctness*. If the
budget is better spent later, this proposal keeps indefinitely — the harness does not
change.

---

**Decision requested:** approve up to **$1.04** (expected $0.90) from the existing $10
Phase 0.85 ceiling, or decline and keep the ceiling unspent. Nothing in this repository
changes either way.
