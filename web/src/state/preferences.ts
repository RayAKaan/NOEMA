import { useSyncExternalStore } from "react";

export type Density = "comfortable" | "compact";
export type MotionPreference = "system" | "reduced";
export type Destination = "chat" | "explore" | "graph" | "compare";

export interface Preferences {
  density: Density;
  motion: MotionPreference;
  defaultDestination: Destination;
  defaultGraphStyle: string;
}

const KEY = "noema.preferences.v1";

const DEFAULTS: Preferences = {
  density: "comfortable",
  motion: "system",
  defaultDestination: "chat",
  defaultGraphStyle: "organic",
};

function read(): Preferences {
  try {
    const raw = globalThis.localStorage?.getItem(KEY);
    if (!raw) return DEFAULTS;
    const value = JSON.parse(raw) as Partial<Preferences>;
    return {
      density: value.density === "compact" ? "compact" : "comfortable",
      motion: value.motion === "reduced" ? "reduced" : "system",
      defaultDestination:
        value.defaultDestination === "explore" ||
        value.defaultDestination === "graph" ||
        value.defaultDestination === "compare"
          ? value.defaultDestination
          : "chat",
      defaultGraphStyle:
        typeof value.defaultGraphStyle === "string" && value.defaultGraphStyle
          ? value.defaultGraphStyle
          : "organic",
    };
  } catch {
    return DEFAULTS;
  }
}

let current: Preferences = read();
const listeners = new Set<() => void>();

function apply(preferences: Preferences) {
  const root = globalThis.document?.documentElement;
  if (!root) return;
  root.dataset.density = preferences.density;
  root.dataset.motion = preferences.motion;
}

apply(current);

function emit() {
  for (const listener of listeners) listener();
}

function commit(next: Preferences) {
  current = next;
  apply(current);
  try {
    globalThis.localStorage?.setItem(KEY, JSON.stringify(current));
  } catch {
    /* private mode: the in-memory preference still applies for this tab */
  }
  emit();
}

export function getPreferences(): Preferences {
  return current;
}

export function setPreferences(patch: Partial<Preferences>) {
  commit({ ...current, ...patch });
}

export function usePreferences(): Preferences {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => current,
    () => current,
  );
}
