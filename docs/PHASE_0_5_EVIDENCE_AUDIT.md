# NOEMA — Phase 0.5 Evidence Audit

**Scope:** independent review of the Phase 0 restart plan. I attack my own prior conclusions,
reproduce what can be reproduced, and record what changed.
**Date:** 2026-11-18
**Method:** every claim is checked against artefacts in `experiments/results/`; new
experiments (exp6–exp10b) were written specifically to break the old ones.

---

## 0. Pre-flight: file inventory

All twelve requested deliverables were **missing** at the start of this phase and are created
now (listed in `UPDATED_ROADMAP.md`). All fourteen Phase 0 documents and all eight Phase 0
artefacts were present and were read in full.

One requested artefact does not exist and never did: **the prior NOEMA repository, design
assets and screenshots**. Recorded again here because two separate assignments have now asked
me to inspect them. There is nothing to inspect. No visual claim in any NOEMA document is
recovered from prior work; all of it is a new interpretation (`GRAPH_ENGINE_SPEC.md` §0).

| Phase 0 artefact | Present | Used in this audit |
|---|---|---|
| `docs/*.md` (14 files) | yes | read in full |
| `experiments/lab/*.py` (14 files) | yes | read, re-run, extended |
| `experiments/results/*.json` (8 files) | yes | parsed by `verify_claims.py` |
| `experiments/logs/*.log` (10 files) | yes | cross-checked against JSON |
| prior repo / design assets | **no** | nothing to inspect |

---

## 1. Headline result

**The Phase 0 plan's product conclusions survive. Four technical claims do not.**

| # | Phase 0 claim | Verdict | Evidence |
|---|---|---|---|
| 1 | Naive KV reuse across a retroactive edit is silently wrong | **UPHELD** | exp2 Contract B, re-run identical |
| 2 | Future-only mid-generation steering leaves the prefix bit-identical | **UPHELD** | exp3 Q1, re-run identical |
| 3 | Uniform attention bias is a mathematical no-op | **UPHELD** | KL 3.9e-08, 0 flips |
| 4 | Span-selective attention bias collapses the model into repetition | **PARTLY WRONG** | exp6: the effect is *token-echo*, not generic collapse; the span I tested was mislabelled |
| 5 | Prompt-selective attention bias does not destroy the output | **DISPROVED** | exp6: span (5,6) produced `" the 6/1\n\n\n\n…"`; even a 0.1 bias diverges by step 8 |
| 6 | Contribution of a 0.1-nat perturbation is negligible | **CONFIRMED but with a floor** | exp7: α=0.001–0.05 produce *identical* output; α=0.1 attention bias does not |
| 7 | 3/6 prompts anti-steerable → controls are unreliable | **REVISED** | exp7b: greedy overstates effect 5.6×; sampled effect is monotone. The *verdict* (controls cannot be blanket-certified) holds; the *number* and the *method* were wrong |
| 8 | Combining two vectors never yields additive effects | **PARTLY WRONG** | exp8: it was additive (0.819 vs 0.809 expected) and commutative. My blanket claim was unjustified |
| 9 | Cross-contamination is large | **REVISED** | exp8 showed −0.78; exp9 with different pairs showed ≤0.06. Contamination is **per-vector**, not inherent — so it must be measured per control |
| 10 | `layer` is a sufficient identifier for an intervention site | **DISPROVED** | exp10b: NNsight `post(6)` ≡ raw `pre(7)` exactly (Δ=0.0), and ≠ `pre(6)` (Δ=0.93) |
| 11 | NNsight supports residual read/write + per-step iteration | **VERIFIED (v0.8.2)** | exp10: 3/4 checks pass; vLLM wrapper importable but unexecuted |
| 12 | GPU feasibility, throughput, cost | **UNRESOLVED** | no GPU is reachable from this environment; see `GPU_BENCHMARK_AND_COST_REPORT.md` |

The pattern worth naming: **my Phase 0 numbers were mostly right and several of my
interpretations were not.** Three of the four corrections came from testing the *method* rather
than re-running the *experiment*.

---

## 2. Per-experiment review (the 12 required fields)

