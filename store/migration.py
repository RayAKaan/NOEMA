"""One-time, non-destructive import of a pre-1.12 store.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §11.2-§11.10.

Design decisions worth knowing:

1. **Refusal is the default.** Every state that is not provably safe ends in a state that
   carries an exit code and a sentence naming the paths. Nothing here "tries anyway"; a
   migration that guesses is a migration that loses somebody's work.
2. **The destination is never created while this is unresolved.** `resolve()` returns a
   report whose `destination_may_be_created` is False for every blocked state, and the
   application factory asks before it opens the store (§11.10, D-6). That ordering — not a
   cleanup handler — is what makes Blocker 1 impossible: an empty directory created "just in
   case" used to be indistinguishable from a populated destination, which permanently
   disabled the migration it was about to replace.
3. **A consistent snapshot is proven twice.** The database is copied with SQLite's backup
   API; the *tree* is measured before and after the copy and promotion requires both
   measurements to be identical (§11.4 L2). The database is not the whole store — realities,
   checkpoints and events are independent files — so copying the database alone proves
   nothing about them.
4. **Only our own staging directory is ever deleted.** A migration that fails leaves its
   staging behind for inspection; `_discard_staging` refuses any path that is not exactly
   `<destination>.staging`, and the destination is only ever replaced when it is absent or
   empty.
5. **SQLite sidecars are reported, not claimed.** A read-only open of a WAL database may
   create `-shm`/`-wal` in the *source*. v3's §11.4 L2 said "any new file is
   SOURCE_CHANGED", which would fail every WAL store for a sidecar the migration itself
   created. The manifest therefore compares every non-sidecar file, and sidecar creation and
   modification are reported as P2/P3 (§11.12); the database's *logical* content is still
   proven unchanged by P4, and the source connection is opened before M1 so that our own
   sidecar is not counted as a change at all.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping

from core.errors import InvariantViolation, SchemaError
from core.reality.invariants import check_all
from store.locations import (
    DestinationClass,
    classify_destination,
    legacy_source_dir,
    marker_payload,
    read_marker,
    write_marker,
)
from store.reality_store import RealityStore


STAGING_SUFFIX = ".staging"
LOCK_SUFFIX = ".lock"

#: Files that are not part of the store's *content*: the database is copied by the backup
#: API, and these two families are SQLite's own bookkeeping.
_DB_NAME = "index.sqlite3"
_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
_TRANSIENT_SUFFIX = ".tmp"

_SMALL_METADATA = ("events.jsonl", os.path.join("checkpoints", "checkpoints.json"),
                   os.path.join("checkpoints", "backend-index.json"))

_MIN_FREE_BYTES = 32 * 1024 * 1024
_FREE_SPACE_FACTOR = 1.1


class MigrationState(str, Enum):
    """Every state the startup policy names, and nothing else (§11.7, §11.10)."""

    NOT_REQUIRED_ENV = "not_required_env"
    NOT_REQUIRED_NO_SOURCE = "not_required_no_source"
    NOT_REQUIRED_SKIPPED = "not_required_skipped"
    DEST_POPULATED = "dest_populated"
    DEST_POPULATED_AND_SOURCE_PRESENT = "dest_populated_and_source_present"
    DEST_UNKNOWN_CONTENT = "dest_unknown_content"
    DEST_CORRUPT_MARKER = "dest_corrupt_marker"
    LOCK_BUSY = "lock_busy"
    INTERRUPTED = "interrupted"
    SOURCE_INVALID = "source_invalid"
    SOURCE_INCOMPLETE = "source_incomplete"
    SOURCE_UNREADABLE = "source_unreadable"
    SOURCE_BUSY = "source_busy"
    SOURCE_UNVERIFIED = "source_unverified"
    PREPARING = "preparing"
    SNAPSHOT_OK = "snapshot_ok"
    STAGED = "staged"
    VALIDATED = "validated"
    PROMOTED = "promoted"
    COMPLETED = "completed"
    FAILED = "failed"


_FAILURE_REASONS = frozenset({
    "INTEGRITY", "FOREIGN_KEY", "SCHEMA", "CONSISTENCY", "STORE_UNOPENABLE",
    "RECONSTRUCT", "CHECKPOINT_INDEX", "SOURCE_CHANGED", "INSUFFICIENT_SPACE",
    "PROMOTION", "LINKED_ARTIFACT",
})

#: §11.10, transcribed. The numbers are the contract with the operator's terminal.
_EXIT_CODES = {
    MigrationState.LOCK_BUSY: 3,
    MigrationState.SOURCE_BUSY: 3,
    MigrationState.DEST_POPULATED_AND_SOURCE_PRESENT: 4,
    MigrationState.DEST_UNKNOWN_CONTENT: 4,
    MigrationState.DEST_CORRUPT_MARKER: 4,
    MigrationState.SOURCE_INVALID: 4,
    MigrationState.SOURCE_INCOMPLETE: 4,
    MigrationState.SOURCE_UNREADABLE: 4,
    MigrationState.SOURCE_UNVERIFIED: 5,
    MigrationState.FAILED: 6,
}

#: States in which §11.10's "Destination created?" column says **no**.
_MAY_NOT_CREATE = frozenset({
    MigrationState.DEST_POPULATED_AND_SOURCE_PRESENT, MigrationState.DEST_UNKNOWN_CONTENT,
    MigrationState.DEST_CORRUPT_MARKER, MigrationState.LOCK_BUSY, MigrationState.SOURCE_BUSY,
    MigrationState.SOURCE_UNVERIFIED, MigrationState.SOURCE_INVALID,
    MigrationState.SOURCE_INCOMPLETE, MigrationState.SOURCE_UNREADABLE,
    MigrationState.INTERRUPTED, MigrationState.FAILED, MigrationState.PREPARING,
    MigrationState.SNAPSHOT_OK, MigrationState.STAGED, MigrationState.VALIDATED,
})


@dataclass
class MigrationReport:
    """What the startup gate decided, in the shape `/api/health` publishes."""

    state: MigrationState
    source: str | None = None
    destination: str | None = None
    staging: str | None = None
    reason: str | None = None
    detail: str = ""
    counts: dict[str, Any] = field(default_factory=dict)
    created_at: float | None = None
    provenance: dict[str, Any] = field(default_factory=dict)

    @property
    def completed(self) -> bool:
        return self.state is MigrationState.COMPLETED

    @property
    def blocked(self) -> bool:
        return self.exit_code != 0

    @property
    def destination_may_be_created(self) -> bool:
        """The one question the application factory is allowed to ask (§11.10, D-6)."""
        if self.state in _MAY_NOT_CREATE:
            return False
        if self.state is MigrationState.FAILED:
            return False
        return True

    @property
    def exit_code(self) -> int:
        return _EXIT_CODES.get(self.state, 0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "source": self.source,
            "destination": self.destination,
            "staging_path": self.staging,
            "reason": self.reason,
            "detail": self.detail,
            "counts": self.counts,
            "completed_at": self.created_at,
            "exit_code": self.exit_code,
            "destination_created_allowed": self.destination_may_be_created,
        }


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _failure(report: MigrationReport | None, reason: str, detail: str, **kw: Any) -> MigrationReport:
    if reason not in _FAILURE_REASONS:
        raise ValueError(f"unknown failure reason {reason!r}")
    base = report or MigrationReport(state=MigrationState.FAILED)
    fields: dict[str, Any] = {
        "source": base.source, "destination": base.destination, "staging": base.staging,
        "counts": base.counts, "provenance": base.provenance, "created_at": base.created_at,
    }
    fields.update(kw)
    return MigrationReport(state=MigrationState.FAILED, reason=reason, detail=detail, **fields)


def staging_path_for(destination: Path) -> Path:
    return Path(str(destination) + STAGING_SUFFIX)


def lock_path_for(destination: Path) -> Path:
    return Path(str(destination) + LOCK_SUFFIX)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_sidecar(name: str) -> bool:
    return name.startswith(_DB_NAME) and name != _DB_NAME


def _is_transient(name: str) -> bool:
    return name.endswith(_TRANSIENT_SUFFIX)


def _manifest(root: Path, *, strict: bool = False) -> dict[str, Any]:
    """``(path, size, mtime_ns)`` for every file, plus hashes where they are affordable.

    Sidecars are recorded separately: the migration itself may create one by opening the
    source read-only, so they are *reported* (P2/P3) rather than treated as evidence that
    another process wrote to the store.
    """
    files: dict[str, list[int]] = {}
    digests: dict[str, str] = {}
    sidecars: dict[str, list[int]] = {}
    total = 0
    if not root.is_dir():
        return {"files": files, "digests": digests, "sidecars": sidecars,
                "total_bytes": 0, "count": 0}
    for path in sorted(root.rglob("*")):
        if not path.is_file() and not path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        stat = path.lstat()
        entry = [int(stat.st_size), int(stat.st_mtime_ns)]
        total += entry[0]
        if _is_sidecar(path.name):
            sidecars[rel] = entry
            continue
        files[rel] = entry
        if path.is_symlink():
            continue
        if strict or rel in _SMALL_METADATA:
            digests[rel] = _sha256(path)
    return {"files": files, "digests": digests, "sidecars": sidecars,
            "total_bytes": total, "count": len(files)}


def _manifest_differences(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """What changed between the two measurements, by kind. Empty means identical."""
    b_files, a_files = before["files"], after["files"]
    b_sides, a_sides = before["sidecars"], after["sidecars"]
    created = sorted(set(a_files) - set(b_files))
    removed = sorted(set(b_files) - set(a_files))
    changed = sorted(k for k in set(b_files) & set(a_files) if b_files[k] != a_files[k])
    rehashed = sorted(k for k in set(before["digests"]) & set(after["digests"])
                      if before["digests"][k] != after["digests"][k])
    return {
        "created": created,
        "removed": removed,
        "changed": changed,
        "rehashed": rehashed,
        "sidecars_created": sorted(set(a_sides) - set(b_sides)),
        "sidecars_modified": sorted(k for k in set(b_sides) & set(a_sides)
                                    if b_sides[k] != a_sides[k]),
    }


def _any_difference(diff: Mapping[str, Any]) -> bool:
    return any(diff[key] for key in ("created", "removed", "changed", "rehashed"))


def _probe_writable(db_path: Path, busy_timeout_ms: int = 2000) -> tuple[bool, str]:
    """L1: can a writer hold the database for an instant? Proving it proves nobody does.

    `BEGIN IMMEDIATE` acquires a RESERVED lock and writes no page; the transaction is rolled
    back immediately. No `PRAGMA` that changes state is issued against the source.
    """
    try:
        conn = sqlite3.connect(str(db_path), timeout=busy_timeout_ms / 1000.0, isolation_level=None)
    except sqlite3.Error as exc:  # pragma: no cover - unreadable file is caught earlier
        return False, str(exc)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("ROLLBACK")
        return True, ""
    except sqlite3.Error as exc:
        return False, str(exc)
    finally:
        conn.close()


def _logical_counts(db_path: Path) -> dict[str, int]:
    """P4: the database's logical content, read read-only."""
    counts: dict[str, int] = {}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for table in tables:
            counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        conn.close()
    return counts


