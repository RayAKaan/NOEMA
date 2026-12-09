# NOEMA v3 — Skill usage

Status: record of how the three design-review skills shaped research, prototypes, and the direction decision. This is not a claim that any skill was applied wholesale. Each finding is attributed and, where skills disagreed, the resolution is recorded.

## 1. Skills used

| Skill | Location | Role in v3 |
|---|---|---|
| Apple Design (Emil Kowalski) | `.agents/skills/apple-design/SKILL.md` | Interaction feel: immediate feedback, direct manipulation, interruptibility, velocity/momentum, spatial consistency, sheets/drawers, motion restraint, reduced motion. |
| Anthropic Frontend Design | `.agents/skills/frontend-design/SKILL.md` | Visual originality: subject-grounded identity, deliberate typography/colour/layout, real content, signature element, competing directions, critique before and after building. |
| Apple HIG reviewer | `.agents/skills/apple-hig-review/SKILL.md` | Systematic usability/accessibility audit: navigation, focus, contrast, typography, input, responsive layout. |

The HIG reviewer is an independent skill from `dickwu/apple-design-skill`, renamed to `apple-hig-review` to avoid a name collision with the Emil Kowalski skill. The Apple Design skill is a community interpretation, not official Apple guidance. HIG findings cite Apple’s public Human Interface Guidelines as the authority.

## 2. How the skills were applied

### Phase 1 — Research

- **Frontend Design** forced the research to ask “what is this product about?” before “what looks good?” The answer — continuation over immutable realities, with exact provenance — became the test for every reference.
- **Apple Design** shifted attention from static screenshots to interaction promises: what happens immediately after a click, how a selected node stays spatially consistent, how a drawer interrupts without losing context.
- **HIG** required recording access limitations and refusing to treat public marketing pages as evidence of logged-in usability.

### Phase 2 — Concepts

- **Frontend Design** required three genuinely different theses, not three skins. The directions therefore differ in primary object: selected reality (A), active path (B), manuscript (C).
- **Apple Design** required each direction to specify its primary interaction and motion language, including reduced-motion behavior.
- **HIG** required each direction to define navigation, responsive behavior, focus targets, and state labels before prototyping.

### Phase 3 — Prototypes

- **Apple Design** shaped the consequence preview (A), the active-path selection model (B), and the margin insertion feedback (C).
- **Frontend Design** shaped typography, palette, composition, and signature elements. It also drove the critique that A was too close to a Linear-like shell and that C had the strongest subject-grounded identity.
- **HIG** drove the mobile fallback in B, the composer/nav collision fix in A, and the focus/target checks in the prototype test script.

### Phase 4 — Review

- All three roles were used as separate lenses. Findings are recorded in `PROTOTYPE_REVIEW.md` and attributed there.

## 3. Attributed findings

### Apple Design findings

| Finding | Direction | Resolution |
|---|---|---|
| The composer needs an immediate, local response to generation, not a page-level spinner. | A | Inline generating state on the primary button and segment insertion. |
| The selected node must remain spatially stable while the inspector opens. | B | Floating inspector overlays the canvas without reflowing nodes; selection ring persists. |
| Direct manipulation is strongest when the active path is obvious. | B | Persistent teal active path, gray alternatives, branch dashes. |
| Generated text should feel inserted, not appended to a debug log. | C | Margin rule + tinted insertion; provenance remains attached. |
| Motion must be interruptible and restrained. | All | 120–280ms transitions; no ambient animation; reduced-motion rule disables transforms. |
| Sheets/drawers should preserve context. | A | Inspector becomes an overlay sheet below 1200px; rail becomes bottom navigation below 860px. |

### Frontend Design findings