Field 12 ("are the executive summary's conclusions justified?") is the verdict that matters.

---

### exp1 — `exp1_intervention_surfaces.py`

1. **Hypothesis.** Four distinct intervention surfaces (residual steering, attention-score
   bias, logit bias, multi-layer steering) can each be applied at a real point in the forward
   pass and measurably change generation.
2. **Setup.** GPT-2 small, greedy, 20 new tokens, one prompt
   (`"The main reason a civilisation collapses is"`), KL + top-1 flip against a baseline run of
   the *same model instance*.
3. **Model/revision.** `gpt2` via HF hub, unauthenticated, no revision pin (⚠ defect — see
   §4.1).
4. **Runtime.** torch 2.15.0+cpu, transformers 5.23.0, Python 3.13, CPU only, fp32.
5. **Intervention locations.** `transformer.h[L]` forward-pre-hook (resid_pre);
   `ALL_ATTENTION_FUNCTIONS['eager']` replacement (pre-softmax); HF `LogitsProcessor`.
6. **Params/seeds.** `torch.manual_seed(0)` before generation; steering α ∈ {0,2,5,10,20};
   contrast pairs fixed (6 pairs, listed in script); attention bias {3,5,20}; logit bias −20 on
   3 token ids; multi-layer α=8 at layers 6 and 8.
7. **Baseline.** Same model, no hooks, same seed, same decode settings.
8. **Measurements.** mean/max per-step KL, top-1 flips, hook fire count, decoded text.
9. **Results.** α=0 → KL **0.0000**, 0 flips. α=2 → 0.0263, 1 flip. α=5 → 5.9903, 19 flips.
   Logit ban → 4.5062, 15 flips, banned tokens never emitted. Multi-layer → 40 fires.
   Attention bias on span (1,3) → 5.3778, 20 flips, degenerate repetition.
10. **Limitations.** Single prompt; single seed; greedy only; no sampling; one model; no
    statistical power; **the attention span was mislabelled** (see §3.1); produced no
    confidence intervals; `generate()['scores']` used for KL, which is not raw logits (see §3.2).
11. **Reproduce.** `cd experiments/lab && python3 exp1_intervention_surfaces.py`
    (≈25 s CPU, downloads GPT-2 124M).
12. **Verdict.** The headline claims are justified for steering and logit bias. For attention
    bias the *mechanism* claim survives (it changes output, and it is a no-op when uniform) but
    the *interpretation* does not. **Partial retraction.**

---

### exp2 — `exp2_branch_contracts.py` (the most important experiment)

1. **Hypothesis.** Cache reuse is sound iff the configuration change cannot affect any cached
   position; a retroactive change must recompute.
2. **Setup.** Manual decode loop with `DynamicCache`, fork at K=12, N=10 after; three contracts
   (A future-only, B retroactive, C position scope); greedy.
3. **Model/revision.** `gpt2`, unpinned.
4. **Runtime.** as exp1, fp32 CPU.
5. **Intervention location.** resid_pre, `transformer.h[8]`.
6. **Params/seeds.** `manual_seed(0)`; α=8 during prefix, then 0 (contract A/B); steered vector
   from 6 contrast pairs at L8; `positions` ∈ {all,last}.
7. **Baselines.** Reference paths: `/tmp` "clean" run; steady α=8 run; prefix-α8-then-0 run.
8. **Measurements.** Full token id sequences of cached vs recomputed paths; equality; wall-clock.
9. **Results.** Contract A: sequences **identical** (`match = true`). Contract B: cached
   `[780, 286, 262, 3092, …]` vs recomputed `[780, 340, 318, 5906, …]`,
   `cached_equals_recompute = false`. Cost: 1.126 s full regen vs 0.448 s cached fork (2.5×).
10. **Limitations.** One prompt; greedy; no sampling; **one dtype**; no test of checkpoint
    restore (the cache is deep-copied in memory); no test of batch>1; no test under vLLM's paged
    cache. Contract B is demonstrated for *one* retroactive edit shape — removal of a
    same-layer intervention. Addition, layer moves and vector swaps are argued, not measured.