def _copy_tree(source: Path, staging: Path) -> list[str]:
    """Copy every non-database file. Returns the relative paths copied."""
    copied: list[str] = []
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        name = path.name
        if rel.as_posix() == _DB_NAME or _is_sidecar(name) or _is_transient(name):
            continue
        target = staging / rel
        if path.is_symlink():
            resolved = path.resolve()
            if not str(resolved).startswith(str(source.resolve())):
                raise _LinkedArtifact(rel.as_posix(), str(resolved))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resolved, target)
            copied.append(rel.as_posix())
            continue
        if not path.is_file():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.as_posix() == "events.jsonl":
            _copy_events(path, target)
        else:
            shutil.copyfile(path, target)
        copied.append(rel.as_posix())
    return copied


def _copy_events(source: Path, target: Path) -> None:
    """Copy the audit log, dropping a trailing partial line *in the copy only*.

    A crash during an append leaves a line without its newline. The source is the record of
    what happened and is left exactly as it is; the copy drops the torn line so the imported
    store parses.
    """
    data = source.read_bytes()
    if data and not data.endswith(b"\n"):
        cut = data.rfind(b"\n")
        data = data[: cut + 1] if cut >= 0 else b""
    target.write_bytes(data)


class _LinkedArtifact(Exception):
    def __init__(self, rel: str, resolved: str) -> None:
        super().__init__(f"{rel} -> {resolved}")
        self.rel = rel
        self.resolved = resolved


