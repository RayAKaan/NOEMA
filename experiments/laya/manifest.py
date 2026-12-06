"""Write — or verify — the evaluation manifest for the deterministic baseline.

Reproducibility is a claim about *state*: the dataset digest, the exact provider source, the splits,
and the numbers that follow from them. This script turns that claim into a file and a check.

    python3 experiments/laya/manifest.py --write                      # manifests/baseline.json
    python3 experiments/laya/manifest.py --verify
    python3 experiments/laya/manifest.py --dataset interaction_intent_independent --write

Two datasets, two manifests. The Phase 1.4 manifest (`baseline.json`) pins v0.2.0's numbers and the
source that produced them — which since Phase 1.4.1 is `deterministic_v2.py`, because `deterministic.py`
is ruleset v3. Result files are therefore selected by the provider version *recorded inside* them, not
by the provider's name, since both rulesets answered to the name `deterministic` in their own phase.

`--verify` fails when any of these is true, which is the point:

* the recorded source digest does not match the current provider code — i.e. somebody changed the
  ruleset without re-running the evaluation;
* the recorded dataset digest does not match the dataset the manifest was written against;
* no stored result file exists for a recorded (provider, split) pair;
* the metrics in the manifest differ from the metrics recomputed from those result files.

It cannot re-run a model, and it does not pretend to: for the deterministic provider, "re-run" means
re-reading committed results, because a result that was never stored cannot be verified afterwards.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import analyse as analyser  # noqa: E402  (module access: it has to be pointed at the dataset)

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dataset_paths  # noqa: E402

RESULTS = HERE / "results"
MANIFESTS = HERE / "manifests"

#: The source files that *are* each ruleset. A change to any of them invalidates every number below.
V2_SOURCES = (
    "core/decision/providers/deterministic_v2.py",
    "core/decision/providers/deterministic_v1.py",
    "core/decision/lexicon.py",
    "core/decision/lexicon_train.py",
)
V3_SOURCES = (
    "core/decision/providers/deterministic.py",
    "core/decision/providers/deterministic_v2.py",
    "core/decision/providers/deterministic_v1.py",
    "core/decision/lexicon.py",
    "core/decision/lexicon_train.py",
    "core/decision/lexicon_v3.py",
    "core/decision/lexicon_train_v3.py",
)

#: Per-dataset profiling. `providers` maps the key the manifest uses to (provider name in the result
#: file, provider version in the result file, label stored in the manifest).
PROFILES: dict[str, dict[str, Any]] = {
    "interaction_intent": {
        "target": MANIFESTS / "baseline.json",
        "sources": V2_SOURCES,
        "providers": [
            ("deterministic_v1", "deterministic_v1", "1"),
            ("deterministic_v2", "deterministic", "2"),
        ],
        "note": ("Phase 1.4's record. The held-out split was read once, after ruleset v2 was frozen. "
                 "Phase 1.4.1 does not re-read it for development."),
        "disclosure": ("The Phase 1.3 report listed test error strings, and 5 of the 22 test errors "
                       "Phase 1.4 fixed use phrasings quoted there; v2's test gain is therefore not "
                       "fully independent, which is what the independent dataset measures."),
    },
    "interaction_intent_independent": {
        "target": MANIFESTS / "baseline_independent.json",
        "sources": V3_SOURCES,
        "providers": [
            ("deterministic_v1", "deterministic_v1", "1"),
            ("deterministic_v2", "deterministic", "2"),
            ("deterministic_v3", "deterministic", "3"),
        ],
        "note": ("Phase 1.4.1's record on the independently authored dataset. v3 was derived and tuned "
                 "on train+val only; the test split was read once, after v3 was frozen."),
        "disclosure": ("The dev scores (train 0.9947, val 1.0000) are the saturated end of fitting on "
                       "237 rows. They are reported because they were measured, and they are not the "
                       "estimate: the held-out split is."),
    },
}

SPLITS = ("train", "val", "test")
TARGET = PROFILES["interaction_intent"]["target"]
SOURCE_FILES = V2_SOURCES
DATASET_MANIFEST = MANIFESTS / "interaction_intent.json"


def source_digest(files: Sequence[str] = SOURCE_FILES) -> str:
    """One hash over the ruleset's source, so "the code changed" is a mechanical check."""
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode())
        digest.update((ROOT / name).read_bytes())
    return "sha256:" + digest.hexdigest()


def newest_result(provider: str, split: str, version: str,
                  dataset_version: str) -> Path | None:
    """The newest result file for one (provider, version, dataset, split).

    Selected on what the file *records* rather than on its name: `deterministic` has meant ruleset v2
    (Phase 1.4) and ruleset v3 (Phase 1.4.1), and a manifest that picked files by name would happily
    verify a number against the wrong ruleset.
    """
    best: tuple[str, Path] | None = None
    for path in sorted(RESULTS.glob(f"eval_{provider}_{split}_*.json")):
        try:
            document = json.loads(path.read_text(encoding='utf-8'))
        except json.JSONDecodeError:
            continue
        capabilities = document.get("capabilities") or {}
        if str(capabilities.get("version")) != version:
            continue
        if str((document.get("dataset") or {}).get("version")) != dataset_version:
            continue
        stamp = path.name.rsplit("_", 1)[-1].removesuffix(".json")
        if best is None or stamp > best[0]:
            best = (stamp, path)
    return best[1] if best else None


