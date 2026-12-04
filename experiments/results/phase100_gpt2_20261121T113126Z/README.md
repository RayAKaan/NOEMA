# Phase 1.0 real-runtime experiment

Generated 2026-11-21T11:31:28.751605+00:00 by `experiments/run_phase100.py`.
Every number below is read from the JSON artefacts beside this file.

## Runtime

- Model: `gpt2` @ `main` (float32, cpu)
- Adapter: `HFHooksAdapter`, simulated = `False`
- Weights: snapshot `607a30d783dfa663caf39e06633721c8d4cfcd7e`, `model.safetensors` sha256:248dfc391186… (548 MB), `tokenizer.json` sha256:8414cab924d8… (1 MB), `vocab.json` sha256:196139668be6… (1 MB)
- Tokenizer hash: `sha256:5e4da8ba30f9c37729f48968ba183638`
- Hardware: 2 vCPU, 1982 MB RAM, GPU available = False
- Software: python 3.13.18, torch 2.15.0+cpu, transformers 5.23.0
- Git: `02015ff93a23` on `phase-0.85-real-model` (dirty)
- Compute policy: CPU only, no cloud, no paid infrastructure, weights from the local cache.

## Stage results

| stage | what it is evidence for | ok | seconds |
|---|---|---|---|
| A | generation runs on real weights | True | 0.81 |
| B | an intervention reaches the hook at the requested alpha | True | 0.0 |
| C | the compiler's cache decision matches what the runtime did | True | 1.3 |
| D | guards and refusals behave | True | 3.3 |
| E | a checkpoint persists, survives a store round-trip, restores and continues | True | 1.96 |
| F | two realities compare honestly | True | 1.23 |
| G | coverage is priced accurately and reused prefixes are exact | True | 3.59 |
| H | a second architecture satisfies the adapter contract (structural only) | True | 0.27 |

## What this establishes

The adapter executes real weights; the compiler's decisions reach execution; cache
coverage is priced in positions and matches what the runtime did; a checkpoint
written by one engine object is restored by another over the same directory and
continues to output identical to a clean recomputation; refusals are typed.

## What it does not establish

- Nothing about output quality. One prompt per condition, greedy decoding, and no
  quality metric anywhere in these artefacts.
- Nothing about behaviour on trained Qwen2 weights. Stage H constructs the
  architecture with random weights: the contract holds, the text is meaningless.

