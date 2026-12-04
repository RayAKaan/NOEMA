# Acceptance criteria and their current status

Statuses: IMPLEMENTED / TESTED / VERIFIED / IMPLEMENTED_UNVERIFIED / DEFERRED_VERIFICATION /
NOT_IMPLEMENTED / BLOCKED_EXTERNAL. Nothing here is VERIFIED unless a browser was involved, and
in this environment it cannot be.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | TS compiles, single-file bundle builds | **TESTED** | `tsc` exit 0; `build:single` 273.32 kB |
| 2 | 913-test Python suite green | **TESTED** | 913 passed, 37 skipped |
| 3 | Deep-link machine round-trips | **TESTED** | 20 Node tests |
| 4 | Every sent parameter is reachable from the UI | **TESTED** (fixed this pass) | `temperature` control added; inventory rows 1–6 |
| 5 | No control for an unsupported setting | TESTED | `top_p`/`seed` recorded as NOT EXPOSED |
| 6 | Alpha remains labelled exploratory | TESTED | `a11y.test.ts` forbidden-phrase list |
| 7 | Three arrangements, persistent, resizable | NOT_IMPLEMENTED | architecture doc |
| 8 | Selection action surface | NOT_IMPLEMENTED | `SelectionActions` absent |
| 9 | Reality timeline | NOT_IMPLEMENTED | — |
| 10 | Inspector 7 tabs | PARTIAL (5 panels exist, not tabbed) | components list |
| 11 | Six graph styles visually distinct | IMPLEMENTED_UNVERIFIED | 6 ids + 6 positioners; no rendering observed |
| 12 | Graph perf at 200/500/2000 nodes | UNMEASURED | needs a browser |
| 13 | Viewports 1920→390 without overflow | DEFERRED_VERIFICATION | breakpoints exist in CSS only |
| 14 | Keyboard parity for every control | PARTIAL | dial arrow keys; no global shortcut layer |
| 15 | Reduced-motion honoured | IMPLEMENTED_UNVERIFIED | media query present, not observed |
| 16 | Comparison shows divergence, no verdict language | IMPLEMENTED_UNVERIFIED | copy audited by test |

## Honest bottom line

Criteria 1–6 and 16 are backed by executable evidence. Criteria 7–15 are design work that has not
been built, and 11–15 additionally require a browser this environment does not have. Reporting the
redesign as complete would be false.
