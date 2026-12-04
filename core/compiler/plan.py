"""The Intervention Compiler (Track C).

Normative source: `docs/BRANCHING_AND_CACHE_CORRECTNESS_SPEC.md` §4–§6.

This is the component the product's honesty rests on. It answers exactly one question:

    Given a cached execution state and a requested configuration, may I reuse memory,
    must I recompute from token j, or must I refuse?

**The rule, stated precisely.** For every (layer, stream) site, and every cached position
`i in [0, T)`, compute the *effective alpha* that was in force when position `i` was produced
(`old_alpha(site, i)`) and the effective alpha the requested configuration would apply
(`new_alpha(site, i)`). If they differ at any `i`, that site is dirty at `i`.

This single formulation covers every case with no special-casing, which is why it is
trustworthy:

* addition      old=0, new=a  -> dirty
* removal       old=a, new=0  -> dirty        (exp2 Contract B; the bug that motivated all
                                               of this)
* strength      old=a, new=b  -> dirty
* stream move   only appears at a different site -> old site dirtied by removal, new site by
                                               addition (exp10b: resid_post(6) == resid_pre(7))
* schedule      resolved per step, so a schedule whose past differs is dirty automatically
* unchanged     old==new      -> not dirty

Determinism: `plan()` is a pure function of its inputs, including the ordering of results.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from core.compiler.context import ContextIdentity, ContextStatus
from core.compiler.context import compare as compare_context
from core.schema.intervention import Config, InterventionSpec, Stream

EPS = 1e-12


# --------------------------------------------------------------------------- #
# Inputs
# --------------------------------------------------------------------------- #
class PlanKind(str, Enum):
    REUSE = "reuse"
    RECOMPUTE = "recompute"
    REJECT = "reject"


class Reason(str, Enum):
    FRESH_ROOT = "fresh_root"
    NO_CHANGE = "no_change"
    INTERVENTION_ADDED = "intervention_added"
    INTERVENTION_REMOVED = "intervention_removed"
    STRENGTH_CHANGED = "strength_changed"
    SCHEDULE_CHANGED = "schedule_changed"
    PRECISION_CHANGED = "precision_changed"
    MODEL_CHANGED = "model_changed"
    TOKENIZER_CHANGED = "tokenizer_changed"
    CONTEXT_DIVERGED = "context_diverged"
    CONTEXT_EXTENDED = "context_extended"
    CONTEXT_UNRELATED = "context_unrelated"
    CONTEXT_UNVERIFIED = "context_unverified"
    CONVERSATION_CHANGED = "conversation_changed"
    CHECKPOINT_INCOMPATIBLE = "checkpoint_incompatible"
    CHECKPOINT_EXPIRED = "checkpoint_expired"
    UNSUPPORTED_KIND = "unsupported_kind"
    UNSUPPORTED_STREAM = "unsupported_stream"
    UNSUPPORTED_LAYER = "unsupported_layer"
    REUSE_FORBIDDEN_BY_ADAPTER = "reuse_forbidden_by_adapter"


@dataclass(frozen=True)
class ActiveMask:
    """A mask recorded in provenance: a scalar alpha over a token range at one site."""
    layer: int
    stream: Stream
    token_range: tuple[int, int]
    alpha_raw: float
    intervention_id: str = ""


@dataclass(frozen=True)
class ParentState:
    """What the cache actually is. Explicit; nothing is inferred."""
    cached_tokens: int
    prompt_len: int
    active_masks: tuple[ActiveMask, ...] = ()
    active_specs: tuple[InterventionSpec, ...] = ()   # enables per-step schedule comparison
    ancestors: tuple[ParentState, ...] = ()         # lineage, for inherited interventions
    model_id: str = ""
    model_revision: str = ""
    tokenizer_hash: str = ""
    precision: str = ""
    prompt_ids_digest: str = ""
    position_ids_digest: str = ""
    attention_mask_digest: str = ""
    checkpoint_id: str | None = None
    checkpoint_expired: bool = False
    checkpoint_model_compat: tuple[str, ...] | None = None
    checkpoint_runtime_compat: tuple[str, ...] | None = None
    runtime_compat: tuple[str, ...] = ()
    steps_completed: int = 0
    # R-04: the prompt identity the cache was built from. Mandatory for any reuse decision.
    context: ContextIdentity | None = None
    #: Verified coverage of the cache, when something could measure it. `None` means the
    #: only number available is `cached_tokens`, which is the parent's own record.
    cache_coverage: CacheCoverageOf | None = None

    @property
    def coverage_tokens(self) -> int:
        """Positions the cache holds, preferring the verified number when there is one.

        A verified coverage that disagrees with `cached_tokens` is not averaged or
        preferred leniently: the verified number wins, because it is the one that came from
        the object that holds the state.
        """
        if self.cache_coverage is not None:
            return self.cache_coverage.covered_tokens
        return self.cached_tokens

    def inherited_specs(self) -> tuple[InterventionSpec, ...]:
        """Specs in force over [0, T), including inherited ones.

        A fork of a fork must reason about the grandparent's interventions, otherwise
        editing an inherited intervention looks like a pure addition and the removal half
        of the rule never fires.
        """
        out: list[InterventionSpec] = []
        seen: set[str] = set()
        for spec in self.active_specs + tuple(
            s for anc in self.ancestors for s in anc.inherited_specs()
        ):
            if spec.spec_hash in seen:
                continue
            seen.add(spec.spec_hash)
            out.append(spec)
        return tuple(out)

    def inherited_masks(self) -> tuple[ActiveMask, ...]:
        out: list[ActiveMask] = []
        seen: set[tuple[int, Stream, tuple[int, int], float]] = set()
        for m in self.active_masks + tuple(m for a in self.ancestors for m in a.inherited_masks()):
            key = (m.layer, m.stream, m.token_range, round(m.alpha_raw, 12))
            if key in seen:
                continue
            seen.add(key)
            out.append(m)
        return tuple(out)


class CacheRelation(str, Enum):
    """How the request's prompt sits against what the cache actually holds.

    These are the four cases the compiler has to tell apart, and they were previously
    invisible: every one of them was priced from a single number (`cached_tokens`), so a
    request that was a *prefix* of the cache and a request that *diverged* from it looked
    the same to the estimator.
    """

    NONE = "none"            # no cache at all: fresh root
    PREFIX = "prefix"        # request is shorter than the cache: crop the tail and reuse
    EXACT = "exact"          # request covers exactly what the cache holds
    EXTENSION = "extension"  # request asks for more than the cache holds
    DIVERGED = "diverged"    # agreed up to k, then different tokens
    INCOMPATIBLE = "incompatible"  # not this branch at all (tokenizer/topic/conversation)


class CoverageSource(str, Enum):
    """Where the coverage number came from. A claim is only as good as its source."""

    NONE = "none"
    RECORDED = "recorded"        # the parent's own token history says so
    LIVE_HANDLE = "live_handle"  # a live cache object reports its own length
    CHECKPOINT = "checkpoint"    # a durable record says so


@dataclass(frozen=True)
class CacheCoverageOf:
    """Verified coverage: how many positions the cache really holds, and on what evidence.

    `ParentState.cached_tokens` is a *number the parent recorded*. This says whether that
    number was confirmed by something that can be measured - a live handle's own
    `get_seq_length()`, or a checkpoint whose metadata passed an identity check. A compiler
    that assumes the recorded number is true is one store round-trip away from pricing work
    against a cache that no longer exists.
    """

    covered_tokens: int
    source: CoverageSource = CoverageSource.RECORDED

    @property
    def verified(self) -> bool:
        return self.source in (CoverageSource.LIVE_HANDLE, CoverageSource.CHECKPOINT)


@dataclass(frozen=True)
class Coverage:
    """What this plan will really do to the cache, in positions.

    Every field is a number the engine can be held to. The point of the structure is that
    `reusable_tokens + tokens_to_rebuild` accounts for the whole request, so a plan cannot
    quietly claim to have saved work it did not save.
    """

    covered_tokens: int
    request_tokens: int
    relation: CacheRelation
    resume_from: int
    tokens_to_rebuild: int
    reusable_tokens: int
    crop_from_token: int | None = None
    source: CoverageSource = CoverageSource.NONE

    @property
    def crops(self) -> bool:
        return self.crop_from_token is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "covered_tokens": self.covered_tokens,
            "request_tokens": self.request_tokens,
            "relation": self.relation.value,
            "resume_from": self.resume_from,
            "tokens_to_rebuild": self.tokens_to_rebuild,
            "reusable_tokens": self.reusable_tokens,
            "crop_from_token": self.crop_from_token,
            "source": self.source.value,
        }


@dataclass(frozen=True)
class Capabilities:
    """Per (model, runtime) capability declaration. Measured, never assumed."""
    model_id: str = ""
    model_revision: str = ""
    precision: str = ""
    runtime_compat: tuple[str, ...] = ()
    supported_kinds: frozenset[str] = frozenset()
    supported_streams: frozenset[Stream] = frozenset()
    supported_layers: frozenset[int] = frozenset()
    alpha_envelope: tuple[float, float] | None = None
    kv_reuse_after_edit: frozenset[str] = frozenset({"future_only"})
    per_sequence_interventions: bool = True
    batch_isolated: bool = True
    #: Whether the runtime can continue from a prefix when the *configuration* changed.
    #: Both shipping adapters cannot (Contract B): `prefill(reuse=...)` raises when the
    #: config hash differs, so a recompute really does start at zero. Without this fact the
    #: compiler priced a recompute as `T - dirty_site` tokens while the runtime ran a full
    #: prefill - the discrepancy Phase 0.9.2 recorded as an open limitation.
    accepts_prefix_on_config_change: bool = False

    @classmethod
    def unrestricted(cls) -> Capabilities:
        """Test helper only. Never used on a production path."""
        return cls(
            supported_kinds=frozenset(k.value for k in _all_kinds()),
            supported_streams=frozenset(Stream),
            supported_layers=frozenset(range(0, 128)) | {-1},
        )

    def supports(self, spec: InterventionSpec) -> tuple[bool, Reason | None]:
        if self.supported_kinds and spec.kind.value not in self.supported_kinds:
            return False, Reason.UNSUPPORTED_KIND
        if self.supported_streams and spec.target.stream not in self.supported_streams:
            return False, Reason.UNSUPPORTED_STREAM
        if self.supported_layers:
            for layer in spec.target.layers:
                if layer == -1:
                    continue
                if layer not in self.supported_layers:
                    return False, Reason.UNSUPPORTED_LAYER
        return True, None


def _all_kinds() -> Iterable[Any]:
    from core.schema.intervention import Kind
    return Kind


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Plan:
    kind: PlanKind
    from_token: int | None = None
    reasons: tuple[Reason, ...] = ()
    dirty_sites: tuple[tuple[int, Stream, int], ...] = ()   # (layer, stream, first_dirty_pos)
    disclosures: tuple[str, ...] = ()
    estimated_cost_ms: float | None = None
    #: Positions this plan will really (re)compute. Equal to `coverage.tokens_to_rebuild`.
    tokens_to_recompute: int = 0
    #: What execution will really do with the cache. Always present.
    coverage: Coverage | None = None
    #: Where the dirty analysis found the first change. A *diagnostic*: execution does not
    #: necessarily resume here, because a runtime that refuses a prefix across a config
    #: change rebuilds from zero. Kept so the reason stays visible without pretending it is
    #: the resume point.
    analysis_from_token: int | None = None
    # Where the *prompt* stops matching the cache. Distinct from dirty_sites, which are
    # intervention sites: reporting a prompt change as a layer would be a lie about what
    # was computed, so it travels in its own field.
    context_recompute_from: int | None = None

    @property
    def reuses_cache(self) -> bool:
        return self.kind is PlanKind.REUSE

    def digest(self) -> str:
        payload = {
            "kind": self.kind.value,
            "from_token": self.from_token,
            "reasons": [r.value for r in self.reasons],
            "dirty": [[layer, s.value, p] for layer, s, p in self.dirty_sites],
            "context_recompute_from": self.context_recompute_from,
            "coverage": self.coverage.as_dict() if self.coverage else None,
        }
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "from_token": self.from_token,
            "reasons": [r.value for r in self.reasons],
            "dirty_sites": [[layer, s.value, p] for layer, s, p in self.dirty_sites],
            "disclosures": list(self.disclosures),
            "estimated_cost_ms": self.estimated_cost_ms,
            "tokens_to_recompute": self.tokens_to_recompute,
            "context_recompute_from": self.context_recompute_from,
            "analysis_from_token": self.analysis_from_token,
            "coverage": self.coverage.as_dict() if self.coverage else None,
            "digest": self.digest(),
        }


# --------------------------------------------------------------------------- #
# Disclosures
# --------------------------------------------------------------------------- #
def _disclose(kind: PlanKind, from_token: int | None,
              reasons: tuple[Reason, ...]) -> tuple[str, ...]:
    """The exact sentences the UI must show. The UI may style these; it may not rewrite
    them, which is what stops the interface and the compiler disagreeing about history."""
    if kind is PlanKind.REUSE:
        return ("Continued from where this left off. Earlier text is unchanged.",)
    if kind is PlanKind.REJECT:
        reason = reasons[0].value if reasons else "unknown"
        return (f"This change cannot be applied here ({reason}).",)
    if from_token in (0, None):
        return ("Rebuilt from the start: this change affects text you already had, so the "
                "earlier output is regenerated rather than reused.",)
    return (f"Rebuilt from token {from_token}: this change affects text you already had.",
            f"Tokens 1–{from_token} are unchanged.")


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def plan(
    parent: ParentState | None,
    requested: Config,
    caps: Capabilities,
    *,
    cost_per_token_ms: float | None = None,
    prefill_ms: float | None = None,
    requested_context: ContextIdentity | None = None,
) -> Plan:
    """Decide reuse / recompute / reject. Pure, deterministic, total.

    `requested_context` is the prompt identity of the request. When a parent exists it is
    **mandatory** (R-04): without it the compiler cannot know whether the cache belongs to
    this token sequence, and an unverifiable reuse is refused rather than assumed.
    """
    est = _estimator(cost_per_token_ms, prefill_ms)

    # The request's own length, when it can be known. Charging a fixed 64-token estimate for
    # a 5-token prompt was the other half of the Phase 0.9.2 discrepancy: `tokens_to_rebuild`
    # has to describe *this* request.
    request_tokens = len(requested_context.prompt_ids) if (
        requested_context is not None and requested_context.prompt_ids) else 0

    # 0. Capability gate — an unsupported mechanism must never execute.
    for spec in requested.interventions:
        ok, reason = caps.supports(spec)
        if not ok:
            r = reason or Reason.UNSUPPORTED_KIND
            return Plan(kind=PlanKind.REJECT, reasons=(r,),
                        disclosures=_disclose(PlanKind.REJECT, None, (r,)),
                        coverage=Coverage(covered_tokens=0, request_tokens=request_tokens,
                                          relation=CacheRelation.INCOMPATIBLE,
                                          resume_from=0, tokens_to_rebuild=0,
                                          reusable_tokens=0))

    # 1. Fresh root.
    if parent is None:
        rebuild = request_tokens
        return Plan(kind=PlanKind.RECOMPUTE, from_token=0,
                    reasons=(Reason.FRESH_ROOT,),
                    disclosures=_disclose(PlanKind.RECOMPUTE, 0, (Reason.FRESH_ROOT,)),
                    estimated_cost_ms=est(0, rebuild), tokens_to_recompute=rebuild,
                    coverage=Coverage(covered_tokens=0, request_tokens=request_tokens,
                                      relation=CacheRelation.NONE, resume_from=0,
                                      tokens_to_rebuild=rebuild, reusable_tokens=0))

    T = parent.coverage_tokens
    if T <= 0:
        rebuild = request_tokens
        return Plan(kind=PlanKind.RECOMPUTE, from_token=0,
                    reasons=(Reason.FRESH_ROOT,),
                    disclosures=_disclose(PlanKind.RECOMPUTE, 0, (Reason.FRESH_ROOT,)),
                    estimated_cost_ms=est(0, rebuild), tokens_to_recompute=rebuild,
                    coverage=Coverage(covered_tokens=0, request_tokens=request_tokens,
                                      relation=CacheRelation.NONE, resume_from=0,
                                      tokens_to_rebuild=rebuild, reusable_tokens=0))
    source = (parent.cache_coverage.source if parent.cache_coverage is not None
              else CoverageSource.RECORDED)

    # 2. Identity gates.
    rejected = _check_identity(parent, requested)
    if rejected is not None:
        return rejected

    # 3. Context gate (R-04). Mandatory whenever a parent exists.
    verdict = compare_context(parent.context, requested_context)
    if verdict.refuse:
        reason = {
            ContextStatus.UNRELATED: Reason.CONTEXT_UNRELATED,
            ContextStatus.TOKENIZER_CHANGED: Reason.TOKENIZER_CHANGED,
            ContextStatus.CONVERSATION_CHANGED: Reason.CONVERSATION_CHANGED,
            ContextStatus.UNVERIFIED: Reason.CONTEXT_UNVERIFIED,
        }.get(verdict.status, Reason.CONTEXT_UNVERIFIED)
        return Plan(kind=PlanKind.REJECT, reasons=(reason,),
                    disclosures=(verdict.detail or "This prompt is not a branch of the "
                                                  "parent.",),
                    coverage=Coverage(
                        covered_tokens=T, request_tokens=request_tokens,
                        relation=(CacheRelation.DIVERGED
                                  if verdict.status is ContextStatus.DIVERGES
                                  else CacheRelation.INCOMPATIBLE),
                        resume_from=0, tokens_to_rebuild=0, reusable_tokens=0,
                        source=source))
    # An EXTENSION is not a dirty position. `compare_context` reports `recompute_from =
    # shared_prefix` for it, which is where the cache *ends* and new tokens begin - not a
    # cached position whose value changed. Treating the two as the same made every extension
    # price a full rebuild from zero (`accepts_prefix_on_config_change` is False for both
    # shipping adapters, so a "dirty" position forces resume = 0), which is precisely the
    # "never estimate a full recompute when a safe continuation is possible" rule inverted.
    # Caught by the Phase 1.0 coverage stage: a request that extended a 13-token cache by
    # three tokens was planned as recompute-from-zero with rebuild = 15.
    context_dirty = (None if verdict.status in (ContextStatus.IDENTICAL,
                                                ContextStatus.EXTENSION)
                     else verdict.recompute_from)

    # A request that is a *prefix* of the cache needs no context recompute: every position
    # it asks about is cached state for exactly those tokens. What happens beyond that
    # point is the engine's business - it crops the cache to the request and continues -
    # and the dirty analysis below still runs over the whole cached length, so a data
    # change that reaches into the cached region is still detected and priced.
    if verdict.status is ContextStatus.TRUNCATION:
        context_dirty = None

    # 4. Checkpoint validity.
    incompat = _check_checkpoint(parent, requested)
    if incompat is not None:
        return incompat

    # 5. Dirty analysis, including the context recompute point.
    dirty, reasons = dirty_sites(parent, requested, T)
    if context_dirty is not None:
        reasons = [Reason.CONTEXT_EXTENDED if verdict.status is ContextStatus.EXTENSION
                   else Reason.CONTEXT_DIVERGED, *reasons]

    candidates = list(dirty.values())
    if context_dirty is not None:
        candidates.append(context_dirty)

    if candidates:
        first = min(candidates)
        ordered = tuple(sorted((layer, stream, pos) for (layer, stream), pos in dirty.items()))
        ordered_reasons = tuple(dict.fromkeys(reasons))
        # Where execution really resumes. A prefix whose configuration changed cannot be
        # continued by either shipping adapter, so the rebuild starts at zero and the plan
        # says so; the dirty position stays visible as `analysis_from_token`.
        resume = first if caps.accepts_prefix_on_config_change else 0
        rebuild = max(0, request_tokens - resume) if request_tokens else max(0, T - first)
        relation = _relation_for(verdict.status)
        return Plan(kind=PlanKind.RECOMPUTE, from_token=resume, reasons=ordered_reasons,
                    dirty_sites=ordered,
                    context_recompute_from=context_dirty,
                    disclosures=_disclose(PlanKind.RECOMPUTE, resume, ordered_reasons),
                    estimated_cost_ms=est(resume, rebuild),
                    tokens_to_recompute=rebuild,
                    analysis_from_token=first,
                    coverage=Coverage(
                        covered_tokens=T, request_tokens=request_tokens, relation=relation,
                        resume_from=resume, tokens_to_rebuild=rebuild,
                        reusable_tokens=min(resume, T),
                        source=source))

    # 6. Reuse — only if the adapter permits it at all.
    if "future_only" not in caps.kv_reuse_after_edit:
        rebuild = request_tokens or T
        return Plan(kind=PlanKind.RECOMPUTE, from_token=0,
                    reasons=(Reason.REUSE_FORBIDDEN_BY_ADAPTER,),
                    disclosures=_disclose(PlanKind.RECOMPUTE, 0,
                                          (Reason.REUSE_FORBIDDEN_BY_ADAPTER,)),
                    estimated_cost_ms=est(0, rebuild), tokens_to_recompute=rebuild,
                    coverage=Coverage(covered_tokens=T, request_tokens=request_tokens,
                                      relation=_relation_for(verdict.status),
                                      resume_from=0, tokens_to_rebuild=rebuild,
                                      reusable_tokens=0, source=source))

    # Reuse. Execution resumes at the smaller of the two lengths: a request shorter than
    # the cache is served by cropping the tail, which is exact for a causal model. Nothing
    # is recomputed, and the plan now says so in positions rather than implying it.
    # Resume where the request and the cache stop agreeing, not merely at `min(T, R)`.
    #
    # Those differ for an extension whose surplus is not cached: a cache of 20 tokens and a
    # 5-token request that shares only its first 3 ids. `min(T, R)` would claim all five
    # request positions are cached, but positions 3..4 of the cache hold *generated* tokens,
    # so the honest resume point is `shared_prefix`. The first version of this fix used
    # `min(T, R)` and a property test caught it at T=5, n=6 with a 3-token shared prefix.
    shared = verdict.shared_prefix
    if shared is None:  # digests agreed but no ids were supplied
        shared = min(T, request_tokens) if request_tokens else T
    resume = min(T, request_tokens, shared) if request_tokens else min(T, shared)
    # Tokens past the point where the cache stops agreeing were never computed, so they are
    # not reused: an extension reuses `resume` and prefills the tail rather than calling it
    # free.
    rebuild = max(0, request_tokens - resume) if request_tokens else 0
    reason = (Reason.CONTEXT_EXTENDED if verdict.status is ContextStatus.EXTENSION
              else Reason.NO_CHANGE)
    relation = _relation_for(verdict.status)
    return Plan(kind=PlanKind.REUSE, from_token=resume, reasons=(reason,),
                disclosures=_disclose(PlanKind.REUSE, resume, (reason,)),
                estimated_cost_ms=est(resume, rebuild), tokens_to_recompute=rebuild,
                coverage=Coverage(
                    covered_tokens=T, request_tokens=request_tokens,
                    relation=relation, resume_from=resume,
                    tokens_to_rebuild=rebuild, reusable_tokens=resume,
                    crop_from_token=(T if request_tokens and request_tokens < T else None),
                    source=source))


def _relation_for(status: ContextStatus) -> CacheRelation:
    """Map the context verdict onto the coverage vocabulary used by plans and the UI."""
    return {
        ContextStatus.IDENTICAL: CacheRelation.EXACT,
        ContextStatus.TRUNCATION: CacheRelation.PREFIX,
        ContextStatus.EXTENSION: CacheRelation.EXTENSION,
        ContextStatus.DIVERGES: CacheRelation.DIVERGED,
    }.get(status, CacheRelation.INCOMPATIBLE)


# --------------------------------------------------------------------------- #
# The dirty analysis (the core rule)
# --------------------------------------------------------------------------- #
def _contribution(
    specs: Iterable[InterventionSpec],
    masks: Iterable[ActiveMask],
    site: tuple[int, Stream],
    position: int,
    prompt_len: int,
) -> tuple[tuple[str, float], ...]:
    """The interventions in force at `site` for cached `position`, as a comparable key.

    Why a tuple and not a scalar alpha: `logit_bias` has no meaningful alpha, so a scalar
    comparison would silently miss adding or removing a token ban (found by test). Identity
    plus effective strength is the correct notion of "the same behaviour at this position".

    Mask-only contributions (ancestors whose specs were not recorded) are included by their
    intervention_id so lineage still counts.
    """
    layer, stream = site
    parts: dict[str, float] = {}

    for spec in specs:
        if layer not in spec.target.layers or spec.target.stream is not stream:
            continue
        start, end = spec.target.positions.resolve(prompt_len, max(prompt_len, position + 1))
        if not (start <= position < end):
            continue
        step = max(0, position - prompt_len)
        parts[spec.identity_hash] = round(spec.alpha_for_step(step), 9)

    spec_hashes = set(parts)
    for m in masks:
        if m.layer != layer or m.stream is not stream:
            continue
        if not (m.token_range[0] <= position < m.token_range[1]):
            continue
        if m.intervention_id and m.intervention_id in spec_hashes:
            continue
        key = m.intervention_id or f"mask:{m.layer}:{m.stream.value}:{m.token_range}"
        parts.setdefault(key, round(m.alpha_raw, 9))

    return tuple(sorted(parts.items()))


def dirty_sites(
    parent: ParentState, requested: Config, T: int
) -> tuple[dict[tuple[int, Stream], int], list[Reason]]:
    """Position-wise comparison of the interventions in force, old vs requested.

    This is the whole correctness rule (module docstring). It is written once, position by
    position, so that addition, removal, strength changes, stream moves, layer moves and
    schedule changes are all the same comparison rather than six special cases.
    """
    dirty: dict[tuple[int, Stream], int] = {}
    reasons: list[Reason] = []

    if parent.precision and requested.precision and requested.precision != parent.precision:
        return {(0, Stream.RESID_PRE): 0}, [Reason.PRECISION_CHANGED]

    old_specs = parent.inherited_specs()
    old_masks = parent.inherited_masks()

    sites: set[tuple[int, Stream]] = {(m.layer, m.stream) for m in old_masks}
    for spec in old_specs:
        for layer in spec.target.layers:
            sites.add((layer, spec.target.stream))
    for spec in requested.interventions:
        for layer in spec.target.layers:
            sites.add((layer, spec.target.stream))

    for site in sorted(sites, key=lambda s: (s[0], s[1].value)):
        for position in range(T):
            old_key = _contribution(old_specs, old_masks, site, position, parent.prompt_len)
            new_key = _contribution(requested.interventions, (), site, position,
                                    parent.prompt_len)
            if old_key != new_key:
                dirty[site] = position
                reason = _classify(old_key, new_key, old_specs, parent.steps_completed)
                if reason not in reasons:
                    reasons.append(reason)
                break

    return dirty, reasons


def _classify(
    old_key: tuple[tuple[str, float], ...],
    new_key: tuple[tuple[str, float], ...],
    old_specs: tuple[InterventionSpec, ...],
    steps_completed: int,
) -> Reason:
    old_ids = {k for k, _ in old_key}
    new_ids = {k for k, _ in new_key}
    if old_ids == new_ids:
        # Same interventions in force; only their strength differs. If the difference is
        # caused by a schedule boundary, say so, because the user-visible reason differs.
        for spec in old_specs:
            if spec.schedule is not None and spec.identity_hash in new_ids:
                return Reason.SCHEDULE_CHANGED
        return Reason.STRENGTH_CHANGED
    if new_ids - old_ids and not (old_ids - new_ids):
        return Reason.INTERVENTION_ADDED
    if old_ids - new_ids and not (new_ids - old_ids):
        return Reason.INTERVENTION_REMOVED
    return Reason.INTERVENTION_ADDED


# --------------------------------------------------------------------------- #
# Gates
# --------------------------------------------------------------------------- #
def _check_identity(parent: ParentState, requested: Config) -> Plan | None:
    def reject(reason: Reason) -> Plan:
        return Plan(kind=PlanKind.REJECT, reasons=(reason,),
                    disclosures=_disclose(PlanKind.REJECT, None, (reason,)))

    if parent.model_id and requested.model_id and requested.model_id != parent.model_id:
        return reject(Reason.MODEL_CHANGED)
    if (parent.model_revision and requested.model_revision
            and requested.model_revision != parent.model_revision):
        return reject(Reason.MODEL_CHANGED)
    if (parent.tokenizer_hash and requested.tokenizer_hash
            and requested.tokenizer_hash != parent.tokenizer_hash):
        return reject(Reason.TOKENIZER_CHANGED)
    return None


def _check_checkpoint(parent: ParentState, requested: Config) -> Plan | None:
    if parent.checkpoint_expired:
        return Plan(kind=PlanKind.RECOMPUTE, from_token=0,
                    reasons=(Reason.CHECKPOINT_EXPIRED,),
                    disclosures=_disclose(PlanKind.RECOMPUTE, 0, (Reason.CHECKPOINT_EXPIRED,)),
                    tokens_to_recompute=parent.cached_tokens)
    if (parent.checkpoint_model_compat is not None
            and parent.checkpoint_model_compat != _model_compat(requested)):
        return Plan(kind=PlanKind.REJECT, reasons=(Reason.CHECKPOINT_INCOMPATIBLE,),
                    disclosures=_disclose(PlanKind.REJECT, None,
                                          (Reason.CHECKPOINT_INCOMPATIBLE,)))
    if (parent.checkpoint_runtime_compat is not None and parent.runtime_compat
            and parent.checkpoint_runtime_compat != parent.runtime_compat):
        return Plan(kind=PlanKind.RECOMPUTE, from_token=0,
                    reasons=(Reason.CHECKPOINT_INCOMPATIBLE,),
                    disclosures=_disclose(PlanKind.RECOMPUTE, 0,
                                          (Reason.CHECKPOINT_INCOMPATIBLE,)),
                    tokens_to_recompute=parent.cached_tokens)
    return None


def _model_compat(cfg: Config) -> tuple[str, ...]:
    return (cfg.model_id, cfg.model_revision, cfg.tokenizer_hash, cfg.precision)


def _estimator(cost_per_token_ms: float | None, prefill_ms: float | None):  # type: ignore[no-untyped-def]
    def est(from_token: int, n_tokens: int) -> float | None:
        if cost_per_token_ms is None:
            return None
        prefill = (prefill_ms or 0.0) if from_token == 0 else 0.0
        return round(prefill + cost_per_token_ms * n_tokens, 3)
    return est
