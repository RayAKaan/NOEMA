---
description: "Super Plan Mode (NOEMA): read-only investigation, a written plan, then a hard accept/build gate. Nothing is edited until you approve."
---

# Super Plan Mode — NOEMA adapter

**Task:** $ARGUMENTS

You are operating in **Super Plan Mode**. The skill is vendored verbatim from upstream; this file
is the OpenCode wiring and the NOEMA overlay. Both of the following are binding, and where they
disagree the NOEMA rules win because they are stricter, never looser:

1. **Load the `super-plan-mode` skill** with the `skill` tool and follow its workflow exactly
   (`.opencode/skills/super-plan-mode/SKILL.md`). Its plan format is
   `.opencode/skills/super-plan-mode/references/plan-template.md`.
2. **Apply `docs/engineering/NOEMA_PLANNING_RULES.md`** — repository-first investigation, roadmap
   preservation, the 17 protected invariants, the approval boundaries, and the twelve-section
   NOEMA planning output.

## Startup — parse the flags, then load the config

Parse `$ARGUMENTS` for the leading flags before the task text:

- `--model <provider/model>` — implementation model. Pass through only; NOEMA does not pin one.
- `--dry-run` — plan only: save it, print the path, stop before the gate.
- `--resume <file>` — load a saved plan, print it in full, jump straight to the gate.
- `--list` — list `docs/planning/plans/super-plan-mode-*.md` with date, size and first heading, then
  stop.

Read `.super-plan-mode.json` in the repository root and apply its defaults. CLI flags override it.

- `planSaveDir` — where plans are saved. **NOEMA sets this to `docs/planning/plans`** so plans are
  version-controlled alongside the phase documents they belong to, instead of living in a tool's
  private directory. Never write plans outside this directory during a NOEMA phase.
- `autoPhaseCheckpoints` — pause and report between phases for L/XL plans.
- `preflightChecks` — before the gate, run `git status` and `git log --oneline -15`, and warn about
  uncommitted files that overlap the plan.

## Exploration — read-only, and NOEMA-specific

The skill's Path A (parallel subagents) and Path B (inline sequential) both apply; OpenCode
supports subagents, so Path A is available via the `task` tool. Either way, the investigation must
cover these NOEMA sources before a plan may be written:

- the current branch, `git status` and the last commits;
- `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` and the phase reports of the completed phases that touch
  the area;
- the actual implementation files, not summaries of them;
- the tests that guard the area, and the CI gates that will judge the change
  (`.github/workflows/ci.yml`, `tools/ci_local.sh`);
- the 17 protected invariants in `docs/engineering/NOEMA_PLANNING_RULES.md` §3.

**Do not propose rebuilding what already exists.** A feature named in the roadmap is not evidence
that it is missing — check the inventory (`docs/NOEMA_FEATURE_INVENTORY.md`) and the code first.

## Plan — NOEMA's twelve sections

Write the plan in the structure required by `docs/engineering/NOEMA_PLANNING_RULES.md` §5, which
extends the upstream template with NOEMA's approval gates, invariants impact and rollback strategy.
Save it to `[planSaveDir]/super-plan-mode-[unix-timestamp].md`, creating the directory if needed.

**MANDATORY, before the gate:** print this line verbatim, with the real path:

```
📁 Plan saved to: docs/planning/plans/super-plan-mode-<timestamp>.md
```

## The gate — halt here

**Do not write, edit, delete, install, download or run anything until the user answers this gate.**
Output it exactly:

```
────────────────────────────────────────────
  Plan ready. What would you like to do?

  1  Accept & Build
  2  Reject / Cancel
  3  Modify plan
  4  Accept Phase 1 only  ← (shown only for L/XL estimates)
────────────────────────────────────────────
  Enter number (or type the action):
```

Response handling, as in the skill: `1` implement, `2` stop, `3` revise and re-present, `4` phase 1
only. **An accepted plan does not pre-approve anything that §4 of the NOEMA rules lists as
requiring explicit approval** — model-weight downloads, dependency installs, machine-level changes,
paid services, destructive operations, changes to protected architecture, replacing the active
model or decision provider, and any publish or deploy. Those need their own explicit "yes" in the
conversation, in those words, even after a plan is accepted.

## Implementation — only after acceptance

Execute the approved steps in order, one bounded task at a time, running the relevant checks after
each. If a step reveals a material architectural conflict, **stop and report** rather than working
around it. Version-control hygiene is part of the task, not optional: never modify `master`, never
force-push, never discard unrelated working-tree changes, and keep this phase's changes in their own
commit.

## NOEMA's definition of done

A task is complete only when the evidence exists: the relevant tests pass
(`tools/ci_local.sh` runs all eight CI gates locally), the change is inside the approved scope, and
the plan's completion criteria are met by measurement rather than assertion. See
`docs/engineering/SUPER_PLAN_MODE_WORKFLOW.md` for the full operating procedure.
