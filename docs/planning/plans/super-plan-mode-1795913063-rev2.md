# NOEMA Phase 1.12 — Session, Conversation and Persistence

## Revised Implementation Plan (v2)

> **THIS DOCUMENT IS A REVISED IMPLEMENTATION PLAN. IT HAS NOT BEEN VALIDATED AGAINST THE LIVE
> REPOSITORY OR IMPLEMENTED. OPENCODE MUST FIRST PERFORM REPOSITORY INVESTIGATION AND REPORT ANY
> CONFLICTS BEFORE IMPLEMENTATION APPROVAL.**

---

## 1. Document metadata and revision history

| Field | Value |
|---|---|
| **Document** | NOEMA Phase 1.12 — Session, conversation and persistence — revised implementation plan |
| **Version** | **v2** (supersedes v1, `docs/planning/plans/super-plan-mode-1795913063.md`) |
| **Phase** | 1.12 — roadmap phase, unrenumbered |
| **Status** | **PLANNING ONLY. NOT IMPLEMENTED. NOT APPROVED.** |
| **Prepared for** | OpenCode, running locally, as the executing agent after explicit user approval |
| **Executing agent must apply** | `docs/engineering/NOEMA_PLANNING_RULES.md` (repository-first, roadmap preservation, the 17 invariants, approval boundaries, twelve-section standard, planning ≠ implementation) |
| **Independence** | Phase 1.12 does not depend on Phase 1.7. Host qualification, GPT-2 weights, PyTorch, CUDA and real-model inference remain separate, blocked workstreams (§4.2, §22) |

### 1.1 Provenance of the facts in this document — read this first

Every non-obvious statement carries one of four labels. They are not decoration; they are the
document's honesty contract.

| Label | Meaning | What you may assume |
|---|---|---|
| **`[A]`** | **Established** — an architectural fact stated in the v1 plan, or a fact of the NOEMA product brief in this task. | Treat as given for planning. Still confirm at implementation time if it is cheap to do so. |
| **`[A-repo]`** | **Established with a citation** — verified during the review that produced v2, by reading a read-only checkout of NOEMA at commit **`401501c`**, and cited as `file:line`. | Treat as strong evidence **for that commit**. It is not evidence about your working tree if it has moved on. OpenCode must re-verify each one with the given `grep`/`sed` and report any divergence. |
| **`[R]`** | **Recommendation** — a design decision proposed by this review. It is *not* a fact about the repository. | OpenCode must validate it against the code before implementing, per §6. |
| **`[C]`** | **Investigation required** — cannot be answered without reading the live repository. | Listed with the question, the reason it matters, the evidence to inspect, and the decision that depends on it. Never assume an answer. |

**A note on `[A-repo]`, stated plainly.** The task framing assumes the reviewer has no repository
access. For this session that assumption is false: a read-only checkout of NOEMA at `401501c` is
present in the reviewing environment, and it was read during this review. Rather than discard real
evidence and write a vaguer plan, every fact obtained that way is labelled `[A-repo]`, cited to
`file:line`, and pinned to that commit. **Nothing about the user's Windows machine, the user's
working tree, any runtime behaviour, or any test result is claimed.** No test was executed for this
revision. No code was written or changed.

### 1.2 Revision history

| Version | Date | Change |
|---|---|---|
| v1 | session 1795913063 | First plan: 11 tasks T1–T11, conversation aggregation, metadata table, derived titles, five routes, panel, deep link, retry/verify actions, store relocation, migration "copy if empty". |
| **v2** | this revision | **Retry re-architected** (§9): v1's browser-supplied prompt is unsafe; retry now runs off a durable server-owned *attempt record*, with idempotency, identity validation and an explicit "cannot retry safely" path. **Verify re-scoped** (§10) after reading the endpoint: it is a cache-free *recomputation*, not a provenance check; it refuses unless `cache_mode == reused`; it costs a generation; its comparison replica is not persisted; and after a restart it silently loses the intervention specs. **Migration redesigned** (§11): whole-store snapshot with the SQLite backup API, staging + atomic promotion, lock file, integrity gate, 12-state machine, 20-case matrix — v1's "copy the directory if the destination is empty" was unsafe under WAL, live writers and interruption. **Factory** (§12) no longer prescribes a command; it requires an entry-point inventory. **Storage** fails closed instead of falling back. **Data model, API contracts, UX, navigation precedence, invariant matrix, test tiers, Windows matrix, risk register, acceptance evidence and the completion-report format** are all specified to implementation granularity. |

### 1.3 What did not change

The scope of Phase 1.12 (session, conversation, persistence), its 11 task IDs, the five final
decisions D-1…D-5, the prohibition list of §4.3, and every protected invariant. **No original task
was removed.** T6 and T9 were each split into lettered subtasks, and each subtask names the v1 task
it came from (§18).

---

## 2. Executive summary

NOEMA's persistence is mechanically sound and product-incomplete. Records are durable and immutable;
⚠️ **but a store cannot be enumerated, the only pointer to a conversation is `sessionStorage`, the
default store lives in `/tmp`, and a failed run offers a sentence instead of an action.**

Phase 1.12 turns verified persistence into a usable one, without touching generation:

* enumerate conversations from the existing SQLite index (read-only);
* titles derived server-side from the recorded prompt **token ids** — never from browser text;
* one new *mutable* table for conversation metadata (title, hidden) — Reality records stay immutable;
* a store location that survives a reboot, with a **fail-closed** migration from the legacy `/tmp`
  store that never modifies the source and never overwrites a destination;
* an application factory with **no import-time filesystem side effect**;
* a conversation panel, a `#/c/<id>` deep link, and recovery actions on a faulted Reality.

The three things this revision changed are the three things that would have caused damage:

1. **Retry cannot be built on browser-held prompt text.** Invariant 2 (server-owned parent token
   history) and invariant 3 (branch isolation) both forbid it, and Case D (reload/restart) makes a
   browser map unreliable even if it were allowed. Retry is therefore built on a durable
   **attempt record** written before execution, and it is unavailable — with a reason — when that
   record does not exist. ⚠️
2. **"Verify" does not mean what its name suggests.** The existing endpoint re-runs a generation
   from a clean root and compares token ids. It is not a provenance check, it requires a reused
   cache, it costs a generation, and — ⚠️ **verified during this review** — after a restart it cannot
   rebuild the steering configuration, because `active_specs` is never serialised. Shipping a
   green "Verified" badge over that would be a false claim. v2 gates and renames it, and turns the
   silent wrong configuration into a typed refusal.
3. **A store is a directory, not a database.** Copying `index.sqlite3` is not a migration: the
   records live in `realities/*.json`, checkpoints in `checkpoints/{checkpoints.json,artifacts/}`,
   and audit events in `events.jsonl`. ⚠️ And a SQLite file may be in WAL mode with committed data
   outside the main file. v2 specifies a whole-store migration with a backup-API snapshot, staging,
   integrity validation and atomic promotion.

**Deliverable shape:** 11 task IDs (T1–T11, with T6 and T9 split into subtasks), executed in a
dependency order that puts every persistence and backend foundation before the interface that
depends on it. No real-model work, no dependency installation, no weight download, no LAYA.

---

## 3. Phase objective

A person can close the tab, restart the machine, reopen NOEMA, and find — listed, titled, openable,
renamable, hideable and exportable — every conversation the store contains, with every Reality, edge
and token history exactly as recorded; and a failed run can be re-executed from durable,
server-owned data without weakening a single exact-token guarantee.

Success is measured by §25's acceptance criteria, not by the existence of routes.

---

## 4. Scope and exclusions

### 4.1 In scope

| Area | Included |
|---|---|
| Conversation aggregation | read-side queries over the existing index; no schema change to `realities` |
| Conversation metadata | one additive mutable table: title, title source, hidden flag |
| Titles | server-derived from recorded `prompt_token_ids`; user override wins permanently |
| API | 8 new routes (§14) + 2 additive fields on `/api/health`; existing routes unchanged |
| Storage location | platform-appropriate default, `NOEMA_STORE_DIR` override, fail-closed behaviour |
| Migration | one-time, non-destructive whole-store import from the legacy path, with a state machine |
| Application factory | removal of import-time store creation; entry-point inventory and update |
| Frontend | conversations panel, deep links, navigation precedence, card recovery actions |
| Retry | durable attempt records + retry route (§9) |
| Verify | exposure of the existing endpoint with truthful labelling and a typed refusal path (§10) |
| Tests | unit, DB-integration, API contract, browser, platform-conditional, manual Windows checklist |

### 4.2 Explicitly out of scope

No real-model inference; no LAYA activation, evaluation or wiring; no GPT-2 download; no PyTorch or
CUDA installation; no GPU or host qualification; no benchmarking of inference; no streaming or
cancellation (Phase 1.9); no fan-out (1.10); no new graph layouts, search, filter, collapse or
graph performance work (1.11); no onboarding redesign (1.16); no permanent deletion or purge; no
cloud sync; no authentication; no deployment/packaging (1.15); no unrelated refactoring.

**Hard rule:** a useful idea discovered outside this list is recorded in §30, never absorbed.

### 4.3 Prohibitions carried from the plan's standing constraints `[A]`

Do not weaken tests, assertions, coverage floors, mypy/ruff baselines or CI gates. Do not edit frozen
tests to fit an implementation. Do not add broad suppressions. Do not modify `master`. Do not push,
tag, publish or deploy. Do not download weights, install dependencies or change machine
configuration. Do not claim real-model compatibility from stub evidence.

---

## 5. Existing architecture and verified facts

### 5.1 Storage layout `[A-repo]`

```
<store_dir>/
├── index.sqlite3                     # SQLite: the queryable index
├── realities/<reality_id>.json       # one immutable document per Reality
├── events.jsonl                      # append-only audit events
└── checkpoints/                      # only when NOEMA_CHECKPOINT_DIR is unset
    ├── checkpoints.json              # metadata index
    └── artifacts/<digest>            # opaque checkpoint bytes
```

* Index schema `[A-repo]` `store/reality_store.py:58-84`: table `realities(reality_id PK,
  conversation_id, parent_id, cycle_id, turn_index, label, state, relation, config_hash,
  prompt_len, gen_tokens, cache_mode, stop_reason, fault_kind, created_at, completed_at, path)`
  with indexes on `(conversation_id, turn_index)`, `parent_id`, `cycle_id`, `config_hash`.
  **The data a conversation list needs is already indexed.**
* Immutability `[A-repo]`: `put()` refuses a second write of the same id
  (`store/reality_store.py:87-98`); records are written with `mkstemp` → `fsync` → `os.replace`
  (`:99-112`). This is why a per-file copy is snapshot-safe (§11.5).
* Checkpoint store `[A-repo]` `core/checkpoint/store.py:123-155`: JSON index + artifact directory,
  both written via the same atomic-replace pattern.
* No `PRAGMA`/`journal_mode` statement exists anywhere in the shipped code `[A-repo]`
  (`grep -rn "journal_mode\|PRAGMA" --include=*.py .` → no product hits). SQLite therefore runs in
  its default rollback-journal mode. **A legacy store could still be in WAL mode** if an external
  tool enabled it once (WAL mode persists in the database header), so migration must handle both.

### 5.2 The HTTP surface `[A-repo]` `api/app.py`

`GET /api/health` (:303) · `GET /api/capabilities` (:317) · `GET /api/schema/intervention` (:333) ·
`POST /api/branch` (:382) · `GET /api/reality/{id}` (:455) · `GET /api/reality/{id}/runtime` (:467) ·
`POST /api/reality/{id}/verify-reuse` (:481) · `GET /api/reality/{id}/siblings` (:514) ·
`GET /api/conversation/{id}` (:533) · `GET /api/compare` (:545) · `GET /api/graph/{id}` (:563) ·
`GET /api/conversation/{id}/replay/{reality_id}` (:576) · `GET /api/decision/status`,
`POST /api/decision/preview` (:268, :277).

**There is no route that lists conversations** `[A-repo]`.

### 5.3 Generation request and failure semantics `[A-repo]` — the foundation for §9

* `BranchRequestBody` `api/app.py:64-96` carries `conversation_id`, `prompt`, `config`,
  `label`, `max_new_tokens`, `parent_reality_id`, `relation`, `guardrail_threshold`,
  `with_guardrail`, `dry_run`, `confirm_plan_digest`, and the Phase-1.2 continuation fields
  `continue_from_parent`, `prompt_token_ids`, `expect_parent_token_count`.
* `_resolve_continuation` `api/app.py:347-380` turns the request into exact ids through
  `core.continuation.resolve`, which validates parent existence, parent token count, client-supplied
  ids, tokenizer identity and context window, and raises `ContinuationRefused` with a typed body.
* `engine.run` builds the Reality with `token_history=TokenHistory(prompt_ids=..., generated_ids=())`
  **before** generation `core/engine.py:324`, and catches runtime exceptions, recording the failure
  through `reality.fail(FaultKind.RUNTIME, ...)` and returning the Reality
  `core/engine.py:544-556`. **A runtime failure is therefore a persisted Reality with exact prompt
  ids, zero generated ids, a named fault and no checkpoint.**
* `POST /api/branch` persists the returned Reality in both the rejected-plan path
  (`api/app.py:409-419`) and the normal path (`:427-441`). On a rejected plan it answers **422**
  with the compiler's reasons *and* the `reality_id`.
* A plan-level refusal is a stored Reality; a runtime failure is a stored Reality; **a failure
  before `engine.run` (validation, continuation refusal, plan compilation error) leaves no record at
  all** — the request exists only in the client and in the process's memory.

### 5.4 What `verify-reuse` actually does `[A-repo]`

`POST /api/reality/{id}/verify-reuse` `api/app.py:481-511` calls
`core/runtime/transparency.py::verify_reuse`:

1. **Refuses** with `CapabilityUnsupported` unless `reality.cache_mode == "reused"` (`:416-422`) →
   HTTP 422 `VERIFICATION_NOT_APPLICABLE`.
2. **Runs a full generation** (`engine.run(BranchRequest(..., prompt_ids=recorded ids,
   parent=None, relation=ROOT, config=_config_from(reality)))`, `:436-460`). It is a **cache-free
   recomputation**, not a provenance check.
3. Compares generated ids and returns `verified`, `shared_prefix_tokens`, `first_divergence`,
   `cost.extra_generations`, `clean_reality_id`, `method` and a `caveat`.
4. **Does not persist the comparison Reality** — the route appends only an event
   (`api/app.py:509`), so `clean_reality_id` names a Reality that is **not retrievable** `[A-repo]`.
5. **On the stub it always reports `verified: false`** with an explicit caveat, because `FakeModel`
   derives hidden state from prompt length (`:487-493`) — the endpoint itself says the comparison is
   meaningless on the stub.
6. ⚠️ **Defect found during this review** `[A-repo]`: `_config_from` rebuilds the `Config` from
   `reality.active_specs` (`:508-524`), but `active_specs` is **not serialised** by
   `Reality.as_dict()` (`core/reality/model.py:466-530` contains no `active_specs` key) and therefore
   cannot be restored by `reconstruct`. Any verification of a Reality **loaded from disk** — i.e.
   every verification after a restart — therefore runs the intervention-free configuration against a
   steered run and reports `verified: false` while its `method` string claims an honest comparison.
   A Reality that ran interventions carries non-empty `resolved_masks` (`core/reality/model.py:163-183`,
   serialised at `:497`), which is a reliable detector for "specs were in force but are now lost".

### 5.5 The frontend `[A-repo]`

* No router and **no hash usage** anywhere in `web/src` (`grep -rn "location.hash\|hashchange\|
  pushState\|replaceState"` → no hits; `web/src/App.tsx` is a mode switch over `state.mode`).
  A `#/c/<id>` scheme is therefore greenfield and cannot collide with an existing deep link `[A-repo]`.
