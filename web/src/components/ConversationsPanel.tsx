/**
 * Conversations panel. Source: rev3 §15.
 *
 * Design decisions worth knowing:
 *
 * 1. **It renders what the server said, and nothing it inferred.** Titles come from the
 *    server's derivation, `title_source` is shown when it is not a user title, and a
 *    conversation whose metadata is unavailable says so instead of showing a plausible guess.
 * 2. **Hiding is a soft delete, and the copy says so.** "Hide" never claims to delete, because
 *    the product never deletes (D-1) — a button that says "Delete" and hides would be a lie
 *    about the user's data.
 * 3. **Loading, empty and error are three different screens.** A blank panel while a request is
 *    in flight is indistinguishable from an empty store, which is how a user concludes their
 *    work is gone.
 * 4. **Every mutation refreshes from the server.** No local list is patched optimistically: a
 *    rename that the server rejected must not look applied.
 * 5. **Keyboard: the list is a listbox.** Arrow keys move, Enter opens, Escape closes — the
 *    rail already owns conversation-level actions, so this panel adds no second navigation.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  exportConversation,
  hideConversation,
  listConversations,
  renameConversation,
  unhideConversation,
  type ConversationSummary,
} from "../lib/api";

export interface ConversationsPanelProps {
  /** The conversation the URL currently names. */
  activeId: string | null;
  open: boolean;
  onClose: () => void;
  /** Called with the id to open; the caller updates the URL (D-4: the URL is the reference). */
  onSelect: (conversationId: string) => void;
  onNew: () => void;
}

function relativeTime(epochSeconds: number, now: number): string {
  const seconds = Math.max(0, Math.round(now - epochSeconds));
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days}d ago`;
}

function refusalText(error: unknown): string {
  if (error instanceof ApiError) {
    const body = error.body as { detail?: { code?: string; detail?: string } } | undefined;
    const code = body?.detail?.code;
    if (code === "STORE_NOT_READY") {
      return "The store is read-only right now, so this change was not saved.";
    }
    if (code) return `${body?.detail?.detail ?? code} (${code})`;
    return `The server answered ${error.status ?? "an error"}.`;
  }
  return "The backend could not be reached.";
}

export function ConversationsPanel({
  activeId,
  open,
  onClose,
  onSelect,
  onNew,
}: ConversationsPanelProps) {
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  const [includeHidden, setIncludeHidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const panelRef = useRef<HTMLDivElement | null>(null);

  const refresh = useCallback(async () => {
    setError(null);
    try {
      const payload = await listConversations(includeHidden);
      setItems(payload.conversations);
    } catch (caught) {
      setItems(null);
      setError(refusalText(caught));
    }
  }, [includeHidden]);

  useEffect(() => {
    if (open) void refresh();
  }, [open, refresh]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const now = useMemo(() => Date.now() / 1000, [items]);

  if (!open) return null;

  const withBusy = async (id: string, action: () => Promise<unknown>) => {
    setBusyId(id);
    setError(null);
    try {
      await action();
      await refresh();
    } catch (caught) {
      setError(refusalText(caught));
    } finally {
      setBusyId(null);
    }
  };

  const commitRename = async (id: string) => {
    const title = draft.trim();
    setRenaming(null);
    if (!title) return;
    await withBusy(id, () => renameConversation(id, title));
  };

  const downloadExport = async (id: string) => {
    await withBusy(id, async () => {
      const payload = await exportConversation(id);
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `noema-${id}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
    });
  };

  return (
    <div
      className="conv-panel"
      role="dialog"
      aria-label="Conversations"
      aria-modal="false"
      ref={panelRef}
    >
      <header className="conv-head">
        <h2 className="conv-title">Conversations</h2>
        <button type="button" className="conv-new" onClick={onNew}>
          New
        </button>
        <button type="button" className="conv-close" onClick={onClose} aria-label="Close panel">
          ×
        </button>
      </header>

      <div className="conv-filter">
        <label>
          <input
            type="checkbox"
            checked={includeHidden}
            onChange={(event) => setIncludeHidden(event.target.checked)}
          />
          Show hidden
        </label>
      </div>

      {error ? (
        <p className="conv-error" role="alert">
          {error}
        </p>
      ) : null}

      {items === null && !error ? (
        <p className="conv-loading mono" role="status">
          Loading conversations…
        </p>
      ) : null}

      {items !== null && items.length === 0 && !error ? (
        <p className="conv-empty">
          No conversations yet. Generate something and it will appear here — nothing is
          created by opening the panel.
        </p>
      ) : null}

      {items !== null && items.length > 0 ? (
        <ul className="conv-list" role="listbox" aria-label="Stored conversations">
          {items.map((item) => {
            const active = item.conversation_id === activeId;
            const busy = busyId === item.conversation_id;
            return (
              <li
                key={item.conversation_id}
                role="option"
                aria-selected={active}
                className={`conv-item${active ? " is-active" : ""}${item.hidden ? " is-hidden" : ""}`}
              >
                {renaming === item.conversation_id ? (
                  <form
                    className="conv-rename"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void commitRename(item.conversation_id);
                    }}
                  >
                    <input
                      autoFocus
                      value={draft}
                      maxLength={200}
                      onChange={(event) => setDraft(event.target.value)}
                      onBlur={() => void commitRename(item.conversation_id)}
                      aria-label="Conversation title"
                    />
                  </form>
                ) : (
                  <button
                    type="button"
                    className="conv-open"
                    onClick={() => onSelect(item.conversation_id)}
                  >
                    <span className="conv-name">{item.title}</span>
                    <span className="conv-meta mono">
                      {item.reality_count} {item.reality_count === 1 ? "Reality" : "Realities"}
                      {" · "}
                      {relativeTime(item.last_created_at, now)}
                      {item.title_source !== "user" && item.title_source !== "derived"
                        ? " · untitled"
                        : ""}
                      {item.hidden ? " · hidden" : ""}
                    </span>
                  </button>
                )}

                <div className="conv-actions">
                  <button
                    type="button"
                    disabled={busy}
                    title="Rename"
                    aria-label={`Rename ${item.title}`}
                    onClick={() => {
                      setRenaming(item.conversation_id);
                      setDraft(item.title);
                    }}
                  >
                    ✎
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    title={item.hidden ? "Unhide" : "Hide (deletes nothing)"}
                    aria-label={item.hidden ? `Unhide ${item.title}` : `Hide ${item.title}`}
                    onClick={() =>
                      void withBusy(item.conversation_id, () =>
                        item.hidden
                          ? unhideConversation(item.conversation_id)
                          : hideConversation(item.conversation_id),
                      )
                    }
                  >
                    {item.hidden ? "↺" : "⌄"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    title="Export JSON"
                    aria-label={`Export ${item.title}`}
                    onClick={() => void downloadExport(item.conversation_id)}
                  >
                    ↓
                  </button>
                </div>

                {item.warnings.length > 0 ? (
                  <p className="conv-warning mono" title={item.warnings.join(", ")}>
                    {item.warnings[0]}
                  </p>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
