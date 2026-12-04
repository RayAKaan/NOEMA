/**
 * Layout arithmetic, with no React and no DOM.
 *
 * Kept separate from `layout.ts` so it can be executed under `node --test`: the rules that
 * matter — clamping, corrupt-storage recovery, which arrangement implies which dock width —
 * are pure functions, and a test that has to boot a browser to check a clamp is a test that
 * will not be run.
 */

export type Arrangement = "compose" | "explore" | "inspect";

/** Structurally the same union as the store's `Mode`; duplicated so this module stays DOM-free. */
export type SurfaceMode = "chat" | "explore" | "graph" | "compare";

export const LAYOUT_KEY = "noema.layout.v1";

export interface PanelLimits {
  min: number;
  max: number;
  fallback: number;
}

export const RAIL_LIMITS: PanelLimits = { min: 56, max: 220, fallback: 72 };
export const DOCK_LIMITS: PanelLimits = { min: 248, max: 560, fallback: 306 };

export interface LayoutState {
  arrangement: Arrangement;
  rail: number;
  /** Narrow screens only: the dock becomes a sheet, and this is whether the sheet is up. */
  dockOpen: boolean;
  dock: number;
}

export const ARRANGEMENTS: Record<
  Arrangement,
  { mode: SurfaceMode; dock: number; label: string; hint: string }
> = {
  compose: {
    mode: "chat",
    dock: 320,
    label: "Compose",
    hint: "writing canvas with steering beside it",
  },
  explore: {
    mode: "explore",
    dock: 300,
    label: "Explore",
    hint: "alternatives and fan-out across the width",
  },
  inspect: {
    mode: "graph",
    dock: 420,
    label: "Inspect",
    hint: "Reality field with the inspector open beside it",
  },
};

export const ARRANGEMENT_ORDER: Arrangement[] = ["compose", "explore", "inspect"];

export function defaultLayout(): LayoutState {
  return {
    arrangement: "compose",
    rail: RAIL_LIMITS.fallback,
    dockOpen: true,
    dock: ARRANGEMENTS.compose.dock,
  };
}

export function clampWidth(value: number, limits: PanelLimits): number {
  if (!Number.isFinite(value)) return limits.fallback;
  return Math.max(limits.min, Math.min(limits.max, Math.round(value)));
}

/** Parse one storage string into a layout, refusing anything that is not a known arrangement. */
export function readLayout(raw: string | null | undefined): LayoutState {
  if (!raw) return defaultLayout();
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return defaultLayout();
  }
  if (!parsed || typeof parsed !== "object") return defaultLayout();
  const value = parsed as Partial<Record<keyof LayoutState, unknown>>;
  const arrangement: Arrangement =
    value.arrangement === "explore" || value.arrangement === "inspect" ? value.arrangement : "compose";
  return {
    arrangement,
    rail: clampWidth(Number(value.rail ?? RAIL_LIMITS.fallback), RAIL_LIMITS),
    dockOpen: value.dockOpen !== false,
    dock: clampWidth(Number(value.dock ?? ARRANGEMENTS[arrangement].dock), DOCK_LIMITS),
  };
}

export function serializeLayout(state: LayoutState): string {
  return JSON.stringify({
    arrangement: state.arrangement,
    rail: clampWidth(state.rail, RAIL_LIMITS),
    dockOpen: state.dockOpen,
    dock: clampWidth(state.dock, DOCK_LIMITS),
  });
}
