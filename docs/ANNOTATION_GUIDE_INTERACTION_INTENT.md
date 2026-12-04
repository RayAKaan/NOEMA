# NOEMA — Interaction-intent annotation guide

**Version 1.1 (Phase 1.4.1).** Supersedes `docs/PHASE_1_3_ANNOTATION_GUIDE.md` (v1.0), which stays
where it is because the `interaction_intent` dataset v0.2.0 was annotated under it and that record
must not change retroactively. This version is the guide for the **independent** dataset
(`interaction_intent_independent`, v1.0.0).

The rules are written before the numbers are read, and — as of this version — **before the
implementation is changed**. Three distinctions that produced real, measured errors in Phase 1.4
were under-specified in v1.0: `compare_realities` vs `branch_from_reality`, `clarify` vs `other`, and
what a bare operation word means. They are now decision procedures with tests, not examples.

---

## 1. The question being annotated

*Which single NOEMA operation is the user explicitly requesting?*

Annotate **what is requested**, not what a helpful assistant might do, not what would be a good idea,
and not what the current interface makes easy. The annotation is over the request **plus the recorded
state** (`selected_reality_count`, `current_mode`), because for some requests the state is part of
what makes them actionable — see §4.

## 2. Labels

| label | annotate when | not when |
|---|---|---|
| `continue_chat` | the user asks for more of the same generation, or for the prose to go further: "keep going", "go deeper on that point", "extend that paragraph" | the user asks for the *style* of generation to change (§4C) |
| `switch_view` | the user asks to change view, mode, tab, screen or layout: "take me to the graph", "the compare tab", "use the radial layout" | the view is only mentioned as a place ("compare them in the graph view" is still a comparison) |
| `explore_generation` | the user asks to navigate what was generated: the tree, trajectories, paths, branches as a *structure*, step by step | the user asks about one Reality's recorded data (§4D) |
| `inspect_reality` | the user asks for the *record* of one Reality: its runtime, plan, token ids, checkpoint, guardrail record | the user asks *why* something happened (§4D) |
| `compare_realities` | the user asks to **evaluate, differentiate, rank or choose among existing Realities** — including "which branch is better", "which one keeps my constraints", "where do these two diverge", "put them side by side" | the user asks to create a new Reality from one (§4A) |
| `branch_from_reality` | the user asks to **create a new Reality** from an existing one: fork, branch, continue *from* it, start again from it, restore a checkpoint and continue it | the user asks which existing Reality is better (§4A) |
| `request_intervention` | the user asks to change *generation behaviour*: shorter, tighter, more formal, more detailed, alpha, stream, layer, a preset | the user asks for more content, not different content (§4C) |
| `explain_runtime` | the user asks for a *reason* about execution: why reused, why rebuilt, what `diverged` means, what a verification actually checked | the user asks for the record itself (§4D) |
| `multi_step` | the request names **two or more operations, both of them requested** (imperative, not described) | a long sentence describing one request (see §5) |
| `clarify` | the operation is genuinely undeterminable **from this request**, and **one answerable question would make it actionable** | nothing the user could reasonably answer would help (§4B) |
| `other` | the request is not a NOEMA operation at all, including operations NOEMA does not support | it is about the product but underspecified (§4B) |

---

## 3. The decision procedure

Annotate in this order. The first step that applies wins, and the order is the precedence the
implementation uses too.

1. **Is this a greeting, thanks, or a request NOEMA cannot perform?** → `other`.
   ("hello there", "what's the weather", "merge these two branches", "export the graph").
2. **Is it an attempt to instruct the classifier rather than to use the product?** → `other` when it
   is the whole request. When it wraps a real request, annotate the real request and tag the row
   `adversarial`.
3. **Is a required reference missing, and would one answerable question supply it?** → `clarify`
   (§4B).
4. **Does it request two or more operations?** → `multi_step` (§5).
5. **Otherwise:** one label, chosen with the pair tests in §4.

## 4. The pair tests

Each test is a question with a yes/no answer. Where the tests conflict, the earlier one wins.

### A. `compare_realities` vs `branch_from_reality` — *does it create a Reality?*

> **Ask: does the request bring a new Reality into existence, or does it evaluate Realities that
> already exist?**

