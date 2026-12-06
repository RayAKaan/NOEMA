"""Durable attempt records: what was asked for, what happened, and what a crash left behind.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §9.4-§9.7.

Design decisions worth knowing:

1. **An attempt is committed *before* the run starts.** If the process dies mid-generation
   there is evidence that a run began, and evidence is the only thing that can be reconciled.
   Recording the outcome alone would make a crash look like a request that never arrived.
2. **The guarantee is at-most-once persistence, at-least-once compute — not exactly-once.**
   `RealityStore.put()` writes the record file and then inserts the index row, so a crash
   between them leaves an orphan file [A-repo]. No transaction spans the filesystem and
   SQLite, so this module does not pretend one does; it reconciles both representations and
   turns genuine ambiguity into an explicit `uncertain` row instead of a second record.
3. **`uncertain` is terminal and human-visible.** Auto-adopting or auto-regenerating a run
   whose outcome cannot be established would either duplicate a record or throw away a good
   one. Both are worse than saying so.
4. **A retry is a new row with a derived key.** Every field of the original is identical by
   construction, so the retry salts its key with `retry_of_attempt_id`; that column is
   `UNIQUE`, so the key cannot collide with the row it retries.
5. **`prompt_text` is recorded, never read.** It exists so a human can see what was asked for
   after the fact; no run takes it as an input, because the ids are the authoritative form
   (Phase 1.2).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from core.errors import InvalidTransition, NoemaError

DB_NAME = "index.sqlite3"

_DDL = """
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id           TEXT PRIMARY KEY,
  attempt_key          TEXT NOT NULL UNIQUE,
  conversation_id      TEXT NOT NULL,
  parent_reality_id    TEXT,
  parent_token_count   INTEGER,
  prompt_ids           TEXT NOT NULL,
  prompt_text          TEXT NOT NULL,
  config_json          TEXT NOT NULL,
  label                TEXT NOT NULL,
  max_new_tokens       INTEGER NOT NULL,
  relation             TEXT NOT NULL,
  guardrail_threshold  REAL NOT NULL,
  with_guardrail       INTEGER NOT NULL,
  continuation         INTEGER NOT NULL,
  model_id             TEXT NOT NULL,
  model_revision       TEXT NOT NULL,
  tokenizer_hash       TEXT NOT NULL,
  precision            TEXT NOT NULL,
  plan_digest          TEXT NOT NULL,
  created_at           REAL NOT NULL,
  status               TEXT NOT NULL,
  started_at           REAL,
  finished_at          REAL,
  reality_id           TEXT,
  fault_kind           TEXT,
  fault_detail         TEXT,
  uncertain_reason     TEXT,
  reconciled_at        REAL,
  retry_of_attempt_id  TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_attempt_reality ON attempts(reality_id);
