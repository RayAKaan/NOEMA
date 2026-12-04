# NOEMA Phase 1.12 — Session, Conversation and Persistence

## Revised Implementation Plan (v3 — technical audit corrections)

> **THIS DOCUMENT IS A REVISED IMPLEMENTATION PLAN. IT HAS NOT BEEN VALIDATED AGAINST THE LIVE
> REPOSITORY OR IMPLEMENTED. OPENCODE MUST FIRST PERFORM REPOSITORY INVESTIGATION AND REPORT ANY
> CONFLICTS BEFORE IMPLEMENTATION APPROVAL.**

> **v3 STATUS:** corrections only. No code written, no test executed, no Git operation performed, no
> new repository investigation claimed. Every `[A]` and `[A-repo]` fact is carried forward from v2
> with its citation. New material is marked `[R]` (recommendation) or `[C]` (investigation
> required). **Approval of G-4 and G-8 is not requested in this revision** (§29).

---

## 1. Document metadata and revision history

| Field | Value |
|---|---|
| **Document** | NOEMA Phase 1.12 — Session, conversation and persistence — revised implementation plan |
| **Version** | **v3**, supersedes v2 (`super-plan-mode-1795913063-rev2.md`), which superseded v1 |
| **Phase** | 1.12 — roadmap phase, unrenumbered |
| **Status** | **PLANNING ONLY. NOT IMPLEMENTED. NOT APPROVED.** |
| **Prepared for** | OpenCode, running locally, as the executing agent after explicit user approval |
| **Executing agent must apply** | `docs/engineering/NOEMA_PLANNING_RULES.md` |
| **Independence** | Phase 1.12 does not depend on Phase 1.7. Host qualification, GPT-2 weights, PyTorch, CUDA, real-model inference and LAYA remain separate, blocked, untouched workstreams |

### 1.1 Label legend — the document's honesty contract

| Label | Meaning |
|---|---|
| **`[A]`** | Established: stated in the NOEMA plan/brief, or a product requirement given in the task. |
| **`[A-repo]`** | Established **with a citation**: verified by reading a read-only checkout of NOEMA at commit **`401501c`**, cited `file:line`. Evidence for that commit; not evidence about the user's working tree. Re-verify with the given reference and report divergence. |
| **`[R]`** | Recommendation. Not a fact about the repository. Validate before implementing (§6). |
| **`[C]`** | Investigation required. Cannot be answered without the live repository. Never assume an answer. |

**Provenance note, unchanged from v2 and still true:** the reviewing environment holds a read-only
checkout at `401501c`; facts read from it carry `[A-repo]` and a line number. **Nothing about the
user's Windows machine, the user's working tree, runtime behaviour, or any test result is claimed.**
No test was run for v2 or v3. No new repository reading was performed for v3 beyond what v2 already
cited; where v3 needs a fact nobody has read, it says `[C]`.

### 1.2 Revision history

| Version | Change |
|---|---|
| v1 | 11 tasks, conversation aggregation, metadata table, derived titles, five routes, panel, deep link, retry/verify card actions, store relocation, "copy the directory if the destination is empty". |
| v2 | Retry re-architected onto durable attempt records; Verify re-scoped to its real semantics; migration redesigned with the SQLite backup API, staging, integrity gates and atomic promotion; factory requires an entry-point inventory; storage fails closed; data model, API contracts, UX, navigation, invariant matrix, test tiers, Windows matrix, risk register and report format specified. |
| **v3** | **Five blocker corrections and two corrections.** §1.3 lists them. |

### 1.3 What v3 changes (the audit corrections)

| # | Blocker / correction | What was wrong in v2 | What v3 does |
|---|---|---|---|
| **1** | Migration failure and destination creation | A failed migration still let the app start against a **newly created** empty destination; because opening the store creates it, the next start would read "destination populated" and bypass migration **permanently**. | A **fail-closed startup policy** with a per-state table, distinct exit codes, a store provenance marker (`.noema-store.json`), an explicit opt-in degraded read-only mode, and nine new startup-state tests (§11.10, §11.11, §12.1, S-01…S-09). |
| **2** | Exclusive access to the whole source store | The lock only excluded other *migrations*; the SQLite backup snapshots only the database; JSON, checkpoints and events were copied without any proof that no writer was active. | Layered exclusion: optional store-write-lock, a SQLite write-lock probe, and a **before/after source manifest** whose equality is a precondition for promotion. Any difference → `SOURCE_CHANGED`, no promotion, source untouched. New tests E-01…E-07. New approval boundary **G-9** for the store-wide lock protocol. |
| **3** | Retry crash consistency | Attempt insert → generation → Reality persist → status update had unhandled crash windows; v2 implied exactly-once. | A durable attempt state machine (`created → running → succeeded/failed/uncertain`), startup **reconciliation** against both the index and the record directory, an explicit guarantee statement (**at-most-once persistence, at-least-once compute, never silently twice**), and 8 new crash-window tests R-18…R-25. |
| **4** | Complete request-field preservation | The attempt schema omitted request fields without justification (`dry_run`, `confirm_plan_digest`, and others unaddressed); v2 assumed `continuation=True` works for a root retry. | A complete 15-row field mapping table (§9.7) and an explicit root-vs-child retry analysis (§9.8) showing that `core.continuation.resolve(continuation=True, parent=None)` **refuses by design** `[A-repo]`, so root retry uses the repository's existing recorded-ids path instead. |
| **5** | Deep-link state machine | "Hash authoritative at boot" contradicted "popstate applies the hash"; "unknown hash keeps the current conversation" contradicted "render never disagrees with the hash". | A **five-state, sixteen-transition** table (§16.3) with URL / rendered / notice / history / sessionStorage / server-request columns, and a dedicated **unresolved-navigation** state. 12 browser tests (T8-01…T8-12). |
| **6** | SQLite source provenance | v2 claimed the source directory stays byte-identical while admitting SQLite may create `-shm`. | Five separated claims and exactly what the migration measures and reports for each (§11.12). |
| **7** | Test matrix and count reconciliation | 13 retry tests claimed, 15 named; migration matrix "20" and "21 rows"; totals spread across four sections. | **One canonical inventory of 161 tests** (§20.3) with stable IDs, tiers, determinism, Windows/real-model flags, and arithmetic that reconciles: 86 D + 46 DB + 3 P + 26 B = 161, gate A +135, gate B +26 (§20.4). |

### 1.4 What v3 preserves

All 30 sections in order; all 11 task IDs T1–T11 with the T6a/b/c and T9a/b splits; all five
architectural decisions D-1…D-5; the 17 protected invariants with their enforcing tests; every
`[A-repo]` citation; scope boundaries and prohibitions; Phase 1.7 independence.

---

## 2. Executive summary

Persistence in NOEMA is mechanically sound and product-incomplete. Records are durable and immutable;
⚠️ a store cannot be enumerated, the only pointer to a conversation is `sessionStorage`, the default
store lives in `/tmp`, and a failed run offers a sentence instead of an action.

Phase 1.12 turns verified persistence into a usable one without touching generation: enumerate
conversations, derive titles server-side from recorded token ids, add one mutable metadata table,
relocate the store to a platform-appropriate location, import the legacy store non-destructively, add
an application factory with no import-time side effect, and give the product a conversation panel, a
deep link, and honest recovery actions.

The audit that produced v3 found seven issues that would have caused damage, all now designed out:

1. **A failed migration could disable itself forever.** v2 created the destination on startup and
   then reported it as populated next time. v3 **fails closed**: while a legacy store is pending and
   the migration is unresolved, the application does not create, open or write to the new
   destination, and exits with a state-specific code and an actionable message. ⚠️
2. **A consistent snapshot of the *database* is not a consistent snapshot of the *store*.** v3 adds a
   source manifest compared before and after the copy; inequality means the destination is never
   promoted. ⚠️
3. **Retry had crash windows with no defined outcome.** v3 defines a durable attempt state machine,
   startup reconciliation, and states the guarantee it can actually make: **at-most-once persistence,
   at-least-once compute**, never a second record and never a silent regeneration. ⚠️
4. **The attempt record dropped request fields without justification.** A complete field map now
   justifies every inclusion and exclusion, and `dry_run` attempts are shown to be unrepresentable by
   construction. ⚠️
5. **Root retry could not use the continuation validator.** `core.continuation.resolve` refuses
   `continuation=True` with no parent `[A-repo]`, so root retry uses the recorded-ids path the
   repository already uses in `verify_reuse` — with the identity checks that case actually needs.
6. **The deep-link rules contradicted each other.** A single state machine now governs URL, render,
   notice, history and sessionStorage, with a dedicated unresolved state.
7. **The test counts did not add up.** One canonical inventory, 161 tests, reconciled arithmetically.

**Deliverable shape:** 11 task IDs, executed in a dependency order that puts every persistence and
backend foundation before the interface that depends on it. No real-model work, no dependency
installation, no weight download, no LAYA.

---

## 3. Phase objective

A person can close the tab, restart the machine, reopen NOEMA, and find — listed, titled, openable,
renamable, hideable and exportable — every conversation the store contains, with every Reality, edge
and token history exactly as recorded; and a failed run can be re-executed from durable,
server-owned data without weakening a single exact-token guarantee, or be honestly refused.

Success is §25's acceptance criteria, not the existence of routes.

---

## 4. Scope and exclusions

### 4.1 In scope

Conversation aggregation (read-only over the existing index) · one additive mutable metadata table ·
server-derived titles · 8 new routes + additive health fields · platform-appropriate store location ·
fail-closed startup policy · non-destructive legacy migration with verified consistency · application
factory without import-time side effects · conversation panel · `#/c/<id>` navigation state machine ·
durable attempt records and a crash-consistent retry route · truthful Verify exposure · unit,
DB-integration, API, browser, platform-conditional tests and a manual Windows checklist.

### 4.2 Explicitly out of scope

No real-model inference; no LAYA activation/evaluation/wiring; no GPT-2 download; no PyTorch or CUDA;
no GPU or host qualification; no inference benchmarking; no streaming or cancellation (1.9); no
fan-out (1.10); no new graph layouts, search, filter, collapse or graph performance (1.11); no
onboarding redesign (1.16); no permanent deletion or purge; no cloud sync; no authentication; no
deployment/packaging (1.15); no unrelated refactoring.

### 4.3 Prohibitions `[A]`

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

* Index schema `[A-repo]` `store/reality_store.py:58-84`: `realities(reality_id PK, conversation_id,
  parent_id, cycle_id, turn_index, label, state, relation, config_hash, prompt_len, gen_tokens,
  cache_mode, stop_reason, fault_kind, created_at, completed_at, path)` plus indexes on
  `(conversation_id, turn_index)`, `parent_id`, `cycle_id`, `config_hash`.
* **Write order inside `put()` `[A-repo]` `store/reality_store.py:99-122`:** the record file is
  written to a temp file, fsynced and `os.replace`d into `realities/`, **and only then** the index row
  is inserted. The two halves are not one atomic unit. ⚠️ This matters for retry crash windows (§9.6)
  and for migration consistency (§11.5).
* `put()` refuses a second write of the same id `[A-repo]` (`:87-98`).
* Checkpoint store `[A-repo]` `core/checkpoint/store.py:123-155`: JSON index + artifact directory,
  same atomic-replace pattern.
* **No `PRAGMA`/`journal_mode` statement exists in shipped code** `[A-repo]` (no product hits for
  `grep -rn "journal_mode\|PRAGMA" --include=*.py .`). SQLite therefore runs in default
  rollback-journal mode; a legacy store could still be WAL if an external tool enabled it once, so
  migration handles both.
* **No store-wide lock exists** `[A-repo]`: the only locking in the store is SQLite's own on
  `index.sqlite3`. Reality JSON writes, checkpoint index updates, artifact writes and
  `events.jsonl` appends are independently atomic **per file** with no cross-file coordination. ⚠️
  This is the fact that shapes §11.4.

### 5.2 The HTTP surface `[A-repo]` `api/app.py`

`GET /api/health` (:303) · `GET /api/capabilities` (:317) · `GET /api/schema/intervention` (:333) ·
`POST /api/branch` (:382) · `GET /api/reality/{id}` (:455) · `GET /api/reality/{id}/runtime` (:467) ·
`POST /api/reality/{id}/verify-reuse` (:481) · `GET /api/reality/{id}/siblings` (:514) ·
`GET /api/conversation/{id}` (:533) · `GET /api/compare` (:545) · `GET /api/graph/{id}` (:563) ·
`GET /api/conversation/{id}/replay/{reality_id}` (:576) · `GET /api/decision/status` (:268) ·
`POST /api/decision/preview` (:277). **No route lists conversations** `[A-repo]`.

### 5.3 The generation request `[A-repo]` `api/app.py:64-96` — the authoritative field list

| Field | Type / default |
|---|---|
| `conversation_id` | `str` (required) |
| `prompt` | `str` (required) |
| `config` | `Config` (required) |
| `label` | `str = ""` |
| `max_new_tokens` | `int = 40`, `ge=1, le=4096` |
| `parent_reality_id` | `str \| None = None` |
| `relation` | `RelationType = ROOT` |
| `guardrail_threshold` | `float = 0.40`, `ge=0.0, le=1.0` |
| `with_guardrail` | `bool = True` |
| `dry_run` | `bool = False` |
| `confirm_plan_digest` | `str \| None = None` |
| `continue_from_parent` | `bool = False` |
| `prompt_token_ids` | `list[int] \| None = None` |
| `expect_parent_token_count` | `int \| None = None` |

**That is 14 fields.** v2 proposed a 15th, `allow_duplicate` (§9.9). The complete mapping, including
every one of these, is §9.7 — and the field list is the audit's checklist: a field absent from §9.7
is a defect in v3.

### 5.4 Validation, planning, generation and failure semantics `[A-repo]`

* `_resolve_continuation` `api/app.py:347-380`: `wants_continuation = continue_from_parent or
  prompt_token_ids is not None`; **if `wants_continuation` and `parent is None` it raises
  `CONTINUATION_PARENT_REQUIRED`** (`:355-359`); otherwise it calls `core.continuation.resolve` with
  the parent's stored history, validating parent existence, parent token count, client ids, tokenizer
  identity and context window, raising `ContinuationRefused` with a typed body.
* Plan compilation happens *before* execution and can refuse with a typed error
  (`api/app.py:386-393`).
* `engine.run` builds the Reality with `token_history=TokenHistory(prompt_ids=..., generated_ids=())`
  **before** generation `[A-repo]` `core/engine.py:324`, and catches runtime exceptions, recording
  `reality.fail(FaultKind.RUNTIME, ...)` and returning the Reality `[A-repo]` `core/engine.py:544-556`.
  **A runtime failure is a persisted Reality with exact prompt ids, zero generated ids, a named
  fault, and no checkpoint.**
* `POST /api/branch` persists the returned Reality on both the rejected-plan path
  (`api/app.py:409-419`) and the normal path (`:427-441`). A rejected plan answers **422** with the
  compiler's reasons *and* the `reality_id`.
* **A failure before `engine.run`** (continuation refusal, plan compilation, schema validation)
  leaves **no record at all**.

### 5.5 What `verify-reuse` actually does `[A-repo]` (see §10)

`POST /api/reality/{id}/verify-reuse` `api/app.py:481-511` → `verify_reuse`
`core/runtime/transparency.py:405-492`:

1. Refuses with `CapabilityUnsupported` (→ HTTP 422 `VERIFICATION_NOT_APPLICABLE`) unless
   `reality.cache_mode == "reused"`.
2. **Runs a full generation** — a cache-free recomputation of the recorded ids from a root.
3. Returns `verified`, `shared_prefix_tokens`, `first_divergence`, `cost.extra_generations`,
   `clean_reality_id`, `method`, `caveat`.
4. **Does not persist the comparison Reality**; the route appends one event (`api/app.py:509`), so
   `clean_reality_id` names an unreachable Reality.
5. On the stub it always reports `verified: false` with an explicit caveat.
6. ⚠️ **Defect** `[A-repo]`: `_config_from` rebuilds the `Config` from `reality.active_specs`, which
   `Reality.as_dict()` never serialises (`core/reality/model.py:466-530`) and `reconstruct` therefore
   cannot restore. **Every verification of a record loaded from disk compares an intervention-free
   configuration against a steered run.** Non-empty `resolved_masks` (serialised) versus empty
   `active_specs` (not serialised) is the detector.
7. ⚠️ **Precedent that §9.8 relies on** `[A-repo]`: `verify_reuse` already constructs
   `BranchRequest(..., prompt_ids=recorded_ids, token_provenance={"source": "recorded_ids",
   "exact": True, ...}, parent=None, relation=ROOT, config=…)` — the repository's own sanctioned
   pattern for "run recorded ids as ids with no parent".

### 5.6 The frontend `[A-repo]`

No router and **no hash usage** in `web/src`; `App.tsx` is a mode switch. The conversation pointer is
`sessionStorage["noema.session.v1"]` (`state/store.tsx:41, 140-158, 369-384`), a blob of
`{conversationId, graphStyle, selectedId, config}`, written on change and read on boot; the id is
generated client-side (`:127`). The rail has a "new conversation" button (`components/Shell.tsx:48-56`)
and a Reality counter (`:57`); no conversation list exists. `lib/api.ts` is the single API client with
typed errors (`ApiError`), never swallowing a failure. `styles/app.css` documents a 44 px touch-target
rule at `.rail-btn` (`:91-93`).

### 5.7 CI and quality baseline `[A]` — reported by v1, **not re-verified**

CPU 702 passed / 1 skipped · browser 40 passed · verifier 35/35 · ruff 0 shipped · mypy 42 pinned ·
coverage 91.3 % executed / 78.8 % total · eight gates A–H, all on `ubuntu-latest` `[A-repo]`
(`.github/workflows/ci.yml:46,85,118,138,174,192,216,245`) — **no Windows CI job**. These numbers are
a baseline to be **re-measured**, never quoted as v3's evidence.

### 5.8 Roadmap position `[A]`

1.7 Stage A committed; Stages B/C blocked on hardware and gates G-1/G-2. 1.8 is blocked by 1.7 by
construction. 1.9's exit criterion is unverifiable while generation is instantaneous. 1.10 needs a
model that responds to α. 1.15 depends on 1.12's documented store location and restore story.
**Two dependencies point into 1.12; none point out of it.**

---

## 6. Assumptions and repository investigations required

OpenCode answers every `[C]` **before** implementing the task that depends on it, records the answer
with its evidence, and **stops to report** if the evidence contradicts a `[R]`.

