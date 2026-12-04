# NOEMA — Technical Architecture

---

## 1. Shape of the system

**Modular monolith + isolated GPU worker.** Not microservices. The brief's §9 lists 13
core services; building 13 deployables before the interaction loop works is premature
abstraction (§15). The services are *modules* with explicit interfaces, in one deployable,
and they become separate processes only where the boundary is forced by hardware (GPU
workers) or by trust (public API).

```
┌───────────────────────────── Browser ────────────────────────────┐
│  Chat view   │   Explore view   │   Graph view                    │
│              └──────────┬───────┘                                 │
│        Realities store (client cache + optimistic)               │
│        Graph model (single source: server)  ← 6 renderers        │
└─────────────────────────┬────────────────────────────────────────┘
                          │  WebSocket: text frames + control frames
┌─────────────────────────▼────────────────────────────────────────┐
│                     NOEMA Core (FastAPI)                         │
│                                                                  │
│  Conversation ── Reality Store ── Reality Graph                  │
│                        │                                         │
│  Intervention Registry (versioned specs + vector store)          │
│                        │                                         │
│  ★ Intervention Compiler   validity · invalidation · cost        │
│                        │                                         │
│  Generation Coordinator    queue · stream · pause · fork         │
│                        │                                         │
│  Dynamic Steering Controller    schedules · guardrails           │
│                        │                                         │
│  Capability Registry    measured, per (model,runtime,precision)  │
│                        │                                         │
│  Runtime Adapter interface                                       │
└─────────────────────────┬────────────────────────────────────────┘
                          │ gRPC / HTTP over queue
        ┌─────────────────┴──────────────────┐
        │                                    │
┌───────▼────────────┐            ┌──────────▼──────────┐
│ HF worker (dev)    │            │ vLLM worker (prod)  │
│ exact, slow, CPU   │            │ NNsight or MIA      │
│ golden-oracle role │            │ batching, CUDA graph│
└────────────────────┘            └─────────────────────┘
```

**Why the compiler sits in the middle:** it is the only component that can decide whether a
user's request is *honest*. Everything above it is UI; everything below it is someone
else's kernels.

---

## 2. Component responsibilities

| Component | Owns | Explicitly does not |
|---|---|---|
| Conversation | messages, prompt assembly, context windowing | know what an intervention is |
| Reality Store | persistence, provenance, hashing | decide validity |
| Reality Graph | parent/child edges, ancestry queries, comparison sets | layout / rendering |
| Intervention Registry | spec schema, versioning, vector storage, hashes | decide support |
| **Intervention Compiler** | validity gates, cache invalidation, cost estimate, composition conflicts | execute |
| Generation Coordinator | scheduling, streaming, pausing, forking, cancellation | interpret interventions |
| Dynamic Steering Controller | per-step coefficient evaluation, guardrail tripwires | change specs |
| Capability Registry | measured support matrix + envelopes + overhead | be a static config file |
| Runtime Adapters | attach interventions at real hook points, report what happened | make policy |
| Graph Engine (client) | layout, rendering, interaction | own graph data |

**Rule:** the compiler never touches a tensor; the adapter never makes a policy decision.
This split is what makes the weird cases testable in isolation.

---

## 3. Data flow — one fan-out, end to end

```
1. Client sends {kind:"fanout", prompt, base_config, variants:["technical","critical","baseline"]}
2. Compiler validates each variant against Capability Registry
      → any unsupported variant is dropped and reported to the client  (UI shrinks the menu)
3. Coordinator creates N GenerationJobs sharing one parent (prompt-only) state
4. One worker loads model once; N sequences share the weights and the prompt prefill ─┐
5. Per decode step, the Steering Controller evaluates each variant's schedule          │
6. Streamed tokens → WS frames, tagged with reality_id and step index                 │
7. Guardrail runs on a rolling window per sequence; a trip pauses that sequence only ─┘
8. On completion: Reality rows + intervention hashes + measured timings are persisted
9. Graph edges: N children of the same root, relation=fanout, sibling_of each other
```

Step 4 is the reason fan-out is affordable and step 8 is the reason it is trustworthy.

---

## 4. ★ The Intervention Compiler

The only genuinely novel backend component, and the one the product's honesty rests on.

### 4.1 Interface
```python
plan = compile_plan(
    parent: ExecutionState,          # cached token range, active specs per layer, dtype
    requested: Config,               # the configuration the user asked for now
    caps: ModelCapabilities,         # measured
) -> Plan

Plan = Reuse(from_token) | Recompute(from_token, reason) | Reject(reason) | Warn+Plan
```

