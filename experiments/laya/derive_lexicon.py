"""Derive the training-only cue lexicon, and prove it came from the training split.

The strengthened baseline (ruleset v2) scores a request against weighted cues. Some of those cues
are hand-written from the taxonomy; the rest are derived here, **from the training split only**, so
that paraphrases the annotators actually used become evidence the ruleset can recognise — without a
person reading the test set to find them.

The derivation is deliberately dumb and mechanical, because a clever derivation would be a way of
smuggling judgement into a file that claims to be data:

    for each label, count the rows in the *training* split that contain each unigram and bigram;
    keep a cue when it appears in at least MIN_ROWS rows of that label, in no more than
    MAX_FOREIGN_LABELS other labels, and its row-precision (rows in the label ÷ rows anywhere in
    training) is at least MIN_PRECISION.

Stopwords are dropped, weights are 1 for a unigram and 2 for a bigram, and any cue that is already a
hand-written seed is skipped so its seed weight is not silently doubled.

    python3 experiments/laya/derive_lexicon.py            # rewrite core/decision/lexicon_train.py
    python3 experiments/laya/derive_lexicon.py --check     # exit 1 if the committed file is stale

`--check` is what the unit test runs: if the dataset changes and this file does not, the test fails
rather than letting the lexicon drift away from the data it claims to summarise.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.decision.lexicon import SEED_CUES, STOPWORDS, normalise_tokens  # noqa: E402

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dataset_paths  # noqa: E402

#: Defaults: the v0.2.0 training split, feeding `lexicon_train.py` (used by ruleset v2 and v3 alike).
DATASET, MANIFEST = dataset_paths.paths("interaction_intent")
TARGET = ROOT / "core" / "decision" / "lexicon_train.py"

#: Where each dataset's derived cues may be written. Phase 1.4.1 adds a second target because the
#: independent dataset's training split is the one ruleset v3 is allowed to learn paraphrases from;
#: writing it over `lexicon_train.py` would change what frozen v2 scores, which would make the
#: comparison in the report meaningless.
TARGETS = {
    "interaction_intent": ROOT / "core" / "decision" / "lexicon_train.py",
    "interaction_intent_independent": ROOT / "core" / "decision" / "lexicon_train_v3.py",
}
RULESET = {"interaction_intent": "v2", "interaction_intent_independent": "v3"}

#: Development splits. `test` is not in this tuple and cannot be added without editing this line: a
#: cue derived from a held-out split would make every later number on that split meaningless.
DERIVATION_SPLITS = ("train",)#: Words that mean "I am asking" rather than "this is what I am asking for". They survive the
#: precision filter (a label's rows do share them) and then behave as noise in every request that
#: contains them — "want" became an `explore_generation` cue purely because training rows say
#: "I want to explore…". Excluded by hand, and named here so the exclusion is auditable.
GENERIC_REQUEST_WORDS = frozenset("""
want need like love let give get try please help tell make put use see look say says said
good great nice new start every same thing things stuff one ones something anything everything
really just also then now still even much many more less than quite very
""".split())

MIN_ROWS = 2
MAX_FOREIGN_LABELS = 1
MIN_PRECISION = 0.70
BIGRAM_MIN_ROWS = 2
BIGRAM_MIN_PRECISION = 0.85


#: Splits a derivation may read. `test` is locked: a cue derived from a held-out split would make
#: every later number on that split meaningless, so the refusal is enforced here rather than
#: remembered.
DERIVATION_ALLOWED = frozenset({"train", "val"})


def load_rows(splits: Sequence[str], dataset: str = "interaction_intent") -> list[dict[str, Any]]:
    """Rows of `dataset` in `splits`, refusing any split that is locked."""
    forbidden = set(splits) - DERIVATION_ALLOWED
    if forbidden:
        raise SystemExit(
            f"refusing to derive cues from {sorted(forbidden)}: it is locked. "
            "Derivation uses train (and val for selection) only.")
    dataset_file, _manifest = dataset_paths.paths(dataset)
    rows = [json.loads(line) for line in dataset_file.read_text(encoding='utf-8').splitlines() if line.strip()]
    return [row for row in rows if row["split"] in splits]


def _ngrams(tokens: list[str], n: int) -> list[str]:
    return [" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


def derive(rows: Sequence[dict[str, Any]]) -> list[tuple[str, str, float]]:
    """Return `[(label, phrase, weight)]`, sorted, derived from `rows` (training split only)."""
    per_label: dict[str, list[set[str]]] = defaultdict(list)
    for row in rows:
        label = row["expected"]["interaction_intent"]
        tokens = [t for t in normalise_tokens(row["state"]["user_request"]) if t not in STOPWORDS]
        cues = set(_ngrams(tokens, 1)) | set(_ngrams(tokens, 2))
        per_label[label].append(cues)

    # Rows per cue per label, and per cue anywhere (a cue's row-precision denominator).
    in_label: Counter[tuple[str, str]] = Counter()
    foreign_label_count: dict[str, set[str]] = defaultdict(set)
    anywhere: Counter[str] = Counter()
    for label, sets in per_label.items():
        for cue_set in sets:
            for cue in cue_set:
                in_label[(label, cue)] += 1
    for (label, cue), n in in_label.items():
        anywhere[cue] += n
        if n >= MIN_ROWS:
            foreign_label_count[cue].add(label)

    seed_keys = {(cue.label, cue.phrase) for cue in SEED_CUES}
    seed_phrases = {cue.phrase for cue in SEED_CUES}
    out: list[tuple[str, str, float]] = []
    for (label, cue), rows_in_label in sorted(in_label.items()):
        is_bigram = " " in cue
        min_rows = BIGRAM_MIN_ROWS if is_bigram else MIN_ROWS
        min_precision = BIGRAM_MIN_PRECISION if is_bigram else MIN_PRECISION
        if rows_in_label < min_rows:
            continue
        if any(word in GENERIC_REQUEST_WORDS for word in cue.split()):
            continue
        if (label, cue) in seed_keys or cue in seed_phrases:
            continue
        precision = rows_in_label / anywhere[cue]
        if precision < min_precision:
            continue
        if len(foreign_label_count[cue]) > MAX_FOREIGN_LABELS:
            continue
        # A cue that appears inside several phrases of the same label is still one cue; weight by
        # whether it is a phrase (more specific) or a word.
        out.append((label, cue, 2.0 if is_bigram else 1.0))
    return out


def render(cues: Sequence[tuple[str, str, float]], *, rows: int, families: int, version: str,
           digest: str, dataset: str = "interaction_intent", out_name: str = "lexicon_train.py",
           ruleset: str = "v2") -> str:
    body = "\n".join(f'    ("{label}", "{phrase}", {weight!r}),' for label, phrase, weight in cues)
    return f'''"""GENERATED — do not edit by hand.

