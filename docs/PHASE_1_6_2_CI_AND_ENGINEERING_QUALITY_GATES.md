# Phase 1.6.2 — CI and Engineering Quality Gates

**Branch:** `phase-0.85-real-model` (unchanged; `master` is untouched)
**Start commit:** `565981a` — *fix(web,api): Phase 1.6.1 priority product defect sweep*
**Scope:** make every quality claim about this repository checkable by a machine, on every pull
request, without a human remembering to run anything. No product features, no architecture change,
no Phase 1.7 work, no weight downloads, no LAYA inference, no cloud or paid compute, no deploy or
publish step.

Source of truth for what was missing: `docs/PHASE_1_6_PRODUCT_AND_ARCHITECTURE_AUDIT.md` and
`docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` §Phase 1.6.2.

---

## 0. The one-paragraph version

Before this phase the repository had eight quality claims and zero enforcement: a 653-finding lint
run nobody executed, 47 type errors nobody looked at, a 674-test suite that only ran when someone
typed the command, a verifier with a latent `NameError`, and a coverage number quoted in documents
but measured nowhere. This phase installs the gate: one workflow with eight jobs (A–H), every tool
version pinned to the exact build that produced the numbers below, every lint and type exception
written down with its reason and ratcheted so it cannot grow, and one command —
`tools/ci_local.sh` — that reproduces all eight jobs locally. The lint debt is gone where the
product ships: **165 findings in shipped code and tests → 0**, while `experiments/` keeps its 147
findings *on purpose*, pinned and monitored. Type errors went **47 → 42** and the remaining 42 are
pinned, not silenced. The suite gained one real test (branch isolation). Nothing in the product's
behaviour changed, and the Phase 1.2 token/cache/checkpoint/ancestry guarantees are re-verified
green.

---

## 1. The baseline, measured before touching anything

All numbers were produced on `565981a` with the environment described in §3. "Repo-wide" means
`ruff check .` over the whole tree; "shipped + tests" means `core api adapters store services web
tests verify_implementation.py`.

| Claim | Baseline measurement | Where it came from |
|---|---|---|
| Lint | **653** ruff findings repo-wide (config: `line-length = 100`, select without `BLE`) | `ruff check .` |
| Lint, same tree, this phase's config | **312** repo-wide / **165** shipped + tests / **147** `experiments/` | `ruff check .` on a `git worktree` of `565981a` with the new `pyproject.toml` |
| Types | **47** mypy errors in 8 files, 45 source files checked | `mypy` (strict, `core` + `adapters` + `api`) |
| CPU tests | **674 passed, 1 skipped** (21.7 s) | `pytest tests --ignore=tests/real --ignore=tests/browser` |
| Browser tests | **40 passed** (101 s, Chromium) | `pytest tests/browser` |
| Verifier | **35/35** — but it could not run before this phase: it used `pathlib` without importing it | `python verify_implementation.py` |
| TypeScript | clean | `npx tsc --noEmit -p web` |
| Bundle | 237.91 kB JS / 32.35 kB CSS (73.84 / 6.81 kB gzip) | `npm run build:single` |
| Coverage | **79 %** over `core+api+store+adapters` (4713 statements, 999 uncovered), `adapters/hf_hooks.py` at 0 % | `pytest --cov=…` |

The single skip is `tests/architecture/test_second_architecture.py`, which needs `torch`. That is
the only skip the CPU gate treats as legitimate in the baseline environment — see §7.

---

## 2. What the gate is

`.github/workflows/ci.yml`, eight jobs, on every pull request and every push to `master`. Job
letters match the phase brief.