| Finding | Direction | Resolution |
|---|---|---|
| Identity must come from the subject, not a generic AI gradient. | All | No purple gradient; each direction uses a functional accent tied to lineage/provenance. |
| Typography should carry the identity. | A/C | A pairs Instrument Sans with Source Serif 4; C pairs Inter with Newsreader. |
| Each direction needs a signature element. | A/B/C | Consequence preview; active path; margin provenance. |
| Real content is required for critique. | All | Mock manuscript and lineage data used consistently across directions. |
| Competing directions must be structurally different. | All | Different primary objects, navigation, composition, and composer placement. |
| A is at risk of reading as a Linear-adjacent shell. | A | Retained as a deliberate “precision instrument” tradeoff; not selected as final. |
| C has the clearest NOEMA-specific identity. | C | Margin provenance became the leading candidate for production. |
| B is the most distinctive spatially but the riskiest to make accessible. | B | Kept as a strong alternative; mobile fallback added; not selected as final. |

### HIG reviewer findings

| Finding | Direction | Resolution |
|---|---|---|
| Icon-only rail items need visible labels or accessible names. | A/B | Rail items include text labels; icon-only buttons have `aria-label`. |
| The mobile composer was occluded by the bottom navigation. | A | Composer bar wraps; bottom padding increased; Generate remains visible. |
| The spatial canvas overflowed horizontally at 390px. | B | Thread/list fallback replaces the absolute canvas on narrow screens. |
| The compare view needs a text summary, not color alone. | All | “Shared prefix / first divergence / same parent / equal output” text is present. |
| Tertiary metadata is too low-contrast in places. | A/B | Not fully resolved in prototype; flagged for production contrast audit. |
| Focus must remain visible on dark surfaces. | A/B | Global `:focus-visible` outline; verified in smoke test. |
| Editorial mobile pushes the composer below the fold. | C | Flagged; production must provide a sticky “continue” affordance. |
| Buttons need accessible names. | All | Smoke test found zero unnamed buttons. |

## 4. Conflicts and resolutions

### Conflict 1 — Spatial ambition vs mobile accessibility

- **Apple Design / Frontend Design** favored a spatial canvas for B.
- **HIG** found horizontal overflow and off-screen nodes at 390px.
- **Resolution:** keep the spatial canvas on wide screens; switch to a labeled thread/list fallback on narrow screens. The map remains available, but not as the only representation.

### Conflict 2 — Density vs clarity in A

- **Apple Design** warns against dense chrome that hides the immediate action.
- **Frontend Design** wanted a precise, Linear-like density.
- **Resolution:** keep the compact shell, but add the consequence preview above the composer and move advanced controls behind disclosure. Density is retained in metadata, not in the primary action.

### Conflict 3 — Editorial calm vs product distinctiveness in C

- **Frontend Design** warned that a document-first layout could read as a Notion clone.
- **Apple Design** wanted the generation action to remain immediate.
- **Resolution:** margin provenance became the signature element, and the composer lives in the margin attached to the selected passage. The manuscript is primary, but the generation action is never more than one margin away.

### Conflict 4 — B’s canvas vs NOEMA’s reading truth

- **Frontend Design** liked B’s distinct spatial identity.
- **Apple Design / HIG** warned that a node canvas can obscure reading and provenance.
- **Resolution:** B keeps the manuscript as a collapsible reading panel; the active path is the primary spatial grammar, not a freeform node editor.

## 5. Verification evidence

- Prototype flow test: Write → Generate → Map → Inspect → Compare passed for all three directions.
- Branch test: Branch creates a new alternative in all three directions.
- Accessibility smoke test: no unnamed buttons, no duplicate IDs, one compose input per direction, visible focus outline, no horizontal overflow at 390px after fixes.
- Screenshots: `research/screenshots/prototype-*.png` including desktop views, mobile views, and direction comparisons.
- Typecheck and production build of the prototype lab passed.

## 6. Limitations

- The Apple Design skill is a community interpretation; it is not official Apple policy.
- HIG review is based on public guidance and manual inspection; no full axe-core or screen-reader audit was run.
- Contrast ratios were inspected visually and by token choice, not measured exhaustively across every state.
- The prototype uses Google Fonts for the specified OFL families; production must self-host the licensed font files and verify metrics.
- Motion was reviewed through CSS behavior and screenshots, not through a frame-by-frame interaction recording.
