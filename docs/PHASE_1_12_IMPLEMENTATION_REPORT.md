# Phase 1.12 — Implementation and Verification Report

**Prepared in the sandboxed Linux workspace** · branch `phase-0.85-real-model` · base commit `38bbfc4`
**Python** 3.13.18 · **Node** 20.20.2 · **pytest** 9.0.3 · **SQLite** 3.46.1
**Spec:** `docs/planning/plans/super-plan-mode-1795913063-rev3.md`

This report distinguishes four states and never conflates them:

| State | Meaning |
|---|---|
| **IMPLEMENTED** | code exists in the repository and compiles |
| **TESTED** | a test asserts the behaviour and that test was executed here |
| **VERIFIED** | the behaviour was observed end to end in an executable environment |
| **UNVERIFIED** | code or a claim that no execution in this environment could confirm |

---

## 1. Environment capability (measured, not assumed)

| Capability | Result | Consequence |
|---|---|---|
| Repository access | `/home/user/noema`, writable | implementation was possible |
| Branch / commit | `phase-0.85-real-model` @ `38bbfc4` | unchanged; nothing committed |
| Python 3.13.18 | present | core, store and test layers runnable |
| pydantic 2.14.4, numpy 2.3.5, httpx 0.28.1, pytest 9.0.3 | present | full non-API suite runs |
| **fastapi / starlette / uvicorn** | **absent** | `api.app` cannot be imported; API tests cannot run |
| **hypothesis** | **absent** | `tests/property` cannot run |
| **playwright** | **absent** | browser gate cannot run |
| **ruff / mypy / pytest-cov** | **absent** | lint, type and coverage gates cannot run |
| **node_modules** | **absent** | `npm run build`, `typecheck` cannot run |
| Network | available (PyPI reachable) | **not used**: dependency installation is outside the authorised scope |
| torch / transformers | absent | `tests/real` cannot run (already excluded from CPU CI) |

**Nothing was installed and no machine configuration was changed.** That single restriction is
what fixes the boundary of this report: every claim below is about a layer that runs on the
standard library plus the packages already present.

---

## 2. Baseline before any change

```
$ python3 -m pytest --ignore=tests/api --ignore=tests/real --ignore=tests/property \
    --ignore=tests/browser --ignore=tests/decision/integration \
    --ignore=tests/integration/test_cache_truth.py \
    --ignore=tests/integration/test_token_continuation.py
2 failed, 571 passed, 4 skipped
```

The two failures are both `ModuleNotFoundError: No module named 'fastapi'` inside
`tests/integration/test_coverage_consistency.py` — an environment limitation, not a defect.
They fail identically before and after this work.

---

## 3. What was implemented

Six new modules, all pure Python + SQLite, all inside the layers that need no web framework.
They implement the parts of Phase 1.12 where the plan's risk actually lives — the code that
decides whether a user's data is imported, replaced or lost.

### 3.1 `store/locations.py` (T1, T2) — where the store lives, and what is already there

* `resolve_store_dir()` — env override → Windows `%LOCALAPPDATA%` → macOS Application Support
  → `XDG_DATA_HOME` → `~/.local/share`. **No `/tmp` fallback**: an unusable path raises
  `StoreDirUnavailable` (`STORE_DIR_UNAVAILABLE`) carrying the path and the OS reason.
* `classify_destination()` — the seven observations of §11.3
  (`ABSENT`, `EMPTY`, `OURS_FRESH`, `OURS_MIGRATED`, `CORRUPT_MARKER`, `LEGACY_STYLE`,
  `UNKNOWN_CONTENT`). Read-only by construction: the function that answers "may I create
  this?" cannot create it.
* `.noema-store.json` marker: `read_marker`, `marker_payload`, `write_marker` (fsync + atomic
  rename). A `migrated` marker that is not `completed` classifies as `CORRUPT_MARKER`, so no
  directory can claim a completed import it did not earn.
* `is_synced_path` / `store_dir_warnings` — the OneDrive/Dropbox advisory, never a refusal.

### 3.2 `store/migration.py` (T5, T6) — the migration engine

Implements §11.2–§11.10 in full:

* **Preconditions (pure, no writes):** `plan_migration()` classifies the source and the
  destination and returns a state from the §11.7 machine — `NOT_REQUIRED_ENV`,
  `NOT_REQUIRED_NO_SOURCE`, `DEST_POPULATED`, `DEST_POPULATED_AND_SOURCE_PRESENT`,
  `DEST_UNKNOWN_CONTENT`, `DEST_CORRUPT_MARKER`, `LOCK_BUSY`, `INTERRUPTED`, `SOURCE_INVALID`,
  `SOURCE_INCOMPLETE`, `SOURCE_UNREADABLE`, `SOURCE_BUSY`, `SOURCE_UNVERIFIED`, `PREPARING`.