| ID | Question | Why it matters | Evidence to inspect | Decision depending on it | If contradicted |
|---|---|---|---|---|---|
| **C-1** | Do tests pin `verify_reuse`/`_config_from`'s current silent fallback? | §10.3 changes a refusal boundary | `grep -rn "verify_reuse\|verify-reuse\|VERIFICATION_NOT_APPLICABLE" tests/` | whether the honesty fix ships in 1.12 | **Stop**: frozen-test boundary → plan-level decision |
| **C-2** | Every ASGI entry point and every import/instantiation of the app | Removing module-level `app = create_app()` can break startup | `api/app.py` tail; `README.md`; `docs/FRONTEND_GUIDE.md`; `web/static_server.py`; `tests/browser/test_ui_browser.py` server spawn; any script | the command set T6a must update | Keep a documented lazy shim; report it |
| **C-3** | Does any test call `create_app()` with no store directory? | With a real default such a test writes into the user's data dir | `grep -rn "create_app()" tests/ experiments/ tools/` | the edits T6a must make | Every hit gets `tmp_path`; no exceptions |
| **C-4** | Does a legacy store exist at `/tmp/noema-store` on the machines in use? | Determines whether the new startup policy is ever exercised in practice | the environment; the on-disk path | whether T6c's manual step is "migrate" or "verify NOT_REQUIRED" | The deterministic fixtures still cover every state |
| **C-5** | `PRAGMA journal_mode` of a real legacy store | WAL changes the sidecar behaviour of §11.12 | open read-only and read the pragma | documentation emphasis only; the code path is identical | — |
| **C-6** | Does `GET /api/graph/{id}` return an empty graph or an error for an empty conversation? | The unresolved/empty navigation state depends on it | `api/app.py:563-574`; `web/src/state/realityGraph.ts` | §16 copy and fallback | If it 500s, report; fix only if inside T7's scope |
| **C-7** | Is the in-memory `RealityGraph` used by any read route, or write-only? | Conversation switching must not depend on process state | `grep -n "graph\." api/app.py` | whether switching needs an explicit reload | Report before changing |
| **C-8** | Do tests assert an exact `/api/health` key set? | Additive keys must not break a contract | `tests/api/test_api_contract.py`; browser health assertions | safety of additive keys | If exact, adding keys is a plan-level decision |
| **C-9** | Does the checkpoint artifact backend ever create links? | A copy must not carry links out of the store | `core/checkpoint/*` | whether T6c must dereference or refuse | Refuse with `FAILED:LINKED_ARTIFACT` |
| **C-10** | Does any existing UI surface already say "verified"? | Two vocabularies would be worse than one | `grep -rn "verified" web/src/` | the strings T9b may use | Reuse the existing vocabulary |
| **C-11** | Does the browser's `ControlConfig` carry each intervention's `vector_ref`/provenance? | Not needed for retry (the attempt record is authoritative) but it shapes client code | `web/src/types/api.ts`, `web/src/state/store.tsx` | T9b client changes only | — |
| **C-12** | Do tests construct `BranchRequestBody` with a strict field set? | v2 adds `allow_duplicate`; v3 also adds nothing else | `tests/api/test_api_contract.py` | whether the additive field needs a note | Report; keep the field optional |
| **C-13** | Does `POST /api/branch` already record the full config in events? | Would make the attempt table redundant | `grep -rn "append_event" api/app.py`; event kinds | whether T9a builds the attempt table at all | **Stop and report**; do not build a duplicate source of truth |
| **C-14** | Does `engine.run` ever persist its result itself? | Determines whether the verify replica is reachable | `core/engine.py` for `store.put`/`self.store` | §10.4's "no link" rule | If it persists, `clean_reality_id` is real → adjust §10.4 |
| **C-15** | Are `resolved_masks` non-empty exactly when interventions were in force? | The detector for the §10.3 refusal | `core/engine.py::_resolve_masks`; a fixture with and without a spec | detector implementation | If not equivalent, an explicit serialised field is a plan-level decision |
| **C-16** | Does `web/static_server.py` (or anything) import `api.app`? | Import-time side effects | read it; `grep -rn "api.app" --include=*.py .` | T6a's edit list | Include it in T6a |
| **C-17** | Does anything rely on `create_app()` reading env at call time vs import time? | Behavioural compatibility | `api/app.py:200-215` | factory shape | Keep env reads inside the factory |
| **C-18** | Is there a schema/version marker in the store today? | `conversation_meta`/`attempts` may need registration | `store/reality_store.py`; `grep -rn "schema_version" store/ core/` | DDL placement | Register in it; bump it |
| **C-19** | Do all stored Realities carry `prompt_token_ids`? | How often `title_source: "unavailable"` appears | `realities/*.json` | fallback copy weight | — |
| **C-20** | Which icons exist, is there a list icon? | Panel trigger | `components/icons.tsx` | T7 markup | Add a minimal inline SVG in the existing style; report it |
| **C-21** | Does the codebase respect `prefers-reduced-motion`? | Panel animation | `grep -rn "prefers-reduced-motion" web/src/styles` | T7 animation | No motion the codebase does not already use |
| **C-22** | Can the browser fixture pre-seed a store before starting the server? | T9b needs a faulted Reality in the fixture | `tests/browser/test_ui_browser.py:80-110` | T9b seeding | Add a test-only fixture; report it |
| **C-23** | Does the static server serve `index.html` for unknown paths? | A hard reload of `/#/c/x` must work | `web/static_server.py` | §16 boot | Report if it does not |
| **C-24** | Does the boot effect already re-fetch on `conversationId` change? | Switching conversations | `state/store.tsx:349-384` | T8's reload trigger | Add an explicit trigger |
| **C-25** | **Does the compiler or engine enforce the context-window bound on the `prompt_ids` path (no parent)?** | Root retry passes ids directly; the resolver's window check is bypassed | `core/compiler/context.py`, `core/engine.py`, `core/continuation.py` window check | whether root retry adds an explicit window check or relies on an existing one | If nothing enforces it, root retry performs the check explicitly and the plan records that as the one guarantee re-implemented |
| **C-26** | Does any code or test key off `label`, or is it purely display? | Retry preserves `label` verbatim | `grep -rn "label" api/ web/src core/engine.py` | whether a retried Reality may reuse the failed one's label | If `label` has semantics, retry must suffix it and the plan updates |
| **C-27** | Is `verify_reuse`'s `prompt_ids` + `parent=None` pattern used outside that function? | §9.8 cites it as precedent, not as a one-off | `grep -rn "prompt_ids=" --include=*.py core/ api/ experiments/` | root-retry implementation shape | If the pattern is verifier-only, §9.8 states that root retry adopts it deliberately and a test pins it |
| **C-28** | Does `RealityStore` expose transaction boundaries the attempts table can share? | Attempt insert must commit **before** generation | `store/reality_store.py` connection handling, autocommit/isolation | §9.6 transaction design | Use a separate connection to `index.sqlite3`; report |
| **C-29** | Is there any existing file-lock utility in the repo? | G-9's store-write lock | `grep -rn "flock\|msvcrt\|O_EXCL\|lock" --include=*.py .` | whether SWL reuses something | None expected; report |
| **C-30** | **Can `put()` leave an orphan record file with no index row?** | §9.6's reconciliation window | `store/reality_store.py:99-122` (file, then index insert) | whether reconciliation must scan the directory | Confirmed by reading: yes. Reconciliation scans both (§9.6) |
| **C-31** | **Can `RealityStore` be opened read-only**, or would degraded mode (§11.10) need changes beyond the constructor? | `RealityStore.__init__` `mkdir`s the records directory and opens `sqlite3.connect` read-write `[A-repo]` (`store/reality_store.py:44-56`) | read `store/reality_store.py:44-56`; `grep -rn "mode=ro\|uri=True" --include=*.py .` | whether degraded mode ships at all | If read-only support needs more than a constructor flag, **degraded mode is dropped**; the fail-closed exit remains the only behaviour and nothing else in this plan changes |

---

## 7. Final architectural decisions

| ID | Decision | Rationale | Where |
|---|---|---|---|
| **D-1** | **Soft delete only.** `DELETE` sets `hidden_at`; no record removed; hidden ≠ nonexistent; hidden conversations retrievable by explicit id and exportable; one minimal `unhide` action so a mis-hide cannot strand data; no purge route. | Immutability is the product's audit claim; a tombstone keeps it true. | §13, §14 |
| **D-2** | **One-time, non-destructive migration**, only from a source whose tree is proven unchanged across the copy. Source never written, renamed, moved or deleted; destination never overwritten. | A store is a directory tree; a copy without a consistency proof is not a migration. | §11 |
| **D-3** | **Application factory, no import-time side effects**; every entry point inventoried and updated together. | With a real data directory, import-time creation writes to the user's home. | §12 |
| **D-4** | **`#/c/<conversation_id>`** is the durable navigation reference, governed by one state machine. | A URL survives tab close, bookmark and copy; `sessionStorage` does not. | §16 |
| **D-5** | **Conversations panel** from the existing rail, in the existing design language, keyboard-operable, responsive at 390 px. No second navigation system. | The rail already owns conversation-level actions. | §15 |
| **D-6** *(new in v3)* | **Fail-closed startup while migration is unresolved.** If a legacy store is pending and migration has not completed, the app neither creates nor writes the new destination; it exits with a state-specific code, or — only with an explicit opt-in — serves **read-only from the legacy store**. A verified-by-override start is the only way to write elsewhere. | The v2 policy could permanently disable its own migration by creating the destination it was about to replace. | §11.10, §12.1 |
| **D-7** *(new in v3)* | **Whole-store consistency is *verified*, not assumed.** Promotion requires a source manifest that is identical before and after the copy, plus DB-level checks and row/file consistency. | The backup API snapshots the database only; JSON, checkpoints and events are separate writes. | §11.4, §11.5 |
| **D-8** *(new in v3)* | **Attempts are a durable state machine with startup reconciliation**, and the guarantee stated is **at-most-once persistence, at-least-once compute**. Ambiguity becomes an explicit `uncertain` state, never an automatic regeneration. | The store's file-then-index write order admits crash windows; only a stated, bounded guarantee is honest. | §9.6 |
| **D-9** *(new in v3)* | **Root retry does not use the continuation resolver** (it refuses without a parent `[A-repo]`); it uses the recorded-ids path the repository already uses in `verify_reuse`, plus an identity check and the context-window bound. Child retry uses the resolver unchanged. | One weak copy of continuation logic would be a defect; the repository already has the right primitive for the root case. | §9.8 |
| **D-10** *(new in v3)* | **Unknown deep links produce a dedicated unresolved state**, not the previous conversation rendered as if it were selected. | "The URL and the render may never disagree" and "keep showing the old conversation" cannot both hold. | §16.3 |

---

## 8. System architecture and data flow

### 8.1 Component map `[R]`

```
Browser (React, no router)
  ├── state/store.tsx ──────► lib/api.ts ──► FastAPI (api/app.py)
  │     conversationId · #/c/<id>              │
  │     sessionStorage (fallback only)          ├── store/reality_store.py   (reads; unchanged writes)
  └── components/ConversationsPanel.tsx         ├── store/conversations.py   (new: metadata)
                                                ├── store/attempts.py        (new: attempts + reconciliation)
                                                ├── store/locations.py       (new: paths + startup policy)
                                                ├── store/migration.py       (new: snapshot + promotion)
                                                ├── core/engine.py           (behaviour UNCHANGED)
                                                └── core/runtime/transparency.py (verify: one guard)
                                                ▼
                                          <store_dir>/  (index.sqlite3 · realities/ · events.jsonl · checkpoints/)
```

### 8.2 Dependency direction `[R]`

`api → store`, `api → core`; `store/conversations.py`, `store/attempts.py`, `store/locations.py`,
`store/migration.py` import only the standard library and `store/` internals. **Nothing under `core/`
imports from `store/` except the engine's existing checkpoint dependency** `[A-repo]`; no new
`core → store` edge is introduced. Enforced by architecture assertions A-1…A-3 (§20.6).

### 8.3 Startup sequence `[R]` — the ordered gate that fixes Blocker 1

```
1. parse env                    (pure; no I/O)
2. resolve candidate path       (pure)
3. run migration resolution     ── may exit non-zero; NEVER opens the destination here
4. if resolved: open the store  ── creates directories only now
5. reconcile attempts           ── §9.6; runs before any request is served.
                                   NOT in degraded read-only mode (§11.10): the attempts table lives
                                   in the destination store, which does not exist there, and every
                                   mutating route — retry included — answers 503.
6. serve
```

**No step before 4 may create, open or write the destination.** That single ordering rule is what
makes a failed migration retryable.

### 8.4 Request flow for the new surfaces `[R]`

* **List:** `GET /api/conversations` → aggregation → metadata overlay → title derivation → response.
  Read-only; no generation.
* **Open:** client sets the hash; the existing `/api/graph/{id}` + `/api/conversation/{id}` loads do
  the work. **No new server path**, so switching cannot regress the graph.
* **Retry:** `POST /api/attempts/{id}/retry` → reconcile → validate → `engine.run` on recorded ids →
  new Reality → attempt updated.
* **Verify:** `POST /api/reality/{id}/verify-reuse` → existing path with the new refusal.

---

## 9. Retry architecture

### 9.1 The problem, restated

v1 proposed re-issuing from browser-held prompt text. That is rejected: it contradicts invariant 2's
spirit (server-owned history) and invariant 13 (the client holds no prompt map — deleted in Phase
1.6.1 `[A-repo]`), and it fails reload/restart by construction. Retry must be server-owned.

### 9.2 What survives a failure today `[A-repo]`

| Case | Survives | Consequence |
|---|---|---|
| **A — root failure inside `engine.run`** | a Reality with `token_history.prompt_ids` (set at `core/engine.py:324`), `generated_ids == ()`, `fault.kind == runtime`, digests, `resolved_masks`, `config_hash`, `max_new_tokens`, sampling fields, `parent_ids == ()` | prompt ids recoverable; **intervention specs are not** (`active_specs` never serialised) |
| **B — child continuation failure** | as A plus `parent_ids == (parent_id,)`; the prompt ids already contain the parent's full history plus the appended text | parent identity recoverable; config is not |
| **C — partial execution** | `token_history` is only assigned on success (`core/engine.py:576-578`); checkpoints are written after success (`:673-682`); `cache_handle` is never serialised (`core/reality/model.py:317-319`) | no partial tokens, no checkpoint, no persisted handle |
| **D — reload / restart** | nothing client-side; the store holds the failed Reality | retry must be server-owned or impossible |
| **E — failure before `engine.run`** | nothing at all | nothing to retry (and nothing was generated) |

### 9.3 Why an attempt record, and what it must hold

The Response `Config` — including every intervention's `vector_ref` and provenance — exists durably
**nowhere** for a failed run: `as_dict()` writes `config.resolved.position_masks` and `config_hash`,
but not the specs `[A-repo]` (`core/reality/model.py:466-530`). A retry that rebuilds a `Config` from
`resolved_masks` would be inventing `vector_ref`. Therefore the request is recorded, once, before it
executes.

### 9.4 The attempt record `[R]`

New module `store/attempts.py`, table in the same `index.sqlite3`:

```sql
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id           TEXT PRIMARY KEY,
  attempt_key          TEXT NOT NULL UNIQUE,
  conversation_id      TEXT NOT NULL,
  parent_reality_id    TEXT,
  parent_token_count   INTEGER,
  prompt_ids           TEXT NOT NULL,          -- JSON array of ints, exactly as resolved
  prompt_text          TEXT NOT NULL,          -- RECORD ONLY: never an input to any run
  config_json          TEXT NOT NULL,          -- Config.model_dump(mode="json")
  label                TEXT NOT NULL,
  max_new_tokens       INTEGER NOT NULL,
  relation             TEXT NOT NULL,
  guardrail_threshold  REAL NOT NULL,
  with_guardrail       INTEGER NOT NULL,
  continuation         INTEGER NOT NULL,
  model_id TEXT NOT NULL, model_revision TEXT NOT NULL,
  tokenizer_hash TEXT NOT NULL, precision TEXT NOT NULL,
  plan_digest          TEXT NOT NULL,          -- the plan priced for THIS execution
  created_at           REAL NOT NULL,
  status               TEXT NOT NULL,          -- created|running|succeeded|failed|uncertain
  started_at           REAL, finished_at REAL,
  reality_id           TEXT,                   -- set on success (or adoption)
  fault_kind TEXT, fault_detail TEXT,
  uncertain_reason     TEXT,                   -- PROCESS_EXIT_BEFORE_STATUS, AMBIGUOUS_MATCH, ORPHAN_RECORD
  reconciled_at        REAL,
  retry_of_attempt_id  TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_attempt_reality ON attempts(reality_id);
CREATE INDEX IF NOT EXISTS idx_attempt_status  ON attempts(status);
```

Immutable after insert: `attempt_key`, `conversation_id`, `parent_*`, `prompt_ids`, `prompt_text`,
`config_json`, `label`, `max_new_tokens`, `relation`, guardrail fields, `continuation`, identity
fields, `plan_digest`, `created_at`, `retry_of_attempt_id`. Mutable: `status`, `started_at`,
`finished_at`, `reality_id`, `fault_*`, `uncertain_reason`, `reconciled_at` — and only along the
transitions of §9.5.

### 9.5 The durable attempt state machine `[R]` (Blocker 3)

```
                        ┌──────────────► failed(REALITY_NOT_PERSISTED | ENGINE_ERROR)
                        │                     │
 created ──► running ───┼──────────────► succeeded
   │            │        │                     ▲
   │            │        └──────────────► uncertain(AMBIGUOUS_MATCH | ORPHAN_RECORD)
   │            │                                 │
   │            └── process exit ──► (restart) reconciliation ──┐
   │                                                             │
   └── crash before running ──► (restart) failed(PROCESS_EXIT_BEFORE_START) ◄┘
```

| # | Event | Attempt row | Reality | Restart behaviour | Retryable |
|---|---|---|---|---|---|
| 1 | Attempt created, committed | `created` | none | `failed(PROCESS_EXIT_BEFORE_START)` | yes |
| 2 | Generation started | `running`, `started_at` set | none | see 5/6 | — |
| 3 | Generation succeeds, Reality persisted, status updated | `succeeded` + `reality_id` | one new Reality | nothing to do | n/a (`retried_by`) |
| 4 | Generation fails, faulted Reality persisted (engine catches), status updated | `failed` + `reality_id` + fault | one faulted Reality | nothing to do | yes (once) |
| 5 | Process exits before Reality persistence | `running` | none | reconciliation finds no match → `failed(PROCESS_EXIT_BEFORE_PERSIST)` | **yes** |
| 6 | Process exits **after** Reality persistence, before status update | `running` | one Reality **visible in the index** | reconciliation finds exactly one match → adopt → `succeeded` | n/a — no regeneration |
| 6b | Process exits **between the record file rename and the index insert** `[A-repo]` (the `put()` gap) | `running` | one Reality file **not in the index** (orphan) | reconciliation finds one orphan by content fingerprint → `uncertain(ORPHAN_RECORD)` | **no** until the operator acts |
| 7 | Process exits while updating the status | the update is a single SQLite statement → it either applied or not, i.e. case 6 or case 5 | — | as 5/6 | as 5/6 |
| 8 | Restart with `running` rows | reconciliation runs at startup, before serving (§8.3 step 5) | — | as 5/6/6b | as 5/6/6b |
| 9 | Retry submitted while an earlier attempt is `created`/`running`/`uncertain` | refused: `409 ATTEMPT_IN_FLIGHT` / `409 ATTEMPT_UNCERTAIN` | — | reconciliation first, then re-evaluate | after reconciliation |

**Transaction boundaries `[R]`:** (a) the attempt insert commits **before** `engine.run` is called —
otherwise a crash leaves no evidence a run began; (b) `store.put` is its own durable unit
`[A-repo]`; (c) the status update is a single statement after `put` returns. There is no transaction
spanning the file system and SQLite, and the design does not pretend otherwise.

### 9.6 Reconciliation `[R]` (the answer to "never blindly regenerate")

Runs at startup (§8.3 step 5) and again at the head of every retry request.

For each attempt with `status IN ('created','running')`:

1. **Index scan:** find Realities with `conversation_id`, `parent_id`, `config_hash`,
   `prompt_len == len(prompt_ids)`, `gen_tokens`, `created_at >= attempt.created_at` matching the
   attempt's recorded facts. (Matching is on recorded facts; it is not a heuristic guess at
   similarity.)
2. **Directory scan (case 6b):** look for a `realities/<id>.json` whose `content.prompt_ids_digest`,
   `config.config_hash`, `relation.parent_ids` and `label` match the attempt and which has no index
   row.
3. Outcomes:
   * exactly one hit across (1) ∪ (2) **in the index** → **adopt**: `status='succeeded'`,
     `reality_id`, `reconciled_at`. No generation.
   * exactly one hit in the directory only → `uncertain(ORPHAN_RECORD)`: the record exists but was
     never indexed. **Not retryable**; the UI names the file and states that adopting it is a
     separate decision (§30).
   * zero hits → `failed(PROCESS_EXIT_BEFORE_PERSIST)`: **retryable**.
   * two or more hits → `uncertain(AMBIGUOUS_MATCH)`: **not retryable**; the UI lists the candidate
     ids.

The match window is `created_at >= attempt.created_at` with **no upper bound**, and that is sound only
because a second attempt for the same request cannot exist while this one is `created`/`running`:
§9.10 step 3 returns `409 ATTEMPT_IN_FLIGHT`, and the retry insert is guarded by the unique
`retry_of_attempt_id`. Reconciliation therefore cannot adopt a Reality produced by a later retry.

