# NOEMA — Research Register

Every claim below is tagged with a confidence level and an evidence pointer. Nothing is
included because it "sounds right".

Legend:
- **[MEASURED]** — I ran it in this workspace; JSON in `experiments/results/`.
- **[VERIFIED-DOC]** — confirmed by reading the upstream README/source, not by running it.
- **[EXTERNAL]** — published result, cited.
- **[UNKNOWN]** — not established; listed as an open question, not a fact.

---

## R1. Residual-stream steering works, and is the strongest control surface available

**[MEASURED]** `exp1_intervention_surfaces.json`

Contrastive steering vector at layer 8 of GPT-2 small, added via `forward_pre_hook` on
the decoder block (i.e. `h' = h + αv` on the residual stream entering the block).
Greedy decoding, 20 tokens, 6 contrast pairs ("collapse / stability" etc.).

| α | mean KL vs baseline | top-1 flips |
|---|---|---|
| 0.0 | 0.0000 | 0/20 |
| 2.0 | 0.0263 | 1/20 |
| 5.0 | 5.9903 | 19/20 |
| 10.0 | 7.1492 | 19/20 |
| 20.0 | 7.5205 | 19/20 |

Baseline: *" because it is unable to adapt to the new conditions."*
α=5: *" because of the lack of a stable, stable, stable, stable…"* (degenerate)
α=10: *" because of the lack of resources. The only way to survive is to starv…"*

**Reading:** the mechanism is real and monotone in effect size at low α, then saturates
and degenerates. α=0 reproduces the baseline exactly (KL 0.0000), which is a useful
regression test: any nonzero KL at α=0 indicates a bug in the hook.

**Conclusion:** ship it. This is the surface the product's controls stand on.

---

## R2. Attention-score intervention works mechanically but destroys output

**[MEASURED]** `exp1_intervention_surfaces.json`, `exp5_safe_envelope.json`

Implemented by replacing the `eager` entry in transformers'
`ALL_ATTENTION_FUNCTIONS` registry, adding a bias to pre-softmax scores on a selected key
span, then softmaxing.

| Intervention | mean KL | flips | output |
|---|---|---|---|
| none | 0.0000 | 0/20 | baseline (identical) |
| bias +3 on **all** keys | **3.9e-08** | 0/20 | baseline (identical) |
| bias +5 on tokens 1–3 | 5.3778 | 20/20 | `" reason reason reason reason…"` |
| bias +20 on tokens 1–3 | 11.1508 | 20/20 | `" reason reason reason reason…"` |

**Two findings, both important:**

1. **A uniform bias on all keys is a mathematical no-op.** Softmax is invariant to a
   constant added across the whole row, so the *only* difference is float rounding:
   measured KL **3.9e-08**, 0/20 flips, byte-identical output. This is the identity test
   passing at machine precision, not an effect. It also means "make the model attend more
   overall" is not a thing that can exist — any UI affordance implying it would be fake. (§10.1 compliance
   requires saying this out loud.)
2. **Spatially selective bias collapses the model into repetition immediately.** The
   transition from "no effect" to "catastrophic" is abrupt; there is no gentle middle.

**Conclusion:** keep the mechanism in the engine (Advanced/experimental, guardrailed).
Do **not** ship "click a word to emphasise it" as an everyday control in v1. That was
brief §4.1's flagship example and the evidence does not support it.

---

## R3. Steering reliability is poor, and it is not a GPT-2 artefact

**[MEASURED]** `exp3_dynamic_and_reliability.json`, `exp4_qwen_reliability.json`
**[EXTERNAL]** Tan et al., *Analyzing the Generalization and Reliability of Steering
Vectors*, NeurIPS 2024 (arXiv 2407.12404) — reports per-sample variance, "anti-steerability"
(≈50% of inputs in several datasets), and "steerability bias" driven by spurious tokens.

Same vector, same layer, 6 fixed prompts, α swept 0→16, scoring
`logsumexp(risk lexicon) − logsumexp(stability lexicon)` over the first 6 generated tokens.
Slope of that score against α is a per-prompt steerability measure.

**GPT-2 small, layer 8:**

