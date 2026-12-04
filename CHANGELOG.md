# Changelog

All notable changes to NOEMA. Versions are `MAJOR.MINOR.PATCH`; the package version in
`pyproject.toml` is authoritative and `tests/architecture/test_version_consistency.py` refuses a
tree where `web/package.json`, this file or `core/version.py` disagree.

## [0.1.0] — unreleased

The Phase 0.75 → 1.18 body of work. Not a published release: nothing has been tagged, pushed or
deployed, and no claim in `docs/` has been weakened to reach this entry.

### Added
- Reality graph, six visual idioms, conversation persistence with a documented store location
  and a first-run migration.
- Exact-token continuation (Phase 1.2): children run the parent's stored ids, never a
  re-tokenisation, with provenance recorded.
- Typed attempt records and retry, idempotent per attempt via a UNIQUE constraint.
- Read-only degraded mode: a legacy store can be inspected and never written.
- Content comparison: token divergence, aligned text diff, and metadata deltas ordered
  identity → sampling → intervention → cache.
- Fan-out: priced plans, real siblings sharing a `cycle_id`, partial success as a state.
- Run lifecycle with cancellation reported at arrival and at effect; SSE wire format.
- Steering claim guard (ADR-020): a direction cannot claim more than it measured.
- Shadow decisions (ADR-021): recorded, never applied; `suggest` mode refused.
- Store backup/restore with per-file SHA-256 and a manifest written last.
- Structured JSON logs with request correlation; readiness separated from liveness.
- One-command launcher that refuses to bind a network interface without a token.

### Deferred
- See `docs/IMPLEMENTATION_DEFERRED_WORK.md`. Nothing there is described as done.
