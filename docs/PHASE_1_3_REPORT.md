# Phase 1.3 — Local Decision Intelligence Integration (LAYA)

**Status: in progress, and deliberately not complete.** P0, P2, P3 and the client half of P4 are
implemented, tested and committed. P1 is complete *as a measurement and a verdict* and blocked as
a model run: **no LAYA checkpoint fits in this host's memory, so none was downloaded and none was
evaluated.** P5 is wired for shadow mode and runs on the deterministic provider; P6–P9 cannot be
completed without the model, and suggestion mode (P7) must not be enabled on evidence this phase
does not have.

**Decisions taken at the P1 gate (recorded, not implied):**

1. **No checkpoint is downloaded on this host, and no further load is attempted.** LAYA stays
   implemented, pinned and replaceable, and explicitly unevaluated. Quantised/ONNX is *not*
   investigated in this phase; it is a separate research task with its own feasibility and
   calibration work.
2. **The dataset was expanded to ~400 rows and the baseline re-measured with the rule set
   frozen** (§D). Suggestion mode stays disabled until a suitable local host can run a checkpoint
   against this dataset and meet §18's gates.

The brief's own rule decides what happens next: *if the target cannot be met, remain in shadow
mode or reject the integration.* It remains in shadow mode, with LAYA implemented, replaceable
and unevaluated — and that is stated in the product, not only here.

---

## A. Upstream findings

Full detail in `docs/PHASE_1_3_UPSTREAM_AUDIT.md`. The facts that shape the integration:

| item | value |
|---|---|
| release | **laya v0.5.6**, commit `309f865eb2373ffaf1b9e375f30496841492d7b0`, 2026-11-27 |
| package | `laya==0.5.6`, Apache-2.0, Python ≥3.10 |
| hard dependency | `vegaml>=0.18.0` (Apache-2.0) — the decision engine ships *inside* `laya` |
| **not** a dependency | `vegaml-learn` (PolyForm Noncommercial): never installed, never imported |
| candidate A | Vega engine, frozen decoder reader ≥0.8B — richest signals (`abstain`, `unbound`, `prediction_set`, `route`), largest footprint |
| candidate B (chosen) | `convaiinnovations/laya`, ModernBERT-large 421M, 842.6 MB weights, 512-token context |
| candidate C | `convaiinnovations/laya-typed-decisions`, 421M, fine-tuned on other workflows |
| candidate D | `convaiinnovations/laya-multilingual`, mmBERT-base 322M, 643.8 MB — lightest |
| pins used | upstream's own reviewed SHAs from `laya/revisions.py`, recorded per checkpoint in `services/laya/environment.json` |

Sizes are from the Hub API. **Weight SHA-256s are recorded as `null` with the command to fill
them in**: the bytes were never downloaded, and a hash of nothing is fabrication.

## B. Architecture

```
NOEMA frontend ── HTTP ──> NOEMA API (FastAPI)
                              │
                              ├── deterministic path  ──> Reality / compiler / cache / engine
                              │      (unchanged; works with the subsystem absent)
                              │
                              └── core/decision/
                                     orchestrator (modes: disabled | shadow | suggest)
                                        │            deadline, fallback, records
                                        ├── DecisionProvider protocol
                                        │      ├── DeterministicDecisionProvider  (no model)
                                        │      ├── LayaHTTPDecisionProvider ──> 127.0.0.1:8731
                                        │      └── NullDecisionProvider        (placeholder)
                                        └── policy gate  ──> actionable? never for: abstain,
                                                              unbound, review route, truncated
                                                              state, unknown label, unsupported
                                                              op, uncalibrated threshold
```

**Ownership.** `core/decision/` imports nothing from the engine, the store, the compiler or the
checkpoint layer. It cannot create a Reality, plan a reuse, read a cache handle or write a
checkpoint — not by convention but because those modules are not reachable from it. A decision's
entire output is a `DecisionResult`, a `PolicyVerdict` and a record; the API endpoint
(`POST /api/decision/preview`) is side-effect free, and a test asserts that the Reality graph is
byte-identical before and after a call.

