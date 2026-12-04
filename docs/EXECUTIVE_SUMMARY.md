# NOEMA — Restart Plan: Executive Summary

**Status:** Phase 0 deliverable (audit + feasibility + architecture + plan)
**Date:** 2026-11-18
**Author:** Principal architect / engineering lead
**Evidence:** 5 experiments run in this workspace, results in `experiments/results/*.json`

---

## 1. What I found before planning

**There is no repository.** The workspace at `/home/user` was empty at the start of this
engagement. There is no prior NOEMA code, no `package.json`, no git history, no design
assets, no screenshots. Task A (repository audit) therefore returns: *nothing to audit.*

This matters for one specific instruction. §6.1 asks me to "search the repository and
available project assets for previous NOEMA screenshots, reference images and design
files." **I cannot. They do not exist in this workspace.** I am not going to describe or
reconstruct them from memory, because inventing the details of a visual design and
presenting them as "preserved" would be exactly the kind of fabrication this brief
forbids. The visual direction in `docs/GRAPH_ENGINE_SPEC.md` is derived *only* from the
written adjectives in §6.1 (near-black, vermilion/copper, monospaced editorial,
organic/spatial, luminous origins, faint unexplored paths) and is explicitly labelled as
a **new interpretation, not a recovery**. If the original screenshots exist, they need to
be supplied before any UI work starts.

**Local hardware cannot host the product.** The developer machine (GTX 1650, Ryzen 3
3100, 16 GB) cannot hold a useful chat model with intervention headroom. The dev sandbox
used for this report is 2 vCPU / ~2 GB RAM / no GPU. Everything below was measured on
GPT-2 small (124 M) and Qwen2.5-0.5B-Instruct. That is enough to settle *architectural*
questions and not enough to settle *product-quality* questions. Those need a rented GPU.

---

## 2. The central finding

**The paradigm works. The product as specified does not yet work, and two of its
load-bearing features are not shippable in the form described.**

Verified to work (measured, not asserted):

| Capability | Status | Evidence |
|---|---|---|
| Residual-stream steering `h' = h + αv` | **Works** | exp1: α=2 → 1/20 top-1 flips; α=5+ → 19/20 |
| Attention-score intervention (pre-softmax bias) | **Works mechanically** | exp1: KL 5.4–11.2, 20/20 flips; a uniform bias is a no-op (KL 3.9e-08) |
| Logit-space intervention | **Works, predictably** | exp1: 15/20 flips, banned tokens never emitted |
| Multi-layer composition | **Works** | exp1: 2 layers, 40 hook firings |
| Mid-generation steering affects only future tokens | **Works and is honest** | exp3: prefix bit-identical to baseline, divergence at token 14 |
| KV-cache reuse for future-only changes | **Sound** | exp2 Contract A: cached == from-scratch |
| KV-cache reuse after retroactive change | **Silently wrong** | exp2 Contract B: cached ≠ correct, and the wrong answer *looks* fine |

Failed or unreliable (also measured):

| Claim in the brief | What I measured |
|---|---|
| §4.2 "steering vectors influence generation behaviour" | **3 of 6 prompts were anti-steerable** on GPT-2 small (slope < 0); 2 of 5 on Qwen2.5-0.5B. Effect sizes ranged 0.06 → 4.6 nats for the *same* vector. |
| §4.1 "select a word and give it more influence" | Attention bias on a selected span drove **immediate degenerate repetition** at every strength that changed the output at all (exp1, exp5). Not a polish problem — a mechanism problem. |
| §4.7 "creativity / analytical depth sliders" | No evidence any high-level control is independent or stable. Strength is not a dial; past a threshold the model enters a **degeneration cliff** (exp5: safe ≤48, collapse at 64). |
| §4.3 "SAE feature intervention" | External evidence is strongly negative for *steering* on known concepts (AxBench 2025: SAEs score 0.165 vs prompting 0.894). Position papers conclude SAEs help *discover* unknown concepts, not *act* on known ones. |

---

## 3. The reframing I recommend

The brief's core idea — *"from prompting an AI to navigating and shaping its generation"*
— is right. The brief's proposed *implementation* of it leans on the weakest part of the
technology (reliable semantic control of internals) and under-uses the strongest part
(cheap, reliable, provably-correct trajectory forking).

So I am proposing an inversion of emphasis, not a rejection:

> **NOEMA is not a knob panel on a model. It is a workspace where generation is a space
> you can move through.**

Concretely, the differentiation shifts to three things that are *all* technically sound
and *none* of which a chatbot has:

1. **Fan-out.** From any point, generate 3–5 sibling trajectories in parallel, each under a
   different validated configuration. This is the reliable form of "exploration" and it is
   a scheduling and provenance problem, not a research problem.
