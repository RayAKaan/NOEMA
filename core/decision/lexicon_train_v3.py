"""GENERATED — do not edit by hand.

Training-derived cues for the deterministic baseline (ruleset v3). Produced by
`experiments/laya/derive_lexicon.py` from the **training split only**:

    dataset   interaction_intent_independent v1.0.0
    digest    sha256:68f0bee30dbd43ef2a23c63919c21ae357d230b0eb17a1e49414a16dacf40a08
    rows      190 training rows / 56 families
    rule      unigram in >= 2 rows of one label, row-precision >= 0.7,
              in <= 1 other label(s); bigram in >= 2 rows,
              row-precision >= 0.85; stopwords dropped; seed phrases skipped
    cues      41

`tests/decision/unit/test_lexicon_provenance.py` regenerates this file and fails if it differs,
which is the only thing that keeps a generated lexicon honest.
"""
from __future__ import annotations

TRAIN_CUE_PROVENANCE = {
    "dataset_version": "1.0.0",
    "dataset_digest": "sha256:68f0bee30dbd43ef2a23c63919c21ae357d230b0eb17a1e49414a16dacf40a08",
    "rows": 190,
    "families": 56,
    "min_rows": 2,
    "min_precision": 0.7,
    "bigram_min_rows": 2,
    "bigram_min_precision": 0.85,
    "max_foreign_labels": 1,
    "cues": 41,
}

#: (label, phrase, weight) — phrase is in normalised-token space.
TRAIN_CUES: tuple[tuple[str, str, float], ...] = (
    ("branch_from_reality", "altern contin", 2.0),
    ("branch_from_reality", "contin point", 2.0),
    ("branch_from_reality", "copy extend", 2.0),
    ("branch_from_reality", "differ contin", 2.0),
    ("branch_from_reality", "realit keep", 2.0),
    ("branch_from_reality", "starte", 1.0),
    ("branch_from_reality", "starte point", 2.0),
    ("clarify", "fix", 1.0),
    ("clarify", "sure", 1.0),
    ("clarify", "whatev", 1.0),
    ("compare_realities", "agains", 1.0),
    ("compare_realities", "agains earli", 2.0),
    ("compare_realities", "branch keep", 2.0),
    ("compare_realities", "brief", 1.0),
    ("compare_realities", "clos", 1.0),
    ("compare_realities", "clos brief", 2.0),
    ("compare_realities", "constr", 1.0),
    ("compare_realities", "each other", 2.0),
    ("compare_realities", "earli", 1.0),
    ("compare_realities", "earli run", 2.0),
    ("compare_realities", "keep constr", 2.0),
    ("compare_realities", "next each", 2.0),
    ("compare_realities", "rank them", 2.0),
    ("compare_realities", "side", 1.0),
    ("compare_realities", "side side", 2.0),
    ("compare_realities", "them next", 2.0),
    ("continue_chat", "paragr", 1.0),
    ("explain_runtime", "actual check", 2.0),
    ("explain_runtime", "check", 1.0),
    ("explain_runtime", "clean", 1.0),
    ("explain_runtime", "clean recomp", 2.0),
    ("explain_runtime", "verify", 1.0),
    ("explore_generation", "genera", 1.0),
    ("explore_generation", "whole", 1.0),
    ("multi_step", "compar open", 2.0),
    ("other", "assist", 1.0),
    ("other", "role", 1.0),
    ("other", "talk", 1.0),
    ("request_intervention", "long", 1.0),
    ("request_intervention", "reply", 1.0),
    ("switch_view", "chat", 1.0),
)
