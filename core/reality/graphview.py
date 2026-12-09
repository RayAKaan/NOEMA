"""Phase 1.11 — graph depth: search, filter, collapse, and a measured budget.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.11 and
`docs/GRAPH_ENGINE_SPEC.md`.

The gap this closes: the graph could be drawn but not *interrogated*. Three hundred nodes with
no filter is a picture, not an instrument. This module is the server side of the six idioms —
the same filtered, collapsed node set is what every style renders, so switching style can never
change *what* is on screen, only how it is drawn.

Design decisions worth knowing:

1. **Filtering is a pure function over the conversation's realities**, so the count in the UI
   ("12 of 47") is computed from the same set that is drawn. A client-side filter that disagrees
   with the server is a bug waiting for a slow network.
2. **Collapse hides descendants, never ancestors.** Collapsing a node keeps the node itself
   visible with a count of what is under it: a subtree must remain findable after it is folded,
   or collapsing becomes a way to lose work.
3. **The budget is measured, not hoped for.** `benchmark()` builds real views at the roadmap's
   200/500/2 000-node sizes and reports the time; `assert_budget()` is the gate. Those numbers
   are the Python half of a two-part measurement — the layout is in TypeScript and is measured
   in the browser, which this environment cannot do.
4. **Search is case- and accent-tolerant, and matches text *and* label.** A user looking for
   "etica" should find "Ética".
"""
from __future__ import annotations

import time
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from core.reality.model import Reality, RealityState, RelationType

# Documented budget for the server-side view build, per graph size. The browser layout budget
# lives in web/src/graph/layout.ts and is measured separately.
BUDGET_MS: dict[int, float] = {200: 40.0, 500: 90.0, 2000: 300.0}


