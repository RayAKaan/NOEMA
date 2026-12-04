# NOEMA — Reality State Specification

A **Reality** is a reproducible inference configuration and its associated generation
trajectory. This document defines the schema, the invariants, the branch contracts, and the
replay semantics — with explicit statements about what *cannot* be reproduced.

---

## 1. Invariants

1. **Immutability.** Once `completed`, a Reality never changes. Any edit produces a child.
2. **Provenance completeness.** Every Reality can be traced to a configuration hash, a
   model revision, an adapter version, and a parent (or `null` for roots).
3. **No orphan branches.** `parent_id` is set or `relation == "root"`. `relation ∈
   {continuation, fork, fanout, combine}` matches a real operation recorded in the event log.
4. **Honest execution record.** `execution.cache == "reused"` is only set when the compiler
   proved reuse sound. Otherwise `"recomputed"` with `recomputed_from_token`.
5. **Text is derived, not authored.** `content.text` is derived from `content.token_ids`.
   Any edit to one without the other invalidates the record (checked in tests).
6. **Claims are linked.** `validation` fields reference hash-addressed experiment results.
   A control card cannot claim an effect without a resolvable artifact.

---

## 2. Schema (normative sketch)

```jsonc
{
  "id": "rl_01J…",                    // ULID, sortable
  "created_at": "2026-11-18T09:14:02.113Z",
  "label": "Critical perspective, mid",
  "user_id": "u_…",
  "conversation_id": "cv_…",

  "relation": {
    "type": "fork",                   // "root" | "continuation" | "fork" | "fanout" | "combine"
    "parent_ids": ["rl_01J…"],        // combine has 2+
    "fork_at_token": 41,              // absolute token index in the parent
    "sibling_ids": ["rl_01J…","rl_01J…"],
    "cycle_id": "cy_…"                // one value per fan-out group
  },

  "config": {
    "config_hash": "sha256:…",
    "model": { "family": "qwen2", "id": "Qwen/Qwen2.5-0.5B-Instruct",
               "revision": "b2f4…", "tokenizer_hash": "sha256:…" },
    "sampling": { "mode": "greedy" | "sampled", "temperature": 0.0,
                  "top_p": 1.0, "top_k": 0, "seed": null },
    "interventions": [ { /* spec, see INFERENCE_CONTROL_SPEC §2 */ } ],
    "resolved": {                     // compiler output: never inferred later
      "vectors": { "vec:…": "sha256:…" },
      "position_masks": [ { "layer": 14, "scope": "generated",
                            "applies_at": "every_step", "alpha_raw": 1.87 } ],
      "recomputed_from_token": 0
    }
  },

  "execution": {
    "runtime": "hf-transformers", "adapter_version": "0.1.3",
    "transformers": "5.23.0", "torch": "2.15.0+cpu",
    "precision": "float32", "device_class": "cpu-xeon-2vcpu",
    "cache": "reused" | "recomputed" | "none",
    "cache_from_token": 41,
    "steps": [ { "step": 0, "alpha": 0.35, "top1_id": 780,
                 "top1_margin": 1.21, "guardrail": 0.04 } ]
  },

  "content": {
    "prompt_token_ids": [ 464, 1223, … ],
    "prompt_text": "…",
    "token_ids": [ 780, 286, … ],
    "text": "…",                      // derived from token_ids
    "start_token": 18, "end_token": 40,
    "finish_reason": "stop" | "length" | "guardrail" | "user"
  },

  "validation": {
    "control_cards": ["cc_…"],        // each with effect + reliability + n
    "flags": ["unmeasured_combination", "recomputed", "guardrail_paused"],
    "notes": "effect of this direction on this model: slope 0.005 (n=5)"
  },

  "cost": { "prompt_tokens": 18, "gen_tokens": 22, "seconds": 0.44,
            "gpu_ms": null, "usd_estimate": null }
}
```

---

## 3. Branch relations — precise meaning

| type | Trigger | Semantic guarantee | Cost implication |
|---|---|---|---|
| `root` | user asks something | independent trajectory | full prefill |
| `continuation` | extend an existing Reality | prefix is identical to parent | cache reuse, sound by construction |
| `fork` | branch at token *k* with a changed config | equals from-scratch generation under the new config, **or** the UI says it recomputed | reuse if edit affects only > *k*; else recompute from min dirty |
| `fanout` | N siblings from one root, different configs | all share the same prompt tokens and the same cycle id | shared prefill, one batch |
| `combine` | two configs merged | a **new** experiment; effect unmeasured until validated | full recompute |

`fanout` is not a separate physics — it is N `fork`s at token 0 of a shared parent, grouped
for scheduling fairness and comparison.

---

## 4. The four kinds of branching from a response (brief §3.4)

The brief asks to distinguish these and to verify the runtime requirements. Verified
positions:

