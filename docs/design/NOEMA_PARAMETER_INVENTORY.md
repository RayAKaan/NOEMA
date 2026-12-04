# NOEMA parameter inventory

**Method.** Every row below was read from the repository, not from a design brief: the store's
`ControlConfig`, the payload builder `buildConfig()`, the wire types in `web/src/types/api.ts`,
the pydantic `Config` and `InterventionSpec` in `core/schema/intervention.py`, and the adapter's
`capabilities()` payload. Constraints are quoted from the field metadata, not estimated.

**The rule this document exists to enforce:** a control may exist only for a value the backend
accepts, and a value the backend accepts and the browser sends must be reachable from the
interface. Row 3 was added because it failed that second test.

## Generation parameters (sent with every branch)

| # | Display | Internal (`ControlConfig`) | Wire (`BranchPayload`) | Type | Constraint (source) | Default | Step | Control | Status |
|---|---|---|---|---|---|---|---|---|---|
| 1 | α strength | `alpha` | `config.interventions[].alpha` | float | `alpha_envelope` from `/api/capabilities` (currently ±64, both adapters) | 0.6 | 0.05 | arc + slider + number | EXPLORATORY (ADR-020) |
| 2 | Target layer | `layer` | `config.interventions[].target.layers[]` | int | `supported_layers` from capabilities | 1 | 1 | segmented | SUPPORTED |
| 3 | Target stream | `stream` | `config.interventions[].target.stream` | enum | `supported_streams` from capabilities | `resid_pre` | — | segmented | SUPPORTED |
| 4 | **Temperature** | `temperature` | `config.temperature` | float | **`Ge(ge=0.0)` — no upper bound** (`Config.temperature`) | 0.0 | 0.05 | **slider (added this pass)** | SUPPORTED |
| 5 | Repetition guard | `guardrail` | `guardrail_threshold` | float | UI range 0.1–0.9; engine compares against `guardrail_threshold` | 0.4 | 0.05 | slider | SUPPORTED |
| 6 | Max new tokens | `maxNewTokens` | `max_new_tokens` | int | UI 4–64; no schema maximum | 24 | 4 | slider | SUPPORTED |

Note the deliberate name differences: `maxNewTokens` (store) → `max_new_tokens` (wire), and
`guardrail` (store) → `guardrail_threshold` (wire). A previous revision read `state.config.max_new_tokens`
and `state.config.guardrail_threshold` in two places; the compiler caught both (DW-21).

## Sampling parameters present in the schema but not in the single-branch path

| # | Display | Field | Type | Constraint | Reachable? | Where it IS reachable |
|---|---|---|---|---|---|---|
| 7 | top-p | `Config.top_p` | float | `Gt(gt=0.0), Le(le=1.0)` | **no** — `BranchConfig` has no `top_p` field, so it cannot be sent | nowhere yet |
| 8 | seed | `Config.seed` | int \| null | none | **only via fan-out** | `POST /api/fanout` (`seeds[]`) |

`top_p` is therefore recorded as **NOT EXPOSED**: the interface must not show a control it
cannot deliver. Adding it means adding `top_p` to `BranchConfig` and to `buildConfig()` — a
backend-contract change, which is why it is deferred rather than improvised.

## Fan-out axes (`POST /api/fanout`)

| # | Axis | Field | Notes |
|---|---|---|---|
| 9 | temperature | `temperatures[]` | one child per value |
| 10 | alpha | `alphas[]` | one child per value; distinct from the branch α |
| 11 | seed | `seeds[]` | one child per value |
| 12 | budget | `budget` (tokens) | worst case = shared prompt + n × max_new_tokens; refused with a shortfall |
| 13 | n | `n` | optional cap over the declared axis product |

There is no `top_p` axis. The panel offers exactly these three, because those are the three the
server accepts (`core/fanout.py::AXES`).

## Run and lifecycle parameters

| # | Field | Where | Meaning |
|---|---|---|---|
| 14 | `with_guardrail` | `BranchPayload` | always `true` in the client; the guard cannot be silently disabled |
| 15 | `continue_from_parent` | `BranchPayload` | Phase 1.2: the server appends to the parent's stored ids |
| 16 | `expect_parent_token_count` | `BranchPayload` | optional staleness guard, unused by the UI today |
| 17 | `prompt_token_ids` | `BranchPayload` | explicit sequence; validated server-side, never trusted |

## Read-only capability facts the interface displays

From `GET /api/capabilities`: `model_id`, `revision`, `precision`, `tokenizer_hash`,
`supported_kinds`, `supported_streams`, `supported_layers`, `alpha_envelope`,
`kv_reuse_after_edit`, `per_sequence_interventions`, `batch_isolated`. The control surface is
built *from* this payload, so an adapter that omits `mlp_out` cannot offer it.

## Gaps this inventory records

| Gap | Consequence | Owner |
|---|---|---|
| `top_p` unreachable | a schema parameter no user can set | needs a `BranchConfig` change (backend contract) |
| `seed` unreachable for a single branch | reproducibility cannot be requested outside fan-out | same |
| no preset storage | configurations cannot be named and reused (directive §7.3) | frontend, not started |
