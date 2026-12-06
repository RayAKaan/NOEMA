"""Route logic, with no web framework in it.

Source of truth: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §14.

Design decisions worth knowing:

1. **Routes are adapters; these functions are the behaviour.** Each function below returns the
   documented payload or raises a typed `NoemaError`; `api.errors` turns that into a status.
   The consequence that matters is testability: every one of these is exercised by
   `tests/api/test_services.py` on a machine with no FastAPI, so the *logic* of the API is
   verified even when the transport is not.
2. **Degraded mode is refused at the service boundary, not in the route.** One decorator's
   worth of code in the wrong place is how a read-only deployment ends up accepting a write
   on the route nobody remembered.
3. **No route composes a payload twice.** The conversation list, the detail, the export and
   the retry response are each built exactly here, so two endpoints cannot drift.
4. **Hidden conversations stay addressable.** Hiding is a soft delete (D-1): `get` and `export`
   resolve a hidden id, only the unsorted listing filters it out.
"""
from __future__ import annotations

from typing import Any

from api.errors import ConversationNotFound, StoreNotReady
from core.errors import NoemaError
from store.attempts import AttemptRecord
from store.conversations import ConversationStore
from store.reality_store import RealityStore

MAX_LIST_LIMIT = 200


def require_writable(*, degraded: bool, read_only: bool) -> None:
    """Raise `STORE_NOT_READY` when this process must not write.

    Called by every mutating route. It takes plain booleans rather than a decision object so
    that a future caller cannot accidentally pass a truthy object with the wrong meaning.
    """
    if degraded or read_only:
        raise StoreNotReady(
            "the store is open read-only because the migration has not completed; "
            "reads are available and writes are refused",
            degraded=bool(degraded), read_only=bool(read_only))


def _limit(value: int | None) -> int:
    if value is None:
        return MAX_LIST_LIMIT
    return max(1, min(int(value), MAX_LIST_LIMIT))


def list_conversations(conversations: ConversationStore, *, include_hidden: bool = False,
                       limit: int | None = None, offset: int = 0) -> dict[str, Any]:
    summaries = conversations.list(include_hidden=include_hidden, limit=_limit(limit),
                                   offset=max(0, int(offset)))
    return {
        "conversations": [s.as_dict() for s in summaries],
        "count": len(summaries),
        "include_hidden": bool(include_hidden),
        "limit": _limit(limit),
        "offset": max(0, int(offset)),
    }


def get_conversation(conversations: ConversationStore, conversation_id: str
                     ) -> dict[str, Any]:
    summary = conversations.get(conversation_id)
    if summary is None:
        raise ConversationNotFound(f"unknown conversation {conversation_id}",
                                   conversation_id=conversation_id)
    return summary.as_dict()


def conversation_turns(store: RealityStore, conversation_id: str) -> dict[str, Any]:
    """Every stored turn, in order, with the fields the UI draws. Never invents a turn."""
    try:
        turns = store.conversation(conversation_id)
    except KeyError as exc:  # a row whose file vanished: report, do not 500
        raise NoemaError(f"conversation {conversation_id} has a record that is missing",
                         conversation_id=conversation_id) from exc
    return {
        "conversation_id": conversation_id,
        "count": len(turns),
        "turns": [{
            "reality_id": t.reality_id,
            "turn_index": t.turn_index,
            "label": t.label,
            "state": t.state.value,
            "relation": t.relation_type.value,
            "parent_ids": list(t.parent_ids),
            "text": t.text,
            "stop_reason": t.stop_reason.value if t.stop_reason else None,
            "gen_tokens": t.gen_tokens,
            "prompt_len": t.prompt_len,
            "token_provenance": dict(t.token_provenance),
            "config_hash": t.config_hash,
            "simulated": t.model.family == "fake",
        } for t in turns],
    }


def rename_conversation(conversations: ConversationStore, conversation_id: str,
                        title: str, *, degraded: bool = False,
                        read_only: bool = False) -> dict[str, Any]:
    require_writable(degraded=degraded, read_only=read_only)
    cleaned = " ".join(title.split())
    if not cleaned:
        raise NoemaError("a conversation title cannot be empty", conversation_id=conversation_id)
    if conversations.get(conversation_id) is None:
        raise ConversationNotFound(f"unknown conversation {conversation_id}",
                                   conversation_id=conversation_id)
    conversations.set_title(conversation_id, cleaned[:200])
    return get_conversation(conversations, conversation_id)


def hide_conversation(conversations: ConversationStore, conversation_id: str, *,
                      degraded: bool = False, read_only: bool = False) -> dict[str, Any]:
    require_writable(degraded=degraded, read_only=read_only)
    if conversations.get(conversation_id) is None:
        raise ConversationNotFound(f"unknown conversation {conversation_id}",
                                   conversation_id=conversation_id)
    changed = conversations.hide(conversation_id)
    return {"conversation_id": conversation_id, "hidden": True, "changed": changed}


def unhide_conversation(conversations: ConversationStore, conversation_id: str, *,
                        degraded: bool = False, read_only: bool = False) -> dict[str, Any]:
    require_writable(degraded=degraded, read_only=read_only)
    changed = conversations.unhide(conversation_id)
    return {"conversation_id": conversation_id, "hidden": False, "changed": changed}


