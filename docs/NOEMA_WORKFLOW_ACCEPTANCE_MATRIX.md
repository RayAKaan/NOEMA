# NOEMA Workflow Acceptance Matrix

> **Post-sweep note (Phase 1.6.1).** W2, W3, W5, W6 and W7 changed after this audit; each section
> now carries a **1.6.1** line stating what was re-observed, and the roll-up reflects the new
> classes. Detail: `docs/PHASE_1_6_1_PRIORITY_PRODUCT_DEFECT_SWEEP.md`.

**Date:** 2026-11-18 · commit `c67143c` · evidence from a live instance (FastAPI :8001, stub
adapter, headless Chromium) plus the executed test suites.

Vocabulary, used strictly:

| Class | Definition |
|---|---|
| **WORKING AND VERIFIED** | completed end to end today, with a passing automated test *and* a live observation |
| **IMPLEMENTED BUT NOT FULLY VERIFIED** | the code path exists and executes, but the claim it makes cannot be confirmed in this environment |
| **PARTIALLY WORKING** | completes only under a condition the user cannot always satisfy, or completes with a known defect |
| **BROKEN** | reachable but does not do what it says |
| **MISSING** | not present |

---

## W1 — Start a Reality

**Class: WORKING AND VERIFIED** (stub) / **IMPLEMENTED BUT NOT FULLY VERIFIED** (real model)

| Step | Observed | Evidence |
|---|---|---|
| Type a prompt and press Generate | composer locks, `…` shown | browser test `test_loading_state_during_generation` |
| Server prices the plan | `{"kind":"recompute","from_token":0,"reasons":["fresh_root"],"disclosures":[…],"digest":"sha256:2644…"}` | live HTTP |
| Client echoes the digest and executes | Reality created, turn 0, `stop_reason` recorded | live HTTP |
| Card appears with plan + text | yes | screenshot `phase16/01-chat.png` |
| Failure creates no phantom node | yes | browser test `test_refusal_is_rendered_and_creates_no_phantom_reality` |
| Simulated output labelled | chip on every card + one global badge | browser test `test_simulated_output_is_labelled` |

Limit: the model is the deterministic stub; the real-model path is unexecuted here.

---

## W2 — Continue a conversation

**Class: WORKING AND VERIFIED**

| Step | Observed | Evidence |
|---|---|---|
| Keep typing and Generate | client sends parent id + `continue_from_parent`, *text only* | `ChatView.tsx`, browser test `test_a_continuation_sends_its_parent_and_not_an_accumulated_prompt` |
| Server resolves stored ids | `token_provenance: parent_history+appended_text`, `appended 29 tok`, `prompt 60 tok` | live runtime document |
| Plan is reuse from the resume point | `planned reuse from 27 · extension · 27 reusable / 18 rebuilt · source checkpoint` | live HTTP |
| Execution restores the durable checkpoint | `restored_from_checkpoint: true`, `restore_source: durable_store` | live HTTP |
| Plan and observation agree | `agreement` block, `extension · reused · exact ids` chip | screenshot `phase16/22-runtime-expanded.png` |
| Works across a server restart | yes, same store dir | live restart test |
| Relation recorded correctly | `continuation` (was always `fork` until 1.6.1) | api + browser `test_a_continuation_is_recorded_as_a_continuation` |

**1.6.1.** Re-observed with the fixed client: the request body carries
`relation: "continuation"`, the stored document says `continuation`, and the card's relation chip
reads it from the backend record. Nothing else in this workflow changed.

Limit: reuse *exactness* (that a reused run equals a clean recompute) is unproven on the stub by
design and is asserted only in `tests/real` (blocked).

---

## W3 — Branch / fork from a Reality

**Class: WORKING AND VERIFIED (stub) — re-classified in Phase 1.6.1**