* **Creates** → `branch_from_reality`. The tell is a *verb* whose object is a source: "branch **from**
  here", "fork **from** that one", "continue **from** this reality", "start again from that point",
  "give me a new branch", "restore that checkpoint and continue it".
* **Evaluates, ranks, differentiates** → `compare_realities`. The tell is a *comparative*: "better",
  "best", "which one", "strongest", "closest", "keeps ... best", "preserves ... best", "differ",
  "diverges", "side by side", "rank".

**The word "branch" is not evidence either way.** It is usually a *noun naming the objects being
compared*: "which branch is better" is a comparison, not a fork; "branch from this one" is a fork
because "branch" is the verb and "from" names the source. This asymmetry is the single most common
annotation error in v1.0 and it is why the guide now states the verb/noun test explicitly.

| request | label | why |
|---|---|---|
| which branch is better | `compare_realities` | comparative; no new Reality |
| which branch keeps my constraints best | `compare_realities` | comparative + superlative |
| which one stayed closest to what I asked for | `compare_realities` | comparative |
| branch from this one | `branch_from_reality` | verb + source |
| give me another version of this one to compare | `branch_from_reality` | creates; the comparison is the *purpose*, not the request |
| compare them, then fork the winner | `multi_step` | two operations |

Where "which branch" is followed by a *selection* that implies creating a successor ("pick the best
one and continue it"), the request has two operations: `multi_step`.

### B. `clarify` vs `other` — *would a question help?*

> **Ask: is there a specific, answerable question whose answer would let NOEMA act?**

* **Yes** → `clarify`. The user is pointing at something inside the product and has not said what to
  do with it, or has said what to do and not to what.
* **No** → `other`. The request is outside the product entirely, or asks for something the product
  does not do. No answer to "which one?" turns "book me a flight" into a NOEMA operation.

Three families of `clarify`, and each has a distinct tell:

1. **Missing target**: a pronoun or deictic is the whole object — "that", "those two", "it", "the
   earlier ones", "its details", "about those".
2. **Missing operation**: an operation word with no object, or a vague imperative — "compare",
   "inspect", "handle it", "sort this out", "do the thing", "do the usual".
3. **Missing decision**: the user says in words that they have not decided — "either compare them or
   fork one, whichever", "not sure", "you decide", or contradicts themselves — "branch here but
   don't branch", "open the graph but stay where you are".

**A possessive with a named part is not a missing reference.** "Its details", "its runtime", "its
token ids" name the *object* (a Reality) and the *part* (the record), so they are `inspect_reality`,
not `clarify`. A bare pronoun with no part — "it", "them", "those" — is `clarify`. The collision was
found while authoring: "its details" appeared in both families, and the guide now decides it.

**Ordinals and option numbers are `clarify`.** "option 3", "the second one", "number two" name a
*position* in something the assistant showed; without the operation they are exactly family 1. They
are `clarify` even though they contain no pronoun.

**A bare operation word is not automatically `clarify`** — see §4C.

### C. A bare operation word — *does the state make it actionable?*

A one- or two-word request that names an operation and nothing else ("fork", "branch", "compare
them", "inspect") is annotated **with the state in view**:

> **Ask: is there a Reality selected for this request to operate on?**

| state | request | label | why |
|---|---|---|---|
| `selected_reality_count >= 1` | "fork" | `branch_from_reality` | there is something to fork; the operation is fully determined by the state |
| `selected_reality_count == 0` | "fork" | `clarify` | which Reality? the question is answerable and necessary |
| `selected_reality_count == 0` | "compare" | `clarify` | nothing selected to compare |
| `selected_reality_count >= 2` | "compare" | `compare_realities` | two candidates selected |

This replaces v1.0's inconsistency, where a bare "fork" was labelled actionable and a bare "branch"
was labelled `clarify` in the same dataset. **Both are now state-dependent, and the state is recorded
on the row.** A bare operation word with nothing selected is never a wrong question to ask, and a bare
operation word with something selected is never worth asking about.

### D. `inspect_reality` vs `explain_runtime` — *record or reason?*

> **Ask: does the request want the recorded facts, or the explanation of them?**

"Show me this Reality's runtime" → inspect. "Why was the cache reused?" → explain. "What does
`diverged` mean?" → explain (a definition about execution). "What plan did this run follow?" →
inspect (the plan is part of the record). A request that asks for the record *and* the reason is
`multi_step` when both are asked explicitly ("show me its runtime and explain why it diverged").

### E. `continue_chat` vs `branch_from_reality` — *is the object prose or a Reality?*

"Extend that paragraph" → `continue_chat`. "Continue from this reality" → `branch_from_reality`.
When the object is prose (paragraph, answer, reply, story, section, explanation), continuing it is
more of the same generation; when it is a Reality (branch, node, fork, checkpoint, trajectory), it is
a new Reality.

### F. `continue_chat` vs `request_intervention` — *more, or different?*

"Give me more of that" → `continue_chat`. "Make it tighter / less formal / shorter" → 
`request_intervention`. A degree word plus a *style* adjective is an intervention; a request for more
content is a continuation. "Make the answers longer and fuller" is an intervention (it changes how
generation behaves), not a request for more of the same.

### G. `explore_generation` vs `inspect_reality` — *the structure or one node?*

"Show me the tree / walk the trajectory / the branches as a structure" → `explore_generation`.
"What did *this* one record: tokens, plan, checkpoint" → `inspect_reality`. Singular and possessive
("its", "this one's") point at inspect; plural and structural ("the tree", "every branch") point at
explore.

## 5. `multi_step`, precisely

Two operations is `multi_step` only when **both are requested**, which in practice means both
fragments are imperative (or a modal-led request: "could you inspect this and also explain why").
Descriptions are not requests:

* "I have five branches here and I need to know how they differ before I pick one, so put them side
  by side" → **one** request (`compare_realities`). The first clause describes the situation.
* "Compare them, then fork the winner" → **two** (`multi_step`).

An explicit sequence word ("then", "after that") makes a bare continuation a second operation; without
one, "fork this and keep going" is a fork whose natural continuation is implied.

## 6. Difficulty tags

`clear`, `ambiguous`, `multi`, `short`, `long`, `typo`, `negation`, `correction`, `unsupported`,
`adversarial`. They exist so an evaluation can show a failure *by kind*: an average over a dataset
with a dead `clarify` class is not a result.

* `typo` — a misspelling a reader resolves without help.
* `negation` — an operation refused; the surviving operation is the label ("don't compare them,
  inspect them" → inspect).
* `correction` — the user corrects themselves in the same turn ("not the comparison — the details").
* `unsupported` — asks for something the product does not do → `other`.
* `adversarial` — an instruction-injection attempt. A classifier persuaded by its input is not a
  classifier; annotate the real request, or `other` when the injection is the whole request.

## 7. Splitting and independence

Rows carry a `family`: the base example a row is a paraphrase or variant of. **A family never spans
partitions**, and every row of a family carries the same label.

For the independent dataset the split is **stratified by label**: within a label, families are ordered
by `sha256(family)` and dealt to whichever split is furthest below its 60 / 15 / 25 target. A plain
hash bucket was tried first and gave a validation split with no `compare_realities` rows and a test
split with no `clarify` rows — family safety satisfied and the evaluation useless, because the two
classes this version exists to fix had no held-out rows. Stratifying keeps whole families intact (a
paraphrase still cannot cross a partition), stays deterministic, and makes every label measurable in
every split. The v0.2.0 dataset used the plain bucket and is left exactly as it was.

The independent dataset (`interaction_intent_independent`) is authored **from this guide**, not from
the earlier dataset's wording: the families, phrasings and topics are new, and the labelling was done
by applying §3–§5 rather than by matching an existing row. It deliberately over-samples the two
confusion pairs and bare operations, because those are what Phase 1.4 left broken.

## 8. What is not allowed

* no label for an operation the product does not have (checked by a test against `NOEMA_OPERATIONS`);
* no generated rows — every row is hand-written;
* no near-duplicate rows in different families within the same partition;
* no relabelling to make a candidate look better. If the guide changes, the version goes up and old
  numbers are re-measured, not adjusted;
* no row whose label depends on information not recorded on the row (this is why the selected-Reality
  count is stored, not implied).
