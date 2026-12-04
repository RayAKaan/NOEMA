# NOEMA — Slice 0 Product Specification

**The goal of Slice 0 is not a feature list. It is proof that the paradigm is real, usable, and
honest** — with the smallest surface that can demonstrate it.

---

## 1. Scope decision (and the audit's influence)

The assignment asks for four sibling configurations. The audit established that:
- residual-stream steering is real but **selectivity varies per vector** (0.35–0.88),
- most candidate named controls would **fail** the `advanced → standard` gate,
- **no** measurement yet shows any intervention improves answer quality,
- attention interventions are `experimental`-only and destroy output.

Therefore Slice 0 ships **four configurations that are genuinely different and each honestly
labelled**, of which at most **two** are internal interventions:

| Sibling | Mechanism | Honest label | Evidence it differs |
|---|---|---|---|
| **Baseline** | none | "No intervention" | reference |
| **Perspective** | `activation_steer`, resid_pre, validated vector | "Shifts toward X; also shifted Y on 2/6 prompts" | exp1, exp9 |
| **Constraint** | `logit_bias` (e.g. suppress hedging tokens) | "Forbids these words" | exp1: 15/20 flips, banned tokens never emitted |
| **Resample** | sampling, temperature 0.9, fixed seed | "Different sample, same configuration as baseline" | definitional; labelled as sampling, not steering |

**If Phase 1 finds no vector passing selectivity ≥0.60**, the "Perspective" slot is replaced by a
second `logit_bias` (e.g. a different token constraint) and the UI says so. **We do not fabricate
a fourth distinct intervention.** The paradigm survives on three honest differences plus one
sample; the product must never invent a control to fill a grid.

---

## 2. The complete user journey (acceptance script)

Each step is an executable acceptance test (E2E-1…E2E-13 in `TESTING_STRATEGY.md`).

| # | Step | Must be true |
|---|---|---|
| 1 | Open NOEMA | Chat view, one input, no tutorial, no graph |
| 2 | Start a conversation | Streaming begins < 1.5 s (GPU) / < 4 s (CPU fixture) |
| 3 | Receive streamed response | Tokens appear incrementally; stop button works |
| 4 | Select **Explore** | 4 siblings offered, each **pre-labelled** before generation starts |
| 5 | 4 siblings from the same verified state | Identical `prompt_token_ids`, `model.revision`, `checkpoint_id` recorded for all 4 |
| 6 | 4 different configurations incl. baseline | `config_hash` differs pairwise; one is α=0 |
| 7 | Compare | Side-by-side text + a config diff in plain language + "what changed mechanically" |
| 8 | Select a trajectory | Focus moves; other three remain accessible, not deleted |
| 9 | Fork from a valid intermediate checkpoint | Fork point is a real committed token index with a live checkpoint |
| 10 | Change a supported future-generation setting | Only controls the registry marks supported for this model appear |
| 11 | Continue generation | Streams; if the edit touched the prefix, UI says **"Rebuilt from token k"** and why |
| 12 | Save as a Reality | Full provenance (§7 of the Reality spec) resolvable from the saved row |
| 13 | Reopen and inspect ancestry | Parent, fork token, sibling set, config, plan (reuse/recompute), replay status |

**Non-negotiable honesty assertions inside the journey:**
- Step 5: the four siblings must share a checkpoint id. If the runtime cannot prove it, the UI
  must say "generated from the same prompt" rather than "same starting state".
- Step 11: a recompute is always disclosed; a reuse is disclosed as "Continued".
- No sibling is ever labelled with a control that lacks a ControlCard.

---

## 3. Interaction design (minimum viable, not a mood board)

### 3.1 Chat (default)
- Message list, streaming reply, stop, regenerate.
- Below each assistant message: `Explore · 4` and `Branch from here`.
- Nothing else. No toolbar, no settings drawer, no graph.

### 3.2 Explore
- The chat stays on the left. The four siblings replace the message area, stacked or in a 2×2.
- Each sibling header: **name**, mechanism chip (`activation_steer` · layer 14 · α 0.35 /
  `logit_bias` / `sampling 0.9`), and a one-line reliability statement sourced from its
  ControlCard.
- Siblings stream **in parallel** with individual progress; no single spinner.
- Default to **short-first**: ~40 tokens each, then `Continue` on any one.
- Footer: `Compare all` · `Keep one`.

### 3.3 Compare
Two to five, side by side. Under the text, a mechanical diff:
> "These two differ only in **Perspective strength** (mid → high). Same model, same prompt, same
> sampling. Perspective measured on this model: positive on 4 of 6 test prompts."

