# Phase 0.85 baseline record

Captured before any Phase 0.85 change, as required by §1.

| Item | Value |
|---|---|
| Git baseline commit (Phase 0.75 accepted) | `091ccb23064b2aadd1d9d2b512885cf70e461862` |
| Integration branch | `phase-0.85-real-model` |
| Test suite | 157 passed, exit 0 |
| Implementation audit | 28/28 PASS (`verify_implementation.py`) |
| Intervention schema version | `2.0` (`core/schema/intervention.py: SPEC_VERSION`) |
| Reality schema version | `2.0` (`core/reality/model.py: Reality.schema_version`) |
| API version | `0.1.0` (`api/app.py: FastAPI(version=...)`) |
| Fake adapter | `adapters/fakemodel.py`, `is_simulated = True` — remains the deterministic CI implementation |

## Versions recorded at branch point
| Package | Version |
|---|---|
| Python | 3.13.18 |
| pytest | 9.0.3 |
| fastapi | 0.163.2 |
| pydantic | 2.14.3 |
| hypothesis | 6.170.15 |
| httpx | 0.28.1 |
| torch | 2.15.0+cpu |
| transformers | 5.23.0 |
| numpy | 2.3.5 |
| uvicorn | 0.54.0 |
| core schema_version | 2.0 |
| Reality.schema_version | 2.0 |
