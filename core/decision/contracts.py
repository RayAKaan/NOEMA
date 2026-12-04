"""The normalised request and response contracts.

These are NOEMA's types, not LAYA's. A provider adapter's whole job is to translate between the
two, so replacing LAYA with anything else touches one file.

Two rules the dataclasses encode:

* **Nothing is inferred from absence.** `probabilities` is empty when a provider has none (the
  deterministic baseline deliberately has none: it is a rule, not a distribution). An empty dict
  is not "probability 1.0 for the label", and `confidence` is `None`, never a fabricated number.
* **Status is an enum, not a boolean.** "It said no" and "it could not be asked" are different
  facts and must not collapse into `success: false`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

SCHEMA_VERSION = "1"


class Status(str, Enum):
    """What happened to one decision request.

    `suggested` is the only state in which a label is offered for the user to act on. Every other
    state is a documented refusal to pretend.
    """

    SUGGESTED = "suggested"      # a recommendation exists and passed the policy gate
    ACCEPTED = "accepted"        # the user (or, later, an approved automatic rule) took it
    REJECTED = "rejected"        # the policy gate refused it: unknown label, stale candidate, ...
    ABSTAINED = "abstained"      # the provider declined to commit
    UNBOUND = "unbound"          # off-distribution / not a decision this provider can make
    AMBIGUOUS = "ambiguous"      # the prediction set holds more than one option
    UNAVAILABLE = "unavailable"  # the provider could not be reached or has no model
    TIMEOUT = "timeout"          # the deadline passed
    INVALID_RESPONSE = "invalid_response"  # contract violation, response discarded
    FALLBACK = "fallback"        # the deterministic path answered instead


class Task(str, Enum):
    INTERACTION_INTENT = "interaction_intent"


@dataclass(frozen=True)
class DecisionState:
    """The compact state a decision is made over.

    It is a *summary*, built by `normalizer.normalise_state`, and it is deliberately poor: no
    Reality ids, no checkpoint bytes, no conversation history, no hidden state. A classifier that
    needs more than this is being asked to do something a classifier should not do.

    `user_request` is untrusted text and is bounded. It is never parsed as instructions: the
    question definition is static and version-controlled, and text cannot add options.
    """

    user_request: str
    current_mode: str = "chat"
    selected_reality_count: int = 0
    selected_reality_types: tuple[str, ...] = ()
    context_summary: str = ""
    has_runtime_selection: bool = False
    #: Set when the normaliser had to cut `user_request` to its bounded length. A truncated
    #: request is still classified, but the record says so: "the model saw less than you typed"
    #: is a fact a reviewer needs and a silent cut would hide.
    user_request_truncated: bool = False

    def to_wire(self) -> dict[str, Any]:
        """The JSON a provider may see. Explicit, so a new field cannot leak by accident."""
        state: dict[str, Any] = {
            "user_request": self.user_request,
            "current_mode": self.current_mode,
            "selected_reality_count": self.selected_reality_count,
        }
        if self.selected_reality_types:
            state["selected_reality_types"] = list(self.selected_reality_types)
        if self.context_summary:
            state["context_summary"] = self.context_summary
        if self.has_runtime_selection:
            state["runtime_selection"] = True
        if self.user_request_truncated:
            state["user_request_truncated"] = True
        return state


@dataclass(frozen=True)
class DecisionRequest:
    """One question about one state, with the options NOEMA is willing to act on."""

    request_id: str
    state: DecisionState
    available_options: tuple[str, ...]
    task: Task = Task.INTERACTION_INTENT
    execution_mode: str = "shadow"
    deadline_ms: int = 2000
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        # Structural invariants only. Whether the *content* is acceptable is the policy gate's
        # job, and it runs on the answer, not on the question.
        if not self.request_id or not isinstance(self.request_id, str):
            raise ValueError("request_id must be a non-empty string")
        if not 0 < self.deadline_ms <= 60_000:
            raise ValueError("deadline_ms must be in (0, 60000]")
        if not self.available_options:
            raise ValueError("available_options must not be empty")
        if len(set(self.available_options)) != len(self.available_options):
            raise ValueError("available_options contains duplicates")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version {self.schema_version!r}")


@dataclass(frozen=True)
class Decision:
    """The provider's answer, before the policy gate has judged it."""

    label: str | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    prediction_set: tuple[str, ...] = ()
    confidence: float | None = None

    def to_wire(self) -> dict[str, Any]:
        out: dict[str, Any] = {"label": self.label}
        if self.probabilities:
            out["probabilities"] = dict(self.probabilities)
        if self.prediction_set:
            out["prediction_set"] = list(self.prediction_set)
        if self.confidence is not None:
            out["confidence"] = self.confidence
        return out


@dataclass(frozen=True)
class DecisionResult:
    """What a provider returned, normalised.

    `truncated` is carried because both of the classic LAYA checkpoints truncate long states to
    one window and report it in `usage`; a decision made on a truncated state is not the decision
    that was asked for, and the gate refuses it rather than acting on half an input.
    """

    request_id: str
    provider: str
    provider_version: str
    status: Status
    decision: Decision = field(default_factory=Decision)
    checkpoint_revision: str | None = None
    abstain: bool = False
    unbound: bool = False
    route: str | None = None
    latency_ms: float | None = None
    fallback_used: bool = False
    reason: str | None = None
    truncated: bool = False
    warnings: tuple[str, ...] = ()

    def to_wire(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        payload["decision"] = self.decision.to_wire()
        payload["prediction_set"] = list(self.decision.prediction_set)
        payload.pop("warnings", None)
        if self.warnings:
            payload["warnings"] = list(self.warnings)
        return payload


@dataclass(frozen=True)
class ProviderCapabilities:
    """What this provider can do — claimed by the provider, verified by nobody.

    Every field is optional because "unknown" is the honest value for a provider that has not
    been asked. `tasks` empty means the provider supports no task and must not be called.
    """

    provider: str
    version: str
    tasks: tuple[str, ...] = ()
    max_options: int | None = None
    probabilities: bool = False
    abstains: bool = False
    prediction_sets: bool = False
    requires_model: bool = False
    checkpoint: str | None = None
    notes: str = ""

    def to_wire(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tasks"] = list(self.tasks)
        return payload


@dataclass(frozen=True)
class ProviderHealth:
    """`ready` is the only state in which the orchestrator will route a request to a provider."""

    provider: str
    ready: bool
    state: str
    detail: str = ""
    model_loaded: bool | None = None
    checkpoint_revision: str | None = None

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)
