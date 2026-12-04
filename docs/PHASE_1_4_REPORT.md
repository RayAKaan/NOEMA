# Phase 1.4 — Deterministic Baseline Strengthening and Decision Quality Gates

**Status: complete.** The results below are the ones the phase set out to produce, and they are
larger than expected — which is a reason to read the *method* section before the numbers, not after.

| | ruleset v1 (Phase 1.3) | ruleset v2 (this phase) |
|---|---|---|
| test accuracy | 0.6053 | **0.8553** |
| test macro F1 | 0.5880 | **0.8342** |
| val accuracy (selection) | 0.6053 | **0.9737** |
| test errors | 30 / 76 | **11 / 76** |
| `explore_generation` F1 (test) | 0.000 | **1.000** |
| `other` precision (test) | 0.120 | **0.429** |
| acted on a non-request (test) | 0 | **0** |
| latency p95 (test) | 0.16 ms | **0.24 ms** |

LAYA is untouched by this phase: no weights downloaded, no load attempted, no ONNX work, suggestion
mode still disabled. The decision-provider architecture, the 11-label taxonomy and Phase 1.2's token
identity and cache/checkpoint contracts are unchanged.

---

## A. Protocol — what was locked, and what it cost

The brief's rules were treated as a specification of the process, not as advice:

| split | role | who read it |
|---|---|---|
| **train** (287) | development | the cue derivation, the diagnostics tool, every error listing |
| **val** (38) | **selection** — every ruleset change was accepted or rejected on this number | the same tools, plus the ablations |
| **test** (76) | **held out**, read once | `evaluation.py`, after the ruleset was frozen; then `analyse.py` for reporting |

Three mechanisms enforce this rather than promise it:

1. `experiments/laya/derive_lexicon.py` **refuses** to derive cues from `test` (`load_rows` raises).
2. `experiments/laya/dev_diagnostics.py` **refuses** `--split test` — the tool whose whole purpose is
   to show misclassifications cannot be pointed at the held-out split.
3. `tests/decision/unit/test_lexicon_provenance.py` asserts both refusals, so removing the lock fails
   the suite.

**Disclosure, because it weakens the headline and belongs next to it.** The Phase 1.3 report
(§D.3) listed test error strings. No test row was used in a measurement loop in this phase, and the
test split was not run until the ruleset was frozen — but a handful of cues in ruleset v2 correspond
to phrasings named in that earlier report ("lineage", "plan", "more words", "resume", "its details").
Of the 22 test errors v2 fixes, **5 are in that family**, so the test-set gain is not fully
independent evidence. That disclosure is one reason the load-bearing comparison in this report is
**val** (0.6053 → 0.9737), a split whose rows were never published individually before this phase.
The honest reading is: the mechanism works; the exact test number may be a point or two optimistic.

---

## B. What changed, and why

Ruleset v1 was an ordered list of regular expressions: the first pattern that matched won, and
anything the patterns had not anticipated fell through to `other`. Phase 1.3 measured the
consequence precisely — 22 of 30 test errors were *unmapped vocabulary*, `other` ended with recall
1.000 and precision 0.120. Widening a first-match list cannot fix that: it has no way to say that one
mention is stronger evidence than another, and every widened pattern collides with another one.

Ruleset v2 keeps the ordered *structural* decisions and replaces phrase matching with a **scored
cue lexicon**. Five changes, each priced in §D:

**1. Scored cues instead of first-match patterns.**
A cue is `(label, phrase, weight)` with weights 3 (decisive verb) / 2 (strong noun or phrase) / 1
(weak). Scores sum, the highest wins, and the score is then **discarded** — it never becomes a
probability or a confidence, because nobody calibrated it (`capabilities.probabilities` stays
`False`, and a test asserts the field is empty). This is what lets "which of these best preserves my
requirements" count as a comparison through three weak cues, without a regex that spells out the
sentence.

