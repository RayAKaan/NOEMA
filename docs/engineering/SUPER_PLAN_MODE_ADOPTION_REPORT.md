# Phase 1.6.3 — Super Plan Mode adoption report

**Branch:** `phase-0.85-real-model`
**Base commit:** `05dca04` — *ci(quality): Phase 1.6.2 automated CI quality gates and lint/type baseline*
**Scope:** evaluate, verify and adopt Super Plan Mode as NOEMA's planning workflow; validate it with a
read-only planning run against Phase 1.7. **No Phase 1.7 implementation, no weight download, no
dependency install, no product code change.**

Verdict: **adopted, project-local, natively discovered by OpenCode 1.19.6** — with the skill vendored
byte-identical and a two-file adapter that carries NOEMA's rules. The planning validation produced a
12-task Phase 1.7 plan that survived an evaluation pass and was revised once as a result.

---

## 1. Upstream repository and evaluated commit

| | |
|---|---|
| Repository | `https://github.com/temikeezy/super-plan-mode` |
| **Commit evaluated** | **`51229ea9e99c1aadfeac862086b44ec4a608b8d4`** — *fix: remove version-pinned compat refs and complete plugin.json metadata*, committed 2026-04-13 |
| Version declared | `1.0.0` (`.claude-plugin/plugin.json`, `SKILL.md` metadata) |
| Contents | 9 files, 883 lines of Markdown/JSON. No binaries, no build step, no test suite |
| Vendored here | `skills/super-plan-mode/{SKILL.md,references/agent-compat.md,references/plan-template.md}` |

Digests of the three vendored files, so a future upgrade can prove what changed:

```
64268ff9a44c89ec476b2ca026d97a1410aa7387a89f3b3108ba12b5886b3d3c  SKILL.md
7fc9de53c8d1b6b64e56dc046db1d325cd22d9493508b45f68e200c28cd37ee2  references/agent-compat.md
474b07a7a84ea816edc1a41a916ffa3ee80c9ea73175e5e6311a70400ad20739  references/plan-template.md
```

All three are byte-identical to the upstream checkout (`cmp` verified).

## 2. Licence and security assessment

**Licence: MIT** (`LICENSE`, "Copyright (c) 2026 temikeezy"). Compatible with this repository; the
skill's own frontmatter also declares `license: MIT`. Attribution is preserved by keeping the files
verbatim and naming the commit here.

Security review of every file, before anything was copied:

| Question | Finding |
|---|---|
| Installation scripts | **None.** There is no `install.sh`, no `package.json`, no Makefile, no `postinstall` |
| Executable dependencies | **None.** The repository is Markdown and one JSON plugin manifest |
| Network access | **None.** The only URLs are the project homepage and `agentskills.io` in prose. No `curl`, `wget`, or fetch instruction |
| Shell blocks | **None.** OpenCode commands support `!\`cmd\`` interpolation; upstream uses it zero times (grep verified), so no command template can execute a shell |
| Filesystem access | Only what the agent itself does: write a plan file under `planSaveDir`, and read files it investigates |
| Automatic modification | None. The workflow's core instruction is a prohibition on writes before approval (a *behavioural* gate — see §3) |
| Code executed without approval | None found. The one thing it asks an agent to run is `git status` / `git log` during pre-flight, which are reads |

Two properties worth recording because they are unusual for a "skill" repository: nothing to run, and
nothing to install. The risk surface is the *prompt*, not the payload — which means the real risk is
that a plan is persuasive enough to be accepted without being good. That is what NOEMA's overlay and
the evaluation in §8 are for.

## 3. OpenCode compatibility findings

OpenCode **1.19.6** was installed in this workspace (`npm install opencode-ai`, local, not global) and
used to verify discovery — not the README's claims.

| Question | Answer | Evidence |
|---|---|---|
| Does OpenCode support the skill's format? | **Yes, natively.** It scans `**/SKILL.md` under `.opencode/skills` (and `.claude/skills`, `.agents/skills`), frontmatter `name`/`description`/`license`/`metadata` | `opencode debug skill` lists `super-plan-mode` with `"location": "/home/user/noema/.opencode/skills/super-plan-mode/SKILL.md"` and the upstream description unchanged |
| Does the invocation mechanism work? | **Yes.** `.opencode/commands/*.md` are discovered, `$ARGUMENTS` is preserved in the template | `opencode debug config` → `commands discovered: ['spm', 'super-plan-mode']`, each with its `description` and the full template |
| Is the planning/approval workflow preserved? | **Yes**, and it is *behavioural*: the gate is prompt text. OpenCode's `permission.edit` is the mechanical layer, documented in the workflow doc §3 | upstream `agent-compat.md` says the same ("not a system lock") |
| Do references resolve? | **Yes.** OpenCode gives the skill's base directory and a sample of supporting files; the paths in `SKILL.md` (`references/plan-template.md`) are relative to it | docs: "Paths written inside the skill are relative to the directory containing `SKILL.md`" |
| Can it operate on NOEMA without touching unrelated files? | **Yes** — a planning run writes exactly one file, into `docs/planning/plans/` | verified: this phase's only writes are the plan and its documentation |
| Is project-local configuration supported? | **Yes.** Project commands and skills are read from the repository; `.super-plan-mode.json` is read by the skill itself from the project root | `.super-plan-mode.json` committed |
| Reusable across sessions? | **Yes.** Everything durable is a file; `--resume <path>` reloads a plan | §8 of the workflow doc |

