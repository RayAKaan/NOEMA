# Phase 1.2 — Token-Level Continuation and Context Fidelity

**Status:** implemented, tested, committed, validated on real GPT-2 weights on CPU.
**Verdict on the central requirement:** a continuation now runs on the exact token sequence that
defines its parent Reality. The client names the parent and sends the text it typed; the server
reads the parent's stored ids, appends the tokenised tail, validates tokenizer/model/context
compatibility, and refuses with a typed error when it cannot establish exactness. Text
reconstruction is still *possible* (`source: "text"`, recorded as `exact: false`) but it is no
longer on the path the product uses, and the interface is required to say so when it happens.

Five defects were found while doing this, four of them silent wrong-answer paths, and each is
fixed and tested. Two of the five were found by measuring rather than reading — one of them was
in the measurement script itself (§9.3).

No GPU, no cloud, no paid compute, no weight downloads: the real-model evidence is the locally
cached `gpt2` on CPU (`torch 2.15.0+cpu`, `transformers 5.24.1`, Python 3.13).

---

## 1. Commits

| commit | contents |
|---|---|
| `c44cec3` | **feat(continuation)** — `core/continuation.py` (the contract), id path through `core/engine.py`, `token_provenance` on `Reality` and through the store, `tokens` block in the runtime document, `continue_from_parent` / `prompt_token_ids` / `expect_parent_token_count` on `/api/branch`, 21 unit + 22 integration tests |
| `428e79f` | **fix(cache)** — a cropped handle must describe the sequence it now holds (`HFCheckpoint.truncate(..., token_ids=)`), the engine passes ids to its guardrail crop, `FakeCache.truncate` accepts the keyword, 13 real-model tests |
| `451eccb` | **feat(web)** — the client names the parent instead of rebuilding the prompt, the runtime panel's *Token sequence* block, 3 browser tests |
| this commit | this report and the measurement artifact |

Phase 1.1 commits, unchanged and still verified: `6a30547`, `4d9a6c2`, `13cf98c`, `5c50939`,
`0d84c71`, `8410883`.

---

## 2. What the phase removed

Before, every continuation was a text round trip:

```
client:  prompt = parent.prompt + parent.generated        (string concatenation)
server:  ids    = tokenizer.encode(prompt)                (re-tokenisation)
compiler: compare(ids, parent.cached_ids)  -> reuse | diverged
```

The middle line is the problem. `decode` then `encode` is not the identity on arbitrary text, so
the comparison was between the parent's cache and *a different sequence that happened to be
spelled the same way*. When they differed the compiler was right to price a rebuild — and the
user paid a full prefill for a continuation whose cache was intact.

After:

```
client:  POST /api/branch { parent_reality_id, prompt: "<typed text>", continue_from_parent: true }
server:  ids = parent.token_history.all_ids + tokenizer.encode("<typed text>")
compiler: compare(ids, parent.cached_ids)  -> extension (or a typed refusal)
```

The prefix is never text again on this path, so it cannot be mis-tokenised.

### The divergence this was reproduced from (§2)

GPT-2, prompt `The ocean city and the bells`, guardrail threshold 0.4, 24 new tokens. The run
stops with text ending `"of people.\n\n"` and **25** ids in its history. Re-encoding
`prompt + generated` gives **24** ids, diverging at index 23 — the trailing newline pair collapses.

| what the request carried | plan | relation | reusable | to rebuild | resumed at | actual |
|---|---|---|---|---|---|---|
| parent ids + `" of the harbour rang"` (no tail text) | `reuse` | `exact` | 25 | 0 | 25 | `reused` |
| parent ids + tail | `reuse` | `extension` | 25 | 4 | 25 | `reused` |
| accumulated text (pre-1.2) | `recompute` | `diverged` | 0 | 28 | 0 | `recomputed` |

The third row is not a compiler bug, and this phase does not "optimise prefix-divergent reuse"
to make it disappear (§5 forbids that in as many words). What changed is that the product no
longer *manufactures* the divergence.

---

## 3. The token identity contract

`core/continuation.py` is the only place that turns a request into a sequence. Everything the
engine runs comes from `resolve()`.

