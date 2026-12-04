"""Machine-checked Reality invariants (I-1 … I-10).

Source: `docs/REALITY_ENGINE_IMPLEMENTATION_SPEC.md` §8.

Each invariant is a function returning None on success or raising `InvariantViolation`.
`check_all()` runs the set that can be evaluated without external services; the store-backed
ones (I-1, I-5) are exercised by the persistence tests and the graph module.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from core.errors import InvariantViolation
from core.reality.model import (
    CacheMode,
    Reality,
    RealityState,
    RelationType,
    StopReason,
    check_invariant_2,
    provenance_report,
    resolved_fingerprint,
)
from core.schema.intervention import Stream


def check_i1_immutable(r: Reality) -> None:
    """I-1: a completed Reality cannot transition again. (Storage layer also triggers.)"""
    if r.state is RealityState.COMPLETED:
        for target in RealityState:
            try:
                r.transition(target)
            except InvariantViolation:  # pragma: no cover - defensive
                raise
            except Exception:  # noqa: BLE001 - InvalidTransition is the expected failure
                continue
            raise InvariantViolation(f"I-1: completed Reality allowed transition to {target.value}")


def check_i2_text_derived(r: Reality, tokenizer: Any) -> None:
    check_invariant_2(r, tokenizer)


def check_i3_config_resolved(r: Reality) -> None:
    """I-3: masks must reference interventions, and layers must be non-negative."""
    for m in r.resolved_masks:
        if not m.intervention_id:
            raise InvariantViolation("I-3: resolved mask without intervention_id")
        if m.stream is not Stream.LOGITS and m.layer < 0:
            raise InvariantViolation(f"I-3: mask has negative layer {m.layer}")
        start, end = m.token_range
        if start < 0 or end < start:
            raise InvariantViolation(f"I-3: invalid token_range {m.token_range}")


def check_i4_fingerprint_matches(r: Reality) -> None:
    """I-4: resolved_fingerprint equals the hash of the masks actually recorded."""
    expected = resolved_fingerprint(r.resolved_masks)
    if expected != r.resolved_fingerprint:
        raise InvariantViolation(
            "I-4: resolved fingerprint does not match recorded masks "
            "(config was edited after resolution)",
            expected=expected, recorded=r.resolved_fingerprint)


def check_i5_acyclic(realities: Iterable[Reality]) -> None:
    """I-5: ancestry graph is acyclic and every parent id resolves."""
    by_id = {r.reality_id: r for r in realities}
    for r in by_id.values():
        for parent in r.parent_ids:
            if parent not in by_id:
                raise InvariantViolation(
                    f"I-5: Reality {r.reality_id} references missing parent {parent}")

    WHITE, GREY, BLACK = 0, 1, 2
    colour: dict[str, int] = {rid: WHITE for rid in by_id}

    def visit(node: str, stack: tuple[str, ...] = ()) -> None:
        if colour[node] == GREY:
            raise InvariantViolation(f"I-5: cycle detected: {' -> '.join((*stack, node))}")
        if colour[node] == BLACK:
            return
        colour[node] = GREY
        for parent in by_id[node].parent_ids:
            visit(parent, (*stack, node))
        colour[node] = BLACK

    for rid in by_id:
        visit(rid)


def check_i6_relation_has_event(r: Reality, events: Iterable[dict[str, Any]]) -> None:
    """I-6: relation type must be supported by an audit event."""
    kinds = {e.get("kind") for e in events if e.get("reality_id") == r.reality_id}
    if r.relation_type is not RelationType.ROOT and not kinds:
        raise InvariantViolation(
            f"I-6: {r.relation_type.value} Reality {r.reality_id} has no audit event")


def check_i7_cache_claim_matches_plan(r: Reality, plan_kind: str) -> None:
    """I-7: cache 'reused' only when the compiler's plan said reuse."""
    if r.cache_mode is CacheMode.REUSED and plan_kind != "reuse":
        raise InvariantViolation(
            f"I-7: Reality claims cache reuse but plan was {plan_kind!r}",
            reality_id=r.reality_id)
    if r.cache_mode is CacheMode.RECOMPUTED and plan_kind == "reuse":
        raise InvariantViolation(
            "I-7: Reality claims recompute but plan was 'reuse'", reality_id=r.reality_id)


def check_i8_relation_shape(r: Reality) -> None:
    """Structural consistency of relations (supports I-8's 'computed, never declared')."""
    if r.relation_type is RelationType.ROOT and r.parent_ids:
        raise InvariantViolation("root Reality must not have parents")
    if r.relation_type is not RelationType.ROOT and not r.parent_ids:
        raise InvariantViolation(f"{r.relation_type.value} Reality must have a parent")
    if r.relation_type in (RelationType.FORK, RelationType.FANOUT):
        if r.fork_at_token is None:
            raise InvariantViolation(f"{r.relation_type.value} requires fork_at_token")
        if not 0 <= r.fork_at_token <= r.token_history.total_len:
            raise InvariantViolation(
                f"fork_at_token {r.fork_at_token} outside [0, {r.token_history.total_len}]")
    if r.relation_type is RelationType.COMBINE and len(r.parent_ids) < 2:
        raise InvariantViolation("combine Reality requires >= 2 parents")


def check_i9_controls_have_cards(r: Reality, known_card_ids: set[str]) -> None:
    """I-9: every claimed control card must exist."""
    unknown = [c for c in r.control_cards if c not in known_card_ids]
    if unknown:
        raise InvariantViolation(f"I-9: Reality references unknown control cards {unknown}")


def check_i10_fault_consistency(r: Reality) -> None:
    """I-10: fault present iff stop_reason in {guardrail, error, cancel}."""
    fault_stops = {StopReason.GUARDRAIL, StopReason.ERROR, StopReason.CANCEL}
    if r.state in (RealityState.COMPLETED, RealityState.FAILED):
        has_fault = r.fault is not None
        expects = r.stop_reason in fault_stops
        if has_fault != expects:
            raise InvariantViolation(
                "I-10: fault presence inconsistent with stop_reason",
                fault=has_fault, stop_reason=r.stop_reason.value if r.stop_reason else None)


def check_provenance_complete(r: Reality) -> None:
    report = provenance_report(r)
    if not report["ok"]:
        raise InvariantViolation(f"provenance incomplete: {report['missing']}")


def check_all(
    r: Reality,
    *,
    tokenizer: Any | None = None,
    known_card_ids: set[str] | None = None,
    plan_kind: str | None = None,
    events: Iterable[dict[str, Any]] | None = None,
) -> list[str]:
    """Run every check that the available context permits. Returns the names that ran."""
    ran: list[str] = []

    def run(name: str, fn, *args) -> None:  # type: ignore[no-untyped-def]
        fn(*args)
        ran.append(name)

    run("I-1", check_i1_immutable, r)
    run("I-3", check_i3_config_resolved, r)
    run("I-4", check_i4_fingerprint_matches, r)
    run("I-8", check_i8_relation_shape, r)
    run("I-10", check_i10_fault_consistency, r)
    if tokenizer is not None:
        run("I-2", check_i2_text_derived, r, tokenizer)
    if known_card_ids is not None:
        run("I-9", check_i9_controls_have_cards, r, known_card_ids)
    if plan_kind is not None:
        run("I-7", check_i7_cache_claim_matches_plan, r, plan_kind)
    if events is not None:
        run("I-6", check_i6_relation_has_event, r, events)
    if r.state is RealityState.COMPLETED:
        run("provenance", check_provenance_complete, r)
    return ran
