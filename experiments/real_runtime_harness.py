"""Phase 0.9.2 real-runtime experiment harness.

Everything in this module writes machine-readable evidence and never asserts a quality
claim. It is deliberately thin: it drives the *product* code path
(`core.engine.Engine` + an adapter) rather than re-implementing generation, so what the
artefacts describe is what the API would actually serve.

Two rules the module enforces:

1. **No fabricated execution.** Every number in an artefact comes from a run that
   happened. If a stage cannot run, the artefact records the exception and `ok: false`;
   the harness never retries until something looks good.
2. **Mechanical correctness is separated from output quality.** Fields named
   `mechanical` describe whether the machinery did what it said (tokens identical, cache
   really continued, hook really received the alpha). Nothing in an artefact is a claim
   that an intervention produced *better* text.

Usage (CPU, no network - weights must already be in the HF cache):

    python3 -m experiments.real_runtime --model gpt2 --out experiments/results

Artefacts land in `experiments/results/phase092_<model>_<timestamp>/`:

    manifest.json     model id + exact file digests, hardware, runtime versions, params
    A_generation.json raw tokens, per-step records, latency, memory
    B_identity.json   ids, ancestry, provenance digests
    C_branching.json  reuse vs recompute, output equality, ancestry
    D_interventions.json alpha bounds, hook receipt, token echo, instability checks
    E_checkpoints.json what a "checkpoint" actually is on this runtime
    F_comparison.json two real Realities compared field by field
    README.md         human-readable summary generated from the JSON, not hand-written
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------- #
# Environment capture
# --------------------------------------------------------------------------- #
def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True,
                              check=False).stdout.strip()
    except Exception:  # noqa: BLE001 - evidence, not a requirement
        return ""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def model_file_digests(model_id: str, revision: str) -> dict[str, Any]:
    """Digest the exact weight files on disk.

    A revision string is not evidence: `main` is a moving target and a local cache can be
    stale. What identifies the run is the bytes that were loaded, so the largest blobs in
    the snapshot are hashed and recorded.
    """
    safe = "models--" + model_id.replace("/", "--")
    root = Path(os.environ.get("HF_HUB_CACHE",
                               Path.home() / ".cache" / "huggingface" / "hub")) / safe
    snap = root / "snapshots" / revision
    if not snap.exists():
        # `main` is a ref; resolve it to the commit actually present.
        ref = root / "refs" / revision
        if ref.exists():
            snap = root / "snapshots" / ref.read_text(encoding='utf-8').strip()
    out: dict[str, Any] = {"snapshot_dir": str(snap), "files": {}}
    if not snap.exists():
        out["error"] = f"no cached snapshot at {snap}"
        return out
    for path in sorted(snap.iterdir()):
        if path.is_file() and path.stat().st_size > 1_000_000:
            out["files"][path.name] = {"sha256": _sha256_file(path),
                                       "bytes": path.stat().st_size}
    out["resolved_snapshot"] = snap.name
    return out


def environment() -> dict[str, Any]:
    import torch
    import transformers

    def _ver(mod: str) -> str:
        try:
            return __import__(mod).__version__
        except Exception:  # noqa: BLE001
            return "absent"

    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "cpu_model": _cpu_model(),
        "ram_total_mb": _mem_total_mb(),
        "gpu": {"available": torch.cuda.is_available(),
                "count": torch.cuda.device_count(),
                "names": [torch.cuda.get_device_name(i)
                          for i in range(torch.cuda.device_count())]},
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "numpy": _ver("numpy"),
        "psutil": _ver("psutil"),
        "torch_num_threads": torch.get_num_threads(),
        "git": {"branch": _git("branch", "--show-current"),
                "head": _git("rev-parse", "HEAD"),
                "dirty": bool(_git("status", "--porcelain"))},
    }


def _cpu_model() -> str:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding='utf-8')
        for line in text.splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except Exception:  # noqa: BLE001
        pass
    return platform.processor() or "unknown"


def _mem_total_mb() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding='utf-8').splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) // 1024
    except Exception:  # noqa: BLE001
        pass
    return None


def peak_rss_mb() -> float:
    """Peak resident set of this process, in MB. `ru_maxrss` is KB on Linux."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


# --------------------------------------------------------------------------- #
# Small utilities
# --------------------------------------------------------------------------- #
def _json_default(obj: Any) -> Any:
    if isinstance(obj, (bytes, bytearray)):
        return f"<{len(obj)} bytes>"
    if hasattr(obj, "as_dict"):
        return obj.as_dict()
    if hasattr(obj, "value"):
        return obj.value
    return repr(obj)


