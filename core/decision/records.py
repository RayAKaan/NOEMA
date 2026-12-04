"""Decision records: what was asked, what was recommended, what NOEMA did with it.

The record exists so a decision can be audited *later* without keeping the conversation. So it
stores, per decision: the request's shape (mode, selected counts, lengths, a hash of the text),
the taxonomy digest, the provider and checkpoint, the raw answer's label and probability vector,
the policy verdict and its reasons, latency, and whether a fallback answered.

It deliberately does **not** store the request text. A hash plus a length is enough to tell two
requests apart and to re-run the same input from the evaluation set, and it is not enough to leak
a user's message into a log. `store_text=True` exists for the offline evaluation harness, which
runs on a labelled dataset, not on user traffic — and the flag is named so that choice is visible.

Records are append-only JSONL with a size bound. When the bound is reached the store stops
appending and reports it; it never silently rotates away the evidence a reviewer is looking for.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .contracts import DecisionRequest, DecisionResult
from .policy import PolicyVerdict
from .taxonomy import TAXONOMY_VERSION, taxonomy_digest

RECORD_SCHEMA = "1"
MAX_RECORD_BYTES = 8 * 1024 * 1024


def request_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class DecisionRecord:
    schema: str = RECORD_SCHEMA
    decided_at: float = field(default_factory=time.time)
    request_id: str = ""
    task: str = "interaction_intent"
    execution_mode: str = "shadow"
    taxonomy_version: str = TAXONOMY_VERSION
    taxonomy_digest: str = ""
    state: dict[str, Any] = field(default_factory=dict)
    request_hash: str = ""
    request_chars: int = 0
    available_options: list[str] = field(default_factory=list)
    provider: str = ""
    provider_version: str = ""
    checkpoint_revision: str | None = None
    provider_status: str = ""
    label: str | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    confidence: float | None = None
    prediction_set: list[str] = field(default_factory=list)
    abstain: bool = False
    unbound: bool = False
    route: str | None = None
    latency_ms: float | None = None
    fallback_used: bool = False
    verdict_status: str = ""
    verdict_reasons: list[str] = field(default_factory=list)
    actionable: bool = False
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    expected: str | None = None  # evaluation only

    def to_wire(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "decided_at": self.decided_at,
            "request_id": self.request_id,
            "task": self.task,
            "execution_mode": self.execution_mode,
            "taxonomy": {"version": self.taxonomy_version, "digest": self.taxonomy_digest},
            "state": self.state,
            "request_hash": self.request_hash,
            "request_chars": self.request_chars,
            "available_options": self.available_options,
            "provider": {
                "name": self.provider,
                "version": self.provider_version,
                "checkpoint_revision": self.checkpoint_revision,
                "status": self.provider_status,
            },
            "answer": {
                "label": self.label,
                "probabilities": self.probabilities,
                "confidence": self.confidence,
                "prediction_set": self.prediction_set,
                "abstain": self.abstain,
                "unbound": self.unbound,
                "route": self.route,
            },
            "latency_ms": self.latency_ms,
            "fallback_used": self.fallback_used,
            "verdict": {
                "status": self.verdict_status,
                "reasons": self.verdict_reasons,
                "actionable": self.actionable,
            },
            "warnings": self.warnings,
            "error": self.error,
            "expected": self.expected,
        }

    @classmethod
    def build(
        cls,
        *,
        request: DecisionRequest,
        result: DecisionResult | None,
        verdict: PolicyVerdict | None,
        fallback_used: bool = False,
        error: str | None = None,
        store_text: bool = False,
        expected: str | None = None,
    ) -> DecisionRecord:
        state = request.state
        record_state = {
            "current_mode": state.current_mode,
            "selected_reality_count": state.selected_reality_count,
            "selected_reality_types": list(state.selected_reality_types),
            "has_runtime_selection": state.has_runtime_selection,
            "user_request_truncated": state.user_request_truncated,
        }
        if store_text:
            record_state["user_request"] = state.user_request
        return cls(
            request_id=request.request_id,
            task=request.task.value,
            execution_mode=request.execution_mode,
            taxonomy_digest=taxonomy_digest(),
            state=record_state,
            request_hash=request_hash(state.user_request),
            request_chars=len(state.user_request),
            available_options=list(request.available_options),
            provider=result.provider if result else "none",
            provider_version=result.provider_version if result else "",
            checkpoint_revision=result.checkpoint_revision if result else None,
            provider_status=result.status.value if result else "no_response",
            label=result.decision.label if result else None,
            probabilities=dict(result.decision.probabilities) if result else {},
            confidence=result.decision.confidence if result else None,
            prediction_set=list(result.decision.prediction_set) if result else [],
            abstain=bool(result.abstain) if result else False,
            unbound=bool(result.unbound) if result else False,
            route=result.route if result else None,
            latency_ms=result.latency_ms if result else None,
            fallback_used=fallback_used,
            verdict_status=verdict.status.value if verdict else "no_verdict",
            verdict_reasons=list(verdict.reasons) if verdict else [],
            actionable=bool(verdict.actionable) if verdict else False,
            warnings=list(result.warnings) if result else [],
            error=error,
            expected=expected,
        )


class DecisionRecordStore:
    """Append-only JSONL. Bounded, fsync'd per append, and honest about being full."""

    def __init__(self, path: str | Path, *, max_bytes: int = MAX_RECORD_BYTES) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes
        self.full = False

    def append(self, record: DecisionRecord) -> bool:
        line = json.dumps(record.to_wire(), sort_keys=True) + "\n"
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            size = 0
        if size + len(line.encode("utf-8")) > self.max_bytes:
            self.full = True
            return False
        # One `write` of one line in append mode, then fsync. A crash can lose the last record
        # but cannot leave a half-written one in the middle of the file, which is what a reader
        # replaying the log depends on.
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        return True

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        with open(self.path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                out.append(json.loads(line))
        return out

    def count(self) -> int:
        return len(self.read())

    def extend(self, records: Iterable[DecisionRecord]) -> int:
        written = 0
        for record in records:
            if not self.append(record):
                break
            written += 1
        return written
