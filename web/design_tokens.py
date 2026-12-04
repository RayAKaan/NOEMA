"""Design tokens (Track F, visual half).

Encodes the standing visual direction: near-black ground, vermilion/copper accents, organic
and spatial, luminous origins, faint unexplored paths. Explicitly *not* generic SaaS, not a
flowchart, and no blue-purple-teal.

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
        # Ground: near-black, warm-shifted so it reads as depth rather than void.
        "--noema-bg": "#0B0A09",
        "--noema-bg-raised": "#141210",
        "--noema-bg-inset": "#070706",
        "--noema-line": "#2A2521",
        "--noema-line-strong": "#3D3630",

        # Accents: vermilion and copper. Chosen because they read as heat/attention, not
        # as "success" or "brand", and they are not on the blue-purple-teal axis.
        "--noema-vermilion": "#E8552F",
        "--noema-vermilion-dim": "#A63A20",
        "--noema-copper": "#C98B5E",
        "--noema-copper-dim": "#8A5F3E",
        "--noema-ember": "#F2A65A",

        # Text.
        #
        # Phase 0.9.1 raised the two dimmest steps: measured against --bg, #6E645C was 3.43:1 and
        # #4A423B was 2.01:1, both below the 4.5:1 AA minimum for normal text, and between them
        # they carried the rail's own labels, column counts, field keys and graph captions. The
        # values below are the ones the rendered interface is now audited against.
        "--noema-text": "#EDE6DE",
        "--noema-text-muted": "#A69C92",
        "--noema-text-faint": "#8C867C",     # 5.48:1 on --bg, 5.18:1 on --bg-raised
        "--noema-text-ghost": "#847E74",     # 4.91:1 on --bg; the dimmest legible step

        # States. Deliberately low-saturation except for refusal, which must be loud.
        "--noema-ok": "#7A8B6F",
        "--noema-warn": "#C98B5E",
        "--noema-refused": "#CF5B48",        # text-safe; the line value below is for borders
        "--noema-refused-line": "#B33A2B",

        # Origin luminescence: the glowing point where a trajectory begins.
        "--noema-origin-glow": "rgba(232, 85, 47, 0.55)",
        "--noema-path-unexplored": "rgba(201, 139, 94, 0.22)",

        # Simulated content: a violet-free caution tint, applied as a border only.
        "--noema-simulated": "#9D7FB8",      # clears 4.5:1 on --bg-raised as well as --bg
    },
    "type": {
        # Monospace: technical labels, ids, hashes, alphas, token counts, control surfaces.
        "--noema-font-mono": "'IBM Plex Mono', 'JetBrains Mono', ui-monospace, monospace",
        # Editorial: prose the model produced, and explanatory copy.
        "--noema-font-body": "'Newsreader', 'Source Serif 4', Georgia, serif",
        "--noema-font-size-mono": "12.5px",
        "--noema-font-size-body": "16.5px",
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
