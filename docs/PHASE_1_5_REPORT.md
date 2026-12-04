# Phase 1.5 — LAYA evaluation preparation: report

**Status:** preparation complete. **Phase 1.5 is ready to execute on a host that can hold a
checkpoint — and it was not executed here.** Nothing was downloaded, no weight was loaded, no LAYA
accuracy or latency figure exists, and suggestion mode and automatic routing remain off.

The verdict in one line: **every artefact the execution needs exists and passes its own checks; the
only things missing are a checkpoint on disk and about 500 MB of RAM.** Section 9 states exactly what
that means and §10 what it does not.

---

## 1. What was asked, and what was delivered

| brief item | delivered | evidence |
|---|---|---|
| 1. audit the Phase 1.3 adapter against the pinned upstream release | **executed**, not re-read: the pinned release's own FastAPI app served under a fake checkpoint, the real adapter pointed at it, 7 findings (6 fixed) | `docs/PHASE_1_5_ADAPTER_AUDIT.md`, `tests/decision/integration/test_laya_wire_contract.py` (11 tests) |
| 2. verify the harness compares v3, v2, LAYA and a hybrid directly | yes, with a comparability rule per field and an evaluation-only hybrid that records which arm answered | §3, `experiments/laya/hybrid.py`, `tests/decision/unit/test_hybrid_provider.py` (12) |
| 3. reproducible configurations for English, typed-decisions, multilingual | 4 configs, each usable as `--config` and carrying its service-side pin | §4, `experiments/laya/configs/` |
| 4. verify dataset manifests, checkpoint pins, dependency locks, result schemas | one command, 21 checks, 0 failures | §5, `experiments/laya/verify_preflight.py`, `result_schema.py` |
| 5. CPU startup, memory, latency, concurrent GPT-2 + LAYA measurement scripts | written and dry-run here; every model-dependent block skips with its reason | §6, `experiments/laya/measure_service.py`, `stub_service.py` |
| 6. exact hardware and RAM requirements for another local host | 4 GB minimum / 8 GB recommended, per process, with the fp32 doubling made explicit | §7, `docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` |

Nothing in phase 1.4.1's record moved: v3's frozen 0.8256 on the independent test split, v2's 0.7209
on the same split, both manifests still verify (`f5d5e08ccada…`, `bd68557feb8a…`), and every stored
result still validates against the schema.

## 2. The audit, in one paragraph

The 1.3 audit was a careful reading of `laya/serve.py` and it was structurally right: routes, request
and response fields, limits, auth, truncation reporting and the 503 gate all match what the release
actually does. The two failures were behavioural, and both would have been invisible until a real run:
a key-locked service's 200-with-no-body was read as **ready**, and the checkpoint pin scheme named the
**standalone** repositories for `multilingual` and `typed-decisions` when the service loads both from
the **bundle**. A third, quieter one was `provider_version = ""` on every decision, because the Jev
payload has no version field. Two more were the wrong confidence field and a lock file that pinned
ranges. Details, severity and the fix for each: `docs/PHASE_1_5_ADAPTER_AUDIT.md`.

The method change is the lasting part. Phase 1.3 could only check the adapter against a stub written
from the same reading; a stub cannot disagree with its source. `experiments/laya/stub_service.py` seats
a fake checkpoint inside a real `laya.router.Router` and serves the **real app**, so
`test_laya_wire_contract.py` compares the adapter with upstream rather than with a restatement of
upstream. Eleven tests, no weights, ~2.5 s.

## 3. Does the harness compare the four candidates directly?

Yes for the label-level numbers, no for two of the headline ones unless a mode is fixed — and that
distinction is now written down rather than assumed.

| number | comparable across v3 / v2 / LAYA / hybrid? | why |
|---|---|---|
| accuracy, macro F1, per class, by difficulty | **yes** | computed from `(expected, label)`; the gate and the mode do not touch the label |
| coverage | **yes** | share of rows with a `suggested`/`fallback`/`accepted` verdict — verdict-based, so mode-independent |
| selective accuracy | **yes, with its coverage** | defined on the answering subset, so it moves with coverage; quoting it alone compares two different subsets |
| `actionable_rate` | **only under one mode** | it is `mode is SUGGEST and verdict.actionable`, so a shadow run reports 0.0 by construction. The harness runs deterministic providers in `shadow` and everything else in `suggest` (the Phase 1.4 default, kept so old numbers stay comparable) and now records `actionable_rate_comparable` so a reader cannot compare a 0.0 with a real rate |
| `brier`, `ece` | **between probabilistic providers only** | a deterministic ruleset returns no distribution, so the harness writes `null` with a reason rather than scoring a one-hot vector that was never a distribution |