### Compatibility decision: **B — compatible with a small adapter**

Upstream ships a Claude Code plugin layout (`commands/`, `skills/`, `.claude-plugin/plugin.json`,
`.claude/plans` as the default save path) and names OpenClaw and Claude Code as native, with Cursor,
Windsurf, Codex CLI and Aider as "also works". **OpenCode is not mentioned anywhere upstream.**

What that means in practice:

* the **skill body is natively compatible** — it needed no editing, because OpenCode implements the
  same SKILL.md convention. Outcome A for the skill;
* the **plugin packaging is not** — OpenCode reads neither `.claude-plugin/` nor a root `commands/`,
  so placement is the adapter;
* the **defaults are Claude-specific** — `.claude/plans` as a save directory, `TodoWrite` and
  `Explore` subagent names, `.claude`-centric note-taking — so the two command files restate the
  invocation, point the save path at `docs/planning/plans`, and add the NOEMA rules.

The upstream methodology (clarify → read-only explore → plan → halt → implement) is untouched.

## 4. Installation method

**Repository-local, version-controlled, no global state.** Nothing was installed into
`~/.config/opencode`, and no package manager was used.

```bash
# what this phase did, reproducible in one step
git clone https://github.com/temikeezy/super-plan-mode /tmp/spm
git -C /tmp/spm checkout 51229ea9e99c1aadfeac862086b44ec4a608b8d4
mkdir -p .opencode/skills
cp -r /tmp/spm/skills/super-plan-mode .opencode/skills/
cmp .opencode/skills/super-plan-mode/SKILL.md /tmp/spm/skills/super-plan-mode/SKILL.md   # identical
```

Then the two adapter commands (`.opencode/commands/super-plan-mode.md`, `.opencode/commands/spm.md`),
the config (`.super-plan-mode.json`), and the overlay (`docs/engineering/NOEMA_PLANNING_RULES.md`).

**A note on what was *not* invented.** The published docs page for skills shows
`"skills": [ ... ]` as an array in `opencode.json`; the `customize-opencode` skill shipped inside
OpenCode 1.19.6 documents `"skills": { "paths": [...], "urls": [...] }`. Those disagree, so **no
`skills` key was added at all** — the default `.opencode/skills` location works, and guessing a
config shape that OpenCode validates strictly is how a repo ends up with a config that refuses to
start. The discrepancy is recorded here rather than resolved by experiment.

## 5. Files added or modified

**Added (9 files, 1 277 lines, no product code):**

| Path | Role |
|---|---|
| `.opencode/skills/super-plan-mode/SKILL.md` | upstream, verbatim |
| `.opencode/skills/super-plan-mode/references/plan-template.md` | upstream, verbatim |
| `.opencode/skills/super-plan-mode/references/agent-compat.md` | upstream, verbatim |
| `.opencode/commands/super-plan-mode.md` | NOEMA adapter command |
| `.opencode/commands/spm.md` | alias |
| `.super-plan-mode.json` | `planSaveDir: docs/planning/plans`, checkpoints on, pre-flight on |
| `docs/engineering/NOEMA_PLANNING_RULES.md` | binding overlay (investigation, roadmap, 17 invariants, approval gates, 12-section standard) |
| `docs/engineering/SUPER_PLAN_MODE_WORKFLOW.md` | operating manual |
| `docs/planning/plans/super-plan-mode-1794994200.md` | the planning-only Phase 1.7 output |

**Modified:** none. `git diff --name-only` over this phase shows nothing outside `.opencode/`,
`docs/` and `.super-plan-mode.json` — no Python, no TypeScript, no config, no fixture, no test.

## 6. How the skill is invoked

| Invocation | Effect |
|---|---|
| `/spm <task>` · `/super-plan-mode <task>` | investigate → plan → gate → (on approval) build |
| `/spm --dry-run <task>` | plan saved, no gate |
| `/spm --list` | list saved plans |
| `/spm --resume <file>` | reload a plan, jump to its gate |
| `@super-plan-mode` | load the skill explicitly, no command wrapper |
| "use super plan mode on …" | the skill's own description triggers it |
| "plan this" / "think it through" | **deliberately not** — that is OpenCode's built-in plan mode |

