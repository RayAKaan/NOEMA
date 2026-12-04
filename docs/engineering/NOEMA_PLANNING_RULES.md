# NOEMA Planning Rules — binding overlay for Super Plan Mode

**Status:** binding for every plan produced through `/super-plan-mode` or `/spm` in this repository.
**Why this file exists:** the upstream skill is a generic planning workflow written for projects with
no history. NOEMA is a finished architecture with 1 400 audited tests, a roadmap in progress, and 17
guarantees that a "clean refactor" can silently destroy. This document is the difference between
those two worlds and it is deliberately short enough to be read on every run.

Where these rules and the upstream skill disagree, **these rules win** — they are stricter, never
looser. Where the upstream skill is silent, these rules still bind.

---

## 1. Repository-first investigation (before any proposal)

Every plan starts by reading the repository, not by reasoning about what a project like this
"usually" needs. The minimum evidence set:

| Read | Why |
|---|---|
| `git status`, `git log --oneline -15`, current branch | Plans written on top of uncommitted work are a common source of false assumptions |
| `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` | The phase order is authoritative |
| `docs/NOEMA_FEATURE_INVENTORY.md` | What is WORKING / PARTIAL / MISSING, by measurement |
| the phase report of the phase you are continuing | Its numbers are the baseline the plan is judged against |
| the actual implementation files and their tests | Not summaries, not docstrings, not this file |
| `.github/workflows/ci.yml` + `tools/ci_local.sh` | What will judge the change |

**Do not propose rebuilding what already exists.** A capability named in the roadmap is not evidence
that it is missing — check the inventory and then the code. Two examples of why this rule exists:
`experiments/real_runtime_harness.py` already drives the real-model path and writes evidence
artefacts; `experiments/laya/verify_host.py` is already a host-qualification tool with a
PASS/CONDITIONAL/FAIL policy and a `--json` record. A plan that proposes writing either from scratch
is a plan that did not read the repository.

## 2. Roadmap preservation

Authoritative documents, in order of precedence:

1. `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` — phase order and exit criteria.
2. `docs/PHASE_1_6_PRODUCT_AND_ARCHITECTURE_AUDIT.md` — what was found wrong and why.
3. `docs/PHASE_1_6_2_CI_AND_ENGINEERING_QUALITY_GATES.md` — the gates every change is judged by.
4. The report of the most recent completed phase.

A plan may **recommend** a change to the roadmap. A plan may not silently replace, reorder or
narrow a phase. Any proposed change to phase order, phase scope or an exit criterion must appear in
its own section of the plan, labelled **Roadmap change — requires approval**, with the reason and
the cost of not doing it.

## 3. The 17 protected invariants

Every plan must state, explicitly, which of these it touches and what it does to protect them.
"None" is a valid answer and must be said out loud rather than left implicit.

