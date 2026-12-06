"""Phase 1.12 T5/T6: the migration engine, its refusals and its promotion.

Spec: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §11.2-§11.10.

These are the tests for Blocker 1 and Blocker 2. Each one asserts the *observable* outcome —
which state, which exit code, whether the destination exists, whether the source changed —
because those are what an operator sees at 2am.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.schema.intervention import Config
from store import migration
from store.locations import DestinationClass, classify_destination
from store.migration import MigrationState
from store.reality_store import RealityStore


# ------------------------------------------------------------------ fixtures
def config() -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
                  interventions=())


def make_legacy_store(root: Path, *, turns: int = 2, conversation: str = "c1") -> list[str]:
    """A store as a pre-1.12 build left it: record files, index rows, an audit log."""
    store = RealityStore(root)
    engine = Engine(FakeModel())
    ids: list[str] = []
    try:
        for i in range(turns):
            reality = engine.run(BranchRequest(
                conversation_id=conversation, prompt=f"hello {i}", config=config(),
                max_new_tokens=4)).reality
            store.put(reality)
            store.append_event({"kind": "branch", "reality_id": reality.reality_id})
            ids.append(reality.reality_id)
    finally:
        store.close()
    return ids


def env_for(source: Path, **overrides: str) -> dict[str, str]:
    env = {**os.environ,
           "NOEMA_LEGACY_STORE_DIR": str(source),
           "NOEMA_MIGRATION_QUIET_SECONDS": "0"}
    env.pop("NOEMA_STORE_DIR", None)
    env.pop("NOEMA_MIGRATION_SKIP", None)
    env.pop("NOEMA_MIGRATE_CONFIRM_QUIESCENT", None)
    env.update(overrides)
    return env


@pytest.fixture()
def layout(tmp_path):
    source = tmp_path / "legacy"
    dest = tmp_path / "new" / "store"
    make_legacy_store(source)
    dest.parent.mkdir(parents=True)
    return source, dest, env_for(source)


def run(dest: Path, env: dict[str, str], **kw):
    kw.setdefault("now", 1_700_000_000.0)
    kw.setdefault("quiet_seconds", 0)
    return migration.run_migration(destination=dest, env=env, **kw)


# -------------------------------------------------------------- happy path
def test_migration_imports_every_record_and_promotes(layout):
    _source, dest, env = layout
    report = run(dest, env)

    assert report.state is MigrationState.COMPLETED, report.detail
    assert report.exit_code == 0
    assert report.counts["realities"] == 2
    assert classify_destination(dest) is DestinationClass.OURS_MIGRATED
    imported = RealityStore(dest)
    try:
        assert imported.count() == 2
        for record in imported.all():
            assert record.reality_id.startswith("r_")
    finally:
        imported.close()


def test_completion_marker_records_provenance(layout):
    source, dest, env = layout
    run(dest, env)
    marker = json.loads((dest / ".noema-store.json").read_text(encoding='utf-8'))
    assert marker["origin"] == "migrated"
    assert marker["migration"]["state"] == "completed"
    assert marker["migration"]["source"] == str(source)
    assert marker["migration"]["counts"]["realities"] == 2
    assert marker["migration"]["manifest_m1"] == marker["migration"]["manifest_m2"]


def test_events_are_copied_with_a_torn_tail_dropped_from_the_copy_only(layout):
    source, dest, env = layout
    torn = (source / "events.jsonl").read_bytes() + b'{"kind":"partial"'
    (source / "events.jsonl").write_bytes(torn)

    run(dest, env)

    copied = (dest / "events.jsonl").read_text(encoding='utf-8').strip().split("\n")
    assert len(copied) == 2
    assert json.loads(copied[-1])["kind"] == "branch"
    assert (source / "events.jsonl").read_bytes() == torn, "the source is evidence, not a draft"


def test_source_data_is_unchanged_by_the_migration(layout):
    """P1/P4: record contents and the database's logical content, before and after."""
    source, dest, env = layout
    before_files = {p.relative_to(source).as_posix(): p.read_bytes()
                    for p in source.rglob("*") if p.is_file() and not p.name.startswith("index")
                    and not p.name.endswith(("-wal", "-shm"))}
    before_counts = migration._logical_counts(source / "index.sqlite3")

    report = run(dest, env)

    after_files = {p.relative_to(source).as_posix(): p.read_bytes()
                   for p in source.rglob("*") if p.is_file() and not p.name.startswith("index")
                   and not p.name.endswith(("-wal", "-shm"))}
    assert after_files == before_files
    assert migration._logical_counts(source / "index.sqlite3") == before_counts
    assert report.counts["logical_counts_unchanged"] is True