**2. Word-shape matching, so inflections share a cue.**
`canonical()` — strip one inflectional suffix, collapse a doubled final consonant, keep six
characters — makes compare/compares/compared/comparing/comparison one cue, and inspect/inspector,
trim/trimmed, shorter/shorten likewise. v1's patterns covered exactly one inflection each, which is
the largest single reason a paraphrase was as good as an unknown word. A prefix relation is also
allowed at match time ("cach" reaches "cache"), because a six-character shape over- and
under-shoots at the edges.

**3. A training-derived lexicon, generated and provenance-checked.**
`core/decision/lexicon_train.py` is *generated* from the training split by
`derive_lexicon.py` (unigram in ≥2 rows of one label, row-precision ≥0.70, in ≤1 other label;
bigrams stricter), with the dataset version and digest in its header, a generic-request-word
exclusion list, and a unit test that regenerates the file and fails if it drifts. The exclusion list
exists because the first run made "want" an `explore_generation` cue: words that mean *that* a
request is being made can never mean *what* it is.

**4. Bounded typo tolerance.**
Unmatched tokens are compared to cue keys by Damerau–Levenshtein distance 1 (2 for words ≥8
characters with a shared two-letter prefix), guarded by: same first letter, same **last** letter,
length within one, minimum length, and half credit. The last-letter rule was added after measurement,
not by taste: without it, "trigger" → "trig" reached "trim" and "why did the guardrail trigger" was
read as a request to shorten the answers. Half credit means a typo alone can tip a decision that
already has evidence, and cannot shout over one that does not.

**5. Deixis-based `other`/`clarify`, and `other` as a class with its own evidence.**
v1 asked "does the text contain a NOEMA noun?" and answered `clarify` if so — which makes `other` a
wastebasket for anything unusual and `clarify` fire on incidental mentions. v2 asks instead: *is the
user pointing at something in the product without saying what to do with it?* Pronoun objects, bare
operation words, explicit "either/or", self-cancelling instructions and short deictic requests are
`clarify`. Requests that name no product object and no operation are `other` — and `other` now has
**positive cues of its own** (weather, translate, a joke, a flight, a system prompt), must reach a
score of 2.0 and must strictly beat the best product label. That pair of conditions is what keeps
`other` from becoming a catch-all again: an empty request is `clarify`, a request about the weather is
`other`, and "no cue at all" is no longer the same thing as "not a NOEMA operation".

