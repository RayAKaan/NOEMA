"""Where a store lives, and how we know what is already there.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §11.3, §12.1.

Design decisions worth knowing:

1. **No silent ephemeral fallback.** The store used to default to `/tmp/noema-store`, so the
   product forgot everything on the next boot of the machine and nothing said so. A path that
   cannot be used is now a typed `StoreDirUnavailable`, never a quiet downgrade to a temp
   directory. A product whose persistence is optional is not a persistence product.
2. **A store identifies itself.** Every store this build creates carries `.noema-store.json`
   with an `origin`. Without it, the only way to tell "an empty directory we are about to
   fill" from "the user's data, mid-write" is a heuristic on file names — and a heuristic
   that guesses wrong deletes a user's work. Classification is therefore by observation of a
   marker this build wrote, with the legacy shape detected explicitly as *user data*.
3. **Classification never writes.** `classify_destination` is read-only. That is what makes
   it safe to call before deciding whether the destination may be created at all (§11.10):
   the answer to "may I create this?" cannot itself create it.
4. **A marker is fsynced before the directory is renamed into place.** The completion marker
   exists before the destination does (§11.6), so no directory can ever read as "migrated"
   without having been through validation, and none can exist at all without one.
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

from core.errors import NoemaError


MARKER_NAME = ".noema-store.json"

#: Directory names whose presence means "a cloud client may be syncing this mid-write".
_SYNCED_SEGMENTS = frozenset({"onedrive", "dropbox", "google drive", "googledrive", "icloud drive"})


class StoreDirUnavailable(NoemaError):
    """The resolved store directory cannot be used, and there is no safe fallback.

    Carries the path and the OS reason: a message that says only "cannot open store" sends
    the operator looking in the wrong place.
    """

    code = "STORE_DIR_UNAVAILABLE"


class DestinationClass(str, Enum):
    """What is at the destination path. Seven observations, no heuristics beyond a marker."""

    ABSENT = "absent"                    # path does not exist
    EMPTY = "empty"                      # exists, is a directory, contains nothing
    OURS_FRESH = "ours_fresh"            # marker: origin "fresh"
    OURS_MIGRATED = "ours_migrated"      # marker: origin "migrated", migration.state completed
    CORRUPT_MARKER = "corrupt_marker"    # marker present but unreadable/unknown/interrupted
    LEGACY_STYLE = "legacy_style"        # no marker, but index.sqlite3 or realities/*.json
    UNKNOWN_CONTENT = "unknown_content"  # anything else: foreign files, or not a directory

    @property
    def is_migratable_destination(self) -> bool:
        """True only for the two states a promotion may replace (§11.5 precondition 1)."""
        return self in (DestinationClass.ABSENT, DestinationClass.EMPTY)

    @property
    def holds_our_data(self) -> bool:
        return self in (DestinationClass.OURS_FRESH, DestinationClass.OURS_MIGRATED)

    @property
    def holds_foreign_data(self) -> bool:
        return self in (DestinationClass.LEGACY_STYLE, DestinationClass.UNKNOWN_CONTENT,
                        DestinationClass.CORRUPT_MARKER)


@dataclass(frozen=True)
class ResolvedStoreDir:
    """The path, where it came from, and whether the caller may create it.

    `source` is one of the three values the health payload publishes (§11.8):
    ``env``, ``default``, or ``legacy_readonly`` (degraded mode, §11.10).
    """

    path: Path
    source: str


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
def resolve_store_dir(env: Mapping[str, str] | None = None,
                      platform: str | None = None,
                      home: Path | None = None) -> ResolvedStoreDir:
    """Pick the store path, or raise. Pure: no I/O, no directory is created here.

    The environmental override wins because it is the documented way to run a second
    instance or a test against a throwaway directory.
    """
    environ = os.environ if env is None else env
    plat = sys.platform if platform is None else platform
    if home is not None:
        base = Path(home)
    else:
        # `HOME` comes from the same mapping as every other setting: a caller that supplies an
        # environment expects the resolution to be a pure function of it, and a test that
        # redirects HOME must not silently write to the real user's home directory.
        base = Path(environ["HOME"]) if environ.get("HOME") else Path.home()

    override = (environ.get("NOEMA_STORE_DIR") or "").strip()
    if override:
        return ResolvedStoreDir(path=Path(override).expanduser(), source="env")

    if plat.startswith("win"):
        local = (environ.get("LOCALAPPDATA") or "").strip()
        if not local:
            raise StoreDirUnavailable(
                "LOCALAPPDATA is not set, so there is no per-user data directory; "
                "set NOEMA_STORE_DIR to choose one",
                platform=plat)
        return ResolvedStoreDir(path=Path(local) / "NOEMA", source="default")

    if plat == "darwin":
        return ResolvedStoreDir(path=base / "Library" / "Application Support" / "NOEMA",
                                source="default")

    xdg = (environ.get("XDG_DATA_HOME") or "").strip()
    if xdg:
        return ResolvedStoreDir(path=Path(xdg).expanduser() / "noema", source="default")
    return ResolvedStoreDir(path=base / ".local" / "share" / "noema", source="default")


def legacy_source_dir(env: Mapping[str, str] | None = None) -> Path:
    """The pre-1.12 default location, which is where an existing store would be.

    Kept as its own function because it is the *source* of a migration and the *never*
    destination of one; conflating the two is exactly the v2 defect.
    """
    environ = os.environ if env is None else env
    return Path((environ.get("NOEMA_LEGACY_STORE_DIR") or "/tmp/noema-store")).expanduser()


# --------------------------------------------------------------------------- #
# Markers
# --------------------------------------------------------------------------- #
def marker_path(root: str | Path) -> Path:
    return Path(root) / MARKER_NAME


def read_marker(root: str | Path) -> dict[str, Any] | None:
    """The parsed marker, or ``None`` when there is none.

    A marker that exists but does not parse is *not* ``None``: the caller must be able to
    tell "no marker" from "a marker I cannot trust", because the second one means the
    directory was written by something that is not this protocol (§11.3).
    """
    path = marker_path(root)
    if not path.exists():
        return None
    with path.open() as handle:
        return json.load(handle)


def marker_payload(*, origin: str, migration: dict[str, Any] | None = None,
                   now: float | None = None,
                   version: str = "0.1.0") -> dict[str, Any]:
    if origin not in ("fresh", "migrated"):
        raise ValueError(f"unknown marker origin {origin!r}")
    payload: dict[str, Any] = {
        "schema": 1,
        "origin": origin,
        "created_at": time.time() if now is None else now,
        "created_by": f"noema/{version}",
    }
    if migration is not None:
        payload["migration"] = migration
    return payload


def write_marker(root: str | Path, payload: dict[str, Any]) -> Path:
    """Write the marker atomically and fsync it.

    Called on a staging directory *before* promotion, so the marker is already durable at
    the moment the directory takes its final name.
    """
    target = marker_path(root)
    tmp = target.with_suffix(".json.tmp")
    text = json.dumps(payload, sort_keys=True, indent=2)
    with tmp.open("w") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)
    _fsync_dir(Path(root))
    return target


def _fsync_dir(path: Path) -> None:
    """Best-effort directory fsync. POSIX honours it; Windows has no directory handle."""
    if sys.platform.startswith("win"):
        return
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- #
# Classification
# --------------------------------------------------------------------------- #
def classify_destination(root: str | Path) -> DestinationClass:
    """Observe the destination. Read-only by construction (§11.3).

    Order matters: the marker decides first, because a marker is this build's own statement
    about the directory and outranks anything inferred from file names.
    """
    path = Path(root)
    if not path.exists():
        return DestinationClass.ABSENT
    if not path.is_dir():
        # A file where a store should be is foreign content, and deleting it would be a
        # destructive guess. Refuse.
        return DestinationClass.UNKNOWN_CONTENT

    try:
        marker = read_marker(path)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return DestinationClass.CORRUPT_MARKER

    if marker is not None:
        origin = marker.get("origin")
        if origin == "fresh":
            return DestinationClass.OURS_FRESH
        if origin == "migrated":
            migration = marker.get("migration")
            if isinstance(migration, dict) and migration.get("state") == "completed":
                return DestinationClass.OURS_MIGRATED
            return DestinationClass.CORRUPT_MARKER
        return DestinationClass.CORRUPT_MARKER

    entries = [e for e in path.iterdir()]
    if not entries:
        return DestinationClass.EMPTY

    # No marker. A pre-1.12 store is recognisable by its two written artefacts and is *user
    # data*: it is never overwritten, never adopted, and never described as ours.
    if (path / "index.sqlite3").exists():
        return DestinationClass.LEGACY_STYLE
    realities = path / "realities"
    if realities.is_dir() and any(realities.glob("*.json")):
        return DestinationClass.LEGACY_STYLE
    return DestinationClass.UNKNOWN_CONTENT


def is_synced_path(root: str | Path) -> bool:
    """True when the path sits under a cloud-sync directory (§12.1 health warning)."""
    parts = [p.lower() for p in Path(root).parts]
    return any(segment in parts for segment in _SYNCED_SEGMENTS)


def ensure_store_dir(root: str | Path, *, origin: str = "fresh",
                     migration: dict[str, Any] | None = None,
                     now: float | None = None) -> bool:
    """Create the directory and its marker if it is not already a store.

    Returns True when this call created the directory. Only ever called from the paths of
    §11.10 whose "Destination created?" column says *yes*; nothing here is a policy
    decision, so a caller that has not made one must not call it.
    """
    path = Path(root)
    created = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    if not marker_path(path).exists():
        write_marker(path, marker_payload(origin=origin, migration=migration, now=now))
    return created


def store_dir_warnings(root: str | Path) -> list[str]:
    """Non-fatal advisories for the health payload. Never a refusal."""
    warnings: list[str] = []
    if is_synced_path(root):
        warnings.append("onedrive_synced_path")
    return warnings
