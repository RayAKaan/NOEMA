"""The Phase 1.5 candidate configurations: pins, arms and paths, checked as data.

A configuration is the one artefact that a person on another host will trust without reading the
report, so it is checked rather than reviewed. `verify_preflight.py` runs the same checks as a
command; these run them as tests, where a regression is impossible to forget.

The pin checks need the pinned release importable (`laya` from `services/laya/requirements.lock`).
Where it is not installed they are skipped with a reason, because NOEMA must not depend on LAYA to
run its own suite.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "experiments" / "laya") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "laya"))

import dataset_paths  # noqa: E402
import verify_preflight  # noqa: E402

CONFIGS = ROOT / "experiments" / "laya" / "configs"
LAYA_CONFIGS = ("laya_english.json", "laya_typed_decisions.json", "laya_multilingual.json")


def load(name: str) -> dict:
    return json.loads((CONFIGS / name).read_text(encoding='utf-8'))


def test_the_briefs_four_candidates_have_a_config():
    present = {path.name for path in CONFIGS.glob("*.json")}
    assert present == set(LAYA_CONFIGS) | {"hybrid_english.json"}


@pytest.mark.parametrize("name", LAYA_CONFIGS)
def test_a_candidate_config_is_usable_as_a_provider_config(name):
    """The same file must work as `--config` and carry the service-side facts."""
    document = load(name)
    assert document["provider"] == "laya"
    assert document["model"] in ("english", "typed-decisions", "multilingual")
    for key in ("base_url", "expected_checkpoint", "expected_revision", "timeout_s"):
        assert key in document
    assert document["service"]["alias"] == document["model"]
    assert document["evaluation"]["dataset"] in dataset_paths.DATASETS


@pytest.mark.parametrize("name", LAYA_CONFIGS)
def test_the_pin_is_the_commit_the_service_would_actually_load(name):
    """The service loads every alias from the bundle repo, so the bundle's commit is the pin.

    This is the Phase 1.5 correction: `environment.json` used to record the standalone repos'
    reviewed SHAs for `multilingual` and `typed-decisions`, which the bundled loader never asks for.
    Pinning one of those through `LAYA_REVISION` would ask the bundle repo for a commit it does not
    have, and the adapter would then refuse a correctly loaded checkpoint as `wrong_checkpoint`.
    """
    laya = pytest.importorskip("laya.router", reason="the pinned LAYA release is not installed")
    from laya.revisions import PINNED_REVISIONS

    document = load(name)
    repo, subfolder = laya.DEFAULT_MODELS[document["model"]]
    assert document["expected_checkpoint"] == repo
    assert document["service"]["served_from"] == {
        "repo": repo, "subfolder": subfolder,
        "revision": PINNED_REVISIONS[repo]}
    assert document["expected_revision"] == PINNED_REVISIONS[repo]


@pytest.mark.parametrize("name", LAYA_CONFIGS)
def test_a_standalone_repo_is_recorded_only_where_one_exists(name):
    document = load(name)
    standalone = document["service"]["standalone_repo"]
    if document["model"] == "english":
        assert standalone is None, "english *is* the bundle root; there is no second repository"
    else:
        assert standalone["used_by_the_service"] is False
        assert standalone["repo"] != document["expected_checkpoint"]


def test_the_hybrid_secondary_arm_cannot_drift_from_the_laya_config():
    hybrid = load("hybrid_english.json")
    english = load("laya_english.json")
    assert hybrid["secondary"] == verify_preflight._laya_provider_block(english)
    assert hybrid["defer_on"] == ["other"]
    assert hybrid["primary"] == {"provider": "deterministic"}


def test_the_preflight_finds_nothing_wrong_with_the_committed_configs():
    report = verify_preflight.Report()
    verify_preflight.check_configs(report)
    failures = [row for row in report.rows if row[0] == verify_preflight.FAIL]
    assert failures == []


def test_a_config_pointing_at_a_network_service_would_be_refused(tmp_path):
    """A decision service off the loopback address is user text leaving the machine."""
    document = load("laya_english.json")
    document["base_url"] = "http://10.0.0.5:8731"
    path = tmp_path / "laya_english.json"
    path.write_text(json.dumps(document))

    report = verify_preflight.Report()
    original = verify_preflight._config_files
    verify_preflight._config_files = lambda: [path]
    try:
        verify_preflight.check_configs(report)
    finally:
        verify_preflight._config_files = original
    assert any(row[0] == verify_preflight.FAIL and "loopback" in row[2] for row in report.rows)
