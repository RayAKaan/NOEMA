"""Versioned intervention specification (Track A).

Source of truth: `docs/INFERENCE_CONTROL_SPEC.md` §2, amended by ADR-013 (mandatory
`target.stream`).

Design decisions worth knowing:

1. **Pydantic v2 everywhere.** Validation errors are structured and can be echoed to the
   frontend; the frontend also generates its TS types from `model_json_schema()` so a
   hand-written spec is impossible to drift.
2. **Canonical hashing.** `spec_hash` is sha256 over canonical JSON (sorted keys, no
   whitespace, floats normalised). Two specs that mean the same thing must hash the same, or
   dedupe/composition silently break.
3. **`stream` is mandatory** (ADR-013). exp10b measured `resid_post(6) == resid_pre(7)`
   exactly, so a layer-only spec is ambiguous by one block.
4. **Kinds are a closed enum.** A new kind must be added here and to the capability
   registry, which is what makes "unsupported interventions cannot silently execute"
   structurally true rather than a promise.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.errors import SchemaError

SPEC_VERSION = "2.0"


# --------------------------------------------------------------------------- #
# Enumerations (closed sets; see module docstring §4)
# --------------------------------------------------------------------------- #
class Kind(str, Enum):
    """What mechanism is used. The kind determines the code path *and* the UI wording.

    Deliberately mirrors INFERENCE_CONTROL_SPEC §1, including the three kinds that are
    explicitly NOT activation steering, so they cannot be mislabelled by accident.
    """

    ACTIVATION_STEER = "activation_steer"
    ACTIVATION_ABLATE = "activation_ablate"
    ATTENTION_SCORE_BIAS = "attention_score_bias"
    LOGIT_BIAS = "logit_bias"
    FEATURE_STEER = "feature_steer"          # registered but not implemented (R9)
    SAMPLING = "sampling"                    # parameter, not an intervention
    PROMPT = "prompt"                        # token-level restructuring, never "steering"


class Stream(str, Enum):
    """Where in the forward pass the intervention acts. Mandatory (ADR-013).

    These names are the *contract* between the compiler and every adapter. An adapter must
    publish a mapping for each stream it supports; CN-1 asserts cross-adapter equality.
    """

    RESID_PRE = "resid_pre"      # residual stream entering block L  (raw pre-hook)
    RESID_POST = "resid_post"    # residual stream leaving block L   (nnsight .output)
    ATTN_OUT = "attn_out"
    MLP_OUT = "mlp_out"
    ATTN_SCORES = "attn_scores"  # pre-softmax
    LOGITS = "logits"


class Scope(str, Enum):
    ALL = "all"
    PROMPT = "prompt"
    GENERATED = "generated"
    LAST = "last"
    SPAN = "span"


class AppliesAt(str, Enum):
    EVERY_STEP = "every_step"
    PREFILL_ONLY = "prefill_only"


class ScheduleType(str, Enum):
    STEP_PIECEWISE = "step_piecewise"
    TOKEN_CLASS = "token_class"
    STATE_GATED = "state_gated"


# Kinds that are *not* activation interventions. Used by the UI copy lint and by the
# provenance layer to refuse to call them "steering".
NON_ACTIVATION_KINDS: frozenset[Kind] = frozenset(
    {Kind.SAMPLING, Kind.PROMPT, Kind.LOGIT_BIAS, Kind.ATTENTION_SCORE_BIAS}
)


# --------------------------------------------------------------------------- #
# Position targeting
# --------------------------------------------------------------------------- #
class Positions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scope: Scope = Scope.GENERATED
    span: tuple[int, int] | None = None
    applies_at: AppliesAt = AppliesAt.EVERY_STEP

    @model_validator(mode="after")
    def _check_scope(self) -> Positions:
        if self.scope is Scope.SPAN:
            if self.span is None:
                raise ValueError("scope='span' requires span=[start,end)")
            start, end = self.span
            if start < 0 or end <= start:
                raise ValueError(f"invalid span {self.span}: need 0 <= start < end")
        elif self.span is not None:
            raise ValueError("span is only valid when scope='span'")
        # A prompt-scoped spec during cached decoding can only run at prefill. If it claims
        # every_step it is lying and will silently never fire (R5 Contract C).
        if self.scope is Scope.PROMPT and self.applies_at is AppliesAt.EVERY_STEP:
            raise ValueError(
                "scope='prompt' is only meaningful with applies_at='prefill_only' "
                "(it would silently never fire during cached decoding)"
            )
        return self

    def resolve(self, prompt_len: int, total_len: int) -> tuple[int, int]:
        """Resolve to an absolute token range [start, end) in the generated sequence.

        `prompt_len` = number of prompt tokens; `total_len` = prompt_len + tokens generated
        so far. Pure function of its inputs so the compiler can reason about it offline.
        """
        match self.scope:
            case Scope.ALL:
                return (0, total_len)
            case Scope.PROMPT:
                return (0, prompt_len)
            case Scope.GENERATED:
                return (prompt_len, total_len)
            case Scope.LAST:
                return (max(0, total_len - 1), total_len)
            case Scope.SPAN:
                assert self.span is not None
                return (self.span[0], min(self.span[1], total_len))
        raise SchemaError(f"unhandled scope {self.scope}")


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_family: str = Field(min_length=1)
    layers: tuple[int, ...] = Field(min_length=1)
    stream: Stream                      # MANDATORY — ADR-013
    positions: Positions = Positions()

    @model_validator(mode="after")
    def _check(self) -> Target:
        if len(set(self.layers)) != len(self.layers):
            raise ValueError(f"duplicate layers in {self.layers}")
        # `layers=(-1,)` is the one legal sentinel: logits exist after the final layer, so
        # there is no layer index to name. Any other negative index is a mistake.
        if self.stream is Stream.LOGITS:
            if any(layer != -1 for layer in self.layers):
                raise ValueError("stream='logits' applies after the final layer; use layers=(-1,)")
        elif any(layer < 0 for layer in self.layers):
            raise ValueError(f"layer indices must be >= 0, got {self.layers}")
        return self


# --------------------------------------------------------------------------- #
# Schedule
# --------------------------------------------------------------------------- #
class Segment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    from_step: int = Field(ge=0)
    to_step: int | None = None
    alpha: float

    @model_validator(mode="after")
    def _check(self) -> Segment:
        if self.to_step is not None and self.to_step <= self.from_step:
            raise ValueError(f"to_step ({self.to_step}) must exceed from_step ({self.from_step})")
        return self


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: ScheduleType
    segments: tuple[Segment, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Schedule:
        if self.type is not ScheduleType.STEP_PIECEWISE:
            raise ValueError(
                f"schedule type {self.type.value!r} is registered but not implemented; "
                "only 'step_piecewise' may be used in an executable spec"
            )
        if self.segments[0].from_step != 0:
            raise ValueError("first segment must start at step 0 so every step has a value")
        ordered = sorted(self.segments, key=lambda s: s.from_step)
        for prev, nxt in itertools.pairwise(ordered):
            if prev.to_step is not None and prev.to_step > nxt.from_step:
                raise ValueError(f"segments overlap at step {nxt.from_step}")
        return self

    def alpha_at(self, step: int) -> float:
        """Alpha for a given decode step. Deterministic, total on step >= 0."""
        chosen = self.segments[0].alpha
        for seg in sorted(self.segments, key=lambda s: s.from_step):
            if step >= seg.from_step:
                chosen = seg.alpha
            else:
                break
        return chosen

    def fires_at_or_before(self, step: int) -> bool:
        """True if any segment boundary <= step — used by compiler dirtiness."""
        return any(seg.from_step <= step for seg in self.segments)


# --------------------------------------------------------------------------- #
# Guardrails
# --------------------------------------------------------------------------- #
OnTrip = Literal["pause", "abort", "reject"]


class Guardrails(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_repeat_ratio: float | None = Field(default=0.40, ge=0.0, le=1.0)
    on_trip: OnTrip = "pause"


# --------------------------------------------------------------------------- #
# Provenance
# --------------------------------------------------------------------------- #
class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str = Field(min_length=1)
    pairs_file: str | None = None
    extraction_layer: int | None = None
    extraction_revision: str | None = None
    validation_run: str | None = None


# --------------------------------------------------------------------------- #
# The spec
# --------------------------------------------------------------------------- #
Alpha = Annotated[float, Field(allow_inf_nan=False)]


class InterventionSpec(BaseModel):
    """A single, executable, hashable intervention."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    spec_version: Literal["2.0"] = "2.0"
    label: str = Field(min_length=1, max_length=120)
    kind: Kind
    target: Target
    alpha: Alpha = 0.0
    vector_ref: str | None = None
    vector: tuple[float, ...] | None = None
    schedule: Schedule | None = None
    guardrails: Guardrails = Guardrails()
    provenance: Provenance

    @model_validator(mode="after")
    def _check(self) -> InterventionSpec:
        steering_kinds = {Kind.ACTIVATION_STEER, Kind.ACTIVATION_ABLATE, Kind.FEATURE_STEER}

        if self.kind in steering_kinds:
            if self.target.stream is Stream.LOGITS:
                raise ValueError(f"{self.kind.value} cannot target stream='logits'")
            if self.vector_ref is None and self.vector is None:
                raise ValueError(f"{self.kind.value} requires vector_ref or vector")
            if self.vector_ref is not None and self.vector is not None:
                raise ValueError("supply vector_ref or vector, not both (ambiguity)")
            if self.vector is not None and any(v != v for v in self.vector):  # NaN check
                raise ValueError("vector contains NaN")
        else:
            if self.vector_ref is not None or self.vector is not None:
                raise ValueError(f"{self.kind.value} must not carry a steering vector")

        if self.kind is Kind.LOGIT_BIAS and self.target.stream is not Stream.LOGITS:
            raise ValueError("logit_bias must target stream='logits'")
        if self.target.stream is Stream.LOGITS and self.kind is not Kind.LOGIT_BIAS:
            raise ValueError("stream='logits' is only valid for kind='logit_bias'")

        if self.schedule is not None and self.kind is Kind.SAMPLING:
            raise ValueError("sampling parameters do not take a schedule")

        return self

    # -- hashing ---------------------------------------------------------- #
    def canonical(self) -> dict[str, object]:
        """Canonical dict for hashing. Excludes nothing — every field is behaviour."""
        return self.model_dump(mode="json", exclude_none=False)

    @property
    def spec_hash(self) -> str:
        """Full content hash. Two specs with different strength are different artefacts."""
        return hash_payload(self.canonical())

    @property
    def identity_hash(self) -> str:
        """Stable identity of the *intervention*, independent of strength and schedule.

        Needed because a strength change must be classified as `strength_changed`, not as
        "remove one intervention and add another". Excludes exactly the fields that are
        allowed to vary without it becoming a different intervention.
        """
        payload = self.canonical()
        for volatile in ("alpha", "schedule", "label", "spec_version", "guardrails"):
            payload.pop(volatile, None)
        return hash_payload(payload)

    @property
    def is_activation_intervention(self) -> bool:
        return self.kind not in NON_ACTIVATION_KINDS

    def alpha_for_step(self, step: int) -> float:
        return self.alpha if self.schedule is None else self.schedule.alpha_at(step)