2. **Correct forking.** Fork from any token, with automatic cache-invalidation reasoning,
   so the branch you get is genuinely the branch you asked for. exp2 proves that the naive
   version silently lies; getting this right is a real moat.
3. **Honest control.** A small catalogue of interventions, each carrying a *measured*
   effect score for *this model*, displayed in the UI. When a control is not validated for
   the selected model, it is absent — per §10.7.

That reframing changes the pitch from "control the model's mind" (unreliable, researchy,
hard to sell) to "never rewrite your prompt to get a different answer" (reliable, useful,
easy to sell).

---

## 4. Where I challenge the brief

| # | Claim in brief | My position |
|---|---|---|
| 1 | §3.5 combining two steering vectors yields a combined perspective | **Rejected as a default.** Effects are non-additive and can cancel or destabilise. Must be measured per pair, and the UI must present a combination as a *new experiment with an unknown outcome*, not a sum. |
| 2 | §4.1 word/span attention emphasis as an everyday control | **Cut from v1.** It degenerates the model. Keep as an Advanced/experimental surface with a warning and a guardrail. |
| 3 | §4.3 SAE features | **Deferred past Phase 7, and possibly dropped.** Evidence says it is the weakest available steering method. Reallocate that engineering to fan-out and validation. |
| 4 | §5.3 live steering as a headline feature | **Keep, but demote from headline to Advanced.** It works and is honest (exp3), but it is unreliable across prompts, so it cannot carry the product's promise. |
| 5 | §12 Phase 3 "a usable AI assistant" | **Argue for fan-out in Phase 2, not Phase 5.** It is the cheapest way to prove the paradigm and it does not depend on graph engineering. |
| 6 | §9 full microservice topology | **Rejected for now.** Modular monolith + isolated GPU worker. 13 services before the core experience works is premature abstraction (§15). |
| 7 | §13 local GTX 1650 as dev target | **Not viable for generation.** Fine for frontend, graph, API, tests. Model work must run on rented GPU from day one; design for remote workers from the first commit. |

---

## 5. The architecture in one page

```
┌───────────── Browser (React + TS) ─────────────┐
│ Chat │ Explore │ Graph        one graph model, │
│                              swappable renderers│
└───────────────────┬────────────────────────────┘
                    │ WS (streaming + control frames)
┌───────────────────▼────────────────────────────┐
│ NOEMA Core — modular monolith (Python/FastAPI) │
│                                                │
│  Reality Store ── Reality Graph ── Provenance  │
│        │                                       │
│  Intervention Registry (JSON Schema, versioned)│
│        │                                       │
│  Intervention Compiler ★  ← the actual moat    │
│    spec + parent state → plan + invalidation   │
│        │                                       │
│  Generation Coordinator (pause/fork/re-steer)  │
│        │                                       │
│  Capability Registry ← measured, not declared  │
│        │                                       │
│  Runtime Adapter (one interface, N backends)   │
└────────┬───────────────────────┬───────────────┘
         │                       │
   HF transformers +        vLLM/MIA (prod)
   hooks (dev/exact)        (throughput)
```

**The Intervention Compiler is the product's real IP.** Everything else is plumbing or
upstream reuse. It answers: *given this intervention spec and this cached state, may I
reuse memory, must I recompute from token k, or must I reject?* exp2 is the proof that
this decision cannot be skipped.

Full detail: `docs/TECHNICAL_ARCHITECTURE.md`, `docs/INFERENCE_CONTROL_SPEC.md`.

---

## 6. The first product (Slice 0)

Not the whole platform. One loop, end to end, on one model:

> Ask → get an answer → hit **Explore** → receive 4 sibling answers generated in parallel
> under 4 different *validated* configurations → compare side by side → fork one mid-stream
> and change its future → keep the one you want → save it as a **Reality** with full
> provenance.

That is §17's final product test, minus the graph eye-candy, and it is buildable. The graph
is Phase 2 — it makes the space *visible*, but the space must exist first.

Full spec: `docs/ROADMAP.md` §"Slice 0", acceptance criteria included.

---

## 7. Read next

| If you want… | Read |
|---|---|
| The evidence, in detail | `docs/RESEARCH_REGISTER.md` |
| Decisions and their rationale | `docs/DECISIONS.md` |
| What could kill this | `docs/RISKS.md` |
| What is buildable when | `docs/ROADMAP.md` |
| The product definition | `docs/PRODUCT_REQUIREMENTS.md` |
| The interaction paradigm | `docs/INTERACTION_MODEL.md` |
| Numbers, and how to reproduce them | `docs/BENCHMARKS.md`, `experiments/` |
