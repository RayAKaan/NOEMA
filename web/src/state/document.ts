/**
 * The manuscript, as the client sees it.
 *
 * The server is the source of truth for authorship: a segment's `kind` and its `token_span`
 * are decided by `PATCH /api/documents/{id}`, never here. This module holds the fetch/save
 * plumbing and one pure predicate the interface leans on — whether a segment's characters are
 * still exactly the Reality's text, which is the only condition under which an exact
 * continuation can be offered from inside the manuscript.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  createDocument, getDocument, listDocuments, patchDocument,
} from "../lib/api";
import type { DocumentOp } from "../lib/api";
import type { DocumentSegment, ManuscriptDocument } from "../types/api";

export interface ManuscriptState {
  document: ManuscriptDocument | null;
  status: "idle" | "loading" | "ready" | "error";
  error: string | null;
  saving: boolean;
}

/**
 * A segment's text can be trusted as the Reality's own only when the server says it is
 * generated *and* the span covers the whole stored sequence. `exact_tokens` already encodes
 * that, so this is a thin, readable alias rather than a second rule.
 */
export function segmentIsExact(segment: DocumentSegment): boolean {
  return segment.kind === "generated" && segment.exact_tokens && segment.token_span !== null;
}

/** Why a segment cannot be used as a token checkpoint — shown verbatim in the interface. */
export function segmentLimitation(segment: DocumentSegment | null): string | null {
  if (!segment) return null;
  if (segment.kind === "user") {
    return "you wrote this: there are no model tokens behind it to continue from exactly";
  }
  if (segment.kind === "edited") {
    return "this was edited, so its characters are no longer the model's tokens";
  }
  if (!segment.token_span) return "this Reality stores no token span for its text";
  return null;
}

export function useManuscript(conversationId: string) {
  const [state, setState] = useState<ManuscriptState>({
    document: null, status: "idle", error: null, saving: false,
  });
  // One writer at a time: the server returns the whole document, so overlapping saves would
  // race and the later response would silently win. Ops are queued instead, and an op that
  // arrives before the document has loaded stays queued rather than being dropped: generation
  // can finish before the initial list/create round-trip does.
  const queue = useRef<DocumentOp[]>([]);
  const running = useRef(false);
  const documentIdRef = useRef<string | null>(null);
  const loadTokenRef = useRef(0);

  const drain = useCallback(async () => {
    const documentId = documentIdRef.current;
    if (!documentId || running.current) return;
    running.current = true;
    try {
      while (queue.current.length) {
        const op = queue.current[0];
        try {
          const updated = await patchDocument(documentId, op);
          queue.current.shift();
          if (documentIdRef.current !== documentId) return;
          setState((current) => ({
            ...current, document: updated, saving: queue.current.length > 0,
          }));
        } catch (error) {
          if (documentIdRef.current !== documentId) return;
          setState((current) => ({
            ...current,
            saving: false,
            error: error instanceof Error ? error.message : "the document could not be saved",
          }));
          return;
        }
      }
    } finally {
      running.current = false;
      if (documentIdRef.current === documentId) {
        setState((current) => ({ ...current, saving: queue.current.length > 0 }));
      }
    }
  }, []);

  useEffect(() => {
    queue.current = [];
    documentIdRef.current = null;
  }, [conversationId]);

  const load = useCallback(async () => {
    const token = ++loadTokenRef.current;
    documentIdRef.current = null;
    setState((current) => ({ ...current, status: "loading", error: null }));
    try {
      const listed = await listDocuments(conversationId);
      const first = listed.documents.find((entry) => !entry.unreadable && entry.document_id);
      const document = first
        ? await getDocument(first.document_id)
        : await createDocument(conversationId, "Manuscript");
      if (token !== loadTokenRef.current) return;
      documentIdRef.current = document.document_id;
      setState({ document, status: "ready", error: null, saving: false });
      void drain();
    } catch (error) {
      if (token !== loadTokenRef.current) return;
      setState({
        document: null,
        status: "error",
        error: error instanceof Error ? error.message : "the manuscript could not be opened",
        saving: false,
      });
    }
  }, [conversationId, drain]);

  useEffect(() => {
    void load();
  }, [load]);

  const apply = useCallback((op: DocumentOp) => {
    queue.current.push(op);
    setState((current) => ({ ...current, saving: true }));
    void drain();
  }, [drain]);

  const appendUser = useCallback((text: string) => apply({ op: "append", kind: "user", text }), [apply]);
  const appendGenerated = useCallback(
    (realityId: string) => apply({ op: "append", kind: "generated", reality_id: realityId }),
    [apply],
  );
  const editSegment = useCallback(
    (segmentId: string, text: string) => apply({ op: "edit", segment_id: segmentId, text }),
    [apply],
  );
  const removeSegment = useCallback(
    (segmentId: string) => apply({ op: "remove", segment_id: segmentId }), [apply],
  );
  const rename = useCallback((title: string) => apply({ op: "rename", title }), [apply]);

  return {
    ...state,
    reload: load,
    appendUser,
    appendGenerated,
    editSegment,
    removeSegment,
    rename,
  };
}