**Shape.** `resolve(parent, new_text, adapter, model_identity, tokenizer_hash, *, continuation,
client_ids, expect_parent_token_count, context_window, conversation_id) -> Resolved`, where
`Resolved` carries `prompt_ids`, `token_provenance`, and the numbers the runtime document
prints (`parent_token_count`, `appended_tokens`, `sequence_digest`).

**Rules, in the order they are enforced:**

1. A continuation must name a parent. No parent → `CONTINUATION_PARENT_REQUIRED` (422).
2. The parent must be in the same conversation → `CONTINUATION_WRONG_CONVERSATION`.
3. The parent must be usable: `failed` → `CONTINUATION_PARENT_UNUSABLE`; an empty history →
   `CONTINUATION_EMPTY_PARENT`. `paused` (guardrail stop) is continuable — that is the case the
   phase exists for.
4. Tokenizer fingerprint must match → `CONTINUATION_TOKENIZER_MISMATCH` (both fingerprints in
   the error).
5. Model id/revision must match → `CONTINUATION_MODEL_MISMATCH`.
6. If the client says how long the parent was (`expect_parent_token_count`), it must agree →
   `CONTINUATION_PARENT_STALE`.
7. Client-supplied ids are **never trusted**: they must extend the parent's stored sequence
   exactly, and the first disagreeing index is reported → `CONTINUATION_TOKEN_SEQUENCE_MISMATCH`.
   Ids shorter than the parent are refused with the same code, not silently accepted as a prefix.
8. Text and ids in the same request must agree → `CONTINUATION_TEXT_IDS_DISAGREE`.
9. Non-integer or negative ids → `CONTINUATION_INVALID_TOKEN`; an empty sequence →
   `CONTINUATION_EMPTY`.
10. The result must fit the model's published context window → `CONTINUATION_CONTEXT_TOO_LONG`,
    refused *before* execution rather than truncated after it.

**Provenance vocabulary** (`Reality.token_provenance`, surfaced as `runtime.tokens`):

| `source` | `exact` | meaning |
|---|---|---|
| `parent_history` | `true` | ids are the parent's stored sequence verbatim (empty append) |
| `parent_history+appended_text` | `true` | parent ids + tokenised tail — the normal continuation |
| `request_ids` | `true` | a server-validated client sequence (extending a parent, or a root by ids) |
| `recorded_ids` | `true` | a replay of an existing Reality's ids (`verify_reuse`) |
| `text` | `false` | the run re-tokenised text — the pre-1.2 shape |
| *(absent)* | `null` | a document written before Phase 1.2: nothing is claimed |

`exact: null` is deliberately distinct from both `true` and `false`. "Not recorded" is not
evidence of exactness and is not evidence of the opposite; the UI prints it as
`not recorded — this document carries no token provenance`.

---

## 4. API and persistence changes (§4)

Kept as small as the requirement allows: **no token arrays cross the boundary in the normal
case**, because the server already owns them.

`POST /api/branch`, three optional fields, all additive:

| field | type | meaning |
|---|---|---|
| `continue_from_parent` | `bool` (default `false`) | `prompt` is the text to *append* to the parent's stored ids. Omitted ⇒ pre-1.2 meaning (whole prompt, tokenised as given). |
| `prompt_token_ids` | `int[] \| null` | an explicit sequence, validated against the parent (§3 rule 7). Present for clients that must hold the sequence themselves; the shipped UI never sends it. |
| `expect_parent_token_count` | `int \| null` | a cheap staleness guard: refuse if the parent no longer holds that many tokens. |

Errors are `422` with a typed `detail.code` from the §3 list (`CONTINUATION_PARENT_REQUIRED`
covers the no-parent case), and `404` for an unknown parent id. A refused continuation never
executes, so it never writes a Reality.

`GET /api/reality/{id}/runtime` gains one block:

```json
"tokens": {"recorded": true, "source": "parent_history+appended_text", "exact": true,
           "parent_reality_id": "r_…", "parent_token_count": 25, "appended_tokens": 4,
           "prompt_tokens": 29, "tokenizer_hash": "…", "sequence_digest": "sha256:…"}
```