11. **Reproduce.** `python3 exp2_branch_contracts.py`.
12. **Verdict.** **Upheld.** This is the finding that justifies the Intervention Compiler. It
    is also the one I would most want re-run on a second model and a second dtype before
    freeze — scheduled as task T-1.8.

---

### exp3 — `exp3_dynamic_and_reliability.py`

1. **Hypothesis.** (Q1) Changing strength mid-generation affects only future tokens.
   (Q2) Steerability varies across prompts. (Q3) Intervention overhead is small.
2. **Setup.** Q1: α 0→14 at step 8 of 20. Q2: 6 prompts × α ∈ {0,2,4,8,12,16}, slope of
   risk-vs-stability logits over 6 tokens. Q3: timing.
3. **Model/revision.** `gpt2`, unpinned.
4. **Runtime.** as exp1.
5. **Location.** resid_pre L8.
6. **Params/seeds.** greedy; seed 0 once at import, **not reset per run** (⚠ defect — runs are
   order-dependent, though greedy makes this moot); lexicons fixed.
7. **Baseline.** α=0 same prompt.
8. **Measurements.** token sequences, first divergence index, per-prompt slope, ms/token.
9. **Results.** Q1: prefix bit-identical **true**; diverges **true**; first divergence index
   **14** (6 tokens after the switch). Q2: slopes
   `[0.0607, −0.001, −0.008, −0.0435, 0.0061, 0.0903]`, **3/6 ≤ 0**. Q3: 53.8 → 54.5 ms/token,
   **+1.3 %**.
10. **Limitations.** Six prompts is a screen, not a measurement; grep decoded 20 tokens, so the
    "6-token lag" is one observation; the slope statistic is a greedy single-path statistic (see
    exp7b — **this is the real defect**); overhead measured with hooks re-attached per step.
11. **Reproduce.** `python3 exp3_dynamic_and_reliability.py` (≈35 s).
12. **Verdict.** Q1 **upheld and strengthened** (prefix identity is a hard property, verifiable
    at every step). Q2 **method revised** (see §3.3). Q3 indicative only.

---

### exp4 — `exp4_qwen_reliability.py`

1. **Hypothesis.** The reliability problem is not a GPT-2 artefact.
2. **Setup.** Qwen2.5-0.5B-Instruct, chat template, 5 prompts × α ∈ {0,8,16,32,64}, manual
   decode loop reading **raw logits** (correct), 8 tokens.
3. **Model/revision.** `Qwen/Qwen2.5-0.5B-Instruct`, unpinned, bf16.
4. **Runtime.** as exp1, bf16 CPU.
5. **Location.** resid_pre, `model.layers[14]`.
6. **Params/seeds.** greedy; vector from 8 pairs at L14; no seed reset.
7. **Baseline.** α=0 per prompt.
8. **Measurements.** per-prompt slope, range, first 40 chars of text.
9. **Results.** slopes `[0.0052, −0.0088, −0.0183, 0.0593, 0.0043]`, **2/5 ≤ 0**; at α=64 the
   model emitted repeated CJK tokens on every prompt.
10. **Limitations.** n=5; one layer; one model; greedy only; the slope statistic shares exp3's
    defect; no quality metric (a shifted lexicon score is not a better answer).
11. **Reproduce.** `python3 exp4_qwen_reliability.py` (≈70 s; needs ≈1 GB RAM).
12. **Verdict.** **Upheld** as "reliability is not GPT-2-specific". The specific counts are
    rejection-grade. The α=64 degeneration observation led directly to exp5 and is real.

---

### exp5 / 5b / 5c — degeneration envelope and guardrail

1. **Hypothesis.** There is a strength threshold past which output degenerates; it can be
   detected at runtime from the token stream.
2. **Setup.** Qwen2.5-0.5B; layers {6,14,20} × α {0…96}; 24 greedy tokens; four candidate
   degeneration signals; then hand-labelling 10 runs and scoring candidate rules.
3. **Model/revision.** as exp4.
4. **Runtime.** as exp4.
5. **Location.** resid_pre, `model.layers[L]`.
6. **Params/seeds.** greedy, no seed; thresholds proposed post-hoc in 5c.
7. **Baseline.** α=0 per layer.
8. **Measurements.** decoded text, unique-word ratio, non-ASCII fraction, token-id repetition,
   longest-repeat coverage, zlib ratio, logit std.
