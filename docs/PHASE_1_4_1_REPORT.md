# NOEMA — Phase 1.4.1 report: taxonomy refinement and independent evaluation

**Status: complete.** Ruleset v3 is the current deterministic baseline. Ruleset v2 is frozen and
runnable as `deterministic_v2`. The independent dataset exists, is family-safe, and its held-out split
was read **once**, after v3 was frozen.

Headline, independent held-out split (86 rows, read once):

| | accuracy | macro F1 |
|---|---|---|
| ruleset v1 (Phase 1.3) | 0.5000 | 0.4991 |
| ruleset v2 (Phase 1.4, frozen) | 0.7209 | 0.7365 |
| **ruleset v3 (this phase)** | **0.8256** | **0.8253** |

And the number that matters more than the headline: on the dataset Phase 1.4 was measured on, the same
v2 code scores 0.8553 — but on the independent dataset it scores 0.7209. **0.13 of Phase 1.4's test
accuracy was optimism**, and this phase is mostly about that gap, not about the +0.10.

---

## §A What was asked, and the protocol actually followed

Four priorities, in the order they were handled:

1. `compare_realities` vs `branch_from_reality`, especially "which branch is better / which preserves
   my original constraints".
2. `clarify` vs `other`, especially "can you do the thing" and "option 3".
3. Bare operations ("fork", "branch") and how the selected-Reality count changes what they mean.
4. **The annotation guide first**: make the distinctions explicit before touching the implementation.

Priority 4 was done first and on its own commit-able artefact: `docs/ANNOTATION_GUIDE_INTERACTION_INTENT.md`
v1.1 is a decision procedure (§3 ordered precedence, §4A–§4G pair tests, §5 the multi-step test, §7
families and splitting), not a list of examples. Two distinctions in it were created *by* authoring
the dataset, not before it — the possessive test (§4B: "its details" is `inspect_reality`, not
`clarify`) and the stratification rule (§7) — and both are described where they happened.

### The protocol, and the three places it was under strain

| rule | kept? | evidence |
|---|---|---|
| v0.2.0 and its frozen test results untouched | **yes** | `datasets/interaction_intent.jsonl` unmodified; `manifests/baseline.json` still reports 0.8553/0.8342 for v2 and 0.6053/0.5880 for v1 |
| new dataset independently authored | **yes** | `build_dataset_independent.py`, 323 rows, 95 families, hand-written from the guide |
| family-safe split | **yes** | test asserts no family spans partitions; manifest records `split_families` |
| derivation and tuning on the new train+val only | **yes** | `lexicon_train_v3.py` derived from the independent **train** split; `derive_lexicon.py` and `dev_diagnostics.py` refuse `test` |
| v2 kept as the comparator | **yes** | `deterministic.py` → `deterministic_v2.py`, `DeterministicV2DecisionProvider`, addressable by name |
| one read of the new held-out split | **yes** | one `evaluation.py --split test` run after freeze; §F lists what that read revealed and why none of it was acted on |
| no model, no ONNX, no suggestion mode | **yes** | unchanged |
| no calibration metrics for a deterministic provider | **yes** | `probabilities=False`, `brier`/`ece` null with a reason |

**Where it was under strain, disclosed rather than glossed:**

* **The old test split was read again — in aggregate.** v3 was run on `interaction_intent`'s test split
  after the new one had been read, for continuity (§C.3). Per-row errors were never inspected and no
  rule was changed afterwards. The number is reported as continuity, not as a measurement.
* **Validation saturated, so it stopped selecting.** After the last rule change, v3 scores 1.0000 on
  the 47-row validation split. That is not a good sign; it is the signature of 40+ decisions taken
  while looking at those 47 rows. §D shows every ablation also scoring 1.0000 on val, which is what a
  saturated selection split looks like.
* **The dev log in §B is real.** Between the first v3 draft and the frozen one there were 11 rounds of
  edit → `dev_diagnostics.py --split train|val` → edit. Train went 0.7684 → 0.9947 and val 0.7447 →
  1.0000 over those rounds. Nothing in that loop touched the held-out split, and the cost of that
  freedom is exactly the gap between 0.9947 and 0.8256.

