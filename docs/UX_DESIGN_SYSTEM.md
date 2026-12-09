# UX design system

## Source of truth
- Tokens: `web/src/styles/tokens.css` (must remain aligned with `web/design_tokens.py`).
- Styling: `web/src/styles/app.css` (legacy base + redesign blocks; further consolidation deferred).
- Build: single-file IIFE (`npm run build:single` -> `web/dist/noema.js|css`), no runtime CDN.

## Visual direction
- Near-black warm ground, vermilion/copper accents.
- Serif for manuscript/generated prose; sans for UI; mono for measured data/IDs/hashes.
- No blue/purple/teal-dominant UI; no fake precision; simulated/plan/observed states stay explicit.

## Core primitives (implemented)
- Shell/library rail: persistent navigation, conversation/Reality list, search/settings/help.
- Workspace top bar: destination label + honest runtime/model/config summary.
- Panels: resizable rail/dock with persisted widths; dock becomes sheet below 900px.
- Command palette (`Ctrl/Cmd+K`): navigation/actions/settings/visual language/realities/sessions/manuscript/reference.
- Settings modal: density, motion, default destination, default graph style (local preferences).
- Onboarding/tour: local, dismissible, no fake data.
- Context menus and focus-trapped modal primitive for keyboard/Escape behavior.

## Layout rules
- Compose: manuscript-first reading measure; prompt dock at bottom; controls/steering/shadow in dock.
- Explore: siblings + trajectories (conversation list lives in rail); narrow two-pane switch.
- Inspect: one field + one inspector/control dock (no duplicate aside).
- Compare: full-width comparison workspace; jump nav; no inspector dock.

## Accessibility/responsiveness
- Existing focus rings/reduced-motion rules preserved.
- 1440/1024/390 captures exist; narrow rail keeps labels; no horizontal overflow in current browser test.
- Further tablet/mobile keyboard-focus audit remains required.
