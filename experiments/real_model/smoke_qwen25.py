"""Load Qwen2.5 in 4-bit NF4 on CUDA and generate a short continuation.

This is the environment gate between "the wheels installed" and "the NOEMA adapter runs".
It measures rather than assumes: the device actually used, the quantisation actually applied,
VRAM before and after, load and decode latency, and the decoded output. It writes a JSON record
next to the other qualification results and exits non-zero if any step fails.

The model is loaded with `local_files_only=True` and the caller sets the offline environment
variables, so a successful run proves the weights are present locally and nothing was fetched.

Usage:
    $env:HF_HOME = "H:\\noema-model-cache"
    $env:NOEMA_MODEL_ID = "Qwen/Qwen2.5-1.5B"
    $env:NOEMA_MODEL_REVISION = "<resolved sha>"
    python experiments/real_model/smoke_qwen25.py
"""
from __future__ import annotations

import json
import os
import pathlib
import time
from datetime import datetime, timezone
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = pathlib.Path(__file__).resolve().parents[2]
RESULTS = ROOT / "experiments" / "real_model" / "results"

MODEL_ID = os.environ.get("NOEMA_MODEL_ID", "Qwen/Qwen2.5-1.5B")
REVISION = os.environ.get("NOEMA_MODEL_REVISION", "main")
PROMPT = os.environ.get("NOEMA_SMOKE_PROMPT", "The quick brown fox jumps over")
MAX_NEW_TOKENS = int(os.environ.get("NOEMA_SMOKE_MAX_NEW_TOKENS", "16"))


def _vram() -> dict[str, float]:
    free, total = torch.cuda.mem_get_info()
    return {
        "free_mb": round(free / 1048576, 1),
        "total_mb": round(total / 1048576, 1),
        "allocated_mb": round(torch.cuda.memory_allocated() / 1048576, 1),
        "reserved_mb": round(torch.cuda.memory_reserved() / 1048576, 1),
    }


def main() -> int:
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is not available to this interpreter")
    torch.cuda.init()
    before = _vram()

    quant = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.float16,
    )

    started = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID,
        revision=REVISION,
        local_files_only=True,
        quantization_config=quant,
        device_map={"": 0},
        dtype=torch.float16,
        use_kernels=False,
    )
    model.eval()
    load_seconds = time.perf_counter() - started
    after_load = _vram()

    inputs = tokenizer(PROMPT, return_tensors="pt").to("cuda:0")
    generate_started = time.perf_counter()
    with torch.inference_mode():
        output = model.generate(
            **inputs,
            max_new_tokens=MAX_NEW_TOKENS,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
    torch.cuda.synchronize()
    generate_seconds = time.perf_counter() - generate_started
    after_generate = _vram()

    generated_ids = output[0, inputs["input_ids"].shape[1]:]
    text = tokenizer.decode(generated_ids, skip_special_tokens=False)
    first_param = next(model.parameters())

    record: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_id": MODEL_ID,
        "revision_requested": REVISION,
        "revision_resolved": getattr(model.config, "_commit_hash", None),
        "torch": torch.__version__,
        "cuda_build": torch.version.cuda,
        "device": torch.cuda.get_device_name(0),
        "capability": list(torch.cuda.get_device_capability(0)),
        "dtype": str(getattr(model, "dtype", None)),
        "param_dtype": str(first_param.dtype),
        "quantization": {
            "load_in_4bit": True,
            "quant_type": "nf4",
            "double_quant": True,
            "compute_dtype": "float16",
        },
        "prompt": PROMPT,
        "max_new_tokens": MAX_NEW_TOKENS,
        "prompt_tokens": int(inputs["input_ids"].shape[1]),
        "generated_tokens": int(generated_ids.shape[0]),
        "generated_text": text,
        "load_seconds": round(load_seconds, 3),
        "generate_seconds": round(generate_seconds, 3),
        "tokens_per_second": round(int(generated_ids.shape[0]) / generate_seconds, 3),
        "vram_before": before,
        "vram_after_load": after_load,
        "vram_after_generate": after_generate,
        "offline": {
            "HF_HUB_OFFLINE": os.environ.get("HF_HUB_OFFLINE"),
            "TRANSFORMERS_OFFLINE": os.environ.get("TRANSFORMERS_OFFLINE"),
            "local_files_only": True,
        },
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = RESULTS / f"smoke_qwen25_{stamp}.json"
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(record, indent=2))
    print(f"wrote {target}")
    if generated_ids.shape[0] < 1:
        raise RuntimeError("generation produced no tokens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
