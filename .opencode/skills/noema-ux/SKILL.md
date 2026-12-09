---
name: noema-ux
description: Use when designing, reviewing, or implementing NOEMA UI/UX. Applies NOEMA's product identity (manuscript + generative cartography workspace), truth/invariant rules, terminology, component composition, visual system, accessibility, and anti-patterns.
---

# NOEMA UX

## v3 design process (current)
The v2 "Generative Cartography" direction is historical and not approved as final. For v3, begin with research and competing prototypes before production implementation.

Use three distinct review roles together:
- **Apple Design (Emil Kowalski skill):** interaction feel — immediate feedback, direct manipulation, interruptibility, velocity/momentum, spatial consistency, sheets/drawers, motion restraint, reduced motion. Community interpretation, not official Apple.
- **Anthropic Frontend Design:** visual originality — subject-grounded identity, deliberate typography/colour/layout, real content, signature element, competing directions, critique before and after building.
- **Apple HIG reviewer (independent):** systematic usability/accessibility audit — navigation, focus, contrast, typography, input, responsive layout. Use Apple's official HIG as authority; cite the loaded reference page and heading.

Record which role produced each finding and resolve disagreements explicitly. Do not let any single skill flatten NOEMA's identity into a generic platform clone.

## Product identity
- NOEMA is a workspace for navigating, inspecting, and shaping model inference. Not a chatbot, generic doc editor, workflow builder, or analytics dashboard.
- Core loop: **Write -> Generate -> Explore/Map -> Compare -> Branch -> Inspect -> Continue**.
- Two layers: **Everyday** (plain language: manuscript, generation, alternative, branch, compare, details) and **Advanced** (token history, provenance, intervention, cache/checkpoints, runtime fingerprints, diagnostics). Advanced stays accessible but never dominates default view.

## Invariants (never violate)
- Realities are immutable; content addressing intact; exact token histories preserved.
- Continuation uses preserved token sequence, never reconstructed rendered text.
- Tokenizer incompatibility must refuse unsafe continuation (show clear reason).
- Parent-child relationships remain true; graph shows real relationships only.
- Distinguish real vs simulated runtime. Distinguish requested/planned/sent/accepted/applied/recorded/rejected/refused/measured/completed/failed.
- Shadow decisions are recorded, not applied. Experimental perturbation vectors are not "proven semantic steering".
- Config controls reflect actual backend capabilities; shown value must not imply accepted/applied.
- Cache reuse/replay claims must match runtime evidence. Never fabricate generation/progress/metrics/cancellation/provenance/runtime state.

## Terminology
- Prefer: manuscript, generation, alternative, branch, compare, details, model/runtime, settings.
- Avoid exposing internal jargon by default: Reality (use "generation"/"point" in everyday UI; keep Reality in advanced/IDs), token span/fingerprint/checkpoint digest unless in Advanced details.
- IDs are copyable secondary metadata, never primary labels.
- Every control needs a plain-language purpose; advanced controls need "what this does / when to use" disclosure.

## Visual direction
- "Generative cartography": editorial manuscript surface + navigable map of evolving generations.
- Warm near-black ground, restrained vermilion/copper accent, semantic state colors. No generic SaaS blue/purple gradient dashboard.
- Typography: sans for UI, serif for manuscript/reading where it aids comprehension, monospace only for IDs/measured technical values.
- Quiet structure: clear hierarchy, purposeful spacing, consistent panel/button states, visible focus, reduced motion respected.
- No tiny-uppercase-label-everywhere, no card explosion, no decorative counters/glows, no random glass, no hidden critical actions.

## Layout & composition
- Shell: current workspace/manuscript, primary views (Write, Map, Inspect), library/recent, search, settings/help. Selection and manuscript always clear.
- Write: readable manuscript focus; user vs generated distinction; coherent generated segments; provenance on demand; obvious Generate; continue/branch/alternatives contextual; composer explains what will happen.
- Map: real nodes/edges, human labels, active/sibling/selected states, search/filter/pan/zoom/fit/reset/center, context actions, structured list/tree alternative, 6 graph styles preserved.
- Inspect: summary first; sections Summary/Model & runtime/Generation config/Token history/Provenance & lineage/Steering/Cache & checkpoints/Diagnostics. Raw details available.
- Compare: contextual for 2+ selections; side-by-side output, shared prefix, first divergence, token/config/runtime/provenance diffs, synced scroll; no invented quality winner.

## Component rules
- Small reusable primitives; keep state/app logic separate from presentation.
- Do not add duplicate icon/command/animation systems (use existing Lucide/cmdk patterns).
- Prefer composition over boolean-prop proliferation; stable keys; no components inside components.

## Accessibility/interaction
- Keyboard reachable, logical focus, visible focus ring, Escape closes overlays, focus restored.
- `aria-label` for icon buttons, labels for inputs, semantic buttons/links, `aria-live` for async status/errors.
- No horizontal overflow at target breakpoints; minimum practical target sizes; reduced-motion support.
- Loading/empty/error/unavailable states are explicit and truthful.

## Anti-patterns (reject)
- Removing capability to "simplify".
- Invented model/chat/progress/cancel/provenance claims.
- Generic dashboard/cards-with-no-hierarchy.
- Duplicate controls in competing locations.
- IDs/hex hashes as primary UI labels.
