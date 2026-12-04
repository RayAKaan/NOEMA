"""Phase 1.2 §9: measure what token-level continuation actually changes, on real GPT-2.

This script exists to keep two kinds of evidence apart:

* **correctness** — established in `tests/real/test_token_continuation.py` (token-identical
  answers vs a clean recomputation). Nothing here re-grades that.
* **cost** — measured here: characters re-tokenised, prefill positions reused vs recomputed,
  CPU wall-clock for the continuation step, and checkpoint write/read overhead.

Everything runs on the local CPU with the locally cached `gpt2` weights. Nothing is downloaded
(`local_files_only`), nothing is trained, and no timing is extrapolated to hardware that was not
measured. Timings on a shared CPU sandbox are noisy; the medians are reported with min/max so
the spread is visible, and only differences far larger than the spread are described as
differences.

    python3 experiments/phase120_token_continuation.py [--repeat 5]

Writes `experiments/results/phase120_token_continuation/measurements.json` and prints a table.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.hf_hooks import HFHooksAdapter  # noqa: E402
from core.checkpoint import lifecycle as checkpoint_lifecycle  # noqa: E402
from core.checkpoint.store import CheckpointStore  # noqa: E402
from core.continuation import resolve  # noqa: E402
from core.engine import BranchRequest, Engine  # noqa: E402
from core.reality.model import RuntimeIdentity  # noqa: E402
from core.runtime.transparency import verify_reuse  # noqa: E402
from core.schema.intervention import Config  # noqa: E402

MODEL_ID = "gpt2"
PROMPT = "The ocean city and the bells"
TAIL = " of the harbour rang"
GEN = 8
# Every request in this script stays in one conversation: a run in another conversation is
# rejected by the compiler (`conversation_changed`), and a rejected request has no cost to
# measure. That mistake produced a 0.3 ms "prefill" in the first version of this file.
CONV = "c-phase120"

OUT_DIR = ROOT / "experiments" / "results" / "phase120_token_continuation"


class CountingAdapter:
    """Pass-through proxy that counts `encode` work without changing the adapter.

    Tokenisation cost is the input the phase claims to remove, so it is counted rather than
    assumed: `encode_calls` / `encoded_chars` are what the engine asked the tokenizer to do.
    """

    def __init__(self, inner):
        self._inner = inner
        self.encode_calls = 0
        self.encoded_chars = 0
        self.encode_seconds = 0.0

    def reset(self):
        self.encode_calls = 0
        self.encoded_chars = 0
        self.encode_seconds = 0.0

    def encode(self, prompt, *args, **kwargs):
        started = time.perf_counter()
        try:
            return self._inner.encode(prompt, *args, **kwargs)
        finally:
            self.encode_seconds += time.perf_counter() - started
            self.encode_calls += 1
            self.encoded_chars += len(prompt)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _engine(adapter, **kwargs) -> Engine:
    return Engine(adapter, runtime=RuntimeIdentity(adapter="hf_hooks", version="0.1.0",
                                                 engine="cpu"), **kwargs)


def _config(adapter) -> Config:
    return Config(model_id=MODEL_ID, model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=(), temperature=0.0)


def _executed(reality, expected_mode: str, label: str):
    """Refuse to measure a run that did not do the work.

    The first version of this script timed two rejections: the requests used a different
    conversation id from the parent's, so the compiler declined them (`conversation_changed`)
    and the "cost" was ~0.3 ms of doing nothing. A plan is not a run, and a rejected request
    is not a measurement, so this asserts execution rather than trusting the timing.
    """
    state = getattr(reality.state, "value", reality.state)
    # `paused` is an executed run that hit the guardrail: it generated tokens, so there is work
    # to time. `rejected` and `failed` are the states that must never be measured.
    if state not in ("completed", "paused"):
        raise SystemExit(f"{label}: reality is {state}, which did no work "
                         f"(stop_reason={reality.stop_reason}); refusing to measure it")
    mode = getattr(reality.cache_mode, "value", reality.cache_mode)
    if mode != expected_mode:
        raise SystemExit(f"{label}: expected cache mode {expected_mode}, got {mode}")
    return reality


def _median(values):
    return round(statistics.median(values), 6) if values else None


def _spread(values):
    return {"min": round(min(values), 6), "max": round(max(values), 6),
            "median": _median(values), "n": len(values)} if values else {}


def main(repeat: int) -> int:
    started_all = time.perf_counter()
    raw = HFHooksAdapter(model_id=MODEL_ID).load()
    adapter = CountingAdapter(raw)
    engine = _engine(adapter)

    ckpt_dir = Path("/tmp/phase120_ckpt")
    ckpt_engine = _engine(adapter, checkpoint_store=CheckpointStore(ckpt_dir / "store"),
                          checkpoint_ttl_seconds=86_400.0)

    config = _config(adapter)
    ident = engine.model_identity()

    # The parent is produced once: every measurement below continues from this same Reality, so
    # the two paths see identical state and differ only in how the prompt sequence arrives.
    parent_started = time.perf_counter()
    parent = engine.run(BranchRequest(
        conversation_id=CONV, prompt=PROMPT, config=config, max_new_tokens=24,
        with_guardrail=True, guardrail_threshold=0.4)).reality
    parent_seconds = time.perf_counter() - parent_started
    parent_ids = list(parent.token_history.all_ids)

    # The documented lossy round trip: text -> decode -> encode changes the sequence.
    as_text = PROMPT + parent.text
    round_trip_ids = raw.encode(as_text)
    lossy = round_trip_ids[:len(parent_ids)] != parent_ids
    first_loss = next((i for i, (a, b) in enumerate(zip(round_trip_ids, parent_ids)) if a != b),
                      None)

    rows = {"legacy_text": [], "exact_ids": []}
    verify = []
    tokenise = {"legacy_text": [], "exact_ids": []}

    for _ in range(repeat):
        # ---- the pre-1.2 shape: the client sends accumulated text, the engine re-tokenises it
        adapter.reset()
        started = time.perf_counter()
        legacy = engine.run(BranchRequest(
            conversation_id=CONV, prompt=as_text + TAIL, config=config,
            max_new_tokens=GEN, parent=parent, with_guardrail=False)).reality
        legacy_seconds = time.perf_counter() - started
        if legacy.cache_mode.value != "recomputed":
            raise SystemExit(f"legacy continuation was {legacy.cache_mode.value}, expected "
                             f"recomputed; refusing to measure")
        legacy_cov = (legacy.executed_plan or {})["coverage"]
        rows["legacy_text"].append({
            "seconds": legacy_seconds,
            "prompt_len": legacy.prompt_len,
            "cache_mode": legacy.cache_mode.value,
            "relation": legacy_cov["relation"],
            "reusable_tokens": legacy_cov["reusable_tokens"],
            "tokens_to_rebuild": legacy_cov["tokens_to_rebuild"],
            "encode_calls": adapter.encode_calls,
            "encoded_chars": adapter.encoded_chars,
            "encode_seconds": adapter.encode_seconds,
        })

        # ---- Phase 1.2: the server resolves the parent's stored ids; only the tail is tokenised
        adapter.reset()
        resolved = resolve(parent=parent, new_text=TAIL, adapter=adapter, model_identity=ident,
                           tokenizer_hash=ident.tokenizer_hash, continuation=True,
                           context_window=adapter.context_window)
        started = time.perf_counter()
        exact = engine.run(BranchRequest(
            conversation_id=CONV, prompt=TAIL, config=config, max_new_tokens=GEN,
            parent=parent, with_guardrail=False, prompt_ids=resolved.prompt_ids,
            token_provenance=resolved.token_provenance)).reality
        exact_seconds = time.perf_counter() - started
        _executed(exact, "reused", "exact id continuation")
        exact_cov = (exact.executed_plan or {})["coverage"]
        rows["exact_ids"].append({
            "seconds": exact_seconds,
            "prompt_len": exact.prompt_len,
            # `resolve` tokenises the appended tail; the engine tokenises nothing.
            "encode_calls": adapter.encode_calls,
            "encoded_chars": adapter.encoded_chars,
            "encode_seconds": adapter.encode_seconds,
            "cache_mode": exact.cache_mode.value,
            "relation": exact_cov["relation"],
            "reusable_tokens": exact_cov["reusable_tokens"],
            "tokens_to_rebuild": exact_cov["tokens_to_rebuild"],
        })
        tokenise["legacy_text"].append({
            "encode_calls": adapter.encode_calls,
            "encoded_chars": adapter.encoded_chars,
        })
        verify.append(verify_reuse(engine, exact))

    # ---- prefill isolation: one generated token, so the timing is dominated by prefill
    prefill = {"legacy_text": [], "exact_ids": []}
    for _ in range(repeat):
        started = time.perf_counter()
        prefill_legacy = engine.run(BranchRequest(
            conversation_id=CONV, prompt=as_text + TAIL, config=config,
            max_new_tokens=1, parent=parent, with_guardrail=False)).reality
        prefill["legacy_text"].append(time.perf_counter() - started)
        _executed(prefill_legacy, "recomputed", "prefill-only legacy text")

        resolved = resolve(parent=parent, new_text=TAIL, adapter=adapter, model_identity=ident,
                           tokenizer_hash=ident.tokenizer_hash, continuation=True,
                           context_window=adapter.context_window)
        started = time.perf_counter()
        prefill_exact = engine.run(BranchRequest(
            conversation_id=CONV, prompt=TAIL, config=config, max_new_tokens=1,
            parent=parent, with_guardrail=False, prompt_ids=resolved.prompt_ids,
            token_provenance=resolved.token_provenance)).reality
        prefill["exact_ids"].append(time.perf_counter() - started)
        _executed(prefill_exact, "reused", "prefill-only exact ids")

        # ---- checkpoint overhead: the same run with and without persistence, plus a restore
    write_seconds, plain_seconds, read_seconds, ckpt_bytes = [], [], [], []
    for _ in range(repeat):
        started = time.perf_counter()
        run = ckpt_engine.run(BranchRequest(
            conversation_id=CONV, prompt=PROMPT, config=config, max_new_tokens=24,
            with_guardrail=True, guardrail_threshold=0.4)).reality
        write_seconds.append(time.perf_counter() - started)

        started = time.perf_counter()
        plain = engine.run(BranchRequest(
            conversation_id=CONV, prompt=PROMPT, config=config, max_new_tokens=24,
            with_guardrail=True, guardrail_threshold=0.4)).reality
        plain_seconds.append(time.perf_counter() - started)
        _executed(plain, "none", "unpersisted parent")

        _executed(run, "none", "checkpointed parent")
        if run.checkpoint_id:
            ckpt_bytes.append(ckpt_engine.checkpoint_store.metadata(run.checkpoint_id).size_bytes)
            # Restore goes through the same path the engine uses, so the timing includes
            # compatibility verification and the payload digest check, not just a file read.
            read_started = time.perf_counter()
            checkpoint_lifecycle.restore(
                ckpt_engine.checkpoint_store, run, adapter,
                checkpoint_id=run.checkpoint_id, config_hash=run.config_hash,
                model_identity=ident, runtime=ckpt_engine.runtime)
            read_seconds.append(time.perf_counter() - read_started)

    restore_seconds = []
    for _ in range(min(repeat, 3)):
        fresh = _engine(adapter, checkpoint_store=CheckpointStore(ckpt_dir / "store"),
                        checkpoint_ttl_seconds=86_400.0)
        resolved = resolve(parent=parent, new_text=TAIL, adapter=adapter, model_identity=ident,
                           tokenizer_hash=ident.tokenizer_hash, continuation=True,
                           context_window=adapter.context_window)
        started = time.perf_counter()
        restored_child = fresh.run(BranchRequest(
            conversation_id=CONV, prompt=TAIL, config=config, max_new_tokens=GEN,
            parent=run, with_guardrail=False, prompt_ids=resolved.prompt_ids,
            token_provenance=resolved.token_provenance)).reality
        restore_seconds.append(time.perf_counter() - started)
        assert restored_child.cache_mode.value == "reused", restored_child.cache_mode

    # ---- does the gap grow with prompt length? Prefill cost scales with the positions
    # recomputed, so a 25-token parent understates it. Run the same two paths at three sizes.
    #
    # Note what this sweep can and cannot show: if the accumulated text round-trips exactly at
    # a given size, *both* paths reuse the whole cache and the difference is nil. The old path's
    # cost was never a general tax — it was a hazard that fired on particular boundaries
    # (`round_trip_lossy` below records which sizes hit it).
    scaling = []
    base = "The ocean city and the bells of the harbour rang again. "
    for target in (8, 64, 192):
        text = (base * 40)[: max(1, target * 4)].strip()
        ids = raw.encode(text)
        if len(ids) < 4:
            continue
        big = engine.run(BranchRequest(
            conversation_id=CONV, prompt=text, config=config, max_new_tokens=24,
            with_guardrail=True, guardrail_threshold=0.4)).reality
        big_ids = list(big.token_history.all_ids)
        big_text = text + big.text
        entry = {"prompt_chars": len(text), "parent_prompt_len": big.prompt_len,
                 "parent_total_len": big.token_history.total_len,
                 "round_trip_lossy": raw.encode(big_text)[:len(big_ids)] != big_ids,
                 "legacy_text": [], "exact_ids": []}
        for _ in range(3):
            started = time.perf_counter()
            legacy_big = engine.run(BranchRequest(
                conversation_id=CONV, prompt=big_text + TAIL, config=config,
                max_new_tokens=GEN, parent=big, with_guardrail=False)).reality
            entry["legacy_text"].append({
                "seconds": time.perf_counter() - started,
                "reusable_tokens": (legacy_big.executed_plan or {})["coverage"]["reusable_tokens"],
                "tokens_to_rebuild":
                    (legacy_big.executed_plan or {})["coverage"]["tokens_to_rebuild"],
                "cache_mode": legacy_big.cache_mode.value,
            })
            resolved_big = resolve(parent=big, new_text=TAIL, adapter=adapter,
                                   model_identity=ident, tokenizer_hash=ident.tokenizer_hash,
                                   continuation=True, context_window=adapter.context_window
                                   if adapter.context_window else None)
            started = time.perf_counter()
            exact_big = engine.run(BranchRequest(
                conversation_id=CONV, prompt=TAIL, config=config, max_new_tokens=GEN,
                parent=big, with_guardrail=False, prompt_ids=resolved_big.prompt_ids,
                token_provenance=resolved_big.token_provenance)).reality
            entry["exact_ids"].append({
                "seconds": time.perf_counter() - started,
                "reusable_tokens": (exact_big.executed_plan or {})["coverage"]["reusable_tokens"],
                "tokens_to_rebuild":
                    (exact_big.executed_plan or {})["coverage"]["tokens_to_rebuild"],
                "cache_mode": exact_big.cache_mode.value,
            })
        for path in ("legacy_text", "exact_ids"):
            entry[path + "_median_seconds"] = _median([e["seconds"]
                                                       for e in entry[path]])
        scaling.append(entry)

    legacy_median = _median([r["seconds"] for r in rows["legacy_text"]])
    exact_median = _median([r["seconds"] for r in rows["exact_ids"]])

    document = {
        "phase": "1.2",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": __import__("os").cpu_count(),
            "model_id": MODEL_ID,
            "weights": "locally cached (local_files_only); nothing downloaded",
            "precision": "float32",
            "threads": "library default",
        },
        "setup": {
            "prompt": PROMPT,
            "tail": TAIL,
            "max_new_tokens_parent": 24,
            "max_new_tokens_continuation": GEN,
            "guardrail_threshold": 0.4,
            "repeat": repeat,
            "parent_prompt_len": parent.prompt_len,
            "parent_total_len": parent.token_history.total_len,
            "parent_seconds": round(parent_seconds, 6),
            "parent_cache_mode": parent.cache_mode.value,
            "parent_stop_reason": parent.stop_reason,
        },
        "round_trip": {
            "text": as_text,
            "parent_ids": parent_ids,
            "re_encoded_ids": round_trip_ids,
            "lossy": lossy,
            "first_divergence": first_loss,
            "re_encoded_len": len(round_trip_ids),
            "parent_len": len(parent_ids),
        },
        "per_run": rows,
        "summary": {
            "legacy_text": {
                "seconds": _spread([r["seconds"] for r in rows["legacy_text"]]),
                "encoded_chars": _spread([r["encoded_chars"] for r in rows["legacy_text"]]),
                "encode_calls": _spread([r["encode_calls"] for r in rows["legacy_text"]]),
                "encode_seconds": _spread([r["encode_seconds"] for r in rows["legacy_text"]]),
                "reusable_tokens": _spread([r["reusable_tokens"] for r in rows["legacy_text"]]),
                "tokens_to_rebuild": _spread(
                    [r["tokens_to_rebuild"] for r in rows["legacy_text"]]),
                "cache_mode": sorted({r["cache_mode"] for r in rows["legacy_text"]}),
            },
            "exact_ids": {
                "seconds": _spread([r["seconds"] for r in rows["exact_ids"]]),
                "encoded_chars": _spread([r["encoded_chars"] for r in rows["exact_ids"]]),
                "encode_calls": _spread([r["encode_calls"] for r in rows["exact_ids"]]),
                "encode_seconds": _spread([r["encode_seconds"] for r in rows["exact_ids"]]),
                "reusable_tokens": _spread([r["reusable_tokens"] for r in rows["exact_ids"]]),
                "tokens_to_rebuild": _spread(
                    [r["tokens_to_rebuild"] for r in rows["exact_ids"]]),
                "cache_mode": sorted({r["cache_mode"] for r in rows["exact_ids"]}),
            },
            "wall_clock_ratio_legacy_over_exact": (
                round(legacy_median / exact_median, 3)
                if legacy_median and exact_median else None),
            "prefill_positions": {
                "avoided_by_id_path": rows["exact_ids"][0]["reusable_tokens"],
                "recomputed_on_text_path": rows["legacy_text"][0]["tokens_to_rebuild"],
            },
            "verification": {
                "runs": len(verify),
                "all_verified": all(v.get("verified") for v in verify),
                "identical_tokens": all(v["recorded_tokens"] == v["clean_tokens"]
                                        for v in verify),
            },
            "checkpoint": {
                "run_with_store_seconds": _spread(write_seconds),
                "run_without_store_seconds": _spread(plain_seconds),
                "write_overhead_seconds": _spread(
                    [a - b for a, b in zip(write_seconds, plain_seconds)]),
                "restore_read_and_verify_seconds": _spread(read_seconds),
                "bytes": _spread([b for b in ckpt_bytes if b]),
                "continuation_after_restore_seconds": _spread(restore_seconds),
            },
        },
        "prefill_only": {
            "legacy_text_seconds": _spread(prefill["legacy_text"]),
            "exact_ids_seconds": _spread(prefill["exact_ids"]),
            "difference_seconds": _spread([a - b for a, b in zip(prefill["legacy_text"],
                                                                prefill["exact_ids"])]),
        },
        "scaling": scaling,
        "caveats": [
            "CPU only, single process, library default thread count; absolute seconds are not "
            "transferable to other hardware.",
            "The parent is generated once and shared by both paths, so both continue from "
            "identical state; the continuation itself is what is timed.",
            "The id path still tokenises the appended tail once (in core.continuation.resolve); "
            "what it avoids is re-tokenising the parent's prefix and re-prefilling those "
            "positions.",
            "Wall-clock ratios are reported for completeness, not as a product claim: the "
            "positions-reused/recomputed counts are the deterministic quantity.",
        ],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "measurements.json"
    path.write_text(json.dumps(document, indent=2) + "\n")

    total = time.perf_counter() - started_all
    print(json.dumps(document["summary"], indent=2))
    print(f"\nround trip lossy: {lossy} (first divergence {first_loss}), "
          f"{len(round_trip_ids)} ids vs {len(parent_ids)} parent ids")
    print(f"wrote {path.relative_to(ROOT)} in {total:.1f}s")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    raise SystemExit(main(args.repeat))