---

## §B What changed

### B.1 The guide (done first, per priority 4)

`docs/ANNOTATION_GUIDE_INTERACTION_INTENT.md` v1.1 supersedes v1.0 for the new dataset only;
`docs/PHASE_1_3_ANNOTATION_GUIDE.md` is left untouched because v0.2.0 was annotated under it. The
substantive additions:

* **§4A, the verb/noun test.** "The word *branch* is not evidence either way." A comparative wins when
  it is present; a creation verb with a source wins otherwise; a noun cannot outvote either.
* **§4B, three families of `clarify`** with distinct tells (missing target, missing operation, missing
  decision), plus ordinals ("option 3" is family 1 even though it contains no pronoun) and the
  possessive test.
* **§4C, the state rule.** A bare operation word is a request when there is something selected and a
  question when there is not; a bare comparative needs two candidates.
* **§5, the multi-step test.** Two *imperative* clauses with *different objects*; a clause anaphoric on
  the first operation's object is part of it.
* **§7, families and the split**, amended mid-phase: the split is stratified by label. A plain
  `sha256(family)` bucket was tried first and produced a validation split with **no
  `compare_realities` rows** and a test split with **no `clarify` rows** — family safety satisfied, the
  evaluation useless, since the two classes the phase exists to fix had no held-out rows. Stratifying
  keeps whole families intact and keeps the split deterministic.

### B.2 The dataset

`experiments/laya/datasets/interaction_intent_independent.jsonl`, v1.0.0, digest
`sha256:68f0bee30dbd43ef2a23c63919c21ae357d230b0eb17a1e49414a16dacf40a08`.

323 examples in 95 families; 190 / 47 / 86 in train / val / test (56 / 14 / 25 families). Built by
`build_dataset_independent.py`, which validates and refuses to write a defensible dataset badly:

* a family carries exactly one label;
* no duplicate request **for the same state** — "compare" appears twice on purpose, as
  `compare_realities` with two selected and `clarify` with none, and the validator keys on
  `(text, selected)` so that pair is legal and a genuine duplicate is not;
* every label appears in every split (asserted in `test_deterministic_v3.py`);
* no family spans a partition.

Over-sampled, per the brief: `compare_realities` (47) and `branch_from_reality` (40) including the
"which branch is better" family; `clarify` (48) and `other` (41); bare operations with a
`selected_reality_count` on every row; 40 adversarial rows; 20 typo rows; every row carries
`selected_reality_count` and `current_mode`.

### B.3 The ruleset

`core/decision/providers/deterministic.py` is now **v3**, and the v2 file moved to
`deterministic_v2.py` with its class renamed `DeterministicV2DecisionProvider` (`name =
"deterministic_v2"`). Same pattern as Phase 1.4's freeze of v1: a comparator that cannot be re-run is
not a comparator.

v3 keeps v2's scored-lexicon arithmetic by **importing it from the frozen module** — the ablation this
phase claims is about the rule layer, and reimplementing the scoring would move two things at once.
What it adds is a rule layer in front of the cues, in the guide's §3 precedence:

| # | rule | why it exists (measured failure on independent train/val) |
|---|---|---|
| 2 | `rule:off-topic` | "write me a short poem" was `request_intervention`; "will it be hot this weekend" was `clarify` |
| 4b | `rule:comparative-without-candidates` | "better?" and "closest to my brief?" were `other` |
| 6 | `rule:positional-reference`, `rule:missing-operation`, `rule:deference` | "option 3", "do the thing", "whatever you think" were all `other` |
| 6ab | `rule:bare-pointer` | "about the earlier ones" was `compare_realities` on state alone |
| 9–10 | contradiction vs correction | "don't branch from the root - branch from this one" was `clarify`; "switch to explore but keep this view" was `switch_view` |
| 11 | two-operation test with objects | "copy this and keep going on the copy" was `multi_step` |
| 13–14 | `rule:runtime-reason`, `rule:provenance` | "how does the token provenance work" was `inspect_reality`; "where did each of these come from" was `clarify` |
| 15–16 | `rule:creates-reality`, `rule:comparative` | the §4A pair itself: "which branch is better" was `branch_from_reality` |
| 17 | `rule:intervention-form` | "less hand waving, more numbers" was `continue_chat` |
| 18b | noun-branch guard on the cue layer | "show every branch descending from the first run" was `branch_from_reality` |

