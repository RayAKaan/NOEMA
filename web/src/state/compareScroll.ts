/**
 * Scroll position mapping for the two-pane comparison.
 *
 * The two outputs are usually different lengths, so "synchronised" cannot mean "the same
 * pixel". It means the same *fraction*: at 40% of the left output you are at 40% of the right
 * one, which is what a reader wants when comparing two continuations that diverge early.
 *
 * Pure and separately testable, because the interesting cases are the degenerate ones — a pane
 * with no overflow, a pane that is shorter than its viewport, a value out of range after a
 * resize — and none of them need a browser to check.
 */

export function maxScrollTop(element: { scrollHeight: number; clientHeight: number }): number {
  return Math.max(0, element.scrollHeight - element.clientHeight);
}

export function syncTargetTop(
  sourceTop: number,
  sourceMax: number,
  targetMax: number,
): number {
  if (!(sourceMax > 0) || !(targetMax > 0)) return 0;
  const ratio = Math.min(1, Math.max(0, sourceTop / sourceMax));
  return Math.round(ratio * targetMax);
}