**Guarantee, stated exactly (no over-claim):**

> Phase 1.12 guarantees **at-most-once persistence per attempt** — no crash window can produce two
> Realities attributed to one attempt — and **at-least-once compute** — a crash before persistence may
> cause the model to run again for the same attempt, and that is accepted and disclosed. It does
> **not** guarantee exactly-once execution, because there is no transaction spanning SQLite and the
> file system `[A-repo]`, and it does not silently resolve an ambiguous outcome.
> `uncertain` is a terminal, human-visible state.

### 9.7 Complete request-field mapping (Blocker 4)

Every field of §5.3, plus v2's proposal. "V" = validation, "P" = plan compilation, "G" = generation.

| # | Field | V | P | G | In attempt? | Why | Retry behaviour |
|---|---|---|---|---|---|---|---|
| 1 | `conversation_id` | yes (context identity) | no | yes (recorded on the Reality) | **yes** | the retried Reality must belong to the same conversation, and context identity is derived from it | reused verbatim |
| 2 | `prompt` | yes — it is the appended text for a continuation, tokenised by the resolver | no | only via the ids | **yes** (`prompt_text`), **and** the resolved ids are stored | text is the human record; ids are the input. Storing text and using ids is the repository's own separation `[A-repo]` (`core/engine.py:90-102`) | **not used as input**; retry passes `prompt_ids` |
| 3 | `config` | yes | **yes** (compiler) | **yes** | **yes** (`config_json`, full) | contains interventions that exist nowhere else for a failed run | reused verbatim; identity-checked (step 4 of §9.10) |
| 4 | `label` | no | no | no (display only — C-26 confirms) | **yes** | the retried Reality should read as the run the user asked for | reused verbatim; the retry relationship is shown from `retry_of_attempt_id`, not by mutating the label |
| 5 | `max_new_tokens` | no | **yes** (cost, positions) | **yes** | **yes** | changes the token budget and therefore the result | reused verbatim |
| 6 | `parent_reality_id` | **yes** | **yes** | **yes** | **yes** | the only correct source of the parent's exact history | reused, then revalidated (steps 5–7) |
| 7 | `relation` | no | no | yes (recorded) | **yes** | a continuation retried as a fork would be a different record | reused verbatim |
| 8 | `guardrail_threshold` | no | no | **yes** (truncation point) | **yes** | changes how many tokens are kept | reused verbatim |
| 9 | `with_guardrail` | no | no | **yes** | **yes** | as above | reused verbatim |
| 10 | `dry_run` | no | **yes** (returns early) | — (never executes) | **no — by construction** | a priced plan is not a generation; recording it as an attempt would let "Retry" silently turn a price into a run | **rejected**: the attempt insert is guarded by `dry_run == False`; T9a-17 asserts no row exists after a dry run |
| 11 | `confirm_plan_digest` | **yes** (409 PLAN_CHANGED) | no | no | **no** — but **`plan_digest` is** | the client's echo is a per-request token; the *plan identity* is what must survive a crash | retry recomputes the plan and compares it to the recorded `plan_digest`; a difference is `409 RETRY_PLAN_CHANGED` with both digests and the reasons. **This is how the price-then-execute discipline survives a restart.** |
| 12 | `continue_from_parent` | **yes** (changes what `prompt` means; requires a parent) | yes (via ids) | yes (via ids) | **yes** (`continuation`) | distinguishes a continuation from a root request | child retry: resolver with `continuation=True`; root retry: recorded-ids path (§9.8) |
| 13 | `prompt_token_ids` | **yes** (validated by the resolver) | yes | yes | **the resolved ids are stored** (`prompt_ids`) | the client's array is an input to validation; the *validated* ids are the durable fact | retry never accepts client ids; it uses the stored ones and re-validates (child) or checks identity/window (root) |
| 14 | `expect_parent_token_count` | **yes** (staleness guard) | no | no | **yes** (`parent_token_count`, the observed value) | a retry must detect that the parent changed while the run was dead | re-checked at retry: mismatch → `422 RETRY_PARENT_CHANGED` |
| 15 | `allow_duplicate` *(v2 proposal, not in the repository `[A-repo]`)* | no | no | no | **no** (only its effect is: the derived `attempt_key`) | it exists solely to let a deliberate identical re-issue bypass the accidental-double-submit guard | not consulted by retry; the stored `attempt_key` is the identity |

**Nothing is excluded "because it is not expected to affect generation."** Each exclusion above is
argued from what the field does.

### 9.8 Root retry vs child retry (Blocker 4, second half)

**The question the audit raises:** can root retry call `core.continuation.resolve(...,
continuation=True, parent=None)`?

**Answer: no.** `[A-repo]` `api/app.py:354-359`: `wants_continuation` is true when
`continue_from_parent` or `prompt_token_ids` is set, and **when `parent is None` the route raises
`CONTINUATION_PARENT_REQUIRED`** before the resolver is reached. The resolver is therefore, by
design, never invoked without a parent. Calling it that way would either raise or (if the check were
bypassed) validate against nothing.

**Child retry `[R]`:** `resolve(parent=..., new_text="", client_ids=stored_ids, continuation=True,
expect_parent_token_count=stored_count, adapter=..., model_identity=..., context_window=...)`, then
assert the returned ids equal the stored ids exactly. Full validation, one implementation.

**Root retry `[R]`:** there is no parent, so the guarantees that matter are (i) the ids are not
re-tokenised, (ii) the model/tokenizer identity is unchanged, (iii) the request still fits the context
window. The repository already has the primitive for (i): `verify_reuse` builds
`BranchRequest(prompt_ids=recorded_ids, token_provenance={"source": "recorded_ids", "exact": True,
…}, parent=None, relation=ROOT, config=…)` `[A-repo]` `core/runtime/transparency.py:436-460`. Root
retry adopts **that exact pattern**, not a new one, and adds (ii) as an explicit identity comparison
and (iii) per C-25:

* If C-25 shows the compiler or engine already enforces the window on the ids path, root retry adds
  nothing and says so.
* If it does not, root retry performs one explicit bound check
  (`len(stored_ids) + max_new_tokens <= context_window`) and the report records that this is the one
  guarantee the root path checks itself, and why.

**Common to both `[R]`:** the retried run records
`token_provenance = {"source": "recorded_ids", "exact": true, "origin": "attempt:<attempt_id>"}`, so a
reader of the record can tell a retry from a fresh request.

### 9.9 Request identity and idempotency

`attempt_key = sha256(canonical_json({conversation_id, parent_reality_id, parent_token_count,
prompt_ids, config_json, label, max_new_tokens, relation, guardrail_threshold, with_guardrail,
continuation, model_id, model_revision, tokenizer_hash, precision}))`.

* A double-clicked Generate produces the same key → `UNIQUE` violation → **409 `DUPLICATE_REQUEST`**
  with the existing `attempt_id` and its `reality_id` if any. **No second generation.**
* A deliberate identical re-issue sets `allow_duplicate: true`, which salts the key with the current
  time so the request is a *new* attempt. Additive and defaulted; a pre-1.12 client is unaffected.
* **A retry would collide with the attempt it retries** — by definition every key field is identical —
  so the retry's own row uses `sha256(base_material + "|retry_of:" + retry_of_attempt_id)`. Because
  `retry_of_attempt_id` is `UNIQUE`, that key is unique by construction and the collision cannot
  occur. Without this rule §9.10 step 9 would violate its own unique constraint on every retry.
  R-10 asserts the retry's `attempt_key` differs from the original's.
* Crash-window idempotency: the key is inserted before generation, so a retry after a crash targets
  the **existing** attempt row (via reconciliation), never a fresh duplicate.

### 9.10 Retry route `[R]`

`POST /api/attempts/{attempt_id}/retry` → `200 {reality, attempt: {attempt_id, retry_of}}`

| # | Step | Failure |
|---|---|---|
| 1 | **Reconcile** this attempt (§9.6) | — |
| 2 | Load attempt | `404 ATTEMPT_NOT_FOUND` |
| 3 | `status == failed` | `409 ATTEMPT_NOT_FAILED` (`created`/`running` → `409 ATTEMPT_IN_FLIGHT`; `uncertain` → `409 ATTEMPT_UNCERTAIN` with the reason; `succeeded` → `409 ALREADY_SUCCEEDED` with `reality_id`) |
| 4 | No row with `retry_of_attempt_id == attempt_id` | `409 ALREADY_RETRIED` (+ `existing_reality_id`) |
| 5 | Identity equality (model id/revision, tokenizer hash, precision) | `422 RETRY_IDENTITY_MISMATCH` (`expected`, `actual`) |
| 6 | If a parent is recorded: it exists **and** `total_len == parent_token_count` | `422 RETRY_PARENT_MISSING` / `422 RETRY_PARENT_CHANGED` |
| 7 | **Child:** resolve with the stored ids (full validation). **Root:** recorded-ids path (§9.8) with identity + window check | `422` with the resolver's own `ContinuationRefused.as_dict()`, or `422 RETRY_IDS_DIVERGED` if the resolved ids differ from the stored ones |
| 8 | Re-price: compile the plan for the recorded request, compare to `plan_digest` | `409 RETRY_PLAN_CHANGED` (`expected`, `actual`, `reasons`) |
| 9 | Insert the retry's attempt row (`created` → `running`), `retry_of_attempt_id=attempt_id` | `409 ALREADY_RETRIED` (unique violation under a concurrent double-retry) |
| 10 | `engine.run(...)` on the stored ids | engine failures are recorded, never invented by the route |
| 11 | Persist the Reality, then update the status | store failure → `500`; the original record is untouched either way |

**The original failed Reality is never modified** — no `put`, no transition, no field write. T9a-13
asserts byte-equality of its stored document before and after.

### 9.11 What the UI is told `[R]`

`GET /api/reality/{reality_id}/attempt` → `200`:

```json
{"reality_id": "r-…",
 "attempt": {"attempt_id": "a-…", "status": "failed", "created_at": 1.7e9,
             "retry_of": null, "config_hash": "sha256:…"},
 "retryable": true, "reason": null,
 "retried_by": null,
 "uncertain": null}
```

`retryable` is computed server-side from §9.10 steps 3–6, so button and endpoint cannot disagree.
`reason` ∈ `ATTEMPT_NOT_RECORDED | IN_FLIGHT | UNCERTAIN | ALREADY_RETRIED | ALREADY_SUCCEEDED |
PARENT_MISSING | PARENT_CHANGED | IDENTITY_MISMATCH | NOT_FAILED`. `uncertain` carries
`{reason, candidate_reality_ids, orphan_path}` for the two `uncertain` kinds.

**Legacy realities** (no attempt row) are `retryable: false, reason: "ATTEMPT_NOT_RECORDED"` — the
card says so and says what to do instead. **No prompt is fabricated; no text is re-tokenised; no
attempt is reconstructed.**

### 9.12 Investigations required for §9

C-11, C-12, C-13, C-25, C-26, C-27, C-28, C-30 (§6).

---

## 10. Verify architecture

### 10.1 What the endpoint is and is not `[A-repo]` — see §5.5

| Claim | True? |
|---|---|
| Re-runs the recorded prompt ids from a clean root and compares | **yes** — a cache-free recomputation |
| Verifies token provenance | **no** — provenance is enforced at write time (I-2) |
| Verifies exact continuation reuse | **partly** — it is evidence *about* reuse |
| Replays a stored generation | **no** — it generates again |
| Works without a model | **only on the stub**, where its own `caveat` says the comparison is meaningless |
| Creates a new Reality | in memory only; **not persisted**, so `clean_reality_id` dangles |
| Mutates the Reality | **no** — one appended event |
| Available for every Reality | **no** — 422 unless `cache_mode == reused` |

### 10.2 Naming `[R]`

The action is **"Verify reuse"**, never "Verify"/"Validate"/"Provenance", with the subtitle
*"Re-runs the recorded prompt ids from a clean root and compares the generated ids. Costs one
generation."* Result chips: **"reuse verified"**, **"reuse NOT verified"**, **"verification not
applicable — nothing was reused"**, **"verification unavailable — steering specification not
recoverable"**, **"verification failed — <code>"**. Never a bare "Verified".

### 10.3 The defect and the fix `[R]` (subject to C-1)

`_config_from` must stop defaulting silently:

```
if reality.resolved_masks is non-empty and reality.active_specs is empty:
    raise CapabilityUnsupported(
        "the steering specification for this run is not recorded in a form the verifier can
         rebuild; a comparison would run a different configuration", …)
```

Effect: HTTP 422 `VERIFICATION_NOT_APPLICABLE` with that message, rendered as the fourth chip.
Equivalence claim to be proved by test (C-15). Scope guard: the **only** change to `core/` in this
phase; no generation path; no stored record affected. If C-1 shows a frozen test pins the old
behaviour, the guard is **dropped** and the action ships disabled for spec'd runs — reported, not
improvised.

### 10.4 The comparison run is not persisted — deliberately `[R]`

`clean_reality_id` is returned but unreachable (§5.5 item 4). Phase 1.12 does not persist it: a click
must not write records or grow a conversation. The UI never links to it (T9b-12 asserts no anchor
points at it). Persisting it is a §30 follow-up.

### 10.5 Behaviour contract `[R]`

| Aspect | Specification |
|---|---|
| Does | re-executes the recorded ids as ids, from a root with no parent, with the config rebuilt from the record; compares generated ids |
| Does not | verify provenance or the parent chain; persist the replica; change the Reality; run without generating |
| State change | one appended `verification.completed` event |
| New Reality | in memory only |
| Evidence | `verified`, `shared_prefix_tokens`, `first_divergence`, `cost.extra_generations`, `caveat` verbatim, timestamp |
| Success | chip + numbers + caveat |
| Failure | the endpoint's own `code` verbatim; no retry loop |
| Missing data | disabled with the reason |
| On the stub | available; the caveat is shown with the result; "verified" never appears unqualified |

### 10.6 Investigations for §10

C-1, C-10, C-14, C-15 (§6).

---

## 11. SQLite and whole-store migration architecture

### 11.1 What v1 and v2 got wrong

* v1: "copy the directory if the destination is empty" — unsafe under WAL, live writers,
  interruption, and it would have silently disabled itself after a failed attempt (Blocker 1).
* v2: fixed the database snapshot, but still **assumed** no writer touched the JSON, checkpoint or
  events files during the copy (Blocker 2), and still let a failed migration be poisoned by the
  destination it created (Blocker 1).

### 11.2 The invariant this section must establish

> **A destination is promoted only if it is a consistent point-in-time image of the source store, and
> the source's data is unchanged by the operation.** Anything less is refused, and refusal always
> leaves both the source and the destination untouched and the next attempt possible.

### 11.3 Destination identity `[R]` (new in v3 — this is what makes Blocker 1 solvable)

A store is identified by a **provenance marker** written inside it, `.noema-store.json`:

```json
{"schema": 1, "origin": "fresh" | "migrated", "created_at": 1.7e9,
 "created_by": "noema/<version>", "migration": {"state": "completed", "source": "/tmp/noema-store",
 "completed_at": 1.7e9, "counts": {...}}}
```

| Destination observation | Classification | Meaning |
|---|---|---|
| path does not exist | `DEST_ABSENT` | nothing there |
| exists, empty directory | `DEST_EMPTY` | safe to replace by promotion |
| marker `origin: "fresh"` | `DEST_OURS_FRESH` | a store this build created when migration was not required |
| marker `origin: "migrated"`, `migration.state == "completed"` | `DEST_OURS_MIGRATED` | a completed import |
| marker `origin: "migrated"`, any other state | `DEST_CORRUPT_MARKER` | hand-edited or interrupted outside the protocol → treat as foreign |
| no marker, but `index.sqlite3` or `realities/*.json` present | `DEST_LEGACY_STYLE` | a pre-1.12 store: **user data**, never overwritten |
| any other content | `DEST_UNKNOWN_CONTENT` | foreign files: refuse, delete nothing |

**This is the mechanism that defeats the v2 trap:** an empty directory is `DEST_EMPTY`, not
"populated", and under D-6 the application never creates one while a migration is unresolved — so
"we created an empty store and then mistook it for the user's store" cannot happen.

### 11.4 Establishing exclusive access or a proven-consistent snapshot (Blocker 2)

**Facts first `[A-repo]`:** the repository has **no store-wide lock**; SQLite's locking covers only
`index.sqlite3`; the JSON record, checkpoint index, artifacts and `events.jsonl` are independently
atomic per file with no cross-file coordination (§5.1). Therefore the backup API snapshots the
database **and nothing else**, and a migration must either exclude writers by protocol or prove that
none wrote during the copy.

**Layered design `[R]`, in this order:**

**L0 — Store-write lock (SWL), proposed, approval-gated as G-9.** A `store.lock` file acquired with
`os.open(..., O_CREAT|O_EXCL)` by any process that opens a store for writing, released on close;
migration acquires it in `migrate` mode. **This is a compatibility change**: it requires every writer
in `RealityStore`, `CheckpointStore` and the application factory to honour it, and **it cannot bind
builds released before it exists**. Consequence, stated plainly: for a legacy store written by an
older build, SWL is *evidence of the absence of a new-style writer*, never proof. G-9 is therefore
**not required for 1.12** — the layers below stand without it — and is recorded as a forward
improvement with its own ADR.

> **Read before locking.** A database that cannot be *read* is not a database that is *busy*:
> `sqlite3.DatabaseError` is `FAILED:INTEGRITY`, and only a lock failure is `SOURCE_BUSY`.
> Mapping corruption to "busy" would send the operator hunting for a process that does not exist.

**L1 — SQLite exclusion probe.** Open the source with `mode=ro`; then open a **separate**
`mode=rw` connection with `busy_timeout=2000`, issue `BEGIN IMMEDIATE`, then `ROLLBACK`. Success
proves no other connection held a write lock at that instant. Failure → **`SOURCE_BUSY`**, refuse.
Honest note: `BEGIN IMMEDIATE` acquires a lock and may touch `-shm`/`-wal` bookkeeping; it writes no
page of the database and no `PRAGMA` that changes state is issued.

**L2 — Source manifest, before and after the copy.** M1 = for every file in the source tree:
`(relative_path, size, mtime_ns)`, plus `sha256` for the two small mutable metadata files
(`events.jsonl`, `checkpoints/checkpoints.json`). Copy. M2 = the same measurement. **Promotion
requires M1 == M2.** Any difference — a changed file, a *new* file, a removed file — is
**`SOURCE_CHANGED`**: no promotion, staging retained, state reported.
*Why this is sound for a consistent snapshot:* if no file changed between M1 and M2, then every file
copied equals its state at M1 = M2, and the database snapshot (taken inside that window by the backup
API) is a consistent point of that same unchanged state. File-level consistency plus row/file
consistency (§11.5 step 3) plus `integrity_check` (§11.6) is the proof; no assumption about other
processes is needed.
*Sidecars are excluded from that comparison, and the exclusion is deliberate:* a read-only
open of a WAL database can create `-shm`/`-wal` **in the source**, so "any new file" would make
the migration detect itself as a concurrent writer and fail every WAL store. The source
connection is opened **before** M1 so our own sidecar is not counted; sidecar creation and
modification are reported as P2/P3 (§11.12) and the database's *logical* content stays proven
unchanged by P4. *(Found by implementing this section — see
`docs/PHASE_1_12_IMPLEMENTATION_REPORT.md` §5.)*

*Residual limitation, stated rather than hidden:* an in-place rewrite that preserves both size and
`mtime_ns` would evade the manifest. The plan argues this is acceptable because (a) Reality records
are **write-once** and never rewritten `[A-repo]`, (b) `events.jsonl` only appends, so a write changes
its size, and (c) it is hashed in full, and (d) the database is covered by the backup API rather than
by the manifest. An optional strict mode (`NOEMA_MIGRATE_STRICT=1`) hashes **every** file in both
passes at O(store size) cost, for users who want the stronger statement.

