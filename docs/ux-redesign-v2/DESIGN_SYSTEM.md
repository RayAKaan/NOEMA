# Design system (v2)

## Direction
Editorial manuscript + cartographic map. Calm, instrument-like, warm dark.

## Typography
- UI: `var(--sans)` (Aptos/Segoe/system) for clarity.
- Manuscript/body reading: `var(--serif)` for generated/written content.
- Technical values/IDs only: `var(--mono)`.
- Avoid all-caps micro-labels except small section markers.

## Color roles (existing tokens)
- Ground: `--bg`, `--bg-raised`, `--bg-inset`, `--surface`.
- Text: `--text`, `--text-muted`, `--text-faint`.
- Accent/action: `--vermilion` primary action; `--copper` secondary/active.
- States: `--ok`, `--warn`, `--refused`, `--simulated`.
- Borders: `--line`, `--line-soft`, `--line-strong`.

## Components
- Primary button: solid vermilion, clear verb label.
- Secondary: ghost/outline.
- Panels: quiet surfaces, no decorative glow.
- IDs/hashes: small mono copy chips, secondary.
- Notices: plain language first, technical detail expandable.

## Interaction
- Generate/continue/branch actions explicit.
- Advanced controls behind disclosure.
- Focus-visible rings preserved.
- Reduced motion respected.

## Content rules
- "Write" = manuscript workspace.
- "Map" = generation graph/alternatives.
- "Inspect" = full record.
- "Compare" = side-by-side differences.
- Never claim chat certainty; say "continue/generate".
