"""Retrying a failed generation without weakening exact-token continuation.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §9.8-§9.10.

Design decisions worth knowing:

1. **A retry is a new attempt for the same request, not a re-run of an old one.** The original
   row is never edited; the retry records `retry_of_attempt_id`, and that column is `UNIQUE`,
   so a request can be retried at most once and two concurrent retries cannot both win.
2. **The ids come from the record, not from the text.** Re-tokenising the prompt would be a
   second derivation of the same sequence — exactly the class of bug Phase 1.2 removed from
   the browser. Both cases go through `core.continuation.resolve`, with
   `client_ids=record.prompt_ids`, so the sequence is *validated* against the parent rather
   than rebuilt, and the context-window bound is applied by the one function that owns it.
   *(This is a correction to §9.8: the resolver does handle the no-parent ids path — case 2 of
   `resolve()` — so the root case needs no re-implemented window check.)*
3. **The plan must still cost what it cost.** The plan is re-priced against today's parent
   state and its digest compared to the `plan_digest` stored with the attempt. A different
   plan is `RETRY_PLAN_CHANGED`, not a silent execution of something the user never priced.
4. **Only a `failed` attempt is retryable, and only after reconciliation.** An attempt that is
   still `running` may or may not have persisted a record; retrying it is the duplicate this
   design exists to prevent. `uncertain` needs a human.
5. **Pricing is reproducible across processes, and that is a property of the route, not of
   this module.** `/api/branch` prices against `store.get(parent)`, i.e. a reconstructed
   Reality with no live cache handle, so the digest it stores is the digest a later retry
   computes. A retry must therefore never price against an in-memory parent that still holds a
   cache handle — the two plans would legitimately differ and the retry would be refused for a
   reason that has nothing to do with the user's request.
6. **A persistence failure after a successful generation is recorded, not hidden.** The
   attempt becomes `failed(REALITY_NOT_PERSISTED)` — the generation really happened, and the
   user is told it was not saved rather than being shown a phantom success.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.continuation import ContinuationRefused
from core.continuation import resolve as resolve_continuation
from core.compiler.plan import plan as compile_plan
from core.engine import BranchRequest, EngineResult
from core.errors import ModelMismatch, NoemaError
from core.reality.model import RelationType
from core.schema.intervention import Config
from store.attempts import AttemptInFlight, AttemptRecord, AttemptStatus, AttemptStore, AttemptUncertain
from store.reality_store import RealityStore


class AttemptNotRetryable(NoemaError):
    """The attempt is not in a state from which a retry is safe or meaningful."""

    code = "ATTEMPT_NOT_RETRYABLE"


class RetrySequenceChanged(NoemaError):
    """The exact ids this retry would run on are not the ids that were originally recorded."""

    code = "RETRY_SEQUENCE_CHANGED"


class RetryParentMissing(NoemaError):
    """The parent this attempt continued from is not in the store any more."""

    code = "RETRY_PARENT_MISSING"


@dataclass
class RetryOutcome:
    """Everything the caller needs to answer, and nothing it has to re-derive."""

    attempt: AttemptRecord
    original_attempt_id: str
    result: EngineResult
    plan_digest: str
    reused_parent_id: str | None


def retry(*, original: AttemptRecord, engine: Any, adapter: Any, store: RealityStore,
          attempts: AttemptStore, now: float | None = None) -> RetryOutcome:
    """Re-run one failed attempt on its recorded token sequence.

    Raises a typed refusal for every reason the retry must not happen; a refusal leaves the
    store exactly as it was and does not create an attempt row.
    """
    # Reconciliation first: a `running` row may already have persisted a record, and retrying
    # before settling it is how a duplicate is born (§9.5 row 9).
    attempts.reconcile(realities_root=store.root, now=now)
    record = attempts.get(original.attempt_id)

    if record.status is AttemptStatus.UNCERTAIN:
        raise AttemptUncertain(
            "the attempt's outcome cannot be established; inspect it before retrying",
            attempt_id=record.attempt_id, reason=record.uncertain_reason)
    if record.status in (AttemptStatus.CREATED, AttemptStatus.RUNNING):
        raise AttemptInFlight("the attempt has not settled yet",
                              attempt_id=record.attempt_id, status=record.status.value)
    if record.status is not AttemptStatus.FAILED:
        raise AttemptNotRetryable(
            f"only a failed attempt may be retried; this one is {record.status.value}",
            attempt_id=record.attempt_id, status=record.status.value)
    if record.retried_by_attempt_id is not None:
        raise AttemptNotRetryable(
            "this attempt has already been retried once",
            attempt_id=record.attempt_id, retried_by=record.retried_by_attempt_id)

    config = Config.model_validate_json(record.config_json)
    parent = _parent_of(record, store)
    _check_identity(record, engine)

    resolved = resolve_continuation(
        parent=parent,
        new_text=record.prompt_text,
        adapter=adapter,
        model_identity=engine.model_identity(),
        tokenizer_hash=engine.model_identity().tokenizer_hash,
        continuation=parent is not None,
        client_ids=list(record.prompt_ids),
        expect_parent_token_count=record.parent_token_count,
        context_window=getattr(adapter, "context_window", None),
        conversation_id=record.conversation_id,
    )
    if list(resolved.prompt_ids) != list(record.prompt_ids):
        raise RetrySequenceChanged(
            "the resolved sequence is not the recorded one; the parent or tokenizer changed",
            attempt_id=record.attempt_id,
            recorded=len(record.prompt_ids), resolved=len(resolved.prompt_ids))

    decision = compile_plan(
        engine.parent_state(parent) if parent is not None else None,
        config, engine.capabilities(),
        requested_context=engine.context_for_ids(resolved.prompt_ids, record.conversation_id))
    digest = decision.digest()
    if digest != record.plan_digest:
        from store.attempts import RetryPlanChanged

        raise RetryPlanChanged(
            "this retry would not run the plan that was priced",
            expected=record.plan_digest, actual=digest)

    attempt = attempts.create(
        conversation_id=record.conversation_id,
        prompt_ids=resolved.prompt_ids,
        prompt_text=record.prompt_text,
        config_json=record.config_json,
        label=record.label,
        max_new_tokens=record.max_new_tokens,
        relation=record.relation,
        guardrail_threshold=record.guardrail_threshold,
        with_guardrail=record.with_guardrail,
        continuation=record.continuation,
        model_id=record.model_id,
        model_revision=record.model_revision,
        tokenizer_hash=record.tokenizer_hash,
        precision=record.precision,
        plan_digest=record.plan_digest,
        parent_reality_id=record.parent_reality_id,
        parent_token_count=record.parent_token_count,
        retry_of_attempt_id=record.attempt_id,
        now=now)
    attempts.mark_running(attempt.attempt_id, now=now)

    try:
        result = engine.run(BranchRequest(
            conversation_id=record.conversation_id,
            prompt=record.prompt_text,
            config=config,
            label=record.label,
            max_new_tokens=record.max_new_tokens,
            parent=parent,
            relation=RelationType(record.relation) if parent is not None else RelationType.ROOT,
            guardrail_threshold=record.guardrail_threshold,
            with_guardrail=record.with_guardrail,
            prompt_ids=resolved.prompt_ids,
            token_provenance=resolved.token_provenance))
    except Exception as exc:
        attempts.mark_failed(attempt.attempt_id, kind="ENGINE_ERROR",
                             detail=f"{type(exc).__name__}: {exc}", now=now)
        raise

    try:
        store.put(result.reality)
    except Exception as exc:
        # The generation happened; the record did not survive. Say so.
        attempts.mark_failed(attempt.attempt_id, kind="REALITY_NOT_PERSISTED",
                             detail=f"{type(exc).__name__}: {exc}",
                             reality_id=result.reality.reality_id, now=now)
        raise

    settled = attempts.mark_succeeded(attempt.attempt_id, result.reality.reality_id, now=now)
    return RetryOutcome(attempt=settled, original_attempt_id=record.attempt_id,
                        result=result, plan_digest=digest,
                        reused_parent_id=record.parent_reality_id)


def _parent_of(record: AttemptRecord, store: RealityStore):  # type: ignore[no-untyped-def]
    if record.parent_reality_id is None:
        return None
    try:
        return store.get(record.parent_reality_id)
    except KeyError as exc:
        raise RetryParentMissing(
            f"the parent record {record.parent_reality_id} is not in the store",
            attempt_id=record.attempt_id, parent=record.parent_reality_id) from exc


def _check_identity(record: AttemptRecord, engine: Any) -> None:
    """The model that runs the retry must be the model that was recorded.

    A retry on a different tokenizer would produce a different sequence for the same ids,
    which is precisely the provenance claim this product makes.
    """
    identity = engine.model_identity()
    fields = (("model_id", "id", record.model_id),
              ("model_revision", "revision", record.model_revision),
              ("tokenizer_hash", "tokenizer_hash", record.tokenizer_hash),
              ("precision", "precision", record.precision))
    for name, attribute, recorded in fields:
        actual = str(getattr(identity, attribute, "") or "")
        expected = str(recorded or "")
        if expected and actual and actual != expected:
            raise ModelMismatch(
                f"this attempt was recorded with {name}={expected!r}, the runtime is {actual!r}",
                field=name, recorded=expected, actual=actual)
