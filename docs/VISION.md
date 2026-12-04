# NOEMA — Vision

## One sentence

**From prompting an AI to navigating and shaping its generation.**

## What this means concretely

Conventional AI interaction has one degree of freedom at a time: you write something,
you get one answer, you write something else. Every alternative you want to see costs
you another prompt. The model's behaviour is a black box that you negotiate with in
natural language.

NOEMA treats a generated response not as a document but as **one path through a space of
possible responses**. The user works directly in that space: fanning out from a point,
steering what comes next, forking mid-stream, and keeping the path they want.

## The three commitments

**1. Conversation stays natural.**
Opening NOEMA and typing is the whole onboarding. Nothing about transformers, attention,
or hidden states appears until the user asks for it. A user can spend an entire session
in Chat mode and never learn the platform has an inference-control layer.

**2. Control is real or it is absent.**
Every control the UI shows is wired to an actual mechanism at a real point in the forward
pass, and carries a measured effect size for the selected model. A control that is not
validated for this model/runtime pair does not appear — not greyed out, absent. There is
no prompt-injection cosplay. If "increase analytical depth" turns out to be unreliable,
it is not shipped, whatever the roadmap says.

**3. Generation is explorable.**
An answer is a starting point. The system can fork it at any token, continue it under a
changed configuration, and explain exactly what it did — including when it had to
recompute rather than reuse cached state.

## What NOEMA is not

- **Not a chatbot with a graph bolted on.** If the graph were removed, the product's core
  loop (fan out → compare → fork → keep) would still be the reason to use it.
- **Not a research dashboard.** No neuron explorer on the main path. Mechanistic detail
  lives behind an explicit Advanced boundary, for users who want it.
- **Not a prompt library.** Saved configurations are inference configurations with
  provenance, not text snippets.
- **Not an agent framework.** NOEMA explores *how a single generation proceeds*, not how
  to chain tools across steps.

## The bet

The bet is that **exploration is a bigger unmet need than instruction**.

People do not mainly want to tell the model *better* things. They want to see several
honest attempts at the thing they already asked for, without paying the tax of
re-prompting, and without losing the ones they liked. That need is served by branching,
comparison and provenance — all of which are *engineering* problems that can be solved
reliably today.

Semantic steering of internals is the more exciting story, and NOEMA does ship it. But it
ships it as a **validated instrument**, not as the product's foundation, because the
evidence (`RESEARCH_REGISTER.md` R3, R4, R8) says it is not yet reliable enough to carry
a promise.

## Success looks like

A user asks one question, produces six trajectories, keeps two, and never rewrites their
prompt once. Asked afterwards what NOEMA does, they say: *"it lets me explore what the
model could say, not just what it said."* They do not mention attention heads.
