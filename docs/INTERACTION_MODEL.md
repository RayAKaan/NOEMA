# NOEMA — Interaction Model

The interaction model is the product. This document specifies it precisely enough to build
and test, and it names the places where the honest system differs from the brief's
aspirational version.

---

## 1. The cycle

```
        ┌──────────────────────────────────────────────┐
        │                                              │
   Intent ──▶ Configure ──▶ Generate ──▶ Explore ──▶ Compare ──▶ Keep
        │        │             │           │           │         │
        │        │             │           │           │         └─ Reality saved
        │        │             │           │           └─ side-by-side, diff, score
        │        │             │           └─ fan-out, steer, fork
        │        │             └─ stream, pause, resume, interrupt
        │        └─ 0–4 named controls, never a form
        └─ natural language, no system prompt engineering
```

Rules that make this a paradigm rather than a workflow:
- **Every transition is reversible.** Config changes never destroy the trajectory.
- **Every arrow produces a node.** Nothing happens off the record.
- **Configuration is cumulative, not re-sent.** Steering the future does not re-issue a prompt.

---

## 2. The Reality

A **Reality** is the product-visible unit: a configuration + a trajectory + provenance.

```
Reality
├── id, created_at, label (user-editable, default "Perspective: analytical, mid")
├── parent: RealityId | null
├── relation: root | continuation | fork{at_token} | fanout{sibling_of} | combine{a,b}
├── config:   { model, revision, sampling, interventions[], schedules[], seed }
├── execution:{ runtime, precision, batch, cache_lineage, recomputed_from_token|null }
├── content:  { text, tokens[], start_token, end_token }
├── validation:{ effect_estimate, reliability_n, reliability_notes, flags[] }
└── cost:     { prompt_tokens, gen_tokens, seconds, gpu_ms }
```

`cache_lineage` and `recomputed_from_token` are not bookkeeping trivia — they are what let
the system tell the truth about a fork (see `REALITY_STATE_SPEC.md` §4).

---

## 3. Three modes, one graph

| | Chat | Explore | Graph |
|---|---|---|---|
| Mental model | a conversation | a conversation + its alternatives | the whole space |
| Graph visible | no | side panel, current Reality highlighted | full canvas |
| Controls | Everyday | Everyday + inline adjust | both + filters |
| Primary action | send | fan out, fork | navigate, compare, branch |
| Must be usable on day 1 | **yes** | optional | no |

Mode is a property of the *view*, never of the data. A user can do everything except
multi-node comparison in Chat.

**Anti-requirement:** the graph must never be the only way to reach a feature. Any feature
reachable from a node's menu must also be reachable from Chat.

---

## 4. Controls: the two-level rule

**Everyday** — at most 4 controls, each with:
- a plain-language name ("Perspective: technical")
- three discrete positions, not a free slider
- a one-line measured statement ("tested on 6 prompts on this model: strong effect on 4,
  no effect on 2")
- a visible **baseline** state

**Advanced** — everything else: layer index, α as a float, token spans, per-step schedules,
logit biases, attention span bias (with warning), raw JSON import/export.

Why discrete steps: R4. A continuous slider's last 20 % is a degeneration cliff. Discrete
steps let us place the maximum at the last validated point. The mapping from
`{low, mid, high}` to α is *per model and per vector*, stored in the Capability Registry,
and shown in Advanced.

---

## 5. Living with the honesty rules

### 5.1 Live steering (works, with lag)
While a generation streams, an Everyday control can be moved. The UI must show:

| Element | Content |
|---|---|
| Active chip | `Perspective: critical · mid · from token 42` |
| Retroactivity statement | "Tokens 1–41 are unchanged." (true — R6) |
| Expectation setting | "Changes usually appear within a few tokens, not instantly." (true — 6-token lag measured) |
| Recompute badge | shown **only** if the runtime had to recompute; otherwise absent |

### 5.2 Forking (must never lie)
When forking at token *k* with a changed configuration, the compiler decides:

- **reuse** (edit affects only > k at every touched layer): continue from cache. Cost ~decode only.
- **recompute** (edit affects any position ≤ k): re-run from the branch point or from the
  prompt, as required. UI shows: "Recomputed 41 tokens because this change would have
  affected text you already had."
- **reject** (unsupported for this model/runtime): never shows the option.

The UI never presents a recomputed Reality as if it were a cached continuation. Per R5,
both look equally plausible; only provenance distinguishes them.

### 5.3 Fan-out
One click on a finished answer → 3–5 siblings. Rules:
- Siblings must differ in a **user-comprehensible** way, labelled before they finish:
  *Technical*, *Critical*, *Exploratory*, *Baseline*, *Different-seed*.
- Streaming is parallel but the UI shows per-sibling progress, not a single spinner.
- If a sibling's configuration is unvalidated for the model, it is **not offered**; the
  button count drops rather than the honesty.
- Cheap first, then deep: siblings generate the first ~40 tokens; the user can "continue"
  a sibling to full length. This keeps fan-out affordable on small GPUs.

### 5.4 Comparison
Two-node minimum, up to five. Shows: text diff, configuration diff (as a list of changed
interventions with measured effects), generation stats, and a plain sentence summarising
*how they differ mechanically* ("these differ only in perspective strength: mid vs high").
No quality ranking is implied. NOEMA does not declare a winner.

### 5.5 Combining (Phase 6)
Presented as: "Combine *Critical* + *Technical*" → result is created as a **new Reality
whose effect is unknown until measured**, with the parent cards' reliability numbers shown
side by side and an explicit non-additivity note. Never "these two effects add up".

---

## 6. Language and naming

The vocabulary is part of the interaction design and must be enforced in code review.

| Internal | User-facing | Never say |
|---|---|---|
| Reality | *Reality* (branded, learnable in one tooltip), or "version" in Chat | "node" |
| intervention | "perspective", "control" | "steering vector" in Everyday |
| α | strength step (low/mid/high) | "coefficient" outside Advanced |
| fan-out | "Explore" | "batch inference" |
| fork | "Branch from here" | "snapshot" |
| recompute | "Rebuilt from token 41" | "cache miss" |
| degenerate | "This generation broke down — the model started repeating itself" | "guardrail triggered" |
| sampling temperature | "temperature" (it is a familiar word and it *is* the parameter) | "creativity" |

"Creativity" is banned from the UI. R3/R4: temperature increases variance, not creativity;
the perspective controls are not a creativity axis either.

---

## 7. Error and failure states (designed, not decorated)

| Situation | What the user sees |
|---|---|
| Intervention rejected as unsupported | Option absent from the menu; if reached by URL/API, explicit "not supported on {model}" |
| Degeneration detected | Generation pauses at the last coherent token, banner explains, offers: continue anyway, lower strength, or branch to baseline |
| Fork requires recompute | Badge + one-line reason + estimated cost before committing |
| Model switched mid-Reality | Blocked: a Reality is bound to its model. Offer "start a new Reality with this prompt on {new model}" |
| Reproducibility caveat | "This was generated with sampling; re-running gives a different answer. Configuration is identical." |

---

## 8. What a first-time user sees

1. A single input field, one placeholder: *"What do you want to think about?"*
2. A model badge (default chosen by us, not required to understand).
3. Streaming answer.
4. Beneath the answer, exactly two affordances: **Explore** and **Branch from here**.
5. A one-time inline hint after the first answer: *"Explore gives you the same question from
   four different angles. You can do this without rewriting anything."*

Nothing else on first run. No toolbar, no graph, no settings panel, no onboarding modal.
