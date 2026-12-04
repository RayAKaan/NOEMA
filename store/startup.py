"""The startup gate: resolve, migrate, then — and only then — allow a store to be opened.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §8.3, §11.10, §12.1.

Design decisions worth knowing:

1. **This module is the ordering rule, not a helper around it.** `resolve_startup()` is the
   only function the application factory is allowed to consult before it opens a store, and it
   returns a decision that already contains the answer to "may the destination be created?".
   A caller cannot get the ordering wrong by forgetting a step, because there is only one step.
2. **No web framework is imported here.** The gate is pure Python so it can be tested on a
   machine that has no FastAPI — which is the same reason the storage layer was built first.
   `create_app()` becomes: call this, honour the exit code, open the store it names.
3. **A blocked state never creates the destination.** The destination directory is created
   only on the paths §11.10 marks "yes", and `created` records whether this process created
   it. That is the whole of Blocker 1: the v2 policy created an empty destination, then
   mistook it for the user's store and disabled the migration it was about to replace.
4. **Degraded mode is a view, not a fix.** It opens the *legacy* store read-only and refuses
   writes; it never creates, migrates or buffers. It exists so the user can be told why their
   data has not been imported yet and still read it.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from store.locations import (
    StoreDirUnavailable,
    classify_destination,
    ensure_store_dir,
    legacy_source_dir,
    store_dir_warnings,
)
from store.migration import MigrationReport, MigrationState
from store.migration import resolve as resolve_migration


#: States in which the product may not open a writable store (§11.10).
_BLOCKING = frozenset({
    MigrationState.DEST_POPULATED_AND_SOURCE_PRESENT,
    MigrationState.DEST_UNKNOWN_CONTENT,
    MigrationState.DEST_CORRUPT_MARKER,
    MigrationState.LOCK_BUSY,
    MigrationState.SOURCE_BUSY,
    MigrationState.SOURCE_UNVERIFIED,
    MigrationState.SOURCE_INVALID,
    MigrationState.SOURCE_INCOMPLETE,
    MigrationState.SOURCE_UNREADABLE,
    MigrationState.FAILED,
})


@dataclass
class StartupDecision:
    """Everything the factory needs, and the evidence for each field."""

    store_dir: Path
    store_dir_source: str          # env | default | legacy_readonly
    store_dir_created: bool
    store_dir_warnings: list[str]
    legacy_store_present: bool
    legacy_store_ignored: bool
    migration: MigrationReport
    degraded: bool = False
    message: str = ""

    @property
    def exit_code(self) -> int:
        """0 when the product may serve, otherwise the §11.10 code."""
        return 0 if self.degraded else self.migration.exit_code

    @property
    def writable(self) -> bool:
        return not self.degraded and self.exit_code == 0

    def health(self) -> dict[str, object]:
        """The §11.8 health additions, in one place so two routes cannot disagree."""
        return {
            "store_dir": str(self.store_dir),
            "store_dir_source": self.store_dir_source,
            "store_dir_created": self.store_dir_created,
            "store_dir_warnings": list(self.store_dir_warnings),
            "legacy_store_present": self.legacy_store_present,
            "legacy_store_present_but_ignored": self.legacy_store_ignored,
            "migration": self.migration.as_dict(),
            "degraded": self.degraded,
        }


def _env_flag(environ: Mapping[str, str], name: str) -> bool:
    return (environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def resolve_startup(env: Mapping[str, str] | None = None,
                    platform: str | None = None,
                    now: float | None = None) -> StartupDecision:
    """Decide the store for this process: migrate if needed, create only when allowed.

    Never raises for an expected failure: an unusable directory becomes a decision with exit
    code 4 and a message naming the path, because a stack trace at startup is not an
    operator interface.
    """
    environ = os.environ if env is None else env
    plat = sys.platform if platform is None else platform

    from store.locations import resolve_store_dir

    try:
        resolved = resolve_store_dir(env=environ, platform=plat)
    except StoreDirUnavailable as exc:
        return StartupDecision(
            store_dir=Path(environ.get("NOEMA_STORE_DIR") or "<unresolved>"),
            store_dir_source="default", store_dir_created=False, store_dir_warnings=[],
            legacy_store_present=False, legacy_store_ignored=False,
            migration=MigrationReport(state=MigrationState.FAILED, reason="STORE_DIR_UNAVAILABLE",
                                      detail=exc.detail),
            message=exc.detail)

    destination = resolved.path
    legacy = legacy_source_dir(environ)
    legacy_present = legacy.exists()
    ignored = bool((environ.get("NOEMA_STORE_DIR") or "").strip()) and legacy_present

    report = resolve_migration(destination=destination, env=environ, now=now)
    warnings = store_dir_warnings(destination)

    blocked = report.state in _BLOCKING
    if not blocked:
        # The only place the destination may come into existence (G-8). `ensure_store_dir`
        # writes the marker too, so a store this build created is never mistaken for a
        # pre-1.12 one.
        created = ensure_store_dir(destination)
        return StartupDecision(
            store_dir=destination, store_dir_source=resolved.source, store_dir_created=created,
            store_dir_warnings=warnings, legacy_store_present=legacy_present,
            legacy_store_ignored=ignored, migration=report)

    if _env_flag(environ, "NOEMA_START_DEGRADED"):
        # Read the legacy store, refuse every write, create nothing (C-31: this needs a
        # read-only store mode; the factory supplies it).
        return StartupDecision(
            store_dir=legacy, store_dir_source="legacy_readonly", store_dir_created=False,
            store_dir_warnings=warnings, legacy_store_present=True,
            legacy_store_ignored=False, migration=report, degraded=True,
            message=(f"{report.state.value}: serving {legacy} read-only; "
                     f"no new data will be written until the migration is resolved"))

    return StartupDecision(
        store_dir=destination, store_dir_source=resolved.source, store_dir_created=False,
        store_dir_warnings=warnings, legacy_store_present=legacy_present,
        legacy_store_ignored=ignored, migration=report,
        message=_failure_message(report, destination))


def _failure_message(report: MigrationReport, destination: Path) -> str:
    """One sentence an operator can act on, naming every path involved."""
    state = report.state.value
    source = report.source or "the legacy store"
    tail = ("Set NOEMA_STORE_DIR to start against a different store, or fix the cause above "
            "and restart — the next attempt is always possible.")
    detail = report.detail or ""
    return (f"NOEMA cannot start: {state}. destination={destination} source={source}. "
            f"{detail} {tail}").strip()


def apply_decision(decision: StartupDecision) -> None:
    """Honour a blocked decision: write the message to stderr and exit with its code.

    Kept separate from `resolve_startup` so a test can inspect the decision without a process
    exiting, and so the factory has exactly one line to call.
    """
    if decision.exit_code == 0:
        return
    print(decision.message, file=sys.stderr)
    raise SystemExit(decision.exit_code)
