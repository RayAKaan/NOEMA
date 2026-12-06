"""Phase 1.14 — comparing two Realities on their content, not their metadata.

Source of truth: `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` Phase 1.14 (the compare row) and
`docs/INTERACTION_MODEL.md` §Compare.

The gap this closes: `/api/compare` answered with a metadata join — two ids, their configs and
a boolean. That tells a user *that* two generations differ, never *how*, which is the only
question the Compare view is for. This module reads the stored token sequences and produces:

* the exact divergence point in generated tokens, not an approximation from text;
* a text diff aligned on the divergent prefix, so the shared part is not repeated twice;
* the metadata deltas that actually explain the divergence, in the order a person would ask —
  model, config, sampling, interventions, cache;
* an explicit `comparable` verdict: two generations from different models or different
  tokenizers are shown side by side but not described as a difference in behaviour.

Design decisions worth knowing:

1. **Divergence is computed on tokens, then explained in text.** Text-level diffing alone is
   misleading — two different token sequences can decode to the same string, and one token
   change can rewrite ten characters. The token index is the fact; the text diff is the
   rendering.
2. **A shared prefix is a shared prefix even when the strings differ.** `token_prefix` is
   computed over ids, and the report says how many shared tokens the text diff hides.
3. **Cache is an explanation, not a difference.** If B reused A's cache, that is *why* the
   prefixes match and belongs in the report; it is not evidence that the outputs are equal.
4. **Nothing is inferred about quality.** The report contains no score, no ranking and no
   "better". Two outputs are reported as two outputs.
"""
from __future__ import annotations

import difflib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from core.reality.model import Reality


@dataclass(frozen=True)
class TokenDiff:
    shared_prefix: int          # generated tokens identical from index 0
    a_len: int
    b_len: int
    first_divergence: int | None     # None when one sequence is a prefix of the other
    a_suffix: tuple[int, ...]
    b_suffix: tuple[int, ...]

    @property
    def identical(self) -> bool:
        return self.first_divergence is None and self.a_len == self.b_len

    def as_dict(self) -> dict[str, Any]:
        return {
            "shared_prefix": self.shared_prefix,
            "a_len": self.a_len,
            "b_len": self.b_len,
            "first_divergence": self.first_divergence,
            "identical": self.identical,
            "a_suffix": list(self.a_suffix),
            "b_suffix": list(self.b_suffix),
        }


def token_diff(a: Sequence[int], b: Sequence[int]) -> TokenDiff:
    shared = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        shared += 1
    divergence = None if shared == min(len(a), len(b)) else shared
    return TokenDiff(
        shared_prefix=shared,
        a_len=len(a),
        b_len=len(b),
        first_divergence=divergence,
        a_suffix=tuple(a[divergence:]) if divergence is not None else (),
        b_suffix=tuple(b[divergence:]) if divergence is not None else (),
    )


@dataclass(frozen=True)
class TextDiff:
    """A diff aligned on the shared token prefix: the shared part appears once."""

    shared_text: str
    a_only: str
    b_only: str
    opcodes: tuple[tuple[str, int, int, int, int], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"shared": self.shared_text, "a_only": self.a_only, "b_only": self.b_only,
                "opcodes": [list(o) for o in self.opcodes]}


def text_diff(a: str, b: str) -> TextDiff:
    matcher = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    a_only: list[str] = []
    b_only: list[str] = []
    shared: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            shared.append(a[i1:i2])
        else:
            a_only.append(a[i1:i2])
            b_only.append(b[j1:j2])
    return TextDiff(shared_text="".join(shared), a_only="".join(a_only), b_only="".join(b_only),
                    opcodes=tuple(matcher.get_opcodes()))


def _spec_summary(reality: Reality) -> list[dict[str, Any]]:
    return [
        {"intervention_id": m.intervention_id, "layer": m.layer,
         "stream": getattr(m.stream, "value", str(m.stream)),
         "alpha": m.alpha_raw, "applies_at": m.applies_at,
         "token_range": list(m.token_range)}
        for m in reality.resolved_masks
    ]


_SAMPLING = ("temperature", "top_p", "seed", "max_new_tokens", "sampling_mode")


def _metadata_deltas(a: Reality, b: Reality) -> list[dict[str, Any]]:
    """Deltas ordered the way a person asks: identity, then contract, then knobs, then cache."""
    deltas: list[dict[str, Any]] = []

    for label, va, vb in (
        ("model.id", a.model.id, b.model.id),
        ("model.revision", a.model.revision, b.model.revision),
        ("model.precision", a.model.precision, b.model.precision),
        ("model.weight_hash", a.model.weight_hash, b.model.weight_hash),
        ("tokenizer_hash", a.model.tokenizer_hash, b.model.tokenizer_hash),
        ("config_hash", a.config_hash, b.config_hash),
        ("resolved_fingerprint", a.resolved_fingerprint, b.resolved_fingerprint),
    ):
        if va != vb:
            deltas.append({"field": label, "a": va, "b": vb, "class": "identity"})

    for label in _SAMPLING:
        va, vb = getattr(a, label), getattr(b, label)
        if va != vb:
            deltas.append({"field": label, "a": va, "b": vb, "class": "sampling"})

    specs_a, specs_b = _spec_summary(a), _spec_summary(b)
    if specs_a != specs_b:
        deltas.append({"field": "interventions", "a": specs_a, "b": specs_b,
                       "class": "intervention"})

    if a.cache_mode != b.cache_mode or a.cache_from_token != b.cache_from_token:
        deltas.append({"field": "cache", "a": {"mode": a.cache_mode.value,
                                               "from_token": a.cache_from_token},
                       "b": {"mode": b.cache_mode.value, "from_token": b.cache_from_token},
                       "class": "cache"})

    for label in ("relation_type", "parent_ids", "cycle_id"):
        va, vb = getattr(a, label), getattr(b, label)
        if va != vb:
            deltas.append({"field": label,
                           "a": getattr(va, "value", list(va) if isinstance(va, tuple) else va),
                           "b": getattr(vb, "value", list(vb) if isinstance(vb, tuple) else vb),
                           "class": "lineage"})
    return deltas


