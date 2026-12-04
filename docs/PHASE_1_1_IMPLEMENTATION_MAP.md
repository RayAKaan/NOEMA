# Phase 1.1 — Implementation map (written before coding)

Purpose: record where every displayed runtime field actually comes from, so the UI work that
follows can be checked against a trace rather than against intent.

Audited at `c5ec9d0`, clean tree, branch `phase-0.85-real-model`.

---

## 1. Source of truth, per field

| displayed fact | source of truth | how it reaches the browser today |
|---|---|---|
| cache mode (reused / recomputed / none) | `Reality.cache_mode`, written by `core/engine.py` **from what it did**, not from the plan | `GET /api/reality/{id}` → `execution.cache.mode` |
| cache resume position | `Reality.cache_from_token` | same |
| this run's own checkpoint id | `Reality.checkpoint_id`, set only when `Checkpoints.persist()` returned an id | same |
| checkpoint kind / position / size / compatibility | `CheckpointMeta` in `CheckpointStore` | **not exposed by any route** |
| what the cache did (cropped / restored / declined) | engine events, appended to `events.jsonl` | **not exposed by any route** |
| plan kind + resume token + reasons + disclosures + digest | `compile_plan()` | `POST /api/branch` dry run → `PlanResponse` |
| plan coverage in positions | `Plan.coverage` (Phase 1.0) | `PlanResponse.coverage` — **rendered nowhere** |
| the plan that actually executed | not persisted | **gap** |
| whether output was verified against a clean recompute | nothing performs this | **gap** |
| capabilities (streams, layers, envelope, checkpoint kinds, attention semantics) | `adapter.capabilities()` | `GET /api/capabilities` — TS type is missing most keys |
| typed refusal | `HTTPException(422, detail=…)` with `code`/`reasons` | `Refusal` in `web/src/lib/api.ts` |

## 2. Gaps this phase must close

1. **`Plan.coverage` is priced and transmitted but displayed nowhere.** `Shell.Notice` shows
   kind, `from_token`, `tokens_to_recompute`, disclosures — not the coverage block.
2. **The plan is not persisted**, so after a reload there is no way to distinguish what was
   planned from what ran. Requirement 5 forbids presenting either as the other.
3. **No route exposes checkpoint metadata or engine events**, so checkpoint kind, size,
   compatibility and restore source cannot be shown honestly. The only thing on the wire is
   `checkpoint_id`, which is not enough to distinguish a durable KV cache from a
   metadata-only record or a serialised hidden state.
4. **Nothing verifies a reuse against clean recomputation.** The requirement is to show that
   indicator *only when the runtime performed the verification* — so the honest
   implementation is an explicit, user-triggered verification that really re-runs, not a
   client-side guess.
5. **The store discards the execution result** (`plan:done` keeps the plan, drops the
   `BranchResponse`), so planned and actual cannot be shown side by side.
6. **`Capabilities` in TypeScript is a subset** of what the server sends: no
   `checkpoint_kinds`, `architecture_verified`, `attn_stream_semantics`, `kv_heads`,
   `positional_encoding`, `layer_count`. A UI cannot report "available but unverified"
   without them, and hardcoding a second list is forbidden.

## 3. Design decisions

**Backend (all additive; existing fields keep their meaning and names)**

- `Reality.executed_plan: dict | null` — the plan that was executed, persisted with the
  document. `reconstruct()` tolerates its absence so older documents still load.
  *Why persist it:* "planned" and "actual" must stay distinguishable after a reload, and the
  plan cannot be recomputed later (the parent may have moved on).
- `GET /api/reality/{id}/runtime` — one transparency document combining: persisted plan,
  observed cache outcome, checkpoint metadata from the store, and the engine's own events.
  Every block carries its own `source` and an explicit `state`, so the client renders what
  the server established and nothing else.
- `POST /api/reality/{id}/verify-reuse` — re-executes the same prompt with no cache and
  compares tokens, then records the comparison. This is the only path that can set
  `verified`. It refuses with a typed error when the branch did not reuse a cache, because
  there would be nothing to verify.

**Frontend (existing shell, palette, six graph styles untouched)**

- `RuntimePanel` — compact summary line by default (relation · reused/rebuild · checkpoint
  state), expanding to the full planned-vs-actual table. Uses `<details>`, so it is keyboard
  operable and announces its own state without extra ARIA scripting.
- Inspector's Execution section renders `RuntimePanel`, keeping every existing field in the
  expanded view.
- `Shell.Notice` gains the coverage line for the plan, and a separate **observed** line from
  the execution result. Planned and actual are never merged into one sentence.
- ControlSurface gains a capability-state list derived only from `/api/capabilities`,
  distinguishing supported / available but unverified / unsupported.
- No new graph node, no synthetic metric node, no dashboard.

**Not doing**

- No intervention mathematics change (§6) unless a correctness defect appears.
- No monetary cost, no latency-savings claim. Token positions and measured CPU ms only.
- No new transport, no auth, no fan-out.

## 4. Test plan (tests first where a state is hard to reach through the UI)

Backend: plan-vs-actual disagreement, extension coverage, tokenisation divergence, restore
success, metadata-only refusal, hidden-state limitation, corrupt refusal, incompatible
refusal, branch-after-restore, intervention accept/refuse, capability consistency, missing
optional metadata.
Browser: compact-then-expand behaviour, planned/actual separation, refusal rendering,
long output, narrow viewport, six styles still drawing the same graph.

---

## Outcome (written after the implementation)

The map above was produced before any code was changed, as §2 asks. Two of its own
predictions were wrong in a way worth recording, because they are the reason this phase found
what it found:

* The map assumed the compiler's *cost model* was the untrustworthy part. It was not. Pricing,
  the coverage vocabulary and the refusal reasons were all correct. The input **identity** was
  wrong: the parent's position and attention digests were recorded over the prompt while the
  context they described spanned the whole cache. Every UI continuation therefore priced as
  `diverged` and paid a full recompute.
* The map assumed "planned vs actual" would be a presentation problem. It was a defect
  detector. Wiring the panel to the engine's own record, and adding the verification route
  that compares a reused run against a clean one, surfaced three further cache defects that
  were silent on the happy path: an uncovered prompt tail never prefilled, a live handle whose
  digest described a shorter sequence than it held, and a guardrail stop leaving the cache
  longer than the run it belonged to.

Full account, measurements and limitations: `docs/PHASE_1_1_REPORT.md`.
Evidence and reproduction commands: `experiments/results/phase110_runtime_transparency_ui/`.