**L3 — Quiescence confirmation.** If L0 is unavailable (the normal case for a legacy store) **and**
the newest source `mtime` is within `NOEMA_MIGRATION_QUIET_SECONDS` (default 120) of the start time,
the state is **`SOURCE_UNVERIFIED`** and migration is refused unless the operator sets
`NOEMA_MIGRATE_CONFIRM_QUIESCENT=1`. This is the "do not rely on an unverified assumption that no
other process is running" requirement, made explicit and auditable rather than assumed.

**L4 — Refusal is always safe.** Any of `SOURCE_BUSY`, `SOURCE_UNVERIFIED`, `SOURCE_CHANGED` →
nothing is promoted; under D-6 the product does not start against an empty destination; the source is
untouched; the next start retries from scratch.

### 11.5 Snapshot procedure `[R]`

1. **Preconditions:** destination identity (§11.3) is `DEST_ABSENT` or `DEST_EMPTY`; free space ≥
   source size × 1.1 + 32 MiB; L1 passed; L3 satisfied or confirmed.
2. **M1** (§11.4 L2).
3. **Database:** `sqlite3.connect("file:<src>/index.sqlite3?mode=ro", uri=True)` →
   `backup()` into `<staging>/index.sqlite3`. Never copy `-wal`/`-shm` by hand; never `immutable=1`
   (unsafe with a writer).
4. **Non-database files, by denylist rather than allowlist:** every file except
   `index.sqlite3`, its sidecars (`-wal`, `-shm`, `-journal`) and `*.tmp`. This covers
   `realities/*.json`, `events.jsonl` (drop a trailing incomplete line **in the copy only**),
   `checkpoints/checkpoints.json`, `checkpoints/backend-index.json` — which an allowlist
   omitted, losing the checkpoint-id → artefact mapping — and `checkpoints/artifacts/**`, plus
   any artefact a later phase adds. Symlinks or hard links pointing outside the store →
   `FAILED:LINKED_ARTIFACT` (C-9).
5. **M2** and compare (§11.4 L2). Inequality → `SOURCE_CHANGED`.
6. **Internal consistency:** every index row has a readable staged file whose `reality_id` equals its
   filename stem; orphan files (present on disk, absent from the index) are copied and counted.
   *Why the ordering is safe:* records are immutable and never deleted, so a file that existed at
   snapshot time still exists at copy time. An orphan means a `put()` interrupted between the rename
   and the index insert `[A-repo]` — inert for reads, and reported.
7. **Validation** (§11.6), then **promotion** (§11.6).

### 11.6 Validation and atomic promotion `[R]`

| # | Check | Failure state |
|---|---|---|
| 1 | `PRAGMA integrity_check` on the staged DB returns exactly `ok` | `FAILED:INTEGRITY` |
| 2 | `PRAGMA foreign_key_check` returns no rows (no FKs exist today; run it anyway) | `FAILED:FOREIGN_KEY` |
| 3 | Expected tables: `realities` required; `conversation_meta`/`attempts` optional | `FAILED:SCHEMA` |
| 4 | Row/file consistency (§11.5 step 6) | `FAILED:CONSISTENCY` |
| 5 | `RealityStore(staging)` opens; `count()` matches the snapshot; 3 sampled **indexed** records load and pass their own invariant checks (an orphan file is counted by gate 4, not loaded — it has no index row) | `FAILED:STORE_UNOPENABLE` / `FAILED:RECONSTRUCT` |
| 6 | `checkpoints.json` parses, its schema version is understood, every listed artifact exists | `FAILED:CHECKPOINT_INDEX` |
| 7 | Source manifest unchanged (M1 == M2) | `FAILED:SOURCE_CHANGED` |
| 8 | Free space check (before any write) | `FAILED:INSUFFICIENT_SPACE` |

Promotion:

1. Write `<staging>/.noema-store.json` with `origin: "migrated"`, `migration.state: "completed"`, the
   counts, the manifest digests and the tool version; `fsync` it. **The completion marker exists
   before the destination does** — so a destination can never exist in a state that reads as
   "completed" without having been validated, and never exists at all without it.
2. `os.replace(staging, dest)` — only when `dest` is `DEST_ABSENT`; when `DEST_EMPTY`, `rmdir` it
   first (fails harmlessly if not empty → `DEST_UNKNOWN_CONTENT`).
3. `fsync` the parent directory on POSIX; best-effort on Windows (F2, §22).

**A store without `.noema-store.json` is never described as migrated.** Pre-1.12 stores are
`DEST_LEGACY_STYLE` — user data, never overwritten, never claimed as ours.

### 11.7 State machine `[R]`

```
start
 ├─ NOEMA_STORE_DIR set ─────────────────────────────────► NOT_REQUIRED_ENV   (no source inspection*)
 ├─ no legacy source ────────────────────────────────────► NOT_REQUIRED_NO_SOURCE
 ├─ destination is OURS_MIGRATED / LEGACY_STYLE ─────────► DEST_POPULATED     (nothing to do)
 ├─ destination LEGACY_STYLE **and** source present ─────► DEST_POPULATED_AND_SOURCE_PRESENT  (conflict)
 ├─ destination UNKNOWN_CONTENT / CORRUPT_MARKER ────────► DEST_UNKNOWN_CONTENT
 ├─ lock file exists ────────────────────────────────────► LOCK_BUSY
 ├─ staging exists with state != completed ──────────────► INTERRUPTED → delete own staging → retry
 ├─ source unreadable / not a dir / no index.sqlite3 ────► SOURCE_INVALID | SOURCE_INCOMPLETE | SOURCE_UNREADABLE
 ├─ L1 probe fails ──────────────────────────────────────► SOURCE_BUSY
 ├─ L3 unsatisfied and unconfirmed ──────────────────────► SOURCE_UNVERIFIED
 └─ otherwise ─► PREPARING → SNAPSHOT_OK → STAGED → VALIDATED → PROMOTED → COMPLETED
                     └──────── any failure ─► FAILED(<reason>)   (staging retained, never promoted)
```

\* `NOT_REQUIRED_ENV` still *inspects* for the health warning `legacy_store_present_but_ignored`; it
never reads or copies it.

| State | Product-visible meaning |
|---|---|
| `NOT_REQUIRED_ENV` | an explicit override is in force; migration will never run |
| `NOT_REQUIRED_NO_SOURCE` | nothing to import |
| `DEST_POPULATED` | a store already exists here; it is used |
| `DEST_POPULATED_AND_SOURCE_PRESENT` | two candidate stores; **the user must choose** — refusing to guess |
| `DEST_EMPTY` / `DEST_ABSENT` | candidates for promotion |
| `LOCK_BUSY` | another migration holds the lock |
| `INTERRUPTED` | a previous attempt stopped; recovered automatically in this startup |
| `SOURCE_*` | the source cannot be imported safely right now |
| `FAILED(<reason>)` | validation or copy failed; **the source is intact and the next attempt is possible** |
| `COMPLETED` | the destination is a validated import |

### 11.8 Health reporting rules `[R]`

* `migration.state` may be **`completed`** only when read from a destination marker with
  `origin: "migrated"` and `state: "completed"`. No other path may produce that value.
* While a migration is unresolved, health is served by the degraded mode (§11.10) or not served at
  all (fail-closed exit) — never by a normal-mode server reporting success.
* Health always includes `store_dir`, `store_dir_source`
  (`env | default | legacy_readonly`), `store_dir_created`, `store_dir_warnings`,
  `legacy_store_present`, and `migration: {state, source, destination, completed_at, reason, counts}`.

### 11.9 Startup cost `[R]`

Migration runs **synchronously during startup**, before the store is opened (§8.3), because a
background migration would race the writes it is meant to precede. Consequence: one slow start for a
large legacy store; the duration must be measured and reported. Non-blocking migration is a §30 item.

### 11.10 Startup lifecycle policy — every state, exactly (Blocker 1)

**Rule that governs the table:** while a legacy store is pending and the migration is unresolved,
**the destination is not created, opened or written.** The process either exits non-zero or serves a
degraded, read-only view of the *legacy* store.

| Migration state | Destination created? | Startup outcome | Exit code | Health `store_dir_source` | Recovery without touching the source |
|---|---|---|---|---|---|
| `NOT_REQUIRED_ENV` | yes (create + marker `fresh`) | normal | 0 | `env` | — |
| `NOT_REQUIRED_NO_SOURCE` | yes (create + marker `fresh`) | normal | 0 | `default` | — |
| `COMPLETED` | already (promoted) | normal, on imported data | 0 | `default` | — |
| `DEST_POPULATED` | already | normal, on the existing store | 0 | `default` | set `NOEMA_STORE_DIR` to use a different store |
| `DEST_POPULATED_AND_SOURCE_PRESENT` | **no** | **fail closed**, message names both paths and the two options | 4 | — | (a) set `NOEMA_STORE_DIR` to the store you want; or (b) set `NOEMA_MIGRATION_SKIP=1` to declare the destination authoritative (approval-gated, G-11) |
| `DEST_UNKNOWN_CONTENT` / `DEST_CORRUPT_MARKER` | **no** | **fail closed**, message names the offending directory | 4 | — | move the foreign directory aside yourself, then restart; or set `NOEMA_STORE_DIR` |
| `LOCK_BUSY` | **no** | **fail closed** | 3 | — | verify no NOEMA process is running, delete `<dest>.lock`, restart; or set `NOEMA_STORE_DIR` |
| `SOURCE_BUSY` | **no** | **fail closed** | 3 | — | stop the other process, restart; or set `NOEMA_STORE_DIR` |
| `SOURCE_UNVERIFIED` | **no** | **fail closed** | 5 | — | set `NOEMA_MIGRATE_CONFIRM_QUIESCENT=1` **after** confirming nothing else is running, restart; or set `NOEMA_STORE_DIR` |
| `SOURCE_INVALID` / `SOURCE_INCOMPLETE` / `SOURCE_UNREADABLE` | **no** | **fail closed**, message names the path and the OS error | 4 | — | inspect/repair the source; or set `NOEMA_STORE_DIR`; or `NOEMA_MIGRATION_SKIP=1` |
| `INTERRUPTED` | **no** (until the retry resolves) | **automatic retry within this startup**: delete own staging (§29 G-4), re-run the migration | 0 on success, otherwise the failure's code | `default` on success | none needed |
| `FAILED(INTEGRITY|FOREIGN_KEY|SCHEMA|CONSISTENCY|STORE_UNOPENABLE|RECONSTRUCT|CHECKPOINT_INDEX|SOURCE_CHANGED|INSUFFICIENT_SPACE|PROMOTION|LINKED_ARTIFACT)` | **no** | **fail closed**, message names the failure and the retained staging path | 6 | — | fix the cause (space, the source, a linker, a live writer), restart — **the next attempt is always possible**; or `NOEMA_STORE_DIR`; or `NOEMA_MIGRATION_SKIP=1` |
| any unresolved state, with `NOEMA_START_DEGRADED=1` | **no** | server starts in **degraded read-only** mode: reads are served from the **legacy store opened `mode=ro`**, every mutating route answers **503 `STORE_NOT_READY`** | 0 | `legacy_readonly` | same as the row above; degraded mode is a view, not a fix. **Requires a read-only store mode — see C-31; if that needs more than a constructor parameter, degraded mode is dropped and this row becomes the fail-closed exit** |

`NOEMA_MIGRATION_SKIP=1` starts with a fresh store and records in its marker that a legacy source was
deliberately ignored. It is an explicit, logged, **approval-gated** escape hatch (G-11) — never a
default, and never inferred by the code.

**Degraded mode is deliberately narrow `[R]`:** it does not create the destination, it opens the
source read-only, and it refuses writes rather than buffering them somewhere that would later be
mistaken for the store. Its purpose is "your data is still here, and here is why I cannot import it
yet", not silent normal operation.

### 11.11 Recovery runbook `[R]` (shipped as documentation in T6c/T10)

| Symptom (exit code) | Read this first | Do this | Never do this |
|---|---|---|---|
| 3 — lock/busy | `health.migration.state`; the lock path in the message | confirm no NOEMA process is running; delete `<dest>.lock`; restart | do not delete the lock while a process runs |
| 4 — destination conflict | the two paths in the message | choose one store: set `NOEMA_STORE_DIR`, or move the foreign directory aside yourself | do not delete the source; the product never does |
| 5 — source unverified | the newest mtime in the message | stop any other NOEMA instance, then `NOEMA_MIGRATE_CONFIRM_QUIESCENT=1` | do not set the variable hoping it will work |
| 6 — validation failure | `health.migration.reason` and the staging path | free space / fix the source / remove the stray symlink; restart | do not edit files inside the staging directory |
| any | — | `NOEMA_STORE_DIR=<somewhere-else>` always starts the product independently | — |

### 11.12 Source-provenance claims — exactly what is measured and reported (Correction 6)

v2 said "source byte-identical". That is stronger than what can be guaranteed once SQLite may create a
sidecar. v3 separates five claims:

| # | Claim | Guarantee | How it is measured | What the report contains |
|---|---|---|---|---|
| **P1** | The **content of every pre-existing source file is unchanged** | **guaranteed** | `sha256` of every pre-existing file before and after (strict mode) or size+`mtime_ns` for immutable records plus full hashes of `events.jsonl` and `checkpoints.json` (default mode) | file count, total bytes, and a boolean "all pre-existing contents identical"; on strict mode, the hash list |
| **P2** | **New files may be created** by SQLite in the source directory | **possible, reported, not prevented** | full directory listing after the operation compared to before | the exact list of created paths with sizes, and the classification `sqlite_sidecar` (`-shm`, `-wal`) vs `unexpected` |
| **P3** | **Existing sidecars may be modified** | **possible, reported** | size/`mtime_ns` of pre-existing `-shm`/`-wal` before and after | which sidecars changed and by how much |
| **P4** | **Logical database content is unchanged** | **guaranteed** | `mode=ro` connection before and after: `PRAGMA integrity_check`, `SELECT COUNT(*) FROM realities`, and the row-count of each table | the two readings, identical |
| **P5** | **Filesystem metadata** (`atime`, directory `mtime`) | **not claimed** | not measured | the report says so explicitly |

So the honest sentence is:

> The migration does not modify the source store's data: every pre-existing file's content and the
> database's logical content are unchanged, and the operation reports any file SQLite creates in the
> source directory. It does not claim a byte-identical *directory* — read-only WAL access may create
> or touch a `-shm` sidecar — and it does not claim access-time preservation.

**No `PRAGMA` that changes state (`wal_checkpoint`, `journal_mode`, `VACUUM`) is ever executed against
the source.** `mode=ro` guarantees SQLite writes no database page. This is exactly why P4 is
separated from P1/P2/P3: the *data* is provably untouched; the *directory listing* may legitimately
gain a sidecar, and claiming otherwise would be a false statement.

### 11.13 Migration test matrix (canonical IDs — see §20.3)

`M-01…M-20` cover the brief's 20 scenarios; `M-14a/M-14b` split integrity-of-the-copy from
consistency-of-the-tree; `S-01…S-09` cover the startup policy of §11.10; `E-01…E-07` cover exclusive
access of §11.4. All are listed once, in §20.3, with tier and determinism.

---

## 12. Persistent storage and application factory

### 12.1 Path resolution and the creation policy `[R]`

```
if NOEMA_STORE_DIR is set and non-empty:      → that path                    (source: "env")
elif sys.platform == "win32":                  → %LOCALAPPDATA%\NOEMA         (missing var → StoreDirUnavailable)
elif sys.platform == "darwin":                 → ~/Library/Application Support/NOEMA
else:  XDG_DATA_HOME if set and non-empty      → $XDG_DATA_HOME/noema
       else                                    → ~/.local/share/noema
```

* **No silent ephemeral fallback.** An unusable directory raises `StoreDirUnavailable` with the path
  and the OS error. A product that quietly forgets everything in a temp directory is the bug this
  phase exists to fix. `[R]`
* **Creation policy (this is what G-8 now describes exactly):** the default directory is created
  **only** in the paths of §11.10 whose "Destination created?" column says *yes* — i.e.
  `NOT_REQUIRED_ENV`, `NOT_REQUIRED_NO_SOURCE`, and (as the promoted staging directory itself)
  `COMPLETED`. It is **never** created in any `LOCK_BUSY`, `SOURCE_*`, `DEST_*`-conflict,
  `FAILED`, `INTERRUPTED`, or degraded-mode path. `NOEMA_MIGRATION_SKIP=1` also creates it, and
  records the skip in the marker.
* **Health** additions (additive only, C-8 gates it):
  `store_dir`, `store_dir_source` (`env | default | legacy_readonly`), `store_dir_created`,
  `store_dir_warnings` (`onedrive_synced_path` when the resolved path contains a
  `OneDrive`/`Dropbox`/`Google Drive` segment), `legacy_store_present`
  (`bool`, plus `legacy_store_present_but_ignored` when an override is in force), and
  `migration {state, source, destination, completed_at, reason, counts, staging_path}`.
* **Test isolation `[R]`:** every test sets `NOEMA_STORE_DIR` (or passes `store_dir=`). T6a-01/-02
  prove that import and the CPU suite create nothing under a temp `HOME`.

### 12.2 The factory `[R]`

* `create_app(store_dir: str | None = None) -> FastAPI` remains the single constructor, callable
  repeatedly in one process.
* **Remove module-level `app = create_app()`**, or replace it with a documented lazy shim only if C-2
  shows a documented entry point that requires `api.app:app`; every documented command is updated in
  the same commit.
* Startup/lifespan order is §8.3 verbatim: parse → resolve → migrate → open → reconcile → serve.
  The store is opened **after** migration resolution, never before.

### 12.3 Known call sites `[A-repo]`

| Fact | Consequence |
|---|---|
| `api/app.py:597` `app = create_app()` | import creates a store today; with the new default it would create the user's data directory |
| `tests/integration/test_coverage_consistency.py:134,167` call `create_app()` bare | both get `tmp_path` **before** the default changes (C-3) |
| `README.md:126` documents `uvicorn api.app:create_app --factory` | already factory-shaped |
| `docs/FRONTEND_GUIDE.md:54` documents `uvicorn api.app:app` | update if the module-level app goes |
| `tests/browser/test_ui_browser.py:97` sets `NOEMA_STORE_DIR` | the browser suite is already isolated |
| historical phase reports cite `api.app:app` | **do not rewrite historical reports**; only current guides change |

### 12.4 Investigations for §12

C-2, C-3, C-16, C-17, C-29 (§6).

---

## 13. Conversation data model

### 13.1 What a conversation is `[R]`

> A conversation is the set of Realities sharing a `conversation_id`. It exists iff at least one
> Reality with that id is stored. Forks and continuations inherit the id from their parent at
> creation `[A-repo]` (`core/engine.py:216`), so the id is the single grouping key and no new source
> of truth is introduced.

| Field | Derivation |
|---|---|
| `reality_count` | `COUNT(*)` |
| `first_created_at` / `last_created_at` | `MIN`/`MAX(created_at)` |
| `root_reality_id` | row with `parent_id IS NULL`, lowest `(turn_index, created_at)`; `NULL` + a warning if none |
| `states` | `{state: count}` — no interpretation |
| `hidden` | `conversation_meta.hidden_at IS NOT NULL` |
| `title`, `title_source` | user title if present, else derived (§13.3) |

Orphan/malformed: a row whose file is missing is skipped with a `warnings` entry (the list must not
500 because a file was deleted by hand). A conversation with no identifiable root still lists.

### 13.2 `conversation_meta` `[R]`

```sql
CREATE TABLE IF NOT EXISTS conversation_meta (
  conversation_id TEXT PRIMARY KEY,
  title           TEXT,          -- NULL = no user title
  title_set_at    REAL,
  hidden_at       REAL,          -- NULL = visible
  created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_meta_hidden ON conversation_meta(hidden_at);
```