### 4.1 Branch from the initial prompt
Re-run everything with the new configuration.
Cache reuse: **not applicable**. Cost: full prefill + decode. Always correct. **Supported.**

### 4.2 Branch from a completed response
Append a new instruction/turn, or re-run the last turn under a new configuration.
- If the change only affects tokens after the parent's end → reuse cache. **Supported.**
- If it changes anything inside the parent's tokens → recompute from the dirty index.
  **Supported**, and correctly reported.
Guarantee: the child's prefix is bit-identical to the parent's only in the first case.

### 4.3 Branch from a partial generation (mid-stream) — the product's signature
Two sub-cases, and they are *not* the same operation:

**(a) Fork-forward.** Stop at token *k*; change nothing about 0…*k* − 1; continue with a new
configuration whose position mask is `generated` (starts at *k*).
Cache: **reusable**. Measured: `exp3` Q1 — switching α 0→14 at step 8 left tokens 0–7
bit-identical to the unsteered run. **Supported.** This is what "adjust while generating"
means, and it is honest.

**(b) Fork-and-revise.** Stop at *k*; change a configuration whose effect covers any of
0…*k* − 1 (e.g. reduce strength, or remove the intervention entirely to "see what it would
have said").
Cache: **INVALID**. Must recompute from the first dirty token (often 0).
Measured: `exp2` Contract B — the naive cache-reuse path produced fluent text generated
under the *old* configuration (`cached_equals_recompute = false`). **Supported only via
recompute**, and the UI must say so.

The distinction the product must never blur: **(a) is cheap and common; (b) is expensive and
also common.** Users will intuitively ask for (b) — "same answer but without the steering" —
because that is the most natural question in the whole paradigm. Failing to recompute there
would be the single worst bug the product could ship.

### 4.4 Branch from a saved checkpoint
Restore the KV state for tokens 0…*k* and continue under a new configuration.
- Checkpoint captures attention K/V, not the sampler RNG state. For **greedy** decoding the
  continuation is exact. For **sampled** decoding, the RNG must be checkpointed too or the
  continuation differs — so checkpoints record the RNG state, and the UI notes "exact
  resume" vs "same config, new sample".
- Checkpoints are evictable (memory). A Reality whose checkpoint expired still replays by
  recomputation — never by silent approximation.
- **Supported** with those caveats; the storage cost is why checkpoints are opt-in and TTL'd.

---

## 5. Replay semantics

| Replay mode | Guarantee | How |
|---|---|---|
| `exact` | identical tokens | same model revision, same adapter+runtime versions, same precision, greedy, no state-gated schedule |
| `config_equivalent` | same configuration, possibly different tokens | sampling, or a different GPU/driver/kernel |
| `approximate` | same intent, best effort | model revision missing/updated, adapter version drift |
| `unavailable` | cannot reproduce | vector missing, runtime retired |

The API returns the achieved mode, the UI displays it in one line, and a Reality is never
labelled `exact` unless the runtime versions match to the patch level. Bitwise equality
across GPUs is **not** promised (§10.3) and is not implied anywhere in the UI.

---

## 6. Comparison

Comparing two Realities is a first-class operation:

```
compare(a, b) -> {
  text_diff: …,                       // token-level
  config_diff: [ … ],                 // field-level, plain language
  causal_summary: "differ only in perspective strength: mid vs high",
  execution_diff: { cache: reused vs recomputed, recomputed_from: null vs 0 },
  cost_diff: { seconds: +0.31, gpu_ms: … },
  caveat: "steering effect is prompt-dependent (measured on 6 prompts: 4 strong, 2 none)"
}
```

`causal_summary` is computed from the configuration delta, not from an LLM's opinion, and
it deliberately refuses to state a *quality* verdict. NOEMA does not rank answers.

---

## 7. Worked example — the §17 scenario, as data

Prompt: *"Help me develop a new theory for why a civilisation might disappear."*
Model: Qwen2.5-0.5B-Instruct, greedy.

| id | relation | config | execution | text (abridged) |
|---|---|---|---|---|
| R0 | root | α=0 | none | "Civilisations often disappear due to a combination of…" |
| R1 | fanout(R0) | technical dir, mid | reused prefill | "…resource depletion, environmental degradation…" |
| R2 | fanout(R0) | critical dir, mid | reused prefill | "…the assumption of permanent growth itself…" |
| R3 | fanout(R0) | α=0, temp 0.9 | reused prefill | different lexical path |
| R4 | fork(R1, k=41) | R1 → α high | **reused** (edit is future-only) | sharpens technical claim |
| R5 | fork(R1, k=41) | R1 → α=0 | **recomputed from 0** | "what it would have said without steering" |
| R6 | combine(R2,R4) | both dirs | recomputed, flagged `unmeasured_combination` | new experiment |

R5 is the important row. It is the most valuable thing a user can ask for, it looks like a
cache hit, and it must be a recompute. `exp2` is its test.