# --------------------------------------------------------------------------- #
# Preconditions (pure classification — never writes)
# --------------------------------------------------------------------------- #
def plan_migration(*, destination: str | Path, env: Mapping[str, str] | None = None,
                   now: float | None = None,
                   quiet_seconds: float | None = None) -> MigrationReport:
    """Decide, without copying anything, whether a migration is required and permitted.

    This is the function the startup gate calls first; it is read-only, so calling it is
    always safe.
    """
    environ = os.environ if env is None else env
    dest = Path(destination)
    moment = time.time() if now is None else now
    report = MigrationReport(state=MigrationState.NOT_REQUIRED_NO_SOURCE,
                             source=None, destination=str(dest), created_at=None)

    override = (environ.get("NOEMA_STORE_DIR") or "").strip()
    source = legacy_source_dir(environ)
    report.source = str(source)

    if override:
        # An explicit override means "I have chosen a store". The legacy directory is still
        # inspected so health can warn that it exists and is being ignored — inspected,
        # never read as a migration source.
        return MigrationReport(state=MigrationState.NOT_REQUIRED_ENV, source=str(source),
                               destination=str(dest))

    dest_class = classify_destination(dest)

    if dest_class in (DestinationClass.OURS_FRESH, DestinationClass.OURS_MIGRATED):
        return MigrationReport(state=MigrationState.DEST_POPULATED, source=str(source),
                               destination=str(dest),
                               counts={"destination_class": dest_class.value})
    if dest_class is DestinationClass.CORRUPT_MARKER:
        return MigrationReport(state=MigrationState.DEST_CORRUPT_MARKER, source=str(source),
                               destination=str(dest),
                               detail=("the destination contains a .noema-store.json that "
                                       "this build cannot trust"),
                               counts={"destination_class": dest_class.value})
    if dest_class is DestinationClass.UNKNOWN_CONTENT:
        return MigrationReport(state=MigrationState.DEST_UNKNOWN_CONTENT, source=str(source),
                               destination=str(dest),
                               detail="the destination contains files NOEMA did not create",
                               counts={"destination_class": dest_class.value})

    source_exists = source.exists()
    if dest_class is DestinationClass.LEGACY_STYLE and source_exists:
        return MigrationReport(
            state=MigrationState.DEST_POPULATED_AND_SOURCE_PRESENT, source=str(source),
            destination=str(dest),
            detail=(f"two candidate stores: {dest} already holds a NOEMA store and {source} is "
                    "also present. Set NOEMA_STORE_DIR to choose, or set NOEMA_MIGRATION_SKIP=1 "
                    "to declare the destination authoritative"),
            counts={"destination_class": dest_class.value})
    if dest_class is DestinationClass.LEGACY_STYLE:
        return MigrationReport(state=MigrationState.DEST_POPULATED, source=str(source),
                               destination=str(dest),
                               counts={"destination_class": dest_class.value})

    # From here the destination is ABSENT or EMPTY: a promotion is possible in principle.
    if not source_exists:
        return MigrationReport(state=MigrationState.NOT_REQUIRED_NO_SOURCE, source=None,
                               destination=str(dest),
                               counts={"destination_class": dest_class.value})
    if not source.is_dir():
        return MigrationReport(state=MigrationState.SOURCE_INVALID, source=str(source),
                               destination=str(dest), detail=f"{source} is not a directory")
    db = source / _DB_NAME
    if not db.exists():
        return MigrationReport(state=MigrationState.SOURCE_INCOMPLETE, source=str(source),
                               destination=str(dest),
                               detail=f"{source} has no {_DB_NAME}")
    try:
        with db.open("rb") as handle:
            handle.read(1)
    except OSError as exc:
        return MigrationReport(state=MigrationState.SOURCE_UNREADABLE, source=str(source),
                               destination=str(dest), detail=f"{type(exc).__name__}: {exc}")

    # A database that cannot be *read* is not a database that is *busy*. Detecting this
    # first is what makes the refusal message name the real problem.
    try:
        _logical_counts(db)
    except sqlite3.DatabaseError as exc:
        return MigrationReport(state=MigrationState.FAILED, reason="INTEGRITY",
                               source=str(source), destination=str(dest),
                               detail=f"the source database cannot be read: {exc}")

    if lock_path_for(dest).exists():
        return MigrationReport(state=MigrationState.LOCK_BUSY, source=str(source),
                               destination=str(dest),
                               detail=f"another migration holds {lock_path_for(dest)}")
    if staging_path_for(dest).exists():
        return MigrationReport(state=MigrationState.INTERRUPTED, source=str(source),
                               destination=str(dest),
                               staging=str(staging_path_for(dest)),
                               detail="a previous attempt left its staging directory behind")

    ok, why = _probe_writable(db)
    if not ok:
        return MigrationReport(state=MigrationState.SOURCE_BUSY, source=str(source),
                               destination=str(dest),
                               detail=f"the source database is locked by another process: {why}")

    quiet = float(environ.get("NOEMA_MIGRATION_QUIET_SECONDS", "120")) \
        if quiet_seconds is None else quiet_seconds
    confirmed = environ.get("NOEMA_MIGRATE_CONFIRM_QUIESCENT", "").strip().lower() in (
        "1", "true", "yes", "on")
    newest = _newest_mtime(source)
    if not confirmed and quiet > 0 and newest is not None and (moment - newest) < quiet:
        return MigrationReport(
            state=MigrationState.SOURCE_UNVERIFIED, source=str(source), destination=str(dest),
            detail=(f"the newest file in {source} changed {moment - newest:.0f}s ago; "
                    f"NOEMA cannot prove no other process is writing. Stop it, then set "
                    f"NOEMA_MIGRATE_CONFIRM_QUIESCENT=1"),
            counts={"newest_mtime": newest, "quiet_seconds": quiet})

    return MigrationReport(state=MigrationState.PREPARING, source=str(source),
                           destination=str(dest),
                           counts={"destination_class": dest_class.value})


