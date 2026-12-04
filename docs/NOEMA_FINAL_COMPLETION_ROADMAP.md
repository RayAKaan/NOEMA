# NOEMA Final Completion Roadmap

**Revision of:** the previously proposed Phase 1.6→1.18 sequence.
**Basis:** `docs/PHASE_1_6_PRODUCT_AND_ARCHITECTURE_AUDIT.md` §11–§13 and
`docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md`.
**Standing constraints:** no cloud/paid compute for LAYA, no weight download without approval,
never claim model results without running the model, frozen comparators untouched, no suggestion
mode / automatic routing / ONNX / quantisation, NOEMA's visual identity and the six graph styles
preserved.

---

## 0. The rule that governs the ordering

> A phase may not begin until the previous phase's exit criteria are *observable from outside*
> the code — a workflow that completes, a document that exists, a test that runs in CI.

The original sequence was ordered by *ambition* (audit → product loop → graph → model →
evaluation → packaging). It should be ordered by *risk retirement*: the two risks that can
invalidate everything downstream are (a) the real-model path has never executed here and (b) the
steering metaphor has no meaning yet. Both are cheap to retire early and expensive to discover
late.

---

## Phase 1.6.1 — Product loop sweep — **DONE** (same branch, after `e0c15b9`)

*The audit found seven user-visible defects that cost almost nothing to fix and change the
first-run experience more than any feature phase.*

| Item | Closes | Where | Result |
|---|---|---|---|
| Fetch the document for **every** Reality in a conversation (bounded concurrency, cache by id) | F1 / U1 | `store.tsx`, `RealityCard.tsx` | done — 1/6 → 6/6 cards showing text, 0 duplicate requests |
| Make a fork possible for a Reality from an earlier session | F4 / U2 | `ChatView.tsx`, `store.tsx` | done — **by deleting** the browser-side prompt reconstruction; the server resolves the stored prefix |
| Record `relation: "continuation"` for continuations | F6 | `ChatView.tsx` | done — relation derived from the operation |
| State plainly that α scales an arbitrary direction | F2 / U4 | `ControlSurface.tsx` | done — `perturbation α`, `arbitrary direction` chip, permanent disclosure |
| Make the α dial operable and align slider and dial ranges | U6 / F11 | `ControlSurface.tsx`, `app.css`, `layout.ts` | done — real `role=slider`, one envelope/step/value; graph α encoding re-derived |
| Fix the replay note to name the actual reason | U8 / F10 | `core/reality/model.py`, `api/app.py` | done — state, then fault, then decoding; `replay_note` + `replay_basis` |
| Show both generated texts side by side in Compare | F7 / U5 | `CompareView.tsx` | done — per-side status/error, stacked below 900 px |
| Let `1–4` switch modes from Graph (`Shift+1–6` for styles) | F12 / U7 | `Shell.tsx`, `GraphView.tsx` | done — modifier-separated, typing-safe |

**Exit criteria met:** every card shows its text; a fork after reload works; Compare shows two
outputs; the browser suite grew from 33 to 40 passing tests, the CPU suite from 659 to 674, and
`verify_implementation.py` went from 33/35 to 35/35 after two stale expectations were repaired
(both documented). Report: `docs/PHASE_1_6_1_PRIORITY_PRODUCT_DEFECT_SWEEP.md`.

