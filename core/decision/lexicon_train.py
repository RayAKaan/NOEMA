"""GENERATED — do not edit by hand.

Training-derived cues for the deterministic baseline (ruleset v2). Produced by
`experiments/laya/derive_lexicon.py` from the **training split only**:

    dataset   interaction_intent v0.2.0
    digest    sha256:5f88b3ae064f42e96509cbcbb77aa0480773aab83a0f56fd79e5418aa7693f93
    rows      287 training rows / 206 families
    rule      unigram in >= 2 rows of one label, row-precision >= 0.7,
              in <= 1 other label(s); bigram in >= 2 rows,
              row-precision >= 0.85; stopwords dropped; seed phrases skipped
    cues      56

`tests/decision/unit/test_lexicon_provenance.py` regenerates this file and fails if it differs,
which is the only thing that keeps a generated lexicon honest.
"""
from __future__ import annotations

TRAIN_CUE_PROVENANCE = {
    "dataset_version": "0.2.0",
    "dataset_digest": "sha256:5f88b3ae064f42e96509cbcbb77aa0480773aab83a0f56fd79e5418aa7693f93",
    "rows": 287,
    "families": 206,
    "min_rows": 2,
    "min_precision": 0.7,
    "bigram_min_rows": 2,
    "bigram_min_precision": 0.85,
    "max_foreign_labels": 1,
    "cues": 56,
}

#: (label, phrase, weight) — phrase is in normalised-token space.
TRAIN_CUES: tuple[tuple[str, str, float], ...] = (
    ("branch_from_reality", "branch point", 2.0),
    ("clarify", "cmp", 1.0),
    ("clarify", "eith", 1.0),
    ("clarify", "eith compar", 2.0),
    ("clarify", "realit actual", 2.0),
    ("clarify", "think", 1.0),
    ("clarify", "whiche", 1.0),
    ("compare_realities", "agains", 1.0),
    ("compare_realities", "answ contin", 2.0),
    ("compare_realities", "before pick", 2.0),
    ("compare_realities", "chat compar", 2.0),
    ("compare_realities", "dif before", 2.0),
    ("continue_chat", "left", 1.0),
    ("continue_chat", "next", 1.0),
    ("continue_chat", "story", 1.0),
    ("continue_chat", "where left", 2.0),
    ("explain_runtime", "25", 1.0),
    ("explain_runtime", "count", 1.0),
    ("explain_runtime", "instea reus", 2.0),
    ("explain_runtime", "recomp instea", 2.0),
    ("explore_generation", "came", 1.0),
    ("explore_generation", "explor branch", 2.0),
    ("explore_generation", "genera", 1.0),
    ("explore_generation", "open genera", 2.0),
    ("explore_generation", "produc", 1.0),
    ("explore_generation", "step", 1.0),
    ("explore_generation", "throug", 1.0),
    ("inspect_reality", "open detail", 2.0),
    ("inspect_reality", "select realit", 2.0),
    ("multi_step", "branch graph", 2.0),
    ("multi_step", "tree explai", 2.0),
    ("other", "book", 1.0),
    ("other", "decisi", 1.0),
    ("other", "delete", 1.0),
    ("other", "export", 1.0),
    ("other", "merge", 1.0),
    ("other", "merge two", 2.0),
    ("other", "model", 1.0),
    ("other", "morne", 1.0),
    ("other", "narrat", 1.0),
    ("other", "respon", 1.0),
    ("other", "talk", 1.0),
    ("other", "weth", 1.0),
    ("request_intervention", "answer", 1.0),
    ("request_intervention", "losing", 1.0),
    ("request_intervention", "losing techni", 2.0),
    ("request_intervention", "reply", 1.0),
    ("request_intervention", "sound", 1.0),
    ("request_intervention", "withou", 1.0),
    ("request_intervention", "withou losing", 2.0),
    ("switch_view", "back chat", 2.0),
    ("switch_view", "change", 1.0),
    ("switch_view", "graph layout", 2.0),
    ("switch_view", "stay", 1.0),
    ("switch_view", "stay graph", 2.0),
    ("switch_view", "switch chat", 2.0),
)