Persistence: `Reality.token_provenance` (a dict) plus the fields Phase 1.1 already stored
(`token_history.prompt_ids` / `generated_ids`, `config_hash`, model and tokenizer fingerprints,
`fork_at_token`, `parent_ids`). `store/reality_store.py` round-trips it, and a document written
before this phase loads with `token_provenance == {}` — the read path then reports
`recorded: false` rather than inferring provenance from the presence of ids. **Old records are
never reinterpreted as having token provenance they do not have**; a test
(`test_a_document_without_provenance_reports_recorded_false`) pins exactly that by rewriting a
stored document and reading it back.

Compatibility: every previously valid request still means what it meant. The only behavioural
change for a request that *does* set the new flag is the one it asked for.

---

## 5. The twelve cache/compiler cases (§5)

All are exercised on the stub (unit/integration) and, where weights are needed, on real GPT-2.
For each: the compiler plan, the actual runtime record, cache coverage, absolute positions, and
— where a comparison is meaningful — a clean recomputation.

| # | case | where | result |
|---|---|---|---|
| 1 | exact continuation, unchanged ids | `test_an_exact_continuation_with_no_new_text_resumes_at_the_end`, unit `test_an_empty_append_reuses_the_cached_sequence_verbatim` | `reuse`/`exact`, 0 to rebuild, reuse from `total_len`, actual `reused` |
| 2 | newly appended ids | `test_a_continuation_runs_on_the_parents_exact_ids`, `test_an_extension_reuses_every_cached_position_and_prices_only_the_tail` | `reuse`/`extension`, tail priced only, `resume == parent_len` |
| 3 | boundary tokenisation change | real `test_a_lossy_round_trip_no_longer_costs_the_cache` | the lossy round trip is asserted to *still be lossy*, and the id path reuses 25/25 where the text path reuses 0 |
| 4 | trailing newline | real `test_boundary_text_appends_without_disturbing_the_prefix[trailing_newline]` | prefix unchanged, cache reused |
| 5 | leading whitespace | same, `[leading_whitespace]` (and the UI no longer trims it — §7, D3) | prefix unchanged, cache reused |
| 6 | Unicode / multibyte | same, `[unicode]` (`délta 日本語 façade`), `[emoji]` (`🜁 delta`) | prefix unchanged, cache reused, no replacement chars |
| 7 | special tokens | same, `[special_tokens]` (`<|endoftext|> delta`) | prefix unchanged, cache reused |
| 8 | truncation to a strict token prefix | `test_a_truncated_parent_is_continued_from_its_stored_tokens` (integration + real) | `truncation`-family plan honoured; the crop restamps the digest (D1) and the run is `reused` |
| 9 | unrelated parent context | `test_an_unrelated_parent_context_is_refused_not_reused` | `422 CAPABILITY_UNSUPPORTED`, plan `reject`, reason `context_unrelated`, `reusable_tokens 0` — refused, never silently reused |
| 10 | checkpoint restoration then continuation | real `test_a_continuation_of_a_restored_checkpoint_is_still_token_exact` | fresh `Engine`, restore, continue by id: `reused`, `verified true` |
| 11 | branching from an older Reality | `test_branching_from_an_intermediate_reality_uses_that_realitys_ids`, real `test_a_branch_from_an_older_reality_does_not_borrow_its_siblings_tokens` | the older Reality's ids are used; a later sibling's tokens are not inherited |
| 12 | continuation after guardrail truncation | real suite's parent in every test (`stop_reason: guardrail`), `test_a_paused_parent_is_continuable` | the cropped sequence is the sequence that continues; cache reused |

Plan/runtime agreement is checked everywhere the plan prices a reuse: the integration tests
compare `executed_plan.coverage` against the engine's own execution record, and Phase 1.1's
`observed` field keeps the two vocabularies apart. No test infers reuse from a plan.

Divergence is never hidden: when a sequence genuinely diverges the plan says `diverged` with
`reusable_tokens 0`, and the interface shows it (`test_a_divergent_token_sequence_is_refused_rather_than_reused`).

---

## 6. Branching (§6)