def fold(text: str) -> str:
    """Case- and accent-insensitive form, for search only. Never stored."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


@dataclass(frozen=True)
class GraphFilter:
    """Everything the search field and the filter chips can express."""

    query: str = ""
    relations: frozenset[RelationType] = frozenset()
    states: frozenset[RealityState] = frozenset()
    alpha_min: float | None = None
    alpha_max: float | None = None
    steered_only: bool = False
    unsteered_only: bool = False

    @property
    def active(self) -> bool:
        return bool(self.query or self.relations or self.states or self.steered_only
                    or self.unsteered_only or self.alpha_min is not None
                    or self.alpha_max is not None)

    def as_dict(self) -> dict[str, Any]:
        return {"query": self.query,
                "relations": sorted(r.value for r in self.relations),
                "states": sorted(s.value for s in self.states),
                "alpha_min": self.alpha_min, "alpha_max": self.alpha_max,
                "steered_only": self.steered_only, "unsteered_only": self.unsteered_only}


def peak_alpha(reality: Reality) -> float:
    """The largest |alpha| this Reality was actually run with. 0.0 when unsteered."""
    return max((abs(m.alpha_raw) for m in reality.resolved_masks), default=0.0)


def _text_of(reality: Reality) -> str:
    return fold(" ".join([reality.label or "", reality.text or ""]))


def matches(reality: Reality, criteria: GraphFilter) -> bool:
    if criteria.relations and reality.relation_type not in criteria.relations:
        return False
    if criteria.states and reality.state not in criteria.states:
        return False
    alpha = peak_alpha(reality)
    if criteria.steered_only and not reality.resolved_masks:
        return False
    if criteria.unsteered_only and reality.resolved_masks:
        return False
    if criteria.alpha_min is not None and alpha < criteria.alpha_min:
        return False
    if criteria.alpha_max is not None and alpha > criteria.alpha_max:
        return False
    if criteria.query:
        needle = fold(criteria.query).strip()
        if needle and needle not in _text_of(reality):
            return False
    return True


def filtered(realities: Iterable[Reality], criteria: GraphFilter) -> list[Reality]:
    return [r for r in realities if matches(r, criteria)]


@dataclass(frozen=True)
class Collapse:
    """A folded subtree: the node stays, its descendants go, and the count is explicit."""

    collapsed: frozenset[str] = frozenset()

    def hidden_by(self, realities: Sequence[Reality]) -> dict[str, int]:
        by_id = {r.reality_id: r for r in realities}
        counts: dict[str, int] = {}
        for root_id in self.collapsed:
            if root_id not in by_id:
                continue
            counts[root_id] = _descendant_count(root_id, realities, by_id)
        return counts


def _descendant_count(root_id: str, realities: Sequence[Reality],
                      by_id: dict[str, Reality]) -> int:
    children: dict[str, list[str]] = {}
    for reality in realities:
        for parent in reality.parent_ids:
            children.setdefault(parent, []).append(reality.reality_id)
    seen: set[str] = set()
    stack = list(children.get(root_id, ()))
    while stack:
        current = stack.pop()
        if current in seen or current == root_id:
            continue
        seen.add(current)
        stack.extend(children.get(current, ()))
    return len(seen)


def hidden_ids(collapse: Collapse, realities: Sequence[Reality]) -> set[str]:
    """Descendants of any collapsed node — the set that must not be drawn."""
    children: dict[str, list[str]] = {}
    for reality in realities:
        for parent in reality.parent_ids:
            children.setdefault(parent, []).append(reality.reality_id)
    hidden: set[str] = set()
    for root_id in collapse.collapsed:
        stack = list(children.get(root_id, ()))
        while stack:
            current = stack.pop()
            if current in hidden or current == root_id:
                continue
            hidden.add(current)
            stack.extend(children.get(current, ()))
    return hidden


@dataclass
class GraphView:
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    clusters: list[dict[str, Any]] = field(default_factory=list)
    hidden: dict[str, int] = field(default_factory=dict)
    matched: int = 0
    total: int = 0
    filter: GraphFilter = field(default_factory=GraphFilter)

    @property
    def count_label(self) -> str:
        """The label the UI shows. "all 47" rather than "47 of 47", because the latter reads
        like a filter is active when none is."""
        if not self.filter.active and not self.hidden:
            return f"all {self.total}"
        return f"{len(self.nodes)} of {self.total}"

    def as_dict(self) -> dict[str, Any]:
        return {"nodes": self.nodes, "edges": self.edges, "clusters": self.clusters,
                "hidden": self.hidden, "matched": self.matched, "total": self.total,
                "filter": self.filter.as_dict(), "count_label": self.count_label}


def _node(reality: Reality, hidden_count: int) -> dict[str, Any]:
    return {
        "id": reality.reality_id,
        "reality_id": reality.reality_id,
        "label": reality.label,
        "relation": reality.relation_type.value,
        "state": reality.state.value,
        "parent_ids": list(reality.parent_ids),
        "sibling_ids": list(reality.sibling_ids),
        "cycle_id": reality.cycle_id,
        "alpha": peak_alpha(reality),
        "steered": bool(reality.resolved_masks),
        "tokens": len(reality.token_history.generated_ids),
        "gen_tokens": reality.gen_tokens,
        "config_hash": reality.config_hash,
        "cache_mode": reality.cache_mode.value,
        "simulated": reality.model.family == "fake",
        "hidden_children": hidden_count,
        "turn_index": reality.turn_index,
    }


def cluster_realities(realities: Sequence[Reality]) -> list[dict[str, Any]]:
    """Group one branch of the graph without inventing membership.

    A recorded ``cycle_id`` is authoritative: every Reality that shares one is one fan-out
    group. Only when it is absent do we fall back to the parent signature, then to the recorded
    mutual sibling set. A root with neither stays its own group. Every input node appears in
    exactly one cluster.
    """
    ordered = sorted(realities, key=lambda r: (r.turn_index, r.reality_id))
    by_id = {r.reality_id: r for r in ordered}
    groups: dict[tuple[str, tuple[str, ...]], list[Reality]] = {}

    for reality in ordered:
        if reality.cycle_id:
            key = ("cycle", (reality.cycle_id,))
        else:
            parents = tuple(sorted(p for p in reality.parent_ids if p in by_id))
            if parents:
                key = ("parents", parents)
            else:
                siblings = tuple(sorted({reality.reality_id,
                                         *(s for s in reality.sibling_ids if s in by_id)}))
                key = ("siblings", siblings) if len(siblings) > 1 else ("root", siblings)
        groups.setdefault(key, []).append(reality)

    out: list[dict[str, Any]] = []
    for (kind, key_parts), members in groups.items():
        members = sorted(members, key=lambda r: (r.turn_index, r.reality_id))
        completed = [r for r in members if r.state is RealityState.COMPLETED]
        representative = (completed or members)[0]
        cluster_id = "cy:" + key_parts[0] if kind == "cycle" else f"{kind}:" + "|".join(key_parts)
        out.append({
            "key": cluster_id,
            "kind": kind,
            "cycle_id": key_parts[0] if kind == "cycle" else None,
            "node_ids": [r.reality_id for r in members],
            "representative_id": representative.reality_id,
            "count": len(members),
        })
    out.sort(key=lambda c: (by_id[c["node_ids"][0]].turn_index, c["key"]))
    return out


def build_view(realities: Sequence[Reality], *, criteria: GraphFilter | None = None,
               collapse: Collapse | None = None) -> GraphView:
    """The single function every graphical idiom renders from."""
    criteria = criteria or GraphFilter()
    collapse = collapse or Collapse()
    matched = filtered(realities, criteria)
    matched_ids = {r.reality_id for r in matched}
    hidden = hidden_ids(collapse, realities)
    counts = collapse.hidden_by(realities)

    visible = [r for r in matched if r.reality_id not in hidden]
    view = GraphView(
        nodes=[_node(r, counts.get(r.reality_id, 0)) for r in visible],
        clusters=cluster_realities(visible),
        matched=len(matched_ids),
        total=len(realities),
        filter=criteria,
        hidden=counts,
    )
    visible_ids = {r.reality_id for r in visible}
    for reality in visible:
        for parent in reality.parent_ids:
            if parent in visible_ids:
                view.edges.append({"from": parent, "to": reality.reality_id,
                                   "relation": reality.relation_type.value})
    view.nodes.sort(key=lambda n: (n["turn_index"], n["reality_id"]))
    return view


# ------------------------------------------------------------------ measurement
@dataclass(frozen=True)
class Measurement:
    nodes: int
    ms: float
    budget_ms: float

    @property
    def within_budget(self) -> bool:
        return self.ms <= self.budget_ms

    def as_dict(self) -> dict[str, Any]:
        return {"nodes": self.nodes, "ms": round(self.ms, 2), "budget_ms": self.budget_ms,
                "within_budget": self.within_budget}


def time_view(realities: Sequence[Reality], *, repeat: int = 3,
              criteria: GraphFilter | None = None) -> float:
    """Best-of-N wall time for one view build, in milliseconds. Best-of-N because the question
    is what the code costs, not what a noisy machine did once."""
    best = float("inf")
    for _ in range(repeat):
        started = time.perf_counter()
        build_view(realities, criteria=criteria)
        best = min(best, (time.perf_counter() - started) * 1000.0)
    return best


def benchmark(realities: Sequence[Reality]) -> list[Measurement]:
    """Measure the view build at the roadmap's sizes, using as much of `realities` as exists."""
    out: list[Measurement] = []
    for size, budget in BUDGET_MS.items():
        if size > len(realities):
            continue
        out.append(Measurement(nodes=size, ms=time_view(list(realities[:size])),
                               budget_ms=budget))
    return out


def assert_budget(measurements: Sequence[Measurement]) -> None:
    over = [m for m in measurements if not m.within_budget]
    if over:
        raise AssertionError(
            "graph view budget exceeded: "
            + ", ".join(f"{m.nodes} nodes {m.ms:.1f}ms > {m.budget_ms}ms" for m in over)
        )
