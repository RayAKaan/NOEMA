# NOEMA UX feature-retention matrix

**Purpose:** every user-visible capability in the shipped interface must have a named home in
the redesign before code moves. A row may change location, label or presentation; it may not
silently disappear, and no assertion may be weakened to make the move pass.

Status vocabulary: **KEEP** (same behaviour), **MOVE** (new location), **MERGE** (combined with
another surface), **CONTEXTUAL** (available from a selection/action rather than global chrome).

## Navigation and shell

| Capability | Current home | Redesign home | Status |
|---|---|---|---|
| Switch to manuscript writing | rail `Chat` | primary nav `Compose` | MOVE |
| Switch to alternatives / siblings / graph | rail `Explore` | primary nav `Explore` | MOVE |
| Switch to field + provenance | rail `Graph` | primary nav `Inspect` | MOVE |
| Compare two Realities | rail `Compare` | contextual `Compare` action + workspace | CONTEXTUAL |
| New conversation | rail footer button | rail `New manuscript` | KEEP |
| Conversation list / switch | rail footer overlay | persistent rail library | MOVE |
| Reality count | rail footer | library header count | MOVE |
| Arrangement presets | top bar `COMPOSE/EXPLORE/INSPECT` | removed; primary nav is the arrangement | MERGE |
| Reset panel widths | top-bar `reset` | resize handle reset / layout reset action | MOVE |
| Dock show/hide on narrow screens | top-bar `panels` | preserved narrow-screen sheet handle | KEEP |
| Deep-link conversation restore | `#/c/<id>` | unchanged | KEEP |
| Selection survives workspace change | store | unchanged | KEEP |
| Graph style survives workspace change | store | unchanged | KEEP |
| Config survives workspace change | store | unchanged | KEEP |
| Keyboard `1–4` workspace switch | global | `1` Compose, `2` Explore, `3` Inspect, `4` Compare | KEEP |
| Keyboard `Alt+1–3` arrangements | global | removed with duplicate arrangement model | MERGE |
| Keyboard `?` help / `Esc` dismiss | global | unchanged, copy updated | KEEP |
| Keyboard `Shift+1–6` graph styles | Inspect | unchanged | KEEP |

## Compose

| Capability | Current home | Redesign home | Status |
|---|---|---|---|
| Editable manuscript title | manuscript header | manuscript masthead | KEEP |
| Revision / save state | manuscript header | masthead status | KEEP |
| Export document | manuscript header | masthead overflow/action | KEEP |
| Segment authorship marker | each segment footer | segment margin marker | KEEP |
| Exact vs edited vs user semantics | segment marker | unchanged | KEEP |
| Edit segment in place | segment body | unchanged | KEEP |
| Remove segment | segment footer | segment action menu | MOVE |
| Prompt composer | below manuscript | fixed compose dock below manuscript | KEEP |
| Enter generate / Shift+Enter newline | composer | unchanged | KEEP |
| Generate from selected/last Reality | composer | unchanged | KEEP |
| Keep as mine | composer actions | composer secondary action | KEEP |
| Reality thread toggle | composer actions | `History` / thread drawer | MOVE |
| Open field | composer actions | `Open in Inspect` | MOVE |
| Seed composer from selection | selection bar | unchanged | KEEP |
| Plan / observed / refusal notices | top strip | collapsible execution strip above canvas | MOVE |
| Control surface | right dock | right instrument rail | KEEP |
| Steering panel | right dock | right instrument rail | KEEP |
| Inspector | right dock | Inspect workspace | MOVE |
| Shadow panel | right dock | right instrument rail, advanced section | MOVE |

## Explore

| Capability | Current home | Redesign home | Status |
|---|---|---|---|
| Conversation list | left column | rail library + primary alternatives canvas | MERGE |
| Reality card selection | cards | canvas/timeline selection | KEEP |
| Actual siblings only | middle column | alternatives panel | KEEP |
| Empty-sibling explanation + fork | middle column | alternatives panel | KEEP |
| Fan-out directions | siblings panel | alternatives panel | KEEP |
| Fan-out price before generate | panel | unchanged | KEEP |
| Trajectories graph | right column | primary field | MOVE |
| Six graph styles | inline picker | field toolbar | MOVE |
| Graph caption / encoding explanation | under graph | field footer | KEEP |
| Timeline / ancestry | bottom strip | field timeline | KEEP |
| Compare from siblings | fan-out callback | contextual compare action | CONTEXTUAL |
| Continue from Reality | card/fan-out | selection action | KEEP |
| Compact inspector | fourth grid region | removed; Inspect destination | MOVE |

## Inspect

| Capability | Current home | Redesign home | Status |
|---|---|---|---|
| Reality field | GraphView | Inspect primary field | KEEP |
| Field filters | filter strip | field toolbar | KEEP |
| Six styles | style picker | field toolbar | KEEP |
| Zoom / pan / fit / centre | canvas + footer | unchanged | KEEP |
| Keyboard traversal | canvas | unchanged | KEEP |
| Selection details | GraphView aside | inspector header | MERGE |
| Full Reality document | shell inspector | tabbed inspector | KEEP |
| Runtime evidence | RuntimePanel | inspector `Runtime` tab | MOVE |
| Provenance / ancestry / branching | Inspector sections | inspector tabs | MOVE |
| Continue from selected Reality | panel action | selection action | KEEP |
| Open in Explore | panel action | selection action | KEEP |
| Control surface while inspecting | shell side | inspector `Configure` tab or instrument rail | MOVE |
| Graph summary | GraphView aside | field footer / inspector summary | MERGE |

## Compare

| Capability | Current home | Redesign home | Status |
|---|---|---|---|
| Pick left/right Reality | selectors | contextual compare bar | KEEP |
| Swap / clear | header buttons | compare bar | KEEP |
| Sibling suggestions | suggestion row | compare bar | KEEP |
| Token divergence summary | ComparisonDetail | summary header | KEEP |
| Two recorded outputs | output columns | primary comparison columns | KEEP |
| Synchronised scrolling | toggle | unchanged | KEEP |
| Differing-field table | field table | audit section below outputs | KEEP |
| No causal/verdict claim | copy | unchanged | KEEP |
| Continue from either side | action | column action | KEEP |

## Cross-cutting honesty and accessibility

| Capability | Current home | Redesign home | Status |
|---|---|---|---|
| Simulated badge | top bar | top bar, always visible | KEEP |
| Model / precision / sampling display | top bar | top bar; sampling derived from config | KEEP + FIX |
| Connection state | top bar | top bar | KEEP |
| Plan digest / disclosure | notice strip | execution strip | KEEP |
| Observed execution / agreement | notice strip | execution strip | KEEP |
| Compiler refusal sentence | notice | execution strip + inline context | KEEP |
| “not provided” ≠ empty | inspector Field | unchanged | KEEP |
| Reduced motion | stylesheet | unchanged | KEEP |
| Contrast / target / focus evidence | browser tests | unchanged, re-run on new DOM | KEEP |
| No horizontal overflow at 390px | browser tests | unchanged, re-run on new DOM | KEEP |
| No fake data, actions or progress | global rule | unchanged | KEEP |

## Explicitly deferred, not silently dropped

These are already missing today and remain recorded rather than invented in the redesign:

* streaming generation, cancel and retry;
* conversation rename/delete;
* graph search beyond the existing filter strip, collapse and minimap;
* steering direction library with semantic meaning;
* export formats other than the existing document export;
* visual-regression automation.
