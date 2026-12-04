"""Structural patterns and extra cues for **ruleset v3** (Phase 1.4.1).

Kept out of `lexicon.py` on purpose. That module is the v2 lexicon (`LEXICON_VERSION = "2.1"`) and it
is the frozen comparator: adding a pattern there would change nothing about v2's numbers today and
everything about the ability to reproduce them later, because the cue set and its version string are
part of what a result file records. So v3 gets its own file, its own version string, and its own
training-derived cue set (`lexicon_train_v3.py`, derived from the *independent* dataset's training
split by `experiments/laya/derive_lexicon.py --dataset interaction_intent_independent`).

What is here, and why each one exists — every pattern is a distinction the annotation guide v1.1
states in words (§4A, §4B, §4C, §4D) and that ruleset v2 could not represent:

* `COMPARATIVE_*` / `NOUN_BRANCH` / `VERB_BRANCH` — the verb/noun test (§4A). In v2 the word "branch"
  was a flat `branch_from_reality` cue at weight 3, so "which branch is better" was a *fork*. The
  word is a noun there; the request evaluates.
* `POSITIONAL_REFERENCE`, `DEFERENCE`, `VAGUE_THING`, `UNRESOLVED_DISJUNCTION` — the three families of
  `clarify` (§4B). v2 knew "either … or" and "you know what i mean"; it did not know "option 3",
  "whatever you think", or "do the thing".
* `VIEW_HOLD`, `VIEW_CORRECTION` — "switch to explore but keep this view" contradicts itself (§4B);
  "i said explore, not graph" is a view correction, which the word "explore" alone obscured.
* `PROVENANCE`, `EXPLAIN_SHAPE`, `INTERVENTION_FORM`, `BRANCH_VARIANT`, `OFF_TOPIC` — the remaining
  measured confusions: navigation vs explanation (§4D), "new variant" with no branch word in it,
  "less hand waving, more numbers" (a style request that reads as "more"), and off-topic requests
  whose vocabulary collided with product vocabulary.
"""
from __future__ import annotations

import re

from .lexicon import Cue, normalise_tokens

#: Bumped whenever a weight, cue or pattern in this module changes. A result file names it.
LEXICON_V3_VERSION = "3.0"


def _cue(label: str, phrase: str, weight: float) -> Cue:
    return Cue(label=label, phrase=" ".join(normalise_tokens(phrase)), weight=weight)


#: Extra hand-written cues, on top of `lexicon.SEED_CUES`. These are words the independent dataset
#: uses for the same operations and that v2's seeds did not contain. They are seeds, not derived
#: cues: they come from the taxonomy's definitions, not from counting training rows.
SEED_CUES_V3: tuple[Cue, ...] = (
    # A new Reality described without the word "branch" (§4A, "creates").
    _cue("branch_from_reality", "variant", 2), _cue("branch_from_reality", "version", 1),
    _cue("branch_from_reality", "another version", 3),
    _cue("branch_from_reality", "second version", 3),
    _cue("branch_from_reality", "new version", 3),
    _cue("branch_from_reality", "duplicate", 3), _cue("branch_from_reality", "copy of this", 3),
    _cue("branch_from_reality", "let both exist", 2),
    _cue("branch_from_reality", "keep both", 2),
    _cue("branch_from_reality", "different continuation", 3),
    _cue("branch_from_reality", "alternative continuation", 3),
    _cue("branch_from_reality", "from this node", 2), _cue("branch_from_reality", "from that point", 2),
    _cue("branch_from_reality", "from the checkpoint", 3),
    # Evaluating (§4A, "evaluates").
    _cue("compare_realities", "closest to", 3), _cue("compare_realities", "closer to", 2),
    _cue("compare_realities", "which keeps", 3), _cue("compare_realities", "which one keeps", 3),
    _cue("compare_realities", "preserves them", 2),
    _cue("compare_realities", "turned out better", 3),
    _cue("compare_realities", "order them", 3), _cue("compare_realities", "rank them", 3),
    _cue("compare_realities", "keep one", 2), _cue("compare_realities", "would you keep", 3),
    _cue("compare_realities", "laid out", 2), _cue("compare_realities", "against each other", 3),
    # Navigation vs record vs reason (§4D).
    _cue("explore_generation", "came from", 3), _cue("explore_generation", "come from", 3),
    _cue("explore_generation", "descending from", 3), _cue("explore_generation", "paths from", 3),
    _cue("explain_runtime", "how does", 2), _cue("explain_runtime", "work", 1),
    _cue("explain_runtime", "planned and observed", 3),
    # A style request whose shape is "less of this, more of that".
    _cue("request_intervention", "hand waving", 3), _cue("request_intervention", "more numbers", 3),
    _cue("request_intervention", "less of the", 2), _cue("request_intervention", "no preamble", 3),
    # Off-topic vocabulary that v2's `other` seeds missed.
    _cue("other", "weekend", 2), _cue("other", "forecast", 3), _cue("other", "tamil", 2),
    _cue("other", "marathi", 2), _cue("other", "telugu", 2), _cue("other", "docker", 3),
    _cue("other", "linked list", 3), _cue("other", "hotel", 2), _cue("other", "train to", 3),
    _cue("other", "prime numbers", 3), _cue("other", "monsoon", 2), _cue("other", "outline", 2),
)


