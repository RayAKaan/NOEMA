# Super Plan Mode — Phase 1.12: Session, conversation and persistence

| | |
|---|---|
| **Plan id** | `super-plan-mode-1795913063` |
| **Phase** | **1.12 — Session, conversation and persistence** (roadmap phase, unrenumbered) |
| **Mode** | `/spm --dry-run` — investigation + plan only. **No implementation until this is approved.** |
| **Branch** | `phase-0.85-real-model`, clean at `401501c` |
| **Rules applied** | `docs/engineering/NOEMA_PLANNING_RULES.md` (§1 repository-first, §2 roadmap preservation, §3 the 17 invariants, §5 twelve sections, §6 planning ≠ implementation) |
| **Independent of** | Phase 1.7 (host qualification, weights, torch, CUDA, real inference) — no task here needs any of them. See §15. |

---

## 1. Objective

Make a NOEMA session something a person can **leave and come back to**.

Today the bytes are already durable — every Reality is written once, fsynced and reconstructable after
a process restart (proven in Phase 1.0 and re-verified in 1.6). What is missing is the *address book*:
there is no way to list the conversations a store contains, the current conversation id lives in
`sessionStorage` (one tab, until it closes), "new conversation" is a one-way door, and the default
store directory is `/tmp/noema-store` — a location most systems empty on reboot.

Phase 1.12 turns verified persistence into a **usable** one:

1. the product can enumerate the conversations it holds, with titles that come from the record and not
   from the browser;
2. a user can reopen, rename, hide and export a conversation;
3. the store lives somewhere a conversation survives a reboot, and the location is documented and
   discoverable in the product;
4. a failed run has an action attached to it instead of a sentence — recovery becomes an experience
   (W9), not a state vocabulary.

Why it matters to NOEMA specifically: the product's whole claim is that a generation trajectory is a
*first-class, inspectable object*. A store that can hold thousands of those objects and only display
the last one is not a weaker version of that claim — it is a contradiction of it.

**This phase does not touch generation.** No adapter, no engine, no cache decision, no continuation
path. Every task below is read-side, durable-metadata or interface.

---

## 2. Current-state investigation

Everything in this section was read from the repository at `401501c` during this session. Where a
number appears, the command that produced it appears beside it.

### 2.1 Repository and working tree

| Check | Result |
|---|---|
| Branch | `phase-0.85-real-model` |
| HEAD | `401501c` — *feat(real-model): Phase 1.7 Stage A — host qualification tooling and execution readiness* |
| Working tree | clean (`git status --porcelain` → 0 lines) |
| `master` | `091ccb2`, untouched |
| Latest suites | `pytest tests --ignore=tests/real --ignore=tests/browser` → **702 passed, 1 skipped**; `pytest tests/browser` → **40 passed**; `python verify_implementation.py` → **35/35 PASS** |

### 2.2 Roadmap status, verified against the repository (not against earlier reports)

`docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` marks 1.6.1, 1.6.2, 1.6.3 **DONE** and 1.7 **STAGE A DONE**.
I did not take those on trust; each was checked against code or tests:

| Phase | Roadmap claim | Verified how | Verdict |
|---|---|---|---|
| 1.6.1 | seven defects fixed | `web/src/state/store.tsx` has no `prompts` map (`grep prompts` → none); browser test `test_a_fork_works_after_a_reload` exists and passes | **DONE** |
| 1.6.2 | eight gates | `bash tools/ci_local.sh` → `PASS A–H`, `all selected gates passed` (this session) | **DONE** |
| 1.6.3 | SPM adopted | `.opencode/commands/{spm,super-plan-mode}.md`, `.opencode/skills/super-plan-mode/`, `.super-plan-mode.json` present; this document is the first use | **DONE** |
| 1.7 | Stage A only | `experiments/real_model/*` present with 27 passing tests; no weights, no torch (`verify_windows_host.py` reports both absent) | **STAGE A DONE, B/C BLOCKED** |
| 1.8 | not started | needs real weights to measure a dose–response | **BLOCKED on 1.7** |
| 1.9–1.13 | not started | see §2.4 | **UNSTARTED** |

Nothing was assumed from `PHASE_1_7_REAL_MODEL_EXECUTION.md`'s self-report alone: the five artefacts it
names exist on disk, its test file passes in this session's CPU run, and the claim "no product code
touched" holds (`git show --stat 401501c` touches only `experiments/real_model/`, `tests/unit/`,
`docs/`, `CHANGELOG.md`).

### 2.3 What already exists for *this* phase

| Capability | Where | State |
|---|---|---|
| Append-only Reality records, one JSON file each | `store/reality_store.py:87-122` (`put`, mkstemp→fsync→replace) | working, tested (`tests/integration/test_persistence.py`) |
| SQLite index with `conversation_id`, `turn_index`, `created_at`, `state`, `relation`, `path` | `store/reality_store.py:58-84` | working — **the data a list needs is already indexed** |
| Per-conversation read | `RealityStore.conversation()` `store/reality_store.py:151` | working |
| `GET /api/conversation/{id}` | `api/app.py:533` | working |
| `GET /api/graph/{id}`, `GET /api/compare`, replay, verify-reuse | `api/app.py:563,545,576,481` | working |
| Restart durability | `tests/integration/test_checkpoint_lifecycle.py`, `tests/integration/test_persistence.py`, matrix W10 row "server restart with the same store" | verified |
| "New conversation" control | `web/src/components/Shell.tsx:48-56` → `actions.newConversation` | exists, one-way |
| Conversational pointer | `web/src/state/store.tsx:41,140,371-383` — `sessionStorage["noema.session.v1"]` | survives reload, not tab close |
| Recompute-without-cache primitive | `POST /api/reality/{id}/verify-reuse` `api/app.py:481` | exists; used for verification, not for recovery |
| CI gate that would judge this work | `tools/ci_local.sh` gates A–H, `ci/quality-baseline.json` | green today |