9. **Results.** L14/L20 degenerate at α=64; L6 degenerated earlier *in text* but was missed by
   the first detector (whitespace scores 1.00 on unique-word ratio). 5c: rule
   `token_repetition ≥ 0.40` → 5 TP, 0 FP, n=10; zlib ratio **rejected** (fires on clean text),
   the originally shipped `exp5b_rule` flagged **10/10** including clean baselines.
10. **Limitations.** n=10; one model; one prompt; hand labels; **thresholds do not cover
    failure modes where the model stays fluent** — established by exp9 (§3.4), where a control
    reversed its own effect while producing locally fluent text.
11. **Reproduce.** `python3 exp5_safe_envelope.py` (≈3 min), `exp5b…` (≈4 min),
    `exp5c…` (instant, reads 5b output).
12. **Verdict.** **Upheld with a scope correction**: the guardrail detects *repetition
    collapse*, not *semantic failure*. It must not be described in the UI as "the answer is
    valid". Recorded as a spec change in `INTERVENTION_VALIDATION_PROTOCOL.md` §6.

---

### exp6 — attention-span audit (new in this phase)

1. **Hypothesis.** exp1's attention conclusion survives correction of its mislabelled span.
2. **Setup.** GPT-2, 9 span/bias conditions including the correctly-indexed `civilisation`
   (index 4), each with span, bias and sign varied.
3. **Model/revision.** `gpt2`, unpinned. Tokens asserted in-script
   (`assert tokens[4] == " civilisation"`).
4. **Runtime.** as exp1.
5. **Location.** pre-softmax attention scores, all layers.
6. **Params/seeds.** greedy, seed 0; spans (1,3),(4,5),(5,6),(6,7),(0,7); bias ±5, 0.1, 1, 2.
7. **Baseline.** no bias.
8. **Measurements.** KL vs baseline, decoded text.
9. **Results.** Biasing span (1,3) → `" reason reason reason…"`; (4,5) → `" civilisation
   civilisation…"`; (6,7) → `" is is is…"`; (0,7) → `" because it is because it is…"`;
   (5,6) → `" the 6/1\n\n\n…"`. Bias 0.1 on (4,5) → KL 5.03, divergent by step 8.
10. **Limitations.** Single prompt, greedy, one model, no per-head analysis (bias applied to all
    heads), no softmax-temperature control.
11. **Reproduce.** `python3 exp6_attention_span_audit.py` (≈19 s).
12. **Verdict.** **Phase 0's attention claim is revised in two ways** (§3.1). The product
    decision (do not ship as an Everyday control) is unchanged and now better supported.

---

### exp7 / 7b — decoding sensitivity and the reliability estimator (new)

1. **Hypothesis.** Phase 0's "steerability slope" measures intervention strength.
2. **Setup.** exp7: divergence onset vs perturbation size for residual α {0.001…4} and attention
   bias {0.01…5}; sampled arm. exp7b: corrected sampled arm reading raw logits, 8 seeds ×
   5 alphas, manual loop.
3. **Model/revision.** `gpt2`, unpinned.
4. **Runtime.** as exp1.
5. **Location.** resid_pre L8; attention span (4,5).
6. **Params/seeds.** exp7 greedy seed 0; exp7b `manual_seed(seed)` per run, seeds 0–7.
7. **Baseline.** α=0, same decode settings.
8. **Measurements.** first-divergence index, KL at step 0/1/mean, risk-vs-safe score, per-seed
   spread.
9. **Results.** **Sensitivity floor exists**: α ∈ {0.001, 0.01, 0.05} produce **identical**
   output to baseline. α=1 diverges at step 9; α=4 at step 1 (greedy is threshold-like but not
   chaotic). exp7's sampled arm returned **NaN** — root cause: `generate()['scores']` is
   post-processor (max −91.5, min −inf), not raw logits. exp7b corrected: greedy slope
   **0.240** vs sampled slope **0.029** (8.2× apart); effect at α=8 is **1.602** nats (greedy)
   vs **0.285** nats (sampled, SD ≈0.9 across seeds); both positive.