Three changes make this checkable rather than assertable:

* `evaluation.py --mode {auto,shadow,suggest}` — `auto` is the Phase 1.4 behaviour; `suggest` puts every
  provider behind the same gate when a comparison needs it. The mode is already recorded in every
  result document, and it now also carries `actionable_rate_comparable`.
* `--provider hybrid` with `experiments/laya/hybrid.py` — v3 first, LAYA where v3 answers `other`.
  Evaluation-only: `PROVIDER_NAMES` is unchanged, `load_provider` still refuses the name, and no
  environment variable selects it (ADR-032). The rule is fixed in advance, has no confidence threshold
  (uncalibrated probabilities cannot justify one), and every row records the arm that answered —
  `arms` and `arm_counts` in the document.
* `result_schema.comparable_fields()` — the table above, as code, applied to a document rather than
  remembered by a person.

Rehearsed end to end on this machine, against the stub, on real configs: a LAYA document and a hybrid
document both validate, the hybrid's `secondary` arm is populated by rows where v3 said `other`, and a
constant second arm measurably **reduces** accuracy — proof the arm really overrides rather than
decorating (`tests/decision/integration/test_laya_rehearsal.py`, 6 tests, no weights).

## 4. The four configurations

Each file is simultaneously the provider config (`--config`), the service-side pin, and the evaluation
plan. `verify_preflight.py` and `tests/decision/unit/test_eval_configs.py` keep the three views agreeing.

| config | alias | loads from | pin | resident fp32 | context |
|---|---|---|---|---|---|
| `laya_english.json` | `english` | `convaiinnovations/laya` (root) | `55cf4c4e…7851` | ~1 700 MB | 512 |
| `laya_typed_decisions.json` | `typed-decisions` | `convaiinnovations/laya` / `typed-decisions` | `55cf4c4e…7851` | ~1 700 MB | 1 024 |
| `laya_multilingual.json` | `multilingual` | `convaiinnovations/laya` / `multilingual` | `55cf4c4e…7851` | ~1 300 MB | 1 024 |
| `hybrid_english.json` | v3 + `english` | — | defers on `other` | both | — |

All four pin the same dataset (independent v1.0.0, digest `sha256:68f0bee3…`), the same split discipline
(`val` for development, `test` read once), the same gate (`require_route_auto: true`, which is inert for
providers that report no route; `min_confidence: null`, because an uncalibrated threshold is not a
policy), and the same things to record (`provider_version`, `checkpoint_revision`, dataset digest,
taxonomy digest, latency, truncation, warnings). `max_len` is deliberately not sent: the service default
is the checkpoint's own context, and a state that exceeds it comes back with `usage.truncated`, which
the gate refuses rather than acting on half an input.

## 5. Verification, as it was actually run

```
$ python3 experiments/laya/verify_preflight.py            # with the pinned release importable
# (output abridged: 21 checks over 5 sections, every line of which is printed in full by the tool)
  PASS  dataset interaction_intent                401 rows, splits train 287 / val 38 / test 76, v0.2.0
  PASS  dataset interaction_intent_independent    323 rows, splits train 190 / val 47 / test 86, v1.0.0
  PASS  manifest interaction_intent               ok: 6 result files match, f5d5e08ccada…
  PASS  manifest interaction_intent_independent   ok: 9 result files match, bd68557feb8a…
  PASS  configurations                            4 files
  PASS  {each config} shape / pins / arms         (12 checks over 4 files, abridged here)
  PASS  lock laya 0.5.6 | vegaml 0.20.1 | cryptography 50.0.2 | fastapi 0.165.0 | uvicorn 0.54.0
  PASS  result schemas                            21 files, 0 malformed
  WARN  dataset.name                              9 frozen files predate the field; evidence, not rewritten
  READY: 21 checks, 0 failed, 1 warning, 0 skipped
```