* The conversation pointer is `sessionStorage["noema.session.v1"]` (`web/src/state/store.tsx:41,
  140-158, 369-384`), a blob of `{conversationId, graphStyle, selectedId, config}`, written on
  every change and read on boot. The id is generated client-side (`:127`).
* The rail already has a "new conversation" button (`web/src/components/Shell.tsx:48-56`) wired to
  `actions.newConversation`, and a Reality counter (`:57`). There is no conversation list.
* Views: `views/{Chat,Explore,Graph,Compare}View.tsx`; components include `RealityCard`,
  `RuntimePanel`, `Inspector`, `ControlSurface`, `Shell`. Styles: `web/src/styles/app.css`
  (1 557 lines) with a 44 px touch-target rule documented at `.rail-btn` (`:91-93`).
* `web/src/lib/api.ts` is the single API client; every call reconciles against a real route, and
  errors are typed (`ApiError`) rather than swallowed `[A-repo]` (`api.ts:1-20`).

### 5.6 CI and quality baseline `[A]` (reported by v1, **not re-verified for v2**)

CPU 702 passed / 1 skipped · browser 40 passed · verifier 35/35 · ruff 0 in shipped code · mypy 42
pinned · coverage 91.3 % executed / 78.8 % total · eight gates A–H. All eight CI jobs run on
`ubuntu-latest` `[A-repo]` (`.github/workflows/ci.yml:46,85,118,138,174,192,216,245`) — **there is
no Windows CI job**, which shapes §22.

### 5.7 Roadmap position `[A]`

Phase 1.7 Stage A is committed; Stages B/C are blocked on hardware and on approval gates G-1/G-2.
Phase 1.8 (one measured steering direction) is blocked by 1.7 by construction. Phase 1.9's exit
criterion ("the user sees tokens arrive") is unverifiable while generation is instantaneous; 1.10
needs a model that responds to α; 1.15 (packaging) depends on 1.12's documented store location and
restore story. **Two dependencies point into 1.12 and none point out of it.**

---

## 6. Assumptions and repository investigations required

OpenCode must answer every `[C]` below **before** implementing the task that depends on it, and must
record the answer and the evidence in the completion report (§28). If the evidence contradicts the
recommendation, **stop and report** — do not adapt silently.

| ID | Question | Why it matters | Evidence to inspect | Decision that depends on it | If contradicted |
|---|---|---|---|---|---|
| **C-1** | Do any tests pin the current behaviour of `verify_reuse`/`_config_from`, including the silent fallback to empty interventions? | The honesty fix in §10.3 changes a refusal boundary | `grep -rn "verify_reuse\|verify-reuse\|VERIFICATION_NOT_APPLICABLE" tests/`; read every hit | whether the fix ships in 1.12 or is report-only | If a test asserts the current silent behaviour, **stop**: this becomes a plan-level decision (frozen-test boundary), not an implementation detail |
| **C-2** | Enumerate every ASGI entry point and every place the app object is imported or instantiated | Removing module-level `app = create_app()` can break startup paths | `api/app.py` tail; `README.md`; `docs/FRONTEND_GUIDE.md`; `web/static_server.py`; `tests/browser/test_ui_browser.py` (server spawn); any `Makefile`/script | the exact command set T6a must update | If a documented path requires `api.app:app`, keep a lazy shim documented as such and report it |
| **C-3** | Does any test call `create_app()` with no store directory? | With a real default, such a test writes into the user's data dir | `grep -rn "create_app()" tests/ experiments/ tools/` | the list of test edits T6a must make | If more exist than the two cited in §12.3, they all get `tmp_path` — no exceptions |
| **C-4** | Is the legacy store actually at `/tmp/noema-store` on the machines in use, and does it exist now? | Migration is a one-time path most users never take | `NOEMA_STORE_DIR` in the environment; the on-disk path; `docs/` and phase reports | whether T6c is exercised manually or only against fixtures | If the legacy path was never used in practice, T6c still ships (deterministic fixtures) but the manual step becomes "verify NOT_REQUIRED is reported" |
| **C-5** | What is `PRAGMA journal_mode` of a real legacy store? | WAL changes the snapshot strategy | open the legacy DB read-only and read the pragma | whether the `-shm` caveat in §11.4 applies in practice | Either way the code path is identical (backup API); only the documentation emphasis changes |
| **C-6** | Does `GET /api/graph/{id}` return an empty graph or an error for an empty conversation? | The unknown/empty-id UX depends on it | `api/app.py:563-574`; the client's error handling in `web/src/state/realityGraph.ts` | the panel's empty-state copy and the deep-link fallback | If it 500s on an empty id, that is a defect found during implementation: report it, fix only if it is inside T7's scope |
| **C-7** | Is the in-memory `RealityGraph` (`api/app.py` `graph.add`) used to answer any read route, or is it a write-only index? | Switching conversations must not depend on process state that a restart loses | `grep -n "graph\." api/app.py` | whether switching needs a reload path | If reads depend on it, conversation switching needs an explicit store-backed reload — report before changing |
| **C-8** | Are there existing tests asserting the exact `/api/health` payload shape (additive keys could break a strict assertion)? | Adding `store_dir` keys must not break a frozen contract | `tests/api/test_api_contract.py`; `tests/browser` health assertions | whether additive keys are safe | If a test asserts an exact key set, adding keys needs a plan-level decision |
| **C-9** | Does the checkpoint store's artifact backend ever hard-link or symlink? | A copy must not carry links out of the store | `core/checkpoint/*` artifact backend | whether T6c's copy must dereference links | If links exist, the migration refuses (`MIGRATION_FAILED:LINKED_ARTIFACT`) and reports |
| **C-10** | Does any existing UI surface already display a "verified" notion that the new wording would contradict? | Two different "verified" labels would be worse than one inaccurate one | `grep -rn "verified" web/src/` | the exact strings T9b may use | Reuse the existing vocabulary rather than inventing a second |

**Assumptions `[R]`, flagged as such, that OpenCode must confirm cheaply:** the store has no other
writers during startup; the application is single-process per store (no multi-worker `uvicorn`);
`Config.model_dump(mode="json")` round-trips losslessly through `Config(**payload)`.

---

## 7. Final architectural decisions

| ID | Decision | Rationale | Where specified |
|---|---|---|---|
| **D-1** | **Soft delete only.** `DELETE` sets `hidden_at`; no record is removed; hidden ≠ nonexistent; hidden conversations remain retrievable by explicit id and exportable; one minimal `unhide` action exists so hiding cannot strand data. No purge route. | Immutability is the product's audit claim; a tombstone keeps the claim true | §13, §14 |
| **D-2** | **One-time, non-destructive migration** from the legacy path: SQLite backup-API snapshot + per-file copy into a staging directory + integrity validation + atomic promotion. **The source is never written, renamed, moved or deleted.** Destination is never overwritten. | A store is a directory tree with a SQLite index; copying one file is not a migration | §11 |
| **D-3** | **Application factory, no import-time side effects.** Module-level `app = create_app()` is removed or replaced by a documented lazy shim; every entry point is inventoried and updated consistently. | With a real data directory, import-time creation writes to the user's home | §12 |
| **D-4** | **`#/c/<conversation_id>`** is the durable navigation reference; it outranks `sessionStorage` on load; user-initiated switches push history, automatic corrections replace. | A URL survives tab close, bookmark and copy; `sessionStorage` does not | §16 |
| **D-5** | **Conversations panel** opened from the existing rail, in the existing design language, keyboard-operable, responsive at 390 px. No second navigation system. | The rail already owns conversation-level actions | §15 |

---

## 8. System architecture and data flow

### 8.1 Component map `[R]`

```
Browser (React, no router)
  ├── state/store.tsx ──────────────► lib/api.ts ──► FastAPI (api/app.py)
  │     conversationId                    │              │
  │     hash #/c/<id>                     │              ├── store/reality_store.py  (read: aggregation)
  │     sessionStorage (fallback)         │              ├── store/conversations.py   (new: metadata)
  └── components/ConversationsPanel.tsx   │              ├── store/attempts.py        (new: retry records)
                                          │              ├── store/locations.py       (new: paths, migration)
                                          │              ├── core/engine.py           (UNCHANGED behaviour)
                                          │              └── core/runtime/transparency.py (verify — one guard)
                                          ▼
                                    <store_dir>/
                                      index.sqlite3 → realities + conversation_meta + attempts
                                      realities/*.json (immutable)   events.jsonl   checkpoints/
```

### 8.2 Dependency direction `[R]`

`api → store`, `api → core`, `store/conversations.py → sqlite only`, `store/attempts.py → sqlite only`.
**No import from `store/` into `core/`; no import of `core.engine` or `adapters` inside
`store/conversations.py` or `store/attempts.py`.** Enforced by an architecture test (§20.6).

### 8.3 Request flow for the new surfaces `[R]`

1. **List:** `GET /api/conversations` → `RealityStore.conversations()` (SQL aggregate, hidden
   filtered) → for each row, `conversation_meta` overlay → title derivation for rows without a user
   title → response. Read-only, no writes, no generation.
2. **Open:** the client sets the hash; the existing load path fetches `/api/graph/{id}` and
   `/api/conversation/{id}`. **No new server path is involved**, which is why switching conversations
   cannot regress the graph.
3. **Retry:** client `POST /api/attempts/{attempt_id}/retry` → server rebuilds the request from the
   attempt record + the parent Reality → `core.continuation.resolve` re-validates → `engine.run` →
   new Reality persisted → attempt marked `succeeded` with its child id.
4. **Verify:** client `POST /api/reality/{id}/verify-reuse` → existing path, with the new refusal.

---

## 9. Retry architecture

### 9.1 The problem, stated exactly

v1 proposed: "Retry re-issues the identical request (same conversation, same parent, same prompt text
as recorded — the text used is the client's one copy of what it sent)". **That is rejected.**

* It makes the browser the durable source of a generation request, which contradicts invariant 2's
  spirit (server-owned history) and invariant 13 (forking after reload works precisely because the
  client holds no prompt map — that map was deleted in Phase 1.6.1 `[A-repo]`: `grep -rn "prompts"
  web/src` → no hits).
* It fails Case D by construction: a reload, a new tab, or a restart leaves nothing to retry from.
* It cannot reproduce the `Config` — `model_dump(mode="json")` includes the interventions, the
  client's `ControlConfig` does not carry `vector_ref`/provenance `[R/C]` (OpenCode confirms in C-11,
  §9.9).

### 9.2 The four cases, resolved against the code

| Case | What survives today `[A-repo]` | Consequence |
|---|---|---|
| **A — root failure before a result** | If the failure is inside `engine.run`, a Reality is persisted with `token_history.prompt_ids` (set at `core/engine.py:324`), `generated_ids == ()`, `fault.kind == runtime`, digests, `resolved_masks`, `config_hash`, `max_new_tokens`, sampling fields, `parent_ids == ()`. If the failure is *before* `engine.run` (continuation refusal, plan compilation), **nothing is persisted.** | The stored failed Reality carries exact prompt ids but **not** the intervention specs (`active_specs` is not serialised), so the request cannot be faithfully rebuilt from the Reality alone. |
| **B — child continuation failure** | As Case A plus `parent_ids == (parent_id,)` and the exact prompt ids, which already include the parent's full history plus the appended text. | The parent identity is recoverable; the config is not. |
| **C — partial execution** | `engine.run` assigns `token_history` only on success (`core/engine.py:576-578`); the failure path leaves `generated_ids == ()`. Checkpoints are written after success (`:673-682`). | There is **no partial token output and no checkpoint** to clean up. A failed record is "prompt ids + fault", which is a well-defined object. Any *partial cache handle* is in-memory only and is never serialised (`core/reality/model.py:317-319`). |
| **D — reload / restart** | Nothing client-side; the store has the failed Reality. | Retry must be server-owned, or it is impossible. |

**Conclusion `[R]`:** retry needs one new durable artefact — an **attempt record** written *before*
execution. It is additive, it is the only place a request's full `Config` is durably recorded, and it
makes retry work identically after a reload, a tab close or a backend restart.

### 9.3 The attempt record

New module `store/attempts.py` `[R]`, table in the same `index.sqlite3`:

```sql
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id           TEXT PRIMARY KEY,
  attempt_key          TEXT NOT NULL UNIQUE,   -- idempotency digest, see §9.4
  conversation_id      TEXT NOT NULL,
  parent_reality_id    TEXT,                   -- NULL for a root
  parent_token_count   INTEGER,                -- observed parent total_len at request time
  prompt_ids           TEXT NOT NULL,          -- JSON array of ints, exactly as resolved
  prompt_text          TEXT NOT NULL,          -- RECORD ONLY. Never an input to any run.
  config_json          TEXT NOT NULL,          -- Config.model_dump(mode="json"), canonical
  max_new_tokens       INTEGER NOT NULL,
  relation             TEXT NOT NULL,
  guardrail_threshold  REAL NOT NULL,
  with_guardrail       INTEGER NOT NULL,
  continuation         INTEGER NOT NULL,
  model_id TEXT NOT NULL, model_revision TEXT NOT NULL,
  tokenizer_hash TEXT NOT NULL, precision TEXT NOT NULL,
  created_at           REAL NOT NULL,
  status               TEXT NOT NULL,          -- pending | succeeded | failed
  reality_id           TEXT,                   -- set on success
  fault_kind           TEXT, fault_detail TEXT,-- set on failure
  retry_of_attempt_id  TEXT UNIQUE             -- a failed attempt is retried at most once
);
CREATE INDEX IF NOT EXISTS idx_attempt_reality ON attempts(reality_id);
```

**Immutability rules `[R]`:** `attempt_key`, `prompt_ids`, `prompt_text`, `config_json`, the
guardrail fields, the identity fields and `parent_*` are written once at `INSERT` and never updated.
Only `status`, `reality_id`, `fault_kind`, `fault_detail` transition — and only in the directions
`pending → succeeded` / `pending → failed`. `retry_of_attempt_id` is set at insert of the *retry's*
attempt row and is `UNIQUE`, which makes double-submission a database-level impossibility, not a
race to be handled in application code.

**Where it is written `[R]`:** in `POST /api/branch`, after `_resolve_continuation` has produced the
exact ids and after plan compilation succeeds, and before `engine.run`. If the attempt insert fails,
the request fails with `500 ATTEMPT_NOT_RECORDED` and **no generation happens** — a run that cannot
be retried is better refused than silently unretryable. `[R]`

**What it does not store `[R]`:** no model weights, no tensors, no KV cache, no filesystem paths, no
secrets, no user identity.

### 9.4 Request identity and idempotency

`attempt_key = sha256(canonical_json({conversation_id, parent_reality_id, parent_token_count,
prompt_ids, config_json, max_new_tokens, relation, guardrail_threshold, with_guardrail,
continuation, model_id, model_revision, tokenizer_hash, precision}))`.

* Two byte-identical requests (a double-clicked Generate) produce the same key → the second insert
  violates `UNIQUE` → the route returns **409 `DUPLICATE_REQUEST`** with the existing `attempt_id`
  and, if it succeeded, the `reality_id`. **No second generation occurs.** This is the duplicate
  protection the brief asks for, and it is enforced by the schema rather than by a check-then-act.
* Two *different* requests (e.g. re-issuing the same prompt deliberately in the same conversation)
  differ in at least one field? **No** — a deliberate identical re-issue would collide. Resolution
  `[R]`: the client sets `allow_duplicate: bool = false` on `BranchRequestBody`. When `true`, the
  server salts the key with the current time (`attempt_key = sha256(base + salt)`). Default `false`
  preserves the accidental-double-submit protection; deliberate repetition is explicit. Documented
  as an additive field; a pre-1.12 client is unaffected.