A branch runs on the selected Reality's ids and nothing else. The failure modes §6 names are
each excluded by construction, not by convention:

* **a later sibling's tokens** — `parent.token_history` is immutable after the run and the child
  is built from `parent` alone; a sibling is never in scope. Pinned by
  `test_a_branch_from_an_older_reality_does_not_borrow_its_siblings_tokens`.
* **discarded guardrail output** — the parent's history is what the guardrail crop left, and the
  crop now restamps the digest so the handle and the history describe the same sequence.
* **tokens outside checkpoint coverage** — coverage is computed from the restored handle's
  `token_position`, so a shorter checkpoint yields a `truncation` plan, not a reuse.
* **an incompatible tokenizer's sequence** — refused at `resolve` (rule 4).
* **a stale live cache handle** — a handle is keyed by its own digest; a handle describing a
  different sequence raises `CacheInvalidated` and the engine drops it (visible in the event log
  as `cache.handle_dropped`).

Ancestry is verified independently of text: `parent_ids`, `fork_at_token` and
`token_provenance.sequence_digest` are stored fields, and
`test_ancestry_is_recorded_independently_of_text` builds two Realities with *identical text* and
different histories to show that text cannot stand in for ancestry.

---

## 7. Interface (§7)

Visual identity is unchanged: same three modes, same six graph layouts, no new dashboard, no new
node types. The additions are inside the existing runtime panel and the existing composer.

* **Composer** — a continuation shows a quiet chip, *exact token continuation*, whose title says
  the server appends the typed text to the parent's stored ids. The *prefix not loaded* blocker
  now applies to forks only, because a continuation needs the parent's id and not its document.
* **Runtime panel** — a *Token sequence* block: `exact ids` / `re-tokenised from text` as a chip,
  the source, parent Reality and its token count, appended token count, prompt token count,
  tokenizer fingerprint and sequence digest. Documents without provenance print
  `not recorded — …`.
* **The panel never claims exactness the server did not establish.** The chip is driven by
  `tokens.exact`; `recorded: false` prints a different sentence rather than defaulting to either
  verdict, and `reconstructed_from_text: true` prints the consequence in words
  (`this run re-tokenised text, so its prompt ids are only as exact as the tokenizer's round
  trip.`).
* No internals in the default view: the block lives behind the existing inspector disclosure,
  and the one-line status only grows by a three-word token reading.

Accessibility: the new elements reuse existing chip/row components, are keyboard reachable
through the existing disclosure, and add no motion.

---

## 8. Tests (§8)

| suite | tests | what it pins |
|---|---|---|
| `tests/unit/test_continuation_contract.py` | 21 | the §3 rules: exact ids, empty append, digest scope, text runs marked inexact, plain forks unchanged, tokenizer/model/revision mismatch, stale length, failed vs paused parent, cross-conversation, client ids accepted / refused at the first differing index / shorter than the parent, text–ids disagreement, ids without a parent, context-window refusal, invalid ids, empty ids, provenance never over-claims |
| `tests/integration/test_token_continuation.py` | 22 | the same through the API: exact ids on the wire, plan says `reused`, tail-only pricing, `tokens` block in the runtime document, inexact text run, boundary text, truncated parent, unrelated parent refused, divergent sequence refused, matching and extending client ids, intermediate-Reality branch, ancestry independent of text, no parent → 422, unknown parent → 404, stale length, tokenizer mismatch with both fingerprints, provenance surviving a reload, pre-1.2 document reading as `recorded: false` |
| `tests/real/test_token_continuation.py` | 13 | real GPT-2 on CPU: exact continuation reuses 25/25; token-identical to a clean recomputation; the lossy round trip costs the cache and the id path does not; unchanged ids; five boundary cases; context-window refusal; restored checkpoint; an older-Reality branch that borrows no sibling tokens; a continuation after a guardrail stop |
| `tests/browser/test_ui_browser.py` | +3 | a continuation posts `continue_from_parent` + `parent_reality_id` + the typed tail and no accumulated prefix; the panel reports `exact ids` and `parent_history+appended_text`; a root run is labelled `re-tokenised from text` |