### 4.2 The invalidation algorithm
```
cached_range = (0, T_cached)

for L in layers(parent.active_specs) ∪ layers(requested.specs):
    old_mask = positions_of(parent.active_specs[L]) ∩ cached_range
    new_mask = positions_of(requested.specs[L])     ∩ cached_range
    if old_mask ∪ new_mask ≠ ∅:
        first_dirty = min(old_mask ∪ new_mask)
        → Recompute(from_token=first_dirty, reason=…)

if dtype(parent) ≠ dtype(requested):        → Recompute(from_token=0)
if parent.model_revision ≠ requested:       → Reject
if any spec unsupported:                    → Reject
otherwise                                   → Reuse(from_token=T_cached)
```

Note the `old_mask` term. It is not enough to check the *new* configuration: **removing**
an intervention that was active during cached generation invalidates just as hard as
adding one. This asymmetry is the exact bug measured in `exp2` Contract B, where α was set
to 0 at the fork and the cache was wrongly reused.

### 4.3 Why it must be a compiler and not a check
Because the answer depends on **layer × position × step** jointly, and it changes as
schedules execute. A per-request boolean cannot express "this edit is safe for layers 14+
after token 40 but not for layer 6 before token 40". The compiler produces a *plan object*
that the coordinator executes and that the Reality records — which is also what makes the
UI's "Rebuilt from token 41" statement verifiable rather than decorative.

### 4.4 Cost model (must be measured, then calibrated)
`cost = α_prefill · tokens_recomputed + β_decode · tokens_remaining`, with α/β from the
Capability Registry's measured throughput at the target batch size. The compiler surfaces
this *before* the user commits a fork — the difference between 2.5× (measured, small seq,
CPU) and 1.0× on a batched GPU changes whether a product can offer cheap forking at all.

---

## 5. Runtime adapter layer

One interface, several backends. **Not** one runtime for everything (ADR-003).

```python
class RuntimeAdapter(Protocol):
    caps: ModelCapabilities                     # measured, not declared
    def load(self, model_id, revision, dtype) -> ModelHandle: ...
    def prefill(self, handle, tokens) -> ExecutionState: ...
    def decode(self, state, specs, n, on_token) -> ExecutionState: ...
    def apply(self, state, specs, mask) -> None: ...
    def checkpoint(self, state) -> CheckpointId: ...
    def restore(self, cid) -> ExecutionState: ...
    def capture(self, state, layers, kinds) -> dict: ...
    def measure(self) -> BenchReport: ...
```

| Adapter | Role | Justification |
|---|---|---|
| **HF + raw PyTorch hooks** | dev, CI, exactness oracle | total control; every experiment in this repo runs on it; no CUDA-graph constraints |
| **NNsight / vLLM** | product serving | `tracer.iter[slice]` gives per-step intervention (R7); paged attention and batching for free |
| **IBM MIA (vLLM-Hook)** | high-throughput alternative | keeps CUDA graphs, +3.7–5.6 % TPOT (R8); pins vLLM 0.32.0 |
| TransformerLens | optional, named-activation ergonomics | not on any latency path |
| llama.cpp | **out of scope** | no practical activation access; would be prompt-only — an honesty violation |

**Adapter obligations:** report `kv_reuse_after_edit` (the R5 contract) explicitly. An
adapter that cannot answer it is not registrable, because the compiler cannot function
without it.

**Finding that shapes this layer (R12):** the transformers attention-interface patch is
process-global. A naive per-request install/uninstall leaks state between requests (I
reproduced the leak and then verified the fix: `restore_clean = true`). Production must
therefore either dispatch inside the wrapper on request context or run one engine per
intervention regime — a real design constraint on multi-tenancy, discovered by running the
code rather than reading it.

---

## 6. Reality lifecycle

```
created ──▶ configured ──▶ executing ──┬─▶ completed ──┬─▶ kept
   (root)                    │          │              └─▶ forked ──▶ (children)
                             │          └─▶ interrupted ──▶ resumed | abandoned
                             └─▶ rejected (compiler) | failed (runtime)
```

Transition rules:
- `executing → completed` requires a terminal token or an explicit stop **and** a guardrail
  pass (or a recorded trip).
- `completed → forked` may create children but never mutates the parent. Realities are
  **immutable** after completion; edits create children. This is what makes the graph
  trustworthy and comparison meaningful.
- A Reality's configuration is frozen at creation. Changing a control mid-stream creates a
  child Reality whose `relation` records `fork_at_token` and whose execution block records
  whether the prefix was reused or recomputed.

---

## 7. Storage

| Data | Store | Why |
|---|---|---|
| users, conversations, Realities, graph edges, configs | **PostgreSQL** | transactional, relational ancestry, `ltree`/recursive CTEs for ancestry |
| intervention specs + vectors | Postgres (spec rows) + object store (vector blobs, content-addressed) | vectors are immutable and hash-referenced |
| validation records, control cards | Postgres | joins against capability registry |
| token streams / per-step logits **if captured** | **Zarr** or Parquet, object store | columnar, chunked, cheap; never in Postgres |
| checkpoints (KV state) | object store, TTL-managed | large, ephemeral, expensive |
| experiment tracking | **MLflow** (self-hosted) | phase 1 needs run lineage more than pretty charts |
| analytics | Parquet + DuckDB | no warehouse until there is traffic |