### 2.4 What is missing — the four facts that define the phase

**Facts, each with the line that proves it:**

1. **There is no list.** `grep -rn "conversations" api/app.py` → no route. `RealityStore` exposes
   `conversation(id)`, `children(id)`, `by_config(hash)`, `all()` and `count()`; there is no
   aggregate by conversation. The browser has no client function for one (`web/src/lib/api.ts` has
   `getConversation`, `getGraph`, `getReplay`, `getCompare` — never a list).
2. **The pointer is per-tab.** `sessionStorage` (`store.tsx:41`) is cleared when the tab closes, and
   the id is generated client-side (`store.tsx:127`). The Realities remain on disk, unaddressable.
   The acceptance matrix states this in its own words: *"Start a new conversation — works, but the
   previous one becomes unreachable"* (`docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md`, W10).
3. **The prompt text is not stored anywhere.** `Reality.as_dict()` (`core/reality/model.py:466-530`)
   records `content.prompt_token_ids` and `content.text`, where `text` is
   `decode(generated_ids)` (`core/engine.py:580`, asserted at `:694`). The user's prompt exists as
   **ids and a digest only**. So a server-derived title cannot be copied from a field — it must be
   derived from the ids, exactly the way `text` already is.
4. **The default store is `/tmp`.** `api/app.py:204`:
   `os.environ.get("NOEMA_STORE_DIR", "/tmp/noema-store")`. On Linux `/tmp` is frequently
   tmpfs or cleared on boot; on Windows the same literal resolves to `\tmp\noema-store` on the
   current drive and `mkdir(parents=True)` there normally needs elevation (recorded as **F3** in
   `experiments/real_model/PORTABILITY_FINDINGS.md`). No test can see it, because every test passes
   an explicit directory — including the browser suite (`tests/browser/test_ui_browser.py:97`).

Plus two consequences discovered while checking how the default would change:

5. **Importing `api.app` creates a store.** `api/app.py:597` runs `app = create_app()` at module
   scope. With a `/tmp` default that is harmless; with a real data directory it means
   `import api.app` — in a test, in a script, in an editor — creates directories in the user's home.
   The canonical run command in `README.md:126` is already `uvicorn api.app:create_app --factory`,
   so the module-level `app` is legacy, still referenced by `docs/FRONTEND_GUIDE.md:54`.
6. **Two tests call `create_app()` with no directory** — `tests/integration/test_coverage_consistency.py:134,167`.
   They currently write into `/tmp/noema-store`. They must be given a `tmp_path` **before** the
   default moves, or the suite starts writing to the developer's real data directory.

### 2.5 Which phase comes next — the sequencing decision

The roadmap's own rule (§0) is that a phase may not begin until the previous phase's exit criteria are
observable. 1.8 is the next phase by number and it is **not observable by construction**: its exit
criterion is a measured dose–response on real weights, which 1.7 has not produced. 1.8 is therefore
blocked, and with it the numeric order that was written assuming 1.8 would happen first.

Among the phases that 1.8 does not gate, the dependency graph decides, not preference:

| Phase | Depends on | Can it run now? | Verdict |
|---|---|---|---|
| **1.12 persistence** | nothing outside the store + client | **yes** — the data is already indexed; no model, no hardware | **this phase** |
| 1.9 streaming | a generator slow enough to stream; a cancelled run must end in `paused` with a named fault, which is a persistence/recovery concern | mechanically yes, **usefully no** | after 1.12 |
| 1.10 fan-out | distinct siblings require a model that responds to α/temperature; the deterministic stub returns identical bytes for identical ids, so "N alternatives" would be N copies | no | after 1.7 + 1.9 |
| 1.11 graph depth | a graph worth navigating; its own exit criterion is performance at 200/500/2 000 nodes | yes, but it optimises a surface whose contents vanish on tab close | after 1.12 |
| 1.13 decision gets a user | standalone | yes | after 1.12 (it renders in the same panels 1.12 touches) |
| 1.15 packaging | **1.12's** documented store location, backup and restore | no | after 1.12 |
| 1.14 LAYA | 1.7 host + 846 MB approval | no | blocked |

**Two dependencies point into 1.12 and none point out of it.** That is the definition of the next
phase. The full nine-area sweep the brief asked for is in §13.

---

## 3. Gap analysis

| # | Gap | Evidence | Severity | Closed by |
|---|---|---|---|---|
| G1 | A store cannot be enumerated; conversations are write-only | no route; `RealityStore`'s read side is `get`/`conversation`/`children`/`by_config`/`all`/`count` (`store/reality_store.py:139-175`) and none of them aggregates by conversation | **critical** — W10 | T1, T4 |
| G2 | The only pointer is `sessionStorage`, so a closed tab loses the conversation | `web/src/state/store.tsx:41,140` | **critical** — W10 | T4, T7 |
| G3 | No titles: the prompt text is not persisted, only its ids | `core/reality/model.py:466-530`; `core/engine.py:580` | high | T3 |
| G4 | Default store is `/tmp`, so a reboot can delete the product's memory | `api/app.py:204`; portability F3 | **critical** — W10 | T6 |
| G5 | No rename, no hide/delete, no export | no routes, no UI | high | T2, T5 |
| G6 | A failed run offers no action | audit §9 *"no retry"*; matrix W9 row *"no affordance"* | high — W9 | T9 |
| G7 | Import-time side effect would make the new default dangerous | `api/app.py:597`; two bare `create_app()` calls in tests | high (must precede T6) | T6 (ordered first) |
| G8 | The rail can show a count but not what the count is | `web/src/components/Shell.tsx:57` | medium | T7 |
| G9 | No deep link: a conversation cannot be bookmarked or shared between tabs | `store.tsx` has no URL read/write | medium | T8 |

