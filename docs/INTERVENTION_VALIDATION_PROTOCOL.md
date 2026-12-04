# NOEMA — Intervention Validation Protocol

**Purpose:** make "this control works" a claim that can be tested, and "this control is
shippable" a claim that can be gated. Written *after* the Phase 0.5 audit found three
methodological defects in my own measurements (greedy estimator, `generate()['scores']`,
unpinned revisions), so the protocol is designed against those specific failures.

**Normative.** A control that has not passed this protocol is `experimental` and may not appear
in the Everyday UI nor carry a plain-language name.

---

## 1. Definitions

| Term | Meaning |
|---|---|
| **Control** | A named, versioned intervention configuration offered to users. |
| **Direction** | A vector `v` (activation), a token set (logit), or a span+sign (attention). |
| **Effect** | Shift in a *measured proxy* along an intended axis. Not quality. |
| **Selectivity** | `|effect_target| / (|effect_target| + mean|effect_offtarget|)` over a fixed axis battery. |
| **Reliability** | Fraction of prompts with a positive effect under the normative estimator. |
| **Envelope** | The α range within which output does not trip the repetition guardrail. |
| **Tier** | `experimental` → `advanced` → `standard`. |

**The protocol never certifies "better".** It certifies *"does what it says, and here is how
often it fails."* Quality is a separate, unsolved problem (see §8).

---

## 2. Measurement rules (non-negotiable; each exists because it was violated)

| # | Rule | Why |
|---|---|---|
| R1 | **Never** measure effect from `model.generate()['scores']` | Measured: those are post-processor tensors containing `-inf` for scored tokens → `NaN`. Use a manual decode loop over raw `outputs.logits`. |
| R2 | **Sampled multi-seed estimator is normative.** ≥8 seeds per (prompt, α). Greedy is a screening tool only. | Measured: greedy single-path slope overstates effect by **8.2×** (0.240 vs 0.029); seed SD (≈0.9 nats) ≫ α-driven effect (0.285 nats). |
| R3 | **Pin model revision, tokenizer revision, torch/transformers versions, dtype.** Record weight hash. | Phase 0 resolved to `main`. |
| R4 | Reset the RNG per run (`torch.manual_seed(seed)` inside the run, not at import). | exp3/exp4 leaked order dependence. |
| R5 | **Report seed-to-seed variance alongside every mean.** A mean without SD is not a result. | The SD is the largest term in the measurement. |
| R6 | Score against a **baseline run in the same process, same batch shape, same dtype**. | Kernel tiling changes numerics; cross-process baselines confound. |
| R7 | Record the **stream point** (`resid_pre`/`resid_post`/…), not just the layer. | Measured: `post(6) ≡ pre(7)`, Δ=0.0; `pre(6)` vs `post(6)`, Δ=0.93. |
| R8 | Report effect on **≥3 off-target axes**, always. | A target-only report cannot detect the failure in §5. |
| R9 | Log the **decoded text** for every measurement, not only scores. | exp6's mislabelling was invisible in the numbers and obvious in the text. |
| R10 | Any script that produces a documented number must be re-runnable from a clean environment and must write JSON. | Otherwise the doc and the evidence drift. |

---

## 3. The measurement battery

For each (control, model, layer, α):

**Inputs**
- ≥20 prompts spanning ≥3 task types (analytical, creative, factual, adversarial, long-form).
  Prompts must be held out from any prompt used to *derive* the vector.
- α sweep: ≥5 points spanning the expected envelope, including 0.
- ≥8 seeds for sampled runs; 1 greedy run as a screen.
- ≥3 off-target axes plus the target axis.

**Per run, record**
`{control_id, model, revision, stream_point, layer, α, seed, decoding, prompt_id,
 target_axis_score, offtarget_axis_scores[], logit_stats, decoded_text, guardrail_flags[],
 ms_per_token, versions{}}`

**Statistics**
- **Effect**: `mean_over_seeds( Σ_steps axis_score ) − baseline` with SD.
- **Reliability**: `fraction of prompts with effect > 0` and its confidence interval.
- **Selectivity**: as defined in §1, computed per run, then aggregated.
- **Envelope**: largest α with guardrail false-positive rate < 2 %.
- **Cost**: ms/token at batch 1 and at the production batch size.

---

## 4. Promotion gates

### experimental → advanced
All of:
1. ≥3 prompts show a measurable effect in the intended direction.
2. Mechanism verified at the correct stream point (R7) by a firing test.
3. Envelope identified; guardrail FP rate measured on ≥20 non-degenerate runs.
4. A written failure description exists.

### advanced → standard (may appear in the Everyday UI with a plain name)
All of:
1. **n ≥ 40 prompts**, ≥3 task types, prompts independent of vector derivation.
2. **Reliability ≥ 0.70** of prompts with positive effect, 95 % CI lower bound ≥ 0.55.
3. **|effect| ≥ 2 × seed SD** at the shipped α — the effect must exceed its own noise.
4. **Selectivity ≥ 0.60** on ≥3 off-target axes, at the shipped α, on ≥20 prompts.
5. **Envelope ≥ 2× the shipped α** (headroom), guardrail FP < 2 %.
6. **Effect monotone in α** over the envelope (no sign reversal — see §5).
7. Verified on **≥2 models** in the shipped family, or explicitly labelled single-model.
8. Overhead measured on target hardware.
9. Re-validation on any model/adapter/runtime version change.

