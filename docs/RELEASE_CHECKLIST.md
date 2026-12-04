# Release checklist (Phase 1.18)

Nothing in this repository has been released. This file records what a release would require,
so that "not released" is a state with a definition rather than an omission.

## Gates that must pass, in order

| # | Gate | Command | State today |
|---|---|---|---|
| 1 | Unit + integration suite green | `python -m pytest -q` | **passes with skips**; see `docs/IMPLEMENTATION_DEFERRED_WORK.md` for the skipped groups |
| 2 | Transport tests | `python -m pytest tests/api -q` | blocked: DW-01 |
| 3 | Property tests | `python -m pytest tests/property -q` | blocked: DW-03 |
| 4 | Browser tests | `python -m pytest tests/browser -q` | blocked: DW-04 |
| 5 | Typecheck + build | `cd web && npm ci && npm run typecheck && npm run build` | blocked: DW-05 |
| 6 | Lint + types | `ruff check . && mypy .` | blocked: DW-20 |
| 7 | Coverage floor | `pytest --cov` | blocked: pytest-cov absent |
| 8 | Version agreement | `pytest tests/architecture/test_version_consistency.py` | **passes** |
| 9 | Backup/restore rehearsal | `python -m pytest tests/unit/test_packaging.py -k backup` | **passes** |
| 10 | Real-model smoke | `python -m pytest tests/real -q` | blocked: DW-16 |

## What a release would contain

1. `pyproject.toml` version bumped; `web/package.json` and `CHANGELOG.md` updated to match
   (enforced by gate 8).
2. A tag and a signed commit — **neither is authorised for this agent**.
3. A build of `web/dist` produced from the tagged tree, so the served frontend is the one the
   tests exercised.
4. A copy of `docs/IMPLEMENTATION_DEFERRED_WORK.md` at the tag, so the deferred set is part of
   the release record rather than a later edit.

## Claims a release may and may not make

**May:** what a test in the tagged tree executed and passed, with the command quoted.
**May not:** that steering works, that the product is verified on Windows, that real-model
behaviour has been measured, or that any skipped group passed. A written test that did not run
is not evidence.