| Concern | Resolution |
|---|---|
| Primary key | `conversation_id` — same key as `realities`; no surrogate |
| Unique constraints | PK is sufficient |
| Foreign keys | **none**: a FK to `realities(conversation_id)` is impossible (not unique there) and a separate conversations table would create a second source of truth. Integrity rule: *drive every listing from `realities`*, so metadata without realities is invisible; tested |
| Indexing | `idx_meta_hidden`; the join is on a PK |
| Create race | `INSERT … ON CONFLICT DO NOTHING` |
| Rename race | single `UPDATE`; last write wins (single-user product) |
| Hide race | `UPDATE … SET hidden_at=? WHERE conversation_id=? AND hidden_at IS NULL` — idempotent |
| Missing metadata | every row optional; a conversation without metadata is visible and derives its title |
| Migration / version | `CREATE TABLE IF NOT EXISTS` at open; if C-18 finds a schema marker, register it there |
| Backward compatibility | an older build queries `realities` only and ignores the table; tested with a pre-T2 store fixture |

Transaction boundaries: each mutating route performs exactly one statement in autocommit and returns
after commit; no multi-statement transaction exists in this phase.

### 13.3 Title derivation `[R]`

* **Input:** `content.prompt_token_ids` of the conversation's root Reality, decoded through the live
  adapter — the same derivation the engine applies to `text` `[A-repo]` (`core/engine.py:580`,
  policy stated at `core/reality/model.py:14`).
* **Normalisation:** decode → `splitlines()[0]` → collapse internal whitespace → strip → truncate to
  72 codepoints → append `…` only when truncated.
* **Empty prompt:** `"Untitled conversation · N realities"`, `title_source: "derived_fallback"`.
* **Decode failure / missing ids / no adapter:** the same fallback with `title_source:
  "unavailable"` plus a row warning. **The list never 500s because a tokenizer is missing.**
* **Legacy records without ids:** `unavailable`; never reconstructed from `content.text`.
* **Never** derived from `content.text` (that is `decode(generated_ids)` `[A-repo]`); T3-09 pins it.
* **Not persisted:** recomputed per list request, bounded by `limit` ≤ 200; T4-06 measures the cost.
* **User titles win permanently:** renaming sets `title_set_at`; derivation is not consulted
  afterwards (T3-10).

### 13.4 Investigations for §13

C-18, C-19, C-26 (§6).

---

## 14. API contracts

### 14.1 Conventions `[A-repo]` + `[R]`

`/api/` prefix (the shipped surface, not the historical `/v1/…` proposal); errors as
`HTTPException(detail={"code", "detail", …})` per the existing pattern; contract tests continue the
numbering **API-10 … API-17**; existing routes keep their exact shapes.

### 14.2 `GET /api/conversations`

Query: `limit` (1…200, default 50), `cursor` (opaque). `200`:

```json
{"conversations": [
   {"conversation_id": "conv-…", "title": "Explain cache reuse …", "title_source": "derived",
    "reality_count": 6, "first_created_at": 1712345678.1, "last_created_at": 1712345999.2,
    "root_reality_id": "r-…", "states": {"completed": 6}, "hidden": false}],
 "count": 1, "next_cursor": null, "warnings": []}
```

Ordering `last_created_at DESC, conversation_id DESC`; keyset pagination
(`cursor = base64(json({"t":last_created_at,"c":conversation_id}))`); invalid cursor → `422
INVALID_CURSOR`; `limit > 200` → `422 LIMIT_TOO_LARGE`; hidden excluded unless `include_hidden=true`
(§14.7); a conversation whose activity changes moves to the front — documented, not hidden.

### 14.3 `GET /api/conversations/{id}`

`200` one summary (with `hidden`); `404 CONVERSATION_NOT_FOUND` if no Reality shares the id. **Hidden
→ `200` with `hidden: true`** — hidden ≠ nonexistent.

### 14.4 `POST /api/conversations/{id}/title`

`{"title": "…"}` (stripped, 1–120) → `200 {conversation_id, title, title_source: "user"}` ·
`422 TITLE_INVALID` · `404`. Idempotent; one `UPDATE`; no Reality touched.

### 14.5 `DELETE /api/conversations/{id}`

Hide → `200 {conversation_id, hidden: true, hidden_at, records_retained: true, reality_count}` ·
`404`. Idempotent (second call returns the original `hidden_at`). **No record is removed; the
response says so.**

### 14.6 `POST /api/conversations/{id}/unhide`

`200 {conversation_id, hidden: false}` · `404`. The minimal reversibility D-1 allows; surfaced only
from the deep-link notice (§15.3), not as a panel action.

### 14.7 Hidden-resource policy `[R]`

| Surface | Hidden conversation |
|---|---|
| `GET /api/conversations` | excluded unless `include_hidden=true` |
| `GET /api/conversations/{id}` | 200 with `hidden: true` |
| `POST .../title`, `POST .../unhide` | allowed (explicit id = intent) |
| `GET .../export` | allowed; the bundle records `hidden: true` |
| `GET /api/conversation/{id}`, `/api/graph/{id}`, replay | **unchanged** — hiding is a listing concern |
| `DELETE` twice | 200 both times |

### 14.8 `GET /api/conversations/{id}/export`

```json
{"export_version": 1, "exported_at": 1.7e9,
 "tool": {"name": "noema", "version": "<build field or null>"},
 "conversation": {"conversation_id","title","title_source","hidden","reality_count",
                  "first_created_at","last_created_at","root_reality_id"},
 "realities": [ /* Reality.as_dict() exactly as stored */ ],
 "relationships": [{"parent_id","child_id","relation","fork_at_token","turn_index"}],
 "warnings": []}
```

Exactly one conversation (T5-09 leak test); deterministic (`sort_keys=True`, ordered by
`(turn_index, created_at, reality_id)`); includes token provenance (`prompt_token_ids`, `token_ids`,
`prompt_ids_digest`) because export without ids is a transcript, not a record; no secrets, no
environment values, no absolute paths (T5-11); unreadable records go to `warnings` and the export
still returns 200 — a partial export that says it is partial beats a 500.

### 14.9 Health additions

`store_dir`, `store_dir_source` (`env|default|legacy_readonly`), `store_dir_created`,
`store_dir_warnings`, `legacy_store_present`, `migration {state, source, destination, completed_at,
reason, counts, staging_path}` — additive; existing keys untouched (C-8). **`migration.state ==
"completed"` may only be produced from a destination marker** (§11.8).

### 14.10 Readiness and refusal semantics `[R]` (new in v3)

| Mode | Routes | Response |
|---|---|---|
| normal | all | as specified |
| **degraded read-only** (§11.10) | every mutating route (`POST /api/branch`, `POST .../title`, `DELETE`, `POST .../unhide`, `POST .../verify-reuse`, `POST /api/attempts/{id}/retry`) | `503 {"code":"STORE_NOT_READY","detail":…,"migration_state":…,"recovery":…}`; **no side effect occurs** |
| degraded | every read route | served from the legacy store opened `mode=ro` |
| fail-closed startup | none | the process exits before binding a port; nothing is served |

`/api/health` in degraded mode answers normally and reports `store_dir_source: "legacy_readonly"`.

### 14.11 Attempt and retry routes

`GET /api/reality/{id}/attempt` (§9.11), `POST /api/attempts/{id}/retry` (§9.10), and the additive
`plan_digest` comparison of §9.10 step 8. `POST /api/branch` gains `allow_duplicate` (§9.9) and the
attempt insert (§9.5). All status codes are those enumerated in §9.10; none is invented ad hoc.

---

## 15. Frontend and UX specification

### 15.1 Design language `[A]`

Near-black ground, vermilion/copper accents, mono for measured data, serif for prose. No new palette,
no new component library, no redesign.

### 15.2 Panel structure `[R]`

* The rail gains **one** button above the existing "new conversation" control:
  `aria-label="Conversations"`, an icon from `components/icons.tsx` (C-20). The existing "+" keeps
  its behaviour.
* Panel: popover anchored to the rail, `role="dialog"`, `aria-label="Conversations"`,
  `aria-modal="false"`.
* Rows: title (CSS ellipsis; full text in `title`), Reality count, relative last activity, active
  marker (`aria-current="true"`). Row actions (visible on hover **and** keyboard-reachable): open,
  rename, hide.
* Footer: `New conversation` and one line — *"Stored locally at &lt;store_dir&gt;"* from `/api/health`.

### 15.3 States `[R]`

| State | Rendering |
|---|---|
| Loading | three skeletons, `aria-busy="true"` |
| Empty | *"No conversations yet. Your first generation will appear here."* — no fake rows |
| Error | the `ApiError` message verbatim + **"Reload list"** (a list retry, deliberately named differently from the generation **Retry**) |
| Long title | ellipsis in the row; full text in `title` and in the rename input |
| Large list | first 50 + a **"Load more"** button driven by `next_cursor` (chosen over scroll physics because it is deterministic and testable) |
| Hidden conversation reached by URL | the conversation renders, plus one line: *"This conversation is hidden. It is not in your list."* + **Unhide** |
| **Degraded mode** (§14.10) | a persistent banner: *"NOEMA is running read-only: <migration reason>. <recovery line>."*; the composer and every mutating control are disabled with `aria-disabled` |

### 15.4 Relative time `[R]`

`Intl.RelativeTimeFormat`: < 60 s "just now"; < 60 min "N min ago"; < 24 h "N h ago"; < 7 d "N d
ago"; else locale `YYYY-MM-DD`. **Invalid or non-finite timestamps render `—`** (T7-09 covers the
formatter, T7-04 the rendered case).

### 15.5 Reality card actions `[R]`

| Condition | Rendering |
|---|---|
| `retryable: true` | **Retry**; pending state with `aria-busy`; the original card stays; on failure the endpoint's code is shown verbatim |
| `reason: ATTEMPT_NOT_RECORDED` | disabled + *"This run predates recorded attempts, so it cannot be retried exactly. Re-issue it from the composer."* |
| `reason: ALREADY_RETRIED` / `ALREADY_SUCCEEDED` | disabled + link to the child Reality |
| `reason: IN_FLIGHT` | disabled + *"An attempt for this run is still in flight."* |
| `reason: UNCERTAIN` | disabled + *"An earlier attempt's outcome could not be determined."* + the candidate ids (and, for `ORPHAN_RECORD`, the file path) |
| `reason: PARENT_MISSING` / `PARENT_CHANGED` | disabled + *"The parent this run continued from no longer matches."* |
| `reason: IDENTITY_MISMATCH` | disabled + *"The model or tokenizer has changed since this run."* |
| `cache_mode == "reused"` and verify preconditions hold | **Verify reuse** enabled |
| otherwise | disabled, with the endpoint's own reason in `aria-describedby` |
| verify running | chip "verifying…"; duplicate clicks blocked by state *and* by the server's cost model |
| verify result | chip per §10.2 + numbers; `caveat` verbatim; **no link to `clean_reality_id`** |

The original failed Reality stays rendered with its own recorded failure text throughout.

### 15.6 Accessibility `[R]`

Roving `tabindex` in the list (one row `0`, others `-1`); `↑/↓` move, `Enter` opens, `r` renames,
`Delete` starts hide-confirm, `Escape` closes and returns focus to the trigger; focus is never lost
(rename cancel → that row; hide → next row or trigger); visible focus ring from existing tokens;
every icon-only button has `aria-label`; `role="list"`/`role="listitem"`; counts as sentences
("6 realities"); one `aria-live="polite"` region announcing open/rename/hide; touch targets ≥ 44 px
(the existing `.rail-btn` rule `[A-repo]`).

### 15.7 Responsive `[R]`

At ≤ 480 px the panel becomes a left sheet, 88 % width, max 360 px, same keyboard contract; titles
wrap to two lines instead of ellipsis; **no horizontal overflow at 390 px**.

### 15.8 Investigations for §15

C-20, C-21, C-22, C-10 (§6).

---

## 16. Navigation and deep-link specification

### 16.1 The contradiction in v2 and how v3 resolves it

v2 said (a) the hash is authoritative only at boot, (b) `hashchange`/`popstate` applies the hash,
(c) an unknown hash keeps the current conversation visible, and (d) the render must never disagree
with the hash. (c) and (d) are incompatible. **v3 resolves it by introducing an explicit
`UNRESOLVED` state**: when the hash names a conversation that does not resolve, **no conversation is
selected**. The workspace renders a dedicated unresolved view. Nothing is disguised.

### 16.2 States `[R]`

| State | Meaning |
|---|---|
| `RESOLVED(id)` | hash `#/c/id`, conversation rendered, cards loaded |
| `HIDDEN(id)` | as RESOLVED, plus the hidden notice and an Unhide action |
| `EMPTY_NEW(id)` | a client-generated id with no realities; hash `#/c/id`; empty workspace, nothing persisted server-side |
| `UNRESOLVED(hashId, reason)` | the hash names a conversation that does not resolve; **no conversation selected**; dedicated view with the reason and two actions (start a new conversation, open the list) |
| `OFFLINE` | the existing connection state; overlays whichever state was current |

### 16.3 Transition table `[R]` (Blocker 5)

Every transition states all seven columns. `SS` = `sessionStorage["noema.session.v1"]`.

| # | Event | Hash before → after | Rendered before → after | Notice | History | SS | Server request |
|---|---|---|---|---|---|---|---|
| 1 | Boot, hash resolves | `#/c/A` → unchanged | none → `RESOLVED(A)` | — | none (entry already exists) | write A | `GET /api/graph/A`, `GET /api/conversation/A` |
| 2 | Boot, hash resolves **hidden** | `#/c/A` → unchanged | none → `HIDDEN(A)` | hidden notice | none | write A | same, plus `hidden: true` from the summary |
| 3 | Boot, no hash, SS resolves | `` → `#/c/A` | none → `RESOLVED(A)` | — | `replaceState` | write A | the two GETs |
| 4 | Boot, no hash, SS stale/absent | `` → `#/c/<new>` | none → `EMPTY_NEW(new)` | — | `replaceState` | write new | none (nothing stored yet) |
| 5 | Boot, hash **unknown** | `#/c/X` → unchanged | none → `UNRESOLVED(X)` | *"Conversation X is not in this store."* | none | **untouched** | `GET /api/graph/X` (404 is how we know) |
| 6 | Panel select B | `#/c/A` → `#/c/B` | `RESOLVED(A)` → `RESOLVED(B)` | — | `pushState` | write B | the two GETs for B |
| 7 | New conversation | `#/c/A` → `#/c/<new>` | `RESOLVED(A)` → `EMPTY_NEW(new)` | — | `pushState` | write new | none |
| 8 | **Back** to a resolvable entry | `#/c/B` → `#/c/A` | `RESOLVED(B)` → `RESOLVED(A)` | — | none (browser) | write A | the two GETs for A |
| 9 | **Back** to an unresolvable entry | `#/c/B` → `#/c/X` | `RESOLVED(B)` → `UNRESOLVED(X)` | unknown notice | none (browser) | untouched | `GET /api/graph/X` → 404 |
| 10 | **Forward** | symmetric to 8/9 | | | none (browser) | as the target state | as the target state |
| 11 | **Manual hash edit** | old → typed | current → target state | if unknown, the notice | none (the browser already recorded it) | as the target state | as the target state |
| 12 | **Dismiss** the unresolved notice | `#/c/X` → `#/c/<new>` | `UNRESOLVED(X)` → `EMPTY_NEW(new)` | cleared | `replaceState` | write new | none |
| 13 | Backend restart, same store (health offline→online) | unchanged | `RESOLVED(A)` → re-fetch → `RESOLVED(A)` | brief reconnect notice | none | unchanged | refetch A |
| 14 | Backend restart, different/empty store | unchanged | `RESOLVED(A)` → `UNRESOLVED(A, not_in_store)` | *"That conversation is not in the store this server is serving."* | none | untouched | refetch A → 404 |
| 15 | Hide the current conversation | unchanged | `RESOLVED(A)` → `HIDDEN(A)` | hidden notice | none | unchanged | `DELETE /api/conversations/A` |
| 16 | Unhide from notice | unchanged | `HIDDEN(A)` → `RESOLVED(A)` | cleared | none | unchanged | `POST /api/conversations/A/unhide` |

**The invariant:** in `RESOLVED`/`HIDDEN`/`EMPTY_NEW` the hash and the rendered conversation agree; in
`UNRESOLVED` no conversation is selected, so there is nothing for the hash to disagree with. SS is
written only on transitions 1–4, 6–8; it is **never** written on an unresolved transition, so a stale
URL cannot poison the next boot.

### 16.4 History rules `[R]`

`pushState` only on user-initiated selection of a *different* conversation (6, 7). `replaceState` for
corrections (3, 4, 12). Back/Forward never write history. Workspace mode changes are **not** in the
URL in this phase (§30).

### 16.5 `sessionStorage` remains, demoted `[R]`

SS keeps `{conversationId, graphStyle, selectedId, config}` exactly as today `[A-repo]`; it is a
*boot fallback*, never an authority after boot. If SS contains an id that no longer resolves, boot
follows transition 4 (new conversation) — and records nothing about the stale id.

### 16.6 Investigations for §16

C-6, C-23, C-24 (§6).

---

## 17. Protected invariant traceability matrix

The repository's canonical 17 (`docs/engineering/NOEMA_PLANNING_RULES.md` §3 `[A]`), unchanged, with
this phase's mapping. **No invariant is weakened.** Test IDs are the canonical ones of §20.3.

