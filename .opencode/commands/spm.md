---
description: "Shorthand for /super-plan-mode. Same workflow, same gate, same NOEMA rules."
---

# /spm — NOEMA alias for Super Plan Mode

**Arguments:** $ARGUMENTS

This is the alias for `/super-plan-mode` and behaves identically: same flags
(`--model`, `--dry-run`, `--resume <file>`, `--list`), same read-only investigation, same twelve
NOEMA plan sections, same accept/build gate.

Execute `.opencode/commands/super-plan-mode.md` exactly, with `$ARGUMENTS` as the input. Load the
`super-plan-mode` skill with the `skill` tool and apply `docs/engineering/NOEMA_PLANNING_RULES.md`,
which takes precedence wherever it is stricter.

Quick reference:

- `/spm Phase 1.9 — streaming responses` — full plan + gate
- `/spm --dry-run tighten the replayability note` — plan only, no gate
- `/spm --list` — browse `docs/planning/plans/`
- `/spm --resume docs/planning/plans/super-plan-mode-1770000000.md` — reload a saved plan to its gate

Nothing is edited until the gate is answered, and an accepted plan never pre-approves the
consequential operations listed in `docs/engineering/NOEMA_PLANNING_RULES.md` §4.
