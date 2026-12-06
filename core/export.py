"""Phase 1.16 — export containment.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.16 (§17 export row) and
`docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md` workflow I (export containment).

Export is the one feature that turns stored content into a file the user will open somewhere
else, so containment is the requirement, not a nicety:

1. **The filename is derived, never accepted.** A conversation title containing `../` or a NUL
   must not be able to influence where anything is written.
2. **Text is fenced, not escaped blindly.** A completion containing a triple backtick would
   otherwise break out of the block it is quoted in.
3. **Nothing is claimed that is not stored.** The Markdown says what was generated, by which
   model, with which controls — and marks simulated output as simulated.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(title: str, *, fallback: str = "conversation", suffix: str = ".json",
                  max_length: int = 80) -> str:
    """A filename that cannot escape its directory, whatever the title contains."""
    folded = unicodedata.normalize("NFKD", title or "")
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    cleaned = _SAFE.sub("-", folded).strip("-._")
    cleaned = cleaned[:max_length].strip("-._") or fallback
    # A leading dot would make a hidden file; `..` would climb; both are removed by construction
    # above, which is asserted in tests rather than trusted.
    return f"{cleaned}{suffix}"


def fence(text: str, *, marker: str = "```") -> str:
    """Wrap text in a code fence that the text itself cannot close."""
    longest = 2
    for run in re.finditer(r"`+", text or ""):
        longest = max(longest, len(run.group(0)))
    barrier = marker[0] * (longest + 1)
    return f"{barrier}\n{text or ''}\n{barrier}"


def reality_to_markdown(reality: Any, *, index: int = 1) -> str:
    model = reality.model
    simulated = getattr(model, "family", "") == "fake"
    lines = [
        f"## {index}. {reality.label or 'turn ' + str(reality.turn_index)}",
        "",
        f"- reality: `{reality.reality_id}`",
        f"- relation: `{reality.relation_type.value}`",
        f"- state: `{reality.state.value}`",
        f"- model: `{model.id}` @ `{model.revision}`"
        + (" — **simulated, not a language model**" if simulated else ""),
        f"- sampling: temperature {reality.temperature}, top_p {reality.top_p}, "
        f"seed {reality.seed}",
        f"- generated tokens: {len(reality.token_history.generated_ids)}",
        f"- cache: `{reality.cache_mode.value}`",
    ]
    if reality.resolved_masks:
        masks = ", ".join(
            f"layer {m.layer} {getattr(m.stream, 'value', m.stream)} alpha {m.alpha_raw}"
            for m in reality.resolved_masks)
        lines.append(f"- interventions: {masks}")
    if reality.fault is not None:
        lines.append(f"- fault: `{reality.fault.kind.value}` — {reality.fault.detail}")
    lines += ["", fence(reality.text or ""), ""]
    return "\n".join(lines)


def conversation_to_markdown(title: str, realities: Sequence[Any],
                             meta: dict[str, Any] | None = None) -> str:
    header = [f"# {title}", ""]
    if meta:
        for key in sorted(meta):
            header.append(f"- {key}: {meta[key]}")
        header.append("")
    body = [reality_to_markdown(r, index=i + 1) for i, r in enumerate(realities)]
    return "\n".join(header + body)


def conversation_to_json(title: str, realities: Iterable[Any],
                         meta: dict[str, Any] | None = None) -> str:
    """The export a second tool can read: the record, not a rendering of it."""
    return json.dumps({
        "format": "noema.conversation/1",
        "title": title,
        "meta": meta or {},
        "realities": [r.as_dict() for r in realities],
    }, indent=2, sort_keys=True, default=str)
