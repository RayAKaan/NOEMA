# Super Plan Mode in NOEMA — how to use it

**What this is:** the operating manual for the planning workflow NOEMA now uses for substantial
phases. Super Plan Mode (SPM) is an upstream, MIT-licensed skill that forces a read-only
investigation, a written plan, and a hard halt until you approve — and only then implementation.
NOEMA vendors it verbatim and adds a thin overlay so it understands that this repository already has
an architecture, a roadmap and seventeen guarantees it must not break.

**What this is not:** a product feature, a dependency, or a replacement for `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md`.
It is process. Nothing it does reaches the runtime, the API, the bundle or CI.

---

## 1. What happens when you invoke it

You type `/spm Phase 1.8 — streaming responses`. From that moment until you answer the gate, the
agent may **read** the repository and **write exactly one file** — the plan — and nothing else.

1. **Clarify** — up to three focused questions if the request is ambiguous.
2. **Investigate (read-only)** — git state, roadmap, inventory, the previous phase report, the actual
   implementation, the tests, the CI gates. In OpenCode this uses subagents where they help.
3. **Write the plan** — twelve sections (§5 of `NOEMA_PLANNING_RULES.md`), saved to
   `docs/planning/plans/super-plan-mode-<unix-timestamp>.md`, then the mandatory line
   `📁 Plan saved to: …`.
4. **Pre-flight** — `git status` / `git log`, and a warning if uncommitted files overlap the plan.
5. **Halt at the gate** — the numbered menu. Nothing else happens until you answer.
6. **Implement** — only on `1` (or `4`), only inside the approved scope, one bounded task at a time.

The gate is a behavioural contract in the prompt, not a sandbox. OpenCode's own permission system is
what actually stops file writes — see §3.

## 2. Invoking it

| You type | What happens |
|---|---|
| `/spm <task>` | Full workflow: investigate → plan → gate → (on approval) build |
| `/super-plan-mode <task>` | Identical; the long form |
| `/spm --dry-run <task>` | Plan only: saves the file, prints the path, skips the gate |
| `/spm --list` | Lists saved plans in `docs/planning/plans/` with date, size and title |
| `/spm --resume docs/planning/plans/super-plan-mode-1794994200.md` | Reloads a saved plan and jumps to its gate |
| `@super-plan-mode` in a prompt | Loads the skill explicitly without the command wrapper |
| "use super plan mode on …" | Triggers the skill by its own description |

`--model provider/model` is parsed and passed through; NOEMA does not pin an implementation model.

**It deliberately does not trigger on** "plan this", "think it through", "show me the plan". Those
belong to OpenCode's built-in plan mode. SPM is for phases that need an investigation trail and an
approval gate.

## 3. The two layers that actually enforce the halt

| Layer | Where | What it does |
|---|---|---|
| Behavioural | `SKILL.md` + the command template | "DO NOT create, edit, or delete any files until the user has explicitly approved" |
| Mechanical | OpenCode permissions, in `opencode.json` / agent config | `"permission": { "edit": "deny" }` on an agent, or `"edit": "ask"`, is what makes a write impossible rather than impolite |

NOEMA does **not** ship a restrictive `opencode.json`: the repository is developed with edit access,
and a plan-mode gate that also blocked the implementation step would defeat itself. If you want the
hard version for a planning-only session, start OpenCode on the `plan` agent (which denies edits) or
add:

```jsonc
// opencode.jsonc — optional, per-developer, not committed by this phase
{ "$schema": "https://opencode.ai/config.json",
  "agent": { "plan": { "permission": { "edit": "deny", "bash": "ask" } } } }
```

## 4. Files this workflow owns

| Path | Role | Edited by |
|---|---|---|
| `.opencode/skills/super-plan-mode/SKILL.md` | upstream skill, **byte-identical** to `51229ea` | never; re-vendored wholesale on upgrade |
| `.opencode/skills/super-plan-mode/references/plan-template.md` | upstream plan format | never |
| `.opencode/skills/super-plan-mode/references/agent-compat.md` | upstream per-agent notes | never |
| `.opencode/commands/super-plan-mode.md` | NOEMA adapter: OpenCode wiring + overlay pointer | this repository |
| `.opencode/commands/spm.md` | alias | this repository |
| `.super-plan-mode.json` | `planSaveDir: docs/planning/plans`, phase checkpoints, pre-flight | this repository |
| `docs/engineering/NOEMA_PLANNING_RULES.md` | the binding overlay (investigation, roadmap, invariants, approvals, twelve sections) | this repository |
| `docs/planning/plans/super-plan-mode-<ts>.md` | the plans themselves — version-controlled, one file per run | the agent, once per run |
| `docs/engineering/SUPER_PLAN_MODE_ADOPTION_REPORT.md` | what was adopted, from which commit, with what evidence | this phase |

Upstream shipped its files as a Claude Code plugin (`commands/`, `skills/`, `.claude-plugin/`).
OpenCode does not read that layout, so the *only* adapter is placement plus the two command files;
the skill body, the plan template and the compatibility notes are untouched.

## 5. Where plans live, and how they connect to implementation