The warning is deliberate. Nine result files from before Phase 1.4.1 record `version`/`digest`/`path`
and no `dataset.name`; they are frozen evidence, so the schema fits them instead of the reverse, and
the check names the field they predate rather than quietly passing them.

Dataset and lexicon provenance, re-checked:

```
$ python3 experiments/laya/build_dataset_independent.py --check   -> ok: 323 examples, 95 families, sha256:68f0bee3…
$ python3 experiments/laya/derive_lexicon.py --check               -> ok: 56 training cues
$ python3 experiments/laya/derive_lexicon.py --check --dataset interaction_intent_independent
                                                                   -> ok: 41 training cues
```

## 6. The measurement scripts, and the ones that could not run here

`experiments/laya/measure_service.py` measures, against a real service:

* **startup** — seconds from launching `services/laya/start.sh <alias>` to the adapter's `health()`
  reporting ready at the pinned revision, with memory sampled along the way. "Ready" means a checkpoint
  is resident; "the process is alive" is not the same fact.
* **memory** — the service tree's `VmHWM` and the host's `MemAvailable` idle, after a decision burst,
  and with a generation model loaded beside it.
* **latency** — end-to-end per decision as NOEMA sees it, p50/p95/max over a real split.
* **determinism** — the same request repeated: identical label and identical probabilities, or a report
  that the checkpoint on this host is not reproducible.
* **concurrency** — N in flight, counting 503 refusals (the service refuses rather than queues) instead
  of retrying them into a latency number.
* **GPT-2 beside it** — generation in a thread while decisions are made, reporting `MemAvailable` before,
  during and after, and an `oom` flag. The brief's fifth item, which is what the brief's "concurrent"
  means: an OOM kill, not a slow p95.

Run here, against the stub (a rehearsal, so the numbers describe the plumbing):

| what | result |
|---|---|
| `--dry-run` on this host | `needs ~1960 MB … 1451 MB available` → **exit 3, short by 509 MB**. The arithmetic agrees with `start.sh`, independently computed |
| latency, stub with 5 ms synthetic delay | p50 6.64 ms, p95 7.37 ms → **adapter + loopback HTTP costs ~1.6–2.4 ms** |
| latency, stub with no delay | p50 1.9 ms |
| determinism | identical labels and probabilities across repeats |
| concurrency 2 and 4 in flight | all answered, no errors (the stub has no admission gate; the real one does) |
| `--with-gpt2` | **not run**: `torch/transformers` are not importable in this environment, and this machine downloads no weights |
| anything involving a checkpoint | **not run**: no weights on this machine, by constraint |

`services/laya/start.sh english` on this machine now stops at its first preflight — the venv in this
workspace snapshot has lost its interpreter symlink (`bin/python` absent; `site-packages` intact), so it
prints the two commands that rebuild it and exits 2. Behind that is the memory refusal Phase 1.3
demonstrated (exit 3, arithmetic printed), which `measure_service.py --dry-run` reproduces exactly.

## 7. What the executing host needs

Full detail in `docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md`. The load-bearing numbers:

| | resident |
|---|---|
| LAYA `english` / `typed-decisions` | ~1 945 MB (fp32 weights ≈ 2 × the 842.6 MB bf16 Hub file, + ~260 MB runtime) |
| LAYA `multilingual` | ~1 548 MB (643.8 MB file) |
| GPT-2 (124M) beside it | ~750 MB |
| NOEMA backend | ~200 MB |
| **all four, the concurrency measurement** | **~2.9 GB steady, ~3.8 GB peak** |

So: **4 GB free RAM** is the floor for LAYA alone (one checkpoint at a time), **8 GB** to run the
concurrent GPT-2 row, and this machine's ~1.45 GB fails both. Disk: 0.65–0.85 GB per candidate plus
the repo. One-time network: 846.2 MB per 421M candidate, 678.2 MB for `multilingual` (exact bytes verified from
repository metadata and recorded in `services/laya/environment.json`). GPU: not needed, and not wanted — it would
change what is being measured.

## 8. Test evidence

