# NOEMA — Testing Strategy

The product's central claim is *"the fork you get is the fork you asked for."* Every test
below exists to make that claim falsifiable.

---

## 1. Inference correctness

### T-1.1 Identity test (cheapest, catches the worst bugs)
With α=0 (or no interventions), a generation must be **bit-identical** to the baseline.
Measured precedent: `exp1` α=0 → KL **0.0000**, 0/20 flips. Any nonzero KL at α=0 means the
hook is mutating state, the mask is wrong, or a global patch leaked.

### T-1.2 Known-answer tests against a reference adapter
The HF adapter is the oracle. For a fixed prompt/config, the production adapter (vLLM/MIA)
must produce identical tokens under greedy decoding. Divergence is either a kernel-precision
difference (acceptable, recorded as `config_equivalent`) or a bug (not acceptable — must be
distinguished by a second run at matched precision).

### T-1.3 Hook-firing tests
Every intervention asserts the number of times it fired equals the expected
layers × steps. Measured precedent: multi-layer exp1 fired 40 times for 2 layers × 20 steps.

### T-1.4 Position-mask tests
For each `scope ∈ {all, prompt, generated, last, span}` × `applies_at ∈ {every_step,
prefill_only}`, assert the resolved mask matches the expected indices and that
`prompt`/`prefill_only` is a genuine no-op during cached decoding (documented trap, R5 C).

### T-1.5 Mechanism attribution tests
Every intervention's declared `kind` must be validated structurally: a `logit_bias` spec
must be routed to the sampler and must not register a residual-stream hook; an
`activation_steer` must not touch logits. This is the code-level enforcement of §10.1.

### T-1.6 Unsupported-intervention rejection
Requesting an unsupported `(model, runtime, kind, layer)` must fail with a typed error naming
the missing capability — never silently no-op. And the UI must not have offered it (see T-4.1).

---

## 2. Cache and branching correctness — the critical suite

### T-2.1 Contract A — future-only change reuses cache soundly
Fork with an edit that only affects tokens after the fork. Cached continuation must equal a
from-scratch run of the same configuration. (exp2: `match = true`.)

### T-2.2 Contract B — retroactive change must recompute
Fork with an edit affecting tokens ≤ k. The compiler must return `Recompute(from_token =
min dirty)`, and the naive-reuse path must be **unreachable** from the API surface. Assert
both: (a) the compiler's decision, and (b) that the produced text equals a from-scratch run
and does **not** equal the stale-cache text. (exp2: `cached_equals_recompute = false`.)

