# Threat model (Phase 1.17)

Scope: a NOEMA instance run by one person on their own machine, as it is configured today.
Not in scope: multi-tenant hosting, which the product does not offer and the launcher refuses to
make easy.

## Assets

| Asset | Why it matters |
|---|---|
| Stored Realities (tokens, text, controls) | the user's work; not reproducible in general |
| The store directory | SQLite index + per-Reality files; a copy is a backup, and also a leak |
| Model artefacts and checkpoints | large, expensive, and version-sensitive |
| The LAYA service credentials (`LAYA_API_KEY`) | external service access |

## Trust boundaries

1. **Browser ↔ API.** Same machine, loopback. No authentication exists **by design**, which is
   only safe while the socket is loopback — hence `tools/noema_serve.py` refuses a non-loopback
   bind without a token.
2. **API ↔ store.** The store is written only through `RealityStore`, which fails closed: a
   read-only store raises `STORE_READ_ONLY` rather than silently skipping a write.
3. **API ↔ model runtime.** The engine is the only writer of a Reality, and it refuses to
   proceed when the adapter's declared capabilities do not cover the requested intervention.
4. **NOEMA ↔ LAYA.** Outbound HTTP only; no inbound.

## Threats and controls

| ID | Threat | Control | Evidence |
|---|---|---|---|
| T1 | Any local process reaches an unauthenticated API | loopback-only default; non-loopback requires a token; the launcher refuses otherwise | `tests/unit/test_packaging.py::test_binding_a_network_interface_without_a_token_is_refused` |
| T2 | Per-CORS-wide-origin browser page reads the store | `CORSMiddleware` is configured with an explicit origin list, not `*` | `api/app.py`; **not verified end to end** (DW-01) |
| T3 | A hostile conversation title writes outside the export directory | filenames are derived, never accepted; `/`, `\`, NUL and leading dots removed | `tests/unit/test_export.py::test_a_title_cannot_escape_its_directory` |
| T4 | A completion containing a code fence breaks out of its Markdown block | the fence is widened to exceed the longest run of backticks in the text | `test_a_completion_cannot_close_its_own_fence` |
| T5 | Malformed intervention JSON crashes a request into a 500 | schema refuses with a typed error; fuzzed with 400 random payloads | `tests/unit/test_hardening_fuzz.py` |
| T6 | A tampered backup is restored as if genuine | per-file SHA-256, manifest written last, verification before restore | `test_a_tampered_backup_fails_verification` |
| T7 | An accidental restore overwrites a live store | restore refuses a non-empty destination without `force` | `test_restore_refuses_to_overwrite_a_live_store` |
| T8 | Logs become a transcript of prompts | keys named prompt/text/authorization/... are redacted at any depth | `test_sensitive_fields_are_redacted_at_any_depth` |
| T9 | A client-supplied request id poisons log parsing | the id is accepted only if it matches `[A-Za-z0-9_-]{8,64}`, and replaced otherwise | `test_a_request_id_is_accepted_only_when_it_is_well_formed` |
| T10 | A stale async response replaces a newer conversation | monotonic load token in the hook, and a second guard in the reducer | `tests/architecture/test_deep_link_machine.py::test_a_stale_response_cannot_win` (structural) |
| T11 | A classifier silently takes over routing | `ShadowDecision.applied` is always false; `suggest` mode is refused | `tests/unit/test_shadow_decisions.py` |
| T12 | Steering is described as doing something it was never measured to do | claims are validated against a forbidden vocabulary and require a measurement | `tests/unit/test_steering_claims.py` |

## Accepted risks

- **No authentication on loopback.** Any process running as the user can read the store. Stated,
  not mitigated: authenticating a local single-user app buys little and costs the whole session.
- **The store is plaintext on disk.** Encryption would need a key lifecycle that does not exist
  yet; the compensating control is that the store never leaves the machine.
- **Checkpoint files can be large.** Growth is bounded by expiry, not by a quota
  (measured in DW-19, which has not run).

## Not yet assessed

Denial of service from a very large graph, prompt-injection via stored text rendered in the UI
(the UI renders text, never executes it), and multi-user concurrency. All three are named here
so that their absence is visible rather than implied.
