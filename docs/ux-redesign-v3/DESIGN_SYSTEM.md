# NOEMA v3 — Design system

Direction: Editorial Research. Tokens are implementation targets; production must verify contrast and self-host fonts.

## 1. Color

| Token | Hex | Use |
|---|---|---|
| `--color-paper` | `#F7F2E8` | App and manuscript background |
| `--color-paper-raised` | `#FBF8F1` | Popovers, composer, inserted blocks |
| `--color-paper-sunken` | `#F2ECDF` | Library and margin columns |
| `--color-ink` | `#1E1B16` | Primary text |
| `--color-ink-secondary` | `#5F574B` | Secondary text |
| `--color-muted` | `#6E675C` | Metadata |
| `--color-faint` | `#9C9180` | Tertiary labels / rules text |
| `--color-rule` | `#D8CDBE` | Borders and rules |
| `--color-rule-strong` | `#BFB09D` | Emphasized rules |
| `--color-oxblood` | `#7A2E2E` | Primary action, active state, selection |
| `--color-oxblood-strong` | `#8F3939` | Hover |
| `--color-forest` | `#2F5D50` | Real runtime, written-by-you |
| `--color-amber` | `#B7791F` | Simulated runtime, caution |
| `--color-violet` | `#7C628F` | Edited state |
| `--color-danger` | `#9B2C2C` | Refusal / error |

Rules:

- Do not use color alone to communicate state. Pair with a label and a shape/rule.
- Oxblood is the only primary action color. Forest/amber/violet are state colors.
- No gradients in the product.
- Contrast targets: body text ≥ 7:1 on paper; metadata ≥ 4.5:1; large display ≥ 3:1. Verify with a contrast checker.

## 2. Typography

| Role | Family | License | Fallback |
|---|---|---|---|
| Manuscript / display | Newsreader | SIL OFL 1.1 | Georgia, serif |
| UI / labels | Inter | SIL OFL 1.1 | system-ui, sans-serif |
| Metadata / IDs | IBM Plex Mono (production) / JetBrains Mono (prototype) | SIL OFL 1.1 | ui-monospace, monospace |

Production must self-host the font files. Do not rely on Google Fonts at runtime.

Production adaptation: the prototype lab loaded Newsreader, Inter, and JetBrains Mono from Google Fonts. The production build already vendors Newsreader, Inter, and IBM Plex Mono under `web/public/fonts/`, so production uses **IBM Plex Mono** for metadata instead of adding a new font family. The role, size, and license are unchanged; only the vendored mono family differs. Verify the vendored files before any font change.

Scale:

| Token | Size | Line height | Use |
|---|---|---|---|
| `--text-display` | 48px | 1.04 | Appendix hero |
| `--text-title` | 34px | 1.08 | Page title |
| `--text-section` | 24px | 1.15 | Section headings |
| `--text-body` | 19px | 1.62 | Manuscript body |
| `--text-ui` | 13px | 1.4 | UI default |
| `--text-small` | 11px | 1.45 | Secondary UI |
| `--text-meta` | 9px | 1.4 | Metadata / tags |

Rules:

- Manuscript measure ≤ 66ch.
- Do not use uppercase for long labels; reserve it for tags and metadata.
- No body text below 13px; metadata below 9px is prohibited.
- Use tabular numerals for token counts where supported.

## 3. Spacing and layout

Base unit: 4px.

Scale: 4, 8, 12, 16, 24, 32, 48, 64.

Radii: 2px (tags), 3px (inputs/buttons), 4px (panels), 6px (sheets). No large pill radii.

Layout:

- ≥1200px: 232px library + manuscript + 292px margin.
- 900–1199px: library drawer; margin 260px.
- <900px: single column; margin becomes inline provenance/footnotes; library and appendices become sheets.

## 4. Elevation

- Default: no shadow; 1px rule and paper tone.
- Popover: `0 6px 18px rgba(30, 27, 22, 0.12)`.
- Sheet: `0 12px 32px rgba(30, 27, 22, 0.16)`.
- No stacked cards or floating panels on the manuscript surface.

## 5. Motion

| Token | Duration | Easing | Use |
|---|---|---|---|
| `--motion-fast` | 120ms | ease-out | Hover / focus |
| `--motion-base` | 180ms | ease-out | Tabs, margin expansion |
| `--motion-slow` | 240ms | cubic-bezier(0.2, 0.8, 0.2, 1) | Sheets, genealogy reveal |

Rules:

- Motion must explain a state change, not decorate.
- Generation: immediate inline state, then insertion highlight.
- Margin note: height/opacity reveal, no bounce.
- Respect `prefers-reduced-motion: reduce`: no transforms, instant state changes.
- No parallax, ambient gradients, or looping animation in the product.

