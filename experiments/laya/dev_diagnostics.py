"""Development diagnostics for the deterministic baseline — **train and validation only**.

This is the tool the strengthened baseline was built with, and its most important feature is what it
refuses to do: it will not run against the test split. Phase 1.4's evaluation rules lock that split,
and a rule "do not look at the test errors" that lives only in a commit message is not a rule. So the
lock is enforced here, in the one program whose whole purpose is to show misclassifications.

For each row it prints the expected label, what the ruleset answered, the rule that fired, and the
ranked cue scores that produced the decision — because "it got it wrong" is not a diagnosis, while
"`explore_generation` 3.0 lost to `other` 6.0 on the word 'plan'" is.

    python3 experiments/laya/dev_diagnostics.py --ruleset v2 --split train
    python3 experiments/laya/dev_diagnostics.py --ruleset v1 --split val --limit 10
    python3 experiments/laya/dev_diagnostics.py --vocabulary      # coverage, not errors

The `--vocabulary` mode answers the question the Phase 1.3 report left open: *how much of a split's
vocabulary is the ruleset blind to?* It reports, per split, the share of rows containing at least one
content word that no cue and no typo-candidate covers.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.decision import build_request  # noqa: E402
from core.decision.lexicon import STOPWORDS, normalise_tokens  # noqa: E402
from core.decision.providers.deterministic import (  # noqa: E402
    _LEXICON,
    _State,
    _fragments,
    _is_imperative,
)
from core.decision.providers.deterministic_v1 import DeterministicV1DecisionProvider  # noqa: E402

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dataset_paths  # noqa: E402

DATASET, MANIFEST = dataset_paths.paths(dataset_paths.DEFAULT_DATASET)

#: The development split lock. `test` is deliberately absent, and passing it is an error.
DEV_SPLITS = ("train", "val")


def provider_for(ruleset: str) -> Any:
    if ruleset == "v1":
        return DeterministicV1DecisionProvider()
    from core.decision.providers.deterministic import DeterministicDecisionProvider

    return DeterministicDecisionProvider()


def load(split: str) -> list[dict[str, Any]]:
    if split not in DEV_SPLITS:
        raise SystemExit(
            f"refusing to inspect the {split!r} split: Phase 1.4 locked it. "
            f"Development inspects {', '.join(DEV_SPLITS)} only; the test split is read once, "
            f"by experiments/laya/evaluation.py, after the ruleset is frozen.")
    rows = [json.loads(line) for line in DATASET.read_text(encoding='utf-8').splitlines() if line.strip()]
    return [row for row in rows if row["split"] == split]


def explain(text: str, request: Any, provider: Any) -> str:
    """The scored view of one request: ranked cues, and what each fragment would say."""
    offered = set(request.available_options)
    state = _State.of(request)
    scores = provider.lexicon.score(normalise_tokens(text))
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])[:4]
    parts = [f"{label} {score:.1f}" for label, score in ranked] or ["(no cue)"]
    fragments = []
    for fragment in _fragments(text):
        if not _is_imperative(fragment):
            continue
        label = provider._best_label(fragment, state, offered)
        if label:
            fragments.append(f"{fragment[:40]!r}->{label}")
    tail = f"  fragments[{'; '.join(fragments)}]" if fragments else ""
    return "  cues[" + ", ".join(parts) + "]" + tail


async def errors(ruleset: str, split: str, limit: int) -> int:
    provider = provider_for(ruleset)
    rows = load(split)
    wrong = 0
    for row in rows:
        state = row["state"]
        request = build_request(
            user_request=state["user_request"],
            current_mode=state.get("current_mode", "chat"),
            selected_reality_count=state.get("selected_reality_count", 0),
            execution_mode="shadow",
        )
        result = await provider.decide(request)
        expected = row["expected"]["interaction_intent"]
        if result.decision.label == expected:
            continue
        wrong += 1
        if wrong > limit:
            continue
        print(f"\n{row['example_id']}  [{row['difficulty']}]  {state['user_request']!r}")
        print(f"  expected {expected}   got {result.decision.label}   ({result.reason})")
        if ruleset != "v1" and hasattr(provider, "lexicon"):
            print(explain(state["user_request"], request, provider))
    total = len(rows)
    print(f"\n{ruleset}/{split}: {wrong} wrong of {total} ({1 - wrong / total:.4f} accuracy)")
    return wrong


def vocabulary(split: str) -> None:
    """How much of this split's vocabulary does the ruleset have no cue for at all?"""
    rows = load(split)
    covered_rows = 0
    unseen: Counter[str] = Counter()
    for row in rows:
        tokens = [t for t in normalise_tokens(row["state"]["user_request"]) if t not in STOPWORDS]
        gaps = [t for t in tokens
                if t not in _LEXICON.unigrams and not _LEXICON._typo_candidates(t)]
        if gaps:
            unseen.update(gaps)
        else:
            covered_rows += 1
    total = len(rows)
    print(f"{split}: {covered_rows}/{total} rows fully covered "
          f"({covered_rows / total:.1%}); {total - covered_rows} rows contain at least one "
          f"word with no cue")
    for word, count in unseen.most_common(25):
        print(f"  {word:16} {count}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ruleset", default="v2", choices=["v1", "v2"])
    parser.add_argument("--split", default="train", choices=list(DEV_SPLITS) + ["test"])
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--vocabulary", action="store_true", help="coverage report instead of errors")
    parser.add_argument("--dataset", default=dataset_paths.DEFAULT_DATASET,
                        choices=sorted(dataset_paths.DATASETS))
    args = parser.parse_args(argv)
    global DATASET, MANIFEST
    DATASET, MANIFEST = dataset_paths.paths(args.dataset)
    if args.vocabulary:
        for split in (args.split,) if args.split != "test" else ():
            vocabulary(split)
        if args.split == "test":
            raise SystemExit("refusing to report test coverage during development: the split is locked")
        return 0
    asyncio.run(errors(args.ruleset, args.split, args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
