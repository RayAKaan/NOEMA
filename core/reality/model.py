"""Reality Engine: data model, lifecycle, and provenance (Track B).

Source of truth: `docs/REALITY_ENGINE_IMPLEMENTATION_SPEC.md` §1–§3, §4, §7.

Design decisions worth knowing:

1. **A Reality is a record of what happened, not a handle to a live process.** It carries
   enough to *re-create* a generation and an honest statement of whether re-creation will be
   identical. Anything reconstructible is not stored twice; anything lossy is stored.
2. **`stream` travels with every resolved mask.** ADR-013: `resid_post(6) == resid_pre(7)`,
   so a mask without a stream point is ambiguous.
3. **Resolved config is frozen at creation.** `resolved.fingerprint` hashes the *resolved*
   masks so a config cannot be edited after the fact without detection (invariant I-4).
4. **Text is derived.** `decode(token_ids) == text` is checked on write (I-2), which means the
   content block cannot drift from the tokens that produced it.
5. **Failures are first-class.** A `fault` block exists so a failed generation is a record,
   not a missing row.
6. **No timestamps in hashed fields**, so a fingerprint is stable across replays.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from core.errors import InvalidTransition, InvariantViolation, SchemaError
from core.schema.intervention import Stream


# --------------------------------------------------------------------------- #
# Ids
# --------------------------------------------------------------------------- #
def new_id(prefix: str) -> str:
    """ULID-ish: time-ordered prefix + random suffix. No coordination, sorts by creation."""
    ts = int(time.time() * 1000)
    return f"{prefix}_{ts:013d}{uuid.uuid4().hex[:10]}"


# --------------------------------------------------------------------------- #
# Enumerations
# --------------------------------------------------------------------------- #
class RelationType(str, Enum):
    ROOT = "root"
    CONTINUATION = "continuation"
    FORK = "fork"
    FANOUT = "fanout"
    COMBINE = "combine"


class RealityState(str, Enum):
    PLANNED = "planned"
    VALIDATED = "validated"
    EXECUTING = "executing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class StopReason(str, Enum):
    STOP = "stop"
    LENGTH = "length"
    GUARDRAIL = "guardrail"
    USER = "user"
    CANCEL = "cancel"
    ERROR = "error"


class CacheMode(str, Enum):
    REUSED = "reused"
    RECOMPUTED = "recomputed"
    NONE = "none"


class Replayability(str, Enum):
    EXACT = "exact"
    CONFIG_EQUIVALENT = "config_equivalent"
    APPROXIMATE = "approximate"
    UNAVAILABLE = "unavailable"


class FaultKind(str, Enum):
    GUARDRAIL = "guardrail"
    RUNTIME = "runtime"
    OOM = "oom"
    CANCELLED = "cancelled"
    INVALID_CACHE = "invalid_cache"


# Legal transitions (REALITY spec §4). Anything not listed is rejected.
_TRANSITIONS: dict[RealityState, frozenset[RealityState]] = {
    RealityState.PLANNED: frozenset({RealityState.VALIDATED, RealityState.REJECTED}),
    RealityState.VALIDATED: frozenset({RealityState.EXECUTING, RealityState.REJECTED}),
    RealityState.EXECUTING: frozenset(
        {RealityState.COMPLETED, RealityState.PAUSED, RealityState.FAILED}
    ),
    RealityState.PAUSED: frozenset({RealityState.EXECUTING, RealityState.FAILED}),
    RealityState.COMPLETED: frozenset(),   # terminal; branching creates children
    RealityState.FAILED: frozenset(),      # terminal; a retry is a NEW reality
    RealityState.REJECTED: frozenset(),    # terminal
}


# --------------------------------------------------------------------------- #
# Value objects
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ModelIdentity:
    id: str
    family: str
    revision: str
    weight_hash: str
    tokenizer_revision: str
    tokenizer_hash: str
    precision: str

    def __post_init__(self) -> None:
        for name in ("id", "family", "revision", "weight_hash",
                     "tokenizer_revision", "tokenizer_hash", "precision"):
            if not getattr(self, name):
                raise SchemaError(f"ModelIdentity.{name} is required (reproducibility, §10.3)")

    def compatibility_key(self) -> tuple[str, ...]:
        """Exactly the fields that make a checkpoint reusable (BRANCHING §5)."""
        return (self.id, self.revision, self.weight_hash,
                self.tokenizer_hash, self.precision)


@dataclass(frozen=True)
class RuntimeIdentity:
    adapter: str
    version: str
    engine: str | None = None
    engine_version: str | None = None
    cuda: str | None = None

    def compatibility_key(self) -> tuple[str, ...]:
        return (self.adapter, self.version, self.engine or "",
                self.engine_version or "", self.cuda or "")


@dataclass(frozen=True)
class DeviceInfo:
    gpu: str | None = None
    vram_gb: float | None = None
    count: int = 0
    class_name: str = "cpu"


@dataclass(frozen=True)
class BatchInfo:
    size: int = 1
    sequence_index: int = 0
    siblings_in_batch: int = 1
    sequential: bool = False


@dataclass(frozen=True)
class ResolvedMask:
    """An intervention resolved to concrete token positions at a concrete stream point.

    `stream` is part of the identity of the mask, not decoration (ADR-013).
    """
    intervention_id: str
    layer: int
    stream: Stream
    token_range: tuple[int, int]
    alpha_raw: float
    applies_at: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "intervention_id": self.intervention_id,
            "layer": self.layer,
            "stream": self.stream.value,
            "token_range": list(self.token_range),
            "alpha_raw": self.alpha_raw,
            "applies_at": self.applies_at,
        }


@dataclass(frozen=True)
class StepRecord:
    step: int
    alpha: float | None
    top1: int
    margin: float
    guardrail: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"step": self.step, "alpha": self.alpha, "top1": self.top1,
                "margin": self.margin, "guardrail": self.guardrail}


@dataclass(frozen=True)
class Fault:
    kind: FaultKind
    detail: str
    recovered_from: str | None = None
    attempts: int = 1


@dataclass(frozen=True)
class CostRecord:
    prompt_tokens: int = 0
    gen_tokens: int = 0
    gpu_ms: float | None = None
    usd: float | None = None
    prefill_ms: float | None = None
    ttft_ms: float | None = None
    decode_ms_per_token: float | None = None


@dataclass(frozen=True)
class CheckpointMeta:
    """Metadata only. The tensors live in the artifact store, keyed by `checkpoint_id`."""
    checkpoint_id: str
    token_index: int
    kv_digest: str
    position_ids_digest: str
    attention_mask_digest: str
    rng_state_digest: str | None
    model_compat: tuple[str, ...]
    runtime_compat: tuple[str, ...]
    size_bytes: int
    created_at: float
    expires_at: float | None = None
    pinned: bool = False

    def is_expired(self, now: float | None = None) -> bool:
        if self.expires_at is None:
            return False
        return (now if now is not None else time.time()) > self.expires_at

    def compatible_with(self, model: ModelIdentity, runtime: RuntimeIdentity) -> bool:
        return (self.model_compat == model.compatibility_key()
                and self.runtime_compat == runtime.compatibility_key())


# --------------------------------------------------------------------------- #
# Token history (separate from the Reality so it can be shared by fan-out siblings)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TokenHistory:
    """Prompt + generated ids, kept explicit because text is lossy and ids are not."""
    prompt_ids: tuple[int, ...]
    generated_ids: tuple[int, ...]

    @property
    def prompt_len(self) -> int:
        return len(self.prompt_ids)

    @property
    def all_ids(self) -> tuple[int, ...]:
        return self.prompt_ids + self.generated_ids

    @property
    def total_len(self) -> int:
        return len(self.prompt_ids) + len(self.generated_ids)


# --------------------------------------------------------------------------- #
# The Reality
# --------------------------------------------------------------------------- #
@dataclass
class Reality:
    """A reproducible generation trajectory and its configuration."""

    reality_id: str
    conversation_id: str
    turn_index: int
    label: str
    model: ModelIdentity
    runtime: RuntimeIdentity
    config_hash: str
    resolved_fingerprint: str
    token_history: TokenHistory
    sampling_mode: str
    relation_type: RelationType = RelationType.ROOT
    parent_ids: tuple[str, ...] = ()
    fork_at_token: int | None = None
    cycle_id: str | None = None
    sibling_ids: tuple[str, ...] = ()
    resolved_masks: tuple[ResolvedMask, ...] = ()
    guardrail_max_repeat: float | None = None
    temperature: float = 0.0
    top_p: float = 1.0
    seed: int | None = None
    max_new_tokens: int = 256
    state: RealityState = RealityState.PLANNED
    stop_reason: StopReason | None = None
    cache_mode: CacheMode = CacheMode.NONE
    cache_from_token: int | None = None
    checkpoint_id: str | None = None
    device: DeviceInfo = field(default_factory=DeviceInfo)
    batch: BatchInfo = field(default_factory=BatchInfo)
    steps: tuple[StepRecord, ...] = ()
    control_cards: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    fault: Fault | None = None
    cost: CostRecord = field(default_factory=CostRecord)
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None
    schema_version: str = "2.0"
    # The specs in force, kept verbatim so the compiler can reason about inherited
    # interventions when this Reality becomes someone's parent.
    active_specs: tuple[Any, ...] = ()
    prompt_ids_digest: str = ""
    # R-04: context identity. Position and attention-mask digests are recorded because a
    # cache is only valid for the positions and visible text it was computed over.
    position_ids_digest: str = ""
    attention_mask_digest: str = ""
    guardrail_records: tuple[dict[str, Any], ...] = ()
    # A live cache handle for children to reuse. Never serialised: it is a runtime object,
    # and its durable form is a checkpoint in the artifact store.
    cache_handle: Any = None
    # What the compiler priced for *this* run, persisted so "planned" and "actual" stay
    # distinguishable after a reload (Phase 1.1).
    #
    # It cannot be recomputed later: the parent may have gained children, a checkpoint may
    # have expired, and the requested context is gone. Without this field a reader looking at
    # a stored Reality can see what execution did but has no way to know what it was told to
    # expect, which is precisely the confusion §5 of the Phase 1.1 brief forbids.
    #
    # A plain dict rather than a typed object because it is a *record of a decision already
    # made*, not an input to anything: nothing reads it to decide behaviour, and typing it
    # would invite exactly that.
    executed_plan: dict[str, Any] | None = None
    # How this run's prompt token ids came to be (Phase 1.2).
    #
    # `{}` means *not recorded* - a document written before Phase 1.2, or a caller that did
    # not say. It must never be read as "text, reconstructed" and it must never be read as
    # "exact": the two are different facts and the UI renders the difference. A populated
    # block has the shape produced by `core.continuation.provenance_of`:
    #
    #   source            "parent_history" | "parent_history+appended_text" | "request_ids"
    #                     | "text" | "recorded_ids"
    #   exact             bool - were the ids taken from a stored sequence rather than
    #                     re-derived from text?
    #   parent_reality_id str | None, parent_token_count int | None
    #   appended_tokens   int - how many ids this run appended after the parent's sequence
    #   tokenizer_hash / model_id / model_revision - the identity the sequence is valid under
    #   sequence_digest   digest of the full prompt id sequence, so ancestry can be checked
    #                     without comparing text or shipping arrays
    token_provenance: dict[str, Any] = field(default_factory=dict)
    # Filled by the caller that has a tokenizer. The engine never assumes a tokenizer is
    # available on the CPU path, so text is attached rather than computed here.
    text: str | None = None

    # -- derived ---------------------------------------------------------- #
    @property
    def prompt_len(self) -> int:
        return self.token_history.prompt_len

    @property
    def gen_tokens(self) -> int:
        return len(self.token_history.generated_ids)

    @property
    def is_terminal(self) -> bool:
        return self.state in {
            RealityState.COMPLETED, RealityState.FAILED, RealityState.REJECTED
        }

    def replayable(self) -> Replayability:
        """Computed, never stored as user input (I-8). We can only make an exactness claim
        when the generation was greedy and carries no schedule-dependent state."""
        if self.state is not RealityState.COMPLETED:
            return Replayability.UNAVAILABLE
        if self.fault is not None:
            return Replayability.APPROXIMATE
        if self.sampling_mode == "greedy":
            return Replayability.EXACT
        return Replayability.CONFIG_EQUIVALENT

    def replay_basis(self) -> dict[str, Any]:
        """The recorded facts the replayability claim rests on.

        Published beside the verdict so a reader can check it instead of trusting it. Every
        value comes from this document; nothing here is inferred from the absence of a field.
        """
        return {
            "state": self.state.value,
            "stop_reason": self.stop_reason.value if self.stop_reason is not None else None,
            "sampling": self.sampling_mode,
            "temperature": self.temperature,
            "fault_kind": self.fault.kind.value if self.fault is not None else None,
        }

    def replay_note(self) -> str:
        """One sentence explaining the replayability verdict, naming the actual reason.

        Why this exists: the route used to explain *any* non-exact verdict as "sampled
        decoding". A run that paused on the repetition guardrail, or failed on the runtime, was
        therefore described as sampled while being greedy — a false statement about the run,
        produced by the interface. Decoding strategy and completion are separate facts and are
        reported separately here, in this order:

        1. an unfinished run has nothing to replay, whatever its sampling;
        2. a finished run with a fault replays its configuration, not necessarily its ending;
        3. sampling decides exact-vs-configuration among fault-free finished runs.
        """
        verdict = self.replayable()
        sampling = self.sampling_mode
        where = {
            RealityState.PLANNED: "has not started",
            RealityState.VALIDATED: "has not started",
            RealityState.EXECUTING: "is still running",
            RealityState.PAUSED: "stopped before finishing",
            RealityState.REJECTED: "was refused by the compiler",
            RealityState.FAILED: "failed",
        }.get(self.state)

        if verdict is Replayability.UNAVAILABLE:
            reason = self._stop_reason_sentence() if self.state is RealityState.PAUSED else ""
            fault = f" ({self.fault.kind.value})" if self.fault is not None else ""
            return (
                f"not replayable: this run {where or self.state.value}{fault}. "
                f"{reason}"
                f"Replay concerns a finished sequence; {sampling} decoding does not change that."
            ).strip()

        if verdict is Replayability.APPROXIMATE:
            kind = self.fault.kind.value if self.fault is not None else "fault"
            return (
                f"approximate: the run finished but a {kind} interrupted it, so replaying the same "
                f"configuration reproduces the configuration and not necessarily the point at "
                f"which it stopped. Decoding was {sampling}."
            )

        if verdict is Replayability.EXACT:
            return (
                "exact: greedy decoding on a finished, fault-free run — replaying the recorded "
                "ids on this runtime should reproduce these tokens."
            )

        return (
            f"configuration only: decoding was sampled (temperature {self.temperature}), so "
            f"replay reproduces the configuration, not the tokens."
        )

    def _stop_reason_sentence(self) -> str:
        """Why a paused run stopped, in the vocabulary the run itself recorded."""
        if self.stop_reason is None:
            return ""
        if self.stop_reason is StopReason.GUARDRAIL:
            return (
                "It was halted by the repetition guardrail, which detects repeated token ids "
                "only. "
            )
        if self.stop_reason is StopReason.LENGTH:
            return "It reached its token budget. "
        if self.stop_reason is StopReason.CANCEL:
            return "It was cancelled. "
        if self.stop_reason is StopReason.ERROR:
            return "It hit an error. "
        return ""

    def ancestry(self) -> tuple[str, ...]:
        return self.parent_ids

    def as_dict(self) -> dict[str, Any]:
        """Serialisation. Deterministic key order, no timestamps inside hashed blocks."""
        return {
            "reality_id": self.reality_id,
            "schema_version": self.schema_version,
            "conversation_id": self.conversation_id,
            "turn_index": self.turn_index,
            "label": self.label,
            "relation": {
                "type": self.relation_type.value,
                "parent_ids": list(self.parent_ids),
                "fork_at_token": self.fork_at_token,
                "sibling_ids": list(self.sibling_ids),
                "cycle_id": self.cycle_id,
            },
            "model": {
                "id": self.model.id, "family": self.model.family,
                "revision": self.model.revision, "weight_hash": self.model.weight_hash,
                "tokenizer_revision": self.model.tokenizer_revision,
                "tokenizer_hash": self.model.tokenizer_hash,
                "precision": self.model.precision,
            },
            "generation": {
                "sampling": {"mode": self.sampling_mode, "temperature": self.temperature,
                             "top_p": self.top_p, "seed": self.seed},
                "max_new_tokens": self.max_new_tokens,
                "stop_reason": self.stop_reason.value if self.stop_reason else None,
            },
            "config": {
                "config_hash": self.config_hash,
                "resolved": {
                    "position_masks": [m.as_dict() for m in self.resolved_masks],
                    "fingerprint": self.resolved_fingerprint,
                },
            },
            "execution": {
                "runtime": {"adapter": self.runtime.adapter, "version": self.runtime.version,
                            "engine": self.runtime.engine,
                            "engine_version": self.runtime.engine_version,
                            "cuda": self.runtime.cuda},
                "device": {"gpu": self.device.gpu, "vram_gb": self.device.vram_gb,
                           "count": self.device.count, "class": self.device.class_name},
                "batch": {"size": self.batch.size, "sequence_index": self.batch.sequence_index,
                          "siblings_in_batch": self.batch.siblings_in_batch,
                          "sequential": self.batch.sequential},
                "cache": {"mode": self.cache_mode.value, "from_token": self.cache_from_token,
                          "checkpoint_id": self.checkpoint_id},
                "steps": [s.as_dict() for s in self.steps],
            },
            "content": {
                "prompt_ids_digest": self.prompt_ids_digest,
                "position_ids_digest": self.position_ids_digest,
                "attention_mask_digest": self.attention_mask_digest,
                "prompt_token_ids": list(self.token_history.prompt_ids),
                "token_ids": list(self.token_history.generated_ids),
                "text": self.text,
                "start_token": self.prompt_len,
                "end_token": self.token_history.total_len,
            },
            "validation": {
                "control_cards": list(self.control_cards),
                "flags": list(self.flags),
                "replayable": self.replayable().value,
                # Derived at read time from the recorded facts, never stored as input (I-8),
                # and never a claim about a run that has not finished.
                "replay_note": self.replay_note(),
                "replay_basis": self.replay_basis(),
            },
            "guardrail": {
                "max_repeat_ratio": self.guardrail_max_repeat,
                "records": list(self.guardrail_records),
                "scope": "repetition_only",
            },
            "cost": {"prompt_tokens": self.cost.prompt_tokens or self.prompt_len,
                     "gen_tokens": self.cost.gen_tokens or self.gen_tokens,
                     "gpu_ms": self.cost.gpu_ms, "usd": self.cost.usd,
                     "prefill_ms": self.cost.prefill_ms, "ttft_ms": self.cost.ttft_ms,
                     "decode_ms_per_token": self.cost.decode_ms_per_token},
            "fault": None if self.fault is None else {
                "kind": self.fault.kind.value, "detail": self.fault.detail,
                "recovered_from": self.fault.recovered_from,
                "attempts": self.fault.attempts},
            "state": self.state.value,
            # `null` means the plan was not recorded (a document written before Phase 1.1, or
            # a run that never reached planning). The UI must render that as "not recorded",
            # never as "no plan".
            "executed_plan": self.executed_plan,
            "token_provenance": dict(self.token_provenance or {}),
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }

    # -- lifecycle -------------------------------------------------------- #
    def transition(self, to: RealityState, *, now: float | None = None) -> None:
        """Guarded state change. Illegal transitions raise, they do not warn."""
        allowed = _TRANSITIONS[self.state]
        if to not in allowed:
            raise InvalidTransition(
                f"cannot move {self.state.value} -> {to.value}; "
                f"allowed: {sorted(s.value for s in allowed)}",
                from_state=self.state.value, to_state=to.value)
        if self.state is RealityState.COMPLETED:
            raise InvalidTransition("completed Realities are immutable (ADR-007)")
        self.state = to
        if to is RealityState.COMPLETED:
            self.completed_at = now if now is not None else time.time()

    def complete(self, stop_reason: StopReason, *, now: float | None = None) -> None:
        self.stop_reason = stop_reason
        self.transition(RealityState.COMPLETED, now=now)

    def fail(self, kind: FaultKind, detail: str, *, now: float | None = None) -> None:
        self.fault = Fault(kind=kind, detail=detail)
        self.stop_reason = StopReason.ERROR if kind is not FaultKind.GUARDRAIL else StopReason.GUARDRAIL
        self.transition(RealityState.FAILED, now=now)

    def pause(self) -> None:
        self.transition(RealityState.PAUSED)

    def resume(self) -> None:
        self.transition(RealityState.EXECUTING)


# --------------------------------------------------------------------------- #
# Provenance fingerprint (I-4)
# --------------------------------------------------------------------------- #
def resolved_fingerprint(masks: tuple[ResolvedMask, ...]) -> str:
    """Hash of the resolved masks. Detects post-hoc config edits."""
    payload = [m.as_dict() for m in masks]
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


# --------------------------------------------------------------------------- #
# Provenance audit (I-3, I-7, I-8 and §7's nine questions)
# --------------------------------------------------------------------------- #
PROVENANCE_QUESTIONS = (
    "model_weights",
    "tokenizer",
    "config_and_masks",
    "parent_and_fork",
    "cache_mode",
    "runtime_and_batch",
    "control_cards",
    "replayability",
    "fault",
)


def provenance_report(r: Reality) -> dict[str, Any]:
    """Answer the nine questions from storage alone (spec §7).

    `ok` is False if any answer that must exist for a completed Reality is missing.
    """
    answers: dict[str, Any] = {
        "model_weights": r.model.weight_hash,
        "tokenizer": r.model.tokenizer_hash,
        "config_and_masks": {"config_hash": r.config_hash,
                             "resolved_fingerprint": r.resolved_fingerprint,
                             "n_masks": len(r.resolved_masks)},
        "parent_and_fork": {"parents": list(r.parent_ids), "fork_at_token": r.fork_at_token,
                            "relation": r.relation_type.value},
        "cache_mode": {"mode": r.cache_mode.value, "from_token": r.cache_from_token},
        "runtime_and_batch": {"adapter": r.runtime.adapter, "version": r.runtime.version,
                              "batch": r.batch.size},
        "control_cards": list(r.control_cards),
        "replayability": r.replayable().value,
        "fault": None if r.fault is None else r.fault.kind.value,
    }

    missing: list[str] = []
    if r.state is RealityState.COMPLETED:
        for q in ("model_weights", "tokenizer", "runtime_and_batch"):
            if not answers[q]:
                missing.append(q)
        if not answers["config_and_masks"]["config_hash"]:
            missing.append("config_and_masks")
        if r.text is None:
            missing.append("text")

    return {"answers": answers, "missing": missing, "ok": not missing}


def check_invariant_2(r: Reality, tokenizer: Any) -> bool:
    """I-2: decode(token_ids) == text. `tokenizer` is anything with .decode(list[int])."""
    if r.text is None:
        raise InvariantViolation("I-2: text is not set; cannot verify derivation")
    decoded = tokenizer.decode(list(r.token_history.generated_ids))
    if decoded != r.text:
        raise InvariantViolation(
            "I-2: decoded tokens do not match stored text",
            decoded=decoded[:120], stored=r.text[:120])
    return True
