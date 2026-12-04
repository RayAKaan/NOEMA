/**
 * Selection provenance hook.
 *
 * A highlight in the document is text. A token checkpoint is a position in a sequence the
 * server owns. This hook finds out which one the user is holding, by asking the server, and it
 * never answers that question locally.
 *
 * Two details that are easy to get wrong:
 *
 * * **Offsets are measured inside one element.** The Reality body carries
 *   `data-select-source` only when it is rendering that Reality's stored string; a highlight
 *   that spans the body and the card footer would produce offsets that mean nothing, so a
 *   selection crossing out of the source is discarded rather than truncated.
 * * **Answers are matched, not merely assigned.** A slow response for an old highlight must
 *   not overwrite the bar for a new one, so each request carries a sequence number and stale
 *   responses are dropped.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { classifySelection } from "../lib/api";
import type { SelectionVerdict } from "../types/api";

export interface PendingSelection {
  realityId: string;
  start: number;
  end: number;
  text: string;
  x: number;
  y: number;
  phase: "classifying" | "ready" | "error";
  verdict: SelectionVerdict | null;
  error: string | null;
}

interface Located {
  realityId: string;
  start: number;
  end: number;
  text: string;
  x: number;
  y: number;
}

function elementOf(node: Node | null): Element | null {
  if (!node) return null;
  return node.nodeType === Node.ELEMENT_NODE ? (node as Element) : node.parentElement;
}

/** Character offsets of a range inside one element, or null if the range leaves it. */
function locate(selection: Selection): Located | null {
  if (selection.rangeCount === 0 || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  if (!range.toString().trim()) return null;

  const source = elementOf(range.commonAncestorContainer)?.closest("[data-select-source]");
  if (!source) return null;
  if (!source.contains(range.startContainer) || !source.contains(range.endContainer)) return null;
  const realityId = source.getAttribute("data-select-source");
  if (!realityId) return null;

  const prefix = document.createRange();
  prefix.selectNodeContents(source);
  prefix.setEnd(range.startContainer, range.startOffset);
  const start = prefix.toString().length;
  const text = range.toString();
  const rect = range.getBoundingClientRect();
  return {
    realityId,
    start,
    end: start + text.length,
    text,
    x: rect.left + rect.width / 2,
    y: rect.top,
  };
}

export function useSelectionProvenance(enabled = true) {
  const [selection, setSelection] = useState<PendingSelection | null>(null);
  const sequence = useRef(0);

  const dismiss = useCallback(() => {
    sequence.current += 1;
    setSelection(null);
  }, []);

  useEffect(() => {
    if (!enabled) return;

    let timer: number | undefined;

    const check = () => {
      const current = window.getSelection();
      const located = current ? locate(current) : null;
      if (!located) {
        setSelection(null);
        return;
      }
      const ticket = ++sequence.current;
      setSelection({ ...located, phase: "classifying", verdict: null, error: null });
      void classifySelection(located.realityId, {
        start: located.start,
        end: located.end,
        text: located.text,
      })
        .then((verdict) => {
          if (ticket !== sequence.current) return; // a newer highlight owns the bar
          setSelection({ ...located, phase: "ready", verdict, error: null });
        })
        .catch((error: unknown) => {
          if (ticket !== sequence.current) return;
          setSelection({
            ...located,
            phase: "error",
            verdict: null,
            error: error instanceof Error ? error.message : "the server did not answer",
          });
        });
    };

    const schedule = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(check, 120);
    };

    document.addEventListener("mouseup", schedule);
    document.addEventListener("keyup", schedule);
    // A scroll or resize moves the anchor out from under the bar; dismissing is honest.
    window.addEventListener("scroll", dismiss, true);
    window.addEventListener("resize", dismiss);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("mouseup", schedule);
      document.removeEventListener("keyup", schedule);
      window.removeEventListener("scroll", dismiss, true);
      window.removeEventListener("resize", dismiss);
    };
  }, [enabled, dismiss]);

  return { selection, dismiss };
}