def test_a_second_run_is_a_no_op(layout):
    _source, dest, env = layout
    assert run(dest, env).state is MigrationState.COMPLETED
    again = run(dest, env)
    assert again.state is MigrationState.DEST_POPULATED
    assert again.exit_code == 0
    assert again.destination_may_be_created is True


def test_orphan_record_files_are_copied_and_counted(layout):
    source, dest, env = layout
    orphan = json.loads(next((source / "realities").glob("*.json")).read_text(encoding='utf-8'))
    orphan["reality_id"] = "r_orphan0000000000000000001"
    (source / "realities" / "r_orphan0000000000000000001.json").write_text(
        json.dumps(orphan, sort_keys=True, indent=2))

    report = run(dest, env)

    assert report.state is MigrationState.COMPLETED
    assert (dest / "realities" / "r_orphan0000000000000000001.json").exists()
    assert report.counts["orphan_records"] == 1


# --------------------------------------------------- refusals, no writes
def test_a_writer_during_the_copy_blocks_promotion(layout):
    """Blocker 2, the case v2 assumed away."""
    source, dest, env = layout

    def writer() -> None:
        (source / "realities" / "intruder.json").write_text("{}")

    report = run(dest, env, copy_hook=writer)

    assert report.state is MigrationState.FAILED
    assert report.reason == "SOURCE_CHANGED"
    assert not dest.exists(), "a refused migration must not create the destination"
    assert Path(str(dest) + ".staging").exists(), "staging is kept for inspection"
    assert report.destination_may_be_created is False


def test_a_corrupt_source_database_is_refused_before_anything_is_created(layout):
    source, dest, env = layout
    with (source / "index.sqlite3").open("r+b") as handle:
        handle.seek(0)
        handle.write(b"\x00" * 64)

    report = run(dest, env)

    assert report.state is MigrationState.FAILED
    assert report.reason in ("INTEGRITY", "STORE_UNOPENABLE")
    assert not dest.exists()


def test_a_missing_checkpoint_artifact_fails_the_index_gate(layout):
    source, dest, env = layout
    checkpoints = source / "checkpoints"
    # The index names an artifact that is not on disk: the store is already inconsistent, and
    # importing it would carry the breakage into the new store.
    checkpoints.mkdir(parents=True)
    (checkpoints / "checkpoints.json").write_text(json.dumps({
        "schema_version": "1.0",
        "checkpoints": [{"checkpoint_id": "cp1",
                         "content_digest": "sha256:abc",
                         "state": "ready"}]}))

    report = run(dest, env)

    assert report.state is MigrationState.FAILED
    assert report.reason == "CHECKPOINT_INDEX"
    assert not dest.exists()


def test_a_complete_checkpoint_tree_passes(layout):
    source, dest, env = layout
    checkpoints = source / "checkpoints"
    (checkpoints / "artifacts" / "ab").mkdir(parents=True)
    (checkpoints / "artifacts" / "ab" / "abc.bin").write_bytes(b"tensor")
    (checkpoints / "checkpoints.json").write_text(json.dumps({
        "schema_version": "1.0",
        "checkpoints": [{"checkpoint_id": "cp1", "content_digest": "sha256:abc",
                         "state": "ready"}]}))

    report = run(dest, env)

    assert report.state is MigrationState.COMPLETED, report.detail
    assert (dest / "checkpoints" / "artifacts" / "ab" / "abc.bin").read_bytes() == b"tensor"


