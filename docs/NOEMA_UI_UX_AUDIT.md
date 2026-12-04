# NOEMA UI/UX Audit

> **Post-sweep note (Phase 1.6.1, same branch).** Seven of the defects listed below were fixed
> immediately after this audit; each affected section carries a **Fixed in 1.6.1** line saying
> what changed and what to look at now. The findings themselves are left as written so the
> record shows what was wrong. Full detail: `docs/PHASE_1_6_1_PRIORITY_PRODUCT_DEFECT_SWEEP.md`.

**Method:** source read of every component in `web/src`, plus a live instance (FastAPI on :8001,
static server on :8000, headless Chromium 159 at 1440×900 and 390×844) driven by Playwright on
2026-11-18. Screenshots: `docs/screenshots/phase16/`. All measurements below are from that run.
Where a judgement is visual rather than measured it is marked **[visual]**.

**Scope:** workspace shell, Chat, Explore (3 panes), Graph (6 layouts), Compare, Inspector,
Runtime panel, Control surface, shared design system, accessibility, responsiveness.

---

## 1. Verdict

| Dimension | Rating | One line |
|---|---|---|
| Visual identity | Strong | Distinctive, coherent, and nothing decorative pretends to be data |
| Information honesty | Strong | Planned ≠ observed, "not provided" ≠ empty, "not recorded" ≠ zero, everywhere |
| First-run experience | **Broken** | Every card but one reads `(text not loaded)` |
| Task completion (core loop) | Adequate | Generate, continue, branch, inspect all complete, none of them comfortably |
| Feedback during work | **Poor** | One blocking request, no progress, no cancel, no elapsed time |
| Legibility | Marginal | 8.5–10 px chrome; three-row 10 px captions under 5 px markers |
| Accessibility | Good | Contrast measured and enforced, targets ≥ 44 px, focus rings, tablist semantics |
| Responsiveness | Good | Breakpoints at 1320/1080/900/620/520 px; no horizontal overflow at 390 px |
| Consistency | Good | One store, one style registry, one badge owner; few dead ends |
| Error/empty states | Good | Named, honest, actionable in most places |

---

## 2. Shell

`web/src/components/Shell.tsx` (243) · `App.tsx` (81) · `styles/app.css`

**Rail** — four modes, `aria-current="page"`, counts as a live reality total, "new conversation"
in the footer. Clear hierarchy, 44 px targets.

**Top bar** — brand, conversation id, selected Reality label, model chip
(`fake-16 · float32 · greedy`), a `SIMULATED MODEL` / `REAL MODEL` badge, connection state.
The model line is **hardcoded to say "greedy"** (`Shell.tsx`, `modelLine`) regardless of
`config.temperature`. Since no temperature control ships, the string is currently true by
accident and will be wrong the moment sampling is exposed.

