# Phases 1.8 – 1.14 — completion ledger

Evidence discipline: **IMPLEMENTED** means code exists; **TESTED** means a test in this
repository exercised it and passed here; **VERIFIED** is reserved for behaviour observed in the
real product (server + browser), which this environment cannot do for the frontend or for any
route that requires FastAPI. No row claims VERIFIED.

Environment: Python 3.13.18, pytest 9.0.3, node v20.20.2. Absent and not installable without
authorisation: fastapi, starlette, uvicorn, hypothesis, pytest-cov, ruff, mypy, playwright,
torch, transformers; `web/node_modules`; any TypeScript compiler or runner.

| Phase | Deliverable | Status | Files | Tests | Verification |
|---|---|---|---|---|---|
| 1.8 | Direction provenance + refusable claims | IMPLEMENTED, TESTED | `core/steering/claims.py`, `__init__.py` | `tests/unit/test_steering_claims.py` (22) | claims with forbidden vocabulary refused; placeholder cannot be measured or claim; badge/disclosure asserted |
| 1.8 | API disclosure | IMPLEMENTED, UNVERIFIED | `api/services.py::steering_payload`, `GET /api/steering` | `tests/unit/test_api_payloads.py` | payload asserted; transport not executed (no FastAPI) |
| 1.8 | Measured direction | BLOCKED BY EXTERNAL DEPENDENCY | — | — | needs Phase 1.7 host + weights |
| 1.9 | Run lifecycle, cancellation, ordering | IMPLEMENTED, TESTED | `core/streaming.py` | `tests/unit/test_streaming.py` (13), `test_streaming_transport.py` (6) | duplicate run refused; cancel reported at arrival and at effect; cancelled run still publishes a produced Reality |
| 1.9 | SSE wire format | IMPLEMENTED, TESTED | `core/streaming.py::sse_frame/sse_stream` | `test_streaming_transport.py` | frames parse back to the event; newlines escaped; order matches registry |
| 1.9 | SSE route + cancel route | IMPLEMENTED, UNVERIFIED | `POST /api/branch/stream`, `POST /api/runs/{id}/cancel` in `api/app.py` | `tests/api/test_routes.py` (skipped: no fastapi) | not executed |
| 1.9 | Real token streaming | BLOCKED BY EXTERNAL DEPENDENCY | — | — | `Engine.run` is synchronous; streaming tokens needs an adapter with a per-token hook and a real model |
| 1.9 | Frontend incremental render / stop button | NOT IMPLEMENTED | — | — | requires the route to exist first |
| 1.10 | Fan-out planning with a price | IMPLEMENTED, TESTED | `core/fanout.py` | `tests/unit/test_fanout.py` (14) | n<2, no axes, duplicates and over-budget refused with numbers |
| 1.10 | Fan-out execution producing real siblings | IMPLEMENTED, TESTED | `core/fanout.py::execute_fanout` | same | 3 children from the fake engine, shared `cycle_id`, mutual `sibling_ids`, one failure does not cancel the rest |
| 1.10 | Fan-out routes | IMPLEMENTED, UNVERIFIED | `POST /api/fanout/plan`, `POST /api/fanout` | `test_api_payloads.py` (11) | payload logic tested; transport not executed |
| 1.10 | Explore "explore directions" UI | NOT IMPLEMENTED | — | — | no TS toolchain to verify; not started rather than written blind |
| 1.11 | Search, filter, collapse, counts | IMPLEMENTED, TESTED | `core/reality/graphview.py` | `tests/unit/test_graphview.py` (16) | accent/case folding, relation/state/alpha filters, collapse keeps the node and counts descendants, edges only join visible nodes |
| 1.11 | Measured budget at 200/500/2000 nodes | IMPLEMENTED, TESTED (server half) | `graphview.benchmark`, `BUDGET_MS` | `test_the_server_side_view_holds_its_budget_at_every_documented_size` | view build measured at all three sizes and asserted within budget |
| 1.11 | Graph route with filters | IMPLEMENTED, UNVERIFIED | `GET /api/graph/{id}?q=&relation=&state=&collapse=` | `test_api_payloads.py` | payload tested; transport not executed |
| 1.11 | Six styles, captions, zoom, mini-map (browser) | PARTIALLY IMPLEMENTED | `web/src/graph/*` | — | styles exist in source; no browser, no layout measurement, unverified |
| 1.13 | Shadow decisions, refused suggest mode | IMPLEMENTED, TESTED | `core/decision/shadow.py` | `tests/unit/test_shadow_decisions.py` (13) | suggest refused with a reason; applied always false; classifier failure becomes a recorded fallback; execution state unchanged |
| 1.13 | Shadow endpoint | IMPLEMENTED, UNVERIFIED | `GET /api/decision/shadow`, `NOEMA_DECISION_MODE` | `test_api_payloads.py` | payload labelled "not applied"; transport not executed |
| 1.13 | Shadow panel in the UI | NOT IMPLEMENTED | — | — | — |
| 1.14 | Content comparison: token divergence, text diff, deltas | IMPLEMENTED, TESTED | `core/compare.py` | `tests/unit/test_compare.py` (13) | divergence index, shared prefix, sampling/intervention/cache/lineage deltas, non-comparable reasons |
| 1.14 | `/api/compare` returns content | IMPLEMENTED, UNVERIFIED | `api/app.py`, `api/services.py::compare_payload` | `test_api_payloads.py` | service tested; route not executed |
| 1.14 | LAYA measurement on a qualified host | BLOCKED BY EXTERNAL DEPENDENCY | — | — | needs the 846 MB artefacts + approval (Phase 1.7) |

## What was NOT done, and why it is not "blocked"

These are ordinary engineering tasks this environment could have done and did not, recorded so
that the gap is visible rather than implied:

* the Explore fan-out action, the graph filter strip and the shadow panel in React;
* `web/src/lib/api.ts` clients for fan-out, steering and shadow;
* browser tests for any of the above.

They were not started because every TypeScript line added here is unverifiable in this
environment and the batch's verifiable work was prioritised. They are the first items of the
next batch.

## Executed evidence

```
$ python3 -m pytest tests/unit/test_fanout.py tests/unit/test_compare.py \
      tests/unit/test_steering_claims.py tests/unit/test_shadow_decisions.py \
      tests/unit/test_graphview.py tests/unit/test_api_payloads.py \
      tests/unit/test_streaming.py tests/unit/test_streaming_transport.py
89 passed

$ python3 -m pytest --ignore=tests/api --ignore=tests/real --ignore=tests/property \
      --ignore=tests/browser --ignore=tests/decision/integration \
      --ignore=tests/integration/test_cache_truth.py \
      --ignore=tests/integration/test_token_continuation.py
2 failed, 804 passed, 4 skipped in 18.19s
```

The two failures are `tests/integration/test_coverage_consistency.py`, unchanged, both
`ModuleNotFoundError: No module named 'fastapi'`.