| prompt (abbrev.) | slope | score range |
|---|---|---|
| The main reason a civilisation collapses is | **+0.061** | 1.61 |
| Historians disagree about why empires fall | −0.001 | 0.06 |
| In the long run, every complex society faces | −0.008 | 0.13 |
| The most underrated factor in the decline of nations is | **−0.044** | 0.93 |
| When a society stops investing in its future | +0.006 | 0.10 |
| The story of the Roman Empire suggests that civilisations | **+0.090** | 1.15 |

**3 of 6 prompts anti-steerable or inert.** Mean slope +0.017.

**Qwen2.5-0.5B-Instruct, layer 14** (chat model, modern architecture, GQA, 8 pairs):

| prompt (abbrev.) | slope | range |
|---|---|---|
| Should humanity colonise Mars? | +0.0052 | 3.64 |
| Why do civilisations disappear? | **−0.0088** | 1.40 |
| Give one reason empires fall. | **−0.0183** | 1.32 |
| What is the biggest risk to modern society? | +0.0593 | 4.61 |
| Describe the future of a declining nation | +0.0043 | 1.37 |

**2 of 5 anti-steerable; mean slope +0.008.** Effect magnitude varies ~3× across prompts
for the same vector.

**Conclusion:** this is the single most important constraint on the product. A steering
control **cannot** be presented as "this slider makes the model more X". It must be
presented as "this direction, which measured 0.61 mean effect across 6 validation prompts
on this model, with the following failure cases". Reliability is a per-control,
per-model, measured property that ships *with* the control. This is why the Capability
Registry stores measured scores and not booleans.

---

## R4. There is a hard degradation cliff, and it must be fenced

**[MEASURED]** `exp5_safe_envelope.json`, `exp5b_guardrail.json`, `exp5c_guardrail_thresholds.json`

Qwen2.5-0.5B-Instruct, single prompt, 24 greedy tokens, strength swept per layer:

| Layer | α=16 | α=48 | α=64 | α=96 |
|---|---|---|---|---|
| 6 | fluent | **whitespace collapse** | whitespace collapse | token salad |
| 20 | fluent | fluent | **repeated CJK tokens** | repeated CJK tokens |

Below ~α=16 output stays fluent. By α=64 the model emits long runs of a single foreign
token (`共产党共产党…`) or pure newlines. **This is not a gradient of "more of the
concept" — it is a phase change.**

**Guardrail, derived not guessed** (`exp5c`): the naive detector I wrote first (unique-word
ratio) missed the whitespace collapse entirely (0.92 unique words on `\n \n \n …`), and a
zlib-based ratio fired on 10/10 runs including clean baselines. Hand-labelling the 10 runs
and scoring candidate rules gives clean separation:

| signal | clean runs | degenerate runs |
|---|---|---|
| token-id repetition (1 − unique/total) | 0.00 – 0.17 | 0.75 – 0.88 |
| longest repeated subsequence coverage | 0.00 – 0.04 | 0.58 – 0.83 |

Rule `token_repetition ≥ 0.40` scores **5/5 true positives, 0 false positives** on this
sample. **Caveat: n=10, one model, one prompt.** This is a threshold *proposal*; Phase 1
requires re-derivation on ≥200 runs, ≥3 models, 2 decoding settings before the UI claims
protection from it.

---

## R5. KV-cache invalidation is the correctness core of branching

**[MEASURED]** `exp2_branch_contracts.json` and `exp2_branch_contracts.py` (the harness)

Three contracts tested with greedy decoding, GPT-2 small, fork after 12 tokens, 10 tokens
after the fork.

**Contract A — change affects only the future: cache reuse is SOUND.**

| path | tokens |
|---|---|
| cached fork (α=8→0 at fork) | `[780, 286, 262, 3092, 286, 4133, 13, 383, …]` |
| from-scratch replay of same config | `[780, 286, 262, 3092, 286, 4133, 13, 383, …]` |

`match = true`. Forking with cache reuse is correct when the edit cannot affect cached
positions.

**Contract B — change is retroactive: cache reuse is SILENTLY WRONG.**

| path | first tokens | text |
|---|---|---|
| cached (naive reuse) | `[780, 286, 262, 3092, …]` | " because **of the lack of resources**. The only way to survive is to have a large population…" |
| recompute (correct) | `[780, 340, 318, 5906, …]` | " because **it is unable to cope with the loss of its own resources**. The loss of resources is the main reason" |