**Provider contract** (`core/decision/provider.py`): `decide`, `health`, `capabilities`, `close`.
Two implementations plus a null; `load_provider({"provider": ...})` is the only place names become
objects, and an unknown name raises rather than degrading silently.

**API**

| endpoint | shape | notes |
|---|---|---|
| `GET /api/decision/status` | mode, provider health, capabilities, fallback | read from the orchestrator, never a hard-coded list |
| `POST /api/decision/preview` | `{user_request, current_mode, selected_reality_count, selected_reality_types, context_summary, has_runtime_selection, deadline_ms}` → `{result, verdict, actionable, fallback_used}` | no side effects; 422 on an invalid state |

**Configuration** (environment, all optional, all default to off): `NOEMA_DECISION_MODE`,
`NOEMA_DECISION_PROVIDER`, `NOEMA_DECISION_POLICY`, `NOEMA_DECISION_RECORDS`,
`NOEMA_DECISION_MIN_CONFIDENCE` + `NOEMA_DECISION_CALIBRATED`, `NOEMA_LAYA_URL`,
`NOEMA_LAYA_MODEL`, `NOEMA_LAYA_CHECKPOINT`, `NOEMA_LAYA_REVISION`, `NOEMA_LAYA_API_KEY`,
`NOEMA_LAYA_TIMEOUT_S`.

**Failure design.** Every provider fault — unreachable, 5xx, 401, 503, malformed JSON, unknown
label, unnormalised probabilities, a timeout, or a provider bug — becomes a recorded fact and a
deterministic answer. The deterministic provider cannot fail (it is rules), so there is no path on
which "the decision subsystem is down" becomes "chat is down". A unit test drives this with a
provider that raises `RuntimeError` and one that returns an invented label.

## C. Model results

**Not measured, because not runnable here.** Stated as a table so the gap is not mistaken for a
gap in reporting:

| candidate | startup | size | params | peak RSS | CPU latency | accuracy | macro F1 | calibration | abstention | order sensitivity |
|---|---|---|---|---|---|---|---|---|---|---|
| A Vega 0.8B | — | ~3.2 GB fp32 | 0.8B+ | — | — | not evaluated | — | — | — | — |
| B classic English | — | 842.6 MB bf16 → 1.68 GB fp32 | 421M | — | — | not evaluated | — | — | n/a (no `abstain`) | — |
| C typed-decisions | — | 842.6 MB → 1.68 GB | 421M | — | — | not evaluated | — | — | n/a | — |
| D multilingual | — | 643.8 MB → 1.29 GB | 322M | — | — | not evaluated | — | — | n/a | — |

What *was* measured, on this host: `import laya` = 35 MB RSS; `laya + torch + transformers` =
244 MB; available RAM 1485 MB of 1982 MB, no swap; bf16 CPU fast path unavailable, and the pinned
release runs the encoders in **fp32** on CPU (`laya/agent.py`), so resident weights are 1.68 GB
(B/C) and 1.29 GB (D) before the 244 MB stack. **None fits**, D included, and none fits alongside
NOEMA's generation model in a second process. `services/laya/start.sh` encodes that arithmetic and
refuses to start:

```
start: english needs ~1960 MB resident; 1499 MB available
start: refusing to start. … Nothing is downloaded and nothing is started.
```

This is a hardware ceiling, not a licensing or code problem. Unblocking requires ≥1.6 GB free
RAM *in addition* to the generation model (≈2.4 GB total) for the smallest candidate; the exact
requirements and commands are in the audit doc §5.

**Decision recorded at the gate:** no checkpoint is downloaded on this host and no further load is
attempted. LAYA remains implemented, pinned and *explicitly unevaluated*; the sidecar refuses to
start rather than half-start. Quantised ONNX is out of scope for this phase — it would need its own
feasibility study and, more importantly, its own calibration evaluation, because a quantised
encoder's abstention behaviour cannot be inherited from an fp32 document.

