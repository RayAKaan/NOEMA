# IMPLEMENTATION_LOG — Phase 0.75 (CPU Foundation)

Every entry records: what was attempted, what failed, what the fix was, and what evidence
now exists. Failures are kept because the tests derived from them are the ones that keep the
system honest later.

Dates are 2026-11-18 unless stated. All work is CPU-only; no GPU was used or rented.

---

## 1. Environment

| Item | Value |
|---|---|
| Python | 3.13.18 |
| pytest | 9.0.3 |
| fastapi | 0.163.2 |
| pydantic | 2.14.3 |
| hypothesis | 6.170.15 |
| httpx | 0.28.1 |
| torch / transformers | 2.15.0+cpu / 5.23.0 (Phase 0 install, not used by Phase 0.75 code) |
| HF cache | `gpt2`, `openai-community/gpt2`, `Qwen/Qwen2.5-0.5B-Instruct` present → the `hf_hooks` oracle can run offline, no downloads |

Nothing in `core/`, `adapters/`, `api/`, `store/` imports torch. The CPU foundation has no
model dependency; that separation is deliberate and is what lets the whole product be tested
in ~12 seconds.

---

## 2. Build order (strictly serial where the brief required it)

```
Schema → Reality invariants → Compiler → Fork integration
```

with `adapters/fakemodel.py`, `core/guards/`, `store/` and the web client built alongside.
No competing Reality, checkpoint, or intervention model was introduced: one spec type
(`core/schema/intervention.py`), one Reality (`core/reality/model.py`), one planner.

---

## 3. Defects found and fixed during the build

Each one produced a test. None were worked around.

### D-01 — `layer=-1` sentinel rejected before the logits rule could accept it

`Target` validated "layer ≥ 0" before checking whether the stream was `logits`, so a
`logit_bias` spec targeting `layers=(-1,)` was unconstructible.
**Fix:** the logits branch runs first and permits exactly `-1`; every other negative index
still fails. **Test:** `test_logit_bias_must_target_logits_and_carry_no_vector`.

### D-02 — the compiler unpacked its own dirty map incorrectly

`first = min(pos for _, pos in dirty.values())` — `dirty` maps a site to an int position, so
unpacking raised `TypeError` on every dirty plan.
**Fix:** `min(dirty.values())`. **Test:** the whole `test_compiler.py` suite (this failed 18
of 35 tests, which is how it was found).

### D-03 — comparing scalar alpha silently missed added and removed `logit_bias` specs

The first dirty analysis summed effective alpha per site. `logit_bias` carries no meaningful
alpha, so adding or removing a token ban compared equal and would have authorised a silent
invalid reuse — exactly the defect class Phase 0.75 exists to prevent.
**Fix:** the comparison is now over *interventions in force*, as
`(identity_hash, effective_alpha)` tuples, so any presence change is caught regardless of
whether a scalar parameter describes it.
**Test:** `test_addition_over_cached_range_invalidates`, plus the oracle-fuzzed property
`test_no_silent_invalid_reuse` (250 examples).

### D-04 — a strength change was classified as add + remove

`spec_hash` includes alpha, so changing α from 0.35 to 0.55 looked like two different
interventions. The decision (recompute) was correct but the stated reason was wrong, and
reasons are shown to users.
**Fix:** added `InterventionSpec.identity_hash`, which excludes alpha, schedule, label,
version and guardrails. Masks and comparisons use it; `spec_hash` still identifies the exact
artefact.
**Test:** `test_any_strength_difference_is_dirty_unless_negligible`,
`test_strength_change_invalidates`.

### D-05 — my own tests were wrong about the minimal recompute index

Several tests asserted `from_token == 0` for a `scope="generated"` intervention. The compiler
returned `prompt_len`. The compiler was right: with `generated` scope the prompt prefill ran
*without* the intervention, so prompt KV is genuinely clean and reusable.
**Fix:** tests corrected, and the `scope="all"` case kept as the assertion that the prefix
*is* dirty. **Tests:** `test_contract_b_removal_invalidates_the_prefix` (expects
`prompt_len`) and `test_contract_b_with_all_positions_recomputes_from_zero` (expects 0).
Worth recording because it shows the compiler finding a *cheaper correct* answer than the
conservative one.

