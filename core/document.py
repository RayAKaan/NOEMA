"""The manuscript: a document made of segments, each with an honest authorship.

NOEMA's writing surface is not a chat transcript and not a single opaque text blob. It is a
document whose every segment says where it came from, because that is what decides which
operations are legitimate on it:

``generated``  text the engine produced. It carries the Reality it came from and the exact
               token span inside that Reality's stored sequence, so a selection inside it can
               be checked against the server's ids.
``user``       text a person typed. No model produced it, so there is no token span and no
               exact continuation to offer.
``edited``     a generated segment that a person then changed. The origin Reality is still
               recorded — the text *descended* from it — but the exact span is **dropped**,
               because the characters no longer correspond to the model's tokens. Keeping the
               span would let the interface offer an exact continuation from text the model
               never produced.

That last transition is the whole point of this module. Everything else is bookkeeping; the
rule "editing generated text destroys its exact-token provenance, and the record says so" is the
property the rest of the product depends on.

The document is revisioned. Every operation bumps ``revision`` and appends one entry to
``history`` holding the digest of the document at that point, so a later reader can tell that a
segment was edited rather than generated, and an export can carry the provenance with it.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

__all__ = [
    "KIND_EDITED",
    "KIND_GENERATED",
    "KIND_USER",
    "SCHEMA",
    "DocumentError",
    "append_generated",
    "append_user",
    "digest_of",
    "edit_segment",
    "export_text",
    "new_document",
    "remove_segment",
    "summary_of",
]

SCHEMA = "noema.document/1"

KIND_USER = "user"
KIND_GENERATED = "generated"
KIND_EDITED = "edited"

#: How many past revisions are kept. A document is small; a runaway history is not.
HISTORY_LIMIT = 50


class DocumentError(ValueError):
    """A refused document operation, with a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _segment_id() -> str:
    return f"seg-{uuid.uuid4().hex[:12]}"