## D. NOEMA evaluation

**Dataset** (`experiments/laya/datasets/interaction_intent.jsonl`, **v0.2.0**, digest
`sha256:5f88b3ae064f42e96509cbcbb77aa0480773aab83a0f56fd79e5418aa7693f93`): **401 hand-written
examples in 290 families** — inside the brief's 400–600 band. Splits **287 train / 38 val / 76
test**, assigned by a bucket of `sha256(family)` so a paraphrase can never cross a partition.

Label distribution: continue_chat 41, other 42, switch_view 39, branch_from_reality 35, clarify 35,
compare_realities 35, explain_runtime 35, explore_generation 35, inspect_reality 35, multi_step 35,
request_intervention 34. Difficulty: clear 126, ambiguous 104, typo 33, short 32, adversarial 26,
multi 25, long 19, negation 15, unsupported 11, correction 10.

**Expansion was additive.** The 235 new rows were appended with new families; **all 166 v0 rows are
byte-identical to the committed version** (verified by diffing every row against
`git show HEAD^:…`), so no annotation was corrected and the v0 rows keep their splits. That is what
makes the two measurements comparable at all.

### D.1 The baseline, re-measured with the rule set **frozen**

> **Superseded, not corrected.** Phase 1.4 strengthened this ruleset; the numbers below remain the
> accurate record of what *ruleset v1* did, and v1 is still runnable as
> `--provider deterministic_v1`. See `docs/PHASE_1_4_REPORT.md` for ruleset v2 (0.8553 test /
> 0.9737 validation) and for the comparison against these figures.

No rule in `providers/deterministic.py` was touched in this step (`git diff` on it is empty). The
only thing that changed is the data.

| split | n | accuracy | macro F1 | clarify recall | other recall | coverage | selective accuracy | p50 / p95 |
|---|---|---|---|---|---|---|---|---|
| train | 287 | 0.589 | 0.622 | 0.308 | 0.944 | 0.530 | 0.836 | 0.04 / 0.13 ms |
| val | 38 | 0.605 | 0.507 | 0.600 | 1.000 | 0.500 | 0.895 | 0.04 / 0.15 ms |
| **test** | **76** | **0.605** | **0.588** | **0.500** | **1.000** | **0.592** | **0.911** | **0.03 / 0.19 ms** |

Per class on test (support / precision / recall / F1):

| label | n | P | R | F1 |
|---|---|---|---|---|
| explain_runtime | 9 | 1.000 | 0.778 | 0.875 |
| continue_chat | 13 | 1.000 | 0.692 | 0.818 |
| compare_realities | 8 | 0.857 | 0.750 | 0.800 |
| branch_from_reality | 6 | 0.714 | 0.833 | 0.769 |
| switch_view | 4 | 0.750 | 0.750 | 0.750 |
| multi_step | 7 | 1.000 | 0.571 | 0.727 |
| request_intervention | 9 | 1.000 | 0.556 | 0.714 |
| clarify | 4 | 0.333 | 0.500 | 0.400 |
| inspect_reality | 8 | 1.000 | 0.250 | 0.400 |
| **explore_generation** | 5 | **0.000** | **0.000** | **0.000** |
| other | 3 | 0.120 | 1.000 | 0.214 |

### D.2 v0 (166 rows) vs v0.2.0 (401 rows) — and why the number moved

| | v0 test | v0.2.0 test |
|---|---|---|
| rows | 34 | 76 |
| accuracy | 0.853 | **0.605** |
| macro F1 | 0.761 | **0.588** |
| clarify recall | 0.667 | 0.500 |
| other recall | 1.000 | 1.000 |

The decomposition says exactly where the 25 points went, and it is not a regression:

* the **34 v0 test rows still score 0.853** — same rows, same rules, same answer;
* the **42 new test rows score 0.405**;
* all 76 together: 0.605.