| Job | Runs | Fails when |
|---|---|---|
| **A** `python-tests` | `pytest tests --ignore=tests/real --ignore=tests/browser` on Python **3.11** and **3.13**, JUnit report kept, every skip classified by `tools/report_skips.py` | any test fails, or any skip is not explained by the environment |
| **B** `browser-tests` | `pytest tests/browser`, `playwright install --with-deps chromium`, JUnit report + screenshots kept | any browser test fails, or a skip is unexplained |
| **C** `typescript` | `npm ci` from `web/package-lock.json`, then `npx tsc --noEmit -p .` | any type error |
| **D** `build` | `npm ci`, `npm run build:single`, then asserts `dist/noema.js` and `dist/noema.css` exist and are non-empty (they are what `web/index.html` loads by name) | the build fails or stops emitting either artefact |
| **E** `verifier` | `python verify_implementation.py` | any of the 35 claims is false |
| **F** `ruff` | `ruff check` over everything the product ships **and** the tests that guard it (zero tolerance), then `tools/quality_baseline.py check ruff` for `experiments/` | any new finding anywhere |
| **G** `types` | `mypy` (strict) over `core`, `adapters`, `api`; the report is published in the job summary, then `tools/quality_baseline.py check mypy` | any type error *beyond the pinned 42* |
| **H** `coverage` | `pytest --cov=core --cov=api --cov=store --cov=adapters`, then `tools/coverage_floor.py` | executed-code coverage < **90 %**, or total < **78 %** |

Design rules baked into the workflow, each with a reason:

* **`tests/real` is excluded by path, not by marker.** A marker can be deselected by a config
  change; a path cannot be included by accident.
* **`HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`** are set for every job. If any code path
  ever tries to fetch a model, the job fails loudly instead of downloading 2 GB on a shared
  runner. CI installs no torch, no transformers, and never runs LAYA.
* **`NOEMA_DECISION_MODE=disabled` / `NOEMA_DECISION_PROVIDER=disabled`** are set explicitly, so
  the decision gate in CI is the product's default rather than an accident of a missing variable.
* **`permissions: contents: read`**, no secrets, no registry, no Docker, no `git push`: nothing in
  this workflow can deploy or publish.
* **Concurrency cancels superseded runs on pull requests only** — never on `master`.
* **Nothing gate-relevant is cached.** Dependencies are cached (pip, npm); bundles, coverage and
  test results are not, because a cached result is not a result.

### The four helper tools

Small, dependency-free, and each one is the reason a corresponding claim in this document can be
trusted:

| File | Purpose |
|---|---|
| `tools/ci_local.sh` | runs all eight gates locally, in the same order and with the same commands as CI. `tools/ci_local.sh A F G` runs a subset. Finds the pinned interpreter (`../.venv-laya` in this sandbox, `.venv` elsewhere) instead of assuming `python3`, and prefers the ruff/mypy that `requirements-ci.txt` pins. |
| `tools/quality_baseline.py` | `record` / `check` for the two pockets that are not zero (`experiments/` lint, mypy). Keys findings by `(file, rule)` + count, so unrelated edits do not invalidate the baseline but a new finding always fails. |
| `tools/coverage_floor.py` | enforces both coverage floors and **prints** the environment-blocked module instead of letting the floor quietly omit it. |
| `tools/report_skips.py` | turns "6 skipped" into a classified list; fails the job on a skip that is not explained by a missing dependency. |

---

## 3. Pinned tool versions

`requirements-ci.txt` — every version `==`, never a range; the file states what is deliberately
absent and why.

| Group | Pins |
|---|---|
| Test runner | `pytest==9.0.3`, `pytest-cov==7.1.0`, `coverage==7.17.5`, `hypothesis==6.170.23` |
| Browser | `playwright==1.65.2` (the browser build is installed to match it) |
| Application surface the tests import | `fastapi==0.165.0`, `starlette==1.10.0`, `uvicorn==0.54.0`, `pydantic==2.14.4`, `httpx==0.28.1` |
| Gates F and G | `ruff==0.17.6`, `mypy==2.4.1` |
| Python | 3.11 and 3.13 in the matrix (`requires-python = ">=3.11"`) |
| Frontend build | Node **20**; `web/package.json` now pins **exact** versions (`react 18.3.1`, `react-dom 18.3.1`, `@types/react 18.3.31`, `@types/react-dom 18.3.7`, `@vitejs/plugin-react 4.7.0`, `esbuild 0.24.2`, `typescript 5.9.3`, `vite 5.4.21`) and `web/package-lock.json` is committed, so `npm ci` installs exactly one tree. `npm ci --dry-run` verifies the two files agree. |