### D-06 — the fake tokenizer was not reversible

`encode` mapped bytes with `% (vocab-1)`, so `decode(encode(s)) != s`. I-2 relies on that
inverse.
**Fix:** byte ids are `b + 2` with `VOCAB = 258` and id 1 reserved for the empty string.
**Test:** `test_tokenizer_round_trips`.

### D-07 — `decode` raised on ids the model can actually emit

Generated ids span the whole vocabulary; ids outside the byte range hit
`ValueError: bytes must be in range(0, 256)`.
**Fix:** `decode` is total — non-byte ids render as U+FFFD rather than raising, while
`decode(encode(s)) == s` still holds exactly. **Test:** the end-to-end suite (it surfaced in
`test_strength_change_regenerates_and_differs`).

### D-08 — two cache tests asserted the wrong thing

I claimed "cache digest is sensitive to configuration" for a `generated`-scoped spec. Prompt
KV is *identical* by design in that case, which is precisely what allows prompt reuse.
**Fix:** the test now asserts both halves — a `scope="all"` pair differs, a
`generated`-scoped pair is identical. **Test:** `test_cache_digest_is_sensitive_to_configuration`.

### D-09 — `compare()` reported differences that exist by construction

`reality_id`, `created_at`, `execution.cache`, `content`, `cost`, `relation` etc. always
differ, so `same_config` was always false and the Compare view would have shown a diff for
two identical runs.
**Fix:** those paths are excluded; `same_config` now means "the same experiment".
**Test:** `test_compare_reports_the_real_divergence_point`.

### D-10 — a failed generation left a malformed provenance block

The exception path set a fault but never resolved masks, so I-4 failed on exactly the records
where provenance matters most.
**Fix:** a failed Reality still resolves masks, fingerprint and prompt digest before the
transition to `failed`. **Test:** `test_failed_generation_is_stored_with_a_fault`.

### D-11 — `PLAN_CHANGED` fired against a scripted client (this was the gate working)

While driving the live server, a fork priced at `from_token=0` executed as `from_token=31`
and the API returned 409. Cause: my harness sent `parent_reality_id` on execution but not on
pricing, so the two plans genuinely described different operations. The gate was correct; the
caller was wrong.
**Fix:** harness corrected; a regression test now pins both halves (mismatch → 409, correctly
priced → 200). **Test:**
`test_pricing_must_include_the_parent_or_the_digest_will_not_match`.

### D-12 — the stub adapter collapsed to a single repeated character

The first fake model's next-token map depended only on the previous token, so it reached a
fixed point within ~3 steps (`'gzkiiiiii…'`). A stub that emits one character cannot exercise
cache reuse, branching, or the guardrail — it would have made the end-to-end tests vacuous
while appearing to pass.
**Fix:** hidden states are now a deterministic mixture of the token, a history term keyed on
the running token sum and position, and the intervention directions. Output is varied at
α=0 (≈23 distinct tokens in 90) and collapses at high α — mirroring the class of real
repetition collapse without claiming to reproduce it.
**Tests:** `test_generation_does_not_collapse_to_a_fixed_point`,
`test_high_alpha_degrades_like_the_real_measurement_did`.

### D-13 — reusing a cache prefix dropped its token history

The stub's history term depends on the token ids held in the cache; on reuse only the state
vectors were copied, so the history silently restarted and reuse stopped being
behaviour-preserving.
**Fix:** `FakeCache` stores and clones `tokens`. **Test:**
`test_cache_reuse_carries_token_history`.

### D-14 — the guardrail kept recording after it had tripped

Records were appended for tokens that are discarded when the run pauses, so the audit trail
described tokens that were not stored, and `stop_reason` stayed `None` on a paused run.
**Fix:** recording stops at the trip; `stop_reason = guardrail` is set before the transition
to `paused`. Verified live: 22 tokens stored, 7 records, `stop: guardrail`.

