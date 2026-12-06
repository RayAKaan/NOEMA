# NOEMA

**From prompting an AI to navigating and shaping its generation.**

**Current state (2026-12-06):** the product code is in this repository and runs locally with the
deterministic simulated provider. Start with
**[docs/LOCAL_RUNBOOK.md](docs/LOCAL_RUNBOOK.md)** to launch, stop, back up and troubleshoot it, and
**[docs/WINDOWS_BUILD_VERIFICATION_2026-12-06.md](docs/WINDOWS_BUILD_VERIFICATION_2026-12-06.md)**
for exactly what was verified, what is simulated, and what is still blocked (real-model
qualification). The Phase 0 material below is the historical plan that led here, not the current
state.

---

## Phase 0.5 — evidence audit (current state)

The restart plan was audited, not accepted. Start with
**[docs/PHASE_0_5_FINAL_REPORT.md](docs/PHASE_0_5_FINAL_REPORT.md)** (the eight required answers)
and **[docs/PHASE_0_5_EVIDENCE_AUDIT.md](docs/PHASE_0_5_EVIDENCE_AUDIT.md)** (what held, what broke).

Seven Phase 0 conclusions changed, including three defects in my own measurement method and one
spec defect that would have silently corrupted provenance across runtimes. **27/27 claims now
verified against stored results** by `experiments/lab/verify_claims.py`.

| Phase 0.5 deliverable | Purpose |
|---|---|
| [PHASE_0_5_EVIDENCE_AUDIT.md](docs/PHASE_0_5_EVIDENCE_AUDIT.md) | Per-experiment review, defects, missing experiments |
| [EXPERIMENT_REPRODUCTION_REPORT.md](docs/EXPERIMENT_REPRODUCTION_REPORT.md) | Reproduction matrix + commands |
| [BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md](docs/BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md) | Normative invalidation rule |
| [FANOUT_EXECUTION_DESIGN.md](docs/FANOUT_EXECUTION_DESIGN.md) | Architectures compared + decision rule |
| [INTERVENTION_VALIDATION_PROTOCOL.md](docs/INTERVENTION_VALIDATION_PROTOCOL.md) | Promotion gates |
| [REALITY_ENGINE_IMPLEMENTATION_SPEC.md](docs/REALITY_ENGINE_IMPLEMENTATION_SPEC.md) | Formal schema + lifecycle |
| [SLICE_0_PRODUCT_SPEC.md](docs/SLICE_0_PRODUCT_SPEC.md) | 13-step journey + acceptance tests |
| [SLICE_0_TECHNICAL_DESIGN.md](docs/SLICE_0_TECHNICAL_DESIGN.md) | Modules, flows, adapters |
| [API_AND_WEBSOCKET_SPEC.md](docs/API_AND_WEBSOCKET_SPEC.md) | Endpoints, frames, contract tests |
| [GPU_BENCHMARK_AND_COST_REPORT.md](docs/GPU_BENCHMARK_AND_COST_REPORT.md) | **Unmeasured** — plan + decision rules |
| [IMPLEMENTATION_TASK_BREAKDOWN.md](docs/IMPLEMENTATION_TASK_BREAKDOWN.md) | Ordered, verifiable tasks |
| [UPDATED_ROADMAP.md](docs/UPDATED_ROADMAP.md) | Revised sequencing |

## Read this first

