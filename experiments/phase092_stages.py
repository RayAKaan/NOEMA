"""Phase 0.9.2 stages A-F: drive the product engine against a real adapter.

Run via `python3 -m experiments.run_phase092 --model gpt2`. Nothing here re-implements
generation: every Reality below is produced by `core.engine.Engine.run`, which is the same
call the API makes, so an artefact describes the shipping path.

The one deliberate exception is stage D's "did the hook receive the alpha" probe: the engine
does not expose per-step applied alpha for the *real* adapter's hook layer (it records
`steps`), so the harness additionally asks the adapter directly with
`activations()`. That is a measurement of the runtime, reported separately from anything
the product claims.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core.checkpoint import lifecycle as checkpoints
from core.schema.intervention import InterventionSpec
from core.engine import BranchRequest, Engine
from core.reality.model import RelationType, RuntimeIdentity, Stream

from experiments.real_runtime_harness import (
    config_for,
    first_divergence,
    peak_rss_mb,
    reality_brief,
    steer_spec,
    token_fingerprint,
    write,
)

PROMPT = "The capital of France is"
PROMPT_ALT = "In 1923, the first"


# --------------------------------------------------------------------------- #
# Setup
# --------------------------------------------------------------------------- #
def make_engine(model_id: str, *, revision: str = "main", dtype_name: str = "float32",
                device: str = "cpu") -> tuple[Any, Engine]:
    from adapters.hf_hooks import HFHooksAdapter

    adapter = HFHooksAdapter(model_id=model_id, revision=revision, device=device,
                             dtype_name=dtype_name).load()
    engine = Engine(adapter, runtime=RuntimeIdentity(
        adapter="hf_hooks", version=dtype_name, engine=device))
    return adapter, engine


def _run(engine: Engine, *, prompt: str = PROMPT, config: Any, max_new_tokens: int = 12,
         parent: Any = None, relation: RelationType = RelationType.ROOT,
         conversation_id: str = "phase092") -> tuple[Any, float]:
    started = time.perf_counter()
    result = engine.run(BranchRequest(
        conversation_id=conversation_id, prompt=prompt, config=config,
        max_new_tokens=max_new_tokens, parent=parent,
        relation=relation if parent is not None else RelationType.ROOT))
    return result, round((time.perf_counter() - started) * 1000.0, 2)


# --------------------------------------------------------------------------- #
# A. Generation
# --------------------------------------------------------------------------- #
def stage_a(adapter: Any, engine: Engine, out: Path, state: dict,
            *, max_new_tokens: int = 12) -> dict:
    cfg = config_for(adapter)
    result, wall_ms = _run(engine, config=cfg, max_new_tokens=max_new_tokens)
    r = result.reality

    # Independent re-tokenisation: does the product's own `decode` round-trip?
    text = r.text or ""
    retok = adapter.encode(text)

    artefact = {
        "ok": r.text is not None and r.gen_tokens > 0,
        "prompt": PROMPT,
        "prompt_token_ids": list(r.token_history.prompt_ids),
        "prompt_tokens": r.prompt_len,
        "generated_token_ids": list(r.token_history.generated_ids),
        "gen_tokens": r.gen_tokens,
        "generated_text": text,
        "token_fingerprint": token_fingerprint(list(r.token_history.generated_ids)),
        "sampling": {"mode": r.sampling_mode, "temperature": r.temperature,
                     "top_p": r.top_p, "seed": r.seed},
        "max_new_tokens": max_new_tokens,
        "stop_reason": r.stop_reason.value if r.stop_reason else None,
        "latency": {"engine_run_ms": wall_ms, "reported_prefill_ms": r.cost.prefill_ms,
                    "reported_decode_ms_per_token": r.cost.decode_ms_per_token,
                    "reported_gpu_ms": r.cost.gpu_ms,
                    "cost_record_note": ("gpu_ms must stay null on a CPU runtime; a CPU "
                                        "wall-clock in a field named gpu_ms is a "
                                        "mislabelled number")},
        "memory": {"peak_rss_mb": peak_rss_mb()},
        "reality": reality_brief(r),
        "mechanical": {
            "token_count_matches_history": r.gen_tokens == len(r.token_history.generated_ids),
            "text_is_decoding_of_ids": text == adapter.decode(
                list(r.token_history.generated_ids)),
            "decode_encode_is_lossless_here": retok == list(r.token_history.generated_ids),
            "simulated_flag": r.model.family == "fake",
            "steps_recorded": len(r.steps),
        },
        "control_steps": [s.as_dict() for s in r.steps],
    }
    write(out / "A_generation.json", artefact)
    # B and C branch from the same Reality, so it travels in the runner's state rather
    # than being regenerated (regenerating would make the stages non-comparable).
    artefact["_state"] = {"root_result": result}
    return artefact


# --------------------------------------------------------------------------- #
# B. Reality identity
# --------------------------------------------------------------------------- #
def stage_b(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    cfg = config_for(adapter)
    parent_result = state["root_result"]
    second, wall_ms = _run(engine, config=cfg, max_new_tokens=8,
                           parent=parent_result.reality,
                           relation=RelationType.CONTINUATION, conversation_id="phase092b")

    p, c = parent_result.reality, second.reality
    artefact = {
        "ok": True,
        "parent": reality_brief(p),
        "child": reality_brief(c),
        "identity": {
            "ids_unique": p.reality_id != c.reality_id,
            "child_names_parent": c.parent_ids == (p.reality_id,),
            "turn_index_increments": c.turn_index == p.turn_index + 1,
            "relation_recorded": c.relation_type is RelationType.CONTINUATION,
            "config_hash_stable": c.config_hash == p.config_hash,
            "child_reused_cache": c.cache_mode.value == "reused",
        },
        "provenance": {
            "prompt_ids_digest_stable": c.prompt_ids_digest == p.prompt_ids_digest,
            "position_digest_stable": c.position_ids_digest == p.position_ids_digest,
            "mask_digest_stable": c.attention_mask_digest == p.attention_mask_digest,
            "resolved_fingerprint_present": bool(c.resolved_fingerprint),
            "token_history_recorded": len(c.token_history.generated_ids) > 0,
            "model_identity_recorded": {
                "id": c.model.id, "revision": c.model.revision,
                "weight_hash": c.model.weight_hash,
                "tokenizer_hash": c.model.tokenizer_hash,
                "precision": c.model.precision},
            "runtime_identity_recorded": {"adapter": c.runtime.adapter,
                                          "engine": c.runtime.engine,
                                          "version": c.runtime.version},
        },
        "latency": {"engine_run_ms": wall_ms},
    }
    write(out / "B_identity.json", artefact)
    return artefact


# --------------------------------------------------------------------------- #
# C. Branching: reuse vs recompute
# --------------------------------------------------------------------------- #
def stage_c(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    cfg = config_for(adapter)
    root = state["root_result"]

    # (1) Identical config, live parent -> the compiler should authorise reuse.
    # The conversation id must be the parent's: the compiler's context gate rejects a
    # branch whose conversation changed (`conversation_changed`), which is correct and was
    # the first thing this stage measured when it passed the wrong id.
    conv = root.reality.conversation_id
    reused, reuse_ms = _run(engine, config=cfg, max_new_tokens=8, parent=root.reality,
                            relation=RelationType.CONTINUATION, conversation_id=conv)

    # (2) The same request against a parent re-read from the store: the live handle is
    #     gone, so whatever the plan says, the runtime must rebuild.
    stored = _roundtrip(root.reality, out)
    from_store, store_ms = _run(engine, config=cfg, max_new_tokens=8, parent=stored,
                                relation=RelationType.CONTINUATION,
                                conversation_id=conv)

    # (3) Same configuration, no parent at all: the from-scratch control.
    fresh, fresh_ms = _run(engine, config=cfg, max_new_tokens=8, conversation_id=conv)

    reuse_tokens = list(reused.reality.token_history.generated_ids)
    store_tokens = list(from_store.reality.token_history.generated_ids)
    fresh_tokens = list(fresh.reality.token_history.generated_ids)

    artefact = {
        "ok": True,
        "note": ("`reuse` is only truthful when a live cache handle exists. The API "
                 "re-reads every parent from the store, so in the served configuration a "
                 "REUSE plan is executed as a rebuild and the Reality now records "
                 "`recomputed` from token 0."),
        "live_parent": {
            "plan": reused.plan.kind.value,
            "reasons": [r.value for r in reused.plan.reasons],
            "recorded_cache_mode": reused.reality.cache_mode.value,
            "recorded_from_token": reused.reality.cache_from_token,
            "engine_run_ms": reuse_ms,
            "tokens": reuse_tokens,
            "identical_to_scratch": reuse_tokens == fresh_tokens,
        },
        "parent_from_store": {
            "plan": from_store.plan.kind.value,
            "reasons": [r.value for r in from_store.plan.reasons],
            "plan_from_token": from_store.plan.from_token,
            "recorded_cache_mode": from_store.reality.cache_mode.value,
            "recorded_from_token": from_store.reality.cache_from_token,
            "engine_run_ms": store_ms,
            "tokens": store_tokens,
            "identical_to_scratch": store_tokens == fresh_tokens,
        },
        "from_scratch_control": {
            "recorded_cache_mode": fresh.reality.cache_mode.value,
            "engine_run_ms": fresh_ms,
            "tokens": fresh_tokens,
            "token_fingerprint": token_fingerprint(fresh_tokens),
        },
        "mechanical": {
            # Contract A: an authorised reuse must not change the output.
            "reuse_preserves_output": reuse_tokens == fresh_tokens,
            "rebuild_preserves_output": store_tokens == fresh_tokens,
            "recorded_mode_matches_plan": (
                (reused.plan.kind.value == "reuse")
                == (reused.reality.cache_mode.value == "reused")),
            "ancestry_correct": from_store.reality.parent_ids == (root.reality.reality_id,),
            "divergence_from_scratch": first_divergence(store_tokens, fresh_tokens),
        },
        "timing_note": ("single-run wall-clock on a shared CPU; not a benchmark. Compare "
                        "runs, not milliseconds."),
    }
    write(out / "C_branching.json", artefact)
    return artefact


def _roundtrip(reality: Any, out: Path) -> Any:
    """Persist and reload a Reality through the real store, which is what the API does."""
    import tempfile

    from store.reality_store import RealityStore

    with tempfile.TemporaryDirectory() as tmp:
        store = RealityStore(tmp)
        store.put(reality)
        return store.get(reality.reality_id)


# --------------------------------------------------------------------------- #
# D. Interventions
# --------------------------------------------------------------------------- #
def stage_d(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    caps = adapter.capabilities()
    lo, hi = caps["alpha_envelope"]
    layers = caps.get("supported_layers") or [0]
    layer = layers[len(layers) // 2]
    stream = "resid_pre"

    baseline_cfg = config_for(adapter)
    baseline, baseline_ms = _run(engine, config=baseline_cfg, max_new_tokens=10,
                                 conversation_id="phase092d")
    base_tokens = list(baseline.reality.token_history.generated_ids)

    runs: list[dict[str, Any]] = []
    # A small, deliberately sparse grid. This is a mechanism check with a tiny sample and
    # is reported as such: n=1 per condition, one prompt, greedy decoding.
    for alpha in (0.5, 4.0, lo, hi):
        spec = steer_spec(adapter, alpha=alpha, layer=layer, stream=stream)
        cfg = config_for(adapter, (spec,))
        result, wall_ms = _run(engine, config=cfg, max_new_tokens=10,
                               conversation_id="phase092d")
        r = result.reality
        tokens = list(r.token_history.generated_ids)
        echo = _token_echo(base_tokens, tokens)
        runs.append({
            "alpha_requested": alpha,
            "plan": result.plan.kind.value,
            "reasons": [x.value for x in result.plan.reasons],
            "resolved_masks": [m.as_dict() for m in r.resolved_masks],
            "alpha_recorded_in_provenance": [m.alpha_raw for m in r.resolved_masks],
            "state": r.state.value,
            "stop_reason": r.stop_reason.value if r.stop_reason else None,
            "fault": None if r.fault is None else r.fault.detail,
            "tokens": tokens,
            "text": r.text,
            "differs_from_baseline": tokens != base_tokens,
            "first_divergence": first_divergence(base_tokens, tokens),
            "echo": echo,
            "stability": _stability(tokens),
            "engine_run_ms": wall_ms,
            "steps": [s.as_dict() for s in r.steps][:4],
            "hook_alpha_receipt": _hook_receipt(adapter, cfg, layer, stream, alpha),
        })

    unsupported = _unsupported_probe(adapter, engine)

    artefact = {
        "ok": all(not run["fault"] for run in runs),
        "alpha_envelope": [lo, hi],
        "site": {"layer": layer, "stream": stream, "scope": "generated"},
        "baseline": {"tokens": base_tokens, "text": baseline.reality.text,
                     "token_fingerprint": token_fingerprint(base_tokens),
                     "engine_run_ms": baseline_ms},
        "conditions": runs,
        "unsupported_kind": unsupported,
        "sample": {"prompts": 1, "conditions": len(runs) + 1, "decoding": "greedy",
                   "note": ("Mechanism only. n=1 per condition, one prompt. No claim "
                            "about output quality, and a change in tokens is not an "
                            "improvement.")},
        "mechanical": {
            # Explicitly `is True`, so a receipt that merely failed to report cannot be
            # counted as evidence. (`is not False` made this vacuously true once, when
            # every receipt carried only an error.)
            "alpha_reaches_hook_all_conditions": all(
                run["hook_alpha_receipt"].get("received") is True for run in runs),
            "hook_receipt_errors": [
                run["alpha_requested"] for run in runs
                if run["hook_alpha_receipt"].get("received") is None],
            "alpha_recorded_matches_requested": all(
                [m for m in run["alpha_recorded_in_provenance"]]
                == [run["alpha_requested"]] * len(run["alpha_recorded_in_provenance"])
                for run in runs),
            "no_run_faulted": all(run["fault"] is None for run in runs),
            "boundary_values_recorded": sorted({r["alpha_requested"] for r in runs})
            == sorted({0.5, 4.0, lo, hi}),
        },
    }
    write(out / "D_interventions.json", artefact)
    return artefact


def _token_echo(base: list[int], other: list[int]) -> dict[str, Any]:
    """How much of the baseline survives. Not a quality signal: an intervention that
    echoes everything did nothing measurable, and one that echoes nothing may be broken
    or may be powerful - the artefact cannot tell you which."""
    n = min(len(base), len(other))
    common = sum(1 for i in range(n) if base[i] == other[i])
    return {"shared_prefix_length": n, "positions_equal": common,
            "positions_equal_ratio": round(common / n, 4) if n else None}


def _stability(tokens: list[int]) -> dict[str, Any]:
    """Crude instability indicators, computed from the emitted tokens only."""
    if not tokens:
        return {"degenerate": True, "reason": "no tokens"}
    uniq = len(set(tokens))
    return {
        "degenerate": uniq == 1 and len(tokens) > 2,
        "unique_tokens": uniq,
        "token_entropy_ratio": round(uniq / len(tokens), 4),
        "longest_repeat_run": _longest_run(tokens),
    }


def _longest_run(tokens: list[int]) -> int:
    best = run = 1
    for i in range(1, len(tokens)):
        run = run + 1 if tokens[i] == tokens[i - 1] else 1
        best = max(best, run)
    return best


def _hook_receipt(adapter: Any, cfg: Any, layer: int, stream: str,
                  alpha: float) -> dict[str, Any]:
    """Ask the runtime whether the requested alpha changed an activation.

    This is the closest thing to "the hook received the intended config" that does not
    depend on the product's own bookkeeping: compute the same activations twice, with and
    without the intervention, and report the measured delta.
    """
    try:
        ids = adapter.encode(PROMPT)
        # Scope matters. The generation above uses `generated`, which by definition does not
        # cover the prompt, so a prompt-only forward pass shows no delta - reporting that as
        # "the hook never fired" would be a false negative. The receipt therefore uses the
        # *same alpha, layer and stream* with `scope: all`, so the mask covers the prompt
        # positions that `activations()` actually runs over. Signature is
        # `activations(prompt_ids, config, layers)` returning `{(layer, stream): tensor}`.
        probe = steer_spec(adapter, alpha=alpha, layer=layer, stream=stream, scope="all")
        base = adapter.activations(ids, config_for(adapter), [layer])[(layer, stream)]
        steered = adapter.activations(ids, config_for(adapter, (probe,)),
                                      [layer])[(layer, stream)]

        def _as_list(x: Any) -> Any:
            return x.detach().to("cpu").float().numpy() if hasattr(x, "detach") else x

        import numpy as np

        a, b = np.asarray(_as_list(base)), np.asarray(_as_list(steered))
        if a.shape != b.shape:
            return {"received": None, "note": f"shape mismatch {a.shape} vs {b.shape}"}
        delta = float(np.abs(b - a).max())
        # A direction scaled by alpha: the max |delta| should be non-zero for alpha != 0.
        nonzero = bool(delta > 0)
        return {"received": nonzero, "max_abs_delta": delta,
                "mean_abs_delta": float(np.abs(b - a).mean()),
                "units": "activation units, float32",
                "interpretation": ("the tensor changed by at least one LSB; this proves "
                                   "the hook ran, not that the change is meaningful")}
    except Exception as exc:  # noqa: BLE001 - recorded, never hidden
        return {"received": None, "error": f"{type(exc).__name__}: {exc}"}


def _unsupported_probe(adapter: Any, engine: Engine) -> dict[str, Any]:
    """A refusal must come from the compiler, with a reason, and cost nothing."""
    from core.schema.intervention import InterventionSpec

    caps = adapter.capabilities()
    bad_layer = max(caps.get("supported_layers") or [0]) + 50
    spec = InterventionSpec.model_validate({
        "label": "out of envelope layer", "kind": "activation_steer",
        "target": {"model_family": caps["family"], "layers": [bad_layer],
                   "stream": "resid_pre",
                   "positions": {"scope": "generated", "applies_at": "every_step"}},
        "alpha": 1.0, "vector_ref": "vec:probe", "provenance": {"source": "probe"}})
    result, wall_ms = _run(engine, config=config_for(adapter, (spec,)), max_new_tokens=4,
                           conversation_id="phase092d")
    return {
        "requested_layer": bad_layer,
        "plan": result.plan.kind.value,
        "reasons": [r.value for r in result.plan.reasons],
        "disclosures": list(result.plan.disclosures),
        "state": result.reality.state.value,
        "tokens_generated": len(result.reality.token_history.generated_ids),
        "engine_run_ms": wall_ms,
        "rejection_costs_nothing": len(result.reality.token_history.generated_ids) == 0,
    }


# --------------------------------------------------------------------------- #
# E. Checkpoints and cache persistence
# --------------------------------------------------------------------------- #
def stage_e(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    """Durable checkpoint lifecycle on the real model. Rewritten in Phase 1.0.

    Phase 0.9.2's version of this stage recorded that `kv_cache` was refused, that the engine
    never called the checkpoint subsystem, and that `checkpoint_id` was null on every run.
    All three statements were true then and are false now, so the stage is replaced rather
    than annotated: it now performs the lifecycle and reports what happened.

        1 generate  2 persist  3 discard the handle  4 new engine + new store object
        5 restore    6 branch   7 compare with a clean recomputation
        8 refusal paths: metadata_only, corrupt bytes, wrong position

    The "restart" here is the same simulation the integration tests use: `Reality` is
    round-tripped through the store, which drops the live cache handle, and the engine and
    checkpoint store are new objects over the same directory on disk. That is exactly what a
    process restart leaves behind.
    """
    import shutil
    import tempfile

    from core.checkpoint.store import CheckpointStore
    from core.reality.model import CacheMode

    cfg = config_for(adapter)
    ckpt_dir = Path(tempfile.mkdtemp(prefix="phase100-ckpt-"))
    store = CheckpointStore(ckpt_dir)
    runtime = RuntimeIdentity(adapter="hf_hooks", version="0.1.0", engine="cpu")
    durable_engine = Engine(adapter, runtime=runtime, checkpoint_store=store,
                            checkpoint_ttl_seconds=86_400.0)

    # 1-2: generate and persist.
    root, _ms = _run(durable_engine, config=cfg, max_new_tokens=6,
                     conversation_id="phase100e")
    r = root.reality
    cid = r.checkpoint_id
    meta = store.metadata(cid) if cid else None

    # 3-5: restart. A fresh store object over the same files, and a Reality that has lost
    # its handle.
    store2 = CheckpointStore(ckpt_dir)
    engine2 = Engine(adapter, runtime=runtime, checkpoint_store=store2,
                     checkpoint_ttl_seconds=86_400.0)
    parent_reloaded = _roundtrip(r, out)
    handle_survived = getattr(parent_reloaded, "cache_handle", None) is not None

    # 6-7: restore, branch, compare.
    branch, _bms = _run(engine2, config=cfg, max_new_tokens=6, parent=parent_reloaded,
                        relation=RelationType.FORK, conversation_id="phase100e")
    clean, _cms = _run(engine2, config=cfg, max_new_tokens=6, conversation_id="phase100clean")

    br = branch.reality
    restored_events = [e for e in branch.events if e["kind"] == "cache.restored"]
    tokens_match = (list(br.token_history.generated_ids)
                    == list(clean.reality.token_history.generated_ids))

    # 8: the refusals, each of which must be a typed failure rather than a silent empty.
    refusals: dict[str, Any] = {}
    try:
        adapter.load_checkpoint(b"", kind="metadata_only")
        refusals["metadata_only_restore"] = {"refused": False}
    except Exception as exc:  # noqa: BLE001 - a refusal is the evidence
        refusals["metadata_only_restore"] = {"refused": True,
                                            "error": f"{type(exc).__name__}: {exc}"}

    payload = store2.backend.get(cid) if cid else b""
    try:
        adapter.load_checkpoint(payload[: len(payload) // 2] if payload else b"x",
                                kind="kv_cache")
        refusals["truncated_payload"] = {"refused": False}
    except Exception as exc:  # noqa: BLE001
        refusals["truncated_payload"] = {"refused": True,
                                        "error": f"{type(exc).__name__}: {exc}"}

    try:
        adapter.load_checkpoint(payload, kind="kv_cache",
                                expect_position=(meta.token_position + 5) if meta else 1)
        refusals["wrong_position"] = {"refused": False}
    except Exception as exc:  # noqa: BLE001
        refusals["wrong_position"] = {"refused": True,
                                     "error": f"{type(exc).__name__}: {exc}"}

    kinds: dict[str, Any] = {}
    for kind in ("kv_cache", "hidden", "metadata_only"):
        try:
            blob = adapter.save_checkpoint(r.cache_handle, kind=kind)
            kinds[kind] = {"ok": True, "bytes": len(blob),
                           "note": "" if blob else "empty payload by design"}
        except Exception as exc:  # noqa: BLE001
            kinds[kind] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    artefact = {
        "ok": bool(cid) and bool(restored_events)
        and br.cache_mode is CacheMode.REUSED and tokens_match,
        "checkpoint_kinds_advertised": adapter.capabilities().get("checkpoint_kinds"),
        "cache_truth": adapter.cache_truth(),
        "save_results": kinds,
        "persisted": {
            "checkpoint_id": cid,
            "kind": meta.kind.value if meta else None,
            "token_position": meta.token_position if meta else None,
            "size_bytes": meta.size_bytes if meta else None,
            "config_fingerprint_matches": (
                meta.config_fingerprint == r.config_hash) if meta else None,
            "context_digest_is_over_prompt_plus_generated": (
                meta.context_digest == checkpoints.digest_of_cached(r)) if meta else None,
            "kv_shape": ({"layers": meta.kv.layers, "heads": meta.kv.heads,
                          "head_dim": meta.kv.head_dim, "seq_len": meta.kv.seq_len,
                          "dtype": meta.kv.dtype.value} if meta else None),
        },
        "restart": {
            "cache_handle_survives_roundtrip": handle_survived,
            "restored_events": restored_events,
            "cache_mode": br.cache_mode.value,
            "cache_from_token": br.cache_from_token,
            "plan_coverage": branch.plan.coverage.as_dict()
            if branch.plan.coverage else None,
            "tokens_match_clean_recompute": tokens_match,
            "ancestry_correct": br.parent_ids == (r.reality_id,) if hasattr(r, "reality_id")
            else None,
            "fingerprint_matches_clean": br.resolved_fingerprint
            == clean.reality.resolved_fingerprint,
        },
        "refusals": refusals,
        "honesty": (
            "`kv_cache` is durable here and this stage demonstrates it: bytes written by one "
            "engine object are restored by another over the same directory, and the "
            "continuation matches a clean recomputation token for token. The kinds the "
            "adapter refuses are refused by name, not silently."),
    }
    shutil.rmtree(ckpt_dir, ignore_errors=True)
    write(out / "E_checkpoints.json", artefact)
    return artefact


# --------------------------------------------------------------------------- #
# F. Comparison of two real Realities
# --------------------------------------------------------------------------- #
def stage_f(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    cfg_a = config_for(adapter)
    a, a_ms = _run(engine, config=cfg_a, max_new_tokens=10, conversation_id="phase092f")

    spec = steer_spec(adapter, alpha=6.0, layer=6)
    cfg_b = config_for(adapter, (spec,))
    b, b_ms = _run(engine, config=cfg_b, max_new_tokens=10, conversation_id="phase092f")

    ta = list(a.reality.token_history.generated_ids)
    tb = list(b.reality.token_history.generated_ids)

    from core.reality.graph import RealityGraph

    g = RealityGraph()
    for re in (a.reality, b.reality):
        try:
            g.add(re)
        except Exception:  # noqa: BLE001 - graph is an index; the store is authoritative
            pass
    try:
        compare = g.compare(a.reality.reality_id, b.reality.reality_id)
    except Exception as exc:  # noqa: BLE001 - record the failure, do not retry
        compare = {"error": f"{type(exc).__name__}: {exc}"}

    artefact = {
        "ok": "error" not in compare,
        "a": reality_brief(a.reality),
        "b": reality_brief(b.reality),
        "tokens_equal": ta == tb,
        "first_divergence": first_divergence(ta, tb),
        "differing_fields_reported_by_server": compare.get("differing_fields")
        if isinstance(compare, dict) else None,
        "server_compare_payload": compare,
        "provenance_diff": {
            "config_hash_differs": a.reality.config_hash != b.reality.config_hash,
            "resolved_fingerprint_differs": (a.reality.resolved_fingerprint
                                             != b.reality.resolved_fingerprint),
            "masks_a": [m.as_dict() for m in a.reality.resolved_masks],
            "masks_b": [m.as_dict() for m in b.reality.resolved_masks],
        },
        "latency": {"a_ms": a_ms, "b_ms": b_ms},
        "mechanical": {
            "divergence_reported_where_tokens_differ": (
                (first_divergence(ta, tb)["index"] is not None) == (ta != tb)),
            "ui_values_are_server_values": ("every field above is read from a Reality the "
                                            "engine wrote; the frontend renders "
                                            "/api/compare verbatim"),
        },
    }
    write(out / "F_comparison.json", artefact)
    return artefact


# --------------------------------------------------------------------------- #
# G. Coverage accounting (Phase 1.0 Priority 2)
# --------------------------------------------------------------------------- #
def stage_g(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    """Every cache relation the compiler can name, priced and then executed.

    The claim this stage tests is narrow and checkable: what the compiler says it will do is
    what the runtime does. For each relation the plan is compared against the events the
    engine emitted, and the number of tokens actually rebuilt is counted from the adapter,
    not from the plan.
    """
    import tempfile

    from core.checkpoint.store import CheckpointStore
    from core.reality.model import CacheMode

    cfg = config_for(adapter)
    ckpt_dir = Path(tempfile.mkdtemp(prefix="phase100-g-"))
    store = CheckpointStore(ckpt_dir)
    runtime = RuntimeIdentity(adapter="hf_hooks", version="0.1.0", engine="cpu")
    eng = Engine(adapter, runtime=runtime, checkpoint_store=store,
                 checkpoint_ttl_seconds=86_400.0)

    root, _ = _run(eng, config=cfg, max_new_tokens=8, conversation_id="phase100g")
    parent = root.reality
    pid = parent.reality_id

    cases: list[dict[str, Any]] = []

    def attempt(label: str, prompt: str, **kwargs: Any) -> None:
        try:
            res, _ms = _run(eng, config=cfg, prompt=prompt, max_new_tokens=4,
                            conversation_id="phase100g", **kwargs)
            r = res.reality
            cov = res.plan.coverage
            cases.append({
                "label": label,
                "ok": True,
                "plan_kind": res.plan.kind.value,
                "reasons": [x.value for x in res.plan.reasons],
                "executed": res.reality.state.value not in ("rejected",),
                "reality_state": res.reality.state.value,
                "planned_relation": cov.relation.value if cov else None,
                "planned_tokens_to_rebuild": cov.tokens_to_rebuild if cov else None,
                "planned_resume_from": cov.resume_from if cov else None,
                "planned_reusable_tokens": cov.reusable_tokens if cov else None,
                # The accounting invariant: a plan cannot claim to have saved work it did
                # not save, because the two numbers must partition the request.
                # A rejected plan builds nothing and prices nothing, so the identity
                # "reusable + rebuilt = request" is only meaningful for a plan that runs.
                "accounting_balances": (
                    cov is None or res.plan.kind.value == "reject"
                    or cov.reusable_tokens + cov.tokens_to_rebuild == cov.request_tokens),
                "runtime_cache_mode": r.cache_mode.value,
                "runtime_cache_from_token": r.cache_from_token,
                "cache_events": [e for e in res.events if e["kind"].startswith("cache.")],
                "tokens_generated": len(r.token_history.generated_ids),
                "planned_matches_runtime": _coverage_matches(cov, r),
                **_equivalence(eng, cfg, prompt, r),
            })
        except Exception as exc:  # noqa: BLE001 - the refusal is a result
            cases.append({"label": label, "ok": False,
                          "error": f"{type(exc).__name__}: {exc}"})

    # `TokenHistory` stores ids, not text. Reconstruct the parent prompt from them, so the
    # "identical" case really is identical rather than a re-tokenisation that may differ.
    parent_text = adapter.decode(list(parent.token_history.prompt_ids))
    words = parent_text.rstrip().rsplit(" ", 1)

    # The whole cached context, as text. GPT-2 round-trips decode->encode exactly here, which
    # is checked rather than assumed, so the extension case really is a token-level prefix.
    cached_text = adapter.decode(list(parent.token_history.all_ids))
    roundtrips = list(adapter.encode(cached_text)) == list(parent.token_history.all_ids)

    # 1. identical: the same prompt as the parent, so the cached context covers it entirely.
    attempt("identical", parent_text, parent=parent, relation=RelationType.CONTINUATION)
    # 2. extension: the cached context is a strict prefix of this request, so every cached
    #    position is reusable and only the tail is new work.
    attempt("extension", cached_text + " and then", parent=parent,
            relation=RelationType.CONTINUATION)
    # 3. truncation: this prompt is a strict prefix of the cached context, so the cache is
    #    cropped and nothing is rebuilt - the case where a naive compiler prices a full
    #    recompute it did not need.
    attempt("prefix_crop", words[0] if len(words) > 1 else parent_text,
            parent=parent, relation=RelationType.FORK)
    # 4. diverged by *tokenisation*, not by meaning: appending a word changes how the last
    #    token merges, so the new prompt is not a token-level prefix of the cache and reuse
    #    is refused. Recorded because it is the kind of thing that looks like a bug and is
    #    not: the check is on ids, and ids are the only thing a cache can be keyed by.
    attempt("extension_retokenised", parent_text + " again", parent=parent,
            relation=RelationType.CONTINUATION)
    # 5. incompatible: shares almost nothing, so the request is refused rather than run
    #    against a cache that belongs to a different sequence.
    attempt("incompatible", "Zebra quantum potato", parent=parent,
            relation=RelationType.FORK)
    # 6. no parent at all -> the only case where a full rebuild is genuinely the answer.
    attempt("root", "Hello")

    artefact = {
        "ok": all(c["ok"] for c in cases),
        "cases": cases,
        "cached_text_roundtrips_to_ids": roundtrips,
        "all_plans_match_runtime": all(c.get("planned_matches_runtime") for c in cases
                                       if c["ok"] and c.get("executed")),
        "reuse_is_exact": all(
            c.get("matches_clean_recompute") for c in cases
            if c["ok"] and c.get("runtime_cache_mode") == "reused"),
        "every_reject_built_nothing": all(
            c.get("tokens_generated") == 0 for c in cases
            if c["ok"] and c.get("reality_state") == "rejected"),
        "note": ("`tokens_to_rebuild` in the plan is compared against the engine's own "
                 "cache events. A plan that promised a full recompute where a safe crop was "
                 "possible would show up here as a mismatch, not as slowness."),
    }
    import shutil as _sh
    _sh.rmtree(ckpt_dir, ignore_errors=True)
    write(out / "G_coverage.json", artefact)
    return artefact


def _equivalence(eng: Any, cfg: Any, prompt: str, reused_reality: Any) -> dict[str, Any]:
    """Does a reused prefix produce what a clean recomputation would have produced?

    Reuse is only worth anything if it is *exact*. A cache restored or cropped to the wrong
    position still returns fluent tokens, so the tokens have to be compared against a run
    that never touched a cache. Done here rather than trusted from the plan.
    """
    from core.engine import BranchRequest

    clean = eng.run(BranchRequest(conversation_id="phase100g-clean", prompt=prompt,
                                  config=cfg, max_new_tokens=4))
    a = list(reused_reality.token_history.generated_ids)
    b = list(clean.reality.token_history.generated_ids)
    return {
        "clean_recompute_tokens": b,
        "matches_clean_recompute": a == b,
        "first_divergence": first_divergence(a, b),
    }


def _coverage_matches(cov: Any, r: Any) -> bool | None:
    """Does the plan's relation agree with what the runtime reported?"""
    if cov is None:
        return None
    from core.reality.model import CacheMode

    planned = cov.relation.value
    actual = r.cache_mode
    # A full-recompute plan must correspond to a rebuild at runtime, and a reuse plan must
    # correspond to a reuse. Anything else is the compiler lying about the work it priced.
    # `CacheMode` has exactly three values: REUSED, RECOMPUTED, NONE.
    #
    # A rejection has no runtime cache mode to agree with - the request never ran - so it is
    # excluded by the caller rather than mapped onto a value it does not have.
    if planned in ("prefix", "extension", "identical"):
        return actual is CacheMode.REUSED
    if planned in ("diverged", "incompatible"):
        return actual is not CacheMode.REUSED
    if planned == "none":
        return actual is CacheMode.NONE
    return None