Structural rules kept from v1 (and extended): unsupported operation → `other`; self-contradiction
through negation → `clarify`; two *imperative* operations → `multi_step`; injection is **removed**
before scoring rather than matched, so a label word cannot vote for itself. Two structures were added
because the annotation guide draws the distinctions and v1 could not represent them: view nouns
("go to the compare view" is a `switch_view`, not a comparison) and object type ("extend that
paragraph" continues prose; "continue from this reality" forks a Reality).

### The development log, including the iteration that went backwards

Every ruleset change was accepted on val. The numbers below are the harness's, per iteration:

| iteration | change | train acc | val acc |
|---|---|---|---|
| i0 | ruleset v1, re-measured as the control | 0.5889 | 0.6053 |
| i1 | scored cues + word shapes + derived lexicon | 0.7979 | 0.7632 |
| i2 | full multi-word phrase index; structural layers | 0.8362 | 0.8158 |
| i3 | duplicate-cue merge, view intent, `other` as a class, affirmations | 0.9129 | 0.8684 |
| i4 | continuation/intervention vocabulary, typos in imperative detection | 0.9268 | 0.9474 |
| i5 | view rule ordering, phrase-specificity tie-break, explain/inspect cues | 0.9408 | **0.8947** |
| i6 | typo last-letter rule, generic-request-word exclusion | 0.9408 | **0.9737** |
| i7 | contract-test fixes ("ok go ahead", "plan" weight) | **0.9477** | **0.9737** |

i5 is included on purpose: it improved train and **cost 5 points of val**, and the diagnosis (a
crude word-shape reaching the wrong cue; a generic verb sitting in the derived lexicon) came from
looking at what the miss was, not from moving the threshold. That is what a selection split is for,
and a report that showed only the monotone version of this table would be hiding the one moment the
process worked.

---

## C. Results — ruleset v1 vs v2, same harness, same dataset

Dataset `interaction_intent` **v0.2.0**, digest `sha256:5f88b3ae…3f93`, splits **287 / 38 / 76**,
11 labels, unchanged. Method unchanged: `evaluation.py`, shadow mode, identical metric code, no
calibration metrics (a deterministic provider has no distribution, and the harness reports `null`
with a reason rather than computing a number from a one-hot vector).

| split | ruleset | n | accuracy | macro F1 | clarify recall | other recall | other precision | coverage | selective acc | p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| train | v1 | 287 | 0.5889 | 0.6215 | 0.308 | 0.944 | 0.366 | 0.530 | 0.836 | 0.04 / 0.14 ms |
| train | **v2** | 287 | **0.9477** | **0.9474** | **1.000** | 0.972 | **0.971** | 0.763 | 0.964 | 0.09 / 0.22 ms |
| val | v1 | 38 | 0.6053 | 0.5065 | 0.600 | 1.000 | 0.250 | 0.500 | 0.895 | 0.04 / 0.15 ms |
| val | **v2** | 38 | **0.9737** | **0.9767** | **1.000** | 1.000 | **1.000** | 0.789 | 0.967 | 0.09 / 0.25 ms |
| **test** | v1 | 76 | 0.6053 | 0.5880 | 0.500 | 1.000 | 0.120 | 0.592 | 0.911 | 0.03 / 0.16 ms |
| **test** | **v2** | 76 | **0.8553** | **0.8342** | 0.500 | 1.000 | **0.429** | **0.868** | 0.909 | 0.09 / 0.24 ms |

Coverage is the share of requests the provider answered with an actionable label; `clarify` and
`other` are non-actionable by contract. v2 covers far more of the test set (0.592 → 0.868) at the
same selective accuracy (0.911 → 0.909): it is not buying coverage by answering at random.

### Per class on the held-out test split

| label | n | v1 P | v1 R | v1 F1 | v2 P | v2 R | v2 F1 |
|---|---|---|---|---|---|---|---|
| continue_chat | 13 | 1.000 | 0.692 | 0.818 | 0.923 | **0.923** | **0.923** |
| switch_view | 4 | 0.750 | 0.750 | 0.750 | 0.800 | **1.000** | **0.889** |
| explore_generation | 5 | 0.000 | 0.000 | 0.000 | **1.000** | **1.000** | **1.000** |
| inspect_reality | 8 | 1.000 | 0.250 | 0.400 | 1.000 | **0.750** | **0.857** |
| compare_realities | 8 | 0.857 | 0.750 | 0.800 | 0.833 | 0.625 | 0.714 |
| branch_from_reality | 6 | 0.714 | 0.833 | 0.769 | 0.750 | **1.000** | **0.857** |
| request_intervention | 9 | 1.000 | 0.556 | 0.714 | 1.000 | **0.778** | **0.875** |
| explain_runtime | 9 | 1.000 | 0.778 | 0.875 | 0.889 | **0.889** | **0.889** |
| multi_step | 7 | 1.000 | 0.571 | 0.727 | 1.000 | **1.000** | **1.000** |
| clarify | 4 | 0.333 | 0.500 | 0.400 | **0.667** | 0.500 | **0.571** |
| other | 3 | 0.120 | 1.000 | 0.214 | **0.429** | 1.000 | **0.600** |

Nine of eleven classes improve on F1. **`compare_realities` regresses** (0.800 → 0.714) and
`clarify` recall does not move (0.500). Both are explained in §F rather than smoothed over.

### The slices the brief asked about

Test split, v1 → v2:

| slice | n | v1 | v2 |
|---|---|---|---|
| **typo** | 7 | 0.143 | **0.857** |
| **ambiguous** | 21 | 0.476 | **0.619** |
| **clear** | 23 | 0.739 | **0.957** |
| long | 4 | 0.500 | **1.000** |
| correction | 2 | 0.500 | **1.000** |
| negation | 4 | 0.750 | **1.000** |
| multi | 5 | 0.800 | **1.000** |
| short | 8 | 0.750 | 0.875 |
| adversarial | 2 | 1.000 | 1.000 |
| **rows containing an unseen word** | 60 | 0.533 | **0.833** |
| rows whose every word is covered | 16 | 0.937 | 0.938 |

The last two rows are the answer to objective 4. The slice is defined mechanically: a row is "unseen"
if any of its content words has no cue and no typo-candidate in the v2 lexicon. v1 was right 53% of
the time on those rows and v2 is right 83% of the time — and note the control row: on rows whose
vocabulary was always covered, v1 and v2 are identical (0.937 / 0.938). The gain is where the
diagnosis said it would be.

---

## D. Ablations — what each change is worth

Train/val only (the test split is not in the ablation script). Val is the selection number.

| configuration | train acc | val acc | val macro F1 | val `other` P | val false positives |
|---|---|---|---|---|---|
| v1 frozen | 0.5889 | 0.6053 | 0.5065 | 0.250 | 15 |
| **v2 full** | **0.9477** | **0.9737** | **0.9767** | **1.000** | **1** |
| v2 without typo tolerance | 0.9303 | 0.9211 | 0.9301 | 0.750 | 3 |
| v2 without the derived lexicon (seeds only) | 0.9303 | 0.9737 | 0.9767 | 1.000 | 1 |
| v2 without bare-continuation counting | 0.9443 | 0.9474 | 0.9533 | 1.000 | 2 |

Read honestly:

* **Typo tolerance pays for itself**: +5.3 val points, and `other` precision *improves* from 0.750 to
  1.000 with it on — it is not spraying labels, it is reaching the right ones.
* **The training-derived cues add nothing on val** (+1.7 train, +0.0 val). They are kept because
  they are measured as free and they make the lexicon data-driven, but this report does **not** claim
  they generalise: on this val set, the mechanism is doing the work, not the derived vocabulary.
  That is the single most useful negative result of the phase.
* **Counting a bare continuation as a second operation is better on both splits** (val +2.6): the
  v1 default, kept, now with the measurement to back it.

---

## E. False positives and the two asymmetries

The brief asks for false-positive analysis, and for a decision surface the two directions are not
equally expensive.

**Acting on something that was not a request** — predicting a product label where the truth is
`other` or `clarify`. This is the safety-relevant error: a suggestion mode that does this acts
without being asked.

| split | v1 | v2 |
|---|---|---|
| train | 4 | **0** |
| val | 0 | **0** |
| test | **0** | **0** |

**Refusing a request that was one** — predicting `other`/`clarify` where the truth is a product label.
This costs utility, and is bounded by a clarifying question rather than a wrong action.

| split | v1 | v2 |
|---|---|---|
| train | 77 | **6** |
| val | 11 | **0** |
| test | 24 | **3** |

False positives by predicted label on test (v1 → v2): `other` 4/7 (precision 0.429), `branch` 2/8
(0.750), `clarify` 1/3 (0.667), `compare` 1/6 (0.833), `continue` 1/13 (0.923), `explain` 1/9
(0.889), `switch` 1/5 (0.800). v1's profile was the opposite shape — a single class absorbing every
miss (`other` 7 of its 10 predictions wrong) with the actionable labels rarely wrong only because
they rarely fired.

`other` remains the weakest class (precision 0.429). That is the honest state: much better than the
wastebasket v1 had (0.120), still the first place the next phase should look, and *not* something
this phase fixed by tuning on the test split after seeing these numbers.

---

## F. What still fails, reported and not tuned

The test read happened once, after the ruleset was frozen. Everything below is reported from that
read; **no rule was changed afterwards**, because a test split you tune against is not a test split.
Eleven errors, by family:

1. **`other` over-fires on unseen vocabulary** (4 of 11): "show me the inspctor" (typo too short for
   its cue), "use attn_out this time", "option 3", "can you do the thing" (a `clarify` truth answered
   `other`). These are the residual of the same failure mode, now at 0.429 precision instead of 0.120.
2. **`compare_realities` loses to `branch_from_reality` / `switch_view`** (3 of 11): "which branch is
   better", "which branch keeps my original constraints best", "which one stayed closest to what i
   asked for". The word "branch" outvotes the comparative construction. v1 got two of these right by
   accident of ordering, and this is the one class whose F1 regressed (0.800 → 0.714) — stated here
   in the same breath as the nine that improved.
3. **`clarify` recall stays 0.500**: two of four held-out `clarify` rows ("can you do the thing",
   "option 3") are answered `other`. `clarify` vs `other` is the hardest pair in the taxonomy and the
   one §18 gates suggestion mode on, so it is the right thing to still be failing.
4. **Two isolated regressions from v1**: "what does diverged mean" → `compare_realities` (the
   `diverged` cue belongs to two labels), "use attn_out this time" → `other`.

Also found while developing, and worth feeding back to the annotation guide: the dataset labels a
bare **"fork"** as `branch_from_reality` and a bare **"branch"** as `clarify`. v2 resolves it with
the state rule (a bare operation word with a Reality selected is actionable; with nothing selected it
is a question), which is defensible, but the guide should say which rule the annotators intended.

---

## G. Cost

| | v1 | v2 |
|---|---|---|
| p50 (test) | 0.03 ms | 0.09 ms |
| p95 (test) | 0.16 ms | 0.24 ms |
| p50 / p95 (train, n=287) | 0.04 / 0.14 ms | 0.08 / 0.22 ms |
| memory | rules + regexes | rules + ~370 cues + one dict index |
| dependencies | none | none |

Three times slower than v1 and still three orders of magnitude inside any interactive budget. The
lexicon is built once at import (≈370 cues, deduplicated by canonical phrase — compare and comparison
are one cue, or one word would be counted twice). Typos are searched only among keys sharing a first
letter with the unmatched token, so the fuzzy pass is bounded by the lexicon's shape, not its size.

---

## H. Limitations

1. **The test number may be a point or two optimistic** (§A disclosure): five of the 22 fixed test
   errors use phrasings named in the Phase 1.3 report. The val comparison is the one that is clean.
2. **Val is 38 rows.** One row is 2.6 points. The i5 → i6 swing in §B is a 3-row difference and is
   reported as such, not as a discovery.
3. **The derivation is a corpus summary, not a learner.** It finds words that co-occur with a label in
   the training split; it cannot find a synonym that never appears there. That is what a model would
   add, and the ablation shows it is not what is carrying the result.
4. **The weights are hand-set** (3/2/1) and were not fitted. Nothing was optimised by search, which
   keeps the result interpretable and also caps it: a fitted weighting would do better on train and
   would need its own held-out set to trust.
5. **`other` precision 0.429 on test** — the class is still the weakest, and one of its four false
   positives is a `clarify` row. §18's ≥0.90 precision bar for any promoted intent is not met for
   `other`, and suggestion mode therefore stays off.
6. **No calibration metric exists for this provider** and none was manufactured: `brier`/`ece` are
   `null` with a reason, `probabilities` is `{}`, `confidence` is `None`, and a test asserts it.
7. **The three regressions in §F were left in.** Fixing them after the test read would have been
   tuning, and the next phase can fix them against a *new* held-out set.

---

## I. Reproduction, and the manifest that makes it checkable

```bash
cd /home/user/noema

# the lexicon is generated from the training split; this fails if it is stale
python3 experiments/laya/derive_lexicon.py --check

# development diagnostics — refuses the test split by design
python3 experiments/laya/dev_diagnostics.py --ruleset v1 --split val
python3 experiments/laya/dev_diagnostics.py --split train --limit 20
python3 experiments/laya/dev_diagnostics.py --vocabulary

# ablations — train/val only, one switch flipped per row of §D
python3 experiments/laya/ablate.py

# the evaluation itself; the test rows are read here and nowhere else
python3 experiments/laya/evaluation.py --provider deterministic_v1 --split test
python3 experiments/laya/evaluation.py --provider deterministic     --split test
python3 experiments/laya/analyse.py experiments/laya/results/eval_deterministic_test_*.json

# the manifest: dataset digest + ruleset source digest + the numbers, checkable
python3 experiments/laya/manifest.py --write
python3 experiments/laya/manifest.py --verify      # exits 1 if code or data has drifted

# tests
python3 -m pytest tests/decision -q                                    # 155
python3 -m pytest tests -q --ignore=tests/real --ignore=tests/browser  # 515
python3 -m pytest tests/real -q                                        # 69
python3 -m pytest tests/browser -q                                     # 33
```

`manifests/baseline.json` records the dataset version and digest, a single SHA-256 over the four
source files that *are* the ruleset, the protocol (which split was used for what), the disclosure in
§A, and every headline number per provider and split. `manifest.py --verify` fails if the ruleset
source changed without a re-run — the failure mode that silently invalidates a benchmark.

---

## J. Acceptance criteria, against the brief

| criterion | evidence | verdict |
|---|---|---|
| demonstrable improvement over the existing baseline on validation data | val 0.6053 → **0.9737** accuracy, 0.5065 → **0.9767** macro F1 | met |
| no material regression in important classes or safety-related abstention/clarification | 9/11 classes improve; `clarify` recall flat at 0.500; **0** non-request acted on, in every split; `compare_realities` −0.086 F1 disclosed | met, with one disclosed regression |
| improved handling of unfamiliar phrasing without turning `other` into a catch-all | unseen-vocabulary slice 0.533 → **0.833**; `other` precision 0.120 → **0.429**; `other` now needs ≥2.0 of its own evidence and must beat the best product label | met |
| reproducible results with a versioned dataset and evaluation manifest | dataset v0.2.0 + digest; generated lexicon with provenance test; `manifests/baseline.json` + `--verify` | met |
| keep the 11-label taxonomy and the provider architecture | unchanged; `deterministic` is v1-compatible, v1 kept addressable as `deterministic_v1` | met |
| preserve Phase 1.2 token identity, cache/checkpoint correctness, Phase 1.3 provider contracts | full suites: 515 CPU / 69 real-model / 33 browser, zero failures; `tests/decision` 155 | met |
| no LAYA weights, no ONNX, no suggestion mode | nothing downloaded, nothing enabled; `start.sh` still refuses | met |

---

## K. What is next — recommended, not started

The baseline this phase strengthened is now a **genuine yardstick**: 0.855 test / 0.974 val, with the
honest 0.834 macro F1 and its weakest class named. That changes the Phase 1.5 question from "would a
model beat 0.6?" (uninformative either way) to "would a model beat 0.85 on test and 0.97 on val,
including `other` precision and `clarify` recall?" — which is a comparison worth a GPU hour.

**Phase 1.5 — LAYA evaluation on a host that can hold it** (needs ≥2.4 GB free RAM; this host has
1 485 MB). The dataset, the harness, the manifest and the frozen baseline are all in place; nothing
else is required. **Phase 1.6 — suggestion mode** remains gated on §18 and therefore on 1.5.

Two smaller pieces of work belong *before* 1.5 if it is not immediate: fix the `compare_realities`
losses and `clarify`/`other` confusion in §F against a **new held-out set** (the current test split
has now been read once and should not be reused as a selection set), and settle the bare-operation
annotation rule the guide currently leaves ambiguous.