def digest_of(document: dict[str, Any]) -> str:
    """A digest of the document's *content*, independent of its history or timestamps."""
    payload = {
        "document_id": document.get("document_id"),
        "revision": document.get("revision"),
        "segments": [
            {key: segment.get(key) for key in ("id", "kind", "text", "reality_id", "token_span",
                                               "exact_tokens")}
            for segment in document.get("segments", ())
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def new_document(*, document_id: str | None = None, conversation_id: str, title: str = "",
                 now: float) -> dict[str, Any]:
    if not conversation_id:
        raise DocumentError("DOCUMENT_NO_CONVERSATION",
                            "a document must belong to a conversation")
    return {
        "schema": SCHEMA,
        "document_id": document_id or f"doc-{uuid.uuid4().hex[:12]}",
        "conversation_id": conversation_id,
        "title": title or "Untitled",
        "created_at": float(now),
        "updated_at": float(now),
        "revision": 0,
        "segments": [],
        "history": [],
    }


def _copy(document: dict[str, Any]) -> dict[str, Any]:
    clone: dict[str, Any] = json.loads(json.dumps(document))
    clone["segments"] = list(clone.get("segments") or [])
    clone["history"] = list(clone.get("history") or [])
    return clone


def _commit(document: dict[str, Any], *, op: str, now: float, segment_id: str | None = None,
            detail: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bump the revision and record what happened. Returns the same object."""
    document["revision"] = int(document.get("revision", 0)) + 1
    document["updated_at"] = float(now)
    entry = {
        "revision": document["revision"],
        "at": float(now),
        "op": op,
        "segment_id": segment_id,
        "digest": digest_of(document),
    }
    if detail:
        entry.update(detail)
    document.setdefault("history", []).append(entry)
    if len(document["history"]) > HISTORY_LIMIT:
        document["history"] = document["history"][-HISTORY_LIMIT:]
    return document


def append_user(document: dict[str, Any], text: str, *, now: float,
                segment_id: str | None = None) -> dict[str, Any]:
    """Append text a person wrote.

    User text has no model tokens behind it, so it carries ``exact_tokens: False`` and no span.
    An (empty) append is refused rather than stored: an empty segment is a rendering problem
    pretending to be a document problem.
    """
    if not isinstance(text, str) or not text.strip():
        raise DocumentError("DOCUMENT_EMPTY_SEGMENT", "refusing to append an empty segment")
    clone = _copy(document)
    new_id = segment_id or _segment_id()
    segment = {
        "id": new_id,
        "kind": KIND_USER,
        "text": text,
        "reality_id": None,
        "token_span": None,
        "exact_tokens": False,
        "created_at": float(now),
        "edited_at": None,
    }
    clone["segments"] = [*list(clone["segments"]), segment]
    return _commit(clone, op="append_user", now=now, segment_id=new_id)


def append_generated(document: dict[str, Any], reality: Any, *, now: float,
                     segment_id: str | None = None) -> dict[str, Any]:
    """Append a Reality's own text, with the exact span it occupies in that Reality's sequence.

    The text is taken from the Reality — never from the caller — so a document cannot claim a
    span that the tokens do not cover. A Reality that is still executing (or was rejected) is
    refused with its own code instead of being shown as an empty paragraph.

    A guardrail-stopped run is `paused`, which is a *terminal* state with a complete, exact
    token history (`docs/REALITY_STATE_SPEC.md`: a paused greedy run is continuable). Its
    partial output is real generated text with real token ids, so it is kept like a completed
    run. Refusing it used to strand the ordinary case: the fake provider trips the repetition
    guard, the run pauses, and the manuscript never gains the text the user can see on the card.
    """
    text = getattr(reality, "text", None)
    state = getattr(getattr(reality, "state", None), "value", None)
    reality_id = getattr(reality, "reality_id", None)
    if not reality_id:
        raise DocumentError("DOCUMENT_NO_REALITY", "a generated segment needs a Reality")
    if state not in ("completed", "paused"):
        raise DocumentError(
            "DOCUMENT_REALITY_NOT_COMPLETED",
            f"Reality {reality_id} is {state!r}; only a finished run has text to keep")
    if not isinstance(text, str) or not text:
        raise DocumentError(
            "DOCUMENT_REALITY_NO_TEXT",
            f"Reality {reality_id} stores no decoded text; there is nothing to append")

    history = getattr(reality, "token_history", None)
    generated = list(getattr(history, "generated_ids", ()) or ())
    base = int(getattr(reality, "prompt_len", 0) or 0)

    clone = _copy(document)
    new_id = segment_id or _segment_id()
    segment = {
        "id": new_id,
        "kind": KIND_GENERATED,
        "text": text,
        "reality_id": reality_id,
        "token_span": {"start": base, "end": base + len(generated)} if generated else None,
        "exact_tokens": bool(generated),
        "created_at": float(now),
        "edited_at": None,
    }
    clone["segments"] = [*list(clone["segments"]), segment]
    return _commit(clone, op="append_generated", now=now, segment_id=new_id)


def _find(document: dict[str, Any], segment_id: str) -> int:
    for index, segment in enumerate(document.get("segments", ())):
        if segment.get("id") == segment_id:
            return index
    raise DocumentError("DOCUMENT_NO_SEGMENT", f"unknown segment {segment_id}")


def edit_segment(document: dict[str, Any], segment_id: str, text: str, *,
                 now: float) -> dict[str, Any]:
    """Replace a segment's text, and re-label its authorship honestly.

    * editing a ``generated`` segment turns it into ``edited`` and **drops its token span**,
      while remembering the span and the exact characters it had;
    * typing the original characters back restores ``generated`` and the span, because the text
      really is the model's again — that is the one case where a person's keystroke can
      legitimately give provenance back;
    * editing ``user`` or ``edited`` text keeps the label it already had.
    """
    if not isinstance(text, str):
        raise DocumentError("DOCUMENT_BAD_TEXT", "segment text must be a string")
    clone = _copy(document)
    index = _find(clone, segment_id)
    segment = dict(clone["segments"][index])
    original = segment.get("text", "")

    if text == original:
        # An identical edit is not an edit and must not cost a revision.
        return clone

    kind = segment.get("kind")

    # ---- back to the generated characters: provenance returns ---------------- #
    if (kind == KIND_EDITED
            and segment.get("generated_text") is not None
            and text == segment.get("generated_text")):
        segment["kind"] = KIND_GENERATED
        segment["token_span"] = segment.get("span_before_edit")
        segment["exact_tokens"] = bool(segment.get("span_before_edit"))
        segment["edited_at"] = None
        segment.pop("generated_text", None)
        segment.pop("span_before_edit", None)
        clone["segments"][index] = segment
        return _commit(clone, op="edit_restore", now=now, segment_id=segment_id)

    dropped_span = segment.get("token_span")
    segment["text"] = text
    if kind == KIND_GENERATED:
        # The characters are no longer the model's, so the span goes. It is kept aside only so
        # that reverting can restore it; it is never offered as provenance while edited.
        segment["generated_text"] = original
        segment["span_before_edit"] = dropped_span
        segment["kind"] = KIND_EDITED
        segment["token_span"] = None
        segment["exact_tokens"] = False
        segment["edited_at"] = float(now)
    elif kind == KIND_EDITED:
        segment["edited_at"] = float(now)
    clone["segments"][index] = segment
    return _commit(clone, op="edit", now=now, segment_id=segment_id,
                   detail={"dropped_token_span": bool(dropped_span)})


def remove_segment(document: dict[str, Any], segment_id: str, *, now: float) -> dict[str, Any]:
    clone = _copy(document)
    index = _find(clone, segment_id)
    removed = clone["segments"].pop(index)
    return _commit(clone, op="remove", now=now, segment_id=segment_id,
                   detail={"removed_kind": removed.get("kind")})


def summary_of(document: dict[str, Any]) -> dict[str, Any]:
    segments = document.get("segments", ())
    words = sum(len(str(segment.get("text", "")).split()) for segment in segments)
    return {
        "document_id": document.get("document_id"),
        "conversation_id": document.get("conversation_id"),
        "title": document.get("title"),
        "revision": document.get("revision"),
        "updated_at": document.get("updated_at"),
        "segments": len(segments),
        "generated": sum(1 for s in segments if s.get("kind") == KIND_GENERATED),
        "edited": sum(1 for s in segments if s.get("kind") == KIND_EDITED),
        "user": sum(1 for s in segments if s.get("kind") == KIND_USER),
        "words": words,
    }


def export_text(document: dict[str, Any]) -> str:
    """Plain-text export that keeps the provenance markers.

    An export that dropped them would be a file whose text cannot be told apart from writing a
    person did, which is the one thing this module exists to prevent.
    """
    lines = [f"# {document.get('title') or 'Untitled'}", ""]
    for segment in document.get("segments", ()):
        kind = segment.get("kind")
        if kind == KIND_GENERATED:
            marker = f"[generated · {segment.get('reality_id')}]"
        elif kind == KIND_EDITED:
            marker = f"[edited · from {segment.get('reality_id')} · not exact tokens]"
        else:
            marker = "[written]"
        lines.append(marker)
        lines.append(str(segment.get("text", "")))
        lines.append("")
    lines.append(f"— revision {document.get('revision')} · {digest_of(document)[:19]}…")
    return "\n".join(lines)
