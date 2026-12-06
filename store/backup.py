"""Phase 1.15 — backup and restore of a store, with the checksum that makes it a backup.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.15 ("documented store
location, backup and restore; a second machine can read a copied store").

Design decisions worth knowing:

1. **The SQLite index is copied with the SQLite backup API, not with `shutil.copy`.** Copying a
   database file that has a WAL is copying a torn state; the backup API is the supported way to
   get a consistent snapshot while the server runs.
2. **Every artifact is recorded with a SHA-256 in a manifest.** A restore that cannot prove its
   bytes are the bytes it recorded is not a restore; it is a copy with extra steps.
3. **Restore refuses a non-empty destination unless forced.** Overwriting a store by accident is
   the one unrecoverable mistake in this file, so it needs an explicit word.
4. **The manifest is written last.** A backup interrupted midway therefore has no manifest and
   is refused by `verify` rather than half-restored.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.errors import NoemaError

MANIFEST_NAME = "noema-backup.json"
DB_NAME = "index.sqlite3"
REALITIES_DIR = "realities"


class BackupError(NoemaError):
    code = "BACKUP_FAILED"


class RestoreRefused(NoemaError):
    code = "RESTORE_REFUSED"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_files(store: Path) -> list[Path]:
    """The index plus any sidecar SQLite may have created. `-wal`/`-shm` are not copied: the
    backup API folds them into the destination already."""
    db = store / DB_NAME
    return [db] if db.exists() else []


def backup(store_dir: str | Path, dest: str | Path, *, note: str = "") -> dict[str, Any]:
    """Write a consistent, checksummed snapshot of `store_dir` into `dest`."""
    store, target = Path(store_dir), Path(dest)
    if not store.exists():
        raise BackupError(f"no store at {store}")
    if target.exists() and any(target.iterdir()):
        raise RestoreRefused(f"{target} is not empty; refusing to mix two stores")
    target.mkdir(parents=True, exist_ok=True)

    files: list[dict[str, Any]] = []

    db = store / DB_NAME
    if db.exists():
        # Consistent snapshot even while the server runs.
        src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            out = sqlite3.connect(target / DB_NAME)
            try:
                src.backup(out)
            finally:
                out.close()
        finally:
            src.close()
        files.append({"path": DB_NAME, "sha256": _sha256(target / DB_NAME),
                      "bytes": (target / DB_NAME).stat().st_size})

    realities = store / REALITIES_DIR
    if realities.exists():
        (target / REALITIES_DIR).mkdir(parents=True, exist_ok=True)
        for item in sorted(realities.rglob("*")):
            if not item.is_file():
                continue
            relative = item.relative_to(store)
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, destination)
            files.append({"path": str(relative), "sha256": _sha256(destination),
                          "bytes": destination.stat().st_size})

    manifest = {
        "format": 1,
        "created_at": time.time(),
        "source": str(store.resolve()),
        "note": note,
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "files": files,
    }
    # Written last: an interrupted backup has no manifest, and `verify` refuses it.
    (target / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return manifest


def read_manifest(directory: str | Path) -> dict[str, Any]:
    path = Path(directory) / MANIFEST_NAME
    if not path.exists():
        raise BackupError(f"{directory} is not a NOEMA backup: no {MANIFEST_NAME}")
    return json.loads(path.read_text(encoding='utf-8'))


def verify(directory: str | Path) -> dict[str, Any]:
    """Check every recorded digest. Returns the manifest; raises on the first mismatch."""
    root = Path(directory)
    manifest = read_manifest(root)
    problems: list[str] = []
    for entry in manifest["files"]:
        path = root / entry["path"]
        if not path.exists():
            problems.append(f"missing: {entry['path']}")
            continue
        if _sha256(path) != entry["sha256"]:
            problems.append(f"checksum mismatch: {entry['path']}")
    if problems:
        raise BackupError("backup verification failed", problems=problems)
    return manifest


def restore(directory: str | Path, store_dir: str | Path, *, force: bool = False) -> dict[str, Any]:
    """Verify, then copy into place. Never on top of an existing store without `force`."""
    source, target = Path(directory), Path(store_dir)
    manifest = verify(source)
    if target.exists() and any(target.iterdir()) and not force:
        raise RestoreRefused(
            f"{target} already has files; pass force=True (or restore elsewhere) rather than "
            "overwriting a store"
        )
    target.mkdir(parents=True, exist_ok=True)
    for entry in manifest["files"]:
        destination = target / entry["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / entry["path"], destination)
        if _sha256(destination) != entry["sha256"]:  # pragma: no cover - disk corruption
            raise BackupError(f"restored bytes do not match {entry['path']}")
    return manifest
