"""Conversation listing, naming and soft deletion.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §13.

Design decisions worth knowing:

1. **A conversation is not a table.** It exists iff at least one Reality carries its
   `conversation_id`; forks and continuations inherit the id at creation [A-repo], so the
   grouping key already exists and inventing a second one would create two answers to "what
   conversations are there?". `conversation_meta` therefore holds *only* what a Reality
   cannot: a user title, and a hidden flag.
2. **Every listing is driven from `realities`.** Metadata without realities is invisible by
   construction, not by a foreign key — SQLite cannot express that constraint here, so the
   query order is the integrity rule.
3. **Titles are derived from prompt token ids, never from `content.text`.** `text` is
   `decode(generated_ids)` [A-repo]; using it would title a conversation with the model's
   answer instead of the user's question. A record with no prompt ids gets an honest
   `unavailable`, never a plausible-looking guess.
4. **Listing never fails because a tokenizer is missing.** A decode failure degrades that one
   row's title; a list that 500s because the adapter is not loaded is unusable exactly when
   the user needs it.
5. **Deleting hides.** Immutability is the product's audit claim: `hidden_at` is set, no
   record is removed, and a hidden conversation stays retrievable by id so a mis-hide cannot
   strand data (§D-1).
"""
from __future__ import annotations

import builtins
import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DB_NAME = "index.sqlite3"
TITLE_LIMIT = 72

_DDL = """
CREATE TABLE IF NOT EXISTS conversation_meta (
  conversation_id TEXT PRIMARY KEY,
  title           TEXT,
  title_set_at    REAL,
  hidden_at       REAL,
  created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_meta_hidden ON conversation_meta(hidden_at);
"""

Decoder = Callable[[Sequence[int]], str]


