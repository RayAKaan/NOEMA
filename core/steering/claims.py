"""What NOEMA may say about a steering direction, and when it may say it.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.8, `docs/DECISIONS.md`
ADR-020, `docs/INFERENCE_CONTROL_SPEC.md` §7.

The phase's exit criteria allow two honest outcomes: a **measured** direction with a bounded
claim, or a **decision that the control ships as explicitly exploratory**. This environment
cannot measure a direction (that needs Phase 1.7's qualified host), so what is implemented here
is the mechanism that makes the second outcome *enforceable rather than aspirational*:

1. **A direction has a provenance class.** `MEASURED_ARTEFACT` means a versioned vector file
   with a manifest of how it was derived and what it was measured on. `SYNTHETIC_PLACEHOLDER`
   means a deterministic stand-in used by the fake adapter. The second can never carry a
   semantic claim — the type system is the only thing standing between a demo and a lie, since
   a placeholder direction *does* move the fake model's output.
2. **A claim is bounded by what was measured.** `DirectionManifest.claim` must name the axis,
   the prompts and the size of the effect; `is_semantic_claim` refuses the vocabulary the
   roadmap forbids ("more philosophical", "better", "works", any quality adjective).
3. **The UI copy comes from the record, not from a template literal.** `badge()` is the only
   sanctioned wording, so a screen cannot invent a stronger one.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum
from typing import Any

from core.errors import NoemaError


class ClaimRefused(NoemaError):
    """The manifest asks to say more than its evidence supports."""

    code = "STEERING_CLAIM_REFUSED"


class ClaimStatus(str, Enum):
    UNMEASURED = "unmeasured"
    MEASURED = "measured"
    FAILED = "failed"      # measured, and the effect was not there
    RETIRED = "retired"


class DirectionSource(str, Enum):
    MEASURED_ARTEFACT = "measured_artefact"
    SYNTHETIC_PLACEHOLDER = "synthetic_placeholder"


EXPLORATORY_COPY = (
    "Exploratory direction. Its output was not measured on real model weights, so NOEMA "
    "makes no claim about what it means — only that the control reached the model."
)
MEASURED_COPY = "Measured direction."

# Vocabulary the roadmap §Phase 1.8 forbids in any shipped claim.
FORBIDDEN = (
    "more philosophical", "more creative", "smarter", "better", "improves", "improved",
    "works", "working", "high quality", "higher quality", "enhances", "boost",
)
_FORBIDDEN_RE = re.compile("|".join(re.escape(w) for w in FORBIDDEN), re.IGNORECASE)

# A permitted claim must contain at least one of these: an axis, a number, or a named set.
_EVIDENCE_RE = re.compile(r"(\d|alpha|α|prompt|seed|layer|token|pt\b|%)", re.IGNORECASE)


@dataclass(frozen=True)
class Measurement:
    """What was measured, described precisely enough to be re-run."""

    prompt_set_digest: str
    prompts: int
    alphas: tuple[float, ...]
    seeds: int
    metric: str
    axis: str
    effect: float
    failure_rate: float

    def as_dict(self) -> dict[str, Any]:
        return {"prompt_set_digest": self.prompt_set_digest, "prompts": self.prompts,
                "alphas": list(self.alphas), "seeds": self.seeds, "metric": self.metric,
                "axis": self.axis, "effect": self.effect,
                "failure_rate": self.failure_rate}


@dataclass(frozen=True)
class DirectionManifest:
    """A versioned direction and everything NOEMA is permitted to say about it."""

    direction_id: str
    version: str
    source: DirectionSource
    hidden_width: int
    layer: int
    stream: str
    vector_digest: str
    derived_by: str                       # e.g. "contrastive extraction, 40 pairs"
    measurement: Measurement | None = None
    claim: str = ""
    status: ClaimStatus = ClaimStatus.UNMEASURED
    notes: str = ""

    def __post_init__(self) -> None:
        # Validation runs at construction: a manifest that exists is a manifest that has been
        # checked, so there is no window in which an unchecked one can be registered or shown.
        self.validate()

    # -- the rule ---------------------------------------------------------- #
    def validate(self) -> DirectionManifest:
        if not self.vector_digest:
            raise ClaimRefused("a direction without a digest cannot be identified later")
        if self.source is DirectionSource.SYNTHETIC_PLACEHOLDER:
            if self.status is not ClaimStatus.UNMEASURED:
                raise ClaimRefused(
                    "a synthetic placeholder cannot be recorded as measured: it moves a fake "
                    "model, which is not evidence about a real one"
                )
            if self.claim:
                raise ClaimRefused(
                    "a synthetic placeholder cannot carry a claim; the control is exploratory"
                )
            if self.measurement is not None:
                raise ClaimRefused("a synthetic placeholder has nothing to measure")
            return self

        # A real artefact: measured claims are allowed, but only bounded ones.
        if self.status is ClaimStatus.MEASURED:
            if self.measurement is None:
                raise ClaimRefused("a measured claim requires a measurement record")
            if not self.claim:
                raise ClaimRefused("a measured direction must state its measured claim")
            forbidden = _FORBIDDEN_RE.search(self.claim)
            if forbidden:
                raise ClaimRefused(
                    f"claim uses forbidden vocabulary: {forbidden.group(0)}")
            if not _EVIDENCE_RE.search(self.claim):
                raise ClaimRefused(
                    "a claim must name the axis, the prompts or the size of the effect; "
                    "an adjective is not a result"
                )
        else:
            forbidden = _FORBIDDEN_RE.search(self.claim) if self.claim else None
            if forbidden:
                raise ClaimRefused(
                    f"an unmeasured direction cannot use {forbidden.group(0)}")
        return self

    # -- what the UI shows -------------------------------------------------- #
    @property
    def badge(self) -> str:
        if self.source is DirectionSource.SYNTHETIC_PLACEHOLDER:
            return "exploratory · not measured"
        if self.status is ClaimStatus.MEASURED:
            return "measured"
        if self.status is ClaimStatus.FAILED:
            return "measured · no effect"
        return "not measured"

    @property
    def disclosure(self) -> str:
        if self.source is DirectionSource.SYNTHETIC_PLACEHOLDER:
            return EXPLORATORY_COPY
        if self.status is ClaimStatus.MEASURED:
            return MEASURED_COPY
        return EXPLORATORY_COPY

    def as_dict(self) -> dict[str, Any]:
        return {
            "direction_id": self.direction_id, "version": self.version,
            "source": self.source.value, "status": self.status.value,
            "layer": self.layer, "stream": self.stream, "hidden_width": self.hidden_width,
            "vector_digest": self.vector_digest, "derived_by": self.derived_by,
            "claim": self.claim, "badge": self.badge, "disclosure": self.disclosure,
            "measurement": self.measurement.as_dict() if self.measurement else None,
            "notes": self.notes,
        }


def is_semantic_claim(text: str) -> bool:
    """True when a string asserts *what* a direction means rather than *that* it was applied."""
    return bool(_FORBIDDEN_RE.search(text))


class DirectionRegistry:
    """The directions this build knows about. Nothing else may name a direction."""

    def __init__(self, manifests: Iterable[DirectionManifest] = ()) -> None:
        self._by_id: dict[str, DirectionManifest] = {}
        for manifest in manifests:
            self.register(manifest)

    def register(self, manifest: DirectionManifest) -> DirectionManifest:
        manifest.validate()
        if manifest.direction_id in self._by_id:
            raise ClaimRefused(f"direction {manifest.direction_id} is already registered")
        self._by_id[manifest.direction_id] = manifest
        return manifest

    def get(self, direction_id: str) -> DirectionManifest:
        try:
            return self._by_id[direction_id]
        except KeyError:
            raise ClaimRefused(f"unknown direction {direction_id}") from None

    def __len__(self) -> int:
        return len(self._by_id)

    def __iter__(self) -> Iterator[DirectionManifest]:
        return iter(self._by_id.values())

    def measured(self) -> list[DirectionManifest]:
        return [m for m in self._by_id.values() if m.status is ClaimStatus.MEASURED]


    def as_payload(self) -> dict[str, Any]:
        """What `/api/steering` returns. `measured_any` lets the UI hide empty claim space."""
        return {
            "directions": [m.as_dict() for m in self._by_id.values()],
            "measured_any": bool(self.measured()),
            "phase": "1.8",
            "outcome": ("measured direction available" if self.measured()
                        else "shipped as explicitly exploratory (ADR-020)"),
        }


def placeholder_direction(hidden_width: int, layer: int, stream: str,
                          vector_digest: str) -> DirectionManifest:
    """The manifest the fake adapter's hash-derived direction must carry."""
    return DirectionManifest(
        direction_id="placeholder.deterministic",
        version="0",
        source=DirectionSource.SYNTHETIC_PLACEHOLDER,
        hidden_width=hidden_width,
        layer=layer,
        stream=stream,
        vector_digest=vector_digest,
        derived_by="deterministic hash of the intervention identity (adapters/fakemodel.py)",
        status=ClaimStatus.UNMEASURED,
        notes="exists so the control path can be exercised without a model; carries no meaning",
    ).validate()
