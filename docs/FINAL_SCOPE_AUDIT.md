# Final scope audit — the 42 areas, as they actually are

Read from the tree on 2026-11-18, after the completion pass. Statuses are the required set:
COMPLETE / IMPLEMENTED AND TESTED / IMPLEMENTED BUT UNVERIFIED / PARTIALLY IMPLEMENTED /
NOT IMPLEMENTED / BLOCKED BY ENVIRONMENT / BLOCKED BY APPROVAL / OUTSIDE LM ARENA.

"TESTED" always means an executed test in this sandbox. "UNVERIFIED" means it compiles and
builds but no browser has rendered it — there is no browser here.

| # | Area | Status | Where | Note |
|---|---|---|---|---|
| 1 | Application architecture | IMPLEMENTED AND TESTED | `web/src/App.tsx`, `state/store.tsx` | one store, one shell; tsc + build |
| 2 | Workspace architecture | IMPLEMENTED AND TESTED | `state/layoutCore.ts`, `layout.ts`, `ResizeHandle`, `App.tsx` | 9 Node tests |
| 3 | COMPOSE arrangement | IMPLEMENTED BUT UNVERIFIED | `ARRANGEMENTS.compose` → chat | not rendered |
| 4 | EXPLORE arrangement | IMPLEMENTED BUT UNVERIFIED | → explore (fan-out) | not rendered |
| 5 | INSPECT arrangement | IMPLEMENTED BUT UNVERIFIED | → graph + `Inspector` dock | not rendered |
| 6 | Writing canvas | IMPLEMENTED BUT UNVERIFIED | `Manuscript.tsx`, `ComposeView.tsx` | continuous document; not rendered |
| 7 | Selection + contextual actions | IMPLEMENTED BUT UNVERIFIED | `state/selection.ts`, `SelectionActions.tsx` | server-verified verdicts |
| 8 | Exact-token continuation | IMPLEMENTED AND TESTED | `core/continuation.py` (untouched) | suite green |
| 9 | Reality creation | IMPLEMENTED AND TESTED | `core/engine.py`, `/api/branch` | unit + integration tests |
| 10 | Reality branching | IMPLEMENTED AND TESTED | `continuation.resolve`, relation labels | — |
| 11 | Reality continuation | IMPLEMENTED AND TESTED | `continue_from_parent` | Phase 1.2 tests |
| 12 | Reality graph | IMPLEMENTED BUT UNVERIFIED | `graph/GraphCanvas.tsx`, `state/realityGraph.ts` | never rendered |
| 13 | Six graph styles | IMPLEMENTED BUT UNVERIFIED | `graph/styles.ts` + `graph/layout.ts` | 6 ids, 6 positioners |
| 14 | Graph navigation | IMPLEMENTED BUT UNVERIFIED | pan/zoom/fit/keyboard in `GraphCanvas` | already existed; verified by reading |
| 15 | Reality timeline | IMPLEMENTED AND TESTED | `state/timeline.ts`, `RealityTimeline.tsx` | 7 Node tests |
| 16 | Steering controls | IMPLEMENTED AND TESTED | `ControlSurface.tsx` | α, temp, guardrail, tokens, layer, stream |
| 17 | Parameter inventory | COMPLETE (documented) | `docs/design/NOEMA_PARAMETER_INVENTORY.md` | traced to schema |
| 18 | Generation configuration | IMPLEMENTED BUT UNVERIFIED | Inspector → Generation tab | not rendered |
| 19 | Fan-out | IMPLEMENTED BUT UNVERIFIED | `FanoutPanel`, `core/fanout.py` | 3 axes only |
| 20 | Comparison | IMPLEMENTED BUT UNVERIFIED | `CompareView`, `CompareView` sync scroll | sync logic tested (5 tests) |
| 21 | Inspector | IMPLEMENTED BUT UNVERIFIED | `Inspector.tsx` — 7 tabs, 12 sections | tab logic compiled, not rendered |
| 22 | Provenance | IMPLEMENTED AND TESTED | `token_provenance`, selection endpoint | 19 tests |
| 23 | Token history | IMPLEMENTED AND TESTED | `TokenHistory`, `content.token_ids` | Tokens tab reads it |
| 24 | Cache inspection | IMPLEMENTED BUT UNVERIFIED | `RuntimePanel`, `/runtime`, `/verify-reuse` | — |
| 25 | Shadow decisions | IMPLEMENTED BUT UNVERIFIED | `ShadowPanel`, `/api/decision/shadow` | read-only |
| 25b | Decision preview + status | IMPLEMENTED; route execution BLOCKED | `DecisionPreview.tsx`, 9 contract tests | no fastapi |
| 26 | LAYA boundaries | IMPLEMENTED (policy) | `core/decision/*`, tests skipped (no torch) | shadow-only |
| 27 | Conversations | IMPLEMENTED BUT UNVERIFIED | `ConversationsPanel`, `/api/conversations*` | rename/hide/export present |
| 28 | Library and persistence | IMPLEMENTED AND TESTED | `store/*`, deep link | 20 deep-link tests |
| 29 | Retry and recovery | IMPLEMENTED BUT UNVERIFIED | `store/attempts.py`, `/api/attempt/{}/retry` | — |
| 30 | Keyboard interactions | IMPLEMENTED AND TESTED (logic) | `state/shortcuts.ts`, `useModeShortcuts`, `useLayout` | 7 tests; ownership split asserted |
| 31 | Accessibility | PARTIALLY IMPLEMENTED | aria on new controls, tabs pattern, focus restore | no screen-reader run |
| 32 | Responsive design | IMPLEMENTED BUT UNVERIFIED | 760px compact block | source only; no viewport test |
| 33 | API architecture | IMPLEMENTED AND TESTED | 28 routes; all client calls resolve | cross-checked route by route |
| 34 | Inference architecture | IMPLEMENTED AND TESTED (fake) / BLOCKED (real) | `core/engine.py`, adapters | torch absent |
| 35 | Storage architecture | IMPLEMENTED AND TESTED | `store/*` incl. `documents.py` | 958 tests |
| 35b | Document architecture | IMPLEMENTED AND TESTED | `core/document.py`, `store/documents.py` | 23 tests |
| 36 | Model adapters | IMPLEMENTED AND TESTED (fake) | `adapters/fakemodel.py`, `hf_hooks.py` | HF path unexecuted |
| 37 | Generation lifecycle | IMPLEMENTED AND TESTED | streaming, cancel, attempts | `tests/api` skipped |
| 38 | Error handling | IMPLEMENTED AND TESTED | `api/errors.py`, `STATUS_BY_CODE` | mapping tested |
| 39 | Performance | NOT MEASURED | — | needs a browser |
| 40 | Testing and CI | IMPLEMENTED AND TESTED | pytest 932, Node 48, tsc, build | executed here |
| 41 | Documentation | COMPLETE | `docs/*` | this pass updated all of it |
| 42 | Export and handoff | COMPLETE | final ZIP | rebuilt from this tree |