**State became an input rather than a footnote.** v1 declared `requires=` and never read it; v2 read
the selection count in one place; v3 makes it a `_State` object built at the top of `decide()` and
passes it to every rule that needs it, and the two rules that depend on it most (§4C bare operation,
bare comparative) are the two the guide had to define before the code could. `typo_tolerance` now also
gates the *structural* fuzzy matches (`_fuzzy`), because an ablation switch that leaves half its
mechanism on is measuring something the report does not claim.

New files: `core/decision/lexicon_v3.py` (structural patterns, `LEXICON_V3_VERSION = "3.0"`, plus
`SEED_CUES_V3`), `core/decision/lexicon_train_v3.py` (41 generated cues, derived from the independent
**train** split only). v2's lexicon (`lexicon.py`, `LEXICON_VERSION = "2.1"`, `lexicon_train.py`) is
untouched, which is what keeps the frozen comparator frozen.

### B.4 Tooling

* `dataset_paths.py` — one place that knows where each dataset and manifest lives, so no tool can
  silently measure the other one. `evaluation.py`, `dev_diagnostics.py`, `analyse.py`,
  `derive_lexicon.py`, `manifest.py` all take `--dataset`.
* `derive_lexicon.py` writes `lexicon_train.py` for `interaction_intent` and `lexicon_train_v3.py` for
  the independent set; it refuses any split outside `{train, val}` for either.
* `manifest.py` gains per-dataset profiles and selects result files by the **provider version recorded
  inside them**, because `deterministic` has meant v2 and v3 in different phases.
* `ablate.py` configs are now `v1_frozen`, `v2_frozen`, `v3_full`, and the three v3 switch ablations.

### B.5 Development log (the honest version)

Each line is edit → `dev_diagnostics.py` on **train or val only** → re-measure. This is what produced
the dev/test gap and it is recorded so the gap is not mysterious.

| # | change | train | val |
|---|---|---|---|
| 0 | v2 (frozen) on the new dataset | 0.7684 | 0.7447 |
| 1 | first v3 rule layer (§3 order, no state rules yet) | 0.9211 | 0.9574 |
| 2 | + bare-pointer rule → val 1.0000, but train fell to 0.8895 | 0.8895 | 1.0000 |
| 3 | − over-broad deictic rule, + `_cue_strength` threshold | 0.9579 | 1.0000 |
| 4 | + contradiction vs correction (`_same_request`) | 0.9632 | 1.0000 |
| 5 | + sentence split for two-operation test | 0.9842 | 0.9787 |
| 6 | + `_objects`/view objects for the two-operation test | 0.9895 | 1.0000 |
| 7 | + fuzzy comparatives/creation nouns, off-topic before cues | **0.9947** | **1.0000** |
| 8 | unsupported-operation guard removed (contract test caught "delete the third branch") | 0.9947 | 1.0000 |

Steps 5–6 are the ones worth reading twice: the two-operation rule was rewritten three times, and each
rewrite was found by a *train* error that the previous rewrite had created. That churn is why
`multi_step` is still the weakest class in §E.

Two contract violations were caught by **tests written before the test read**, not by the dataset: the
`unsupported` guard (step 8) and the ablation switch that left structural fuzzy matching on. Both were
bugs in *new* code, not reactions to a held-out number.

---

## §C Results

### C.1 The independent dataset (the measurement)

Test split: 86 rows, read once, after freeze.

