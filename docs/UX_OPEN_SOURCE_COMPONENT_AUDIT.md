# NOEMA open-source component and dependency audit

**Date:** 2026-12-07
**Scope:** dependencies proposed for the UX redesign. Licences are the upstream project licences; a candidate is only accepted after the
lockfile and `node_modules` metadata are checked in the same pull request.

## Actual installed dependencies (this pass)

| Package | Version | Licence (lockfile metadata) | Why used | Status |
|---|---:|---|---|---|
| `cmdk` | 1.1.1 | MIT | Command palette (`Ctrl/Cmd+K`) for navigation/actions without a custom brittle filter layer | **INSTALLED** |
| `lucide-react` | 1.88.0 | ISC | Consistent icon wrappers replacing hand-drawn icon paths | **INSTALLED** |

Install evidence: `web/package.json`, `web/package-lock.json` (`npm install lucide-react cmdk --save`, 27 packages added). Audit: `npm audit --omit=dev --json` reported 0 vulnerabilities. Build remains single-file IIFE (`npm run build:single`).

## Decision rule

1. Preserve the single-file IIFE build and offline/self-hosted operation.
2. Do not add a runtime CDN, paid component, or source-available licence.
3. Prefer a small primitive over a framework when the existing React/CSS stack can meet the
   interaction requirement.
4. Adding Tailwind is not free: the current stylesheet is hand-authored and the design tokens
   are asserted against `web/design_tokens.py`. A utility layer must not bypass those tokens.
5. Any dependency that cannot be installed reproducibly on this host is documented as rejected,
   not silently skipped.

## Candidate audit

| Candidate | Licence | What it would buy | Decision |
|---|---|---|---|
| shadcn/ui | MIT | Copy-owned accessible component patterns | **DEFER** — it assumes Tailwind and a component registry; adopting it would replace the measured token/CSS contract for a visual layer the existing CSS can express |
| Radix UI primitives | MIT | Accessible dialog, menu, tabs, tooltip, popover | **ACCEPT IF NEEDED** — strongest candidate for the tabbed inspector, command menu and dialogs; must be imported piecemeal, not as a theme |
| Lucide React | ISC | Consistent icon set | **INSTALLED (1.88.0)** - used as icon wrappers in `web/src/components/icons.tsx`; labels remain text-first. |
| React Flow / `@xyflow/react` | MIT | Interactive node canvas, minimap, controls | **DEFER** — the existing SVG field is tested for six deterministic layouts and exact node identity. Replacing it is a separate graph milestone, not a shell restyle |
| Cytoscape.js | MIT | Graph analysis/rendering | **REJECT for now** — duplicates the existing deterministic layout engine and adds a large runtime |
| Sigma.js + Graphology | MIT | Large-graph rendering | **DEFER** — only justified if a measured 500/2000-node performance case fails |
| Tiptap | MIT | Rich-text editing | **DEFER** — the manuscript is deliberately plain text with server-owned segment authorship; rich text would complicate exact-token provenance |
| CodeMirror 6 | MIT | Code/structured editor | **REJECT for editor**; possible future JSON provenance viewer |
| Monaco Editor | MIT | Full editor | **REJECT** — far too heavy for the single-file local client |
| `react-resizable-panels` | MIT | Accessible split panes | **DEFER** — current resize handles already support pointer, keyboard and reset; revisit if nested Explore/Inspect splitters are needed |
| `cmdk` | MIT | Command palette | **INSTALLED (1.1.1)** - powers the real-action command palette (`Ctrl/Cmd+K`). |
| TanStack Virtual | MIT | Virtualised lists | **DEFER** — only after a measured long-conversation case; current prefetch pool is bounded |
| Motion / Framer Motion | MIT | Layout/transition primitives | **REJECT for now** — the product honours reduced motion and has very little motion; a motion framework would add runtime before motion exists |
| Zustand | MIT | External state store | **REJECT** — the single reducer already encodes the cross-workspace invariants and is tested |
| Tailwind CSS | MIT | Utility styling | **DEFER** — not required for the shell; would need a deliberate token bridge and build-size measurement |

## Concrete plan for this redesign

* Build the shell, navigation, typography and workspace hierarchy with the existing React +
  hand-authored CSS, because the tokens, contrast data and single-file build are already
  verified.
* Adopt **Radix primitives only if** a native element cannot provide the required behaviour
  (tabs with roving focus are already implemented in Explore; the current dialogs are small).
* Keep the existing SVG graph, Tiptap-free manuscript and reducer state model. They are product
  invariants, not incidental implementation details.
* Re-run `npm run typecheck`, `npm run build:single`, the Node tests, the browser suite and the
  contrast/target checks after any accepted dependency.

## Rejected-by-constraint alternatives

| Constraint | Consequence |
|---|---|
| Single-file IIFE build | No route-level code splitting or CSS-in-JS runtime that assumes a bundler graph |
| Offline / self-hosted | No CDN fonts, icons or component registries at runtime |
| Measured token contract | A utility framework may consume tokens, but may not replace them with arbitrary values |
| Exact-token provenance | No rich-text editor that rewrites generated text without the server’s authorship transition |
| Deterministic six-style graph | No renderer that changes the node set or introduces random layout |