## 6. Iconography

- Lucide React, 14/16px, 1.5 stroke.
- Text labels preferred; icons support, not replace, meaning.
- Icon-only controls require `aria-label` and a tooltip.
- Do not use icons for provenance states; use the state tag + rule.

## 7. State system

| State | Label | Color | Shape |
|---|---|---|---|
| Real | Real | Forest | Solid dot |
| Simulated | Simulated | Amber | Hollow dot / amber tag |
| Edited | Edited | Violet | Dashed underline + violet tag |
| Refused | Refused | Danger | Warning tag + inline notice |
| Selected | Selected | Oxblood | Left rule + tint |
| Compared | Compared | Oxblood + rule | Paired marker |

Rules:

- Every state label is text, not only color.
- Requested vs planned vs sent vs applied vs recorded must be separate fields; never collapse them into one badge.
- Immutable vs edited must be visible on the segment, not only in the inspector.

## 8. Components

### 8.1 Manuscript page

- Max width 760px, measure ≤66ch.
- Title: Newsreader 34–48px.
- Body: Newsreader 19px / 1.62.
- Segment number in IBM Plex Mono 9px, faint.
- Generated segment: tinted paper + left amber/forest rule + margin tag.
- Edited segment: dashed underline + violet tag.

### 8.2 Segment margin

- 128px column on desktop.
- Tag (written/generated/edited), short ID, "provenance →".
- Expands into the full margin note / provenance panel.
- On mobile, margin moves below the segment as a compact row.

### 8.3 Composer / consequence preview

- Label: "Continue from this passage".
- Consequence strip: parent · action · runtime · max tokens.
- Textarea: Newsreader 14–15px, paper-raised.
- Actions: Branch (ghost), Generate (oxblood).
- Advanced controls disclosure: temperature, max tokens, layer, stream.
- Mobile: composer is sticky only in the empty state so the first action is visible. Once the manuscript has segments the composer sits in the reading flow after the document, and a newly generated segment is scrolled into view, so the composer never covers the result. Verified at 390px.

### 8.4 Margin panel

- Selected reality title, state, note, parent, tokens, ID.
- Composer and consequence preview.
- Links: Full provenance, Genealogy, Compare.
- Footer: "Exact tokens are immutable. Edits are marked."

### 8.5 Genealogy appendix

- Vertical rule with numbered realities.
- Active path: oxblood rule.
- Alternatives: indented, muted.
- Branch count and state tag per row.
- Six lenses available via a view menu; default is Genealogy.
- Beyond ~50 realities: cluster by branch, provide search/filter, virtualize.

### 8.6 Provenance appendix

- Record: ID, parent, relation, state, tokens, created, content address.
- Active lineage: numbered chain.
- Generation record: mode, temperature, max tokens, seed, intervention, runtime.
- Copy record action.
- Explicit prototype/real distinction.

### 8.7 Comparison appendix

- Difference-first summary: shared prefix, first divergence, same parent, equal output.
- Two columns with token/line-aware highlighting.
- Expandable technical comparison: fingerprint, intervention, cache, runtime.
- Continue from left/right.
- On mobile: stacked columns with explicit left/right labels.

### 8.8 Command palette

- `Cmd/Ctrl+K`.
- Actions: new manuscript, generate, branch, compare, inspect, open genealogy, search, settings, help.
- Search realities and passages.
- Keyboard accessible; visible focus; no mouse required.

### 8.9 Notices

- Inline, paper-toned, one line.
- Refusal: danger rule + plain-language reason + next step.
- Simulated: amber rule + "prototype/simulated" label, never disguised as real.

## 9. Accessibility requirements

- Focus visible on every interactive element; 2px outline with offset.
- Minimum target 32×32px on desktop, 44×44px on touch.
- All icon-only buttons have accessible names.
- Form controls have labels.
- Tabs use `role="tablist"`, `role="tab"`, `aria-selected`.
- Dialogs/sheets trap focus and restore it on close.
- Reduced motion respected globally.
- Contrast verified for all state colors on paper and paper-sunken.
- No horizontal scrolling for primary content.
- Screen-reader labels distinguish "real" vs "simulated" vs "edited".

## 10. Responsive rules

- <900px: single-column reading; margin becomes inline; appendices become full-screen sheets.
- Composer: sticky above bottom navigation; action row wraps; Generate always visible.
- Comparison: stacked with left/right labels.
- Genealogy: vertical list; optional map view as a secondary sheet.
- Top navigation: horizontally scrollable, but primary four destinations must remain reachable without scroll if possible.