```
$ python3 -m pytest tests/decision -p no:warnings            (with the pinned release importable)
306 passed

$ python3 -m pytest tests/decision -p no:warnings            (laya not importable — NOEMA's own case)
286 passed, 5 skipped        # the 20 laya-dependent tests skip with a reason

$ python3 -m pytest --ignore=tests/real --ignore=tests/browser
644 passed, 1 skipped
   tests/api 27 · tests/architecture 1 skipped · tests/integration 96 · tests/property 17 ·
   tests/unit 198 · tests/decision 306
```

53 of those tests are new in this phase: 11 wire-contract, 6 rehearsal, 12 hybrid, 11 result-schema,
13 configuration. The suite passes both with the pinned release installed and without it, which is the
property NOEMA needs — `laya` is never a dependency of its own test suite.

**Not run in this environment, and why:** `tests/real` (69 tests) fails at collection because `torch`
is not importable here and `gpt2` weights are not cached; running it would mean downloading model
weights on this machine, which the brief forbids. `tests/browser` (33) skips because Playwright is not
installed. Both passed in the environment that produced the Phase 1.4.1 numbers; neither is affected by
anything this phase changed (no code path outside `core/decision/providers/laya_http.py` and
`experiments/laya/` was touched by the adapter work, and that adapter has no product caller while the
mode is `disabled`).

## 9. Verdict: ready to execute, on a suitable host

**Ready.** Concretely, on a host with ≥ 4 GB free RAM (≥ 8 GB for the GPT-2 row) and one-time network
access for ~0.9 GB of weights, the remaining work is mechanical and ordered in
`docs/PHASE_1_5_EXECUTION_REQUIREMENTS.md` §5: install the lock, fetch the bundle at the pinned commit,
record the weight hashes, start one candidate, confirm `healthcheck.sh` says `ready` at
`55cf4c4e…`, run `measure_service.py`, evaluate on `val`, freeze the configuration, then take the single
`test` read and write the result.

What makes "ready" a claim rather than a hope:

* the adapter was checked against the release's **executed** behaviour, not a description of it, and
  the three defects that would have spoiled or faked the first real run are fixed with tests;
* the pins are the commits the service actually loads, checked against upstream's own tables;
* the configs, the lock, the schema and the dataset digests are one command that fails loudly;
* the harness's four candidates were rehearsed through the real adapter, the real app and the real
  gate, so the only unknown left is the model itself;
* the measurement scripts run, skip with a reason, or refuse with the arithmetic — none of them report
  a zero where nothing was measured.

Two conditions, both outside this machine: **weights** (a one-time download the brief confines to the
executing host) and **RAM** (~500 MB more than available here for the smallest candidate).

## 10. What this report does not say

* It does not say LAYA is better, worse, faster or slower than v3. No model ran. The numbers in §3 and
  §6 are properties of a stub and are labelled as rehearsals everywhere they appear.
* It does not say the hybrid will help. It says the instrument exists, the rule is fixed, the arm that
  answered is recorded, and the deferral costs the `other`-correct rows when the second arm is wrong —
  which is the trade the measurement will price.
* It does not re-open the frozen readings. v3's 0.8256 stands, v2's 0.7209 stands, and the four deferred
  v3 fixes from Phase 1.4.1 §F.2 are still unapplied and still need a third independent split (ADR-030).
* It does not lift a single constraint: no ONNX, no quantisation, no tilelang fast path, no cloud, no
  external inference API, no suggestion mode, no automatic routing, no calibration metric for a
  deterministic provider.

## 11. Open items carried forward

| item | why it is open | where |
|---|---|---|
| `Server-Timing: inference;dur=…` unused | the adapter measures wall clock, which is what NOEMA pays; separating the model's own time is a refinement for a host where it is large enough to matter | audit §7 |
| LAYA's ECE is now on `max(p)` but no calibration was fitted | temperature scaling is a separate task with held-out data of its own; nothing here fits or claims one | ADR-033 |
| `weight_hashes.sha256` is `null` | those bytes were never on this machine; fabricating a value would be worse than the null | `services/laya/environment.json` |
| the venv in this snapshot has no interpreter | `bin/python` is gone, `site-packages` intact; `start.sh` prints the rebuild commands, and the requirements doc has them | §6 |
| `multi_step`, `other` precision, and the four deferred v3 fixes | unchanged from Phase 1.4.1 and still blocked on a third split | `docs/PHASE_1_4_1_REPORT.md` §F.2 |
