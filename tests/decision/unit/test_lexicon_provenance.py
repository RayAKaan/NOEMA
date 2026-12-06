"""The lexicon's provenance, and the two locks that keep the test split out of development.

A generated lexicon is a claim: "these cues come from the training split, and nothing else". The only
way to keep that claim true is to regenerate it and compare, so that is what these tests do. They also
check the two refusals — the derivation script and the diagnostics tool — because a rule that lives
only in a commit message is not a rule.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
EXPERIMENTS = ROOT / "experiments" / "laya"

from core.decision.lexicon import (  # noqa: E402
    LEXICON_VERSION,
    SEED_CUES,
    TRAIN_CUE_PROVENANCE,
    expand_cues,
)
from core.decision.lexicon_train_v3 import TRAIN_CUE_PROVENANCE as TRAIN_CUE_PROVENANCE_V3  # noqa: E402
from core.decision.lexicon_v3 import (  # noqa: E402
    LEXICON_V3_VERSION,
    SEED_CUES_V3,
)
from core.decision.taxonomy import LABELS  # noqa: E402


def _load(name: str, filename: str):
    """Import a script from experiments/ without adding it to the package path."""
    path = EXPERIMENTS / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def derive():
    return _load("_derive_lexicon_for_tests", "derive_lexicon.py")


@pytest.fixture(scope="module")
def diagnostics():
    return _load("_dev_diagnostics_for_tests", "dev_diagnostics.py")


@pytest.mark.parametrize("dataset", ["interaction_intent", "interaction_intent_independent"])
def test_the_committed_lexicon_is_what_the_training_split_produces(derive, dataset):
    """Regenerate and compare. If a dataset changes and its file does not, the test fails.

    Two lexicons, two datasets, on purpose: `lexicon_train.py` (v2) came from v0.2.0's training split
    and `lexicon_train_v3.py` from the independent dataset's. Regenerating v2's file from the *new*
    dataset would change what the frozen comparator scores, which would make Phase 1.4.1's comparison
    meaningless.
    """
    if not derive.dataset_paths.paths(dataset)[0].exists():
        pytest.skip("dataset missing")
    expected, cues = derive.build(dataset)
    target = derive.TARGETS[dataset]
    assert target.read_text(encoding='utf-8') == expected, (
        f"{target.relative_to(ROOT)} is stale: run experiments/laya/derive_lexicon.py "
        f"--dataset {dataset}")
    if dataset == "interaction_intent":
        assert len(cues) == TRAIN_CUE_PROVENANCE["cues"]
    else:
        assert len(cues) == TRAIN_CUE_PROVENANCE_V3["cues"]


def test_the_provenance_header_names_the_dataset_it_came_from(derive):
    manifest = json.loads(derive.MANIFEST.read_text(encoding='utf-8'))
    assert TRAIN_CUE_PROVENANCE["dataset_version"] == manifest["version"]
    assert TRAIN_CUE_PROVENANCE["dataset_digest"] == manifest["digest"]


@pytest.mark.parametrize("dataset", ["interaction_intent", "interaction_intent_independent"])
def test_derivation_refuses_the_test_split(derive, dataset):
    with pytest.raises(SystemExit):
        derive.load_rows(["test"], dataset)
    with pytest.raises(SystemExit):
        derive.load_rows(["train", "test"], dataset)


def test_diagnostics_refuses_the_test_split(diagnostics):
    with pytest.raises(SystemExit):
        diagnostics.load("test")


def test_no_cue_is_a_generic_request_word(derive):
    """"want", "give", "see" mean *that* a request is being made, never *what* it is."""
    for _, phrase, _ in derive.build()[1]:
        assert not set(phrase.split()) & derive.GENERIC_REQUEST_WORDS, phrase


#: `clarify` has no cues on purpose: it is not a topic, it is the answer to a request whose *reference*
#: is missing (pronoun objects, bare operation words, self-contradiction, "either/or"). Giving it
#: vocabulary would make it compete with the labels that do name an operation.
STRUCTURAL_ONLY_LABELS = {"clarify"}


def test_every_label_has_hand_written_evidence():
    """A label carried only by derived cues would disappear if the dataset changed."""
    covered = {cue.label for cue in SEED_CUES}
    assert covered | STRUCTURAL_ONLY_LABELS == set(LABELS)


def test_every_cue_is_well_formed():
    for cue in expand_cues():
        assert cue.label in LABELS
        assert cue.weight > 0
        assert cue.phrase.strip() == cue.phrase and cue.phrase
        assert cue.phrase == " ".join(cue.phrase.split())


def test_the_lexicon_version_is_declared_and_comparable():
    """Two lexicon versions exist and both are named. v2.1 is frozen with the v2 ruleset; 3.0 is
    what ruleset v3 scores with, and a result file has to be able to say which."""
    assert LEXICON_VERSION.startswith("2.")
    assert LEXICON_V3_VERSION.startswith("3.")


def test_every_label_has_hand_written_evidence_in_the_v3_lexicon():
    covered = {cue.label for cue in SEED_CUES} | {cue.label for cue in SEED_CUES_V3}
    assert covered | STRUCTURAL_ONLY_LABELS == set(LABELS)


def test_the_v3_cues_come_from_the_independent_training_split(derive):
    manifest = json.loads(derive.dataset_paths.paths("interaction_intent_independent")[1].read_text(encoding='utf-8'))
    assert TRAIN_CUE_PROVENANCE_V3["dataset_version"] == manifest["version"]
    assert TRAIN_CUE_PROVENANCE_V3["dataset_digest"] == manifest["digest"]
    assert TRAIN_CUE_PROVENANCE_V3["dataset_digest"] != TRAIN_CUE_PROVENANCE["dataset_digest"]


def test_the_two_derivations_read_different_datasets(derive):
    """A v3 cue set derived from v0.2.0 would quietly re-introduce the data the phase is trying to
    stop tuning on."""
    import json as _json

    v2 = _json.loads(derive.dataset_paths.paths("interaction_intent")[1].read_text(encoding='utf-8'))
    assert TRAIN_CUE_PROVENANCE["dataset_digest"] == v2["digest"]
    first, _ = derive.build("interaction_intent")
    second, _ = derive.build("interaction_intent_independent")
    assert first != second


def test_the_exclusion_list_is_not_empty_and_names_the_known_offenders(derive):
    """The list exists because "want" became an `explore_generation` cue on the first derivation run.
    If it is emptied, that regression returns silently."""
    assert {"want", "need", "give", "see"} <= derive.GENERIC_REQUEST_WORDS