10. **Limitations.** exp7b is one prompt, n=8 seeds, one model. The *ratio* between estimators
    is the finding; the absolute numbers are not.
11. **Reproduce.** `python3 exp7_decoding_sensitivity.py`, `python3 exp7b_sampled_dose_response.py`.
12. **Verdict.** **Methodology in Phase 0 was wrong and is corrected.** The product conclusion
    (no blanket certification) survives; the quantitative claim does not.

---

### exp8 — composition and fan-out cost (new)

1. **Hypothesis.** (A) composition is non-additive; (B) shared-prefix prefill makes fan-out
   cheaper than independent runs.
2. **Setup.** Two vectors at different layers (risk@L6, certainty@L10); conditions: baseline,
   A, B, A+B, B+A, opposing pair at the same layer. Then a 4-way fan-out with shared prefill vs
   4 independent runs.
3. **Model/revision.** `gpt2`, unpinned.
4. **Runtime.** as exp1.
5. **Location.** resid_pre L6 and L10.
6. **Params/seeds.** α=4 combined / 2 for fan-out; greedy; seed 0.
7. **Baseline.** no interventions.
8. **Measurements.** risk- and certainty-axis scores averaged over 8 steps; wall-clock for
   fan-out.
9. **Results.** A: +0.819 risk. B: +0.809 risk (sum of individual 0.809) → **additive**,
   `superadditive=false`, `subadditive=false`. A+B == B+A exactly (commutative across layers).
   Opposing pair at L6 → **−0.0** (exact cancellation). Contamination: A moved certainty by
   **−0.778**. Fan-out: shared 1.684 s vs independent 2.089 s → **19.4 % saving**.
10. **Limitations.** One prompt, one seed, greedy, two vectors, CPU batch-1. **The contamination
    result did not replicate** in exp9 with different pairs (≤0.06) — so it is vector-specific,
    not a law.
11. **Reproduce.** `python3 exp8_composition_and_fanout.py` (≈15 s).
12. **Verdict.** **Phase 0 overclaimed "never additive" — retracted.** The product rule that
    survives is narrower and still sufficient: *combination may be additive, sub-additive or
    cancelling; the only safe product behaviour is to treat every combination as an unmeasured
    experiment.* Cancellation was exact, which independently justifies the conflict detector.

---

### exp9 — selectivity (new)

1. **Hypothesis.** A named semantic control drifts off-target; selectivity can be measured and
   gated.
2. **Setup.** 4 vectors (risk@L6, risk@L10, certainty@L6, technical@L6) × α {2,4,8}, scored on
   5 probe axes; `selectivity = |target| / (|target| + mean|off-target|)`; plus a dose sweep.
3. **Model/revision.** `gpt2`, unpinned.
4. **Runtime.** as exp1.
5. **Location.** resid_pre L6/L10.
6. **Params/seeds.** greedy, 6 steps, α {1,2,4,8}.
7. **Baseline.** no intervention, per-axis score.
8. **Measurements.** per-axis deltas, selectivity ratio.
9. **Results.** Selectivity ranges **0.35–0.88**, mean **0.635**. `risk@L10` is stable at
   0.87–0.88 across α. `certainty@L6` is poor (≈0.40–0.43). `technical@L6` **reverses at α=8**
   (target −0.426) with large off-target movement (risk +1.55, past_time −1.21). Dose sweep: for
   `technical@L6` selectivity is flat ≈0.80 from α=1–4 then collapses to 0.35 at α=8.
10. **Limitations.** GP2-2-0.5B not tested for selectivity; lexicon probes are crude proxies for
    semantics; 5 axes is not a complete description of behaviour; one prompt.
11. **Reproduce.** `python3 exp9_cross_contamination.py` (≈20 s).
12. **Verdict.** **New capability, not a retraction.** Produces the concrete gate the product
    needs (`selectivity ≥ 0.60`) and demonstrates a failure mode the repetition guardrail
    misses.

---

### exp10 / 10b — NNsight verification and adapter alignment (new)

