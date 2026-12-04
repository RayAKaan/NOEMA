# NOEMA — Inference Control Specification

The contract between "what a user asked for" and "what the model actually does".
Everything in this file is either **[MEASURED]** in this workspace or explicitly marked
otherwise. Nothing here is a capability guess.

---

## 1. The taxonomy rule (§10.1 compliance)

Every intervention declares **one** `kind`, and the kind determines the code path, the
capability check, and the UI wording. Mixing these up is the failure mode the brief calls
out, and it is easy to do accidentally:

| kind | What changes | Where | Is it "activation steering"? |
|---|---|---|---|
| `sampling` | sampling parameters only | sampler | **No** |
| `prompt` | the token sequence | tokenizer | **No** — this is ordinary prompt restructuring |
| `logit_bias` | `z' = z + Δz` | logits processor | **No** |
| `activation_steer` | `h' = h + αv` | residual stream, per layer | **Yes** |
| `activation_ablate` | `h' = h ⊙ m` (zero a dim/subspace) | residual stream | Yes |
| `attention_score_bias` | `scores' = scores + b(span, heads)` pre-softmax | attention | **No** — different surface |
| `attention_pattern_override` | replace post-softmax probs | attention | No |
| `feature_steer` | SAE encode → edit latents → decode | SAE site | Yes (deferred; see R9) |

Two facts worth internalising because they invalidate common UI ideas:

- **A uniform bias across all keys is a mathematical no-op** — softmax is shift-invariant.
  Measured: bias +3 on all keys produced KL **0.0000** and zero flips (`exp1`).
- **`positions="prompt"` under KV-cached decoding applies at prefill only.** If the
  implementation assumes "runs every step", it silently never runs. This is a
  spec-format issue, not an implementation detail (§2.3).

---

## 2. The intervention specification (wire format)

Versioned, JSON-Schema-validated, hash-addressed. `intervention_id = sha256(canonical_json
with version)`, so a Reality can reference interventions symbolically or embed them.

```jsonc
{
  "spec_version": "1.0",
  "id": "sha256:…",                  // computed, not supplied
  "label": "Critical perspective, mid",
  "kind": "activation_steer",
  "target": {
    "model_family": "qwen2",
    "layers": [14],
    "stream": "resid_pre",           // resid_pre | resid_post | attn_out | mlp_out
    "positions": {                    // see 2.3
      "scope": "generated",          // all | prompt | generated | last | span
      "span": null,                  // [start,end) token indices when scope="span"
      "applies_at": "every_step"     // every_step | prefill_only
    }
  },
  "params": {
    "vector_ref": "vec:critical:qwen2.5-0.5b:L14:v3",   // or inline "vector"
    "alpha": 0.35                      // in units of ‖h‖ at that layer; see 2.2
  },
  "schedule": null,                    // see 2.4
  "guardrails": { "max_repeat_ratio": 0.4, "on_trip": "pause" },
  "provenance": {
    "source": "caa_contrastive",
    "pairs_file": "vec/critical_pairs.v1.jsonl",
    "extraction_layer": 14,
    "extraction_revision": "qwen2.5-0.5b-instruct@2025-01",
    "validation_run": "val/uuid…"
  }
}
```

### 2.1 Why vectors are referenced, not inlined, by default
A steering vector for a 24-layer, 896-dim model is trivial; for a 7B model at
`d_model=3584` it is 14 KB fp32. Inlining is fine. But **referenced vectors carry their
provenance**, and provenance is what makes a control defensible. Inline is allowed for
experiments; the store keeps the hash either way.

### 2.2 α in normalised units
Raw α is meaningless across models and layers (measured `‖Δh‖` differs by orders of
magnitude). Spec α is **relative to the mean residual norm at that layer**, computed once
per model during registration and stored in the Capability Registry:

```
α_raw = α_spec × E[‖h_L‖₂]        # over a reference prompt set, per layer
```

This is a NOEMA-specific convention. It exists so that "mid" means roughly the same thing
on two models. It is **not** a guarantee of equivalent behavioural effect — R3 says effect
is prompt-dependent. It only keeps the numbers in a sane range.

### 2.3 Position scope — the four cases and their real semantics

| scope | prefill | each decode step | notes |
|---|---|---|---|
| `all` | all prompt tokens | the new token | |
| `prompt` | all prompt tokens | nothing | **no-op after prefill**; must be labelled `prefill_only` |
| `generated` | nothing | the new token | the correct default for live steering |
| `last` | last prompt token | the new token | |
| `span` | tokens `[s,e)` | nothing | only meaningful with `prefill_only` |

Measured (R5 Contract C): same vector/layer/α, `last` vs `all` gave different behaviour;
a `prompt`-scoped spec during cached decoding does nothing at all. The compiler must
translate scope into a concrete position mask at each step and record it in provenance.

