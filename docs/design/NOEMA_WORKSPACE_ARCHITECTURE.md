# NOEMA workspace architecture — audited as built

## What is actually there (measured from `app.css` and `Shell.tsx`)

```
.shell        grid-template-columns: 72px minmax(0, 1fr)      ← icon rail + everything else
  nav.rail    fixed 72px, icons + labels, "new", "all", count
  header.topbar
  .workspace  grid-template-columns: minmax(0,1fr) 306px     ← canvas + right dock
```

Arrangeable variants exist only as **class modifiers on the same two-column frame**:

| Class | Columns | Used by |
|---|---|---|
| `.workspace` | `1fr │ 306px` | chat/write view |
| `.workspace--explore` | `1fr` | explore (fan-out) |
| `.workspace--graph` | `1fr │ 292px` | graph + inspector |

Breakpoints collapse at 1280 and below, single column at the narrowest; `.compare-outputs` and
other sub-grids reflow to one column.

## Gap against the target architecture

| Target (brief) | Built | Verdict |
|---|---|---|
| library rail 12–15 % | 72 px icon rail (~5 % at 1440) | NOT_IMPLEMENTED |
| writing canvas 50–55 % | `1fr` of the workspaces, but no provenance-bearing column model | PARTIAL |
| instrumentation 22–25 % | fixed 306 px (~21 % at 1440) | PARTIAL (not resizable) |
| three arrangements COMPOSE/EXPLORE/INSPECT in one shell | three class variants, no arrangement state, no persistence | NOT_IMPLEMENTED |
| resizable dividers | none | NOT_IMPLEMENTED |
| arrangement persists across reload | not implemented (deep links carry view, not arrangement) | NOT_IMPLEMENTED |
| Reality field + timeline coexisting | graph is a *view*, not a region; timeline absent | NOT_IMPLEMENTED |

The honest summary: the existing shell is a **single canvas with a right dock and a modal
library**, and the target is a **persistent three-region instrument frame**. That is an
architectural change, not a restyle, which is exactly why this document exists before code.

## What has since been built

* three arrangements with persisted widths (`state/layoutCore.ts`, 9 Node tests);
* resizable rail and dock, pointer and keyboard, with reset (`ResizeHandle.tsx`);
* COMPOSE renders the manuscript (`ComposeView`), not a thread;
* a compact arrangement at ≤760px: horizontal rail, dock sheet, `DockToggle`.

Still not built: resizable *regions inside* EXPLORE/INSPECT (the field and the inspector share
the workspace, not a second divider), and the library rail remains a 72px icon strip rather than
the 12–15 % region the original brief imagined.

## Constraints any new layout must respect

1. `noema.js` is built as an IIFE and served from `web/index.html`; no router, so arrangement
   state lives in the store and in the deep-link snapshot, not in the URL path.
2. Deep links use a hash snapshot with an explicit state machine (`state/deepLink.ts`, 20 Node
   tests). Any new arrangement field must be added to **both** the schema and the machine, or
   deep-link round-trips lose it.
3. Resizing must not remount the canvas: remounting the graph loses zoom/pan, and remounting the
   editor loses caret position.