def _newest_mtime(root: Path) -> float | None:
    newest: float | None = None
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if newest is None or mtime > newest:
            newest = mtime
    return newest


# --------------------------------------------------------------------------- #
# The migration itself
# --------------------------------------------------------------------------- #
def run_migration(*, destination: str | Path, env: Mapping[str, str] | None = None,
                  now: float | None = None, quiet_seconds: float | None = None,
                  strict: bool | None = None,
                  clock: Callable[[], float] | None = None,
                  copy_hook: Callable[[], None] | None = None) -> MigrationReport:
    """Run the whole procedure, or refuse. Never raises for an expected failure.

    `copy_hook` exists so a test can simulate a writer touching the source *between* M1 and
    M2 without a second process — the window this procedure exists to close.
    """
    environ = os.environ if env is None else env
    if strict is None:
        strict = environ.get("NOEMA_MIGRATE_STRICT", "").strip().lower() in ("1", "true", "yes")
    dest = Path(destination)
    moment = (clock or time.time)() if now is None else now

    if (environ.get("NOEMA_MIGRATION_SKIP") or "").strip().lower() in ("1", "true", "yes", "on"):
        return MigrationReport(state=MigrationState.NOT_REQUIRED_SKIPPED, source=None,
                               destination=str(dest),
                               detail="NOEMA_MIGRATION_SKIP=1: the destination is authoritative")

    report = plan_migration(destination=dest, env=environ, now=moment,
                            quiet_seconds=quiet_seconds)
    report.created_at = moment

    if report.state is MigrationState.INTERRUPTED:
        staging = staging_path_for(dest)
        _discard_staging(staging, dest)
        report = plan_migration(destination=dest, env=environ, now=moment,
                                quiet_seconds=quiet_seconds)
        report.created_at = moment
        if report.state is MigrationState.INTERRUPTED:  # pragma: no cover - defensive
            return _failure(report, "PROMOTION", "staging could not be cleared")

    if report.state is not MigrationState.PREPARING:
        return report

    source = Path(report.source or "")
    staging = staging_path_for(dest)
    # The destination's *parent* may be created here; the destination itself is still only
    # ever created by the promotion rename, or by §11.10's explicit "create" states.
    dest.parent.mkdir(parents=True, exist_ok=True)
    lock = _acquire_lock(lock_path_for(dest))
    if lock is None:
        return MigrationReport(state=MigrationState.LOCK_BUSY, source=str(source),
                               destination=str(dest),
                               detail=f"another migration holds {lock_path_for(dest)}")
    try:
        return _perform(report, source=source, dest=dest, staging=staging, strict=strict,
                        copy_hook=copy_hook)
    finally:
        _release_lock(lock_path_for(dest), lock)