No ranking. NOEMA never says which is better.

### 3.4 Branch
- Click a token → caret appears → `Branch from here`.
- Panel: what will change (controls), what it will cost ("rebuild from token 41 · ~0.4 s"), and
  the honesty line: *"Changing this affects text you already have, so it will be rebuilt."* or
  *"This only affects what comes next."*
- Confirmation is one click; the cost estimate is never hidden.

### 3.5 Reality history
- Reverse-chronological list, grouped by conversation, showing label, model, config chips, and
  a small ancestry strip (parent → this → children count).
- Filter: by model, by control, by replayability.

### 3.6 Saved Reality inspection
- Full text, full config (with resolved masks in a collapsible "Advanced" block), ancestry with
  the fork point highlighted, the compiler's plan, replay status, cost, and any fault.

### 3.7 Graph (minimal, Phase 2 proper)
One functional renderer, organic style, straight-ish edges, no animation beyond insertion.
Requirement: it must be *true* (edges from the store) and *usable* (select, open, compare).
**Explicitly not** in Slice 0's first milestone; a read-only ancestry strip is.

### 3.8 Visual direction
Near-black `#0B0A09`, vermilion `#D4432B`, copper `#B87333`, warm off-white text, monospaced
labels, editorial body text. **This remains a new interpretation** — no prior NOEMA visual asset
exists to preserve (audit §0). The one open disagreement (mono throughout vs mono-labels/editorial
body) stays open as decision O-1 and must be resolved by reading a 600-word answer in both, not
by preference.

---

## 4. Progressive disclosure (two levels, strictly)

| Level | Contents | Who |
|---|---|---|
| **Everyday** | 4 configurations, 3 strength steps, Explore, Branch, Compare, Keep | everyone, day 1 |
| **Advanced** | layer, stream point, α float, span/position scope, logit token lists, schedules, raw JSON | opt-in, one click, no gate |

Rule: **an Everyday control that is not validated for the selected model is absent, not
disabled.** The menu shrinks. That shrinkage is visible evidence the system is honest.

---

## 5. Short-first fan-out (the audit's product change)

Phase 0 implied shared-prefix prefill made 4-way fan-out cheap. exp8 shows prefill is only ~7 %
of the work at short lengths and that **93 % is decode**. So cost is ~4× decode, and the lever is
not the cache.

**Default interaction:** siblings generate ~40 tokens (enough to judge direction), the user picks,
only the chosen one continues. Expected cost ≈ 1 prefill + 4×40 tokens + 1×continuation, instead
of 4×256. This is a **5× cost reduction at equal perceived value** and it requires no new
technology. It also improves latency: the user sees four directions in the time one long answer
would take.

Caveat to surface honestly: 40 tokens is sometimes not enough to judge an answer. Provide
`Continue` per sibling and let a power user fan out to full length (cost shown).

---

## 6. Out of scope for Slice 0 (with reasons)

| Excluded | Reason |
|---|---|
| Six graph renderers | Phase 2; one functional view suffices to prove ancestry |
| Attention interventions in the UI | `experimental`, destroys output (exp6) |
| Schedules / live mid-stream controls | Phase 4; needs the per-step adapter work (T-1.7) |
| Combining configurations | Phase 5; composition is unmeasured (ADR-012) |
| SAE features | Evidence is negative for steering (R9) |
| Multi-user, billing, quotas | Phase 6 |
| Mobile | later |
| Team collaboration, sharing | later |

---

## 7. Success criteria (Slice 0 is done when…)

1. All 13 steps of §2 pass as automated E2E tests.
2. A first-time user reaches a useful answer with **zero** interaction with Advanced controls.
3. Fan-out produces 4 siblings with a **shared, recorded** starting checkpoint.
4. A fork-and-revise produces a **recompute** with the UI disclosure, verified against a
   from-scratch replay (CN-3).
5. Every rendered control has a resolvable ControlCard (I-9).
6. Every saved Reality satisfies provenance 1–9 (`REALITY_ENGINE_IMPLEMENTATION_SPEC.md` §7).
7. No sibling is labelled with a mechanism that did not run (assert on the intervention audit log).
8. Median fan-out latency and cost recorded in `BENCHMARKS.md` with hardware named.

**Failure criteria, stated in advance:** if step 3 cannot prove a shared starting state, or step
5 cannot be enforced mechanically, Slice 0 is **not** complete regardless of how it looks. Those
two are the load-bearing claims of the whole product.
