"""Sliced analysis of an evaluation result: what the numbers in the report are cut from.

The headline of an evaluation run is one number per split. This script reads a *stored result file*
(never the provider) and cuts it along the axes the brief asks about — difficulty, unseen vocabulary,
false positives and the two asymmetries that matter for a decision surface:

* **acting on something that was not a request** (`other`/`clarify` truth, a product label predicted)
  is the safety-relevant false positive: a suggestion mode that does this acts without being asked;
* **refusing to act on something that was** (a product label's truth, `other`/`clarify` predicted) is
  the utility cost, and it is bounded by a clarifying question rather than a wrong action.

Because it reads stored JSON, it cannot influence a run. `--split test` is allowed *here* and only
here: slicing a result that already exists is reporting, whereas re-running a provider against the
test split during development is tuning.

    python3 experiments/laya/analyse.py experiments/laya/results/eval_deterministic_test_*.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.decision.lexicon import STOPWORDS, normalise_tokens  # noqa: E402
from core.decision.providers.deterministic import _LEXICON  # noqa: E402

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dataset_paths  # noqa: E402

DATASET, _MANIFEST = dataset_paths.paths(dataset_paths.DEFAULT_DATASET)
ACTIONABLE_EXEMPT = ("other", "clarify")


def load_rows() -> dict[str, dict[str, Any]]:
    return {row["example_id"]: row for row in
            (json.loads(line) for line in DATASET.read_text(encoding='utf-8').splitlines() if line.strip())}


def has_unseen_word(text: str) -> bool:
    for token in normalise_tokens(text):
        if token in STOPWORDS or token in _LEXICON.unigrams:
            continue
        if _LEXICON._typo_candidates(token):
            continue
        return True
    return False


def analyse(path: Path, rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    path = path.resolve()
    document = json.loads(path.read_text(encoding='utf-8'))
    examples = document["per_example"]
    out: dict[str, Any] = {
        "file": str(path.relative_to(ROOT)),
        "provider": document["provider"],
        "split": document["split"],
        "dataset": document["dataset"],
        "examples": document["examples"],
        "accuracy": document.get("accuracy"),
        "macro_f1": document.get("macro_f1"),
    }
    if not document.get("evaluated"):
        out["reason"] = document.get("reason")
        return out

    def rate(subset: list[dict[str, Any]]) -> float | None:
        return round(sum(1 for e in subset if e["correct"]) / len(subset), 4) if subset else None

    # ---- difficulty slices
    out["by_difficulty"] = document["by_difficulty"]

    # ---- unseen vocabulary: the Phase 1.3 failure mode, measured again
    unseen = [e for e in examples
              if has_unseen_word(rows[e["example_id"]]["state"]["user_request"])]
    out["unseen_vocabulary"] = {"n": len(unseen), "accuracy": rate(unseen)}
    out["fully_covered_vocabulary"] = {
        "n": len(examples) - len(unseen), "accuracy": rate([e for e in examples if e not in unseen])}

    # ---- false positives, per predicted label
    predicted: dict[str, dict[str, Any]] = {}
    for example in examples:
        label = example["label"]
        if label is None:
            continue
        row = predicted.setdefault(label, {"predicted": 0, "false_positives": 0, "support": 0})
        row["predicted"] += 1
        if not example["correct"]:
            row["false_positives"] += 1
    for label, row in predicted.items():
        row["precision"] = round(1 - row["false_positives"] / row["predicted"], 4)
    out["false_positives_by_label"] = predicted

    # ---- the two asymmetries
    acted_without_a_request = [e for e in examples
                               if e["label"] not in ACTIONABLE_EXEMPT
                               and e["expected"] in ACTIONABLE_EXEMPT]
    refused_a_request = [e for e in examples
                         if e["label"] in ACTIONABLE_EXEMPT
                         and e["expected"] not in ACTIONABLE_EXEMPT]
    out["acted_on_non_request"] = {
        "n": len(acted_without_a_request),
        "examples": [{"example_id": e["example_id"], "expected": e["expected"],
                      "predicted": e["label"]} for e in acted_without_a_request],
    }
    out["refused_a_request"] = {
        "n": len(refused_a_request),
        "by_prediction": _counts(e["label"] for e in refused_a_request),
        "examples": [{"example_id": e["example_id"], "expected": e["expected"],
                      "predicted": e["label"]} for e in refused_a_request],
    }

    # ---- errors, listed rather than summarised
    out["errors"] = [{"example_id": e["example_id"], "expected": e["expected"],
                      "predicted": e["label"], "difficulty": e["difficulty"],
                      "text": rows[e["example_id"]]["state"]["user_request"]}
                     for e in examples if not e["correct"]]
    return out


def _counts(values: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[str(value)] = out.get(str(value), 0) + 1
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--write", action="store_true", help="write a JSON summary next to the result")
    parser.add_argument("--dataset", default=dataset_paths.DEFAULT_DATASET,
                        choices=sorted(dataset_paths.DATASETS))
    args = parser.parse_args(argv)

    global DATASET
    DATASET, _MANIFEST = dataset_paths.paths(args.dataset)
    rows = load_rows()
    for path in args.files:
        result = analyse(path, rows)
        print(f"\n=== {result['provider']} / {result['split']} / {result['examples']} examples")
        if "reason" in result:
            print(f"  not evaluated: {result['reason']}")
            continue
        print(f"  accuracy {result['accuracy']:.4f}   macro F1 {result['macro_f1']:.4f}")
        for name, row in result["by_difficulty"].items():
            print(f"  difficulty {name:13} n={row['n']:3d} acc={row['accuracy']:.3f}")
        unseen = result["unseen_vocabulary"]
        print(f"  unseen vocabulary n={unseen['n']:3d} acc={unseen['accuracy']}")
        print(f"  covered vocabulary n={result['fully_covered_vocabulary']['n']:3d} "
              f"acc={result['fully_covered_vocabulary']['accuracy']}")
        asym = result["acted_on_non_request"]
        print(f"  acted on a non-request: {asym['n']}   refused a request: "
              f"{result['refused_a_request']['n']} "
              f"{result['refused_a_request']['by_prediction']}")
        print("  false positives by label:")
        for label, row in sorted(result["false_positives_by_label"].items()):
            if row["false_positives"]:
                print(f"    {label:22} {row['false_positives']:2d}/{row['predicted']:2d} "
                      f"precision {row['precision']:.3f}")
        print(f"  errors: {len(result['errors'])}")
        for error in result["errors"]:
            print(f"    {error['example_id']} {error['expected']:>20} -> "
                  f"{str(error['predicted']):<20} [{error['difficulty']:<11}] {error['text'][:70]}")
        if args.write:
            target = path.with_name(path.stem.replace("eval_", "analysis_") + ".json")
            target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
            print(f"  wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