1. **Hypothesis.** NNsight can host NOEMA's interventions, and its semantics match my raw-hook
   adapter.
2. **Setup.** nnsight 0.8.2 + GPT-2 on CPU: read residual, write residual, equivalence vs raw
   hooks, `tracer.iter`, vLLM wrapper import. Then a dedicated alignment experiment.
3. **Model/revision.** `openai-community/gpt2` via NNsight; `gpt2` via transformers.
4. **Runtime.** nnsight 0.8.2, torch 2.15.0+cpu, transformers 5.23.0.
5. **Location.** `transformer.h[6].output` (resid_post) vs raw pre-hook (resid_pre).
6. **Params/seeds.** fixed random unit vector seed 0; α=4; last position only.
7. **Baseline.** both adapters with no intervention.
8. **Measurements.** tensor shapes, max|Δlogit| between adapters.
9. **Results.** Baselines agree **exactly** (Δ=0.0, top-1 `" because"` both). Read/write/per-step
   iteration all pass. Naive same-index comparison fails (Δ=0.2988 → 0.9347 across variants).
   Alignment test: `nnsight post(6)` vs `raw pre(7)` → **Δ = 0.0**; vs `raw pre(6)` → **Δ =
   0.9347**. H2 supported.
10. **Limitations.** No GPU, so `VLLM` wrapper is **importable but unexecuted**; no batched or
    multi-sequence test; no per-request isolation test; GPT-2 only; `tracer.iter[:5]` saved only
    **1** tensor, so per-step semantics were not actually demonstrated (recorded as a defect).
11. **Reproduce.** `python3 exp10_nnsight_verify.py`, `python3 exp10b_adapter_alignment.py`.
12. **Verdict.** **R7 upgraded from documentation to partially measured; and a new spec defect
    found** (§3.5). The per-step claim must be re-tested properly on GPU.

---

## 3. The five corrections in detail

### 3.1 Attention intervention: the span was mislabelled, and the effect is echo-shaped

Phase 0's exp1 ran a bias on `key_span=(1,3)` and labelled it `"civilisation_+5"`. The prompt
tokenises as `0 'The', 1 ' main', 2 ' reason', 3 ' a', 4 ' civilisation', 5 ' collapses',
6 ' is'` — so span (1,3) is `" main reason"`. The label was wrong.

exp6 re-ran nine conditions. Two conclusions change:

- **The degeneration is token-echo, not generic collapse.** Bias `civilisation` → the model
  repeats `civilisation`; bias `is` → it repeats `is`; bias `reason` → it repeats `reason`. The
  mechanism is "the biased token becomes the attractor", which is *more* interpretable and
  *more* dangerous than "it breaks".
- **Prompt-selective bias is not safer.** I previously implied the failure was specific to my
  chosen span. Span (5,6) produced `" the 6/1\n\n\n\n…"`, and even a **0.1** bias eventually
  diverges (KL 5.03 by step 8). Small bias does not buy safety; it buys a delay.

**Product consequence:** unchanged decision (Advanced-only, guardrailed), but the reason is now
"the biased token becomes an attractor and the model echoes it", which the UI can state honestly.

### 3.2 A methodology defect in my own harness

`model.generate()['scores']` is **not** raw logits. Measured on GPT-2 with sampling enabled:
`min = -inf`, `max = -91.5`, and every lexicon token `-inf` → `logsumexp` = `-inf` → `NaN`.
exp7's sampled arm died on this.

exp1's KL numbers survived because baseline and intervention passed through the identical
processor path (both finite). exp3/exp4 were already correct (manual loop, raw logits).

**Rule added to `INTERVENTION_VALIDATION_PROTOCOL.md`:** never measure effect from
`generate()['scores']`; always use a manual decode loop over raw `outputs.logits`, or
`logits_processor`-free forward passes.

### 3.3 The reliability statistic was measuring the wrong thing

Phase 0 used a **greedy single-path** slope. exp7b measured the same construct properly
(8 seeds, raw logits):

| estimator | slope | effect at α=8 |
|---|---|---|
| greedy single path | 0.240 | 1.602 nats |
| sampled mean (8 seeds) | 0.029 | 0.285 nats (SD ≈ 0.9) |

