/**
 * Chat: the familiar surface, and the easiest way to use NOEMA.
 *
 * Behaviour that matters and is easy to get wrong:
 *
 * * **Both operations name the parent; the server supplies the tokens.** Since Phase 1.2 the
 *   client sends `continue_from_parent` + the parent's reality id + only the text the user
 *   typed. The server appends that text to the parent's *stored* token ids, so the run happens
 *   on the exact sequence the cache was built from even when generated text does not
 *   re-tokenise to it (it often does not: a trailing newline is the classic case, and it used
 *   to cost a full prefill). The client never reconstructs a prefix.
 *
 * * **A fork is the same mechanism with a different label.** Phase 1.6.1 removed the old
 *   fork path, which rebuilt `parent prompt + parent output + new text` in the browser from
 *   text held in `sessionStorage`. That reconstruction was lossy, it was unavailable for any
 *   Reality created in an earlier session (so the fork button was permanently disabled), and
 *   it asked the server to re-tokenise exactly the prefix Phase 1.2 exists to avoid
 *   re-tokenising. A fork now sends the new text with `continue_from_parent`, and the
 *   *relation* is what distinguishes it from a continuation: `continuation` when the user kept
 *   the conversation going, `fork` when they deliberately branched.
 * * **A failed request never renders a branch.** The card list is drawn from the backend graph,
 *   which only contains Realities that were actually stored.
 * * **Simulated is visible per card**, not only in the header badge.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useStore } from "../state/store";
import { useBranchStream } from "../state/useBranchStream";
import type { BranchPayload } from "../types/api";
import RealityCard from "../components/RealityCard";
import { IconArrow } from "../components/icons";

export default function ChatView() {
  const { state, actions, graph, branch, loadDetails, buildConfig } = useStore();
  const [prompt, setPrompt] = useState("");
  const [continuation, setContinuation] = useState(true);
  const [streamMode, setStreamMode] = useState(false);
  const stream = useBranchStream((realityId) => {
    if (!realityId) return;
    // A streamed run is a real Reality: refetch it from the store rather than trusting
    // the frame, then refresh the graph so it appears as a card.
    actions.refresh();
    actions.select(realityId);
    void loadDetails(realityId, { force: true });
  });
  const threadRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const ordered = useMemo(
    () => [...graph].sort((a, b) => a.turn_index - b.turn_index || a.id.localeCompare(b.id)),
    [graph],
  );

  const parentId = state.pendingParentId
    || (continuation && ordered.length ? ordered[ordered.length - 1].id : null);

  useEffect(() => {
    threadRef.current?.scrollTo({ top: threadRef.current.scrollHeight, behavior: "smooth" });
  }, [ordered.length]);

  // A seed from the selection bar is text, and it is sent as its own prompt: the reducer drops
  // any pending parent when it seeds, so this cannot silently become a continuation of a
  // Reality whose token history the text did not come from.
  const seedNonce = state.composerSeed?.nonce ?? 0;
  useEffect(() => {
    if (!state.composerSeed) return;
    setPrompt(state.composerSeed.text);
    textareaRef.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the nonce, not the text
  }, [seedNonce]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(200, el.scrollHeight)}px`;
  }, [prompt]);

  // An explicit fork (`pendingParentId`, set by "Fork from here") is a new prompt from a
  // parent. A continuation is the toggle or simply the newest card. Both are token-continued:
  // the server resolves the parent's stored ids and appends the typed text, so neither needs
  // the parent's document, its text, or anything the browser remembered from an earlier turn.
  const isFork = Boolean(state.pendingParentId) && parentId !== null;

  const submit = async () => {
    // `prompt.trim()` decides whether there is anything to send; `prompt` is what is sent.
    //
    // Trimming the payload was invisible while the client sent an accumulated prompt - the
    // leading space was somewhere in the middle. Now the typed text *is* the appended
    // sequence, so trimming it changes tokenisation (" of the harbour rang" and "of the
    // harbour rang" are different tokens). The user's whitespace is part of the request.
    if (!prompt.trim()) return;
    const typed = prompt;
    setPrompt("");
    // Streaming path (Phase 1.9): same request, same server semantics, but the run is
    // observable and cancellable. The default path below is unchanged.
    if (streamMode) {
      const payload: BranchPayload = {
        conversation_id: state.conversationId,
        prompt: typed,
        config: buildConfig(),
        max_new_tokens: state.config.maxNewTokens,
        parent_reality_id: parentId,
        relation: parentId === null ? "root" : isFork ? "fork" : "continuation",
        guardrail_threshold: state.config.guardrail,
        with_guardrail: true,
        continue_from_parent: parentId !== null,
      };
      stream.start(payload);
      actions.setParent(null);
      setContinuation(true);
      return;
    }
    const result = await branch({
      prompt: typed,
      parentId,
      // The relation records what the user did, not how the sequence is built: both operations
      // continue from the parent's exact ids, and only the label differs.
      relation: parentId === null ? "root" : isFork ? "fork" : "continuation",
      continueFromParent: parentId !== null,
    });
    if (result) {
      setContinuation(true);
      actions.setParent(null);
    }
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  const empty = ordered.length === 0;

  return (
    <div className="chat">
      <div className="chat-thread scroll" ref={threadRef}>
        {empty && (
          <div className="chat-empty">
            <p className="mono">No Realities yet</p>
            <h2 className="chat-empty-title">Begin with an idea.</h2>
            <p className="mono-plain chat-empty-body">
              Every generation becomes a Reality you can inspect, compare and branch from.
              {state.capabilities?.simulated
                ? " This build runs the deterministic stub adapter, so the text is not a language model's output."
                : ""}
            </p>
          </div>
        )}

        {ordered.map((node) => (
          <RealityCard
            key={node.id}
            node={node}
            isSelected={node.id === state.selectedId}
            onSelect={actions.select}
            onFork={(id) => {
              actions.setParent(id);
              actions.select(id);
              textareaRef.current?.focus();
            }}
            onInspect={(id) => {
              actions.select(id);
              actions.setMode("explore");
            }}
            onRetry={(id) => loadDetails(id, { force: true })}
          />
        ))}
      </div>

      <div className="composer-wrap">
        <div className="composer-streambar">
          <label className="toggle mono">
            <input
              type="checkbox"
              checked={streamMode}
              onChange={(event) => setStreamMode(event.target.checked)}
            />
            show progress and allow stop
          </label>
          {streamMode ? (
            <p className="genbar-tokens mono-plain">
              lifecycle events only — this engine returns a finished Reality, it does not stream tokens.
              The stop button is honoured at the next boundary and reported twice.
            </p>
          ) : null}
          {stream.status !== "idle" ? (
            <div className="composer-streamstate mono" data-status={stream.status}>
              {stream.status}
              {stream.busy ? (
                <button type="button" className="link" onClick={stream.cancel}>
                  stop
                </button>
              ) : (
                <button type="button" className="link" onClick={stream.reset}>
                  clear
                </button>
              )}
            </div>
          ) : null}
        </div>
        {state.pendingParentId && (
          <div className="composer-context mono">
            <span>
              branching from <b>{state.pendingParentId}</b>
            </span>
            <button type="button" className="link" onClick={() => actions.setParent(null)}>
              cancel
            </button>
          </div>
        )}

        <div className="composer">
          <textarea
            ref={textareaRef}
            value={prompt}
            rows={1}
            placeholder={
              empty ? "Write something, then bend it." : "Continue, or branch with a new prompt."
            }
            aria-label="Prompt"
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={onKeyDown}
            disabled={state.busy || state.connection === "offline"}
          />
          <div className="composer-foot">
            <div className="composer-opts">
              {ordered.length > 0 && !state.pendingParentId && (
                <label className="toggle mono">
                  <input
                    type="checkbox"
                    checked={continuation}
                    onChange={(event) => setContinuation(event.target.checked)}
                  />
                  continue conversation
                </label>
              )}
              <span className="chip">
                {state.config.alpha > 0
                  ? `α ${state.config.alpha.toFixed(2)} · L${state.config.layer}`
                  : "baseline α 0"}
              </span>
              {!isFork && parentId && (
                <span
                  className="chip"
                  title="The server will append your text to the parent's stored token ids. Nothing is re-tokenised from accumulated text."
                >
                  exact token continuation
                </span>
              )}
              {isFork && (
                <span
                  className="chip"
                  title="A fork continues from the parent's stored token ids as a different branch. The prefix comes from the server's record, never from text rebuilt in the browser."
                >
                  fork · exact prefix
                </span>
              )}
            </div>
            <button
              type="button"
              className="primary"
              onClick={submit}
              disabled={!prompt.trim() || state.busy || state.connection === "offline"}
            >
              {state.busy ? "…" : "Generate"}
              {!state.busy && <IconArrow width="14" height="14" />}
            </button>
          </div>
        </div>
        <p className="composer-note mono-plain">
          Priced before it runs: the compiler's decision appears above the thread, and a refusal
          is shown instead of an output.
        </p>
      </div>
    </div>
  );
}