**Notice strip** — the strongest single element in the product. Three stacked bands:
the compiler's plan (`REUSE` / `RECOMPUTE FROM n` / `REJECT`, digest, disclosure, coverage in
positions, `planned` tag), the observed execution (`OBSERVED · reused FROM 27`, `checkpoint
written`, and the server's own agreement verdict), and refusals quoting the compiler verbatim
with `reasons[]`. A disagreement is coloured `rt-bad`; an incomparable run says *why*.

**Keyboard** — `1–4` switch modes, styled as a hint in the rail tooltips. **Defect:** once Graph
is the active mode, `useModeShortcuts` returns early and the digits belong to the style picker,
so `4` does nothing. Measured: mode stayed `Graph` after pressing `4`. A keyboard user in Graph
must Tab back to the rail. Symmetric fix would be `Shift+1–4`, or letting `1/2/4` still switch and
only `1–6` mean styles when the canvas has focus.

---

## 3. Chat

`views/ChatView.tsx` (248) · `components/RealityCard.tsx` (136)

**What works.** A conversation card per Reality with state, relation, guardrail/simulated chips,
the α·layer·stream chip when steered, cache mode with the resume token (`CACHE reused @31`),
token count, config hash prefix, fingerprint, replay claim. `FORK FROM HERE` / `INSPECT` on
hover and on focus-within. Composer auto-grows to 200 px, `Enter` sends, `Shift+Enter` newlines,
whitespace is deliberately *not* trimmed from the payload (documented, and correct — trimming
changes tokenisation). Two chips explain the continuation contract: `EXACT TOKEN CONTINUATION`
when the server will append to stored ids (and, since Phase 1.6.1, `FORK · EXACT PREFIX` when
the same mechanism is used to branch).

**Defect F1 — the conversation is not displayed** *(Fixed in 1.6.1)*. Measured: after loading a 6-Reality
conversation and selecting one card, **2 of 6** cards showed text; the other four read
`(text not loaded)`. Cause: `store.tsx:428` fetches a Reality document only for
`state.selectedId`; `RealityCard` renders `details?.content?.text ?? "(text not loaded)"`. In a
chat interface this is the primary content, and it is absent for everything except the last
selection. Cards do fill in as the user clicks them, which makes the defect worse rather than
better: it looks like laziness that never finishes.

**Defect F4 — fork dead end** *(Fixed in 1.6.1)*. With `state.prompts` empty (a conversation from an earlier
session, another browser, or a cleared storage), clicking `FORK FROM HERE`, typing, and pressing
Generate leaves the button **disabled** with a `PREFIX NOT LOADED` chip. Measured directly. The
server already knows how to resolve a parent's exact prefix (`continue_from_parent`); the client
chooses to reconstruct text instead. And `prompts` is *not* written into the session blob, so the
record is lost on every reload even within one session.

**Fixed in 1.6.1 — F1.** The store now fills the document for every Reality (bounded pool of
four, deduplicated by the existing in-flight guard). A card's body distinguishes four states
explicitly: the recorded text, `no text recorded for this Reality`, `loading this Reality's
text…`, and `document unavailable — <reason>` with a `RETRY` button. Measured on the same
six-Reality conversation: **1/6 → 6/6** cards showing their own text, with zero duplicate
requests. A card's text is now asserted against that Reality's own document in
`test_every_card_shows_its_own_recorded_text`, and the failure path in
`test_a_failed_document_shows_a_failure_and_a_working_retry`.

**Fixed in 1.6.1 — F4.** The browser-side prompt reconstruction was **deleted**, not repaired:
`state.prompts` is gone from the store, the session blob and the persistence effect. A fork now
sends `continue_from_parent` + the parent id + only the typed text, exactly like a continuation,
and the server resolves the parent's stored ids. Forking a Reality from an earlier session works
after a reload (`test_a_fork_works_after_a_reload`), and because no client state is involved
there is no way for it to go stale or to re-tokenise an exact-token prefix.

**Missing.** No streaming (the button shows `…` and the composer locks), no stop, no retry, no
token counter while generating, no message actions (copy, delete, pin), no scroll-to-bottom
affordance, no timestamps, no export.

---

## 4. Explore

`views/ExploreView.tsx` (290)

Three panes — Conversation · Siblings · Trajectories — with a segmented control below 900 px
that is a real `tablist` (roving tabindex, arrows/Home/End) and is *not rendered* at desktop
width, where all three panes are landmarks instead. That detail is the right call and is
unusually careful.

* **Siblings** is honest in the way the product claims: with no siblings it says so, explains the
  condition, and offers `FORK THIS REALITY`; it never fills the pane with invented alternatives.
* **Trajectories** embeds the same `GraphCanvas` with an inline six-dot style picker and one
  caption line. Measured: 457 × 718 px canvas, 6 nodes drawn, 0 off-canvas.
* **Conversation** has the same `(text not loaded)` problem as Chat (F1): 5 of 6 cards empty.

**Note on the committed screenshots.** `docs/screenshots/03-explore-desktop.png` shows the
Trajectories pane completely blank while its bar reads `3 REALITIES 2 EDGES`. That rendering does
**not** reproduce on today's build (`docs/screenshots/phase16/02-explore.png` draws all six
nodes). The committed screenshot set is stale and should be regenerated before it is used as
evidence.

