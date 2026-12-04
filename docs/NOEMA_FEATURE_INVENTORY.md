# NOEMA Feature Inventory

**As of:** 2026-11-18 (Phase 1.6.1 sweep applied) · branch `phase-0.85-real-model` · commit `e0c15b9` + sweep
**Basis:** the code and a running instance, not prior reports. State vocabulary:

| State | Meaning |
|---|---|
| **WORKING** | exercised today, behaves as documented |
| **WORKING (stub only)** | works on the deterministic stub; the real-model path is unexecuted here |
| **PARTIAL** | exists but a documented condition, gap or defect limits it |
| **HEADLESS** | implemented in the backend, no user surface |
| **MISSING** | required by the product's own documents, not present |
| **ABSENT BY DESIGN** | deliberately not built; recorded so it is not mistaken for a gap |

---

## 1. Core generation loop

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| Start a Reality from a prompt | WORKING (stub only) | live `POST /api/branch`; browser test `test_generate_renders_a_reality` | Real-model path needs weights/`torch` |
| Price before execute (dry-run + echoed digest) | WORKING | `409 PLAN_CHANGED` path; UI always prices first | — |
| Compiler disclosure sentences | WORKING | notice strip renders `disclosures[]` verbatim | — |
| Refusal instead of an output | WORKING | 422 `CAPABILITY_UNSUPPORTED` rendered with the compiler's own sentence; browser test proves no phantom node | — |
| Continue a conversation on the exact stored token ids | WORKING | live: `reuse`, resume 27/45, `token_provenance.source = parent_history+appended_text` | Fork-from-old-session blocked (see 3) |
| Cache reuse — exact repeat | WORKING | integration + live | — |
| Cache reuse — append (extension) | WORKING | live + `I-7` | — |
| Cache reuse — truncation/crop | WORKING | guardrail crop path + `cache.cropped` events | — |
| Cache reuse — divergent prefix | **MISSING** | `accepts_prefix_on_config_change=False` in both adapters | Any change rebuilds from token 0 |
| Durable checkpoint write + restore across process restart | WORKING | live: `restored_from_checkpoint:true`, `restore_source:durable_store` | — |
| Reuse verification (`verify-reuse`) | PARTIAL | endpoint works; stub returns `verified:false` with a caveat; GPT-2 assertions exist but cannot run | Exactness unproven on this host |
| Repetition guardrail with cache crop | WORKING | trips on the stub; crops cache; labelled "repetition only" | Not a quality check (says so) |
| Streaming of generated tokens | **MISSING** | no SSE/WS/StreamingResponse anywhere in the repo | — |
| Cancel / stop a generation | **MISSING** | no route, no client path | `busy` only disables input |
| Retry a failed generation | **MISSING** | not in UI, not in API | — |

## 2. Inference-time control

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| Intervention spec (versioned, hashed, closed kind enum) | WORKING | `core/schema/intervention.py`, 96 % cov | — |
| Capability gate: unsupported interventions refused, never inert | WORKING | compiler rejects; UI built from `/api/capabilities` | — |
| `activation_steer` (residual add, layer/stream/positions/schedule) | WORKING (stub only) | stub applies α·direction; HF hooks implement pre/post/attn | — |
| `activation_ablate` | WORKING (stub only) | stub supports the kind | HF binding unexercised here |
| `logit_bias` | WORKING (stub only) | stub implements | — |
| `attention_score_bias` | PARTIAL | post-softmax constant added then renormalised; adapter publishes "unavailable" where it cannot deliver | Correctly labelled as *not* pre-softmax |
| `feature_steer` | ABSENT BY DESIGN | registered in the enum as not implemented (R9) | — |
| Prompt-level steering (rewrite / system prompt / few-shot) | **MISSING** | `Kind.PROMPT` exists and is rejected by the adapter | No prompt-editing surface at all |
| Steering *direction library* (named, validated directions) | **MISSING** | `vector_ref` resolved as a hash-derived random unit vector | α changes output but has no semantics |
| Mid-generation control adjustment | **MISSING** | requires streaming | — |
| Multiple concurrent interventions / composition | PARTIAL | spec supports a tuple; UI emits exactly one; schedule segments exist | Composition untested through the UI |
| Visible encoding of steering strength in the graph | PARTIAL | node radius from `|α|/8` clamp; default α 0.6 → weight 0.075 (near-invisible) | — |

