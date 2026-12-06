"""Ablations for the deterministic baseline — **train and validation only**.

A number that improves is not the same as a change that works. Phase 1.4 made five changes to the
baseline (scored cues, a train-derived lexicon, word-shape matching, bounded typo tolerance, a
deixis-based `other`/`clarify` policy), and this script is how each one is *priced*: it runs the same
harness with one switch flipped, on the splits that are allowed to inform development.

The test split is not in `SPLITS` and passing it is an error. The test split is read once, by
`evaluation.py`, after this file has been used to freeze the ruleset.

    python3 experiments/laya/ablate.py                 # write results/ablation_<stamp>.json
    python3 experiments/laya/ablate.py --print-only
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.decision import PolicyConfig  # noqa: E402
from core.decision.lexicon import STOPWORDS, normalise_tokens  # noqa: E402
from core.decision.providers.deterministic import (  # noqa: E402
    _LEXICON,
    DeterministicDecisionProvider,
)
from core.decision.providers.deterministic_v1 import DeterministicV1DecisionProvider  # noqa: E402
from core.decision.providers.deterministic_v2 import DeterministicV2DecisionProvider  # noqa: E402

from evaluation import DATASET, MANIFEST, RESULTS, evaluate  # noqa: E402

#: Development splits. `test` is deliberately absent; see the module docstring.
SPLITS = ("train", "val")

#: name -> (provider name for the record, factory)
CONFIGS: dict[str, tuple[str, Any]] = {
    "v1_frozen": ("deterministic_v1", DeterministicV1DecisionProvider),
    "v2_frozen": ("deterministic_v2", DeterministicV2DecisionProvider),
    "v3_full": ("deterministic", DeterministicDecisionProvider),
    "v3_no_typo_tolerance": ("deterministic", lambda: DeterministicDecisionProvider(
        typo_tolerance=False)),
    "v3_seeds_only": ("deterministic", lambda: DeterministicDecisionProvider(train_cues=False)),
    "v3_bare_continuation_not_a_step": ("deterministic", lambda: DeterministicDecisionProvider(
        count_bare_continuation=False)),
}


def load_rows() -> dict[str, dict[str, Any]]:
    rows = [json.loads(line) for line in DATASET.read_text(encoding='utf-8').splitlines() if line.strip()]
    return {row["example_id"]: row for row in rows}


def unseen_vocabulary(text: str) -> bool:
    """Does this request contain a content word no cue can reach, even via a typo match?"""
    for token in normalise_tokens(text):
        if token in STOPWORDS:
            continue
        if token in _LEXICON.unigrams:
            continue
        if _LEXICON._typo_candidates(token):
            continue
        return True
    return False


def slices(document: dict[str, Any], rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Accuracy on the subsets the brief asks about, plus the false-positive table."""
    examples = document["per_example"]
    out: dict[str, Any] = {}

    def acc(subset: list[dict[str, Any]]) -> float | None:
        if not subset:
            return None
        return round(sum(1 for row in subset if row["correct"]) / len(subset), 4)

    unseen = [e for e in examples if unseen_vocabulary(rows[e["example_id"]]["state"]["user_request"])]
    out["unseen_vocabulary"] = {"n": len(unseen), "accuracy": acc(unseen)}
    out["known_vocabulary"] = {
        "n": len(examples) - len(unseen), "accuracy": acc([e for e in examples if e not in unseen])}

    # False positives: predicted X where the truth was something else. Two of these are costly and
    # are counted separately — acting on a request that was not an operation (safety), and refusing
    # to act on one that was (utility).
    per_label: dict[str, dict[str, int]] = {}
    for example in examples:
        predicted = example["label"]
        if predicted is None:
            continue
        row = per_label.setdefault(predicted, {"predicted": 0, "false_positives": 0,
                                               "from_other_or_clarify": 0})
        row["predicted"] += 1
        if not example["correct"]:
            row["false_positives"] += 1
            if example["expected"] in ("other", "clarify"):
                row["from_other_or_clarify"] += 1
    out["predictions"] = per_label
    out["false_positives_total"] = sum(r["false_positives"] for r in per_label.values())
    out["actionable_on_non_operation"] = sum(r["from_other_or_clarify"] for r in per_label.values()
                                             if r is not None) and sum(
        1 for e in examples if e["label"] not in (None, "other", "clarify")
        and e["expected"] in ("other", "clarify"))
    out["non_operation_on_actionable"] = sum(
        1 for e in examples if e["label"] in ("other", "clarify")
        and e["expected"] not in ("other", "clarify"))
    return out


async def run_config(name: str, provider_name: str, factory: Any,
                     rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    record: dict[str, Any] = {"config": name, "provider": provider_name, "splits": {}}
    for split in SPLITS:
        document = await evaluate(provider_name, split=split, config=None,
                                  policy=PolicyConfig(), records_path=None,
                                  provider=factory())
        latencies = [e["latency_ms"] for e in document["per_example"] if e["latency_ms"]]
        record["splits"][split] = {
            "n": document["examples"],
            "accuracy": document["accuracy"],
            "macro_f1": document["macro_f1"],
            "clarify_recall": document["clarify_recall"],
            "other_recall": document["other_recall"],
            "other_precision": document["per_class"]["other"]["precision"],
            "coverage": document["coverage"],
            "selective_accuracy": document["selective_accuracy"],
            "per_class": document["per_class"],
            "by_difficulty": document["by_difficulty"],
            "latency_ms": {"p50": statistics.median(latencies) if latencies else None,
                           "max": max(latencies) if latencies else None},
            "slices": slices(document, rows),
            "ruleset": getattr(factory(), "ruleset", None),
        }
    return record


async def main_async(print_only: bool) -> int:
    rows = load_rows()
    records = []
    for name, (provider_name, factory) in CONFIGS.items():
        record = await run_config(name, provider_name, factory, rows)
        records.append(record)
        for split, numbers in record["splits"].items():
            print(f"{name:32} {split:5} n={numbers['n']:3d} acc={numbers['accuracy']:.4f} "
                  f"F1={numbers['macro_f1']:.4f} clarify={numbers['clarify_recall']:.3f} "
                  f"other_P={numbers['other_precision']:.3f} "
                  f"unseen={numbers['slices']['unseen_vocabulary']['accuracy']} "
                  f"FP={numbers['slices']['false_positives_total']}")

    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    document = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset": {"version": manifest.get("version"), "digest": manifest.get("digest")},
        "splits": list(SPLITS),
        "note": ("development splits only: the test split is read once, by evaluation.py, after "
                 "the ruleset is frozen"),
        "configs": records,
    }
    if not print_only:
        RESULTS.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        path = RESULTS / f"ablation_{stamp}.json"
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
        print(f"\nwrote {path.relative_to(ROOT)}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-only", action="store_true")
    args = parser.parse_args(argv)
    return asyncio.run(main_async(args.print_only))


if __name__ == "__main__":
    raise SystemExit(main())
