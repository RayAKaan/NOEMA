/**
 * The global keyboard layer, and the single place that decides who owns which key.
 *
 * Ownership is split three ways on purpose, so no key can be handled twice:
 *
 *   `useModeShortcuts` (Shell.tsx)   1 2 3 4          primary surface
 *   `useLayout` (state/layout.ts)    Alt+1/2/3        arrangement (COMPOSE / EXPLORE / INSPECT)
 *   this module                      ?  Escape        help, dismiss
 *
 * Handling digits here as well would mean two listeners racing to set the same state, which is
 * how a shortcut layer starts behaving differently depending on listener order. The test for
 * this module asserts that digits resolve to nothing, precisely so that stays true.
 *
 * Nothing fires while the user is typing: the writing canvas is a text field for the whole
 * session, and a global "1" that switches surfaces mid-sentence would be unusable.
 */

export type ShortcutCommand = "help" | "dismiss";

export interface KeyEventLike {
  key: string;
  altKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
  target?: EventTarget | null;
}

export function isTypingTarget(target: EventTarget | null | undefined): boolean {
  const element = target as HTMLElement | null;
  if (!element || !element.tagName) return false;
  if (element.isContentEditable) return true;
  return element.tagName === "INPUT" || element.tagName === "TEXTAREA" || element.tagName === "SELECT";
}

export function resolveShortcut(event: KeyEventLike): ShortcutCommand | null {
  if (event.ctrlKey || event.metaKey || event.altKey) return null;
  if (event.key === "Escape") return "dismiss";
  if (isTypingTarget(event.target)) return null;
  if (event.key === "?" || (event.key === "/" && event.shiftKey)) return "help";
  return null;
}

/** The documented map. Rendered by `ShortcutHelp` and by the handoff document. */
export const SHORTCUTS: { keys: string; action: string; owner: string }[] = [
  { keys: "1 · 2 · 3 · 4", action: "Compose · Explore · Field · Compare surface", owner: "Shell" },
  { keys: "Alt + 1 · 2 · 3", action: "Arrangement: COMPOSE · EXPLORE · INSPECT", owner: "layout" },
  { keys: "?", action: "This reference", owner: "shortcuts" },
  { keys: "Esc", action: "Close the reference or the selection bar", owner: "shortcuts" },
  { keys: "← → Home End", action: "Move between inspector tabs", owner: "Inspector" },
  { keys: "← → ↑ ↓", action: "Pan the Reality field", owner: "GraphCanvas" },
  { keys: "+ − 0", action: "Zoom in, zoom out, fit to viewport", owner: "GraphCanvas" },
  { keys: "← → (handle)", action: "Resize the rail or the dock; Shift for 32px", owner: "ResizeHandle" },
  { keys: "Home End Enter", action: "On a resize handle: minimum, maximum, reset", owner: "ResizeHandle" },
  { keys: "Enter / Shift+Enter", action: "Send a prompt / newline in the composer", owner: "ChatView" },
];
