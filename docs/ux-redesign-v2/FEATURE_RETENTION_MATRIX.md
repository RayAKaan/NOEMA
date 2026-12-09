# Feature retention matrix

| Feature | Current owner | New owner | Status | Notes / test |
|---|---|---|---|---|
| New manuscript / conversation | Shell rail | Shell rail | Keep | `newConversation()`; command palette |
| Conversation/library restore | ConversationsPanel | Shell library drawer/panel | Keep | deep-link/session tests |
| Write manuscript (edit title/segments) | Manuscript.tsx | Write view | Keep | node/browser smoke |
| Generate from prompt | ComposeView | Write composer | Keep | browser generate |
| Continue from selected/last reality | ComposeView/store | Write composer default + explicit context | Keep | manual + existing store semantics |
| Branch/fork relation | store.pendingRelation | contextual action (Branch) | Keep | manual |
| Alternatives/siblings | ExploreView | Map > Alternatives | Keep | browser explore |
| Fanout experiment (axes/values/budget/price/generate) | FanoutPanel | Map > Experiment drawer | Keep (relabel) | manual/plan API |
| Graph 6 styles | GraphView/GraphCanvas | Map style picker | Keep | browser 6 styles |
| Graph filters/search/pan/zoom/fit/reset/center | GraphFilters/GraphCanvas | Map | Keep | browser/manual |
| Multi-select + compare selected | Explore/Graph | Map selection actions | Keep | browser compare |
| Reality context menu | RealityContextMenu | Map nodes/list | Keep | manual |
| Reality timeline | RealityTimeline | Map/Inspect secondary | Keep | browser smoke |
| Compare two realities | CompareView | Compare view | Keep | browser compare |
| Inspector full record | Inspector | Inspect view sections | Keep (reorganized) | manual |
| Token history / provenance / lineage | Inspector | Inspect sections | Keep | manual |
| Runtime/cache/checkpoint/agreement | RuntimePanel/Inspector | Inspect Runtime & Cache | Keep | existing tests |
| Steering evidence / direction registry | SteeringPanel | Inspect Steering (advanced) | Keep | manual |
| Shadow diagnostics | ShadowPanel | Inspect Diagnostics (advanced) | Keep | manual |
| Control surface (intervention/sampling/limits/guardrail) | ControlSurface/InstrumentDock | Write Advanced settings drawer | Keep | manual |
| Capability states / what will be sent | ControlSurface | Write Advanced + Inspect | Keep | manual |
| Selection verification/explore-as-prompt | SelectionActions | Write contextual | Keep | manual |
| Command palette/search | CommandPalette | global | Keep | browser Ctrl+K |
| Settings persistence | SettingsPanel/preferences | Settings modal | Keep | browser/manual |
| Shortcuts/help/onboarding | ShortcutHelp/Onboarding | global | Keep | browser/manual |
| Deep-link restore | useDeepLink | global | Keep | browser deep-link |
| Export | Manuscript | Write | Keep | manual |
