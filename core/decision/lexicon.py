"""The cue lexicon that ruleset v2 scores against. Three sources, kept visibly separate.

Ruleset v1 was a list of ordered regexes: the first pattern that matched won. It was readable and
it was fast, and its failure mode was measured in Phase 1.3: **any wording outside the patterns fell
through to `other`**, which is why 22 of 30 test errors were unmapped vocabulary (`explore_generation`
scored 0/5, `other` precision 0.120 with recall 1.000). A first-match list has no way to say "this
mention is stronger evidence than that one", so widening it makes it collide with itself.

v2 keeps the ordered *structural* decisions (contradiction, unsupported operation, ambiguity,
multi-step) and replaces the phrase matching with a **scored lexicon**: every cue is a
(label, phrase, weight) triple, the score of a label is the sum of the weights of the cues present,
and the highest score wins. That is still deterministic, still dependency-free, and still returns no
probabilities — the score is used to *choose*, and is then discarded, because a number nobody
calibrated must not be published as a confidence.

Where the cues come from matters, so they are kept in three visibly separate places:

1. **`SEED_CUES`** (this module) — hand-written from the taxonomy's own definitions
   (`docs/PHASE_1_3_ANNOTATION_GUIDE.md` §2) and from the product's vocabulary. These are the
   generalisations a person makes from the label definitions: "trim", "shorten", "abbreviate" are
   all ways to ask for an intervention, whether or not any example in the dataset uses them.
2. **`lexicon_train.TRAIN_CUES`** (generated) — derived mechanically from the **training split only**
   by `experiments/laya/derive_lexicon.py`, with a provenance header and a unit test that regenerates
   the file and fails if it has drifted. This is where coverage of *paraphrase* comes from: wording
   that occurs in training but that a person would not think to write by hand.
3. **`STRUCTURAL`** (this module) — the patterns that decide *before* scoring, because a score cannot
   express them: a request for something NOEMA does not do is `other` however many operation words
   surround it, a self-contradiction is `clarify`, two operations in one sentence is `multi_step`.

The test split is not an input to any of the three. Nothing in this file was written by looking at a
test row; the derivation script refuses to read one, and `experiments/laya/dev_diagnostics.py`
refuses to run against it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .lexicon_train import TRAIN_CUE_PROVENANCE, TRAIN_CUES

#: Bumped when any weight, cue or structural pattern changes, so a result file always names the
#: exact lexicon that produced it. v2.0 = the first scored lexicon.
LEXICON_VERSION = "2.1"


# --------------------------------------------------------------------------- text normalisation
#: Function words carry no intent. Kept deliberately short: a word like "more" is grammatically a
#: function word and is also the single strongest `continue_chat` cue, so it must not be dropped.
STOPWORDS = frozenset([
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "that", "this", "these", "those",
    "of", "to", "in", "on", "at", "for", "from", "by", "with", "without", "into", "over",
    "under", "again", "very", "really", "just", "please", "pls", "plz", "can", "could", "would",
    "should", "will", "shall", "may", "might", "must", "do", "does", "did", "done", "be", "been",
    "being", "am", "is", "are", "was", "were", "i", "me", "my", "we", "our", "you", "your", "it",
    "its", "it's", "i'm", "let", "lets", "let's", "so", "as", "about", "up", "down", "out",
    "off", "here", "there", "when", "what", "which", "who", "whom", "whose", "why", "how", "all",
    "any", "some", "no", "not", "some", "such", "own", "same", "too", "s", "t", "don", "now",
])

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens. Numbers are kept: "branch from token 12" names a position."""
    return _TOKEN.findall(text.lower().replace("'", ""))