| Document | What it is |
|---|---|
| **[docs/EXECUTIVE_SUMMARY.md](docs/EXECUTIVE_SUMMARY.md)** | Start here. Findings, the central reframing, where I disagree with the brief. |
| [docs/VISION.md](docs/VISION.md) | What NOEMA is and is not, in one page. |
| [docs/PRODUCT_REQUIREMENTS.md](docs/PRODUCT_REQUIREMENTS.md) | Positioning, journeys, and **exactly which controls ship and which do not, with reasons**. |
| [docs/INTERACTION_MODEL.md](docs/INTERACTION_MODEL.md) | The interaction cycle, three modes, progressive disclosure, honesty rules. |
| [docs/TECHNICAL_ARCHITECTURE.md](docs/TECHNICAL_ARCHITECTURE.md) | System shape, components, data flow, GPU model, storage. |
| [docs/INFERENCE_CONTROL_SPEC.md](docs/INFERENCE_CONTROL_SPEC.md) | Intervention taxonomy, wire format, compiler, capability requirements, reproducibility. |
| [docs/REALITY_STATE_SPEC.md](docs/REALITY_STATE_SPEC.md) | Reality schema, branch contracts, replay semantics. |
| [docs/GRAPH_ENGINE_SPEC.md](docs/GRAPH_ENGINE_SPEC.md) | Graph model, layout, six styles, renderer selection, visual direction. |
| [docs/MODEL_COMPATIBILITY.md](docs/MODEL_COMPATIBILITY.md) | What is measured, what is documented, what is still unknown. |
| [docs/RESEARCH_REGISTER.md](docs/RESEARCH_REGISTER.md) | R1–R12: every claim, with evidence and confidence level. |
| [docs/DECISIONS.md](docs/DECISIONS.md) | ADR-001…011 plus open decisions. |
| [docs/RISKS.md](docs/RISKS.md) | What could end this, with tripwires. |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phases, acceptance criteria, estimates, parallelisation. |
| [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) | The cache-correctness suite especially. |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | Every number, with its hardware and its caveats. |
| [docs/PHASE_0_5_FINAL_REPORT.md](docs/PHASE_0_5_FINAL_REPORT.md) | **Current status and next step.** |

---

## The concept mock

[`concept/explore.html`](concept/explore.html) — a single static file showing the Explore
view: conversation, four sibling trajectories, the control panel with a measured
reliability line, and the graph rail. It is **not connected to a model**; the prose is
illustrative, every number is copied from `docs/BENCHMARKS.md`.

---

## Experiments

All run in this workspace on CPU. Reproduce with:

```bash
cd experiments/lab
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install transformers

python3 exp1_intervention_surfaces.py   # 4 intervention surfaces, measured
python3 exp2_branch_contracts.py        # KV cache correctness for branching
python3 exp3_dynamic_and_reliability.py # mid-generation steering + reliability
python3 exp4_qwen_reliability.py        # same, on a real chat model
python3 exp5_safe_envelope.py           # where the degeneration cliff is
python3 exp5b_guardrail.py              # degenerate-output detector candidates
python3 exp5c_guardrail_thresholds.py   # thresholds derived from labels
```

Results land in `experiments/results/*.json`. Each script is self-contained and prints its
findings to stdout as well as JSON.

**Every headline number quoted in the docs is re-derived from those JSON files by a script:**

```bash
python3 verify_claims.py     # 15/15 claims verified against stored results
```

It exits non-zero if documentation and evidence diverge. That check already caught one
overstatement — a KL value I had rounded to `0.0000` that is really `3.9e-08`. The docs now
quote the measured value.

| Script | Question it settles |
|---|---|
| `exp1` | Do the four intervention surfaces actually change generation, and how? |
| `exp2` | When may a KV cache be reused across an edit, and when is reuse silently wrong? |
| `exp3` | Does mid-generation steering change only the future? How reliable is it? |
| `exp4` | Does the reliability problem survive on a product-grade chat model? |
| `exp5`/`5b`/`5c` | Where is the degeneration cliff, and can it be detected at runtime? |

`experiments/lab/hooks.py` is the prototype control layer (residual steering, attention
tap, logit bias, contrastive vector extraction) with the non-obvious pitfalls documented
inline. It is throwaway code, but the shortcuts it takes are deliberate and explained.

---

## The decision subsystem (Phase 1.3) — implemented, pinned, **prepared for evaluation**