### 9.5 Retry route

`POST /api/attempts/{attempt_id}/retry` → `200 {reality, attempt: {attempt_id, retry_of}}` `[R]`

Sequence, in order, each step able to terminate the request:

| # | Step | Failure → status / code |
|---|---|---|
| 1 | Load attempt | `404 ATTEMPT_NOT_FOUND` |
| 2 | `status == failed` | `409 ATTEMPT_NOT_FAILED` (with current status and `reality_id`) |
| 3 | No existing row with `retry_of_attempt_id == attempt_id` | `409 ALREADY_RETRIED` (with `existing_reality_id`) |
| 4 | Current identity (`engine.model_identity()`) equals the recorded `model_id/model_revision/tokenizer_hash/precision` | `422 RETRY_IDENTITY_MISMATCH` (`expected`, `actual`) |
| 5 | If `parent_reality_id`: the parent still exists **and** `parent.token_history.total_len == parent_token_count` | `422 RETRY_PARENT_MISSING` / `422 RETRY_PARENT_CHANGED` (`expected`, `actual`) |
| 6 | Re-validate ids through `core.continuation.resolve(parent=…, new_text="", client_ids=recorded ids, continuation=True, expect_parent_token_count=recorded, adapter=…, model_identity=…)` | `422` with the resolver's own typed body (`ContinuationRefused.as_dict()`) — **the same validator, not a second one** |
| 7 | Assert the resolver returned exactly the recorded ids | `422 RETRY_IDS_DIVERGED` (defensive; a difference means this build resolves differently) |
| 8 | Insert the new attempt row (`status=pending`, `retry_of_attempt_id=attempt_id`) | `409 ALREADY_RETRIED` (unique violation on a concurrent double-retry) |
| 9 | `engine.run(BranchRequest(... config=Config(**json.loads(record.config_json)), prompt_ids=recorded_ids, parent=parent, relation=recorded, …))` | the engine records its own failures; the route never invents an error |
| 10 | Mark this attempt `succeeded`+`reality_id` or `failed`+fault; persist the Reality (success **or** faulted — matching `POST /api/branch`'s existing behaviour) | a store failure → `500`; the original record is untouched either way |
| 11 | Return the new Reality | — |

**The original failed Reality is never modified** `[R]`: no `put`, no state transition, no field
write. A test asserts byte-equality of its stored document before and after a retry (§20.4).

**Why this preserves exact-token continuation** `[R]`: the retry runs on the **recorded ids**, and it
re-enters `core.continuation.resolve` with those ids — the same validator that guards a normal
continuation — so parent identity, parent token count, tokenizer/model identity and context window
are all re-checked at retry time. A retry cannot continue from a sibling (it names one parent id), a
newer parent version (parents are immutable and the token count must match), or reconstructed text
(`new_text=""`; no re-tokenisation occurs).

### 9.6 What the UI is told

`GET /api/reality/{reality_id}/attempt` → `200` `[R]`

```json
{
  "reality_id": "r-…",
  "attempt": { "attempt_id": "a-…", "status": "failed", "created_at": 1.7e9,
               "retry_of": null, "config_hash": "sha256:…" },
  "retryable": true,
  "reason": null,
  "retried_by": { "attempt_id": "a-…", "reality_id": "r-…" }
}
```

`retryable` is computed **server-side** from exactly the checks of §9.5 steps 2–5, so the button and
the endpoint can never disagree. `reason` is one of
`ATTEMPT_NOT_RECORDED | ALREADY_RETRIED | PARENT_MISSING | PARENT_CHANGED | IDENTITY_MISMATCH |
NOT_FAILED`, and each has fixed UI copy (§15.5).

**Legacy realities** (created before this phase, therefore with no attempt row) are
`retryable: false, reason: "ATTEMPT_NOT_RECORDED"`. The card says so, and says what to do instead
(re-issue from the composer). **No prompt is fabricated, no text is re-tokenised, and no attempt is
silently reconstructed.** `[R]`

### 9.7 Case-by-case behaviour summary

| Case | Retry outcome |
|---|---|
| A — root failed inside `engine.run` | retryable; re-runs from recorded ids, `parent=None` |
| B — child continuation failed | retryable; parent re-validated, ids re-resolved and compared |
| C — partial execution | nothing partial exists (§9.2); retry is a clean run |
| D — after reload / restart | retryable; **all data server-side**, no browser state involved |
| Failure before `engine.run` | no attempt row exists in practice (the insert happens after resolution/planning) → `ATTEMPT_NOT_RECORDED` → not retryable, and the response that failed is the one the client already displays |
| Parent truncated since the failure | `PARENT_CHANGED` — refused with both counts |
| Model/tokenizer changed since the failure | `IDENTITY_MISMATCH` — refused |
| Already retried | `ALREADY_RETRIED` — the UI links to the existing child instead of offering a second attempt |

### 9.8 Why not "mutate the failed Reality in place"

Because completed and failed Realities are immutable records (ADR-007 `[A]`), because the store's
`put()` refuses a second write, and because a retry is a *second* generation with its own ids and its
own cost — recording it as anything other than a new Reality would make the audit trail lie.

### 9.9 Investigations required for §9

| ID | Question | Evidence | If contradicted |
|---|---|---|---|
| **C-11** | Does the browser's `ControlConfig` carry enough to rebuild a full `Config` (including each intervention's `vector_ref` and provenance)? | `web/src/types/api.ts`, `web/src/state/store.tsx` (`config` blob), `api/app.py` (`Config` schema) | If yes, it is still irrelevant to retry (the attempt record remains authoritative) but it changes T9b's client code |
| **C-12** | Does any existing test construct `BranchRequestBody` without the new `allow_duplicate` field, or assert the request model's field set? | `tests/api/test_api_contract.py` | If a strict field-set assertion exists, the additive field needs a plan-level note (C-8's equivalent) |
| **C-13** | Does `POST /api/branch` currently persist an attempt-like record anywhere (events)? | `grep -rn "append_event" api/app.py` and the event kinds | If events already carry the full config, the attempt table may be redundant — **report before building it** |

---

## 10. Verify architecture

### 10.1 What the endpoint is, and is not `[A-repo]` — see §5.4 for citations

| Claim | True? |
|---|---|
| "Re-runs the same prompt with no cache and compares" | **True** — it is a cache-free recomputation of the recorded ids from a root. |
| "Verifies token provenance" | **False** — provenance is verified at write time by I-2/invariant checks, not here. |
| "Verifies exact continuation reuse" | **Partly** — it is *evidence about* reuse: does a run that reused a cache produce the same ids as a clean root run? |
| "Replays a stored generation" | **False** — it generates again. |
| "Works without a model" | **Only on the stub**, and its own `caveat` says the comparison is meaningless there. |
| "Creates a new Reality" | It creates one in memory; **it is not persisted**, so `clean_reality_id` is a dangling id. |
| "Mutates the Reality" | **No** — event append only. |
| "Available for every Reality" | **No** — 422 unless `cache_mode == reused`. |

### 10.2 The naming decision `[R]`

The card action is labelled **"Verify reuse"** — never "Verify", never "Validate", never "Provenance".
A one-line subtitle states what it does and its cost:

> *Re-runs the recorded prompt ids from a clean root and compares the generated ids. Costs one
> generation.*

The result chip reads one of: **"reuse verified"**, **"reuse NOT verified"**, **"verification not
applicable — nothing was reused"**, **"verification unavailable — steering specification not
recoverable"**, **"verification failed — <endpoint error code>"**. Never a bare "Verified".

### 10.3 The defect and the fix `[R]` (see C-1)

`core/runtime/transparency.py::_config_from` must stop defaulting silently. Recommended change:

```
if interventions were in force (reality.resolved_masks is non-empty) and
   reality.active_specs is empty:
       raise CapabilityUnsupported(
           "the steering specification for this run is not recorded in a form the verifier can
            rebuild; a comparison would run a different configuration",
           reality_id=…)
```

* Effect: `_config_from`'s silent degradation becomes a **typed refusal** surfaced as 422
  `VERIFICATION_NOT_APPLICABLE` with a specific message — the UI's fourth chip above.
* Equivalence claim to be **validated by test**: a Reality with zero interventions has zero
  `resolved_masks`; a Reality with interventions has ≥ 1. If that equivalence does not hold in some
  legal configuration, the detector must be replaced by an explicit serialised field — which is a
  larger change and would be **reported, not improvised**.
* Scope guard: this is the only change to `core/` in Phase 1.12, it changes no generation path, and
  it cannot affect a stored record. If C-1 shows a test pins the old behaviour, this becomes a
  plan-level decision and **the UI ships with the action disabled for spec'd runs in the meantime**
  (honest, smaller, still shippable).

### 10.4 Persisting the comparison run — deliberately **not** in scope `[R]`

`clean_reality_id` is returned but not stored. Two options existed: persist the replica (making
verify a generation that writes records, with conversation counts that grow on a click), or leave it
as evidence and never link to it. Phase 1.12 takes the second and records the first in §30. The UI
must not render a link to `clean_reality_id`; a test asserts no anchor points at it.

### 10.5 Verify behaviour contract `[R]`

