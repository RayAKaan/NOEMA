"""Repetition guardrail (Track E).

Source: `docs/INFERENCE_CONTROL_SPEC.md` §7 and exp5c, which derived the threshold from
labelled data: `token_repetition >= 0.40` gave 5 true positives and 0 false positives on
n = 10 continuations.

**What this is.** A token-id degeneracy detector. It notices when a continued generation
starts looping on the same ids.

**What this is not.** It is not a quality metric, not a semantic-correctness check, and not
evidence that a steering vector "worked". exp9 measured a case where the target effect
reversed at alpha=8 while the output stayed fluent — this guardrail would report nothing
there. That gap is deliberate and is surfaced in the UI rather than papered over. The class
name and the surface strings say `repetition`, never `quality`.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import Enum

# Derived from exp5c. Not a tunable "magic number": changing it invalidates that evidence.
DEFAULT_THRESHOLD = 0.40
# How many trailing tokens the ratio is computed over. Short windows bound the cost and the
# detection latency; the ratio is meaningless on 2 tokens.
DEFAULT_WINDOW = 24


class TripAction(str, Enum):
    PAUSE = "pause"        # stop generating, keep state, ask the user
    ABORT = "abort"        # stop and mark the Reality failed
    REJECT = "reject"      # refuse to accept the step at all (used by the API pre-flight)


@dataclass(frozen=True)
class GuardResult:
    """Structured, serialisable, and recorded in provenance."""

    tripped: bool
    ratio: float
    threshold: float
    window: int
    repeated_token: int | None = None
    repeated_count: int = 0
    action: TripAction = TripAction.PAUSE
    detector: str = "token_repetition_ratio_v1"

    def as_dict(self) -> dict[str, object]:
        return {
            "detector": self.detector,
            "tripped": self.tripped,
            "ratio": round(self.ratio, 4),
            "threshold": self.threshold,
            "window": self.window,
            "repeated_token": self.repeated_token,
            "repeated_count": self.repeated_count,
            "action": self.action.value,
            "scope": "repetition_only",
        }


@dataclass
class RepetitionGuard:
    """Stateful but deterministic: same token stream -> same verdicts, always."""

    threshold: float = DEFAULT_THRESHOLD
    window: int = DEFAULT_WINDOW
    action: TripAction = TripAction.PAUSE
    _seen: list[int] = field(default_factory=list)
    _tripped: bool = False

    def reset(self) -> None:
        self._seen.clear()
        self._tripped = False

    # -- the measure --------------------------------------------------------- #
    def ratio(self, token_ids: list[int] | None = None) -> float:
        """`1 - unique/total` over the trailing window.

        0.0 = every token distinct. 1.0 = a single token repeated. This is exp5c's detector
        and nothing else: no logprobs, no embeddings, no semantics.
        """
        ids = self._seen if token_ids is None else token_ids
        if len(ids) < 2:
            return 0.0
        window = ids[-self.window:]
        return 1.0 - (len(set(window)) / len(window))

    def dominant(self) -> tuple[int | None, int]:
        if not self._seen:
            return None, 0
        window = self._seen[-self.window:]
        token, count = Counter(window).most_common(1)[0]
        return token, count

    # -- the check ----------------------------------------------------------- #
    def check(self, token_id: int, *, total_len: int = 0) -> GuardResult:
        """Feed one generated token; get a verdict.

        Once tripped, stays tripped until `reset()`: a caller that ignores the warning must
        not be able to talk it back down mid-generation.
        """
        self._seen.append(token_id)
        if self._tripped:
            token, count = self.dominant()
            return GuardResult(tripped=True, ratio=self.ratio(), threshold=self.threshold,
                               window=self.window, repeated_token=token,
                               repeated_count=count, action=self.action)

        # Below a minimum length the ratio is not meaningful; report 0 and never trip.
        if len(self._seen) < max(4, self.window // 3):
            return GuardResult(tripped=False, ratio=0.0, threshold=self.threshold,
                               window=self.window, action=self.action)

        value = self.ratio()
        if value >= self.threshold:
            self._tripped = True
            token, count = self.dominant()
            return GuardResult(tripped=True, ratio=value, threshold=self.threshold,
                               window=self.window, repeated_token=token,
                               repeated_count=count, action=self.action)
        return GuardResult(tripped=False, ratio=value, threshold=self.threshold,
                           window=self.window, action=self.action)

    def check_sequence(self, token_ids: list[int]) -> GuardResult:
        """Offline form, used to re-check a stored Reality. Same arithmetic."""
        self.reset()
        result = GuardResult(tripped=False, ratio=0.0, threshold=self.threshold,
                             window=self.window, action=self.action)
        for token in token_ids:
            result = self.check(token)
        return result

    @property
    def tripped(self) -> bool:
        return self._tripped


# --------------------------------------------------------------------------- #
# Provenance record
# --------------------------------------------------------------------------- #
def provenance_entry(result: GuardResult, step: int) -> dict[str, object]:
    """What goes into `Reality.steps[].guardrail` and the audit trail.

    `scope` is written into every record so a downstream reader cannot mistake this for a
    quality signal (the standing instruction: never describe it as one).
    """
    return {
        "step": step,
        "detector": result.detector,
        "value": round(result.ratio, 4),
        "threshold": result.threshold,
        "tripped": result.tripped,
        "action": result.action.value,
        "scope": "repetition_only",
        "note": "detects repeated token ids; says nothing about meaning or quality",
    }