def export_conversation(conversations: ConversationStore, conversation_id: str
                        ) -> dict[str, Any]:
    """A hidden conversation still exports: refusing would make hiding a way to lose data."""
    if conversations.get(conversation_id) is None:
        raise ConversationNotFound(f"unknown conversation {conversation_id}",
                                   conversation_id=conversation_id)
    payload = conversations.export(conversation_id)
    payload["schema"] = 1
    return payload


# ------------------------------------------------------------------ attempts
def attempt_payload(record: AttemptRecord | None) -> dict[str, Any] | None:
    return record.as_dict() if record is not None else None


def reality_attempt(attempts: Any, reality_id: str) -> dict[str, Any]:
    """The attempt that produced this Reality, or `null` for records that predate attempts."""
    return {"reality_id": reality_id, "attempt": attempt_payload(attempts.by_reality(reality_id))}


def retry_payload(outcome: Any) -> dict[str, Any]:
    """The retry response: the new attempt, the Reality it produced, and both ids.

    `original_attempt_id` is included so the UI can settle the card it drew for the failure
    without a second round trip.
    """
    reality = outcome.result.reality
    return {
        "attempt": outcome.attempt.as_dict(),
        "original_attempt_id": outcome.original_attempt_id,
        "reality": reality.as_dict(),
        "reality_id": reality.reality_id,
        "plan_digest": outcome.plan_digest,
        "reused_parent_id": outcome.reused_parent_id,
        "tokens": list(reality.token_history.generated_ids),
        "simulated": reality.model.family == "fake",
    }


# --------------------------------------------------------------------------- #
# Phase 1.8 / 1.10 / 1.11 / 1.13 / 1.14 — pure route behaviour
# --------------------------------------------------------------------------- #
def compare_payload(store: RealityStore, a: str, b: str) -> dict[str, Any]:
    """Compare two stored Realities on their content, not just their metadata."""
    from core.compare import compare

    try:
        left, right = store.get(a), store.get(b)
    except KeyError as exc:
        raise ConversationNotFound(f"unknown reality {exc}") from None
    report = compare(left, right)
    return report.as_dict()


def graph_payload(store: RealityStore, conversation_id: str, *, query: str = "",
                  relations: tuple[str, ...] = (), states: tuple[str, ...] = (),
                  collapsed: tuple[str, ...] = ()) -> dict[str, Any]:
    """The node set every graphical idiom renders, filtered and collapsed server-side."""
    from core.reality.graphview import Collapse, GraphFilter, build_view
    from core.reality.model import RealityState, RelationType

    realities = list(store.conversation(conversation_id))

    def _relations() -> frozenset[Any]:
        out = set()
        for value in relations:
            try:
                out.add(RelationType(value))
            except ValueError:
                raise StoreNotReady(f"unknown relation {value!r}") from None
        return frozenset(out)

    def _states() -> frozenset[Any]:
        out = set()
        for value in states:
            try:
                out.add(RealityState(value))
            except ValueError:
                raise StoreNotReady(f"unknown state {value!r}") from None
        return frozenset(out)

    criteria = GraphFilter(query=query, relations=_relations(), states=_states())
    view = build_view(realities, criteria=criteria,
                      collapse=Collapse(collapsed=frozenset(collapsed)))
    payload = view.as_dict()
    payload["conversation_id"] = conversation_id
    # The legacy keys stay: an older client keeps working, and a newer one reads `nodes`.
    payload["edges"] = [{"from": e["from"], "to": e["to"], "kind": e["relation"]}
                        for e in view.edges]
    return payload


def steering_payload() -> dict[str, Any]:
    """What this build may claim about its steering directions (ADR-020)."""
    from core.steering.claims import DirectionRegistry, placeholder_direction

    registry = DirectionRegistry()
    registry.register(placeholder_direction(hidden_width=0, layer=0, stream="resid_post",
                                           vector_digest="none:no-direction-shipped"))
    return registry.as_payload()


def fanout_plan_payload(parent: Any, *, n: int | None, alphas: list[float] | None,
                        temperatures: list[float] | None, seeds: list[int] | None,
                        max_new_tokens: int, budget: int) -> dict[str, Any]:
    from core.fanout import plan_fanout

    plan = plan_fanout(parent, n=n, alphas=alphas, temperatures=temperatures, seeds=seeds,
                       max_new_tokens=max_new_tokens, budget=budget)
    return plan.as_dict()


def fanout_payload(realities: list[Any], failures: list[dict[str, Any]],
                   cycle_id: str) -> dict[str, Any]:
    from core.compare import compare_many

    rows = compare_many(realities) if len(realities) > 1 else []
    return {
        "cycle_id": cycle_id,
        "realities": [r.as_dict() for r in realities],
        "ids": [r.reality_id for r in realities],
        "failures": failures,
        "complete": not failures,
        "comparisons": rows,
    }


def shadow_payload(log: Any) -> dict[str, Any]:
    """Shadow decisions, always labelled as recorded-not-applied."""
    return dict(log.as_payload())