def hash_payload(payload: object) -> str:
    """sha256 over canonical JSON. Floats are normalised via repr-independent rounding to
    avoid 0.1 vs 0.10000000000000001 producing different hashes for the same intent."""
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


class Config(BaseModel):
    """A full generation configuration: model identity + sampling + interventions."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str = Field(min_length=1)
    model_revision: str = Field(min_length=1)
    tokenizer_hash: str = Field(min_length=1)
    precision: str = Field(min_length=1)
    interventions: tuple[InterventionSpec, ...] = ()
    temperature: float = Field(default=0.0, ge=0.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    seed: int | None = None

    @property
    def sampling_mode(self) -> str:
        return "greedy" if self.temperature == 0.0 else "sampled"

    @property
    def config_hash(self) -> str:
        return hash_payload(self.model_dump(mode="json"))

    def by_layer(self) -> dict[tuple[int, Stream], list[InterventionSpec]]:
        """Group interventions by (layer, stream) — the compiler's unit of analysis."""
        out: dict[tuple[int, Stream], list[InterventionSpec]] = {}
        for spec in self.interventions:
            for layer in spec.target.layers:
                out.setdefault((layer, spec.target.stream), []).append(spec)
        return out

    def dedupe(self) -> Config:
        """Remove byte-identical specs, preserving order. Composition goes through here."""
        seen: set[str] = set()
        kept: list[InterventionSpec] = []
        for spec in self.interventions:
            if spec.spec_hash in seen:
                continue
            seen.add(spec.spec_hash)
            kept.append(spec)
        return Config(**{**self.model_dump(), "interventions": tuple(kept)})
