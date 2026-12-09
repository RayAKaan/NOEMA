/**
 * Workspace layout: three arrangements, resizable regions, persisted widths.
 *
 * Design rules this file exists to keep:
 *
 * * **Resizing must not remount a pane.** Widths are CSS custom properties on the shell, so a
 *   drag changes a style and nothing else — the writing canvas keeps its caret and the graph
 *   keeps its zoom, because neither component re-renders.
 * * **The arrangement is a layout preset, not a fifth data model.** It picks the primary
 *   surface (the existing `mode`) and how much room the dock gets. Selection, the document and
 *   in-flight requests live in the store, so switching an arrangement cannot lose them.
 * * **Limits are real.** A dock dragged to 40px would hide the numbers it exists to show, and a
 *   rail dragged to 400px would eat the canvas. Both are clamped, and the clamp is exposed to
 *   assistive technology through `aria-valuemin` / `aria-valuemax`.
 *
 * Persistence is one localStorage key, written on change and read once at start. It is
 * deliberately separate from the session blob: the session blob is *what you are working on*
 * (per tab, and it drives deep links), while this is *how your desk is arranged* (per browser,
 * and it must survive a new tab).
 *
 * The arithmetic lives in `layoutCore.ts` so it can be executed under `node --test`.
 */

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  ARRANGEMENTS, DOCK_LIMITS, LAYOUT_KEY, RAIL_LIMITS, clampWidth, defaultLayout, readLayout,
  serializeLayout,
} from "./layoutCore";
import type { Arrangement, LayoutState, PanelLimits } from "./layoutCore";

function initialLayout(): LayoutState {
  let layout: LayoutState;
  try {
    layout = readLayout(globalThis.localStorage?.getItem(LAYOUT_KEY));
  } catch {
    layout = defaultLayout();
  }
  // The instrument dock is a sheet below 900px. Opening it on first paint would cover the
  // writing surface before the reader has asked for it, so the narrow default is closed even
  // when a desktop session persisted an open dock.
  if (globalThis.matchMedia?.("(max-width: 900px)").matches) {
    return { ...layout, dockOpen: false };
  }
  return layout;
}

let current: LayoutState = initialLayout();
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

function commit(next: LayoutState) {
  current = next;
  try {
    globalThis.localStorage?.setItem(LAYOUT_KEY, serializeLayout(next));
  } catch {
    // Private mode or a full quota: the layout still applies for this session.
  }
  emit();
}

export const layoutStore = {
  get: (): LayoutState => current,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  setPanel(panel: "rail" | "dock", width: number) {
    const limits: PanelLimits = panel === "rail" ? RAIL_LIMITS : DOCK_LIMITS;
    commit({ ...current, [panel]: clampWidth(width, limits) });
  },
  setArrangement(arrangement: Arrangement) {
    commit({
      ...current,
      arrangement,
      dock: clampWidth(ARRANGEMENTS[arrangement].dock, DOCK_LIMITS),
    });
  },
  toggleDock() {
    commit({ ...current, dockOpen: !current.dockOpen });
  },
  toggleDockCollapsed() {
    commit({ ...current, dockCollapsed: !current.dockCollapsed });
  },
  reset() {
    commit(defaultLayout());
  },
};

export function useLayout() {
  const layout = useSyncExternalStore(layoutStore.subscribe, layoutStore.get, layoutStore.get);
  const [narrow, setNarrow] = useState(
    () => globalThis.matchMedia?.("(max-width: 900px)").matches ?? false,
  );

  // Crossing into the narrow layout turns the dock into a full-height sheet. Leaving it open on
  // that transition would cover the surface the reader just moved to, so close it once. A
  // deliberate later open is not touched: the listener only fires on the breakpoint change.
  useEffect(() => {
    const query = globalThis.matchMedia?.("(max-width: 900px)");
    if (!query) return;
    const update = () => {
      setNarrow(query.matches);
      if (query.matches && layoutStore.get().dockOpen) layoutStore.toggleDock();
    };
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  // The old Alt+1/2/3 arrangement shortcut was removed with the duplicate
  // Compose/Explore/Inspect arrangement switch. The primary destinations now own 1/2/3/4;
  // layout widths remain persisted, but no hidden modifier can silently change the surface.

  const setArrangement = useCallback((next: Arrangement) => layoutStore.setArrangement(next), []);
  const resize = useCallback((panel: "rail" | "dock", width: number) => {
    layoutStore.setPanel(panel, width);
  }, []);
  const reset = useCallback(() => layoutStore.reset(), []);
  const toggleDock = useCallback(() => layoutStore.toggleDock(), []);
  const toggleDockCollapsed = useCallback(() => layoutStore.toggleDockCollapsed(), []);

  return { layout, narrow, setArrangement, resize, reset, toggleDock, toggleDockCollapsed };
}
