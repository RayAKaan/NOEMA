# Phase 1.6.1 — Priority Product Defect Sweep

**Branch:** `phase-0.85-real-model`
**Start commit:** `e0c15b9` — *docs(audit): Phase 1.6 product and architecture audit*
**Scope:** the seven priority defects the Phase 1.6 audit ranked first (F1, F4, F6, F7, F10, F11, F12).
Nothing else. No new features, no architecture redesign, no Phase 1.7 work, no weight downloads,
no LAYA, no new dependencies.

Source of truth for what was wrong and why it mattered:
`docs/PHASE_1_6_PRODUCT_AND_ARCHITECTURE_AUDIT.md`.

---

## 0. The one-paragraph version

The audit's finding was not that NOEMA lacks features; it was that the features it has were not
visible in the product. Six of the seven defects below are cases where the backend already did
the honest thing and the interface threw it away — a card that had the text and did not fetch
it, a fork that had a server-resolved exact prefix and asked the browser to rebuild it from
text, a relation the API accepted and the client never sent, two outputs the comparison never
reopened, a replay verdict whose *reason* the route replaced with a guess, a control that was
drawn as a knob but wired to nothing. The seventh (F10) was the opposite: the backend itself
narrated a greedy, guardrailed, unfinished run as "sampled decoding". All seven are fixed, with
tests that fail on the old behaviour, and with before/after measurements on the same six-Reality
conversation.

| # | Defect | Status |
|---|---|---|
| F1 | Reality cards show `(text not loaded)` instead of their content | **FIXED** |
| F4 | Fork impossible for any Reality not created in this browser session | **FIXED** (by deletion, not by persisting) |
| F6 | Continuations recorded as forks | **FIXED** |
| F7 | Compare never shows the two generated texts | **FIXED** |
| F10 | Replay note explains every non-exact verdict as "sampled decoding" | **FIXED** |
| F11 | α dial inert, slider clamped to 8 while the dial spans ±64, direction undisclosed | **FIXED** |
| F12 | Digits 1–4 do not switch workspace from Graph | **FIXED** |

---

## 1. Method

1. **Read the failure path before touching anything.** For each finding the call chain was read
   to its root (store → component → route → model) and the root cause written down before a line
   changed. This is why F4 turned out not to be "persist the prompt" but "the fork path should
   not exist".
2. **Fix the cause, not the symptom.** Where the cause was a client-side reconstruction of state
   the server owns, the reconstruction was deleted rather than made more reliable.
3. **Test the defect, not the fix.** Each new test asserts the user-visible fact and fails on the
   old code; a rewritten test (`test_digits_…`) carries a written justification for why the old
   contract was wrong, rather than being relaxed.
4. **Measure on the real thing.** The pre-change bundle was rebuilt from `HEAD` sources and
   served against the *same* live conversation, so the before/after numbers below compare the two
   builds on identical data, not on a fresh toy conversation.
5. **Nothing was claimed that was not run.** Every number in §10 comes from a command in §9 or a
   script named in §8.

---

## 2. F1 — Cards show their content

### Defect
Chat and Explore render one card per Reality. Only the *selected* Reality's document was ever
fetched (`store.tsx` had a single `loadDetails(selectedId)` effect), so every other card fell
through to its placeholder. Measured on the audit's six-Reality conversation: **1–2 of 6 cards
showed text**; the rest said `(text not loaded)`.

### Root cause
`useRealityGraph` loaded the graph index and then one document for the selection. `RealityCard`
rendered `details?.content?.text ?? (loading ? "…" : "(text not loaded)")` — collapsing three
distinct states (never requested, in flight, failed) into one string, and treating a document
with no text as a document that had not loaded.

