# Phase 1.1 — Reality Transparency and Runtime Observability

**Status:** implemented, tested, committed, validated in a browser on real weights.
**Verdict on the central requirement:** every runtime number the interface now shows is read
from a document the server wrote, and every fact it cannot establish is printed as missing.
Three product defects were found while doing it — two of them silent wrong-answer paths — and
all three are fixed, tested and committed separately.

---

## 1. What the phase added

| Surface | Where | What it shows | Source |
|---|---|---|---|
| Runtime document | `GET /api/reality/{id}/runtime` | planned, actual, agreement, checkpoint, events, verification, per-field provenance | composed from `Reality.executed_plan`, the engine's own execution record, the checkpoint store's metadata and the event log |
| Verification | `POST /api/reality/{id}/verify-reuse` | token-level comparison against a clean recomputation, only when asked | re-runs the prompt from a root with no cache |
| Runtime panel | inspector → *Runtime* | compact one-line reading, expandable evidence, verify action | the document, unmodified |
| Observed strip | notice area | `OBSERVED · <mode> FROM <n>` + the server's agreement verdict, visually distinct from the planned strip | `BranchResponse` + the runtime document |
| Capability states | control surface → *capability states* | published streams, unverified architecture, checkpoint kinds, envelope, precision/layers/KV heads | `/api/capabilities` only |
| Durable plan | `Reality.executed_plan` | the decision a stored run actually took, so it survives a restart | engine, written before execution |

The vocabulary the phase had to get right, and how each case is represented:

**Cache relation** `exact` · `extension` · `truncation` · `diverged` · `incompatible` · `none`.
**Planned operation** `reuse` · `recompute` · `reject` — never shown as a fact about the past.
**Actual operation** `reused` · `recomputed` · `none` · `unknown` — read from what the engine
recorded after execution, never inferred from the plan.
**Checkpoint state** `durable_kv_cache` (the only one with `restorable: true`) · `metadata_only` ·
`hidden_serialized` · `hidden_unverified` · `absent` · `unavailable` · `expired` · `corrupt` ·
`incompatible` · `rejected`. A `null` `checkpoint_id` renders as *absent*, never as a
checkpoint. Every refusal carries the store's or the event log's own reason sentence.

**Cost** is token positions and measured CPU wall-clock. No money, no "saved seconds", no
estimated latency. **Intervention** reporting is unchanged in mathematics; the phase only
labels it (mechanical proxies, placeholder direction, accepted/refused).

---

## 2. Defects found and fixed

All three were found by looking at what the new panel actually printed, not by reading code.

### D1 — every continuation the UI sent was recomputed, never reused

`ChatView.accumulatedPrompt` sends *parent prompt + parent generated text*: exactly the
sequence the parent's cache covers. The compiler priced it as `recompute` / `diverged`.

Cause: the parent's `ContextIdentity` copied `Reality.position_ids_digest`, which is recorded
over the **prompt** length, while the identity's tokens span the **whole cache**. At equal
token counts those digests can never agree, and `compare_context` is right to treat a
differing digest at identical tokens as a real divergence — the identity was misdescribing its
own scope. Fixed in `Engine.parent_state` by computing both digests over
`token_history.total_len`.

Real GPT-2, `The capital of France is`, 6 new tokens:

| | plan | relation | reusable | rebuild | resume | tokens vs clean |
|---|---|---|---|---|---|---|
| before | `recompute` | `diverged` | 0 | 11 | 0 | n/a |
| after | `reuse` | `exact` | 11 | 0 | 11 | identical |

Blast radius: the commonest action in the product paid a full prefill every time.

### D2 — a resumed cache dropped the prompt tail it did not cover

Turning D1 on made "extension" reuses real, and `verify_reuse` immediately reported that the
reused continuation **differed from a clean recomputation at generated token 1**. Cause: the
adapter cloned a partially-covering cache and decoded without prefilling the uncovered prompt
tokens; `_last_logits` then cropped to `cache_len - 1` and fed `prompt_ids[-1]` there. The
tail tokens were never through the model and the last one landed at the wrong absolute
position. The run reported `reused` and produced text no recomputation would produce —
a silent wrong-answer path on every continuation with new text.

Fixed by routing through the supported `prefill(..., reuse=, from_position=)`, which re-checks
Contract B, installs the same intervention hooks and keeps absolute positions right.

### D3 — the live handle's digest described a shorter sequence than it held

`HFCheckpoint.context_digest` was stamped over the *prompt* while `position` counts the whole
cached sequence. Contract B compares it against `_ctx_digest(prompt_ids[:from_position])`, so
every resume of a *decoded live handle* failed its own prefix check with `CacheInvalidated` —
a failed run, not a recompute — and live-handle reuse only ever worked at exactly the prompt
length. Fixed by stamping the digest over `prompt + generated`, which is what
`core/checkpoint/lifecycle.py` already defines `context_digest` to mean.

### D4 — a guardrail stop left the cache covering more positions than the run

The adapter decodes the whole `max_new_tokens` window; the engine truncates the *stored* token
list at the trip. The handle kept KV for discarded tokens and `persist` wrote those bytes
labelled with the shorter length. The panel showed it first: `token_position 17` beside a KV
geometry of `29`. A child inheriting that handle holds state for tokens no document contains.