NOEMA can classify a request into one of eleven operations (`continue_chat`, `switch_view`,
`explore_generation`, `inspect_reality`, `compare_realities`, `branch_from_reality`,
`request_intervention`, `explain_runtime`, `multi_step`, `clarify`, `other`). It does so in two
layers: deterministic rules that are always available, and an optional HTTP adapter to a LAYA
sidecar. **Only the rules have been measured.** LAYA is pinned, implemented and — since Phase 1.5 —
*prepared*: its adapter was audited against the pinned release's own serving code, its three candidate
configurations and a hybrid exist with their pins checked mechanically, and the measurement scripts are
written. No checkpoint has ever been loaded here (≈1.55 GB minimum against ~1 450 MB free), so no LAYA
number exists and none is implied.

```bash
NOEMA_DECISION_MODE=shadow NOEMA_DECISION_PROVIDER=deterministic \
  python3 -m uvicorn api.app:create_app --factory --port 8600
curl -s localhost:8600/api/decision/status
curl -s -X POST localhost:8600/api/decision/preview -H 'content-type: application/json' \
  -d '{"user_request":"compare the last two branches","selected_reality_count":2}'
```

| | value |
|---|---|
| datasets | `interaction_intent.jsonl` v0.2.0 — 401 examples, 290 families (Phase 1.4's record) · `interaction_intent_independent.jsonl` v1.0.0 — **323 examples, 95 families** (Phase 1.4.1) |
| splits | v0.2.0: 287 / 38 / 76 by family hash · independent: 190 / 47 / 86, family-safe *and* stratified by label |
| deterministic baseline, ruleset v3 (independent test, read once) | accuracy **0.8256**, macro F1 **0.8253**, clarify recall 0.833, `other` precision 0.562, coverage 0.686, selective accuracy 0.881, p95 0.30 ms |
| ruleset v2 on the same split (frozen comparator) | accuracy 0.7209, macro F1 0.7365 |
| ruleset v2 on v0.2.0's test split (read once in Phase 1.4) | accuracy 0.8553, macro F1 0.8342 |
| LAYA, three candidates + hybrid | **prepared, not evaluated** — no weights, no load attempt, no number reported. Pins, configs, harness, measurement scripts and preflight are in `experiments/laya/` and `services/laya/` |
| suggestion mode | **off** |

Ruleset v2 (Phase 1.4) replaced ruleset v1's ordered regex list with a **scored cue lexicon** behind
structural rules, for a measured reason: v1's 22 of 30 test errors were vocabulary its patterns had
never seen, and `other` reached recall 1.000 with precision 0.120 — a wastebasket, not a class.
Ruleset v3 (Phase 1.4.1) put the *taxonomy's decision procedure* in front of that lexicon: "branch" is
a noun in "which branch is better" and a verb in "branch from this one", a bare operation word means
different things with and without a selected Reality, and `clarify` has three families instead of one.
All three rulesets stay runnable (`--provider deterministic`, `deterministic_v2`, `deterministic_v1`),
because a comparison whose loser cannot be re-run is not a comparison.

**The number to trust is the independent one.** v2's 0.855 was measured on a split whose error list had
already been published in Phase 1.3; re-measured on an independently authored dataset, the same code
scores 0.7209. v3 scores **0.8256** there, on a split whose rules were derived from train+val only and
whose 86 held-out rows were read once, after freezing. Its four known fixes were identified on that read
and **not applied** — see `docs/PHASE_1_4_1_REPORT.md` §F.

**To evaluate LAYA on another host**, without reloading any of the reasoning in this README:

```bash
python3 experiments/laya/verify_preflight.py          # 21 checks: datasets, pins, lock, schemas
python3 experiments/laya/measure_service.py --config experiments/laya/configs/laya_english.json --dry-run
services/laya/start.sh english && services/laya/healthcheck.sh
python3 experiments/laya/evaluation.py --provider laya \
    --config experiments/laya/configs/laya_english.json --split test
```

`docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` has the RAM/disk/CPU numbers and the full ordered sequence;
`docs/PHASE_1_5_REPORT.md` has why each artefact is trusted. Two facts worth knowing before starting:
the service loads **all three aliases from the bundled repo** at one commit (so the pin is one SHA, not
three), and `hybrid` is an evaluation-only provider — it is not in `PROVIDER_NAMES` and no environment
variable selects it.

Each held-out split is read once per frozen ruleset: `derive_lexicon.py` and `dev_diagnostics.py`
refuse any `test` split, the ablations never touch one, and `manifests/baseline.json` +
`manifests/baseline_independent.json` with `manifest.py --verify` fail if a ruleset's source changed
without a re-run.

Two endpoints, both advisory and side-effect free — `GET /api/decision/status` and
`POST /api/decision/preview` — are specified in `docs/API_AND_WEBSOCKET_SPEC.md` §8, and the reason
the model lives in its own process is ADR-024 in `docs/DECISIONS.md`. A client acts only when
`actionable` is true, which it never is in `disabled` or `shadow` mode.

---

## The three findings that shaped the plan

1. **Residual-stream steering works; its reliability does not** — 3 of 6 prompts were
   anti-steerable on GPT-2 small, 2 of 5 on Qwen2.5-0.5B. Controls therefore ship as
   *measured artefacts with published failure modes*, not as sliders.
2. **Naive branch caching lies** — reusing a KV cache across a retroactive edit produced
   fluent text generated under the *old* configuration while claiming the new one. This is
   why the Intervention Compiler is the core IP and gets built first.
3. **Attentional "emphasise this word" collapses the model into repetition** — at every
   strength that changed the output at all. It is not an Everyday control; it is an
   Advanced surface behind a guardrail.

---

## Status

Phase 0 complete. Phase 1.1 (session and Reality store), 1.2 (durable checkpoints), 1.3 (decision
subsystem), 1.4 (strengthened deterministic baseline), 1.4.1 (taxonomy refinement and independent
evaluation) and 1.5 (LAYA evaluation preparation) are implemented and tested: **644 CPU tests with the
pinned LAYA release importable, 286 + 5 skipped without it, 69 real-model tests, 33 browser tests, zero
failures**, no GPU used or required for any of them. The real-model and browser suites were last run in
the environment that produced the Phase 1.4.1 numbers; this workspace's interpreter has no `torch` and
downloads no weights, so they were not re-run for Phase 1.5.

Phase 1.4.1 is complete: the taxonomy's distinctions were written down first
(`docs/ANNOTATION_GUIDE_INTERACTION_INTENT.md` v1.1), then made executable (ruleset v3), then measured
on a dataset authored afterwards. The useful result is not the headline — it is that Phase 1.4's 0.855
was **0.13 optimistic**, and that the independent split puts v3 at **0.8256** against v2's 0.7209.
`docs/PHASE_1_4_1_REPORT.md` has the per-class numbers, the error analysis and the readiness verdict.

Phase 1.5 is complete **as preparation**: the LAYA adapter was audited against the pinned release's own
serving code and five defects were fixed, the three candidates and a hybrid have reproducible configs,
the harness compares them under stated rules, and the measurement scripts run or refuse with the
arithmetic. Two things the audit found are worth reading before any execution: the checkpoint pin is the
**bundle** commit for all three aliases (Phase 1.3 had recorded the standalone repos' SHAs, which the
service never loads), and `answer_confidence` — not `confidence` — is the calibrated number. LAYA
remains **unevaluated**: a host with ≥ 4 GB free RAM executes it, and `hybrid` stays out of the product
path either way. The preparation host does not qualify and says so with numbers:
`python3 experiments/laya/verify_host.py` — 1 467 MB usable against 1 560 MB needed for the smallest
candidate, 1 982 MB total, no swap, exit 3 (`docs/PHASE_1_5_HOST_VERIFICATION.md`).