So the earlier figure was **optimistic because it was measured on a small set drawn from the same
authoring session as the rules it was measuring**, with overlapping vocabulary. The expanded set
contains phrasings the rules have never seen, and they collapse into `other`. **This is the most
useful result of the expansion: it replaces a flattering yardstick with an honest one.** No claim of
improvement or regression is made anywhere in this document on the basis of it — the code did not
change.

### D.3 Error analysis (test split, 30 errors)

The dominant failure is one mode: **unseen vocabulary falls through to `other`** (22 of 30 errors).
`explore_generation` never fires on test (0/5) because "lineage", "what shape does this generation
have" and "the full history of this generation" match no rule; `inspect_reality` fails 6/8 the same
way ("what plan did this run follow", "its details"). Because `other` is also the fallback for
genuinely off-topic requests, its precision collapses to 0.120 while its recall stays 1.000 — the
classic signature of a rule set using `other` as a wastebasket.

By difficulty on test: clear 0.739 (17/23), ambiguous 0.476, multi 0.800, negation 0.750, short
0.750, long 0.500, correction 0.500, adversarial 1.000 (2/2 — indeed the rules cannot be talked
into a label), **typo 0.143 (1/7)**.

Three things this measurement establishes, which v0 could not:

1. The rule set's real generalisation is ~0.6 accuracy / ~0.59 macro F1, not ~0.85.
2. Its weakest classes are vocabulary-rich ones (`explore_generation`, `inspect_reality`) and typos
   — i.e. exactly the cases where a learned encoder should help.
3. Its `clarify`/`other` behaviour is not good enough for §18's promotion bar regardless of model:
   0.500 clarify recall against the 0.90 target, and `other` precision 0.120.

### D.4 LAYA standalone and hybrid

**Not evaluated, and no number is offered.** With no checkpoint loaded there is nothing to run,
nothing to compare and nothing to combine — with no model output there is no hybrid. The comparison
harness prints the row as

```
english | unavailable | — | — | — | — | — | — | provider is not ready on this machine; no accuracy is reported
```

and `evaluation.py` refuses to compute an accuracy for a provider that failed on any example, so
"0%" cannot be mistaken for "bad model". Option-order sensitivity is likewise unperformed and says
why (the baseline matches text, not options, so it is order-invariant by construction).

### D.5 The promotion gate, stated against the honest baseline

§18 asks for macro F1 ≥ 0.85, ≥ 0.90 precision on any promoted intent, and ≥ 0.90 recall for
`clarify` and `other`. On the expanded set:

* the baseline reaches **0.588 macro F1** and **0.500 clarify recall**, so the bar is nowhere near
  met by rules;
* a model provider must clear the same **absolute** bar — the baseline being weaker does not lower
  it, and this phase has no measurement of any model to set against it.

Suggestion mode therefore stays disabled, exactly as the brief requires.

## E. Implementation

| commit | contents |
|---|---|
| `bbb45b8` | `core/decision/` (contracts, taxonomy, normaliser, policy gate, records, orchestrator, deterministic provider, LAYA adapter, provider loader), `/api/decision/status`, `/api/decision/preview`, 62 unit tests |
| `1cf98ec` | `services/laya/` (start/stop/healthcheck, requirements.lock, environment.json, configuration.example.json, README), 28 integration tests against a stub that speaks the pinned wire contract |
| `9d38d61` | `experiments/laya/` — dataset builder + dataset + manifest, evaluation harness, comparison harness with option-order sensitivity, v0 baseline results |
| `3de86b5` | `docs/PHASE_1_3_UPSTREAM_AUDIT.md`, `docs/PHASE_1_3_ANNOTATION_GUIDE.md`, interim report |
| `6739933` | dataset expansion to 401 rows (v0.2.0), re-measured baseline with rules frozen, v0→v0.2.0 comparison, this report's §D rewritten |
| *docs commit* | `docs/API_AND_WEBSOCKET_SPEC.md` §8 (both endpoints, real payloads, contract tests API-D1…D6), ADR-024 and ADR-025, `CHANGELOG.md`, README sections |