class ConversationStore:
    """Conversation reads and the four mutations this phase allows.

    `decode` is the adapter's detokeniser, injected rather than imported: the store layer has
    no business knowing which model is loaded, and a test can pass a stub.
    """

    def __init__(self, root: str | Path, *, decode: Decoder | None = None,
                 clock: Callable[[], float] | None = None,
                 read_only: bool = False) -> None:
        self.root = Path(root)
        self.read_only = bool(read_only)
        self.db_path = self.root / DB_NAME
        if self.read_only:
            # Degraded startup (§11.10): the legacy store is shown, never altered. The
            # metadata table may not exist there, and creating it would be a write.
            self._db = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True,
                                       check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._has_meta = self._table_exists("conversation_meta")
        else:
            self.root.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.db_path, check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._db.executescript(_DDL)
            self._db.commit()
            self._has_meta = True
        self.decode = decode
        self.clock = clock or time.time

    def close(self) -> None:
        self._db.close()

    def _table_exists(self, name: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (name,)).fetchone()
        return row is not None

    # -- metadata ------------------------------------------------------------ #
    def ensure_meta(self, conversation_id: str, *, now: float | None = None) -> None:
        """Create the metadata row if it is missing. Idempotent, so a race is harmless."""
        moment = self.clock() if now is None else now
        self._db.execute(
            "INSERT INTO conversation_meta (conversation_id, created_at) VALUES (?, ?) "
            "ON CONFLICT(conversation_id) DO NOTHING", (conversation_id, moment))
        self._db.commit()

    def set_title(self, conversation_id: str, title: str, *, now: float | None = None) -> None:
        """A user title wins permanently; derivation is never consulted afterwards."""
        moment = self.clock() if now is None else now
        self.ensure_meta(conversation_id, now=moment)
        self._db.execute(
            "UPDATE conversation_meta SET title = ?, title_set_at = ? WHERE conversation_id = ?",
            (title, moment, conversation_id))
        self._db.commit()

    def hide(self, conversation_id: str, *, now: float | None = None) -> bool:
        """Soft delete. Returns False when it was already hidden (idempotent by construction)."""
        moment = self.clock() if now is None else now
        self.ensure_meta(conversation_id, now=moment)
        cursor = self._db.execute(
            "UPDATE conversation_meta SET hidden_at = ? "
            "WHERE conversation_id = ? AND hidden_at IS NULL", (moment, conversation_id))
        self._db.commit()
        return cursor.rowcount == 1

    def unhide(self, conversation_id: str) -> bool:
        cursor = self._db.execute(
            "UPDATE conversation_meta SET hidden_at = NULL WHERE conversation_id = ? "
            "AND hidden_at IS NOT NULL", (conversation_id,))
        self._db.commit()
        return cursor.rowcount == 1

    def meta(self, conversation_id: str) -> dict[str, Any]:
        if not self._has_meta:
            return {"title": None, "title_set_at": None, "hidden_at": None}
        row = self._db.execute(
            "SELECT title, title_set_at, hidden_at FROM conversation_meta "
            "WHERE conversation_id = ?", (conversation_id,)).fetchone()
        if row is None:
            return {"title": None, "title_set_at": None, "hidden_at": None}
        return {"title": row["title"], "title_set_at": row["title_set_at"],
                "hidden_at": row["hidden_at"]}

    # -- reads --------------------------------------------------------------- #
    def list(self, *, include_hidden: bool = False, limit: int = 200,
             offset: int = 0) -> list[ConversationSummary]:
        """Every conversation the store can see, newest activity first.

        Driven from `realities`, so a `conversation_meta` row with no realities cannot appear
        and cannot resurrect a conversation whose records are gone.
        """
        if self._has_meta:
            statement = ("SELECT r.conversation_id AS conversation_id, COUNT(*) AS n, "
                         "       MIN(r.created_at) AS first_at, MAX(r.created_at) AS last_at, "
                         "       m.title AS title, m.hidden_at AS hidden_at "
                         "FROM realities r LEFT JOIN conversation_meta m "
                         "     ON m.conversation_id = r.conversation_id "
                         "GROUP BY r.conversation_id "
                         "ORDER BY last_at DESC, conversation_id "
                         "LIMIT ? OFFSET ?")
        else:
            # A store that predates `conversation_meta`: no titles, nothing hidden.
            statement = ("SELECT conversation_id, COUNT(*) AS n, "
                         "       MIN(created_at) AS first_at, MAX(created_at) AS last_at, "
                         "       NULL AS title, NULL AS hidden_at "
                         "FROM realities GROUP BY conversation_id "
                         "ORDER BY last_at DESC, conversation_id "
                         "LIMIT ? OFFSET ?")
        rows = self._db.execute(
            statement, (max(1, int(limit)), max(0, int(offset)))).fetchall()
        out: list[ConversationSummary] = []
        for row in rows:
            hidden = row["hidden_at"] is not None
            if hidden and not include_hidden:
                continue
            out.append(self._summarise(row["conversation_id"], count=int(row["n"]),
                                       first_at=row["first_at"], last_at=row["last_at"],
                                       user_title=row["title"], hidden=hidden))
        return out

    def get(self, conversation_id: str) -> ConversationSummary | None:
        row = self._db.execute(
            "SELECT COUNT(*) AS n, MIN(created_at) AS first_at, MAX(created_at) AS last_at "
            "FROM realities WHERE conversation_id = ?", (conversation_id,)).fetchone()
        if row is None or int(row["n"]) == 0:
            return None
        meta = self.meta(conversation_id)
        return self._summarise(conversation_id, count=int(row["n"]), first_at=row["first_at"],
                               last_at=row["last_at"], user_title=meta["title"],
                               hidden=meta["hidden_at"] is not None)

    def _summarise(self, conversation_id: str, *, count: int, first_at: float, last_at: float,
                   user_title: str | None, hidden: bool) -> ConversationSummary:
        warnings: list[str] = []
        root_id, root_prompt_ids = self._root(conversation_id)
        if root_id is None:
            warnings.append("no_root_reality")
        states = {row["state"]: int(row["n"]) for row in self._db.execute(
            "SELECT state, COUNT(*) AS n FROM realities WHERE conversation_id = ? "
            "GROUP BY state", (conversation_id,))}
        if user_title:
            title, source = user_title, "user"
        else:
            title, source, warning = self._derive_title(root_prompt_ids, count)
            if warning:
                warnings.append(warning)
        return ConversationSummary(
            conversation_id=conversation_id, reality_count=count, first_created_at=first_at,
            last_created_at=last_at, root_reality_id=root_id, states=states, hidden=hidden,
            title=title, title_source=source, warnings=warnings)

    def _root(self, conversation_id: str) -> tuple[str | None, builtins.list[int] | None]:
        row = self._db.execute(
            "SELECT reality_id, path FROM realities WHERE conversation_id = ? "
            "AND parent_id IS NULL ORDER BY turn_index, created_at LIMIT 1",
            (conversation_id,)).fetchone()
        if row is None:
            return None, None
        try:
            payload = json.loads((self.root / row["path"]).read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            return str(row["reality_id"]), None
        ids = (payload.get("content") or {}).get("prompt_token_ids")
        return str(row["reality_id"]), list(ids) if isinstance(ids, list) else None

    def _derive_title(self, prompt_ids: Sequence[int] | None,
                      count: int) -> tuple[str, str, str | None]:
        """§13.3, in the order that keeps a missing tokenizer from breaking the list."""
        fallback = f"Untitled conversation · {count} realities"
        if not prompt_ids:
            return fallback, "unavailable", "no_prompt_ids"
        if self.decode is None:
            return fallback, "unavailable", "no_tokenizer"
        try:
            text = self.decode(list(prompt_ids))
        except Exception:  # noqa: BLE001 - any decode failure degrades this row only
            return fallback, "unavailable", "decode_failed"
        line = (text.splitlines()[0] if text.splitlines() else "")
        collapsed = " ".join(line.split())
        if not collapsed:
            return fallback, "derived_fallback", None
        if len(collapsed) > TITLE_LIMIT:
            return collapsed[:TITLE_LIMIT].rstrip() + "…", "derived", None
        return collapsed, "derived", None

    def missing_files(self, conversation_id: str) -> builtins.list[str]:
        """Index rows whose record file is gone. Reported, never a 500 (§13.1)."""
        rows = self._db.execute("SELECT reality_id, path FROM realities WHERE conversation_id = ?",
                                (conversation_id,)).fetchall()
        return [row["reality_id"] for row in rows if not (self.root / row["path"]).exists()]

    def export(self, conversation_id: str) -> dict[str, Any]:
        """Everything about one conversation, including the tokens, for a user to keep.

        Deliberately not filtered by `hidden`: an export names the conversation explicitly,
        and refusing it would make hiding a way to lose your own data.
        """
        rows = self._db.execute(
            "SELECT reality_id, path FROM realities WHERE conversation_id = ? "
            "ORDER BY turn_index, created_at", (conversation_id,)).fetchall()
        records: list[dict[str, Any]] = []
        missing: list[str] = []
        for row in rows:
            path = self.root / row["path"]
            try:
                records.append(json.loads(path.read_text(encoding='utf-8')))
            except (OSError, json.JSONDecodeError):
                missing.append(str(row["reality_id"]))
        summary = self.get(conversation_id)
        return {
            "schema": 1,
            "exported_at": self.clock(),
            "conversation": summary.as_dict() if summary else None,
            "meta": self.meta(conversation_id),
            "realities": records,
            "missing_reality_files": missing,
        }


@dataclass
class ConversationSummary:
    conversation_id: str
    reality_count: int
    first_created_at: float
    last_created_at: float
    root_reality_id: str | None
    states: dict[str, int] = field(default_factory=dict)
    hidden: bool = False
    title: str = ""
    title_source: str = "unavailable"
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "title": self.title,
            "title_source": self.title_source,
            "reality_count": self.reality_count,
            "first_created_at": self.first_created_at,
            "last_created_at": self.last_created_at,
            "root_reality_id": self.root_reality_id,
            "states": self.states,
            "hidden": self.hidden,
            "warnings": self.warnings,
        }
