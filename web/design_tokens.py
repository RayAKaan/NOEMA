"""Design tokens (Track F, visual half).

Encodes the selected visual direction (v3 Direction C, Editorial Research): warm paper ground,
oxblood/amber/forest marks, editorial serif for prose, and monospace for measured values.
Explicitly *not* generic SaaS, not a flowchart, and not a dark instrument panel.

Two rules with teeth:

1. **Typography is split by role** (the selected provisional direction, resolving O-1):
   monospace for technical labels, metadata and controls; an editorial serif for prose.
   A number in a monospace face reads as measured data; the same number in a serif face
   reads as marketing copy. That distinction is the point.
2. **Simulation is a colour, not a footnote.** `--noema-simulated` is the only token that
   may be used for a simulated-run border, and the UI is required to apply it to any block
   whose content came from the fake model.
"""
from __future__ import annotations

DESIGN_TOKENS: dict[str, dict[str, str]] = {
    "colour": {
        # Ground: warm paper. The selected Direction C identity treats the manuscript as the
        # object and the interface as its margin, so the base is stock, not a dark void.
        "--noema-bg": "#F7F2E8",
        "--noema-bg-raised": "#FBF8F1",
        "--noema-bg-inset": "#EFE7D9",
        "--noema-line": "#D8CDBE",
        "--noema-line-strong": "#B8A995",

        # Accents: oxblood is the primary editorial mark; amber and forest carry state.
        "--noema-vermilion": "#7A2E2E",
        "--noema-vermilion-dim": "#8F3939",
        "--noema-copper": "#8A5A2B",
        "--noema-copper-dim": "#6E4A24",
        "--noema-ember": "#805B28",

        # Text. Measured against the paper ground:
        #   text 15.38:1 · muted 6.38:1 · faint 5.45:1 · ghost 5.13:1
        "--noema-text": "#1E1B16",
        "--noema-text-muted": "#5F574B",
        "--noema-text-faint": "#6A6154",
        "--noema-text-ghost": "#6E6558",

        # States. Refusal stays loud; simulated uses a restrained violet.
        "--noema-ok": "#2F5D50",
        "--noema-warn": "#8A5A2B",
        "--noema-refused": "#9B2C2C",
        "--noema-refused-line": "#B33A2B",

        # Origin mark: a quiet oxblood tint rather than a glow.
        "--noema-origin-glow": "rgba(122, 46, 46, 0.22)",
        "--noema-path-unexplored": "rgba(122, 46, 46, 0.14)",

        # Simulated content: still distinct from real, still legible on paper.
        "--noema-simulated": "#6F5682",
    },
    "type": {
        # Monospace: technical labels, ids, hashes, alphas, token counts, control surfaces.
        "--noema-font-mono": "'IBM Plex Mono', 'JetBrains Mono', ui-monospace, monospace",
        # Editorial: prose the model produced, and explanatory copy.
        "--noema-font-body": "'Newsreader', 'Source Serif 4', Georgia, serif",
        "--noema-font-size-mono": "12.5px",
        "--noema-font-size-body": "18.5px",
        "--noema-line-height-body": "1.62",
        "--noema-tracking-mono": "0.02em",
        "--noema-tracking-label": "0.08em",
    },
    "space": {
        "--noema-space-1": "4px",
        "--noema-space-2": "8px",
        "--noema-space-3": "12px",
        "--noema-space-4": "18px",
        "--noema-space-5": "28px",
        "--noema-space-6": "44px",
        "--noema-radius-sm": "3px",
        "--noema-radius-md": "6px",
        "--noema-radius-lg": "11px",
    },
    "motion": {
        "--noema-ease": "cubic-bezier(0.22, 0.61, 0.36, 1)",
        "--noema-dur-fast": "140ms",
        "--noema-dur-slow": "420ms",
    },
}

# Rule: a page may never show a value produced by the fake adapter without these.
SIMULATED_LABEL = "SIMULATED MODEL — not model behaviour"
SIMULATED_TOOLTIP = (
    "This output comes from a deterministic stub adapter, not a language model. "
    "It exercises NOEMA's own machinery. It is not evidence about any model's behaviour."
)

NON_ACTIVATION_KIND_COPY = {
    "logit_bias": "Token weighting — not activation steering",
    "attention_score_bias": "Attention-score shaping — not activation steering",
    "sampling": "Sampling parameter — not an intervention",
    "prompt": "Prompt restructuring — not activation steering",
}


def css_variables() -> str:
    lines = [":root {"]
    for group, tokens in DESIGN_TOKENS.items():
        lines.append(f"  /* {group} */")
        for name, value in tokens.items():
            lines.append(f"  {name}: {value};")
    lines.append("}")
    return "\n".join(lines)
