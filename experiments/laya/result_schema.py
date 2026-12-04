"""The shape of a stored evaluation result, declared once and checked.

Why a schema rather than trust: a result file is the only evidence a later phase has that a number
was produced by a run rather than typed into a report. The Phase 1.5 brief asks for "result
schemas" to be verified before execution, so this module states what `evaluation.py` must write,
and `verify_preflight.py` applies it to every file already in `results/`.

Two shapes exist and both are legal:

* **evaluated** — the provider answered: accuracy, per-class, confusion, coverage, latency.
* **not evaluated** — the provider could not answer: `evaluated` is false and `reason` says why,
  and there must be *no* accuracy field, because a missing measurement is not a zero.

A document that mixes the two (an accuracy with `evaluated: false`) is rejected: that combination
is how a run that failed becomes a number in a table.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

#: Keys every result document carries, whatever happened.
REQUIRED_ALWAYS: tuple[tuple[str, type | tuple[type, ...]], ...] = (
    ("provider", str),
    ("split", str),
    ("mode", str),
    ("examples", int),
    ("dataset", dict),
    ("provider_status", dict),
    ("wall_clock_ms", (int, float)),
    ("evaluated", bool),
    ("failure_count", int),
    ("failures", list),
)

#: Keys an evaluated document carries in addition.
REQUIRED_EVALUATED: tuple[tuple[str, type | tuple[type, ...]], ...] = (
    ("accuracy", (int, float)),
    ("macro_f1", (int, float)),
    ("per_class", dict),
    ("confusion", dict),
    ("clarify_recall", (int, float)),
    ("other_recall", (int, float)),
    ("abstention_rate", (int, float)),
    ("actionable_rate", (int, float)),
    ("coverage", (int, float)),
    ("latency_ms", dict),
    ("by_difficulty", dict),
    ("per_example", list),
)

#: Keys a document that could not be evaluated must *not* carry.
FORBIDDEN_WHEN_NOT_EVALUATED = ("accuracy", "macro_f1", "per_class", "confusion", "coverage",
                                "selective_accuracy", "brier", "ece", "per_example")

#: `name` is deliberately not required: the nine result files written before Phase 1.4.1 record
#: `version`/`digest`/`path` and no `name`. They are frozen evidence, they are not rewritten, and a
#: schema that rejected them would be asking the record to match the tool instead of the reverse.
#: `verify_preflight.py` reports them as a warning naming the field they predate.
DATASET_KEYS = ("version", "digest", "path")
DATASET_RECOMMENDED = ("name",)
STATUS_KEYS = ("provider", "ready", "state", "detail")
LATENCY_KEYS = ("p50", "p95", "mean", "n")
PER_CLASS_KEYS = ("support", "precision", "recall", "f1")
EXAMPLE_KEYS = ("example_id", "expected", "label", "correct", "difficulty", "status", "verdict",
                "latency_ms")
ARM_KEYS = ("n", "accuracy")


def _problems_for_mapping(document: Mapping[str, Any], keys: Iterable[str], what: str) -> list[str]:
    return [f"{what} is missing {key!r}" for key in keys if key not in document]


def validate(document: Any) -> list[str]:
    """Every problem with `document`; an empty list means it is a well-formed result."""
    if not isinstance(document, Mapping):
        return ["a result must be a JSON object"]

    problems: list[str] = []
    for key, kind in REQUIRED_ALWAYS:
        if key not in document:
            problems.append(f"missing {key!r}")
        elif not isinstance(document[key], kind) or isinstance(document[key], bool) and kind is int:
            problems.append(f"{key!r} is {type(document[key]).__name__}, expected {kind}")
    if problems:
        return problems

    problems += _problems_for_mapping(document["dataset"], DATASET_KEYS, "dataset")
    problems += _problems_for_mapping(document["provider_status"], STATUS_KEYS, "provider_status")

    evaluated = document["evaluated"]
    if not evaluated:
        for key in FORBIDDEN_WHEN_NOT_EVALUATED:
            if key in document:
                problems.append(f"{key!r} is present on a document that was not evaluated")
        if not document.get("reason"):
            problems.append("a document that was not evaluated must say why in 'reason'")
        return problems

    for key, kind in REQUIRED_EVALUATED:
        if key not in document:
            problems.append(f"missing {key!r}")
    if problems:
        return problems

    for name, row in document["per_class"].items():
        problems += _problems_for_mapping(row, PER_CLASS_KEYS, f"per_class[{name}]")
    problems += _problems_for_mapping(document["latency_ms"], LATENCY_KEYS, "latency_ms")

    for name, row in document.get("arms", {}).items():
        problems += _problems_for_mapping(row, ARM_KEYS, f"arms[{name}]")

    examples = document["per_example"]
    if len(examples) != document["examples"]:
        problems.append(f"per_example has {len(examples)} rows for {document['examples']} examples")
    for index, row in enumerate(examples):
        missing = [key for key in EXAMPLE_KEYS if key not in row]
        if missing:
            problems.append(f"per_example[{index}] is missing {missing}")
            break

    if document.get("actionable_rate_comparable") is True and document["mode"] != "suggest":
        problems.append("actionable_rate_comparable is true but the run was not in suggest mode")
    return problems


def comparable_fields(document: Mapping[str, Any]) -> dict[str, bool]:
    """Which headline numbers may be compared with another provider's run, and which may not.

    Three things break comparability and none of them shows up in the number itself:

    * `actionable_rate` is `mode is SUGGEST and verdict.actionable`, so a shadow run reports 0.0;
    * `brier`/`ece` are `None` for a provider that returns no distribution (a deterministic
      ruleset), so they cannot be compared *to* it — only between providers that both have them;
    * `selective_accuracy` is defined on the answering subset, so it moves with `coverage`: two
      providers with different coverage are choosing different subsets to be right about.
    """
    evaluated = bool(document.get("evaluated"))
    suggest = document.get("mode") == "suggest"
    has_probabilities = document.get("brier") is not None
    return {
        "accuracy": evaluated,
        "macro_f1": evaluated,
        "per_class": evaluated,
        "by_difficulty": evaluated,
        "coverage": evaluated,
        "selective_accuracy": evaluated,
        "actionable_rate": evaluated and suggest,
        "brier": evaluated and has_probabilities,
        "ece": evaluated and has_probabilities,
        "latency_ms": evaluated,
    }