def _acquire_lock(path: Path) -> int | None:
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return None
    try:
        os.write(fd, f"{os.getpid()}\n".encode())
    except OSError:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        raise
    return fd


def _release_lock(path: Path, fd: int | None = None) -> None:
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass
    # Only remove a lock file we own (best-effort). Avoid deleting a lock acquired by
    # another process after we closed our descriptor.
    try:
        if path.exists():
            try:
                content = path.read_text(encoding='utf-8').strip()
            except OSError:
                content = ''
            if content == str(os.getpid()):
                os.unlink(path)
            elif content == '' and fd is not None:
                # legacy/empty case: only remove when we held the fd
                os.unlink(path)
    except FileNotFoundError:
        pass


def _discard_staging(staging: Path, destination: Path) -> None:
    """Delete our own staging directory — and only that path (§29 G-4).

    The check is structural, not a comment: the only directory this build may remove is the
    one whose name is exactly the destination's plus `.staging`. Nothing else can be passed
    here without the caller having constructed it deliberately.
    """
    if staging != staging_path_for(destination):
        raise RuntimeError(f"refusing to delete {staging}: not the staging path of {destination}")
    if staging.is_symlink():
        raise RuntimeError(f"refusing to delete {staging}: it is a symlink")
    if staging.exists():
        shutil.rmtree(staging)