Not a gap, and deliberately not "fixed" here: the append-only immutability of Reality records
(ADR-007). G5's delete is a **tombstone in a separate mutable table**, never a rewrite or removal of a
record. See §4 and §9.

---

## 4. Proposed solution

Five pieces, in dependency order:

**(a) A read-side aggregate over the existing index.** `RealityStore.conversations()` and
`.summary(id)` using SQL the schema already supports — `GROUP BY conversation_id` with
`COUNT(*)`, `MIN/MAX(created_at)`, and a lookup of the root (`parent_id IS NULL`, lowest
`turn_index`). **No migration, no new column on `realities`,** nothing rewritten. `all()` and friends
stay as they are.

**(b) One new mutable table, and only one.** `conversation_meta(conversation_id TEXT PRIMARY KEY,
title TEXT, title_source TEXT, hidden_at REAL, created_at REAL)`, created with
`CREATE TABLE IF NOT EXISTS` in the same `index.sqlite3`, alongside `realities` but with no foreign
key and no write path that touches a record file. `title` overrides the derived title when present;
`hidden_at` is a tombstone. This is the **only** place in NOEMA where a conversation-level fact is
mutable, and the reason is exact: a title and a visibility flag are *not* part of a generation
trajectory, so immutability does not apply to them. Reality records stay immutable; a test asserts
the metadata module cannot write a record (`store/conversations.py` must not import
`RealityStore.put`, checked by an architecture test).

**(c) Titles derived from the record, not from the browser.** `title_for(reality, adapter)` decodes
`content.prompt_token_ids` with the adapter's own `decode`, takes the first line, collapses
whitespace and truncates at 72 characters on a codepoint boundary. This is the same derivation the
engine already performs for `text` (`core/engine.py:580`) applied to the *prompt* half — the ids are
the source of truth and the string is derived, which is the repository's stated policy for text
(`core/reality/model.py:14`, I-2). Precedence: user title (`title_source: "user"`) > derived
(`"derived"`) > unavailable (`"unavailable"`, e.g. no adapter loaded — the list must never 500
because a tokenizer is missing).

**(d) A store location a reboot respects.** `platform_data_dir()/"noema"`:
`$XDG_DATA_HOME/noema` or `~/.local/share/noema` on Linux, `~/Library/Application Support/NOEMA` on
macOS, `%LOCALAPPDATA%\NOEMA` on Windows. `NOEMA_STORE_DIR` still wins when set. Startup **logs** the
resolved path and `GET /api/health` reports it (`store_dir`, `store_dir_source: "env"|"default"`).
One-time, non-destructive import: if `NOEMA_STORE_DIR` is unset, the new default is empty, and
`/tmp/noema-store` exists, copy it once and log that it was copied. **Nothing is ever deleted** (see
approval gate G-4). `api/app.py:597` becomes a lazy factory so importing the module creates nothing.

**(e) A conversation surface in the rail, and recovery actions on failure.** A popover from the
rail's existing bottom control (`Shell.tsx:48`) listing conversations (title, Reality count, relative
time, active marker) with open / new / rename / hide; `#/c/<id>` as the durable pointer so a link
reopens a conversation; and, for a Reality that ended `paused`/`rejected` with a fault, a **Retry**
action that re-issues the identical request and a **Verify without cache** action wired to the
existing `verify-reuse` endpoint. No new cache knob is introduced — cache decisions belong to the
compiler (invariant 5), and the existing endpoint is already the sanctioned way to recompute.

### Rejected alternative

**Client-owned titles.** Let the browser send the prompt text to be stored as a display title at
creation. Rejected: it makes the address book a projection of one browser's memory, so a conversation
started elsewhere has no title, and it puts user text into a path that also carries history —
exactly the confusion invariant 2 and 3 exist to prevent. Deriving from ids keeps the record
self-describing, needs no schema change to `realities`, and cannot disagree with what the model saw.
The cost is one `decode` per conversation per list request, measured in T4's acceptance.

**Second rejected alternative: hard delete.** Removing record files would keep the list honest at the
price of an audit trail that can be silently truncated. Rejected in favour of a tombstone; a purge is
a destructive operation (approval boundary §4.5) and stays out of this phase entirely.

---

## 5. Architecture impact

### 5.1 Components touched

| Component | Change | Direction |
|---|---|---|
| `store/reality_store.py` | **add** `conversations()`, `summary(id)` (reads only) | read side |
| `store/conversations.py` | **new** — `ConversationMeta` / metadata table (the one mutable table) | new module |
| `api/app.py` | +5 routes; default store dir; lazy factory; health reports the store path | additive + one removal (`app = create_app()`) |
| `web/src/lib/api.ts` | +5 client functions | additive |
| `web/src/types/api.ts` | +2 types (`ConversationSummary`, `ConversationList`) | additive |
| `web/src/components/ConversationsPanel.tsx` | **new** — the rail popover | new file |
| `web/src/components/Shell.tsx` | popover trigger + panel mount | local |
| `web/src/components/RealityCard.tsx` | retry / verify actions on a faulted card | local |
| `web/src/state/store.tsx` | theme: list state, `switchConversation`, `#/c/<id>` sync | local |
| `core/`, `adapters/`, `core/compiler/`, `core/continuation.py` | **not touched** | — |

