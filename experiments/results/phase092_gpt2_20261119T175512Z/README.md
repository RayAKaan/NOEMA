# Phase 0.9.2 real-runtime experiment

Generated 2026-11-19T17:55:14.492155+00:00 by `experiments/run_phase092.py`.
Every number below is read from the JSON artefacts beside this file.

## Runtime

- Model: `gpt2` @ `main` (float32, cpu)
- Adapter: `HFHooksAdapter`, simulated = `False`
- Weights: snapshot `607a30d783dfa663caf39e06633721c8d4cfcd7e`, `model.safetensors` sha256:248dfc391186… (548 MB), `tokenizer.json` sha256:8414cab924d8… (1 MB), `vocab.json` sha256:196139668be6… (1 MB)
- Hardware: 2 vCPU, 1982 MB RAM, GPU available = False
- Software: python 3.13.18, torch 2.15.0+cpu, transformers 5.23.0
- Git: `e16deb393a69` on `phase-0.85-real-model` (dirty)

## Stage results

| stage | ok | seconds |
|---|---|---|
| A | True | 0.7 |
| B | True | 0.0 |
| C | True | 1.48 |
| D | True | 3.59 |
| E | True | 0.39 |
| F | True | 1.15 |

## What this establishes

The adapter executes real weights, the tokens are real token ids, the compiler's
decisions reach execution, cache records match what the runtime did, and
interventions reach the computation at the requested alpha.

## What it does not establish

That any intervention makes output better. One prompt per condition with greedy
decoding; quality is not measured anywhere in these artefacts.

Total run: 11.46 s, peak RSS 1044.21 MB.
