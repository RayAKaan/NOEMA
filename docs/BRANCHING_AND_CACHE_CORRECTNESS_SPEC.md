# NOEMA — Branching and Cache Correctness Specification

**Status:** normative. This document defines when cached execution state may be reused.
Implementations that disagree with it are wrong, regardless of how plausible their output looks.

**Evidence:** exp2 (Contracts A/B/C), exp10b (adapter alignment), exp3 Q1 (prefix identity).
Every rule below is either measured or is the minimal consequence of a measured rule.

---

## 1. The problem in one paragraph

A language model's decode step depends on every token before it, and on the interventions
applied at every earlier step. If you change anything that influenced an earlier token, every
cached key/value tensor from that point onward describes a computation that no longer reflects
the configuration you are claiming. Reusing it produces text that is fluent, confident, and
attributable to a configuration that was never actually run. Measured: exp2 Contract B produced
`" because of the lack of resources. The only way to survive is to have a large population…"`
from a stale cache, while the correct recomputation produced
`" because it is unable to cope with the loss of its own resources…"`. Both are plausible. Only
provenance distinguishes them.

---

## 2. What "execution state" actually consists of

A fork needs more than the KV cache. Complete enumeration, with what each element means for
reuse:

| # | Element | Where it lives | Invalidates reuse if changed? |
|---|---|---|---|
| 1 | **Token ids** (prompt + generated) | always reconstructible from the Reality record | no (it *is* the input) |
| 2 | **KV cache** per layer (`k`,`v`) | runtime memory / checkpoint store | **yes if inconsistent with 3–7** |
| 3 | **Attention mask** (padding, sliding window, document boundaries) | runtime | yes |
| 4 | **Position ids** (RoPE/ALiBi phase) | runtime | yes — off-by-one silently rotates attention |
| 5 | **Model weights + revision** | weights | yes — must be identical |
| 6 | **Tokenizer + revision** | config | yes — different tokens = different everything |
| 7 | **Precision / dtype** of the cache | runtime | yes (bf16 cache + fp32 compute ≠ fp32 cache) |
| 8 | **Active intervention spec + resolved masks** per layer per step | reality config | **yes — this is the main case** |
| 9 | **Sampler RNG state** | sampler | yes for *exact* continuation under sampling; irrelevant under greedy |
| 10 | **Generation params** (temp, top_p, top_k, repetition penalties) | config | yes for future tokens; **not** for cached KV |
| 11 | **Runtime identity + version** | adapter | yes for exactness claims, no for reuse validity |
| 12 | **Batch composition** (other sequences in the batch) | scheduler | **no for correctness**, yes for numerics (kernel tiling can change reduction order) |
| 13 | **Guardrail state** (rolling repetition window) | coordinator | no for cache; yes for behaviour |

Two traps this table exists to prevent:

- **#4 position ids.** Easy to forget when *extending* a prefix rather than restarting. A
  fork that re-prefills without restoring position offsets produces locally plausible, globally
  wrong attention.
- **#12 batch composition.** Two runs with identical configurations can differ because a
  different batch size selected a different kernel. This is why exactness is promised *per
  runtime and hardware class*, never across them (§7).

---

## 3. The four branch operations (from brief §3.4), resolved

### 3.1 Branch from the initial prompt
Fresh state. No cache to validate. Cost: full prefill + decode. **Always correct.**
`plan = Recompute(from_token = 0, reason = "fresh_root")`.

### 3.2 Branch from a completed response (new turn or re-run)
Append a new turn, or re-run the last turn under a new configuration.
- Change affects only tokens **after** the parent's end → reuse permitted.
- Change affects **any** cached token → recompute from that token.

### 3.3 Branch from a partial generation — the signature operation, two distinct cases

**(a) Fork-forward (cheap, common).** Stop at absolute token index *k*. New configuration's
position scope begins at *k* (`scope: generated`, `applies_at: every_step`).
→ `Reuse(from_token = k)`. Verified: exp3 Q1 — switching α 0→14 at step 8 left tokens 0–7
**bit-identical** to the unsteered baseline, and `first_divergence_index = 14`.

**(b) Fork-and-revise (expensive, equally natural).** Stop at *k*. The new configuration differs
in any intervention whose mask covers `[0, k)` — including **removing** an intervention that was
active.
→ `Recompute(from_token = min(dirty))`, which is often 0. Verified: exp2 Contract B.

Users will ask for (b) constantly — *"show me what it would have said without the steering"* is
the most natural question in the paradigm. It must recompute, and the UI must say so.

### 3.4 Branch from a saved checkpoint
Restore KV at token *k* and continue.
- Greedy: exact, provided #1–#9 identical.
- Sampled: requires RNG state in the checkpoint, else the continuation is
  `config_equivalent`, not `exact`.
- Checkpoints are evictable; an evicted checkpoint means `Recompute`, recorded as such — never a
  silent approximation.

---

## 4. The invalidation rule (normative)

