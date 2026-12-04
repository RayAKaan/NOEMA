"""Reality graph: ancestry, siblings, and the operations the UI needs (Track B/F).

Sibling display, Compare, Fork, and "future-only continuation" are all graph queries over
immutable Reality records. Keeping them here — and not in the UI — is what makes the
frontend unable to invent history.
"""
from __future__ import annotations

from collections.abc import Iterable

from core.errors import InvalidTransition
from core.reality.model import Reality, RealityState


class RealityGraph:
    """An in-memory index over Realities. The store provides the same interface."""

    def __init__(self) -> None:
        self._by_id: dict[str, Reality] = {}
        self._by_conversation: dict[str, list[str]] = {}
        self._cycle: dict[str, list[str]] = {}
        self._children: dict[str, list[str]] = {}

    # -- write --------------------------------------------------------------- #
    def add(self, r: Reality) -> None:
        if r.reality_id in self._by_id:
            raise InvalidTransition(f"Reality {r.reality_id} already exists (immutable)")
        for parent in r.parent_ids:
            if parent not in self._by_id:
                raise InvalidTransition(
                    f"parent {parent} must exist before its child {r.reality_id}")
        self._by_id[r.reality_id] = r
        self._by_conversation.setdefault(r.conversation_id, []).append(r.reality_id)
        if r.cycle_id:
            self._cycle.setdefault(r.cycle_id, []).append(r.reality_id)
        for parent in r.parent_ids:
            self._children.setdefault(parent, []).append(r.reality_id)

    # -- read ---------------------------------------------------------------- #
    def get(self, reality_id: str) -> Reality:
        return self._by_id[reality_id]

    def __contains__(self, reality_id: object) -> bool:
        return reality_id in self._by_id

    def all(self) -> Iterable[Reality]:
        return tuple(self._by_id.values())

    def conversation(self, conversation_id: str) -> tuple[Reality, ...]:
        return tuple(self._by_id[i] for i in self._by_conversation.get(conversation_id, []))

    def children(self, reality_id: str) -> tuple[Reality, ...]:
        return tuple(self._by_id[i] for i in self._children.get(reality_id, []))

    def siblings(self, reality_id: str) -> tuple[Reality, ...]:
        """Realities sharing a parent — what the Explore view shows side by side."""
        r = self.get(reality_id)
        out: list[Reality] = []
        for parent in r.parent_ids:
            for child_id in self._children.get(parent, []):
                if child_id != reality_id and self._by_id[child_id] not in out:
                    out.append(self._by_id[child_id])
        return tuple(out)

    def cycle(self, cycle_id: str) -> tuple[Reality, ...]:
        return tuple(self._by_id[i] for i in self._cycle.get(cycle_id, []))

    def lineage(self, reality_id: str) -> tuple[Reality, ...]:
        """Root-first path to this Reality."""
        path: list[Reality] = []
        cursor: Reality | None = self.get(reality_id)
        guard = 0
        while cursor is not None:
            path.append(cursor)
            guard += 1
            if guard > 10_000:
                raise InvalidTransition("lineage walk exceeded 10000 steps (cycle?)")
            cursor = self.get(cursor.parent_ids[0]) if cursor.parent_ids else None
        return tuple(reversed(path))

    def descendants(self, reality_id: str) -> tuple[Reality, ...]:
        out: list[Reality] = []
        frontier = [reality_id]
        while frontier:
            current = frontier.pop()
            for child_id in self._children.get(current, []):
                out.append(self._by_id[child_id])
                frontier.append(child_id)
        return tuple(out)

    # -- comparisons the UI needs -------------------------------------------- #
    def compare(self, a_id: str, b_id: str) -> dict[str, object]:
        """Structural diff for the Compare view.

        Only fields that are *actually different* appear, so the UI cannot imply a
        difference that is not recorded.
        """
        a, b = self.get(a_id), self.get(b_id)
        da, db = a.as_dict(), b.as_dict()

        differing: list[str] = []

        def walk(prefix: str, x: object, y: object) -> None:
            if isinstance(x, dict) and isinstance(y, dict):
                for key in sorted(set(x) | set(y)):
                    walk(f"{prefix}.{key}" if prefix else key, x.get(key), y.get(key))
            elif isinstance(x, list) and isinstance(y, list):
                if x != y:
                    differing.append(prefix)
            else:
                if x != y:
                    differing.append(prefix)

        walk("", da, db)
        # Fields that necessarily differ between any two Realities. Excluding them is what
        # makes `same_config` mean "the same experiment", not "the same row".
        ignore_prefixes = (
            "reality_id", "created_at", "completed_at", "execution.cache",
            "execution.steps", "execution.runtime", "execution.device",
            "execution.batch", "label", "turn_index", "relation", "content", "cost",
            "validation", "guardrail", "state", "fault", "model.weight_hash",
            # The executed plan is documentation of *how* a run reached its answer, not a
            # configuration input: two forks of the same parent with the same config get
            # different plans whenever their cache state differs (one continues a live cache,
            # the other rebuilds), and comparing them must still say "same experiment".
            # Phase 1.1 added `executed_plan` to the document, which made `same_config` false
            # for identical configs until it was listed here.
            "executed_plan",
            # Phase 1.2: the same argument one level down. `token_provenance` records *how*
            # a run's prompt ids were obtained (server history, client ids, or text), so two
            # forks of one parent with one config differ there whenever one continued from a
            # stored sequence and the other re-sent text. That is a fact about the request's
            # shape, not about the experiment.
            "token_provenance",
        )
        material = [q for q in differing
                    if not any(q == i or q.startswith(i + ".") or q.startswith(i)
                               for i in ignore_prefixes)]

        shared_prefix = 0
        ta, tb = a.token_history.generated_ids, b.token_history.generated_ids
        # Different lengths are the normal case: the shared prefix ends at the shorter one.
        for x, y in zip(ta, tb, strict=False):
            if x != y:
                break
            shared_prefix += 1

        return {
            "a": a_id,
            "b": b_id,
            "differing_fields": material,
            "same_config": not material,
            "shared_generated_tokens": shared_prefix,
            "divergence_token": (
                a.prompt_len + shared_prefix
                if shared_prefix < max(len(ta), len(tb)) else None
            ),
            "same_model": a.model.compatibility_key() == b.model.compatibility_key(),
            "a_replayable": a.replayable().value,
            "b_replayable": b.replayable().value,
        }

    def validate(self, *, events: Iterable[dict[str, object]] | None = None) -> list[str]:
        """Run the graph-wide invariants (I-5, I-6). Returns the names that ran."""
        from core.reality.invariants import check_i5_acyclic, check_i6_relation_has_event

        all_r = tuple(self._by_id.values())
        check_i5_acyclic(all_r)
        ran = ["I-5"]
        if events is not None:
            ev = tuple(events)
            for r in all_r:
                check_i6_relation_has_event(r, ev)
            ran.append("I-6")
        for r in all_r:
            if r.state is RealityState.FAILED and r.fault is None:
                raise InvalidTransition(f"failed Reality {r.reality_id} has no fault record")
        ran.append("failed_has_fault")
        return ran