**Missing.** No "generate alternative directions" action anywhere in Explore, which is the one
thing the pane's name implies.

---

## 5. Graph — six layouts

`views/GraphView.tsx` (176) · `graph/layout.ts` (704) · `graph/primitives.tsx` (472) ·
`graph/GraphCanvas.tsx` (371) · `graph/styles.ts`

**Measured across all six styles, same 6-Reality graph:**

| Style | Nodes drawn | Off-canvas | Label font | Verdict |
|---|---|---|---|---|
| Organic | 6 | 0 | 10 px | correct; sparse for a linear chain (one vertical line, most of the pane empty) [visual] |
| Orbital | 6 | 0 | 10 px | correct; concentric orbits real; **two captions overlapped at top-right** [visual] |
| Topographical | 6 | 0 | 10 px | correct; band guides per depth |
| Constellation | 6 | 0 | 10 px | correct; jitter bounded, dashed connectors |
| Architectural | 6 | 0 | 10 px | correct; rows clustered under parents |
| Fluid | 6 | 0 | 10 px | correct; shared trunk visibly shared |

**Data consistency is exact.** The node set, edges, selection, ancestry highlight and α-derived
marker radius are identical in all six; only geometry and edge vocabulary change. The style
picker states what each idiom *encodes* and the footer repeats it, and the claims match the
mathematics in `layout.ts`.

**Interaction.** Drag-pan is guarded so a press on a marker selects rather than pans (a
documented bug fix). Wheel zoom clamps 0.4–3.2. `+ − 0 F ←→↑↓ Enter` work; buttons mirror them;
zoom percentage and counts read out in a bar *below* the drawing rather than floating over it (so
the bottom row of markers is never occluded — another documented fix). Markers are
`role=button`, focusable, with a visible ring and an accessible name that includes α.

**Gaps.** No search, no filter, no collapse/expand, no minimap, no node-detail on hover beyond
selection; zoom is origin-relative, so zooming walks the picture off-centre; wheel-zoom calls
`preventDefault` even at the clamp limits, so the page cannot be scrolled with the cursor over
the canvas; caption collision is neither detected nor resolved; `orderedIds()` uses
`out.includes` inside a loop (O(n²)).

**Legibility.** Captions are three stacked rows at 10 px under a 5–8 px marker, e.g.
`FORK / A 0.60 / COMPLETED`. At 1440×900 they are readable with effort; at 100 % zoom on a
1165-px canvas they are the smallest data in the product. Since the caption is the only place a
node's steering is visible, this is the wrong element to make smallest.

---

## 6. Compare

`views/CompareView.tsx` (341)

Two selectors, swap, clear, a sibling suggestion row, `SAME CONFIG` / `DIVERGENCE @ n` /
`N DIFFERING FIELDS`, then a table of only the fields that differ. Verified live: two runs
produced `2 DIFFERING FIELDS` with head-and-tail values and a `differs @ 7` marker, plus a
structural summary of a mask array rather than raw JSON. The long-value handling (head+tail plus
divergence offset) is genuinely thoughtful.

**Defect F7 — the two generated texts are not shown** *(Fixed in 1.6.1)*. Comparing two branches
of a language model without seeing what each branch said is not a comparison a user can act on.
Everything on screen is metadata.

