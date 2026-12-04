"""Where the datasets live, so a tool never hard-codes one and silently measures the other.

Two datasets exist on purpose. `interaction_intent` (v0.2.0) is the Phase 1.3/1.4 dataset whose
held-out split has been read once and is frozen. `interaction_intent_independent` (v1.0.0) was
authored afterwards from the revised annotation guide, so that the rules could be refined without
reading the first dataset's held-out rows a second time.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE / "datasets"
MANIFESTS_DIR = HERE / "manifests"
RESULTS_DIR = HERE / "results"

#: name -> (dataset file, manifest file)
DATASETS: dict[str, tuple[Path, Path]] = {
    "interaction_intent": (DATASETS_DIR / "interaction_intent.jsonl",
                           MANIFESTS_DIR / "interaction_intent.json"),
    "interaction_intent_independent": (
        DATASETS_DIR / "interaction_intent_independent.jsonl",
        MANIFESTS_DIR / "interaction_intent_independent.json"),
}

#: The dataset a phase evaluates on by default. Phase 1.4.1's held-out split is this one.
DEFAULT_DATASET = "interaction_intent_independent"


def paths(name: str) -> tuple[Path, Path]:
    if name not in DATASETS:
        raise SystemExit(f"unknown dataset {name!r}; expected one of {sorted(DATASETS)}")
    return DATASETS[name]
