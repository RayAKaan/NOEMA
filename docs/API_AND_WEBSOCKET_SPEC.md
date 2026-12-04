# NOEMA — API and WebSocket Specification

REST for state, WebSocket for everything that streams or can be steered mid-flight.
Versioned under `/v1`.

---

## 1. Principles

1. **Every response that describes a Reality carries its provenance**, or a link to it. No
   summary endpoint that strips the honesty fields.
2. **Errors are typed** (`SLICE_0_TECHNICAL_DESIGN.md` §9), never `500 unknown`.
3. **The compiler's disclosures are surfaced verbatim.** The UI may style them; it may not
   rewrite them.
4. **Unsupported capabilities are absent from payloads, not `null`-ed.** A control list is
   generated from the registry; if a control is unsupported it does not appear as an entry with
   `enabled: false` (which invites a client to enable it).
5. **No endpoint accepts a raw intervention spec without a capability check** in the same
   transaction.
6. **A subsystem that is off is absent, not degraded.** When the decision subsystem is disabled
   its two endpoints still answer, and say `disabled` in the answer; nothing else in the API
   changes shape. See §8.

---

## 2. REST endpoints

### `GET /v1/models`
```json
{"models": [{
  "identity": {"id":"Qwen/Qwen2.5-0.5B-Instruct","revision":"b2f4…","precision":"bfloat16"},
  "capabilities": {
    "interventions": [
      {"kind":"activation_steer","streams":["resid_pre"],"layers":[6,10,14],
       "alpha_envelope":[0.0,0.55],"validated":true,
       "per_sequence":true,"batch_isolated":true},
      {"kind":"logit_bias","streams":["logits"],"validated":true}
    ],
    "kv_reuse_after_edit": {"future_only": true, "retroactive": false},
    "max_fanout": 4,
    "measured": {"ttft_ms":null,"tokens_per_s":null,"as_of":null}
  },
  "controls": [ /* Everyday control cards, already filtered by tier+validation */ ]
}]}
```

### `POST /v1/conversations` → `{conversation_id}`

### `POST /v1/conversations/{id}/messages`
```json
{"text": "Help me develop a new theory for why a civilisation might disappear."}
→ {"reality_id":"rl_…","ws":"/v1/stream?reality=rl_…"}
```
Creates a `planned` Reality and returns immediately; tokens arrive over WS.

### `GET /v1/realities/{id}`
Full Reality document (`REALITY_ENGINE_IMPLEMENTATION_SPEC.md` §3) plus:
```json
{"ancestry": {"parent": {...}, "fork_at_token": 41, "siblings": ["rl_…","rl_…"],
              "children": 2},
 "plan": {"kind":"recompute","from_token":0,"reason":"intervention_overlap",
          "disclosures":["Rebuilt from the start: this change affects text you already had."]},
 "replayable": "config_equivalent"}
```

### `GET /v1/realities?conversation_id=&model=&control=&replayable=`
Paged list. Each item is a summary that **still includes** `config_hash`, `plan.kind`,
`replayable`, and `flags`.

### `POST /v1/explore`
```json
{"parent_reality_id":"rl_…","variants":["baseline","perspective","constraint","resample"],
 "max_tokens_per_sibling": 40}
→ {"cycle_id":"cy_…",
   "accepted":[{"variant":"baseline","reality_id":"rl_…"},
               {"variant":"perspective","reality_id":"rl_…"}],
   "dropped":[{"variant":"constraint",
               "reason":"CAPABILITY_UNSUPPORTED",
               "detail":"logit_bias not validated for this model revision"}],
   "shared_checkpoint_id":"ck_…",
   "sequential": false}
```
**`dropped` is a first-class response field.** The client must render the shrinkage.

### `POST /v1/realities/{id}/fork`
```json
{"fork_at_token": 41,
 "config": {"interventions":[{"kind":"activation_steer","stream":"resid_pre","layer":14,
                              "alpha":0.35,"vector_ref":"vec:…","scope":"generated"}]}}
→ {"reality_id":"rl_…",
   "plan":{"kind":"recompute","from_token":0,
           "disclosures":["Rebuilt from the start: this change affects text you already had."]},
   "estimated_cost_ms": 420}
```
The client **must** display `plan.disclosures` before calling `/continue`; the spec
requires a confirm token for `recompute` plans (see §3.6).