---

## 3b. Defects found by executing Phase 0.85

Every one of these was found by running the real model, not by reading the code. They are
recorded because the first three at least would have produced confident, wrong numbers.

### D-15 — hooks used local tensor indices, so interventions never fired during decode

Interventions were a no-op under cached decoding and appeared to work only on full forwards.
Hooks receive *local* sequence indices; during cached decode the tensor is one token wide, so
an absolute position range never intersected it.
**Fix:** every hook takes a `position_offset`; `_local_range(seq_len, start, end, offset)`
projects absolute → local. **Test:** parametrised `_local_range` table + decode regression.

### D-16 — the capture hook was registered before the intervention hook

`activations()` measured a difference of exactly 0.0 everywhere while the model demonstrably
*was* steered: `forward_pre_hook`s chain in registration order, so capture observed the
pre-intervention tensor. **Fix:** install intervention hooks first, capture second, remove
both in `finally`.

### D-17 — `logits_for_prompt` resolved one position past the end

The next-token logits are produced *at* the last prompt position, not the one after it, so a
`generated`-scoped spec resolved to a range that never intersected the forward pass.
**Fix:** `total_len = len(prompt_ids)`. Kept as documented semantics: a `generated`-scoped
intervention legitimately does not move the first generated token, because those logits come
from a prompt position.

### D-18 — the cache length was double-counted

After 5 prompt + 8 generated tokens the cache reported 20 instead of 13, because the whole
generated list was appended on top of a cache that already held the prompt.
**Fix:** append only `generated[cached_len - prompt_len:]` and set `position`.

### D-19 — B-11 counted the library's own hooks as leaks

The first B-11 run reported 24 leaked hooks after a clean load. They were
`transformers.utils.output_capturing` hooks that transformers installs itself; we had leaked
nothing. **Fix:** the counter ignores hooks whose defining module is `transformers`. Counting
them would have made the leak gate fire on every run and taught us to ignore it.

### D-20 — `prefill` silently discarded `reuse` and `from_position`

They were swallowed by `**kwargs`, so a caller that believed it was continuing from a cache
got a full recompute *and* both Contract-B reuse guards never ran. B-11 experiment 8 reported
"no raise" and looked like a missing guard, when the guard was unreachable.
**Fix:** both are explicit keyword arguments and are forwarded; a `reuse` without
`from_position` now raises instead of silently recomputing. An empty remainder returns the
reused checkpoint instead of calling the model with no input (GPT-2 raises
"specify either input_ids or inputs_embeds").

### D-21 — the checkpoint clone produced an empty cache

`_clone_cache` rebuilt a `DynamicCache` through `update()` with the wrong positional order,
yielding a cache with **no layers** and length 0. Every branch cloned from a checkpoint would
have inherited it, so forking would have silently lost all prompt context.
**Fix:** `copy.deepcopy`, then assert the layer count, the sequence length, and that no tensor
shares storage with the original.

### D-22 — concurrent requests contaminated each other (the isolation failure)

With three concurrent requests, a **baseline** request emitted the *intervention's* output,
reproducibly (5/5 trials), and all three requests collapsed onto the strongest steering.
Instrumenting the hooks showed why: every thread's hooks fired on every other thread's
forward pass, because PyTorch hooks live on the shared module. The output was plausible and
the provenance honestly said "no intervention" — the worst failure mode, a wrong answer with
a trustworthy-looking receipt.
**Fix, in two parts.** (1) Hooks are thread-scoped: a hook is a no-op unless it runs on the
thread that installed it. (2) A per-instance forward lock makes one in-flight forward the
execution boundary (`MAX_IN_FLIGHT`), because thread scoping alone cannot protect a shared
mutable forward pass whose later layers run after another request installs a hook.
**Verified:** B-11 experiment 3, 5 concurrent requests × 2 rounds, 0 mismatches; 5 regression
tests in `tests/real/test_hf_hooks_isolation.py`. **Cost:** concurrency is serialised per
model instance — the honest price of correctness here, and a reason B-6 fan-out is a separate
question rather than an assumption.