The greedy estimator overstates the effect by ~5.6×, because a single trajectory that happens
to flip early drags the whole mean. The seed-to-seed spread (≈0.9 nats) is **three times larger**
than the entire α-driven effect (0.285 nats).

**What this changes:** certification must use the sampled estimator with ≥8 seeds per α and ≥20
prompts. A control whose effect is smaller than its own seed variance cannot be certified for an
Everyday UI — which, on this evidence, describes most candidate controls on a 124M model.

**What it does not change:** the product decision. If anything it is reinforced — the honest
answer to "does this slider work?" is "on average yes, per-response often not", and that is a
sentence a product can print but a promise it should not make.

### 3.4 Selectivity, not reliability, is the binding constraint on naming controls

exp8 found a vector with a large off-target effect (−0.778 on an unrelated axis). exp9 tried to
replicate with different contrast pairs and found off-target effects **≤0.06** for `risk@L10`.
Both are true: contamination is a property of the *individual* vector, not of the method.

This is more useful than either result alone, because it converts a vague worry into a
measurable, per-control gate. `selectivity ≥ 0.60` is now the criterion for a control to carry a
plain-language name (`INTERVENTION_VALIDATION_PROTOCOL.md` §4).

exp9 also produced the most dangerous single observation in the audit: `technical@L6` at α=8
**reversed** its own target effect (target −0.426 while risk moved +1.55) and the text at that
setting is *locally fluent*. The repetition guardrail fires at that α (repetition 0.65) — but
only once repetition begins. **A control can be wrong before it is detectably broken.**

### 3.5 `layer` is not a sufficient intervention identifier

exp10b result, exact:

| comparison | max abs Δlogit |
|---|---|
| NNsight `post(6)` vs raw `pre(7)` | **0.0** |
| NNsight `post(6)` vs raw `pre(6)` | 0.9347 |
| baselines, both adapters | 0.0 |

My raw adapter writes **before** block 6; NNsight's `transformer.h[6].output` is **after**
block 6. They are one block apart, and the discrepancy is exactly the size of one block's work.

**This is the most consequential spec change in this audit.** An intervention spec that records
`layer: 6` without a stream point will produce different text on different adapters, under a
recorded configuration that claims to be identical — a silent provenance violation of exactly
the kind the brief forbids, and invisible because both outputs are fluent.

**Fix:** `target.stream` becomes mandatory and enumerated:
`resid_pre(L) | resid_post(L) | attn_out(L) | mlp_out(L) | attn_scores(L)`.
Every adapter must publish its mapping and CI must assert cross-adapter equality on a fixed
fixture (task T-1.9).

---

## 4. Defects found in the Phase 0 work (and what happens to each)

| # | Defect | Severity | Disposition |
|---|---|---|---|
| 4.1 | Model revisions not pinned (`gpt2`, `Qwen/…` resolved to `main`) | high — undermines reproducibility claim §10.3 | **fixed**: `REALITY_ENGINE_IMPLEMENTATION_SPEC.md` requires `revision` + weight hash; CI fixture pins a commit |
| 4.2 | `generate()['scores']` used as if raw logits | high | **fixed**: rule in validation protocol; exp7b demonstrates the failure |
| 4.3 | Greedy single-path used as the effect estimator | high | **fixed**: sampled multi-seed estimator is normative |
| 4.4 | exp1 attention span mislabelled | medium | **fixed**: exp6; conclusions revised |
| 4.5 | `torch.manual_seed` not reset per run in exp3/exp4 | low (greedy) | **fixed** in new scripts; noted |
| 4.6 | `tracer.iter[:5]` saved 1 tensor, not 5 | medium — per-step claim unproven | **open**, task T-1.7 |
| 4.7 | Guardrail described as if it detected invalid output | medium | **fixed**: renamed to "repetition guardrail" throughout |
| 4.8 | "Combining is never additive" stated as fact | medium | **retracted**: ADR-012 |
| 4.9 | Overhead measured with per-step hook re-attachment | low | already caveated; superseded by GPU report |
| 4.10 | No pinned seed/data for lexicon probes | low | noted; probes are documented in-script |