Plans go to `docs/planning/plans/super-plan-mode-<unix-timestamp>.md` — set by
`.super-plan-mode.json`, overriding upstream's `.claude/plans` default. Reasons: plans are
engineering evidence for a phase, they belong next to the phase documents, they should travel with a
checkout, and a reviewer should be able to diff a plan against what was built.

Linkage is by reference, in both directions:

* the phase report quotes the plan's path in its first paragraph;
* the implementation commit names the plan path in its body;
* the plan's own "Completion criteria" section is what the report's evidence section is checked
  against.

A plan is not a contract that survives contact with reality unchanged. If implementation forces a
deviation, the deviation is listed in the implementation summary — the plan file itself is not
retro-edited to look prescient.

## 6. How approval works

Two separate things, deliberately:

1. **The gate** (`1` / `2` / `3` / `4`) approves *the plan*. It means "this is the right work, in this
   order, with these acceptance criteria".
2. **The consequential-operation approvals** in `NOEMA_PLANNING_RULES.md` §4 — weight downloads,
   dependency installs, machine configuration, paid services, destructive operations, user data,
   protected architecture, the active model or decision provider, publishing. Each needs its own
   explicit yes, in its own words, **even after a plan is accepted**.

The plan must list, in its §9, every gate it would cross and what happens if approval is refused.

## 7. Preserving the roadmap

`docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` stays authoritative. SPM may *recommend* a roadmap change;
it may not reorder, narrow or silently replace a phase. Any such recommendation appears in its own
labelled section and requires approval. The same applies to the audit
(`PHASE_1_6_PRODUCT_AND_ARCHITECTURE_AUDIT.md`), the CI contract (`.github/workflows/ci.yml`,
`tools/ci_local.sh`, the two pinned baselines) and the 17 invariants — the overlay lists all
seventeen with the file and test that enforce each.

## 8. Across sessions

Everything durable is a file, which is the point: a plan written in one session is resumable in
another with `/spm --resume <path>`, and readable by a human who was not there. Nothing depends on
OpenCode's session state, on a database, or on a global install.

Practical loop for a long phase:

```
/spm --dry-run Phase 1.8 — …        # investigate and write the plan
# review docs/planning/plans/super-plan-mode-<ts>.md, edit nothing else
/spm --resume <path>               # next session: reload, answer the gate, build
```

## 9. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `/spm` not offered | commands are loaded at startup | restart OpenCode (config is not hot-reloaded) |
| `/spm` runs but the skill content is missing | the skill is loaded on demand; the command asks for it explicitly | check `opencode debug skill` lists `super-plan-mode` |
| Skill missing from the model's list | a skill needs a `description`, and the ID comes from the **path** | `.opencode/skills/super-plan-mode/SKILL.md` → ID `super-plan-mode`, case-sensitive |
| Wrong skill loads | a later source defines the same ID (`.claude/skills`, `.agents/skills`, global) | `opencode debug skill` shows every `location`; remove the shadowing copy |
| Plans land in `.claude/plans` | `.super-plan-mode.json` missing or the agent ignored it | the file must be at the repository root; the command also states the path explicitly |
| External skills unexpectedly available | OpenCode also scans `~/.claude/skills` and `~/.agents/skills` | `OPENCODE_DISABLE_EXTERNAL_SKILLS=1` |
| Agent edited files before the gate | behavioural gate only, no permission rule | use the `plan` agent (edit denied) for planning-only sessions |
| Plan file path printed but not saved | write refused by a permission rule | check `permission.edit`; `docs/planning/plans/` must be writable |

## 10. Disabling or removing it safely

Nothing else in NOEMA depends on these files, so removal is a deletion — but do it in a commit that
says so, because the plan history is evidence.

```bash
git rm -r .opencode/commands/super-plan-mode.md .opencode/commands/spm.md \
          .opencode/skills/super-plan-mode
git rm .super-plan-mode.json
# keep docs/engineering/NOEMA_PLANNING_RULES.md — it is binding on humans too
# keep docs/planning/plans/ — those are the phase's evidence
```

To disable without removing: delete the two command files (the skill stays loadable by `@` mention),
or add `"permission": { "skill": { "super-plan-mode": "deny" } }` to an agent config. Per-session:
`OPENCODE_DISABLE_PROJECT_CONFIG=1`.

## 11. Upgrading upstream

1. Clone `https://github.com/temikeezy/super-plan-mode`, record the new commit SHA.
2. Read the diff of `skills/super-plan-mode/**` before copying — **do not run anything from the
   repository**, there is nothing to run, and that is a property worth preserving.
3. Replace `.opencode/skills/super-plan-mode/` wholesale (`rm -rf` then copy) so no stale reference
   file survives.
4. Re-check that `opencode debug skill` still lists the skill and that the ID is unchanged.
5. Update the SHA and the file digests in `SUPER_PLAN_MODE_ADOPTION_REPORT.md` §1.
6. Re-read `plan-template.md`: if its required sections changed, update
   `NOEMA_PLANNING_RULES.md` §5 to match — the overlay is the one place NOEMA is allowed to differ.

## 12. Standing rule

A plan is a proposal with evidence, not a permission slip. The gate approves the work; §4 approvals
cover the dangerous parts; the roadmap governs the order; the 17 invariants bound the solution space.
Every one of those can say no.