def build(dataset_name: str = "interaction_intent") -> dict[str, Any]:
    profile = PROFILES[dataset_name]
    dataset_file, dataset_manifest = dataset_paths.paths(dataset_name)
    analyser.DATASET = dataset_file
    dataset = json.loads(dataset_manifest.read_text(encoding='utf-8'))
    rows = analyser.load_rows()
    document: dict[str, Any] = {
        "schema": "noema-baseline-manifest/1",
        "dataset": {"name": dataset_name, "version": dataset["version"],
                    "digest": dataset["digest"], "examples": dataset["examples"],
                    "splits": dataset.get("splits")},
        "source_digest": source_digest(profile["sources"]),
        "source_files": list(profile["sources"]),
        "protocol": {
            "development": ["train"],
            "selection": ["val"],
            "held_out": ["test"],
            "note": ("The test split was read once, after the ruleset was frozen, by "
                     "evaluation.py. Development inspected train/val only; dev_diagnostics.py and "
                     "derive_lexicon.py refuse the test split."),
            "disclosure": ("The Phase 1.3 report listed test error strings. No test row was used in "
                           "a measurement loop in Phase 1.4, but a small number of cues correspond "
                           "to phrasings named in that report; the val split, never reported at row "
                           "level before this phase, carries the load-bearing comparison."),
        },
        "providers": {},
    }
    document["protocol"]["note"] = profile["note"]
    document["protocol"]["disclosure"] = profile["disclosure"]
    for key, provider, version in profile["providers"]:
        entry: dict[str, Any] = {"provider": provider, "provider_version": version, "splits": {}}
        for split in SPLITS:
            path = newest_result(provider, split, version, dataset["version"])
            if path is None:
                continue
            analysis = analyser.analyse(path, rows)
            entry["splits"][split] = {
                "result_file": str(path.relative_to(ROOT)),
                "examples": analysis["examples"],
                "accuracy": analysis["accuracy"],
                "macro_f1": analysis["macro_f1"],
                "by_difficulty": analysis["by_difficulty"],
                "unseen_vocabulary": analysis["unseen_vocabulary"],
                "acted_on_non_request": analysis["acted_on_non_request"]["n"],
                "refused_a_request": analysis["refused_a_request"]["n"],
                "errors": len(analysis["errors"]),
            }
        document["providers"][key] = entry
    return document


def verify(dataset_name: str = "interaction_intent") -> int:
    target = PROFILES[dataset_name]["target"]
    if not target.exists():
        print("no manifest: run --write first", file=sys.stderr)
        return 1
    recorded = json.loads(target.read_text(encoding='utf-8'))
    current = build(dataset_name)
    problems: list[str] = []

    if recorded["source_digest"] != current["source_digest"]:
        problems.append(
            "the ruleset source changed since the manifest was written "
            f"({recorded['source_digest'][:19]}… → {current['source_digest'][:19]}…): "
            "re-run experiments/laya/evaluation.py and rewrite the manifest")
    if recorded["dataset"]["digest"] != current["dataset"]["digest"]:
        problems.append("the dataset digest changed: every number in the manifest is stale")

    for provider, entry in recorded["providers"].items():
        for split, numbers in entry["splits"].items():
            fresh = current["providers"].get(provider, {}).get("splits", {}).get(split)
            if fresh is None:
                problems.append(f"no stored result for {provider}/{split}")
                continue
            for key in ("accuracy", "macro_f1", "errors"):
                if numbers.get(key) != fresh.get(key):
                    problems.append(
                        f"{provider}/{split} {key}: manifest {numbers.get(key)!r} != "
                        f"recomputed {fresh.get(key)!r}")

    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    total = sum(len(entry["splits"]) for entry in recorded["providers"].values())
    print(f"ok: {total} result files match the manifest; source digest {recorded['source_digest'][:19]}…")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--verify", action="store_true")
    parser.add_argument("--dataset", default="interaction_intent", choices=sorted(PROFILES),
                        help="which dataset's manifest to write or verify")
    args = parser.parse_args(argv)
    if args.write:
        document = build(args.dataset)
        target = PROFILES[args.dataset]["target"]
        MANIFESTS.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
        print(f"wrote {target.relative_to(ROOT)}")
        for provider, entry in document["providers"].items():
            for split, numbers in entry["splits"].items():
                print(f"  {provider:18} {split:5} acc={numbers['accuracy']:.4f} "
                      f"F1={numbers['macro_f1']:.4f} errors={numbers['errors']}")
        return 0
    return verify(args.dataset)


if __name__ == "__main__":
    raise SystemExit(main())
