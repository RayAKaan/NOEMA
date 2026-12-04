# NOEMA — Architecture Decision Records

Format: context → decision → consequences. Status is `accepted`, `provisional` or
`superseded`. Anything provisional names the evidence that would flip it.

---

## ADR-001 — Modular monolith + isolated GPU workers, not microservices
**Status:** accepted
**Context:** Brief §9 lists 13 core services. Nothing is built yet. §15 explicitly warns
against premature abstraction.
**Decision:** one Python deployable containing the services as modules; GPU workers as
separate processes behind an adapter interface; split out a service only when forced by
hardware isolation, trust boundaries, or measured contention.
**Consequences:** fast iteration, one schema, one migration path, trivial local dev. Risk:
the app tier and the control plane scale together. Accepted because serving is GPU-bound,
not CPU-bound, so the app tier is never the bottleneck. Public API (Phase 7) becomes its own
deployable for rate-limiting and abuse isolation.
**Revisit if:** p95 API latency exceeds budget while GPU utilisation is below 50 %.

## ADR-002 — Three runtime backends behind one adapter
**Status:** accepted
**Context:** Brief §8.2 warns against one runtime for all use cases. Measured: HF hooks give
total control but no batching and leak process-global state; NNsight/MIA give batching and
per-step intervention but pin versions.
**Decision:** HF+raw hooks for dev/CI/exactness; NNsight+vLLM for product serving; MIA as the
high-throughput alternative once validated on real hardware. One `RuntimeAdapter` protocol,
capabilities reported by measurement.
**Consequences:** more integration surface to maintain; but a single-runtime choice would
force either fake controls (HF in prod) or blind trust (vLLM without exactness checks).
**Revisit if:** MIA proves strictly better on all axes including per-request isolation.

## ADR-003 — The Intervention Compiler is the core IP; it is built first
**Status:** accepted
**Context:** exp2 measured that naive cache reuse across a retroactive edit produces a
fluent, plausible, *wrong* Reality with false provenance.
**Decision:** validity + invalidation + cost estimation is a first-class component with a
plan object, built and unit-tested before any UI, testable against a fake adapter on CPU.
**Consequences:** the honest-fork claim becomes enforceable and testable. Slower initial UI
progress. **This is the single most important decision in the programme.**

## ADR-004 — Model family: Qwen primary, OLMo secondary, Gemma excluded for now
**Status:** accepted
**Context:** verified licences via HF API. Qwen2.5-0.5B/3-4B and OLMo-3 Apache-2.0 and
ungated; Gemma gated with custom terms. MIA ships a validated Qwen2 config.
**Consequences:** commercially clean, no gate friction. Risk: single-family dependency; OLMo
mitigates. Gemma re-enters only after legal review of its use-restriction terms, which are
not an OSI licence and could constrain a commercial product.

## ADR-005 — Cut the §4.7 high-level semantics ("creativity", "analytical depth") from v1
**Status:** accepted
**Context:** R3 — measured steerability is prompt-dependent and frequently negative; R4 — a
hard degeneration cliff. No evidence exists for independent, stable semantic axes.
**Decision:** ship 2–3 *materially distinct, measured* perspective directions instead, each
with a published reliability number. Ship discrete strength steps, not free sliders.
**Consequences:** a smaller-looking control surface than the brief imagined. In exchange,
every control shown is true. **Revisit if:** Phase 1 validation finds a direction with slope
> 0 on ≥ 80 % of a ≥40-prompt set and a wide safe envelope.

## ADR-006 — Graph: one model, two renderers, six parameterisations
**Status:** accepted
**Context:** Graph spec §7 compared cosmos.gl, Sigma.js, deck.gl, raw WebGL, WebGPU, SVG, D3.
**Decision:** Graphology+Sigma for graph-shaped styles (Constellation, Architectural, large
n); custom WebGL for shape-shaped styles (Organic, Orbital, Topographical, Fluid). Identical
`layout()` output consumed by both.
**Consequences:** honours "do not build six engines" (two engines, six params). Requires
writing hit-testing/labels for the custom path. **Revisit if:** Sigma's node programs prove
expressive enough for Organic, in which case collapse to one renderer.

## ADR-007 — Realities are immutable
**Status:** accepted
**Context:** comparison and provenance are the product.
**Decision:** completed Realities never mutate; all edits create children with recorded
relations, including `fork_at_token` and whether the prefix was reused or recomputed.
**Consequences:** storage grows monotonically (cheap: ~2 KB/Reality); the graph is a true
history; "undo" becomes navigation, which is better.

