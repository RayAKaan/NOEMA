"""Runtime transparency: what a stored Reality actually did, and on whose authority.

Phase 1.1 asks the product to show, for every generation, what was *planned* and what the
runtime *actually did*, without ever presenting one as the other. This module assembles that
record from the only places that can answer it:

* the **Reality document** — the engine's own observation of the cache
  (`cache_mode`, `cache_from_token`, `checkpoint_id`) and, since Phase 1.1, the plan it
  executed (`executed_plan`);
* the **event log** — `cache.restored`, `cache.cropped`, `cache.reuse_declined`,
  `checkpoint.persisted`, `checkpoint.persist_failed`;
* the **checkpoint store** — metadata for the checkpoint this run wrote, if any.

Three rules govern everything here, and each one exists because the alternative would be a
plausible lie:

1. **Actual is never derived from planned.** `actual.cache_mode` is read from the Reality the
   engine wrote after execution. If the plan said `reuse` and the engine recomputed, this
   document says `recomputed` and reports the disagreement explicitly.
2. **A missing fact is a stated absence, not a default.** Every optional block carries a
   `state` and, where relevant, a `reason`. There is no path where an absent checkpoint
   renders as an empty-string id.
3. **Verification is a performed act, not an inference.** `verification` is `null` unless
   `verify_reuse()` actually re-ran the model and compared the tokens.

Nothing here re-plans or re-executes anything on a read path.
"""
from __future__ import annotations

import time
from typing import Any

from core.errors import CapabilityUnsupported

# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #

#: What the checkpoint this Reality wrote (or borrowed) actually is. Named states rather than
#: booleans because "a checkpoint exists" is not a yes/no: a metadata-only record and a
#: resumable KV cache are both checkpoints and only one of them can be restored.
CHECKPOINT_STATES = {
    "durable_kv_cache": "a KV cache that this store can restore",
    "metadata_only": "a record with no cache bytes; not restorable",
    "hidden_serialized": "residual states serialized; restore is not implemented",
    "hidden_unverified": "residual states exist but were never restored, so unusable is unknown",
    "absent": "no checkpoint id was recorded for this run",
    "unavailable": "a checkpoint id is recorded but this store does not hold it",
    "expired": "the checkpoint has passed its retention window",
    "corrupt": "the stored bytes failed their own digest check",
    "incompatible": "the checkpoint does not match this model, config or context",
    "rejected": "the runtime refused to produce or restore this checkpoint",
}

_CACHE_OBSERVED = {"reused", "recomputed", "none"}


def _event_for(events: list[dict[str, Any]], reality_id: str) -> list[dict[str, Any]]:
    return [e for e in events if e.get("reality_id") == reality_id]