Fixed by cropping the handle to the recorded length — exact by causality — and recording
`cache.cropped_to_record` so the crop is visible rather than silent.

Every fix has a test that was checked to fail with the fix reverted. The three cache defects
are one family: **a field that describes one span being compared with a value measured over
another.** That is the same defect the panel exists to make visible, so it is not surprising
that building the panel found three of them.

---

## 3. Before / after, in the product's own words

Run 1 (root), notice area:

```
RECOMPUTE FROM 0 · 6 TOK      DIGEST 77898AF0
Rebuilt from the start: this change affects text you already had, so the earlier output is
regenerated rather than reused.
none · 0 reusable · 6 to rebuild · resume 0 · PLANNED
fresh_root · 6 tokens to rebuild
OBSERVED · NONE        CHECKPOINT WRITTEN
the runtime did what the compiler priced
```

Run 2 (continuation), same conversation:

```
REUSE FROM 25 · 4 TOK         DIGEST 1CB3DA55
Continued from where this left off. Earlier text is unchanged.
extension · 25 reusable · 4 to rebuild · resume 25 · PLANNED
context_extended · 4 tokens to rebuild
OBSERVED · REUSED FROM 25      CHECKPOINT WRITTEN
the runtime did what the compiler priced
```

Inspector, after pressing *verify against clean recompute*:

```
VERIFICATION
MATCHES CLEAN RECOMPUTE      17 shared
re-executed the same prompt from a root with no parent, so nothing could be reused,
and compared generated ids
cost: 1 extra generation
```

Before that press the block read: `not performed — nothing has compared this run against a
clean recomputation.` There is no path in the component that can show a verdict without a
record.

---

## 4. Tests added

| file | tests | what it pins |
|---|---|---|
| `tests/integration/test_runtime_transparency.py` | 18 | planned vs actual disagreement; every checkpoint state including absent/refused/corrupt; verification only after it runs; the UI continuation reuses; document shape |
| `tests/unit/test_parent_context_identity.py` | 6 | the identity spans the cached sequence; digests are scoped to the same length; exact sequence ⇒ `IDENTICAL` + `REUSE` + 0 to rebuild |
| `tests/real/test_engine_checkpoint_lifecycle.py` | +2 | verification confirms a continuation on real weights; a continuation sending exactly the cache reuses it |
| `tests/real/test_continuation_extends_the_cache.py` | 3 | an extended cache is token-identical to a clean prefill (α = 0 and α = 0.6); a decoded handle describes the whole sequence it holds |
| `tests/real/test_guardrail_cache_geometry.py` | 3 | the guardrail crop; the persisted geometry agrees with `token_position`; a cropped checkpoint is still restorable |
| `tests/browser/test_ui_browser.py` | +6 | server-sourced planned/observed; no verdict before a verification; capability states derived from the endpoint; positions not estimates; 390 px viewport; keyboard-operable disclosure |

The brief's remaining §9 items map onto these: tokenisation divergence and the
prefix-divergent rebuild are covered as *documented limitations* with their own assertions
(the divergence tests assert `diverged`, not a fabricated reuse); long outputs and missing
optional metadata are covered by the document-shape and `not recorded` paths; the
capability-consistency test reads `/api/capabilities` and compares it with the DOM.

---

## 5. Remaining limitations

Carried forward deliberately, each with a reason:

1. **Tokeniser round-trip on continuations.** If `encode(prompt + generated) != cached ids`
   (common at a trailing newline for GPT-2), the plan says `diverged` and rebuilds. Correct
   and conservative; it costs a reuse. Fixing it means letting the request carry ids.
2. **Prefix-divergent requests rebuild from 0.** A safe crop exists and is not taken. Changing
   it changes plan pricing; not in a transparency phase.
3. **The stub adapter cannot demonstrate reuse equivalence** — its hidden state is a function
   of the prompt length, so `verify_reuse` records a `caveat` on simulated runs instead of a
   failure that would read as a product defect.
4. **`hidden` restore is not implemented** and is reported as such. `architecture_verified`
   is `false` for GPT-2 and the UI says so. Attention-score streams are `unavailable` and
   interventions there are refused rather than installed inert.
5. **Verification costs one extra generation** and is user-initiated by design (§3 forbids a
   verification indicator during ordinary generation).
6. **Selection does not follow a completed run** (pre-existing, verified against the previous
   commit). The panel therefore prints which Reality it describes; changing focus behaviour
   would be an interaction redesign.

---

## 6. Commit list

| commit | contents |
|---|---|
| `6a30547` | Phase 1.1 P1 — runtime transparency endpoints, durable `executed_plan`, checkpoint-state vocabulary, verification route, stub caveat, 18 integration tests |
| `4d9a6c2` | D1 — a continuation that reproduces the cache must reuse it (+6 unit, +2 real) |
| `13cf98c` | D2/D3/D4 — a resumed cache must hold exactly what the run recorded (+6 real) |
| `5c50939` | the UI: runtime panel, observed strip, capability states, types, store (+6 browser) |
| `0d84c71` | panel field layout: the labels wrapped one character per line, and the separator failed AA |
| the final commit | this report and the run manifest |

Test totals at the final state: **317 CPU · 56 real · 22 architecture · 30 browser**,
`tsc` clean, production and single-file builds verified. No weights were downloaded and no
GPU was used at any point; all real-model work ran on the local GPT-2 cache on CPU.