## 3. Branching and conversation

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| Fork from a Reality (new prompt, shared prefix) | WORKING (stub only) | `test_a_fork_works_after_a_reload`; `/api/branch` with `continue_from_parent` | Phase 1.6.1 removed the browser-side prompt reconstruction: the server resolves the parent's stored ids, so the fork is exact rather than re-tokenised |
| Fork from a Reality created in a previous session | WORKING (stub only) | same test — click after `page.reload()` | No client-held provenance is needed any more (F4 closed by deletion, not by persisting prompt text) |
| Continuation recorded as a continuation | WORKING | `test_a_continuation_is_recorded_as_a_continuation` (api + browser) | The client sent `relation: "fork"` for every branch until Phase 1.6.1 |
| Siblings list (real only, never invented) | WORKING | `/siblings` + Explore pane | — |
| Fan-out (N alternatives from one parent) | **MISSING** | `fanout` exists in the relation enum; no generation path | Roadmap item |
| Combine configurations | ABSENT BY DESIGN | deferred by the product documents | — |
| Conversation list / switch / resume | **MISSING** | `new conversation` discards the old id; no list | Work is unreachable after switching |
| Rename / delete a conversation | **MISSING** | no endpoint | — |
| Session survives a page reload | WORKING | `conversationId`, `selectedId`, style, config survive; nothing else needs to | The transient `prompts` map was deleted in Phase 1.6.1 because no path depends on it |
| Session survives a host reboot | **MISSING** by default | default store `/tmp/noema-store` | Configurable via `NOEMA_STORE_DIR` |

## 4. Graph

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| Six layouts (Organic, Orbital, Topographical, Constellation, Architectural, Fluid) | WORKING | all six rendered 6 nodes with 0 off-canvas today | — |
| Same data in every layout | WORKING | identical node set/edges/labels measured per style | — |
| Deterministic layout (no shuffling) | WORKING | FNV hash jitter; no `Math.random` | — |
| Depth is real, not decorative | WORKING | per-style maths documented and read | — |
| Zoom / pan / fit / centre | WORKING | wheel, buttons, keys; clamped 0.4–3.2 | Zoom is origin-relative, not cursor-relative |
| Keyboard traversal + focus rings | WORKING | browser tests | Digits 1–4 inert in Graph mode (F12) |
| Ancestry/path highlighting, selection dimming | WORKING | ancestry set + warm edges + plate | — |
| Empty state | WORKING | explicit text, no decorative graph | — |
| Large-graph performance | UNKNOWN | no graph large enough was ever measured; `orderedIds` is O(n²) | Needs a 500-node measurement |
| Label collision avoidance | **MISSING** | two Orbital captions collided with 6 nodes | — |
| Search / filter / collapse / minimap | **MISSING** | — | — |
| Export graph (SVG/PNG) | **MISSING** | — | — |

## 5. Inspection and provenance

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| Reality document view (identity, model, config, masks, execution, provenance) | WORKING | Inspector, all nine sections | — |
| "not provided" ≠ empty | WORKING | three-state `Field` | — |
| Runtime transparency (planned vs actual, agreement, events, sources) | WORKING | live document; 18 integration tests | Best-in-class surface |
| Exact-token provenance block | WORKING | `EXACT IDS` + from/appended/prompt/sequence | — |
| Verification block (only after a verification ran) | WORKING | browser test asserts nothing is claimed before | — |
| Compare two Realities | PARTIAL | structural diff only; **no generated text** | F7 |
| Replayability claim | PARTIAL | computed, never stored; note text wrong for non-`completed` greedy runs | F10 |
| Export provenance (JSON) | **MISSING** | the document is fetchable but there is no UI affordance | — |

