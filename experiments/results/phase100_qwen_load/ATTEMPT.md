# Phase 1.0 Priority 4 — Qwen2.5-0.5B-Instruct: cannot be loaded on this host

**Outcome: no real-weight run.** Recorded once, not retried, per the permanent compute policy.

| field | value |
|---|---|
| Model | `Qwen/Qwen2.5-0.5B-Instruct`, snapshot `7ae557604adf67be50417f59c2c2f167def9a775` |
| Weights on disk | 943 MB (`model.safetensors`), already in the local HF cache — **no download attempted** |
| Host | 2 vCPU, 1982 MB RAM, no GPU, ~1043 MB available |
| Attempts | 3 total: 1 × float32 (Phase 0.9.2, ×4) and 1 × bfloat16 (this phase) |
| Exit | `137` (SIGKILL by the OOM killer) in both dtypes |
| Result | weight loading never completes |

## What was tried, precisely

1. **float32** (Phase 0.9.2): ~2 GB of weights alone, before runtime. Killed during
   `Loading weights: 0%`.
2. **bfloat16 with a hard 1500 MB address-space cap** so a bad load fails as a clean
   `MemoryError` instead of destabilising the sandbox:
   > `MEMORYERROR after 5.2s Cannot allocate memory (os error 12)`
3. **bfloat16 without the cap**, one attempt, 600 s timeout: killed by the OS (`EXIT=137`).

The bf16 footprint is ~943 MB of weights plus the torch runtime, and the host has ~1 GB
usable. It does not fit. There is no CPU-compatible way around that on this machine, and
repeating the attempt cannot change the answer.

## What was done instead

`tests/architecture/test_second_architecture.py` constructs **`Qwen2ForCausalLM`** in process
with a small config (2 layers, hidden 64, 4 attention heads, **2 KV heads** so grouped-query
attention is genuinely exercised) and random weights, sharing the locally cached GPT-2
tokenizer so tokenisation is real. Two architectures are then run through the same contract:
GPT-2 and Qwen2.

That validates **structure**: hook locations, residual-stream naming and shapes, tuple-vs-
tensor outputs, GQA, intervention width, attention-stream availability, and that the cache
and checkpoint contract is architecture-independent.

It does **not** validate behaviour on trained weights. Random weights produce meaningless
text, no output is interpreted, and no `real`-marked evidence comes from that file. The
distinction is stated at the top of the test module so a reader cannot conflate the two.

## Defects this exercise found

1. **`attn_out` was silently unadvertised on a second architecture.** The capability probe
   looked for a submodule named `attn`; Qwen2 calls it `self_attn`. The execution path used
   `attention_module()` which tries three names — but the *hook installer* used
   `getattr(block, "attn")`, so the stream would have failed at install time too. Both now
   share one resolver (`module_for`), so what is advertised and what can be installed cannot
   disagree.
2. **A wrong-width steering vector was silently accepted** when its token range happened not
   to intersect the current forward pass, because the width check lived inside the
   direction-resolution call. Validation now happens before anything executes.

## What would make this runnable without paid compute

A host with ≥3 GB RAM. Nothing else in the design depends on GPU.
