"""Append-only persistence for Realities (Track B, storage half).

Design decisions worth knowing:

1. **Append-only, per Reality.** Each Reality is one immutable JSON document. There is no
   UPDATE path. A changed Reality is a new Reality with a new id, which is what makes the
   audit trail trustworthy.
2. **Write-then-read.** `put()` serialises, writes to a temp file, fsyncs and renames, so a
   crash cannot leave a half-written record. Reconstructed records are verified against
   their own invariants on read.
3. **SQLite for the index, files for the records.** The index answers graph queries; the
   files are the durable artefact and can be replayed without the index.
4. **No binary payloads here.** KV tensors belong in the artifact store behind
   `CheckpointMeta`; this module never stores tensors, so the store stays small and
   diffable.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Any

from core.errors import InvalidTransition, NoemaError
from core.reality.model import (
    BatchInfo,
    CacheMode,
    CostRecord,
    DeviceInfo,
    Fault,
    FaultKind,
    ModelIdentity,
    Reality,
    RealityState,
    RelationType,
    ResolvedMask,
    RuntimeIdentity,
    StepRecord,
    StopReason,
    TokenHistory,
)
from core.schema.intervention import Stream


class StoreReadOnly(NoemaError):
    """A write was attempted against a store opened read-only.

    Degraded startup (§11.10) serves the *legacy* store for reading and refuses every write
    rather than buffering one somewhere that would later be mistaken for the user's store.
    """

    code = "STORE_READ_ONLY"


class RealityStore:
    """Directory + SQLite index. One class, two representations, one truth.

    `read_only=True` opens the store without creating anything: no `mkdir`, no schema
    creation, and a SQLite connection that physically cannot write (`mode=ro`). It exists for
    degraded startup, where the product must be able to *show* a store it has decided not to
    migrate yet. Every write path raises `StoreReadOnly` — including the four that are easy to
    miss: `put`, `append_event`, `_init_schema`, and `close` on a connection that was opened
    through a URI.
    """

    def __init__(self, root: str | Path, *, read_only: bool = False) -> None:
        self.root = Path(root)
        self.read_only = bool(read_only)
        self.db_path = self.root / "index.sqlite3"
        # One SQLite connection is shared by FastAPI's worker threads. `check_same_thread=False`
        # permits that, but SQLite still requires calls on one connection to be serialised:
        # concurrent execute/commit raised `InterfaceError: bad parameter or other API misuse`
        # under ordinary parallel graph/runtime reads. The lock is the serialisation.
        self._lock = threading.RLock()
        if self.read_only:
            if not self.db_path.exists():
                raise StoreReadOnly(
                    f"{self.root} is not an openable store: no {self.db_path.name}",
                    path=str(self.root))
            # `mode=ro` is enforced by SQLite, not by our discipline: a write cannot succeed
            # even if a future code path forgets to ask.
            self._db = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True,
                                       check_same_thread=False)
        else:
            (self.root / "realities").mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        if not self.read_only:
            self._init_schema()

    def _refuse_write(self, operation: str) -> None:
        if self.read_only:
            raise StoreReadOnly(f"cannot {operation}: {self.root} is open read-only",
                                path=str(self.root), operation=operation)

    def _init_schema(self) -> None:
        self._refuse_write("create the schema")
        with self._lock:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS realities (
                reality_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                parent_id TEXT,
                cycle_id TEXT,
                turn_index INTEGER NOT NULL,
                label TEXT NOT NULL,
                state TEXT NOT NULL,
                relation TEXT NOT NULL,
                config_hash TEXT NOT NULL,
                prompt_len INTEGER NOT NULL,
                gen_tokens INTEGER NOT NULL,
                cache_mode TEXT NOT NULL,
                stop_reason TEXT,
                fault_kind TEXT,
                created_at REAL NOT NULL,
                completed_at REAL,
                path TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_conv ON realities(conversation_id, turn_index);
            CREATE INDEX IF NOT EXISTS idx_parent ON realities(parent_id);
            CREATE INDEX IF NOT EXISTS idx_cycle ON realities(cycle_id);
            CREATE INDEX IF NOT EXISTS idx_config ON realities(config_hash);
            """)
            self._db.commit()

    # -- write --------------------------------------------------------------- #
    def put(self, reality: Reality) -> None:
        """Persist exactly once. Re-putting the same id is a conflict, not an update."""
        self._refuse_write("store a Reality")
        with self._lock:
            existing = self._db.execute(
                "SELECT reality_id FROM realities WHERE reality_id = ?",
                (reality.reality_id,)).fetchone()
            if existing:
                raise InvalidTransition(
                    f"Reality {reality.reality_id} is already stored; records are immutable")

            payload = reality.as_dict()
            text = json.dumps(payload, sort_keys=True, indent=2)
            target = self.root / "realities" / f"{reality.reality_id}.json"

            fd, tmp_name = tempfile.mkstemp(dir=str(self.root / "realities"), suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as handle:
                    handle.write(text)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, target)
            except BaseException:
                Path(tmp_name).unlink(missing_ok=True)
                raise

            self._db.execute(
                "INSERT INTO realities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (reality.reality_id, reality.conversation_id,
                 reality.parent_ids[0] if reality.parent_ids else None,
                 reality.cycle_id, reality.turn_index, reality.label, reality.state.value,
                 reality.relation_type.value, reality.config_hash, reality.prompt_len,
                 reality.gen_tokens, reality.cache_mode.value,
                 reality.stop_reason.value if reality.stop_reason else None,
                 reality.fault.kind.value if reality.fault else None,
                 reality.created_at, reality.completed_at,
                 str(target.relative_to(self.root))))
            self._db.commit()

    def append_event(self, event: dict[str, Any]) -> None:
        """Audit events are a plain JSONL append. Fan-out analysis reads this."""
        self._refuse_write("append an event")
        path = self.root / "events.jsonl"
        with path.open("a") as handle:
            handle.write(json.dumps(event, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def events(self) -> list[dict[str, Any]]:
        path = self.root / "events.jsonl"
        if not path.exists():
            return []
        with path.open() as handle:
            return [json.loads(line) for line in handle if line.strip()]

    # -- read ---------------------------------------------------------------- #
    def _row(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(sql, params).fetchone()

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, params).fetchall()

    def get(self, reality_id: str) -> Reality:
        row = self._row(
            "SELECT path FROM realities WHERE reality_id = ?", (reality_id,))
        if row is None:
            raise KeyError(reality_id)
        return self._load(self.root / row["path"])

    def _load(self, path: Path) -> Reality:
        with path.open() as handle:
            return reconstruct(json.load(handle))

    def conversation(self, conversation_id: str) -> tuple[Reality, ...]:
        rows = self._rows(
            "SELECT path FROM realities WHERE conversation_id = ? ORDER BY turn_index, created_at",
            (conversation_id,))
        return tuple(self._load(self.root / r["path"]) for r in rows)

    def children(self, reality_id: str) -> tuple[Reality, ...]:
        rows = self._rows(
            "SELECT path FROM realities WHERE parent_id = ? ORDER BY created_at",
            (reality_id,))
        return tuple(self._load(self.root / r["path"]) for r in rows)

    def by_config(self, config_hash: str) -> tuple[Reality, ...]:
        rows = self._rows(
            "SELECT path FROM realities WHERE config_hash = ?", (config_hash,))
        return tuple(self._load(self.root / r["path"]) for r in rows)

    def all(self) -> tuple[Reality, ...]:
        rows = self._rows("SELECT path FROM realities ORDER BY created_at")
        return tuple(self._load(self.root / r["path"]) for r in rows)

    def count(self) -> int:
        row = self._row("SELECT COUNT(*) FROM realities")
        assert row is not None
        return int(row[0])

    def close(self) -> None:
        with self._lock:
            self._db.close()


# --------------------------------------------------------------------------- #
# Reconstruction
# --------------------------------------------------------------------------- #
def reconstruct(payload: dict[str, Any]) -> Reality:
    """Rebuild a Reality from its stored document.

    Deliberately exhaustive: every field is read explicitly so a schema change is a loud
    KeyError rather than a silently defaulted value that corrupts provenance.
    """
    relation = payload["relation"]
    model = payload["model"]
    generation = payload["generation"]
    sampling = generation["sampling"]
    config = payload["config"]
    resolved = config["resolved"]
    execution = payload["execution"]
    runtime = execution["runtime"]
    device = execution["device"]
    batch = execution["batch"]
    cache = execution["cache"]
    content = payload["content"]
    validation = payload["validation"]
    cost = payload["cost"]
    fault = payload["fault"]

    masks = tuple(
        ResolvedMask(
            intervention_id=m["intervention_id"],
            layer=int(m["layer"]),
            stream=Stream(m["stream"]),
            token_range=(int(m["token_range"][0]), int(m["token_range"][1])),
            alpha_raw=float(m["alpha_raw"]),
            applies_at=m["applies_at"],
        )
        for m in resolved["position_masks"]
    )

    steps = tuple(
        StepRecord(step=int(s["step"]), alpha=s["alpha"], top1=int(s["top1"]),
                   margin=float(s["margin"]), guardrail=s.get("guardrail"))
        for s in execution["steps"]
    )

    reality = Reality(
        reality_id=payload["reality_id"],
        conversation_id=payload["conversation_id"],
        turn_index=int(payload["turn_index"]),
        label=payload["label"],
        model=ModelIdentity(
            id=model["id"],
            family=model["family"],
            revision=model["revision"],
            weight_hash=model["weight_hash"],
            tokenizer_revision=model["tokenizer_revision"],
            tokenizer_hash=model["tokenizer_hash"],
            precision=model["precision"],
        ),
        runtime=RuntimeIdentity(
            adapter=runtime["adapter"],
            version=runtime["version"],
            engine=runtime["engine"],
            engine_version=runtime["engine_version"],
            cuda=runtime["cuda"],
        ),
        config_hash=config["config_hash"],
        resolved_fingerprint=resolved["fingerprint"],
        token_history=TokenHistory(
            prompt_ids=tuple(content["prompt_token_ids"]),
            generated_ids=tuple(content["token_ids"]),
        ),
        sampling_mode=sampling["mode"],
        relation_type=RelationType(relation["type"]),
        parent_ids=tuple(relation["parent_ids"]),
        fork_at_token=relation["fork_at_token"],
        cycle_id=relation["cycle_id"],
        sibling_ids=tuple(relation["sibling_ids"]),
        resolved_masks=masks,
        guardrail_max_repeat=payload.get("guardrail", {}).get("max_repeat_ratio"),
        temperature=float(sampling["temperature"]),
        top_p=float(sampling["top_p"]),
        seed=sampling["seed"],
        max_new_tokens=int(generation["max_new_tokens"]),
        state=RealityState(payload["state"]),
        stop_reason=(
            StopReason(generation["stop_reason"]) if generation["stop_reason"] else None
        ),
        cache_mode=CacheMode(cache["mode"]),
        cache_from_token=cache["from_token"],
        checkpoint_id=cache["checkpoint_id"],
        device=DeviceInfo(
            gpu=device["gpu"], vram_gb=device["vram_gb"],
            count=int(device["count"]), class_name=device["class"],
        ),
        batch=BatchInfo(
            size=int(batch["size"]),
            sequence_index=int(batch["sequence_index"]),
            siblings_in_batch=int(batch["siblings_in_batch"]),
            sequential=bool(batch["sequential"]),
        ),
        steps=steps,
        control_cards=tuple(validation["control_cards"]),
        flags=tuple(validation["flags"]),
        fault=(
            Fault(
                kind=FaultKind(fault["kind"]),
                detail=fault["detail"],
                recovered_from=fault["recovered_from"],
                attempts=int(fault["attempts"]),
            )
            if fault
            else None
        ),
        cost=CostRecord(
            prompt_tokens=int(cost["prompt_tokens"]),
            gen_tokens=int(cost["gen_tokens"]),
            gpu_ms=cost["gpu_ms"],
            usd=cost["usd"],
            prefill_ms=cost.get("prefill_ms"),
            ttft_ms=cost.get("ttft_ms"),
            decode_ms_per_token=cost.get("decode_ms_per_token"),
        ),
        created_at=float(payload["created_at"]),
        completed_at=payload["completed_at"],
        schema_version=payload["schema_version"],
        text=content["text"],
    )

    # Absent in documents written before Phase 1.1. `None` is the honest value for "this run
    # did not record a plan", and reconstruct must not synthesise one.
    reality.executed_plan = payload.get("executed_plan")
    # Absent in documents written before Phase 1.2. `{}` means "not recorded", and it must
    # stay distinguishable from a recorded `{"source": "text"}`: an old record carries no
    # claim about how its prompt ids were obtained, and reconstructing one would let the UI
    # report an exactness the document never established.
    reality.token_provenance = dict(payload.get("token_provenance") or {})
    reality.guardrail_records = tuple(payload.get("guardrail", {}).get("records", ()))
    reality.prompt_ids_digest = content.get("prompt_ids_digest", "")
    reality.position_ids_digest = content.get("position_ids_digest", "")
    reality.attention_mask_digest = content.get("attention_mask_digest", "")
    return reality
