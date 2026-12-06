"""Phase 1.10 — fan-out: generate real alternatives from one Reality.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.10 and
`docs/FANOUT_EXECUTION_DESIGN.md`.

What was missing before this module: `RelationType.FANOUT` existed as a type with **no
producer**. The Explore pane could only be populated by the user forking by hand, one Reality
at a time, and every sibling relationship in the graph was a coincidence of two manual actions.

Design decisions worth knowing:

1. **A fan-out is a plan before it is a run.** `plan_fanout` is pure: it takes the parent, the
   requested variants and a token budget, and either returns a plan whose cost is knowable in
   advance or refuses. The frontend can therefore show the price *before* the user pays it —
   which is the "cost discipline" row of the roadmap, not an afterthought.
2. **Every variant must differ on a declared axis.** A fan-out of three identical requests is
   three copies of one generation, which is worse than one generation: it looks like a choice.
   `plan_fanout` refuses a pair that differs on nothing.
3. **The budget is in generated tokens, and it is checked, not estimated.** Prompt tokens are
   counted once (they are shared and usually cached); each child adds `max_new_tokens` worst
   case. Refusal names the shortfall so the user can act.
4. **Siblings are grouped by a shared `cycle_id`** and each carries the others in
   `sibling_ids`. That is what lets the graph draw a fan instead of three unrelated branches,
   and what lets Compare offer "these three came from the same question".
5. **One child failing does not cancel its siblings.** Partial fan-out is a real outcome: the
   caller gets the realities that ran plus a record of the ones that did not, so the UI can
   show three of five rather than nothing.
"""
from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from core.errors import NoemaError
from core.reality.model import Reality, RelationType, new_id
from core.schema.intervention import Config


class FanoutRefused(NoemaError):
    """The plan cannot be run as asked. Refused before anything is generated."""

    code = "FANOUT_REFUSED"


class BudgetExceeded(FanoutRefused):
    code = "BUDGET_EXCEEDED"


AXES = ("alpha", "temperature", "seed", "top_p")


@dataclass(frozen=True)
class Variant:
    """One requested child: a config patch on top of the parent's config."""

    index: int
    axes: dict[str, Any]
    label: str = ""

    def config_for(self, base: Config) -> Config:
        patch: dict[str, Any] = {}
        if "temperature" in self.axes:
            patch["temperature"] = float(self.axes["temperature"])
        if "top_p" in self.axes:
            patch["top_p"] = float(self.axes["top_p"])
        if "seed" in self.axes:
            patch["seed"] = None if self.axes["seed"] is None else int(self.axes["seed"])
        return base.model_copy(update=patch) if patch else base

    def signature(self) -> tuple[Any, ...]:
        """What makes this variant *this* variant. Used to refuse duplicates."""
        return tuple(sorted((k, v) for k, v in self.axes.items()))


@dataclass(frozen=True)
class FanoutPlan:
    parent_id: str
    conversation_id: str
    cycle_id: str
    variants: tuple[Variant, ...]
    max_new_tokens: int
    prompt_tokens: int
    budget: int

    @property
    def worst_case_tokens(self) -> int:
        """Shared prompt counted once, plus the worst case for every child."""
        return self.prompt_tokens + self.max_new_tokens * len(self.variants)

    @property
    def n(self) -> int:
        return len(self.variants)

    def as_dict(self) -> dict[str, Any]:
        return {
            "parent_id": self.parent_id,
            "conversation_id": self.conversation_id,
            "cycle_id": self.cycle_id,
            "n": self.n,
            "max_new_tokens": self.max_new_tokens,
            "prompt_tokens": self.prompt_tokens,
            "worst_case_tokens": self.worst_case_tokens,
            "budget": self.budget,
            "headroom": self.budget - self.worst_case_tokens,
            "variants": [{"index": v.index, "axes": dict(v.axes), "label": v.label}
                         for v in self.variants],
        }


@dataclass
class FanoutOutcome:
    cycle_id: str
    realities: list[Reality] = field(default_factory=list)
    failures: list[dict[str, Any]] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failures

    @property
    def ids(self) -> list[str]:
        return [r.reality_id for r in self.realities]


def _axis_grid(alphas: Sequence[float] | None, temperatures: Sequence[float] | None,
               seeds: Sequence[int] | None) -> list[dict[str, Any]]:
    """The declared axes, combined. Only axes the caller actually supplied appear, so a
    fan-out over alpha alone is recorded as an alpha fan-out rather than an alpha-with-defaults
    one — the graph and Compare both read this."""
    axes: list[tuple[str, list[Any]]] = []
    if alphas:
        axes.append(("alpha", [float(a) for a in alphas]))
    if temperatures:
        axes.append(("temperature", [float(t) for t in temperatures]))
    if seeds:
        axes.append(("seed", [int(s) for s in seeds]))
    if not axes:
        return [{}]
    keys = [k for k, _ in axes]
    return [dict(zip(keys, combo, strict=True)) for combo in itertools.product(*[v for _, v in axes])]