CREATE INDEX IF NOT EXISTS idx_attempt_status  ON attempts(status);
CREATE INDEX IF NOT EXISTS idx_attempt_conv    ON attempts(conversation_id, created_at);
"""

#: Columns that may never change after the insert.
IMMUTABLE_FIELDS = (
    "attempt_key", "conversation_id", "parent_reality_id", "parent_token_count",
    "prompt_ids", "prompt_text", "config_json", "label", "max_new_tokens", "relation",
    "guardrail_threshold", "with_guardrail", "continuation", "model_id", "model_revision",
    "tokenizer_hash", "precision", "plan_digest", "created_at", "retry_of_attempt_id",
)


class AttemptStatus(str, Enum):
    CREATED = "created"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


class UncertainReason(str, Enum):
    PROCESS_EXIT_BEFORE_STATUS = "PROCESS_EXIT_BEFORE_STATUS"
    AMBIGUOUS_MATCH = "AMBIGUOUS_MATCH"
    ORPHAN_RECORD = "ORPHAN_RECORD"


class DuplicateAttempt(NoemaError):
    """The same request is already recorded. The client did not mean to ask twice."""

    code = "DUPLICATE_REQUEST"


class AttemptInFlight(NoemaError):
    code = "ATTEMPT_IN_FLIGHT"


class AttemptUncertain(NoemaError):
    code = "ATTEMPT_UNCERTAIN"


class RetryPlanChanged(NoemaError):
    """The plan for a retry is not the plan that was priced. Re-pricing is not an option:

    executing a different plan than the one the user confirmed is the defect the
    dirty-site machinery exists to prevent.
    """

    code = "RETRY_PLAN_CHANGED"


#: Key material for a first attempt. Order is fixed so a dict cannot change the hash.
KEY_FIELDS = ("conversation_id", "parent_reality_id", "parent_token_count", "prompt_ids",
              "config_json", "label", "max_new_tokens", "relation", "guardrail_threshold",
              "with_guardrail", "continuation", "model_id", "model_revision",
              "tokenizer_hash", "precision")


def canonical_material(request: Mapping[str, Any]) -> dict[str, Any]:
    """The stable subset of a request that defines "the same request" (§9.9)."""
    return {name: request.get(name) for name in KEY_FIELDS}


def attempt_key(request: Mapping[str, Any], *, retry_of: str | None = None,
                now: float | None = None, allow_duplicate: bool = False) -> str:
    """One definition of request identity, used by the insert and by every test.

    * A double-click produces the same key, so the second insert is a `DuplicateAttempt`
      rather than a second generation.
    * `allow_duplicate` salts with the clock: a deliberate identical re-issue is a new
      attempt, and the caller said so.
    * A retry salts with `retry_of_attempt_id`, which is `UNIQUE`, so a retry can never
      collide with the row it retries.
    """
    material = canonical_material(request)
    material["_v"] = 1
    if allow_duplicate:
        material["_at"] = round(time.time() if now is None else now, 6)
    if retry_of is not None:
        material["_retry_of"] = retry_of
    blob = json.dumps(material, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class AttemptRecord:
    attempt_id: str
    attempt_key: str
    conversation_id: str
    parent_reality_id: str | None
    parent_token_count: int | None
    prompt_ids: tuple[int, ...]
    prompt_text: str
    config_json: str
    label: str
    max_new_tokens: int
    relation: str
    guardrail_threshold: float
    with_guardrail: bool
    continuation: bool
    model_id: str
    model_revision: str
    tokenizer_hash: str
    precision: str
    plan_digest: str
    created_at: float
    status: AttemptStatus
    started_at: float | None = None
    finished_at: float | None = None
    reality_id: str | None = None
    fault_kind: str | None = None
    fault_detail: str | None = None
    uncertain_reason: str | None = None
    reconciled_at: float | None = None
    retry_of_attempt_id: str | None = None
    retried_by_attempt_id: str | None = field(default=None, compare=False)

    @property
    def retryable(self) -> bool:
        """Only a *failed* attempt may be retried without a human looking at it.

        `uncertain` is deliberately excluded: the run may already have persisted a record,
        and regenerating would be the duplicate this design exists to prevent.
        """
        return self.status is AttemptStatus.FAILED

    def as_dict(self) -> dict[str, Any]:
        return {
            "attempt_id": self.attempt_id,
            "conversation_id": self.conversation_id,
            "parent_reality_id": self.parent_reality_id,
            "parent_token_count": self.parent_token_count,
            "prompt_len": len(self.prompt_ids),
            "label": self.label,
            "relation": self.relation,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "reality_id": self.reality_id,
            "fault_kind": self.fault_kind,
            "fault_detail": self.fault_detail,
            "uncertain_reason": self.uncertain_reason,
            "retryable": self.retryable,
            "retry_of_attempt_id": self.retry_of_attempt_id,
            "retried_by_attempt_id": self.retried_by_attempt_id,
            "plan_digest": self.plan_digest,
        }


@dataclass
class ReconciliationOutcome:
    """What startup reconciliation did with one row, and why."""

    attempt_id: str
    previous_status: str
    status: str
    reason: str = ""
    adopted_reality_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"attempt_id": self.attempt_id, "was": self.previous_status,
                "now": self.status, "reason": self.reason,
                "adopted_reality_id": self.adopted_reality_id}


class AttemptStore:
    """The attempts table, in the same `index.sqlite3` as the Reality index.

    One database so a backup, a migration and a consistency check see one file; a *separate
    connection* so the attempt insert commits on its own terms and cannot be rolled back
    with a Reality write (C-28).
    """

    def __init__(self, root: str | Path, *, read_only: bool = False) -> None:
        self.root = Path(root)
        self.read_only = bool(read_only)
        self.db_path = self.root / DB_NAME
        if self.read_only:
            # Degraded startup (§11.10): read attempts if the legacy store has them, create
            # nothing. Reconciliation never runs here — it is a writer.
            self._db = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True,
                                       check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._has_table = self._table_exists("attempts")
        else:
            self.root.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.db_path, check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._db.executescript(_DDL)
            self._db.commit()
            self._has_table = True

    def _table_exists(self, name: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (name,)).fetchone()
        return row is not None

    def close(self) -> None:
        self._db.close()

    # -- write --------------------------------------------------------------- #
    def create(self, *, conversation_id: str, prompt_ids: Iterable[int], prompt_text: str,
               config_json: str, label: str, max_new_tokens: int, relation: str,
               guardrail_threshold: float, with_guardrail: bool, continuation: bool,
               model_id: str, model_revision: str, tokenizer_hash: str, precision: str,
               plan_digest: str, parent_reality_id: str | None = None,
               parent_token_count: int | None = None, retry_of_attempt_id: str | None = None,
               allow_duplicate: bool = False, now: float | None = None) -> AttemptRecord:
        """Insert the attempt and commit it, before any generation happens.

        Raises `DuplicateAttempt` when the same request is already recorded, and
        `AttemptInFlight` when a retry arrives while an earlier attempt has not settled.
        """
        ids = tuple(int(i) for i in prompt_ids)
        moment = time.time() if now is None else now
        material = {
            "conversation_id": conversation_id, "parent_reality_id": parent_reality_id,
            "parent_token_count": parent_token_count, "prompt_ids": list(ids),
            "config_json": config_json, "label": label, "max_new_tokens": max_new_tokens,
            "relation": relation, "guardrail_threshold": guardrail_threshold,
            "with_guardrail": with_guardrail, "continuation": continuation, "model_id": model_id,
            "model_revision": model_revision, "tokenizer_hash": tokenizer_hash,
            "precision": precision,
        }
        if retry_of_attempt_id is not None:
            self._guard_retry(retry_of_attempt_id)
        key = attempt_key(material, retry_of=retry_of_attempt_id, now=moment,
                          allow_duplicate=allow_duplicate)
        attempt_id = f"a_{int(moment * 1000):013d}{uuid.uuid4().hex[:10]}"
        try:
            self._db.execute(
                "INSERT INTO attempts (attempt_id, attempt_key, conversation_id, "
                "parent_reality_id, parent_token_count, prompt_ids, prompt_text, config_json, "
                "label, max_new_tokens, relation, guardrail_threshold, with_guardrail, "
                "continuation, model_id, model_revision, tokenizer_hash, precision, plan_digest, "
                "created_at, status, retry_of_attempt_id) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (attempt_id, key, conversation_id, parent_reality_id, parent_token_count,
                 json.dumps(list(ids)), prompt_text, config_json, label, max_new_tokens,
                 relation, guardrail_threshold, int(with_guardrail), int(continuation),
                 model_id, model_revision, tokenizer_hash, precision, plan_digest, moment,
                 AttemptStatus.CREATED.value, retry_of_attempt_id))
            self._db.commit()
        except sqlite3.IntegrityError as exc:
            self._db.rollback()
            raise DuplicateAttempt(
                "this request is already recorded; set allow_duplicate to re-issue it",
                attempt_key=key) from exc
        record = self.get(attempt_id)
        self._attach_retried_by(record)
        return record

    def _guard_retry(self, retry_of: str) -> None:
        original = self.get(retry_of)
        if original.status in (AttemptStatus.CREATED, AttemptStatus.RUNNING):
            raise AttemptInFlight(
                "an earlier attempt for this request has not settled; reconcile it first",
                attempt_id=retry_of, status=original.status.value)
        if original.status is AttemptStatus.UNCERTAIN:
            raise AttemptUncertain(
                "the earlier attempt's outcome cannot be established; inspect it by hand",
                attempt_id=retry_of, reason=original.uncertain_reason)
        if original.retried_by_attempt_id is not None:
            raise AttemptInFlight(
                "this attempt has already been retried once",
                attempt_id=retry_of, retried_by=original.retried_by_attempt_id)

    def mark_running(self, attempt_id: str, *, now: float | None = None) -> AttemptRecord:
        moment = time.time() if now is None else now
        self._transition(attempt_id, AttemptStatus.RUNNING,
                         from_states=(AttemptStatus.CREATED,), started_at=moment)
        return self.get(attempt_id)

    def mark_succeeded(self, attempt_id: str, reality_id: str,
                       *, now: float | None = None) -> AttemptRecord:
        moment = time.time() if now is None else now
        self._transition(attempt_id, AttemptStatus.SUCCEEDED,
                         from_states=(AttemptStatus.RUNNING, AttemptStatus.CREATED),
                         reality_id=reality_id, finished_at=moment)
        record = self.get(attempt_id)
        self._attach_retried_by(record)
        return record

    def mark_failed(self, attempt_id: str, *, kind: str, detail: str = "",
                    reality_id: str | None = None, now: float | None = None) -> AttemptRecord:
        moment = time.time() if now is None else now
        self._transition(attempt_id, AttemptStatus.FAILED,
                         from_states=(AttemptStatus.RUNNING, AttemptStatus.CREATED),
                         fault_kind=kind, fault_detail=detail, reality_id=reality_id,
                         finished_at=moment)
        record = self.get(attempt_id)
        self._attach_retried_by(record)
        return record

    def mark_uncertain(self, attempt_id: str, reason: UncertainReason | str,
                       *, now: float | None = None) -> AttemptRecord:
        moment = time.time() if now is None else now
        value = reason.value if isinstance(reason, UncertainReason) else str(reason)
        self._transition(attempt_id, AttemptStatus.UNCERTAIN,
                         from_states=(AttemptStatus.RUNNING, AttemptStatus.CREATED),
                         uncertain_reason=value, finished_at=moment)
        return self.get(attempt_id)

    def _transition(self, attempt_id: str, status: AttemptStatus, *,
                    from_states: tuple[AttemptStatus, ...], **fields: Any) -> None:
        sets = ", ".join(f"{name} = ?" for name in fields)
        statement = (f"UPDATE attempts SET status = ?{', ' + sets if sets else ''} "
                     f"WHERE attempt_id = ? AND status IN ({','.join('?' * len(from_states))})")
        params = [status.value, *fields.values(), attempt_id, *[s.value for s in from_states]]
        cursor = self._db.execute(statement, params)
        self._db.commit()
        if cursor.rowcount != 1:
            current = self.get(attempt_id).status.value
            raise InvalidTransition(
                f"attempt {attempt_id} is {current}; cannot become {status.value}",
                attempt_id=attempt_id, current=current, requested=status.value)

    # -- read ---------------------------------------------------------------- #
    def get(self, attempt_id: str) -> AttemptRecord:
        row = self._db.execute("SELECT * FROM attempts WHERE attempt_id = ?",
                               (attempt_id,)).fetchone()
        if row is None:
            raise KeyError(attempt_id)
        record = _from_row(row)
        # `retried_by` is derived, not stored: one forward row per attempt, so the link is
        # read from the retry's own `retry_of_attempt_id` and cannot disagree with it.
        self._attach_retried_by(record)
        return record

    def by_key(self, key: str) -> AttemptRecord | None:
        row = self._db.execute("SELECT * FROM attempts WHERE attempt_key = ?",
                               (key,)).fetchone()
        return _from_row(row) if row else None

    def by_reality(self, reality_id: str) -> AttemptRecord | None:
        if not self._has_table:
            return None
        row = self._db.execute(
            "SELECT * FROM attempts WHERE reality_id = ? ORDER BY created_at DESC LIMIT 1",
            (reality_id,)).fetchone()
        if row is None:
            return None
        return _from_row(row)

    def in_flight(self, conversation_id: str | None = None) -> tuple[AttemptRecord, ...]:
        sql = "SELECT * FROM attempts WHERE status IN ('created','running')"
        params: tuple[Any, ...] = ()
        if conversation_id is not None:
            sql += " AND conversation_id = ?"
            params = (conversation_id,)
        rows = self._db.execute(sql + " ORDER BY created_at", params).fetchall()
        return tuple(_from_row(r) for r in rows)

    def unresolved(self, conversation_id: str | None = None) -> tuple[AttemptRecord, ...]:
        sql = "SELECT * FROM attempts WHERE status IN ('created','running','uncertain')"
        params: tuple[Any, ...] = ()
        if conversation_id is not None:
            sql += " AND conversation_id = ?"
            params = (conversation_id,)
        rows = self._db.execute(sql + " ORDER BY created_at", params).fetchall()
        return tuple(_from_row(r) for r in rows)

    def count(self) -> int:
        if not self._has_table:
            return 0
        return int(self._db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0])

    def _attach_retried_by(self, record: AttemptRecord) -> None:
        row = self._db.execute(
            "SELECT attempt_id FROM attempts WHERE retry_of_attempt_id = ?",
            (record.attempt_id,)).fetchone()
        record.retried_by_attempt_id = row[0] if row else None

    # -- reconciliation ------------------------------------------------------ #
    def reconcile(self, *, realities_root: str | Path | None = None,
                  now: float | None = None,
                  identify: bool = True) -> list[ReconciliationOutcome]:
        """Settle every attempt a previous process left open (§9.6).

        Runs at startup before any request is served, and at the head of any retry. Both
        the index *and* the directory are searched, because `put()` writes the file before
        the index row and a crash between them leaves a record the index cannot see.
        """
        moment = time.time() if now is None else now
        root = Path(realities_root) if realities_root is not None else self.root
        outcomes: list[ReconciliationOutcome] = []
        for record in self.in_flight():
            if record.status is AttemptStatus.CREATED:
                updated = self.mark_failed(
                    record.attempt_id, kind="PROCESS_EXIT_BEFORE_START",
                    detail="the process stopped before generation began", now=moment)
                self._stamp_reconciled(record.attempt_id, moment)
                outcomes.append(ReconciliationOutcome(
                    record.attempt_id, record.status.value, updated.status.value,
                    "PROCESS_EXIT_BEFORE_START"))
                continue
            outcomes.append(self._reconcile_running(record, root, moment, identify))
        return outcomes

    def _reconcile_running(self, record: AttemptRecord, root: Path, moment: float,
                           identify: bool) -> ReconciliationOutcome:
        matches = self._index_matches(record)
        if len(matches) > 1:
            updated = self.mark_uncertain(record.attempt_id, UncertainReason.AMBIGUOUS_MATCH,
                                          now=moment)
            self._stamp_reconciled(record.attempt_id, moment)
            return ReconciliationOutcome(record.attempt_id, record.status.value,
                                         updated.status.value, "AMBIGUOUS_MATCH")
        if len(matches) == 1:
            reality_id = str(matches[0]["reality_id"])
            updated = self.mark_succeeded(record.attempt_id, reality_id, now=moment)
            self._stamp_reconciled(record.attempt_id, moment)
            return ReconciliationOutcome(record.attempt_id, record.status.value,
                                         updated.status.value, "ADOPTED", reality_id)
        orphans = [p for p in self._orphan_candidates(record, root, identify)]
        if len(orphans) >= 1:
            updated = self.mark_uncertain(record.attempt_id, UncertainReason.ORPHAN_RECORD,
                                          now=moment)
            self._stamp_reconciled(record.attempt_id, moment)
            return ReconciliationOutcome(
                record.attempt_id, record.status.value, updated.status.value,
                f"ORPHAN_RECORD:{','.join(p.stem for p in orphans[:3])}")
        updated = self.mark_failed(
            record.attempt_id, kind="PROCESS_EXIT_BEFORE_PERSIST",
            detail="no record of this run exists; the generation never persisted", now=moment)
        self._stamp_reconciled(record.attempt_id, moment)
        return ReconciliationOutcome(record.attempt_id, record.status.value,
                                     updated.status.value, "PROCESS_EXIT_BEFORE_PERSIST")

    def _stamp_reconciled(self, attempt_id: str, moment: float) -> None:
        self._db.execute("UPDATE attempts SET reconciled_at = ? WHERE attempt_id = ?",
                         (moment, attempt_id))
        self._db.commit()

    def _index_matches(self, record: AttemptRecord) -> list[sqlite3.Row]:
        """Records in the index that could be this attempt's output.

        The window has no upper bound, which is sound only because no later attempt for the
        same request can exist while this one is unsettled (`_guard_retry` refuses).
        """
        sql = ("SELECT reality_id, path, prompt_len, created_at, label FROM realities "
               "WHERE conversation_id = ? AND created_at >= ? AND prompt_len = ?")
        params: list[Any] = [record.conversation_id, record.created_at, len(record.prompt_ids)]
        if record.parent_reality_id is None:
            sql += " AND parent_id IS NULL"
        else:
            sql += " AND parent_id = ?"
            params.append(record.parent_reality_id)
        return list(self._db.execute(sql + " ORDER BY created_at", params).fetchall())

    def _orphan_candidates(self, record: AttemptRecord, root: Path,
                           identify: bool) -> list[Path]:
        """Record files on disk that the index does not know about and that could be ours."""
        if not identify:
            return []
        realities = root / "realities"
        if not realities.is_dir():
            return []
        indexed = {row[0] for row in self._db.execute("SELECT reality_id FROM realities")}
        found: list[Path] = []
        for path in sorted(realities.glob("*.json")):
            if path.stem in indexed:
                continue
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
            except (json.JSONDecodeError, OSError):
                continue
            if payload.get("conversation_id") != record.conversation_id:
                continue
            parents = (payload.get("relation") or {}).get("parent_ids") or []
            if record.parent_reality_id is None:
                if parents:
                    continue
            elif list(parents) != [record.parent_reality_id]:
                continue
            prompt_ids = (payload.get("content") or {}).get("prompt_token_ids") or []
            if len(prompt_ids) != len(record.prompt_ids):
                continue
            if list(prompt_ids) != list(record.prompt_ids):
                continue
            if float(payload.get("created_at") or 0.0) < record.created_at:
                continue
            found.append(path)
        return found


def _from_row(row: sqlite3.Row) -> AttemptRecord:
    """Read every column explicitly: a schema change must be a loud error, not a default."""
    return AttemptRecord(
        attempt_id=row["attempt_id"],
        attempt_key=row["attempt_key"],
        conversation_id=row["conversation_id"],
        parent_reality_id=row["parent_reality_id"],
        parent_token_count=row["parent_token_count"],
        prompt_ids=tuple(json.loads(row["prompt_ids"])),
        prompt_text=row["prompt_text"],
        config_json=row["config_json"],
        label=row["label"],
        max_new_tokens=int(row["max_new_tokens"]),
        relation=row["relation"],
        guardrail_threshold=float(row["guardrail_threshold"]),
        with_guardrail=bool(row["with_guardrail"]),
        continuation=bool(row["continuation"]),
        model_id=row["model_id"],
        model_revision=row["model_revision"],
        tokenizer_hash=row["tokenizer_hash"],
        precision=row["precision"],
        plan_digest=row["plan_digest"],
        created_at=float(row["created_at"]),
        status=AttemptStatus(row["status"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        reality_id=row["reality_id"],
        fault_kind=row["fault_kind"],
        fault_detail=row["fault_detail"],
        uncertain_reason=row["uncertain_reason"],
        reconciled_at=row["reconciled_at"],
        retry_of_attempt_id=row["retry_of_attempt_id"],
    )