| Step | Observed | Evidence |
|---|---|---|
| `FORK FROM HERE` on a card | composer shows `branching from r_…`, `FORK · EXACT PREFIX` chip, parent set | browser test `test_a_fork_works_after_a_reload` |
| Generate a divergent continuation | new child node, sibling appears in Explore | live: 6-node graph with two branches |
| Fresh prompt from a parent (no shared text) | **422 `CAPABILITY_UNSUPPORTED` "the prompts share no tokens: this is not a branch of the parent"** | live HTTP |
| Fork after a page reload / from another session | Generate **enabled**; the client sends only the new text and the server resolves the parent's stored ids | browser test `test_a_fork_works_after_a_reload`; live measurement |
| Relation recorded | `fork` for an explicit branch, `continuation` for a continued conversation | `test_a_fork_is_recorded_as_a_fork_and_stays_a_sibling`, `test_a_continuation_is_recorded_as_a_continuation` |
| Cache behaviour on a fork | `reused` when the parent's whole prefix is already cached, otherwise `parent_history+appended_text` | live runtime documents |

**1.6.1.** Two of the three defects that made this path a dead end are gone: the client no longer
reconstructs a prompt from text (F4 — the reconstruction was deleted, not persisted), and it no
longer labels every child a `fork` (F6). The remaining limitation is F5: the compiler cannot
resume a *divergent* prefix (`accepts_prefix_on_config_change=False` in both adapters), so a fork
whose new text is unrelated to the parent is still refused with `context_unrelated` — a documented
refusal, not a silent failure. Fan-out remains absent (W4).

---

## W4 — Explore alternatives

**Class: PARTIALLY WORKING** (browsing) / **MISSING** (generating alternatives)

| Step | Observed | Evidence |
|---|---|---|
| See the conversation in Explore | yes, three panes | screenshot `phase16/02-explore.png` |
| See siblings of the selection | yes; honest empty state with a `FORK THIS REALITY` action | live |
| Graph inside Explore | 457×718 canvas, 6 nodes, 0 off-canvas | live measurement |
| Ask for N generated alternatives | **no such control exists anywhere** | `grep -r "fanout" web/src` → type only |
| Compare alternatives side by side | metadata only, no text | see W6 |

"Explore" currently means *browse what exists*. The word implies generation, and the relation
enum even contains `fanout`, but nothing can produce one.

---

## W5 — Generation steering

**Class: IMPLEMENTED BUT NOT FULLY VERIFIED** — and the honest statement is narrower than that

Two things must be separated, because the product's own spec does.

**Prompt-level intervention: MISSING.** There is no prompt rewriting, no system-prompt control,
no few-shot injection, no "make this more X" that edits text. `Kind.PROMPT` exists in the schema
precisely so it can be named and refused by the adapter.

**Inference-time intervention: mechanism verified on the stub, semantics absent.**

| Property | Status | Evidence |
|---|---|---|
| α changes generation, deterministically | **verified** | stub: α 0.60 → `slcjyccccycj`, α 1.60 → `ydiiiiiliii` for the same prefix |
| Intervention is applied at a hook, not to the prompt | **verified in code** | `hf_hooks.py:598–622` (pre/post hooks, attention bias), `fakemodel.py:370–375` |
| Layer / stream / token range are honoured | **verified** | masks recorded with `token_range` per Reality, e.g. `tok 50–71`, `tok 93–105` |
| Unsupported kind/stream is refused, not inert | **verified** | compiler capability gate; `mlp_out` absent on the stub and explained in the UI |
| The direction is a *validated* semantic vector | **false** | `hf_hooks.py:647–670`: unit vector from `sha256(vector_ref)` |
| Effect reproduces on real weights | **unverified here** | `tests/real/test_hf_hooks_interventions.py` (19 tests) cannot collect |
| α's magnitude is meaningful | **unverified** | no calibration, no dose–response measurement |
| UI states the above | **yes, since 1.6.1** | panel says `perturbation α`, chip `arbitrary direction`, full disclosure sentence (`data-testid="alpha-honesty"`) |
| α control is operable and coherent | **yes, since 1.6.1** | dial and slider share one envelope/step/value; pointer + keyboard; `aria-valuenow` |