def _explanation(a: Reality, b: Reality, diff: TokenDiff,
                 deltas: list[dict[str, Any]]) -> str:
    """One sentence, drawn only from what was measured. No adjective that is not a number."""
    if not deltas and diff.identical:
        return "identical inputs and identical output"
    kinds = {d["class"] for d in deltas}
    bits: list[str] = []
    if diff.identical:
        bits.append(f"same {diff.a_len} generated tokens")
    elif diff.first_divergence is None:
        bits.append(f"one output continues the other after {diff.shared_prefix} shared tokens")
    else:
        bits.append(f"output diverges at token {diff.first_divergence} "
                    f"after {diff.shared_prefix} shared")
    if "identity" in kinds:
        bits.append("a different model or runtime produced them, so the difference is not "
                    "attributable to the controls")
    if "sampling" in kinds:
        bits.append("sampling settings differ")
    if "intervention" in kinds:
        bits.append("interventions differ")
    if "cache" in kinds:
        bits.append("cache state differs, which explains a shared prefix but does not make "
                    "the outputs equal")
    return "; ".join(bits)


@dataclass
class Comparison:
    a_id: str
    b_id: str
    comparable: bool
    comparable_reason: str
    tokens: TokenDiff
    text: TextDiff
    deltas: list[dict[str, Any]] = field(default_factory=list)
    explanation: str = ""
    a_text: str = ""
    b_text: str = ""

    def as_dict(self) -> dict[str, Any]:
        config_classes = {"identity", "sampling", "intervention"}
        config_deltas = [d for d in self.deltas if d.get("class") in config_classes]
        return {
            "a": {"reality_id": self.a_id, "text": self.a_text},
            "b": {"reality_id": self.b_id, "text": self.b_text},
            "comparable": self.comparable,
            "comparable_reason": self.comparable_reason,
            "tokens": self.tokens.as_dict(),
            "text": self.text.as_dict(),
            "deltas": self.deltas,
            "differing_fields": [str(d.get("field")) for d in config_deltas],
            "same_config": len(config_deltas) == 0,
            "explanation": self.explanation,
        }


def compare(a: Reality, b: Reality,
            decode: Callable[[Sequence[int]], str] | None = None) -> Comparison:
    """Compare two stored Realities. `decode` is supplied by the adapter so text is derived
    from tokens rather than trusted from a field that could have drifted (invariant I-2)."""
    gen_a = tuple(a.token_history.generated_ids)
    gen_b = tuple(b.token_history.generated_ids)
    tokens = token_diff(gen_a, gen_b)

    text_a = decode(gen_a) if decode else (a.text or "")
    text_b = decode(gen_b) if decode else (b.text or "")
    texts = text_diff(text_a, text_b)

    deltas = _metadata_deltas(a, b)
    same_model = (a.model.id == b.model.id and a.model.weight_hash == b.model.weight_hash
                  and a.model.tokenizer_hash == b.model.tokenizer_hash)
    if same_model:
        comparable, reason = True, ""
    elif a.model.tokenizer_hash != b.model.tokenizer_hash:
        comparable = False
        reason = ("different tokenizers: the same text is a different sequence under each, so "
                  "a token-level difference between these two means nothing")
    else:
        comparable = False
        reason = ("different weights: the outputs can be compared as text, but any difference "
                  "is a property of the models, not of the controls")

    return Comparison(
        a_id=a.reality_id, b_id=b.reality_id,
        comparable=comparable, comparable_reason=reason,
        tokens=tokens, text=texts, deltas=deltas,
        explanation=_explanation(a, b, tokens, deltas),
        a_text=text_a, b_text=text_b,
    )


def compare_many(realities: Sequence[Reality],
                 decode: Callable[[Sequence[int]], str] | None = None) -> list[dict[str, Any]]:
    """All pairs, for a fan-out: each row says which axis separated it from the first."""
    if len(realities) < 2:
        return []
    base = realities[0]
    rows: list[dict[str, Any]] = []
    for other in realities[1:]:
        row = compare(base, other, decode=decode).as_dict()
        row["axes_vs_first"] = _axes_between(base, other)
        rows.append(row)
    return rows


def _axes_between(a: Reality, b: Reality) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label in _SAMPLING:
        va, vb = getattr(a, label), getattr(b, label)
        if va != vb:
            out[label] = [va, vb]
    if _spec_summary(a) != _spec_summary(b):
        out["interventions"] = True
    return out