`cached_equals_recompute = false`.

**Why this is the most dangerous bug in the whole product:** both outputs are fluent,
confident and plausible. Nothing about the wrong one looks wrong. A user would fork their
trajectory, change the configuration, and be handed a response generated under the *old*
configuration while the UI told them it was the *new* one. Their saved Reality would then
carry false provenance — the exact opposite of §10.3.

This is why the Intervention Compiler (see `TECHNICAL_ARCHITECTURE.md` §4) exists and why
it is not optional. Rule: **an edit may reuse cached state only if its affected token
range is strictly after the cached range, at every layer it touches.**

**Contract C — position scope changes outcomes.** Same vector, same layer, same α; applying
to the last position only vs all positions gave different behaviour at the margin, and a
`positions="prompt"` spec applied during cached decoding is a **silent no-op** because the
prompt is never re-encoded. The spec format therefore must distinguish "applies at prefill"
from "applies every step".

**Cost** (CPU, GPT-2 small, 34-token sequences): full regeneration 1.13 s vs cached fork
0.45 s → **2.5× speedup**. On batched GPU serving this ratio changes completely (batched
prefill is far cheaper relative to decode), so this number is *indicative of the existence
of a win, not its size*. Must be re-measured on target hardware.

---

## R6. Mid-generation steering is honest and cheap

**[MEASURED]** `exp3_dynamic_and_reliability.json` (Q1, Q3)

α switched 0→14 after token 8 of 20:

- tokens 0–7: **bit-identical** to the unsteered baseline ✓
- tokens 8+: diverged from baseline, **first visible divergence at index 14**
- final text differed from a run that was steered at α=14 from token 0

**Reading:** the claim "already-generated text is unchanged" is true and verifiable. But
the claim "the effect appears immediately" is **false** — there was a 6-token lag between
the intervention and the first changed token. The UI must not promise instantaneous
response.

Overhead: 53.8 ms/token baseline vs 54.5 ms/token steered (**+1.3 %**) on CPU with hooks
re-attached every step (worst case). This over-states engineering cost (production
attaches once) and under-states the real serving cost (interventions can forbid fused or
paged attention kernels). Both directions must be measured on vLLM before any performance
promise.

---

## R7. NNsight has a first-class vLLM backend with mid-generation intervention

**[VERIFIED-DOC]** nnsight.net/features/15_vllm_support, NNsight 0.6 release notes
**[UNKNOWN]** its overhead under NOEMA's access pattern; not benchmarked here (no GPU).

Confirmed from documentation:
- `VLLM` wrapper around a real vLLM engine; module envoys expose `transformer.h[...]`, `lm_head`.
- `vllm.logits` and `vllm.samples` exposed as wrapper-only attributes — logit-space
  intervention *and* observation.
- `tracer.iter[slice]` runs intervention code on specific generation steps — this is the
  primitive that makes NOEMA's per-step schedules implementable on a serving engine.
- `mode="async"` with `AsyncLLM` and real-time token streaming.
- `tracer.cache()` for dense per-layer capture.
- Tensor-parallel-aware: intervention code sees gathered full tensors, writes re-sharded.
- **Caveat documented by them:** vLLM runs in `torch.inference_mode()`, module outputs are
  read-only — you must clone, mutate, reassign. A naive `+=` in-place will fail or be
  silently dropped.

**Why this matters:** it means NOEMA does not need to build a serving runtime. The
scheduled-intervention primitive already exists. This is the single biggest de-risking
finding in the report.

---

## R8. IBM vLLM-Hook (MIA) is the strongest production candidate, with hard gates

**[VERIFIED-DOC]** github.com/IBM/vLLM-Hook README (fetched 2026-11-18), arXiv 2603.06588

