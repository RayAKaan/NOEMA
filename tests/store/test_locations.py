"""Phase 1.12 T1/T2: store path resolution, destination identity, creation policy.

Spec: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §11.3, §12.1, §11.10.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from store.locations import (
    MARKER_NAME,
    DestinationClass,
    StoreDirUnavailable,
    classify_destination,
    ensure_store_dir,
    is_synced_path,
    marker_payload,
    read_marker,
    resolve_store_dir,
    store_dir_warnings,
    write_marker,
)


# --------------------------------------------------------------------- resolve
def test_env_override_wins_over_every_platform_default():
    resolved = resolve_store_dir(env={"NOEMA_STORE_DIR": "/srv/noema"},
                                 platform="linux", home=Path("/home/x"))
    assert resolved.path == Path("/srv/noema")
    assert resolved.source == "env"


def test_blank_env_override_is_not_a_path():
    """An empty variable is a missing variable, not a request for the empty path."""
    resolved = resolve_store_dir(env={"NOEMA_STORE_DIR": "   "}, platform="linux",
                                 home=Path("/home/x"))
    assert resolved.path == Path("/home/x/.local/share/noema")
    assert resolved.source == "default"


def test_xdg_data_home_is_honoured():
    resolved = resolve_store_dir(env={"XDG_DATA_HOME": "/xdg"}, platform="linux",
                                 home=Path("/home/x"))
    assert resolved.path == Path("/xdg/noema")


def test_linux_default_is_not_a_temp_directory():
    """The bug this phase exists to fix: the old default was /tmp/noema-store."""
    resolved = resolve_store_dir(env={}, platform="linux", home=Path("/home/x"))
    assert "/tmp" not in str(resolved.path)
    assert resolved.path == Path("/home/x/.local/share/noema")


def test_darwin_default():
    resolved = resolve_store_dir(env={}, platform="darwin", home=Path("/Users/x"))
    assert resolved.path == Path("/Users/x/Library/Application Support/NOEMA")


def test_windows_default_uses_localappdata():
    resolved = resolve_store_dir(env={"LOCALAPPDATA": r"C:\Users\x\AppData\Local"},
                                 platform="win32", home=Path("/nope"))
    assert resolved.path == Path(r"C:\Users\x\AppData\Local") / "NOEMA"


def test_windows_without_localappdata_refuses_rather_than_guessing():
    with pytest.raises(StoreDirUnavailable) as excinfo:
        resolve_store_dir(env={}, platform="win32", home=Path("/nope"))
    assert excinfo.value.code == "STORE_DIR_UNAVAILABLE"
    assert "NOEMA_STORE_DIR" in excinfo.value.detail


# ----------------------------------------------------------------- classify
def test_absent_destination(tmp_path):
    assert classify_destination(tmp_path / "nothing") is DestinationClass.ABSENT


def test_empty_directory_is_a_candidate_for_promotion(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert classify_destination(empty) is DestinationClass.EMPTY
    assert DestinationClass.EMPTY.is_migratable_destination


def test_our_fresh_store_is_recognised(tmp_path):
    root = tmp_path / "store"
    ensure_store_dir(root)
    assert classify_destination(root) is DestinationClass.OURS_FRESH
    assert DestinationClass.OURS_FRESH.holds_our_data
    assert not DestinationClass.OURS_FRESH.is_migratable_destination


def test_completed_migration_marker_is_recognised(tmp_path):
    root = tmp_path / "store"
    root.mkdir()
    write_marker(root, marker_payload(origin="migrated",
                                      migration={"state": "completed", "source": "/x"}))
    assert classify_destination(root) is DestinationClass.OURS_MIGRATED


def test_interrupted_marker_is_corrupt_not_ours(tmp_path):
    """`migrated` without `completed` cannot be produced by this build's protocol."""
    root = tmp_path / "store"
    root.mkdir()
    write_marker(root, marker_payload(origin="migrated", migration={"state": "staged"}))
    assert classify_destination(root) is DestinationClass.CORRUPT_MARKER


def test_unparseable_marker_is_corrupt(tmp_path):
    root = tmp_path / "store"
    root.mkdir()
    (root / MARKER_NAME).write_text("{not json")
    assert classify_destination(root) is DestinationClass.CORRUPT_MARKER


def test_legacy_store_is_user_data(tmp_path):
    root = tmp_path / "old"
    (root / "realities").mkdir(parents=True)
    (root / "index.sqlite3").write_bytes(b"")
    assert classify_destination(root) is DestinationClass.LEGACY_STYLE
    assert DestinationClass.LEGACY_STYLE.holds_foreign_data


def test_legacy_store_recognised_by_record_files_alone(tmp_path):
    root = tmp_path / "old"
    (root / "realities").mkdir(parents=True)
    (root / "realities" / "r_1.json").write_text("{}")
    assert classify_destination(root) is DestinationClass.LEGACY_STYLE


def test_foreign_files_are_unknown_content(tmp_path):
    root = tmp_path / "theirs"
    root.mkdir()
    (root / "notes.txt").write_text("someone's work")
    assert classify_destination(root) is DestinationClass.UNKNOWN_CONTENT


def test_a_file_where_a_store_should_be_is_unknown_content(tmp_path):
    target = tmp_path / "store"
    target.write_text("i am a file")
    assert classify_destination(target) is DestinationClass.UNKNOWN_CONTENT


def test_classification_never_writes(tmp_path):
    root = tmp_path / "store"
    before = sorted(p.name for p in tmp_path.iterdir())
    classify_destination(root)
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    assert not root.exists()


# ------------------------------------------------------------------- markers
def test_marker_round_trip(tmp_path):
    root = tmp_path / "store"
    root.mkdir()
    payload = marker_payload(origin="fresh", now=1.0)
    write_marker(root, payload)
    assert read_marker(root) == payload
    assert json.loads((root / MARKER_NAME).read_text(encoding='utf-8'))["origin"] == "fresh"


def test_read_marker_returns_none_when_absent(tmp_path):
    assert read_marker(tmp_path) is None


def test_marker_rejects_an_unknown_origin():
    with pytest.raises(ValueError):
        marker_payload(origin="borrowed")


def test_ensure_store_dir_is_idempotent_and_keeps_the_first_marker(tmp_path):
    root = tmp_path / "store"
    assert ensure_store_dir(root, now=1.0) is True
    first = read_marker(root)
    assert ensure_store_dir(root, now=2.0) is False
    assert read_marker(root) == first


# ------------------------------------------------------------------- warnings
def test_cloud_synced_paths_warn_without_refusing():
    assert is_synced_path("/Users/x/OneDrive/NOEMA")
    assert "onedrive_synced_path" in store_dir_warnings("/Users/x/OneDrive/NOEMA")
    assert store_dir_warnings("/Users/x/.local/share/noema") == []