**Storage policy (brief §9: "do not store every activation tensor"):**
- Default: **no** activation capture. Tokens, logits summary (top-k), timings only.
- Opt-in per Reality: capture selected layers for a bounded window (≤ 512 tokens).
- Hard caps with a quota per user; captures expire in 7 days unless pinned.
- Checkpoints are reference-counted and evicted LRU; a Reality whose checkpoint is gone
  still replays correctly (it recomputes) — degradation is honest, not corrupting.

Estimated sizes: a Reality row is ~2 KB. A 512-token, 24-layer, 896-dim fp16 capture is
~22 MB — which is why it is opt-in and expiring.

---

## 8. GPU execution model

Constraints that drive the design:
- One model in VRAM, many users (brief §9). Never one instance per branch.
- A branch is a **sequence within a batch**, not a new engine.
- Interventions are per-sequence, so the engine must support per-sequence intervention
  state (NNsight/MIA do; naive HF does not, which is why HF is dev-only).

```
GPU worker
├── model (loaded once, pinned revision)
├── continuous-batch scheduler
│   └── batch = { seq_1(intervention A), seq_2(B), seq_3(none), … }
├── per-sequence intervention state (specs, schedule cursor, guardrail window)
├── KV pool: paged; checkpoints = copy-on-write snapshots
└── admission control: max sequences/user, max concurrent fans, priority classes
```

Scheduling policy for Slice 0:
- Fair-share per user, smallest-first within class.
- Fan-out children are **one job group** — they are scheduled together or not at all, so
  latency is comparable across siblings (otherwise comparison is confounded by
  time-varying batching).
- Cancellation is per-sequence and must not free the shared model.
- Guardrail trip = pause that sequence, release its decode slots, keep KV alive for resume.

Not designed yet, deliberately: multi-GPU tensor parallel (MIA supports TP for
capture/steer but PP is unsupported, R8), autoscaling, spot-instance preemption.

---

## 9. Frontend architecture

- React + TypeScript, custom design system, no component library (the visual language is
  the product; a generic kit would fight it).
- **One graph model, N renderers** (ADR-006). The renderer is a pure function of
  `(nodes, edges, viewState)`; it may not query the server or mutate the graph.
- Streaming via WebSocket; control frames (`steer`, `pause`, `fork`) share the socket.
- Optimistic UI for local state; **never** optimistic for provenance — a Reality appears in
  the UI only once the server has committed it with hashes.
- Chat is the default route; Explore and Graph are explicit navigations, so a user who
  never opens the graph never downloads its bundle (route-level code splitting).

---

## 10. Security and multi-tenancy (Phase 8, but designed for now)

- Interventions are **code-adjacent**: an intervention spec must be a closed, validated data
  structure. No user-supplied Python reaches a worker. Schemas are `additionalProperties:
  false`.
- Vector blobs are content-addressed and scanned for size/shape/dtype on ingest.
- The process-global hook problem (R12) is a **tenant-isolation hazard**: one request's
  attention patch affects every concurrent request in that process. Until per-request
  dispatch is proven, attention interventions run in a separate worker process pool from
  plain chat.
- Per-user GPU-seconds accounting is a first-class metric, not an afterthought, because
  pricing depends on it.

---

# Phase 0.5 amendments

Three changes to the architecture above, from the evidence audit
(`PHASE_0_5_EVIDENCE_AUDIT.md`). The section text is preserved; these supersede where they conflict.

1. **`target.stream` is mandatory** (§5, adapters). exp10b measured
   `resid_post(6) ≡ resid_pre(7)` exactly (Δlogit 0.0) while `resid_pre(6)` vs `resid_post(6)`
   differ by 0.93. Adapters must publish a stream mapping and CI must assert cross-adapter
   equivalence (CN-1). A `layer`-only spec is now invalid (ADR-013).

2. **The compiler also consults schedules** (§4). A step-indexed spec that fired at any step
   before the cached token count is dirty. The invalidation rule in
   `BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` §4 is normative and supersedes the sketch in §4.2
   above — in particular the `old_mask` term (removal invalidates) is stated there explicitly.

3. **Blast radius of global hooks is a scheduling constraint, not just a caveat** (§5, §8).
   Because the attention-interface patch is process-global, attention interventions run in a
   separate worker pool from chat, and Slice 0 fan-out uses **only** residual-stream and
   logit-space interventions. Enforced by the capability registry, not by discipline.