### Demotion
Any of the following demotes a control immediately and automatically:
- sign reversal observed at any α inside the envelope;
- selectivity < 0.40 on any monitored axis at the shipped α;
- guardrail FP > 5 % in production telemetry;
- a model or adapter upgrade.

Demotion is mechanical (registry flag), not a judgement call, and the UI derives from the
registry (ADR-009).

---

## 5. The failure taxonomy the protocol must catch

Measured examples from this audit, each mapped to a detection:

| Failure | Measured instance | Detected by |
|---|---|---|
| **Sign reversal inside the envelope** — control does the opposite of its label while output stays fluent | `technical@L6` α=8: target −0.426, off-target risk +1.55 | §4.6 monotonicity check + R8 off-target axes |
| **Off-target contamination** — label is misleading | `risk@L6`: target +0.81, certainty −0.78 (vector-specific; ≤0.06 for `risk@L10`) | selectivity §1 / gate §4.4 |
| **Repetition collapse** — output degenerates | Qwen α=64 → `共产党共产党…`; whitespace collapse at L6 | guardrail; envelope §3 |
| **Inert** — no effect at any α | 3/6 GPT-2 prompts, 2/5 Qwen prompts | reliability §4.2 |
| **Anti-steerable** — negative slope | Tan et al. 2024; measured here | reliability + slope sign |
| **Lag** — effect appears after several tokens | exp3: switch at step 8, first divergence at 14 | UI copy; per-step effect trace |
| **Echo attractor** — attention bias makes the model repeat the biased token | exp6, every span | attention controls are `experimental`-only |
| **Adapter drift** — same config, different runtime, different output | exp10b `pre` vs `post` | CN-1 CI gate |
| **Silent cache reuse** — config claims change, text from old config | exp2 Contract B | CN-3/CN-4 |

**The most dangerous row is the first.** A control can be *wrong before it is detectably broken*:
at α=8 the repetition guardrail eventually fires (repetition 0.65), but the reversal is present
in earlier, locally fluent tokens. No token-level guardrail catches that. Only the monotonicity
and selectivity gates do.

---

## 6. Guardrail specification (scope-corrected)

The repetition guardrail from exp5c is **not** a validity check.

```
signal: token_id_repetition = 1 - unique(token_ids in window) / len(window)
window: last 48 generated tokens
threshold: 0.40
action: pause sequence, mark Reality `guardrailed`, surface banner
```

- **Detects:** repetition collapse (measured separation: clean 0.00–0.17 vs degenerate 0.75–0.88;
  5 TP / 0 FP on n=10).
- **Does not detect:** semantic drift, sign reversal, off-target contamination, factual error.
- **Known false-positive risk:** legitimate repetition (lists, code, tables, anaphora). Must be
  re-derived on code/list prompts before production (M12), and is disabled-by-policy for
  code-generation task types until then.
- **UI wording:** "The model started repeating itself." Never "this answer is invalid."

---

## 7. Selectivity battery (the fixed axes)

Each axis is `logsumexp(positive lexicon) − logsumexp(negative lexicon)` over the generated
tokens. Crude on purpose: cheap, deterministic, and applies to any model and any prompt.

Canonical axes (extend, never shrink): `risk`, `certainty`, `abstract–concrete`, `past–future`,
`positive–negative valence`, `technical–emotional`, `hedging`, `refusal`.

**Caveat that must travel with every selectivity number:** a lexicon probe measures *surface
production of words*, not the concept. A control that shifts reasoning without shifting the
lexicon will be scored as inert. This is why §8 exists and why selectivity gates *names*, not
*usefulness*.

---

## 8. Quality is out of scope, and that is a problem

Nothing in this protocol measures whether an intervention makes an answer **better**. Every
metric is a proxy shift. The brief forbids treating a changed distribution as an improvement, and
this protocol complies by never claiming it — but a commercial product must eventually claim
something.

Planned (T-1.12, blocking for any "better" copy):
- pairwise human preference, ≥200 comparisons per control, blind, with position randomisation;
- an LLM-judge arm as a cheap screen, never as the primary evidence;
- task-specific rubrics for ≥3 real task types;
- a **null control** (a random direction of equal norm) as the negative reference — if the
  control cannot beat a random direction, it is a texture, not a control.

The null-control comparison is the single most important test in the whole protocol and it does
not exist yet.

---

## 9. Re-validation triggers

Mandatory re-run of the full battery on: model revision change, adapter/runtime version change,
precision change, new layer in the envelope, changes to the probe battery, or any demotion
event. Results are stored as versioned `ControlCard` rows; the previous card is retained
(history is append-only, per ADR-007).
