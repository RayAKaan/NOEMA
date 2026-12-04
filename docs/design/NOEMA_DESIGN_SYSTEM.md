# NOEMA design system — audit and decisions

## Status

The tokens exist, are measured, and are asserted by tests. What does **not** exist is browser
evidence that the system reads well, because this environment has no browser (DW-21).

## The decision that matters: keep the measured palette

The redesign brief proposes a palette (#0B0B0B canvas, #F0EDE6 text, #C86F50 accent). The
repository already ships a near-identical warm near-black system in `web/src/styles/tokens.css`,
which mirrors `web/design_tokens.py` — a Python module that is **asserted against the CSS in
tests** and whose text steps are documented with measured contrast ratios:

| Token | Value | Measured contrast | Role |
|---|---|---|---|
| `--text` | — | 15.99:1 | prose, values |
| `--text-muted` | — | 7.34:1 | secondary values |
| `--text-faint` | — | 5.48:1 | tertiary labels |
| `--text-ghost` | — | 4.91:1 | uppercase chrome, dimmest legible step |

A previous revision shipped `--text-ghost` at **2.01:1** and `--text-faint` at **3.43:1** across
~160 rendered labels; the fix is documented in the file and guarded by a scripted audit that
recomputes every rendered text node against its composited background.

**Decision: adopt the brief's semantic intent, not its hex values.** Replacing measured tokens
with proposed ones would discard verified contrast data, break the CSS↔`design_tokens.py`
agreement test, and invalidate the browser-side contrast audit — to land on colours that are
within a few percent of the existing ones. Copper/vermilion stays the single accent; the
semantic colours (success/warning/error) remain restrained and are never the only carrier of
state.

## Typography

Three faces, three jobs, all self-hosted (`web/src/styles/fonts.css`, assets in
`web/public/fonts`, copied into `dist/fonts` by the build):

* **Editorial serif** (Newsreader) — prose in the writing canvas.
* **Sans** (Inter) — application chrome and controls.
* **Mono** (IBM Plex Mono) — identifiers, token counts, alphas, configuration values.

The rule enforced in review: mono is for *measured or identifying* data, never for prose, and
never for a whole panel.

## Geometry

Restrained radii, thin separators (`--line`, `--line-soft`, `--line-strong`), no gradients, no
glow. The one deliberate exception is the α arc, which is a **control surface**, not decoration:
it carries the same number as the slider beside it.

## What the brief asks for that is not built

* a token for motion/easing — the app currently animates in two places only; adding a motion
  scale before there is motion to scale would be inventing structure;
* z-index layering tokens — panels are in normal flow, one overlay (conversations) uses a fixed
  position with a literal value;
* preset/macro instrument styling — no presets exist to style.

Each is recorded as work, not asserted as done.
