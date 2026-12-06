"""Compare decision providers on the same dataset, and measure option-order sensitivity.

Two things this script refuses to do:

* print an accuracy for a provider that could not run — the row says `unavailable` with the
  reason, because a zero would be a lie and a blank would be a mystery;
* compare numbers produced on different splits or different dataset versions — every provider is
  run over the same rows, and the manifest digest is printed once at the top.

    python3 experiments/laya/compare_providers.py                       # baseline only
    python3 experiments/laya/compare_providers.py --laya-config services/laya/configuration.example.json
    python3 experiments/laya/compare_providers.py --sensitivity --laya-config ...

Option-order sensitivity (§11.5) permutes the `criteria` order of the question and re-asks. It is
meaningful only for a provider whose answer depends on the order (a model reading the rendered
options); the deterministic baseline is order-invariant by construction, and the script says so
rather than reporting a flattering 0%.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.decision import (  # noqa: E402
    DecisionOrchestrator,
    Mode,
    PolicyConfig,
    build_request,
    load_provider,
)
from core.decision.providers.laya_http import LayaHTTPDecisionProvider  # noqa: E402
from core.decision.taxonomy import LABELS, question_definition, taxonomy_digest  # noqa: E402

HERE = Path(__file__).resolve().parent
DATASET = HERE / "datasets" / "interaction_intent.jsonl"
MANIFEST = HERE / "manifests" / "interaction_intent.json"
RESULTS = HERE / "results"
sys.path.insert(0, str(HERE))

from evaluation import evaluate, load_dataset  # noqa: E402


def _row(document: dict[str, Any], name: str) -> dict[str, str]:
    if not document["evaluated"]:
        return {"provider": name, "status": "unavailable", "accuracy": "—", "macro_f1": "—",
                "clarify": "—", "other": "—", "coverage": "—", "latency_p50": "—",
                "notes": document.get("reason", "")}
    return {
        "provider": name,
        "status": "evaluated",
        "accuracy": f"{document['accuracy']:.3f}",
        "macro_f1": f"{document['macro_f1']:.3f}",
        "clarify": f"{document['clarify_recall']:.3f}",
        "other": f"{document['other_recall']:.3f}",
        "coverage": f"{document['coverage']:.3f}",
        "latency_p50": (f"{document['latency_ms']['p50']:.2f} ms"
                        if document["latency_ms"]["p50"] is not None else "—"),
        "notes": (document["provider_status"].get("detail") or "")[:70],
    }


async def _sensitivity(config: dict[str, Any] | None, split: str, seed: int) -> dict[str, Any]:
    """Does permuting the option order change the answer? Only a model can fail this."""
    if config is None:
        return {"performed": False,
                "reason": "no model provider configured; the deterministic baseline is "
                          "order-invariant by construction (its rules match text, not options)"}
    provider = LayaHTTPDecisionProvider.from_config(config)
    health = await provider.health()
    if not health.ready:
        await provider.close()
        return {"performed": False, "reason": f"provider not ready: {health.state}"}

    rows, _ = load_dataset(split)
    rng = random.Random(seed)
    flips = 0
    detail: list[dict[str, Any]] = []
    for row in rows:
        request = build_request(user_request=row["state"]["user_request"],
                                current_mode=row["state"].get("current_mode", "chat"),
                                selected_reality_count=row["state"].get("selected_reality_count", 0),
                                execution_mode=Mode.SUGGEST.value)
        base = await provider.decide(request)
        permuted = list(request.available_options)
        rng.shuffle(permuted)
        # Same question text and instructions, criteria reordered.
        from core.decision import contracts

        original = contracts.DecisionRequest
        reordered = original(request_id=request.request_id, state=request.state,
                             available_options=tuple(permuted), task=request.task,
                             execution_mode=request.execution_mode,
                             deadline_ms=request.deadline_ms)
        alt = await provider.decide(reordered)
        if alt.decision.label != base.decision.label:
            flips += 1
            detail.append({"example_id": row["example_id"], "original": base.decision.label,
                           "permuted": alt.decision.label, "order": permuted})
    await provider.close()
    return {"performed": True, "rows": len(rows), "label_flips": flips,
            "flip_rate": round(flips / len(rows), 4) if rows else None,
            "note": "a high flip rate means the recommendation cannot be trusted as an "
                    "automatic one; see the brief's §11.5",
            "examples": detail[:10]}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="test", choices=["train", "val", "test", "all"])
    parser.add_argument("--laya-config", type=Path, default=None)
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)

    manifest = json.loads(MANIFEST.read_text(encoding='utf-8')) if MANIFEST.exists() else {}
    print(f"dataset    {manifest.get('version')}  {manifest.get('examples')} examples  "
          f"{manifest.get('digest')}")
    print(f"taxonomy   {taxonomy_digest()}")
    print(f"split      {args.split}\n")

    laya_config = json.loads(args.laya_config.read_text(encoding='utf-8')) if args.laya_config else None
    runs: list[dict[str, Any]] = []
    policy = PolicyConfig()

    baseline = asyncio.run(evaluate("deterministic", split=args.split, config=None,
                                    policy=policy, records_path=None))
    runs.append(baseline)

    if laya_config is not None:
        for alias in (laya_config.get("model"), None):
            config = dict(laya_config)
            if alias is None and config.get("model") == "english":
                continue
            document = asyncio.run(evaluate("laya", split=args.split, config=config,
                                            policy=policy, records_path=None))
            document["alias"] = config.get("model")
            runs.append(document)

    rows = [_row(document, document.get("alias") or document["provider"]) for document in runs]
    header = ["provider", "status", "accuracy", "macro_f1", "clarify", "other", "coverage",
              "latency_p50", "notes"]
    widths = {key: max(len(key), *(len(str(row[key])) for row in rows)) for key in header}
    print(" | ".join(key.ljust(widths[key]) for key in header))
    print("-+-".join("-" * widths[key] for key in header))
    for row in rows:
        print(" | ".join(str(row[key]).ljust(widths[key]) for key in header))

    document: dict[str, Any] = {
        "dataset": manifest,
        "taxonomy": taxonomy_digest(),
        "split": args.split,
        "providers": runs,
        "table": rows,
    }
    if args.sensitivity:
        sensitivity = asyncio.run(_sensitivity(laya_config, args.split, args.seed))
        document["option_order_sensitivity"] = sensitivity
        print("\noption-order sensitivity")
        if sensitivity.get("performed"):
            print(f"  label flips {sensitivity['label_flips']}/{sensitivity['rows']} "
                  f"({sensitivity['flip_rate']})")
        else:
            print(f"  not performed: {sensitivity['reason']}")

    if not args.no_write:
        RESULTS.mkdir(parents=True, exist_ok=True)
        path = RESULTS / f"compare_{args.split}.json"
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
        print(f"\nwrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
