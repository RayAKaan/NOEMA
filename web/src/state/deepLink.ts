/**
 * The deep-link state machine. Source: rev3 §16 (five states, sixteen transitions).
 *
 * Why a table instead of a pile of `if`s: the v2 plan contained two rules that could not both
 * hold — "keep showing the previous conversation" and "the URL and the render never disagree".
 * Enumerating the states and the transitions *between* them is what forces a fifth state
 * (`UNRESOLVED`) to exist, so the contradiction cannot come back.
 *
 * This module is pure: no React, no DOM, no fetch. `apply()` takes the current snapshot and
 * one event and returns the next snapshot plus the side effects the caller must perform. That
 * makes the whole machine testable in isolation, and makes "what should happen when the user
 * deep-links a hidden conversation" a question with exactly one answer in the codebase.
 */

export type LinkState =
  /** The conversation in the URL is loaded and visible. */
  | "RESOLVED"
  /** The conversation exists but the user hid it. It is shown, with the hidden notice. */
  | "HIDDEN"
  /** The URL names a conversation the store has never seen, and no data is lost by saying so. */
  | "UNRESOLVED"
  /** No conversation is named: a fresh session, before the first generation. */
  | "EMPTY_NEW"
  /** The backend could not be reached. The URL is kept; nothing is invented. */
  | "OFFLINE";

export type LinkEvent =
  | { type: "BOOT"; hash: string; storedId: string | null }
  | { type: "HASH_CHANGED"; hash: string }
  | { type: "LOADED"; conversationId: string; hidden: boolean; count: number }
  | { type: "NOT_FOUND"; conversationId: string }
  | { type: "FORBIDDEN_ERROR"; conversationId: string }
  | { type: "NETWORK_ERROR" }
  | { type: "SELECT"; conversationId: string }
  | { type: "NEW_CONVERSATION" }
  | { type: "HIDE" }
  | { type: "UNHIDE" }
  | { type: "DELETED_LAST_TURN" }
  | { type: "RETRY_LOADED" }
  | { type: "STORE_NOT_READY" }
  | { type: "DISMISS_OFFLINE" }
  | { type: "BACK" }
  | { type: "FORWARD" }
  | { type: "RESET" };

export interface LinkSnapshot {
  state: LinkState;
  /** The conversation the URL names, if any. `null` means "no conversation". */
  conversationId: string | null;
  /** Where the URL came from, for the audit trail the UI shows in dev builds. */
  origin: "hash" | "storage" | "none";
  /** A one-line explanation rendered next to the notice, never invented at render time. */
  reason: string;
}

/** Side effects the caller must perform. The machine decides; the caller acts. */
export type LinkEffect =
  | { kind: "load"; conversationId: string }
  | { kind: "writeHash"; conversationId: string | null }
  | { kind: "writeStorage"; conversationId: string | null }
  | { kind: "replaceHash"; conversationId: string | null };

export interface LinkResult {
  snapshot: LinkSnapshot;
  effects: LinkEffect[];
}

const HASH_PREFIX = "#/c/";

/** Parse `#/c/<id>`. Anything else is "no conversation", never a guess. */
export function parseHash(hash: string): string | null {
  if (!hash.startsWith(HASH_PREFIX)) return null;
  const id = hash.slice(HASH_PREFIX.length).trim();
  return id.length > 0 && id.length <= 200 ? id : null;
}

export function hashFor(conversationId: string | null): string {
  return conversationId ? `${HASH_PREFIX}${conversationId}` : "";
}

export const INITIAL: LinkSnapshot = {
  state: "EMPTY_NEW",
  conversationId: null,
  origin: "none",
  reason: "",
};

/**
 * One event, one snapshot. Unknown (state, event) pairs are *ignored* rather than throwing:
 * a browser can deliver a `HASH_CHANGED` while an `OFFLINE` banner is up, and turning that
 * into an exception would break navigation to report a condition the user can already see.
 */