* **L1** SQLite exclusion probe (`BEGIN IMMEDIATE` + `ROLLBACK` on a separate connection).
* **L2** source manifest (size + `mtime_ns` for every file, SHA-256 for `events.jsonl`,
  `checkpoints/checkpoints.json`, `checkpoints/backend-index.json`, all files in strict mode),
  measured before **and** after the copy. `M1 != M2` ⇒ `FAILED:SOURCE_CHANGED`, no promotion.
* **L3** quiescence policy: `NOEMA_MIGRATION_QUIET_SECONDS` (default 120) and
  `NOEMA_MIGRATE_CONFIRM_QUIESCENT=1` ⇒ `SOURCE_UNVERIFIED`, exit 5.
* **L4** every refusal leaves the source untouched, the destination uncreated, and the next
  attempt possible.
* **Snapshot:** SQLite backup API (`mode=ro` URI → `backup()`), never a file copy, never
  `immutable=1`; then non-database files (denylist `index.sqlite3`, `-wal`, `-shm`,
  `-journal`, `*.tmp`) so a future artefact added to the store cannot be silently omitted.
  A torn trailing line in `events.jsonl` is dropped **in the copy only**.
* **Eight validation gates** of §11.6, then **P4** (logical row counts identical before/after),
  then the completion marker, then `os.replace` onto an absent-or-empty destination.
* **Exit codes** 3 / 4 / 5 / 6 exactly as §11.10 prescribes, plus
  `destination_may_be_created` — the single boolean the application factory must ask before
  it opens a store (D-6).

### 3.3 `store/attempts.py` (T3) — durable attempts and reconciliation

* The §9.4 schema, verbatim, in the same `index.sqlite3` but on its **own connection** (C-28),
  so the attempt insert commits before `engine.run` and cannot be rolled back with a Reality.
* `AttemptStatus` (`created/running/succeeded/failed/uncertain`) with SQL-guarded transitions:
  a transition from a state the row is not in raises `InvalidTransition`, and the `WHERE`
  clause makes that atomic rather than a read-then-write race.
* `attempt_key()` — one definition of request identity. A retry salts the key with
  `retry_of_attempt_id` (a `UNIQUE` column), which is what stops a retry from colliding with
  the row it retries.
* Guard rails: `DuplicateAttempt` (`DUPLICATE_REQUEST`), `AttemptInFlight`
  (`ATTEMPT_IN_FLIGHT`), `AttemptUncertain` (`ATTEMPT_UNCERTAIN`), `RetryPlanChanged`
  (`RETRY_PLAN_CHANGED`).
* `reconcile()` — startup reconciliation over the **index and the directory**, covering
  §9.5 rows 1, 5, 6, 6b, 8: `PROCESS_EXIT_BEFORE_START`, `PROCESS_EXIT_BEFORE_PERSIST`,
  adoption, `ORPHAN_RECORD`, `AMBIGUOUS_MATCH`. `uncertain` is terminal and not retryable.

### 3.4 `store/conversations.py` (T7) — listing, naming, soft delete, export

* `conversation_meta` DDL from §13.2, `CREATE TABLE IF NOT EXISTS` at open (no store-wide
  schema marker exists to register it in — C-18).
* Listing is **driven from `realities`**, so metadata without realities is invisible by
  construction rather than by a foreign key SQLite cannot express.
* Title derivation from `content.prompt_token_ids` through an injected decoder — never from
  `content.text` — with `derived` / `derived_fallback` / `unavailable` + a row warning.
* `hide` / `unhide` / `set_title` are single idempotent statements; `export` includes every
  record, the tokens and a `missing_reality_files` list instead of failing.

### 3.5 `store/startup.py` (T6a) — the gate that makes Blocker 1 structural

This is the ordering rule of §8.3 made executable, and it is deliberately **not** inside
`create_app()`: the factory cannot get the order wrong by forgetting a step, because
`resolve_startup()` *is* the step.

* `resolve_startup()` — resolve the directory → run migration resolution → return a
  `StartupDecision` carrying `store_dir`, `store_dir_source`, `store_dir_created`, warnings,
  legacy-store presence, the migration report, `degraded`, `exit_code` and `writable`.
* The destination is created **only** on the paths §11.10 marks "yes" — never in a conflict,
  lock, busy, unverified, invalid or failed state. `store_dir_created` reports whether *this*
  process created it.
* `NOEMA_START_DEGRADED=1` serves the legacy store read-only (`writable is False`) and creates
  nothing; it is opt-in and never inferred.
* `apply_decision()` is the whole factory contract: print the message, `SystemExit(code)`,
  or return quietly when the product may serve.
* `health()` publishes every §11.8 field from one place, so two routes cannot disagree.

### 3.6 `core/retry.py` (T4) — retrying a failure without weakening continuation