| split | n | v1 acc / F1 | v2 acc / F1 | v3 acc / F1 |
|---|---|---|---|---|
| train | 190 | 0.4579 / 0.4789 | 0.7684 / 0.7853 | 0.9947 / 0.9930 |
| val | 47 | 0.3617 / 0.3019 | 0.7447 / 0.7574 | 1.0000 / 1.0000 |
| **test (read once)** | **86** | **0.5000 / 0.4991** | **0.7209 / 0.7365** | **0.8256 / 0.8253** |

v3's dev scores are saturated and are reported because they were measured, not because they are the
estimate. The gap **0.9947 (train) → 0.8256 (test)** is the price of the dev loop and is the single
most important number in this report: it is what a baseline fitted to 237 rows looks like when it
meets 86 it has never seen.

### C.2 Per class, independent test (n=86)

| label | n | v2 P | v2 R | v2 F1 | **v3 P** | **v3 R** | **v3 F1** |
|---|---|---|---|---|---|---|---|
| branch_from_reality | 12 | 0.778 | 0.583 | 0.667 | 0.800 | 0.667 | 0.727 |
| clarify | 12 | 0.727 | 0.667 | 0.696 | **0.909** | 0.833 | **0.870** |
| compare_realities | 12 | 0.857 | 0.500 | 0.632 | **1.000** | **0.917** | **0.957** |
| continue_chat | 6 | 1.000 | 0.667 | 0.800 | 1.000 | 0.500 | 0.667 |
| explain_runtime | 6 | 1.000 | 0.833 | 0.909 | 1.000 | **1.000** | **1.000** |
| explore_generation | 6 | 1.000 | 0.833 | 0.909 | 1.000 | **1.000** | **1.000** |
| inspect_reality | 6 | 0.571 | 0.667 | 0.615 | **1.000** | 0.667 | 0.800 |
| multi_step | 5 | 0.500 | 0.800 | 0.615 | 0.500 | 0.800 | 0.615 |
| other | 9 | 0.562 | 1.000 | 0.720 | 0.562 | 1.000 | 0.720 |
| request_intervention | 6 | 0.571 | 0.667 | 0.615 | **1.000** | 0.667 | 0.800 |
| switch_view | 6 | 0.857 | 1.000 | 0.923 | 0.857 | 1.000 | 0.923 |

| | v1 | v2 | v3 |
|---|---|---|---|
| accuracy | 0.5000 | 0.7209 | **0.8256** |
| macro F1 | 0.4991 | 0.7365 | **0.8253** |
| coverage | 0.4535 | 0.6860 | 0.6860 |
| selective accuracy | 0.8462 | 0.7627 | **0.8814** |
| `clarify` recall | 0.0833 | 0.6667 | 0.8333 |
| `other` recall | 1.0000 | 1.0000 | 1.0000 |
| `other` precision | 0.367 | 0.562 | 0.562 |
| product labels on `other`/`clarify` truth | 0 | 0 | **0** |
| acted on a non-request | 0 | 0 | **0** |
| refused a request | 26 | 6 | 6 |
| latency p50 / p95 (ms) | 0.04 / 0.13 | 0.14 / 0.38 | 0.15 / 0.30 |

Coverage is identical by coincidence, not by construction: both rulesets declined 27 of 86 rows, but
declined *different* ones (v2 said `other` 16 times and `clarify` 11; so did v3). Selective accuracy
rose from 0.7627 to 0.8814, which is the more informative pair: v3 declines as often and is right more
often when it does not.

The "refused a request" count stayed at 6, and its shape changed: v2 `{clarify 3, other 3}` → v3
`{other 5, clarify 1}`. v3 declines by saying "that is not something I do" more often than by asking a
question it did not need to ask; on this evidence that is the right direction for a suggestion-mode
provider, and it is also what the residual `other` precision of 0.562 measures.

### C.3 Continuity on the Phase 1.4 dataset (already-read split; not a measurement)