| Fact | Detail |
|---|---|
| Version pairing | vLLM **0.32.0** + torch 2.13.0, Python 3.11–3.14 |
| Runner | requires vLLM **V2 model runner** |
| CUDA graphs | **kept** during capture and steering (big deal — most hooking breaks them) |
| Steering cost | **+3.7 % to +5.6 % TPOT** vs native vLLM, measured at 1–16 req/s |
| Capture cost | hidden states +4.9–6.4 %, Q/K +6.7–8.4 % |
| Saturation | capture saturates at 32 req/s; steering holds to 64 req/s (+5.2 %) |
| Deployment | offline `MiaLLM` **and** served `vllm serve` + `MiaClient` (multi-client, shared engine) |
| Parallelism | TP>1 supported for capture_hs/capture_qk/steer; **PP not supported**; Q/K `score` capture requires TP=1 |
| Hardware | Linux + CUDA 13 driver, validated on H100 80 GB |
| Memory | reserves a **4 GiB capture aperture outside** `gpu_memory_utilization` (`MIA_APERTURE_GPU_BYTES` to shrink) |
| License | Apache-2.0 |
| Risk | plugin registers globally in its env — needs a dedicated environment; must pin vLLM version |

**Conclusion:** this is the runtime NOEMA's production tier should target. It also sets a
hard commercial constraint: production needs an H100-class card and a pinned environment.
That is a real cost input for pricing (§11) and it is deliberately not hand-waved.

---

## R9. SAE feature intervention is the weakest available surface — deprioritise

**[EXTERNAL]** AxBench (Wu et al., arXiv 2501.17148): overall steering score — prompting
**0.894**, SFT 0.676, LoRA 0.615, ReFT-r1 competitive, DiffMean 0.239, **vanilla SAE 0.165**.
Concept detection AUROC: DiffMean 0.942, linear probe 0.940, **vanilla SAE 0.695**.
**[EXTERNAL]** *Use SAEs to Discover Unknown Concepts, Not to Act on Known Concepts*
(arXiv 2506.23845): the negative results are all in *acting on known* concepts; SAE value
is in *discovery of unknown* concepts.
**[EXTERNAL]** A 2026 follow-up reports SAEs approaching LoRA on AxBench when features are
selected by a *supervised* pipeline — which reintroduces the labelled data the pipeline was
supposed to avoid. **[UNKNOWN]** whether that holds outside AxBench.

**Conclusion:** cut SAE-based *everyday* controls from the roadmap. Keep SAE machinery only
for Phase 7+ **feature discovery** (suggesting new candidate directions for the validation
pipeline to test), which is where the evidence says it earns its keep. This frees
significant engineering budget for fan-out and validation, where the evidence is positive.

---

## R10. Framework capability matrix

Mix of **[VERIFIED-DOC]** (read the source/README) and **[MEASURED]** where noted.

| | TransformerLens | NNsight | SAELens | vLLM-Hook (MIA) | Plain HF |
|---|---|---|---|---|---|
| License | MIT | MIT | MIT | Apache-2.0 | Apache-2.0 |
| Stars / last push | 4.1k / 2026-11-17 | 1.2k / 2026-11-17 | 1.6k / 2026-11-13 | 172 / 2026-11-17 | 169k / 2026-11-18 |
| Residual stream read/write | Yes (hooks, `run_with_cache`) | Yes | via model | **Yes** | Yes (raw hooks) |
| Attention pattern access | Yes, first-class | Yes | no | **Yes** (Q/K capture) | only by patching the attn fn |
| Per-head intervention | Yes | Yes | no | partial | manual |
| Mid-generation (per-step) | manual loop | **`tracer.iter[slice]`** | no | via config probes | manual loop |
| Production serving | no | **vLLM backend** | no | **yes, CUDA graphs kept** | no |
| Speed | slow (research) | fast (vLLM) | n/a | **fast (few % overhead)** | baseline |
| Architecture coverage | 140+ families (v4 `TransformerBridge`) | any PyTorch | any w/ activations | vLLM models | all HF |
| Best role in NOEMA | **dev + exactness oracle** | **prod adapter via vLLM** | discovery only | **prod alternative** | **reference baseline** |

**[MEASURED]** transformer-lens v4 (Nov 2026) **removed** `HookedTransformer.from_pretrained`;
`TransformerBridge.boot_transformers` is the supported path and preserves raw HF numerics
(legacy HookedTransformer folded LayerNorm). Any tutorial or internal doc that still says
`HookedTransformer.from_pretrained` is stale — I hit this and it is a common trap.

