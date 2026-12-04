# NOEMA — Experiment Reproduction Report

Two questions: (1) do the Phase 0 results reproduce? (2) do the *interpretations* hold?
Answer: results largely yes; interpretations partly no. Details in
`PHASE_0_5_EVIDENCE_AUDIT.md`.

---

## 1. Environment this report was produced in

| Item | Value |
|---|---|
| CPU | Intel Xeon @ 2.60 GHz, 2 vCPU |
| RAM | 1.98 GB |
| GPU | **none available** |
| OS | Debian 13 (trixie) |
| Python | 3.13.18 |
| torch | 2.15.0+cpu |
| transformers | 5.23.0 |
| nnsight | 0.8.2 |
| Models | `gpt2` (124M, fp32), `Qwen/Qwen2.5-0.5B-Instruct` (bf16) |
| Models pinned? | **no** — resolved to `main` at run time (defect 4.1) |

**Blocking statement for §9 of the assignment:** GPU benchmarks could not be run. There is no
GPU in this environment, no credentials for a cloud provider, and the developer's GTX 1650 is
not reachable from here. `GPU_BENCHMARK_AND_COST_REPORT.md` therefore contains a complete
benchmark *plan* and cost *model skeleton* with every number marked **UNMEASURED**. No GPU
number in this repository was invented.

---

## 2. Reproduction matrix

"Reproduced" = re-ran and compared to the stored JSON, not merely "looked similar".

| Experiment | Re-run | Bit-identical to stored result | Verdict |
|---|---|---|---|
| exp1 steering α=0 identity | yes | yes (KL 0.0, 0 flips) | **reproduced** |
| exp1 steering α=5 | yes | yes (19 flips, same text) | **reproduced** |
| exp1 attention span | yes | yes (identical text) — but **label wrong** | reproduced, interpretation rejected |
| exp1 logit ban | yes | yes (15 flips) | **reproduced** |
| exp2 Contract A | yes | yes (`match=true`) | **reproduced** |
| exp2 Contract B | yes | yes (`cached≠recompute`) | **reproduced** |
| exp2 cost ratio | yes | 2.5× ±0.3 | reproduced within noise |
| exp3 Q1 prefix identity | yes | yes (first divergence 14) | **reproduced** |
| exp3 Q2 slopes | yes | same signs, same anti-steerable count | reproduced; **statistic invalid** (§3.3 audit) |
| exp3 Q3 overhead | yes | +1.3 % ±0.4 | reproduced |
| exp4 Qwen slopes | yes | same 2/5 anti-steerable | reproduced; **statistic invalid** |
| exp5 degeneration onset | yes | L14/L20 onset at α=64 | **reproduced** |
| exp5b guardrail signals | yes | same values | reproduced; **rule rejected** |
| exp5c threshold derivation | yes | identical table | **reproduced** |

Because models are unpinned and CPU BLAS reduction order can vary, "bit-identical" here means
identical decoded tokens and identical KL to 3 d.p. — not byte equality of tensors. This is
itself evidence for the reproducibility contract in `REALITY_SPEC`: token-level identity is
achievable within one environment; cross-environment it is not promised.

---

## 3. New experiments written during this audit

| File | Purpose | Runtime | Result summary |
|---|---|---|---|
| `exp6_attention_span_audit.py` | correct exp1's mislabelled span; test span-specificity | ≈19 s | degeneration is **token-echo**; prompt-selective bias is not safe |
| `exp7_decoding_sensitivity.py` | is greedy chaotic? is my metric valid? | ≈31 s | **sensitivity floor at α≤0.05**; sampled arm NaN (defect) |
| `exp7b_sampled_dose_response.py` | corrected sampled estimator | ≈24 s | greedy overstates effect **8.2×** |
| `exp8_composition_and_fanout.py` | additivity, cancellation, order, fan-out cost | ≈15 s | **additive here**; exact cancellation; 19.4 % fan-out saving |
| `exp9_cross_contamination.py` | selectivity per vector | ≈20 s | selectivity 0.35–0.88; one vector **reverses at α=8** |
| `exp10_nnsight_verify.py` | verify NNsight claims on CPU | ≈8 s | 3/4 pass; per-step claim weak (1 tensor saved) |
| `exp10b_adapter_alignment.py` | adapter equivalence / stream point | ≈8 s | **`post(6) ≡ pre(7)`, Δ=0.0** — spec defect |

