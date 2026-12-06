"""Phase 1.12 T6a: the startup gate, and the ordering rule that defeats Blocker 1.

Spec: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §8.3, §11.10.

These tests exist for one property above all others: **a blocked startup must not create the
destination**. That was the v2 defect — the application created an empty store, then treated it
as the user's store, and the migration it was about to perform could never run again.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from store.locations import DestinationClass, classify_destination
from store.migration import MigrationState
from store.startup import StartupDecision, apply_decision, resolve_startup

from tests.store.test_migration import make_legacy_store


def dest(tmp_path: Path) -> Path:
    """Resolved default store location for this platform under the redirected test env."""
    from store.locations import resolve_store_dir
    return resolve_store_dir(env=env(tmp_path)).path


def env(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """A clean environment: HOME/APPDATA redirected, no store override, quiet window disabled.

    `NOEMA_STORE_DIR` is deliberately *absent* - its presence disables migration by design
    (A11.10 `NOT_REQUIRED_ENV`), which would make every migration test below vacuous.
    """
    base = {**os.environ,
            "HOME": str(tmp_path),
            "LOCALAPPDATA": str(tmp_path / "AppData" / "Local"),
            "APPDATA": str(tmp_path / "AppData" / "Roaming"),
            "NOEMA_LEGACY_STORE_DIR": str(tmp_path / "legacy"),
            "NOEMA_MIGRATION_QUIET_SECONDS": "0"}
    for name in ("NOEMA_STORE_DIR", "NOEMA_START_DEGRADED", "NOEMA_MIGRATION_SKIP",
                 "NOEMA_MIGRATE_CONFIRM_QUIESCENT", "XDG_DATA_HOME"):
        base.pop(name, None)
    base.update(overrides)
    return base


# ------------------------------------------------------------------- the gate
def test_a_fresh_install_creates_its_store_and_marks_it(tmp_path):
    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.exit_code == 0
    assert decision.writable is True
    assert decision.store_dir_created is True
    assert classify_destination(decision.store_dir) is DestinationClass.OURS_FRESH
    assert decision.health()["store_dir_source"] == "default"


def test_no_legacy_store_means_nothing_to_migrate(tmp_path):
    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)
    assert decision.migration.state is MigrationState.NOT_REQUIRED_NO_SOURCE
    assert decision.legacy_store_present is False


def test_a_legacy_store_is_imported_before_the_store_is_opened(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.exit_code == 0
    assert decision.migration.state is MigrationState.COMPLETED
    assert classify_destination(decision.store_dir) is DestinationClass.OURS_MIGRATED
    assert decision.migration.counts["realities"] == 2


# -------------------------------------------------- the invariant, case by case
def test_a_destination_conflict_creates_nothing(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    make_legacy_store(dest(tmp_path), conversation="c2")

    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.exit_code == 4
    assert decision.writable is False
    assert decision.store_dir_created is False
    # The pre-existing destination is untouched and still readable as a legacy store.
    assert classify_destination(dest(tmp_path)) is DestinationClass.LEGACY_STYLE


def test_foreign_content_creates_nothing(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    target = dest(tmp_path)
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("mine")

    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.exit_code == 4
    assert (target / "keep.txt").read_text(encoding='utf-8') == "mine"
    assert not (target / ".noema-store.json").exists()


def test_a_busy_source_creates_nothing_and_exits_3(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    Path(str(dest(tmp_path)) + ".lock").parent.mkdir(parents=True)
    Path(str(dest(tmp_path)) + ".lock").write_text("1\n")

    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.exit_code == 3
    assert not (dest(tmp_path)).exists()


def test_an_unverified_source_exits_5(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    blocking = env(tmp_path, NOEMA_MIGRATION_QUIET_SECONDS="100000")

    decision = resolve_startup(env=blocking, now=1_700_000_000.0)

    assert decision.exit_code == 5
    assert decision.migration.state is MigrationState.SOURCE_UNVERIFIED
    assert not (dest(tmp_path)).exists()
    assert "NOEMA_MIGRATE_CONFIRM_QUIESCENT" in decision.message


def test_a_failed_migration_exits_6_and_names_the_paths(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    with (tmp_path / "legacy" / "index.sqlite3").open("r+b") as handle:
        handle.write(b"\x00" * 64)

    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.exit_code == 6
    assert str(tmp_path / "legacy") in decision.message
    assert "NOEMA_STORE_DIR" in decision.message
    assert not (dest(tmp_path)).exists()


# --------------------------------------------------------------- degraded mode
def test_degraded_mode_serves_the_legacy_store_and_creates_nothing(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    Path(str(dest(tmp_path)) + ".lock").parent.mkdir(parents=True)
    Path(str(dest(tmp_path)) + ".lock").write_text("1\n")

    decision = resolve_startup(env=env(tmp_path, NOEMA_START_DEGRADED="1"),
                               now=1_700_000_000.0)

    assert decision.degraded is True
    assert decision.exit_code == 0
    assert decision.writable is False, "degraded is read-only by definition"
    assert decision.store_dir == tmp_path / "legacy"
    assert decision.health()["store_dir_source"] == "legacy_readonly"
    assert not (dest(tmp_path)).exists()


def test_degraded_mode_is_opt_in_only(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    Path(str(dest(tmp_path)) + ".lock").parent.mkdir(parents=True)
    Path(str(dest(tmp_path)) + ".lock").write_text("1\n")

    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    assert decision.degraded is False
    assert decision.exit_code == 3


# --------------------------------------------------------------- escapes
def test_an_explicit_override_means_no_migration_and_a_fresh_store(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    override = tmp_path / "chosen"
    decision = resolve_startup(env=env(tmp_path, NOEMA_STORE_DIR=str(override)),
                               now=1_700_000_000.0)
    assert decision.store_dir == override
    assert decision.migration.state is MigrationState.NOT_REQUIRED_ENV
    assert decision.legacy_store_present is True
    assert decision.legacy_store_ignored is True, "health must say it is being ignored"


def test_migration_skip_declares_the_destination_authoritative(tmp_path):
    make_legacy_store(tmp_path / "legacy")
    decision = resolve_startup(env=env(tmp_path, NOEMA_MIGRATION_SKIP="1"), now=1_700_000_000.0)
    assert decision.migration.state is MigrationState.NOT_REQUIRED_SKIPPED
    assert decision.exit_code == 0


# ------------------------------------------------------------------ wiring
def test_apply_decision_exits_with_the_state_code(tmp_path, capsys):
    make_legacy_store(tmp_path / "legacy")
    with (tmp_path / "legacy" / "index.sqlite3").open("r+b") as handle:
        handle.write(b"\x00" * 64)
    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)

    with pytest.raises(SystemExit) as excinfo:
        apply_decision(decision)
    assert excinfo.value.code == 6
    assert "cannot start" in capsys.readouterr().err


def test_apply_decision_returns_quietly_when_the_product_may_serve(tmp_path):
    apply_decision(resolve_startup(env=env(tmp_path), now=1_700_000_000.0))


def test_health_publishes_every_documented_field(tmp_path):
    decision = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)
    payload = decision.health()
    for key in ("store_dir", "store_dir_source", "store_dir_created", "store_dir_warnings",
                "legacy_store_present", "legacy_store_present_but_ignored", "migration",
                "degraded"):
        assert key in payload
    for key in ("state", "source", "destination", "completed_at", "reason", "counts"):
        assert key in payload["migration"]


def test_a_second_start_does_not_import_again(tmp_path):
    """The gate is idempotent: the first start migrates, the second simply uses the result."""
    make_legacy_store(tmp_path / "legacy")
    first = resolve_startup(env=env(tmp_path), now=1_700_000_000.0)
    second = resolve_startup(env=env(tmp_path), now=1_700_000_001.0)

    assert first.migration.state is MigrationState.COMPLETED
    assert second.migration.state is MigrationState.DEST_POPULATED
    assert second.exit_code == 0
    assert second.store_dir_created is False
    assert isinstance(second, StartupDecision)