## ADR-008 — No activation capture by default
**Status:** accepted
**Context:** Brief §9: "do not store every activation tensor permanently."
**Decision:** default persistence = tokens, top-k logits summary, timings, intervention
records. Captures are opt-in, bounded (≤512 tokens, selected layers), quota'd, and expire in
7 days unless pinned.
**Consequences:** debuggability requires re-running. Accepted: a 512-token 24-layer capture is
~22 MB and would dominate storage.

## ADR-009 — Honest capability surfacing is enforced by code generation
**Status:** accepted
**Context:** §10.7 and §8.4 both require that unsupported controls never appear.
**Decision:** the frontend's control list is *generated* from the Capability Registry, which
is itself generated by the validation harness. CI fails if a rendered control has no
ControlCard.
**Consequences:** adding a control requires passing a validation run — deliberately annoying.
This is the mechanism that makes the product's central claim credible.

## ADR-010 — Local GTX 1650 is a dev target only; remote GPU from Phase 1
**Status:** accepted
**Context:** brief §13; measured that 500M bf16 needs ~1 GB and a 4 GB card cannot hold a
product model plus intervention headroom plus KV for fan-out.
**Decision:** frontend, graph, API, compiler and tests run locally on CPU. All model
certification and benchmarking run on rented GPU workers designed in from the first commit
(no `localhost` GPU assumption anywhere in the adapter interface).
**Consequences:** the adapter interface must be network-capable from day one, which slightly
complicates Phase 1; the alternative is a rewrite when the first user arrives.

## ADR-011 — Fork-and-revise must recompute; disclose it always
**Status:** accepted
**Context:** exp2 Contract B.
**Decision:** if a requested change touches any cached position at any layer, recompute from
the minimum dirty index and surface "Rebuilt from token k" plus the cost before committing.
**Consequences:** the most natural user question ("same answer without the steering") is also
the expensive one. Better to be slow and right than fast and false. **This is the decision
most likely to be pressured by product urgency, and it must not be reversed.**

---

## Open decisions (not yet made, with what would settle them)

| # | Question | Blocks | What settles it |
|---|---|---|---|
| O-1 | Typography: mono throughout (as briefed) vs mono-labels + editorial body (proposed) | design system | a ratified visual direction; read a 600-word answer in both |
| O-2 | Pricing tiers and unit economics | commercial | Phase 1 GPU benchmarks + Phase 2 traffic |
| O-3 | Whether Everyday controls ship at all if Phase 1 fails the reliability bar | product scope | Phase 1 validation results |
| O-4 | Own the vLLM fork vs depend on NNsight's backend | engineering | NNsight per-request isolation test (Phase 1 Q2) |
| O-5 | Bring-your-own-GPU worker mode | deployment | hosted path working first |
| O-6 | Whether SAE discovery is worth Phase 5 at all | roadmap | Phase 5A discovery experiment |

---

# Phase 0.5 additions (ADR-012 … ADR-017)

Appended after the Phase 0.5 evidence audit. ADR-001…ADR-011 above are unchanged; two of them are
narrowed rather than reversed (noted inline). Nothing is silently rewritten.

## ADR-012 — Composition may be additive; product rule is "every combination is unmeasured"
**Status:** accepted. **Supersedes the blanket claim in ADR-005's rationale.**
**Context:** exp8 measured combined effect 0.819 vs sum-of-individual 0.809 (additive) with exact
order-independence across layers, and exact cancellation (−0.0) for an opposing same-layer pair.
Phase 0 asserted combination is never additive; that was unjustified.
**Decision:** the *engineering* fact is "sometimes additive, sometimes cancelling, sometimes
contaminating". The *product* rule is unchanged and now better founded: a combination always ships
as a new experiment marked `effect: unmeasured` until its own validation run attaches numbers.
**Consequences:** composition remains Phase 5. Conflict detection is justified independently by
the exact cancellation result.