def plan_fanout(
    parent: Reality,
    *,
    n: int | None = None,
    alphas: Iterable[float] | None = None,
    temperatures: Iterable[float] | None = None,
    seeds: Iterable[int] | None = None,
    max_new_tokens: int = 40,
    budget: int = 4000,
    base: Config | None = None,
    labels: Sequence[str] | None = None,
) -> FanoutPlan:
    """Turn a request into a priced plan, or refuse with a reason and a number."""
    if max_new_tokens < 1:
        raise FanoutRefused("max_new_tokens must be at least 1")
    grid = _axis_grid(
        None if alphas is None else list(alphas),
        None if temperatures is None else list(temperatures),
        None if seeds is None else list(seeds))
    if n is not None:
        if n < 2:
            raise FanoutRefused("a fan-out needs at least two variants; use a branch for one")
        if n > 16:
            raise FanoutRefused("at most 16 variants per fan-out")
        if len(grid) == 1 and grid[0] == {}:
            # `n` without axes means "give me n of the same request", which is not a choice.
            raise FanoutRefused(
                "a fan-out must vary something: supply alphas, temperatures or seeds"
            )
        if len(grid) < n:
            raise FanoutRefused(
                f"asked for {n} variants but the declared axes describe only {len(grid)}; "
                "add values or lower n"
            )
        grid = grid[:n]

    seen: set[tuple[Any, ...]] = set()
    variants: list[Variant] = []
    for index, axes in enumerate(grid):
        variant = Variant(index=index, axes=dict(axes),
                          label=(labels[index] if labels and index < len(labels) else ""))
        if variant.signature() in seen:
            raise FanoutRefused(
                f"variant {index} duplicates an earlier one ({variant.signature()}); "
                "two identical children are not alternatives"
            )
        seen.add(variant.signature())
        variants.append(variant)

    if len(variants) < 2:
        raise FanoutRefused("a fan-out needs at least two distinct variants")

    # Refuse a set where every pair differs on nothing that can change the output.
    if len(variants) > 1 and all(v.axes == variants[0].axes for v in variants):
        raise FanoutRefused("every variant is identical")

    prompt_tokens = len(parent.token_history.prompt_ids)
    plan = FanoutPlan(
        parent_id=parent.reality_id,
        conversation_id=parent.conversation_id,
        cycle_id=new_id("cyc"),
        variants=tuple(variants),
        max_new_tokens=int(max_new_tokens),
        prompt_tokens=prompt_tokens,
        budget=int(budget),
    )
    if plan.worst_case_tokens > plan.budget:
        raise BudgetExceeded(
            f"worst case {plan.worst_case_tokens} tokens exceeds the {plan.budget} budget "
            f"by {plan.worst_case_tokens - plan.budget}; lower n or max_new_tokens",
            worst_case=plan.worst_case_tokens,
            budget=plan.budget,
            shortfall=plan.worst_case_tokens - plan.budget,
        )
    return plan


def execute_fanout(
    plan: FanoutPlan,
    *,
    parent: Reality,
    base_config: Config,
    run: Callable[[Any], Any],
    prompt: str = "",
    prompt_ids: list[int] | None = None,
    token_provenance: dict[str, Any] | None = None,
    on_child: Callable[[Reality], None] | None = None,
) -> FanoutOutcome:
    """Run the plan. `run` is the thing that produces one Reality from a BranchRequest.

    Kept as a callback rather than taking the Engine so this module can be tested against a
    stub failure without a model, and so the API layer keeps ownership of persistence: a child
    is offered to `on_child` the moment it exists, which is what makes progress visible.
    """
    from core.engine import BranchRequest  # local: avoids an import cycle at module load

    outcome = FanoutOutcome(cycle_id=plan.cycle_id)
    for variant in plan.variants:
        config = variant.config_for(base_config)
        request = BranchRequest(
            conversation_id=plan.conversation_id,
            prompt=prompt,
            config=config,
            label=variant.label or f"variant {variant.index + 1}",
            max_new_tokens=plan.max_new_tokens,
            parent=parent,
            relation=RelationType.FANOUT,
            prompt_ids=prompt_ids,
            token_provenance=token_provenance,
        )
        try:
            result = run(request)
        except NoemaError as error:
            outcome.failures.append({"index": variant.index, "axes": dict(variant.axes),
                                     "code": getattr(error, "code", "ERROR"),
                                     "detail": str(error)[:300]})
            continue
        reality = result.reality if hasattr(result, "reality") else result
        reality.relation_type = RelationType.FANOUT
        reality.cycle_id = plan.cycle_id
        reality.parent_ids = (parent.reality_id,)
        outcome.realities.append(reality)
        if on_child is not None:
            on_child(reality)

    # Sibling sets are only knowable once the run is over: every child names the others.
    ids = tuple(r.reality_id for r in outcome.realities)
    for reality in outcome.realities:
        reality.sibling_ids = tuple(i for i in ids if i != reality.reality_id)
    return outcome


def siblings_of(realities: Sequence[Reality]) -> dict[str, tuple[str, ...]]:
    """Group stored realities by cycle. The graph uses this to draw a fan, not a fork."""
    groups: dict[str, list[str]] = {}
    for reality in realities:
        if reality.cycle_id:
            groups.setdefault(reality.cycle_id, []).append(reality.reality_id)
    return {cycle: tuple(ids) for cycle, ids in groups.items() if len(ids) > 1}
