# NOEMA product experience spec

## What NOEMA is

A writing instrument over a transformer's residual stream. The user writes prose; the engine
records every continuation as a **Reality** — an immutable, content-addressed node with its own
token history. Nothing in NOEMA is a chat: there is no assistant voice, no turn-taking, no
"message". There is a document, and beneath it a branching record of how each sentence came to
be, which can be inspected down to the token, the intervention vector, the cache decision and the
plan that was priced before anything ran.

## The one sentence that governs every screen

*Configuration shown must equal configuration sent, and effect shown must equal effect measured.*

## Three arrangements over one object

| Arrangement | Question it answers | Composition |
|---|---|---|
| **COMPOSE** | what am I writing, and what did I just set? | library rail · canvas · instruments (α, params, generation) |
| **EXPLORE** | what else could this have been? | canvas (narrow) · Reality field · fan-out · timeline |
| **INSPECT** | why is this node like this? | canvas (read) · 7-tab inspector · provenance |

Switching arrangements changes *emphasis*, never the selected Reality, never the document
scroll, never which node the inspector points at.

## Document-first writing

Prose is serif, full-measure, directly editable. Authorship is carried by three restrained
markers — user, generated, edited — plus a selection state, none of which rely on colour alone.
Generated text is never silently rewritten: to change it you make a child branch, so the parent's
token history stays intact and every edit remains explainable.

**The token-provenance rule.** A text selection is not automatically a valid continuation point.
Continuation is exact-token or it does not happen. If a selection cannot be proven to map onto a
stored token sequence, the interface says so and offers the supported alternatives (continue from
the last server-known boundary, or start a new branch) rather than decoding and re-tokenizing the
parent — which would silently break the Phase 1.2 guarantee that the server owns token history.

## Honesty surfaces (the product's identity)

* α is labelled **exploratory** everywhere, with its envelope read from the adapter.
* Steering is **configured / sent / applied / recorded / refused / measured**, never collapsed
  into one green tick. Measured steering does not exist yet, and says so.
* A run has real states — idle, starting, running, cancelling, completed, cancelled, failed —
  with no progress bar and no token stream pretending to be one.
* Cancellation is not confirmed until the server confirms it.
* Shadow decisions are **recorded, not applied**, and the inspector offers no write action.
* Comparison reports divergence — shared prefix length, first differing token, per-token diff —
  and never says which output is better.
* Costs are shown before execution: worst case, budget, headroom, and a refusal with its
  shortfall.

## The manuscript (implemented)

COMPOSE is a document made of segments, each labelled with its authorship:

| Kind | Marker | What may be offered |
|---|---|---|
| `generated` | reality id + token range | exact continuation from a verified span; inspect tokens |
| `edited` | "edited · from <reality> · not exact tokens" | explore as prompt, copy — **no** exact continuation |
| `user` | "written" | explore as prompt, copy |

Editing generated text is what changes the label, and the server performs the transition so the
interface cannot disagree with the record. Text is editable in place; a save is a revision, and
the export keeps every marker.

## What is specified but not built

The arrangement shell, the selection action surface, the Reality timeline, the tabbed inspector
and the resizable regions. They are recorded in the acceptance matrix as NOT_IMPLEMENTED. This
spec is the contract the implementation will be reviewed against; it is not a description of
what exists.