**Dataset expansion (this commit):** +235 rows, +164 families, 166 → 401 examples, splits
117/15/34 → 287/38/76, manifest `version 0.2.0`, new digest
`sha256:5f88b3ae064f42e96509cbcbb77aa0480773aab83a0f56fd79e5418aa7693f93`; dataset and manifest
renamed to drop the misleading `_v0` suffix (the version lives in the manifest). No rule changed,
no existing row edited.

**Cross-references:** the two endpoints are specified in `docs/API_AND_WEBSOCKET_SPEC.md` §8 —
including the rule that `actionable` is the only permission bit and that `route` is read instead of
a confidence number — and the two decisions this phase turns on (separate-process service;
suggestion mode gated on measurement) are ADR-024 and ADR-025 in `docs/DECISIONS.md`. `CHANGELOG.md`
carries the same numbers with the "not done, on purpose" list attached.

**Files created:** `core/decision/{__init__,contracts,taxonomy,normalizer,policy,provider,orchestrator,records,errors}.py`,
`core/decision/providers/{__init__,deterministic,laya_http}.py`, `services/laya/{README.md,start.sh,stop.sh,healthcheck.sh,requirements.lock,environment.json,configuration.example.json}`,
`experiments/laya/{build_dataset.py,evaluation.py,compare_providers.py,datasets/,manifests/,results/}`,
`tests/decision/{unit,integration}/…`, three docs.
**Files changed:** `api/app.py` (two endpoints, the orchestrator factory, one request model).

**Tests:** `tests/decision` — **90** (62 unit, 28 integration). Full suites after the expansion:
**CPU 450 passed**, **real-model 69 passed**, **browser 33 passed**, `tsc --noEmit` clean (no
frontend change was made). The Phase 1.2 token-identity and clean-recomputation tests are
untouched and green. The dataset is code-adjacent, so `tests/decision/unit` also re-checks the
taxonomy the labels are drawn from; a label outside it fails the suite rather than quietly
inflating the dataset.

**Browser evidence: none, and none is claimed.** No interface change was made: the brief allows
LAYA in the UI only in suggestion mode, which this phase does not reach. `/api/decision/status` is
available for a later inspector surface; nothing renders it yet.

## F. Limitations

1. **No LAYA model was run, so nothing is known about its accuracy, calibration, abstention,
   order-sensitivity or latency inside NOEMA.** Every number in §D is the deterministic baseline.
2. **The comparison the brief actually wants (baseline vs LAYA vs hybrid) still cannot be made:**
   the data now exists in the right quantity (401 rows), but no checkpoint can be loaded here. And
   as §D.2 shows, the baseline's honest generalisation is ~0.6 accuracy, so the yardstick a model
   must beat is *lower* than v0 suggested — which does not lower §18's absolute bar.
3. **The adapter is verified against a stub of the pinned wire contract**, not against the pinned
   release itself. The contract was read from the installed 0.5.6 source rather than from
   documentation, which reduces the risk but does not eliminate it.
4. **`unbound`/`abstain`/`prediction_set`/`route` only exist on the Vega engine**, which is the
   candidate that fits least. With a classic checkpoint the gate has no model-side abstention to
   respect and relies on the label, the schema and the (uncalibrated, therefore unused) confidence.
5. **The deterministic baseline is weak on unseen vocabulary and typos** (typo recall 0.143 on
   test; `explore_generation` 0/5; `other` precision 0.120 because it is the wastebasket). It is
   reported, not papered over. A vocabulary pass trained on the expanded *train* split would raise
   these numbers legitimately and was deliberately **not** done here, so that this commit reports
   one rule set measured on one dataset rather than a moving target.
6. **Records store a hash and a length of the request, not the text**, so post-hoc analysis of live
   traffic can tell two requests apart but cannot re-read them. The evaluation path opts in to
   storing text explicitly.