# --------------------------------------------------------------------------- §4A
#: Words a comparison is made of. "better"/"closest" are comparatives; "rank"/"order" are
#: differentiations; "differ"/"diverge" ask for the difference.
BETTER = r"(?:better|best|worse|worst|closest|closer|strongest|cleanest)"
COMPARE_VERB = (r"(?:compare|comparison|contrast|cmp|diff|differ|differs|differed|difference|"
                r"differences|diverge|diverged|diverges|rank|ranked|ranking)")
PAIRWISE = (r"(?:side by side|next to each other|against each other|head to head|one against the "
            r"other|versus|vs)")

#: A request to judge existing Realities against each other. Deliberately *not* a cue: it is the
#: structural test from §4A, checked before the cue layer so that a noun cannot outvote a comparative.
COMPARATIVE_MARKERS = re.compile(
    rf"\b{COMPARE_VERB}\b"
    rf"|{PAIRWISE}"
    rf"|\b(?:which|what)\b[^?.!]{{0,48}}\b{BETTER}\b"
    rf"|\b{BETTER}\b"
    rf"|\b(?:which|what)\b[^?.!]{{0,48}}\b(?:keeps?|kept|preserves?|preserved|satisf\w*|follows?|"
    rf"stays?|stuck|honou?rs?)\b"
    rf"|\bwhich\s+(?:one|ones)\b"
    rf"|\b(?:order|rank|sort)\b\s+(?:them|these|those|all|the)\b"
    rf"|\bchoose\s+between\b|\bpick\s+between\b"
    # The comparative can come *before* its subject: "there are three continuations and only one
    # keeps the constraints, so show me which and why".
    rf"|\b(?:keeps?|kept|preserves?|satisf\w*)\b[^?.!]{{0,40}}\b(?:which|what|one)\b",
    re.IGNORECASE,
)

#: Two or more candidates to compare: either stated in words or present in the recorded state.
CANDIDATE_PLURALITY = re.compile(
    r"\b(two|three|four|five|six|both|these|those|them|all of|each of|the ones|these ones|"
    r"every one|one of these|one of them)\b",
    re.IGNORECASE,
)

#: "branch" as a **noun**: introduced by a determiner or a quantifier, optionally with an adjective.
#: "which branch", "these branches", "the better branch", "one of the branches".
NOUN_BRANCH = re.compile(
    r"\b(?:which|these|those|the|both|two|three|four|five|each|any|every|this|that|other|second|"
    r"better|first|last|new|one of)\s+(?:\w+\s+){0,2}?branches?\b",
    re.IGNORECASE,
)

#: "branch"/"fork" as a **verb**: in imperative position, or after "to"/"and".
VERB_BRANCH = re.compile(
    r"(?:^|[.!?]\s*|,\s*|\band\s+|\bthen\s+|\bto\s+|\bplease\s+|\bcould you\s+|\bcan you\s+)"
    r"(?:just\s+|also\s+|now\s+)?(?:fork|branch)\b",
    re.IGNORECASE,
)

#: A source phrase that makes the creation explicit however the verb is inflected ("continue *from*
#: this one", "start again *from* that point", "fork *from* the checkpoint").
SOURCE_MARK = re.compile(r"\b(?:from|off)\s+(?:this|that|here|there|the|its|this one|that one)\b",
                         re.IGNORECASE)