Training-derived cues for the deterministic baseline (ruleset {ruleset}). Produced by
`experiments/laya/derive_lexicon.py` from the **training split only**:

    dataset   {dataset} v{version}
    digest    {digest}
    rows      {rows} training rows / {families} families
    rule      unigram in >= {MIN_ROWS} rows of one label, row-precision >= {MIN_PRECISION},
              in <= {MAX_FOREIGN_LABELS} other label(s); bigram in >= {BIGRAM_MIN_ROWS} rows,
              row-precision >= {BIGRAM_MIN_PRECISION}; stopwords dropped; seed phrases skipped
    cues      {len(cues)}

`tests/decision/unit/test_lexicon_provenance.py` regenerates this file and fails if it differs,
which is the only thing that keeps a generated lexicon honest.
"""
from __future__ import annotations

TRAIN_CUE_PROVENANCE = {{
    "dataset_version": "{version}",
    "dataset_digest": "{digest}",
    "rows": {rows},
    "families": {families},
    "min_rows": {MIN_ROWS},
    "min_precision": {MIN_PRECISION},
    "bigram_min_rows": {BIGRAM_MIN_ROWS},
    "bigram_min_precision": {BIGRAM_MIN_PRECISION},
    "max_foreign_labels": {MAX_FOREIGN_LABELS},
    "cues": {len(cues)},
}}

#: (label, phrase, weight) — phrase is in normalised-token space.
TRAIN_CUES: tuple[tuple[str, str, float], ...] = (
{body}
)
'''


def build(dataset: str = "interaction_intent") -> tuple[str, list[tuple[str, str, float]]]:
    _dataset_file, manifest_file = dataset_paths.paths(dataset)
    manifest = json.loads(manifest_file.read_text(encoding='utf-8')) if manifest_file.exists() else {}
    rows = load_rows(DERIVATION_SPLITS, dataset)
    cues = derive(rows)
    text = render(cues, rows=len(rows),
                  families=len({row["family"] for row in rows}),
                  version=manifest.get("version", "unknown"),
                  digest=manifest.get("digest", "unknown"),
                  dataset=manifest.get("name", dataset),
                  ruleset=RULESET.get(dataset, "v2"))
    return text, cues


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true",
                        help="verify the committed lexicon matches the training split; write nothing")
    parser.add_argument("--dataset", default="interaction_intent",
                        choices=sorted(dataset_paths.DATASETS))
    args = parser.parse_args(argv)
    target = TARGETS[args.dataset]

    text, cues = build(args.dataset)
    if args.check:
        current = target.read_text(encoding='utf-8') if target.exists() else ""
        if current != text:
            print(f"STALE: {target.relative_to(ROOT)} does not match the training split", file=sys.stderr)
            return 1
        print(f"ok: {len(cues)} training cues for {args.dataset}, digest matches")
        return 0

    target.write_text(text)
    by_label: Counter[str] = Counter(label for label, _, _ in cues)
    print(f"wrote {target.relative_to(ROOT)}: {len(cues)} cues from {args.dataset}")
    for label, count in sorted(by_label.items()):
        print(f"  {label:22} {count:3d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