### D-23 — the browser's Generate button was broken for every click

`POST /api/branch` returned **422** for the product's primary action. `/api/capabilities` did
not publish `tokenizer_hash` or `family`, so the client sent an empty string and a hardcoded
`model_family: "fake"`; the schema correctly rejected both. **No existing test could see it**:
all 237 of them drove the API directly and constructed `Config` server-side, so none of them
ever exercised a client-built request. It was found by the first Playwright test, not by
reading code.
**Fix:** capabilities now publishes `tokenizer_hash`, `weight_hash`, `family` (from the
adapter, one source of truth); the UI builds `model_family`/`precision`/`tokenizer_hash` from
that payload instead of literals.
**Verified:** the 12-test browser suite, and by mutation — reintroducing the defect fails
9 of the 12.

---

## 3b. Phase 1.0 — runtime integrity and checkpoint architecture

Seven defects, found by executing the durable path and a second architecture rather than by
reading the code. Listed in the order they were found.

### D-24 — an extension was priced as a full rebuild from zero

Extending a prompt — typing one more word and hitting continue — planned as `recompute`,
`reusable_tokens = 0`, `tokens_to_rebuild = 15` for a 13-token cache. Measured on real GPT-2
in stage G of `experiments/run_phase100.py`.

`compare_context` reports `recompute_from = shared_prefix` for an EXTENSION, meaning where
the cache *ends*. The compiler treated that as a dirty position, and because
`accepts_prefix_on_config_change` is False for both shipping adapters, a dirty position
forces `resume = 0`. A longer prompt is not a changed configuration; cropping to the shared
prefix and continuing is exactly what the adapter does.

The first fix resumed at `min(T, request_tokens)`, which claims every request position is
cached — false when cache positions beyond the shared prefix hold *generated* tokens. A
property test caught that at T=5, n=6. Resume now uses the verdict's `shared_prefix`, and
`tokens_to_rebuild = request_tokens - resume`, so `reusable + rebuilt = request` holds.
**After:** extension reuses 13, rebuilds 2, and the tokens are identical to a clean
recomputation. (commit `796b12b`)

### D-25 — the capability probe and the hook installer used different name lists

`attn_out` was advertised as unsupported on Qwen2 because the probe looked for a submodule
named `attn`. GPT-2 has one; Qwen2 calls it `self_attn`. The hook installer had the same
narrow lookup, so it would have failed at install time too — while `attention_module()`,
which tries three names, sat unused beside both.

**Fix:** one resolver per submodule (`module_for`) used by the probe, the installer and the
capture path, so what is advertised and what can be installed cannot disagree. This is the
general shape of the bug class the second-architecture work exists to find: two lists that
were meant to be the same list. (commit `8c857d4`)

### D-26 — a wrong-width steering vector was accepted when it did not intersect the pass

The width check lived inside direction resolution, which only runs when a spec's token range
intersects the forward pass. A 65-dim vector for a 64-dim model was therefore silently
accepted whenever the range did not apply. **Fix:** `_validate_directions()` runs before
anything executes. (commit `8c857d4`)

### D-27 — `Reality.cache_handle` was assumed to survive serialisation

Phase 0.9.2's stage E recorded that `checkpoint_id` was null on every served run and
explained it as "the engine never calls the checkpoint subsystem". The deeper reason was that
the *only* documented way to continue was a live Python object, which no store can return.
Priority 1 fixed the mechanism; this entry records that the old explanation was a guess that
happened to be about the wrong layer.

### D-28 — my own Qwen lifecycle test compared continuations from different positions

`generated` came from a cache at position `len(prompt)+3`; the "control" continued from the
prefilled cache at `len(prompt)`. Those can never be equal. The tell was that only one of the
two architectures failed, which pointed at the test rather than the adapter. **Fix:** compare
continuations at equal positions, and test the longer checkpoint separately.