## ADR-013 — `target.stream` is mandatory; cross-adapter equivalence is a release gate
**Status:** accepted.
**Context:** exp10b. `resid_post(6) ≡ resid_pre(7)` with Δlogit = **0.0**, while
`resid_pre(6)` vs `resid_post(6)` differ by **0.9347**. A spec recording only `layer` can
therefore mean two different intervention sites on two adapters, silently.
**Decision:** every intervention spec carries `target.stream ∈ {resid_pre, resid_post,
attn_out, mlp_out, attn_scores}`. Every adapter publishes a stream mapping. CN-1 (fixed fixture,
max abs Δlogit < 1e-3) is a CI release gate.
**Consequences:** schema version bump to 2.0; existing Phase 0 specs are invalid and must be
re-expressed. All Phase 0 experiment numbers are `resid_pre` (raw hooks) — recorded so they can
be reproduced.

## ADR-014 — Sampled multi-seed estimator is normative; selectivity gates names
**Status:** accepted. **Narrows R3's method, not its conclusion.**
**Context:** exp7b (greedy slope 0.240 vs sampled 0.029; seed SD ≈0.9 vs effect 0.285) and exp9
(selectivity 0.35–0.88 per vector; one vector reversed its target at α=8 while fluent).
**Decision:** certification uses ≥8 seeds × ≥40 prompts with raw logits from a manual decode loop;
greedy is a screen only. A control may carry a plain-language name only with selectivity ≥0.60 on
≥3 off-target axes and |effect| ≥ 2× seed SD. `generate()['scores']` may never be used for effect
measurement.
**Consequences:** certification becomes expensive (≈40× more generations). Accepted: the
alternative is shipping labels that are untrue.

## ADR-015 — Short-first fan-out is the default
**Status:** accepted.
**Context:** exp8 — 93 % of fan-out wall-clock is decode, prefill sharing saves 19 %. Phase 0
implied prefill sharing was the economic enabler; it is not.
**Decision:** siblings generate ~40 tokens, the user picks, only the chosen one continues.
**Consequences:** ~6.4× fewer decode tokens than full-length fan-out at equal perceived value. The
trade is that 40 tokens is sometimes too little to judge; per-sibling `Continue` is always
available, with cost shown.

## ADR-016 — Slice 0 ships at most two internal interventions; variants are dropped, never faked
**Status:** accepted.
**Context:** exp4/exp9 — most candidate named controls would fail the `standard` gate; no
measurement shows any intervention improves quality.
**Decision:** four Explore slots = baseline + up to one `activation_steer` + `logit_bias` +
a resample. If no vector clears selectivity ≥0.60, the steering slot is replaced by a second
`logit_bias` and the UI says so. `/v1/explore` returns a `dropped[]` array; the client must render
the shrinkage.
**Consequences:** the Explore grid may show three tiles instead of four. That is the honest
result and the product must be designed to look intentional at three.

## ADR-017 — Phase 0.75 (CPU foundation) precedes Phase 1 (GPU certification)
**Status:** accepted.
**Context:** the audit established that the correctness-critical work (compiler, Reality model,
invariants, API, chat/explore UI against a fake adapter) is pure logic requiring no GPU. Phase 0
serialised all of it behind GPU rental.
**Decision:** build and prove the core on CPU first; rent GPU only when the pre-registered
GPU questions are the only thing left to answer.
**Consequences:** removes ~2 weeks from the critical path; means Slice 0 will be demonstrable on
a fake adapter before it is demonstrable on a real model — which must be labelled honestly in any
demo.

---

# Phase 0.75 implementation decisions

Appended during the CPU foundation build. These resolve questions that only became concrete
once the code existed.

## ADR-018 — The compiler compares *interventions in force*, not a scalar strength
**Status:** accepted (supersedes the scalar-alpha sketch in BRANCHING spec §4).
**Context:** the first implementation summed effective alpha per (layer, stream). A
`logit_bias` carries no meaningful alpha, so adding or removing a token ban compared equal and
the compiler would have authorised a silent invalid reuse — the exact defect class the phase
exists to prevent (found during the build; see IMPLEMENTATION_LOG D-03).
**Decision:** for each site and each cached position, build the set of
`(intervention identity_hash, effective alpha)` in force, and compare those sets. Every change
class — addition, removal, strength, stream move, layer move, schedule boundary — becomes the
same comparison rather than six special cases.
**Consequences:** the rule is one loop, provable against an independent oracle, and fuzzable.
`InterventionSpec.identity_hash` (excluding alpha/schedule/label) was added so a strength
change is reported as `strength_changed` and not as add+remove (D-04).