def write(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=_json_default))
    print(f"  wrote {path.name} ({path.stat().st_size} bytes)")


def config_for(adapter: Any, interventions: tuple = (), *, temperature: float = 0.0,
               seed: int | None = None) -> Any:
    """Build a `Config` from the adapter's own measured identity.

    The identity is read from `capabilities()`, so a run against Qwen2.5 cannot silently
    carry GPT-2's tokenizer hash.
    """
    from core.schema.intervention import Config

    caps = adapter.capabilities()
    # `tokenizer_hash` is an adapter property, not a `capabilities()` key (the API layers
    # it in with `setdefault`). Read the property so the harness cannot diverge from it.
    tok = caps.get("tokenizer_hash") or adapter.tokenizer_hash
    return Config(model_id=caps["model_id"], model_revision=caps["revision"],
                  tokenizer_hash=tok, precision=caps["precision"],
                  interventions=interventions, temperature=temperature, seed=seed)


def steer_spec(adapter: Any, *, alpha: float, layer: int, stream: str = "resid_pre",
               scope: str = "generated", span: list[int] | None = None) -> Any:
    from core.schema.intervention import InterventionSpec

    positions: dict[str, Any] = {"scope": scope, "applies_at": "every_step"}
    if span is not None:
        positions["span"] = span
    return InterventionSpec(
        label=f"alpha {alpha:+.1f} L{layer} {stream}",
        kind="activation_steer",
        target={"model_family": adapter.capabilities()["family"], "layers": [layer],
                "stream": stream, "positions": positions},
        alpha=alpha,
        # A direction is required by the schema but its *content* is not what is being
        # measured here; the mechanical question is whether the requested alpha reaches the
        # hook and changes the computation. Named honestly so nobody reads it as a probe.
        # `vector_ref` is required by the schema; its content is not what is measured
        # here. The mechanical question is whether the requested alpha reaches the hook
        # and changes the computation, so the note lives in `source`, which is the only
        # free-text slot `Provenance` permits.
        vector_ref=f"vec:phase092:placeholder:L{layer}",
        provenance={"source": "phase092_harness_placeholder_direction_"
                              "mechanism_not_semantics"})


def reality_brief(r: Any) -> dict[str, Any]:
    """The subset of a Reality that identifies it, without tensors."""
    return {
        "reality_id": r.reality_id,
        "conversation_id": r.conversation_id,
        "turn_index": r.turn_index,
        "label": r.label,
        "state": r.state.value,
        "relation_type": r.relation_type.value,
        "parent_ids": list(r.parent_ids),
        "fork_at_token": r.fork_at_token,
        "model": {"id": r.model.id, "family": r.model.family,
                  "revision": r.model.revision, "precision": r.model.precision,
                  "weight_hash": r.model.weight_hash,
                  "tokenizer_hash": r.model.tokenizer_hash,
                  "simulated": r.model.family == "fake"},
        "runtime": {"adapter": r.runtime.adapter, "engine": r.runtime.engine,
                    "version": r.runtime.version},
        "config_hash": r.config_hash,
        "resolved_fingerprint": r.resolved_fingerprint,
        "cache": {"mode": r.cache_mode.value, "from_token": r.cache_from_token,
                  "checkpoint_id": r.checkpoint_id},
        "prompt_len": r.prompt_len,
        "gen_tokens": r.gen_tokens,
        "stop_reason": r.stop_reason.value if r.stop_reason else None,
        "cost": asdict(r.cost),
        "content": {"prompt_ids_digest": r.prompt_ids_digest,
                    "position_ids_digest": r.position_ids_digest,
                    "attention_mask_digest": r.attention_mask_digest,
                    "prompt_token_ids": list(r.token_history.prompt_ids),
                    "token_ids": list(r.token_history.generated_ids),
                    "text": r.text},
        "resolved_masks": [m.as_dict() for m in r.resolved_masks],
        "steps": [s.as_dict() for s in r.steps],
        "fault": None if r.fault is None else {
            "kind": r.fault.kind.value, "detail": r.fault.detail},
    }


def token_fingerprint(ids: list[int]) -> str:
    return "sha256:" + hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest()[:32]


def first_divergence(a: list[int], b: list[int]) -> dict[str, Any]:
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            return {"index": i, "a": a[i], "b": b[i]}
    if len(a) != len(b):
        return {"index": n, "a": a[n:n + 1], "b": b[n:n + 1],
                "note": "identical prefix, different length"}
    return {"index": None, "note": "identical"}