Totals at this commit: **CPU 360 · real 69 · browser 33**, `tsc --noEmit` clean, production and
single-file builds verified. Determinism: every real test uses `temperature: 0.0`, a fixed
prompt, a fixed guardrail threshold and a fixed `max_new_tokens`; no seed is varied.

### Failures recorded rather than worked around

* `verify_reuse` originally decoded ids back to *text* before re-running, which on a lossy parent
  verified a different sequence. It now replays the recorded **ids** and costs one generation.
* The real suite failed with `plan reuse` vs actual `recomputed` on the truncated-parent case
  because `FakeCache.truncate()` did not accept the new `token_ids=` keyword; the engine swallows
  crop failures by dropping the handle, so the only clue was a `cache.handle_dropped` event. Fixed
  in `adapters/fakemodel.py` for parity with the HF adapter.
* Browser tests initially skipped *silently* ("Target page, context or browser has been closed")
  because chromium had been installed without `playwright install-deps`.

---

## 9. Performance (§9), separated from correctness

Correctness is §5/§8 and does not depend on any number below. This section answers only "what did
the change cost or save", and the deterministic quantity — positions — is reported next to the
noisy one.

Artifact: `experiments/results/phase120_token_continuation/measurements.json`
(script: `experiments/phase120_token_continuation.py --repeat 5`). Real GPT-2, CPU, float32,
single process, library default threads. Parent: `The ocean city and the bells`, guardrail 0.4,
24 tokens, `stop_reason: guardrail`, 25 ids cached. Tail: ` of the harbour rang`.

### 9.1 The documented case (lossy round trip)

| | chars re-tokenised | `encode` calls | positions reused | positions recomputed | CPU wall-clock (median of 5) | cache mode |
|---|---|---|---|---|---|---|
| accumulated text (pre-1.2) | 107 | 1 | 0 | 28 | 0.575 s (0.48–0.58) | `recomputed` |
| parent ids + tail (1.2) | 20 | 1 | 25 | 4 | 0.517 s (0.44–0.53) | `reused` |

Prefill in isolation (one generated token, so generation does not dominate): **0.246 s** for the
28-position rebuild vs **0.186 s** for the 4-position append — a 61 ms median difference for 24
positions of prefill.

### 9.2 What this does and does not show

* Tokenisation work avoided: the prefix is not re-encoded (`107 → 20` characters here). The
  saved tokenizer time is ~0.1 ms — real, and negligible. **The saving was never in tokenisation.**
* Prefill positions avoided: 25 deterministic. That is the honest quantity; wall-clock follows
  from it on a given machine.
* At this size the wall-clock difference is ~10% and the ranges are close to overlapping, because
  generating 8 tokens dominates. It is reported as measured, not extrapolated.
* A sweep at three parent sizes (26 / 74 / 187 cached tokens) shows **no difference at all**,
  because at those sizes the accumulated text happens to round-trip exactly and *both* paths
  reuse the whole cache. That is the correct reading of the pre-1.2 behaviour: the text path was
  not a general tax, it was a **hazard that fired on particular boundaries**. The id path buys
  the guarantee, not throughput. Claiming a speed-up would be unsupported by this data.
* Checkpoint overhead: 1 850 508 bytes, write ≈ 3.5 ms (inside a 1.33 s run — noise-level),
  restore read + compatibility verify ≈ 6.3 ms, continuation after restore ≈ 0.557 s and
  `cache_mode: reused`.
* §10's requirement that real tests show token-identical results is met independently of timing:
  `verify_reuse` ran 5/5 `verified: true`, `recorded_tokens == clean_tokens` in every run.

### 9.3 A measurement bug, recorded

The first version of the harness timed two requests as `~0.0003 s` "prefill" — 500× too fast. They
were **rejections**: the requests used a different `conversation_id` from the parent's, so the
compiler declined them (`conversation_changed`) and nothing ran. A rejected request has no cost.
The harness now asserts `state ∈ {completed, paused}` and the expected cache mode before recording
any number, and raises instead of measuring. This is the same class of error as inferring reuse
from a plan, and it is why the script does not trust a returned timing.

---

## 10. Before / after, in the product's own words

