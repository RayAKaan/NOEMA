"""Evaluate a decision provider on NOEMA's own dataset, or report that it could not be.

The harness is deliberately strict about what it will print:

* a provider that cannot answer produces **no accuracy number** — the run is reported as
  `unavailable` with the reason, because "0% accuracy" and "we could not run it" are different
  facts and only one of them belongs in a comparison table;
* calibration metrics (Brier, ECE) are `null` with a reason when a provider returns no
  probabilities, rather than being computed over a one-hot vector that was never a distribution;
* every metric is reported per class as well as macro, because the brief's §11.4 warning is
  exactly right: a good average hides a dead `clarify` class.

    python3 experiments/laya/evaluation.py --provider deterministic --split test
    python3 experiments/laya/evaluation.py --provider laya --config services/laya/configuration.example.json

Exit status is 0 for a completed evaluation (whatever the numbers) and 2 when the provider could
not be evaluated at all.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.decision import (  # noqa: E402
    DecisionOrchestrator,
    Mode,
    PolicyConfig,
    Status,
    build_request,
)
from core.decision.provider import load_provider  # noqa: E402
from core.decision.records import DecisionRecordStore  # noqa: E402
from core.decision.taxonomy import LABELS  # noqa: E402

import dataset_paths  # noqa: E402

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

#: Defaults, overridden by `--dataset` before anything is read. Two datasets exist (see
#: `dataset_paths.py`): the frozen Phase 1.4 one and the independent one authored in Phase 1.4.1.
DATASET, MANIFEST = dataset_paths.paths(dataset_paths.DEFAULT_DATASET)
RESULTS = HERE / "results"


# --------------------------------------------------------------------------- metrics
def confusion(pairs: Sequence[tuple[str, str | None]], labels: Sequence[str]) -> dict[str, dict[str, int]]:
    """`actual -> predicted -> count`, with `None` (no answer) as its own column."""
    matrix: dict[str, dict[str, int]] = {label: {} for label in labels}
    for expected, predicted in pairs:
        row = matrix.setdefault(expected, {})
        key = predicted if predicted is not None else "(none)"
        row[key] = row.get(key, 0) + 1
    return matrix


def per_class(pairs: Sequence[tuple[str, str | None]], labels: Sequence[str]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for label in labels:
        tp = sum(1 for e, p in pairs if e == label and p == label)
        fp = sum(1 for e, p in pairs if e != label and p == label)
        fn = sum(1 for e, p in pairs if e == label and p != label)
        support = tp + fn
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
        out[label] = {
            "support": support,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
    return out


def macro_f1(classes: dict[str, dict[str, float]], labels: Sequence[str]) -> float:
    present = [c for c in labels if classes[c]["support"] > 0]
    return round(sum(classes[c]["f1"] for c in present) / len(present), 4) if present else 0.0


def accuracy(pairs: Sequence[tuple[str, str | None]]) -> float:
    return round(sum(1 for e, p in pairs if e == p) / len(pairs), 4) if pairs else 0.0


def brier(rows: Sequence[dict[str, Any]], labels: Sequence[str]) -> float | None:
    """Multi-class Brier score over rows that actually carry a distribution."""
    scored = [r for r in rows if r.get("probabilities")]
    if not scored:
        return None
    total = 0.0
    for row in scored:
        probs = row["probabilities"]
        expected = row["expected"]
        total += sum((float(probs.get(label, 0.0)) - (1.0 if label == expected else 0.0)) ** 2
                     for label in labels)
    return round(total / len(scored), 4)


def expected_calibration_error(rows: Sequence[dict[str, Any]], bins: int = 10) -> float | None:
    """Top-1 confidence ECE. `None` when nothing carries a confidence."""
    scored = [r for r in rows
              if r.get("confidence") is not None and r.get("label") is not None]
    if not scored:
        return None
    buckets: list[list[dict[str, Any]]] = [[] for _ in range(bins)]
    for row in scored:
        index = min(bins - 1, int(float(row["confidence"]) * bins))
        buckets[index].append(row)
    ece = 0.0
    for bucket in buckets:
        if not bucket:
            continue
        mean_conf = sum(float(r["confidence"]) for r in bucket) / len(bucket)
        hit = sum(1 for r in bucket if r["label"] == r["expected"]) / len(bucket)
        ece += (len(bucket) / len(scored)) * abs(hit - mean_conf)
    return round(ece, 4)


def percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))
    return round(ordered[index], 2)


# --------------------------------------------------------------------------- run
@dataclass
class RowResult:
    example_id: str
    expected: str
    label: str | None
    status: str
    verdict: str
    actionable: bool
    difficulty: str
    split: str
    latency_ms: float | None
    probabilities: dict[str, float] = field(default_factory=dict)
    confidence: float | None = None
    prediction_set: list[str] = field(default_factory=list)
    abstain: bool = False
    unbound: bool = False
    route: str | None = None
    provider: str = ""
    provider_error: str | None = None
    #: Which arm of a hybrid answered (`primary`/`secondary`), `None` for a single provider.
    arm: str | None = None


def load_dataset(split: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not DATASET.exists():
        raise SystemExit("dataset missing; run experiments/laya/build_dataset.py first")
    rows = [json.loads(line) for line in DATASET.read_text(encoding='utf-8').splitlines() if line.strip()]
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8')) if MANIFEST.exists() else {}
    if split and split != "all":
        rows = [row for row in rows if row["split"] == split]
    return rows, manifest


def make_orchestrator(provider_name: str, config: dict[str, Any] | None,
                      policy: PolicyConfig, records_path: Path | None,
                      provider: Any = None, mode: Mode | None = None) -> DecisionOrchestrator:
    """Build the orchestrator for a named provider, or for an explicitly supplied instance.

    The instance form exists so an ablation can vary a provider's switches and still be measured by
    exactly this harness. A second measurement code path would be a second set of numbers.

    `mode` defaults to the Phase 1.4 behaviour — deterministic providers in `shadow`, everything
    else in `suggest` — and can be forced so that two providers are compared under one gate. It
    matters for exactly one number: `actionable_rate` is `mode is SUGGEST and verdict.actionable`
    (see `core/decision/orchestrator.py`), so a shadow run reports 0.0 by construction and the
    field is only comparable between runs that share a mode. Everything else the harness prints
    (label, verdict, coverage, selective accuracy, per class) is mode-independent.
    """
    if provider_name.startswith("deterministic"):
        provider = provider or load_provider({"provider": provider_name})
        default_mode = Mode.SHADOW
    else:
        if provider is None and provider_name == "hybrid":
            from hybrid import HybridDecisionProvider

            provider = HybridDecisionProvider.from_config(config or {})
        provider = provider or load_provider(config or {})
        if provider is None:
            provider = load_provider({"provider": "null"})
        default_mode = Mode.SUGGEST
    mode = mode or default_mode
    return DecisionOrchestrator(
        mode=mode, provider=provider, policy=policy,
        records=DecisionRecordStore(records_path) if records_path else None,
        store_text=False)


async def evaluate(provider_name: str, *, split: str, config: dict[str, Any] | None,
                   policy: PolicyConfig, records_path: Path | None,
                   provider: Any = None, mode: Mode | None = None) -> dict[str, Any]:
    rows, manifest = load_dataset(split)
    orchestrator = make_orchestrator(provider_name, config, policy, records_path, provider, mode)
    status = await orchestrator.status()

    results: list[RowResult] = []
    started = time.perf_counter()
    for row in rows:
        state = row["state"]
        request = build_request(
            user_request=state["user_request"],
            current_mode=state.get("current_mode", "chat"),
            selected_reality_count=state.get("selected_reality_count", 0),
            execution_mode=orchestrator.mode.value,
        )
        outcome = await orchestrator.decide(request, expected=row["expected"]["interaction_intent"])
        results.append(RowResult(
            example_id=row["example_id"],
            expected=row["expected"]["interaction_intent"],
            label=outcome.result.decision.label if outcome.verdict.label is not None or
            outcome.result.decision.label else None,
            status=outcome.result.status.value,
            verdict=outcome.verdict.status.value,
            actionable=outcome.actionable,
            difficulty=row["difficulty"],
            split=row["split"],
            latency_ms=outcome.result.latency_ms,
            probabilities=dict(outcome.result.decision.probabilities),
            confidence=outcome.result.decision.confidence,
            prediction_set=list(outcome.result.decision.prediction_set),
            abstain=outcome.result.abstain,
            unbound=outcome.result.unbound,
            route=outcome.result.route,
            provider=outcome.result.provider,
            provider_error=outcome.provider_error,
            arm=_arm_of(outcome.result),
        ))
    wall_ms = round((time.perf_counter() - started) * 1000.0, 2)
    await orchestrator.close()

    failures = [r for r in results if r.provider_error]
    provider_ready = (bool(status["provider"].get("ready"))
                      or provider_name.startswith("deterministic"))
    evaluated = provider_ready and len(failures) < len(results)

    pairs = [(r.expected, r.label) for r in results]
    labels = list(LABELS)
    labelled = {r.example_id: r for r in results}
    out: dict[str, Any] = {
        "provider": provider_name,
        "split": split,
        "mode": status["mode"],
        "examples": len(results),
        "dataset": {"name": manifest.get("name"), "version": manifest.get("version"),
                    "digest": manifest.get("digest"), "path": str(DATASET.relative_to(ROOT))},
        "provider_status": status["provider"],
        "capabilities": status.get("capabilities"),
        "wall_clock_ms": wall_ms,
        "evaluated": evaluated,
        "failure_count": len(failures),
        "failures": [
            {"example_id": r.example_id, "error": r.provider_error} for r in failures[:10]
        ],
    }

    if not evaluated:
        out["reason"] = ("provider is not ready on this machine; no accuracy is reported"
                         if not provider_ready else "the provider failed on every example")
        return out

    # ---- headline
    out["accuracy"] = accuracy(pairs)
    classes = per_class(pairs, labels)
    out["macro_f1"] = macro_f1(classes, labels)
    out["per_class"] = classes
    out["confusion"] = confusion(pairs, labels)

    def _recall(label: str) -> float:
        return classes[label]["recall"] if label in classes else 0.0

    arms = {}
    for name in sorted({r.arm for r in results if r.arm}):
        subset = [r for r in results if r.arm == name]
        arms[name] = {"n": len(subset), "accuracy": accuracy([(r.expected, r.label)
                                                              for r in subset])}
    if arms:
        out["arms"] = arms
        out["arm_counts"] = dict(getattr(getattr(orchestrator, "provider", None), "counts", {})
                                 or {})

    out["clarify_recall"] = _recall("clarify")
    out["other_recall"] = _recall("other")
    out["abstention_rate"] = round(
        sum(1 for r in results if r.status == Status.ABSTAINED.value) / len(results), 4)
    out["actionable_rate"] = round(sum(1 for r in results if r.actionable) / len(results), 4)
    # `actionable_rate` is 0.0 by construction in shadow mode; say so rather than let a reader
    # compare it across providers that ran under different gates.
    out["actionable_rate_comparable"] = status["mode"] == Mode.SUGGEST.value

    # ---- selective accuracy: what the answering subset is worth when it does answer
    answered = [(r.expected, r.label) for r in results
                if r.verdict in (Status.SUGGESTED.value, Status.FALLBACK.value, Status.ACCEPTED.value)]
    out["coverage"] = round(len(answered) / len(results), 4)
    out["selective_accuracy"] = accuracy(answered) if answered else None

    rows_for_calibration = [
        {"probabilities": r.probabilities, "confidence": r.confidence, "label": r.label,
         "expected": r.expected}
        for r in results
    ]
    out["brier"] = brier(rows_for_calibration, labels)
    out["ece"] = expected_calibration_error(rows_for_calibration)
    if out["brier"] is None:
        out["calibration_note"] = ("this provider returns no probability distribution, so no "
                                   "calibration metric is defined for it")
    elif out["ece"] is None:
        out["calibration_note"] = "probabilities present but no confidence field; ECE undefined"

    latencies = [r.latency_ms for r in results if r.latency_ms is not None]
    out["latency_ms"] = {"p50": percentile(latencies, 0.50), "p95": percentile(latencies, 0.95),
                         "mean": round(statistics.fmean(latencies), 2) if latencies else None,
                         "n": len(latencies)}

    # ---- by difficulty: the part that stops an average hiding a dead category
    by_difficulty: dict[str, dict[str, Any]] = {}
    for difficulty in sorted({r.difficulty for r in results}):
        subset = [(r.expected, r.label) for r in results if r.difficulty == difficulty]
        by_difficulty[difficulty] = {
            "n": len(subset),
            "accuracy": accuracy(subset),
        }
    out["by_difficulty"] = by_difficulty

    out["per_example"] = [
        {"example_id": r.example_id, "expected": r.expected, "label": r.label,
         "correct": r.expected == r.label, "difficulty": r.difficulty,
         "status": r.status, "verdict": r.verdict, "latency_ms": r.latency_ms}
        for r in results
    ]
    del labelled
    return out


def _arm_of(result: Any) -> str | None:
    """Which hybrid arm answered, read off the result's own words. `None` for one provider."""
    try:
        from hybrid import arm_of

        return arm_of(result)
    except Exception:
        return None