Plus `verify_claims.py`, extended to assert the new findings. Current status: **15/15 original
claims verified**, plus new checks appended for the audit findings.

---

## 4. Exact reproduction commands

```bash
# 0. environment
python3 -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python3 -m pip install transformers nnsight

# 1. verify documented claims against stored results (no model download)
cd noema/experiments/lab && python3 verify_claims.py

# 2. reproduce the Phase 0 experiments (downloads GPT-2 124M, ≈230 MB)
python3 exp1_intervention_surfaces.py      # ≈25 s
python3 exp2_branch_contracts.py           # ≈20 s   <- the critical one
python3 exp3_dynamic_and_reliability.py    # ≈35 s

# 3. Qwen experiments (downloads Qwen2.5-0.5B ≈1.0 GB; needs ≈1.5 GB free RAM)
python3 exp4_qwen_reliability.py           # ≈70 s
python3 exp5_safe_envelope.py              # ≈190 s
python3 exp5b_guardrail.py                 # ≈240 s
python3 exp5c_guardrail_thresholds.py      # instant (reads 5b)

# 4. audit experiments
python3 exp6_attention_span_audit.py       # ≈19 s
python3 exp7_decoding_sensitivity.py       # ≈31 s
python3 exp7b_sampled_dose_response.py     # ≈24 s
python3 exp8_composition_and_fanout.py     # ≈15 s
python3 exp9_cross_contamination.py        # ≈20 s
python3 exp10_nnsight_verify.py            # ≈8 s
python3 exp10b_adapter_alignment.py        # ≈8 s
```

Total ≈ 13 minutes on 2 vCPU. All outputs land in `experiments/results/*.json`; logs in
`experiments/logs/`.

---

## 5. Reproduction gaps (honest list)

1. **No GPU anything.** Blocking. See `GPU_BENCHMARK_AND_COST_REPORT.md`.
2. **No pinned revisions.** The stored JSON cannot be reproduced bit-exactly if `main` moves.
   Fix is one line per script; scheduled as T-1.2.
3. **exp4/exp5 needed ≈1.5 GB RAM**; the sandbox has 1.98 GB, so they run but cannot be run
   concurrently with anything else. Recorded because it constrains CI design (nightly, not
   per-commit).
4. **`tracer.iter` per-step semantics not demonstrated** (saved 1 tensor, not 5). T-1.7.
5. **No batched or concurrent runs** anywhere. Every experiment is batch-1, single-user.
   Concurrency behaviour — the thing that decides whether fan-out is affordable — is unmeasured.
6. **Quality is never measured.** Every metric is a proxy shift. See audit §5 M9.

---

## 6. What reproduction changed

Three results reproduced exactly but their *interpretation* was wrong, and one produced a new
blocking finding:

- exp1/exp6: "attention bias collapses the model" → "the biased token becomes an attractor and
  the model echoes it". Same numbers, better mechanism, sharper product warning.
- exp3/exp4: same signs, same anti-steerable prompts, but the statistic overstates effects
  ~5–8×. Certification thresholds change; the product conclusion does not.
- exp8/exp9: "combination is never additive" → "sometimes additive, sometimes cancelling,
  sometimes contaminating; always unmeasured". My Phase 0 statement was unjustified.
- exp10b: **new defect** — `layer` ambiguity across adapters. Not a reproduction failure; a
  specification gap discovered *because* I tried to reproduce across two adapters.