### 2.4 Schedules
`s(t) = f(t, h(t), G)` from brief §4.5, restricted to what is safely implementable:

```jsonc
"schedule": {
  "type": "step_piecewise",           // supported: step_piecewise | token_class | state_gated
  "segments": [
    {"from_step": 0,  "to_step": 40,  "alpha": 0.0},
    {"from_step": 40, "to_step": null, "alpha": 0.35}
  ]
}
```

Supported now or in Phase 5:
- `step_piecewise` — coefficient by decode-step index. **Verified** (`exp3`: switching at
  step 8 left tokens 0–7 bit-identical).
- `token_class` — e.g. only while the model is inside a quoted span or list.
- `state_gated` — gated on a cheap function of the current state (e.g. repetition ratio
  tripping a guardrail, or logit margin < τ). Gate inputs are restricted to quantities
  computable without a second forward pass.

Not supported, and must not be advertised: arbitrary Python callbacks over hidden states
(no isolation, no reproducibility), and gradient-based dynamic control (no training loop on
the serving path).

**Honesty note (R6):** a schedule changes *future* tokens only, and the observable effect
lagged the intervention by 6 tokens in the measured case. Schedules must not be described
as instantaneous.

---

## 3. Mechanism reference implementations

All four below are implemented in `experiments/lab/hooks.py` and exercised by
`exp1_intervention_surfaces.py`. They are prototypes, not production code, but the
attachment points are real.

### 3.1 `activation_steer` — residual stream (verified)
```python
h = block.register_forward_pre_hook(..., with_kwargs=True)   # reads/writes resid_pre
new = h.clone()
new[:, mask, :] = new[:, mask, :] + alpha * v.to(h.dtype)
```
Contract discovered: with `with_kwargs=True` the hook must return `None` **or**
`(new_args_tuple, new_kwargs_dict)`. A bare tensor tuple raises `RuntimeError`.

### 3.2 `attention_score_bias` — pre-softmax (verified, dangerous)
Patch the `eager` attention implementation in transformers' `ALL_ATTENTION_FUNCTIONS`
registry; add bias to `scores` before `softmax`. Results in R2. Restoring the registry is
subtle — see R12 finding 2 — and the patch is **process-global**, which is why production
uses a runtime with per-request intervention support rather than this patch.

### 3.3 `logit_bias` — post-forward (verified)
A standard HF `LogitsProcessor`. Fully reliable, trivially schedulable
(`active_steps=(0,3)` measured working), and correctly classified as *not* an internal
activation intervention. Useful product control for "avoid these words", and a good
teacher for users learning the taxonomy.

### 3.4 `activation_ablate` — directional ablation (design)
`h' = h − (h·v̂)v̂` removes a direction rather than adding one. Same attachment point as
steering, same invalidation rules, usually better-behaved at high strength because it
cannot push the norm up. Implement in Phase 1; not yet measured here.

---

## 4. Capability requirements (what an adapter MUST report)

An adapter that cannot answer these cannot be registered. Values are **measured per
(model, runtime, revision, precision)** and stored with a timestamp and a validation run id.

| Capability | Type | Notes |
|---|---|---|
| `resid_steer` | `{layers: [...], streams: [...], max_alpha_tested}` | measured safe envelope, not a boolean |
| `attn_score_bias` | `{layers, heads, requires: "eager_impl"}` | |
| `attn_capture` | `{layers, granularity: "probs"|"qk"}` | |
| `logit_bias` | `true` | universal |
| `per_step_schedule` | `bool` | needs an engine with per-step hooks |
| `mid_gen_streaming` | `bool` | can tokens stream while interventions are live |
| `kv_checkpoint` | `{method, max_checkpoints}` | |
| `kv_reuse_after_edit` | `{"future_only": true, "retroactive": false}` | **the R5 contract, per adapter** |
| `degeneration_guardrail` | `{signal, threshold, sample_size}` | from R4 |
| `measured_overhead` | `{tokens_per_s, p50/p95 latency, at_batch}` | |
| `precision` | e.g. `bf16` | part of reproducibility key |

**UI rule (hard):** if a capability is absent or `false`, the corresponding control is not
rendered. If a capability is `experimental`, it renders only in Advanced with a warning
badge. There is no code path that renders a control whose mechanism is unimplemented —
enforced by generating the control list from the registry rather than hand-writing it.

---

## 5. Intervention Compiler — validity and invalidation

The compiler is the moat (see `TECHNICAL_ARCHITECTURE.md` §4). Inputs: a parent execution
state (with its cached token range and the interventions active over that range) and a
requested change. Output: a **plan**.

