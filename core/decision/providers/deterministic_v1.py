"""The deterministic intent baseline, **ruleset v1** — frozen, and kept on purpose.

Phase 1.4 replaced this ruleset with a strengthened one (`deterministic.py`, ruleset v2). This
module is not dead code: it is the control in the comparison. A claim that v2 is better is only
checkable if the exact code that produced the earlier numbers can still be run, so v1 is preserved
byte-for-byte apart from this note and the class/name change that lets both live side by side.

Do not add rules here. If a rule belongs anywhere it belongs in v2, where it can be measured
against this one.

The deterministic intent baseline: rules, no weights, no dependencies.

This is not a placeholder. It is the *baseline* the whole phase is measured against, and the
brief's exit criterion is explicit: if LAYA does not beat this on NOEMA's own dataset, LAYA does
not get promoted to suggestion mode. So it is written to be as good as a rule set can reasonably
be, and its weaknesses are measured rather than hidden.

What it is:

* ordered phrase rules (most specific first) over the redacted request text,
* state rules (a compare with two Realities selected is a different request than one with none),
* and a documented default of `other`.

What it is not: a probability model. It returns **no probabilities and no confidence**, because
inventing them would make the deterministic baseline look calibrated and would corrupt the
comparison with LAYA. Its `reason` names the rule that fired, which is what makes an error
diagnosable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..contracts import (
    Decision,
    DecisionRequest,
    DecisionResult,
    ProviderCapabilities,
    ProviderHealth,
    Status,
)
from ..taxonomy import LABELS


@dataclass(frozen=True)
class Rule:
    """One ordered rule. `pattern` is matched case-insensitively against the request text."""

    label: str
    pattern: re.Pattern[str]
    name: str
    #: When set, the rule only fires if the state satisfies it. Used where wording alone is not
    #: evidence — "compare them" with one Reality selected is not a comparison request.
    requires: str | None = None


def _r(label: str, name: str, pattern: str, requires: str | None = None) -> Rule:
    return Rule(label=label, name=name, pattern=re.compile(pattern, re.IGNORECASE),
                requires=requires)


#: Operations NOEMA does not perform. "Delete the third branch" is not a vague request and it is
#: not an inspection; it asks for something the product cannot do, and the honest label is `other`
#: rather than `clarify`. Checked before every actionable rule, so "merge these two branches"
#: cannot be read as a comparison.
_UNSUPPORTED = re.compile(
    r"\b(delete|remove|merge|export|share|upload|download|publish|rename|archive|"
    r"email (this|it)|send (this|it) to|print|save as)\b",
    re.IGNORECASE,
)

# Order is precedence. The specific beats the general: "compare these two" must not be caught by
# a bare "these" rule, and an intervention request that mentions a branch is still an intervention.
RULES: tuple[Rule, ...] = (
    # ---- multi-step: two operations in one sentence is the most common thing rules get wrong
    _r("multi_step", "two-verbs",
       r"\b(and then|then also|after that|also (compare|branch|open|switch|fork)|"
       r"(switch|go|open)\b.{0,40}\band\b.{0,40}\b(compare|branch|fork|explore))\b"),
    # ---- interventions
    _r("request_intervention", "intervention-nouns",
       r"\b(intervention|steer|steering|perturb|amplify|suppress|alpha|layer|stream|"
       r"resid_pre|resid_post|attn_out|mlp_out|logits)\b"),
    _r("request_intervention", "intervention-verbs",
       r"\b(make (it|the answer|this) (more|less|shorter|longer)|more concise|more detailed|"
       r"more formal|more precise|more explanatory|be more|be less|less formal|shorter answers?|"
       r"keep it (short|brief|concise)|from now on|wordy|tighten (it|them|the answers))\b"),
    # ---- runtime explanation
    _r("explain_runtime", "runtime-whys",
       r"\b(why (was|did|is) (it|this|that|the run|the cache)|why did (it|this) (recompute|rebuild|"
       r"reuse)|what does (reused|recompute|diverged|checkpoint|guardrail|coverage) mean|"
       r"explain (the )?(runtime|cache|checkpoint|reuse|guardrail|plan)|explain (how|what|why) "
       r"(the )?(guardrail|cache|checkpoint|reuse|plan|runtime)|what happened (to|during|in) "
       r"(the|this|that) (run|execution|generation)|(the )?prompt (was )?rebuilt|"
       r"why (it|this|that) (reused|recomputed|rebuilt)|why does it say|"
       r"what does .{0,40} mean|how (was|is|did) (the )?(cache|kernel|prefix) "
       r"(reused|rebuilt)|(this|that) run'?s? (execution|runtime)|what does (it|this) mean)\b"),
    # ---- inspection (needs a selected Reality)
    _r("inspect_reality", "inspect-verbs",
       r"\b(inspect|show me (the )?(runtime|plan|tokens?|checkpoint|details|inspector)|"
       r"open (the )?(inspector|details)|what (is|was) in (this|that|the (selected|last)) "
       r"reality|runtime (of|for) (this|that|the (selected|last)))\b", ),
    # ---- view switching
    _r("switch_view", "view-verbs",
       r"\b(switch (to|the) (graph|explore|compare|chat)|go (to|back to) (the )?(graph|explore|"
       r"compare|chat)|back to (chat|graph|explore|compare)|open (the )?(graph|explore|compare|"
       r"chat)\b|(graph|explore|compare|chat) (view|mode)\b|show (me )?the (graph|explore|"
       r"compare) (view|mode)|(take me|bring me) to the (graph|explore|compare|chat))\b"),
    # ---- comparison (needs two)
    _r("compare_realities", "compare-verbs",
       r"\b(compare|comparison|contrast|diff|differ|difference between|which (one|of these|branch) "
       r"(is|looks|preserves|better|best))\b"),
    # ---- branching (needs one)
    _r("branch_from_reality", "branch-verbs",
       r"\b(branch|fork|start again from|restart from|(continue|extend) (from|the) (this|that|"
       r"selected|last))\b"),
    _r("explore_generation", "explore-nouns",
       r"\b(explore|trajector(y|ies)|walk through|browse the (tree|generation|branches)|"
       r"show (me )?the (tree|trajectory))\b"),
    # ---- ordinary continuation, last because it is the most permissive
    _r("continue_chat", "bare-continuation",
       r"^(more|continue|go on|carry on|next|again)\b[.!]*$"),
    _r("continue_chat", "chat-verbs",
       r"\b(continue|keep going|go on|carry on|say more|tell me more|write more|expand on|"
       r"elaborate|another (one|paragraph|step))\b"),
)

#: Requests that are plainly about NOEMA but name nothing actionable. Separate from `other`:
#: "clarify" means "ask me", "other" means "this is not a NOEMA operation at all".
_VAGUE_ONLY = re.compile(
    r"^(please\s+)?(do (it|that|the thing)|do \d+|the (first|second|third|last|other) one|"
    r"(that|this) one|yes|no|ok(ay)?|sure|go ahead|do it|proceed|sounds good|"
    r"compare|continue|inspect|branch|switch|explain|cmp|comp)[.!]?$",
    re.IGNORECASE,
)
#: Imperatives whose object is a pronoun: the user wants something done and has not said what.
#: These are `clarify` — the product must ask — rather than `other`, which means "not a NOEMA
#: operation". Getting this pair backwards is what makes a classifier's `other` class useless.
_VAGUE_IMPERATIVE = re.compile(
    r"^\s*(please\s+)?(fix|change|do|make|update|adjust|try)\s+(it|that|this|those|these)\b"
    r"|^\s*(can|could) you (do|fix|change) (it|that|this)\b|^\s*make it (better|work|nicer)\b",
    re.IGNORECASE,
)
_NOEMA_NOUNS = re.compile(
    r"\b(noema|reality|realities|branch(es)?|fork|cache|checkpoint|guardrail|token(s)?|"
    r"runtime|intervention|graph|explore|compare|alpha|stream)\b",
    re.IGNORECASE,
)


#: Splitting on these is how the baseline notices that two operations were asked for. It is a
#: crude proxy and it is meant to be: "branch from here and explain the runtime" is one sentence
#: with two verbs, and the ordered rules — which fire on the first match — cannot see the second.
#: The dataset measures how often this proxy is wrong; it is not hidden behind a model.
_CONJUNCTION = re.compile(r"\band\b|\bthen\b|[,;]", re.IGNORECASE)

#: A negated operation is not a requested operation: "don't compare them, inspect them" asks for
#: inspection only. The negated span is removed before matching, and if removing it leaves nothing
#: a rule can match while the raw text did match, the request contradicts itself (`clarify`).
_NEGATED = re.compile(r"\b(?:don'?t|do not|never|not)\s+[\w']+", re.IGNORECASE)

_AMBIGUOUS_CHOICE = re.compile(r"\beither\b.*\bor\b|\bwhichever\b|\bnot sure\b|\bno idea\b",
                               re.IGNORECASE)


def _first_match(text: str, request: DecisionRequest, offered: set[str]) -> str | None:
    for rule in RULES:
        if rule.label in ("multi_step", "clarify", "other") or rule.label not in offered:
            continue
        if not _state_flag(rule.requires, request):
            continue
        if rule.pattern.search(text):
            return rule.label
    return None


def _fragments(text: str) -> list[str]:
    return [part.strip(" ,.") for part in _CONJUNCTION.split(text) if part.strip(" ,.")]


def _rule_for(fragment: str, request: DecisionRequest, offered: set[str]) -> str | None:
    for rule in RULES:
        if rule.label == "multi_step" or rule.label not in offered:
            continue
        if not _state_flag(rule.requires, request):
            continue
        if rule.pattern.search(fragment):
            return rule.label
    return None


def _state_flag(requires: str | None, request: DecisionRequest) -> bool:
    if requires is None:
        return True
    count = request.state.selected_reality_count
    if requires == "one_selected":
        return count >= 1
    if requires == "two_selected":
        return count >= 2
    raise ValueError(f"unknown rule requirement {requires!r}")


class DeterministicV1DecisionProvider:
    """Ordered phrase rules + state checks, ruleset v1 (frozen). Always available."""

    name = "deterministic_v1"

    async def decide(self, request: DecisionRequest) -> DecisionResult:
        raw_text = request.state.user_request
        # Negated spans are dropped before any rule sees the text.
        text = _NEGATED.sub(" ", raw_text)
        offered = set(request.available_options)

        # An explicit "either X or Y, whichever" is the user saying they have not decided. That is
        # `clarify`, and it outranks the multi-step check because two options named does not mean
        # two operations wanted.
        if "clarify" in offered and _AMBIGUOUS_CHOICE.search(raw_text):
            return self._answer(request, "clarify", "rule:explicit-ambiguity")

        # A request for something NOEMA cannot do is `other`, not `clarify`: the difference is
        # whether asking a follow-up question could help.
        if "other" in offered and _UNSUPPORTED.search(raw_text):
            return self._answer(request, "other", "rule:unsupported-operation")

        # The raw text matched something but the negated text matches nothing: the only operation
        # named is the one being refused ("branch from here but don't branch").
        if "clarify" in offered and _NEGATED.search(raw_text):
            raw_hit = _first_match(raw_text, request, offered - {"clarify", "other", "multi_step"})
            clean_hit = _first_match(text, request, offered - {"clarify", "other", "multi_step"})
            if raw_hit is not None and clean_hit is None:
                return self._answer(request, "clarify", "rule:self-contradiction")
            # The same operation both refused and asked for ("branch from here but don't branch")
            # is a contradiction. The comparison is against the operation that *survives* the
            # negation, not against the first match on the raw text: "don't compare them, branch
            # from this one" refuses one operation and asks for a different one, which is an
            # ordinary request with a clarification in it.
            negated = " ".join(match.group(0) for match in _NEGATED.finditer(raw_text))
            negated_label = _first_match(negated, request, offered)
            if clean_hit is not None and negated_label == clean_hit:
                return self._answer(request, "clarify", "rule:self-contradiction")

        # Two *different* operations named in one request is `multi_step`, whatever order they
        # appear in. Checked before the ordered rules so a first-match rule cannot swallow the
        # second operation and report a single action for a request that asked for two.
        if "multi_step" in offered:
            fragments = _fragments(text)
            if len(fragments) >= 2:
                labels = {label for label in
                          (_rule_for(fragment, request, offered) for fragment in fragments)
                          if label is not None}
                # An explicit sequence word ("... and then continue") makes two operations two.
                # Without one, a bare continuation alongside another operation is that operation's
                # natural continuation, not a second request: "fork the earlier one and keep going"
                # asks for a fork.
                if not re.search(r"\bthen\b", text, re.IGNORECASE):
                    labels = labels - {"continue_chat"}
                if len(labels) >= 2:
                    return DecisionResult(
                        request_id=request.request_id, provider=self.name, provider_version="1",
                        status=Status.SUGGESTED, decision=Decision(label="multi_step"),
                        route="auto", reason="rule:two-operations")

        for rule in RULES:
            if rule.label not in offered:
                continue
            if not _state_flag(rule.requires, request):
                continue
            if rule.pattern.search(text):
                return self._answer(request, rule.label, f"rule:{rule.name}")

        # No rule fired. Distinguish the two ways of not knowing, because they lead to different
        # product behaviour: ask, or say the operation does not exist.
        vague = (_VAGUE_ONLY.match(text.strip()) or _VAGUE_IMPERATIVE.search(text)
                 or _NOEMA_NOUNS.search(text))
        label = "clarify" if vague else "other"
        if label not in offered:
            label = "other"
        return self._answer(request, label, "rule:no-match")

    def _answer(self, request: DecisionRequest, label: str, reason: str) -> DecisionResult:
        return DecisionResult(
            request_id=request.request_id,
            provider=self.name,
            provider_version="1",
            status=Status.SUGGESTED,
            decision=Decision(label=label),
            route="auto",
            reason=reason,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(provider=self.name, ready=True, state="ready",
                              detail="rules only; no model is required",
                              model_loaded=False)

    async def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider=self.name,
            version="1",
            tasks=("interaction_intent",),
            max_options=len(LABELS),
            # Stated as False on purpose: the baseline has no distribution. Any comparison that
            # needs probabilities must not silently substitute these.
            probabilities=False,
            abstains=False,
            prediction_sets=False,
            requires_model=False,
            checkpoint=None,
            notes="ordered phrase rules with state guards; no model, no probabilities",
        )

    async def close(self) -> None:
        return None