```
INPUT:  parent_state S, requested configuration C_new
OUTPUT: Plan = Reuse(k) | Recompute(j, reason) | Reject(reason) | Warn(plan)

let T = S.cached_token_count            # tokens 0..T-1 are cached
let layers = keys(S.active_specs) ∪ keys(C_new.specs)

# 0. Hard gates
if C_new.model_revision  != S.model_revision  -> Reject("model_revision")
if C_new.tokenizer_hash  != S.tokenizer_hash  -> Reject("tokenizer")
if C_new.stream_point    not in adapter.mapping -> Reject("unsupported_stream")
if any spec.kind unsupported for adapter       -> Reject("unsupported_kind")

# 1. Precision
if C_new.precision != S.precision -> Recompute(0, "precision_changed")

# 2. Position-level dirty analysis — per layer, per stream point
dirty = ∅
for L in layers:
  for stream in {resid_pre, resid_post, attn_out, mlp_out, attn_scores}:
    old_mask = positions_of(S.active_specs[L][stream]) ∩ [0,T)
    new_mask = positions_of(C_new.specs[L][stream])    ∩ [0,T)
    # Removal counts as dirtiness, exactly like addition:
    if old_mask ∪ new_mask ≠ ∅:
        dirty ∪= { L: min(old_mask ∪ new_mask) }

# 3. Schedules: a spec that is step-indexed and fires at any step < T is dirty
for s in S.schedules ∪ C_new.schedules:
    if s.has_fired_before(T): dirty ∪= {s.layer: s.first_fired_step}

# 4. Attention-mask / position-id integrity
if C_new.attention_mask != S.attention_mask -> Recompute(0, "mask_changed")
if restored_position_ids != expected        -> Recompute(0, "position_ids")

# 5. Decision
if dirty = ∅ -> Reuse(T)
else         -> Recompute(min(dirty), reason="intervention_overlap",
                          layers=dirty)
```

**Why `old_mask` is in step 2.** The single most likely regression. A naive implementation checks
only what the *new* configuration will do. Removing an intervention changes the *past* just as
much as adding one, because the cached KV was produced under the removed intervention. exp2
Contract B *is* this bug: α was set to 0 at the fork, the cache was reused, and the result was
generated under α=8 while claiming α=0.

**Why streams are in the loop.** exp10b: `resid_post(6)` and `resid_pre(7)` are the same tensor
(Δ=0.0), while `resid_pre(6)` and `resid_post(6)` differ by Δ=0.93. An intervention recorded only
as "layer 6" may therefore have been applied at one of two different points. Dirty analysis must
be per stream point, and the spec must record which one.

---

## 5. Formal cache compatibility predicate

A cache is **compatible** with a configuration iff all hold:

```
Compatible(S, C) ⇔
    S.model_id       = C.model_id
  ∧ S.model_revision = C.model_revision
  ∧ S.tokenizer_hash = C.tokenizer_hash
  ∧ S.precision      = C.precision
  ∧ (S.attention_mask      = C.attention_mask)          # structural equality
  ∧ (S.position_id_sequence is a prefix of C's)          # no re-phasing
  ∧ S.runtime.adapter  = C.runtime.adapter               # for *exact* claims only
  ∧ S.runtime.version_major = C.runtime.version_major
  ∧ ∀ L,stream:  positions_of(C.specs[L][stream]) ∩ [0, S.T) = ∅
  ∧ ∀ L,stream:  positions_of(S.specs[L][stream]) ∩ [0, S.T) = ∅   # ← removal
  ∧ ∀ sched ∈ S.schedules ∪ C.schedules:
        ¬ sched.fires_before(S.T)
```

**Partial compatibility is not a thing.** There is no "reuse most of the cache". The moment any
position before *T* is dirty, every KV entry at and after it must be recomputed. An
implementation that tries to salvage the clean suffix will produce a cache whose entries were
computed under two different configurations — the worst of both worlds, and undetectable from the
output.

---

## 6. Minimum recompute index (performance, not correctness)

Correctness forces `Recompute(min(dirty))`. Naive implementations recompute from 0, which is
correct but can be 10× slower. For an intervention at `resid_pre(L)` with mask starting at `j`:

- Layers **below** `L` are unaffected by the intervention *at that point*; their KV for
  `[0, j)` remains valid.
- Layers **at and above** `L` must be recomputed from `j`.

So the minimal plan recomputes `[j, T)` and only for layers ≥ L, *provided* the runtime supports
partial-layer replay. Measured in `exp2` only as a whole-prefix recompute; the layer-partial
optimisation is **unimplemented and unmeasured** (task T-2.6). Until measured, the compiler emits
the conservative `j`-onward plan and reports the estimated cost.

**Product stance:** correctness first. Ship the conservative plan; optimise only with a
measurement showing the win and a test proving equivalence.

---

## 7. Reproducibility consequences

Directly from the compatibility predicate:

| Claim | Permitted wording |
|---|---|
| Same runtime, same version, same hardware class, greedy, no schedule | "Replays identically." |
| Same runtime, different batch size | "Replays identically in our tests; not guaranteed." ← measured: batch composition changes kernel tiling |
| Different GPU or driver | "Configuration identical; output may differ." |
| Sampled decoding | "Configuration identical; a new sample." |
| Different runtime (HF → vLLM) | "Configuration identical; output may differ." Must be true and *checked* (T-1.9) |