**No dependency direction changes**: `api → store`, `web → api`, and no import from `store/` into
`core/`. An architecture test asserts that `store/conversations.py` imports nothing from `core.engine`
or `adapters`, and that `core/` never imports `store.conversations`.

### 5.2 API surface (all additive; existing routes unchanged)

| Route | Purpose | Responses |
|---|---|---|
| `GET /api/conversations?limit=50` | list, newest activity first; `limit` ≤ 200 | `200 {conversations: [...], count}` |
| `GET /api/conversations/{id}` | one summary + metadata | `200`; `404` unknown |
| `POST /api/conversations/{id}/title` | rename (`{"title": "…"}`, 1–120 chars) | `200 {title, title_source: "user"}`; `422` invalid; `404` unknown |
| `DELETE /api/conversations/{id}` | **hide** (tombstone) | `200 {hidden: true, records_retained: true, reality_count: n}`; `404` |
| `GET /api/conversations/{id}/export` | JSON bundle: metadata + the conversation's Realities as recorded | `200` `{export_version: 1, conversation: {...}, realities: [...]}` |

`POST /api/branch` keeps its contract byte-for-byte — the new routes never change an existing
response shape. `GET /api/health` gains two keys (`store_dir`, `store_dir_source`); additive, and the
existing key `simulated` is untouched (`test_api1_health_reports_simulation` must still pass unedited).

The `/api/` prefix follows the shipped API, not `docs/API_AND_WEBSOCKET_SPEC.md:47-66`'s `/v1/…`
proposal — that document describes an earlier interface and its numbering (API-1…API-9) is what the
contract tests cite, so the new tests continue the sequence as API-10…API-14.

### 5.3 Data model

```
index.sqlite3
├── realities            (unchanged: append-only, one row per Reality)
├── conversation_meta    (new: conversation_id PK, title, title_source, hidden_at, created_at)
└── events.jsonl         (unchanged)
realities/<reality_id>.json   (unchanged, immutable, never rewritten by this phase)
```

Compatibility: an existing store opens and works with no migration step — the table is created empty
on first open. Reading a store written by this phase from an older checkout is also safe (the extra
table is ignored), which matters because 1.12 must not create a store that only 1.12 can read.

### 5.4 The 17 invariants — what this plan touches

| # | Invariant | Impact |
|---|---|---|
| 1 | Exact-token continuation | **untouched** — no change to `core/continuation.py`; T7's tests must not touch `tests/unit/test_continuation_contract.py` |
| 2 | Server-owned parent token history | **untouched and reinforced**: titles are derived from `prompt_token_ids` server-side; no client text enters a title path that feeds history (§4c) |
| 3 | Branch isolation | **untouched** |
| 4 | Checkpoint restoration | **untouched** — T9 calls the existing `verify-reuse` route, which already refuses rather than guesses |
| 5 | Cache correctness | **untouched, protected**: no new cache control is added; T9 explicitly declines to invent one (§4e) |
| 6 | Reality ancestry | **touched-and-protected**: `summary()` derives the root from the same `parent_id` index the graph uses; a test asserts the derived root equals `RealityGraph`'s root for the same conversation |
| 7 | Runtime transparency | **touched-and-protected**: the new `store_dir` health keys are reported facts; a test asserts `store_dir_source` is `"env"` whenever `NOEMA_STORE_DIR` is set |
| 8 | Replayability | **untouched** |
| 9 | Deterministic decision fallback | **untouched** |
| 10 | LAYA disabled by default | **untouched** — no dependency on LAYA is introduced (invariant 6 of the brief) |
| 11 | Six graph layouts over one Reality graph | **untouched** — conversation switching loads the same `GraphIndex` shape |
| 12 | Correct Chat/Explore card content | **touched-and-protected**: the card gains actions, not text; `test_every_card_shows_its_own_recorded_text` must pass unedited |
| 13 | Forking after reload | **touched-and-protected**: `#/c/<id>` replaces nothing in the fork path; `test_a_fork_works_after_a_reload` must pass unedited |
| 14 | Continuation/fork on the wire | **untouched** |
| 15 | Accurate Compare | **untouched** |
| 16 | Transparent steering | **untouched** — no steering control is added or re-labelled |
| 17 | Keyboard accessibility | **touched-and-protected**: the popover must be operable by keyboard (Escape closes, arrows move, Enter opens, focus returns to the trigger); a browser test asserts it |

**No invariant is weakened.** The three "touched-and-protected" rows are the ones whose existing
tests are named as *frozen*: if any of those test files must be edited to make this phase pass, the
phase stops and returns to the user.

---

## 6. Task breakdown

Eleven tasks. Each is independently verifiable and each leaves the tree green. Order matters only
where marked.

### T1 — Read-side aggregate (no API yet)
*Objective:* a store can say what conversations it holds, from the index it already has.
*Files:* `store/reality_store.py` (+`ConversationRow` dataclass).
*Depends on:* nothing.
*Requirements:* one SQL statement, no N+1 — `GROUP BY conversation_id` with `COUNT(*)`,
`MIN(created_at)`, `MAX(created_at)`, and the root id resolved in the same pass; ordering by
`MAX(created_at) DESC`; `limit` applied in SQL.
*Acceptance:* `pytest tests/unit/test_store_conversations.py` → 8 tests pass, covering: empty store →
`[]`; three realities in one conversation → `count == 3`; fork and continuation counted once each;
ordering by last activity, not by creation of the root; `limit` respected; hidden conversations
excluded once T2 lands (this test flips in T2 and the flip is listed); a store with 500 conversations
lists in **< 50 ms** measured in the test with `time.perf_counter` (and the measured number recorded
in the phase report).