| Aspect | Specification |
|---|---|
| What it does | Re-executes the recorded prompt ids as ids, from a root with no parent, with the config rebuilt from the record, and compares generated ids |
| What it does not do | Verify provenance; verify the parent chain; persist the replica; change the Reality; run without generating |
| State change | one appended event (`verification.completed`), nothing else |
| New Reality | created in memory, not persisted |
| Evidence shown | `verified`, `shared_prefix_tokens`, `first_divergence`, `cost.extra_generations`, `caveat` verbatim, timestamp |
| Success | chip + numbers + caveat if present |
| Failure | the endpoint's own `code` (`VERIFICATION_NOT_APPLICABLE` 422 / `VERIFICATION_FAILED` 500) rendered verbatim; no retry loop |
| Missing data | disabled with a reason (§10.3's refusal, or `cache_mode != reused`) |
| Available on the stub | **yes**, but the caveat is displayed with the result, and the UI never says "verified" without it |

### 10.6 Investigations required for §10

| ID | Question | Evidence | If contradicted |
|---|---|---|---|
| **C-14** | Does `engine.run` ever persist its result itself (making the replica stored after all)? | `core/engine.py` for `store.put` / `self.store` | If it does, `clean_reality_id` is retrievable and the UI may link to it — report, then adjust §10.4 |
| **C-15** | Are `resolved_masks` non-empty exactly when interventions were in force? | `core/engine.py::_resolve_masks`; a fixture run with and without a spec | If not, implement the explicit serialised detector (plan-level decision) |

---

## 11. SQLite migration architecture

### 11.1 Why v1's approach was unsafe

v1 said "copy it once and log that it was copied" when the destination is empty. That is unsafe
because (a) a store is a directory tree, not one database; (b) a SQLite file in WAL mode can have
committed pages in `-wal` that are absent from the main file; (c) copying while a writer is active
can produce a torn destination; (d) an interrupted copy that leaves a half-populated destination
looks, on the next start, exactly like "a destination that is already populated", so it would be
skipped forever — a silent, permanent data loss.

### 11.2 Source discovery `[R]`

| Condition | Behaviour |
|---|---|
| `NOEMA_STORE_DIR` is set | migration never runs → state `NOT_REQUIRED` (reason `env_override`) |
| Legacy path does not exist | `SOURCE_ABSENT` → no-op, no directory created, no log louder than info |
| Legacy path exists but is not a directory | `SOURCE_INVALID` → skip, log at warning, surface in health |
| Legacy path exists, no `index.sqlite3` | `SOURCE_INCOMPLETE` → skip only if the directory is otherwise empty; otherwise `SOURCE_INVALID` |
| Legacy path unreadable (permissions) | `SOURCE_UNREADABLE` → skip, surface in health with the exception class |
| Destination contains `index.sqlite3` | `DEST_POPULATED` → never overwritten, never merged |
| Destination exists, is non-empty, has no `index.sqlite3` | `DEST_UNKNOWN_CONTENT` → **refuse to migrate**; nothing is deleted; a human decides |
| Destination does not exist | proceed |
| Destination exists and is empty | allowed: `rmdir` the empty directory as part of promotion (§11.6) and only if `rmdir` succeeds |

### 11.3 Locking (concurrent startup) `[R]`

* `<dest>.lock` created with `os.open(path, O_CREAT | O_EXCL | O_WRONLY)`; content
  `{"pid": …, "started_at": …, "tool": "noema/…"}`; written, `fsync`ed, closed.
* Released in `finally` on every path (success and failure).
* **A pre-existing lock is never deleted automatically.** The state becomes `LOCK_BUSY`; migration
  is skipped; `/api/health` reports it; the product runs against the (still empty) new default.
  Manual recovery instruction ships in the docs: verify no other process is running, then delete
  `<dest>.lock`.
* Rationale `[R]`: PID-liveness checks are unreliable across Windows and POSIX and are a source of
  false confidence; refusing to guess is safer than auto-breaking a lock. The cost is a documented
  manual step in a rare path.

### 11.4 Snapshotting the SQLite index without modifying the source `[R]`

* Open the source **read-only by URI**: `sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)`.
  `mode=ro` guarantees SQLite will not write the database file or its WAL contents.
* Use the **backup API**: `src_conn.backup(dest_conn)` into a connection created at
  `<staging>/index.sqlite3`. The backup API is designed for exactly this: it copies a consistent
  snapshot, restarting if the source changes underneath it, and it works whether or not the source is
  in WAL mode.
* **Do not** copy `-wal`/`-shm` by hand, and **do not** set `immutable=1` (it is unsafe while a
  writer may exist).
* Honest caveat, stated in the docs and in the completion report `[R]`: in WAL mode SQLite may
  create or touch `-shm` as a side effect of read-only access. The **database contents are never
  modified**, and no `PRAGMA` that changes state (e.g. `wal_checkpoint`) is ever executed against the
  source. The tool must record whether a `-shm` file was created so the claim is measured, not
  assumed.
* If the read-only open fails (e.g. the directory is not writable and `-shm` cannot be made), the
  state is `SOURCE_LOCKED` → skip, report, do not escalate to a writer connection.

### 11.5 Copying the rest of the store `[R]`

Order and justification, in this order:

1. **Snapshot the index** (§11.4) → staged `index.sqlite3`.
2. **Copy the immutable records**:
   * `realities/*.json` — every file, `shutil.copy2`, skipping `*.tmp` (mkstemp leftovers).
   * `events.jsonl` — copy if present; a partially appended final line is tolerated and documented
     (events are audit, not authority). The migration re-reads the copy line-by-line and drops a
     trailing incomplete line **in the copy only**.
   * `checkpoints/checkpoints.json` + `checkpoints/artifacts/**` — copy the tree; if any entry is a
     symlink or a hard link to a path outside the store, `MIGRATION_FAILED:LINKED_ARTIFACT`
     (see C-9).
3. **Verify internal consistency between the two halves** (this is the check that makes the ordering
   sound):

   > Every row in the **staged** `realities` table must have a corresponding staged file, and every
   > staged file must be readable JSON whose `reality_id` equals its filename stem.

   This is valid because records are immutable and never deleted (write-once, `store/reality_store.py:87-98`):
   a file that existed when the snapshot was taken still exists when it is copied microseconds later.
   **Orphan files** (present on disk, absent from the snapshot — i.e. written after the snapshot) are
   copied and counted; they are inert because reads go through the index. The report states the
   orphan count.

### 11.6 Integrity validation and atomic promotion `[R]`

Validation, in order — **all must pass before promotion**:

| # | Check | Failure |
|---|---|---|
| 1 | `PRAGMA integrity_check` on the staged DB returns exactly `ok` | `FAILED:INTEGRITY` |
| 2 | `PRAGMA foreign_key_check` returns no rows (the schema declares no FKs today; run it anyway) | `FAILED:FOREIGN_KEY` |
| 3 | The expected tables exist: `realities` (required), `conversation_meta`/`attempts` (optional — they are created by the app on first open) | `FAILED:SCHEMA` |
| 4 | Row/file consistency of §11.5 step 3 | `FAILED:CONSISTENCY` |
| 5 | `RealityStore(staging)` opens; `count()` equals the snapshot's row count; up to 3 sampled ids load and pass the record's own invariant checks | `FAILED:STORE_UNOPENABLE` / `FAILED:RECONSTRUCT` |
| 6 | If `checkpoints/checkpoints.json` exists: it parses, its schema version is understood, and every listed artifact file exists | `FAILED:CHECKPOINT_INDEX` |
| 7 | Free space precondition (`disk_usage(dest_parent).free` ≥ source size × 1.1 + 32 MiB) — checked before writing anything | `FAILED:INSUFFICIENT_SPACE` |

Promotion, atomically:

1. Write `<staging>/migration.json` — the completed record: `{schema: 1, state: "completed",
   source, started_at, completed_at, counts, integrity: {…}, tool_version}` — `fsync` the file.
2. `os.replace(staging, dest)` **only if `dest` does not exist**; if `dest` exists and is empty,
   `rmdir(dest)` first (it must be empty; `rmdir` fails otherwise and we abort with
   `DEST_UNKNOWN_CONTENT`).
3. `fsync` the parent directory on POSIX (`os.open(parent, O_DIRECTORY)` + `os.fsync`), best-effort
   on Windows, where the directory-entry durability primitive is weaker — recorded as a known
   limitation (§22, F2).

**A store without `migration.json` is never treated as ours.** Therefore an interrupted promotion is
either (a) staging present → retried from scratch, or (b) destination renamed in place but without
the marker — impossible, because the marker is written and fsynced *inside* the staging directory
before the rename.

### 11.7 State machine `[R]`

```
                  ┌──────────────► NOT_REQUIRED (env override, or dest populated by us earlier)
                  │
        start ────┼──────────────► SOURCE_ABSENT / SOURCE_INVALID / SOURCE_INCOMPLETE / SOURCE_UNREADABLE
                  │                                              (product starts, empty store, health reports)
                  ├──────────────► DEST_POPULATED  (never overwritten)
                  ├──────────────► DEST_UNKNOWN_CONTENT (refuse; human decides)
                  ├──────────────► LOCK_BUSY (report; manual recovery documented)
                  │
                  └──► PREPARING ──► SNAPSHOT_OK ──► STAGED ──► VALIDATED ──► PROMOTED ──► COMPLETED
                          │               │             │             │            │
                          └───────────────┴─────────────┴─────────────┴────────────┴──► FAILED(reason)
                                                                                        (staging kept,
                                                                                         never promoted)
```

| State | Meaning | Product behaviour | Persistent record |
|---|---|---|---|
| `NOT_REQUIRED` | nothing to do | normal start | health only |
| `SOURCE_ABSENT` | no legacy store | normal start, empty | health only |
| `SOURCE_*` (invalid/incomplete/unreadable) | a legacy path that cannot be used | normal start; a one-line notice in the UI once | `<dest>.migrating/migration.json` if it got that far, else health only |
| `DEST_POPULATED` | destination has a store | never overwritten | health only |
| `DEST_UNKNOWN_CONTENT` | destination has foreign content | refuse; normal start if the store is usable | health only |
| `LOCK_BUSY` | another process holds the lock | skip; report | lock file |
| `PREPARING` / `SNAPSHOT_OK` / `STAGED` / `VALIDATED` | in progress | **runs blocked** until resolved? **No** — the product starts normally against the (new, empty) default and shows a notice; migration continues in a background-free synchronous startup step *only if it can finish*; see §11.8 | `migration.json` in staging |
| `PROMOTED` → `COMPLETED` | destination is a validated store | normal start against imported data | `migration.json` in destination |
| `FAILED(reason)` | validation or copy failed | normal start (empty), staging retained for forensics, reason surfaced | `migration.json` in staging |
| `INTERRUPTED` | a staging dir exists at startup with `state != completed` | the staging dir is **deleted and the migration restarts**, logged with the previous state | staging rewritten |

**Nothing may appear successful unless `state == "completed"`.** An interrupted migration can never
present as `COMPLETED` because the marker is written last inside the artefact that is then renamed
into place.

### 11.8 Startup cost and blocking `[R]`

The migration runs **synchronously during application startup**, because running it in the background
would let the product write into a destination it is about to replace. Consequence: with a large
legacy store, startup is slower once. The plan requires the duration to be measured and reported
(§28), and requires a hard upper bound of *no* background work after startup returns.

If the developer prefers non-blocking startup, that is a plan-level change (§30) — not an
implementation-time improvisation.

### 11.9 Migration test matrix

| # | Scenario | Tier | Assertion |
|---|---|---|---|
| 1 | Legacy absent | D | `SOURCE_ABSENT`; no directory created anywhere; store usable |
| 2 | Legacy valid, small | DB | imported; row counts and file counts equal; `migration.json` state `completed` |
| 3 | Legacy DB in WAL mode, no unmerged WAL | DB | imported; destination `integrity_check == ok` |
| 4 | Legacy DB with committed WAL data (writer committed, `-wal` present) | DB | the committed rows **are** in the destination (this is the test v1 would have failed) |
| 5 | Legacy with an active writer holding a transaction | DB | either a consistent snapshot or `SOURCE_LOCKED`; **never** a torn destination; destination never promoted on failure |
| 6 | Legacy with an active reader | DB | imported |
| 7 | Source unreadable (chmod 000) | D (POSIX) / P (Windows) | `SOURCE_UNREADABLE`; nothing written |
| 8 | Destination absent | DB | created by promotion only |
| 9 | Destination populated | DB | `DEST_POPULATED`; destination bytes unchanged |
| 10 | Destination partially populated (foreign files) | DB | `DEST_UNKNOWN_CONTENT`; nothing deleted |
| 11 | Staging present with `state: staged` (simulated interruption) | DB | staging deleted, migration re-run, completes |
| 12 | Insufficient disk space (patched `disk_usage`) | D | `FAILED:INSUFFICIENT_SPACE` before any write |
| 13 | Corrupt source DB (byte-flipped page) | DB | `FAILED:INTEGRITY`; not promoted; source untouched |
| 14a | Integrity check fails on the staged copy while the source stays readable (staged file truncated after snapshot) | DB | `FAILED:INTEGRITY`; not promoted; source untouched |
| 14b | Integrity passes but a record file is missing for a row | DB | `FAILED:CONSISTENCY`; not promoted |
| 15 | Interrupted after promotion, before any marker could be written | DB | impossible by construction; the test asserts the marker is inside the renamed directory (constructs the case and proves it is `completed`) |
| 16 | Restart after failure | DB | second attempt is independent; no state carried but the failure record |
| 17 | Two concurrent starts (two threads/processes on the same destination) | DB | exactly one completes; the other reports `LOCK_BUSY`; destination is validated content, never a mix |
| 18 | Successful migration, then a second startup | DB | `DEST_POPULATED`/`NOT_REQUIRED`; no second copy |
| 19 | Source unchanged (hash every source file before/after) | DB | **byte-identical**; `-shm` creation noted if it happened |
| 20 | Existing destination data never overwritten | DB | a sentinel file's content and mtime are unchanged |

(21 rows: the brief's 20 scenarios, with integrity-of-the-copy and consistency-of-the-tree separated because they fail for different reasons and need different messages.)

Tiers: **D** deterministic CPU · **DB** integration with real SQLite and `tmp_path` · **P** platform-
conditional. None of these requires a model, a GPU or a network.

---

## 12. Persistent storage and application factory

### 12.1 Path resolution `[R]`

```
if NOEMA_STORE_DIR is set and non-empty:            → that path           (source: "env")
elif sys.platform == "win32":                        → %LOCALAPPDATA%\NOEMA (source: "default")
     if LOCALAPPDATA missing                        → FAIL: StoreDirUnavailable
elif sys.platform == "darwin":                       → ~/Library/Application Support/NOEMA
else:  XDG_DATA_HOME if set and non-empty            → $XDG_DATA_HOME/noema
       else                                          → ~/.local/share/noema
```

Rules:

* **No silent ephemeral fallback.** If the resolved directory cannot be created or is not writable,
  raise `StoreDirUnavailable` at startup with the path and the OS error. A product that quietly
  forgets everything in a temp directory is the bug this phase exists to fix. `[R]`
* **Lazy creation**: resolution is pure; the directory is created on first store open, not at import.
* **Health reporting** `[R]`: `/api/health` gains `store_dir` (absolute path),
  `store_dir_source` (`"env" | "default"`), `store_dir_created` (bool), and
  `store_dir_warnings` (array: `"onedrive_synced_path"` when the resolved path contains a
  `OneDrive`/`Dropbox`/`Google Drive` path segment — a warning, never a refusal; §22).
* `migration` object in health `[R]`: `{state, source, destination, completed_at, counts, reason}` —
  read from the persistent record or computed at startup. Additive; no existing key changes.
* **Test isolation** `[R]`: every test must set `NOEMA_STORE_DIR` (or pass `store_dir=`) to a
  `tmp_path`. A dedicated test (§20.5) proves that importing the app and running the CPU suite create
  nothing under `$HOME`.

### 12.2 Application factory `[R]`

* Keep `create_app(store_dir: str | None = None) -> FastAPI` as the single constructor.
* **Remove the module-level `app = create_app()`**, or replace it with a lazily-evaluated attribute
  only if C-2 shows a documented entry point that requires `api.app:app`. Removing it must be
  accompanied by updating **every** documented invocation (README, frontend guide, scripts, test
  harness) in the same task — a half-updated entry-point set is a broken product.
* Startup/shutdown: any resource acquisition (store open, checkpoint store, migration) happens
  inside the factory or a lifespan handler — never at import.
* The factory must remain callable multiple times in one process (tests do this today).

### 12.3 Known call-site facts and the edits they force `[A-repo]`

| Fact | Consequence |
|---|---|
| `api/app.py:597` ends with `app = create_app()` | import creates a store today; with the new default it would create the user's data directory |
| `tests/integration/test_coverage_consistency.py:134,167` call `create_app()` with no directory | both must pass `tmp_path` **before** the default changes (C-3) |
| `README.md:126` documents `python3 -m uvicorn api.app:create_app --factory` | already factory-shaped — preferred form |
| `docs/FRONTEND_GUIDE.md:54` documents `uvicorn api.app:app` | must be updated if the module-level app goes |
| `tests/browser/test_ui_browser.py:97` sets `NOEMA_STORE_DIR` | the browser suite is already isolated |
| Historical phase reports cite `api.app:app` | **do not rewrite historical reports** — they are evidence of what was true then; only current guides change |

### 12.4 Investigations required for §12

| ID | Question | Evidence | If contradicted |
|---|---|---|---|
| **C-16** | Is `web/static_server.py` or any other process importing `api.app`? | read the file; `grep -rn "api.app" --include=*.py .` | If yes, it must be migrated to the factory in T6a |
| **C-17** | Does anything rely on `create_app()` reading `NOEMA_*` env vars at call time (vs import time)? | `api/app.py:200-215` | If a caller mutates env after import and expects it to take effect, keep the read inside the factory |

---

## 13. Conversation data model

### 13.1 What a conversation is `[R]`

> A conversation is the set of Realities sharing a `conversation_id`. It exists iff at least one
> Reality with that id is stored. Branches, forks and continuations inherit the id from their parent
> at creation `[A-repo]` (`core/engine.py:216`), so the id is the single grouping key and no new
> source of truth is introduced.

Derived fields, all computed from the existing index:

| Field | Derivation |
|---|---|
| `reality_count` | `COUNT(*)` over the conversation |
| `first_created_at` | `MIN(created_at)` |
| `last_created_at` | `MAX(created_at)` |
| `root_reality_id` | the row with `parent_id IS NULL` and the lowest `(turn_index, created_at)`; if none exists (malformed) → `NULL` and a `warnings` entry, never an exception |
| `states` | `{state: count}` map — no interpretation |
| `hidden` | from `conversation_meta.hidden_at IS NOT NULL` |
| `title`, `title_source` | user title if present, else derived (§13.3) |

**Orphan and malformed rows** `[R]`: a row whose record file is missing is skipped from the list with
a `warnings` entry naming the id (the list must not 500 because one file was deleted by hand). A
conversation whose root cannot be identified still lists, with `root_reality_id: null`.

### 13.2 `conversation_meta` `[R]`

```sql
CREATE TABLE IF NOT EXISTS conversation_meta (
  conversation_id TEXT PRIMARY KEY,
  title           TEXT,              -- NULL = no user title
  title_set_at    REAL,
  hidden_at       REAL,              -- NULL = visible
  created_at      REAL NOT NULL      -- when this metadata row was first written
);
CREATE INDEX IF NOT EXISTS idx_meta_hidden ON conversation_meta(hidden_at);
```

Review of v1's proposal (the brief asked for this explicitly):

| Concern | Resolution |
|---|---|
| Primary key | `conversation_id` — the same key used by `realities`. No surrogate id. |
| Unique constraints | PK is sufficient; one row per conversation. |
| Foreign keys | **None.** A FK to `realities(conversation_id)` is impossible (that column is not unique there) and a FK to a separate conversations table would make conversation existence a second source of truth. Referential integrity is maintained by the rule "metadata may exist without realities; a list row requires realities" — enforced in the query (`INNER JOIN` semantics, i.e. drive from `realities`), and tested. |
| Indexing | `idx_meta_hidden` for the exclude-hidden filter; the join is on a PK. |
| Races (create) | `INSERT … ON CONFLICT(conversation_id) DO NOTHING` — two concurrent creates converge. |
| Races (rename) | Last write wins (the product has one user); the route is a single `UPDATE … SET title=?, title_set_at=?`. A test asserts a rename never mutates a Reality record. |
| Races (hide) | `UPDATE … SET hidden_at=? WHERE conversation_id=? AND hidden_at IS NULL` — idempotent; the row count tells the route whether it changed anything. |
| Missing metadata | Every row is optional; a conversation with no metadata row is visible and derives its title. |
| Migration | The table is created by `CREATE TABLE IF NOT EXISTS` at store open. No version table exists today `[A-repo]`, so none is introduced; the schema-version question is C-18. |
| Backward compatibility | An older build opening this store ignores the table (it queries `realities` only). **Verified by construction**, and tested by opening a T2-era store with a store object built from the pre-T2 code path (a fixture, not a second copy of the code). |

Transaction boundaries `[R]`: each mutating route performs exactly one statement in autocommit mode
and returns after `commit()`; there is no multi-statement transaction in this phase, so there is no
partial-commit window.

### 13.3 Title derivation `[R]`

* **Input**: `content.prompt_token_ids` of the conversation's root Reality (the ids the model saw),
  decoded through the live adapter's `decode`.
* This mirrors the repository's own rule that text is derived and ids are authoritative
  `[A-repo]` (`core/reality/model.py:14`; `core/engine.py:580` derives `text` the same way).
* **Normalisation**: decode → take the first line (`splitlines()[0]`) → collapse internal whitespace
  runs to a single space → strip → truncate to 72 characters on a codepoint boundary (`str` slicing is
  codepoint-safe in Python; the test asserts no replacement char and no split surrogate) → append `…`
  only if truncated.
* **Empty result** (empty prompt, whitespace-only): `"Untitled conversation · N realities"`,
  `title_source: "derived_fallback"`.
* **Decode failure** (adapter raises, ids missing, no adapter loaded): `"Untitled conversation · N
  realities"`, `title_source: "unavailable"`, plus a `warnings` entry on that row. **The list never
  500s because a tokenizer is missing.**
* **Legacy records with no `prompt_token_ids`** (schema older than the recorded field): treated as
  `unavailable` — never reconstructed from the generated `text`.
* **Never** derived from `content.text`: `text` is `decode(generated_ids)` `[A-repo]`
  (`core/engine.py:580`), i.e. the model's answer, not the user's prompt. A test asserts the two
  differ and that the title matches the prompt.
* **Persistence**: derived titles are **not stored** (no cache table, no write on read). Recomputing
  per list request is bounded by `limit` (≤ 200 decodes). Measured in T4's acceptance.
* **User titles win permanently**: if `title_source == "user"`, derivation is not consulted. Rename
  sets `title_set_at`; nothing in the system can clear a user title except another rename. A test
  asserts a second list call after a rename still returns the user title with an intervening
  decode failure.

### 13.4 Investigations required for §13

| ID | Question | Evidence | If contradicted |
|---|---|---|---|
| **C-18** | Does the store have any schema/version marker today? | `store/reality_store.py`; `grep -rn "schema_version" store/ core/` | If a version table exists, `conversation_meta` must be registered in it and the migration must bump it |
| **C-19** | Do `prompt_token_ids` exist for *all* stored Realities in the user's data, or only for post-1.2 ones? | the store's `realities/*.json` | Determines how often `title_source: "unavailable"` appears; if common, T3's fallback copy matters more |

---

## 14. API contracts

### 14.1 Conventions `[A-repo]` + `[R]`

* Path prefix `/api/` — the shipped surface, not `docs/API_AND_WEBSOCKET_SPEC.md`'s `/v1/…`
  proposal. Contract tests continue the API-n numbering: **API-10 … API-17**.
* Errors are FastAPI `HTTPException(detail={"code": …, "detail": …, …})`, the existing pattern
  `[A-repo]` (e.g. `api/app.py:475-495`).
* Additive-only changes to existing routes: `/api/health` gains keys; nothing is renamed or removed.

### 14.2 `GET /api/conversations`

Query: `limit` (int, 1…200, default 50), `cursor` (opaque string, optional).
Response `200`:

```json
{
  "conversations": [
    {"conversation_id": "conv-…", "title": "Explain cache reuse …", "title_source": "derived",
     "reality_count": 6, "first_created_at": 1712345678.1, "last_created_at": 1712345999.2,
     "root_reality_id": "r-…", "states": {"completed": 6}, "hidden": false}
  ],
  "count": 1,
  "next_cursor": null,
  "warnings": []
}
```

* Ordering: `last_created_at DESC, conversation_id DESC` — a stable total order, so pagination cannot
  duplicate or skip a row while data is unchanged.
* Pagination: keyset, not offset. `cursor = base64(json({"t": last_created_at, "c": conversation_id}))`;
  invalid cursor → `422 INVALID_CURSOR`. A conversation whose activity changes between pages moves to
  the front; this is stated in the docs rather than hidden.
* Hidden conversations excluded unless `include_hidden=true` — see §14.7.
* `limit > 200` → `422 LIMIT_TOO_LARGE`; `limit < 1` → `422` (FastAPI validation).
* Cost: one aggregate query + `limit` decodes; measured in T4.

### 14.3 `GET /api/conversations/{conversation_id}`

`200` with one object of the same shape (plus `hidden`), `404 CONVERSATION_NOT_FOUND` when no Reality
shares the id. **A hidden conversation returns 200 with `"hidden": true`** — hidden ≠ nonexistent
(D-1).

### 14.4 `POST /api/conversations/{conversation_id}/title`

Body `{"title": "…"}` (string, stripped, 1…120 chars).
`200 {"conversation_id", "title", "title_source": "user"}` · `422 TITLE_INVALID` · `404 CONVERSATION_NOT_FOUND`.
Idempotent (setting the same title twice is 200 both times). One `UPDATE`; no Reality touched.

### 14.5 `DELETE /api/conversations/{conversation_id}`

Hide. `200 {"conversation_id", "hidden": true, "hidden_at": 1.7e9, "records_retained": true,
"reality_count": 6}` · `404`. Idempotent: deleting twice returns 200 with the original `hidden_at`.
**No record is removed; the response says so explicitly.**

### 14.6 `POST /api/conversations/{conversation_id}/unhide`

The minimal reversibility D-1 allows, needed so a mis-hide cannot strand data:
`200 {"conversation_id", "hidden": false}` · `404`. No panel affordance (`[R]`, §15.4 keeps it to
the deep-link notice).

### 14.7 Hidden-resource policy `[R]`

| Surface | Hidden conversation |
|---|---|
| `GET /api/conversations` | excluded by default; included with `include_hidden=true` (used only by the export tooling and tests) |
| `GET /api/conversations/{id}` | 200 with `hidden: true` |
| `POST .../title`, `POST .../unhide` | allowed (explicit id = explicit intent) |
| `GET .../export` | allowed; the bundle records `hidden: true` |
| `GET /api/conversation/{id}`, `/api/graph/{id}`, replay | **unchanged behaviour** — hiding is a listing concern, and changing existing routes would be a scope expansion |
| `DELETE` twice | 200 both times |

### 14.8 `GET /api/conversations/{conversation_id}/export`

```json
{
  "export_version": 1,
  "exported_at": 1.7e9,
  "tool": {"name": "noema", "version": "<from /api/health build field if present, else null>"},
  "conversation": {"conversation_id", "title", "title_source", "hidden", "reality_count",
                   "first_created_at", "last_created_at", "root_reality_id"},
  "realities": [ /* Reality.as_dict() exactly as stored, unmodified */ ],
  "relationships": [{"parent_id", "child_id", "relation", "fork_at_token", "turn_index"}],
  "warnings": []
}
```

* **Exactly one conversation.** A test asserts no reality from another conversation appears, and that
  the serialised body does not contain the store's absolute path (the documents carry none
  `[A-repo]`, and this is asserted rather than assumed).
* Deterministic: `json.dumps(..., sort_keys=True)`, realities ordered by `(turn_index, created_at,
  reality_id)`.
* Includes token provenance (`content.prompt_token_ids`, `content.token_ids`,
  `content.prompt_ids_digest`) because export without ids would be a transcript, not a record.
* No secrets, no environment variables, no absolute paths, no runtime handles (`cache_handle` is not
  serialised `[A-repo]`).
* `404 CONVERSATION_NOT_FOUND` for unknown ids.
* Unreadable records: listed in `warnings`, skipped, and the export still returns 200 — a partial
  export that says it is partial is better than a 500.

### 14.9 `/api/health` additions

```json
{"store_dir": "/home/u/.local/share/noema", "store_dir_source": "default",
 "store_dir_created": true, "store_dir_warnings": [],
 "migration": {"state": "completed", "source": "/tmp/noema-store", "destination": "…",
               "completed_at": 1.7e9, "reason": null,
               "counts": {"realities": 42, "files_copied": 42, "orphans": 0}}}
```

Existing keys are untouched (C-8 gates this).

### 14.10 Retry and attempt routes

`POST /api/attempts/{attempt_id}/retry` (§9.5) and `GET /api/reality/{reality_id}/attempt` (§9.6).
Status codes are enumerated in §9.5; no new codes are invented beyond the listed set.

---

## 15. Frontend and UX specification

### 15.1 Design language `[A]`

Near-black ground, vermilion/copper accents, mono for measured data, serif for prose. **No new
palette, no new component library, no redesign.** New surfaces reuse existing tokens and classes.

### 15.2 Panel structure `[R]`

* Trigger: the rail's existing bottom control (`Shell.tsx:48-56`) keeps its current action (new
  conversation) and gains a long-press/menu? **No** — a second affordance is needed. Decision: the
  rail gains **one** additional button directly above the existing one, labelled
  `aria-label="Conversations"`, with a `list` icon from the existing `components/icons.tsx` set. The
  open-conversation behaviour of the existing "+" is unchanged.
