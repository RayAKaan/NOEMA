/**
 * Binds the deep-link state machine to the real application lifecycle.
 *
 * Source: rev3 §16 (five states, sixteen transitions), D-4.
 *
 * Design decisions worth knowing:
 *
 * 1. **The machine decides, this hook acts.** `apply()` is pure and returns typed effects; the
 *    hook performs them. That split is what lets the machine be reasoned about (and tested)
 *    without a DOM, and it is why "what happens on Back" has exactly one answer.
 * 2. **A load is confirmed before the application changes.** `openConversation` is called only
 *    after `GET /api/conversations/{id}` has answered — so a 404, a 503 from a read-only store
 *    or a dead backend leaves the conversation the user is reading exactly where it is. A
 *    failed navigation must never look like an empty conversation.
 * 3. **Every load carries a token.** A response for an id the user has already navigated away
 *    from is dropped rather than applied, which is what stops a slow request from silently
 *    replacing a newer selection.
 * 4. **The URL is written, not inferred.** A successful load writes `#/c/<id>` with
 *    `history.replaceState` when the id came from sessionStorage (no new history entry for a
 *    restore) and assignment when the user navigated to it (so Back works).
 * 5. **sessionStorage is owned by the store, not by this hook.** The store already persists
 *    `conversationId` on change; writing it twice would mean two writers and one truth. The
 *    machine's `writeStorage` effect is therefore deliberately a no-op here.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, getConversation } from "../lib/api";
import { apply, hashFor, INITIAL, type LinkEffect, type LinkEvent, type LinkSnapshot } from "./deepLink";
import { useStore } from "./store";

const SESSION_KEY = "noema.session.v1";

function storedConversationId(): string | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { conversationId?: unknown };
    return typeof parsed.conversationId === "string" && parsed.conversationId.length > 0
      ? parsed.conversationId
      : null;
  } catch {
    return null; // private mode, corrupt JSON: not having a stored id is a valid state
  }
}

function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

export interface DeepLink {
  snapshot: LinkSnapshot;
  /** True while a load is in flight; the UI can show a spinner instead of an empty page. */
  loading: boolean;
  /** Re-run the current load (the "try again" affordance for OFFLINE). */
  reload: () => void;
}

export function useDeepLink(): DeepLink {
  const { state, actions } = useStore();
  const [snapshot, setSnapshot] = useState<LinkSnapshot>(INITIAL);
  const [loading, setLoading] = useState(false);

  // The machine's current snapshot, readable from callbacks without re-subscribing them.
  const snapshotRef = useRef<LinkSnapshot>(INITIAL);
  // The store's current conversation, readable from callbacks without a stale closure.
  const conversationRef = useRef<string>(state.conversationId);
  conversationRef.current = state.conversationId;
  // Monotonic request counter: only the newest load may apply.
  const tokenRef = useRef(0);
  const startedRef = useRef(false);
  // Set below. A ref rather than a direct reference so `runEffect` can re-enter the machine
  // without a declaration-order dependency between the two callbacks.
  const pushRef = useRef<(event: LinkEvent) => void>(() => {});

  const runEffect = useCallback(
    (effect: LinkEffect) => {
      switch (effect.kind) {
        case "load": {
          const token = ++tokenRef.current;
          const { conversationId } = effect;
          setLoading(true);
          getConversation(conversationId)
            .then((detail) => {
              if (token !== tokenRef.current) return; // a newer navigation won
              if (conversationRef.current !== conversationId) {
                actions.openConversation(conversationId);
              }
              pushRef.current({ type: "LOADED", conversationId, hidden: detail.hidden, count: detail.reality_count });
            })
            .catch((error: unknown) => {
              if (token !== tokenRef.current) return;
              if (isNotFound(error)) {
                pushRef.current({ type: "NOT_FOUND", conversationId });
              } else {
                // A 503 (read-only store) and a dead backend are different states, and the
                // notice says which: "not ready" is not "missing".
                const status = error instanceof ApiError ? error.status : undefined;
                pushRef.current(
                  status === 503
                    ? { type: "FORBIDDEN_ERROR", conversationId }
                    : { type: "NETWORK_ERROR" },
                );
              }
            })
            .finally(() => {
              if (token === tokenRef.current) setLoading(false);
            });
          break;
        }
        case "writeHash": {
          const target = hashFor(effect.conversationId);
          if (window.location.hash !== target) {
            // Assigning pushes a history entry, so Back returns here.
            window.location.hash = target;
          }
          break;
        }
        case "replaceHash": {
          const target = hashFor(effect.conversationId);
          const url = `${window.location.pathname}${window.location.search}${target}`;
          window.history.replaceState(null, "", url);
          break;
        }
        case "writeStorage":
          // Deliberately nothing: the store already persists the conversation id on change.
          break;
        default:
          break;
      }
    },
    [actions],
  );

  /** Advance the machine and perform the effects it asks for. */
  const push = useCallback(
    (event: LinkEvent) => {
      const { snapshot: next, effects } = apply(snapshotRef.current, event);
      snapshotRef.current = next;
      setSnapshot(next);
      for (const effect of effects) runEffect(effect);
    },
    [runEffect],
  );
  pushRef.current = push;

  // ---- boot + hashchange ---------------------------------------------------
  useEffect(() => {
    if (startedRef.current) return; // StrictMode runs effects twice; boot is once
    startedRef.current = true;

    push({ type: "BOOT", hash: window.location.hash, storedId: storedConversationId() });

    const onHashChange = () => push({ type: "HASH_CHANGED", hash: window.location.hash });
    window.addEventListener("hashchange", onHashChange);
    window.addEventListener("popstate", onHashChange); // Back/Forward with a replaced entry
    return () => {
      window.removeEventListener("hashchange", onHashChange);
      window.removeEventListener("popstate", onHashChange);
    };
  }, [push]);

  const reload = useCallback(() => {
    const id = snapshotRef.current.conversationId;
    if (id) push({ type: "HASH_CHANGED", hash: hashFor(id) });
  }, [push]);

  return { snapshot, loading, reload };
}