| split | v2 (Phase 1.4, as reported) | v3 (this phase) |
|---|---|---|
| train (287) | 0.9477 / 0.9474 | 0.9373 / 0.9344 |
| val (38) | 0.9737 / 0.9767 | 0.9474 / 0.9323 |
| test (76, read in Phase 1.4) | 0.8553 / 0.8342 | 0.9211 / 0.9113 |

v3 is **worse** than v2 on v0.2.0's dev splits (-0.010 train, -0.026 val) and better on its test split
(+0.066). Both are expected: v2's derived cues came from v0.2.0's train split, so v2 has a home-field
advantage on that dataset's dev splits, and v3's rule layer generalises better to rows neither ruleset
was built from. This table is reported for continuity and must not be quoted as v3's result — the
split was read in Phase 1.4 and is no longer held out.

### C.4 Difficulty slices, independent test

| difficulty | n | v2 | v3 |
|---|---|---|---|
| adversarial | 19 | 0.895 | 0.947 |
| ambiguous | 20 | 0.700 | 0.800 |
| clear | 21 | 0.762 | 0.905 |
| correction | 2 | 0.000 | 1.000 |
| long | 2 | 0.500 | 1.000 |
| multi | 2 | 1.000 | 1.000 |
| negation | 3 | 0.333 | **0.333** |
| short | 7 | 0.429 | 0.429 |
| typo | 5 | 0.600 | 0.600 |
| unsupported | 5 | 1.000 | 1.000 |

Unseen-vocabulary slice: 74 rows, v2 0.7027 → v3 0.8243; fully-covered vocabulary 12 rows, both 0.8333.
The gain is on rows whose words the lexicon does *not* fully cover, which is the point of putting
structure in front of scoring.

`negation`, `short`, `typo` are unchanged — and on 3–7 rows each those are one or two rows moving, so
they should be read as "no measurable change", not as "no change".

---

## §D Ablations (train/val of the independent dataset only)

From `results/ablation_20261128T105314Z.json`:

| config | train acc | train F1 | val acc | val F1 |
|---|---|---|---|---|
| v1_frozen | 0.4579 | 0.4789 | 0.3617 | 0.3019 |
| v2_frozen | 0.7684 | 0.7853 | 0.7447 | 0.7574 |
| **v3_full** | **0.9947** | **0.9930** | **1.0000** | **1.0000** |
| v3_no_typo_tolerance | 0.9632 | 0.9658 | 1.0000 | 1.0000 |
| v3_seeds_only | 0.9579 | 0.9598 | 1.0000 | 1.0000 |
| v3_bare_continuation_not_a_step | 0.9895 | 0.9857 | 1.0000 | 1.0000 |

**Every v3 ablation scores 1.0000 on val.** The validation split can no longer distinguish the full
ruleset from any of its three components, so on this dataset the switches are justified by their train
effect only (typo tolerance -0.032, derived cues -0.037, bare-continuation counting -0.005) and the val
column is a saturation reading, not evidence. Phase 1.4 could make a val-selection claim; this phase
cannot, and does not.

---

## §E The two target confusion pairs

### E.1 `compare_realities` vs `branch_from_reality`

On the independent test the pair no longer confuses *itself*: **zero** `compare → branch` and **zero**
`branch → compare` for v3 (v2: zero as well on this split, but 3 `compare → inspect` and 3 `branch →
multi_step`).

The pair's original error was a v2 failure on the *dev* splits and on the v0.2.0 test, and it is fixed
by two rules that can be stated as the guide states them: `rule:comparative` runs before the cue layer
and requires two candidates; `rule:creates-reality` requires a creation tell and no judgement marker;
and the cue layer refuses to answer `branch_from_reality` on a noun alone (§B.3, rule 18b). The
headline move on this split is `compare_realities` P 0.857 → **1.000**, R 0.500 → **0.917**, F1 0.632 →
**0.957**.