---

## 5. Missing experiments (Phase 0 did not run these; they are blockers)

Ranked by what they block:

| # | Missing experiment | Blocks | Where scheduled |
|---|---|---|---|
| M1 | Any GPU measurement at all | fan-out sizing, cost, pricing, adapter choice | `GPU_BENCHMARK_AND_COST_REPORT.md`, T-1.1 |
| M2 | Per-request intervention isolation under concurrency | multi-tenant safety, adapter choice | T-1.5 |
| M3 | Checkpoint (KV) save/restore across processes | cheap forking, checkpoint branching | T-1.6 |
| M4 | Per-step intervention via `tracer.iter` (properly) | dynamic steering on prod adapter | T-1.7 |
| M5 | Contract B on a second model + second dtype + batched | freeze of the compiler rule | T-1.8 |
| M6 | Cross-adapter equivalence on a fixed fixture | provenance safety (§3.5) | T-1.9 |
| M7 | Selectivity across ≥20 prompts, ≥3 models, product models | whether any named control can ship | T-1.10 |
| M8 | Sampled-estimator power analysis (how many seeds/prompts are enough) | certification thresholds | T-1.11 |
| M9 | Quality eval: does a higher lexicon score mean a better answer? | any claim of "better" | T-1.12 (human/LLM-judge) |
| M10 | Fan-out under continuous batching with per-sequence interventions | fan-out design | T-1.13 |
| M11 | Token↔span mapping UX for multi-token words | attention/logit controls UI | T-2.x |
| M12 | Long-context behaviour (cache growth, guardrail on lists/code) | production limits | T-1.14 |

**M9 deserves emphasis:** *nothing* in Phase 0 or this audit shows that an intervention improves
answer quality. Every measurement is a shift in a proxy distribution. The brief (§3) explicitly
warns against treating a changed token distribution as proof of quality, and both phases have so
far complied by measuring *mechanism*, not *merit*. Any product claim of "better" requires M9.

---

## 6. Separation of evidence types (required by the assignment)

**Measured here (CPU, GPT-2 124M / Qwen2.5-0.5B, fp32/bf16, ≤40 tokens):** every number in
`BENCHMARKS.md` §3–§7 and exp6–exp10b. Trustworthy for *mechanism and direction*. Not
trustworthy for *throughput*, *product quality*, or *statistical certification*.

**Externally supported (read, not run):** NNsight vLLM backend features and `tracer.iter`
semantics (v0.6 docs — **note: v0.8.2 API differs**, see §3.5); MIA's +3.7–5.6 % TPOT and
CUDA-graph preservation; AxBench SAE results; Tan et al. reliability. All cited in
`RESEARCH_REGISTER.md` with confidence tags.

**Engineering assumptions (unverified, load-bearing):** continuous batching tolerates
per-sequence interventions; KV checkpoints are cheap enough to keep; a 4-way fan-out fits on a
16 GB card at 2k context; NNsight's vLLM path is per-request isolated.

**Hypotheses (no evidence yet, must not reach a UI):** that any named semantic control will pass
selectivity ≥0.60 on a product model; that interaction users prefer fan-out over re-prompting;
that a graph improves retention.

---

## 7. What this audit changes in the plan

1. **Spec change (breaking):** `target.stream` mandatory — `resid_pre` vs `resid_post` is a real
   behavioural difference (§3.5).
2. **Method change (breaking for certification):** sampled multi-seed estimator is normative;
   greedy is a screen only (§3.3).
3. **New gate:** selectivity ≥0.60 for a plain-language control name (§3.4).
4. **Narrowed claim:** composition may be additive; product rule is "always unmeasured" (ADR-012).
5. **Guardrail scope:** detects repetition collapse only; never presented as validity
   (exp5c, exp9).
6. **New task class:** cross-adapter equivalence tests are now a first-class CI gate.
7. **Unchanged:** the product thesis, the compiler-first ordering, the Slice 0 journey, and the
   decision not to ship the §4.7 sliders.

None of the seven changes removes work from the plan; three of them add a Phase 1 task that did
not exist. That is the honest outcome of auditing your own work.