**Runtime choice (ADR-003):** three backends behind one interface, not one backend for
everything. HF+raw hooks for exactness and CI; NNsight/vLLM for product serving; MIA as the
high-throughput alternative once a GPU is available to validate it. TransformerLens only
where its named-activation ergonomics save time, never on a latency path.

---

## R11. Model candidates and licences

**[VERIFIED-DOC]** HF Hub API, fetched 2026-11-18.

| Model | Licence | Gated | Verified in sandbox |
|---|---|---|---|
| GPT-2 small | MIT | no | **Yes** — 12 L, 12 heads, 768 d; 0.78 s / 16 tokens CPU |
| Qwen2.5-0.5B-Instruct | **Apache-2.0** | no | **Yes** — 24 L, 14 heads, 2 KV heads, 896 d; 6.5 s / 40 tokens bf16 CPU |
| Qwen3-4B | **Apache-2.0** | no | not run (needs GPU) |
| OLMo-3-7B-Instruct | **Apache-2.0** | no | not run |
| Gemma 3 4B IT | **Gemma terms** (custom, gated, manual acceptance) | yes | not run |
| Pythia | Apache-2.0 | no | not run — kept for research, too weak for product |

**Decision (ADR-004):** primary product family **Qwen** (Apache-2.0, no gate, strong
tooling, MIA lists `Qwen2-1.5B-Instruct` as a validated config). Secondary **OLMo** for
fully-open provenance. **Gemma is excluded from the core path** until legal review — its
licence is not a standard OSI licence and gating adds onboarding friction. Pythia is a
research instrument only.

---

## R12. Sandbox capability findings (methodology transparency)

**[MEASURED]** this workspace: 2 vCPU (Xeon 2.60 GHz), ~2 GB RAM, **no GPU**, Debian 13,
Python 3.13, torch 2.15.0+cpu, transformers 5.23.0, network available.

Consequences for the evidence above:
- All experiments are **CPU, fp32 or bf16, sequence ≤ 40 tokens**. Nothing here is a
  throughput claim.
- GPT-2 small in fp32 fits comfortably; Qwen2.5-0.5B in bf16 fits with ~800 MB headroom.
  Anything ≥1.5B is not testable here.
- Therefore: **architectural questions are settled; product-quality questions are not.**
  Per-token latency on a GTX 1650 or an H100 is unknown and must be measured in Phase 1.

Three implementation traps I hit and resolved, recorded because they will recur:
1. `register_forward_pre_hook(..., with_kwargs=True)` must return `None` or
   `(new_args_tuple, new_kwargs_dict)` — returning a bare tensor tuple raises `RuntimeError`.
2. `ALL_ATTENTION_FUNCTIONS["eager"]` is **not** in the registry by default; model code
   passes `eager_attention_forward` as the `get_interface` *default*. Restoring with
   `register("eager", None)` breaks all subsequent forwards; `pop()` raises `KeyError`
   because `register` writes the class-level dict while `pop` touches the instance dict.
   Correct restore edits `_global_mapping` directly (verified: `restore_clean = true`).
3. In transformers v5, `apply_chat_template(..., return_tensors="pt")` returns a
   `BatchEncoding`; `.shape` raises. Use `return_dict=True` and index `["input_ids"]`.

---

# Phase 0.5 additions (R13–R18)

Appended rather than merged, so the Phase 0 record above stays intact. Two Phase 0 entries are
annotated where they are now known to be imprecise: **R2** (attention span was mislabelled; see
R13) and **R3** (the estimator overstates effects; see R15). Everything else stands.

## R13. Attention bias creates a token echo, not a generic collapse **[MEASURED]**

`exp6_attention_span_audit.json`. Prompt tokenises to
`0 'The', 1 ' main', 2 ' reason', 3 ' a', 4 ' civilisation', 5 ' collapses', 6 ' is'`.
Phase 0's exp1 labelled span `(1,3)` as "civilisation" — **it was " main reason"**. Corrected:

| bias span | output |
|---|---|
| (1,3) " main reason" | `" reason reason reason reason…"` |
| (4,5) " civilisation" | `" civilisation civilisation…"` |
| (5,6) " collapses" | `" the 6/1\n\n\n\n…"` |
| (6,7) " is" | `" is is is is…"` |
| (0,7) whole prompt | `" because it is because it is…"` |
| (4,5) bias **0.1** | KL 5.03, divergent by step 8 |

