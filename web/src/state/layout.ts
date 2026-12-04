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

import { useCallback, useEffect, useSyncExternalStore } from "react";
import {
  ARRANGEMENTS, DOCK_LIMITS, LAYOUT_KEY, RAIL_LIMITS, clampWidth, defaultLayout, readLayout,
} from "./layoutCore";
import type { Arrangement, LayoutState, PanelLimits } from "./layoutCore";

function initialLayout(): LayoutState {
  try {
    return readLayout(globalThis.localStorage?.getItem(LAYOUT_KEY));
  } catch {
    return defaultLayout();
  }
}

let current: LayoutState = initialLayout();
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

function commit(next: LayoutState) {
  current = next;
  try {
    globalThis.localStorage?.setItem(LAYOUT_KEY, JSON.stringify(next));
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
  reset() {
    commit(defaultLayout());
  },
};

export function useLayout() {
  const layout = useSyncExternalStore(layoutStore.subscribe, layoutStore.get, layoutStore.get);

  // Alt+1/2/3, not 1/2/3: the plain digits already switch surfaces (1 chat, 2 explore,
  // 3 graph, 4 compare), and giving one key two meanings is how a shortcut layer starts
  // fighting itself.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!event.altKey || event.ctrlKey || event.metaKey) return;
      const map: Record<string, Arrangement> = { "1": "compose", "2": "explore", "3": "inspect" };
      const next = map[event.key];
      if (!next) return;
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) return;
      event.preventDefault();
      layoutStore.setArrangement(next);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const setArrangement = useCallback((next: Arrangement) => layoutStore.setArrangement(next), []);
  const resize = useCallback((panel: "rail" | "dock", width: number) => {
    layoutStore.setPanel(panel, width);
  }, []);
  const reset = useCallback(() => layoutStore.reset(), []);
  const toggleDock = useCallback(() => layoutStore.toggleDock(), []);

  return { layout, setArrangement, resize, reset, toggleDock };
}