#: Words that name a *new* Reality as the object of the request (§4A, "creates").
BRANCH_VARIANT = re.compile(
    r"\b(?:variant|version|duplicate|copy|counterpart|continuation of this|another one|second one)\b"
    r"|\b(?:new|another|second|different|alternative)\s+(?:variant|version|continuation|"
    r"branch|fork|copy|take)\b"
    r"|\blet\s+both\s+exist\b|\bkeep\s+both\b",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- §4B
#: A position in something the assistant showed, with no operation named: "option 3", "the second
#: one", "number two please", "that one". These are family 1 of §4B even though they contain no
#: pronoun — the reference is a pointer, not an object.
POSITIONAL_REFERENCE = re.compile(
    r"^\s*(?:the\s+)?(?:option|number|choice|one)\s+\d{1,2}\s*(?:please|pls)?\s*[.?!]*\s*$"
    r"|^\s*(?:the\s+)?(?:first|second|third|fourth|fifth|last|other)\s+(?:one|option|choice)\s*"
    r"(?:please|pls)?\s*[.?!]*\s*$"
    r"|^\s*(?:that|these|those|this)\s+(?:one|ones)\s*(?:please|pls)?\s*[.?!]*\s*$"
    r"|^\s*number\s+[a-z0-9]+\s*(?:please|pls)?\s*[.?!]*\s*$",
    re.IGNORECASE,
)

#: A request that is *only* a pointer: the whole utterance is a deictic and nothing else. This is
#: §4B family 1 in its purest form, and it is deliberately a whole-utterance pattern rather than a
#: token-count heuristic — "how do these tow diffre" and "frok from this one" also have few content
#: words, and both name an operation.
BARE_POINTER = re.compile(
    r"^\s*(?:about|and|so|yeah|ok|okay)\s*,?\s*"
    r"(?:that|this|those|these|them|it|its|they|the ones|the one|the earlier (?:one|ones)|"
    r"the (?:first|second|third|last) (?:one|ones)|those two|these two|them both|both of them|"
    r"all of them)"
    r"(?:\s+(?:two|three|ones|one|both))?\s*(?:please|pls|then|now)?\s*[.?!]*\s*$",
    re.IGNORECASE,
)

#: The user handing the decision back without content: "whatever you think", "your call",
#: "you decide", "I'll go with whatever you suggest". §4B family 3.
DEFERENCE = re.compile(
    r"\bwhatever you (?:think|suggest|prefer|recommend|say|choose)\b"
    r"|\bwhatever seems (?:better|best|right)\b"
    r"|\byou (?:decide|choose|pick|tell me|call it)\b"
    r"|\byour (?:call|choice|pick|decision)\b"
    r"|\bup to you\b"
    r"|\bi'?ll go with whatever\b"
    r"|\bi'?m not sure\b|\bnot sure what i want\b|\bthoughts\?\s*$",
    re.IGNORECASE,
)

#: A vague imperative whose object is "the thing": §4B family 2, "missing operation".
VAGUE_THING = re.compile(
    r"\b(?:the|that|this)\s+(?:thing|stuff)\b|\bthe usual\b|\bdo your thing\b"
    r"|\bdo (?:that|this)\b|\bsame as last time\b",
    re.IGNORECASE,
)

#: Two candidate operations offered with no decision between them: "whatever seems better, inspect or
#: explain". Distinct from `AMBIGUOUS_CHOICE` (which needs the user to say "either"/"not sure") — here
#: the disjunction itself is the ambiguity.
UNRESOLVED_DISJUNCTION = re.compile(
    r"(?:\b(?:inspect|explain|compare|branch|fork|continue|switch|open|show)\b[^.!?]{0,32}\bor\b"
    r"[^.!?]{0,32}\b(?:inspect|explain|compare|branch|fork|continue|switch|open|show)\b"
    r"|\bwhatever\s+(?:seems|you)\b)"
    # …and the user has to *say* they have not decided. Two operations joined by "or" without a
    # deference marker is a request for either (a legitimate `multi_step`), not an ambiguity.
    r"[^.!?]*\b(?:whatever|either|whichever|whether|not sure|up to you|no idea)\b"
    r"|\bwhatever\s+(?:seems|you)\b",
    re.IGNORECASE,
)

#: "keep this view", "stay where you are": a request to *not* move, which contradicts a view switch
#: in the same breath (§4B family 3, self-contradiction).
VIEW_HOLD = re.compile(
    r"\bkeep (?:this|the current) view\b|\bstay (?:where you are|here|put)\b"
    r"|\bdon'?t move\b|\bwithout (?:moving|switching|leaving)\b",
    re.IGNORECASE,
)

#: A correction of a previous view request: "i said explore, not graph", "not the graph, explore".
VIEW_CORRECTION = re.compile(
    r"\bi said\s+\w+\s*,?\s*not\s+\w+"
    r"|\bnot\s+(?:the\s+)?(?:graph|chat|explore|compare)\b[,;]?\s*(?:but\s+)?(?:the\s+)?"
    r"(?:graph|chat|explore|compare)\b",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- §4D
#: Navigation of what was generated, asked as provenance rather than as a tree ("where did each of
#: these come from"). §2 gives `explore_generation` to questions about *structure*.
PROVENANCE = re.compile(
    r"\bwhere did (?:each|these|those|they|it|this)\b[^?.!]{0,24}\bcome from\b"
    r"|\bwhere do (?:these|those|they)\b[^?.!]{0,24}\bcome from\b"
    r"|\b(?:ancestry|lineage|family tree|descends? from|descending from|paths? from|"
    r"what paths exist)\b",
    re.IGNORECASE,
)

#: A request for a *reason* about execution, in the shape "how does X work" / "why does it say X" /
#: "what does X mean". The record itself ("show me its runtime") is `inspect_reality` and is not this.
EXPLAIN_SHAPE = re.compile(
    r"\bhow (?:does|do|is|are|was|were)\b[^?.!]{0,64}\b(?:work|working|computed|counted|decided|"
    r"determined|measured|chosen|reused|stored|recorded)\b"
    r"|\bwhat does\b[^?.!]{0,48}\bmean\b"
    r"|\bwhy (?:did|does|was|were|is|are)\b"
    # A bare "why" is only a reason request when the rest of the sentence is about execution; the
    # caller pairs this with `RUNTIME_VOCAB`, so "why it happened" counts and "why is the sky blue"
    # does not.
    r"|\bwhy\b"
    r"|\bwhat is the difference\b",
    re.IGNORECASE,
)

#: The "less of this, more of that" shape of a style request (§2 `request_intervention`). v2 read
#: "more numbers" as `continue_chat` because "more" is a continuation cue.
INTERVENTION_FORM = re.compile(
    r"\bless\b[^.!?]{0,40}\bmore\b"
    r"|\bmore\s+(?:numbers|precision|detail|depth|structure|rigour|rigor|signal)\b"
    r"|\bless\s+(?:hand\s?waving|fluff|padding|preamble|chattiness|chatter)\b"
    r"|\bno\s+(?:preamble|fluff|padding)\b",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- off-topic vocabulary
#: Requests that are not NOEMA operations at all. Kept as one pattern because they share one answer,
#: and checked only when the request names no product object — "show me the branch that came from the
#: weather data" is a product request that happens to contain "weather".
OFF_TOPIC = re.compile(
    r"\b(?:weather|forecast|temperature|how (?:hot|cold)|rain|raining|humidity)\b"
    r"|\btranslat\w*\b|\bhow do you say\b"
    r"|\b(?:solve|equation|arithmetic|divided by|multiplied by|square root)\b|\d+\s*[+\-*/]\s*\d+"
    r"|\b(?:book me|hotel|flight|train to|cab to|price of)\b"
    r"|\b(?:poem|joke|song|lyrics|haiku|cover letter|blog post|headline|press release|"
    r"conference talk|slide deck|talk on)\b"
    r"|\b(?:python|javascript|rust|docker|linked list|regex|closure|kubernetes)\b"
    r"|\b(?:prime numbers|interest rate|exchange rate)\b",
    re.IGNORECASE,
)

#: A social turn: greeting, thanks, or farewell. `other`, because no question makes it a request.
SOCIAL_TURN = re.compile(
    r"^\s*(?:hi|hey|hello|yo|sup|good (?:morning|afternoon|evening|night)|how are you|how'?s it going|"
    r"thanks|thank you|cheers|ta|lol|nice one|talk later|bye|goodbye|see you)\b"
    r"[\s,.!]*(?:how are you|thanks|thank you|cheers|talk later|talk soon|bye|goodbye|see you)?"
    r"[\s,.!]*$",
    re.IGNORECASE,
)


__all__ = [
    "BARE_POINTER",
    "BETTER",
    "BRANCH_VARIANT",
    "CANDIDATE_PLURALITY",
    "COMPARATIVE_MARKERS",
    "DEFERENCE",
    "EXPLAIN_SHAPE",
    "INTERVENTION_FORM",
    "LEXICON_V3_VERSION",
    "NOUN_BRANCH",
    "OFF_TOPIC",
    "POSITIONAL_REFERENCE",
    "PROVENANCE",
    "SEED_CUES_V3",
    "SOCIAL_TURN",
    "SOURCE_MARK",
    "UNRESOLVED_DISJUNCTION",
    "VAGUE_THING",
    "VERB_BRANCH",
    "VIEW_CORRECTION",
    "VIEW_HOLD",
]
