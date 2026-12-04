# NOEMA — Phase 1.0: Runtime Integrity and Checkpoint Architecture

**Status: complete.** Six commits on `phase-0.85-real-model`, no GPU, no cloud, no paid
compute, no weight downloads. All work executed on the 2 vCPU / 1982 MB CPU host against
locally cached GPT-2.

Everything below is read from artefacts in `experiments/results/`, not from memory of what
the code was supposed to do. Where a claim could not be established on this hardware, it says
so in the same sentence.

---

## 1. Commits

| commit | what it establishes |
|---|---|
| `a70dfe2` | **P1** — durable checkpoint integration: the engine writes, verifies and restores checkpoints |
| `5fd2358` | **P2** — coverage-aware compiler: cache coverage moves into planning inputs and the plan is priced in positions |
| `137b782` | **P3** — the full checkpoint lifecycle across an engine restart, on real weights |
| `8c857d4` | **P4** — second-architecture contract, and the two defects it found |
| `59d8b8f` | **P5** — controlled intervention evaluation across prompts, seeds and repeats |
| `796b12b` | fix — an extension is a continuation, not a dirty position |
| `e904e33` | **P6** — reproducible experiment runner, and a tool that proves reproduction |

`796b12b` sits inside P6's work because that is where the defect surfaced: the new coverage
stage executed each cache relation on the real model and found the compiler charging a full
rebuild for the commonest action in the product.

---

## 2. Test results

| suite | result |
|---|---|
| CPU backend (`tests/`, excluding browser and real) | **293 passed** (21.95 s) |
| Real-model (`tests/real`, GPT-2 on CPU) | **48 passed** (106.9 s) |
| Architecture contract (`tests/architecture`, GPT-2 + Qwen2) | **22 passed** (6.9 s) |
| Browser (`tests/browser`, Playwright) | **24 passed** (58.2 s) |
| TypeScript (`tsc --noEmit`) | clean |
| Production build (`npm run build`) | 47 modules, 215.66 kB JS / 29.25 kB CSS |
| Single-file bundle (`npm run build:single`) | 215.69 kB JS / 29.25 kB CSS |

Start of phase: 263 CPU, 24 browser, no architecture suite, no real checkpoint lifecycle.

---

## 3. What was actually demonstrated

### 3.1 Durable checkpoints (`experiments/results/phase100_gpt2_*/E_checkpoints.json`)

Real GPT-2, one engine object writes, a **different** engine object reads, over the same
directory:

```
checkpoint        ckpt_5769ec90d26900476fc0079e
kind              kv_cache
token_position    11
size_bytes        818316
kv_shape          12 layers / 12 heads / 64 head_dim / float32 / seq 11
config fingerprint matches     true
context digest over prompt+generated   true
```

Restart (`cache_handle_survives_roundtrip: false` — the live object is deliberately not
serialised):

```
restore event     cache.restored {kind: kv_cache, source: durable_store}
cache_mode        reused
plan              relation=prefix  reusable=5  tokens_to_rebuild=0  crop_from_token=11
tokens match clean recompute      true
fingerprint matches clean         true
ancestry correct                  true
```

Refusals, each typed rather than silent:

| case | result |
|---|---|
| restore a `metadata_only` checkpoint | `CapabilityUnsupported: a metadata_only checkpoint carries no cache bytes to restore` |
| restore a truncated payload | `NoemaError: kv payload is unreadable: … failed finding central directory` |
| restore at the wrong position | `NoemaError: checkpoint covers 11 positions, expected 16` |

**Honest scope.** `kv_cache` is the only kind whose restore and continuation are
demonstrated. `metadata_only` is a valid record that carries no cache bytes, and restoring it
is refused by name. `hidden` round-trips as a serialised hidden-state tensor (281 bytes) but
its restore *is not* demonstrated as a resumable cache, and nothing in this phase claims it
is.

### 3.2 Coverage pricing (`G_coverage.json`)

Every cache relation the compiler can name, executed on real weights:

| case | plan kind | relation | reused | rebuilt | resume at | output equals clean recompute |
|---|---|---|---|---|---|---|
| identical context | reuse | prefix | 5 | 0 | 5 | **yes** |
| extension (`…and then`) | reuse | extension | 13 | 2 | 13 | **yes** |
| truncation (strict prefix) | reuse | prefix | 4 | 0 | 4 | **yes** |
| extension that re-tokenises | recompute | diverged | 0 | 6 | 0 | **yes** |
| unrelated context | reject | incompatible | 0 | 0 | — | n/a (nothing generated) |
| no parent | recompute | none | 0 | 1 | 0 | **yes** |

`all_plans_match_runtime: true` — the plan and the engine's own cache events agree in every
case. `reuse_is_exact: true` — a reused prefix produces token-for-token what a run that never
touched a cache produces. That last column is the point: fluent output from a cache restored
to the wrong position would look fine and be wrong.