def write_result(document: dict[str, Any], provider: str, split: str) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = RESULTS / f"eval_{provider}_{split}_{stamp}.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
    return path


def print_summary(document: dict[str, Any]) -> None:
    print(f"provider     {document['provider']}  (mode {document['mode']})")
    print(f"split        {document['split']}  examples {document['examples']}")
    provider = document["provider_status"]
    print(f"provider     ready={provider.get('ready')} state={provider.get('state')} "
          f"{provider.get('detail', '')}")
    if not document["evaluated"]:
        print(f"NOT EVALUATED: {document.get('reason')}")
        return
    print(f"accuracy     {document['accuracy']:.4f}")
    print(f"macro F1     {document['macro_f1']:.4f}")
    print(f"clarify rec  {document['clarify_recall']:.4f}")
    print(f"other rec    {document['other_recall']:.4f}")
    print(f"coverage     {document['coverage']:.4f}  selective acc "
          f"{document['selective_accuracy']}")
    print(f"brier        {document['brier']}   ece {document['ece']}")
    latency = document["latency_ms"]
    print(f"latency      p50 {latency['p50']} ms  p95 {latency['p95']} ms")
    if document.get("arms"):
        print("\narm                n   accuracy")
        for name, row in document["arms"].items():
            print(f"  {name:12} {row['n']:3d}   {row['accuracy']:.3f}")
    print("\nper class        support  precision  recall   f1")
    for label, row in document["per_class"].items():
        if row["support"]:
            print(f"  {label:22} {row['support']:5d}   {row['precision']:.3f}    "
                  f"{row['recall']:.3f}   {row['f1']:.3f}")
    print("\nby difficulty    n   accuracy")
    for name, row in document["by_difficulty"].items():
        print(f"  {name:14} {row['n']:3d}   {row['accuracy']:.3f}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="deterministic",
                        choices=["deterministic", "deterministic_v2", "deterministic_v1", "laya",
                                 "hybrid", "null"],
                        help="deterministic is ruleset v3 (current); deterministic_v2 and "
                             "deterministic_v1 are the frozen Phase 1.4 and Phase 1.3 comparators")
    parser.add_argument("--split", default="test", choices=["train", "val", "test", "all"])
    parser.add_argument("--dataset", default=dataset_paths.DEFAULT_DATASET,
                        choices=sorted(dataset_paths.DATASETS),
                        help="which dataset to evaluate (default: the Phase 1.4.1 independent one)")
    parser.add_argument("--config", type=Path, default=None,
                        help="provider configuration JSON (required for --provider laya and "
                             "--provider hybrid; see experiments/laya/configs/)")
    parser.add_argument("--mode", default="auto", choices=["auto", "shadow", "suggest"],
                        help="gate mode for every provider; 'auto' keeps the Phase 1.4 default "
                             "(deterministic in shadow, everything else in suggest). Use "
                             "'suggest' to make actionable_rate comparable across providers.")
    parser.add_argument("--records", action="store_true",
                        help="also write decision records next to the result")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    global DATASET, MANIFEST
    DATASET, MANIFEST = dataset_paths.paths(args.dataset)

    config = json.loads(args.config.read_text(encoding='utf-8')) if args.config else None
    if args.provider in ("laya", "hybrid") and config is None:
        raise SystemExit(f"--provider {args.provider} needs --config with the base_url, the "
                         "checkpoint pin and (for hybrid) both arms")

    records_path = RESULTS / "records.jsonl" if args.records else None
    mode = None if args.mode == "auto" else Mode(args.mode)
    document = asyncio.run(evaluate(args.provider, split=args.split, config=config,
                                    policy=PolicyConfig(), records_path=records_path,
                                    mode=mode))
    print_summary(document)
    if not args.no_write:
        path = write_result(document, args.provider, args.split)
        print(f"\nwrote {path.relative_to(ROOT)}")
    return 0 if document["evaluated"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