Version drift is not hypothetical here: the audit's older lint numbers (218 findings, 45 type
errors) differ from the baseline above purely because ruff and mypy moved between phases.
Pinning is what makes this document reproducible.

---

## 4. Lint: 165 → 0 in shipped code, 147 pinned in `experiments/`

### 4.1 The decision that shapes everything else

The repository had a `line-length = 100` setting that it had never obeyed: 82 shipped lines ran to
101–110 columns, three to 600+. Two honest options existed — reflow ~80 lines of docstring prose
(risking changes to message strings that the frozen fixtures and browser assertions match on), or
state the width the code actually keeps and enforce it. The second was chosen:

```toml
line-length = 120
```

with the reasoning written in `pyproject.toml` itself. The five lines that exceeded *that* were
reflowed — three single-line word lists and two regex alternatives — and each was verified
equivalent to `565981a`:

* `lexicon.STOPWORDS` (99 words) — compared element-by-element against the `"""…""".split()`
  original: identical sequence.
* `deterministic._OPERATION_NOISE` (76 words) and `deterministic_v2._IMPERATIVE_SHAPES` (68 words)
  — compared against the implicit string concatenation in `565981a`: identical sequence.
* `deterministic_v1`'s reasoning regex — the concatenated literal is byte-identical to the
  original single literal.

This matters because those constants decide which requests the deterministic decision provider
classifies as `continue_chat` / `compare_realities`; a changed word would be a product change.

### 4.2 Config changes, each with a reason

| Change | Reason |
|---|---|
| `select` gains `BLE` | `BLE001` (blind `except`) is the rule that actually protects the fallback and adapter boundaries. Enabling it turns the 48 existing `# noqa: BLE001` comments into **live, checked suppressions** instead of inert decoration — previously they suppressed nothing and would have rotted silently. |
| `ignore = ["UP042"]` | `UP042` wants `StrEnum`. That changes the wire format: `str(RelationType.FORK)` is `"RelationType.FORK"` today while fixtures and the browser assert `"fork"`. A lint win is not worth a contract change. |
| `allowed-confusables` | The product's own vocabulary uses `α`, `→`, `←`, `↑`, `↓`, `·`, `×`, `≤`, `≥`, `≠`, `−`, `±`, `–`, `—`, `…` in prose and UI strings. Declared explicitly rather than suppressed at every site. |
| `extend-exclude = ["web/dist", "web/node_modules"]` | Build output and vendored dependencies are not source. |
| `[tool.ruff.lint.per-file-ignores]` → `tests/real/test_checkpoint_durability.py = ["B017"]` | Seven assertions of the form "a corrupted KV payload is rejected"; the exception type comes from torch, not from NOEMA, and this suite cannot run in CI at all. |
| mypy `files` now includes `api` | `api/app.py` is where a request becomes a plan. Leaving it out was the one shipped module with no type check. It contributed 2 of the 42 errors, both real. |

### 4.3 Before / after

| Scope | `565981a` | now |
|---|---|---|
| `experiments/` | 147 | **147** (unchanged, pinned) |
| shipped + tests + `verify_implementation.py` | 165 | **0** |
| **repo-wide** | **312** | **147** |

Measured with the *same* config on both sides (a `git worktree` at `565981a` carrying this phase's
`pyproject.toml`), so the row is a real comparison rather than a config artefact. With the *old*
config the baseline was 653; that number is not comparable to the 147 above.

What the 165 were: ~106 fixed mechanically (`--fix`), the rest by hand. The hand-fixed ones are
worth naming because several were not style at all:

* `verify_implementation.py` used `pathlib` without importing it — a `NameError` waiting for a
  code path that this phase's job E now exercises on every push.
* `adapters/fakemodel.py`, `core/engine.py`, `core/compiler/plan.py`, `adapters/hf_hooks.py`:
  `zip()` without `strict=` — now `strict=True` where the lengths are an invariant (with a comment
  saying why) and `strict=False` where a prefix comparison is intended.