**Deliberately left for later:** the Compare field table still prints `—` for the two side values
(Phase 1.7's inspector work); every Reality is prefetched rather than windowed (Phase 1.11);
α still has no semantics (Phase 1.8).

---

## Phase 1.6.2 — Quality gates and CI — **DONE** (same branch, after `565981a`)

Report: `docs/PHASE_1_6_2_CI_AND_ENGINEERING_QUALITY_GATES.md`.

| Item | Planned | Delivered |
|---|---|---|
| CI workflow | pytest, tsc, build, playwright, ruff, mypy | `.github/workflows/ci.yml`: eight jobs (A–H) on PRs and pushes to `master`, pinned deps, skip classification, offline model env, read-only permissions |
| Lint baseline | pin versions, justify every finding | shipped + tests **165 → 0**; `experiments/` keeps **147**, pinned and ratcheted; `line-length` declared honestly at 120; `BLE` enabled so 48 blind-catch suppressions are live; `UP042` ignored because `StrEnum` changes the wire format |
| Type baseline | same | **47 → 42**, pinned, none silenced; 5 fixed (3 dead `type: ignore`s, 2 untyped hook factories) |
| `verify_implementation.py` | repair or retire | repaired (missing `pathlib` import was a real `NameError`), now CI job E, **35/35** |
| Coverage floor | 78 % on core+api+store | **two** floors: 90 % executed, 78 % total, with `adapters/hf_hooks.py` named as environment-blocked on every run |
| Regenerate `docs/screenshots/` | stale set | **NOT DONE** — carried forward, see below |
| Reproducible by one command | exit criterion | `tools/ci_local.sh` runs all eight gates locally; every number in the report was produced by it |

**Exit criteria:** the workflow is complete and every gate was drilled with a deliberate failure,
but "a red commit is impossible to merge" needs branch protection on a remote, and this checkout
has none. The recommendations (and the reasons for each) are written down in §12 of the report;
none of it is claimed as active.

**Carried forward:** regenerate `docs/screenshots/` — it needs a running stack and a browser
session, which is a visual-audit task, not a gate. Registered here so it is not silently dropped.

---

## Phase 1.6.3 — Super Plan Mode adoption — **DONE** (same branch, after `05dca04`)

Report: `docs/engineering/SUPER_PLAN_MODE_ADOPTION_REPORT.md`; manual:
`docs/engineering/SUPER_PLAN_MODE_WORKFLOW.md`; rules: `docs/engineering/NOEMA_PLANNING_RULES.md`.

| Item | Detail |
|---|---|
| Upstream | `github.com/temikeezy/super-plan-mode` @ `51229ea`, MIT, 9 files of Markdown/JSON, no executables and no install path |
| Integration | vendored byte-identical at `.opencode/skills/super-plan-mode/`; two adapter commands (`.opencode/commands/{super-plan-mode,spm}.md`); `.super-plan-mode.json` pointing plans at `docs/planning/plans/` |
| Compatibility verdict | **B — compatible with a small adapter.** OpenCode 1.19.6 discovers both the skill and the commands natively (`opencode debug skill` / `debug config`); the Claude-plugin packaging is what needs replacing, not the skill |
| NOEMA overlay | repository-first investigation, roadmap preservation, the 17 invariants mapped to their enforcing tests, nine approval boundaries, twelve-section plan standard, planning/implementation separation |
| Validation | a read-only planning run produced `docs/planning/plans/super-plan-mode-1794994200.md` for Phase 1.7 (12 tasks, three stages), which the evaluation pass then revised once (Windows portability of the persistence layer) |
| Regression | `tools/ci_local.sh`: all eight gates pass; 9 files added, 0 modified, no product code touched |

**Effect on this roadmap:** none of the phases below change order or scope. From here on, a
substantial phase begins with `/spm --dry-run <phase>`, and the plan file is part of the phase's
evidence. **No Phase 1.7 work was started.**

---

## Phase 1.7 — Real-model execution on a qualified host (blocking, external dependency) — **STAGE A DONE**

Report: `docs/PHASE_1_7_REAL_MODEL_EXECUTION.md`. Stage A (no hardware required) is complete: the
qualification tool (`experiments/real_model/verify_windows_host.py`, 27 tests), the Windows runbook,
the execution runbook, and a read-only persistence portability audit (F1–F4, Windows `os.replace` /
`os.fsync` / `/tmp` default). `tools/ci_local.sh`: eight gates green.

**Stages B and C are blocked**, in this order: the host has never been measured (that run belongs to
the machine this workspace cannot reach), then approval gate G-1 (≈ 548 MB of GPT-2 weights, MIT),
then G-2 (a torch build). No real-model execution has happened; `adapters/hf_hooks.py` is still 0 %
covered. The phase is **not** complete.


Unchanged in intent from Phase 1.5, with the exit criteria tightened.

| Item | Detail |
|---|---|
| Host | ≥ 4 GB RAM available (1.96 GB resident per alias), or an explicitly approved alternative |
| Deliverable | `tests/real` executes: **60 tests, 0 skipped**, including the 19 intervention tests and the 9 checkpoint-lifecycle tests |
| Evidence | a saved run of the app on GPT-2 with one measured steering direction, screenshots included |
| Anti-goal | no quality claims, no "improvement" language, no tuning before the first measurement |

**Exit criteria:** `adapters/hf_hooks.py` coverage > 0 % *and* the product's own workflow matrix
can mark W1/W2/W5 as verified on real weights rather than on the stub.

---

## Phase 1.8 — One validated steering direction (research, 1–2 weeks)

The question the product exists to answer and has never answered.

| Item | Detail |
|---|---|
| Method | contrastive extraction on a small prompt set (`experiments/lab/hooks.py` already prototype), then a **dose–response measurement**: α ∈ {−2, −1, 0, 1, 2} × 3 prompts × 3 seeds |
| Artefact | a versioned vector file + a manifest recording how it was derived and what it was measured on |
| Claim permitted after | "this direction moves the output along this axis on these prompts, by this much, with this failure rate" — and nothing wider |
| Claim forbidden | "steering works", "more philosophical", any quality adjective |

**Exit criteria:** either a measured direction with an honest, bounded claim — or a decision,
recorded in an ADR, that NOEMA ships the control as explicitly exploratory. Both outcomes are
acceptable; silence is not.

---

## Phase 1.9 — Streaming, cancellation and progress

| Item | Detail |
|---|---|
| Backend | SSE on `POST /api/branch` (or an event channel), per-token or per-chunk events, a cancel route |
| Frontend | incremental render, stop button, elapsed/ttft display, cache-mode chip resolving live |
| Invariants | the Reality is written once, at the end; a cancelled run ends in `paused` with a named fault; the plan digest is still confirmed before the first token |

**Exit criteria:** W3 and W5 of the matrix can be re-read as "the user sees tokens arrive and can
stop"; the streaming path is covered by browser tests.

---

## Phase 1.10 — Fan-out: generate real alternatives

| Item | Detail |
|---|---|
| Capability | from one Reality, generate N children in one request (distinct α / temperature / seeds), each a first-class Reality |
| Backend | `relation: "fanout"` stops being a type with no producer; batch isolation is already advertised by both adapters (`batch_isolated: true`) |
| Frontend | an "explore directions" action in Explore that produces a real sibling set |
| Cost discipline | explicit token budget shown before the run |

**Exit criteria:** W4 becomes WORKING: the Explore pane can be populated by the product, not only
by the user forking manually.

---

## Phase 1.11 — Graph depth

| Item | Detail |
|---|---|
| Search + filter (by relation, state, α, text) | |
| Collapse/expand of subtrees, with a visible count | |
| Caption collision resolution (Orbital first) | |
| Cursor-relative zoom; wheel only zooms with a modifier | |
| Measured performance at 200 / 500 / 2 000 nodes, with a documented budget | |
| Optional: mini-map, export SVG/PNG | |

**Exit criteria:** the six idioms survive a 200-node graph with captions legible and no
collision; a measurement exists rather than a hope.

---

## Phase 1.12 — Session, conversation and persistence

| Item | Detail |
|---|---|
| Conversation list with titles, counts, last-used | |
| Default store outside `/tmp`, with a documented location and a migration on first run | |
| Delete / rename / export a conversation (JSON) | |
| Recovery experience: failed runs offer retry/resume; a corrupt checkpoint offers a clean recompute | |

**Exit criteria:** W10 moves from PARTIALLY WORKING to WORKING, verified by restarting the server
and the browser.

---

## Phase 1.13 — Decision intelligence gets a user

| Item | Detail |
|---|---|
| One consumer | e.g. a parsed-operations preview on the composer, or shadow decisions displayed in the runtime panel |
| Shadow only | no routing, no suggestion mode, no automation — the constraint stands |
| Naming | rename one of the two "decisions" so the docs stop conflating the compiler plan with the intent classifier |

**Exit criteria:** a user can see what the classifier *would* have decided, labelled as a shadow
decision, and nothing in the product behaves differently because of it.

---

## Phase 1.14 — LAYA evaluation (on a qualified host, unchanged constraints)

Requires Phase 1.7's host plus explicit approval for the 846 MB download. Preflight, manifests and
measurement scripts already exist and were verified today (`READY: 21 checks, 0 failed`).

**Exit criteria:** three candidates + hybrid measured on the frozen independent split, results
written through the existing result schema, compared against v3's 0.8256 *and* v2's 0.7209, with
the same read-once discipline applied to any split not yet consumed.

---

## Phase 1.15 — Deployment and packaging

| Item | Detail |
|---|---|
| Single-command local run (`noema serve` or a compose file) that starts API + static server | |
| Documented store location, backup and restore | |
| Auth **if and only if** it leaves the loopback interface | |
| Health/readiness endpoints, structured logs, request ids | |

**Exit criteria:** a fresh machine with the repo and one command serves the product; a second
machine can read a copied store.

---

## Phase 1.16 — Product polish to the §17 standard

Close the remaining §17 table rows: scientific/philosophical directions (only if Phase 1.8 yields
a direction), combining configurations, mid-flight adjustment on the streaming path, export.

---

## Phase 1.17 — Hardening and adversarial review

| Item | Detail |
|---|---|
| Fuzz the intervention schema and the store | |
| Property tests over cache geometry (some exist — extend to divergent prefixes) | |
| Load test the API (concurrency, memory, checkpoint store growth, GC of expired blobs) | |
| Threat model: no auth + CORS `*` + a store that writes checkpoints to disk | |

---

## Phase 1.18 — Release

Versioned, documented, reproducible, with the audit trail of every claim it makes.

---

## Sequencing summary

```
1.6.1  product sweep  DONE  ─┬─► 1.6.2 CI   (now the next phase)
                            │
1.7  real model (host)      ─┴─► 1.8  one measured direction ──► 1.9 streaming ──► 1.10 fan-out
                                                                        │
                                    1.11 graph depth ◄──────────────────┘
                                    1.12 session/persistence
                                    1.13 decision gets a user
                                    1.14 LAYA evaluation (host + approval)
                                    1.15 packaging ──► 1.16 polish ──► 1.17 hardening ──► 1.18 release
```

**Critical path:** host → real model → one measured direction. Everything that makes NOEMA a
*product about inference control* rather than a well-engineered simulator hangs off those three.

**Cheapest large win:** 1.6.1 — done. Seven defects, and the first-run experience stopped being a
column of placeholders: every card now shows its own text, a returning user can fork, Compare shows
both outputs, and the replay verdict explains itself truthfully.

**Most tempting wrong move:** building more graph idioms, more provenance fields, or more
decision-subsystem surface before 1.7 and 1.8. The foundation is already over-built relative to
the loop it supports; the audit's own numbers say so (44 working features, 21 missing, and the
missing ones are all in the loop).
