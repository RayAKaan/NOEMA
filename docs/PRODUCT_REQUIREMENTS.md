# NOEMA — Product Requirements

Status: Phase 0 baseline. Scope is deliberately narrow: this document describes **Slice 0**
(a shippable vertical slice) and marks everything else as deferred with a reason.

---

## 1. Positioning

**Category:** AI interaction platform for exploring generation.

**One-line:** *Ask once. See several honest answers. Keep the one you want.*

**Who it is for, in order of revenue probability:**

| Segment | Pain it removes | Willingness to pay |
|---|---|---|
| Writers / creators | Re-prompting to get a different tone or angle; losing good variants | Medium — subscription |
| Analysts / researchers | Comparing framings of the same question with provenance | High — pro tier |
| Power users / tinkerers | Control beyond a prompt, without a research notebook | High — control tier |
| Developers | An API for branching generation | Highest per-seat, smaller count |
| General AI users | A better assistant | Low — free tier acquisition |

**Not for:** users who want an agent that does things; users who want a blank-slate
research tool. Both exist and both are served well elsewhere.

---

## 2. Core user journeys

### J1 — First run (must work with zero learning)
Open → type a question → read a streaming answer → done.
*No* graph, *no* controls, *no* terminology. Acceptance: a first-time user reaches a
useful answer in < 30 s without a tutorial.

### J2 — Fan out (the paradigm moment)
After an answer, one click: **Explore**. Four sibling generations appear, same prompt, four
different validated configurations. Streaming in parallel. User compares and picks one.
*Acceptance:* all four are labelled with what makes them different, in plain language, and
the label matches the configuration the backend actually used.

### J3 — Steer forward
User adjusts a control **during** generation. The interface states: which intervention is
now active, from which token, that earlier text is unchanged, and (if applicable) that the
runtime is recomputing rather than continuing.
*Acceptance:* the claim in the UI is verifiable against `exp3`'s contract — prefix
identical, future diverges, and the UI never says "instant".

### J4 — Fork from the middle
User clicks a token inside an existing answer, chooses a configuration, forks.
*Acceptance:* the resulting Reality's text equals a from-scratch generation under that
configuration (Contract A/B in `exp2`), or the UI has told the user it recomputed.

### J5 — Keep and return
User saves a Reality. Later, from history, the same configuration can be re-run on a new
prompt, and the new generation is labelled with its honest relationship to the original
(same config, different seed/sampling → not bit-identical; see §10.3).

### J6 — Compose (deferred, Phase 6)
Two saved configurations → combined → presented as a **new experiment**, with the original
pair's measured effects and a warning that combined effect is not additive.

---

## 3. Interaction paradigm (summary — full spec in `INTERACTION_MODEL.md`)

The unit of work is a **Reality**: a reproducible inference configuration *plus* its
trajectory. The user's loop is **Intent → Configure → Generate → Explore → Compare →
Keep**. Three interface modes are three views of one graph:

- **Chat** — linear, familiar, hides the graph.
- **Explore** — conversation and graph side by side.
- **Graph** — the full space, zoomable.

Progressive disclosure has exactly two levels: **Everyday** (2–4 named controls, each with a
validated effect summary) and **Advanced** (layers, strengths, schedules, spans, logit
biases). Nothing in Everyday requires knowing what a residual stream is.

---

## 4. Controls: what ships and what does not

This is the most consequential table in the document. It is driven by the evidence in
`RESEARCH_REGISTER.md`, and it **contradicts several controls proposed in the brief**.

### Ships in Slice 0 (Everyday)

| Control | Mechanism | Why it qualifies |
|---|---|---|
| **Perspective direction** `α·v` | residual-stream steering, validated vector | Measured effect + measured reliability across ≥6 prompts; ships with its measured score |
| **Strength** (3 fixed steps, not a free slider) | α ∈ {low, mid, high} from the measured safe envelope | Free sliders invite users into the degeneration cliff (R4). Fixed steps are honest. |
| **No-steering baseline** | α=0 | Always available; the comparison anchor |
| **Sampling temperature** | plain parameter, honestly labelled as not an intervention | Familiar, and it establishes the taxonomy |
| **Continue / branch / fork** | scheduler + cache logic | Reliable, provenance-checked |

### Advanced (opt-in, behind an explicit boundary)

| Control | Mechanism | Caveat surfaced in UI |
|---|---|---|
| Layer selection + per-layer strength | residual steering at chosen layer | Effect is layer-dependent and unvalidated off the tested layers |
| Token-position scope (all / last / span) | hook position mask | "prefill-only" vs "every step" must be explicit (R5 Contract C) |
| Logit bias / token bans | LogitsProcessor | Reliable, but listed separately as **not** an activation intervention |
| Attention span bias | pre-softmax score bias | **Carries a degeneration warning**; R2 |
| Per-step schedules | step-indexed coefficient | R6: effect may lag by several tokens |