**Mechanism:** the biased token becomes the attractor and the model echoes it. **Correction to
Phase 0:** prompt-selective bias is *not* safer than span-selective bias (span (5,6) broke the
output entirely), and small bias does not buy safety — it buys a delay. Product decision
unchanged (experimental only).

## R14. Sensitivity floor exists for residual steering; not for attention **[MEASURED]**

`exp7_decoding_sensitivity.json`. Residual α ∈ {0.001, 0.01, 0.05} produce output **bit-identical
to baseline**. α=1 diverges at step 9; α=4 at step 1. So greedy decoding is threshold-like but
**not chaotic** for this site, and there is a genuine floor below which an intervention is a no-op
(the right regression test for CN-1). An attention bias of 0.1, by contrast, does change output.
The floor is **site- and model-specific** and must not be assumed.

## R15. The Phase 0 reliability estimator overstated effects ~8× **[MEASURED, METHOD CORRECTION]**

`exp7b_sampled_dose_response.json`.

| estimator | slope | effect at α=8 |
|---|---|---|
| greedy single path | 0.240 | 1.602 nats |
| sampled mean, 8 seeds | 0.029 | 0.285 nats (SD ≈ 0.9) |

Two separate defects: (i) `generate()['scores']` is **post-processor** (measured min −inf,
max −91.5) and produced `NaN` — never use it for effect measurement; (ii) a single greedy path
drags the mean by whatever early argmax flip occurred. **Correction:** R3's *count*
("3/6 anti-steerable") is rejection-grade and its *statistic* is superseded. R3's *conclusion*
(controls cannot be blanket-certified) is unchanged and, if anything, strengthened: the seed SD is
3× the entire α-driven effect.

## R16. Composition can be additive **[MEASURED, CORRECTS PHASE 0]**

`exp8_composition_and_fanout.json`. risk@L6 + certainty@L10, α=4 each:
combined risk effect **0.819** vs sum of individuals **0.809** → additive. A+B == B+A exactly
(writes at different layers commute). An opposing pair at the same layer → **−0.0** (exact
cancellation).

**Correction:** Phase 0 asserted "the result is never additive". That is unjustified. The
defensible product rule is narrower and still sufficient: *combination may add, cancel, or
contaminate; therefore every combination ships as an unmeasured experiment.* ADR-012.

## R17. Control selectivity is per-vector and must be measured per control **[MEASURED]**

`exp9_cross_contamination.json`. `selectivity = |target| / (|target| + mean|off-target|)`.

| vector | selectivity range | note |
|---|---|---|
| risk@L10 | 0.87–0.88 | stable across α |
| technical@L6 | 0.80 → **0.35** | collapses at α=8 |
| risk@L6 | 0.51–0.67 | the −0.78 contamination seen in exp8 |
| certainty@L6 | 0.40–0.43 | poor |

**Most important observation in the audit:** `technical@L6` at α=8 **reverses its own target**
(−0.426) while risk moves +1.55, and the text is *locally fluent*. The repetition guardrail
eventually fires (repetition 0.65) but only after several fluent, semantically-wrong tokens.
**A control can be wrong before it is detectably broken.** Gate: selectivity ≥0.60 for a
plain-language name (ADR-014).

## R18. `layer` is an insufficient intervention identifier **[MEASURED, SPEC DEFECT]**

`exp10_nnsight_verify.json`, `exp10b_adapter_alignment.json` (nnsight **0.8.2**).

| comparison | max abs Δlogit |
|---|---|
| baselines (HF vs NNsight, no intervention) | **0.0** |
| NNsight `h[6].output` (resid_post) vs raw pre-hook L7 (resid_pre) | **0.0** |
| NNsight `h[6].output` vs raw pre-hook L6 | 0.9347 |

`resid_post(6) ≡ resid_pre(7)`. So "layer 6" is ambiguous by one block, and a spec recording only
a layer index produces different text on different adapters under a configuration that claims to
be identical. **`target.stream` is now mandatory** (ADR-013) and CN-1 (cross-adapter equivalence)
is a release gate. Also verified: NNsight reads and writes residual activations on CPU;
`tracer.iter[:5]` saved only **1** tensor, so per-step semantics remain **unproven** (T-B5).