**1.6.1.** The last two rows changed. The interface now says so: the control is labelled
`perturbation`, the direction is named as hash-derived from `vec:ui:L{layer}:{stream}`, and the
panel states that it was not extracted from any behaviour, has not been validated, and that no
semantic effect is claimed. The dial is operable and shares one value and one range with the
slider, so the control no longer implies precision it does not have.

So: *inference-time control is mechanically real and honestly plumbed; it has no semantics, and
the interface now says exactly that.* That sentence is unchanged, but it is no longer a
disclosure the product was withholding.

---

## W6 — Compare two Realities

**Class: WORKING AND VERIFIED (stub) — re-classified in Phase 1.6.1**

| Step | Observed | Evidence |
|---|---|---|
| Pick two Realities | selectors populate from the graph | live |
| Structural diff | `SAME CONFIG: false`, `DIVERGENCE @ 59`, `2 DIFFERING FIELDS` | screenshot `phase16/21-compare.png` |
| Field values with head/tail + divergence offset | `sha256:7a25c… (71 ch) · differs @ 7` | live |
| Identical runs | explicit "No differing fields reported" with the reason | live (reused vs recomputed run of the same config) |
| **See what each branch generated** | **both texts, side by side, since 1.6.1** | browser test `test_compare_shows_both_recorded_outputs`; screenshot `phase161/02-compare-two-outputs.png` |
| Outputs remain readable when unequal or long | independently scrollable columns, `pre-wrap`, stacked below 900 px | live at 1440 px and 390 px |
| Missing / failed document | stated per column, never as an empty output | `document unavailable — <reason>` |
| Sibling shortcut | pre-fills both slots | live |

**1.6.1.** The backend still answers the precise question ("which recorded fields differ"), and
the view now also answers the user's ("what did each say") without inventing the third one
("which is better"): the two recorded texts are shown verbatim with their ids and token counts,
and no causal or evaluative claim is attached. What remains is that the differing-fields table
still shows `—` for the two side values.

---

## W7 — Graph navigation across all six layouts

**Class: WORKING AND VERIFIED**

| Step | Observed | Evidence |
|---|---|---|
| Press `Shift`+`1…6` in Graph | six different arrangements of the same 6 nodes | screenshots `phase16/11-…-16-*.png`; `phase161/04-graph-with-shift-style-keys.png` |
| Data identical across layouts | same nodes, edges, labels, selection, α radius | measured per style |
| Nothing off-canvas | 0 off-canvas in all six | measured per style |
| Selection survives a style change | yes | browser test `test_style_switch_preserves_the_same_nodes` |
| Zoom / pan / fit / centre | keys, buttons, wheel; readout updates | measured |
| Keyboard traversal + focus ring | yes | browser test `test_graph_markers_take_keyboard_focus_with_a_visible_ring` |
| Ancestry highlighting | warm path + dimmed siblings + caption plates | visual |
| Empty state | named, no decorative graph | code + browser test |

Limitations (not failures): no search/filter/collapse/minimap; origin-relative zoom; caption
collision in Orbital.

**1.6.1.** Digits `1–4` now switch workspace from inside Graph and styles moved to
`Shift`+`1`–`6` (F12); the two sets are separated by a modifier rather than by location, and the
on-screen affordances (`⇧1`…`⇧6`, legend, rail tooltip) match. The limitation that used to be
listed here is gone; the layout limitations above remain.

---

## W8 — Inspect provenance

**Class: WORKING AND VERIFIED**

| Step | Observed | Evidence |
|---|---|---|
| Identity / model / config / masks | nine inspector sections, every field three-state | screenshot `phase16/22-runtime-expanded.png` |
| Planned vs observed kept separate | two blocks, never merged | runtime document |
| Coverage in positions with a balance check | `reusable + rebuilt = request` | `CoverageTable` |
| Token provenance | `EXACT IDS`, parent, appended 29 tok, sequence digest, tokenizer | live |
| Checkpoint state vocabulary | `durable kv cache` with a tone, `absent`/`expired`/`corrupt` distinguished | code + live |
| Verification only after it ran | `not performed` before, populated after | browser test `test_no_verification_is_claimed_before_one_runs` |
| Source of every value named | `Where each value comes from` table | live |
| Replayability claim | computed (`exact` for a completed greedy run) | live |
| Replayability *reason* | the server's own sentence and its basis (state, stop reason, sampling, fault) | 1.6.1: `replay_note` + `replay_basis`; a paused greedy run now reads "stopped before finishing… halted by the repetition guardrail", never "sampled" |

