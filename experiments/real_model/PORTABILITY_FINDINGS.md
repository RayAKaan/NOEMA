# Windows portability findings — the persistence layer (Phase 1.7, task A6)

**Read-only audit. Nothing in this document was fixed.** Phase 1.7's brief forbids product changes,
and the plan's risk R5 pre-refuses them: a defect found during the real-model work is *recorded with
a reproduction*, not patched in a phase whose subject is measurement. Every finding below is a
statement about the platform, verified by reading the code, not by running it on Windows.

Scope read: `core/checkpoint/store.py`, `store/reality_store.py`, `api/app.py` (store wiring),
`core/checkpoint/lifecycle.py` (restore path). What follows is what a Windows run must know.

---

## F1 — `os.replace` over an open destination fails on Windows (`WinError 32`)

**Where:** `core/checkpoint/store.py:72-77` (`_flush`), `:88-94` (`put`), `:147-154`
(`_flush_index`); `store/reality_store.py:100-106`.
**Pattern:** `tempfile.mkstemp` → `write` → `flush` → `os.fsync` → `os.replace(tmp, target)`.

On POSIX `os.replace` renames over an existing file atomically even while another process holds it
open. On Windows `MoveFileEx(..., MOVEFILE_REPLACE_EXISTING)` **fails with `PermissionError`
(`[WinError 32] The process cannot access the file because it is being used by another process`)**
when the destination is open — including a destination another *thread* has open, and including
some antivirus/indexer handles that are not visible to the process at all.

**Why this matters here specifically:** NOEMA's checkpoint tests reopen stores, and the real-model
lifecycle test (`tests/real/test_engine_checkpoint_lifecycle.py`) builds a second `Engine` and
`CheckpointStore` over the same directory while the first is still referenced — that is the design,
not an accident ("Step 3 is real here: Engine and CheckpointStore are new objects").

**What the run must do:** nothing to the code. Run the durability tests and record whether the
failure appears; if it does, it is an environment finding with a known cause and a known fix
(retry-on-32 with a bounded backoff, or write-then-swap-via-delete), and the fix is a *later*
phase's approval, not this one's.
**Reproduction to look for:** `PermissionError: [WinError 32]` on any `os.replace` line above.

## F2 — `os.fsync` is weaker on NTFS than the durability claim assumes

**Where:** the same five `os.fsync(handle.fileno())` calls.

On Linux `fsync` forces the data to the device. On Windows `os.fsync` maps to `_commit`, which
flushes the CRT buffer to the *operating system*; forcing the media requires `FlushFileBuffers`. So
the guarantee NOEMA documents for checkpoint durability ("fsync'd, for the durable path",
`core/checkpoint/store.py:6`) holds on ext4 and is weaker on NTFS: a power loss immediately after a
write may lose it, even though a *process* crash will not.

This is a documentation-accuracy finding, not a defect: the tests assert process-crash durability,
which is what they get on both platforms. `docs/PHASE_1_7_REAL_MODEL_EXECUTION.md` records it next to
the claim.

## F3 — the default store directory is a POSIX path

**Where:** `api/app.py:204` — `os.environ.get("NOEMA_STORE_DIR", "/tmp/noema-store")`.
**Effect on Windows:** `Path("/tmp/noema-store")` resolves to `\tmp\noema-store` on the *current
drive*; `RealityStore.__init__` then calls `(self.root / "realities").mkdir(parents=True, ...)`
(`store/reality_store.py:52`). Creating a directory at the root of `C:` normally requires
elevation, so `uvicorn api.app:app` on Windows with no environment variables is expected to fail at
startup with `PermissionError` — or, if the shell happens to be elevated, to write to `C:\tmp`,
which nobody will find later.

**Not caught by the test suite**, because every test passes an explicit `tmp_path`.

**What the run must do:** set `NOEMA_STORE_DIR` to a real directory before starting the API. Stage C's
runbook does. A product-level default (e.g. `%LOCALAPPDATA%\NOEMA`) is a one-line change and a later
phase's decision.

## F4 — checkpoint files land under the store dir, so F1 and F3 compound

**Where:** `api/app.py:211-213` — `NOEMA_CHECKPOINT_DIR` defaults to `<data_dir>/checkpoints`.
**Effect:** pointing `NOEMA_STORE_DIR` at a directory on a network share or a OneDrive-synced folder
(a common Windows default for "my documents") reintroduces F1 through the sync client's open
handles, and makes `mkstemp`+`replace` re-upload a file on every checkpoint. The runbook requires a
**local, unsynced** directory.

---

## What the audit did *not* find

Recorded so the absence of a finding is not mistaken for an absence of checking:

* **Path separators** — every path in the persistence layer is `pathlib`; no string concatenation
  with `/`. `Path("/tmp/x")` is the only POSIX-shaped literal, and it is F3.
* **Case sensitivity** — ids are content digests (hex) and `reality_id`s (`r_<hex>`); no filesystem
  case assumptions.
* **Long paths** — checkpoint paths are `<root>/<2 hex>/<32 hex>.bin`, ~50 characters under the root;
  only a deeply nested `NOEMA_STORE_DIR` could approach `MAX_PATH`.
* **Encoding** — every write specifies text or bytes explicitly; `json.dump` defaults to
  `ensure_ascii=True`, so no codepage dependency.
* **SQLite** — `store/reality_store.py` uses one `sqlite3.connect(check_same_thread=False)` per store
  with no WAL; on Windows this is the default rollback journal, which is what the tests exercise.
  Not a finding, but the reason a second process on the same store directory would contend.

## Consequence for the Stage C run

The runbook (`EXECUTION_RUNBOOK.md`) therefore requires:

| Variable | Value | Because |
|---|---|---|
| `NOEMA_STORE_DIR` | a local, unsynced directory with ~2 GB free | F3, F4 |
| `NOEMA_CHECKPOINT_DIR` | default (`<store>/checkpoints`) — no override needed | F4 |
| `NOEMA_CHECKPOINTS` | `on` (default) — the checkpoint tests need the durable path | the phase is about the durable path |

If F1 appears during the run, it is recorded and the run continues with the remaining files —
not retried in a loop, and not "fixed" by disabling checkpoints (that would make the cache/checkpoint
invariants untested on the very platform the phase exists to qualify).