### T-2.3 Dirty-index minimality
Recomputing from index 41 rather than 0 when only position 41+ is dirty. Assert the computed
`from_token` is the minimum dirty index, not conservatively 0. (Prevents "correct but 10×
too slow".)

### T-2.4 Removal is as dirty as addition
Deleting an intervention that was active over the cached range must invalidate identically.
This is the specific asymmetry behind exp2 Contract B and the most likely regression.

### T-2.5 Checkpoint fidelity
Restore a KV checkpoint and continue: greedy → identical tokens; sampled → identical only if
RNG state was checkpointed (assert the UI label flips accordingly).

### T-2.6 Garbage-collected checkpoint
A Reality whose checkpoint was evicted must still replay via recomputation, with
`cache="recomputed"` recorded. Never a silent approximation.

---

## 3. Reality correctness

- **T-3.1** Every Reality's `config_hash` resolves to stored specs; every `vector_ref` resolves
  to a content-addressed blob.
- **T-3.2** Text↔token round-trip: `decode(token_ids) == text` for every stored Reality.
- **T-3.3** Ancestry acyclicity; `parent_ids` all exist; `relation.type` matches an event in
  the audit log.
- **T-3.4** Immutability: attempt to mutate a completed Reality must fail at the storage layer.
- **T-3.5** Replay-mode labelling: force version mismatch and assert the label degrades from
  `exact` to `config_equivalent`/`approximate`, never the reverse.
- **T-3.6** Fan-out grouping: all siblings share `cycle_id`, the same prompt tokens, and were
  scheduled in the same batch (assert from execution metadata, not from intent).

---

## 4. Graph correctness

- **T-4.1** Control-list generation: for every `(model, runtime)` the rendered control set is a
  subset of the capability registry's supported set. Automated snapshot test per model.
- **T-4.2** Renderer equivalence: for an identical `GraphModel`, all six styles produce
  identical node and edge sets (only geometry differs).
- **T-4.3** Layout determinism: same graph + style ⇒ identical positions (seeded).
- **T-4.4** Edge fidelity: every rendered edge maps to a stored relation; no rendered edge
  lacks a stored counterpart (catches "decorative convergence").
- **T-4.5** Graph operations never mutate the store; only their API calls do.
- **T-4.6** Degenerate inputs: 1 node, 1 root with 30 children, a combine of two deep trees.

---

## 5. Product/UX correctness

- **T-5.1** §17 script as an end-to-end test: run the civilisation prompt, fan out, fork
  forward, fork-and-revise, compare, save. Assert the recorded coverage matches
  `PRODUCT_REQUIREMENTS.md` §9.
- **T-5.2** Honesty assertions (the important ones):
  - after live steering, tokens before the switch are unchanged (R6 property);
  - a recomputed fork is labelled recomputed;
  - a control with no ControlCard is not rendered;
  - "instant" never appears in steering copy (lag is measured, R6).
- **T-5.3** Taxonomy in copy: no UI string calls a logit bias or a prompt change "steering".
  Enforced by a string lint over the copy table.
- **T-5.4** Chat-only path: a scripted session completes every essential task without opening
  the graph.

---

## 6. Performance

Measured on named hardware, committed to `BENCHMARKS.md`, with the JSON artifact linked:

| Test | Metric |
|---|---|
| T-6.1 baseline | tokens/s, TTFT, p50/p95, batch 1/4/16 |
| T-6.2 +1 spec / +2 / +4 | % overhead vs baseline |
| T-6.3 schedule active | % overhead vs static |
| T-6.4 capture on/off | % overhead, memory |
| T-6.5 fan-out ×4 | wall-clock vs 4 sequential; per-sibling latency spread |
| T-6.6 fork reuse vs recompute | wall-clock, and the actual reuse hit ratio |
| T-6.7 concurrency | 1/4/16 users, mixed regimes; guardrail FP rate |
| T-6.8 memory | VRAM peak, KV pool behaviour, checkpoint footprint |

**Rule:** no performance claim appears in product copy, pricing, or a README until its row
in `BENCHMARKS.md` has a hardware name and a date.

---

## 7. What "phase complete" means

Per §14: a phase is complete when its acceptance criteria **pass**, verified by tests that
can fail — not when code exists. Concretely, each phase's report must include:

1. the criteria, each marked pass/fail with the test id;
2. the command to reproduce;
3. measured numbers where relevant;
4. an explicit list of what was *not* verified.

---

## 8. Test infrastructure plan

- `tests/unit/` — pure logic: compiler decisions, masks, schema, scoring.
- `tests/property/` — Hypothesis over intervention specs (masks, resolution, hashing);
  cache invalidation is a natural property: *any* spec edit touching ≤ k ⇒ recompute.
- `tests/integration/` — the R5 contracts against a **fake adapter** (runs on CPU in CI, no
  GPU), plus the real HF adapter nightly.
- `tests/e2e/` — Playwright over the §17 script.
- `tests/nightly_gpu/` — certification harness, benchmarks; artifacts to `BENCHMARKS.md`.

The fake adapter is a first-class artifact: it encodes the *contract* (which positions were
touched, what was cached) and lets the compiler's logic be tested exhaustively on the dev
machine before any GPU exists. This is how Phase 2 can start with a tested core.