### T2 — Conversation metadata table (the only mutable table)
*Files:* `store/conversations.py` (new), `store/reality_store.py` (open/close the table), `tests/unit/test_conversation_meta.py` (new).
*Requirements:* `CREATE TABLE IF NOT EXISTS`; `set_title`, `get_meta`, `hide`, `hidden_ids()`;
`title` validated 1–120 chars, stripped; `title_source` is `"user"` for anything set through this
module, `"derived"`/`"unavailable"` reserved for §4c. No write path to `realities`.
*Acceptance:* 10 tests pass — round-trip rename; rename of an unknown conversation creates metadata
without inventing a conversation (and the list still shows only real ones); hide is idempotent;
`hidden_ids()` is what the list excludes; **an old-format store (built by a fixture that creates the
`realities` table only) opens and lists correctly**; `store/conversations.py` contains no reference to
`RealityStore`, `core.engine` or `adapters` (architecture test in `tests/architecture/test_second_architecture.py`).

### T3 — Derived titles
*Files:* `store/conversations.py` or `api/app.py` (helper `title_from_record`), `tests/unit/test_conversation_titles.py` (new).
*Requirements:* decode `content.prompt_token_ids` with the adapter's `decode`; first line; collapse
whitespace; truncate at 72 characters on a codepoint boundary with `…`; return
`("Untitled conversation · N realities", "unavailable")` when decoding raises or ids are absent.
*Acceptance:* 9 tests — the title of a conversation equals the prefix of the prompt that was
encoded (round-trip through `FakeModel`, so the assertion is about ids→text, not about a literal);
a 200-character prompt truncates to ≤ 72 characters plus `…`; a newline in the middle keeps only the
first line; a multi-byte prompt truncates without splitting a codepoint; a missing adapter, a raising
adapter, and empty prompt ids all yield the fallback and **never raise**; a test asserts the title is
**not** derived from `content.text` (the generation) by using a case where the two differ.

### T4 — `GET /api/conversations`
*Files:* `api/app.py`, `web/src/lib/api.ts`, `web/src/types/api.ts`, `tests/api/test_conversations_api.py` (new).
*Requirements:* joins T1 + T2 + T3; `limit` default 50, max 200, `422` above; each item
`{conversation_id, title, title_source, reality_count, first_created_at, last_created_at,
root_reality_id, states}`; `store_dir` **not** included here (it is in `/api/health`).
*Acceptance:* API-10 contract tests pass — a conversation created through `POST /api/branch` appears
in the list with the right count; two conversations order by last activity; `limit=1` returns one and
a truthful `count`; `limit=201` → `422`; a store with 500 conversations answers in **< 250 ms**
(`perf_counter` in the test, number recorded); the payload contains no field derived from a request
body.

### T5 — Rename, hide, export
*Files:* `api/app.py`, `web/src/lib/api.ts`, `tests/api/test_conversations_api.py`.
*Requirements:* the three routes of §5.2; export is deterministic (`sort_keys=True`), self-describing
(`export_version: 1`) and contains the Realities **as recorded** (byte-identical `content` blocks —
asserted by comparing parsed dicts), never re-serialised through a new code path.
*Acceptance:* API-11…13 pass — rename then list shows `title_source: "user"`; an unknown id → `404`
on all three; hide removes it from the list while `GET /api/conversation/{id}` still returns its
Realities (records retained) and `DELETE` twice is `200` both times; export of a 3-Reality
conversation round-trips to `json.loads` with 3 entries whose `content` blocks equal the store's;
export of an unknown id → `404`.

### T6 — Store location (+ the side-effect fix that must precede it) — **ordered first in this pair**
*Files:* `api/app.py`, new `store/locations.py`, `tests/unit/test_store_locations.py` (new), `tests/integration/test_coverage_consistency.py:134,167` (two `tmp_path` arguments), `README.md:126` (unchanged), `docs/FRONTEND_GUIDE.md:54` (`api.app:app` → `api.app:create_app --factory`).
*Requirements:* `default_store_dir()` per §4d; `NOEMA_STORE_DIR` still wins; **`api/app.py` gains a
`create_app()` factory and loses the module-level `app = create_app()`**; the one-time legacy import
copies and never deletes; startup logs `store dir: <path> (default|env)`; `/api/health` adds
`store_dir`, `store_dir_source`, `store_dir_created`.
*Acceptance:* `python -c "import api.app"` creates **no directory** (test: run in a subprocess with
`HOME`/`NOEMA_STORE_DIR` pointed at an empty tmp dir, assert the tmp dir stays empty);
`default_store_dir()` returns the four platform paths under patched `sys.platform`/env (4 tests);
`NOEMA_STORE_DIR` overrides all of them; the legacy import copies a fixture store and **asserts the
source directory still exists with the same file count**; the whole CPU suite passes with
`NOEMA_STORE_DIR` unset and **no directory appears in `$HOME`** (asserted by a fixture that snapshots
`Path.home()`'s children before and after the suite and is wired into T6's own test, not the global
conftest).

### T7 — The conversations panel
*Files:* `web/src/components/ConversationsPanel.tsx` (new), `Shell.tsx`, `web/src/styles/app.css`, `web/src/state/store.tsx`, `tests/browser/test_ui_browser.py`.
*Requirements:* opens from the rail's existing bottom control; list rows show title, count, relative
time, active marker; actions: open, rename (inline edit, Escape cancels, Enter commits), hide (confirm
step, then a notice that the records are retained and where the store is); empty state explains that
conversations are stored locally at the path `/api/health` reports; keyboard: `Escape` closes, `↑/↓`
move, `Enter` opens, focus returns to the trigger; no horizontal overflow at 390 px.
*Acceptance:* 6 browser tests — the panel lists a conversation created through the UI; switching
conversations replaces the card set with that conversation's Realities and the selection resets
honestly; rename persists across a page reload; hide removes the row and the conversation stays
reachable by URL; `Escape` closes and focus is on the trigger; nothing overflows at 390 px.