Continuing the guardrail-stopped GPT-2 run above (`The ocean city and the bells`), typed tail
` of the harbour rang`:

**Before (pre-1.2 client, same weights):** the notice area reads
`RECOMPUTE FROM 0 · 28 TOK` … `diverged · 0 reusable · 28 to rebuild · resume 0 · PLANNED`, and the
inspector adds *Rebuilt from the start: this change affects text you already had.* The client's
reconstructed text had lost a token against the cache, so the cache was discarded — even though
nothing the user typed had touched the earlier text.

**After:** `REUSE FROM 25 · 4 TOK` … `extension · 25 reusable · 4 to rebuild · resume 25 ·
PLANNED`, observed `REUSED FROM 25`, and the inspector's *Token sequence* block reads
`exact ids` / `parent_history+appended_text` / `from r_…: the parent's stored sequence: 25 tokens` /
`appended 4 tok` / `prompt 29 tok` / tokenizer fingerprint / sequence digest. Pressing *verify
against clean recompute* prints `MATCHES CLEAN RECOMPUTE`, and the recorded ids are identical to
the clean run's.

A **root** run shows the third state honestly: `re-tokenised from text`, with the sentence about
the round trip — because that run really did re-tokenise, and it is the one case where nothing
better is available.

---

## 11. Remaining limitations

1. **A prefix-divergent request still rebuilds from 0.** §5 forbids optimising it without
   proving the boundary and the resulting cache state, so it is priced and shown as `diverged`.
   The safe crop that exists is not taken.
2. **A client-supplied id sequence is validated but not owned.** It must extend the parent
   exactly; a client that sends a *complete* sequence for a new conversation is accepted as
   `request_ids` and cannot be checked against a stored Reality, because none exists yet. The
   shipped UI never sends ids.
3. **The stub adapter publishes `context_window: None`**, so the context-length refusal can only
   be exercised on the real adapter (it is: GPT-2's 1024). Structural Qwen2 contract tests run on a
   tiny randomly-initialised config — they check the contract, not a downloaded model. Qwen2.5-0.5B
   weights remain unavailable locally (documented OOM in
   `experiments/results/phase100_qwen_load/ATTEMPT.md`); nothing was retried, and no structural
   result is presented as real-weight evidence.
4. **`exact: true` means "the ids are stored ids", not "the ids are the ideal tokenisation".** A
   parent produced by the text path carries ids that are exact for *its* run, and a continuation
   from it is exact relative to that run. The chain is exact; the first link may be a tokenised
   string.
5. **Verification costs one extra generation** and stays user-initiated (Phase 1.1 §3).
6. **No performance claim beyond this page.** Single machine, single process, 25–187 token
   sequences.
7. **Cross-checkpoint continuation of a Reality whose checkpoint expired** is refused as
   `checkpoint_missing`/`checkpoint_expired` and falls back to a text-path recompute of the stored
   ids — correct, and priced as a rebuild.

---

## 12. Reproduction

```bash
cd /home/user/noema

# CPU suites (no weights needed)
python3 -m pytest tests -q --ignore=tests/real --ignore=tests/browser      # 360 passed
python3 -m pytest tests/browser -q                                        # 33 passed
                                                       # needs: pip install playwright &&
                                                       #        python3 -m playwright install chromium &&
                                                       #        python3 -m playwright install-deps chromium

# real GPT-2 on CPU, from the local cache only (no download)
python3 -m pytest tests/real/test_token_continuation.py -q                # 13 passed
python3 -m pytest tests/real -q                                           # 69 passed

# the §9 measurements
python3 experiments/phase120_token_continuation.py --repeat 5

# the §2 divergence by hand
python3 - <<'PY'
from adapters.hf_hooks import HFHooksAdapter
a = HFHooksAdapter(model_id="gpt2").load()
p = a.encode("The ocean city and the bells")
print(len(a.encode("The ocean city and the bells of the city are the same.\n\n"
                   "The city is a city of people.\n\n")))   # 24 ids
PY

# frontend
cd web && npx tsc --noEmit && npm run build:single
```

Everything above was run at `451eccb` (report commit adds only `docs/` and `experiments/`).