Bitwise equality across GPUs/kernels is never promised (§10.3). This is not hedging; it is the
honest reading of the enforcement path, and the UI must not upgrade it.

---

## 8. Failure modes and the required behaviour

| Failure | Required behaviour | Forbidden |
|---|---|---|
| Intervention unsupported by adapter | `Reject` with a typed reason naming the capability | silent no-op; approximation |
| Dirty analysis indeterminate (e.g. schedule with unknown state) | `Recompute(0)` | reuse |
| Checkpoint missing/expired | `Recompute` + record `checkpoint_evicted` | approximate restore |
| Runtime crashed mid-decode | resume from last committed token, recompute tail | trust a partially written cache |
| Guardrail paused a sequence | keep KV, resume on user action | discard silently |
| Two adapters disagree on a fixture | **CN-1** CI failure, block release | document the difference and move on |

---

## 9. Test obligations (must exist before Slice 0 ships)

| ID | Test | Pass criterion |
|---|---|---|
| CN-1 | Cross-adapter equivalence on a fixed fixture (weights, tokens, vector, α, stream point) | max abs Δlogit < 1e-3 on CPU fp32; recorded per adapter pair |
| CN-2 | Contract A: future-only fork with cache reuse | token sequence equals from-scratch replay |
| CN-3 | Contract B: retroactive fork | compiler returns Recompute; produced text equals from-scratch, **and** differs from the stale-cache text |
| CN-4 | Removal dirtiness: delete an intervention active over `[0,T)` | `Recompute` (this is the regression that matters) |
| CN-5 | Dirty-index minimality | returned index equals the analytic min dirty index |
| CN-6 | Stream-point sensitivity | `resid_pre(L)` vs `resid_post(L)` are *different* interventions and are recorded differently |
| CN-7 | Position ids preserved across fork | continued sequence equals from-scratch continuation |
| CN-8 | Precision mismatch | `Recompute(0)` |
| CN-9 | Checkpoint eviction | replay succeeds via recompute, labelled `recomputed` |
| CN-10 | Sampled checkpoint without RNG | labelled `config_equivalent`, never `exact` |
| CN-11 | Batch-size sensitivity documented | the exactness label degrades as specified in §7 |
| CN-12 | Fuzz: random spec edits × random fork points (Hypothesis) | `Recompute` iff dirty analysis predicts; no silent reuse ever |

CN-4 and CN-12 are the two that would have caught the original bug class.

---

## 10. Worked example — the §17 scenario, mechanically

Prompt P, model Qwen2.5-0.5B revision *r*, stream `resid_pre(14)`, vector *v*, α=0.35,
`scope=generated`, `applies_at=every_step`. Parent R1 generated 44 tokens under this config.

| Operation | Dirty analysis | Plan | Must tell the user |
|---|---|---|---|
| R2 = fork R1 at 44, α → 0.55 | new mask covers `[44,∞)`; old mask `[0,44)` ∩ cached = `[0,44)` **≠ ∅** | `Recompute(0)` | "Rebuilt from the start: lowering or raising strength changes text you already had." |
| R3 = fork R1 at 44, *keep* α, add logit ban effective from 44 | new mask `[44,∞)`; old mask `[0,44)` ∩ cached `[0,44)` ≠ ∅ | `Recompute(0)` | same |
| R4 = fork R1 at 44, continue, no config change | no spec touches `[0,44)` | `Reuse(44)` | "Continued." |
| R5 = fork R1 at 20, config change effective from 20 | but R1's specs touched `[0,20)` | `Recompute(0)` unless parent state at 20 was checkpointed **before** the intervention was first applied | "Rebuilt from 0." |
| R6 = new root, same prompt, α=0 | no cache | `Recompute(0)` | — |

Note R3: users perceive "add a token ban from now on" as future-only. It is **not**, because the
parent's own prefix was generated by a model whose distribution the ban would have altered — the
parent's tokens remain valid as *tokens*, but continuing them under a different configuration is
a different trajectory whose prefix was produced under the old one. The compiler's answer is
`Recompute(0)`. The product must therefore present "continue with a change" and "continue as-is"
as different operations, not as a toggle.

**This is the subtlest case in the whole system and the one most likely to be argued about in
review. The rule is: if the configuration at the moment a token was generated differs from the
configuration now claimed, that token is dirty.**

---

## 11. Rejected alternatives

| Alternative | Why rejected |
|---|---|
| Reuse the cache and patch the record | Fabricates provenance. The single worst possible behaviour. |
| Reuse if the change is "small" | No measured threshold exists; exp7 shows the sensitivity floor is model/site specific (residual α≤0.05 is a no-op; attention bias 0.1 is not). A size heuristic would be wrong in both directions. |
| Recompute everything always | Correct but loses the measured 2.5× (CPU) win on the common case (fork-forward, R4 above) |
| Trust the runtime to invalidate | No runtime in this survey exposes intervention-aware invalidation. NNsight/MIA expose hooks, not policy. |
| Store every KV checkpoint | Storage cost; see `REALITY_ENGINE_IMPLEMENTATION_SPEC.md` §6 |