**Fixed in 1.6.1.** Two `.compare-output` columns now sit above the field table: side (`left`/
`right`), Reality label, full id, `relation · state · token count · [first…last token id]`, then
the recorded text verbatim in `pre-wrap` inside an independently scrollable box (40 vh cap). One
side's document failing produces `document unavailable — <reason>` in that column only; a run
with no decoded text says `no text recorded for this Reality — it produced N tokens with no
decoded text`. Columns stack below 900 px. No claim about *why* the two differ is made: the only
causal artefact remains the backend's `divergence @ n`, which is a token index.

**Still open.** The differing-fields table prints field paths with `—` for the two side values
(the compare response returns paths; the values it does not echo are still not filled from the
documents). Pre-existing, outside the seven findings, and the next thing to finish here.

**Secondary — fixed in 1.6.1.** The two documents are now loaded through `lib/api.ts`
(`getReality` + `normaliseDetails`) with a status and an error message per side, so a failure is
shown as a failure rather than as an em dash. And with identical configurations the result is a
well-explained empty table, which is correct but leaves the pane looking broken.

---

## 7. Inspector and Runtime panel

`components/Inspector.tsx` (337) · `components/RuntimePanel.tsx` (551)

Nine sections: Identity · Model · Configuration · Interventions · Runtime · Execution ·
Provenance · Ancestry · Branching. Every field goes through a three-state `Field`
(value / `not provided` / `loading`), so absence is never rendered as blank or zero.

The Runtime panel is the most ambitious UI in the product and the most successful. Verified live
with a `RUNTIME EVIDENCE` summary line (`extension · reused · 31 reused / 28 rebuilt · exact ids
· ckpt: durable kv cache`), then the expanded document: coverage in positions with an explicit
`reusable + rebuilt = request` balance check, `EXACT IDS` token provenance with parent, appended
count, sequence digest and tokenizer, planned-vs-actual as separate rows, an `Agreement` verdict
that is *not comparable* when it cannot be, a checkpoint block, a verification block that says
`not performed` until a verification exists, the raw event list, and a
`Where each value comes from` table listing the source of every field.

**Minor.** Two nested scroll containers make the last sections hard to reach on a laptop; the
`verify against clean recompute` button is correctly disabled for runs that reused nothing but its
disabled styling is subtle.

---

## 8. Control surface

`components/ControlSurface.tsx`

Built entirely from `GET /api/capabilities`: streams and layers appear only if supported, the
`mlp_out` omission is explained, the envelope is stated (`measured envelope −64 … 64`), and a
`what will be sent` disclosure prints the exact JSON payload. `capability states` names three
states per capability and says where each value comes from. The honesty here is exemplary.

**Defects** — all four addressed in Phase 1.6.1, kept here as the record of what was wrong.

1. **The α dial is inert** *(fixed)*. It is an SVG with `role="presentation"` and no pointer or keyboard
   handler. Measured: clicking it at 25 % of its box left the value at `0.60`. It is drawn as a
   knob with a tick track, which invites a drag that does nothing. Either make it operable or
   make it visually a readout.
2. **Two scales for one number** *(fixed)*. The dial spans the full envelope (−64 … 64) while the slider is
   clamped to `min=-64, max=8`. At slider maximum the knob sits at ~56 % of the dial, so the two
   readings of the same value disagree. Source: `ControlSurface.tsx:143–160` and `:213–222`.
3. **α has no stated meaning** *(fixed)*. The panel is titled `strength α` and nothing on it says the
   direction is an arbitrary vector derived from `vec:ui:L{layer}:{stream}`. See audit §5 — this
   is the product's largest honesty gap and it is a copy problem, not an engineering one.
4. **No temperature control** *(still open)* although `config.temperature` is sent and the top
   bar claims `greedy`. Sampling cannot currently be exercised from the UI.