```
plan = compile(parent_state, new_config)

For each layer L touched by the new or old configuration:
    affected_range_L = union of position masks of all interventions at L
                      (old config ∩ cached range) ∪ (new config ∩ cached range)

if any affected_range_L ≠ ∅:
    → RECOMPUTE from min(affected_range)     # may be 0 = full prefill
else:
    → REUSE (continue from cached state)
```

Plus validity gates, in order — first failure wins:

1. **Model identity** — same family, revision, tokenizer hash. Else `reject`.
2. **Runtime support** — every intervention kind present in `capability.adapter`. Else `reject`.
3. **Precision match** — cached state is only reusable at identical dtype. Else `recompute`.
4. **Position analysis** — the R5 rule above. Else `recompute`.
5. **Guardrail binding** — synthesise the degeneration tripwire from R4 for this model.
6. **Cost estimate** — tokens to recompute, seconds at measured rate, tells the UI.

**Measured justification for step 4** (`exp2` Contract B): reusing a cache across a
retroactive edit produced fluent text generated under the *old* configuration while
claiming the new one. `cached_equals_recompute = false`. Both texts are plausible; only the
compiler distinguishes them.

### 5.1 Composition (Phase 6) is a separate, explicit step
Combining specs is **not** concatenation and **not** summation. The compiler:
- deduplicates identical intervention hashes;
- flags contradictions (same layer/position/kinds with opposing directions → `conflict`);
- flags instability (combined measured α beyond the validated envelope → `warn:
  outside_validated_range`);
- requires `recompute` for the whole affected range (composition changes the past by
  definition);
- marks the result `effect: "unmeasured"` until a validation run attaches numbers.

The UI shows a combined configuration as *a new experiment* with an unknown outcome. It
never displays the sum of two effect estimates.

---

## 6. Validation catalogue — each control ships with evidence

A control is a **versioned artefact with a validation record**, not a row in a menu.

```
ControlCard {
  id, label, kind, params
  model, revision, layer
  effect_estimate:    mean and distribution of the dose-response slope
  reliability:        fraction of prompts with slope > 0 (and its n)
  failure_modes:      e.g. "no effect on 2/6 prompts", "degenerates above α=48"
  safe_envelope:      {max_alpha: 48, onset: 64, signal: "token_repetition>=0.4"}
  measured_overhead:  ms/token at batch=1 and batch=N
  guardrail:          {signal, threshold, sample_size, false_positive_rate}
  raw:                link to experiment JSON for every claim above
}
```

**Shipping gate (Phase 1 acceptance):** a control appears in Everyday only if all of:
1. `reliability.n ≥ 20` prompts spanning ≥ 3 task types;
2. slope > 0 on ≥ 70 % of prompts;
3. measured safe envelope with no degeneration inside it;
4. overhead measured on target hardware;
5. a human-readable failure description exists.

Anything failing this is Advanced or absent. This gate is the mechanism that prevents the
brief's §4.7 controls from being shipped on vibes.

---

## 7. Reproducibility contract (§10.3 compliance)

A Reality records everything needed to *re-create* a generation, and states honestly what
cannot be re-created.

| Recorded | Effect on replay |
|---|---|
| model id + revision (commit or HF revision hash) | exact weights |
| tokenizer hash | exact tokenisation |
| runtime name + version + adapter version | exact kernels |
| dtype / precision | exact numerics class |
| sampling params (temperature, top_p, top_k, seed, sampler impl) | exact for greedy; equivalent for seeded sampling |
| intervention specs (hashes) + vector hashes + resolved masks | exact interventions |
| position masks resolved to concrete indices | removes any ambiguity about scope |
| hardware class (GPU name, driver, CUDA, cuDNN) | **informs**, does not guarantee |

**Promised:** same hardware + same versions + greedy decoding + no dynamic schedule ⇒
identical tokens. **Promised:** different hardware or non-greedy sampling ⇒ *not* bitwise
identical; the UI shows "configuration identical, output may differ". **Never promised:**
bitwise equality across GPUs, kernels, batch sizes or tensor-parallel degrees.

---

## 8. Benchmarking obligations (before any performance claim)

Per §10.6, the following must be measured on the target GPU before it appears in any
product copy, pricing page, or README:

1. baseline generation (tokens/s, p50/p95 latency) at batch 1, 4, 16
2. + single `activation_steer`
3. + multi-layer (2 and 4 specs)
4. + per-step schedule
5. + activation capture enabled (dense vs sparse)
6. + branch continuation (reuse vs recompute), and the actual reuse hit ratio
7. concurrent users (1, 4, 16) with mixed intervention regimes
8. degeneration-guardrail false-positive rate on production-like traffic

`BENCHMARKS.md` holds the numbers and `experiments/results/*.json` the raw data. Until
then, this document reports only CPU figures explicitly labelled as indicative.