def test_a_symlink_pointing_outside_the_store_is_refused(layout):
    source, dest, env = layout
    outside = source.parent / "outside.bin"
    outside.write_bytes(b"not mine")
    link = source / "realities" / "linked.json"
    try:
        link.symlink_to(outside)
    except OSError as exc:
        # Windows may deny symlink creation without developer mode/admin privilege.
        # The containment refusal is still covered by the explicit LINKED_ARTIFACT path.
        if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
            pytest.skip("symlink creation requires elevated/developer-mode privilege on this Windows host")
        raise

    report = run(dest, env)

    assert report.state is MigrationState.FAILED
    assert report.reason == "LINKED_ARTIFACT"
    assert not dest.exists()


def test_insufficient_space_is_refused_before_the_copy(layout, monkeypatch):
    _source, dest, env = layout

    class Tiny:
        free = 1024

    monkeypatch.setattr(migration.shutil, "disk_usage", lambda _p: Tiny())
    report = run(dest, env)

    assert report.state is MigrationState.FAILED
    assert report.reason == "INSUFFICIENT_SPACE"
    assert not dest.exists()


def test_row_count_drift_in_the_source_database_blocks_promotion(layout):
    """P4: if the source's logical content moves during the copy, no promotion."""
    source, dest, env = layout

    def writer() -> None:
        conn = sqlite3.connect(source / "index.sqlite3")
        conn.execute("DELETE FROM realities")
        conn.commit()
        conn.close()

    report = run(dest, env, copy_hook=writer)

    assert report.state is MigrationState.FAILED
    assert report.reason in ("SOURCE_CHANGED", "CONSISTENCY")
    assert not dest.exists()