* `api/app.py`, `core/decision/orchestrator.py`: `try/except/pass` → `contextlib.suppress(...)`;
  dead assignments removed.
* `core/schema/intervention.py`: manual index pair loop → `itertools.pairwise`.
* Single-letter `l` bindings renamed to `layer` (a real readability defect in a codebase whose
  vocabulary is layers and streams).

`adapters/hf_hooks.py` needs a warning recorded in the session log and repeated here: it cannot be
executed in this environment, so every edit in it was made by reading the surrounding lines, never
by pattern replacement. One attempt to do the latter produced five `F821` errors and was reverted
within the same step.

---

## 5. Types: 47 → 42, and why not zero

mypy strict now covers 45 source files and reports **42 errors in 7 files** (was 47 in 8). Five
were fixed, and none of the 42 is silenced by a cast, an `Any` parameter, or a `# type: ignore` that
this phase added:

| File | Count | Kind | Why it is not fixed here |
|---|---|---|---|
| `adapters/hf_hooks.py` | 23 | 21 `no-untyped-call` (torch has no stubs), 2 `no-any-return` | PyTorch is optional and absent; typing it means installing torch, which CI must never do. Faithful annotations can only be written against a machine that can run the module. |
| `core/continuation.py` | 9 | `union-attr` on `Any \| None` parent lookups | Each is a genuine "this cannot be `None` here, and nothing proves it" gap. Fixing them means restructuring the parent resolution path — a behaviour change, which 1.6.2 forbids. Pinned, and the 20 continuation tests cover the runtime behaviour. |
| `core/checkpoint/lifecycle.py` | 5 | `call-overload` on a `dict[str, Any]` lookup | Same class: needs a typed metadata dict, which is a data-model change. |
| `core/decision/providers/deterministic_v2.py` | 3 | `arg-type`, `assignment` | Provider boundary is deliberately `Any`-shaped. |
| `core/decision/providers/laya_http.py` | 2 | `union-attr` | HTTP responses are parsed from untrusted JSON; narrowing belongs with the (LAYA-gated) tests that CI does not install. |
| `api/app.py` | 2 | `assignment`, `attr-defined` | `build_adapter()` returns one of two adapter types; the annotation gap is a modelling decision, not a typo. |
| `core/runtime/transparency.py` | 2 | `arg-type`, `no-any-return` | Reads adapter attributes by `getattr`. |

**Fixed (5):** three `# type: ignore` comments that mypy reported as `unused-ignore` — they sat on
the wrong line of a multi-line signature and suppressed nothing, which is exactly the rot this
phase exists to expose. Two hook factories in `adapters/hf_hooks.py` then reported
`no-untyped-def`; they are now annotated `-> Any` with a comment saying the callable's type is
torch's to describe.

**Not done, deliberately:** no `cast`, no new `type: ignore`, no `--ignore-missing-imports` widening,
no exclusion of a shipped module. The gate fails if the count grows; `tools/quality_baseline.py`
prints anything that *disappears* so the baseline can be tightened rather than drifting.

---

## 6. Coverage: two floors, one of them says "blocked" out loud

| Measure | Number | Floor |
|---|---|---|
| Executed code (`core`, `api`, `store`, `adapters/fakemodel.py`) | **91.3 %** (3714/4068) | **90 %** |
| Whole measured set (the above + `adapters/hf_hooks.py`) | **78.8 %** (4714 → 3714/4713) | **78 %** |
| `adapters/hf_hooks.py` | 0 % (645 statements) | excluded from the executed floor, **counted** in the total, and printed by name |

`hf_hooks.py` is *environment-blocked*, not untested-by-neglect: every entry point imports torch
through `_torch()` and downloads weights, both of which CI forbids. The tool prints the module, its
statement count, and the price it charges the total — so the exclusion is visible in the log of
every run instead of living in a config file nobody reads. The aggregate floor is the backstop that
still moves if that module grows.