### Explicitly NOT shipped, and why

| Brief's control | Verdict | Reason |
|---|---|---|
| §4.1 "click a word to increase its influence" as an everyday control | **No** (Advanced only, guarded) | Every effective setting destroyed the output (R2) |
| §4.7 "creativity", "analytical depth", "conciseness", "response structure", "unconventional association" sliders | **No** | No evidence of independent, stable axes. These are the most-specified and least-supported controls in the brief. Shipping them would mean prompt injection wearing a costume — §10.1 violation. |
| §4.3 SAE feature sliders | **No** | Weakest method by external benchmark (R9) |
| §3.5 combined-vector control presented as sum of effects | **No** as described | Non-additive; ships as "new experiment, unknown outcome" in Phase 6 |

**Replacement proposal:** instead of five aesthetic sliders, ship **two or three
*materially distinct, measured* perspective directions per model**, each with a validation
card. Fewer controls, each true. This is a smaller product that is not lying.

---

## 5. Reality model (product view)

A Reality is what a user saves. Minimum fields the UI must be able to show:

- what was asked (prompt, conversation context)
- what configuration was used, in plain language **and** in technical detail
- what it produced (full text, token count, timings)
- **what it is related to** (parent, siblings, children)
- what it cost (tokens, seconds, and money if hosted)
- whether it can be reproduced exactly, approximately, or only in kind

Full schema: `REALITY_STATE_SPEC.md`.

Product rule: **if the UI cannot render a field honestly, the field does not get invented.**
E.g. we never show "confidence" for an answer; we show sampling settings and seed status.

---

## 6. Graph interactions (product view)

Required in Phase 2, not Slice 0: pan/zoom, select, inspect ancestry, compare two nodes,
branch from a node, filter by configuration, find "the other branch from this point".

Non-negotiable: the graph shows **actual parent-child relations from the store**, never a
layout-derived guess. Six visual styles are six renderers over one graph model
(`GRAPH_ENGINE_SPEC.md`) — if a style cannot express real edges faithfully (e.g. an orbital
layout that implies false convergence), it does not ship.

---

## 7. Commercial scope

**Tiers (pricing deferred to real cost data — see `RISKS.md` R-6):**

| Tier | Promise | Constraint that makes it viable |
|---|---|---|
| Free | Chat + limited fan-outs/day | Small model, low α catalogue, shared queue |
| Pro | Unlimited chat, full fan-out, saved Realities | Mid-size model |
| Control | Advanced surfaces, schedules, exports, API | Higher GPU share; guardrails required |
| Developer | API/SDK access to the control layer | Separate rate-limited plane |

**Deployment reality:** hosted GPU (H100-class for the MIA path per R8), not local. The
GTX 1650 machine is a dev target only. A "bring your own GPU" worker mode is a plausible
Pro/Control feature but is not designed until the hosted path works.

**Unit economics are not estimated in this document.** Doing so before measuring
tokens/sec/GPU and fan-out depth would be fabrication. §11 asks for cost investigation
first, and that investigation needs a GPU (Phase 1).

---

## 8. Non-goals for Slice 0

Explicitly out of scope so the slice stays small: multi-user accounts, billing, the graph
renderer, SAEs, attention interventions, combination, collaboration, mobile, multimodal,
API/SDK, model marketplace, fine-tuning, agents/tools.

---

## 9. The §17 final product test, scored against Slice 0

The brief's ultimate test ("help me develop a new theory for why a civilisation might
disappear"). How Slice 0 does, honestly:

| Required behaviour | Slice 0 | Note |
|---|---|---|
| Normal conversational response | ✅ | Chat mode |
| Influence how the next generation develops | ✅ | Perspective control, live |
| Explore a more scientific direction | ⚠️ | Only if a validated "analytical" direction clears the reliability bar in Phase 1; otherwise the honest answer is "not yet" |
| Explore a more philosophical direction | ⚠️ | same |
| Explore a completely different direction | ✅ | Fan-out with different configurations + temperature; a genuinely different trajectory |
| Adjust controls **while** generating | ✅ | Verified honest (R6), with the lag caveat |
| Branch from a particular point | ✅ | Fork with correct invalidation (R5) |
| Combine configurations | ❌ | Phase 6 |
| Compare outcomes | ✅ | Side-by-side |
| Continue the most interesting trajectory | ✅ | Continue from a chosen Reality |
| Save the Reality | ✅ | Full provenance |
| Graph makes it visible and navigable | ❌ | Phase 2 |

**So Slice 0 satisfies 7 of 11 fully, 2 partially, 2 not at all.** It is a real demonstration
of the paradigm without the graph, and it does not require any of the unreliable mechanisms
to be presented as reliable. That is the correct smallest product.