def _first(events: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    return next((e for e in events if e.get("kind") == kind), None)


# --------------------------------------------------------------------------- #
# Checkpoint block
# --------------------------------------------------------------------------- #
def describe_checkpoint(reality: Any, store: Any,
                        events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The state of the checkpoint named by `reality.checkpoint_id`.

    Reads metadata only — no tensor bytes are touched, so describing a checkpoint cannot
    fail because of its size, and cannot accidentally restore one.
    """
    events = events or []
    cid = getattr(reality, "checkpoint_id", None)
    persisted = _first(events, "checkpoint.persisted")
    failed = _first(events, "checkpoint.persist_failed")

    if not cid:
        if failed is not None:
            return {
                "state": "rejected",
                "state_detail": CHECKPOINT_STATES["rejected"],
                "checkpoint_id": None,
                "reason": failed.get("reason"),
                "explanation": failed.get("detail"),
                "restorable": False,
                "source": "engine_event",
            }
        return {
            "state": "absent",
            "state_detail": CHECKPOINT_STATES["absent"],
            "checkpoint_id": None,
            "reason": ("no_checkpoint_store" if store is None
                       else "no_cache_to_persist"),
            "explanation": (
                "This run wrote no checkpoint, so nothing can be restored from it. A child "
                "branch will recompute rather than resume."
                if store is not None else
                "Durable checkpoints are disabled for this deployment, so no run can write "
                "one. Nothing in this document claims otherwise."),
            "restorable": False,
            "source": "reality_document",
        }

    if store is None:
        return {
            "state": "unavailable",
            "state_detail": CHECKPOINT_STATES["unavailable"],
            "checkpoint_id": cid,
            "reason": "no_checkpoint_store",
            "explanation": "A checkpoint id is recorded but no store is configured to hold it.",
            "restorable": False,
            "source": "reality_document",
        }

    if not store.has(cid):
        return {
            "state": "unavailable",
            "state_detail": CHECKPOINT_STATES["unavailable"],
            "checkpoint_id": cid,
            "reason": "not_in_store",
            "explanation": ("The id is recorded on the Reality but this store does not hold "
                            "it: evicted, or written by a different store directory."),
            "restorable": False,
            "source": "checkpoint_store",
        }

    try:
        meta = store.metadata(cid)
    except Exception as exc:  # noqa: BLE001 - a metadata read that fails is a fact
        return {
            "state": "unavailable",
            "state_detail": CHECKPOINT_STATES["unavailable"],
            "checkpoint_id": cid,
            "reason": f"{type(exc).__name__}: {exc}",
            "restorable": False,
            "source": "checkpoint_store",
        }

    kind = meta.kind.value
    state, detail = _state_for_kind(kind, meta, reality)
    return {
        "state": state,
        "state_detail": CHECKPOINT_STATES[state],
        "checkpoint_id": cid,
        "kind": kind,
        "token_position": meta.token_position,
        "size_bytes": meta.size_bytes,
        "created_at": meta.created_at,
        "expires_at": meta.expires_at,
        "pinned": meta.pinned,
        # Compatibility is *reported*, not re-judged: these two flags are comparisons of the
        # stored metadata against the Reality's own identity fields.
        "model_compatible": _model_matches(meta, reality),
        "config_compatible": meta.config_fingerprint == getattr(reality, "config_hash", None),
        "kv_shape": ({"layers": meta.kv.layers, "heads": meta.kv.heads,
                      "head_dim": meta.kv.head_dim, "seq_len": meta.kv.seq_len,
                      "dtype": meta.kv.dtype.value} if meta.kv else None),
        "restorable": state == "durable_kv_cache",
        "explanation": detail,
        "recorded_by_engine": persisted is not None,
        "source": "checkpoint_store",
    }


def _state_for_kind(kind: str, meta: Any, reality: Any) -> tuple[str, str]:
    """Map a stored checkpoint onto a state a UI can render without interpreting."""
    from core.checkpoint.contract import CheckpointState

    if meta.state is CheckpointState.CORRUPT:
        return "corrupt", CHECKPOINT_STATES["corrupt"]
    if meta.state is CheckpointState.EXPIRED or meta.is_expired(time.time()):
        return "expired", CHECKPOINT_STATES["expired"]
    if not _model_matches(meta, reality):
        return "incompatible", ("the stored checkpoint was produced by a different model "
                                "identity than this Reality records")
    if kind == "metadata_only":
        return "metadata_only", CHECKPOINT_STATES["metadata_only"]
    if kind == "hidden":
        # Deliberate wording: serialized is not the same as restorable, and Phase 1.0 never
        # demonstrated a hidden-state restore. Calling this "unverified" rather than
        # "supported" is the difference between a fact and a hope.
        return "hidden_serialized", CHECKPOINT_STATES["hidden_serialized"]
    if kind == "kv_cache":
        return "durable_kv_cache", CHECKPOINT_STATES["durable_kv_cache"]
    return "unavailable", f"unknown checkpoint kind {kind!r}"


def _model_matches(meta: Any, reality: Any) -> bool:
    model = getattr(reality, "model", None)
    if model is None or meta.model is None:
        return False
    return bool(meta.model.id == model.id
                and meta.model.weight_hash == model.weight_hash
                and meta.model.tokenizer_hash == model.tokenizer_hash
                and meta.model.precision == model.precision)


# --------------------------------------------------------------------------- #
# The whole document
# --------------------------------------------------------------------------- #
def runtime_document(reality: Any, store: Any = None,
                     events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Everything Phase 1.1 wants to show about one executed Reality.

    `events` should be the store's full event log; the ones for this Reality are selected
    here so callers cannot accidentally show another run's cache events.
    """
    rid = reality.reality_id
    mine = _event_for(events or [], rid)

    plan = getattr(reality, "executed_plan", None)
    actual = _actual_block(reality, mine)
    return {
        "reality_id": rid,
        "planned": _planned_block(plan, reality),
        "actual": actual,
        "agreement": _agreement(plan, actual),
        "checkpoint": describe_checkpoint(reality, store, mine),
        "events": [
            {"kind": e.get("kind"), **{k: v for k, v in e.items()
                                       if k not in ("kind", "reality_id")}}
            for e in mine if str(e.get("kind", "")).split(".")[0] in ("cache", "checkpoint",
                                                                      "plan")
        ],
        "verification": _stored_verification(mine),
        # Phase 1.2: how this run's prompt ids were obtained. `recorded: false` means the
        # document predates the phase (or the caller did not say), and it must not be read as
        # either "exact" or "reconstructed".
        "tokens": _token_block(reality),
        "sources": {
            "planned": "Reality.executed_plan (persisted by the engine before execution)"
            if plan is not None else "not recorded",
            "actual": "Reality.cache_mode / cache_from_token (written after execution)",
            "events": "store event log, filtered by reality_id",
            "checkpoint": "CheckpointStore metadata, no bytes read",
            "verification": "an explicit POST /api/reality/{id}/verify-reuse, if any",
            "tokens": "Reality.token_provenance (written by the engine when the run started)",
        },
        "notes": [
            "`planned` is what the compiler priced. `actual` is what the engine observed. "
            "They are recorded separately and never substituted for one another.",
            "A checkpoint listed as `hidden_serialized` can be written but not restored. "
            "Nothing here labels it resumable.",
            "`verification` is null unless the model was actually re-run from a clean cache "
            "and the tokens compared.",
            "`tokens.recorded` false means this document says nothing about how its prompt "
            "ids were obtained; it does not mean they were reconstructed.",
        ],
    }


_EXACT_SOURCES = frozenset({
    "parent_history",             # the parent's stored sequence, nothing appended
    "parent_history+appended_text",  # stored sequence + newly tokenised text
    "request_ids",                # validated client ids
    "recorded_ids",               # verification replica from the record
})


def _token_block(reality: Any) -> dict[str, Any]:
    """Token provenance, with the two absences kept apart.

    * `recorded: false` - the document predates Phase 1.2. Nothing is claimed.
    * `exact: false` - the run re-tokenised text (`source == "text"`). Honest and weaker.

    `exact` is derived from `source` rather than trusted from the stored boolean, so a
    document written by a future/foreign writer cannot assert exactness it did not earn.
    """
    prov = dict(getattr(reality, "token_provenance", None) or {})
    if not prov:
        return {
            "recorded": False,
            "reason": ("this Reality was stored before token provenance was recorded, or the "
                       "caller did not say; nothing is claimed about how its ids came to be"),
            "exact": None,
        }
    source = str(prov.get("source", "unknown"))
    return {
        "recorded": True,
        "source": source,
        "exact": source in _EXACT_SOURCES and bool(prov.get("exact", False)),
        "parent_reality_id": prov.get("parent_reality_id"),
        "parent_token_count": prov.get("parent_token_count"),
        "appended_tokens": prov.get("appended_tokens"),
        "prompt_tokens": prov.get("prompt_tokens", getattr(reality, "prompt_len", None)),
        "tokenizer_hash": prov.get("tokenizer_hash"),
        "model_id": prov.get("model_id"),
        "model_revision": prov.get("model_revision"),
        "sequence_digest": prov.get("sequence_digest"),
        "reconstructed_from_text": source == "text",
    }


def _planned_block(plan: dict[str, Any] | None, reality: Any) -> dict[str, Any]:
    if plan is None:
        return {
            "recorded": False,
            "reason": ("this Reality was stored before plans were persisted, or the run "
                       "never reached planning"),
            "coverage": None,
        }
    cov = plan.get("coverage") or {}
    return {
        "recorded": True,
        "kind": plan.get("kind"),
        "from_token": plan.get("from_token"),
        "reasons": plan.get("reasons") or [],
        "disclosures": plan.get("disclosures") or [],
        "digest": plan.get("digest"),
        "tokens_to_recompute": plan.get("tokens_to_recompute"),
        "estimated_cost_ms": plan.get("estimated_cost_ms"),
        "analysis_from_token": plan.get("analysis_from_token"),
        # Positions, straight from the compiler's own Coverage. `relation` describes how the
        # request sat against the cache; it is not a claim about what happened.
        "coverage": cov or None,
    }


def _actual_block(reality: Any, events: list[dict[str, Any]]) -> dict[str, Any]:
    mode = getattr(reality, "cache_mode", None)
    mode_value = getattr(mode, "value", mode)
    restored = _first(events, "cache.restored")
    cropped = _first(events, "cache.cropped")
    declined = _first(events, "cache.reuse_declined")

    return {
        "observed": mode_value if mode_value in _CACHE_OBSERVED else "unknown",
        "cache_from_token": getattr(reality, "cache_from_token", None),
        "checkpoint_id": getattr(reality, "checkpoint_id", None),
        "restored_from_checkpoint": restored is not None,
        "restore_source": (restored or {}).get("source"),
        "restored_checkpoint": (
            {"checkpoint_id": restored.get("checkpoint_id"),
             "kind": restored.get("checkpoint_kind"),
             "token_position": restored.get("checkpoint_tokens"),
             "size_bytes": restored.get("checkpoint_bytes")} if restored else None),
        "cropped": ({"cache_covered_tokens": cropped.get("cache_covered_tokens"),
                     "cropped_to_tokens": cropped.get("cropped_to_tokens"),
                     "reason": cropped.get("reason")} if cropped else None),
        "reuse_declined": ({"reason": declined.get("reason"),
                            "detail": declined.get("detail")} if declined else None),
        "prompt_tokens": getattr(reality, "prompt_len", None),
        "generated_tokens": getattr(reality, "gen_tokens", None),
        "prompt_tokens_after_resume": (
            getattr(reality, "prompt_len", 0) - (getattr(reality, "cache_from_token", 0) or 0)
            if mode_value == "reused" else None),
        "state": getattr(getattr(reality, "state", None), "value", None),
    }


def _agreement(plan: dict[str, Any] | None, actual: dict[str, Any]) -> dict[str, Any]:
    """Whether the runtime did what the compiler priced.

    Reported rather than reconciled. A disagreement is a finding — the Phase 1.0 work exists
    because the engine once recorded `reused` while prefilling from zero — so this block
    states it plainly and never averages the two.
    """
    if plan is None:
        return {"comparable": False,
                "reason": "no persisted plan for this Reality",
                "agree": None}
    kind = plan.get("kind")
    observed = actual.get("observed")
    expected = ({"reuse": "reused", "recompute": "recomputed", "reject": "none"}.get(kind)
                if isinstance(kind, str) else None)
    # A root run plans `recompute` and records `none`, and that is correct: `none` means no
    # cache was involved at all, while `recomputed` means a cache existed and was rebuilt.
    # Reading `none` here as a disagreement would put a red "the runtime disagreed with the
    # plan" line on the first generation of every conversation — the commonest run in the
    # product — and teach the reader to ignore exactly the signal this block exists for.
    # So `none` counts as agreement for a plan that had nothing to reuse, and only then.
    coverage = plan.get("coverage") or {}
    nothing_to_reuse = not coverage.get("covered_tokens")
    agree = expected == observed or (
        kind == "recompute" and observed == "none" and nothing_to_reuse
    ) or (kind == "reject" and observed in ("none", "unknown"))
    return {
        "comparable": True,
        "planned_kind": kind,
        "planned_implies": expected,
        "observed": observed,
        "agree": agree,
        "explanation": (
            "the runtime did what the compiler priced"
            if agree else
            f"the compiler planned `{kind}` but the runtime recorded `{observed}`; the "
            f"observed value is the authoritative one"),
    }


def _stored_verification(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The most recent verification recorded for this Reality, if any was performed."""
    found = [e for e in events if e.get("kind") == "verification.completed"]
    if not found:
        return None
    return found[-1]


# --------------------------------------------------------------------------- #
# Verification (the only path that can set `verified`)
# --------------------------------------------------------------------------- #
def verify_reuse(engine: Any, reality: Any, *, max_new_tokens: int | None = None,
                 now: float | None = None) -> dict[str, Any]:
    """Re-run the same prompt with no cache and compare tokens to the recorded run.

    This is the only thing in the product that establishes "the reused prefix produced the
    same answer as a clean recomputation". It costs one more generation, which is why it is
    an explicit action rather than something the read path does quietly.

    Refuses (`CapabilityUnsupported`) when this Reality did not reuse a cache: there would be
    nothing to verify, and reporting `verified` for a recomputation would be meaningless.
    """
    from core.engine import BranchRequest
    from core.reality.model import RelationType

    if getattr(reality, "cache_mode", None) is None:
        raise CapabilityUnsupported("this Reality has no cache record to verify")
    mode = getattr(reality.cache_mode, "value", reality.cache_mode)
    if mode != "reused":
        raise CapabilityUnsupported(
            f"nothing was reused in this run (cache mode = {mode}), so there is no reuse to "
            f"verify against a clean recomputation")

    created = []
    try:
        # The recorded run's own prompt ids, run **as ids**.
        #
        # Until Phase 1.2 this decoded them to text and let the engine re-tokenise, which
        # meant the "clean recomputation" could be a recomputation of a *different sequence*
        # whenever the tokenizer does not round-trip - the exact defect the phase removes
        # from continuations, sitting inside the tool that is supposed to detect it. A
        # verifier that changes the input cannot be evidence about the output.
        adapter = engine.adapter
        prompt_ids = list(reality.token_history.prompt_ids)
        created.append(prompt_ids)

        replicas = []
        for _ in range(1):  # one replica: enough to answer "same or not"
            result = engine.run(BranchRequest(
                conversation_id=reality.conversation_id,
                prompt=adapter.decode(prompt_ids),   # the record's text; not used as input
                prompt_ids=prompt_ids,
                token_provenance={
                    "source": "recorded_ids",
                    "exact": True,
                    "prompt_tokens": len(prompt_ids),
                    # Named so a reader of the verification record can tell that this run
                    # was served the ids directly rather than through text.
                    "note": "verification replica: ids taken from the recorded Reality",
                },
                config=_config_from(reality),
                max_new_tokens=(max_new_tokens if max_new_tokens is not None
                                else reality.max_new_tokens),
                parent=None,
                relation=RelationType.ROOT,
                guardrail_threshold=reality.guardrail_max_repeat,
                with_guardrail=reality.guardrail_max_repeat is not None))
            replicas.append(result)

        clean = replicas[0]
        recorded = list(reality.token_history.generated_ids)
        clean_ids = list(clean.tokens)
        shared = 0
        for a, b in zip(recorded, clean_ids, strict=False):
            if a != b:
                break
            shared += 1
        return {
            "kind": "verification.completed",
            "reality_id": reality.reality_id,
            "clean_reality_id": clean.reality.reality_id,
            "verified": recorded == clean_ids,
            "recorded_tokens": recorded,
            "clean_tokens": clean_ids,
            "shared_prefix_tokens": shared,
            "first_divergence": (None if recorded == clean_ids else shared),
            "method": ("re-executed the recorded prompt ids as ids - not as text - from a "
                       "root with no parent, so nothing could be reused, and compared "
                       "generated ids"),
            "cost": {"extra_generations": len(replicas),
                     "prompt_tokens": reality.prompt_len,
                     "generated_tokens": len(clean_ids)},
            # A negative result on the stub is not evidence about the engine. `FakeModel`
            # derives its hidden state from the *prompt length*, so a cache built from a
            # shorter prompt cannot reproduce a clean prefill of a longer one - by
            # construction, not by defect. Saying so here keeps a red badge from being read
            # as a product failure it is not.
            "caveat": _verification_caveat(reality),
            "created_at": now if now is not None else time.time(),
        }
    finally:
        # Keep the references alive until the comparison is built; nothing here mutates the
        # recorded Reality.
        del created


def _verification_caveat(reality: Any) -> str | None:
    if getattr(getattr(reality, "model", None), "family", None) == "fake":
        return ("this run used the deterministic stub adapter, whose synthetic hidden state "
                "is a function of the prompt length; a reused continuation cannot equal a "
                "clean recomputation on the stub, so this comparison says nothing about "
                "reuse correctness. Run it against a real model to get an answer.")
    return None


def _config_from(reality: Any) -> Any:
    """Rebuild the `Config` this Reality ran, from its own document.

    Only the fields the engine needs to reproduce the computation. If a field is missing the
    verification raises rather than guessing: a verification against a different config would
    be a claim about the wrong run.
    """
    from core.schema.intervention import Config

    specs = tuple(getattr(reality, "active_specs", ()) or ())
    return Config(
        model_id=reality.model.id,
        model_revision=reality.model.revision,
        tokenizer_hash=reality.model.tokenizer_hash,
        precision=reality.model.precision,
        interventions=specs,
        temperature=reality.temperature,
        top_p=reality.top_p,
        seed=reality.seed,
    )