| # | Invariant | Affected tasks | Implementation protection | Required tests |
|---|---|---|---|---|
| 1 | Exact-token continuation (the parent's exact ids) | T9a | retry runs on recorded ids; child retry re-enters `core.continuation.resolve`; root retry uses the recorded-ids path (§9.8) | R-02, R-04, R-15, R-16 |
| 2 | Server-owned parent token history | T3, T9a, T9b | titles decode server-stored ids; retry accepts no client text or ids; the UI sends none | T3-09, R-03, R-15 |
| 3 | Branch isolation (a fork never mutates its parent) | T9a, T5 | retry names one parent; hide/rename never write a record | R-13, R-14, T5-13 |
| 4 | Checkpoint restoration (verified before bytes are touched) | T9b, T6c | Verify calls the existing endpoint, which refuses rather than guesses; migration validates the checkpoint index (`checkpoints.json`) and every artifact it lists before promotion | T9b-01…T9b-07, M-02 (index + artifacts copied and validated), M-18 |
| 5 | Cache correctness (reuse is behaviour-preserving or refused) | T9b | **no cache control is added**; Verify only observes | T9b-03 (no new config field), existing compiler tests untouched |
| 6 | Reality ancestry | T1, T5, T9a | `root_reality_id` from the same `parent_id` index the graph uses; export edges from `parent_ids`; attempts record the parent id | T1-09, T5-10, R-14 |
| 7 | Runtime transparency (the UI reports what the runtime actually did) | T6b, T9b, T6c | health reports the real path, source and migration state; Verify shows the endpoint's own caveat; degraded mode says it is degraded | T6b-08, T9b-11, S-08 |
| 8 | Replayability | T5 | export contains stored documents unmodified | T5-10 |
| 9 | Deterministic decision fallback | — | untouched | existing decision tests untouched |
| 10 | LAYA disabled by default | — (explicitly) | no import, no route, no dependency | A-03 |
| 11 | Six graph layouts over one Reality graph | T7, T8 | switching loads the same `GraphIndex`; no layout code touched | T7-03, T8-06, existing style tests untouched |
| 12 | Correct Chat and Explore card content | T7, T9b | cards gain actions, not text; failed cards keep their recorded text | T9b-10, existing card test untouched |
| 13 | Forking after reload (no client-side prompt reconstruction) | T8, T9a | no prompt map is introduced; retry is server-side | T8-12, R-03, and the existing fork-after-reload browser test (untouched) |
| 14 | Correct continuation and fork relationships on the wire | T9a | retry preserves `relation`; the retried record carries `token_provenance.origin` | R-02, R-16 (relation preserved) |
| 15 | Accurate Compare rendering | — | untouched | existing compare tests untouched |
| 16 | Transparent steering behaviour (α, range, direction, disclosure) | T3, T9b | no steering claim is added; the §10.3 refusal prevents a wrong-config comparison | T9b-02, T9b-13 |
| 17 | Keyboard accessibility | T7, T8 | roving tabindex, Escape/arrows/Enter, focus restoration | T7-06, T7-07, T8-12 |


Supplementary guarantees named in the brief that are not rows of the 17 `[R]`. These are labelled
**X-1…X-6** — deliberately *not* `S-n`, because `S-01…S-09` are the migration startup-policy tests
of §20.3 and two identifier families that differ only in zero-padding is how cross-references rot:

| ID | Guarantee | Enforcement here |
|---|---|---|
| X-1 | Parent token count validated on continuation | child retry passes the recorded `parent_token_count`; step 6 of §9.10 |
| X-2 | Model/tokenizer/context compatibility checked | identity equality (§9.10 step 5) + the resolver (child) + window check (root, per C-25) |
| X-3 | Sibling histories never contaminate | retry names one parent id; no sibling lookup exists in the retry path (R-14) |
| X-4 | Truncated parents remain continuable where supported | exact comparison; a truncated parent is `RETRY_PARENT_CHANGED`, never a silent shrink (R-05) |
| X-5 | Prefix-divergent requests rebuild rather than reuse incompatible cache | untouched — the compiler remains the only decision-maker |
| X-6 | LAYA never touches tensors/handles/secrets/tool execution | untouched — §4.2 excludes LAYA; A-03 asserts no new references |

---

## 18. Task breakdown T1–T11

Format: purpose · files · inspect first · requirements · dependencies · acceptance (canonical test
IDs) · risks · invariants · rollback · completion evidence. "Locate first" means the exact file is not
established by any version of this plan.

### T1 — Read-side conversation aggregation *(v1 T1)*

**Purpose** a store can say what conversations it holds, from the index it already has.
**Files** `store/reality_store.py` (add `conversations(...)`, `summary(...)`, a `ConversationRow`
dataclass). **Locate first:** whether a dataclass module exists to host the row.
**Inspect first** `store/reality_store.py:58-175`.
**Requirements** one aggregate query (no N+1); keyset ordering; hidden exclusion applied **when the
metadata table exists** (T1 ships before T2; T2 flips it on and that flip is a listed change); rows
with missing files skipped with a warning; root derivation per §13.1.
**Deps** none. **Acceptance** T1-01…T1-09. **Risks** SQL drift from the schema (read it in the same
file). **Invariants** 6. **Rollback** delete the methods.
**Evidence** the nine test names, the measured latency (T1-08), the exact SQL.

### T2 — `conversation_meta` *(v1 T2)*

**Files** new `store/conversations.py`; `store/reality_store.py` (create the table at open).
**Requirements** §13.2 in full; no import of `core.engine`, `adapters` or `RealityStore` from this
module. **Deps** T1. **Acceptance** T2-01…T2-10 + A-01.
**Risks** a second source of truth for conversation existence (mitigated by drive-from-`realities` and
T2-02). **Invariants** 3. **Rollback** drop the module and the DDL.
**Evidence** DDL, test names, the architecture assertion.

### T3 — Server-derived titles *(v1 T3)*

**Files** `store/conversations.py` or a sibling `store/titles.py` (decide once, report which).
**Requirements** §13.3 in full. **Deps** T1. **Acceptance** T3-01…T3-10.
**Risks** a tokenizer-dependent assertion — mitigated by asserting a *property* (decoded prefix), not
a literal. **Invariants** 2. **Rollback** titles fall back; nothing depends on derivation.
**Evidence** the property assertion, the fallback matrix, three real titles from the fixture.

### T4 — `GET /api/conversations` *(v1 T4)*

**Files** `api/app.py`, `web/src/lib/api.ts`, `web/src/types/api.ts`.
**Requirements** §14.2 exactly. **Deps** T1, T2, T3. **Acceptance** T4-01…T4-07.
**Risks** latency creep (measured, ceiling in T4-06). **Invariants** 2, 6. **Rollback** remove the
route; the client function is additive. **Evidence** test names, measured latency, one captured body.

### T5 — Detail, rename, hide/unhide, export *(v1 T5)*

**Files** `api/app.py`, `web/src/lib/api.ts`. **Requirements** §14.3–§14.8. **Deps** T2, T4.
**Acceptance** T5-01…T5-13. **Risks** export leaking (T5-09). **Invariants** 3, 8.
**Rollback** remove the routes; no data changed. **Evidence** the leak test, a redacted export.

### T6a — Application factory and entry points *(from v1 T6)*

**Purpose** no import-time filesystem side effect, **before** the default path changes.
**Files** `api/app.py`; every entry point from C-2; every bare `create_app()` call (C-3).
**Requirements** factory-only; lifespan ordering per §8.3; every documented command updated in the
same commit; historical reports not rewritten. **Deps** none (**must precede T6b**).
**Acceptance** T6a-01…T6a-03. **Risks** breaking a documented start path (mitigated by the inventory
and by executing each command). **Invariants** 7. **Rollback** restore the module-level app.
**Evidence** the inventory table (command → file:line → new form → executed?).

### T6b — Store location, provenance marker and health *(from v1 T6)*

**Files** new `store/locations.py`; `api/app.py`.
**Requirements** §12.1 in full: resolution, `StoreDirUnavailable`, the create-only-when-resolved
policy, the `.noema-store.json` marker for fresh stores, health fields, test isolation.
**Deps** T6a. **Acceptance** T6b-01…T6b-10. **Risks** the Windows branch untestable on Linux
(mitigated by injecting `sys.platform` and the environment). **Invariants** 7.
**Rollback** revert to the `/tmp` default; health keys become `null`.
**Evidence** the ten test names, the resolved path on this host, the health payload.

### T6c — Migration: consistency, startup policy, promotion *(from v1 T6; expanded for Blockers 1–2)*

**Purpose** import a legacy store **only** from a proven-consistent source, and never leave the
product able to mistake a failed import for a finished one.
**Files** new `store/migration.py`; `store/locations.py`; startup wiring; `api/app.py` (degraded
mode, `503 STORE_NOT_READY`); docs for §11.11.
**Inspect first** §5.1's write order, C-4, C-5, C-9, C-29, C-30.
**Requirements** §11.3 (destination identity), §11.4 (L0–L4), §11.5 (procedure), §11.6 (validation and
promotion), §11.7 (state machine), §11.10 (startup policy per state), §11.11 (runbook), §11.12
(provenance claims), and the exact G-4 deletion rule (§29).
**Deps** T6a, T6b. **Must not be parallelised with T6a/T6b.**
**Acceptance** T6c's 37 tests: **M-01…M-20** (matrix), **S-01…S-09** (startup policy),
**E-01…E-07** (exclusive access). Additionally: the source file-content hashes are identical
before/after (M-19); `migration.state == completed` appears only from a destination marker (S-07);
no non-zero-exit path creates the destination (S-01…S-05, S-09).
**Risks** the largest surface in the phase (§23 rows 6–19).
**Invariants** 4, 7. **Rollback** see §24 — **never delete a store that contains realities**.
**Evidence** all 37 outcomes with their observed states, the P1–P5 provenance readings for one real
run, the manifest digests, the measured duration for an N-Reality fixture.

### T7 — Conversations panel *(v1 T7)*

**Files** new `web/src/components/ConversationsPanel.tsx`; `Shell.tsx`; `styles/app.css`;
`state/store.tsx`. **Requirements** §15.2–§15.7. **Deps** T4, T5, T6b.
**Acceptance** T7-01…T7-09. **Risks** focus flakiness (assert after explicit keys, never on timing).
**Invariants** 11, 12, 17. **Rollback** remove the component and the rail button.
**Evidence** test names, screenshots at 1440×900 and 390 px, the focus assertions.

### T8 — Deep link and navigation state machine *(v1 T8)*

**Files** `web/src/state/store.tsx`, `web/src/App.tsx` (or `web/src/lib/navigation.ts` — report which).
**Requirements** §16.2–§16.5, all 16 transitions. **Deps** T7, C-23, C-24.
**Acceptance** T8-01…T8-12. **Risks** history spam (assert `history.length` deltas); a state whose
render disagrees with the hash (T8-11 asserts non-disagreement across a scripted sequence).
**Invariants** 13, 17. **Rollback** ignore the hash; SS behaviour is unchanged.
**Evidence** the transition table as implemented, a captured history sequence.

### T9a — Attempts, reconciliation and the retry route *(new; split from v1 T9; expanded for Blockers 3–4)*

**Files** new `store/attempts.py`; `api/app.py` (`allow_duplicate`, the attempt insert, the retry
route, `GET /api/reality/{id}/attempt`); startup reconciliation (§8.3 step 5).
**Inspect first** §5.3/§5.4 citations; C-11, C-12, C-13, C-25, C-26, C-27, C-28, C-30.
**Requirements** §9.4 (schema), §9.5 (state machine), §9.6 (reconciliation), §9.7 (field mapping),
§9.8 (root vs child), §9.9 (idempotency), §9.10 (route), §9.11 (UI payload).
**Deps** none on the UI; **must land before T9b.**
**Acceptance** R-01…R-25, including every crash window (R-19…R-24) and the field-mapping assertions
(R-17 dry-run exclusion, R-16 plan-digest re-check).
**Risks** a second continuation implementation (mitigated by re-entering the resolver for children and
by adopting the recorded-ids pattern for roots — R-15 pins it); unbounded attempt growth (§30).
**Invariants** 1, 2, 3, 6, 14; supplementary guarantees X-1…X-4. **Rollback** drop the table and the routes; `/api/branch`
stops writing rows; no recorded Reality is affected.
**Evidence** the 25 test names, one attempt record, the retry request body (no prompt field), the
byte-identity check, the reconciliation log from a simulated restart.

### T9b — Verify semantics and card actions *(v1 T9, reduced to what is truthful)*

**Files** `components/RealityCard.tsx`; `state/store.tsx`; `lib/api.ts`;
`core/runtime/transparency.py::_config_from` (one guard, subject to C-1); tests.
**Requirements** §10 in full, §15.5. **Deps** T9a, T7. **Acceptance** T9b-01…T9b-13.
**Risks** over-claiming in the UI (fixed chip vocabulary + T9b-13). **Invariants** 4, 5, 12, 16.
**Rollback** remove the two buttons; the endpoint is unchanged (or the guard reverts).
**Evidence** the refusal cases, the vocabulary test, one captured verify response.

### T10 — Documentation and phase report *(v1 T10)*

**Files** `docs/PHASE_1_12_SESSION_AND_PERSISTENCE.md` (new, format per §28);
`docs/NOEMA_FINAL_COMPLETION_ROADMAP.md`; `CHANGELOG.md`; `docs/FRONTEND_GUIDE.md`; `README.md`
(store location, backup/restore, **the recovery runbook of §11.11**);
`docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md` (W9/W10 re-classified **with evidence**);
`docs/engineering/DECISIONS.md` if the project records ADRs there (check first).
**Acceptance** `python verify_implementation.py` → 35/35; every changed matrix row cites its test; the
roadmap marks 1.12 complete only if §25 holds. **Deps** T1–T9b. **Evidence** the report itself.

### T11 — Gates, regression, Windows, status *(v1 T11)*

**Files** none except A-01…A-03 (new assertions in `tests/architecture/`).
**Requirements** §20.7 (before/after baseline), §22 (Windows matrix).
**Acceptance** all eight gates PASS; **frozen files unchanged** —
`tests/unit/test_continuation_contract.py`, `tests/unit/test_checkpoint_contract.py`,
`tests/property/test_compiler_properties.py`, `tests/integration/test_token_continuation.py`,
`tests/unit/test_replayability_notes.py`, `tests/decision/**`; baselines **re-measured** and unchanged.
**Risk** a late discovery that a frozen test must change → that is a **stop**, not an edit.
**Evidence** gate output verbatim, before/after counts, the frozen-file diff check, the W-checklist
with each item marked run / not run.

---

## 19. Task dependency graph

```
      T1 ──► T2 ──► T3 ──┐
       │                 ├──► T4 ──► T5 ──┐
       └─────────────────┘                 ├──► T7 ──► T8
      T6a ──► T6b ────────────────────────┤
              └──► T6c                    │
      T9a (backend) ──────────────────────┴──► T9b
                                                 │
                        T10 ◄────────────────────┘
                        T11 ◄── gates re-run after every task; final run last
```

* **Strictly sequential:** `T6a → T6b → T6c`. Two changes to the same boot sequence landing
  independently is the integration risk the brief forbids.
* **Sequential read track:** `T1 → T2 → T3 → T4 → T5`.
* **Parallelisable:** the read track and the storage track touch disjoint files except `api/app.py`,
  which is the only permitted merge point. Recommended: one agent, serialised.
* **T9a** is backend-only and may run alongside T1–T5; **T9b** must not start before T9a.
* **T7/T8** must not begin before T4/T5; **T8** must not begin before T7.
* **Startup ordering is not a task-graph edge — it is a runtime invariant:** migration resolution
  precedes store opening precedes attempt reconciliation (§8.3). A change that reorders those three
  is a defect even if every test passes.

---

## 20. Testing strategy

### 20.1 Tiers

| Tier | Meaning | Gate |
|---|---|---|
| **D** | deterministic CPU: no browser, no network, no model beyond the stub | A |
| **DB** | database/file integration: real SQLite and real directory trees in `tmp_path` | A |
| **P** | platform-conditional: `skipif` on `sys.platform`; the real branch must be verified on Windows (W) | A |
| **B** | browser: Playwright against a real server | B |
| **W** | manual Windows checklist — **never in CI**, always reported run / not run | — |
| **R** | real-model — **excluded from this phase entirely** | — |

Every test below is **deterministic** (Y) and **requires no real model** (RM = N). The only tests with
a Windows dependency are the three **P** tests, whose Linux run exercises the logic with an injected
`sys.platform` and whose Windows run is required to confirm the real branch.

### 20.2 One inventory, four citations

The canonical inventory (§20.3) is the only place a test is defined. §18's acceptance lists, §21's
gate deltas, §25's acceptance criteria and §28's report format cite these IDs and nothing else. A test
that exists in code but not in §20.3 is a reporting defect; an ID in this document that is not in
§20.3 is a planning defect.

### 20.3 Canonical test inventory — **161 tests**

#### T1 — read-side aggregation — **9 tests, all D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T1-01 | empty store lists nothing | D | `[]`, no exception, no directory side effect |
| T1-02 | one conversation, three Realities | D | `reality_count == 3` |
| T1-03 | fork and continuation grouped once | D | a parent + fork + continuation = one conversation, count 3 |
| T1-04 | ordering by last activity | D | a newer continuation on an older conversation sorts first |
| T1-05 | limit respected | D | `limit=1` returns exactly one |
| T1-06 | keyset cursor round-trip | D | the second page contains no row from the first and skips none |
| T1-07 | missing record file | D | row skipped, `warnings` names the id, no exception |
| T1-08 | 500-conversation latency | D | store aggregate < 50 ms, measured with `perf_counter`, number in the report |
| T1-09 | derived root equals the graph's root | D | `root_reality_id` == the root the graph index reports |

#### T2 — conversation metadata — **10 tests, all D** (+ A-01)

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T2-01 | rename round-trip | D | read back the user title and `title_source: user` |
| T2-02 | metadata without realities | D | no list row is created |
| T2-03 | hide is idempotent | D | second call returns the original `hidden_at` |
| T2-04 | unhide restores | D | `hidden_at` cleared, row listed |
| T2-05 | hidden excluded from listing | D | absent from the default list, present with `include_hidden` |
| T2-06 | concurrent create converges | D | two `INSERT … ON CONFLICT DO NOTHING` → one row, no exception |
| T2-07 | concurrent rename last-writer-wins | D | final title is one of the two; no exception |
| T2-08 | pre-T2 store opens and lists | D | a store built without the table opens and lists correctly |
| T2-09 | title validation | D | empty and >120 chars rejected; whitespace stripped |
| T2-10 | metadata survives reopen | D | a new store instance reads the same metadata |

#### T3 — derived titles — **10 tests, all D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T3-01 | title is the decoded prompt prefix | D | round-trip: encode → store ids → derivation == the prompt prefix |
| T3-02 | truncation | D | ≤ 72 codepoints + `…`; no ellipsis when short |
| T3-03 | first line only | D | a newline in the prompt truncates at the first line |
| T3-04 | multibyte safety | D | no split codepoint, no replacement character |
| T3-05 | empty prompt | D | `derived_fallback` copy with the reality count |
| T3-06 | missing ids | D | `unavailable` + warning; no exception |
| T3-07 | raising adapter | D | `unavailable`; the list still returns 200 |
| T3-08 | no adapter | D | `unavailable` |
| T3-09 | title ≠ generated text | D | a case where `content.text` and the prompt differ → the title matches the prompt |
| T3-10 | user title wins | D | a user title survives a failing derivation |

#### T4 — list route — **7 tests, all D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T4-01 | conversation appears after `/api/branch` | D | correct count, title, root |
| T4-02 | two conversations order | D | by last activity |
| T4-03 | limit + cursor | D | page 2 returns the second conversation, `next_cursor` null |
| T4-04 | `limit=201` | D | `422 LIMIT_TOO_LARGE` |
| T4-05 | invalid cursor | D | `422 INVALID_CURSOR` |
| T4-06 | 500-conversation latency | D | response < 250 ms, measured, number in the report |
| T4-07 | no request-derived fields | D | the payload contains no field that exists only in a request body |

#### T5 — detail, rename, hide/unhide, export — **13 tests, all D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T5-01 | detail shape | D | 200 with the documented fields |
| T5-02 | detail unknown | D | `404 CONVERSATION_NOT_FOUND` |
| T5-03 | hidden detail | D | 200 with `hidden: true` |
| T5-04 | rename reflected in the list | D | `title_source: user` |
| T5-05 | rename unknown | D | 404 |
| T5-06 | hide keeps the records | D | gone from the list; `/api/conversation/{id}` still returns them |
| T5-07 | hide twice | D | 200 both times, original `hidden_at` |
| T5-08 | unhide | D | 200, `hidden: false`, listed again |
| T5-09 | export scoped to one conversation | D | a two-conversation fixture leaks nothing |
| T5-10 | export equals stored documents | D | parsed `content` blocks identical |
| T5-11 | export has no absolute path | D | the serialised body does not contain the store root |
| T5-12 | export unknown | D | 404 |
| T5-13 | records untouched by rename/hide | D | byte-identical documents after both operations |

#### T6a — factory and entry points — **3 tests, all D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T6a-01 | import creates nothing | D | subprocess `python -c "import api.app"` with `HOME`/XDG/`LOCALAPPDATA`/`NOEMA_STORE_DIR` in an empty temp tree → tree still empty |
| T6a-02 | CPU suite writes nothing to a temp HOME | D | snapshot of the temp `HOME` children before/after the suite is unchanged |
| T6a-03 | every documented start command executes | D | each command from the C-2 inventory starts and answers `/api/health` |

#### T6b — store location and health — **10 tests: 8 D + 2 P**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T6b-01 | Linux with `XDG_DATA_HOME` | D | `$XDG_DATA_HOME/noema` |
| T6b-02 | Linux without it | D | `~/.local/share/noema` |
| T6b-03 | macOS | D | `~/Library/Application Support/NOEMA` |
| T6b-04 | Windows with `LOCALAPPDATA` | **P** | `%LOCALAPPDATA%\NOEMA` (Windows run confirms the real branch) |
| T6b-05 | Windows without `LOCALAPPDATA` | **P** | `StoreDirUnavailable`, no fallback |
| T6b-06 | `NOEMA_STORE_DIR` overrides all | D | the override wins on every platform branch |
| T6b-07 | unwritable directory | D | `StoreDirUnavailable` with the path and OS error; **no ephemeral fallback** |
| T6b-08 | health reports source | D | `env` vs `default` vs `legacy_readonly` |
| T6b-09 | OneDrive warning | D | a path containing `OneDrive` yields `store_dir_warnings: ["onedrive_synced_path"]` |
| T6b-10 | resolution performs no I/O | D | no file or directory is created by resolution alone |

#### T6c — migration, startup policy, exclusive access — **37 tests: 4 D + 32 DB + 1 P**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| M-01 | legacy absent | D | `NOT_REQUIRED_NO_SOURCE`; nothing created anywhere |
| M-02 | valid small legacy store | DB | imported; row and file counts equal; marker `completed` |
| M-03 | WAL source, no unmerged WAL | DB | imported; `integrity_check == ok` |
| M-04 | WAL source with **committed** WAL data | DB | the committed rows are present (the v1-failure regression) |
| M-05 | active writer holding a transaction | DB | consistent snapshot **or** `SOURCE_BUSY`; never a torn destination |
| M-06 | active reader | DB | imported |
| M-07 | source unreadable | **P** | `SOURCE_UNREADABLE`; nothing written (POSIX `chmod`; Windows equivalent in W) |
| M-08 | destination absent | DB | created only by promotion |
| M-09 | destination populated | DB | `DEST_POPULATED`; destination bytes unchanged |
| M-10 | destination foreign content | DB | `DEST_UNKNOWN_CONTENT`; nothing deleted |
| M-11 | interrupted staging | DB | own staging deleted, migration re-run, completes |
| M-12 | insufficient disk | D | `FAILED:INSUFFICIENT_SPACE` before any write (patched `disk_usage`) |
| M-13 | corrupt source database | DB | `FAILED:INTEGRITY`; not promoted; source untouched |
| M-14a | integrity fails on the staged copy | DB | `FAILED:INTEGRITY`; source untouched |
| M-14b | row without a record file | DB | `FAILED:CONSISTENCY` |
| M-15 | marker written before promotion | DB | the destination never exists without `migration.state: completed` |
| M-16 | restart after a failure | DB | a second attempt runs independently and succeeds once the cause is fixed |
| M-17 | two concurrent migrations | DB | exactly one completes; the other `LOCK_BUSY` |
| M-18 | successful migration then restart | DB | `DEST_POPULATED`; no second copy |
| M-19 | source contents unchanged | DB | every pre-existing file hash identical (P1) |
| M-20 | pre-existing destination untouched | DB | sentinel content and mtime unchanged |
| S-01 | startup with an unresolved migration | DB | fail closed, non-zero exit, **destination not created** |
| S-02 | `LOCK_BUSY` startup | DB | fail closed; after the lock is removed the next start migrates |
| S-03 | `FAILED:INTEGRITY` startup | DB | fail closed; staging retained; next start re-attempts |
| S-04 | `SOURCE_UNVERIFIED` startup | DB | fail closed; with `NOEMA_MIGRATE_CONFIRM_QUIESCENT=1` it migrates |
| S-05 | `DEST_UNKNOWN_CONTENT` startup | DB | fail closed with the instruction; nothing deleted |
| S-06 | `NOEMA_STORE_DIR` set | D | no migration attempted; normal start; health `env` |
| S-07 | completed destination | DB | normal start; health `completed` **only** from the marker |
| S-08 | degraded read-only mode | DB | reads served from the legacy store; every mutating route 503 `STORE_NOT_READY`; destination not created |
| S-09 | **no self-poisoning** | DB | after a failed migration, the next start does **not** classify the destination as populated and **does** retry |
| E-01 | concurrent Reality creation during the copy | DB | `SOURCE_CHANGED`; no promotion |
| E-02 | concurrent checkpoint index/artifact write | DB | `SOURCE_CHANGED` |
| E-03 | concurrent `events.jsonl` append | DB | `SOURCE_CHANGED` |
| E-04 | store-write lock held elsewhere | DB | `SOURCE_BUSY`; refuse |
| E-05 | external SQLite write lock | DB | L1 probe fails → `SOURCE_BUSY` |
| E-06 | recent source activity | D | within the quiet window → `SOURCE_UNVERIFIED` unless confirmed |
| E-07 | manifest identical | DB | promoted; both manifest digests recorded in the marker |

#### T7 — conversations panel — **9 tests: 8 B + 1 D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T7-01 | list renders a UI-created conversation | B | the conversation created in the test appears with its count |
| T7-02 | switching replaces the card set | B | the cards are the target conversation's; selection resets honestly |
| T7-03 | rename persists across reload | B | after `page.reload()` the new title is shown |
| T7-04 | hide removes the row | B | row gone; the conversation still opens by URL; a `—` timestamp renders as `—` |
| T7-05 | Escape closes, focus returns | B | `document.activeElement` is the trigger |
| T7-06 | arrows + Enter navigate | B | focus moves row to row; Enter opens |
| T7-07 | empty state | B | the documented copy; no skeleton, no fake row |
| T7-08 | 390 px | B | no horizontal overflow |
| T7-09 | relative-time formatter | D | thresholds correct; invalid/non-finite → `—` |

#### T8 — navigation state machine — **12 tests, all B**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T8-01 | boot with a valid hash | B | resolves, hash unchanged |
| T8-02 | boot, no hash, valid `sessionStorage` | B | `replaceState` to its hash, resolves |
| T8-03 | boot, no hash, stale `sessionStorage` | B | new conversation; the stale id is not used |
| T8-04 | boot with an unknown hash | B | unresolved view; **no navigation, no creation** |
| T8-05 | boot with a hidden hash | B | hidden notice + Unhide restores |
| T8-06 | panel select | B | `pushState`; Back returns to the previous conversation |
| T8-07 | Back/Forward across resolvable entries | B | hash and render agree at every stop |
| T8-08 | Back into an unresolvable entry | B | unresolved state, no stale conversation |
| T8-09 | manually edited hash | B | applied like a navigation |
| T8-10 | dismiss the unresolved notice | B | `replaceState`; state becomes `EMPTY_NEW`, the id is not created server-side |
| T8-11 | no disagreement, ever | B | over a scripted sequence, `location.hash` and the rendered conversation never point at different ids |
| T8-12 | backend restart | B | same store → re-resolves; different store → unresolved, no stale cards |

_No other identifier in this document contains an undefined state name; `EMPTY_NEW` is defined in
§16.2._

#### T9a — attempts, reconciliation, retry — **25 tests: 11 D + 14 DB**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| R-01 | root failure retry | D | a new Reality with the recorded ids, same conversation |
| R-02 | child continuation failure retry | DB | parent revalidated; relation and parent preserved |
| R-03 | retry carries no prompt | D | the request body has no `prompt`/`prompt_token_ids` field |
| R-04 | retry after a new store instance | DB | works with all runtime state discarded |
| R-05 | truncated parent | DB | `422 RETRY_PARENT_CHANGED` with both counts |
| R-06 | missing parent | DB | `422 RETRY_PARENT_MISSING` |
| R-07 | tokenizer identity change | D | `422 RETRY_IDENTITY_MISMATCH` |
| R-08 | changed config | D | a different `attempt_key` → a **new attempt**, not a retry |
| R-09 | duplicate submission | D | `409 DUPLICATE_REQUEST`; exactly one generation |
| R-10 | duplicate retry | DB | `409 ALREADY_RETRIED` with the existing child |
| R-11 | partial failure | D | the failed record has `generated_ids == ()` |
| R-12 | attempt insert fails | D | `500 ATTEMPT_NOT_RECORDED`; **no generation occurs** |
| R-13 | original record unchanged | DB | byte-identical document after a retry |
| R-14 | sibling history never used | DB | two children of one parent; retrying one touches neither |
| R-15 | exact parent ids preserved | DB | the retried run's `prompt_ids` equal the record's |
| R-16 | plan-digest divergence | D | `409 RETRY_PLAN_CHANGED` with both digests and reasons |
| R-17 | `dry_run` creates no attempt | D | no row exists after a dry run |
| R-18 | attempt committed before generation | D | the row is durable before the adapter is entered (adapter spy) |
| R-19 | crash after insert, before generation | DB | reconciliation → `failed(PROCESS_EXIT_BEFORE_START)`, retryable |
| R-20 | crash after persist, before status | DB | reconciliation adopts exactly one Reality; **no regeneration** |
| R-21 | exception during the status update | DB | same outcome as R-20 |
| R-22 | ambiguous match | DB | `uncertain(AMBIGUOUS_MATCH)`; retry `409 ATTEMPT_UNCERTAIN` |
| R-23 | retry while `created`/`running`/`uncertain` | D | `409`; no generation |
| R-24 | reconciliation idempotent | DB | running it twice changes nothing |
| R-25 | `put` fails after the attempt is recorded | DB | `failed(REALITY_NOT_PERSISTED)`, no Reality, retryable |

#### T9b — Verify semantics and card actions — **13 tests: 7 D + 6 B**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| T9b-01 | verify on a non-reused run | D | `422 VERIFICATION_NOT_APPLICABLE` |
| T9b-02 | verify after specs were dropped | D | the §10.3 refusal (subject to C-1) |
| T9b-03 | verify payload unchanged | D | the applicable case returns the endpoint's own fields; **no new config field exists** |
| T9b-04 | verify writes one event only | D | one `verification.completed`; `clean_reality_id` is not retrievable |
| T9b-05 | verify does not mutate | D | the Reality document is byte-identical |
| T9b-06 | legacy record without provenance | D | typed refusal, not a guess |
| T9b-07 | corrupt record | D | typed error surfaced verbatim |
| T9b-08 | Retry states and copy | B | each `reason` renders its fixed string; enabled only when `retryable` |
| T9b-09 | duplicate Retry click | B | one request; the button is disabled while pending |
| T9b-10 | faulted card keeps its own text | B | the recorded failure text is still rendered next to the actions |
| T9b-11 | Verify result | B | chip + `caveat` verbatim |
| T9b-12 | no dangling link | B | no anchor points at `clean_reality_id` |
| T9b-13 | vocabulary | B | "verified" never appears without "reuse" |

#### T11 — architecture assertions — **3 tests, all D**

| ID | Test | Tier | Assertion |
|---|---|---|---|
| A-01 | store modules are self-contained | D | `store/{conversations,attempts,locations,migration}.py` import no `core`/`adapters` |
| A-02 | no core → store edge added | D | nothing under `core/` imports the new store modules |
| A-03 | no new LAYA reference | D | changed files contain no new LAYA reference |

### 20.4 Arithmetic reconciliation (Correction 7)

| Task | Tests | D | DB | P | B |
|---|---|---|---|---|---|
| T1 | 9 | 9 | — | — | — |
| T2 | 10 | 10 | — | — | — |
| T3 | 10 | 10 | — | — | — |
| T4 | 7 | 7 | — | — | — |
| T5 | 13 | 13 | — | — | — |
| T6a | 3 | 3 | — | — | — |
| T6b | 10 | 8 | — | 2 | — |
| T6c | 37 | 4 | 32 | 1 | — |
| T7 | 9 | 1 | — | — | 8 |
| T8 | 12 | — | — | — | 12 |
| T9a | 25 | 11 | 14 | — | — |
| T9b | 13 | 7 | — | — | 6 |
| T11 | 3 | 3 | — | — | — |
| **Total** | **161** | **86** | **46** | **3** | **26** |

**Check:** 86 + 46 + 3 + 26 = **161** ✓ · sum of the task column = 161 ✓ · gate A gains
86 + 46 + 3 = **135**; gate B gains **26**; 135 + 26 = **161** ✓ · tests requiring a real model = **0**
· tests requiring a Windows run = **3** (the P rows) plus the non-counted W-checklist.

**Corrections made here, explicitly:** v2 asserted "13 retry integration tests" in T9a while
§20.4 named 15 — the canonical number is now **25** (the crash-window cases were missing entirely, and
two of v2's named items were the same test counted twice). v2 called the migration matrix "20
scenarios" and "21 rows" — it is now **21 matrix rows** (`M-01…M-20` with `14a`/`14b`), plus **9**
startup-policy and **7** exclusive-access tests, i.e. **37** in T6c.

### 20.5 Crash-window simulation technique `[R]`

Every crash window is simulated **deterministically**, with no process death:

* insert-then-crash: monkeypatch the engine entry point to raise `SystemExit` before generation, then
  construct a **new store instance** and run reconciliation;
* persist-then-crash: allow `store.put` to complete, then raise before the status update;
* status-update failure: patch the update statement to raise after `put`;
* ambiguity: pre-seed two matching Realities, then reconcile;
* orphan: write a record file directly (bypassing the index) with a matching fingerprint.

No test kills a process, sleeps, or depends on timing.

### 20.6 Browser specifics `[A]`

Assertions follow explicit user actions, never timers; focus is asserted by `document.activeElement`
identity; each panel test runs at 1440×900 and T7-08 at 390 px; the suite still skips cleanly when
Playwright or the browser binary is unavailable.

### 20.7 Before/after baseline protocol `[R]`

Run, capture verbatim, and paste into the report — before the first commit and after the last:

```
bash tools/ci_local.sh
python -m pytest tests --ignore=tests/real --ignore=tests/browser -q
python -m pytest tests/browser -q
python verify_implementation.py
ruff check .                  # record which config produced the number
python tools/quality_baseline.py check     # confirm this is the repository's checker
```

The §5.7 figures are the **reported** baseline. The report shows **re-measured** numbers beside them
and explains every difference. Any decrease is a stop.

---

## 21. CI and engineering quality gates

| Gate | Judged by | This phase's obligation |
|---|---|---|
| A — pytest (CPU) | `tools/ci_local.sh A` | **+135** tests (86 D + 46 DB + 3 P) |
| B — pytest (browser) | gate B | **+26** tests, no flake allowance |
| C — tsc | gate C | new types compile with no `any` escape hatch |
| D — build:single | gate D | still emits `noema.js` **and** `noema.css` `[A]` |
| E — verify_implementation | gate E | 35/35; **the script is not edited** |
| F — ruff | gate F | 0 new findings in shipped code; the pinned `experiments/` count unchanged |
| G — mypy | gate G | pinned count unchanged; **no new `# type: ignore`** — fix the type |
| H — coverage | gate H | floors unchanged; **new modules are measured, never excluded** |

**Prohibited:** deleting or weakening tests; skips to hide failures; excluding new code from coverage;
broad suppressions; editing frozen fixtures; changing CI configuration; lowering a floor. Any of these
fails the phase by definition.

---

## 22. Windows compatibility

CI is Linux-only `[A-repo]` (§5.7), so Windows is a **manual checklist**, never a claim.

| Finding | Where it bites 1.12 | Mitigation |
|---|---|---|
| **F1** `os.replace` over an open destination fails with `WinError 32` | prompt-promotion step of §11.6; any file a scanner or sync client holds | promotion renames a **directory**; failure → `FAILED:PROMOTION` with the OS error; never a partial promotion; Windows run required |
| **F2** `os.fsync` maps to `_commit`; directory-entry durability is weaker | the claim "promotion is durable" | the plan claims **atomic visibility**, not media durability, on Windows |
| **F3** `/tmp/noema-store` → `\tmp\noema-store`, usually requiring elevation | exactly what T6b fixes | the default becomes `%LOCALAPPDATA%\NOEMA`; the legacy path remains a **read-only source** |
| **F4** OneDrive-synced directories retain handles | a store under `OneDrive\…` | `store_dir_warnings: ["onedrive_synced_path"]` + documentation; **never** a silent relocation |
| **F5** `[R]` (proposed in v3, not from the earlier audit): `O_CREAT\|O_EXCL` lock semantics on a synced/shared path | the migration lock (§11.3) and, later, G-9's SWL | Windows run required; failure is a typed `LOCK_BUSY`, never a guessed break |

Deterministic-on-Linux vs must-run-on-Windows:

| Test | Linux | Windows |
|---|---|---|
| Windows path resolution | **D** with injected `sys.platform` (T6b-04/-05 are P) | **W** — the real branch |
| Store opens at `%LOCALAPPDATA%\NOEMA` | skipped (P) | **W** |
| Migration on NTFS (directory `os.replace`, scanner handle) | logic covered by DB tests | **W** |
| `WinError 32` in promotion | simulated by patching `os.replace` | **W** — the real error |
| Source unreadable (M-07) | POSIX `chmod` (P) | **W** — ACL equivalent |
| Lock file with `O_EXCL` (F5) | D | **W** — Windows semantics |
| **Failed migration exit code** (S-01…S-05) | DB | **W** — exit code and message on the real shell |
| **Degraded mode reading `\tmp\…`** | DB on the POSIX equivalent | **W** — the real path |

**W-checklist (T11; each item reported run / not run, never assumed):**
1. `py -3 -c "import api.app"` creates nothing under `%LOCALAPPDATA%` or the CWD.
2. Start via the documented command; health reports `store_dir_source: "default"` and the
   `LOCALAPPDATA` path.
3. With a fixture legacy store at `\tmp\noema-store`: migration completes, the source is unchanged
   (P1…P5), health shows `completed`.
4. Force a failure (rename the destination's parent to read-only or hold the lock): the process exits
   non-zero, **no destination appears**, and the next start after the fix migrates.
5. `NOEMA_START_DEGRADED=1` on an unresolved state: reads work from the legacy store, a generation
   returns 503.
6. Hide/rename/export round-trip; restart; all three survive.

---

## 23. Risk register

Severity: **S1** data loss or a false claim about the product's guarantees · **S2** broken product path
or broken gate · **S3** degraded experience or added maintenance · **S4** cosmetic.

| # | Risk | L | Sev | Detection | Mitigation | Recovery | Task |
|---|---|---|---|---|---|---|---|
| 1 | Failed migration poisons the next attempt (v2's trap) | **was H, now L** | **S1** | S-09 | D-6 fail-closed + destination identity from a marker | next start retries automatically | T6c |
| 2 | Destination mistaken for user data | L | S1 | S-07, M-09 | marker + "drive from realities" rule | none needed | T6b/T6c |
| 3 | Migration assembles an inconsistent image | M→L | S1 | E-01…E-03, M-19 | L1 probe + M1/M2 manifest + row/file consistency | refuse, source intact | T6c |
| 4 | Manifest evasion by a same-size/mtime rewrite | L | S1 | reasoning §11.4 L2 + strict mode | records are write-once; events hashed; optional `NOEMA_MIGRATE_STRICT=1` | re-run in strict mode | T6c |
| 5 | WAL data omitted | M | S1 | M-04 | backup API, never a file copy | re-run | T6c |
| 6 | Integrity check fails | L | S1 | §11.6 gate 1, M-14a | no promotion | discard staging | T6c |
| 7 | Interrupted migration reads as complete | M→L | S1 | M-11, M-15 | marker inside the artefact, atomic rename | automatic retry | T6c |
| 8 | Two processes migrate at once | L | S1 | M-17 | `O_EXCL` lock, never auto-broken | `LOCK_BUSY`, documented removal | T6c |
| 9 | Source modified by the operation | L | S1 | P1–P5 readings, M-19 | `mode=ro`; no state-changing PRAGMA; honest claim set | none needed | T6c |
| 10 | Retry regenerates after a crash that already produced a Reality | M→L | S1 | R-20, R-21 | reconciliation before any retry | adopt, never regenerate | T9a |
| 11 | Retry uses the wrong parent | L | S1 | R-05, R-06, R-14 | one parent id; resolver revalidation; token-count check | refuse | T9a |
| 12 | Retry mutates an immutable record | L | S1 | R-13 | no write path exists | revert the route | T9a |
| 13 | Uncertain attempt strands a run | M | S2 | R-22 | explicit `uncertain` state, candidate ids, orphan path | operator inspects; §30 follow-up | T9a |
| 14 | Attempt table grows unboundedly | H (long term) | S3 | row count in the report | one row per generation, documented | §30 retention | T9a |
| 15 | Verify claims more than it does | M→L | S1 | T9b-11, T9b-13 | "Verify reuse" + caveat + chips | disable the action | T9b |
| 16 | Verify silently compares a different config | **H today** | S1 | C-1/C-15, T9b-02 | typed refusal | disable for spec'd runs | T9b |
| 17 | Degraded mode mistaken for normal operation | M | S2 | banner + `store_dir_source: legacy_readonly` | banner, 503 on every write, docs | fix the cause | T6c |
| 18 | `NOEMA_MIGRATION_SKIP=1` used to silence a failure | M | S2 | marker records the skip | approval-gated, logged, health-visible | none — explicit choice | T6c |
| 19 | Windows locking (F1/F5) breaks promotion or the lock | M | S2 | W-checklist | typed failures, documented manual path | set `NOEMA_STORE_DIR` | T6c |
| 20 | OneDrive locking (F4) | M | S2 | health warning | warning + docs | user moves the store | T6b |
| 21 | Persistent directory unavailable | L | S2 | `StoreDirUnavailable` | fail closed, no ephemeral fallback | set `NOEMA_STORE_DIR` | T6b |
| 22 | Import-time directory creation | M→L | S2 | T6a-01 | factory-only | revert T6a | T6a |
| 23 | Metadata races | L | S3 | T2-06, T2-07 | `ON CONFLICT`, idempotent updates | none needed | T2 |
| 24 | List disagrees with records | M | S2 | T1-07 warnings | drive from `realities`; skip+report | reload | T1 |
| 25 | Hidden conversations leak | M | S2 | §14.7 tests | one filter location | fix the query | T2/T4 |
| 26 | Deep-link/state disagreement | M→L | S2 | T8-11 | single state machine | ignore the hash | T8 |
| 27 | Browser history inconsistency | M | S3 | T8-06/-07 | push on user action, replace on correction | disable push | T8 |
| 28 | Export leaks another conversation | L | S1 | T5-09 | scoped by id; edges from that set | remove the route | T5 |
| 29 | Graph/workspace navigation regresses | L | S2 | gate B + frozen tests | load paths untouched | revert | T7/T8 |
| 30 | CI weakened to pass | L | S1 | §20.7 comparison | absolute prohibition | revert | T11 |

---

## 24. Rollback and recovery strategy

| Level | Action | Reversibility |
|---|---|---|
| **Task** | one commit per task; `git revert <sha>` | complete — the only schema change is additive |
| **Phase** | `git revert <first>..<last>`; `master` untouched | complete |
| **Storage default** | set `NOEMA_STORE_DIR=/tmp/noema-store` (or the legacy path) → previous behaviour exactly | complete |
| **Migration (before the product has written anything)** | delete the **migrated** destination directory: it is a validated *copy*, the authoritative data is still at the legacy source. Permitted only while the destination carries the marker `origin: "migrated"` **and** its Reality count equals the imported count (i.e. no new work exists there) | complete |
| **Migration (after new work exists in the migrated store)** | **do not delete.** Move the directory aside (`<dest>.bak`), start again, and let the user choose. Deleting would destroy realities this phase promised to protect | manual choice |
| **A `fresh` destination with realities** | **never delete.** Move aside, then decide | manual choice |
| **Attempt records** | drop the table; `/api/branch` stops writing rows | complete; no Reality affected |
| **Metadata** | drop `conversation_meta`; titles revert to derived; hidden conversations reappear | complete |
| **Verify guard** | revert the one guard | returns to today's silently-wrong behaviour (recorded as a regression) |
| **Data** | **no operation in this phase deletes or rewrites a Reality, a checkpoint or an event** | n/a |
| **Source store** | never modified by any rollback path, because no rollback path touches it | n/a |

**The contradiction v2 contained is fixed here:** v2 said "delete the destination directory" full
stop, which would have destroyed data in a populated destination. v3 permits deleting only a verified
migration copy with no new work in it, and mandates *moving aside* in every other case.

---

## 25. Acceptance criteria

Every row cites canonical test IDs (§20.3). "Evidence" is what §28's report must contain.

### 25.1 Persistence

| # | Criterion | Tests |
|---|---|---|
| P-1 | Conversations survive a backend restart | T2-10, R-04 |
| P-2 | Renamed titles survive a restart | T2-10, T7-03 |
| P-3 | Hidden state survives a restart | T2-10, T5-07 |
| P-4 | Reality relationships unchanged by this phase | T5-10, M-02 |
| P-5 | The default store is platform-appropriate and reported | T6b-01…T6b-10 |
| P-6 | `NOEMA_STORE_DIR` overrides and health says `env` | T6b-06, T6b-08, S-06 |

### 25.2 Migration

| # | Criterion | Tests |
|---|---|---|
| M-1 | A SQLite-consistent snapshot, not a file copy | M-04, E-07 |
| M-2 | Whole-store consistency proven, not assumed | E-01, E-02, E-03, E-07 |
| M-3 | Integrity validated before promotion | M-13, M-14a, M-14b |
| M-4 | The source's **data** is unchanged (P1–P5 stated exactly) | M-19 + the provenance readings in the report |
| M-5 | Repeated startup is safe | M-18 |
| M-6 | Interruption recovers | M-11 |
| M-7 | Existing destination data never overwritten | M-09, M-20 |
| M-8 | **A failed migration never blocks the next one** | S-01, S-02, S-03, S-09 |
| M-9 | No state other than `completed` presents as success | M-15, S-07 |
| M-10 | Busy/unverified sources refuse instead of guessing | M-05, E-04, E-05, E-06, S-04 |

### 25.3 Conversation management

List, open, create, rename, hide, unhide, export, empty and error states — T4-01…T4-07,
T5-01…T5-13, T7-01…T7-07.

### 25.4 Navigation

T8-01…T8-12, with T8-11 as the general non-disagreement property.

### 25.5 Retry and Verify

| # | Criterion | Tests |
|---|---|---|
| R-1 | Retry works after reload and restart with no client state | R-03, R-04 |
| R-2 | Exact parent ids and full validation preserved | R-02, R-05, R-06, R-15 |
| R-3 | The original failed record is unchanged | R-13 |
| R-4 | Un-retryable cases refused with a renderable reason | R-05, R-06, R-07, R-23, T9b-08 |
| R-5 | **Crash windows have defined outcomes and no blind regeneration** | R-19…R-25 |
| R-6 | The stated guarantee is the true one (at-most-once persistence, at-least-once compute) | §9.6's paragraph, quoted in the report verbatim |
| R-7 | Verify's label, chips and caveat match the endpoint | T9b-11, T9b-13 |
| R-8 | Verify never claims a cache-free provenance check | T9b-03, T9b-13 |

### 25.6 Quality

| # | Criterion | Evidence |
|---|---|---|
| Q-1 | Eight gates pass | `tools/ci_local.sh` output pasted |
| Q-2 | No frozen test changed | `git diff --stat` on the frozen list |
| Q-3 | Baselines re-measured and unchanged | the two commands' output |
| Q-4 | Coverage floors unchanged, new code measured | gate H output |
| Q-5 | The 161-test inventory reconciles | the report's §20.4 table, recomputed by the reviewer |
| Q-6 | Windows checklist run or explicitly not run | each W item's status |
| Q-7 | No weight, dependency, inference or LAYA work | the command log |

---

## 26. Definition of done

Phase 1.12 is done when §25 holds **and**:

1. A reviewer can reproduce every claimed number from the report's commands.
2. Every `[C]` has a recorded answer with evidence, or an explicit "not answerable; here is what was
   assumed and why".
3. Every invariant row of §17 names a test that exists and passes, and the frozen files are provably
   untouched.
4. The migration's guarantees are demonstrated against a **WAL source with committed data**, a
   **concurrent writer**, an **interruption**, and a **populated destination** — the four cases that
   separate a migration from a copy.
5. **No path exists on which a failed migration is later read as a completed one** (S-09 plus the
   marker rule).
6. Retry is demonstrated after a backend restart with no browser state; the original failed record is
   proven byte-identical; every crash window has a stated outcome; the report quotes the guarantee
   paragraph rather than paraphrasing it.
7. "Verified" appears in the UI only in the qualified forms of §10.2, proven by T9b-13.
8. The test inventory reconciles to 161 by tier and by task.
9. The Windows checklist is reported run / not run — never implied.
10. No file outside scope changed; every deviation is listed.
11. Commits are on `phase-0.85-real-model`, `master` untouched, nothing pushed.
12. The report's "not done" section is non-empty and honest.

---

## 27. Implementation sequence for OpenCode

1. **Read this document. Answer every `[C]`. Report conflicts before writing code.** A contradiction
   between a `[C]` answer and an `[R]` is a **stop**.
2. **Baseline** (§20.7), output saved.
3. **T6a** → **T6b** (factory, then locations + marker). Gates after each.
4. **T1 → T2 → T3 → T4 → T5.** Gates after each.
5. **T6c** (migration: consistency, startup policy, promotion) — run M-*, S-*, E-*; gates.
6. **T9a** (attempts, reconciliation, retry) — run R-*; gates.
7. **T7 → T8 → T9b.** Browser gate after each.
8. **T10** (docs, runbook, report) → **T11** (final gates, Windows checklist).
9. **Stop.** Present the report. Do not mark the phase complete if any §25 row lacks evidence.

Never reorder the runtime startup sequence (§8.3). Never edit a frozen test. Never push.

---

## 28. Required OpenCode completion report format

`docs/PHASE_1_12_SESSION_AND_PERSISTENCE.md`, in this order:

1. **Status table** — one row per task (T1…T11 with subtasks), DONE / PARTIAL / BLOCKED / NOT STARTED,
   with the commit sha.
2. **`[C]` answers** — ID, answer, evidence (command + excerpt), and any design change that followed.
   Include the two that gate other work: C-13 (does an attempt-like record already exist?) and C-25
   (window enforcement on the ids path).
3. **Files changed** — path, `+/-`, one line of purpose; separately, **files deliberately not touched**
   (the frozen list).
4. **Commands executed** — verbatim, with exit codes, including failures.
5. **Test results before/after per gate**, with §5.7's reported baseline beside the re-measured one and
   an explanation of every difference.
6. **Test inventory reconciliation** — the §20.4 table recomputed for what was actually written, with
   any deviation named (a test not written, a test split, a test merged).
7. **Measured numbers** — store and API list latency at 500 conversations, migration duration for an
   N-reality fixture, the resolved store path on this host, attempt-row count after the suite.
8. **Migration evidence** — the 21 M-outcomes, the 9 S-outcomes, the 7 E-outcomes, **and the P1–P5
   provenance readings** for one real run (file hashes compared, every created file listed and
   classified, DB row counts before/after).
9. **Crash-window evidence** — one line per window (R-19…R-25) with the observed post-restart state.
10. **Retry evidence** — one attempt record, the retry request body showing **no prompt field**, the
    byte-identity check, the plan-digest comparison.
11. **Verify evidence** — one refusal body, one applicable body, the vocabulary test name.
12. **Guarantee statement** — §9.6's paragraph quoted verbatim, with a sentence on what it does not
    claim.
13. **Windows checklist** — each item run / not run, with what was seen.
14. **Deviations** — every difference from this plan and why. Silence is not an option.
15. **Not done** — what was not implemented, tested or measured, and why.
16. **Git state** — branch, commits, `git status`, `master` untouched, nothing pushed.
17. **The claim** — one paragraph: which §25 rows hold and which do not.

---

## 29. Approval gates

| Gate | What | Status in this plan | If refused |
|---|---|---|---|
| **G-1** | Model weights (any download or cache population) | **not crossed** | 1.12 still ships |
| **G-2** | Major dependency install | **not crossed** | 1.12 still ships |
| **G-3** | Machine configuration (drivers, page file, PATH, registry, system Python) | **not crossed** | 1.12 still ships |
| **G-4** | Destructive operations | **crossed in exactly one, narrowly specified place** (below) | an interrupted migration cannot self-recover: state stays `INTERRUPTED`, the manual step is documented in §11.11 |
| **G-5** | Changing a protected architecture or one of the 17 invariants | **not crossed**; three additive surfaces are declared — `conversation_meta`, `attempts`, and one guard in `core/runtime/transparency.py` — plus a new marker file `.noema-store.json` inside the store | revert the surface; the phase reduces to read-only listing |
| **G-6** | Replacing the active model or decision provider | **not crossed** | n/a |
| **G-7** | Publishing, deploying, tagging, pushing | **not crossed** | n/a |
| **G-8** | Creating a directory in the user's real data location | **crossed only in the states of §11.10 that say "Destination created? yes"** — `NOT_REQUIRED_ENV`, `NOT_REQUIRED_NO_SOURCE`, or as the promoted staging directory of `COMPLETED`. **Never** on any failure, lock, conflict or degraded path. Tests must never trigger it (T6a-01/-02) | set `NOEMA_STORE_DIR`; health reports `env` |
| **G-9** *(new)* | **A store-wide write-lock protocol (SWL)** — `store.lock` acquired `O_EXCL` by every writer | **proposed, deliberately not required for 1.12.** Layer L0 only. It is a **compatibility change** affecting `RealityStore`, `CheckpointStore` and the factory, and it cannot bind older builds. 1.12's consistency guarantee rests on L1–L4 instead | defer indefinitely; the migration still refuses unsafe sources |
| **G-10** *(new)* | **Operator quiescence confirmation** — `NOEMA_MIGRATE_CONFIRM_QUIESCENT=1` | crossed **only** when the source cannot be locked and shows activity inside the quiet window. Without it, the state is `SOURCE_UNVERIFIED` and startup fails closed | the user stops the other process and retries; nothing is lost |
| **G-11** *(new)* | **`NOEMA_MIGRATION_SKIP=1`** — declare the destination authoritative and ignore the legacy source | crossed only by an explicit operator action; recorded in the destination marker and surfaced in health | the product refuses to guess between two candidate stores |

**G-4, stated exactly.** T6c may delete **only**:
* the directory `<dest>.migrating`, and
* only when it contains a `migration.json` whose `tool` identifies this application and whose `source`
  equals the legacy path being migrated, **and** its `state` is not `completed`.

It may never delete: the source store (any file, any directory), the destination, `<dest>.lock`, any
Reality record, any checkpoint, any event, or any staging directory whose `migration.json` does not
match. Every deletion is logged with the path and the prior state.

**No approval of G-4 or G-8 is requested in this revision.** Both are specified here so they can be
reviewed as part of the plan; the approval request follows the user's acceptance of v3 as a whole, and
then applies to those two operations specifically.

---

## 30. Out-of-scope follow-up items

1. **Streaming, cancellation, progress** — Phase 1.9.
2. **Fan-out generation** — Phase 1.10.
3. **Graph search/filter/collapse/performance** — Phase 1.11.
4. **Onboarding redesign** — Phase 1.16.
5. **Store-wide write lock (G-9)** — the forward improvement that would make L0 possible; needs an ADR
   and a compatibility note for stores written by older builds.
6. **Adopting an orphan record** (`uncertain(ORPHAN_RECORD)`) — completing an interrupted `put()`
   requires an index-write path that this phase deliberately does not add.
7. **Persisting the verify comparison Reality** — makes `clean_reality_id` real; rejected here because
   a click would write records.
8. **Serialising intervention specs on the Reality record** — the root cause behind §10.3; would fix
   Verify properly and make any future recomputation trustworthy. Needs an ADR and a compatibility
   story.
9. **Attempt-row retention/pruning.**
10. **Purge (hard delete)** — needs its own destructive approval.
11. **Mode and selection in the URL** (`#/c/<id>/graph/<reality>`).
12. **Non-blocking migration** — §11.9 chose synchronous by design.
13. **Strict-hash migration mode as the default** (`NOEMA_MIGRATE_STRICT=1` exists but is opt-in on
    cost grounds).
14. **Write buffering in degraded mode** — deliberately rejected, not deferred: a buffer would be a
    second source of truth that could later be mistaken for the store.
15. **Cross-machine store portability** — Phase 1.15.
16. **`[C]` findings that turn out to be defects** (e.g. C-6's empty-conversation behaviour) — fix only
    inside the owning task's scope; otherwise report.

---

## Epilogue — exactly what changed from v2, and what still depends on OpenCode

### Changed from v2

1. **New decision D-6 and §11.10's per-state startup table**: a fail-closed policy, distinct exit
   codes 3/4/5/6, an opt-in degraded read-only mode, and the rule that the destination is **not
   created** in any unresolved state. New tests **S-01…S-09** (S-09 is the regression test for the
   self-poisoning trap).
2. **§11.3 destination identity** via a `.noema-store.json` marker, so an empty directory can never be
   mistaken for "a populated destination".
3. **New decision D-7 and §11.4's layered exclusion** (optional SWL / SQLite write-lock probe /
   before-and-after manifest / operator confirmation) with new tests **E-01…E-07**, and new approval
   gates **G-9** (SWL, deferred) and **G-10** (quiescence confirmation).
4. **§11.12 replaces v2's "byte-identical source directory"** with five separated claims P1–P5 and the
   measurements each requires.
5. **New decision D-8 and §9.5/§9.6**: a five-state attempt machine, startup reconciliation against
   both the index and the directory, an explicit **at-most-once persistence / at-least-once compute**
   guarantee, and new tests **R-18…R-25**.
6. **§9.7's 15-row field mapping** covering all 14 repository fields plus `allow_duplicate`, with
   `dry_run` excluded by construction and `plan_digest` added so the price-then-execute discipline
   survives a restart (**R-16, R-17**).
7. **New decision D-9 and §9.8**: `core.continuation.resolve(continuation=True, parent=None)` is shown
   to refuse `[A-repo]`, so root retry adopts the repository's existing recorded-ids pattern from
   `verify_reuse`, with identity and window checks; child retry keeps the resolver unchanged.
8. **New decision D-10 and §16.3's 16-transition table** plus the `UNRESOLVED` state; T8 grows from 5
   to **12** browser tests, including T8-11's general non-disagreement property.
9. **§14.10 readiness semantics** — `503 STORE_NOT_READY` with no side effect, and health reporting
   `legacy_readonly`.
10. **§20.3's single canonical inventory (161 tests)** with the arithmetic of §20.4, and corrections to
    v2's numbers (retry 13 vs 15 named → **25**; migration 20 vs 21 → **21 matrix rows + 37 T6c
    tests**).
11. **§24's rollback contradiction fixed**: a populated destination is moved aside, never deleted.
12. **§29's G-4 and G-8 rewritten precisely** (exact deletion set; exact creation states), plus G-9,
    G-10 and G-11; and no approval is requested in this revision.
13. **§23 extended** with the new risks (self-poisoning, manifest evasion, degraded-mode misuse,
    skip-flag misuse, uncertain-attempt stranding).
14. **§28's report** gains the crash-window matrix, the P1–P5 provenance readings and the inventory
    reconciliation — the three things v2's report format could not have produced.

### Still dependent on OpenCode's local repository investigation

* **C-1** — whether frozen tests pin `verify_reuse`'s silent fallback. If they do, §10.3's guard is
  dropped and T9b ships the action disabled for spec'd runs.
* **C-2, C-3, C-16, C-17** — the entry-point inventory, the bare `create_app()` call sites, and whether
  anything imports `api.app`; T6a's edit list is written from these and cannot be guessed here.
* **C-4, C-5** — whether a legacy store exists on the machines in use and its `journal_mode`; these
  decide how much of T6c is exercised manually versus against fixtures.
* **C-13** — whether `POST /api/branch` already records an attempt-like event with the full config. If
  it does, **T9a must not build a duplicate source of truth**; this is a stop-and-report item.
* **C-18, C-19, C-26** — schema-version placement, how often `prompt_token_ids` is missing, and whether
  `label` carries semantics.
* **C-25** — whether the context window is enforced on the ids path. This decides whether root retry
  adds one explicit bound check or none.
* **C-27, C-28, C-29, C-30** — whether the recorded-ids pattern is verifier-only, the store's
  transaction boundaries, the absence of any existing file-lock utility, and confirmation of the
  `put()` orphan window that reconciliation must scan for.
* **C-6 … C-12, C-14, C-15, C-20 … C-24** — the smaller read-path, health-shape, verify-persistence,
  icon, motion, fixture-seeding and static-server questions.
* **Everything Windows (W-checklist, §22)** — including whether `O_EXCL` locking (F5) and directory
  promotion (F1) behave as the plan assumes on the user's machine. **Not run, not claimed.**

---

*End of the revised plan (v3). No code was written, no test was run, no Git state was changed, and no
claim about the live repository or the Windows host is made. Implementation requires explicit user
approval of this document; G-4 and G-8 are specified but not requested here.*