## 7. NOEMA-specific rules integrated

`docs/engineering/NOEMA_PLANNING_RULES.md`, applied by both commands and referenced from the
workflow doc. Seven rules, each written because a generic planner would get it wrong here:

1. **Repository-first investigation** — a mandatory evidence set (git state, roadmap, inventory,
   previous phase report, implementation, tests, CI gates) before any proposal.
2. **Roadmap preservation** — `NOEMA_FINAL_COMPLETION_ROADMAP.md` stays authoritative; a plan may
   recommend a change but cannot reorder a phase, and any such recommendation is a labelled section.
3. **The 17 protected invariants**, each mapped to the file and test that enforce it, with an
   instruction to say "untouched" out loud rather than leave it implicit.
4. **Approval boundaries** — nine consequential operations that need their own explicit yes even
   after a plan is accepted (weights, dependencies, machine config, paid services, destructive ops,
   user data, protected architecture, active model/provider, publishing).
5. **The twelve-section output standard** — upstream's template extended with invariant impact,
   approval gates and rollback.
6. **Planning and implementation as separate modes**, with scope expansion requiring approval.
7. **NOEMA's definition of done** — evidence by measurement through `tools/ci_local.sh`, invariants'
   tests not edited to fit, deviations listed.

This is what turns a generic "here is a plan" into something that cannot quietly propose rebuilding
`experiments/real_runtime_harness.py`.

## 8. Planning-only Phase 1.7 validation

**Read-only.** The run inspected the repository and wrote one file. No weight was downloaded, no
dependency installed, no inference run, no product file modified, no Phase 1.7 work begun.

Output: `docs/planning/plans/super-plan-mode-1794994200.md` — 12 tasks in three stages, with the
five-way distinction the brief asked for:

| Class | Tasks |
|---|---|
| Possible without model weights (and possible *here*) | A1 probe layer, A2 policy/report, A3 unit tests, A4 qualification runbook, A5 execution runbook, A6 portability audit |
| Requires the user's Windows machine | B1 run the qualification, B2 write the results section |
| Requires additional dependencies | C3 CUDA-enabled `torch` + `transformers` (gated) |
| Requires explicit weight-download approval | C1 ask, C2 `huggingface-cli download gpt2` (≈ 548 MB, gated) |
| Cannot proceed until qualification succeeds | C4 `pytest tests/real`, C5 harness artefacts, C6 phase report |

What the plan found in the repository that a generic plan would have missed:

* **`HFHooksAdapter.load()` passes `local_files_only=True`** — the adapter *cannot* download. Weight
  acquisition is therefore a separate, gated act, and "no download" is structurally true rather than
  a promise.
* **`tests/real/` self-skips when weights are absent** (`pytest.skip(f"gpt2 not available locally: …")`),
  so a real run is opt-in by presence of weights, not by a flag someone can forget.
* **`experiments/real_runtime_harness.py` already exists** and already drives `core.engine.Engine`
  with a real adapter, writing `manifest.json` + `A`–`F` artefacts. Phase 1.7's evidence run is that
  harness, not a new one.
* **`experiments/laya/verify_host.py` already exists** and defines the house style for host
  qualification (PASS/CONDITIONAL/FAIL, `--json` record, exit code 3 for shortfall). The Windows
  script mirrors its interfaces instead of inventing new ones.
* **Windows portability risks in the persistence layer** (`os.replace` + `WinError 32`, `os.fsync`
  semantics on NTFS, `/tmp/noema-store` as a default path) — none of which any amount of Linux CI
  would surface.

## 9. Evaluation of the generated plan (and the one revision it caused)

Assessed against the brief's ten criteria, with the actual repository as the reference:

| Criterion | Result | Evidence |
|---|---|---|
| Repository awareness | **Pass** | §2 cites files, functions, tests, docs, and two existing tools by name; every gap in §3 traces to something read |
| Architectural accuracy | **Pass** | product code declared read-only; all 17 invariants tabulated; `build_adapter`/`NOEMA_ADAPTER` described as they are |
| Scope control | **Pass** | three stages; risk R5 pre-refuses fixing defects found in Stage C |
| Task granularity | **Pass** | 12 tasks, each with files, acceptance criteria, and a test or command that judges it |
| Dependency ordering | **Pass** | DAG in §6 matching the task numbering |
| Approval handling | **Pass** | §9's five gates (G-1…G-5) with the default behaviour if refused |
| Testing | **Pass** | §7 maps each layer to a CI gate (A–H) and names the two layers no gate covers |
| Risk identification | **Pass** | R1–R12, including the memory bands, the 4 GB VRAM question, and GPU driver reality |
| Reproducibility | **Pass** | exact commands, artefact paths, `--json` record, per-run timestamped directories |
| Completeness vs the brief as supplied | **Pass with one caveat** | the brief's Stages A–C are covered; the brief text in the conversation is **truncated** mid-sentence, and the plan says so and asks |

