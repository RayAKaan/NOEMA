"""Persistence for manuscripts.

One JSON file per document, written atomically (temp file → fsync → ``os.replace``), the same
way `RealityStore` writes a Reality: an interrupted save leaves the previous revision intact
rather than a half-written file that cannot be read back.

`read_only=True` refuses every write and still serves reads, so a degraded start can show the
manuscript without risking it.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from core.document import SCHEMA, DocumentError, new_document, summary_of

__all__ = ["DocumentReadOnly", "DocumentStore"]


class DocumentReadOnly(RuntimeError):
    """Raised on any write attempt against a read-only store."""


class DocumentStore:
    def __init__(self, root: str | Path, *, read_only: bool = False) -> None:
        self.root = Path(root) / "documents"
        self.read_only = bool(read_only)
        if not self.read_only:
            self.root.mkdir(parents=True, exist_ok=True)

    # -- paths --------------------------------------------------------------- #
    def _path(self, document_id: str) -> Path:
        if not document_id or "/" in document_id or "\\" in document_id or document_id.startswith("."):
            raise DocumentError("DOCUMENT_BAD_ID", f"{document_id!r} is not a document id")
        return self.root / f"{document_id}.json"

    # -- read ---------------------------------------------------------------- #
    def get(self, document_id: str) -> dict[str, Any]:
        path = self._path(document_id)
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise KeyError(document_id) from None
        document: dict[str, Any] = json.loads(raw)
        if document.get("schema") != SCHEMA:
            raise DocumentError(
                "DOCUMENT_SCHEMA",
                f"document {document_id} has schema {document.get('schema')!r}, "
                f"this build writes {SCHEMA!r}")
        return document

    def list(self, conversation_id: str | None = None) -> list[dict[str, Any]]:
        if not self.root.exists():
            return []
        summaries: list[dict[str, Any]] = []
        for path in sorted(self.root.glob("*.json")):
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                # A file that cannot be read is reported as a broken entry, not hidden — the
                # user should be able to see that something is wrong with their manuscript.
                summaries.append({"document_id": path.stem, "unreadable": True})
                continue
            if conversation_id and document.get("conversation_id") != conversation_id:
                continue
            summaries.append(summary_of(document))
        summaries.sort(key=lambda item: item.get("updated_at") or 0, reverse=True)
        return summaries

    # -- write --------------------------------------------------------------- #
    def _refuse_write(self) -> None:
        if self.read_only:
            raise DocumentReadOnly("the store is open read-only; nothing was written")

    def create(self, *, conversation_id: str, title: str, now: float,
               document_id: str | None = None) -> dict[str, Any]:
        self._refuse_write()
        document = new_document(document_id=document_id, conversation_id=conversation_id,
                                title=title, now=now)
        if self._path(document["document_id"]).exists():
            raise DocumentError("DOCUMENT_EXISTS",
                                f"document {document['document_id']} already exists")
        return self.save(document)

    def save(self, document: dict[str, Any]) -> dict[str, Any]:
        """Write the document atomically. Returns the document unchanged."""
        self._refuse_write()
        if document.get("schema") != SCHEMA:
            raise DocumentError("DOCUMENT_SCHEMA", "refusing to write an unknown schema")
        target = self._path(str(document.get("document_id")))
        text = json.dumps(document, indent=2, sort_keys=True)

        handle_fd, tmp_name = tempfile.mkstemp(dir=str(self.root), suffix=".tmp")
        try:
            with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
        return document