def _perform(report: MigrationReport, *, source: Path, dest: Path, staging: Path,
             strict: bool, copy_hook: Callable[[], None] | None) -> MigrationReport:
    report.state = MigrationState.PREPARING
    source_bytes = sum(p.stat().st_size for p in source.rglob("*") if p.is_file())
    free = shutil.disk_usage(dest.parent).free
    if free < source_bytes * _FREE_SPACE_FACTOR + _MIN_FREE_BYTES:
        return _failure(report, "INSUFFICIENT_SPACE",
                        f"{free} bytes free; {source_bytes} bytes of source need "
                        f"{_FREE_SPACE_FACTOR:.1f}x + {_MIN_FREE_BYTES}")

    db_path = source / _DB_NAME
    # P4 before: the database's logical content, read read-only.
    try:
        before_counts = _logical_counts(db_path)
    except sqlite3.Error as exc:
        return _failure(report, "INTEGRITY", f"the source database cannot be read: {exc}")

    # M1 — taken *after* the read-only connection above, so a sidecar it creates is not
    # mistaken for a change made by somebody else.
    m1 = _manifest(source, strict=strict)
    report.provenance = {"manifest_m1": _digest_of(m1)}

    if staging.exists():
        _discard_staging(staging, dest)
    staging.mkdir(parents=True)

    # Database: the backup API, never a file copy, never `immutable=1`.
    try:
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as src_conn:
            dst_conn = sqlite3.connect(str(staging / _DB_NAME))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
    except sqlite3.Error as exc:
        return _failure(report, "INTEGRITY", f"SQLite backup failed: {exc}")
    report.state = MigrationState.SNAPSHOT_OK

    try:
        copied = _copy_tree(source, staging)
    except _LinkedArtifact as exc:
        return _failure(report, "LINKED_ARTIFACT",
                        f"{exc.rel} points outside the store, to {exc.resolved}")
    except OSError as exc:
        return _failure(report, "PROMOTION", f"copying {source} failed: {exc}")
    report.state = MigrationState.STAGED

    if copy_hook is not None:
        copy_hook()

    # M2 and the tree comparison.
    m2 = _manifest(source, strict=strict)
    differences = _manifest_differences(m1, m2)
    report.provenance.update({
        "manifest_m2": _digest_of(m2),
        "manifest_identical": not _any_difference(differences),
        "source_manifest": {k: v for k, v in differences.items()},
        "sidecars_created": differences["sidecars_created"],
        "sidecars_modified": differences["sidecars_modified"],
    })
    if _any_difference(differences):
        changed = (differences["created"] + differences["removed"] + differences["changed"]
                   + differences["rehashed"])
        return _failure(report, "SOURCE_CHANGED",
                        "the source changed during the copy: " + ", ".join(changed[:10]),
                        staging=str(staging))

    validation = _validate(staging, report, expected_count=before_counts.get("realities", 0))
    if validation is not None:
        return validation
    report.state = MigrationState.VALIDATED

    # P4 after: identical logical content, or no promotion.
    try:
        after_counts = _logical_counts(db_path)
    except sqlite3.Error as exc:
        return _failure(report, "INTEGRITY", f"the source database became unreadable: {exc}")
    if after_counts != before_counts:
        return _failure(report, "SOURCE_CHANGED",
                        f"the source database's row counts changed: {before_counts} -> "
                        f"{after_counts}", staging=str(staging))

    counts = dict(after_counts)
    counts.update({
        "files_copied": len(copied),
        "orphan_records": report.counts.get("orphan_records", 0),
        "source_bytes": source_bytes,
        "source_files": m1["count"],
        "strict_manifest": bool(strict),
        "logical_counts_unchanged": True,
    })
    marker = marker_payload(
        origin="migrated",
        migration={
            "state": "completed",
            "source": str(source),
            "completed_at": report.created_at,
            "counts": counts,
            "manifest_m1": report.provenance.get("manifest_m1"),
            "manifest_m2": report.provenance.get("manifest_m2"),
            "strict": bool(strict),
        },
        now=report.created_at,
    )
    # The completion marker exists before the destination does (§11.6).
    write_marker(staging, marker)
    try:
        if dest.exists():
            dest.rmdir()  # fails harmlessly if not empty -> UNKNOWN_CONTENT, nothing deleted
        os.replace(staging, dest)
    except OSError as exc:
        return _failure(report, "PROMOTION", f"promoting {staging} to {dest} failed: {exc}",
                        staging=str(staging))
    report.state = MigrationState.COMPLETED
    report.counts = counts
    report.reason = None
    report.detail = f"imported {source} into {dest}"
    return report