### Implementation
* `web/src/state/store.tsx`
  * New effect that fills documents for **every** node with `details_status === "idle"`, using a
    bounded worker pool (`PREFETCH_CONCURRENCY = 4`). The pool re-reads its queue each turn and
    stops on unmount.
  * The effect depends on `pendingKey` — the joined list of ids still needing a document — and
    **not** on `graph`, because `graph` changes identity on every `details:ok` and would restart
    the workers once per document (the duplicate-request failure mode the audit warned about).
  * Deduplication is the existing `inflight` guard plus `details_status` in
    `useRealityGraph`, which means a refresh, a re-selection or a re-render cannot refetch an id
    that is already loading or ready.
* `web/src/components/RealityCard.tsx`
  * Body now has four explicit states, published as `data-text-state` for tests and for CSS:
    `text` (the recorded text, shown verbatim), `empty` ("no text recorded for this Reality" —
    a fact about the run), `loading` ("loading this Reality's text…"), `error` ("document
    unavailable — <server's reason>" plus a **retry** button).
  * Retry is wired through a new optional `onRetry` prop, passed by Chat and Explore as
    `loadDetails(id, {force: true})`.
* `web/src/views/{ChatView,ExploreView}.tsx` — pass `onRetry`.
* `web/src/styles/app.css` — the three note states.

### Tests
* `tests/browser/test_ui_browser.py::test_every_card_shows_its_own_recorded_text` — three
  generations; every card must have settled (`loading` may not appear), each card's text must
  contain **that Reality's own** document text, no card may contain another card's text, and the
  content must survive a Chat→Explore→Chat round trip and a re-selection.
* `…::test_a_failed_document_shows_a_failure_and_a_working_retry` — one document request aborted
  with Playwright routing: the card must read as an *error* (not as loading), offer `retry`, and
  recover when the route is removed.

### Validation
Live, same conversation (6 Realities, `conv-ui`): cards showing their own text **1/6 → 6/6**,
`data-text-state` set `{null} → {"text"}`, duplicate document requests **0 → 0** (7 GETs: six
documents plus one `/runtime`).

### Limitation
Every Reality in the conversation is fetched, at four at a time. For a conversation of hundreds
of Realities this is a burst of small requests rather than a windowed load (no pagination exists
because the graph endpoint returns the whole conversation). Acceptable now; a viewport-windowed
prefetch belongs with Phase 1.11 (graph depth) if conversations get large.

---

## 3. F4 — Fork after reload

### Defect
"Fork from here" on a Reality created before the current browser session left Generate disabled
with a `prefix not loaded` chip. After a reload, forking was permanently unavailable.

### Root cause
A fork rebuilt its prompt in the browser as `accumulatedPrompt(parent) = prompts[parent] +
parent text`, and `prompts` was a browser-session-only map in `store.tsx` — written to
`sessionStorage`, never owned by the backend. Any Reality from an earlier session had no entry,
so `prefix` was `null` and the send path refused. Two separate problems hid behind one symptom:
the reconstruction was lossy (generated text does not re-tokenise to the ids the cache holds),
and it re-tokenised exactly the prefix Phase 1.2 exists to keep away from the tokenizer.

### Decision — delete the reconstruction, do not persist it
The roadmap entry proposed persisting `prompts` in the session blob and falling back to
`continue_from_parent`. That would have kept two code paths, and the "reliable" one would still
have been the lossy one for every Reality that predates the blob. The server already accepts
`continue_from_parent` + `parent_reality_id` + **only the new text**, and resolves the parent's
stored ids itself (`_resolve_continuation`, `core/continuation.py`). A fork is then the same
mechanism with a different relation label. So:

* `prompts` is **removed** from `AppState`, from the session blob, from the `prompt:record`
  action and from the persistence effect.
* `ChatView` sends `continueFromParent: true` for forks as well as continuations, and only the
  typed text as `prompt`.
* The `prefix not loaded` chip and the `prefixKnown` gate are gone. In their place: a
  `fork · exact prefix` chip that says where the prefix comes from.
* Legacy Realities are not specially classified, because they no longer need to be: no Reality
  has provenance the client lacks. Nothing reconstructs token history from text and nothing
  re-tokenises an existing exact-token Reality — the client sends no ids at all.

### Tests
* `…::test_a_fork_works_after_a_reload` — generate, `page.reload()`, click `fork from here`,
  capture the `/api/branch` body: `relation == "fork"`, `continue_from_parent is True`,
  `prompt` is the new text only, **no** `prompt_token_ids`; then the server's own runtime
  document must report `parent_history+appended_text` or `reused` (both mean the prefix came from
  stored ids).
* The pre-existing Phase 1.2 payload tests are untouched and still pass.

### Validation
Live, after a reload with `prompts` deleted from `sessionStorage`: Generate **disabled → enabled**,
composer chip `PREFIX NOT LOADED → FORK · EXACT PREFIX`.

### Limitation
A fork still requires the parent's *stored ids* to be intact; if the parent's store entry were
lost the server refuses with a code, and the UI renders that refusal (unchanged behaviour). The
UI no longer has any state of its own that could go stale, which is the point.

---

## 4. F6 — Continuations recorded as forks

### Defect
Every branch the client created was posted with `relation: "fork"`, so a continued conversation
produced a chain of forks in the graph, in the siblings list and in the relation chip.

### Root cause
`ChatView`'s send path hardcoded `relation: "fork"` in both branches of a ternary that had
already collapsed to one call. The API and the store both already understood
`RelationType.CONTINUATION`; only the caller lied.

### Implementation
One computation, derived from what the user did:

```ts
relation: parentId === null ? "root" : isFork ? "fork" : "continuation",
```

where `isFork` is true only when `pendingParentId` is set by the "fork from here" affordance.
Backend validation, persistence, ancestry and the graph edge kind are unchanged: this phase sends
the correct value rather than teaching the backend a new one.

### Tests
* `tests/api/test_api_contract.py::test_a_continuation_is_recorded_as_a_continuation` — the
  document says `continuation`, the parent is recorded, and the graph contains exactly one edge
  kind, `continuation`.
* `…::test_a_fork_is_recorded_as_a_fork_and_stays_a_sibling` — two forks of one parent keep
  `fork` and see each other as siblings.
* `tests/browser/…::test_a_continuation_is_recorded_as_a_continuation` — captures the request
  body from the real composer, then asserts the *card's* relation chip reads `continuation` from
  the backend record.

### Validation
Live: the composer's `continue conversation` path now shows `EXACT TOKEN CONTINUATION` and the
created card carries `continuation`; the graph shows one edge kind for a continuation chain.
No existing relation semantic was changed, and `RelationType` still has exactly five values.

### Limitation
`fanout` and `combine` remain unimplemented; they are declared in the enum and refused by
absence of a generation path, as before.

---

## 5. F7 — Compare shows the outputs

### Defect
Compare rendered the verdict chips (`same config`, `divergence @ n`, differing-field count) and a
field table, and **never the two generated texts** — the question a reader comparing two
trajectories actually has.

### Root cause
The view fetched both Reality documents with a bare `fetch` inside a `Promise.all`, used them
only to fill config values, and had no rendering for `content.text`. A failed fetch became
`null` with no user-visible signal.

### Implementation
`web/src/views/CompareView.tsx`
* Documents load per side through the typed client (`getReality` + `normaliseDetails`), with an
  independent `docStatus`/`docError` per side, so one side's failure cannot blank the other or
  masquerade as an empty output.
* A new `.compare-outputs` section renders two `.compare-output` columns, each headed by its side
  (`left`/`right`), the Reality's label and its full id, a metadata strip (`relation`, `state`,
  token count, first…last token id), and the recorded text in `white-space: pre-wrap` inside an
  independently scrollable box (`max-height: 40vh`).