### `POST /v1/realities/{id}/continue`
```json
{"max_new_tokens": 120, "confirm_plan_digest": "sha256:…"}
→ {"reality_id":"rl_…","ws":"/v1/stream?reality=rl_…"}
```
`confirm_plan_digest` binds the execution to the plan the user was shown. If the plan changed
between fork and continue (model revision bump, checkpoint eviction), the request is rejected
with the new plan — the user is never silently given a different operation than the one priced.

### `GET /v1/realities/{id}/ancestry` → graph nodes/edges for the minimal renderer

### `POST /v1/compare`
```json
{"reality_ids":["rl_a","rl_b"],"max":5}
→ {"text_diff":[…],
   "config_diff":[{"field":"interventions[0].alpha","a":0.35,"b":0.55}],
   "execution_diff":{"cache":{"a":"reused","b":"recomputed"}},
   "mechanical_summary":"Differ only in perspective strength (mid → high).",
   "caveat":"Perspective measured on 6 test prompts: effect on 4, none on 2."}
```

---

## 3. WebSocket protocol

`GET /v1/stream?reality={id}` → upgrade. JSON frames, one per line conceptually.

### 3.1 Server → client

| `type` | payload | notes |
|---|---|---|
| `hello` | `{reality_id, plan, disclosures[], model, capabilities_digest}` | always first; client renders disclosures before first token |
| `token` | `{index, text, token_id, guardrail_score}` | `text` is the incremental piece |
| `checkpoint` | `{token_index, checkpoint_id}` | emitted when a forkable point is committed |
| `guardrail` | `{tripped, signal, value, threshold, action:"pause"}` | generation pauses; KV retained |
| `paused` | `{reason, resumable:true}` | |
| `sibling` | `{cycle_id, reality_id, status}` | fan-out progress per sibling |
| `done` | `{stop_reason:"stop"|"length"|"guardrail"|"user"|"error", timings, batch, reality}` | final `reality` is the full document |
| `error` | `{code, detail, retryable}` | typed per §9 of the technical design |

### 3.2 Client → server (control frames)

| `type` | payload | supported in Slice 0 |
|---|---|---|
| `stop` | `{}` | yes |
| `pause` | `{}` | yes |
| `resume` | `{}` | yes |
| `set_alpha` | `{intervention_id, alpha}` | **no** — Phase 4 (T-4.1); server replies `CAPABILITY_UNSUPPORTED` |
| `ping` | `{}` | yes |

`set_alpha` is included in the protocol now, but **rejected** until Phase 4. This is deliberate:
the frame type exists so that when it becomes supported, nothing about the wire format changes;
until then, the server's refusal is the honest behaviour and the client must not offer the
control. Documenting an unsupported frame is not the same as implementing a fake control —
the refusal path is tested.

### 3.3 Ordering and completeness guarantees

- `hello` before any `token`.
- `token.index` strictly increasing within a Reality.
- Exactly one terminal frame (`done` or `error`) per stream.
- On reconnect mid-stream: client calls `GET /v1/realities/{id}` to reconcile; the server
  resumes from the last committed token and sends the remaining tokens with correct indices.
  Duplicate indices must be de-duplicated by the client (idempotent by `index`).
- Backpressure: the server may coalesce `token` frames; token *ids* are always complete even if
  `text` is chunked.

---

## 4. Data models (shared TypeScript types generated from JSON Schema)

The spec schemas live in `core/registry/schemas/` and are exported to `web/src/types/` by a codegen
step in CI. Manual duplication of a schema is a build failure. Reason: the intervention taxonomy
is enforced by schema; if the frontend can hand-write a spec, §10.1 of the brief is unenforceable.

---

## 5. Auth (minimal for Slice 0, designed for Phase 6)

Single dev user, bearer token from env. But: every request carries a `user_id` in the domain
layer from day one, and every cost record is attributed, so quotas and billing are additive
rather than a refactor.

