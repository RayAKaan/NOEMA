# UX audit (v2)

## Scope
Audited actual code (`web/src/*`), existing UX docs/screenshots (`docs/screenshots/*`, `docs/UX_*`), and running product behavior from prior verified session (Qwen real-runtime + Playwright smoke). Screenshots reviewed: `ux-redesign/01-05,10-14,20-23`, baseline captures.

## Product reality (must remain true)
NOEMA is an inference workspace: **Write -> Generate -> Explore/Map -> Compare -> Branch -> Inspect -> Continue**. It is not a chat app; generation is raw continuation over stored token realities unless backend adds chat templating. Realities are immutable, token-exact, provenance-bearing; simulated/real runtime and requested/planned/applied/recorded states must remain distinct.

## Feature inventory (current location / problem / redesign)

| Area | Current location | Actual functionality | UX problem | New location | Primary/Advanced | Test |
|---|---|---|---|---|---|---|
| Manuscript | Write/ComposeView + Manuscript | Editable titled document; generated/user/edited segments; export; remove; segment provenance markers | Good core but labels technical; "keep as mine" unclear; generation consequence unclear | Write (primary surface) | Primary | browser generate/append/reload/export/manual |
| Generate/continue/branch | Compose composer | Generate from draft; continues from pending/selected/last by default; branch/fork relation; seeds from selection | "continue from <id>" cryptic; no plain explanation of what will happen; easy to continue wrong parent | Write composer + contextual generation actions | Primary | browser generate, deep-link, branch/manual |
| Selection/action bar | SelectionActions | shows selected text/span; explore as prompt; verify selection | useful but technical | Write contextual bar | Advanced/Contextual | manual |
| Reality list/library | Shell rail | New manuscript, workspace nav, recent realities, all conversations | repeats IDs/states; cramped; mixes nav/library | Shell left rail: workspace + manuscript/library; realities as readable list | Primary | browser navigation |
| Explore alternatives | ExploreView | siblings list, fanout experiment, trajectories graph | "Explore/Siblings/Trajectories" mixed; experiment controls technical | Map view: Alternatives + Map canvas + Experiment drawer | Primary/Advanced | browser explore + fanout manual |
| Graph/map | GraphView/GraphCanvas | 6 styles, pan/zoom/fit/center, select/open/context menu, filters, multi-select compare | strong but labels technical; style names opaque | Map view | Primary | browser graph styles/node count |
| Compare | CompareView | pick two realities, side-by-side outputs, diff/fields | good but detached; entry points hidden | Compare contextual (from selection/multi-select/command) | Primary when selected | browser compare flow |
| Inspect | Inspector/RuntimePanel | identity/model/runtime/generation/steering/tokens/cache/relations/shadow/provenance | dense wall of fields; technical first | Inspect view with Summary first + progressive sections | Advanced (discoverable) | browser/manual |
| Control surface | ControlSurface/InstrumentDock | intervention alpha/layer/stream, sampling/limits/repetition guard, capability states, "what will be sent" | too many controls exposed at once; jargon | Write advanced settings drawer; Inspect shows recorded config | Advanced | typecheck/manual |
| Steering evidence/diagnostics | SteeringPanel/ShadowPanel | direction registry/evidence, shadow diagnostics recorded-not-applied | expert-only but mixed into flow | Inspect > Steering / Diagnostics | Advanced | manual |
| Runtime/checkpoints/cache | RuntimePanel/Inspector | runtime agreement, checkpoint, cache mode, observed execution | needed but noisy | Inspect > Runtime & cache | Advanced | manual |
| Command palette/search | CommandPalette | navigation, actions, conversations, passage search | good power feature | Keep global Cmd/Ctrl+K | Primary power | browser |
| Settings | SettingsPanel | density/motion/theme/landing/graph style/panel widths/shortcuts/runtime/persistence | useful | Settings modal | Advanced | browser |
| Onboarding/help/shortcuts | Onboarding/ShortcutHelp | tour + shortcuts | helpful; must stay | Help/onboarding | Primary | browser |
| Deep link/conversation restore | hash/session | restore conversation/reality | fragile before fix; must remain | keep | Primary | browser deep-link |
| Error/loading/empty/unavailable | various | notices, refused compiler, loading, empty manuscript | mixed clarity | explicit state components/copy | Primary | manual/browser smoke |

## Main problems observed
- Navigation names and exposed internals make first-use comprehension hard.
- Too many controls shown at once in Write/Inspect.
- Reality IDs/hashes are primary in several places.
- Compare is present but not naturally discoverable.
- Advanced diagnostics compete with writing/generation.
- Graph/map and alternatives are split in concept but overlapping in UI.

## Design constraints from code/tests
- Keep internal mode IDs/routes stable where possible (`chat/explore/graph/compare`), remap labels to Write/Map/Inspect/Compare.
- Preserve selectors/behavior relied on by tests where cheap (`#compose-input`, `.ms-seg`, command palette actions, graph styles).
- Do not alter backend contracts or token/reality semantics.