This workflow is the strongest in the product and should be the reference standard for the rest.

---

## W9 — Recovery

**Class: PARTIALLY WORKING**

| Step | Observed | Evidence |
|---|---|---|
| Durable checkpoint written after a run | `checkpoint written`, `checkpoint.persisted` event | live |
| Next continuation restores it across a process restart | yes | live |
| Restore may decline and the decline is named | `cache.reuse_declined` with a reason | code + integration tests |
| Guardrail truncation crops the cache rather than lying | `cache.cropped_to_record` | code |
| Verify a reused run against a clean recompute | endpoint exists; stub returns `verified:false` + caveat | live + integration test |
| Recover a *failed* run in the UI | **no affordance** | no retry, no resume button, no error card action |
| Recover from a corrupt/expired checkpoint | handled and reported by state vocabulary | code (`rejected`/`expired`/`corrupt`) |

Mechanically the recovery story is the best-tested part of the backend. In product terms there is
no recovery *experience*: when something fails, the notice says what happened and offers nothing.

---

## W10 — Full session and restart

**Class: PARTIALLY WORKING**

| Step | Observed | Evidence |
|---|---|---|
| Reload the page | conversation id, selection, style and config restored from `sessionStorage` | code + live |
| Server restart with the same store | all Realities, edges and checkpoints recovered (3/3 and 6/6 nodes) | live |
| Open a *previous* conversation | **impossible** — no list, no switcher | code |
| Recover the prompt record after a reload | **no longer needed** — 1.6.1 removed the client-held `prompts` map; a fork or continuation asks the server for the parent's stored ids | browser test `test_a_fork_works_after_a_reload` |
| Survive a host reboot | **no** by default — store lives in `/tmp/noema-store` | code |
| Start a new conversation | works, but the previous one becomes unreachable | code |
| Cross-browser / cross-machine | no (ids are local to `sessionStorage`) | code |

Technically, persistence is real and was demonstrated. Product-wise, a session is a single
conversation that survives until you start another one, at which point it is gone. Phase 1.6.1
removed the one piece of client state that did *not* survive a reload; the conversation list is
still absent and is Phase 1.12.

---

## Roll-up

| # | Workflow | Class |
|---|---|---|
| 1 | Start a Reality | WORKING AND VERIFIED (stub) / NOT FULLY VERIFIED (real model) |
| 2 | Continue | WORKING AND VERIFIED |
| 3 | Branch / fork | WORKING AND VERIFIED (stub); divergent-prefix resume still refused (F5) |
| 4 | Explore alternatives | PARTIALLY WORKING (browse) · MISSING (generate) |
| 5 | Generation steering | IMPLEMENTED, NOT FULLY VERIFIED; no semantics (now disclosed); no prompt-level control |
| 6 | Compare | WORKING AND VERIFIED (stub); both outputs shown; side values in the field table still `—` |
| 7 | Graph navigation, six layouts | WORKING AND VERIFIED |
| 8 | Inspect provenance | WORKING AND VERIFIED |
| 9 | Recovery | PARTIALLY WORKING |
| 10 | Full session / restart | PARTIALLY WORKING |

**After Phase 1.6.1: six workflows are fully verified (W1 on the stub, W2, W3, W6, W7, W8). Two
are partial (W9, W10). One is unverified by nature (W5 — the mechanism is real, the semantics do
not exist, and the interface now says so). Two capabilities are still absent in the form the
product's own documents require: fan-out generation (inside W4) and prompt-level steering (inside
W5).**