---

## 6. Rate limiting and budgets

- Per-user concurrent streams cap (default 2; fan-out counts as one group).
- Per-user daily generation-token budget, checked *before* dispatch.
- On `BUDGET_EXCEEDED`, the server refuses **before** spending anything and returns the remaining
  budget — never after the generation has run.

---

## 7. Contract tests (API-level, run in CI without a GPU)

| ID | Assertion |
|---|---|
| API-1 | `/v1/models` never reports a control without a ControlCard |
| API-2 | `/v1/explore` drops unsupported variants and reports them in `dropped` |
| API-3 | `/v1/fork` returns `plan.disclosures` for every non-trivial change |
| API-4 | `/v1/continue` with a stale `confirm_plan_digest` is rejected with the new plan |
| API-5 | WS `hello` precedes every `token`; exactly one terminal frame |
| API-6 | `set_alpha` returns `CAPABILITY_UNSUPPORTED` in Slice 0 |
| API-7 | Every `done.payload.reality` satisfies all Reality invariants (I-1…I-10) |
| API-8 | Reconnect mid-stream reconciles without duplicating or dropping tokens |
| API-9 | BCC: budget is checked before dispatch (spend never exceeds budget) |

---

## 8. Decision service endpoints (`/api/decision/*`, Phase 1.3)

Two endpoints, both **advisory only**. Neither can create a Reality, plan a cache reuse, touch a
checkpoint or start a generation. Under the naming rule in §1.6 the whole subsystem is omitted
from the client's world when it is off — but these two endpoints are the exception that proves it:
they are the *instrument* for the subsystem, so they stay callable and report `disabled` honestly
instead of 404-ing and leaving a client to guess.

Note the path prefix: `/api/decision/*`, not `/v1/*`. These are not part of the versioned product
API; they are the Phase 1.3 decision surface, and they are mounted next to `/api/health`,
`/api/reality/{id}` and the other internal endpoints that already exist under `/api`.

### `GET /api/decision/status`

Reads the live orchestrator and its provider. **Never a hard-coded capability list**, so the
answer cannot drift from what the process actually holds.

```json
{
  "mode": "disabled",                       // disabled | shadow | suggest | active
  "policy": "default",
  "provider": {
    "provider": "none",                     // none | deterministic | deterministic_v2 | deterministic_v1 | laya_http
    "ready": false,
    "state": "disabled",                    // ready | degraded | disabled | error
    "detail": "no decision provider is configured"
  },
  "capabilities": null,                     // provider's declared capabilities, or null
  "fallback": {
    "provider": "deterministic",
    "ready": true,
    "detail": "deterministic rules; always available"
  }
}
```

* `provider` names the *ruleset*, not just the family: `deterministic` is ruleset v3 (the current
  baseline), `deterministic_v2` is the frozen Phase 1.4 ruleset and `deterministic_v1` the frozen Phase
  1.3 one; the frozen rulesets stay addressable so a comparison can always be re-run. A client that
  renders the provider name should render the version with it (`results[].provider_version`), because
  the name `deterministic` has meant v2 and v3 in different phases and the rulesets differ by more than
  ten points of held-out accuracy.
* `state` is the only field a client should branch on to decide whether a *model* is behind the
  answer. `ready: true` for the fallback is unconditional and deliberately so: the deterministic
  rules have no weights, no health check and no failure mode that ends in silence.
* `capabilities` is `null` rather than `{}` when no provider is configured — absence, per §1.4.
* In this phase the honest reading of this endpoint on a stock deployment is exactly the payload
  above: `disabled`, no provider, deterministic fallback ready. LAYA is implemented, pinned and
  **prepared but not evaluated**, so no deployment should report a LAYA provider as `ready` on the
  strength of this document alone.