export function apply(snapshot: LinkSnapshot, event: LinkEvent): LinkResult {
  const stay = (patch: Partial<LinkSnapshot> = {}, effects: LinkEffect[] = []): LinkResult => ({
    snapshot: { ...snapshot, ...patch },
    effects,
  });

  switch (event.type) {
    // ---- 1. boot: hash wins over storage, storage wins over nothing ---------
    case "BOOT": {
      const fromHash = parseHash(event.hash);
      if (fromHash) {
        return {
          snapshot: { state: "UNRESOLVED", conversationId: fromHash, origin: "hash", reason: "" },
          effects: [{ kind: "load", conversationId: fromHash }],
        };
      }
      if (event.storedId) {
        return {
          snapshot: {
            state: "UNRESOLVED",
            conversationId: event.storedId,
            origin: "storage",
            reason: "restored from the last session",
          },
          // A restored session *replaces* the URL: the address bar must name what is shown.
          effects: [
            { kind: "load", conversationId: event.storedId },
            { kind: "replaceHash", conversationId: event.storedId },
          ],
        };
      }
      return { snapshot: { ...INITIAL }, effects: [] };
    }

    // ---- 2. the user (or Back/Forward) changed the URL ----------------------
    case "HASH_CHANGED": {
      const id = parseHash(event.hash);
      if (id === null) {
        // Back to the root: a new, empty conversation. Nothing is deleted.
        return {
          snapshot: { state: "EMPTY_NEW", conversationId: null, origin: "hash", reason: "" },
          effects: [{ kind: "writeStorage", conversationId: null }],
        };
      }
      if (id === snapshot.conversationId && snapshot.state !== "OFFLINE") {
        return stay(); // same conversation, already loaded
      }
      return {
        snapshot: { state: "UNRESOLVED", conversationId: id, origin: "hash", reason: "" },
        effects: [{ kind: "load", conversationId: id }],
      };
    }

    // ---- 3. the load succeeded --------------------------------------------
    case "LOADED": {
      if (event.conversationId !== snapshot.conversationId) {
        // A late response for a conversation the user has already left. Dropping it is the
        // whole reason each load carries its id.
        return stay();
      }
      if (event.count === 0) {
        return {
          snapshot: {
            state: "EMPTY_NEW",
            conversationId: event.conversationId,
            // The id came from the address bar or from storage, and it *did* resolve, so the
            // origin is preserved: it is what decides whether a later NOT_FOUND is an error.
            origin: snapshot.origin,
            reason: "this conversation exists but has no turns yet",
          },
          effects: [{ kind: "writeStorage", conversationId: event.conversationId }],
        };
      }
      return {
        snapshot: {
          state: event.hidden ? "HIDDEN" : "RESOLVED",
          conversationId: event.conversationId,
          origin: snapshot.origin,
          reason: event.hidden ? "this conversation is hidden" : "",
        },
        effects: [
          { kind: "writeStorage", conversationId: event.conversationId },
          { kind: "writeHash", conversationId: event.conversationId },
        ],
      };
    }

    case "NOT_FOUND": {
      if (event.conversationId !== snapshot.conversationId) return stay();
      if (snapshot.origin === "storage") {
        // The id came from the last session, not from the user. A session that loaded, showed
        // the composer and was closed leaves a draft id behind that was never generated into;
        // booting with it is not an error and reporting "no conversation with id c_…" would
        // greet a first-time user with a fault they cannot have caused.
        return stay({
          state: "EMPTY_NEW",
          conversationId: null,
          origin: "none",
          reason: "",
        });
      }
      return stay({
        state: "UNRESOLVED",
        reason: `no conversation with id ${event.conversationId}`,
      });
    }

    case "FORBIDDEN_ERROR": {
      // A 503 from a read-only store is not "missing": say which it is.
      if (event.conversationId !== snapshot.conversationId) return stay();
      return stay({
        state: "OFFLINE",
        reason: "the store is not ready; the conversation could not be read",
      });
    }

    case "NETWORK_ERROR":
      return stay({ state: "OFFLINE", reason: "the backend could not be reached" });

    case "DISMISS_OFFLINE":
      return stay({ state: snapshot.conversationId ? "UNRESOLVED" : "EMPTY_NEW", reason: "" });

    // ---- 4. selection and creation ----------------------------------------
    case "SELECT":
      if (event.conversationId === snapshot.conversationId) return stay();
      return {
        snapshot: {
          state: "UNRESOLVED",
          conversationId: event.conversationId,
          origin: "hash",
          reason: "",
        },
        effects: [
          { kind: "writeHash", conversationId: event.conversationId },
          { kind: "load", conversationId: event.conversationId },
        ],
      };

    case "NEW_CONVERSATION":
      return {
        snapshot: { state: "EMPTY_NEW", conversationId: null, origin: "none", reason: "" },
        effects: [
          { kind: "writeHash", conversationId: null },
          { kind: "writeStorage", conversationId: null },
        ],
      };

    // ---- 5. mutations that change what the URL should say ------------------
    case "HIDE":
      return stay({ state: "HIDDEN", reason: "this conversation is hidden" });

    case "UNHIDE":
      return stay({ state: "RESOLVED", reason: "" });

    case "DELETED_LAST_TURN":
      return stay({ state: "EMPTY_NEW", reason: "this conversation has no turns" });

    case "RETRY_LOADED":
      // A retry added a turn to the conversation currently shown: it is visible again.
      return stay({ state: "RESOLVED", reason: "" });

    case "STORE_NOT_READY":
      return stay({ state: "OFFLINE", reason: "the store is open read-only" });

    // ---- 6. history navigation --------------------------------------------
    case "BACK":
    case "FORWARD":
      // The browser owns history; the machine only waits for the resulting HASH_CHANGED.
      return stay();

    case "RESET":
      return { snapshot: { ...INITIAL }, effects: [] };

    default: {
      const unreachable: never = event;
      return unreachable;
    }
  }
}

/** The notice text for each state, in one place so two components cannot phrase it differently. */
export function noticeFor(snapshot: LinkSnapshot): string {
  switch (snapshot.state) {
    case "RESOLVED":
      return "";
    case "HIDDEN":
      return "This conversation is hidden. It is still here, and hiding it deleted nothing.";
    case "UNRESOLVED":
      return snapshot.reason || "That conversation could not be found.";
    case "EMPTY_NEW":
      return snapshot.reason || "";
    case "OFFLINE":
      return snapshot.reason || "The backend could not be reached.";
    default:
      return "";
  }
}