* Panel: a popover anchored to the rail, `role="dialog"`, `aria-label="Conversations"`,
  `aria-modal="false"` (it does not block the workspace).
* Rows: title (truncated with CSS `text-overflow: ellipsis`, full text in `title`), Reality count,
  relative last-activity, active marker (`aria-current="true"`).
* Footer: `New conversation` and a single line of context: *"Stored locally at &lt;store_dir&gt;"*
  (from `/api/health`, truncated in the middle if long).
* Actions per row (visible on hover **and** reachable by keyboard): open, rename, hide.

### 15.3 States `[R]`

| State | Rendering |
|---|---|
| Loading | three skeleton rows, `aria-busy="true"` on the list |
| Empty | *"No conversations yet. Your first generation will appear here."* — no fake rows |
| Error | the `ApiError`'s message verbatim + a `Retry` that re-issues the list request (this retry is about the *list request*, not generation — different label from the card action: "Reload list") |
| Long title | ellipsis in the row, full title in `title` and in the rename input |
| Large list | pagination via `next_cursor`; the panel loads the first 50 and appends on scroll-end (or a "Load more" button — deterministic and testable; **choose the button**, it is testable without scroll physics) |
| Hidden conversation reached by URL | the workspace shows the conversation plus a one-line notice: *"This conversation is hidden. It is not in your list."* + `Unhide` |

### 15.4 Relative time `[R]`

`Intl.RelativeTimeFormat` with thresholds: < 60 s "just now"; < 60 min "N min ago"; < 24 h "N h ago";
< 7 d "N d ago"; else an absolute `YYYY-MM-DD` in the user's locale. **Invalid or non-finite
timestamps render `—`**, never "Invalid Date" and never a fabricated time. A unit test covers the
formatter; a browser test covers the `—` case with a fixture.

### 15.5 Reality card actions `[R]`

| Condition | Rendering |
|---|---|
| `retryable: true` | **Retry** button; on click, pending spinner + `aria-busy`; on success a new card appears and the original stays; on failure the endpoint's code is shown verbatim |
| `retryable: false` | **Retry** rendered `disabled` with `title`/`aria-describedby` explaining the fixed copy for the reason: not recorded → *"This run predates recorded attempts, so it cannot be retried exactly. Re-issue it from the composer."*; already retried → *"Already retried — see the new Reality."* (links to the child); parent missing/changed → *"The parent this run continued from no longer matches."*; identity mismatch → *"The model or tokenizer has changed since this run."*; not failed → not applicable (no button) |
| `cache_mode == "reused"` and the verify preconditions hold | **Verify reuse** enabled |
| otherwise | **Verify reuse** disabled with the endpoint's own reason shown on hover/`aria-describedby` |
| Verify running | pending chip "verifying…"; duplicate clicks blocked by a state flag *and* by the server's cost model |
| Verify result | chip per §10.2 + numbers; `caveat` shown verbatim; **no link to `clean_reality_id`** |

The original failed Reality stays rendered throughout, with its own recorded failure text
(invariant 12's card-content rule applies to failed runs too).

### 15.6 Accessibility `[R]`

* Roving `tabindex` inside the list: one row is `tabindex="0"`, others `-1`; `↑`/`↓` move focus,
  `Enter` opens, `r` starts rename, `Delete` starts hide-confirm (with a confirm step that is
  focus-managed), `Escape` closes and returns focus to the trigger.
* Focus is **never lost**: closing the panel restores focus to the trigger; a rename cancel returns
  focus to that row; a hide returns focus to the next row or the trigger.
* Visible focus ring (existing token).
* All icon-only buttons have `aria-label`.
* The list is `role="list"` with `role="listitem"` children; counts use `aria-label` sentences
  ("6 realities"), not bare numbers.
* Live region (`aria-live="polite"`) announces: conversation opened, title renamed, conversation
  hidden.

### 15.7 Responsive `[R]`

At ≤ 480 px the popover becomes a full-height sheet from the left, 88 % width max 360 px, with the
same keyboard contract; **no horizontal overflow at 390 px** (existing test target `[A]`). Titles
wrap to at most two lines in sheet mode instead of ellipsis.

### 15.8 Investigations required for §15

| ID | Question | Evidence | If contradicted |
|---|---|---|---|
| **C-20** | Which icon components exist in `components/icons.tsx`, and is there a list icon? | read the file | If none fits, add a minimal inline SVG in the existing style — report it as an addition |
| **C-21** | Do any CSS transitions exist and does the codebase respect `prefers-reduced-motion`? | `grep -rn "prefers-reduced-motion" web/src/styles` | If not, the panel's open animation must be instant-by-default or guarded — do not add motion the codebase does not use |
| **C-22** | Does the browser suite have a fixture that can pre-seed a store before starting the server? | `tests/browser/test_ui_browser.py:80-110` | If not, T9b's seeding needs a small fixture addition — report it, keep it in test code only |

---

## 16. Navigation and deep-link specification

### 16.1 Precedence `[R]`

| Order | Source | Rule |
|---|---|---|
| 1 | URL hash `#/c/<id>` | wins **if** the id resolves to at least one stored Reality |
| 2 | `sessionStorage["noema.session.v1"].conversationId` | used only if it resolves in the store |
| 3 | new id | generated client-side; nothing is persisted server-side until the first generation |

A hash that points at an unknown id must **not** create it, must **not** silently navigate to another
conversation, and must **not** be rewritten to something else before the user sees why: the workspace
shows the current (or empty) state plus the notice *"Conversation `<id>` is not in this store"* with a
dismiss action. The hash is normalised to `#/c/<current id>` only after the notice is dismissed.

### 16.2 History behaviour `[R]`

| Action | History |
|---|---|
| Open a conversation from the panel | `pushState` (Back returns to the previous conversation) |
| New conversation | `pushState` |
| Rename / hide | no history entry |
| Automatic hash normalisation after an invalid id | `replaceState` |
| Workspace mode change (Chat/Explore/Graph/Compare) | **no history entry** — modes stay out of the URL in this phase (adding them is §30) |

`popstate`/`hashchange` applies the hash; if it names an unknown id, the notice appears and the
current conversation stays. Back/Forward must never leave the UI in a state where the rendered
conversation differs from the hash — asserted by test.

### 16.3 Persistence of the selection `[R]`

`sessionStorage` continues to hold `{conversationId, graphStyle, selectedId, config}` and is written
exactly as today `[A-repo]`; the hash is authoritative only at boot. The two cannot disagree after
boot because every switch writes both.

### 16.4 Investigations required for §16

| ID | Question | Evidence | If contradicted |
|---|---|---|---|
| **C-23** | Does the static server serve unknown paths so a hard reload of `/#/c/x` yields `index.html`? | `web/static_server.py` | If a hash is somehow routed server-side, the path must be permitted — report |
| **C-24** | Does the store's boot effect (`store.tsx:349-384`) already re-fetch on `conversationId` change? | read the effect | If not, switching needs an explicit reload trigger |

---

## 17. Protected invariant traceability matrix

Reproducing the repository's canonical 17 (from `docs/engineering/NOEMA_PLANNING_RULES.md` §3
`[A]`), with this phase's mapping. **No invariant is weakened.**