* `state` for a LAYA provider distinguishes `unreachable`, `unauthorized`, `model_not_loaded`,
  `wrong_checkpoint` and `ready`. **`unauthorized` is not a formality**: the pinned service answers an
  unauthorised `/health` with `200 {"status": "ok"}` and no field naming the checkpoint (`LIVENESS_ONLY`,
  upstream #812), so a client that rendered that 200 as healthy would be showing a green light for a
  checkpoint nobody verified. It is reported as not ready (ADR-034).
* There is **no `hybrid` provider in this API**. The v3 + LAYA hybrid exists only in
  `experiments/laya/hybrid.py` as an evaluation instrument; it is absent from `PROVIDER_NAMES`, so a
  configuration naming it is refused rather than silently degrading (ADR-032).

### `POST /api/decision/preview`

Classifies one request against the fixed taxonomy. Side-effect free by construction: it builds a
`DecisionRequest` from the supplied compact state and returns the orchestrator's outcome.

Request body (all fields optional except `user_request`):

| field | type | meaning |
|---|---|---|
| `user_request` | string | the text to classify; bounded, normalised, never stored as text unless the deployment opts in |
| `current_mode` | string \| null | the view the user is in (`chat` / `explore` / `graph` / `compare`) |
| `selected_reality_types` | string[] | kinds of Reality currently selected |
| `selected_reality_count` | integer | how many are selected — `compare_realities` needs ≥ 2 |
| `context_summary` | string \| null | bounded summary of the conversation, not the transcript |
| `has_runtime_selection` | boolean | whether a runtime/plan is selected |
| `deadline_ms` | integer | the caller's budget for a decision |

Response — the full record, including the parts that make it auditable:

```json
{
  "request_id": "d_47edf42671394677",
  "mode": "disabled",
  "result": {
    "request_id": "d_47edf42671394677",
    "provider": "deterministic",
    "provider_version": "1",
    "status": "suggested",
    "decision": {"label": "compare_realities"},
    "checkpoint_revision": null,
    "abstain": false,
    "unbound": false,
    "route": "auto",
    "latency_ms": null,
    "fallback_used": false,
    "reason": "rule:compare-verbs",
    "truncated": false,
    "prediction_set": []
  },
  "verdict": {
    "status": "fallback",
    "label": "compare_realities",
    "actionable": false,
    "reasons": ["mode_disabled"]
  },
  "fallback_used": false,
  "provider_error": null,
  "deterministic_label": "compare_realities",
  "actionable": false
}
```

Rules a client must follow, each of which is enforced by a test rather than by good intentions:

1. **`actionable` is the only permission bit.** If it is false — disabled or shadow mode, a
   degraded provider, a failed gate — the caller must not act on `verdict.label`. It is false in
   this example even though the classifier is confident, because the mode is `disabled`.
2. **`route`, not confidence.** When a LAYA-backed provider is in use, `route: "review"` means the
   model declined to commit; a confidence number is never a substitute and is never a promotion
   signal (the upstream project says the same, and its `abstain` threshold is calibrated, not
   guessed).
3. **`fallback_used: true` means the answer came from the rules**, and `provider_error` says why
   the model did not answer. In shadow mode this is expected occasionally and is not an error
   state; in `active` mode it would be a fact worth reporting.
4. **`deterministic_label` is always present**, even when a model answered — it is the thing the
   model is being measured against, and a client showing a suggestion can attribute it.
5. **`checkpoint_revision` identifies the weights that produced the answer**, or is `null`. A
   suggestion that cannot name its checkpoint is not a suggestion that can be trusted.
6. **`prediction_set` is empty unless the provider is conformally calibrated.** An empty set is
   "not offered", never "no alternatives".

| ID | Assertion |
|---|---|
| API-D1 | `/api/decision/status` with no provider reports `mode: disabled` and a ready deterministic fallback |
| API-D2 | `/api/decision/preview` never mutates the store, the graph or a checkpoint (asserted by directory diff) |
| API-D3 | `actionable` is false in `disabled` and `shadow` mode for every label |
| API-D4 | A provider timeout yields `fallback_used: true`, a `provider_error` string, and does not raise |
| API-D5 | An invalid `user_request` (empty/oversized) is `422 DECISION_INVALID_REQUEST`, not a fallback |
| API-D6 | No response field reports a model as `ready` unless `health()` said so |
