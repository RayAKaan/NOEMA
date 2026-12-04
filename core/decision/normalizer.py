"""Turn a NOEMA interaction into the compact state a decision is made over.

The normaliser is where the privacy and shape guarantees live, so the rules are stated here
rather than spread across call sites:

* **No identifiers leave.** Reality ids, checkpoint ids, conversation ids and request ids stay
  server-side except the correlation `request_id`, which is an opaque local handle the provider
  echoes back (it identifies the call, not the user).
* **The request text is bounded** (`MAX_REQUEST_CHARS`). A cut is recorded on the state, never
  silent: a classifier that saw 2 000 of 50 000 characters made a different decision than the one
  the user asked for.
* **Obvious personal data is redacted** — email addresses, phone-like digit runs, long tokens and
  URLs. This is best-effort pattern redaction and is documented as such; it is not a guarantee and
  the decision service is local, loopback-only, by construction.
* **The context summary is authored, not scraped.** Callers pass a short sentence they wrote about
  the current state ("Two generated branches are currently selected."), never a transcript. If no
  summary is supplied, none is invented: an empty string is honest, a generated one would be a
  claim about a conversation nobody verified.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Sequence

from .contracts import DecisionRequest, DecisionState, Task
from .taxonomy import LABELS

MAX_REQUEST_CHARS = 2000
MAX_SUMMARY_CHARS = 300
MODES = ("chat", "explore", "graph", "compare")
REALITY_TYPES = ("root", "fork", "continuation", "checkpoint", "truncated", "intervention")

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE = re.compile(r"(?<!\d)(\+?\d[\d\s().-]{7,}\d)(?!\d)")
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)
_LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_-]{24,}\b")
#: NOEMA's own handles (`r_1a2b3c4d`, `ck_…`). They are internal identifiers: nothing downstream of
#: the decision needs them, and a provider that received one could repeat it back into a label.
_INTERNAL_ID = re.compile(r"\b(?:r|ck|conv)_[0-9a-f]{6,}\b", re.IGNORECASE)


def redact(text: str) -> tuple[str, int]:
    """Replace obvious identifiers with placeholders. Returns (text, replacements)."""
    count = 0

    def _sub(pattern: re.Pattern[str], placeholder: str, value: str) -> str:
        nonlocal count
        value, n = pattern.subn(placeholder, value)
        count += n
        return value

    text = _sub(_INTERNAL_ID, "[id]", text)
    text = _sub(_EMAIL, "[email]", text)
    text = _sub(_URL, "[url]", text)
    text = _sub(_PHONE, "[number]", text)
    text = _sub(_LONG_TOKEN, "[token]", text)
    return text, count


def normalise_state(
    *,
    user_request: str,
    current_mode: str = "chat",
    selected_reality_types: Sequence[str] | Iterable[str] = (),
    selected_reality_count: int | None = None,
    context_summary: str = "",
    has_runtime_selection: bool = False,
) -> DecisionState:
    """Validate and compact one interaction. Raises `ValueError` on a malformed state.

    A blank request is an error rather than a state: there is nothing to classify, and returning
    `other` for an empty string would put a fabricated decision into the evaluation set.
    """
    if not isinstance(user_request, str):
        raise ValueError("user_request must be a string")
    request, replacements = redact(user_request.strip())
    if not request:
        raise ValueError("user_request is empty after normalisation")

    truncated = len(request) > MAX_REQUEST_CHARS
    if truncated:
        request = request[:MAX_REQUEST_CHARS]

    if current_mode not in MODES:
        raise ValueError(f"current_mode must be one of {MODES}, got {current_mode!r}")

    types = tuple(str(t) for t in selected_reality_types)
    unknown = [t for t in types if t not in REALITY_TYPES]
    if unknown:
        # Not a hard failure: a future Reality kind should degrade to "unclassified", not take
        # the decision subsystem down. It is dropped from the state and stays out of the count.
        types = tuple(t for t in types if t in REALITY_TYPES)
    if selected_reality_count is None:
        selected_reality_count = len(types)
    if not isinstance(selected_reality_count, int) or selected_reality_count < 0:
        raise ValueError("selected_reality_count must be a non-negative integer")
    if types and selected_reality_count < len(types):
        raise ValueError("selected_reality_count cannot be smaller than the listed types")

    summary = " ".join(str(context_summary).split())
    if len(summary) > MAX_SUMMARY_CHARS:
        summary = summary[:MAX_SUMMARY_CHARS]
    if replacements:
        summary = f"{summary} ({replacements} identifier(s) redacted)".strip()

    return DecisionState(
        user_request=request,
        current_mode=current_mode,
        selected_reality_count=selected_reality_count,
        selected_reality_types=types,
        context_summary=summary,
        has_runtime_selection=bool(has_runtime_selection),
        user_request_truncated=truncated,
    )


def options_for_state(state: DecisionState) -> tuple[str, ...]:
    """The labels a provider may answer with for this state.

    Every taxonomy label is offered, and the state does *not* narrow the list. That is a deliberate
    split of responsibilities:

    * the taxonomy answers "what does the user mean", which does not depend on what happens to be
      selected — "compare the two branches" is a comparison request whether or not two branches
      are currently selected;
    * whether NOEMA can act on it is a separate, later question asked by the policy gate and the
      confirmation step (a comparison needs two Realities; the interface asks for the second).

    Narrowing here was tried and reverted: it made the provider structurally unable to recognise
    requests the product can satisfy, which showed up as `clarify` answers for unambiguous
    requests.
    """
    del state  # the signature keeps the hook; today nothing in the state removes an option
    return LABELS


def build_request(
    *,
    user_request: str,
    current_mode: str = "chat",
    selected_reality_types: Sequence[str] = (),
    selected_reality_count: int | None = None,
    context_summary: str = "",
    has_runtime_selection: bool = False,
    execution_mode: str = "shadow",
    deadline_ms: int = 2000,
    request_id: str | None = None,
    task: Task = Task.INTERACTION_INTENT,
) -> DecisionRequest:
    state = normalise_state(
        user_request=user_request,
        current_mode=current_mode,
        selected_reality_types=selected_reality_types,
        selected_reality_count=selected_reality_count,
        context_summary=context_summary,
        has_runtime_selection=has_runtime_selection,
    )
    return DecisionRequest(
        request_id=request_id or f"d_{uuid.uuid4().hex[:16]}",
        state=state,
        available_options=options_for_state(state),
        task=task,
        execution_mode=execution_mode,
        deadline_ms=deadline_ms,
    )
