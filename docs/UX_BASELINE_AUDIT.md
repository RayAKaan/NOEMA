# NOEMA UX baseline audit

**Date:** 2026-12-07
**Branch:** `feature/ux-redesign` (from `phase/full-remediation` at `b68db86`)
**Basis:** source read of `web/src`, plus a live 1440x900 capture of the shipped bundle using
the deterministic stub. Screenshots: `docs/screenshots/ux-baseline/`.

This is the baseline the redesign is measured against. It records what exists, not what the
product documents wish existed.

## 1. What the user sees today

1. **Compose** opens with the manuscript, a prompt composer, and a fixed 306px instrument dock
   containing the control surface, steering, inspector and shadow panels.
2. **Explore** opens a three-column conversation / siblings / trajectories workspace and then
   adds a compact inspector as a fourth region.
3. **Graph** opens a field, a six-style visual-language picker, a filter strip, and *two*
   right-hand surfaces: `GraphView`'s own selection/summary aside and the shell's inspector +
   control surface. The result is visibly duplicated and, at 1440px, overlaps.
4. **Compare** opens a two-Reality picker, token divergence, output columns and a field table.

## 2. Measured defects and friction

| # | Severity | Finding | Evidence |
|---|---|---|---|
| B1 | High | Two competing navigation models: the 72px mode rail and the top-bar `COMPOSE / EXPLORE / INSPECT` arrangement switch control the same workspace | `Shell.tsx` `Rail`, `ArrangementSwitch`; screenshots `01`, `02` |
| B2 | High | Inspect duplicates selection content and overlaps the instrument dock | `App.tsx` graph branch + `GraphView.tsx` aside; `04-graph.png` |
| B3 | High | The rail is a 72px icon strip, so conversation history and Reality selection live behind a transient overlay rather than in persistent context | `Shell.tsx`; `01-compose-empty.png` |
| B4 | Medium | Compose has no clear reading measure or hierarchy: manuscript, notices and instruments compete at the same visual weight | `02-compose-generated.png` |
| B5 | Medium | Explore's three columns plus a compact inspector become four regions with no single primary surface | `03-explore.png` |
| B6 | Medium | The model chip always says `greedy`, even when the configuration exposes temperature | `Shell.tsx:modelLine` |
| B7 | Medium | Panel chrome is dense: many 8.5–10px uppercase labels and competing borders | baseline screenshots; `app.css` |
| B8 | Low | `reset` in the arrangement switch resets both widths and navigation silently | `Shell.tsx` `ArrangementSwitch` |
| B9 | Low | The CSS is a single 2,274-line stylesheet; new surfaces are appended rather than governed by a component contract | `web/src/styles/app.css` |

## 3. What is already good and must survive

* The manuscript is a real document with server-owned segment authorship.
* Exact-token continuation is enforced by the backend; the client sends only typed text.
* Plan vs observed execution is kept separate and is visible.
* Simulated output is labelled globally and on generated content.
* All six graph styles render one identical node set.
* Compare shows recorded text and backend divergence, without verdict language.
* Deep links (`#/c/<id>`) are handled by a tested state machine.
* Selection, graph style and configuration survive workspace changes.
* Contrast, target sizes, focus rings and reduced motion have existing evidence.

## 4. Baseline capture set

| File | State |
|---|---|
| `docs/screenshots/ux-baseline/01-compose-empty.png` | empty manuscript + 72px rail + instrument dock |
| `docs/screenshots/ux-baseline/02-compose-generated.png` | one generated segment, plan and observed notices |
| `docs/screenshots/ux-baseline/03-explore.png` | conversation / siblings / trajectories / compact inspector |
| `docs/screenshots/ux-baseline/04-graph.png` | duplicated selection + inspector + control surface |
| `docs/screenshots/ux-baseline/05-compare.png` | empty compare workspace |

## 5. Redesign constraints derived from the baseline

1. One persistent navigation model: **Compose**, **Explore**, **Inspect**, with **Compare**
   contextual rather than a fourth equal destination.
2. Conversation history and Reality selection must be persistent, not behind an overlay.
3. Compose must read as a writing instrument: measure, typography and whitespace before chrome.
4. Inspect must have one field and one inspector, never two.
5. Notices must remain visible and honest, but must not dominate the writing surface.
6. Every existing control and backend action keeps a reachable home.
7. No redesign may fetch, infer or display data the backend did not return.
