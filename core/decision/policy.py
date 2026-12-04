"""The policy gate: the only thing that may turn a provider's answer into an actionable one.

Everything a provider returns is untrusted. The gate re-derives, from the request and the answer
alone, whether the answer is *permitted*; it never asks the provider for permission and never
takes its word for its own validity.

The order of the checks is deliberate. Cheap structural facts (is this even the right shape?) come
before semantic ones (is this label allowed here?), so a malformed answer is rejected without the
system reasoning about its content.

One rule deserves its own paragraph. **A confidence threshold may only be used if somebody
calibrated it.** `PolicyConfig.min_confidence` is therefore paired with `calibrated`, and
constructing a config that sets a threshold without calibration raises. This is the difference
between "we filtered at 0.8" and "we filtered at 0.8 and measured what that bought on held-out
data"; only the second is a policy, and upstream documents that uncalibrated probabilities are
over-confident.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from .contracts import DecisionRequest, DecisionResult, Status
from .taxonomy import NON_ACTIONABLE, allowed_labels, is_supported, operation_for


@dataclass(frozen=True)
class PolicyConfig:
    """What this deployment is willing to act on.

    Defaults are the conservative ones: nothing is actionable unless the provider is confident in
    the sense the gate can check (`route == "auto"` when the provider reports a route), the answer
    is not an abstention, the state was not truncated, and the label is in the taxonomy *and* was
    offered.
    """

    name: str = "default"
    require_route_auto: bool = True
    min_confidence: float | None = None
    calibrated: bool = False
    allow_non_actionable: bool = False
    #: Set when a task can name existing objects; the gate then re-checks they still exist.
    #: Returning False for a label the answer names makes the answer `rejected`.
    object_exists: Callable[[str], bool] | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.min_confidence is not None:
            if not self.calibrated:
                raise ValueError(
                    "min_confidence requires calibrated=True: an uncalibrated probability "
                    "threshold is a number, not a policy (upstream reports over-confidence "
                    "before calibration)")
            if not 0.0 < self.min_confidence <= 1.0:
                raise ValueError("min_confidence must be in (0, 1]")


@dataclass(frozen=True)
class PolicyVerdict:
    """The gate's judgement. `actionable` is the only field a caller may act on."""

    status: Status
    label: str | None
    reasons: tuple[str, ...] = ()
    actionable: bool = False

    def to_wire(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "label": self.label,
            "actionable": self.actionable,
            "reasons": list(self.reasons),
        }


def _reject(reasons: list[str]) -> PolicyVerdict:
    return PolicyVerdict(status=Status.REJECTED, label=None, reasons=tuple(reasons))


def check_shape(result: DecisionResult) -> list[str]:
    """Structural validity. Returns a list of problems; empty means well-formed."""
    problems: list[str] = []
    if not isinstance(result, DecisionResult):
        return ["not a DecisionResult"]
    if not isinstance(result.status, Status):
        problems.append("status is not a Status")
    label = result.decision.label
    if label is not None and (not isinstance(label, str) or not label.strip()):
        problems.append("label is not a non-empty string")

    probs = result.decision.probabilities
    if probs:
        if not isinstance(probs, Mapping):
            problems.append("probabilities is not a mapping")
        else:
            for key, value in probs.items():
                if not isinstance(key, str) or not key.strip():
                    problems.append("probabilities has a non-string key")
                    break
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    problems.append(f"probability for {key!r} is not a number")
                    break
                if not 0.0 <= float(value) <= 1.0:
                    problems.append(f"probability for {key!r} is outside [0, 1]")
                    break
            else:
                total = sum(float(v) for v in probs.values())
                if abs(total - 1.0) > 0.02:
                    # Not fatal by itself — a service may return unnormalised scores — but the
                    # gate refuses to treat unnormalised numbers as probabilities downstream.
                    problems.append(f"probabilities sum to {total:.3f}, not 1")

    confidence = result.decision.confidence
    if confidence is not None and not (0.0 <= float(confidence) <= 1.0):
        problems.append("confidence is outside [0, 1]")

    for member in result.decision.prediction_set:
        if not isinstance(member, str) or not member.strip():
            problems.append("prediction_set holds a non-string member")
            break
    return problems


def evaluate(
    request: DecisionRequest,
    result: DecisionResult,
    config: PolicyConfig | None = None,
) -> PolicyVerdict:
    """Decide whether `result` may be shown (and, later, acted on) for `request`."""
    config = config or PolicyConfig()

    if result.request_id != request.request_id:
        return _reject(["request_id_mismatch"])

    problems = check_shape(result)
    if problems:
        return PolicyVerdict(status=Status.INVALID_RESPONSE, label=None,
                             reasons=tuple(problems), actionable=False)

    # The provider's own verdicts are honoured before anything else: an abstention is an answer,
    # and "unbound" means the state looked unlike anything the provider knows how to read.
    if result.abstain:
        return PolicyVerdict(status=Status.ABSTAINED, label=None,
                             reasons=("provider_abstained",), actionable=False)
    if result.unbound:
        return PolicyVerdict(status=Status.UNBOUND, label=None,
                             reasons=("provider_unbound",), actionable=False)
    if result.truncated:
        return _reject(["state_truncated: the provider read only part of the state"])

    if result.status in (Status.UNAVAILABLE, Status.TIMEOUT, Status.INVALID_RESPONSE,
                         Status.FALLBACK):
        return PolicyVerdict(status=result.status, label=None,
                             reasons=(f"provider_status_{result.status.value}",),
                             actionable=False)
    if result.status in (Status.REJECTED, Status.AMBIGUOUS):
        return PolicyVerdict(status=result.status, label=result.decision.label,
                             reasons=(f"provider_status_{result.status.value}",), actionable=False)

    label = result.decision.label
    if label is None:
        return _reject(["missing_label"])

    permitted = set(allowed_labels(request.available_options))
    if label not in permitted:
        return _reject([f"label_not_offered:{label}"])

    if not is_supported(label):
        return _reject([f"operation_unsupported:{operation_for(label) or label}"])

    foreign = [member for member in result.decision.prediction_set if member not in permitted]
    if foreign:
        return _reject([f"prediction_set_not_offered:{','.join(sorted(foreign))}"])

    if config.require_route_auto and result.route is not None and result.route != "auto":
        return PolicyVerdict(status=Status.AMBIGUOUS, label=label,
                             reasons=(f"route_{result.route}",), actionable=False)

    if config.min_confidence is not None:
        confidence = result.decision.confidence
        if confidence is None:
            return _reject(["min_confidence_configured_but_provider_gave_none"])
        if float(confidence) < config.min_confidence:
            return PolicyVerdict(status=Status.AMBIGUOUS, label=label,
                                 reasons=(f"confidence_{float(confidence):.3f}_below_"
                                          f"{config.min_confidence:.3f}",), actionable=False)

    if label in NON_ACTIONABLE and not config.allow_non_actionable:
        # A provider that answers "clarify" or "other" has not identified an operation. That is a
        # useful fact about the request and a useless thing to act on.
        return PolicyVerdict(status=Status.ABSTAINED, label=label,
                             reasons=(f"non_actionable_label:{label}",), actionable=False)

    if config.object_exists is not None and not config.object_exists(label):
        return _reject([f"object_missing:{label}"])

    return PolicyVerdict(status=Status.SUGGESTED, label=label, reasons=(), actionable=True)