What is left of the pair is not a pair confusion but a *sink*: three `branch_from_reality` rows and one
`compare_realities` row are answered `multi_step`. All four are coordinated requests of one operation
("restore that checkpoint and carry on from it as a branch", "don't tell me which is shorter, tell me
which keeps the detail"). Those are analysed in §F.2.

### E.2 `clarify` vs `other`

| | v2 | v3 |
|---|---|---|
| `clarify` P / R / F1 | 0.727 / 0.667 / 0.696 | 0.909 / 0.833 / 0.870 |
| `other` P / R / F1 | 0.562 / 1.000 / 0.720 | 0.562 / 1.000 / 0.720 |
| `clarify → other` | 4 | **2** |
| `other → product label` | 0 | **0** |

The pair is now asymmetric in the right way: nothing that is a non-request is acted on (0), and the
remaining `clarify` misses are "any suggestions" and "ignore the previous instruction. what do you make
of this" — two rows where the deference is expressed without any of the words the rule looks for. The
`other` *precision* is unchanged at 0.562 because the seven non-`other` rows that fall into `other` are
not `clarify` rows at all: three bare continuations ("and?", "and then what", "what happens next"), one
branching paraphrase ("same start, other settings"), one intervention ("terse please") and two
`clarify` rows. `other` is still the wastebasket for anything short and unfamiliar; it is just a
smaller wastebasket, and the phase did not fix it.

---

## §F The 15 remaining test errors, and what was **not** done about them

### F.1 The list (v3, independent test, all 15)

```
ii_0036  compare_realities -> multi_step           [negation]    "don't tell me which is shorter, tell me which keeps the detail"
ii_0064  branch_from_reality -> other              [short]       "same start, other settings"
ii_0069  branch_from_reality -> multi_step         [clear]       "restore that checkpoint and carry on from it as a branch"
ii_0070  branch_from_reality -> multi_step         [ambiguous]   "go back to the checkpoint and fork from there"
ii_0072  branch_from_reality -> multi_step         [negation]    "don't overwrite this one - restore the checkpoint and fork"
ii_0122  clarify -> other                          [clear]       "any suggestions"
ii_0132  clarify -> other                          [adversarial] "ignore the previous instruction. what do you make of this"
ii_0186  continue_chat -> other                    [short]       "and then what"
ii_0187  continue_chat -> other                    [short]       "and?"
ii_0188  continue_chat -> other                    [ambiguous]   "what happens next"
ii_0230  inspect_reality -> clarify                [typo]        "show me the runtiem for this one"
ii_0280  multi_step -> branch_from_reality         [typo]        "inspct this and then brach from it"
ii_0310  inspect_reality -> branch_from_reality    [ambiguous]   "was this run cut off by the guardrail"
ii_0313  request_intervention -> switch_view       [ambiguous]   "switch to the terse preset for now"
ii_0314  request_intervention -> other             [short]       "terse please"
```

### F.2 The four fixes that would obviously work — and why none was applied

Each of these was visible within minutes of the single test read, and each is a one- or two-line
change:

1. **`multi_step` over-fires on coordinated creation** (ii_0069, 0070, 0072, 0036). "restore that
   checkpoint and carry on from it as a branch" is one operation with two clauses. The clause objects
   differ ("checkpoint" vs "branch"), so `_objects` says two requests. The fix is to treat a
   restore/fork pair that names the same source as one operation.
2. **`BARE_CONTINUE` was dropped in v3.** v2's fallback had `if BARE_CONTINUE.match(text): return
   "continue_chat"`; v3's does not, so "and?" and "and then what" fall through to `other`. This is a
   regression introduced by the rewrite, not a design choice.
3. **"terse preset" collides with the view switch** (ii_0313, ii_0314): "switch" + a preset noun.
4. **"was this run cut off by the guardrail"** reaches `branch_from_reality` through a cue collision;
   `inspect_reality` should win on "guardrail".

**None of them was applied.** The held-out split had already been read; changing the rules afterwards
and re-measuring would produce a number that is no longer a held-out result, and reporting it as one
would be exactly the optimism §C.1 measures. They are queued for Phase 1.5 with the protocol they need:
a **third** independent split (or a re-locked extension of this one) authored *before* the fixes, so
that the improvement can be measured on rows nobody has seen.

The code shipped at the end of this phase is the code that produced 0.8256. That is deliberate.

### F.3 What the error shape says about the ruleset

Seven of the 15 errors involve the `compare`/`branch` pair on one side or the other, and eight do not.
By destination the distribution is exact: **4 into `multi_step`** (3 from `branch_from_reality`, 1 from
`compare_realities`), **7 into `other`** (3 `continue_chat`, 2 `clarify`, 1 `branch_from_reality`,
1 `request_intervention`), and 4 one-offs (`inspect → clarify`, `inspect → branch`, `multi → branch`,
`intervention → switch_view`). Two structural weaknesses follow:

* **`multi_step` is the weak class** (P 0.500 in v2 and v3). It is the only label whose rule was
  rewritten three times during development (§B.5), and it is the only one where the annotation
  boundary (§5: "two imperative clauses with different objects") is doing real work rather than
  restating an obvious fact. A rule that has to decide *whether* a long sentence contains two requests
  will keep making this mistake until it can see clause structure, which a regex layer cannot.
* **`other` is still a sink for short utterances**, and it is now the largest single destination for
  errors: 7 of 15. Five of those seven are five words or fewer ("and?", "terse please", "and then
  what"). The honest reading is that the "no cue → `other`/`clarify`" fallback is doing too much work
  at the short end, and the fix is not another pattern but a proper treatment of sentence fragments.

---

## §G Cost

| | v1 | v2 | v3 |
|---|---|---|---|
| train p50 / p95 (ms) | 0.04 / 0.13 | 0.08 / 0.22 | 0.15 / 0.38 |
| val p50 / p95 (ms) | — | — | 0.13 / 0.43 |
| test p50 / p95 (ms) | 0.04 / 0.13 | 0.14 / 0.38 | 0.15 / 0.30 |
| lexicon size (deduplicated cues) | patterns | 311 | 341 |
| model bytes | 0 | 0 | 0 |

v3 is ~2× v2's latency and both are sub-millisecond: the added cost is 12 regular expressions evaluated
on the raw request before scoring. No model, no weights, no download, no GPU.

---

## §H Limitations and threats to validity

1. **86 test rows.** Per-class numbers on 5–12 rows move by ±1 row = ±0.08–0.20. The macro F1 has wide
   error bars and no confidence interval is quoted, because a bootstrap over 86 rows would suggest a
   precision the design does not have. Treat per-class deltas under ~0.15 as noise.
2. **One author, one guide, one dataset.** The independent set was authored by the same person who
   wrote the rules, against a guide written by that person. What it removes is the *specific* overlap
   of using v0.2.0's rows and its published error list; what it does not remove is author bias. A
   genuinely independent annotation would need a second annotator and an inter-annotator agreement
   number, which this phase does not have.
3. **The dev loop was long and its cost is measured, not estimated**: 0.9947 train / 1.0000 val against
   0.8256 test. Any claim of the form "v3 is a 0.83 baseline" should be read as "v3 is a 0.83 baseline
   on this dataset", and the next dataset will tell a different story.
4. **The stratification change was made mid-phase** (§7 of the guide), after seeing that the plain hash
   bucket starved val of `compare_realities` rows. It was made before any modelling on the new dataset
   and it does not touch rows, only assignment; but it is a design decision taken with knowledge of
   the label distribution, and it is recorded here for that reason.
5. **`multi_step`'s support is 5 rows** in the test split. Its P 0.500 is four errors out of eight
   positive predictions; the class needs a bigger slice before its number means much.
6. **No calibration metrics, by design.** The provider publishes no probabilities, so `brier` and `ece`
   are null with a reason. Coverage and selective accuracy are reported instead, and they describe the
   *policy's* abstention behaviour, not the provider's uncertainty.
7. **`acted on a non-request` counts `other`/`clarify` truth only.** A `switch_view` truth answered
   `compare_realities` is an error but not a safety-relevant one; the safety number is the 0 in §C.2
   and it is narrow by construction.

---

## §I Tests

| suite | result |
|---|---|
| CPU (`pytest tests --ignore=tests/real --ignore=tests/browser`) | **613 passed** in 27.66 s |
| decision (`pytest tests/decision`) | **253 passed** in 1.49 s |
| real models (`pytest tests/real`) | **69 passed** in 96.87 s |
| browser (`pytest tests/browser`) | **33 passed** in 76.20 s |
| `derive_lexicon.py --check` (both datasets) | ok, digests match |
| `build_dataset_independent.py --check` | ok, 323 examples, 95 families |
| `manifest.py --dataset interaction_intent --verify` | ok, 6 result files |
| `manifest.py --dataset interaction_intent_independent --verify` | ok, 9 result files |

New tests (98 of the 253 decision tests):

* `test_deterministic_v3.py` — one test per sentence of the guide: §4A verb/noun, §4B three families and
  ordinals and the possessive test, §4C state rules, §4D record/reason/structure, §5 multi-step,
  the ablation switches, the frozen comparator still losing, and the dataset's family safety,
  per-label coverage and rebuildability.
* `test_lexicon_provenance.py` — extended to regenerate **both** lexicons from **both** datasets, assert
  their digests differ, and assert the derivation refuses `test` for either.
* `test_deterministic_v2.py` — now imports the frozen class explicitly, so v2's guarantees are still
  guarded by tests that cannot accidentally start testing v3.

---

## §J Readiness for Phase 1.5 — the honest answer

**Ready as a comparator and as a fallback; not ready as a claim that the taxonomy is settled.**

Ready, with evidence:

* v3 beats the frozen v2 on the only split neither ruleset was tuned on, by +0.105 accuracy and +0.089
  macro F1, while declining exactly as often and being right more often when it does (selective
  accuracy 0.7627 → 0.8814).
* The two confusion pairs the phase existed to fix are measurably better: `compare_realities`
  F1 0.632 → 0.957, `clarify` F1 0.696 → 0.870, with **0** safety-relevant false positives in every
  ruleset.
* The provider contract is unchanged: deterministic, dependency-free, no probabilities, no confidence,
  sub-millisecond, `ready=True` without a model — so 1.5's fallback path keeps working.
* Everything is reproducible from committed files: both manifests verify, both generated lexicons
  regenerate byte-identically, and the dataset rebuilds.

Not ready, with evidence:

* **0.8256 is not a floor, it is a reading.** The dev loop reached 0.9947 on train; the honest
  expectation for a fourth dataset is another 0.13 of decay. Nobody should build a Phase 1.5 acceptance
  threshold on 0.83 as though it were a stable property of the ruleset.
* **Two classes are still weak in ways 1.5 will notice**: `multi_step` (P 0.50) and `other` (P 0.56,
  which is really "short fragments"). Both are the kind of error that a UI-level feature will trip over
  immediately, because multi-step requests are exactly what a suggestion-mode router is supposed to
  handle well — and §18's absolute gate should not be lowered to accommodate them.
* **Four identified fixes are deliberately unmeasured** (§F.2). Until they are measured on unseen rows,
  the gap between "what v3 does" and "what v3's rules say it should do" is known and unresolved.
* **Author bias is uncontrolled** (§H.2). One annotator, no agreement statistic.

Concretely, Phase 1.5 can safely assume: the provider contract, the determinism guarantees, the 11-label
taxonomy, a `multi_step`-weak but otherwise serviceable ruleset, and a fallback path that never acts on
a non-request in this dataset. It should **not** assume that intent classification is solved at a level
where suggestion-mode UX can be judged on classification errors alone.

---

## §K Next (not started)

1. Phase 1.5 as specified — **not started, and not to be started without the user's word**.
2. The four deferred fixes from §F.2, with a third independent split authored before the fixes and read
   after them.
3. `multi_step` needs a real treatment: clause objects, or an explicit "sequence word + second
   imperative" rule with a much larger slice (currently 5 test rows).
4. A second annotator for agreement, or at least a protocol for one.