### D-29 — `output_attentions=True` returns an empty tuple

On both GPT-2 and Qwen2 with transformers 5.23, `attn_scores` is not merely fragile, it is
unavailable. The compiler must REJECT interventions that target it rather than install a hook
that silently never fires. Recorded as a capability fact, not worked around.

### D-30 — the guardrail trips at its permissive setting for short outputs

At 12 generated tokens, `threshold = 0.40` fires on ordinary English: "the capital of" twice
in twelve tokens is a ratio of 0.5. The hypothesis "it trips at some thresholds and not
others" was wrong about the runtime, and the experiment was changed to measure *when* it
fires (12 vs 9 vs 8 tokens returned) instead of whether. Recorded, not tuned away.

### D-31 — a determinism check compared different prompts to each other

The greedy-determinism summary concatenated repeat 0 of every prompt and compared it against
repeat 1 of every prompt, reporting "not deterministic" for a runtime that reproduces
perfectly (36/36). Groups must be keyed by (prompt, alpha). A summary statistic that groups
wrongly is worse than no summary, because it reads as a finding.

### D-32 — the Qwen2.5-0.5B checkpoint does not fit on this host

943 MB of weights in float32 or bfloat16 against 1982 MB of RAM, with ~1 GB usable. Killed by
the OOM killer during weight loading at both dtypes across three attempts. Recorded once in
`experiments/results/phase100_qwen_load/ATTEMPT.md` and not retried. The second-architecture
question was answered structurally instead, with the distinction stated in the artefact.


---

## 4. Evidence

```
$ python3 -m pytest tests/ -q
157 passed, exit 0
```

| Suite | Tests | What it proves |
|---|---|---|
| `tests/unit/test_schema_intervention.py` | 34 | Track A: stream mandatory, invalid specs rejected, deterministic round-trip, hashing |
| `tests/unit/test_compiler.py` | 38 | Track C: reuse / recompute / reject, additions, removals, strength, stream moves, schedules, gates |
| `tests/property/test_compiler_properties.py` | 8 | Track C: **no silent invalid reuse**, fuzzed against an independent oracle (250 examples) |
| `tests/unit/test_fakemodel.py` | 23 | Track D: determinism, cache simulation, Contract B reproduction, capability honesty, regressions |
| `tests/integration/test_end_to_end.py` | 15 | Compiler decision → execution → Reality, cross-checked; graph, compare, failures, guardrail |
| `tests/integration/test_persistence.py` | 12 | Track B: append-only store, exact round-trip, invariants survive reload |
| `tests/api/test_api_contract.py` | 27 | API-1…API-9, refusals, plan-digest gate, simulation labelling |

Independent audit (`python3 verify_implementation.py`) re-derives 28 claims from the code
rather than from these documents: **28/28 PASS**, including "no silent invalid reuse",
"stream mandatory", "no torch dependency", "simulated runs report no GPU timing".

Live server verification (through the web proxy, i.e. the browser's path):

```
root  [200] completed  24t
fork  [200] recompute  'Rebuilt from token 31: this change affects text you already had.'
fork  [200] recompute
cont  [200] reuse      cache=reused
graph: 4 nodes, 3 edges | compare: same_config=False divergence=34 | conversation: 4 turns
```

---

## 5. What this phase does *not* establish

Stated here so it is not quietly lost:

* Nothing about any real model. Every number produced by `FakeModel` is a property of our
  code. `simulated: true` travels on every API payload that contains output.
* Nothing about GPU behaviour, throughput, VRAM, cost, or multi-tenancy. `gpu_ms` is `null`
  for simulated runs by construction.
* The guardrail detects token-id repetition only. It is not a quality or semantic-correctness
  signal (exp9 shows a control can invert its effect while staying fluent).
* Reuse correctness is proven against the stub. Contract B must be re-verified on a real
  model, a second dtype, and batched execution (B-11 → B-1 → B-2 → B-6) before the compiler
  rule freezes.