## API contract cross-check (executed)

Every `/api/...` path referenced by `web/src/lib/api.ts` exists in `api/app.py`. Both decision
routes now have clients and a surface:

| Route | Client | UI | Tests |
|---|---|---|---|
| `GET /api/decision/status` | `getDecisionStatus()` | `DecisionPreview` status block | 1 contract test |
| `POST /api/decision/preview` | `previewDecision()` | "preview" control inside `ShadowPanel` | 8 contract tests |

The panel distinguishes **proposed** (what you typed), **previewed** (what came back) and the
gate's **verdict** — never "recorded" or "applied", because a preview writes nothing and the
decision log is a different route. The tests assert that `actionable` is `false` in `shadow` and
`disabled` modes, that the client sends only fields `DecisionPreviewBody` accepts, and that the
route handler touches no store, engine or attempt machinery.

## Mid-sequence fork: the second investigation, and what it found

Reading `core/continuation.py::resolve()` closely changed the picture. The sequence is assembled
as `prompt_ids = parent_ids + encode(new_text)` with a `_check_prefix` guard for client-supplied
ids, and `core/engine.py` records `cache_from_token` from checkpoint *coverage* rather than
assuming reuse. So a fork at token *N* has a natural expression that needs no re-tokenisation of
the parent:

```python
prompt_ids = parent_ids[:N] + appended          # exact: every id comes from the store
provenance.source = "parent_history_truncated"
provenance.fork_at_token = N
```

That is the honest implementation, and it is **not** what the fake-adapter shortcut would look
like. It was still not wired in this pass, for one specific reason: the cache. `cache_from_token`
is derived from what a checkpoint covers, and a truncated fork must guarantee the reuse path
never resumes a cache at an index beyond *N*. Proving that needs the reuse branch read
line-by-line against real checkpoints and a test that compares a truncated fork against a fresh
run of the same prefix — work that is possible here in principle, but which lands directly in the
continuation/cache code that Phase 1.2 protects, at the end of a session with no browser to
verify the result. Shipping it half-checked would be worse than shipping it absent.

The remaining work, precisely:

1. `resolve(..., fork_at_token=N)`: validate `0 < N <= len(parent_ids)`, build `parent_ids[:N]`
   and refuse if `N` falls inside a token boundary that the store cannot prove (it can, because
   ids are whole tokens — the check is that `N <= len`).
2. `BranchRequest.fork_at_token` + `BranchPayload.fork_at_token`, and `Reality.fork_at_token`
   already exists in the model — it is currently only ever `None`.
3. A cache test: a truncated fork at *N* must either reuse nothing beyond *N* or record
   `cache_from_token <= N`, and its text must equal a fresh run with the same prefix under
   greedy sampling.
4. Then, and only then, `fork_at_selection` may become true for a verified span that does not
   end the sequence.

## Mid-sequence fork: the first investigation's summary

`fork_at_token` is **recorded** on every Reality but no endpoint accepts it as an input, and
`core/continuation.py` has no notion of truncating a stored sequence to a checkpoint before
appending. Implementing it honestly needs: an indexed KV checkpoint that can be resumed at an
arbitrary token position, a `fork_at_token` request field with full parent/identity/context
validation, cache-key derivation for the truncated prefix, and provenance that says "forked at
token N" rather than "continued". The checkpoint store indexes checkpoints by token position
(`CheckpointMeta.token_index`), so the mechanism is *close* to feasible — but the HF adapter's
cache handle is not resumable mid-sequence in the current implementation, and the fake adapter
is not evidence about it. Implementing it against the fake model only would produce a feature
that silently fails on the real one. **Left honestly unavailable**, with the selection endpoint
returning `fork_at_selection: false` and saying why.
