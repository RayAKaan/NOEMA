"""The result schema: what a stored number is allowed to look like.

These tests matter because the schema is what stops a failed run from becoming a zero in a table.
Each rejection below is a shape a well-meaning edit would otherwise produce.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "experiments" / "laya") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "laya"))

import result_schema  # noqa: E402


def document(**overrides) -> dict:
    """A minimal well-formed *evaluated* document, extended by `overrides`."""
    base = {
        "provider": "laya",
        "split": "test",
        "mode": "suggest",
        "examples": 1,
        "dataset": {"name": "interaction_intent_independent", "version": "1.0.0",
                    "digest": "sha256:abc", "path": "experiments/laya/datasets/x.jsonl"},
        "provider_status": {"provider": "laya", "ready": True, "state": "ready", "detail": ""},
        "wall_clock_ms": 12.5,
        "evaluated": True,
        "failure_count": 0,
        "failures": [],
        "accuracy": 0.5,
        "macro_f1": 0.5,
        "per_class": {"clarify": {"support": 1, "precision": 1.0, "recall": 1.0, "f1": 1.0}},
        "confusion": {"clarify": {"clarify": 1}},
        "clarify_recall": 1.0,
        "other_recall": 0.0,
        "abstention_rate": 0.0,
        "actionable_rate": 0.0,
        "coverage": 1.0,
        "latency_ms": {"p50": 1.0, "p95": 1.0, "mean": 1.0, "n": 1},
        "by_difficulty": {"clear": {"n": 1, "accuracy": 1.0}},
        "per_example": [{"example_id": "x-1", "expected": "clarify", "label": "clarify",
                         "correct": True, "difficulty": "clear", "status": "suggested",
                         "verdict": "abstained", "latency_ms": 1.0}],
    }
    base.update(overrides)
    return base


def test_a_well_formed_evaluated_document_passes():
    assert result_schema.validate(document()) == []


def test_a_well_formed_not_evaluated_document_passes():
    failed = document(evaluated=False, reason="provider is not ready on this machine")
    for key in result_schema.FORBIDDEN_WHEN_NOT_EVALUATED:
        failed.pop(key, None)
    assert result_schema.validate(failed) == []


def test_an_accuracy_beside_evaluated_false_is_refused():
    """The exact shape that turns a run that could not happen into a number in a table."""
    failed = document(evaluated=False, reason="service was not running")
    problems = result_schema.validate(failed)
    assert any("accuracy" in problem for problem in problems)


def test_a_not_evaluated_document_must_say_why():
    failed = document(evaluated=False)
    for key in result_schema.FORBIDDEN_WHEN_NOT_EVALUATED:
        failed.pop(key, None)
    assert any("say why" in problem for problem in result_schema.validate(failed))


def test_a_document_without_a_dataset_digest_is_refused():
    assert result_schema.validate(document(dataset={"version": "1.0.0", "path": "x"})) != []


def test_the_per_example_count_must_match_the_example_count():
    assert any("per_example" in problem
               for problem in result_schema.validate(document(examples=2)))


def test_a_per_class_row_missing_recall_is_refused():
    broken = document(per_class={"clarify": {"support": 1, "precision": 1.0, "f1": 1.0}})
    assert any("recall" in problem for problem in result_schema.validate(broken))


def test_a_hybrid_arm_block_must_carry_n_and_accuracy():
    broken = document(arms={"secondary": {"n": 3}})
    assert any("accuracy" in problem for problem in result_schema.validate(broken))
    assert result_schema.validate(document(arms={"secondary": {"n": 3, "accuracy": 0.5}})) == []


def test_actionable_rate_comparability_must_match_the_mode():
    assert any("suggest" in problem for problem in
               result_schema.validate(document(mode="shadow", actionable_rate_comparable=True)))
    assert result_schema.validate(document(mode="suggest",
                                           actionable_rate_comparable=True)) == []


def test_comparable_fields_name_the_three_traps():
    model = result_schema.comparable_fields(document())
    assert model["accuracy"] is True
    assert model["actionable_rate"] is True

    shadow = result_schema.comparable_fields(document(mode="shadow"))
    assert shadow["actionable_rate"] is False, "a shadow run reports 0.0 by construction"
    assert shadow["accuracy"] is True, "label-level metrics are mode-independent"

    no_probabilities = result_schema.comparable_fields(document(brier=None, ece=None))
    assert no_probabilities["brier"] is False, (
        "a deterministic ruleset returns no distribution, so calibration has nothing to compare")


def test_every_stored_result_still_validates():
    """The files that are already committed are evidence; the schema must fit them, not vice versa."""
    results = sorted((ROOT / "experiments" / "laya" / "results").glob("eval_*.json"))
    assert results, "no stored results to check"
    problems = {path.name: result_schema.validate(json.loads(path.read_text(encoding='utf-8')))
                for path in results}
    assert {name: found for name, found in problems.items() if found} == {}