### T8 — Durable pointer: `#/c/<conversation_id>`
*Files:* `web/src/state/store.tsx`, `web/src/App.tsx`.
*Requirements:* on load, a `#/c/<id>` hash wins over `sessionStorage`; switching conversations writes
the hash (`replaceState`, no history spam); an unknown id shows a notice and falls back to the list
without throwing; `sessionStorage` keeps the last id for a hash-less load.
*Acceptance:* 3 browser tests — a deep link to a conversation rendered after a full page load; an
unknown id yields a notice and a working product; switching conversations updates the hash without
adding history entries.

### T9 — Recovery actions on a faulted Reality (W9)
*Files:* `web/src/components/RealityCard.tsx`, `web/src/state/store.tsx`, `web/src/lib/api.ts`, `tests/browser/test_ui_browser.py`, `tests/api/test_api_contract.py`.
*Requirements:* a Reality in `paused`/`rejected` with a fault shows **Retry** (re-issues the identical
request: same conversation, same parent, same prompt text as recorded — the text used is the client's
one copy of what it sent, as it already does for forks) and **Verify without cache** (calls the
existing `POST /api/reality/{id}/verify-reuse`). Retry creates a **new** Reality; it never mutates the
failed one. No new config field, no cache toggle, no automatic retry.
*Acceptance:* 1 API test (a fault-producing adapter → the failed Reality is stored with its fault and
the retry produces a second Reality whose `parent_ids` matches the original's) and 3 browser tests
(the card shows Retry for a seeded failed Reality and **not** for a completed one; clicking Retry
produces a card whose relation and parent are the same as the original's; the failed card still shows
its own recorded failure text). Seeding uses `RealityStore` + `FakeModel(contract_violation=True)`
directly against the browser fixture's store dir before the server starts — no new test hook in
product code.

### T10 — Documentation
*Files:* `docs/NOEMA_FINAL_COMPLETION_ROADMAP.md` (Phase 1.12 → DONE at the end), `CHANGELOG.md`,
`docs/PHASE_1_12_SESSION_AND_PERSISTENCE.md` (new report), `docs/FRONTEND_GUIDE.md`, `README.md`
(store location + how to back it up), `docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md` (W9/W10 re-classified
**only with the evidence**), `experiments/real_model/EXECUTION_RUNBOOK.md` (F3's workaround becomes a
default rather than a manual setting).
*Acceptance:* `python verify_implementation.py` → 35/35; every acceptance-matrix row that changes
class cites the test that justifies it.

### T11 — Regression and gates
*Files:* none (verification only).
*Acceptance:* `bash tools/ci_local.sh` → **PASS A–H**; `bash tools/ci_local.sh A B C D E F G H` before
any commit; the frozen tests are untouched — `git diff --stat` must show **zero** changes to
`tests/unit/test_continuation_contract.py`, `tests/unit/test_checkpoint_contract.py`,
`tests/property/test_compiler_properties.py`, `tests/integration/test_token_continuation.py`,
`tests/unit/test_replayability_notes.py`, `tests/decision/**`; the pinned baselines are unchanged
(`ci/quality-baseline.json`, mypy 42, ruff 147).

---

## 7. Testing strategy

| Layer | New tests | Gate |
|---|---|---|
| Store unit | T1 (8), T2 (10), T3 (9), T6 (5 incl. subprocess) | **A** (CPU suite) |
| API contract | T4/T5 (API-10…13, ~14 tests), T9 API (1) | **A** |
| Architecture | 2 assertions (no `core → store.conversations`; no `store.conversations → engine/adapter`) | **A** (lives in `tests/architecture/`) |
| Browser | T7 (6), T8 (3), T9 (3) | **B** |
| Types | new client functions and payload types | **C** (`tsc --noEmit`) |
| Build | `build:single` still emits `noema.js` + `noema.css` | **D** |
| Invariants | `verify_implementation.py` unchanged at 35/35 | **E** |
| Lint / types | ruff 0 in shipped code, pinned set unchanged | **F**, **G** |
| Coverage | executed floor 90 % and total floor 78 % still met — the new modules are measured, not excluded | **H** |

No test in the frozen set is edited. No new exclusion is added to the coverage configuration. No skip
is added (`tools/ci_local.sh`'s skip reporter already fails on unexpected skips).

---

## 8. Risk register

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Moving the default store writes into a real home directory during CI or a test run | **medium** | high (dirties a machine) | T6 ordered **first** in the pair: lazy factory + the two bare `create_app()` calls fixed before the default changes; subprocess test asserts no directory is created on import |
| R2 | The legacy `/tmp` import copies a half-written store | low | medium | Copy only when the destination is empty; `sqlite3` integrity is not asserted, but a failure to copy is logged and non-fatal, and the source is never removed |
| R3 | Titles misrepresent a conversation | medium | medium | Titles are derived from stored ids; `title_source` is in the payload; a test proves the title is not the generation |
| R4 | The metadata table becomes a second source of truth for conversations | medium | high | Only `title`/`hidden_at` live there; conversation *existence* is always `realities`; architecture test forbids the reverse dependency |
| R5 | A rename is mistaken for a change to the record | low | high | UI copy says "title only"; the export test asserts records are byte-identical after a rename |
| R6 | Delete is read as a real delete | medium | medium | The route returns `records_retained: true`; the UI confirm says so; purge is out of scope and approval-gated (§9) |
| R7 | List cost grows with store size | low | medium | Measured at 500 conversations in T1 and T4; `limit` capped at 200 |
| R8 | Browser tests become flaky around the popover's focus handling | medium | low | Assertions on focus are made after an explicit `Enter`/`Escape`, not on timing |
| R9 | `#/c/<id>` breaks the existing style deep-links, if any | low | medium | Checked for in T8's first step (`grep "#/"` in `web/src`); the hash scheme namespaces only `c/` |
| R10 | Scope creep into streaming (1.9) or graph depth (1.11) | medium | medium | §16 lists what this phase does not do, including both |

Unresolved assumptions: none that block planning; the five decisions that need a human answer are in
§14.

---

## 9. Approval gates

Approval boundaries crossed by this plan (`NOEMA_PLANNING_RULES.md` §4):

| Gate | What | Raised? | If refused |
|---|---|---|---|
| **G-1** — weights | anything from `huggingface_hub` | **not crossed** — no download, no cache write | n/a |
| **G-2** — dependencies | `pip install` | **not crossed** | n/a |
| **G-3** — machine configuration | registry, PATH, page file, drivers | **not crossed** — but note that T6 *creates a directory* under the user's data dir on first real run (not during tests), which is a normal application behaviour, not a config change | the store stays at `NOEMA_STORE_DIR` |
| **G-4** — destructive / user data | deleting a conversation's records; deleting the legacy `/tmp` store; `git reset --hard` | **deliberately not crossed**: hide is a tombstone, the legacy import copies and never deletes, and no purge route exists | the phase still delivers everything else; purge becomes its own approval |
| **G-5** — protected architecture / invariants | the metadata table is a **new mutable store surface** — not an invariant change, but close enough to say out loud | **declared here** in full (§5.4) | revert `store/conversations.py`; the phase reduces to T1+T4 without titles |
| **G-6** — active model/provider | none | not crossed | n/a |
| **G-7** — publishing/deploying | none — nothing is pushed, tagged or deployed | not crossed | n/a |

A plan's acceptance approves the plan. It does not approve G-4 or G-5's alternatives — those are
answered by §14's decisions before T2 is written.

---

## 10. Completion criteria

Measurable, by command and artefact:

1. `bash tools/ci_local.sh` → `PASS A pytest (CPU)` … `PASS H coverage floor`, **8/8**.
2. `pytest tests/unit/test_store_conversations.py tests/unit/test_conversation_meta.py tests/unit/test_conversation_titles.py tests/unit/test_store_locations.py tests/api/test_conversations_api.py -q` → **all pass**, ≥ 45 new tests in total.
3. `pytest tests/browser -q` → **40 + 12 = 52 passed**.
4. `python verify_implementation.py` → **35/35 PASS**, and `git diff` shows the script unchanged.
5. `python -c "import api.app"` in an empty temp `HOME` → temp `HOME` still empty (no directory created).
6. A store written by this phase opens in a checkout of `401501c` and lists its conversations through
   `GET /api/conversation/{id}` — the compatibility statement of §5.3, checked once by hand and
   recorded in the report.
7. Measured, in the report with the command beside it: 500-conversation list latency (store and API),
   count of conversations the fixture creates, and the resolved default store path on this Linux host.
8. W9 and W10 in `docs/NOEMA_WORKFLOW_ACCEPTANCE_MATRIX.md` re-classified with the test that justifies
   each changed row — W10 to **WORKING AND VERIFIED**, W9 to **WORKING** for the faulted-run case only,
   with the still-missing rows named.
9. `docs/PHASE_1_12_SESSION_AND_PERSISTENCE.md` exists and states what was not done.
10. Commit on `phase-0.85-real-model`, `master` untouched, working tree clean, nothing pushed.

**Not** completion criteria: the phase is not "done" because the routes exist. It is done when a
person can close the tab, reopen the product, and find the conversation they had — which is what
test 3's browser cases assert.

---

## 11. Rollback

* **Per task.** Each task is a self-contained commit; `git revert <sha>` restores the previous state
  with no migration to undo, because the only schema change is an additive table.
* **Whole phase.** `git revert 401501c..HEAD` on the branch, or delete the branch (it holds 1.6.3,
  1.7-A and 1.12 only). `master` was never touched.
* **Data.** No step deletes or rewrites a record. If T6's data-directory change is reverted, set
  `NOEMA_STORE_DIR=/tmp/noema-store` and the old behaviour returns exactly; the copied directory in the
  data dir is inert leftover data, documented in the runbook.
* **Isolation.** Nothing in this phase changes generation, so a rollback cannot invalidate a stored
  Reality or a checkpoint — an old record remains readable by both versions.

---

## 12. Estimated complexity

| Task | Size | Note |
|---|---|---|
| T1 aggregate | S | one indexed query |
| T2 metadata table | M | new module + compatibility test |
| T3 derived titles | S | one derivation + fallbacks |
| T4 list route | S | joins T1–T3 |
| T5 rename/hide/export | M | three routes, one deterministic serialiser |
| T6 store location | **L** | the only task that can dirty a machine; ordered first within its pair |
| T7 panel | **L** | new component, keyboard contract, focus management |
| T8 deep link | S | hash parse/write |
| T9 recovery actions | M | reuses two existing primitives |
| T10 docs | S | |
| T11 gates | S | |

Phase: **L**. No timescale is stated: relative size only, per the rules.

---

## 13. Product priority evaluation (the brief's Stage 3 list)

Every area the brief named, against the verified roadmap. "Now?" answers *this* phase's scope only.

| Area | Roadmap owner | Verified state today | Now? | Why |
|---|---|---|---|---|
| Core workspace experience | 1.6.1 / 1.16 | working; seven defects swept in 1.6.1 | part | Only the session-affordance part (list, switching) — the polish rows belong to 1.16 |
| Chat / Explore / Graph integration | 1.6.1, 1.11 | three modes share one Reality graph; verified by `test_style_switch_preserves_the_same_nodes` | no | Integration is done; what is missing is depth (1.11) and generated alternatives (1.10) |
| Reality persistence & conversation management | **1.12** | records durable, address book absent (§3 G1–G5) | **yes** | This phase |
| Exploration, branching, continuation | 1.10 | branch/fork/continue verified; fan-out absent | no | Fan-out needs a model that responds to α (1.7/1.8) |
| Steering controls and their actual semantics | 1.8 | mechanism real, semantics unmeasured, disclosed as such | no | Cannot be measured without weights; invariant 7 forbids claiming otherwise |
| Compare with real generated outputs | 1.14 (needs 1.7) | Compare verified on the stub; side values still `—` | no | Blocked on the same host |
| Graph navigation, filtering, visualisation | 1.11 | six layouts verified; no search/filter/collapse; captions 10 px | no | Depends in spirit on having a graph worth navigating; sequenced after 1.12 |
| Inspector and runtime transparency | 1.6.1 / 1.13 | strongest part of the product; no shadow-decision consumer | no | 1.13 is a small standalone phase, not a prerequisite |
| Streaming, progress, cancellation, error recovery | 1.9 (+ W9 in **1.12**) | absent (§3 G6) | **part** | Error *recovery* is persistence-adjacent and is T9 here; streaming/cancel stay in 1.9 because there is nothing slow to stream yet |
| Complete UI/UX and onboarding | 1.16 + audit §9 | onboarding is one empty-state sentence | no | 1.12 removes the "where did my work go" hole that onboarding would otherwise paper over |

**Ordering statement, said plainly:** this plan executes a roadmap phase out of numeric order, because
1.8 — the phase that gates 1.9/1.10/1.11 in the written sequence — cannot start without hardware that
is not available. The roadmap's own §0 rule ("exit criteria observable from outside the code") is
satisfied by 1.12 and not by 1.8. No phase is renumbered, narrowed or dropped; 1.8 keeps its position
and its content, and resumes when 1.7 yields weights. **If the user prefers a different phase, that is
a plan-level decision and this document is replaced, not extended.**

---

## 14. Unresolved decisions (need an answer before or during implementation)

| # | Question | Options | Recommendation |
|---|---|---|---|
| D-1 | Delete semantics | (a) tombstone only, no purge ever in 1.12; (b) tombstone + an approval-gated purge route | **(a)** — purge is a destructive operation and belongs to its own approval |
| D-2 | Legacy `/tmp/noema-store` | (a) copy once, keep the original; (b) ignore it and start empty; (c) copy and delete the original | **(a)** — non-destructive, and the developer's data is not lost |
| D-3 | The module-level `app = create_app()` | (a) remove it and standardise on `--factory` (README already does); (b) keep it and accept an import-time directory | **(a)** — (b) makes the new default dangerous |
| D-4 | The durable pointer | (a) `#/c/<id>` hash; (b) `?c=` query param; (c) `localStorage` instead of `sessionStorage` | **(a)** — no server round-trip for a static app, survives a copied URL |
| D-5 | The panel's home | (a) popover from the rail's bottom control; (b) a fifth rail mode; (c) a wider permanent left column | **(a)** — the rail is 56 px and a fifth mode would compete with the four workspace modes |

Each is answered in the phase report if the default is taken without discussion.

---

## 15. Phase 1.7 hardware-dependent work remains separate — explicit confirmation

1. **No task in this plan requires weights, PyTorch, CUDA, `transformers`, a GPU, a Windows host, or
   real-model inference.** Every test uses `FakeModel` or a `tmp_path` store; every route is exercised
   through `TestClient` or the existing browser fixture.
2. **Phase 1.7's open items are untouched**: host qualification is still *not run*, gates G-1 (≈548 MB
   GPT-2, MIT) and G-2 (a torch build) are still *pending*, and `adapters/hf_hooks.py` remains 0 %
   covered. Nothing here downloads, installs, or measures a host.
3. **The two tracks share one artefact, deliberately**: `experiments/real_model/PORTABILITY_FINDINGS.md`
   **F3** (`/tmp` store default) is closed by T6 — which *helps* the Windows track without depending on
   it. F1, F2 and F4 remain recorded-not-fixed, as before, and are still a later phase's approval.
4. **This phase cannot make a real-model claim**, and does not make one. The `simulated` badge stays
   exactly where it is (`web/src/components/Shell.tsx:93-99`), and T7's UI must not imply that a
   conversation is tied to a model outcome.

---

## 16. What this plan does not do

* **No streaming, no cancel button, no token counter during generation** — Phase 1.9. There is
  currently nothing slow enough to stream (`verify_windows_host.py` reports torch absent; the stub
  returns immediately), so a streaming UI now would be a fixture of its own test.
* **No fan-out generation** — Phase 1.10, gated on 1.7/1.8.
* **No graph search, filter, collapse or performance work** — Phase 1.11.
* **No new steering control, no semantic claim, no α change** — invariant 16, and Phase 1.8 owns the
  measurement.
* **No hard delete, no purge route, no store rewrite, no record migration.**
* **No LAYA activation, no provider change, no dependency install, no weight download.**
* **No onboarding redesign** — Phase 1.16; the empty state gains the store path, nothing more.
* **No test weakened, no coverage floor lowered, no baseline re-recorded, no gate skipped.**

---

*End of plan. Implementation begins only on explicit approval of this document (gate option 1 or 4),
and only within §6's scope.*