| # | Invariant | Where it is enforced |
|---|---|---|
| 1 | Exact-token continuation (a continuation runs on the parent's exact ids) | `core/continuation.py`, `tests/unit/test_continuation_contract.py` |
| 2 | Server-owned parent token history (the client never re-tokenises a stored prefix) | `core/continuation.py`, browser `test_a_continuation_sends_its_parent_and_not_an_accumulated_prompt` |
| 3 | Branch isolation (a fork never mutates its parent) | `core/engine.py`, `test_end_to_end.py::test_forking_never_mutates_the_parent` |
| 4 | Checkpoint restoration (verified before bytes are touched) | `core/checkpoint/`, `tests/unit/test_checkpoint_contract.py` |
| 5 | Cache correctness (reuse is behaviour-preserving or refused) | `core/compiler/`, `tests/property/test_compiler_properties.py`, `tests/integration/test_cache_truth.py` |
| 6 | Reality ancestry | `core/reality/graph.py`, `tests/integration/test_token_continuation.py` |
| 7 | Runtime transparency (the UI reports what the runtime actually did) | `core/runtime/transparency.py`, `tests/integration/test_runtime_transparency.py` |
| 8 | Replayability (every Reality can be replayed and classified honestly) | `core/reality/`, `tests/unit/test_replayability_notes.py` |
| 9 | Deterministic decision fallback (a provider that fails cannot stop a generation) | `core/decision/orchestrator.py` |
| 10 | LAYA disabled by default | `api/app.py`, `tests/decision/integration/test_laya_adapter.py` |
| 11 | Six graph layouts over one Reality graph | `web/src/graph/`, browser `test_style_switch_preserves_the_same_nodes` |
| 12 | Correct Chat and Explore card content | `web/src/components/RealityCard.tsx`, browser `test_every_card_shows_its_own_recorded_text` |
| 13 | Forking after reload (no client-side prompt reconstruction) | browser `test_a_fork_works_after_a_reload` |
| 14 | Correct continuation and fork relationships on the wire | browser `test_a_continuation_is_recorded_as_a_continuation` |
| 15 | Accurate Compare rendering | browser `test_compare_shows_both_recorded_outputs` |
| 16 | Transparent steering behaviour (α, range, direction, disclosure) | browser `test_compiler_plan_is_disclosed_before_and_after_execution` |
| 17 | Keyboard accessibility | browser `test_digits_switch_workspace_from_every_mode_and_shift_selects_a_style` |

Never weaken one of these to make an implementation simpler. If a plan cannot achieve its goal
without touching one, that is a plan-level decision for the user, not an implementation detail.

## 4. Approval boundaries

Ordinary implementation work inside an approved plan needs no further approval. The following
require an explicit, in-conversation **"yes" for that specific operation**, even after a plan has
been accepted — a plan's acceptance is approval of the *plan*, never of these:

1. Downloading model weights (any `huggingface-cli download`, any cache population).
2. Installing major dependencies (torch, transformers, CUDA wheels, anything that changes an
   interpreter's environment).
3. Changing global machine configuration (drivers, page file, PATH, system Python, registry).
4. Using cloud or paid services, rented GPUs, or any external inference API.
5. Destructive operations (deleting data, `git reset --hard`, dropping a store, rewriting history).
6. Modifying or deleting user data.
7. Changing a protected architecture or one of the 17 invariants.
8. Replacing the active model or the active decision provider (deterministic v3 stays active; LAYA
   stays disabled).
9. Publishing, deploying, tagging or pushing anywhere.

A plan that would cross one of these lines must say so *in its own section*, not in a footnote, and
must describe what happens if approval is refused.

## 5. The twelve-section output standard

Every substantial NOEMA plan contains these sections, in this order. This is upstream's template
extended with the sections NOEMA needs; a section may be marked `N/A` only with a one-line reason.

1. **Objective** — what is achieved, and why it matters to NOEMA.
2. **Current-state investigation** — what already exists, citing files, functions, tests, documents.
3. **Gap analysis** — what is missing, incomplete, wrong, or insufficiently verified.
4. **Proposed solution** — the recommendation, plus one rejected alternative with its trade-off.
5. **Architecture impact** — components, APIs, data models, state transitions, dependencies, and a
   table of the 17 invariants with "untouched / touched-and-protected".
6. **Task breakdown** — small, ordered, independently verifiable tasks. Each task states: objective,
   files likely to change, dependencies, implementation requirements, acceptance criteria, tests,
   risks.
7. **Testing strategy** — unit, integration, browser, real-model and regression, naming the CI gate
   (A–H) that will judge each layer.
8. **Risk register** — technical, regression, performance, resource, and unresolved assumptions,
   each with a likelihood and a mitigation.
9. **Approval gates** — every operation from §4 that the plan would cross, and what is refused
   without it.
10. **Completion criteria** — measurable evidence, by name: which command, which number, which
    artefact.
11. **Rollback strategy** — how to revert or isolate a failed implementation without damaging
    unrelated work.
12. **Estimated complexity** — relative (S/M/L/XL) with dependency ordering. **Never fabricate
    timescales**; "three days" is a guess dressed as a measurement.

## 6. Planning and implementation are separate modes

**Default is planning.** Investigate, read, analyse, write the plan, list unresolved decisions, stop
at the gate. Write no product files.

**Implementation happens only after acceptance**, and only within the approved scope. Bounded tasks,
checks after each, and a stop — not a workaround — if a task reveals a material architectural
conflict.

Scope expansion needs its own approval. A new issue found mid-implementation is recorded and raised;
it does not get absorbed silently because "it was on the way".

Small adjustments necessary to *complete an approved task* (a rename, a missing import, a test
fixture) are allowed and must be listed in the implementation summary as deviations.

## 7. NOEMA's definition of done

A task is done when the evidence exists, not when the code compiles:

- the relevant tests pass, and `tools/ci_local.sh` passes all eight gates for anything that touches
  shipped code;
- the invariants in §3 are still enforced (their tests were not edited to fit the change);
- the change is inside the approved scope, and any deviation is listed;
- measurements are reported as measured, with the command that produced them; nothing is quoted
  from an earlier phase as if it were new;
- the commit is on the phase branch, `master` is untouched, and no unrelated working-tree change was
  discarded.