The `diverged` row is a real behaviour, not a bug: appending a word can change how the last
token merges, so the new prompt is not a token-level prefix of the cache. The check is on ids,
because ids are the only thing a cache can be keyed by.

### 3.3 Second architecture (`H_second_architecture.json`)

**The trained Qwen2.5-0.5B-Instruct checkpoint cannot run on this host.** 943 MB of weights
against ~1 GB usable RAM; float32 and bfloat16 were both OOM-killed during weight loading,
three attempts total, recorded once in `experiments/results/phase100_qwen_load/ATTEMPT.md`
and not retried. Per the compute policy, no download and no paid instance was attempted.

What was done instead: `Qwen2ForCausalLM` built in process with a small config (2 layers,
hidden 64, 4 attention heads, **2 KV heads** so grouped-query attention is genuinely
exercised) and random weights, sharing the locally cached GPT-2 tokenizer so tokenisation is
real. Eleven structural checks, all passing:

```
blocks match config            true      resid_pre width = hidden      true
attention module found         true      resid_pre rank               3 (batch, seq, hidden)
kv_heads reported (2, < 4)     true      kv_shape reports GQA          true
positional encoding reported   Qwen2RotaryEmbedding
kv checkpoint round-trip exact true      kv bytes = layers*2*2*16*seq*4  true
over-wide direction refused    "vector has 65 dims, model has 64"
```

This validates **structure** — hook locations, stream naming, tensor shapes, GQA, width
refusal, checkpoint geometry — and says nothing about behaviour on trained weights. Random
weights produce meaningless text, no output is interpreted, and the artefact is labelled
`evidence_class: structural`.

### 3.4 Controlled intervention evaluation (`phase100_interventions_*/`)

432 runs on real GPT-2: 6 prompts × 6 alphas × 2 temperatures × 2 seeds × 2 repeats, with a
baseline per prompt measured in the same process.

| alpha | changed vs baseline | prefix kept | distinct ratio | repeat ratio |
|---|---|---|---|---|
| +0.5 | 2/36 (6%) | 0.982 | 0.768 | 0.486 |
| +2.0 | 6/36 (17%) | 0.903 | 0.768 | 0.472 |
| +8.0 | 24/36 (67%) | 0.625 | 0.810 | 0.472 |
| +32.0 | 32/36 (89%) | 0.343 | 0.802 | 0.492 |
| +64.0 | 32/36 (89%) | 0.282 | 0.708 | 0.571 |
| −64.0 | 32/36 (89%) | 0.269 | 0.686 | 0.634 |

A monotone dose-response, which is what makes the ladder evidence rather than anecdote.
Reproducibility is exact: 36/36 greedy conditions and 72/72 sampled conditions reproduce
across repeats; at both boundaries the same seed reproduces and different seeds still differ.

Degradation is visible in the text, which is why the report renders it:

```
`The capital of France is`
  baseline   the capital of the French Republic, and the capital of the
  alpha +0.5 the capital of the French Republic, and the capital of the
  alpha +8.0 the capital of the French Republic. The French Republic is the
  alpha +64  the capital of France, the capital of France
```

**The direction is a placeholder.** `vec:phase092:placeholder` is derived deterministically
from a string, not fitted. So the table describes *how* output changes, never what it means,
and no quality claim anywhere in this phase rests on it. Every metric is named a proxy with a
stated limitation.

Guardrail, measured rather than assumed: it trips at every threshold tested, including the
permissive 0.40, because at 12 tokens "the capital of" twice is a ratio of 0.5. What moves
with the threshold is *when* it fires (12 vs 9 vs 8 tokens returned). An intervention never
suppresses it.

### 3.5 Reproduction

`experiments/check_reproducibility.py` separates volatile leaves (durations, memory,
generated ids, and the git head, which describes *which code* ran) from substantive ones, and
exits non-zero on any substantive difference.

```
phase100 experiment:  1 identical, 8 volatile-only, 0 substantive  -> REPRODUCIBLE
interventions:        1 volatile-only, 0 substantive              -> REPRODUCIBLE
```

The intervention comparison is across commits `84faf35` and `02015ff`, so it also shows the
compiler fix did not disturb intervention behaviour. `size_bytes` is deliberately treated as
substantive: a serialised cache's size is a function of geometry and must reproduce exactly.

---

## 4. Defects found and fixed

Nine in this phase; the full entries are D-24 to D-32 in `IMPLEMENTATION_LOG.md`.

1. **An extension was priced as a full rebuild from zero** (`796b12b`). Extending a 13-token
   cache by three tokens planned as `recompute`, reuse 0, rebuild 15. The commonest action in
   the product paid for the whole conversation again.
