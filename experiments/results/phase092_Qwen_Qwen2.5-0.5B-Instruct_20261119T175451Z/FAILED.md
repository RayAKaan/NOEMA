# Phase 0.9.2 — Qwen2.5-0.5B-Instruct attempt: killed during load

**Outcome: no experiment ran.** Recorded rather than retried, per the phase protocol.

| field | value |
|---|---|
| Model | `Qwen/Qwen2.5-0.5B-Instruct` @ `main`, float32, cpu |
| Host | 2 vCPU, 1982 MB RAM, no GPU |
| Attempts | 4 |
| Exit code | `137` (SIGKILL — out-of-memory killer) |
| Stage reached | weight loading (`Loading weights: 0%|...| 0/290`) |
| Artefacts produced | none beyond `manifest.json` with `status: "loading"` |

## What happened

`HFHooksAdapter.load()` fetches the model in float32. Qwen2.5-0.5B is ~0.5 B parameters,
so float32 weights alone are ~2 GB before the tokenizer, the activations, the KV cache or
the Python/torch runtime, on a host with 1982 MB total.

The first three attempts produced an **empty artefact directory**: SIGKILL cannot be
caught, so no `except` block ran and nothing was written. That is a harness defect, not a
model defect, and it is why `run_phase092.py` now writes `manifest.json` *before* loading
the weights and rewrites it after every stage. The fourth attempt left:

    status: "loading", stages: {}, failures: []

which is the honest record: the process died before the first stage.

## Why this is not retried

The failure is deterministic and the remedy is known (more RAM, or a smaller dtype). Retrying
until something succeeds would produce an artefact set that hides a real limitation of the
host. The limitation belongs in the report.

## What would make it runnable without paid GPU

- `--dtype bfloat16` roughly halves the weight footprint; not attempted here because the
  Phase 0.85 adapter explicitly refuses cross-dtype cache restore, so a bf16 run would need
  its own cache-correctness evidence before the branching stage could be trusted.
- Or a host with ≥4 GB RAM.

GPT-2 (124 M, 548 MB float32) runs the full A–F suite on this host in ~11 s and is the
model the phase's conclusions rest on.
