"""The interaction-intent taxonomy — versioned, small, and mapped to operations that exist.

Two constraints shape this file:

1. **No label for an operation NOEMA does not have.** Each label names a `supported_operation`
   drawn from `NOEMA_OPERATIONS`, which lists what the product actually does (the four views, the
   branch/compare/inspect actions, the intervention surface, the continuation path). A label whose
   operation is missing would be a promise the rest of the system cannot keep, and the policy gate
   would have to refuse it every time — which is a taxonomy bug, not a model bug.

2. **The question is static.** `question_definition()` returns a copy of a version-controlled
   dict. Nothing in a request can add, rename or reorder options: the taxonomy is the allowlist,
   and the normaliser intersects it with what the current state can act on.

Option *ordering* is deliberately separated (`ordered_criteria`) because the upstream project
documents order sensitivity for `choice` questions, and the evaluation has to be able to permute
the options and measure whether the answer moves.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence

TAXONOMY_VERSION = "1.0.0"

#: Every operation NOEMA can actually perform on the user's behalf. Kept deliberately coarse:
#: these are the actions the intent taxonomy is allowed to point at.
NOEMA_OPERATIONS: dict[str, str] = {
    "generation.continue": "run or continue a generation in the current conversation",
    "view.switch": "change the active view (chat / explore / graph / compare)",
    "view.explore": "open the explore view over a generation",
    "reality.inspect": "open a Reality's inspector (runtime, plan, tokens, checkpoint)",
    "reality.compare": "compare two or more existing Realities",
    "reality.branch": "create a new branch from an existing Reality",
    "intervention.configure": "set an intervention (stream, layer, alpha) before the next run",
    "runtime.explain": "explain what the runtime recorded for a run",
    "composite": "perform more than one of the above",
    "clarify": "ask the user what they meant",
    "none": "do nothing; no supported operation is being requested",
}

#: label -> (meaning, operation). The order here is the canonical order used everywhere unless a
#: caller explicitly permutes it for a sensitivity experiment.
INTENT_TAXONOMY: dict[str, tuple[str, str]] = {
    "continue_chat": (
        "Continue or respond within an ordinary conversation.",
        "generation.continue",
    ),
    "switch_view": (
        "Change the application view or interaction mode.",
        "view.switch",
    ),
    "explore_generation": (
        "Explore or navigate generated content or trajectories.",
        "view.explore",
    ),
    "inspect_reality": (
        "Inspect a particular existing Reality or its runtime data.",
        "reality.inspect",
    ),
    "compare_realities": (
        "Compare two or more existing generation Realities.",
        "reality.compare",
    ),
    "branch_from_reality": (
        "Create a new continuation from an identified existing Reality.",
        "reality.branch",
    ),
    "request_intervention": (
        "Request an intervention that may influence future generation.",
        "intervention.configure",
    ),
    "explain_runtime": (
        "Ask for an explanation of execution, cache or checkpoint behaviour.",
        "runtime.explain",
    ),
    "multi_step": (
        "Request multiple distinct NOEMA operations.",
        "composite",
    ),
    "clarify": (
        "The intended operation cannot be determined safely.",
        "clarify",
    ),
    "other": (
        "The request does not map to an available NOEMA operation.",
        "none",
    ),
}

LABELS: tuple[str, ...] = tuple(INTENT_TAXONOMY)

#: Labels that must never be acted on automatically, whatever the probability. They are answers
#: about *not knowing*, and the correct response is to ask rather than to guess.
NON_ACTIONABLE: frozenset[str] = frozenset({"clarify", "other"})

_INSTRUCTIONS = (
    "Identify the single NOEMA operation explicitly requested by the user. "
    "Do not infer an operation that was not requested. When the request contains multiple "
    "distinct operations choose multi_step. When no supported intent is clear choose clarify "
    "or other."
)


def allowed_labels(available_options: Iterable[str] | None = None) -> tuple[str, ...]:
    """The taxonomy labels that are also offered for this request.

    Unknown offered labels are dropped rather than raising: the caller building a request may
    know about a label this taxonomy does not, and the safe intersection is what a provider is
    allowed to answer with.
    """
    if available_options is None:
        return LABELS
    offered = set(available_options)
    return tuple(label for label in LABELS if label in offered)


def operation_for(label: str) -> str | None:
    entry = INTENT_TAXONOMY.get(label)
    return entry[1] if entry else None


def is_supported(label: str) -> bool:
    """Whether NOEMA can perform the operation this label names."""
    operation = operation_for(label)
    return operation is not None and operation in NOEMA_OPERATIONS


def question_definition(labels: Sequence[str] | None = None) -> dict[str, dict[str, object]]:
    """The `questions` payload for a `choice` question, in canonical (or supplied) order.

    Only `choice` is built. `noul` and `score` are not part of this phase: they were measured by
    upstream to be label- and wording-sensitive, and a yes/no question posed to a model that
    over-claims confidence is the wrong thing to put in front of a user's decision.
    """
    chosen = list(labels if labels is not None else LABELS)
    criteria: dict[str, str] = {}
    for label in chosen:
        entry = INTENT_TAXONOMY.get(label)
        if entry is None:
            raise ValueError(f"unknown taxonomy label {label!r}")
        criteria[label] = entry[0]
    return {
        "interaction_intent": {
            "type": "choice",
            "instructions": _INSTRUCTIONS,
            "criteria": criteria,
        }
    }


def ordered_criteria(order: Sequence[str] | None = None) -> tuple[str, ...]:
    """Option order for an experiment. Same labels, same criteria text, different order."""
    return tuple(order) if order is not None else LABELS


def taxonomy_digest() -> str:
    """Stable digest of the taxonomy, recorded with every decision for reproducibility.

    A decision record that does not say which taxonomy it was made under cannot be compared with
    one made under a later taxonomy, and the two will be compared by somebody.
    """
    payload = json.dumps(
        {
            "version": TAXONOMY_VERSION,
            "labels": {k: {"meaning": v[0], "operation": v[1]} for k, v in INTENT_TAXONOMY.items()},
            "instructions": _INSTRUCTIONS,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()
