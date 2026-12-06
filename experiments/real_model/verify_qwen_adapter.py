r"""Prove the HFHooksAdapter on a real 4-bit Qwen2.5 checkpoint.

Checks three things on the actual checkpoint, not a random-weight stand-in:

1. zero-intervention generation is token-identical to raw ``model.generate``;
2. an intervention with ``alpha=0`` is inert;
3. a ``resid_pre`` steer with ``alpha!=0`` changes the continuation.

Run from the repository root with the GPU environment and offline caches:

    $env:HF_HOME = "H:\noema-model-cache"
    $env:HF_HUB_OFFLINE = "1"
    $env:TRANSFORMERS_OFFLINE = "1"
    .\.venv-gpu\Scripts\python.exe experiments\real_model\verify_qwen_adapter.py

The record is written to ``experiments/real_model/results/adapter_<model>_<time>.json``.
"""
from __future__ import annotations

import json
import os
import pathlib
import time
from datetime import UTC, datetime

import torch

from adapters.hf_hooks import HFHooksAdapter
from core.schema.intervention import (
    AppliesAt,
    Config,
    InterventionSpec,
    Kind,
    Positions,
    Provenance,
    Scope,
    Stream,
    Target,
)

RESULTS = pathlib.Path(__file__).resolve().parent / "results"
MODEL_ID = os.environ.get("NOEMA_MODEL_ID", "Qwen/Qwen2.5-1.5B")
REVISION = os.environ.get("NOEMA_MODEL_REVISION", "8faed761d45a263340a0528343f099c05c9a4323")
PROMPT = "The quick brown fox jumps over"
MAX_NEW = 8


def main() -> int:
    adapter = HFHooksAdapter(
        model_id=MODEL_ID,
        device="cuda:0",
        dtype_name="float16",
        revision=REVISION,
        load_in_4bit=True,
    ).load()
    caps = adapter.capabilities()

    common = dict(
        model_id=adapter.model_id,
        model_revision=adapter.revision,
        tokenizer_hash=adapter.tokenizer_hash,
        precision=adapter.dtype_name,
    )
    cfg = Config(**common)
    ids = adapter.encode(PROMPT)

    t0 = time.perf_counter()
    base_ids, base_ckpt, _ = adapter.generate(ids, cfg, max_new_tokens=MAX_NEW)
    base_seconds = time.perf_counter() - t0

    raw_in = torch.tensor([ids], device="cuda:0")
    t0 = time.perf_counter()
    raw_out = adapter._model.generate(
        raw_in,
        max_new_tokens=MAX_NEW,
        do_sample=False,
        pad_token_id=adapter._tokenizer.eos_token_id,
    )
    raw_seconds = time.perf_counter() - t0
    raw_ids = raw_out[0, len(ids):].tolist()

    vector = tuple(0.01 * ((i % 7) - 3) for i in range(caps["hidden_size"]))

    def steer(alpha: float) -> tuple[list[int], float]:
        spec = InterventionSpec(
            label="resid pre steer",
            kind=Kind.ACTIVATION_STEER,
            target=Target(
                model_family=caps["family"],
                layers=(0,),
                stream=Stream.RESID_PRE,
                positions=Positions(scope=Scope.GENERATED, applies_at=AppliesAt.EVERY_STEP),
            ),
            alpha=alpha,
            vector=vector,
            provenance=Provenance(source="noema-experiment"),
        )
        t = time.perf_counter()
        cfg_steer = Config(**common, interventions=(spec,))
        gen, _, _ = adapter.generate(ids, cfg_steer, max_new_tokens=MAX_NEW)
        return gen, round(time.perf_counter() - t, 2)

    steer_ids, steer_seconds = steer(2.0)
    zero_ids, zero_seconds = steer(0.0)

    record = {
        "generated_at": datetime.now(UTC).isoformat(),
        "model_id": adapter.model_id,
        "revision": adapter.revision,
        "family": caps["family"],
        "quantization": caps["quantization"],
        "architecture_verified": caps["architecture_verified"],
        "supported_streams": caps["supported_streams"],
        "hidden_size": caps["hidden_size"],
        "layer_count": caps["layer_count"],
        "kv_heads": caps["kv_heads"],
        "prompt": PROMPT,
        "prompt_ids": ids,
        "baseline_ids": base_ids,
        "baseline_text": adapter.decode(base_ids),
        "raw_ids": raw_ids,
        "raw_text": adapter.decode(raw_ids),
        "zero_intervention_equivalent": base_ids == raw_ids,
        "steer_alpha": 2.0,
        "steer_ids": steer_ids,
        "steer_text": adapter.decode(steer_ids),
        "steer_changes_output": steer_ids != base_ids,
        "steer_first_divergence": next(
            (i for i, (a, b) in enumerate(zip(base_ids, steer_ids, strict=False)) if a != b), None
        ),
        "alpha_zero_ids": zero_ids,
        "alpha_zero_equivalent": zero_ids == base_ids,
        "cache_position": base_ckpt.position,
        "timings_seconds": {
            "baseline": round(base_seconds, 3),
            "raw": round(raw_seconds, 3),
            "steer": steer_seconds,
            "alpha_zero": zero_seconds,
        },
        "baseline_tok_per_s": round(len(base_ids) / base_seconds, 2),
        "vram": {
            "free_mb": round(torch.cuda.mem_get_info()[0] / 1048576, 1),
            "allocated_mb": round(torch.cuda.memory_allocated() / 1048576, 1),
            "reserved_mb": round(torch.cuda.memory_reserved() / 1048576, 1),
        },
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    slug = MODEL_ID.rsplit("/", 1)[-1].lower()
    target = RESULTS / f"adapter_{slug}_{stamp}.json"
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))
    print("wrote", target)

    ok = (
        record["zero_intervention_equivalent"]
        and record["alpha_zero_equivalent"]
        and record["steer_changes_output"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