* States are explicit: recorded text, "no text recorded for this Reality — it produced N tokens
  with no decoded text", "document unavailable — <reason>", "loading this output…".
* The existing verdict chips, divergence index and differing-fields table are all still there,
  below the outputs.
* `app.css`: two columns ≥900 px, stacked below; the text box caps its height so a long
  generation cannot push the structural diff off the screen.
* No semantic claim is made anywhere: the panel reports that the two texts differ and where the
  token streams diverge — a position, not a cause.

### Tests
* `…::test_compare_shows_both_recorded_outputs` — two real forks of one parent, selected through
  the real pickers; exactly two output columns; each column identifies its Reality by id and
  contains that Reality's recorded text verbatim; the differing-fields table is still present.
* The pre-existing compare test (which asserts the backend's verdict is reported) still passes.

### Validation
Live on the same conversation: outputs rendered **0 → 2** columns, 96 and 97 characters, diff
table still present (`docs/screenshots/phase161/02-compare-two-outputs.png`).

### Limitation
The differing-fields table still prints field paths with `—` for the two values (the compare
response returns paths, and the values it does not echo are not yet filled from the documents).
That is pre-existing and outside the seven findings; it is recorded in the inventory as the
remaining half of the comparison and belongs with Phase 1.7's inspector work.

---

## 6. F10 — Replayability said "sampled" when sampling was not the reason

### Defect
`GET /api/conversation/{cid}/replay/{rid}` returned

```
note = "greedy decoding: …" if exact else "sampled decoding: the same configuration, not the same tokens"
```

so a run halted by the repetition guardrail — greedy, unfinished — was described as *sampled
decoding*. That is not imprecise, it is false about the run, and it was produced by the product.

### Root cause
Two independent facts were collapsed into one three-valued enum and then explained by a
two-valued sentence: **decoding strategy** (`greedy`/`sampled`) and **execution completion**
(`planned`…`completed`/`paused`/`failed`, plus any `fault`). `Reality.replayable()` was
computed correctly; the *explanation* of its verdict was invented at the route from the verdict
alone, so every non-EXACT verdict inherited the sampled sentence.

### Implementation
* `core/reality/model.py`
  * `replay_basis()` — publishes the facts the verdict rests on (`state`, `stop_reason`,
    `sampling`, `temperature`, `fault_kind`), all read from the document.
  * `replay_note()` — one sentence that names the actual reason, with a fixed order of
    precedence: **(1)** an unfinished or refused run has nothing to replay, whatever its sampling;
    **(2)** a finished run with a fault replays its configuration, not necessarily its ending;
    **(3)** sampling decides exact-vs-configuration among fault-free finished runs.
    A paused run's sentence now names its stop reason ("halted by the repetition guardrail, which
    detects repeated token ids only") and states explicitly that the decoding strategy does not
    change the conclusion.
  * Both are derived at read time (I-8: never stored as user input) and published in the
    document's `validation` block.
* `api/app.py` — the replay route returns `note: r.replay_note()` and `basis: r.replay_basis()`
  instead of the two-way guess.
* `web/src/types/api.ts`, `RealityCard.tsx` — the card's replay chip shows only the verdict and
  carries the server's sentence in its `title`; the client never paraphrases it.

### Tests
* `tests/unit/test_replayability_notes.py` (11 new tests) — the verdicts for exact, sampled,
  faulted, paused, failed, planned/validated/executing/rejected; the **regression** case
  (`paused`, `greedy`, guardrail fault → the word "sampled" may not appear); the basis contents;
  and the document publishing both fields.
* `tests/api/test_api_contract.py::test_api9_a_paused_greedy_run_is_not_described_as_sampled`
  (skips if the stub does not trip the guardrail) and
  `…::test_api9_the_note_names_the_decoding_strategy_when_it_is_the_reason` — the two directions:
  a greedy fault-free run says greedy, a sampled run says sampled with its temperature.
* `tests/browser/…::test_a_card_never_paraphrases_the_replay_verdict` — the chip's `title` must
  equal the document's `replay_note`, and a non-`config_equivalent` verdict may not be explained
  as sampled.
* The pre-existing replay tests (API-9, `test_replay_panel…`) are unchanged and still pass.

### Validation
Live, three Realities created for this phase in `conv-161`:

| Run | Verdict | Note |
|---|---|---|
| paused, greedy, guardrail | `unavailable` | "not replayable: this run stopped before finishing. It was halted by the repetition guardrail, which detects repeated token ids only. Replay concerns a finished sequence; greedy decoding does not change that." |
| completed, greedy | `exact` | "exact: greedy decoding on a finished, fault-free run — replaying the recorded ids on this runtime should reproduce these tokens." |
| completed, T=0.9 | `config_equivalent` | "configuration only: decoding was sampled (temperature 0.9), so replay reproduces the configuration, not the tokens." |

Screenshot: `docs/screenshots/phase161/05-chat-replay-verdicts.png`.

### Limitation
The sentences are English prose produced by the backend, so they are not translatable without
touching the model; the enum values are unchanged, so any consumer keying off `replayable`
keeps working. No claim of exact reproducibility is made beyond the greedy-finished-fault-free
case, which is the only case where the tokens and the configuration are both fixed.

---

## 7. F11 — One α, one range, one honest label

### Defect
Three separate problems in one control:
* the dial was `role="presentation"` — decorative, unmovable;
* the slider was `max={Math.min(alphaMax, 8)}` while the dial spanned the declared envelope, so
  at the top of the slider the dial read ≈56 % of itself and the two readings disagreed;
* nothing said that the direction being scaled is arbitrary, and the control was labelled
  "strength", which implies a graded semantic quality.

### Implementation
`web/src/components/ControlSurface.tsx`
* `AlphaDial` is now an **operable slider**: `role="slider"`, `tabIndex=0`,
  `aria-valuemin/max/now`, `aria-valuetext`, pointer capture and drag (`pointerdown`/`move`/`up`
  with angle→value projection into the arc's 135°–405° sweep), and keyboard
  (`←/→/↑/↓` = one step, `PageUp/PageDown` = a tenth of the envelope, `Home/End` = the bounds).
  Values are clamped to the envelope and quantised to the slider's step, so the two controls
  cannot disagree mid-drag, and an out-of-range value cannot be produced by either.
* One envelope (`/api/capabilities.alpha_envelope`), one step (`alphaStep = 0.05`) and one
  `onChange` for both readings.
* The label is `perturbation` (not `strength`), the value reads `α 0.60`, and a visible
  `arbitrary direction` chip sits beside it.
* A permanent disclosure line, not a tooltip: *"exploratory perturbation. α scales a fixed
  direction derived from `vec:ui:L{layer}:{stream}` by hashing that string. The direction was not
  extracted from any behaviour and has not been validated, so a larger α means a larger
  perturbation — not more of a named quality. No semantic effect is claimed. Declared envelope
  −64 … 64; α 0 sends no intervention at all."*
* `app.css` — visible keyboard focus ring on the dial; the chip no longer squeezes the label.
* `web/src/graph/layout.ts` — **knock-on fix**: `alphaWeight` divided by a hard-coded `8`, which
  happened to match the old slider cap. Widening the slider to the declared envelope would have
  made every α above 8 draw at the same radius, i.e. the fix would have introduced a new
  inaccuracy in a different surface. The divisor is now the declared envelope constant
  (`ALPHA_ENVELOPE_MAX = 64`) and the map is a documented `sqrt` scale, because a linear map over
  ±64 puts the product's default α 0.6 at weight 0.009 — visually identical to no intervention.
  It is still a *visual* scale and claims nothing about effect size.
* The symbol is kept out of the uppercased label span, because CSS `text-transform` turned a
  Greek `α` into a capital `Α` — a different glyph, in a different symbol block.

### Tests
* `…::test_the_dial_and_the_slider_are_one_control_with_one_range` — dial is `role=slider` and
  focusable; both controls' min/max equal the envelope from `/api/capabilities`; `ArrowRight` on
  the dial moves the shared value and the slider follows; `End` on the slider drives both to the
  envelope maximum; `PageDown` walks it back; the disclosure contains the three claims
  ("exploratory perturbation", "not been validated", "no semantic effect is claimed").
* `…::test_no_unvalidated_sliders_are_offered` — updated: forbidden words are now checked
  against control names and accessible names, with an assertion that the *only* mention of
  "semantic" in the panel is the sentence disclaiming one. (A blanket substring check would flag
  the disclaimer as the offence it disclaims.)
* `…::test_controls_are_built_from_capabilities_only` — unchanged and still passing.

### Validation
Live: dial role `presentation → slider`, `aria-valuenow` `null → 0.65` after one arrow press,
slider range `[−64, 8] → [−64, 64]`, disclosure present `0 → 1`, value moved `0.60 → 0.65` from
the keyboard. Screenshot: `docs/screenshots/phase161/03-control-panel-perturbation.png`.

### Limitation
The direction is still a hash of `vec:ui:L{layer}:{stream}`. That is now stated instead of
implied, and the control is presented as an exploration knob; giving it a *meaning* requires a
measured direction, which is Phase 1.8 and must not be faked here.

---

## 8. F12 — Digits 1–4 from Graph

### Defect
With Graph active, digits selected graph styles and nothing else, so `1`–`4` did nothing at all —
a keyboard user could enter Graph and not leave it, the one mode where an escape key matters most.

### Root cause
Two `window` `keydown` listeners arbitrated by *mode*: `useModeShortcuts` returned early when
`mode === "graph"`, and `GraphView` claimed the digits. Sibling listeners on the same target
cannot use `stopPropagation` to resolve this, so the arbitration had to be structural.

### Implementation
* `web/src/components/Shell.tsx`
  * `isTypingTarget(target)` — one shared guard: `<textarea>`, `<input>`, `<select>`, `<option>`,
    contenteditable, and `role` of `textbox`/`searchbox`/`combobox`/**`slider`**. The dial is a
    focusable SVG slider rather than an `<input>`, so without the role check digits and arrows
    typed while it holds focus would leak into shortcuts.
  * `useModeShortcuts` — digits `1`–`4` switch workspace from **every** mode and ignore any
    modifier.
* `web/src/views/GraphView.tsx` — styles moved to **`Shift`+`1`–`6`**, same typing guard, still
  capture-phase so a press that lands on the canvas is handled first.
* The separation is by modifier, not by location, so a key never means two things.
* Visible affordances updated to match: style buttons read `⇧1 … ⇧6`, the legend ends
  `shift+1–6 style · 1–4 workspace`, and the rail tooltip says styles are `Shift`+digits.

### Tests — and why the old test was rewritten rather than relaxed
`test_digits_mean_one_thing_at_a_time` asserted the *broken* contract ("a digit in Graph selects
a style, not a mode"). Its own docstring justified that as "asserting the resolution actually in
place". That was the defect, so the test is replaced by
`test_digits_switch_workspace_from_every_mode_and_shift_selects_a_style`, which asserts both
directions of the new contract:
* `4` pressed inside Graph moves to Compare;
* `1`, `2`, `4` each move from Graph to the expected workspace;
* `Shift+4` changes the style and does **not** change the workspace;
* typing `1234` into the composer leaves it in the composer and changes no mode.

`test_every_mode_is_reachable_and_operable_by_keyboard` (a second place that pinned
digit-in-Graph behaviour) was updated the same way for the style half (`Shift+5`). Nothing was
weakened: both tests now cover more combinations than before.

### Validation
Live: mode after pressing `1` inside Graph `Graph → Chat`. Graph navigation keys
(`↑↓←→`, `+`/`-`, `0`, `F`, `Enter`) are untouched and their tests still pass.

### Limitation
`Shift`+digit is only meaningful in Graph (elsewhere it is ignored rather than switching style
silently). Digits are suppressed while any text field *or* either α slider has focus, which is
deliberate: an arrow key must move the control the user is on.

---

## 9. Validation actually run

All commands from the repo root with `/home/user/.venv-laya/bin/python`, on the final tree.

| Suite | Command | Result |
|---|---|---|
| Unit / API / decision / integration / property / architecture | `pytest tests --ignore=tests/real --ignore=tests/browser` | **674 passed, 1 skipped** in 22.10 s (baseline 659 passed) |
| Browser (Playwright) | `pytest tests/browser` | **40 passed** in 101.55 s (baseline 33 passed) |
| TypeScript | `npx tsc --noEmit -p web` | **clean** |
| Production bundle | `npm --prefix web run build:single` | `noema.js` **237.91 kB** (73.84 kB gz), `noema.css` **32.35 kB** (6.81 kB gz) — baseline 232.99 kB / 30.84 kB, i.e. +4.92 kB JS, +1.51 kB CSS |
| Implementation verifier | `python verify_implementation.py` | **35/35 PASS** (baseline 33/35) |
| Real-model tests | not run | `tests/real` needs torch and downloaded weights — forbidden in this environment |

**Newly executed vs previously reported.** The 674/40/clean/35 correspond to this tree and were
run after the last edit; they are not carried over from the audit. The audit's numbers
(659, 33, clean, 33/35) are quoted only as the baseline column.

**Test delta:** +15 Python tests (11 unit, 4 API) and +7 browser tests, of which 2 are rewrites of
tests that pinned the broken contract. No test was deleted or weakened; the two rewrites are
justified in §8 and §7.

---

## 10. The audit-script stale expectations

`verify_implementation.py` reported two failures at the baseline. Both were stale expectations,
and both were repaired because leaving them makes the script unusable as a gate:

1. **`suite passes` → `exit 2`.** The check ran `pytest tests/` in one interpreter, which
   collects `tests/real` (torch, no weights → collection error) *and* runs Playwright before the
   decision-provider tests, whose `asyncio.run` calls then fail with "cannot be called from a
   running event loop" — an artefact of two event-loop drivers in one process, not a product
   defect. The check now runs the CPU suite and the browser suite as **two subprocesses**, both
   of which must pass. This is stricter than before, not looser: a real failure in either half
   still fails the check.
2. **`R-04: changed prompt recomputes from divergence` → `recompute@0`.** The expectation asked
   for `from_token == 2`; the compiler returns `0` because the adapter does not accept a prefix
   on a configuration change (`core/compiler/plan.py`: "the rebuild starts at zero and the plan
   says so"). The check now asserts `from_token == 0` **and** `analysis_from_token == 2`, i.e.
   the dirty position is still published — a stronger assertion than the stale one.

---

## 11. Regressions and things deliberately not done

* **No regressions observed.** The Phase 1.2 payload contract, cache/checkpoint behaviour, the
  six graph styles (ids identical across styles), mobile layout (no horizontal overflow at 390 px,
  Compare stacks below 900 px) and the refusal path all still pass their existing tests.
* **Phase 1.2 is intact and was strengthened, not bypassed:** the client still sends
  `continue_from_parent` + the parent id + new text only, never token ids; the server still
  reports `source == "parent_history+appended_text"` (or `reused` when the whole prefix was
  cached). Removing the browser-side prompt reconstruction removed the last client code path that
  assembled a token prefix from text.
* **Not done, on purpose:** no fan-out, no conversation list, no streaming, no SSE/WebSocket, no
  α-direction research, no VRAM/model work, no coverage floor, no repo-wide lint cleanup, no new
  dependencies, no LAYA work, no Phase 1.7 work.
* **Leftover, recorded honestly:** the Compare differing-fields table still shows `—` for the two
  side values (§5); every Reality in a conversation is prefetched rather than windowed (§2); the
  α direction is still arbitrary (§7).

---

## 12. Lint and type baseline (and where CI belongs)

Measured on the final tree, with the versions available here (`ruff 0.17.6`, `mypy 2.4.1`):

| Tool | Result | vs `e0c15b9` |
|---|---|---|
| `ruff check .` | **653** findings (629 excluding `tests/real`) | **653** at `HEAD` — unchanged repo-wide |
| ruff on changed files | `core/reality/model.py` 9, `api/app.py` 12, `tests/api/test_api_contract.py` 1, `tests/browser/test_ui_browser.py` 9, `tests/unit/test_replayability_notes.py` 0, `verify_implementation.py` 6 | identical rule-by-rule to `HEAD` (diffed per file); new file clean |
| `mypy core api adapters` | **47 errors in 8 files** | **47 in 8 files** at `HEAD` (verified by stashing the diff) |

No new lint or type finding was introduced, and no unrelated code was touched to improve a
number. This is a baseline, not a cleanup: the repo-wide counts are high and that is Phase 1.6.2's
job.

**Recommendation for Phase 1.6.2 (CI):** pin `ruff`/`mypy` versions in the project config; either
fix or explicitly `ignore` each current finding *with a reason*, so the counts never move silently;
add a workflow that runs the four gates this phase ran by hand — `pytest tests --ignore=tests/real
--ignore=tests/browser`, `pytest tests/browser` **in a separate job** (the event-loop reason in
§10 is why), `tsc --noEmit`, `vite build:single`, plus ruff and mypy — and a coverage floor on
`core+api+store`. `verify_implementation.py` should be one of the CI steps now that it reports
truthfully.

---

## 13. Screenshots (committed, live, current build)

`docs/screenshots/phase161/`

| File | Shows |
|---|---|
| `01-chat-six-cards-with-text.png` | Six-Reality conversation, every card carrying its own recorded text, replay verdicts, `EXACT TOKEN CONTINUATION` composer |
| `02-compare-two-outputs.png` | Compare: two recorded outputs side by side, ids, token counts, verdict chips, differing-fields table |
| `03-control-panel-perturbation.png` | The `PERTURBATION  α 0.60` row, the operable dial, the `arbitrary direction` chip and the full disclosure |
| `04-graph-with-shift-style-keys.png` | Graph: style buttons reading `⇧1 … ⇧6`, legend `shift+1–6 style · 1–4 workspace` |
| `05-chat-replay-verdicts.png` | Three runs in one conversation: `replay unavailable` (paused/guardrail), `replay exact`, `replay config_equivalent` (sampled) |
| `06-mobile-chat-cards.png` | 390 px: cards with text, no horizontal overflow |

---

## 14. Readiness

| Dimension | Before | After |
|---|---|---|
| Can a first-time user see the conversation? | 1–2 cards of 6 | **every card** |
| Can a returning user branch from an existing Reality? | no, permanently | **yes, on the server's exact prefix** |
| Does the graph tell the truth about relations? | continuations mislabelled as forks | **correct relation per operation** |
| Can two trajectories be read against each other? | metadata only | **both texts, side by side** |
| Does the replay verdict explain itself truthfully? | "sampled" for paused greedy runs | **names state, fault, then decoding** |
| Is the α control operable and honest? | no / no | **yes / disclosed as exploratory** |
| Can a keyboard user leave Graph? | no | **yes** |
| Product-loop readiness | 6.5 / 10 | **7.6 / 10** |
| Real-model readiness | unchanged | unchanged (needs a GPU host and weights) |

**Phase 1.7 (real-model execution) is not blocked by anything in this phase, and not enabled by
it either.** The product loop now shows what the product claims, which is what 1.6.1 was for. 1.7
still depends on an external prerequisite this environment cannot satisfy — a qualified host with
the weights — and on Phase 1.6.2's gates so that the first real-model run lands on a tree with CI.
Recommended order: **1.6.2 (one day) → 1.7 on a qualified host.**
