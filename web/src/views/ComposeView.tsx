/**
 * COMPOSE: the manuscript, with generation attached to it.
 *
 * The document is the surface. Generating appends a segment — it does not open a chat turn —
 * and the appended segment takes its text and token span from the Reality the engine stored,
 * never from anything the browser invented.
 *
 * The Reality thread is still here, one toggle away, because a list of runs is a useful index
 * even when the manuscript is where the writing happens.
 */

import { useEffect, useMemo, useState } from "react";
import { useStore } from "../state/store";
import { useManuscript } from "../state/document";
import Manuscript from "../components/Manuscript";
import ChatView from "./ChatView";

export default function ComposeView() {
  const { state, actions, graph, branch } = useStore();
  const manuscript = useManuscript(state.conversationId);
  const [draft, setDraft] = useState("");
  const [thread, setThread] = useState(false);

  const lastId = useMemo(() => {
    const completed = graph
      .filter((node) => node.state === "completed")
      .sort((a, b) => a.turn_index - b.turn_index);
    return completed.length ? completed[completed.length - 1].id : null;
  }, [graph]);

  // A selection seeded from the document's selection bar arrives as text, and is sent as its
  // own prompt: `composerSeed` clears any pending parent when it seeds.
  const seedNonce = state.composerSeed?.nonce ?? 0;
  useEffect(() => {
    if (!state.composerSeed) return;
    setDraft(state.composerSeed.text);
  }, [seedNonce, state.composerSeed]);

  const canGenerate = Boolean(state.capabilities) && !state.busy && Boolean(draft.trim());

  const submit = async () => {
    if (!draft.trim() || !state.capabilities) return;
    const typed = draft;
    setDraft("");
    const parentId = state.pendingParentId ?? state.selectedId ?? lastId;
    const result = await branch({
      prompt: typed,
      parentId,
      relation: parentId ? "continuation" : "root",
      continueFromParent: parentId !== null,
    });
    if (result?.reality?.reality_id) {
      manuscript.appendGenerated(result.reality.reality_id);
    }
  };

  return (
    <div className="compose">
      <Manuscript manuscript={manuscript} />

      <div className="compose-prompt">
        <label className="mono compose-label" htmlFor="compose-input">
          {state.pendingParentId || state.selectedId ? "continue from the selected Reality" : "begin"}
        </label>
        <textarea
          id="compose-input"
          className="compose-input"
          value={draft}
          rows={2}
          placeholder="Write the next thing. Enter generates; Shift+Enter is a newline."
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void submit();
            }
          }}
        />
        <div className="compose-actions">
          <button
            type="button"
            className="primary"
            disabled={!canGenerate}
            onClick={() => void submit()}
          >
            {state.busy ? "generating…" : state.capabilities ? "generate" : "loading…"}
          </button>
          <button
            type="button"
            className="ghost"
            onClick={() => manuscript.appendUser(draft)}
            disabled={!draft.trim()}
            title="Keep this text in the document without generating from it"
          >
            keep as mine
          </button>
          <button
            type="button"
            className={`ghost ${thread ? "is-on" : ""}`}
            aria-pressed={thread}
            onClick={() => setThread((value) => !value)}
          >
            reality thread
          </button>
          <button
            type="button"
            className="ghost"
            onClick={() => actions.setMode("graph")}
          >
            open field
          </button>
        </div>
      </div>

      {thread ? <ChatView /> : null}
    </div>
  );
}