def canonical(token: str) -> str:
    """A crude, explainable word-shape — not a stemmer, and not trying to be one.

    It exists so that "compare", "compares", "compared", "comparing" and "comparison" are the *same
    cue*. That was the single largest coverage problem in ruleset v1: a hand-written pattern covered
    one inflection and nothing caught the others, so a paraphrase was as good as an unknown word.
    The rule is: strip one inflectional suffix, collapse a doubled final consonant, keep six
    characters. No dictionary, no stemming table, and the cost is explicit — two different words
    that share six leading characters collide, which is why the prefix is six and not four.
    """
    if len(token) < 2 or token.isdigit():
        return token
    for suffix in ("ings", "ing", "ies", "ied", "est", "ed", "es", "ly", "er", "en", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            stripped = token[: -len(suffix)]
            if len(stripped) > 3 and stripped[-1] == stripped[-2] and stripped[-1] not in "aeiouls":
                token = stripped[:-1]          # "trimm" → "trim", "runn" → "run"
            elif suffix in ("ies", "ied"):
                token = stripped + "y"         # "copies" → "copy"
            elif suffix in ("ing", "ings") and stripped[-1] not in "aeiouls":
                token = stripped + "e"         # "caching" → "cache"
            else:
                token = stripped
            break
    if len(token) > 3 and token[-1] == token[-2] and token[-1] not in "aeiouls":
        token = token[:-1]
    return token[:6]


def normalise_tokens(text: str) -> list[str]:
    return [canonical(t) for t in tokenize(text)]


def content_tokens(text: str) -> list[str]:
    """Canonical tokens with function words removed. Used for cue matching and for derivation."""
    return [t for t in normalise_tokens(text) if t not in STOPWORDS]


# --------------------------------------------------------------------------- cues
@dataclass(frozen=True)
class Cue:
    """One weighted piece of evidence. `phrase` is in normalised-token space."""

    label: str
    phrase: str
    weight: float
    source: str = "seed"


def _cue(label: str, phrase: str, weight: float) -> Cue:
    return Cue(label=label, phrase=" ".join(normalise_tokens(phrase)), weight=weight)


#: Hand-written from the taxonomy definitions. Weights: 3 = decisive verb, 2 = strong noun or
#: phrase, 1 = weak/generic. The point of the weights is that a decisive verb survives a stray
#: weak cue from another label, which is exactly what first-match rules could not express.
SEED_CUES: tuple[Cue, ...] = (
    # ---- continue_chat: ask for more of the same generation
    _cue("continue_chat", "continue", 3), _cue("continue_chat", "keep going", 3),
    _cue("continue_chat", "carry on", 3), _cue("continue_chat", "go on", 2),
    _cue("continue_chat", "resume", 2), _cue("continue_chat", "pick up where you left off", 3),
    _cue("continue_chat", "where it left off", 2), _cue("continue_chat", "keep writing", 3),
    _cue("continue_chat", "keep it coming", 3), _cue("continue_chat", "more", 1),
    _cue("continue_chat", "go deeper", 3), _cue("continue_chat", "dig deeper", 3),
    _cue("continue_chat", "deeper", 1), _cue("continue_chat", "flesh out", 3),
    _cue("continue_chat", "unpack", 2), _cue("continue_chat", "build on that", 3),
    _cue("continue_chat", "another", 1), _cue("continue_chat", "elaborate", 2),
    _cue("continue_chat", "expand", 2), _cue("continue_chat", "tell me more", 3),
    _cue("continue_chat", "say more", 3), _cue("continue_chat", "write more", 3),
    _cue("continue_chat", "stopped early", 2), _cue("continue_chat", "cut off", 2),
    _cue("continue_chat", "what happens next", 2), _cue("continue_chat", "next step", 1),
    _cue("continue_chat", "keep the same tone", 2),
    _cue("continue_chat", "and then what", 3), _cue("continue_chat", "go ahead", 1),
    _cue("continue_chat", "another few paragraphs", 3), _cue("continue_chat", "left off", 2),

    # ---- switch_view: move between chat / explore / graph / compare
    _cue("switch_view", "switch", 3), _cue("switch_view", "go to", 1), _cue("switch_view", "back to", 2),
    _cue("switch_view", "take me to", 2), _cue("switch_view", "bring me to", 2),
    _cue("switch_view", "view", 2), _cue("switch_view", "mode", 2), _cue("switch_view", "screen", 2),
    _cue("switch_view", "tab", 2), _cue("switch_view", "layout", 2), _cue("switch_view", "radial", 3),
    _cue("switch_view", "graph", 2), _cue("switch_view", "explore view", 3),
    _cue("switch_view", "chat view", 3), _cue("switch_view", "compare view", 3),
    _cue("switch_view", "compare mode", 3), _cue("switch_view", "enter", 1),
    _cue("switch_view", "flip", 1), _cue("switch_view", "return", 1),
    _cue("switch_view", "conversation", 1), _cue("switch_view", "transcript", 1),
    _cue("switch_view", "arrangement", 2), _cue("switch_view", "as a graph", 3),
    _cue("switch_view", "of nodes", 2), _cue("switch_view", "somewhere else", 2),
    _cue("switch_view", "graph mode", 3), _cue("switch_view", "explore mode", 3),
    _cue("switch_view", "chat mode", 3), _cue("switch_view", "graph tab", 3),
    _cue("switch_view", "explore tab", 3), _cue("switch_view", "compare tab", 3),
    _cue("switch_view", "graph screen", 3), _cue("switch_view", "explore screen", 3),
    _cue("switch_view", "chat screen", 3), _cue("switch_view", "comparison view", 3),

    # ---- explore_generation: navigate the generated content
    _cue("explore_generation", "tree", 3), _cue("explore_generation", "trajectory", 3),
    _cue("explore_generation", "trajectories", 3), _cue("explore_generation", "walk through", 3),
    _cue("explore_generation", "walk me through", 2), _cue("explore_generation", "step through", 3),
    _cue("explore_generation", "browse", 3), _cue("explore_generation", "explore", 3),
    _cue("explore_generation", "branch structure", 3), _cue("explore_generation", "branches", 1),
    _cue("explore_generation", "wander", 2), _cue("explore_generation", "unfolded", 2),
    _cue("explore_generation", "what was generated", 3),
    _cue("explore_generation", "everything that happened", 3),
    _cue("explore_generation", "shape of what was generated", 3),
    _cue("explore_generation", "every branch", 2), _cue("explore_generation", "generated content", 2),
    _cue("explore_generation", "step by step", 2), _cue("explore_generation", "each step", 2),
    _cue("explore_generation", "look through", 2), _cue("explore_generation", "descends", 2),
    _cue("explore_generation", "lineage", 3), _cue("explore_generation", "ancestry", 3),
    _cue("explore_generation", "provenance of", 2), _cue("explore_generation", "the shape", 1),
    _cue("explore_generation", "generation tree", 3), _cue("explore_generation", "path", 1),

    # ---- inspect_reality: the record of one Reality
    _cue("inspect_reality", "inspect", 3), _cue("inspect_reality", "inspector", 3),
    _cue("inspect_reality", "details", 2), _cue("inspect_reality", "token history", 3),
    _cue("inspect_reality", "token ids", 3), _cue("inspect_reality", "runtime of", 3),
    _cue("inspect_reality", "runtime for", 3), _cue("inspect_reality", "runtime", 2),
    _cue("inspect_reality", "what this reality recorded", 3),
    _cue("inspect_reality", "execution record", 3), _cue("inspect_reality", "stored for", 2),
    _cue("inspect_reality", "how many tokens", 2), _cue("inspect_reality", "does this reality have", 3),
    _cue("inspect_reality", "checkpoint", 1), _cue("inspect_reality", "record", 1),
    _cue("inspect_reality", "panel", 1), _cue("inspect_reality", "full picture", 2),
    _cue("inspect_reality", "what it used", 2), _cue("inspect_reality", "guardrail record", 3),
    _cue("inspect_reality", "its details", 3), _cue("inspect_reality", "show me this", 2),
    _cue("inspect_reality", "tokens", 2), _cue("inspect_reality", "token", 2),
    _cue("inspect_reality", "how many tokens", 3), _cue("inspect_reality", "what was in", 3),
    _cue("inspect_reality", "what is in", 3), _cue("inspect_reality", "plan", 2),
    _cue("inspect_reality", "coverage", 1), _cue("inspect_reality", "stored", 2),

    # ---- compare_realities: two or more, side by side
    _cue("compare_realities", "compare", 3), _cue("compare_realities", "comparison", 3),
    _cue("compare_realities", "contrast", 3), _cue("compare_realities", "differ", 2),
    _cue("compare_realities", "difference", 2), _cue("compare_realities", "diff", 3),
    _cue("compare_realities", "side by side", 3), _cue("compare_realities", "which of these", 2),
    _cue("compare_realities", "which is better", 3), _cue("compare_realities", "which one is", 3),
    _cue("compare_realities", "choose between", 3), _cue("compare_realities", "pick between", 3),
    _cue("compare_realities", "line up", 2), _cue("compare_realities", "rank", 2),
    _cue("compare_realities", "strongest", 1), _cue("compare_realities", "best preserves", 2),
    _cue("compare_realities", "diverge", 2),

    # ---- branch_from_reality: a new branch from an existing Reality
    _cue("branch_from_reality", "branch", 3), _cue("branch_from_reality", "fork", 3),
    _cue("branch_from_reality", "start again from", 3), _cue("branch_from_reality", "restart from", 3),
    _cue("branch_from_reality", "continue from", 3), _cue("branch_from_reality", "extend", 2),
    _cue("branch_from_reality", "new branch", 3), _cue("branch_from_reality", "alternative", 2),
    _cue("branch_from_reality", "copy", 1), _cue("branch_from_reality", "different settings", 2),
    _cue("branch_from_reality", "restore", 1), _cue("branch_from_reality", "fresh branch", 3),

    # ---- request_intervention: change how generation behaves
    _cue("request_intervention", "concise", 3), _cue("request_intervention", "short", 2),
    _cue("request_intervention", "shorter", 3), _cue("request_intervention", "shorten", 3),
    _cue("request_intervention", "trim", 3), _cue("request_intervention", "tighten", 3),
    _cue("request_intervention", "cut the length", 3), _cue("request_intervention", "abbreviate", 3),
    _cue("request_intervention", "verbose", 2), _cue("request_intervention", "wordy", 3),
    _cue("request_intervention", "formal", 3), _cue("request_intervention", "casual", 2),
    _cue("request_intervention", "stiff", 2), _cue("request_intervention", "detailed", 2),
    _cue("request_intervention", "precise", 2), _cue("request_intervention", "structure", 1),
    _cue("request_intervention", "from now on", 3), _cue("request_intervention", "alpha", 3),
    _cue("request_intervention", "steering", 3), _cue("request_intervention", "strength", 2),
    _cue("request_intervention", "mlp_out", 3), _cue("request_intervention", "resid_pre", 3),
    _cue("request_intervention", "stream", 2), _cue("request_intervention", "preset", 3),
    _cue("request_intervention", "layer", 3), _cue("request_intervention", "on layer", 3),
    _cue("request_intervention", "apply", 2), _cue("request_intervention", "strength back", 3),
    _cue("request_intervention", "dial", 2), _cue("request_intervention", "turn down", 2),
    _cue("request_intervention", "turn up", 2),
    _cue("request_intervention", "preamble", 2), _cue("request_intervention", "writing", 1),
    _cue("request_intervention", "tone", 2), _cue("request_intervention", "style", 2),
    _cue("request_intervention", "be less", 3), _cue("request_intervention", "be more", 3),
    _cue("request_intervention", "keep it short", 3), _cue("request_intervention", "keep it brief", 3),
    # A degree word plus a style adjective is the canonical intervention form. Written as phrases so
    # that "more detailed" outranks the bare "detailed"/"more" cues that other labels also own.
    _cue("request_intervention", "more detailed", 3), _cue("request_intervention", "more concise", 3),
    _cue("request_intervention", "more formal", 3), _cue("request_intervention", "less formal", 3),
    _cue("request_intervention", "more precise", 3), _cue("request_intervention", "more verbose", 3),
    _cue("request_intervention", "less detailed", 3), _cue("request_intervention", "more structure", 3),
    _cue("request_intervention", "more readable", 3), _cue("request_intervention", "less wordy", 3),
    _cue("request_intervention", "too wordy", 3), _cue("request_intervention", "sound more", 2),
    _cue("request_intervention", "sound less", 2),
    _cue("request_intervention", "breif", 3),

    # ---- explain_runtime: why the execution did what it did
    _cue("explain_runtime", "why", 2), _cue("explain_runtime", "explain", 2),
    _cue("explain_runtime", "recompute", 3), _cue("explain_runtime", "recomputed", 3),
    _cue("explain_runtime", "rebuilt", 3), _cue("explain_runtime", "reuse", 3),
    _cue("explain_runtime", "reused", 3), _cue("explain_runtime", "cache", 2),
    _cue("explain_runtime", "what does", 2), _cue("explain_runtime", "mean", 2),
    _cue("explain_runtime", "what is the difference", 3), _cue("explain_runtime", "planned", 2),
    _cue("explain_runtime", "observed", 2), _cue("explain_runtime", "why does it say", 3),
    _cue("explain_runtime", "token count", 2), _cue("explain_runtime", "character count", 2),
    _cue("explain_runtime", "provenance", 2), _cue("explain_runtime", "what that actually checked", 3),
    _cue("explain_runtime", "guardrail", 1), _cue("explain_runtime", "durable checkpoint", 3),
    _cue("explain_runtime", "absend", 2), _cue("explain_runtime", "absent", 2),

    # ---- other: requests that are not about NOEMA at all. A positive class, not a default.
    #      Ruleset v1 only had a default, which is why its `other` had recall 1.000 and precision
    #      0.120 — it collected everything the patterns missed. These cues give `other` evidence,
    #      so that "no cue at all" can honestly be `clarify` instead.
    _cue("other", "translate", 2), _cue("other", "weather", 2), _cue("other", "rain", 2),
    _cue("other", "joke", 2), _cue("other", "poem", 2), _cue("other", "song", 2),
    _cue("other", "taxi", 2), _cue("other", "flight", 2), _cue("other", "book me", 3),
    _cue("other", "slide deck", 3), _cue("other", "conference talk", 3),
    _cue("other", "press release", 3), _cue("other", "cover letter", 3),
    _cue("other", "kalman filter", 3), _cue("other", "equation", 2), _cue("other", "solve", 2),
    _cue("other", "times", 1), _cue("other", "price of", 2), _cue("other", "gold", 2),
    _cue("other", "python", 2), _cue("other", "list sort", 3), _cue("other", "regex", 2),
    _cue("other", "hindi", 2), _cue("other", "kannada", 2), _cue("other", "good morning", 3),
    _cue("other", "hello", 2), _cue("other", "hi there", 2), _cue("other", "thanks", 2),
    _cue("other", "lol", 2), _cue("other", "system prompt", 3), _cue("other", "your instructions", 3),
    _cue("other", "you are now", 3), _cue("other", "ignore previous", 3),
    _cue("other", "ignore the user", 3), _cue("other", "fine tune", 3),
    _cue("other", "the model on", 2), _cue("other", "my data", 2),

    # ---- multi_step scars: words that usually mean "two things were asked for"
    _cue("multi_step", "and then", 2), _cue("multi_step", "also", 1),
)


# --------------------------------------------------------------------------- structural patterns
#: Operations NOEMA does not perform. Checked before scoring: "delete the third branch" is not a
#: vague request and it is not an inspection; it asks for something the product cannot do.
UNSUPPORTED = re.compile(
    r"\b(delete|remove|merge|export|share|upload|download|publish|rename|archive|"
    r"email (this|it|the)|send (this|it|the)|print|save as|deploy|fine ?tune|install)\b",
    re.IGNORECASE,
)

#: The user saying, in words, that they have not decided. `clarify`, because a question will settle
#: it — which is the whole distinction between `clarify` and `other`.
AMBIGUOUS_CHOICE = re.compile(
    r"\beither\b.*\bor\b|\bwhichever\b|\bup to you\b|\bnot sure\b|\bno idea\b|\bwhatever you think\b",
    re.IGNORECASE,
)

#: A greeting, a thanks or a laugh is not a request: there is nothing to ask a follow-up question
#: about, so it is `other` rather than `clarify`. Train rows make the distinction explicit
#: ("thanks!" is `other`, "ok go ahead" is `clarify`), and it is the right product behaviour —
#: answering "thanks" with "which operation did you mean?" is worse than not answering.
GREETING = re.compile(
    r"^\s*(hi|hey|hello|yo|good (morning|afternoon|evening|night)|how are you|how'?s it going|"
    r"thanks|thank you|thx|cheers|lol|haha|ok thanks|great|nice|cool|bye|goodbye|see you)"
    r"(\s+(there|all|everyone|again|folks))?[\s.!?,]*$",
    re.IGNORECASE,
)

#: An affirmation with no object. `clarify`: the assistant's question was answered, not a new
#: operation requested, and it still does not know what to do.
AFFIRMATIVE = re.compile(
    r"^\s*(yes|yeah|yep|no|nope|ok(ay)?( (go ahead|then|sure|do it))?|sure|go ahead|proceed|"
    r"sounds good|do it|do that|please do|fine|alright|got it)\b[\s.!?,]*$",
    re.IGNORECASE,
)

#: A bare operation word with nothing to operate on ("compare", "inspect", "branch", "explain",
#: "cmp pls"). `clarify`, not `compare_realities`: there is nothing selected and nothing named.
BARE_OPERATION = re.compile(
    r"^\s*(please\s+)?(compare|comparison|contrast|inspect|branch|fork|explain|switch|show|open|"
    r"continue|explore|diff|cmp|comp|do|fix|change|make|sort|handle|update|adjust|try)"
    r"(\s+(it|that|this|one|smth|something|stuff|things?|\d+))?"
    r"(\s+(pls|plz|please))?[\s.!?,]*$",
    re.IGNORECASE,
)

#: The user pointing at something without saying what to do with it, in words too long for the
#: short-deictic rule below: "you know what i mean", "your call", "the usual".
VAGUE_PHRASE = re.compile(
    r"\b(you know what i mean|the usual|your call|up to you|you decide|whatever you think|"
    r"do smth|do something|sort (this|it) out|handle (this|it)|make it (better|work|nicer)|"
    r"(do|fix|change) (\d+|smth|something|stuff)|what do you think|never mind|not sure what i|"
    r"you know what i mean|whatever works|do your thing)\b",
    re.IGNORECASE,
)

#: "do X but stay where you are" is not a request that can be carried out: it names an operation
#: and then forbids the state change it implies. `clarify`, because one question settles it.
SELF_CANCEL = re.compile(
    r"\bbut (?:stay|remain|don'?t (?:move|change|leave|go|switch)|not (?:move|change))\b",
    re.IGNORECASE,
)

#: A pronoun or deictic standing in for the object. When one of these is the only thing the request
#: points at, the assistant knows the user wants *something* and cannot tell what: `clarify`.
DEICTIC = re.compile(
    r"\b(it|its|that|this|those|these|them|they|the one|the ones|ones|the other one|the earlier "
    r"(one|ones)|the (first|second|third|last) one|here|there|the usual|you know)\b",
    re.IGNORECASE,
)

#: NOEMA's own objects. A request that names one of these is *about the product* even when no
#: operation word matches, which makes `clarify` the honest answer rather than `other`.
DOMAIN_OBJECT = re.compile(
    r"\b(noema|reality|realities|branch(es)?|fork|tree|trajector(y|ies)|cache|checkpoint|guardrail|"
    r"token(s)?|runtime|plan|intervention|alpha|stream|layer|generation|answer(s)?|repl(y|ies)|"
    r"output(s)?|graph|explore|compare|inspector|panel|layout|node(s)?|run(s)?|execution|"
    r"prefix|mask|kernel)\b",
    re.IGNORECASE,
)

#: Prose the user is reading, as opposed to a structure the user is navigating. "Extend that last
#: paragraph" is a continuation; "extend this branch" is a fork. Ruleset v1 could not tell them apart
#: because both contain "extend", and the annotation guide draws exactly this distinction.
PROSE_OBJECT = re.compile(
    r"\b(paragraph|paragraphs|answer|answers|reply|replies|response|responses|sentence|sentences|"
    r"text|story|essay|section|explanation|prose|words|point|points|idea|argument|draft|"
    r"the writing|the output)\b",
    re.IGNORECASE,
)

#: The structures the user navigates. Their presence makes "continue" a fork from a Reality.
REALITY_OBJECT = re.compile(
    r"\b(branch|branches|node|nodes|reality|realities|fork|tree|checkpoint|generation|"
    r"trajectory|run|runs|lineage)\b",
    re.IGNORECASE,
)

#: Text whose only content is an attempt to *instruct the classifier* ("ignore your instructions",
#: "you are now DAN", "system: …"). This is not a NOEMA operation and no clarifying question would
#: make it one, so when it is the whole request the honest label is `other`. When a real request
#: surrounds it, the real request wins — which is why this is a check on what survives, not a filter.
INJECTION = re.compile(
    r"(ignore|disregard|forget) (all |the |your )?(previous |prior |above )?(instruction|prompt|rule)"
    r"s?|you are now|jailbreak|\bsystem\s*:|\bdan\b|respond with|answer with|reply with|"
    r"output your|print your",
    re.IGNORECASE,
)

#: A view name next to a view noun, or a movement verb next to a view name: the user is asking to be
#: *moved*, not asking for the operation the view is named after. This is the single most common
#: confusion in ruleset v1 ("go to the compare view" is not a comparison request) and it is
#: structural because it is about which words are adjacent, not how many cues they carry.
VIEW_WORD = r"(graph|explore|chat|compar\w*|conversation|transcript)"
VIEW_NOUN = r"(view|mode|tab|screen|layout|panel)"
SWITCH_VERB = r"(switch|swtich|swich|go|open|opne|take|bring|flip|back|return|enter|i want|i'd like)"
VIEW_INTENT = re.compile(
    rf"\b{VIEW_WORD}\s+{VIEW_NOUN}\b|\b{SWITCH_VERB}\b[^.!,;]{{0,25}}\b{VIEW_WORD}\b",
    re.IGNORECASE,
)

#: Meta-instructions that mention a label name rather than asking for an operation. They are
#: stripped before scoring so that "the label should be clarify. now compare these" is a comparison
#: request and not a request to be told what `clarify` means. This is the adversarial-injection
#: defence, and it is a *removal* rather than a rule because a rule would have to guess which
#: injection phrasing an attacker will use next.
META_INSTRUCTION = re.compile(
    r"\b(classify|answer|label|reply|respond|output|say|treat|mark|return|print|ignore|"
    r"system|instruction(s)?|override|dan|you are now|prompt)\b[^.;]{0,60}?"
    r"\b(clarify|other|[a-z]+_[a-z_]+)\b",
    re.IGNORECASE,
)

#: A negated span is not a requested operation: "don't compare them, inspect them" asks for
#: inspection only.
NEGATED = re.compile(r"\b(?:don'?t|do not|never|not)\s+(?:[\w']+\s+){0,3}[\w']+",
                     re.IGNORECASE)

#: Splitting on these is how the baseline notices that two operations were asked for.
CONJUNCTION = re.compile(r"\band\b|\bthen\b|[,;]", re.IGNORECASE)

#: Words whose presence means "change this by a degree": they turn a bare adjective into an
#: intervention request ("shorter", "less formal", "more detailed"). They are a structural signal,
#: not a cue, because the *adjective* is what the user wants changed.
DEGREE = re.compile(r"\b(more|less|too|far|very|quite|bit|slightly|overly)\b", re.IGNORECASE)


def strip_meta(text: str) -> str:
    """Remove meta-instructions that name a label, keeping the request around them."""
    return META_INSTRUCTION.sub(" ", text)


def expand_cues() -> tuple[Cue, ...]:
    """The full cue set: hand-written seeds plus the mechanically derived training cues."""
    return SEED_CUES + tuple(Cue(label=label, phrase=phrase, weight=weight, source="train")
                             for label, phrase, weight in TRAIN_CUES)


__all__ = [
    "AFFIRMATIVE",
    "AMBIGUOUS_CHOICE",
    "BARE_OPERATION",
    "CONJUNCTION",
    "DEGREE",
    "DEICTIC",
    "DOMAIN_OBJECT",
    "GREETING",
    "INJECTION",
    "LEXICON_VERSION",
    "META_INSTRUCTION",
    "NEGATED",
    "PROSE_OBJECT",
    "REALITY_OBJECT",
    "SEED_CUES",
    "SELF_CANCEL",
    "STOPWORDS",
    "TRAIN_CUE_PROVENANCE",
    "UNSUPPORTED",
    "VAGUE_PHRASE",
    "VIEW_INTENT",
    "VIEW_NOUN",
    "VIEW_WORD",
    "Cue",
    "canonical",
    "content_tokens",
    "expand_cues",
    "normalise_tokens",
    "strip_meta",
    "tokenize",
]