# --------------------------------------------------------------------------- #
# H. Second architecture (structural only)
# --------------------------------------------------------------------------- #
def stage_h(adapter: Any, engine: Engine, out: Path, state: dict) -> dict:
    """Run the adapter contract over a second architecture, structurally.

    The trained Qwen2.5-0.5B checkpoint is in the local cache (943 MB) and does not fit on
    this host: bfloat16 is OOM-killed during weight loading, as float32 was. Recorded once in
    `phase100_qwen_load/ATTEMPT.md` and not retried, per the compute policy.

    So this stage builds `Qwen2ForCausalLM` in process with a small config and random weights
    and asks only structural questions: are the hook locations found, do the residual streams
    have the shapes the adapter claims, does the attention module expose the streams it
    advertises, does GQA work, is the cache/checkpoint contract architecture-independent.

    It answers **no** behavioural question. Random weights produce meaningless text, so no
    token here is interpreted, and nothing in this stage is `real`-marked evidence about how
    a trained Qwen2 behaves.
    """
    import torch  # noqa: F401 - imported for the random-weights construction below
    from transformers import Qwen2Config, Qwen2ForCausalLM

    from adapters.hf_hooks import HFHooksAdapter

    base_caps = adapter.capabilities()
    cfg_model = Qwen2Config(
        vocab_size=base_caps["vocab_size"], hidden_size=64, intermediate_size=128,
        num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=2,
        max_position_embeddings=128, tie_word_embeddings=True,
    )
    model = Qwen2ForCausalLM(cfg_model)
    model.eval()

    # The tokenizer is real - the locally cached GPT-2 one - so tokenisation is not simulated
    # even though the weights are.
    # `_tokenizer` is the adapter's own loaded tokenizer; the tests use the same seam.
    qwen = HFHooksAdapter.from_model(model, adapter._tokenizer,  # noqa: SLF001
                                     model_id="qwen2-tiny-built",
                                     revision="random-weights-in-process")

    caps = qwen.capabilities()
    checks: dict[str, Any] = {}

    block_count = len(qwen.blocks())
    checks["blocks_match_config"] = block_count == cfg_model.num_hidden_layers
    checks["attention_module_found"] = all(
        qwen.module_for(i, Stream.ATTN_OUT) is not None for i in range(block_count))
    checks["kv_heads_reported"] = caps.get("kv_heads") == cfg_model.num_key_value_heads
    checks["kv_heads_less_than_heads"] = (caps.get("kv_heads", 0)
                                         < caps.get("heads", 0))
    checks["positional_encoding_reported"] = caps.get("positional_encoding") not in (None, "")

    # The residual streams must have the model's hidden width on both architectures.
    ids = qwen.encode("the ocean city and the bells")
    cap = qwen.activations(ids, config_for(qwen), layers=(0,))
    # `activations()` returns {(layer, stream): tensor} - the stream is a string key, not an
    # enum, because the dict is also the shape the capture path serialises.
    resid = next((t for (layer, stream), t in cap.items()
                  if layer == 0 and str(getattr(stream, "value", stream)) == "resid_pre"),
                 None)
    checks["resid_pre_shape"] = (
        tuple(resid.shape)[-1] == cfg_model.hidden_size if resid is not None else None)
    checks["resid_pre_rank"] = (len(tuple(resid.shape)) if resid is not None else None)

    # A steering vector of the model's own width must be accepted, and one that is too wide
    # must be refused *before* execution rather than silently broadcast.
    from core.errors import CapabilityUnsupported

    too_wide = steer_spec(qwen, alpha=1.0, layer=0)
    refused = False
    try:
        wide = InterventionSpec(
            label="wide",
            kind=too_wide.kind,
            target=too_wide.target,
            alpha=1.0,
            vector=tuple([0.1] * (cfg_model.hidden_size + 1)),
            provenance={"source": "stage_h_width_probe"})
        qwen.activations(ids, config_for(qwen, (wide,)), layers=(0,))
    except CapabilityUnsupported as exc:
        refused = True
        checks["width_refusal_message"] = str(exc)
    except Exception as exc:  # noqa: BLE001 - recorded
        checks["width_refusal_message"] = f"{type(exc).__name__}: {exc}"
    checks["over_wide_direction_refused"] = refused

    # The cache and checkpoint contract must not be GPT-2 specific.
    from core.schema.intervention import Config as ConfigT

    plain = config_for(qwen, ())
    cache = qwen.prefill(ids, plain)
    payload = qwen.save_checkpoint(cache, kind="kv_cache")
    restored = qwen.load_checkpoint(payload, kind="kv_cache", expect_position=cache.position)
    shape = qwen.kv_shape(cache)
    checks["kv_roundtrip_exact"] = (
        restored.past_key_values.get_seq_length() == cache.position)
    # `kv_shape["heads"]` is the *key/value* head count. For a grouped-query model that is
    # smaller than the attention head count, and the byte geometry depends on it rather than
    # on `num_attention_heads` - getting this wrong would size the cache 2x too large.
    checks["kv_shape_reports_gqa"] = shape.get("heads") == cfg_model.num_key_value_heads
    checks["kv_shape_head_dim"] = shape.get("head_dim") == (
        cfg_model.hidden_size // cfg_model.num_attention_heads)
    checks["kv_bytes_explained_by_geometry"] = _bytes_match_geometry(
        shape, len(payload), precision=caps.get("precision"))

    artefact = {
        "ok": all(v for k, v in checks.items()
                  if isinstance(v, bool) and not k.endswith("message")),
        "evidence_class": "structural",
        "weights": "random, built in process",
        "why_not_trained_weights": (
            "Qwen2.5-0.5B-Instruct (943 MB) does not fit in this host's 1982 MB of RAM; "
            "bfloat16 was OOM-killed during weight loading. See "
            "phase100_qwen_load/ATTEMPT.md. Not retried."),
        "architecture": {
            "class": type(model).__name__,
            "layers": cfg_model.num_hidden_layers,
            "hidden": cfg_model.hidden_size,
            "heads": cfg_model.num_attention_heads,
            "kv_heads": cfg_model.num_key_value_heads,
            "positional_encoding": caps.get("positional_encoding"),
            "advertised_streams": sorted(str(getattr(x, "value", x))
                                         for x in caps.get("supported_streams", ())),
        },
        "checks": checks,
        "does_not_establish": (
            "anything about behaviour on trained weights, output quality, or semantic "
            "effects; the text produced by random weights is meaningless and is not "
            "recorded here"),
    }
    write(out / "H_second_architecture.json", artefact)
    return artefact


def _bytes_match_geometry(shape: dict[str, Any], size: int,
                          precision: str | None = None) -> bool | None:
    """Is the payload size explained by `layers * 2 * heads * seq * head_dim * dtype`?"""
    widths = {"float32": 4, "float16": 2, "bfloat16": 2}
    width = widths.get(str(shape.get("dtype") or precision))
    if width is None:
        return None
    expected = (shape["layers"] * 2 * shape["heads"] * shape["seq_len"]
                * shape["head_dim"] * width)
    # A serialised payload carries a JSON header; anything within 8 KB of the geometry is
    # explained by it, and a factor-of-two error would not be.
    return expected <= size <= expected + 8192
