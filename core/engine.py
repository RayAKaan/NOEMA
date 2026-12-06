"""Generation engine: the only place that turns a plan into tokens and a Reality.

This module is the seam between the three components that must never disagree:

    compiler.plan()  ->  adapter           ->  Reality record
    (decision)           (execution)           (evidence)

Everything the UI shows comes from the Reality that comes out of here. If the compiler says
"reuse", the cache is reused and the Reality records `cache.mode = reused`. If it says
"recompute", the cache is discarded from `from_token` and the Reality says so. There is no
path in this file that reuses a cache the compiler did not authorise.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from core.checkpoint import lifecycle as checkpoints
from core.compiler.context import ContextIdentity
from core.compiler.plan import (
    ActiveMask,
    CacheCoverageOf,
    Capabilities,
    Coverage,
    CoverageSource,
    ParentState,
    Plan,
    PlanKind,
    plan,
)
from core.guards.repetition import RepetitionGuard, provenance_entry
from core.reality.model import (
    BatchInfo,
    CacheMode,
    DeviceInfo,
    FaultKind,
    ModelIdentity,
    Reality,
    RealityState,
    RelationType,
    ResolvedMask,
    RuntimeIdentity,
    StepRecord,
    StopReason,
    TokenHistory,
    new_id,
    resolved_fingerprint,
)
from core.schema.intervention import Config


def plan_record(decision: Any) -> dict[str, Any]:
    """The plan, as stored on the Reality it governed.

    Deliberately a flat dict of scalars and lists: this is a record of a completed decision,
    so there is nothing here to recompute and nothing to re-validate. `coverage` comes from
    the compiler's own `as_dict` rather than being re-derived, so a rename there cannot
    silently produce a different shape here.
    """
    return {
        "kind": decision.kind.value,
        "from_token": decision.from_token,
        "reasons": [r.value for r in decision.reasons],
        "disclosures": list(decision.disclosures),
        "digest": decision.digest(),
        "tokens_to_recompute": decision.tokens_to_recompute,
        "estimated_cost_ms": decision.estimated_cost_ms,
        "analysis_from_token": decision.analysis_from_token,
        "coverage": decision.coverage.as_dict() if decision.coverage else None,
    }


class Adapter(Protocol):
    """The surface an adapter must implement. Fake and real adapters are interchangeable."""

    is_simulated: bool

    def prefill(self, prompt_ids: list[int], config: Config, **kw: Any) -> Any: ...
    def generate(self, prompt_ids: list[int], config: Config, **kw: Any) -> Any: ...
    def encode(self, text: str) -> list[int]: ...
    def decode(self, ids: list[int]) -> str: ...

    @property
    def weight_hash(self) -> str: ...
    @property
    def tokenizer_hash(self) -> str: ...
    def capabilities(self) -> dict[str, Any]: ...
    def compatibility_key(self) -> tuple[str, ...]: ...


@dataclass
class BranchRequest:
    """Everything needed to produce one Reality. Built by the API layer from a WS frame.

    `prompt_ids` (Phase 1.2) is the authoritative form: when it is present the engine never
    tokenises `prompt` and never reconstructs anything, it runs the exact sequence it was
    given. The caller that fills it is `core.continuation.resolve`, which derives it from the
    parent Reality's stored token history and validates it. `prompt` then carries the text
    for the record only, and may be empty.

    Both stay on the struct so the old text path remains a first-class (if weaker) option:
    a run made that way records `token_provenance.source == "text"` and `exact: False`.
    """
    conversation_id: str
    prompt: str
    config: Config
    label: str = ""
    max_new_tokens: int = 40
    parent: Reality | None = None
    relation: RelationType = RelationType.ROOT
    guardrail_threshold: float = 0.40
    with_guardrail: bool = True
    prompt_ids: list[int] | None = None
    token_provenance: dict[str, Any] | None = None


@dataclass
class EngineResult:
    reality: Reality
    plan: Plan
    steps: list[StepRecord] = field(default_factory=list)
    tokens: list[int] = field(default_factory=list)
    guardrail_records: list[dict[str, object]] = field(default_factory=list)
    events: list[dict[str, object]] = field(default_factory=list)

    @property
    def simulated(self) -> bool:
        return self.reality.model.family == "fake"


class Engine:
    """Owns adapters, the guardrail policy, and Reality construction."""

    def __init__(self, adapter: Adapter, *, runtime: RuntimeIdentity | None = None,
                 checkpoint_store: Any | None = None,
                 checkpoint_ttl_seconds: float | None = 86_400.0,
                 checkpoint_kind: str | None = None) -> None:
        self.adapter = adapter
        self.runtime = runtime or RuntimeIdentity(
            adapter=type(adapter).__module__, version="0.1.0", engine="cpu")
        # Durable checkpoints are opt-in at the composition root (see `api/app.py`). With no
        # store, `Reality.checkpoint_id` stays null: the field then means exactly what it
        # says - "no persisted record" - instead of being a promise nothing keeps.
        self.checkpoint_store = checkpoint_store
        self.checkpoint_ttl_seconds = checkpoint_ttl_seconds
        self.checkpoint_kind = checkpoint_kind

    # -- identity ------------------------------------------------------------ #
    def model_identity(self) -> ModelIdentity:
        caps = self.adapter.capabilities()
        return ModelIdentity(
            id=caps.get("model_id", "unknown"),
            family="fake" if getattr(self.adapter, "is_simulated", False) else caps.get(
                "family", caps.get("model_id", "unknown")),
            revision=caps.get("revision", "unknown"),
            weight_hash=self.adapter.weight_hash,
            tokenizer_revision=caps.get("tokenizer_revision", "tok-r1"),
            tokenizer_hash=self.adapter.tokenizer_hash,
            precision=caps.get("precision", "float32"),
        )

    def capabilities(self) -> Capabilities:
        raw = self.adapter.capabilities()
        probe = getattr(self.adapter, "cache_truth", None)
        truth = probe() if callable(probe) else None
        from core.schema.intervention import Stream as S  # local to avoid a cycle
        return Capabilities(
            model_id=raw.get("model_id", ""),
            model_revision=raw.get("revision", ""),
            precision=raw.get("precision", ""),
            runtime_compat=self.runtime.compatibility_key(),
            supported_kinds=frozenset(raw.get("supported_kinds", ())),
            supported_streams=frozenset(S(v) for v in raw.get("supported_streams", ())),
            supported_layers=frozenset(raw.get("supported_layers", ())),
            alpha_envelope=tuple(raw["alpha_envelope"]) if raw.get("alpha_envelope") else None,
            kv_reuse_after_edit=frozenset(raw.get("kv_reuse_after_edit", ())),
            per_sequence_interventions=raw.get("per_sequence_interventions", True),
            batch_isolated=raw.get("batch_isolated", True),
            # Read from `cache_truth()`, which is the measured statement, not from
            # `capabilities()`: the two adapters report it there and the default (False)
            # is the conservative answer for an adapter that does not say.
            accepts_prefix_on_config_change=bool(
                (truth or {}).get("accepts_prefix_on_config_change", False)),
        )

    # -- parent state -------------------------------------------------------- #
    def parent_state(self, parent: Reality) -> ParentState:
        masks = tuple(
            ActiveMask(layer=m.layer, stream=m.stream, token_range=m.token_range,
                       alpha_raw=m.alpha_raw, intervention_id=m.intervention_id)
            for m in parent.resolved_masks
        )
        return ParentState(
            cached_tokens=parent.token_history.total_len,
            prompt_len=parent.prompt_len,
            active_masks=masks,
            active_specs=tuple(parent.active_specs),
            model_id=parent.model.id,
            model_revision=parent.model.revision,
            tokenizer_hash=parent.model.tokenizer_hash,
            precision=parent.model.precision,
            prompt_ids_digest=parent.prompt_ids_digest,
            # The cache covers prompt + generated, so *that* is the token sequence a
            # reuse must be a prefix-extension of. Using only `prompt_ids` here made every
            # legitimate continuation look like a divergence: a client sends
            # `parent.prompt + parent.generated` (see `accumulatedPrompt` in ChatView,
            # which matches the cache exactly), and comparing its 36 tokens against the
            # parent's 30-token prompt reported EXTENSION "shared prefix 30 of 30", i.e.
            # a partial recompute, for the one case that should reuse the whole cache.
            context=ContextIdentity(
                prompt_ids=tuple(parent.token_history.prompt_ids)
                + tuple(parent.token_history.generated_ids),
                prompt_ids_digest=parent.prompt_ids_digest,
                tokenizer_hash=parent.model.tokenizer_hash,
                conversation_id=parent.conversation_id,
                # Position and mask digests are recomputed over the sequence the cache
                # actually covers (prompt + generated), not copied from the Reality.
                #
                # `Reality.position_ids_digest` is recorded over the *prompt* length
                # (see the completion path below), while the identity presented here spans
                # every cached position. Copying it made the two digests incomparable at
                # equal token counts, and `compare_context` correctly treats a differing
                # digest at identical tokens as a real divergence - so a child that sent
                # exactly the cached sequence was refused with `context_diverged`.
                #
                # That child is precisely what the UI sends when a user continues a
                # conversation (`ChatView.accumulatedPrompt` = parent prompt + parent text),
                # so every "continue" in the product paid a full prefill. Measured on real
                # GPT-2 at Phase 1.1: 11 cached tokens, an 11-token request, plan =
                # recompute/diverged, tokens_to_rebuild 11, reusable 0.
                position_ids_digest=_digest_positions(parent.token_history.total_len),
                attention_mask_digest=_digest_mask(parent.token_history.total_len),
            ),
            checkpoint_id=parent.checkpoint_id,
            runtime_compat=self.runtime.compatibility_key(),
            steps_completed=parent.gen_tokens,
            cache_coverage=self._coverage_of(parent),
        )

    def _coverage_of(self, parent: Reality) -> CacheCoverageOf:
        """How many positions the parent's cache really holds, and on what evidence.

        The parent's recorded token history is always available; a live handle can be asked
        its own length, and a durable checkpoint is a third-party record whose metadata was
        checked when it was written. The distinction matters for pricing: after a store
        round-trip the recorded number may be all that is left, and the compiler is entitled
        to know that.
        """
        recorded = parent.token_history.total_len
        handle = getattr(parent, "cache_handle", None)
        if handle is not None:
            length = getattr(handle, "position", None)
            if length is None:
                length = getattr(handle, "length", None)
            if isinstance(length, int) and length > 0:
                return CacheCoverageOf(covered_tokens=length,
                                       source=CoverageSource.LIVE_HANDLE)
        if parent.checkpoint_id:
            return CacheCoverageOf(covered_tokens=recorded,
                                   source=CoverageSource.CHECKPOINT)
        return CacheCoverageOf(covered_tokens=recorded, source=CoverageSource.RECORDED)

    # -- context identity (R-04) --------------------------------------------- #
    def context_for(self, prompt: str, conversation_id: str) -> ContextIdentity:
        """The request's own context identity. One implementation, used by every caller.

        Duplicating this in the API is how the first R-04 attempt failed: the dry-run path
        built a context without the mask digest and every legitimate branch was refused.
        """
        return self.context_for_ids(self.adapter.encode(prompt), conversation_id)

    def context_for_ids(self, ids: list[int], conversation_id: str) -> ContextIdentity:
        """The same identity, from ids that are already exact.

        Phase 1.2 needs this because a continuation's ids come from the parent's record, not
        from `encode()`: `context_for()` would re-tokenise text that may not round-trip, and
        the plan would be computed against a sequence the run does not use.
        """
        ids = [int(i) for i in ids]
        return ContextIdentity.of(
            ids,
            tokenizer_hash=self.model_identity().tokenizer_hash,
            conversation_id=conversation_id,
            position_ids_digest=_digest_positions(len(ids)),
            attention_mask_digest=_digest_mask(len(ids)),
        )

    # -- the main entry point ------------------------------------------------ #
    def run(self, request: BranchRequest) -> EngineResult:
        caps = self.capabilities()
        model = self.model_identity()
        # The exact sequence when the caller has one; otherwise the legacy text path. The
        # difference is recorded, not assumed: `token_provenance` says which it was, and the
        # UI is required to say so too when it is the weaker one.
        if request.prompt_ids is not None:
            prompt_ids = [int(i) for i in request.prompt_ids]
            provenance = dict(request.token_provenance or {})
            provenance.setdefault("source", "request_ids")
            provenance.setdefault("exact", True)
            provenance.setdefault("prompt_tokens", len(prompt_ids))
        else:
            prompt_ids = self.adapter.encode(request.prompt)
            provenance = dict(request.token_provenance or {})

        parent: Reality | None = request.parent
        parent_state = self.parent_state(parent) if parent is not None else None

        # R-04: the request's own context identity travels with the plan call. Both sides
        # are derived from token ids, so the comparison is exact.
        requested_context = self.context_for_ids(prompt_ids, request.conversation_id)
        decision = plan(parent_state, request.config, caps,
                        requested_context=requested_context)

        runtime_device = str(self.runtime.cuda or self.runtime.engine or "")
        on_cuda = runtime_device.startswith("cuda")
        reality = Reality(
            reality_id=new_id("r"),
            conversation_id=request.conversation_id,
            turn_index=(parent.turn_index + 1) if parent else 0,
            label=request.label or (request.config.model_id + " continuation"),
            model=model,
            runtime=self.runtime,
            config_hash=request.config.config_hash,
            resolved_fingerprint="",
            token_history=TokenHistory(prompt_ids=tuple(prompt_ids), generated_ids=()),
            sampling_mode=request.config.sampling_mode,
            relation_type=request.relation if parent is not None else RelationType.ROOT,
            parent_ids=(parent.reality_id,) if parent else (),
            fork_at_token=parent_state.cached_tokens if parent_state else None,
            sibling_ids=(),
            guardrail_max_repeat=(request.guardrail_threshold
                                  if request.with_guardrail else None),
            temperature=request.config.temperature,
            top_p=request.config.top_p,
            seed=request.config.seed,
            max_new_tokens=request.max_new_tokens,
            device=DeviceInfo(count=1 if on_cuda else 0,
                              class_name="cuda" if on_cuda else "cpu"),
            batch=BatchInfo(size=1, sequence_index=0, siblings_in_batch=1, sequential=True),
            token_provenance=provenance,
        )
        reality.transition(RealityState.VALIDATED)

        # Record the decision alongside the run. Purely documentary: nothing downstream
        # reads this to decide anything, and it is written before execution so a run that
        # fails mid-way still says what it was asked to do.
        reality.executed_plan = plan_record(decision)

        events: list[dict[str, object]] = [{
            "kind": f"plan.{decision.kind.value}",
            "reality_id": reality.reality_id,
            "parent_ids": list(reality.parent_ids),
            "from_token": decision.from_token,
            "reasons": [r.value for r in decision.reasons],
            "coverage": reality.executed_plan.get("coverage"),
        }]

        if decision.kind is PlanKind.REJECT:
            reality.transition(RealityState.REJECTED)
            reality.resolved_fingerprint = resolved_fingerprint(())
            return EngineResult(reality=reality, plan=decision, events=events)

        reality.transition(RealityState.EXECUTING)
        started = time.perf_counter()

        # ---- build the cache, honouring the plan exactly ------------------- #
        #
        # What is recorded here is an *observation*, not a restatement of the plan.
        #
        # The child's parent is re-read from the store on every request, and a live cache
        # handle is a runtime object that is deliberately not serialised, so a parent that
        # came back from disk carries no cache. The engine used to record
        # `cache.mode = reused` purely because the compiler said "reuse", while in fact
        # calling `adapter.prefill()` from token zero. Traced in Phase 0.9.2:
        #
        #     plan = reuse ("no_change") -> recorded mode = reused, from_token = 25
        #                               -> adapter.prefill() calls = 1
        #
        # A record that claims a cache was shared when it was rebuilt is precisely the
        # class of silent misstatement `docs/BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md`
        # exists to forbid, and on a real adapter it hides a full prefill behind a
        # "reused" label. The record now follows what the runtime did:
        #
        #   prefix handed to the adapter   -> REUSED, from_token = where it resumed
        #   rebuilt from token zero        -> RECOMPUTED, from_token = 0
        #   fresh root                     -> NONE
        #
        # The compiler's intended slice is still recorded, as `plan.from_token` on the
        # `plan.*` event and in the response's `plan` block, so the two are comparable.
        # I-7 (`cache = reused` only when the plan said reuse) still holds: this is a
        # stricter claim than the plan, never a looser one.
        cache = None
        inherited = parent.cache_handle if parent is not None else None
        truth = getattr(self.adapter, "cache_truth", None)
        restartable = callable(truth) and bool(truth()["supports_prefix_restart"])

        # A REUSE decision means the compiler proved the configuration is unchanged, so the
        # only question left is whether the runtime still holds the cache and can continue
        # from it. `accepts_prefix_on_config_change` is about the *recompute* case and does
        # not apply here.
        #
        # Coverage, added after a real GPT-2 run got this wrong. The compiler's context
        # gate compares *prompts*; it does not know how many tokens the parent's cache
        # covers, which is `prompt + generated`. When the request's prompt is shorter than
        # what the cache covers, handing that cache to `generate()` restarts decoding
        # inside text that was already produced, and the branch silently answers a
        # different question:
        #
        #   parent prompt 11 tokens + 8 generated -> cache covers 19
        #   child sends the same 11-token prompt
        #   plan = reuse -> generate() decodes from position 19 while accounting for 11
        #   -> child tokens began [262, 4141, ...] instead of [262, 3139, ...]
        #
        # The right response is a crop, not a full rebuild: the first `covers_request`
        # positions of the cache are still exactly the state for those positions, so a
        # `fork` from an earlier point stays cheap. The client's legitimate continuation
        # (`parent.prompt + parent.generated`, see `accumulatedPrompt` in ChatView) asks
        # for at least everything the cache holds and uses all of it.
        # Coverage now comes from the plan rather than being recomputed here. Two
        # independent computations of "how much do we reuse" is exactly how a plan and an
        # execution record drift apart; `plan.coverage` is the single statement of it, and
        # `test_plan_and_execution_agree_about_coverage` holds the two to each other.
        coverage: Coverage | None = decision.coverage
        cache_covers = coverage.covered_tokens if coverage else 0
        # `request_tokens` is 0 only when the caller supplied no token ids; the engine
        # always has the prompt, so fall back rather than pricing a request of length zero.
        request_covers = (coverage.request_tokens or len(prompt_ids)) if coverage else len(
            prompt_ids)
        covers_request = min(cache_covers, request_covers)
        covering = callable(truth) and bool(truth()["supports_crop"])

        # A live handle is the cheapest source of a cache: it is already in the right dtype
        # and already verified. It only exists within the process that produced the parent.
        live_ok = (inherited is not None and restartable
                   and (covers_request >= cache_covers or covering))
        restored: checkpoints.Restored | None = None
        decline_reason: str | None = None

        if (decision.kind is PlanKind.REUSE and parent is not None and not live_ok
                and self.checkpoint_store is not None and covering):
            # Durable path (Phase 1.0): the parent may have been produced by another
            # process, or by this one before a restart. Prove the bytes still describe this
            # parent, then continue from them.
            try:
                restored = checkpoints.restore(
                    self.checkpoint_store, parent, self.adapter,
                    checkpoint_id=parent.checkpoint_id, config_hash=parent.config_hash,
                    model_identity=model, runtime=self.runtime)
            except checkpoints.CheckpointError as exc:
                # Not a silent fallback: the reason is a named event, and the record below
                # says `recomputed@0`, so the cost is visible in the same document that
                # would otherwise have claimed a free continuation.
                decline_reason = f"checkpoint_{exc.reason}"
                events.append({
                    "kind": "cache.reuse_declined",
                    "reality_id": reality.reality_id,
                    "reason": decline_reason,
                    "detail": exc.detail,
                    "checkpoint_id": parent.checkpoint_id})

        if (decision.kind is PlanKind.REUSE and parent is not None
                and (live_ok or restored is not None)):
            cache = inherited.clone() if live_ok else restored.handle  # type: ignore[union-attr]
            if covers_request < cache_covers:
                # Trailing state beyond the request's prompt belongs to text this branch is
                # not asking about. Dropping it is exact, and the record still says
                # `reused` because the surviving prefix is state that was reused.
                cache = cache.truncate(covers_request)
                events.append({
                    "kind": "cache.cropped",
                    "reality_id": reality.reality_id,
                    "cache_covered_tokens": cache_covers,
                    "cropped_to_tokens": covers_request,
                    "reason": "request prompt is shorter than the parent's cache"})
            if restored is not None:
                events.append({
                    "kind": "cache.restored",
                    "reality_id": reality.reality_id,
                    "checkpoint_id": restored.checkpoint_id,
                    "checkpoint_kind": restored.kind.value,
                    "checkpoint_tokens": restored.token_position,
                    "checkpoint_bytes": restored.size_bytes,
                    "source": "durable_store"})
            reality.cache_mode = CacheMode.REUSED
            reality.cache_from_token = covers_request
            # `checkpoint_id` on this Reality stays empty here on purpose. It names *this*
            # run's own persisted cache - what a child of this branch can restore - not the
            # one it borrowed. Borrowing is recorded on the `cache.restored` event above,
            # which is the field a reader can actually trust for that question.
        elif parent is not None:
            # The plan may have named a later token, but neither adapter can accept a
            # prefix whose configuration changed (both refuse by Contract B), so the
            # rebuild really does start at zero and the record says so.
            reality.cache_mode = CacheMode.RECOMPUTED
            reality.cache_from_token = 0
            cache = None
            if decision.kind is PlanKind.REUSE and decline_reason is None:
                events.append({
                    "kind": "cache.reuse_declined",
                    "reality_id": reality.reality_id,
                    "reason": ("adapter_cannot_crop_and_cache_covers_more_than_prompt"
                               if not covering else "no_live_handle"),
                    "cache_covers_tokens": cache_covers,
                    "request_prompt_tokens": request_covers})
        else:
            reality.cache_mode = CacheMode.NONE
            reality.cache_from_token = None

        token_times: list[float] = []
        decode_total: float | None = None

        guard = RepetitionGuard(threshold=request.guardrail_threshold)
        records: list[dict[str, object]] = []
        tokens: list[int] = []
        steps: list[StepRecord] = []
        stop_reason = StopReason.LENGTH
        tripped_at: int | None = None

        def on_token(index: int, token_id: int) -> None:
            nonlocal stop_reason, tripped_at
            # Once tripped, the remaining generated tokens are discarded, so they must not
            # appear in the audit trail either: the record must describe only stored tokens.
            if tripped_at is not None:
                return
            token_times.append(time.perf_counter())
            tokens.append(token_id)
            if not request.with_guardrail:
                return
            verdict = guard.check(token_id)
            if index % 4 == 0 or verdict.tripped:
                records.append(provenance_entry(verdict, index))
            if verdict.tripped:
                tripped_at = index
                stop_reason = StopReason.GUARDRAIL

        try:
            # Exactly the branch the record describes: a reused cache is cloned and
            # continued; anything else is a prefill from zero.
            if reality.cache_mode is CacheMode.REUSED and cache is not None:
                pass  # already a private clone
            else:
                cache = self.adapter.prefill(prompt_ids, request.config)
            _generated, final_cache, step_results = self.adapter.generate(
                prompt_ids, request.config, max_new_tokens=request.max_new_tokens,
                cache=cache, on_token=on_token)
        except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
            # A failure is still a record with a well-formed provenance block, so I-4 holds
            # for failed trajectories exactly as it does for completed ones.
            reality.resolved_masks = _resolve_masks(
                request.config, len(prompt_ids), len(prompt_ids) + request.max_new_tokens)
            reality.resolved_fingerprint = resolved_fingerprint(reality.resolved_masks)
            reality.active_specs = tuple(request.config.interventions)
            reality.prompt_ids_digest = _digest_ids(prompt_ids)
            reality.position_ids_digest = _digest_positions(len(prompt_ids))
            reality.attention_mask_digest = _digest_mask(len(prompt_ids))
            reality.fail(FaultKind.RUNTIME, f"{type(exc).__name__}: {exc}")
            events.append({"kind": "generation.failed", "reality_id": reality.reality_id,
                           "detail": str(exc)})
            return EngineResult(reality=reality, plan=decision, events=events)

        elapsed = (time.perf_counter() - started) * 1000.0
        # Decode time is span between the first and last generated token; everything
        # before the first token is prefill (+ hook installation). Both are wall-clock on
        # whatever device `adapter.device` names, never a GPU figure unless there is a GPU.
        if len(token_times) >= 2:
            decode_total = (token_times[-1] - token_times[0]) * 1000.0

        for sr in step_results:
            steps.append(StepRecord(step=sr.step, alpha=sr.alpha_applied[0][2]
                                    if sr.alpha_applied else None,
                                    top1=sr.token_id, margin=round(sr.top1_margin, 6)))
            if tripped_at is not None and sr.step >= tripped_at:
                break

        # Truncate at the guardrail so the stored tokens match the stored text exactly.
        if tripped_at is not None:
            tokens = tokens[: tripped_at + 1]
            steps = steps[: tripped_at + 1]

        reality.token_history = TokenHistory(prompt_ids=tuple(prompt_ids),
                                             generated_ids=tuple(tokens))
        reality.text = self.adapter.decode(tokens) if tokens else ""
        reality.resolved_masks = _resolve_masks(request.config, len(prompt_ids),
                                                len(prompt_ids) + len(tokens))
        reality.resolved_fingerprint = resolved_fingerprint(reality.resolved_masks)
        reality.active_specs = tuple(request.config.interventions)
        reality.prompt_ids_digest = _digest_ids(prompt_ids)
        reality.position_ids_digest = _digest_positions(len(prompt_ids))
        reality.attention_mask_digest = _digest_mask(len(prompt_ids))
        reality.steps = tuple(steps)
        reality.guardrail_records = tuple(records)
        # Only a GPU may populate `gpu_ms`. On a CPU runtime that field stays null: a CPU
        # wall-clock in a field called `gpu_ms` is a mislabelled number, and the Inspector
        # renders it with the hint "null for simulated runs - no GPU was involved", which
        # would then be shown for a real run as a GPU time it never had. The honest
        # per-run numbers go in `prefill_ms` / `decode_ms_per_token`; the runtime that
        # produced them is named in `reality.runtime.engine`.
        on_gpu = self.adapter.is_simulated is False and _is_gpu(self.adapter)
        reality.cost = type(reality.cost)(
            prompt_tokens=len(prompt_ids), gen_tokens=len(tokens),
            gpu_ms=elapsed if on_gpu else None,
            prefill_ms=None if self.adapter.is_simulated else round(
                elapsed - decode_total, 4) if decode_total is not None else None,
            decode_ms_per_token=None if self.adapter.is_simulated else
            round(elapsed / max(1, len(tokens)), 4),
        )
        # A guardrail stop trims the *stored* token list above, but not the adapter's cache:
        # the cache is the whole decode, `prompt + max_new_tokens` positions, and the tokens
        # past the trip point are still in it. Attaching that handle unchanged leaves
        # something that covers more positions than the Reality records - and `persist` would
        # write those bytes under `token_position = total_len`, so the checkpoint's own
        # `token_position` and the KV geometry beside it would disagree (measured: 17 vs 29 on
        # a 5-token prompt with a 24-token budget that tripped at token 12).
        #
        # That is not cosmetic. A child inheriting the handle would hold KV state for tokens
        # this branch never stored: the positions are real tensor positions, so the child's
        # prefill would either be appended after them (silently conditioning on tokens no
        # document contains) or cropped to a length the metadata does not describe. Cropping
        # to the recorded length is *exact*, not approximate - a causal model's state at
        # position i depends only on tokens 0..i, so discarding the tail cannot change the
        # surviving prefix (the same argument `truncate` rests on for forks).
        #
        # The recorded ids go with the length so the handle's context digest is restamped over
        # what it now holds. Phase 1.2 found that a cropped handle kept the digest of the
        # *uncropped* sequence, so Contract B read the continuation as "a different prompt
        # prefix" and failed the run instead of continuing it.
        stored_len = len(prompt_ids) + len(tokens)
        covered = getattr(final_cache, "position", None)
        if covered is None:
            covered = getattr(final_cache, "length", None)
        if final_cache is not None and isinstance(covered, int) and covered > stored_len:
            try:
                final_cache = final_cache.truncate(
                    stored_len, token_ids=list(prompt_ids) + list(tokens))
                events.append({
                    "kind": "cache.cropped_to_record",
                    "reality_id": reality.reality_id,
                    "cache_covered_tokens": covered,
                    "cropped_to_tokens": stored_len,
                    "reason": "discarded_tokens_beyond_the_guardrail",
                })
            except Exception as exc:  # noqa: BLE001 - a handle we cannot trim is not reusable
                final_cache = None
                events.append({
                    "kind": "cache.handle_dropped",
                    "reality_id": reality.reality_id,
                    "cache_covered_tokens": covered,
                    "cropped_to_tokens": stored_len,
                    "reason": f"{type(exc).__name__}: {exc}",
                })

        # Attach the live cache for children to reuse. Not serialised: it is a handle, and
        # the durable form is a checkpoint in the artifact store.
        object.__setattr__(reality, "cache_handle", final_cache)

        # Persist it, if this deployment configured a store. `checkpoint_id` is set only
        # when bytes really landed, so the field can be trusted as "a record exists".
        # A persistence failure is recorded as a named event and leaves the id empty: a
        # branch is still valid without a checkpoint, it just cannot be resumed after a
        # restart, and the document says so rather than implying otherwise.
        if self.checkpoint_store is not None and final_cache is not None:
            try:
                persisted_id, persisted_kind = checkpoints.persist(
                    self.checkpoint_store, reality, self.adapter, final_cache,
                    model_identity=model, runtime=self.runtime,
                    ttl_seconds=self.checkpoint_ttl_seconds)
                reality.checkpoint_id = persisted_id
                events.append({
                    "kind": "checkpoint.persisted",
                    "reality_id": reality.reality_id,
                    "checkpoint_id": persisted_id,
                    "checkpoint_kind": persisted_kind,
                    "token_position": reality.token_history.total_len,
                    "context_digest": checkpoints.digest_of_cached(reality)})
            except checkpoints.CheckpointError as exc:
                events.append({
                    "kind": "checkpoint.persist_failed",
                    "reality_id": reality.reality_id,
                    "reason": exc.reason,
                    "detail": exc.detail})

        if tripped_at is not None:
            reality.stop_reason = StopReason.GUARDRAIL
            reality.transition(RealityState.PAUSED)
            events.append({"kind": "guardrail.tripped", "reality_id": reality.reality_id,
                           "step": tripped_at, "records": len(records)})
        else:
            reality.complete(stop_reason)

        events.append({"kind": "generation.completed", "reality_id": reality.reality_id,
                       "stop_reason": reality.stop_reason.value if reality.stop_reason else None,
                       "cache_mode": reality.cache_mode.value,
                       "gen_tokens": len(tokens)})

        # I-2: text must be the decode of the stored ids. Checked on every write.
        assert reality.text == self.adapter.decode(list(reality.token_history.generated_ids))

        return EngineResult(reality=reality, plan=decision, steps=steps, tokens=tokens,
                            guardrail_records=records, events=events)


# --------------------------------------------------------------------------- #
def _resolve_masks(config: Config, prompt_len: int, total_len: int) -> tuple[ResolvedMask, ...]:
    """Freeze the config into concrete token ranges (I-3). Stored in provenance."""
    masks: list[ResolvedMask] = []
    for spec in config.interventions:
        start, end = spec.target.positions.resolve(prompt_len, total_len)
        end = min(end, total_len)
        if end <= start:
            continue
        for layer in spec.target.layers:
            masks.append(ResolvedMask(
                intervention_id=spec.identity_hash,
                layer=layer,
                stream=spec.target.stream,
                token_range=(start, end),
                alpha_raw=spec.alpha,
                applies_at=spec.target.positions.applies_at.value,
            ))
    return tuple(masks)


def _is_gpu(adapter: Any) -> bool:
    """True only when the adapter is really running on an accelerator."""
    return str(getattr(adapter, "device", "cpu")).startswith("cuda")


def _digest_ids(ids: list[int]) -> str:
    import hashlib
    text = ",".join(str(i) for i in ids)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def _digest_positions(length: int) -> str:
    """Positions for a contiguous single-sequence prompt: 0..n-1. Recorded explicitly so a
    runtime that later uses different position ids (rotary offsets, packed batches) is
    detected rather than silently reusing incompatible cache."""
    import hashlib
    text = ",".join(str(i) for i in range(length))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def _digest_mask(length: int) -> str:
    """Attention mask for a single unpadded sequence: all ones."""
    import hashlib
    text = "1" * length
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]