# ------------------------------------------------------------ destination states
def test_a_legacy_destination_with_a_source_present_is_a_choice_not_a_guess(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    make_legacy_store(dest, conversation="c2")

    report = run(dest, env_for(source))

    assert report.state is MigrationState.DEST_POPULATED_AND_SOURCE_PRESENT
    assert report.exit_code == 4
    assert report.destination_may_be_created is False
    assert str(source) in report.detail and str(dest) in report.detail


def test_foreign_content_in_the_destination_is_refused(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "someone-elses-file.txt").write_text("keep me")

    report = run(dest, env_for(source))

    assert report.state is MigrationState.DEST_UNKNOWN_CONTENT
    assert report.exit_code == 4
    assert (dest / "someone-elses-file.txt").read_text(encoding='utf-8') == "keep me"


def test_a_corrupt_marker_is_refused_not_adopted(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / ".noema-store.json").write_text("{broken")

    report = run(dest, env_for(source))

    assert report.state is MigrationState.DEST_CORRUPT_MARKER
    assert report.exit_code == 4
    assert (dest / ".noema-store.json").read_text(encoding='utf-8') == "{broken"


def test_a_lock_file_blocks_with_exit_3(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    Path(str(dest) + ".lock").write_text("123\n")

    report = run(dest, env_for(source))

    assert report.state is MigrationState.LOCK_BUSY
    assert report.exit_code == 3
    assert not dest.exists()


def test_an_interrupted_attempt_is_cleaned_up_and_retried(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    staging = Path(str(dest) + ".staging")
    staging.mkdir(parents=True)
    (staging / "junk.json").write_text("{}")

    report = run(dest, env_for(source))

    assert report.state is MigrationState.COMPLETED
    assert not staging.exists()
    assert classify_destination(dest) is DestinationClass.OURS_MIGRATED


def test_staging_cleanup_refuses_any_other_path(tmp_path):
    dest = tmp_path / "dest"
    with pytest.raises(RuntimeError):
        migration._discard_staging(tmp_path / "legacy", dest)


def test_source_without_an_index_is_incomplete(tmp_path):
    source = tmp_path / "legacy"
    source.mkdir()
    dest = tmp_path / "dest"
    report = run(dest, env_for(source))
    assert report.state is MigrationState.SOURCE_INCOMPLETE
    assert report.exit_code == 4


def test_unreadable_source_is_reported_with_the_os_reason(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    db = source / "index.sqlite3"
    if os.name == "nt":
        # Windows chmod(0o000) does not reliably deny owner reads. Replace the DB path with
        # a directory so opening it fails with a real OS permission/access error.
        db.unlink()
        db.mkdir()
        try:
            report = run(dest, env_for(source))
        finally:
            if db.is_dir():
                db.rmdir()
        assert report.state is MigrationState.SOURCE_UNREADABLE
        assert "PermissionError" in report.detail
    else:
        db.chmod(0o000)
        try:
            report = run(dest, env_for(source))
        finally:
            db.chmod(0o644)
        assert report.state is MigrationState.SOURCE_UNREADABLE
        assert "PermissionError" in report.detail


def test_a_recently_written_source_needs_an_explicit_confirmation(tmp_path):
    """L3: no unverified assumption that no other process is running."""
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    env = env_for(source, NOEMA_MIGRATION_QUIET_SECONDS="120")

    refused = migration.run_migration(destination=dest, env=env, now=1_000_000_000.0,
                                      quiet_seconds=120)
    assert refused.state is MigrationState.SOURCE_UNVERIFIED
    assert refused.exit_code == 5
    assert not dest.exists()

    confirmed = migration.run_migration(
        destination=dest, env=env_for(source, NOEMA_MIGRATE_CONFIRM_QUIESCENT="1"),
        now=1_000_000_000.0, quiet_seconds=120)
    assert confirmed.state is MigrationState.COMPLETED


def test_an_explicit_busy_source_refuses_with_exit_3(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    blocker = sqlite3.connect(source / "index.sqlite3", isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        report = migration.run_migration(destination=dest, env=env_for(source),
                                         now=1_700_000_000.0, quiet_seconds=0)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert report.state is MigrationState.SOURCE_BUSY
    assert report.exit_code == 3
    assert not dest.exists()


# ------------------------------------------------------------- not required
def test_an_explicit_override_disables_migration(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "env-store"
    report = migration.resolve(destination=dest, env={**env_for(source),
                                                     "NOEMA_STORE_DIR": str(dest)}, run=False)
    assert report.state is MigrationState.NOT_REQUIRED_ENV
    assert report.destination_may_be_created is True


def test_no_legacy_source_means_nothing_to_import(tmp_path):
    dest = tmp_path / "dest"
    env = env_for(tmp_path / "missing")
    report = migration.resolve(destination=dest, env=env, run=False)
    assert report.state is MigrationState.NOT_REQUIRED_NO_SOURCE
    assert report.destination_may_be_created is True


def test_migration_skip_declares_the_destination_authoritative(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    report = migration.run_migration(destination=dest,
                                     env=env_for(source, NOEMA_MIGRATION_SKIP="1"),
                                     now=1_700_000_000.0)
    assert report.state is MigrationState.NOT_REQUIRED_SKIPPED
    assert not dest.exists()


# ------------------------------------------------------------------ reporting
def test_health_report_shape(tmp_path):
    source = tmp_path / "legacy"
    make_legacy_store(source)
    dest = tmp_path / "dest"
    report = run(dest, env_for(source))
    payload = report.as_dict()
    for key in ("state", "source", "destination", "staging_path", "reason", "detail",
                "counts", "completed_at", "exit_code", "destination_created_allowed"):
        assert key in payload
    assert payload["exit_code"] == 0
    assert payload["counts"]["logical_counts_unchanged"] is True


def test_every_blocked_state_forbids_creating_the_destination():
    """The invariant behind G-8, asserted over the whole enum rather than one path."""
    for state in MigrationState:
        report = migration.MigrationReport(state=state)
        if report.exit_code != 0 or state is MigrationState.FAILED:
            assert report.destination_may_be_created is False, state


def test_strict_mode_hashes_every_file(layout):
    _source, dest, env = layout
    report = run(dest, env, strict=True)
    assert report.state is MigrationState.COMPLETED
    assert report.counts["strict_manifest"] is True
    assert report.provenance["manifest_identical"] is True