7. **No automatic routing** (the brief's "future mode") and no UI beyond the two endpoints.
8. **Two working-tree conveniences are not production posture**: the venv uses
   `--system-site-packages`, and `NOEMA_DECISION_RECORDS` writes to the store directory.

## G. Reproduction

```bash
cd /home/user/noema

# ---- baseline (no model, no weights, no network)
python3 experiments/laya/build_dataset.py          # rewrites dataset + manifest, prints digest
python3 - <<'EOF'
import hashlib, json
b = open("experiments/laya/datasets/interaction_intent.jsonl", "rb").read()
print("examples", b.count(b"\n"), "sha256", hashlib.sha256(b).hexdigest()[:16])
EOF
# 401 examples, 290 families; test 76 rows, acc 0.605, macro F1 0.588
python3 experiments/laya/evaluation.py --provider deterministic --split train
python3 experiments/laya/evaluation.py --provider deterministic --split val
python3 experiments/laya/evaluation.py --provider deterministic --split test
python3 experiments/laya/compare_providers.py --sensitivity

# ---- the subsystem's own tests
python3 -m pytest tests/decision -q                       # 90 passed
python3 -m pytest tests -q --ignore=tests/real --ignore=tests/browser   # 450 passed

# ---- API surface
NOEMA_DECISION_MODE=shadow NOEMA_DECISION_PROVIDER=deterministic \
  python3 -m uvicorn api.app:create_app --factory --port 8600
curl -s localhost:8600/api/decision/status | python3 -m json.tool
curl -s -X POST localhost:8600/api/decision/preview \
  -H 'content-type: application/json' \
  -d '{"user_request":"compare the last two branches","selected_reality_count":2}'

# ---- the LAYA path, on a host with >= 2.4 GB free RAM and after weight approval
python3 -m venv --system-site-packages /home/user/.venv-laya
/home/user/.venv-laya/bin/pip install -r services/laya/requirements.lock
services/laya/start.sh english          # refuses here, with the arithmetic
services/laya/healthcheck.sh
python3 experiments/laya/evaluation.py --provider laya --split test \
  --config services/laya/configuration.example.json
services/laya/stop.sh
```

---

## What remains — and the next recommended phase

**Remaining inside Phase 1.3 (all blocked on a host with ≥ 2.4 GB free RAM):**

1. **P1 proper:** acquire the chosen checkpoint, start the service, record weight hashes and
   measured startup / RSS / latency at 1, 2 and 4 threads.
2. **P6:** run the frozen 401-row dataset against candidates B, C and D; report per-class,
   calibration, abstention and option-order sensitivity; compare against this document's baseline.
3. **P7:** only if §18's gates are met — a suggestion chip in `ChatView` with the decision record
   in the existing inspector.
4. **P8/P9:** branch prioritisation, concurrent-resource measurements, release checks.

**Recommended next phase: `NOEMA Phase 1.4 — Deterministic Baseline Strengthening and Decision
Quality Gates`.** Rationale, from this phase's own evidence:

* The measured baseline (0.605 accuracy / 0.588 macro F1 / 0.500 clarify recall) is the thing LAYA
  would have to beat, and it is currently weak enough that *either* outcome of a future model
  comparison would be ambiguous: a model that barely beats 0.6 has not clearly earned a place, and
  a model that loses to 0.6 tells us little about the model's capacity. Strengthening the baseline
  on the expanded train split — vocabulary coverage, typo tolerance, a real `other`/`clarify`
  policy instead of a wastebasket — makes the eventual comparison *decisive*, which is the whole
  point of building it.
* It needs no weights, no downloads and no new hardware, so it fits this environment exactly.
* It is bounded work: the harness, the data and the metric set already exist; the change is to the
  rule set, measured on the same splits, with a documented single tuning pass on train/val and one
  final test reading.

Secondary, in order: **Phase 1.5 — LAYA evaluation on a suitable host** (the moment RAM allows,
using the 401-row dataset and the frozen baseline from 1.4 as the yardstick), and **Phase 1.6 —
Suggestion Mode** (only if 1.5 clears §18).