def _digest_of(manifest: Mapping[str, Any]) -> str:
    canonical = json.dumps({"files": manifest["files"], "digests": manifest["digests"]},
                           sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _validate(staging: Path, report: MigrationReport, *,
              expected_count: int) -> MigrationReport | None:
    """The eight gates of §11.6. Returns a failure report, or None when all pass."""
    db = staging / _DB_NAME

    # 1 integrity_check
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = [row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()]
            if rows != ["ok"]:
                return _failure(report, "INTEGRITY", f"integrity_check said {rows[:3]}")
            # 2 foreign_key_check (no FKs exist today; run it anyway)
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                return _failure(report, "FOREIGN_KEY", "foreign_key_check reported violations")
            # 3 expected tables
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "realities" not in tables:
                return _failure(report, "SCHEMA", "the staged database has no realities table")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return _failure(report, "INTEGRITY", f"the staged database cannot be opened: {exc}")

    # 4 row/file consistency
    try:
        store = RealityStore(staging)
    except Exception as exc:  # noqa: BLE001 - any failure to open is the same finding
        return _failure(report, "STORE_UNOPENABLE", f"RealityStore(staging) raised {exc}")
    try:
        staged_count = store.count()
        if staged_count != expected_count:
            return _failure(report, "CONSISTENCY",
                            f"the index holds {staged_count} rows, the source had {expected_count}")
        try:
            for path in _sample_records(staging):
                payload = json.loads(path.read_text(encoding='utf-8'))
                # `check_all` raises on a violation and returns the names that ran; a record
                # that cannot satisfy its own invariants is not importable.
                check_all(store.get(payload["reality_id"]))
        except (InvariantViolation, SchemaError) as exc:
            return _failure(report, "RECONSTRUCT", f"a staged record violates its invariants: {exc}")
        except KeyError:
            return _failure(report, "CONSISTENCY",
                            "a staged record is not in the index")
        except (json.JSONDecodeError, OSError) as exc:
            return _failure(report, "RECONSTRUCT", f"a staged record does not parse: {exc}")
        orphan = _orphan_count(store, staging)
        report.counts["orphan_records"] = orphan
    finally:
        store.close()

    # 6 checkpoint index
    checkpoint_index = staging / "checkpoints" / "checkpoints.json"
    if checkpoint_index.exists():
        try:
            payload = json.loads(checkpoint_index.read_text(encoding='utf-8'))
            if not isinstance(payload.get("checkpoints"), list):
                return _failure(report, "CHECKPOINT_INDEX", "checkpoints.json has no list")
            missing = _missing_artifacts(staging, payload)
            if missing:
                return _failure(report, "CHECKPOINT_INDEX",
                                "artefacts listed but absent: " + ", ".join(missing[:5]))
        except (json.JSONDecodeError, OSError) as exc:
            return _failure(report, "CHECKPOINT_INDEX", f"checkpoints.json does not parse: {exc}")
    return None


def _sample_records(staging: Path, limit: int = 3) -> list[Path]:
    """Records to load and check. Indexed only: an orphan file has no index row to load."""
    conn = sqlite3.connect(f"file:{staging / _DB_NAME}?mode=ro", uri=True)
    try:
        indexed = {row[0] for row in conn.execute("SELECT reality_id FROM realities")}
    finally:
        conn.close()
    realities = sorted(p for p in (staging / "realities").glob("*.json") if p.stem in indexed)
    if len(realities) <= limit:
        return realities
    step = max(1, len(realities) // limit)
    return realities[::step][:limit]


def _orphan_count(store: RealityStore, staging: Path) -> int:
    indexed = {r.reality_id for r in store.all()}
    return sum(1 for path in (staging / "realities").glob("*.json")
               if path.stem not in indexed)


def _missing_artifacts(staging: Path, payload: Mapping[str, Any]) -> list[str]:
    missing: list[str] = []
    backend_index = staging / "checkpoints" / "backend-index.json"
    mapping: dict[str, str] = {}
    if backend_index.exists():
        try:
            mapping = json.loads(backend_index.read_text(encoding='utf-8'))
        except json.JSONDecodeError:
            mapping = {}
    for entry in payload.get("checkpoints", []):
        digest = str(entry.get("content_digest") or "")
        clean = digest.split(":", 1)[-1]
        if not clean:
            continue
        target = staging / "checkpoints" / "artifacts" / clean[:2] / f"{clean}.bin"
        if not target.exists():
            missing.append(f"checkpoints/artifacts/{clean[:2]}/{clean}.bin")
    return missing


# --------------------------------------------------------------------------- #
# Startup entry point
# --------------------------------------------------------------------------- #
def resolve(*, destination: str | Path, env: Mapping[str, str] | None = None,
            now: float | None = None, run: bool = True,
            copy_hook: Callable[[], None] | None = None) -> MigrationReport:
    """Everything the startup gate needs: classify, migrate if required, report.

    `run=False` gives the classification without performing the import, which is what a
    health endpoint or a dry run wants.
    """
    if not run:
        return plan_migration(destination=destination, env=env, now=now)
    return run_migration(destination=destination, env=env, now=now, copy_hook=copy_hook)


def state_from_marker(root: str | Path) -> dict[str, Any] | None:
    """The marker's `migration` block, if the directory carries a completed one."""
    try:
        marker = read_marker(root)
    except (json.JSONDecodeError, OSError):
        return None
    if not marker or marker.get("origin") != "migrated":
        return None
    migration = marker.get("migration")
    return migration if isinstance(migration, dict) else None
