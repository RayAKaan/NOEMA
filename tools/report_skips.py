#!/usr/bin/env python
"""Report every skipped or environment-blocked test by name, and fail on unexplained skips.

A green suite that quietly skips tests is a gate with holes in it. There are two explicit,
reported categories:

* **environment-blocked** — a dependency this environment cannot have: `torch`/weights (the
  real-model and GPU paths), or a browser build that was not installed. The import error is the
  evidence.
* **superseded** — a test module retired in favour of a named replacement. The skip reason must
  name the superseding module, so the decision is visible rather than inferred.

Anything else that skips is treated as a defect in the gate and fails the job, because a skip
nobody notices is a test that stopped running.

    python tools/report_skips.py reports/pytest-cpu.xml
"""
from __future__ import annotations

import pathlib
import sys
import xml.etree.ElementTree as ET

# Evidence that a skip is about the environment rather than about the code. Matched case
# insensitively against the recorded reason.
ENV_BLOCKED_MARKERS = (
    "no module named 'torch'",
    "no module named 'transformers'",
    "requires a gpu",
    "weights are not present",
    "playwright",
    "executable doesn't exist",
    "browser was not found",
    "requires network",
    # CI never installs the LAYA service (`services/laya/requirements.lock` is a separate, offline
    # evaluation environment), so every test that needs the real release reports itself as
    # environment-blocked rather than silently disappearing from the suite.
    "pinned laya release is not installed",
    "laya[serve] extras are not installed",
)

# Evidence that a skip is a documented retirement, not a silently disabled test. The reason
# must point at the module that replaced it; the report still prints every name.
SUPERSEDED_MARKERS = ("superseded",)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = pathlib.Path(argv[1])
    if not path.exists():
        print(f"missing {path}: did pytest write a junit report? (it should have, even on failure)")
        return 1

    root = ET.parse(path).getroot()
    skipped: list[tuple[str, str]] = []
    for case in root.iter("testcase"):
        for child in case:
            if child.tag == "skipped":
                module = case.get("classname", "") or ""
                name = (f"{module}::{case.get('name', '')}" if module
                        else str(case.get("name", "")))
                reason = (child.get("message") or "") + " " + (child.text or "")
                skipped.append((name, " ".join(reason.split())))

    if not skipped:
        print(f"{path.name}: no skips — every test in this suite ran.")
        return 0

    blocked = [(n, r) for n, r in skipped if any(m in r.lower() for m in ENV_BLOCKED_MARKERS)]
    superseded = [
        (n, r) for n, r in skipped
        if (n, r) not in blocked and any(m in r.lower() for m in SUPERSEDED_MARKERS)
    ]
    unexplained = [
        (n, r) for n, r in skipped
        if (n, r) not in blocked and (n, r) not in superseded
    ]

    print(f"{path.name}: {len(skipped)} skipped")
    if blocked:
        print(f"  environment-blocked ({len(blocked)}) — counted, not hidden:")
        for name, reason in blocked:
            print(f"    · {name}\n        {reason}")
    if superseded:
        print(f"  superseded ({len(superseded)}) — retired in favour of a named replacement:")
        for name, reason in superseded:
            print(f"    · {name}\n        {reason}")
    if unexplained:
        print(f"  UNEXPLAINED ({len(unexplained)}) — these are holes in the gate:")
        for name, reason in unexplained:
            print(f"    · {name}\n        {reason or '(no reason recorded)'}")
        print("\nFix the test, or make the reason explicit (module-level `pytest.importorskip` "
              "for an environment, or a `superseded` reason naming the replacement) so this "
              "report can classify it.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