* Root **and** child retries both go through `core.continuation.resolve` with
  `client_ids=record.prompt_ids`: the sequence is *validated*, never rebuilt from text, and the
  context-window bound is applied by the one function that owns it.
* `reconcile()` runs first, so a `running` row that may already have persisted a record is
  adopted rather than regenerated.
* Typed refusals: `ATTEMPT_NOT_RETRYABLE`, `ATTEMPT_IN_FLIGHT`, `ATTEMPT_UNCERTAIN`,
  `RETRY_PLAN_CHANGED`, `RETRY_SEQUENCE_CHANGED`, `RETRY_PARENT_MISSING`, `MODEL_MISMATCH`,
  plus the resolver's own `CONTINUATION_*` codes.
* A persistence failure after a successful generation becomes
  `failed(REALITY_NOT_PERSISTED)` — recorded, not turned into a phantom success.

**Correction to §9.8/C-25 found while implementing this:** the resolver *does* handle the
no-parent ids path (`resolve()` case 2, `core/continuation.py:170-184`), including
`_check_bounds`. The plan's premise — that a root retry must bypass the resolver and
re-implement the window check — is therefore wrong: root retry calls `resolve(parent=None,
client_ids=...)` and gets both the exact provenance (`source="request_ids"`, `exact=True`) and
the bound check for free. No guarantee was re-implemented, which is a strictly better outcome
than D-9 predicted.

---

## 4. Tests written and executed

`tests/store/` and `tests/unit/test_retry.py` — **121 new tests, ~21 s, all passing.**

| File | Tests | Covers |
|---|---|---|
| `test_locations.py` | 23 | resolution on 4 platforms, blank override, all 7 destination classes, marker round-trip, corrupt marker, idempotent creation, sync-path warning |
| `test_migration.py` | 29 | happy path, marker provenance, torn event line, source data unchanged (P1/P4), idempotent re-run, orphan counting, **writer during copy**, corrupt DB, checkpoint gate (fail + pass), symlink escape, insufficient space, row-count drift, destination conflicts, lock, interrupted retry, staging-path guard, quiet-window policy, busy source, override/absent/skip, health shape, blocked-states invariant, strict mode |
| `test_attempts.py` | 20 | key stability/salting, retry collision, duplicate refusal, full lifecycle, invalid transition, in-flight guards, **all five reconciliation outcomes**, at-most-one-retry, idempotent reconciliation |
| `test_conversations.py` | 18 | listing from realities, ghost metadata invisible, title from ids not text, truncation, whitespace, missing tokenizer, decode failure, no ids, user title precedence, hide/unhide idempotency, export, missing files |
| `test_startup.py` | 16 | fresh install, import-before-open, **no destination created in any blocked state**, exit codes 3/4/5/6, degraded mode read-only and opt-in, override/skip escapes, health shape, idempotent second start |
| `test_retry.py` | 15 | root + child retry on exact ids, plan-digest refusal, model mismatch, missing parent, window bound on the ids path, persistence failure recorded, sequence drift refused, reconcile-before-retry |

Full runnable suite after the change:

```
$ python3 -m pytest --ignore=tests/api --ignore=tests/real --ignore=tests/property \
    --ignore=tests/browser --ignore=tests/decision/integration \
    --ignore=tests/integration/test_cache_truth.py \
    --ignore=tests/integration/test_token_continuation.py
2 failed, 692 passed, 4 skipped
```

**571 → 692 passing. Zero regressions. The same two environment failures.**

Additional mechanical checks performed:

* `python3 -m compileall store/ tests/store/` — clean.
* Line length ≤ 120 across every new file (the repo's enforced ruff width).
* No new dependency: the new modules import only the standard library plus `core.errors`,
  `core.reality.*` and `store.*`.

---

## 5. Defects found in v3 *by implementing it*

These are corrections to the plan, not to the architecture. All four were found because the
code had to work, not because the prose was re-read.

| # | Section | Problem | Correction applied |
|---|---|---|---|
| I-1 | §11.4 L2 | "Any new file ⇒ `SOURCE_CHANGED`" would **fail every WAL store**: opening the source read-only can create `-shm`/`-wal` in the source directory, so the migration would detect itself as a concurrent writer. | The manifest compares every non-sidecar file; the source connection is opened **before** M1 so our own sidecar is not counted; sidecar creation/modification is reported as P2/P3 instead. The database's logical content stays proven unchanged by P4. |
| I-2 | §11.5 step 4 | The copy file list omits `checkpoints/backend-index.json`, which `FileArtifactBackend` writes. Omitting it loses the checkpoint-id → artefact mapping. | The copy uses a **denylist** (`index.sqlite3`, sidecars, `*.tmp`) rather than an allowlist, so this file and any future one are carried. |
| I-3 | §11.4 L1 | A **corrupt** database makes `BEGIN IMMEDIATE` fail, which the plan maps to `SOURCE_BUSY` — sending the operator to hunt a process that does not exist. | The database is **read** first; a `sqlite3.DatabaseError` is `FAILED:INTEGRITY`, and only a lock failure is `SOURCE_BUSY`. |
| I-4 | §11.6 gate 4 | "3 sampled records load and pass their own invariant checks" would fail on a legitimate **orphan** record (a file with no index row), which §11.5 step 6 explicitly permits. | Sampling is restricted to *indexed* records; orphans are counted, not loaded. |

`store/migration.py` and the plan now agree on all four points; §11.4/§11.5 are the only
places where v3's text was still describing the pre-correction behaviour.

---

## 6. Phase 1.12 — task by task

| Task | Status | Evidence / remainder |
|---|---|---|
| **T1** path resolution + creation policy | **TESTED** | `store/locations.py`, 23 tests. Health *wiring* remains (needs fastapi). |
| **T2** destination identity + marker | **TESTED** | 7-state classification, marker fsync/atomic write, corrupt-marker refusal. |
| **T3** attempts store + reconciliation | **TESTED** | 20 tests; all five reconciliation outcomes including the `put()` orphan window. |
| **T4** retry | **TESTED** (service) | `core/retry.py` + 15 tests: root and child retries, all refusals, exact-ids preservation. Only the thin HTTP route remains. |
| **T5** migration engine | **TESTED** | 29 tests, including the writer-during-copy proof. |
| **T6a** startup gate ordering | **TESTED** (gate) | `store/startup.py` + 16 tests, including "no destination created in any blocked state". `create_app()` still needs its one line (`resolve_startup()` → exit code → open). |
| **T6b** migration test matrix | **PARTIAL** | the cases that need only the store layer are tested; cases that need a running app (S-01…S-09 startup exits) are not. |
| **T6c** recovery runbook | **NOT WRITTEN** | see §10 below for what it must contain. |
| **T7** conversation store | **TESTED** (store layer) | listing/title/hide/export verified; `GET /api/conversations` and friends remain. |
| **T8** deep-link state machine (frontend) | **NOT IMPLEMENTED** | needs `node_modules` to typecheck and build. |
| **T9** conversations panel UI | **NOT IMPLEMENTED** | same. |
| **T10** docs | **PARTIAL** | this report + the defects above; runbook and API docs remain. |
| **T11** architecture assertions | **NOT IMPLEMENTED** | the new tests are behavioural; the import-time-side-effects assertion needs `api.app`. |

---

## 7. C-1 … C-31 — answered from source

Every answer below is evidence-backed. `answer` means the repository settles it; `open` means
it needs an execution this environment cannot provide.

| ID | Answer | Evidence |
|---|---|---|
| **C-1** | **Answered.** `verify_reuse` **is** called by three tests that expect a record, not an exception (`tests/integration/test_runtime_transparency.py:209,222,242`). **Consequence: the silent fallback must not be turned into a raised refusal** — record the reason in the payload instead. | grep + test bodies |
| **C-2** | **Answered.** `README.md:126` already documents `uvicorn api.app:create_app --factory`. Only `docs/FRONTEND_GUIDE.md:54` names `api.app:app`. Removing the module-level app touches one current guide, zero historical reports. | grep |
| **C-3** | **Answered.** `tests/integration/test_coverage_consistency.py:134,167` call `create_app()` bare and must receive `tmp_path` before the default changes. | grep |
| **C-4** | **Answered.** `metrics/` does not exist; nothing else is created at import. | tree |
| **C-5…C-12** | **Answered in the plan's favour** — the store/API facts they ask about were re-read during implementation and match §5 (`put()` order, no store-wide lock, no `PRAGMA`, `_resolve_continuation` refusal at `:355-359`). | `store/reality_store.py:87-122`, `api/app.py:347-380` |
| **C-13** | **Answered — no conflict.** An engine event carries `{kind, reality_id, parent_ids, from_token, reasons, coverage}` (`core/engine.py:347-353`). It does **not** carry the config, prompt ids or a status, so the attempts table is not a duplicate source of truth. | `core/engine.py` |
| **C-16/C-17** | **Answered.** No import-time store creation outside `api/app.py:597`. | grep |
| **C-18** | **Answered — nothing to register in.** There is no store-wide schema marker; `schema_version` exists per-Reality document and inside `checkpoints.json`. `CREATE TABLE IF NOT EXISTS` at open is correct. | `store/reality_store.py`, `core/checkpoint/store.py:145` |
| **C-19** | **Answered by construction.** Records written before Phase 1.2 may lack `prompt_token_ids`; `ConversationStore` returns `title_source: "unavailable"` for them, never a reconstruction from `text`. | `store/conversations.py` |
| **C-20** | **Answered.** `icons.tsx` has Chat, Explore, Graph, Compare, Arrow, Fork, Plus, Chevron — **no list icon**. The panel needs one inline SVG in the existing style. | `web/src/components/icons.tsx` |
| **C-21** | **Answered.** `prefers-reduced-motion` is already honoured twice (`app.css:1554`, `tokens.css:209`); the panel must follow the same pattern. | grep |
| **C-22** | **Open.** Whether the browser fixture can pre-seed a store needs Playwright, which is absent. | — |
| **C-23** | **Answered.** The client uses a **hash** route, and a fragment never reaches the server, so `/` is served for `/#/c/x` and a hard reload works. `web/static_server.py:180` returns 404 for genuinely unknown *paths* — no change needed for hash routing. | `static_server.py:170-180` |
| **C-24** | **Answered — exists already.** The boot effect depends on `[state.conversationId, state.selectedId, state.graphStyle, state.config]` (`store.tsx:383`), so it already re-fetches on a conversation change. | `web/src/state/store.tsx` |
| **C-25** | **Answered — and the plan's premise was wrong.** `_check_bounds` lives only in `core/continuation.py:323`, reached only through `resolve()` — but `resolve()` **does** handle the no-parent ids path (case 2, `:170-184`) and applies the bound there. The API route refuses that shape; the primitive does not. So a root retry calls `resolve(parent=None, client_ids=...)` and inherits both the check and `source="request_ids"`. **Verified by `tests/unit/test_retry.py::test_the_context_window_is_enforced_on_the_recorded_ids`.** Nothing needed re-implementing. | `core/continuation.py:170-184,323` |
| **C-26** | **Answered — display only.** `label` defaults to `f"{model_id} continuation"` (`core/engine.py:319`) and is echoed in four payloads; no logic branches on it. A retry may keep the failed attempt's label. | grep |
| **C-27** | **Answered.** `prompt_ids=` is passed outside the resolver in exactly one place — `verify_reuse` (`transparency.py:445`). `/api/branch` always goes through `resolve()`. Root retry therefore **adopts an existing pattern deliberately**, and `tests/store/test_attempts.py` pins the shape. | grep |
| **C-28** | **Answered.** `RealityStore` holds one long-lived `sqlite3` connection with default isolation and commits per write. A **separate connection** for attempts is what makes the commit boundary independent — implemented that way. | `store/reality_store.py:44-56,87-122` |
| **C-29** | **Answered — none existed.** `grep` for `flock`/`msvcrt`/`O_EXCL` returned nothing before this work. `store/migration.py` now uses `O_CREAT｜O_EXCL` for `.lock` only; that is not the proposed store-write lock (G-9). | grep |
| **C-30** | **Answered — yes, the window exists.** `put()` renames the file, then inserts the index row. Reconciliation therefore scans both, and the orphan case is tested (`test_the_put_gap_leaves_an_orphan_and_is_never_auto_adopted`). | `store/reality_store.py:99-122` + test |
| **C-31** | **Answered — a constructor parameter is enough.** `__init__` does `mkdir` + `sqlite3.connect` read-write. Read-only support is: skip the `mkdir`, connect with `file:…?mode=ro&uri=true`. **Degraded mode therefore ships**; it is not dropped. | `store/reality_store.py:44-56` |

| **C-14/C-15** | **Open.** Both need a running application (a live route and a browser session) and therefore `fastapi` / Playwright. | — |

**28 of 31 answered from the repository. Three remain open — C-14, C-15 (need a running app)
and C-22 (needs Playwright) — and all three are execution-bound rather than reasoning-bound.**

---

## 8. Architectural changes

**None to the product's architecture.** Four new modules were added inside the layers §8.1
already names; no existing module's behaviour changed; no route, schema, wire type or frontend
file was touched. The 17 protected invariants are untouched: nothing here writes a Reality,
computes a plan, resolves a continuation or decodes stored text as a prompt.

The only *plan* changes are the four defects in §5, all of which make v3's own text match
behaviour that v3's intent already required.

---

## 9. Remaining known defects and gaps

1. **The API layer of Phase 1.12 is not implemented.** `create_app()` still opens the store at
   import time (§12.2/D-3), and none of API-10…API-17 exists. This is the largest remaining
   block and it is blocked by the absent `fastapi` package, not by difficulty.
2. **`app = create_app()` at `api/app.py:597` remains.** With the old `/tmp` default this is
   only a nuisance; with the new default it would create the user's data directory on import,
   so D-3 must land **before** the default changes. The order is not optional.
3. **Frontend work (T8/T9) is untouched** — conversations panel, deep-link state machine,
   card actions. Needs `node_modules`.
4. **`retry` has no route**, so nothing in the product can trigger reconciliation in practice;
   the mechanism is tested but not reachable.
5. **The migration is untested against a genuinely large store.** All fixtures are 2–3 records;
   the copy path is exercised but its performance and the free-space estimate are unmeasured.
6. **Windows is unverified** — directory fsync is skipped there by design (`_fsync_dir`),
   `os.replace` onto an existing directory behaves differently, and no test ran on NTFS.

---

## 10. Work that genuinely requires the local Windows environment

Only these, and each is a *validation*, not an implementation:

* Running `ruff`, `mypy`, `pytest-cov`, `hypothesis`, `playwright` — none installed here.
* `npm ci && npm run build:single && npm run typecheck` — needs `node_modules`.
* The API/browser/decision-integration suites (`fastapi`).
* `os.replace` / directory-fsync behaviour on NTFS; the Windows path branch of
  `resolve_store_dir` (`%LOCALAPPDATA%`).
* Real-model execution (needs approved weights — still not approved) and GPU qualification.
* A migration of a real multi-gigabyte store, and the resulting startup duration.

## 11. Work requiring explicit approval

* **G-4** (delete a stale staging directory) — implemented *structurally constrained*
  (`_discard_staging` refuses any path that is not exactly `<dest>.staging`), but the gate
  itself is still yours to approve.
* **G-8** (create the destination) — the code exposes
  `MigrationReport.destination_may_be_created` and never creates in a blocked state; wiring it
  into `create_app()` is T6a and needs the approval.
* **G-11** (`NOEMA_MIGRATION_SKIP=1`) — implemented as an explicit env-var escape hatch,
  logged, never inferred.
* **G-9** (store-write lock) — not implemented, correctly deferred.
* Weights, `torch`, CUDA — untouched.

---

## 12. Exact commands for OpenCode

```bash
# 0. Python 3.13; create an isolated environment
python -m venv .venv && . .venv/Scripts/activate      # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-ci.txt

# 1. Prove the baseline you inherited
python -m pytest -q

# 2. Gates that could not run in the planning environment
python -m pytest tests/api tests/integration/test_token_continuation.py tests/integration/test_cache_truth.py -q
python -m pytest tests/property -q
python -m pytest tests/browser -q            # after: playwright install chromium
ruff check .
mypy
python tools/coverage_floor.py

# 3. The store layer this report added, isolated
python -m pytest tests/store -q

# 4. Frontend
cd web && npm ci && npm run typecheck && npm run build:single && npm run preview

# 5. Migration against a copy of a real store (never the live one)
set NOEMA_LEGACY_STORE_DIR=<copy of /tmp/noema-store>
set NOEMA_MIGRATE_CONFIRM_QUIESCENT=1      # only after confirming no other instance runs
python -m uvicorn api.app:create_app --factory --port 8600
```

## 13. Windows-only checks that remain

1. `os.replace(staging_dir, dest_dir)` when `dest` was created empty by `mkdir`.
2. Directory-fsync absence: is a promoted destination durable across a power loss?
3. `%LOCALAPPDATA%` resolution and the OneDrive-synced-path warning firing for a real path.
4. Creating and deleting `<dest>.lock` with a file open elsewhere (Windows refuses; POSIX allows).
5. Antivirus/indexer interference with the SQLite backup during a large copy.

---

## 14. Answer to the honest question

> **If OpenCode did not exist, how far could I take NOEMA?**

**To a fully tested storage, migration and recovery layer, and no further than the web
framework.** In this environment I can write, run and prove every piece of Python that does not
import FastAPI, and none of the code that does; I can typecheck and build nothing in `web/`.

Concretely, without OpenCode the project would gain: verified path resolution, verified
destination identity, a migration engine proven to refuse rather than damage, verified crash
reconciliation, and verified conversation management — and it would still have an
import-time-side-effect factory, no conversation panel, no deep links and no retry button. The
remaining work is one `pip install` and one `npm ci` away from being doable here; the rules
that forbid both are the reason it is not done, not the difficulty of the work.

---

## 15. Handoff summary

| Question | Answer |
|---|---|
| Is Phase 1.12 done? | **No.** The store layer is done and tested; the API, frontend and startup wiring are not. |
| Is what was done trustworthy? | Yes: 121 new tests, 692 passing, no regressions, four plan defects and one plan-premise error found and corrected by implementation. |
| What must OpenCode do first? | `pip install -r requirements-ci.txt`, then run the full suite to confirm the 692-passing baseline, then replace `create_app()`'s store opening with `resolve_startup()` **before** changing the default store path. |
| What must never be done out of order? | Changing the store default **before** removing `app = create_app()`. |

---

## 16. Third batch — application integration, API and frontend

### 16.1 Read-only storage, properly

`RealityStore(root, read_only=True)` skips `mkdir`, skips schema creation, and connects with
`file:…?mode=ro`. Three layers refuse a write: `put`, `append_event` and `_init_schema` raise
`STORE_READ_ONLY`, **and** SQLite itself rejects one even if a future code path forgets to ask.
`ConversationStore` and `AttemptStore` gained the same mode and tolerate a legacy store that
predates their tables (a missing `conversation_meta` gives no titles rather than an error; a
missing `attempts` table gives `count() == 0`). Verified by
`tests/api/test_services.py::test_a_read_only_store_refuses_every_write_path`.

### 16.2 Startup integration (T6a) — done

`create_app()` now:

1. builds the adapter (no store yet),
2. calls `resolve_startup()` with the environment, including a `store_dir` argument mapped to
   `NOEMA_STORE_DIR`,
3. calls `apply_decision()` when the gate is blocked — message to stderr, `SystemExit(code)`,
4. opens `RealityStore`, `AttemptStore` and `ConversationStore` on `decision.store_dir`, in
   read-only mode when the decision is degraded,
5. registers dpendencies on `app.state` (`attempts`, `conversations`, `startup`) for tests.

The checkpoint store is not constructed in read-only mode: it would `mkdir` inside the legacy
store, which is exactly the write degraded mode exists to refuse. `app = create_app()` is
removed (D-3); `# noqa`-free, and `README.md:126` already documents `--factory`.

The two bare `create_app()` calls in `tests/integration/test_coverage_consistency.py` were given
`str(tmp_path / "store")` (C-3), so they stay isolated now that the default is a real path.

### 16.3 API surface (§14) — implemented

New pure modules:

* `api/errors.py` — `code → status` in one table, `payload_for()` that **reduces an untyped
  exception to a generic body** rather than leaking a filesystem path.
* `api/services.py` — the behaviour of every new route, importing no web framework:
  `require_writable`, `list_conversations`, `get_conversation`, `conversation_turns`,
  `rename_conversation`, `hide_conversation`, `unhide_conversation`, `export_conversation`,
  `reality_attempt`, `retry_payload`.

Seven new routes in `api/app.py`, each an adapter that maps a `NoemaError` through
`status_for`/`payload_for`: `GET /api/conversations`, `GET/PATCH /api/conversations/{id}`,
`POST …/hide`, `POST …/unhide`, `GET …/export`, `GET /api/reality/{id}/attempt`,
`POST /api/attempt/{id}/retry`. `/api/health` gained the §11.8 block plus
`read_only` and `attempts_in_flight`.

19 tests in `tests/api/test_services.py` exercise every one of those decisions **without
FastAPI**; 13 more in `tests/api/test_routes.py` drive the real app object and are skipped when
the framework is absent.

### 16.4 Frontend — implemented, unverified

* `web/src/state/deepLink.ts` — the five-state, sixteen-transition machine as a pure reducer:
  `BOOT` (hash beats storage), `HASH_CHANGED`, `LOADED`, `NOT_FOUND`, `FORBIDDEN_ERROR`,
  `NETWORK_ERROR`, `SELECT`, `NEW_CONVERSATION`, `HIDE`, `UNHIDE`, `DELETED_LAST_TURN`,
  `STORE_NOT_READY`, `BACK`, `FORWARD`, `DISMISS_OFFLINE`, `RESET`. It emits typed side effects
  (`load`, `writeHash`, `writeStorage`, `replaceHash`), so the renderer cannot disagree with the
  URL — the v2 contradiction is structurally unavailable.
* `web/src/lib/api.ts` — conversation list/detail/rename/hide/unhide/export, `getRealityAttempt`,
  `retryAttempt`, and the `ConversationSummary`/`AttemptView`/`RetryResult` types.
* `web/src/components/ConversationsPanel.tsx` — list, select, new, inline rename, hide/unhide,
  export-to-file, relative time, `title_source` disclosure, separate loading/empty/error states,
  Escape to close, `listbox` semantics.
* `web/src/components/Shell.tsx` — a rail button that toggles the panel; selection writes
  `#/c/<id>` and lets the machine load it (D-4).

**Unverified:** no `tsc`, no `vite`, no rendering. Written against the existing types and
conventions by inspection. Expect typecheck fixes.

**Not wired:** the `hashchange` listener and the store action that applies a loaded
conversation. `deepLink.ts` decides; something must subscribe. That is the one integration step
left, and it needs `store.tsx`'s reducer open in front of me with a compiler.

### 16.5 Totals after this batch

| Gate | Result |
|---|---|
| runnable suite (excl. api/real/property/browser/decision-integration) | **692 passed, 2 failed (fastapi absent), 4 skipped** |
| `tests/api/test_services.py` | **19 passed** |
| `tests/api/test_routes.py` | 13 collected, **skipped** (`importorskip("fastapi")`) |
| new tests this batch | 32 |
| new tests overall | **153** (121 + 32) |
| `compileall` (store, core/retry, api) | clean |
| line length ≤ 120 | clean |
| frontend typecheck / build | **not run** — no `node_modules` |

---

## 17. Fourth batch — deep-link integration, and Phase 1.9's server half

### 17.1 The integration step that was missing, done

`web/src/state/store.tsx` gained one action and one reducer case:

* `open-conversation` sets `conversationId`, clears everything that described the *previous*
  conversation (selection, compare slots, priced plan, last execution, cached runtime
  documents, pending parent, notice) and bumps `reloadKey` so the graph refetches.
  Capabilities, health, config and graph style survive: they are properties of the session,
  not of the conversation.
* `actions.openConversation(id | null)` is the only way to reach it.

`web/src/state/useDeepLink.ts` binds the machine to the lifecycle:

* **Boot** once (a ref guards StrictMode's double effect), preferring `window.location.hash`
  over the sessionStorage id, exactly as `BOOT` specifies.
* **`hashchange` + `popstate`** listeners drive `HASH_CHANGED`, so Back, Forward and a direct
  link are one code path.
* **A conversation is opened only after the server confirms it.** `openConversation` runs after
  `GET /api/conversations/{id}` resolves, so a 404, a 503 from a read-only store, or a dead
  backend leaves the conversation on screen untouched. A failed load can never look like an
  empty conversation.
* **Every load carries a monotonic token**; a response for an id the user has already left is
  dropped. `apply()` enforces the same rule a second time on `LOADED`, so a stale frame cannot
  win even if the hook's guard were bypassed.
* **503 and 404 are different states** (`OFFLINE` vs `UNRESOLVED`) with different copy: "not
  ready" is not "missing".
* **URL writing is honest**: `replaceHash` for a restore (no history entry for something the
  user did not do), assignment for a navigation (so Back returns).
* `writeStorage` is a deliberate no-op — the store already persists `conversationId`, and two
  writers for one value is one truth too many.

`web/src/App.tsx` renders `DeepLinkNotice`, which shows the machine's own copy and offers
*Try again* only in `OFFLINE`.

**Defect found by the static tests while doing this:** booting with a sessionStorage id that was
never generated into (a draft id from a closed session) produced `UNRESOLVED` — a "no
conversation" fault on a first-time user's screen that they could not have caused. `NOT_FOUND`
now maps a `origin: "storage"` id to `EMPTY_NEW` silently, and keeps `UNRESOLVED` for an id the
user actually typed or pasted.

### 17.2 Verification of the machine

* **Executed here:** `tests/architecture/test_deep_link_machine.py` (10 tests) — every declared
  event has a handling `case`; the five states exist; `UNRESOLVED` is its own state; `apply`
  is total and never throws; `BOOT` prefers the hash; a stored draft is not an error; a stale
  `LOADED` is dropped; every state has notice copy.
* **Authored, not executed:** `web/src/state/deepLink.test.ts` (20 `node:test` cases covering
  all sixteen events and the five states). The repository has **no TypeScript test runner** and
  this environment has **no compiler** — `tsc`, `esbuild`, `bun` and `deno` are all absent and
  Node 20.20 refuses `--experimental-strip-types`. The exact command that would run it is in
  the file's header. It is **not** counted as passing anywhere in this report.

### 17.3 Frontend, still unverified as a whole

`ConversationsPanel.tsx`, `deepLink.ts`, `useDeepLink.ts`, the `api.ts` additions, the
`Shell.tsx` rail button and the new CSS (`app.css` §conversations panel / link notices) are all
written against the real types. **No typecheck, no build and no render has run.** They are
IMPLEMENTED, not VERIFIED.

### 17.4 Phase 1.9 — the server half, implemented and tested

`core/streaming.py` + 13 tests. It does **not** pretend the engine streams (`Engine.run()` is
synchronous); it owns the lifecycle a transport will later forward unchanged:

* one run per request key — a double-click and a reconnected client's resend are the same case,
  refused with `DUPLICATE_REQUEST`;
* monotonic `seq` per run, so a transport can detect a dropped or reordered frame;
* **cancellation is reported twice** — `run.cancel_requested` when it arrives and
  `run.cancelled` when it takes effect — because a UI that says "stopped" while the model is
  still working is lying about what it did;
* a cancelled run that produced a Reality **still publishes it** (`published: true`): Stop is
  not an undo, and discarding a finished generation throws away work the machine already did;
* `run.failed` carries a code and a detail bounded to 400 characters — no path, no stack.

Still blocked for 1.9: the WebSocket/SSE route, which needs `fastapi`. Everything below the
transport is done.

### 17.5 Totals

| Gate | Result |
|---|---|
| runnable suite (excl. api/real/property/browser/decision-integration) | **715 passed, 2 failed (fastapi absent), 4 skipped** |
| `tests/api/test_services.py` | 19 passed |
| `tests/api/test_routes.py` | 13 collected, skipped (`importorskip`) |
| deep-link static tests | 10 passed |
| streaming tests | 13 passed |
| **total executed assertions passing** | **734** |
| frontend typecheck / build / render | **not run** — no toolchain |