Measured in a CI-like interpreter (no LAYA installed, 6 environment-blocked skips) the numbers are
91.0 % / 78.6 %: both floors hold, with the aggregate margin deliberately thin because that floor
exists to catch exactly that kind of quiet dilution.

---

## 7. Skips are reported, not tolerated

`tools/report_skips.py` classifies every skip from the JUnit report and fails the job on anything it
cannot explain by a missing dependency. Two environments were measured:

| Environment | Result | Skips |
|---|---|---|
| This sandbox's dev venv (has `laya`) | **675 passed, 1 skipped** | `test_second_architecture` (needs `torch`) |
| A bare interpreter, as in CI (no `laya`) | **655 passed, 6 skipped** | the above + 5 LAYA-pinned tests |

All six are reported *by name with the import error as evidence* in both cases. The gate's rule is
that a skip nobody notices is a test that stopped running.

---

## 8. Test change: one real test added

The 17 protected contracts were mapped to existing tests (§9). Sixteen already had direct
coverage. One did not:

**Branch isolation** was asserted only indirectly (siblings and lineage are correct), never as "the
parent comes out of a fork unchanged". `tests/integration/test_end_to_end.py::test_forking_never_mutates_the_parent`
now snapshots the parent's `as_dict()`, generated ids and checkpoint id, forks twice, and asserts
the snapshot is unchanged and that all three Realities are distinct records. A fork that quietly
rewrote the parent's cache record would previously have passed the suite.

No test was weakened, deleted or skipped. Two were *strengthened* as a side effect of the lint pass,
and one of those found a real defect:

* `tests/integration/test_checkpoint_lifecycle.py` asserted `pytest.raises(Exception)` around
  `store.load(cid)`. Narrowing it (the `B017` rule) exposed that the call was raising
  `TypeError` — `load()` requires five compatibility expectations — so the assertion had been
  passing without ever reaching the checkpoint at all. It now asserts the actual claim: the mutated
  payload is refused by the adapter with NOEMA's own `NoemaError`, and the decline names
  `checkpoint_unreadable`.
* The property tests' ambiguous `l` bindings and the context-gate fixture's call-in-default (`B008`)
  were rewritten without changing what they assert.

---

## 9. The protected contracts, and where each one is enforced