| # | Invariant (as stated in NOEMA's rules) | Affected tasks | Implementation protection | Required tests |
|---|---|---|---|---|
| 1 | Exact-token continuation (a continuation runs on the parent's exact ids) | T9a | Retry reuses `core.continuation.resolve`; `new_text=""`; ids come from the attempt record | retry-after-restart re-runs identical ids; `test_continuation_contract.py` untouched |
| 2 | Server-owned parent token history | T3, T9a, T9b | Titles decode server-stored ids; retry never accepts client text; UI sends no prompt on retry | title ≠ generated text; retry request body has no `prompt` field |
| 3 | Branch isolation (a fork never mutates its parent) | T9a, T5 | Retry names one parent id; hide/rename never touch a record | original failed record byte-identical after retry; `test_forking_never_mutates_the_parent` untouched |
| 4 | Checkpoint restoration (verified before bytes are touched) | T9b, T6c | Verify calls the existing endpoint (which refuses rather than guesses); migration copies artifacts and validates the index | verify refusal cases; migration test #6 |
| 5 | Cache correctness (reuse is behaviour-preserving or refused) | T9b | **No new cache control is added**; Verify only observes | assertion that no config field was added; compiler tests untouched |
| 6 | Reality ancestry | T1, T5 | `root_reality_id` derived from the same `parent_id` index the graph uses; export relationships derived from `parent_ids` | derived root equals the graph's root for the same conversation; export edges equal stored `parent_ids` |
| 7 | Runtime transparency (the UI reports what the runtime actually did) | T6b, T9b | `/api/health` reports the real path/source/migration state; Verify shows the endpoint's own `caveat` and never claims more | health reflects `NOEMA_STORE_DIR` when set; UI shows caveat when present |
| 8 | Replayability | T5 | Export contains the stored documents unmodified | export `realities[i] == store.get(id).as_dict()` |
| 9 | Deterministic decision fallback | — | untouched | existing decision tests untouched |
| 10 | LAYA disabled by default | — (explicitly) | no import, no route, no dependency | `test_laya_adapter.py` untouched; grep asserts no new LAYA references |
| 11 | Six graph layouts over one Reality graph | T7, T8 | switching loads the same `GraphIndex`; no layout code touched | style switch after a conversation switch keeps node identity |
| 12 | Correct Chat and Explore card content | T7, T9b | cards gain actions, not text; failed cards keep their recorded text | `test_every_card_shows_its_own_recorded_text` untouched and passing |
| 13 | Forking after reload (no client-side prompt reconstruction) | T8, T9a | no prompt map is introduced; retry sends ids server-side | `test_a_fork_works_after_a_reload` untouched; grep asserts no new client prompt store |
| 14 | Correct continuation and fork relationships on the wire | T9a | retry preserves `relation` from the record | `test_a_continuation_is_recorded_as_a_continuation` untouched; retry relation test |
| 15 | Accurate Compare rendering | — | untouched | existing compare tests untouched |
| 16 | Transparent steering behaviour (α, range, direction, disclosure) | T3, T9b | titles/actions introduce no steering claim; Verify's refusal prevents a wrong-config comparison | no new control; verify refusal test |
| 17 | Keyboard accessibility | T7, T8 | roving tabindex, Escape/arrows/Enter, focus restoration | browser a11y tests (§20.3) |

Supplementary guarantees named in the brief that are not rows of the 17 `[R]`:

| ID | Guarantee | Enforcement in this phase |
|---|---|---|
| S-1 | Parent token count validated on continuation | retry passes `expect_parent_token_count` recorded at request time |
| S-2 | Model/tokenizer/context compatibility checked | retry re-enters `continuation.resolve`; plus an explicit identity comparison (§9.5 step 4) |
| S-3 | Sibling histories never contaminate | retry names one `parent_reality_id`; no sibling lookup exists in the retry path |
| S-4 | Truncated parents remain continuable where supported | recorded ids are compared exactly; a truncated parent yields `RETRY_PARENT_CHANGED`, never a silent shrink |
| S-5 | Prefix-divergent requests rebuild rather than reuse incompatible cache | untouched — the compiler remains the only decision-maker (§10 rules out a cache knob) |
| S-6 | LAYA never touches tensors/handles/secrets/tool execution | untouched — §4.2 excludes LAYA entirely; a grep assertion is added to T11 |

---

## 18. Task breakdown T1–T11

Each task states its objective, files, prerequisites, requirements, acceptance, tests, risks,
invariants, rollback, and the evidence the completion report must contain. "Locate first" means the
exact file is not established by v1 or by this review and **must be found before editing**.

### T1 — Read-side conversation aggregation *(v1 T1, retained)*

* **Purpose:** a store can say what conversations it holds, from the index it already has.
* **Files:** `store/reality_store.py` (add `conversations(limit, cursor, include_hidden)` and
  `summary(conversation_id)`; add a `ConversationRow` dataclass). **Locate first** whether a
  dataclass module already exists to host it.
* **Inspect first:** `store/reality_store.py:58-175`; the existing `conversation()` implementation.
* **Requirements:** one aggregate query (no N+1); keyset ordering `(last_created_at DESC,
  conversation_id DESC)`; hidden exclusion via `conversation_meta` **when the table exists**
  (T1 ships before T2 — the query must tolerate its absence; T2 flips it on and that flip is a
  listed change, not a surprise); rows whose file is missing are skipped with a warning;
  `root_reality_id` derivation of §13.1.
* **Deps:** none.
* **Acceptance:** 9 unit tests pass (empty store; three realities in one conversation → count 3; fork
  and continuation grouped once; ordering by last activity; `limit`; cursor round-trip; missing-file
  row skipped with warning; 500-conversation store lists in **< 50 ms** measured with
  `time.perf_counter`, number recorded in the report).
* **Tests:** D.
* **Risk:** SQL drift from the schema; mitigated by reading the schema in the same file.
* **Invariants:** 6.
* **Rollback:** delete the added methods; nothing depends on them yet.
* **Evidence:** the 9 test names + the measured latency + the exact SQL.

### T2 — `conversation_meta` *(v1 T2, retained, tightened)*

* **Purpose:** the single mutable conversation surface.
* **Files:** new `store/conversations.py`; `store/reality_store.py` (create the table at open); new
  `tests/unit/test_conversation_meta.py`.
* **Inspect first:** how the store opens/creates its schema; whether a schema-version marker exists
  (C-18).
* **Requirements:** DDL of §13.2; `set_title`, `get_meta`, `hide`, `unhide`, `hidden_ids`;
  `INSERT … ON CONFLICT DO NOTHING`; idempotent hide via `WHERE hidden_at IS NULL`; **no import of
  `core.engine`, `adapters`, or `RealityStore` from this module**; validation 1–120 chars after
  `strip()`.
* **Deps:** T1 (shares the connection and the query path).
* **Acceptance:** 11 tests (round-trip rename; rename of an id with no realities creates no list row;
  hide idempotent; unhide; `hidden_ids` excludes from the list; concurrent create converges;
  concurrent rename last-writer-wins with no exception; a pre-T2 store opens and lists; the
  architecture assertion; title validation rejects empty/oversize; metadata survives reopen).
* **Tests:** D.
* **Risk:** a second source of truth for conversation existence — mitigated by the drive-from-`realities`
  rule and its test.
* **Invariants:** 3 (no record write path).
* **Rollback:** drop the module and the DDL; the table is additive and inert.
* **Evidence:** DDL, test names, the architecture assertion's location.

### T3 — Server-derived titles *(v1 T3, retained)*

* **Purpose:** honest titles with no client text and no schema change.
* **Files:** `store/conversations.py` (or a small `store/titles.py` — decide once, report which);
  new `tests/unit/test_conversation_titles.py`.
* **Inspect first:** the adapter interface (`decode` semantics; behaviour on empty input); the
  `content` block of a stored document (C-19).
* **Requirements:** §13.3 in full.
* **Deps:** T1 (needs the root row).
* **Acceptance:** 10 tests — title equals the decoded prompt prefix (round-trip through the stub
  adapter, asserting ids→text); truncation ≤ 72 + `…`; first line only; multi-byte truncation does not
  split a codepoint; empty prompt falls back; missing ids fall back; raising adapter falls back;
  no-adapter falls back; **title ≠ `content.text`**; user title wins over a failing derivation.
* **Tests:** D.
* **Risk:** a tokenizer-dependent test that only passes on the stub — mitigated by asserting a
  *property* (decoded prefix), not a literal string.
* **Invariants:** 2.
* **Rollback:** titles fall back to §13.3's fallback string; nothing else depends on the derivation.
* **Evidence:** the property assertion, the fallback matrix, a sample of three real titles from the
  fixture store.

### T4 — `GET /api/conversations` *(v1 T4, retained)*

* **Purpose:** the list, over the wire.
* **Files:** `api/app.py`; `web/src/lib/api.ts`; `web/src/types/api.ts`; new
  `tests/api/test_conversations_api.py`.
* **Inspect first:** the existing route style, error envelope, and `TestClient` fixture
  (`tests/api/test_api_contract.py:14-20`).
* **Requirements:** §14.2 exactly, including the cursor and the `warnings` array.
* **Deps:** T1, T2, T3.
* **Acceptance:** 7 API tests (a conversation created through `/api/branch` appears with the right
  count; two conversations order correctly; `limit=1` + cursor returns the second; `limit=201` → 422;
  invalid cursor → 422; 500-conversation store answers in **< 250 ms** measured; the response contains
  no field derived from a request body).
* **Tests:** D.
* **Risk:** latency creep; measured, with the ceiling in the acceptance criterion.
* **Invariants:** 2, 6.
* **Rollback:** route removal; the client function is additive.
* **Evidence:** test names, measured latency, one captured response body.

### T5 — Detail, rename, hide/unhide, export *(v1 T5, retained, extended with unhide)*

* **Files:** `api/app.py`; `web/src/lib/api.ts`; `tests/api/test_conversations_api.py`.
* **Requirements:** §14.3–§14.8.
* **Deps:** T2, T4.
* **Acceptance:** 12 API tests (detail 200/404; hidden detail returns `hidden: true`; rename then list
  shows `title_source: user`; rename unknown → 404; hide removes from the list, keeps
  `/api/conversation/{id}`; hide twice → 200; unhide restores; export contains exactly one
  conversation's realities; export documents equal stored documents; export has no absolute path;
  export of unknown → 404; a rename leaves every record byte-identical).
* **Tests:** D.
* **Risk:** export leaking — asserted against a two-conversation fixture.
* **Invariants:** 3, 8.
* **Rollback:** remove routes; no data change was made.
* **Evidence:** the two-conversation leak test, a sample export (redacted), test names.

### T6a — Application factory and entry points *(derived from v1 T6)*

* **Purpose:** no import-time filesystem side effect, before anything changes the default path.
* **Files:** `api/app.py` (factory + removal of the module-level app); **every entry point found in
  C-2**; `tests/integration/test_coverage_consistency.py:134,167` (C-3) and any other bare
  `create_app()` call.
* **Inspect first:** C-2, C-3, C-16, C-17.
* **Requirements:** factory-only construction; lifecycle handled inside the factory/lifespan; every
  documented command updated in the same commit; historical phase reports **not** rewritten.
* **Deps:** none (must precede T6b).
* **Acceptance:** a subprocess test asserts `python -c "import api.app"` creates **nothing** (run with
  `HOME`/`XDG_DATA_HOME`/`NOEMA_STORE_DIR` pointed at an empty temp dir; assert it stays empty); the
  CPU suite passes with `NOEMA_STORE_DIR` unset and no directory appears under the temp `HOME`;
  every documented run command in current guides executes successfully (listed in the report).
* **Tests:** D + one P (path semantics).
* **Risk:** breaking a documented start path — mitigated by the inventory + running each command.
* **Invariants:** 7 (transparency of what the process actually did).
* **Rollback:** restore the module-level app; nothing else changed.
* **Evidence:** the inventory table (command → file:line → new form → executed?), the subprocess test.

### T6b — Store location resolution and health reporting *(derived from v1 T6)*

* **Files:** new `store/locations.py`; `api/app.py` (health additions, factory wiring); new
  `tests/unit/test_store_locations.py`.
* **Requirements:** §12.1 in full, including `StoreDirUnavailable` and `store_dir_warnings`.
* **Deps:** T6a.
* **Acceptance:** 9 tests (Linux with/without `XDG_DATA_HOME`; macOS; Windows with/without
  `LOCALAPPDATA`; `NOEMA_STORE_DIR` overrides all; an unwritable directory raises
  `StoreDirUnavailable` and does **not** fall back; health reports `env` vs `default`; the OneDrive
  warning appears for a path containing `OneDrive`; resolution performs no I/O).
* **Tests:** D + P (4 platform-path cases).
* **Risk:** the Windows branch untestable on Linux — mitigated by injecting `sys.platform` and the
  environment rather than calling `os.environ` directly.
* **Invariants:** 7.
* **Rollback:** revert to `/tmp` default; the health keys become `null`.
* **Evidence:** the 9 test names, the resolved path on this host, the health payload.

### T6c — Legacy migration *(derived from v1 T6)*

* **Files:** `store/locations.py` (migration module — or a sibling `store/migration.py`, decided once
  and reported); startup wiring; new `tests/integration/test_store_migration.py`.
* **Requirements:** §11 in full — discovery, locking, backup-API snapshot, ordered copy, consistency
  check, integrity gate, atomic promotion, state machine, persistent `migration.json`.
* **Deps:** T6a, T6b. **Must not be parallelised with T6a/T6b** (startup-path consistency risk).
* **Acceptance:** the 20-row matrix of §11.9 passes at its stated tier; source files are byte-identical
  before/after (hashes compared in the test); a WAL source with committed data imports completely
  (test #4 is the v1-failure regression test); `migration.json` is present and `completed` in the
  destination; no state other than `completed` ever presents as success.
* **Tests:** D + DB, one P (Windows lock semantics).
* **Risk:** the largest risk surface in the phase — see §23.
* **Invariants:** 4, 7.
* **Rollback:** the destination is a separate directory; delete it and set `NOEMA_STORE_DIR` to the
  legacy path to return exactly to the previous behaviour. **The source was never modified, so no
  rollback of data is needed.**
* **Evidence:** all 20 outcomes with the observed state, the source hash comparison, the measured
  migration duration for a fixture store of N realities.

### T7 — Conversations panel *(v1 T7, retained)*

* **Files:** new `web/src/components/ConversationsPanel.tsx`; `Shell.tsx`; `web/src/styles/app.css`;
  `web/src/state/store.tsx`; `tests/browser/test_ui_browser.py`.
* **Requirements:** §15.2–§15.7.
* **Deps:** T4, T5, T6b (health path shown in the footer).
* **Acceptance:** 8 browser tests (list renders a conversation created through the UI; switching
  replaces the card set and resets selection honestly; rename persists across reload; hide removes the
  row and the conversation stays reachable by URL; Escape closes and focus returns; arrows+Enter
  navigate; empty state; no horizontal overflow at 390 px) + 1 unit test for the relative-time
  formatter incl. `—`.
* **Tests:** B + D.
* **Risk:** focus flakiness — mitigated by asserting after explicit keys, never on timing.
* **Invariants:** 11, 12, 17.
* **Rollback:** remove the component and the rail button; no data change.
* **Evidence:** test names, screenshots at 1440×900 and 390 px, the focus assertions.

### T8 — Deep link and navigation precedence *(v1 T8, retained, extended)*

* **Files:** `web/src/state/store.tsx`, `web/src/App.tsx` (or a small `web/src/lib/navigation.ts` —
  report which).
* **Requirements:** §16 in full.
* **Deps:** T7 (shares the switch action), C-23, C-24.
* **Acceptance:** 5 browser tests (deep link loads the right conversation after a full load; the hash
  beats a stale `sessionStorage`; unknown id → notice, no navigation, no creation; back/forward
  restores the previous conversation; switching does not leave the hash and the render disagreeing).
* **Tests:** B.
* **Risk:** history spam / double entries — asserted by counting `history.length` deltas.
* **Invariants:** 13, 17.
* **Rollback:** ignore the hash; `sessionStorage` behaviour is unchanged.
* **Evidence:** test names, the precedence table as implemented, a captured history sequence.

### T9a — Durable attempt records and the retry route *(new; split from v1 T9)*

* **Files:** new `store/attempts.py`; `api/app.py` (attempt insert in `/api/branch`; retry route;
  `GET /api/reality/{id}/attempt`); new `tests/integration/test_retry.py`.
* **Inspect first:** §5.3's citations; C-11, C-12, C-13; `core/continuation.py::resolve` signature.
* **Requirements:** §9.3–§9.6 in full.
* **Deps:** none on the UI; **must land before T9b**.
* **Acceptance:** 13 integration tests — root failure retry; child continuation failure retry; retry
  after a **new store instance** (backend restart simulation); retry after a "browser reload" (no
  client state used — the test asserts the request body carries no prompt); truncated parent →
  `RETRY_PARENT_CHANGED`; missing parent → `RETRY_PARENT_MISSING`; tokenizer identity change →
  `RETRY_IDENTITY_MISMATCH`; changed config → a different `attempt_key`, so it is a *new attempt*, not
  a retry; duplicate submission → `409 DUPLICATE_REQUEST`; duplicate retry → `409 ALREADY_RETRIED`;
  failed generation persisted as a faulted Reality and **retried into a second Reality**; the original
  record is **byte-identical** afterwards; a **sibling's history is never used** (asserted by a
  fixture with two children of one parent and a retry of one); **exact parent token ids preserved**
  (asserted by comparing `prompt_ids` of the retry run with the record).
* **Tests:** D (the stub adapter reproduces deterministic failure via `FakeModel(contract_violation=True)`
  `[A-repo]` `adapters/fakemodel.py:131-135`). **No real-model test is added.**
* **Risks:** the retry path becoming a second continuation implementation — mitigated by routing
  through `core.continuation.resolve` (a test asserts a `ContinuationRefused` body is surfaced
  verbatim); attempt-table growth (one row per generation; documented, and a follow-up in §30).
* **Invariants:** 1, 2, 3, 6, 14; S-1, S-2, S-3, S-4.
* **Rollback:** drop the table and the route; `/api/branch` stops writing attempt rows (a one-line
  removal). No recorded Reality is affected.
* **Evidence:** the 13 test names, the byte-identity assertion, one exported attempt record.

### T9b — Verify semantics and card actions *(v1 T9, reduced to what can be truthful)*

* **Files:** `web/src/components/RealityCard.tsx`; `web/src/state/store.tsx`; `web/src/lib/api.ts`;
  `core/runtime/transparency.py::_config_from` **(one guard, subject to C-1)**;
  `tests/browser/test_ui_browser.py`; `tests/api/test_api_contract.py` (verify-refusal cases).
* **Requirements:** §10 in full, §15.5.
* **Deps:** T9a (the Retry half), T7 (card rendering context).
* **Acceptance:** 4 API tests (verify refuses on a non-reused run; verify refuses when specs were
  dropped after a reload — the C-1/C-15 fix; verify returns the endpoint's own payload unchanged
  when applicable; verify appends exactly one event and does not create a retrievable Reality) +
  5 browser tests (Retry enabled/disabled per reason with the exact copy; duplicate click blocked;
  Verify disabled with reason; Verify result renders chip + caveat; no link to `clean_reality_id`).
* **Tests:** D + B. **If C-1 shows frozen tests pin the old behaviour, the C-1 fix is dropped and the
  action is disabled for spec'd runs — reported, not improvised.**
* **Risks:** over-claiming in the UI — mitigated by the fixed chip vocabulary of §10.2 and a test that
  asserts the word "verified" never appears without the "reuse" qualifier.
* **Invariants:** 4, 5, 12, 16.
* **Rollback:** remove the two buttons; the endpoint is unchanged (or the guard is reverted).
* **Evidence:** the refusal cases, the chip vocabulary test, one captured verify response.

### T10 — Documentation and phase report *(v1 T10, retained, extended)*

* **Files:** `docs/PHASE_1_12_SESSION_AND_PERSISTENCE.md` (new); `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md`;
  `CHANGELOG.md`; `docs/FRONTEND_GUIDE.md`; `README.md` (store location + backup/restore); 
  `docs/API_AND_WEBSOCKET_SPEC.md` (**only** if the project's convention is to append the shipped
  routes — check first; do not rewrite the historical `/v1` proposal);
  `docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md` (W9/W10 re-classified **with evidence**);
  `docs/engineering/DECISIONS.md` (ADR for the attempt record and the metadata table, if the project
  records ADRs there — check).
* **Requirements:** every claimed number measured and reproducible; every re-classified matrix row
  cites its test; the report includes §28's sections.
* **Deps:** T1–T9b.
* **Acceptance:** `python verify_implementation.py` → 35/35; every changed matrix row has a citation;
  the roadmap marks 1.12 complete **only** if all acceptance criteria hold.
* **Risk:** documentation drift — mitigated by deriving numbers from run output only.
* **Rollback:** revert the docs commit.
* **Evidence:** the report itself.

### T11 — Gates, regression, Windows and status *(v1 T11, retained, extended)*

* **Files:** none (verification). One exception: a grep-based architecture assertion added to
  `tests/architecture/` (no LAYA references added; no `core → store.conversations` import).
* **Requirements:** §21 (before/after baseline), §22 (Windows matrix), §20 (tiers).
* **Deps:** all.
* **Acceptance:** `bash tools/ci_local.sh` → eight gates PASS; the frozen files list is unchanged
  (`git diff --stat` shows zero changes to `tests/unit/test_continuation_contract.py`,
  `tests/unit/test_checkpoint_contract.py`, `tests/property/test_compiler_properties.py`,
  `tests/integration/test_token_continuation.py`, `tests/unit/test_replayability_notes.py`,
  `tests/decision/**`); baselines unchanged (mypy 42, ruff 147 — **re-measured, not assumed**).
* **Risk:** a late discovery that a frozen test must change — that is a **stop**, not an edit.
* **Evidence:** gate output pasted verbatim, before/after counts, the frozen-file diff check.

---

## 19. Task dependency graph

```
        T1 ──► T2 ──► T3 ──┐
         │                 ├──► T4 ──► T5 ──┐
         └─────────────────┘                 ├──► T7 ──► T8
        T6a ──► T6b ─────────────────────────┤
                └──► T6c                    │
        T9a (backend retry) ────────────────┴──► T9b
                                                   │
                          T10 ◄────────────────────┘
                          T11 ◄── (gates re-run after every task; final run last)
```

* **Strictly sequential:** T6a → T6b → T6c (startup path; parallelising them is forbidden by the
  brief and by the risk of two changes to the same boot sequence landing inconsistently).
* **Sequential within the read track:** T1 → T2 → T3 → T4 → T5 (each consumes the previous).
* **Parallelisable:** the `T1…T5` read track and the `T6a…T6c` storage track touch disjoint files
  except `api/app.py`; if run in parallel by separate agents, `api/app.py` becomes a merge point and
  **that is the only permitted overlap**. Recommended: serialise anyway — one agent, one boot path.
* **T9a** is backend-only and can proceed in parallel with `T1…T5`; **T9b** cannot start before T9a.
* **T7/T8** must not begin before T4/T5, and T8 must not begin before T7.

---

## 20. Testing strategy

### 20.1 Tiers

| Tier | Meaning | Where it runs |
|---|---|---|
| **D** — deterministic CPU | no browser, no network, no model beyond the stub | gate A |
| **DB** — database integration | real SQLite in `tmp_path`, real file trees | gate A |
| **B** — browser | Playwright against a real server | gate B |
| **P** — platform-conditional | `pytest.mark.skipif` on `sys.platform` | gate A (skips honestly) |
| **W** — manual Windows checklist | requires the user's machine | **never in CI**; reported as run/not-run |
| **R** — real-model | excluded from this phase entirely | n/a |

**No test in this phase is tier R.** A passing CPU suite proves nothing about real-model behaviour and
this plan does not claim otherwise.

### 20.2 Counts (targets, not claims)

| Suite | New tests |
|---|---|
| Unit (T1 9, T2 11, T3 10, T6b 9, formatter 1) | 40 |
| DB integration (T6c 20, T9a 13) | 33 |
| API (T4 7, T5 12, T9b 4) | 23 |
| Browser (T7 8, T8 5, T9b 5) | 18 |
| Architecture assertions | 3 |
| **Total** | **117** |

### 20.3 Browser specifics

* Every test asserts after an explicit user action (key press, click), never on a timer.
* Focus assertions use `document.activeElement` identity, not CSS classes.
* Each panel test runs at 1440×900 and the overflow test at 390 px.
* The suite continues to skip cleanly when Playwright or the browser binary is unavailable `[A]`.

### 20.4 Retry and Verify acceptance tests (mandatory list from the brief, mapped)

| Required case | Test | Tier |
|---|---|---|
| Root failure retry | T9a-1 | D |
| Child continuation failure retry | T9a-2 | D |
| Retry after browser reload | T9a-3 (no client state in the request) | D |
| Retry after backend restart | T9a-4 (new store instance) | DB |
| Retry with a truncated parent | T9a-5 | DB |
| Retry with a missing parent | T9a-6 | DB |
| Retry with incompatible tokenizer metadata | T9a-7 | D |
| Retry with changed model configuration | T9a-9 (new attempt, not a retry) | D |
| Duplicate retry submission | T9a-11 | DB |
| Partial generation failure | T9a-12 (asserts `generated_ids == ()` on the failed record) | D |
| Failure to persist a retry attempt | T9a-13 (store write raises → 500, no generation) | D |
| Original failed record unchanged | T9a-10 (byte comparison) | DB |
| Sibling history never used | T9a-14 | DB |
| Exact parent token ids preserved | T9a-15 | DB |
| Valid provenance / missing provenance / legacy record | T9b-1, T9b-2 | D |
| Incompatible metadata / corrupt record | T9b-3 | D |
| Cache reuse success / rejection | T9b-4, T9b-5 | D |
| No unintended mutation | T9b-6 | D |

(The counts above fold into §20.2's totals; the report must reconcile them explicitly.)

### 20.5 Isolation and the no-side-effect test

A subprocess test (§T6a acceptance) is the only reliable proof that importing the app writes nothing.
It runs `python -c "import api.app"` with `HOME`, `XDG_DATA_HOME`, `LOCALAPPDATA` and
`NOEMA_STORE_DIR` pointed at an empty temp tree and asserts the tree is still empty afterwards.

### 20.6 Architecture assertions

1. `store/conversations.py` and `store/attempts.py` import no project module outside `store/` and the
   standard library.
2. Nothing under `core/` imports `store.conversations` or `store.attempts`.
3. No new LAYA reference appears (`grep -ri "laya" ` diff-limited to changed files).

### 20.7 Before/after baseline protocol

Before the first commit and after the last: run, capture verbatim, and paste into the report —

```
bash tools/ci_local.sh                     # eight gates, PASS A–H
python -m pytest tests --ignore=tests/real --ignore=tests/browser -q
python -m pytest tests/browser -q
python verify_implementation.py
ruff check .            # note the config used, as CI does
python tools/quality_baseline.py check     # if this is the repository's checker (confirm)
```

The v1 figures (§5.6) are the **reported** baseline. The report must show **re-measured** numbers
beside them and explain any difference. A decrease in any count is a stop.

---

## 21. CI and engineering quality gates

| Gate | Judged by | This phase's obligation |
|---|---|---|
| A — pytest (CPU) | `tools/ci_local.sh A` | +73 D/DB tests, +3 architecture assertions |
| B — pytest (browser) | gate B | +18 browser tests, no flake allowance |
| C — tsc | gate C | new types must type-check with no `any` escape hatches |
| D — build:single | gate D | must still emit `noema.js` **and** `noema.css` `[A]` |
| E — verify_implementation | gate E | 35/35 unchanged; the script is **not** edited |
| F — ruff | gate F | 0 new findings in shipped code; pinned `experiments/` count unchanged |
| G — mypy | gate G | pinned count unchanged (42 reported); **no `# type: ignore` added** to silence a new error — fix the type |
| H — coverage | gate H | executed floor unchanged; **new modules are measured, never excluded** |

**Prohibited:** deleting or weakening tests; adding skips to hide failures; excluding new code from
coverage; broad suppressions; editing frozen fixtures; changing CI configuration; lowering a floor.
Any of these is an automatic gate failure of this phase, not a judgement call.

---

## 22. Windows compatibility

The user develops and runs NOEMA on Windows. CI covers Linux only `[A-repo]` (§5.6), so Windows
coverage is a **manual checklist**, not a claim.

| Finding (from the prior portability audit) `[A]` | Where it bites Phase 1.12 | Mitigation in this phase |
|---|---|---|
| **F1** `os.replace` over an open destination fails with `WinError 32` | migration promotion (`os.replace(staging, dest)`), rename of a file a virus scanner or sync client holds | promotion renames a **directory**, not a file, and only when the destination does not exist; a failure is `FAILED:PROMOTION` with the OS error, never a partial promotion; **W-test required** |
| **F2** `os.fsync` maps to `_commit`; directory-entry durability is weaker | the claim "promotion is durable" | the plan claims *atomic visibility*, not *media durability*, on Windows; the docs say so |
| **F3** `/tmp/noema-store` is `\tmp\noema-store` on the current drive and usually needs elevation | this is exactly what T6b fixes | the default becomes `%LOCALAPPDATA%\NOEMA`; the legacy path remains a **read-only source** |
| **F4** OneDrive-synced directories retain handles and reintroduce F1 | a store under `OneDrive\Documents\…` | `store_dir_warnings: ["onedrive_synced_path"]` in health plus a documented recommendation; **never** a silent relocation |

Deterministic-on-Linux vs must-run-on-Windows:

| Test | Linux | Windows |
|---|---|---|
| Path resolution for the Windows branch | **D** (patched `sys.platform`/env) | same test runs, proving the real branch |
| Store opens at `%LOCALAPPDATA%\NOEMA` | **P** (skipif not win32) | **W** |
| Migration of a fixture store on NTFS | **DB** (equivalent logic) | **W** — confirms `os.replace` of a directory, and behaviour when a scanner holds a handle |
| `WinError 32` handling in promotion | **P** (simulated by patching `os.replace` to raise `PermissionError`) | **W** — the real error path |
| OneDrive warning | **D** (path string) | **W** — the real path |
| Lock file with `O_EXCL` | **D** | **W** — Windows `O_EXCL` semantics on a shared path |

**W-checklist (T11, reported as run/not-run, never assumed):**
1. `py -3 -c "import api.app"` leaves no new directory under `%LOCALAPPDATA%` or the CWD.
2. Start via the documented command; confirm health reports `store_dir_source: "default"` and the
   `LOCALAPPDATA` path.
3. With a fixture legacy store at `\tmp\noema-store`, confirm the migration completes, the source is
   unchanged, and health shows `state: "completed"`.
4. Hide/rename/export round-trip; restart; confirm all three survive.
5. Confirm no finding is claimed as fixed.

---

## 23. Risk register

Severity scale: **S1** data loss or a false claim about the product's core guarantees · **S2** broken
product path or a broken gate · **S3** degraded experience or added maintenance · **S4** cosmetic or
documentation. Likelihood: H/M/L.

| # | Risk | L | Impact | Sev | Detection | Mitigation | Recovery | Task |
|---|---|---|---|---|---|---|---|---|
| 1 | Retry cannot reconstruct the request safely | M | a retry run silently differs | **S1** | identity/parent/id comparisons at retry time | attempt record is the only source; explicit refusal codes; no reconstruction from records | action disabled with a reason | T9a |
| 2 | Retry uses the wrong parent | L | wrong history continued | **S1** | `parent_token_count` + resolver re-validation | one parent id per attempt; `core.continuation.resolve` re-run | refuse (`RETRY_PARENT_CHANGED`) | T9a |
| 3 | Retry mutates an immutable Reality | L | audit trail broken | **S1** | byte-comparison test | no write path exists; `put()` refuses re-write `[A-repo]` | revert the route | T9a |
| 4 | Verify claims more than it does | M | a false "verified" | **S1** | chip-vocabulary test; caveat presence | "Verify reuse" label; caveat always shown; disabled states | disable the action | T9b |
| 5 | Verify silently compares a different config | **H** (today, after any restart) | a wrong answer presented as evidence | **S1** | C-1/C-15 investigations | typed refusal instead of a silent default (§10.3) | disable for spec'd runs | T9b |
| 6 | Legacy WAL data omitted | M | committed rows lost | **S1** | migration test #4 | backup API, never a raw file copy | re-run from a fresh staging dir; source intact | T6c |
| 7 | Migration runs against an active writer → torn destination | M | corrupt import | **S1** | integrity + consistency gates; test #5 | snapshot via backup API; promote only after validation | discard staging; source intact | T6c |
| 8 | Migration interrupted | M | half-import mistaken for complete | **S1** | `migration.json` state machine; test #11 | staging + marker-inside-artefact + atomic rename | restart from scratch automatically | T6c |
| 9 | Two processes migrate simultaneously | L | interleaved writes | **S1** | test #17 | `O_EXCL` lock, never auto-broken | `LOCK_BUSY`, manual recovery documented | T6c |
| 10 | Destination already has data | M | overwrite | **S1** | tests #9/#10/#20 | never overwrite; `DEST_POPULATED` / `DEST_UNKNOWN_CONTENT` | none needed — nothing was touched | T6c |
| 11 | Destination partially populated by a previous version | L | mixed store | **S1** | `DEST_UNKNOWN_CONTENT` path | refuse; require a human | manual decision | T6c |
| 12 | SQLite integrity check fails | L | corrupt import | **S1** | gate 1 of §11.6 | no promotion | discard staging | T6c |
| 13 | Windows file locking (F1) breaks promotion | M | migration fails on Windows | **S2** | W-test | directory rename; typed failure; documented manual path | set `NOEMA_STORE_DIR` to the legacy path | T6c |
| 14 | OneDrive locking (F4) | M | repeated failures under a synced folder | **S2** | health warning | warning + documentation; never silent relocation | user moves the store | T6b/T6c |
| 15 | Persistent directory unavailable | L | startup failure | **S2** | `StoreDirUnavailable` | fail closed with the path and OS error; **no ephemeral fallback** | user sets `NOEMA_STORE_DIR` | T6b |
| 16 | Import creates a directory/DB | M (today) | writes to the user's home during tests | **S2** | subprocess test | factory-only; bare `create_app()` calls fixed first | revert T6a | T6a |
| 17 | Metadata races (create/rename/hide) | L | lost title / lost hide | **S3** | concurrency tests | `ON CONFLICT DO NOTHING`, idempotent hide, single-statement writes | none needed | T2 |
| 18 | List disagrees with Reality records | M | a row that opens nothing | **S2** | warnings on missing files | drive from `realities`; skip+report missing files | reload list | T1 |
| 19 | Hidden conversations leak into listings | M | user trust | **S2** | tests §14.7 | single filter location, tested per surface | fix the query | T2/T4 |
| 20 | Deep link conflicts with `sessionStorage` | M | wrong conversation opened | **S2** | precedence tests | one precedence table, one implementation point | ignore hash | T8 |
| 21 | Browser history inconsistent | M | Back goes nowhere | **S3** | history-delta assertions | push on user action, replace on correction | disable push | T8 |
| 22 | Export leaks another conversation | L | data leak | **S1** | two-conversation leak test | export scoped by id; relationship edges derived from that set only | remove the route | T5 |
| 23 | Graph/workspace navigation regresses | L | core product broken | **S2** | gates B + frozen tests | no change to load paths; frozen tests untouched | revert T7/T8 | T7/T8 |
| 24 | CI/coverage weakened to pass | L | the project's evidence rots | **S1** | gate comparison in the report | absolute prohibition (§21); frozen-file diff check | revert the offending commit | T11 |
| 25 | Attempt table grows unboundedly | H (long term) | store growth | **S3** | row count in the report | one row per generation, documented; retention is a §30 follow-up | out of scope here | T9a |
| 26 | `api/app.py` becomes a merge point | M | conflicting edits | **S3** | review | one agent; the file is the only shared surface (§19) | serialise the tasks | T4/T6a |

---

## 24. Rollback and recovery strategy

| Level | Action | Reversibility |
|---|---|---|
| **Task** | One commit per task; `git revert <sha>` | complete — the only schema change is additive |
| **Phase** | `git revert <first>..<last>` on the phase branch; `master` untouched | complete |
| **Storage default** | set `NOEMA_STORE_DIR=/tmp/noema-store` (or the legacy path) and the previous behaviour returns exactly | complete |
| **Migration** | delete the new destination directory; the legacy source is byte-identical and still authoritative | complete — **this is the point of the non-destructive design** |
| **Attempt records** | drop the table; `/api/branch` stops writing rows | complete; no Reality affected |
| **Metadata** | drop `conversation_meta`; titles revert to derived; hidden conversations reappear | complete |
| **Verify guard** | revert the one guard in `_config_from` | returns to today's (silently wrong) behaviour — recorded as a regression if reverted |
| **Data** | **no operation in this phase deletes or rewrites a Reality record, a checkpoint or an event** | n/a |

---

## 25. Acceptance criteria

Every row is a check someone can run. "Evidence" is what the completion report must contain.

### 25.1 Persistence

| # | Criterion | Evidence |
|---|---|---|
| P-1 | Conversations survive a backend restart (new process, same store) | test name + output |
| P-2 | Renamed titles survive a restart | test name |
| P-3 | Hidden state survives a restart | test name |
| P-4 | Reality relationships are unchanged by this phase | a pre/post export of the same fixture store, diffed empty |
| P-5 | The default store is platform-appropriate and reported by `/api/health` | the payload from the run |
| P-6 | `NOEMA_STORE_DIR` overrides, and health says `"env"` | test name + payload |

### 25.2 Migration

| # | Criterion | Evidence |
|---|---|---|
| M-1 | Import used a SQLite-consistent snapshot (backup API), not a file copy | the code path + test #4 (WAL with committed data) |
| M-2 | `integrity_check == ok` before promotion | test #13 and the success-path log |
| M-3 | The source is byte-identical afterwards | the hash comparison output |
| M-4 | Repeated startup is safe (`DEST_POPULATED`) | test #18 |
| M-5 | Interrupted migration recovers | test #11 |
| M-6 | Existing destination data is never overwritten | tests #9/#20 |
| M-7 | No state other than `completed` presents as success | tests #12–#16 |

### 25.3 Conversation management

List / open / create / rename / hide / unhide / export, each with an empty state and an error state —
API tests named in T4/T5, browser tests named in T7.

### 25.4 Navigation

Deep link works; refresh preserves the selection; back/forward works; hash outranks `sessionStorage`;
unknown ids produce a notice and no navigation; a hidden conversation reached by URL is explained and
unhideable. Tests named in T8.

### 25.5 Retry and Verify

| # | Criterion | Evidence |
|---|---|---|
| R-1 | Retry works after a reload and after a restart, using no client state | T9a-3, T9a-4 |
| R-2 | Retry preserves exact parent ids and re-validates through the continuation resolver | T9a-15 + the resolver's typed refusal surfaced |
| R-3 | The original failed Reality is byte-identical after a retry | T9a-10 |
| R-4 | Un-retryable cases are refused with a reason the UI renders | T9a-5/6/7/11 + T9b-1 |
| R-5 | Verify's label, chip vocabulary and caveat match the endpoint's real semantics | T9b-4/5 + the vocabulary test |
| R-6 | Verify never claims a cache-free provenance check it does not perform | the vocabulary test + §10.2 strings |

### 25.6 Quality

| # | Criterion | Evidence |
|---|---|---|
| Q-1 | Eight gates pass | `tools/ci_local.sh` output pasted |
| Q-2 | No frozen test changed | `git diff --stat` on the frozen list |
| Q-3 | Baselines unchanged (mypy 42, ruff 147 — re-measured) | the two commands' output |
| Q-4 | Coverage floors unchanged and new code measured | gate H output + the coverage table |
| Q-5 | Windows checklist executed or explicitly reported as not run | the checklist with each item's status |
| Q-6 | No weight downloaded, no dependency installed, no inference run | the command log in the report |

---

## 26. Definition of done

Phase 1.12 is **done** when §25 holds **and** all of the following are true. It is **not** done
because the app starts, a list renders, a table exists, or the migration ran once.

1. A reviewer who did not write the code can reproduce every claimed number from the report's
   commands.
2. Every `[C]` investigation has a recorded answer with its evidence, or an explicit "not
   answerable, here is what was assumed and why".
3. Every invariant row in §17 names a test that still exists and passes, and the frozen test files are
   provably untouched.
4. The migration's guarantees are demonstrated against a **WAL** source with committed data, an
   interrupted run and a populated destination — the three cases that separate a migration from a
   copy.
5. Retry is demonstrated after a backend restart with **no browser state**, and the original failed
   record is proven unchanged.
6. The word "verified" appears in the UI only in the qualified forms of §10.2, proven by a test.
7. The Windows checklist is reported as **run** or **not run** — never implied.
8. No file outside the phase's scope changed, and any deviation is listed.
9. The commit trail is on `phase-0.85-real-model`, `master` is untouched, nothing is pushed.
10. The report's "not done" section is non-empty and honest.

---

## 27. Implementation sequence for OpenCode

1. **Read this document. Answer the `[C]` investigations. Report conflicts before writing code.**
   If any `[C]` contradicts a `[R]`, **stop and report** — do not adapt silently.
2. **Baseline:** run the §20.7 commands, save the output.
3. **T6a** (factory + side effects) → **T6b** (locations) — commit each; run gates A–H after each.
4. **T1 → T2 → T3 → T4 → T5** — commit each; gates after each.
5. **T6c** (migration) — commit; run the 20-case matrix; gates.
6. **T9a** (attempts + retry) — commit; gates.
7. **T7 → T8 → T9b** — commit each; browser gate after each.
8. **T10** (docs/report) → **T11** (final gates + Windows checklist).
9. **Stop.** Present the completion report. Do not mark the phase complete if any §25 row lacks
   evidence.

Never start two tasks that both edit the startup path. Never edit a frozen test. Never push.

---

## 28. Required OpenCode completion report format

`docs/PHASE_1_12_SESSION_AND_PERSISTENCE.md`, sections **in this order**:

1. **Status table** — one row per task (T1…T11 with subtasks): DONE / PARTIAL / BLOCKED / NOT STARTED,
   with the commit sha.
2. **`[C]` investigation answers** — every ID, its answer, the evidence (command + output excerpt), and
   any design change that followed.
3. **Files changed** — path, `+/-` counts, one line of purpose. Separately: **files not touched that a
   reviewer might expect** (the frozen list).
4. **Commands executed** — verbatim, with exit codes, including the ones that failed.
5. **Test results before/after** — per gate, with the v1 reported baseline beside the re-measured one
   and an explanation of any difference.
6. **Measured numbers** — list latency at 500 conversations (store and API), migration duration for a
   fixture of N realities, the resolved store path on this host, attempt-row count after the suite.
7. **Migration evidence** — the 20 outcomes, the source-hash comparison, one `migration.json`.
8. **Retry evidence** — one attempt record, the retry request's body (showing no prompt field), the
   byte-identity check output.
9. **Verify evidence** — one refusal body, one successful body, the chip vocabulary test name.
10. **Windows checklist** — each item: run / not run, with what was seen.
11. **Deviations** — every difference from this plan, with the reason. Silence is not an option.
12. **Not done** — what was not implemented, not tested, not measured, and why.
13. **Git state** — branch, commit list, `git status`, confirmation that `master` is untouched and
    nothing was pushed.
14. **The claim** — one paragraph stating exactly which of §25 holds and which does not.

---

## 29. Explicit approval gates

| Gate | What | Status in this plan | If refused |
|---|---|---|---|
| **G-1** | Model weights (any download, any cache population) | **not crossed** — no task needs one | 1.12 still ships |
| **G-2** | Major dependency install (torch, transformers, anything changing an interpreter) | **not crossed** | 1.12 still ships |
| **G-3** | Machine configuration (drivers, page file, PATH, registry, system Python) | **not crossed** | 1.12 still ships |
| **G-4** | Destructive operations (delete data, `git reset --hard`, drop a store, rewrite history) | **crossed in exactly one place, and constrained**: T6c deletes its **own** `<dest>.migrating` staging directory when recovering from an interruption, after logging the previous state. It never deletes the source, never deletes a destination, and never removes a lock file. | without G-4, an interrupted migration cannot self-recover: the state becomes `INTERRUPTED` and the manual step is documented |
| **G-5** | Changing a protected architecture or one of the 17 invariants | **not crossed** — but three new surfaces are declared: a mutable `conversation_meta` table, a mutable `attempts` table, and one guard in `core/runtime/transparency.py`. Each is additive and none changes a generation path. | revert the surface; the phase reduces to read-only listing (T1, T4, T5, T6) |
| **G-6** | Replacing the active model or decision provider | **not crossed** — deterministic v3 stays active, LAYA stays disabled | n/a |
| **G-7** | Publishing, deploying, tagging, pushing | **not crossed** — local commits only | n/a |
| **G-8** | Creating a directory in the user's real data location | **crossed on first non-test run** (`%LOCALAPPDATA%\NOEMA` or the XDG equivalent). Tests must never do this (§20.5). | set `NOEMA_STORE_DIR`; health reports `"env"` |

**Plan acceptance is not approval of G-4 or G-8.** The user must say yes to those two specifically
before the migration task and the first manual run.

---

## 30. Out-of-scope follow-up items

Recorded, not absorbed:

1. **Streaming, cancellation and progress** — Phase 1.9. Nothing is slow enough to stream until a real
   model is running; a streaming UI over the stub would be a fixture pretending to be a feature.
2. **Fan-out generation** — Phase 1.10, needs a model that responds to α.
3. **Graph search / filter / collapse / performance at scale** — Phase 1.11.
4. **Onboarding redesign** — Phase 1.16.
5. **Persisting the verify comparison Reality** `[R]` — would make `clean_reality_id` real; rejected
   here because a click would then write records and grow the conversation.
6. **Serialising intervention specs on the Reality record** — the root cause behind §10.3. It would
   fix Verify properly and make any future recomputation trustworthy. Requires an ADR and a
   compatibility story for existing records; it is a **separate phase**, and Phase 1.12 must not
   smuggle it in.
7. **Attempt-row retention / pruning** — grows one row per generation.
8. **Purge (hard delete)** — permanently out of scope; needs its own destructive approval.
9. **Mode and selection in the URL** (`#/c/<id>/graph/<reality>`) — deliberately excluded from T8.
10. **Multi-user / auth / remote deployment** — Phase 1.15 and beyond.
11. **Non-blocking migration at startup** — §11.8 chose synchronous; a background variant is a
    plan-level change.
12. **Cross-machine store portability** (copying a store to another machine) — Phase 1.15.
13. **`[C]` findings that turn out to be defects** (e.g. C-6's empty-conversation behaviour) — fix only
    if inside the owning task's scope; otherwise report.

---

*End of the revised plan. Implementation requires explicit user approval of this document, plus
specific approval of G-4 and G-8. No code has been written, no test has been run, and no claim about
the live repository or the Windows host has been made.*