**Omissions and incorrect assumptions found — and what was done:**

1. **First draft assumed the persistence layer was platform-neutral.** It is not. `core/checkpoint/store.py`
   and `store/reality_store.py` use `tempfile.mkstemp` + `os.fsync` + `os.replace`, and
   `api/app.py` defaults `NOEMA_STORE_DIR` to `/tmp/noema-store`. Added **Task A6** (read-only audit)
   and risks **R11–R12**, plus a completion criterion and an unresolved decision.
2. **First draft underestimated the memory question** by treating "16 GB" as the number to compare
   against. Corrected in R1/R8: the verdict uses *available physical RAM* at qualification time, and
   the Windows page file is recorded as committed capacity, never as substitutable for RAM.
3. **First draft would have introduced a second evidence harness.** Caught by rule §1 of the overlay
   while reading `experiments/`; the plan now reuses `experiments/real_runtime_harness.py` and
   `experiments/laya/verify_host.py`'s interface conventions.

No change was made to Phase 1.7's scope to make the plan look complete; the added task makes the
phase *harder*, not tidier.

## 10. CI and regression results

`tools/ci_local.sh` — all eight gates, run twice: after the integration files, and again after this
document.

```
PASS  A  pytest (CPU)             675 passed, 1 skipped (torch absent — classified, not hidden)
PASS  B  pytest (browser)         40 passed
PASS  C  tsc --noEmit             clean
PASS  D  build:single             237.91 kB JS / 32.35 kB CSS
PASS  E  verify_implementation.py 35/35 PASS
PASS  F  ruff                     All checks passed! (shipped + tests) + 147/147 pinned in experiments/
PASS  G  mypy                     baseline 42, now 42
PASS  H  coverage floor           91.3 % executed / 78.8 % total
```

Regression statements:

* no product code was modified — verified by `git diff --name-only` restricted to `.opencode/`,
  `docs/`, `.super-plan-mode.json`;
* no test, fixture or expected output was changed in this phase;
* no weight was downloaded, no package installed, no global or machine configuration altered (the one
  install performed was `opencode-ai` **into this sandbox's temporary directory**, used to verify
  discovery, and it is not part of the repository or of CI);
* the CI workflow and both pinned baselines are untouched;
* `master` untouched, nothing pushed, nothing force-updated.

## 11. Final Git status

* Branch: `phase-0.85-real-model`
* Phase commit: see `git log -1` on that branch — the commit whose body links this report.
* Working tree at the end of the phase: clean.
* Files: 9 added, 0 modified, 0 deleted.

## 12. Using the workflow from now on

```bash
# 1. Start a substantial phase by planning it, not by coding it
/spm Phase 1.8 — streaming responses

# 2. The plan lands in docs/planning/plans/super-plan-mode-<ts>.md; read it
#    (nothing else has been touched)

# 3. Answer the gate: 1 accept · 2 reject · 3 modify · 4 phase 1 only

# 4. On acceptance, implementation runs task by task; the consequential
#    operations in NOEMA_PLANNING_RULES.md §4 still need their own yes

# 5. Before the phase commits
tools/ci_local.sh

# 6. Quote the plan path in the phase report and the commit body
```

Rules of thumb:

* **Every phase that changes shipped code starts with `/spm --dry-run`.** The plan file is the
  cheapest artefact this project produces.
* **Small fixes do not need it.** A one-line defect fix with a test is noise in this workflow.
* **If a plan proposes touching one of the 17 invariants, stop and read the plan's §5 again** before
  answering the gate.
* **If implementation reveals new work, that is a new plan section and a new approval** — not a
  quiet expansion.

---

## Limitations, stated

1. **OpenCode was verified as a CLI, not as a live model session.** Discovery of the skill and the
   commands is proven from the installed binary (`opencode debug skill` / `debug config`); the gate's
   behaviour is prompt-following, which no offline check can prove. The first real `/spm` run in a
   session is the only complete test.
2. **The gate is behavioural.** Anyone who can edit files can also ignore a sentence. The mechanical
   control is OpenCode's `permission.edit`, documented in the workflow doc §3 and not enabled
   repository-wide on purpose.
3. **Upstream is a single-author project at v1.0.0** with no test suite. The mitigations are that it
   contains no executable content, that it is vendored at a pinned SHA with digests, and that the
   NOEMA rules live in our file and survive any upstream change.
4. **`--model provider/model` is pass-through** — it does not verify the model exists.
5. **The Phase 1.7 plan is a plan**, validated against the repository, not executed. Its Stage B/C
   tasks depend on a machine this session cannot reach.
6. **No Phase 1.7 work was started**, as instructed.