| # | Contract | Enforced by (exact tests) | Job |
|---|---|---|---|
| 1 | Exact-token continuation | `tests/unit/test_continuation_contract.py::test_a_continuation_runs_on_the_parents_exact_ids`, `tests/integration/test_token_continuation.py::test_a_continuation_carries_the_parents_exact_ids`, browser `test_the_panel_reports_exact_token_provenance` | A, B |
| 2 | Server-owned parent history | browser `test_a_continuation_sends_its_parent_and_not_an_accumulated_prompt`, `test_token_continuation.py::test_a_truncated_parent_is_continued_from_its_stored_tokens` | A, B |
| 3 | Branch isolation | **`tests/integration/test_end_to_end.py::test_forking_never_mutates_the_parent` (added)**, `tests/property/test_compiler_properties.py` | A |
| 4 | Checkpoint restoration | `tests/unit/test_checkpoint_contract.py` (36 tests), `tests/integration/test_checkpoint_lifecycle.py` (12) | A |
| 5 | Cache correctness | `tests/unit/test_context_gate.py`, `tests/property/test_compiler_properties.py`, `tests/integration/test_cache_truth.py` | A |
| 6 | Ancestry | `test_token_continuation.py::test_ancestry_is_recorded_independently_of_text`, `test_end_to_end.py::test_ancestry_cycle_is_rejected` | A |
| 7 | Runtime transparency | `tests/integration/test_runtime_transparency.py`, browser `test_the_summary_line_states_positions_not_estimates` | A, B |
| 8 | Replayability | `tests/unit/test_replayability_notes.py`, browser `test_a_card_never_paraphrases_the_replay_verdict` | A, B |
| 9 | Decision fallback | `tests/decision/unit/test_decision_contract.py::test_a_provider_crash_falls_back_and_is_recorded` (asserts `fallback_used`, the record, and `actionable is False`), `tests/decision/integration/test_laya_adapter.py::test_an_unreachable_service_leaves_generation_untouched` | A |
| 10 | LAYA disabled by default | `test_laya_adapter.py::test_disabled_mode_is_reachable_and_says_so` (no env vars → `mode == "disabled"`, `provider.state == "disabled"`) | A |
| 11 | Six graph layouts | browser `test_style_switch_preserves_the_same_nodes` (asserts **six** style buttons, and that every style draws the *same* node set) | B |
| 12 | Chat/Explore card content | browser `test_every_card_shows_its_own_recorded_text` (Phase 1.6.1's F1) | B |
| 13 | Fork after reload | browser `test_a_fork_works_after_a_reload` (F4) | B |
| 14 | Continuation/fork relation | browser `test_a_continuation_is_recorded_as_a_continuation` (F6), `test_continuation_contract.py::test_a_plain_fork_keeps_its_pre_1_2_meaning` | A, B |
| 15 | Compare rendering | browser `test_compare_shows_both_recorded_outputs` (F7), `test_end_to_end.py::test_compare_reports_the_real_divergence_point` | A, B |
| 16 | Steering disclosure | browser `test_compiler_plan_is_disclosed_before_and_after_execution`, `test_no_unvalidated_sliders_are_offered` (F11) | B |
| 17 | Keyboard navigation | browser `test_digits_switch_workspace_from_every_mode_and_shift_selects_a_style` (F12), `test_every_mode_is_reachable_and_operable_by_keyboard`, `test_graph_markers_take_keyboard_focus_with_a_visible_ring` | B |

---

## 10. Every job was run locally, and every gate was made to fail on purpose

`tools/ci_local.sh` (all eight gates, one command):

```
interpreter: ../.venv-laya/bin/python (Python 3.13.18)
ruff: ruff 0.17.6 | mypy: 2.4.1
PASS  A  pytest (CPU)             675 passed, 1 skipped
PASS  B  pytest (browser)         40 passed (101 s)
PASS  C  tsc --noEmit             clean
PASS  D  build:single             237.91 kB JS / 32.35 kB CSS
PASS  E  verify_implementation.py 35/35 PASS
PASS  F  ruff                     All checks passed! + baseline 147/147 OK
PASS  G  mypy                     baseline 42, now 42
PASS  H  coverage floor           91.3 % executed / 78.8 % total
```

Workflow syntax validated by parsing `.github/workflows/ci.yml` with a YAML loader (8 jobs, 46
steps, all `timeout-minutes` set).

**Deliberate-failure drill.** Each defect was planted, the gate was observed to fail, and the tree
was restored and re-verified clean. No broken state was left behind, let alone committed.

| Gate | Planted defect | Observed |
|---|---|---|
| F (ruff) | `import json` at the bottom of `core/errors.py` | `E402` + `F401`, `Found 2 errors`, exit 1 |
| G (mypy) | `def _drill(a: int) -> str: return a` in `core/errors.py` | `REGRESSION: 1 new finding  +1 core/errors.py return-value`, exit 1 |
| A (pytest) | `assert 1 + 1 == 3` added to a unit test | `1 failed, 674 passed`, exit 1 |
| H (coverage) | simulated a 300-statement, 0 %-covered module in `coverage.json` | 85.0 % executed / 74.1 % total → both floors fail, exit 1 |
| Skip report | a JUnit report with one unexplained skip (`"flaky, will fix later"`) | listed as `UNEXPLAINED`, exit 1 |
| A/B skip classification | ran the suite on an interpreter without `laya` | 5 LAYA tests reported as environment-blocked, gate passes |

Two gate bugs were found *by* this drill and fixed rather than papered over: job D asserted on
`dist/index.html`, which the single-file build never emits (the real contract is `dist/noema.js` +
`dist/noema.css`), and `tools/ci_local.sh` silently fell back to a system interpreter without the
pinned dependencies — which is why it now announces the interpreter and ruff/mypy versions it is
about to use.

---

## 11. The exception register

Every non-zero number in this pipeline, with its reason. This table is the answer to "are you
hiding anything?".

| Exception | Count | Reason | Guard |
|---|---|---|---|
| ruff findings in `experiments/` | 147 | Offline research harness; not imported by the product, not packaged, frozen evidence (one script is regenerated by a drift test). Restyling it is a no-op change with a non-zero chance of altering a derivation. | `tools/quality_baseline.py` — fails on any new `(file, rule)` |
| mypy errors | 42 | Real type errors over `Any`-shaped boundaries; fixing each is a behaviour change (see §5). None silenced. | same tool; the report is printed in the job summary every run |
| `adapters/hf_hooks.py` coverage | 0 % of 645 | Needs torch + weights; CI installs neither and the module is excluded from the *executed* floor. | printed by name on every run; counted in the 78 % aggregate |
| `tests/real/*` | excluded | Cannot run without weights (`requires-python` alone is not enough) | excluded by path, not by marker |
| `# noqa: BLE001` | 48 | Deliberate blind catches at the fallback and adapter boundaries (a provider that fails must not stop a generation) | now **live** because `BLE` is selected |
| `# noqa: E402` | 69 | Tests that put `experiments/` on `sys.path` before importing the harness | only in `tests/`, each on the import line |
| `UP042` ignored | repo-wide | `StrEnum` would change the wire format (`"fork"` vs `"RelationType.FORK"`) | written in `pyproject.toml` |
| `line-length = 120` | repo-wide | See §4.1 | enforced at 120 with zero tolerance |
| `tests/real/test_checkpoint_durability.py = ["B017"]` | 7 | Torch's exception types | per-file, with a comment |

---

## 12. Branch protection: recommended, not claimed

The workflow exists and runs on pull requests and on pushes to `master`. **Branch protection is not
active** — this checkout has no remote configured (`git remote -v` is empty), so there is nothing to
protect yet. When `master` gets a remote, the following should be enabled, in this order:

1. **Require status checks to pass before merging**, listing all eight: `A · pytest (CPU)` (both
   matrix legs), `B · pytest (browser, Chromium)`, `C · tsc --noEmit`, `D · build:single`,
   `E · verify_implementation.py`, `F · ruff`, `G · mypy`, `H · coverage floor`.
2. **Require branches to be up to date before merging** — otherwise a green PR can be stale
   relative to `master` and the "no new findings" ratchet compares against the wrong tree.
3. **Disallow force-pushes and deletions on `master`.** A forced push bypasses the baseline check
   by rewriting the commit the numbers were measured on.
4. **Require one review**, and dismiss stale approvals on push — the lint and type ratchets are
   loud, but a product-contract change (e.g. removing a graph layout) can still be green.
5. **Do not require signed commits or linear history as a precondition for CI.** They are good
   practice, but neither is a quality gate, and mixing them in is how gates get disabled during a
   hurry.
6. **Keep the `master` run non-cancellable.** Already configured in the workflow.

This section is a recommendation with reasons; nothing above is currently enforced by the host.

---

## 13. Phase 1.2 guarantees: re-verified, not assumed

The token, cache, checkpoint and ancestry guarantees are re-verified green after every edit in this
phase, and the phase changed no product behaviour:

* **Fake-model identity unchanged**: `weight_hash fake:37229aa632ec23cc`,
  `tokenizer_hash faketok:a30f4ef42176d28f` — spot-checked after each edit to
  `adapters/fakemodel.py` and again at the end. A changed digest would have invalidated every
  frozen fixture.
* **No fixture, config or committed artefact was edited.** `git status` shows source, tests, docs,
  `pyproject.toml`, `web/package.json` (version pins only) and the new CI files — no fixture, no
  golden file, no screenshot.
* **The three reflowed word lists and the one regex are value-identical** to `565981a` (§4.1),
  checked element by element.
* **All 20 continuation contract tests, 36 checkpoint contract tests, 12 checkpoint lifecycle
  tests, the cache-truth suite, and the property tests pass unchanged**, plus the 40 browser tests
  that exercise fork-after-reload, exact-token provenance and compare.
* **Deterministic v3 is still the active decision provider, LAYA is still disabled by default**,
  and no LAYA process was started: job A runs with `NOEMA_DECISION_MODE=disabled` and the
  disabled-by-default contract test (#10 in §9) still passes.

---

## 14. What this phase did not do

Stated plainly, because the value of a gate is proportional to how honestly its gaps are described:

* **`tests/real` is still not run by CI.** The real-model path has never executed on this host;
  `adapters/hf_hooks.py` remains at 0 % coverage and 23 of the 42 type errors. This is Phase 1.7's
  problem and its first job is unchanged: qualify a host.
* **No mypy error was fixed by changing code shape.** 42 remain, pinned.
* **`experiments/` keeps its 147 findings.** Pinned and monitored, not cleaned.
* **`docs/screenshots/` was not regenerated.** The roadmap listed it under 1.6.2; it needs a
  running stack and a browser session, which is a visual-audit task rather than a gate, and this
  phase deliberately did not touch product presentation. It stays on the roadmap as an unclaimed
  item rather than being quietly dropped.
* **No pre-commit hook was added.** A hook that only fires on a configured machine is a weaker
  promise than a required check; hooks can be added later without weakening anything here.
* **No coverage of the browser suite** (Python coverage does not see the browser process), and no
  visual-regression baseline. Both are honest absences, not oversights.
* **No Phase 1.7 work was started.**

---

## 15. Files

**New**

| Path | What |
|---|---|
| `.github/workflows/ci.yml` | the eight jobs (A–H) |
| `requirements-ci.txt` | pinned test/lint/type dependencies, with the "deliberately absent" list |
| `ci/quality-baseline.json` | the pinned 147 ruff findings and 42 mypy errors |
| `tools/ci_local.sh` | run all eight gates locally, same commands as CI |
| `tools/quality_baseline.py` | `record` / `check` for the two pinned pockets |
| `tools/coverage_floor.py` | both coverage floors + the environment-blocked module named |
| `tools/report_skips.py` | classify every skip; fail on an unexplained one |
| `docs/PHASE_1_6_2_CI_AND_ENGINEERING_QUALITY_GATES.md` | this document |

**Changed**

| Path | Change |
|---|---|
| `pyproject.toml` | `line-length 120` (with reason), `BLE` selected, `UP042` ignored (with reason), `allowed-confusables`, `extend-exclude`, `per-file-ignores`, mypy `files` gains `api` |
| `web/package.json` | dependency ranges → exact versions matching the committed lockfile |
| `.gitignore` | CI artefacts (`coverage.json`, `reports/`, …) |
| ~40 source and test files | the lint remediation in §4.3 — renames, `zip(strict=…)`, `contextlib.suppress`, `itertools.pairwise`, `pathlib` import in the verifier, the 5-line reflow |
| `tests/integration/test_end_to_end.py` | `test_forking_never_mutates_the_parent` (new) |
| `tests/integration/test_checkpoint_lifecycle.py` | the vacuous `pytest.raises(Exception)` replaced with the real claim |
| `tests/unit/test_context_gate.py`, `tests/property/test_compiler_properties.py` | ambiguous bindings and a call-in-default removed |

---

## 16. Exit criteria

| Criterion (from the roadmap) | Status |
|---|---|
| A red commit is impossible to merge | **Workflow complete and validated**; enforcement needs branch protection on a remote (§12), which this checkout does not have. Not claimed as active. |
| Every number in this document is reproducible by one command | `tools/ci_local.sh` — one command, eight gates, measured above |
| Lint baseline decided and enforced | shipped + tests **0**, `experiments/` 147 pinned |
| Type baseline decided and enforced | **42** pinned, 0 silenced |
| Coverage floor that does not hide critical code | 90 % executed, 78 % total, `hf_hooks.py` named in every run |
| No new product features, no Phase 1.7 work | yes — the only test added guards an existing contract |