2. **The capability probe and the hook installer used different submodule-name lists**
   (`8c857d4`). `attn_out` was advertised as unsupported on Qwen2 because the probe looked
   only for `attn`.
3. **A wrong-width steering vector was accepted when it did not intersect the pass**
   (`8c857d4`).
4. **`output_attentions=True` returns an empty tuple** on both architectures with
   transformers 5.23 — `attn_scores` interventions must be rejected, not silently inert.
5. **My Qwen lifecycle test compared continuations from different positions** — a test bug
   that looked like an adapter bug, and the tell was that only one architecture failed.
6. **Two Phase-0.9.2 statements became false** and stage E was rewritten rather than
   annotated: "kv_cache is refused", "checkpoint_id stays null".
7. **The guardrail trips at its permissive setting for short outputs** — my hypothesis about
   it was wrong, so the experiment now measures *when* it fires.
8. **A determinism summary grouped different prompts together** and reported "not
   deterministic" for a runtime that reproduces 36/36.
9. **I mis-read a hook output** by indexing `out[0]` on a 3-D tensor and concluded Qwen2 had
   lost its batch dimension. It had not; `_as_tensor` already handled both shapes.

Four of the nine are defects in my own tests or summaries rather than in the product. They
are recorded because a test that measures the wrong thing is as misleading as broken code.

---

## 5. Remaining limitations

Stated plainly, so none of it is discovered later as a surprise.

1. **`hidden` checkpoints are not demonstrated as resumable.** They serialise and
   deserialise, and restore is not claimed. If it cannot be made correct, it stays a record
   rather than a cache.
2. **Only GPT-2 has behavioural evidence.** The second architecture is structural only,
   because the trained Qwen2 checkpoint does not fit in this host's memory. Every
   architecture-specific claim about Qwen2 is about wiring, not behaviour.
3. **The UI does not surface coverage.** `PlanCoverage` and `analysis_from_token` travel on
   the API and are not rendered in `Shell.tsx`. The numbers are truthful; they are just not
   displayed. No visual-identity change was made, per the standing constraint.
4. **Quality is not measured anywhere.** The intervention metrics are mechanical proxies. No
   claim in this phase says any output is better, and the placeholder direction means none
   could.
5. **Single-token-at-a-time decode, batch size 1.** Contract B has not been re-verified under
   batching, and no throughput claim is made.
6. **One dtype, one device.** float32 on CPU. No fp16/bfloat16 correctness evidence.
7. **The guardrail threshold is effectively strict at 15 tokens.** Recorded, not tuned; a
   product decision, not a correctness one.

---

## 6. Reproduction commands

```bash
# backend, real model, architecture, browser
python3 -m pytest tests/ --ignore=tests/browser --ignore=tests/real   # 293
python3 -m pytest tests/real                                          # 48
python3 -m pytest tests/architecture                                  # 22
NOEMA_STORE_DIR=/tmp/nb-store-6 python3 -m pytest tests/browser        # 24

# the experiment (writes experiments/results/phase100_gpt2_<stamp>/)
python3 -m experiments.run_phase100 --model gpt2

# the intervention evaluation
python3 -m experiments.phase100_interventions --model gpt2

# prove any two runs agree
python3 -m experiments.check_reproducibility <dir_a> <dir_b>

# frontend
cd web && npx tsc --noEmit && npm run build && npm run build:single
```

Model weights come from the local Hugging Face cache with `local_files_only=True`. No
download path is reachable from any experiment, and none was attempted.

---

## 7. Artefacts

| path | contents |
|---|---|
| `experiments/results/phase100_gpt2_20261121T113126Z/` | full 8-stage run: manifest, A–H JSON, README, reproducibility report |
| `experiments/results/phase100_interventions_20261120T213638Z/` | 432-run intervention study, JSON + markdown report |
| `experiments/results/phase100_qwen_load/ATTEMPT.md` | why the Qwen checkpoint cannot run here, and what was done instead |
| `experiments/run_phase100.py` | the runner; each stage names the claim it is evidence for |
| `experiments/phase092_stages.py` | stages A–H, including the rewritten stage E and new G/H |
| `experiments/phase100_interventions.py` | the intervention harness |
| `experiments/check_reproducibility.py` | volatile-vs-substantive comparison, exits non-zero on disagreement |
| `IMPLEMENTATION_LOG.md` §3b | D-24 to D-32 |
| `tests/real/test_engine_checkpoint_lifecycle.py` | 7 lifecycle tests |
| `tests/architecture/test_second_architecture.py` | 22 contract tests over two architectures |
| `tests/integration/test_coverage_consistency.py` | plan↔engine consistency |

Phase 0.9.2 evidence (`experiments/results/phase092_gpt2_20261119T175512Z/`) is untouched.
