# Interaction matrix

Only rows marked IMPLEMENTED correspond to code that exists today.

| Surface | Intent | Input | Current behaviour | Status |
|---|---|---|---|---|
| α dial | coarse set | pointer drag on arc | sets α, 0.05 steps | IMPLEMENTED |
| α dial | fine set | ↑/↓, PageUp/PageDown, Home/End | `role="slider"` keyboard path | IMPLEMENTED |
| α | exact set | numeric field | same value as arc | IMPLEMENTED |
| α | reset | reset button | back to `DEFAULT_CONFIG.alpha` | IMPLEMENTED |
| layer/stream | choose target | segmented buttons | `setConfig` | IMPLEMENTED |
| guardrail / max tokens / **temperature** | set | range sliders | `setConfig` | IMPLEMENTED |
| branch | create child | text + submit | `branch()` → priced → executed | IMPLEMENTED |
| continue | append to parent | continue-from-parent | server resolves parent ids | IMPLEMENTED |
| selection | branch from selection | — | **no action surface exists** | NOT_IMPLEMENTED |
| graph node | select / inspect | click | selects Reality, inspector loads | IMPLEMENTED |
| graph | zoom / pan / fit | — | not wired | NOT_IMPLEMENTED |
| fan-out | sweep an axis | axis buttons + values | 3 axes, budget refusal shown | IMPLEMENTED |
| lifecycle | cancel a run | cancel | state machine, server-confirmed | IMPLEMENTED |
| arrangement | switch COMPOSE/EXPLORE/INSPECT | — | — | NOT_IMPLEMENTED |
| global | quick nav | single-letter keys | — | NOT_IMPLEMENTED |

## Manuscript (implemented)

| Surface | Intent | Input | Behaviour | Status |
|---|---|---|---|---|
| manuscript segment | edit text | click + type | native editing; commit on blur → `PATCH edit` | IMPLEMENTED |
| manuscript segment | select text | drag | only `generated` segments are a selection source | IMPLEMENTED |
| selection bar | continue | button | only when the span ends the stored sequence | IMPLEMENTED |
| selection bar | explore as prompt | button | seeds the composer as its own prompt | IMPLEMENTED |
| compose prompt | generate | Enter / button | `branch()` → append generated segment | IMPLEMENTED |
| compose prompt | keep as mine | button | appends the draft as `user` text | IMPLEMENTED |
| manuscript | remove paragraph | button (hover/focus) | `PATCH remove` | IMPLEMENTED |
| manuscript | export | link | provenance-preserving text file | IMPLEMENTED |

## Conflict audit

No global `keydown` listener exists, so there is nothing for a future shortcut layer to collide
with — and no shortcut that silently shadows an editor key. A shortcut layer must be added with
an explicit "ignore while a text field has focus" guard, since the writing canvas is a text field
for the whole session.