## ADR-019 — The recompute index is the *minimal* dirty position
**Status:** accepted.
**Context:** conservatively restarting at 0 is always correct but wasteful. The compiler's
position-wise rule naturally finds the first dirty position, which for a `generated`-scoped
intervention is `prompt_len` (prompt KV is clean because prefill never applied it).
**Decision:** always report the minimum dirty position, and disclose it ("Rebuilt from token
k"). Where the prompt is also steered (`scope="all"`), that position is 0 and the disclosure
says the whole output is regenerated.
**Consequences:** a fork on a generated-scoped control keeps prompt prefill; the tests for
Contract B deliberately assert `prompt_len`, not 0, so this behaviour cannot regress into
either extreme silently.

## ADR-020 — Plans are priced, digested, and echoed before execution
**Status:** accepted.
**Context:** the decision depends on live parent state. Between a dry run and execution the
plan can change, and a user who was shown "reuse" must never receive "rebuilt from scratch".
**Decision:** `dry_run` returns the plan and a `sha256` digest; execution accepts
`confirm_plan_digest` and returns 409 `PLAN_CHANGED` on mismatch. Digests are stable across a
store round-trip (tested).
**Consequences:** clients must price and execute the *same* request body. This caught a real
client bug during the build (D-11) rather than being worked around.

## ADR-021 — The fake adapter is a deterministic dynamical system, not a vocabulary
**Status:** accepted.
**Context:** a stub whose next-token map depends only on the previous token collapses to a
fixed point within ~3 steps, which would have made the end-to-end tests pass vacuously.
**Decision:** hidden states are a deterministic mixture of the token, a history term keyed on
the running token sum and position, and the intervention directions, with a preference for
printable characters so output is legible on screen. `is_simulated` is `True`, `family` is
`"fake"`, `gpu_ms` is `null`, and every API payload carries `simulated`.
**Consequences:** the stub can exercise reuse, branching and the guardrail meaningfully, and
it degrades at high alpha the way real models were measured to. None of its behaviour may be
cited as model behaviour; the capability declaration is enforced by the compiler
(`UNSUPPORTED_STREAM` for `attn_scores`, for instance), so an impossible control cannot run.

## ADR-022 — Provenance is checked on every write, not only on read
**Status:** accepted.
**Context:** I-2 (text is the decode of the stored ids) and I-4 (fingerprint matches the
recorded masks) are cheap to check and catastrophic to skip.
**Decision:** the engine asserts I-2 before returning, resolves and fingerprints masks on
both the success and failure paths, and `GET /api/reality/{id}` re-runs the invariant checks
and reports which ones ran.
**Consequences:** a failed generation is as well-provenanced as a successful one, and a
post-hoc config edit is detectable (tested by tampering).

## ADR-023 — Typography: monospace for technical surfaces, editorial serif for prose
**Status:** accepted as the selected provisional direction (resolves O-1).
**Context:** the standing brief is a product, not a research dashboard. The risk with a
control surface is that a measured number looks like marketing copy, or that prose looks like
telemetry.
**Decision:** monospace for labels, ids, hashes, alphas, token counts and all controls;
editorial serif for model prose and explanatory copy. Simulation is a colour token
(`--noema-simulated`) applied as a border, never a footnote.
**Consequences:** the split is encoded in `web/design_tokens.py` so it is a rule rather than a
habit. It remains provisional until a real typographic review; the fonts are declared but not
bundled, so a host without them falls back to system faces.

## ADR-024 — The decision model runs in its own process, and can be absent entirely
**Status:** accepted (Phase 1.3).
**Context:** LAYA is a heavy, separately-licensed dependency (`torch`, `transformers`, `vegaml`) with
a 0.65–0.85 GB checkpoint and a measured 6.4 GB peak during learning. NOEMA's CPU foundation
deliberately has no torch dependency at all, and importing a decision model into the API process
would have undone that: every test, every container, every laptop would pay for a subsystem that
does nothing until it is switched on.
**Decision:** the model is reached over HTTP by a `DecisionProvider` adapter
(`core/decision/providers/laya_http.py`) against a sidecar started by `services/laya/start.sh`. The
provider is resolved lazily, so `core/decision` imports and its 90 tests run with no `httpx` client
configured and no model installed. `Mode.DISABLED` is the default and means *absent* — no provider
object, no client, no import. The sidecar refuses to start when the host cannot hold the weights
(`start.sh` prints the arithmetic and exits) rather than half-starting.
**Consequences:** (a) the model cannot take the product down — a timeout, a crash or a missing
checkpoint degrades to the deterministic rules and says so in `provider_error`/`fallback_used`;
(b) three artifacts must agree on one wire contract (adapter, sidecar, stub tests), which is why
the 28 sidecar tests run against a stub that speaks the pinned schema rather than against mock
methods; (c) a deployment that never enables the subsystem pays nothing, and one that does must
pin the checkpoint and revision in `environment.json`, because a suggestion cannot name its
weights otherwise.

## ADR-025 — Suggestion mode stays off until a model has been measured against an honest baseline
**Status:** accepted (Phase 1.3), binding on Phase 1.4+.
**Context:** Phase 1.3 set out to compare the deterministic baseline, LAYA and a hybrid. The host
cannot hold the smallest checkpoint (≈1.53 GB minimum against 1 485 MB free), so no model was run.
Meanwhile the baseline itself, once measured on 401 rows instead of 166, dropped from 0.853 to
0.605 accuracy — the first figure had been taken on vocabulary the rules were written against. The
comparison that the promotion gate depends on therefore does not exist, in either direction.
**Decision:** no checkpoint is downloaded on this host; quantised/ONNX is deferred to its own
feasibility-and-calibration task; and suggestion mode — a chip that puts a model's suggestion in
front of a user — stays **disabled** until a host can run a checkpoint against the 401-row dataset
and meet the absolute §18 bar (macro F1 ≥ 0.85, ≥ 0.90 precision on any promoted intent, ≥ 0.90
recall for `clarify` and `other`). The weaker baseline does not lower the bar; it only means that
clearing it will be informative.
**Consequences:** the decision subsystem ships as a documented, tested, *unused* capability. That
is a deliberate place to stop rather than a gap to paper over: shadow mode still produces records,
the deterministic provider still answers, and the report says "not evaluated" wherever a number
would otherwise be expected. The next phase must strengthen the baseline (it needs no weights) so
that a future model comparison is decisive rather than ambiguous.

## ADR-026 — The baseline is a scored lexicon, and ruleset v1 is kept runnable
**Status:** accepted (Phase 1.4).
**Context:** ruleset v1 was an ordered regex list. Phase 1.3 measured its failure mode exactly: 22 of
30 test errors were vocabulary the patterns had never seen, and `other` ended with recall 1.000 and
precision 0.120 — a class that catches everything the rules miss is not a class, it is a default.
Widening the list cannot fix that, because a first-match list cannot express "this mention is
stronger evidence than that one", and every widened pattern collides with another.
**Decision:** ruleset v2 scores weighted cues `(label, phrase, weight)` over canonical word shapes,
with structural rules in front for the decisions a score cannot express (unsupported operation,
self-contradiction, two imperative operations, injection removal, view intent, object type). It
returns **no probabilities and no confidence** — the score chooses and is discarded, and
`capabilities.probabilities` stays `False`. Ruleset v1 is preserved verbatim as
`deterministic_v1.DeterministicV1DecisionProvider`, addressable by name, because a comparison whose
loser cannot be re-run is not a comparison.
**Consequences:** the baseline moved from 0.6053/0.5880 to 0.8553/0.8342 on test and from
0.6053/0.5065 to 0.9737/0.9767 on validation (Phase 1.4 report §C). Nine of eleven classes improved;
`compare_realities` regressed by 0.086 F1 and `clarify` recall stayed at 0.500, both disclosed rather
than tuned away. The cost is a provider that is three times slower (0.24 ms p95) and materially more
code — paid because a baseline that is easy to read and wrong about a third of the time is worse for
the product than one that is harder to read and right.

## ADR-027 — The test split is read once, and the tools enforce it
**Status:** accepted (Phase 1.4), binding on every later phase.
**Context:** Phase 1.4's brief locked the test split and asked for development on train with selection
on val. A rule like that is worthless if it lives only in a commit message: the failure mode is
someone—or some later session—running the diagnostics tool against the test errors and "just fixing"
what it shows, which silently converts the test split into a second validation set and makes every
future comparison optimistic.
**Decision:** the lock is mechanical. `derive_lexicon.py` refuses to derive cues from `test`,
`dev_diagnostics.py` refuses `--split test`, `ablate.py` lists only train and val, and
`tests/decision/unit/test_lexicon_provenance.py` asserts both refusals so removing them fails the
suite. The test split is read by `evaluation.py` after the ruleset is frozen; `analyse.py` may slice
the result afterwards, because slicing a stored result is reporting, not tuning. A manifest
(`manifests/baseline.json`) records the dataset digest and a single hash over the ruleset source, and
`manifest.py --verify` fails if the code changed without a re-run.
**Consequences:** one read of the test split per frozen ruleset, and errors found there are reported,
not fixed — the three regressions in the Phase 1.4 report §F are still in the code. Fixing them is
work for a phase that has a *new* held-out set. The disclosure requirement cuts the other way too:
this phase had to state that five of its fixed test errors corresponded to phrasings quoted in the
Phase 1.3 report, which is why validation, not test, carries the load-bearing comparison.

## ADR-028 — A second, independently authored dataset, and a stratified family split
**Status:** accepted (Phase 1.4.1).
**Context:** Phase 1.4's held-out split had been read once already, and its published error list was
quoted in the Phase 1.3 report — five of the 22 test errors v2 fixed used phrasings named there. That
made the split unusable for the next round of work: refining the rules against it would have been
tuning on a test set, and not refining them would have left three measured regressions in the code
forever. The only clean surface is a dataset that did not exist when the errors were found.
**Decision:** author `interaction_intent_independent` v1.0.0 (323 rows, 95 families) from the revised
guide (`docs/ANNOTATION_GUIDE_INTERACTION_INTENT.md` v1.1), over-sampling the three things Phase 1.4
left broken (the compare/branch pair, the clarify/other pair, bare operations with state). v0.2.0 stays
byte-identical and its frozen results stand. Splitting is family-safe **and stratified by label**: a
plain `sha256(family)` bucket — ADR-027's method — produced a validation split with no
`compare_realities` rows and a test split with no `clarify` rows, i.e. the two classes the phase exists
to fix were unmeasurable. Stratifying keeps whole families in one partition and stays deterministic.
**Consequences:** two datasets, two manifests, two generated lexicons (`lexicon_train.py` from v0.2.0's
train split for v2, `lexicon_train_v3.py` from the new train split for v3), and every tool takes
`--dataset` so no run can silently measure the other one. The new dataset's test split was read once,
after v3 was frozen. The cost is that nothing is comparable across the two datasets: v3's 0.9211 on
v0.2.0's test split (already read) and 0.8256 on the independent one are different measurements of
different things, and the report says so in both places.

## ADR-029 — Ruleset v3: the taxonomy's decision procedure goes in front of the scorer
**Status:** accepted (Phase 1.4.1). Ruleset v2 is frozen as `deterministic_v2`, addressable by name.
**Context:** re-measured on an independent dataset, v2 scored 0.7209 / 0.7365 rather than 0.8553 /
0.8342 — 0.13 of the Phase 1.4 result was optimism. The independent dev-split errors were not a
vocabulary problem; they were an ordering problem. v2 asked "which label do these words score best?",
so "which branch is better" was a fork (the word "branch"), "do the thing" was `other` (no cue fired),
and "new variant of this one" was a question (`clarify`).
**Decision:** keep v2's scoring arithmetic *by importing it from the frozen module* — the claim this
phase makes is about the rule layer, and reimplementing the scorer would move two things at once — and
put a structural rule layer in front of it, in the exact precedence the guide states (§3). Rules:
social turn and off-topic → other; bare operation and bare comparative → clarify unless state makes
them actionable; positional references, vague objects and deference → clarify; contradiction (same
request negated) vs correction (different object) distinguished by content-token sets; two-operation
test on imperative clauses with *different objects*; view correction; runtime reason; provenance;
creates-reality; comparative; intervention form. The cue layer additionally refuses to answer
`branch_from_reality` on a noun usage alone.
**Consequences:** independent test 0.7209 → **0.8256** accuracy, 0.7365 → **0.8253** macro F1,
`compare_realities` F1 0.632 → 0.957, `clarify` F1 0.696 → 0.870, selective accuracy 0.7627 → 0.8814,
p95 0.38 → 0.30 ms, zero product labels on `other`/`clarify` truth. Two classes did not improve
(`multi_step` P 0.500, `other` P 0.562) and are the residual work. The dev scores saturated at
0.9947/1.0000, which the report treats as the size of the overfit rather than as the result.

## ADR-030 — A read of the held-out split is a one-way door: the fixes go unapplied
**Status:** accepted (Phase 1.4.1), binding on Phase 1.5.
**Context:** the single read of the new test split revealed four defects, each fixable in one or two
lines in under an hour: `multi_step` over-fires on coordinated creation ("restore that checkpoint and
carry on from it as a branch"), `BARE_CONTINUE` was dropped in v3 so "and?" now answers `other`, "terse
preset" collides with the view-switch rule, and "was this run cut off by the guardrail" reaches
`branch_from_reality` through a cue collision. The temptation is obvious and the damage would be
invisible: patch, re-run, report the better number.
**Decision:** do not patch. The shipped code is the code that produced 0.8256; the four fixes are
recorded in `docs/PHASE_1_4_1_REPORT.md` §F.2 and queued for Phase 1.5, with the protocol they need: a
**third** independent split authored before the fixes and read after them. Two of the four are
regressions rather than design, which makes this the harder call, not the easier one — a regression
still moves the number, and a number measured after looking at the errors it fixes is not a held-out
number.
**Consequences:** the baseline ships with known defects and a known, quantified headroom. That is the
correct trade under ADR-027: a ruleset whose reported score is honest is worth more than one whose score
is higher and not reproducible by anyone who was not in the room. It also means Phase 1.5 must not
treat 0.8256 as a floor.

## ADR-031 — The LAYA pin is the bundle commit, because that is what the service loads
**Status:** accepted (Phase 1.5). Corrects a Phase 1.3 recording; changes no code path.
**Context:** `laya.serve` builds its router from the environment and exposes neither
`standalone_repos` nor the per-alias `revisions` map `Router` accepts (`laya/serve.py::_router_from_env`).
Every alias therefore resolves through `laya/router.py::DEFAULT_MODELS` to the **bundled** repository
`convaiinnovations/laya` plus a subfolder, and `LAYA_REVISION` is a single commit applied to every load.
Phase 1.3 recorded the standalone repositories' reviewed SHAs
(`convaiinnovations/laya-typed-decisions @ 1a793eb5…`, `…-multilingual @ e4e9ddf2…`) as the served
pins — real upstream SHAs, for repositories this deployment never loads.
**Decision:** one pin per *repository*, not per alias. All three aliases pin to
`convaiinnovations/laya @ 55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851`, recorded as
`served_from {repo, subfolder, revision}` in `services/laya/environment.json` and in every candidate
config; the standalone pins survive as `standalone_repo` with `used_by_the_service: false`.
`experiments/laya/verify_preflight.py` recomputes the expected value from upstream's own tables, so a
config cannot drift from the release it claims to pin.
**Consequences:** the multilingual and typed-decisions candidates become loadable and verifiable with
one environment variable. Had this gone uncaught, `LAYA_REVISION=e4e9ddf2…` would have asked the bundle
repo for a commit it does not have, and a correctly loaded checkpoint would have been refused as
`wrong_checkpoint` — the failure whose obvious "fix" is to delete the check that prevents a wrong
checkpoint being used.

## ADR-032 — The hybrid lives in `experiments/`, not in the product's provider list
**Status:** accepted (Phase 1.5).
**Context:** the brief asks the evaluation harness to support "a hybrid provider" alongside v3, v2 and
the LAYA candidates. Building it into `core/decision/providers/` would make `hybrid` a selectable
provider name, reachable by `NOEMA_DECISION_PROVIDER=hybrid` — a routing rule in production that nobody
has measured, which is what "no automatic routing" forbids.
**Decision:** `experiments/laya/hybrid.py`, built from the product's own `load_provider` so both arms
are the real providers, with a rule fixed in advance (v3 first; consult LAYA only where v3 answers
`other`, its largest error destination in `docs/PHASE_1_4_1_REPORT.md`) and no confidence threshold,
because LAYA's probabilities are uncalibrated and a threshold picked before measuring would be a number
invented to look rigorous. `PROVIDER_NAMES` is unchanged; `load_provider` still refuses the name.
**Consequences:** the hybrid is measurable and unshippable by accident, and every row records which arm
answered (`reason = "answered_by:<arm>"`, surfaced as `arms`/`arm_counts` in the result document). A
hybrid that answered silently from one arm while wearing the other's reputation is the failure this
prevents. The rule is deliberately un-tuned; widening `defer_on` is an ablation with its own run.

## ADR-033 — `confidence` is `answer_confidence` (max p), not normalised entropy
**Status:** accepted (Phase 1.5). Applies to the LAYA adapter only; the deterministic providers are
untouched.
**Context:** a 0.5.6 choice answer carries both numbers. `answer_confidence` is `max(p)` — the quantity
temperature scaling fits, every calibration figure in the release is computed on, and the `min_confidence`
gate is defined against. `confidence` is `1 − H(p)/log k`, of which the release's own docstring says it is
"not calibrated … not what the reported ECE measures" (`laya/common.py::confidence_from_probs`). The
adapter mapped the second, and `experiments/laya/evaluation.py` computes Brier and ECE from `Decision.confidence`
— so every LAYA calibration number would have been the calibration of concentration, incomparable with
upstream's published ECE and not the number a threshold means.
**Decision:** carry `answer_confidence` when the service sends it; fall back to `confidence` only when it
does not, and name the fallback in a warning (`confidence_is_entropy_confidence_not_max_probability`) so
the reader of a result knows which number they were given rather than having to guess from a plausible
value.
**Consequences:** a LAYA run's ECE is now the calibration of the quantity calibration is about. Brier is
unaffected either way, since it uses the full distribution. No LAYA number exists to re-state, which is
why this could be fixed instead of grandfathered.

## ADR-034 — A 200 with no `loaded` field is not readiness
**Status:** accepted (Phase 1.5).
**Context:** with `LAYA_API_KEY` set, 0.5.6 answers an unauthorised `/health` with the liveness body
`{"status": "ok"}` and nothing else (`laya/serve.py::LIVENESS_ONLY`, upstream #812). The adapter read
`payload.get("loaded")`, found `None`, skipped both checkpoint checks and reported `ready=True` — the
service was up and had said nothing about which checkpoint it held, and a decision could be made against
a checkpoint nobody verified. `healthcheck.sh` had the shell-shaped version of the same bug, printing
`model_not_loaded` for a withheld detail.
**Decision:** absence is an absence. A health body with neither `loaded` nor `revisions` is
`unauthorized` when it is the liveness body (with the detail distinguishing "NOEMA sent no token" from
"the service rejected it") and `unrecognised_health` otherwise; both are not ready. The 401 branch is
kept, because that is what `/v1/systemone` returns and a proxy may copy it. `healthcheck.sh` gains the
same three-way diagnosis and sends `LAYA_API_KEY` when present.
**Consequences:** a key-locked deployment now reports `unauthorized` in the interface instead of a green
light, and `experiments/laya/verify_preflight.py --url …` cannot certify a service whose checkpoint it
could not see.

---

## ADR-020 — Steering ships as explicitly exploratory (Phase 1.8)

**Status:** accepted. **Date:** 2026-11-18.

**Context.** Phase 1.8's exit criteria allow either a measured direction with a bounded claim,
or a recorded decision that the control ships as exploratory. Measurement needs Phase 1.7's
qualified host; neither the weights nor the host exist in the implementation environment.

**Decision.** The control ships exploratory, and the constraint is enforced in code rather than
in prose. `core/steering/claims.py` gives every direction a `DirectionSource`:
`MEASURED_ARTEFACT` or `SYNTHETIC_PLACEHOLDER`. A placeholder cannot be recorded as measured,
cannot carry a claim, and cannot carry a measurement — the constructor refuses. Every manifest
publishes a `badge` and a `disclosure`, and the UI may use only those strings. Any claim using
the vocabulary the roadmap forbids ("works", "better", "more philosophical", …) is refused, and a
claim without a number, an axis or a named prompt set is refused as well.

**Consequences.** The hash-derived direction inside `adapters/fakemodel.py` is labelled
`synthetic_placeholder` and therefore cannot be described as semantic steering anywhere in the
product. Promoting a real direction later requires a manifest with a measurement record; no code
change to the guard is needed, which is the point.

---

## ADR-021 — The classifier is a shadow, and `suggest` mode is refused (Phase 1.13)

**Status:** accepted. **Date:** 2026-11-18.

**Context.** Phase 1.13 asks for one consumer of the decision classifier and repeats the
standing constraint: shadow only, no routing, no suggestion mode, no automation.

**Decision.** `core/decision/shadow.py` defines `DecisionMode` with three members. `DISABLED`
and `SHADOW` are legal; `SUGGEST` exists so that asking for it raises `PolicyRefused` with a
readable reason instead of being silently ignored. A `ShadowDecision` has no writable `applied`
field, `apply_nothing()` is the only function that touches execution state (and returns it
unchanged), and a classifier that fails produces a recorded fallback rather than an error or an
empty panel. Latency is measured per decision, because the only question a shadow feature
answers is whether it could live in the path.

**Consequences.** The runtime panel can show "this is what it would have decided, and it decided
nothing" with evidence. No product behaviour depends on the classifier.
