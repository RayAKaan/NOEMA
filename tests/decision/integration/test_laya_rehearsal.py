"""Rehearsal: the whole Phase 1.5 evaluation chain, run on this machine without weights.

The chain is config -> adapter -> real pinned server -> orchestrator -> policy gate -> metrics ->
result document. Every link is already tested on its own; this file runs them *together* and then
holds the document up to `result_schema.py`, because the failure mode that matters for a phase that
executes somewhere else is not a broken link but a chain that produces a document nobody checks.

What it does not do: claim a LAYA number. The service here is `experiments/laya/stub_service.py`
answering a fixed label, so the accuracies below are properties of the stub. Nothing is written to
`results/` — `evaluate()` is called directly, and the harness's `write_result()` is never reached.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("laya.serve", reason="the pinned LAYA release is not installed here")
pytest.importorskip("fastapi", reason="laya[serve] extras are not installed here")
pytest.importorskip("uvicorn", reason="laya[serve] extras are not installed here")

ROOT = Path(__file__).resolve().parents[3]
for path in (ROOT / "experiments" / "laya", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import result_schema  # noqa: E402
import stub_service  # noqa: E402
from evaluation import evaluate  # noqa: E402

from core.decision import PolicyConfig  # noqa: E402

REVISION = "55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851"
CONFIGS = ROOT / "experiments" / "laya" / "configs"


def config(name: str, url: str) -> dict:
    """The committed config with the service moved to the stub's port.

    The hybrid keeps its own `secondary` block, so the port has to move there too — a mismatch that
    would otherwise surface as "secondary unreachable" while a service is plainly running.
    """
    document = json.loads((CONFIGS / name).read_text(encoding='utf-8'))
    document["base_url"] = url
    if isinstance(document.get("secondary"), dict):
        document["secondary"]["base_url"] = url
    return document


@pytest.fixture(scope="module")
def service():
    app = stub_service.build_app(alias="english", revision=REVISION)
    with stub_service.running_service(app) as url:
        yield url


def run(provider: str, document: dict, split: str = "val") -> dict:
    return asyncio.run(evaluate(provider, split=split, config=document,
                                policy=PolicyConfig(), records_path=None))


def test_a_laya_run_produces_a_document_the_schema_accepts(service):
    document = run("laya", config("laya_english.json", service))

    assert document["evaluated"] is True
    assert document["provider_status"]["ready"] is True
    assert document["provider_status"]["checkpoint_revision"] == REVISION
    assert result_schema.validate(document) == []
    comparable = result_schema.comparable_fields(document)
    assert comparable["accuracy"] is True
    assert comparable["actionable_rate"] is True, "the harness runs a model provider in suggest mode"
    assert comparable["brier"] is True, "the stub returns a distribution, so calibration is defined"


def test_the_laya_document_records_what_produced_it(service):
    document = run("laya", config("laya_english.json", service))
    assert document["dataset"]["version"] == "1.0.0"
    assert document["dataset"]["digest"].startswith("sha256:")
    assert document["capabilities"]["version"] == "0.5.6"
    assert document["capabilities"]["checkpoint"].startswith("convaiinnovations/laya@")


def test_a_hybrid_run_records_which_arm_answered_and_the_schema_accepts_it(service):
    document = run("hybrid", config("hybrid_english.json", service))

    assert result_schema.validate(document) == []
    assert document["evaluated"] is True
    assert document["arms"]["primary"]["n"] > 0, "v3 answers most rows itself"
    assert "secondary" in document["arms"], (
        "the rows where v3 said `other` must show LAYA answering, or the hybrid is v3 with a "
        "second health check")
    assert document["arm_counts"]["secondary"] >= 1
    assert document["arm_counts"]["deferred"] == (document["arms"]["primary"]["n"]
                                                  + document["arms"]["secondary"]["n"]
                                                  - (document["examples"]
                                                     - document["arm_counts"]["deferred"]))
    covered = sum(row["n"] for row in document["arms"].values())
    assert covered <= document["examples"]


def test_the_hybrid_really_overrides_the_primary_on_a_deferred_label(service):
    """The stub answers `continue_chat` always; v3 is right on some of those rows and wrong here.

    If the second arm were decorative, the hybrid's accuracy would equal v3's and no row would be
    attributed to `secondary`. Both are asserted, so the number cannot be explained away.
    """
    deterministic = run("deterministic", None)
    hybrid = run("hybrid", config("hybrid_english.json", service))

    assert hybrid["arms"].get("secondary", {}).get("n", 0) >= 1
    assert hybrid["accuracy"] < deterministic["accuracy"], (
        "a constant second arm must cost accuracy on the rows it overrides; equal accuracy would "
        "mean the override never happened")


def test_a_not_evaluated_document_is_shaped_differently_and_says_why():
    """No service, no number — and the schema insists the two shapes stay distinct."""
    dead = config("laya_english.json", "http://127.0.0.1:9")     # nothing listens on port 9
    document = run("laya", dead)

    assert document["evaluated"] is False
    assert document["reason"]
    assert "accuracy" not in document
    assert result_schema.validate(document) == []


def test_a_rehearsal_writes_no_result_file(service):
    """The guard that keeps a stub's answer out of `results/` and out of a manifest."""
    before = {path.name for path in (ROOT / "experiments" / "laya" / "results").glob("*.json")}
    run("laya", config("laya_english.json", service))
    after = {path.name for path in (ROOT / "experiments" / "laya" / "results").glob("*.json")}
    assert before == after