**Fixed in 1.6.1.** The dial is now an operable `role="slider"` (pointer drag with angle→value
projection, arrow keys, `PageUp`/`PageDown`, `Home`/`End`, `aria-valuemin/max/now/valuetext`,
visible focus ring) and shares **one** envelope (`/api/capabilities.alpha_envelope`), **one**
step (0.05) and **one** `onChange` with the slider beneath it; both clamp and quantise, so an
out-of-range α cannot be produced and the two readings cannot disagree mid-drag. The control is
labelled `perturbation` rather than `strength`, carries an `arbitrary direction` chip, and the
panel states in full that the direction is hash-derived, was not extracted from any behaviour,
has not been validated, and that no semantic effect is claimed. Measured: role
`presentation → slider`, slider range `[−64, 8] → [−64, 64]`, keyboard moved α `0.60 → 0.65`.
The graph's node-radius encoding was re-derived at the same time (`alphaWeight`), because widening
the slider made its old hard-coded divisor of 8 meaningless; it is now a documented `sqrt` scale
over the declared envelope, and is still a visual scale that claims nothing about effect size.

---

## 9. Shared design system

`styles/tokens.css` (216) · `styles/app.css` (1 476) · `styles/fonts.css` (56) ·
`design_tokens.py` (111)

* **Colour.** Warm near-black ground (`#0b0a09`), vermilion `#e8552f` primary, copper and ember
  secondary, four-step text ramp measured at 15.99 / 7.34 / 5.48 / 4.91 : 1 against the ground,
  and a browser test that recomputes every rendered text node's composited contrast and fails a
  regression. This is the strongest accessibility story in the repo.
* **Type.** Three roles with a stated contract: 8.5–10 px uppercase mono for chrome, 10.5–12 px
  mono for measured values, 13–18 px sans/serif for prose. The contract is respected in code; the
  practical consequence is a lot of 9–10 px text.
* **Spacing / radii / motion.** Consistent 4-px rhythm, one radius scale, `prefers-reduced-motion`
  honoured in both stylesheets.