## 6. Decision intelligence

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| Ruleset v3 classification | WORKING (measured, `[prior]`) | 0.8256 / 0.8253 on the frozen independent split; manifest verified today | Not re-measured this phase |
| Ruleset v2 frozen comparator | WORKING (measured) | 0.7209 / 0.7365 | — |
| Ruleset v1 | WORKING, kept runnable | `--provider deterministic_v1` | 65 % cov |
| Policy, records, normaliser, taxonomy | WORKING | 87–97 % cov | — |
| LAYA HTTP adapter | HEADLESS, never executed | pinned, audited, no checkpoint loaded | No number exists |
| Shadow mode | HEADLESS | `NOEMA_DECISION_MODE=shadow` | — |
| Suggestion / automatic routing | ABSENT BY DESIGN | off; no call site | — |
| Any UI consumer of the decision subsystem | **MISSING** | `grep decision web/src` → comments only | — |

## 7. Platform, ops and quality

| Feature | State | Evidence | Notes / gaps |
|---|---|---|---|
| FastAPI service, 14 routes | WORKING | live | No auth, CORS `*` |
| Static server with allow-list + `/api` proxy + 503 build hint | WORKING | browser suite | Development-grade |
| SQLite index + JSON documents + append-only events | WORKING | live store inspection | No schema migration story |
| Capability discovery driving the UI | WORKING | `test_controls_are_built_from_capabilities_only` | — |
| Design tokens shared with a Python source of truth | WORKING | `design_tokens.py` ↔ `tokens.css`, checked by script | — |
| Accessibility: contrast, targets, focus, tablist, keyboard | WORKING | 6 dedicated browser tests, all pass | — |
| TypeScript strict typecheck | WORKING | `tsc --noEmit` exit 0 | — |
| Production single-file build | WORKING | 232.99 kB / 72.22 kB gzip | — |
| Python lint clean | WORKING | ruff 0.17.6: **0** findings in shipped code + tests; 147 pinned in `experiments/` | Enforced by CI job F + `tools/quality_baseline.py` |
| Python strict typing clean | PARTIAL | mypy 2.4.1: **42** errors in 7 files, pinned, none silenced | Enforced (no-growth) by CI job G |
| CI (tests, types, build, coverage) | WORKING | `.github/workflows/ci.yml`, 8 jobs A–H; `tools/ci_local.sh` reproduces them locally | Enforced on PRs and pushes to `master`; branch protection not yet active |
| Coverage floor | WORKING | 91.3 % executed / 78.8 % total; `adapters/hf_hooks.py` named as environment-blocked | Enforced by CI job H (`tools/coverage_floor.py`) |
| Container / packaging | **MISSING** | no Dockerfile, no wheel, no entry point | Roadmap item |
| Multi-user / auth / tenancy | ABSENT BY DESIGN (scope) | single-user local tool | Would be required before any deployment |
| Real-model execution | **MISSING on this host** | `tests/real` cannot collect; `hf_hooks.py` 0 % cov | The product's central claim |

---

## Summary counts

| State | Count |
|---|---|
| WORKING (incl. stub-only) | 46 |
| PARTIAL | 12 |
| HEADLESS | 2 |
| **MISSING** | **19** |
| ABSENT BY DESIGN | 4 |

*(Phase 1.6.2 moved lint and CI from MISSING to WORKING, added a coverage floor, and moved strict
typing from MISSING to PARTIAL — 42 pinned errors remain, so it is not WORKING and calling it so
would be the exact kind of claim this phase exists to prevent.)*

The missing list is dominated by *product loop* features — streaming, cancel, retry,
conversation management, fan-out, search, export, a steering direction with meaning, and the
real-model execution itself — rather than by infrastructure. That is the correct shape for a
project at this stage: the foundation is over-built relative to the loop it supports.
