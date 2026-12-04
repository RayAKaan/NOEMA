# NOEMA — Reality Engine Implementation Specification

**Status:** normative data model and lifecycle. Supersedes `REALITY_STATE_SPEC.md` where they
differ; differences are listed in §9 with reasons. Nothing is silently rewritten.

---

## 1. Separation of concepts (the assignment's explicit concern)

These are **six different things** that a naive implementation collapses into one row. Collapsing
them is how provenance dies.

| Concept | Definition | Cardinality | Mutable? |
|---|---|---|---|
| **Conversation** | A user's thread. Ordered messages, model choice, UI state. | 1 per thread | yes (appends) |
| **GenerationRun** | One execution on a worker: a batch of sequences under one schedule. Unity of *compute*, not of *meaning*. | many per conversation | no after completion |
| **Reality** | One reproducible trajectory + its configuration + provenance. The unit the user sees and saves. | many per conversation | **no** (ADR-007) |
| **Checkpoint** | Serialised execution state (KV, position ids, RNG) at a token index. | many per Reality | no; **evictable** |
| **Branch** | A relation between two Realities (`fork`/`continuation`/`fanout`/`combine`). | 1 per child | no |
| **InterventionConfig** | A content-addressed configuration document (specs + resolved masks). | reused across Realities | no (version, don't edit) |
| **Comparison** | A user's ad-hoc selection of Realities to view side by side. | many | yes (ephemeral) |

**The trap this table prevents:** a Reality is *not* a message. A conversation message can be
regenerated many times; each regeneration is a distinct Reality. Two Realities can come from the
same GenerationRun (fan-out siblings) and one GenerationRun can serve two conversations (batched
serving) — so `GenerationRun` must never be the parent of a Reality in the graph. Graph parents
are Realities.

---

## 2. Identity

- `reality_id`: ULID (lexicographically sortable, timestamped, no coordination needed).
- `config_hash`: `sha256(canonical_json(config))` — over the *resolved* config (masks resolved,
  version pinned), so an unresolved spec cannot masquerade as a resolved one.
- `intervention_id`: `sha256(canonical_json(spec))` — content-addressed, deduplicating.
- `checkpoint_id`: `sha256(model_revision ‖ stream_state_digest ‖ token_index)`.
- All ids are opaque to clients; the client never constructs one.

---

## 3. Schema

```jsonc
{
  // ---- identity & relations ----
  "reality_id": "rl_01JCV3X8Q1",
  "schema_version": "2.0",
  "created_at": "2026-11-18T09:14:02.113Z",
  "label": "Critical perspective · mid",
  "conversation_id": "cv_01JCV3X8",
  "turn_index": 3,

  "relation": {
    "type": "fork",                    // root|continuation|fork|fanout|combine
    "parent_ids": ["rl_01JCV3X8PZ"],
    "fork_at_token": 41,               // absolute index into parent's token_ids
    "sibling_ids": ["rl_…A", "rl_…C"],
    "cycle_id": "cy_01JCV3X9"          // groups one fan-out; null otherwise
  },

  // ---- model & tokenizer identity (reproducibility) ----
  "model": {
    "id": "Qwen/Qwen2.5-0.5B-Instruct",
    "family": "qwen2",
    "revision": "b2f4a1c9e7…",         // REQUIRED — commit hash, not "main"
    "weight_hash": "sha256:…",
    "tokenizer_revision": "b2f4a1c9e7…",
    "tokenizer_hash": "sha256:…",
    "precision": "bfloat16"
  },

  // ---- input context ----
  "context": {
    "prompt_token_ids": [128000, 8948, …],
    "prompt_text": "…",
    "chat_template_hash": "sha256:…",
    "system_prompt_id": null,          // referenced, not inlined, if reusable
    "context_window_used": 39
  },

  // ---- generation ----
  "generation": {
    "sampling": {"mode": "greedy"},    // or {"mode":"sampled","temperature":0.9,
                                       //     "top_p":0.95,"top_k":0,"seed":4471}
    "max_new_tokens": 256,
    "stop_reason": "stop",             // stop|length|guardrail|user|cancel|error
    "streamed": true
  },

  // ---- configuration (resolved) ----
  "config": {
    "config_hash": "sha256:…",
    "interventions": [ /* full specs, §4 of INFERENCE_CONTROL_SPEC + stream_point */ ],
    "resolved": {
      "position_masks": [
        {"intervention_id":"sha256:…","layer":14,"stream":"resid_pre",
         "scope":"generated","applies_at":"every_step","alpha_raw":1.87,
         "token_range":[0,40]}
      ],
      "fingerprint": "sha256:…"        // hash of the resolved masks — what the compiler used
    }
  },

  // ---- execution ----
  "execution": {
    "runtime": {"adapter":"nnsight","version":"0.8.2","engine":"vllm",
                "engine_version":"0.32.0","cuda":"13.0"},
    "device": {"gpu":"L4","vram_gb":24,"count":1},
    "batch": {"size":4,"sequence_index":2,"siblings_in_batch":4},
    "cache": {"mode":"reused","from_token":41,
              "checkpoint_id":"ck_…","checkpoint_age_s":12},
    "steps": [                         // sparse; full trace only when requested
      {"step":0,"alpha":0.35,"top1":780,"margin":1.21,"guardrail":0.04}
    ],
    "timings": {"prefill_ms":41,"ttft_ms":63,"decode_ms_per_token":18.2,"total_ms":790}
  },

  // ---- content ----
  "content": {
    "token_ids": [780, 286, 262, …],
    "text": "…",                       // derived from token_ids; verified on write
    "start_token": 39,
    "end_token": 64
  },

  // ---- provenance of the claim ----
  "validation": {
    "control_cards": ["cc_…"],
    "flags": ["recomputed","unmeasured_combination"],
    "effect_summary": "selectivity 0.87, reliability 0.83 (n=24, qwen2.5-0.5b)",
    "replayable": "exact"              // exact|config_equivalent|approximate|unavailable
  },

  // ---- cost ----
  "cost": {"prompt_tokens":39,"gen_tokens":25,"gpu_ms":null,"usd":null},

  // ---- failure & recovery ----
  "fault": {
    "kind": null,                      // guardrail|runtime|oom|cancelled|invalid_cache
    "detail": null,
    "recovered_from": null,            // reality_id if resumed
    "attempts": 1
  }
}
```

### 3.1 Required fields that Phase 0 omitted
- `model.revision`, `model.weight_hash`, `tokenizer_hash` — Phase 0 allowed `"revision"` in prose
  but no field in the schema, and every experiment ran on `main`.
- `config.resolved.fingerprint` — a hash of the *resolved* masks. Without it, a config can be
  edited after the fact and the provenance silently shifts. This is the guard against the §2
  "unresolved spec masquerading as resolved" problem.
- `execution.batch` — Phase 0 had no batch fields at all, which makes kernel-tiling differences
  unattributable (`BRANCHING…` §7).
- `generation.stop_reason` as an enum including `guardrail`.
- `fault` — Phase 0 had no first-class failure record; failures became missing rows.

---

## 4. Lifecycle and state machine

```
        ┌──────────┐
        │ planned  │  compiler has produced a Plan (Reuse/Recompute), nothing executed
        └────┬─────┘
             │ validate caps
        ┌────▼─────┐   reject   ┌──────────┐
        │validated ├───────────▶│ rejected │  (terminal; reason recorded)
        └────┬─────┘            └──────────┘
             │ dispatch
        ┌────▼──────┐
        │ executing │◀────────────┐
        └────┬──────┘             │ resume
             │                    │
      ┌──────┼────────┐      ┌────▼─────┐
      │      │        │      │ paused   │  (guardrail trip / user pause)
      │      │        │      └────▲─────┘
      │      │        │           │ pause
      │      │        └───────────┘
      │      │
      │  ┌───▼──────┐
      │  │completed │──────▶ forked (creates CHILDREN; this row never changes)
      │  └──────────┘
      │
  ┌───▼──────┐
  │ failed   │──▶ retryable? ──▶ planned (new attempt, attempts+1)
  └──────────┘
```

Transitions and their invariants:

| From → To | Guard | Side effects |
|---|---|---|
| planned → validated | all capability checks pass | plan recorded |
| planned → rejected | any check fails | typed reason; **UI never showed the option** (registry-derived) |
| validated → executing | worker admitted | checkpoint of start state recorded |
| executing → paused | guardrail trips or user pauses | KV retained; window retained |
| paused → executing | user action | **no recompute** (state is intact) |
| executing → completed | stop token / length / user stop | immutable; `content` derived & verified |
| executing → failed | runtime error, OOM, invalid cache | fault recorded; siblings unaffected |
| completed → (child created) | user branches | new Reality; parent untouched |
| any → expired | TTL on checkpoints/captures only | Reality rows **never** expire |

**Realities never expire.** Checkpoints and activation captures do. A Reality whose checkpoint
expired is still complete and replayable (by recomputation, labelled as such).

---

## 5. What is stored, what is reconstructible, what expires

| Artefact | Persist | Reconstructible? | Retention |
|---|---|---|---|
| Reality row (§3) | **yes, permanent** | — | forever |
| Token ids | yes | from text? **no** (lossy) → must persist ids | forever |
| Text | yes (derived) | from ids exactly | forever |
| Config + resolved masks + fingerprint | yes | — | forever |
| Intervention specs + vectors | yes, content-addressed | — | forever |
| ControlCard (validation) | yes, append-only versions | by re-running protocol | forever |
| Checkpoints (KV) | **opt-in** | by recompute | 24 h default, pinned up to 7 d |
| Activation captures | **opt-in**, bounded | by re-running | 7 d, bounded size |
| Per-step traces | sparsely (top-1, margin, α, guardrail) | — | forever (small) |
| Full logits | **no** | — | not stored |
| GenerationRun records | yes (audit) | — | 90 d |
| Comparisons | yes (UI state) | — | 30 d |

Sizing: a Reality row ≈ 2–4 KB with sparse steps. A checkpoint for 0.5B at 2k context in bf16 ≈
40–80 MB — hence opt-in, TTL, reference-counted, LRU-evicted.

---

## 6. Checkpoint semantics

A checkpoint is only useful if it can be restored and continued correctly.

```
Checkpoint {
  checkpoint_id, reality_id, token_index,
  kv_digest,                       // hash of stored tensors
  position_ids,                    // REQUIRED (BRANCHING §2 trap #4)
  attention_mask_layout,           // structural description
  rng_state,                       // REQUIRED for exact sampled resume
  model_revision, precision, adapter_version,   // compatibility tuple
  size_bytes, created_at, expires_at, pinned
}
```

**Restore is valid only if the compatibility tuple matches** the requesting Reality exactly
(`BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` §5). A mismatch is `Recompute`, never a warning.

Checkpoints are created at:
- after prompt prefill (the fan-out anchor — the most valuable one),
- every *N* generated tokens (configurable, default 16),
- immediately before any user-initiated pause,
- never mid-step.

---

## 7. Provenance chain (auditable, not just recorded)

Every Reality must answer, from storage alone:

1. Which model weights, by hash? → `model.weight_hash`
2. Which tokenizer? → `tokenizer_hash`
3. Which exact intervention specs, and which resolved masks did the compiler use? →
   `config.config_hash` + `resolved.fingerprint`
4. Which parent, at which token, by which operation? → `relation.*`
5. Was the prefix reused or recomputed, and from where? → `execution.cache.*`
6. Which runtime, engine, dtype, batch size? → `execution.runtime`, `execution.device`,
   `execution.batch`
7. What was claimed about the control's validity, and on what sample size? →
   `validation.control_cards` → ControlCard rows
8. Can it be replayed exactly? → `validation.replayable`, computed from the compatibility tuple
9. Did anything go wrong? → `fault.*`

CI asserts each of these is non-null for every completed Reality (test T-3.1..T-3.6 in
`TESTING_STRATEGY.md`).

---

## 8. Invariants (machine-checked)

| # | Invariant | Check |
|---|---|---|
| I-1 | Completed Realities are immutable | DB trigger + storage-layer test |
| I-2 | `decode(token_ids) == text` | on write and nightly |
| I-3 | `config_hash` resolves to stored specs; every `vector_ref` resolves | FK + resolution test |
| I-4 | `resolved.fingerprint` equals hash of the masks recorded | recompute on read |
| I-5 | Graph is acyclic; every `parent_id` exists | recursive CTE |
| I-6 | `relation.type` matches an audit-log event | replay the log |
| I-7 | `cache.mode == "reused"` only when the compiler's plan said `Reuse` | plan persisted alongside |
| I-8 | `replayable == "exact"` only when the compatibility tuple matches current env | computed, never stored as user input |
| I-9 | No Reality claims a control whose ControlCard is absent or demoted | registry join on render |
| I-10 | `fault.kind` non-null ⇔ `stop_reason ∈ {guardrail,error,cancel}` | constraint |

I-7 is the one that makes the compiler's honesty enforceable: the plan object is stored, so a
later claim of "reused" can be checked against what the compiler actually decided.

---

## 9. Changes from Phase 0 (`REALITY_STATE_SPEC.md`)

| Change | Reason |
|---|---|
| `stream_point` added to every intervention and mask | exp10b: `pre(6)` ≠ `post(6)`, Δ=0.93 |
| `model.revision` / `weight_hash` / `tokenizer_hash` made required | Phase 0 allowed unpinned models; every experiment ran on `main` |
| `resolved.fingerprint` added | prevents post-hoc config edits changing provenance |
| `execution.batch` added | kernel tiling; needed for the §7 exactness table |
| `generation.stop_reason` enum added | guardrail was previously indistinguishable from a normal stop |
| `fault` block added | failures previously vanished into missing rows |
| `GenerationRun` separated from `Reality` | one run can serve many Realities; one Reality spans one run |
| Checkpoint gains `position_ids`, `attention_mask_layout`, `rng_state` | required for correct resume (§6) |
| `replayable` computed, not declared | Phase 0 implied it could be asserted |
| Retention table made explicit | Phase 0 said "captures expire" without durations |

Preserved unchanged from Phase 0: immutability of completed Realities (ADR-007), no
activation capture by default (ADR-008), replay modes, and the four branch relation types.