* **States.** Loading (`…`, `loading the Reality document…`), empty (named, non-decorative, always
  with a next action), error (notice with the server's sentence, dismissible, `role=alert`).
  Tooltips are `title` attributes with real sentences rather than noun phrases — better than most
  products, still not keyboard-reachable as tooltips.
* **Responsiveness.** Breakpoints at 1320 / 1080 / 900 / 620 / 520 px; Explore becomes a tablist
  below 900 px; 0 px horizontal overflow at 390 px measured; touch targets ≥ 44 px asserted by a
  browser test.
* **Weaknesses.** One 1 476-line stylesheet with no scoping convention other than a BEM-ish
  prefix; no light theme (deliberate, and `color-scheme: dark` is declared); no icon set beyond
  hand-written SVG components; focus styles defined per-component rather than once.

---

## 10. Accessibility summary

| Requirement | Status | Evidence |
|---|---|---|
| Text contrast ≥ 4.5:1 | **pass** | measured tokens + automated browser scan |
| Non-text contrast ≥ 3:1 | **pass** | documented per state colour |
| Pointer/touch targets ≥ 44 px | **pass** | browser tests at desktop and 390 px |
| Visible focus | **pass** | `:focus-visible` rings; graph markers get a white ring + dashed halo |
| Keyboard reachability of every mode | **pass** | every mode from every mode, including Graph — `1`–`4` switch workspace, `Shift`+`1`–`6` select a style (fixed in 1.6.1, F12) |
| Operable custom controls | **pass** | the α dial is a real slider: pointer, arrows, `PageUp/Down`, `Home/End`, `aria-valuenow`/`aria-valuetext`, visible focus ring (fixed in 1.6.1, F11) |
| Canvas semantics | **pass** | `role=group` with a spoken summary; markers are buttons |
| Tablist semantics on mobile Explore | **pass** | `aria-selected`, `aria-controls`, roving tabindex |
| Reduced motion | **pass** | `prefers-reduced-motion` blocks |
| Live regions | **partial** | notices are `role=status`/`alert`; the generation lock and the scroll-to-latest are silent |
| Focus order in Graph | **partial** | Arrow keys move a *selection*, not DOM focus; a screen-reader user hears the change only through the marker's own label |

---

## 11. Defect list (UI/UX only)

Status column added after Phase 1.6.1. Fixed items keep their original text so the record of the
defect survives; the sweep is `docs/PHASE_1_6_1_PRIORITY_PRODUCT_DEFECT_SWEEP.md`.

| # | Severity | Defect | Location | Status |
|---|---|---|---|---|
| U1 | High | Cards show `(text not loaded)` for every unselected Reality (2/6 measured) | `store.tsx:428`, `RealityCard.tsx` | **fixed (F1)** |
| U2 | High | Fork disabled + `PREFIX NOT LOADED` when the prompt record is absent; record never persisted | `ChatView.tsx:125–135`, `store.tsx:390–405` | **fixed (F4)** |
| U3 | High | No streaming, progress, elapsed time or cancel | `ChatView.tsx:200`, `api/app.py` (no SSE route) | open — Phase 1.9 |
| U4 | Medium | α presented as "strength" with no statement that the direction is arbitrary | `ControlSurface.tsx:205` | **fixed (F11)** |
| U5 | Medium | Compare shows no generated text | `CompareView.tsx:210–275` | **fixed (F7)** |
| U6 | Medium | α dial inert; slider (−64 … 8) disagrees with dial (−64 … 64) | `ControlSurface.tsx:143–160, 213–222` | **fixed (F11)** |
| U7 | Low | Digits 1–4 inert in Graph mode | `Shell.tsx:useModeShortcuts` | **fixed (F12)** |
| U8 | Low | Replay note says "sampled decoding" for greedy non-`completed` runs | `api/app.py:583–586` | **fixed (F10)** |
| U9 | Low | Orbital caption collision | `layout.ts:320` | open |
| U10 | Low | Wheel-zoom blocks page scroll over the canvas | `GraphCanvas.tsx:onWheel` | open |
| U11 | Low | Zoom is origin-relative, not cursor-relative | `GraphCanvas.tsx:zoomBy` | open |
| U12 | Low | Compare bypasses `lib/api` and swallows fetch errors as `—` | `CompareView.tsx:75–85` | **fixed with F7** |
| U13 | Low | Top bar hardcodes `greedy` | `Shell.tsx:modelLine` | open |
| U14 | Low | Graph captions at 10 px are the smallest data in the product | `app.css` graph label rules | open |
| U15 | Info | Committed screenshots are stale | `docs/screenshots/*` | partly — `docs/screenshots/phase161/` is current; the older set is still stale (Phase 1.6.2) |

---

## 12. What a user actually experiences today (walkthrough, live)

1. Open the app: a clean empty Chat with `Begin with an idea.`, a `SIMULATED MODEL` badge, and an
   honest sentence that the text is not a language model's output. Good.
2. Type a prompt, press Generate: the button becomes `…`, the composer locks, and after the round
   trip a card appears with a `RECOMPUTE FROM 0` plan band above it and its text. Good, and
   noticeably unlike any other AI product in the honesty of the disclosure.
3. Keep going: the second card shows `EXACT TOKEN CONTINUATION`, and the notice becomes
   `REUSE FROM n` then `OBSERVED · reused FROM n`. Good — and this is the moment the product
   justifies itself.
4. Scroll up: **every earlier card now reads `(text not loaded)`** except the ones clicked. Bad,
   and confusing.
5. Switch to Explore: three panes, siblings honestly empty, a live graph. Good.
6. Switch to Graph and press `1…6`: six genuinely different drawings of the same data. Strong.
7. Click `FORK FROM HERE` on an older card: the composer says `branching from r_…`, and after a
   reload the Generate button is disabled with `PREFIX NOT LOADED`. Dead end.
8. Open the Inspector's Runtime panel: a provenance document better than most research tools.
9. Compare two branches: metadata only; the outputs are not there.
