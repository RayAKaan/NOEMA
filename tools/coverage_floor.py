#!/usr/bin/env python
"""Enforce the Phase 1.6.2 coverage floors from a `coverage.json` report (CI job `coverage`).

Two floors, because one number would hide a real gap:

  * **executed code, 90%** — every module the CPU suite can actually execute: `core`, `api`,
    `store`, and `adapters/fakemodel.py`. This is the floor that has teeth: it is measurable at
    ~91% today, so a change that leaves a whole branch untested fails the build.
  * **the whole measured set, 78%** — the same modules *plus* `adapters/hf_hooks.py`, measured at
    ~79%. `hf_hooks.py` is 645 statements at 0%, and it is 0% because it cannot run here: every
    entry point calls `_torch()` and downloads are forbidden in CI (no weights, no external
    inference). Its coverage is therefore *environment-blocked*, and this tool says so out loud
    instead of letting the 90% floor quietly exclude it — the exception is printed with the number
    it costs, and the aggregate floor still moves if the module grows.

    python tools/coverage_floor.py coverage.json
"""
from __future__ import annotations

import json
import pathlib
import sys

EXECUTED_FLOOR = 90.0
TOTAL_FLOOR = 78.0
ENV_BLOCKED = "adapters/hf_hooks.py"


def main(argv: list[str]) -> int:
    path = pathlib.Path(argv[1] if len(argv) > 1 else "coverage.json")
    if not path.exists():
        print(f"missing {path}: run pytest with --cov-report=json:{path}")
        return 1
    files = json.loads(path.read_text(encoding='utf-8'))["files"]

    def totals(predicate) -> tuple[int, int]:
        statements = missed = 0
        for name, data in files.items():
            key = name.replace("\\", "/")
            if predicate(key):
                summary = data["summary"]
                statements += summary["num_statements"]
                missed += summary["missing_lines"]
        return statements, missed

    def percent(statements: int, missed: int) -> float:
        return 100.0 if statements == 0 else 100.0 * (statements - missed) / statements

    blocked = [k for k in files if k.replace("\\", "/").endswith(ENV_BLOCKED)]
    executed_stmts, executed_missed = totals(lambda k: not k.endswith(ENV_BLOCKED))
    total_stmts, total_missed = totals(lambda _: True)
    executed = percent(executed_stmts, executed_missed)
    total = percent(total_stmts, total_missed)

    failures: list[str] = []
    print(f"executed code      : {executed:5.1f}%  ({executed_stmts - executed_missed}"
          f"/{executed_stmts} statements, floor {EXECUTED_FLOOR:.0f}%)")
    if executed < EXECUTED_FLOOR:
        failures.append(f"executed-code coverage {executed:.1f}% is below the "
                        f"{EXECUTED_FLOOR:.0f}% floor")

    if blocked:
        blocked_stmts, blocked_missed = totals(lambda k: k.endswith(ENV_BLOCKED))
        print(f"environment-blocked: {ENV_BLOCKED} is {blocked_stmts} statements, "
              f"{blocked_missed} uncovered — needs torch + weights, which CI never installs. "
              f"It is excluded from the executed floor and counted in the total one.")
    else:
        print(f"environment-blocked: {ENV_BLOCKED} not in this report — has it been renamed or "
              f"deleted? Update ENV_BLOCKED in this file if so, deliberately.")
    print(f"whole measured set : {total:5.1f}%  ({total_stmts - total_missed}/{total_stmts}"
          f" statements, floor {TOTAL_FLOOR:.0f}%)")
    if total < TOTAL_FLOOR:
        failures.append(f"total coverage {total:.1f}% is below the {TOTAL_FLOOR:.0f}% floor")

    if failures:
        print("\ncoverage floor: FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("\ncoverage floor: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
