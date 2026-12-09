/**
 * COMPOSE: the manuscript, with generation attached to it.
 */

import { useEffect, useMemo, useState } from "react";
import { useStore } from "../state/store";
import { useManuscript } from "../state/document";
import Manuscript from "../components/Manuscript";
import ChatView from "./ChatView";
import { useLayout } from "../state/layout";

export default function ComposeView() {
  const { state, actions, graph, branch } = useStore();
  const manuscript = useManuscript(state.conversationId);
  const { layout, narrow, toggleDock, toggleDockCollapsed } = useLayout();
  const draft = state.draft;
  const setDraft = actions.setDraft;
  const [thread, setThread] = useState(false);

  const lastId = useMemo(() => {
    const completed = graph
      .filter((node) => node.state === "completed")
      .sort((a, b) => a.turn_index - b.turn_index);
    return completed.length ? completed[completed.length - 1].id : null;
  }, [graph]);

  const seedNonce = state.composerSeed?.nonce ?? 0;
  useEffect(() => {
    if (!state.composerSeed) return;
    setDraft(state.composerSeed.text);
  }, [seedNonce, state.composerSeed, setDraft]);

  useEffect(() => {
    if (!state.pendingManuscriptAppend) return;
    manuscript.appendGenerated(state.pendingManuscriptAppend);
    actions.clearManuscriptAppend();
  }, [state.pendingManuscriptAppend, manuscript, actions]);

  const parentId = state.pendingParentId ?? state.selectedId ?? lastId;
  const hasParent = Boolean(parentId);
  const canGenerate = Boolean(state.capabilities) && !state.busy && Boolean(draft.trim());
  const isEmpty = (manuscript.document?.segments.length ?? 0) === 0;
  const planLabel =
    state.planStatus === "pricing"
      ? "Pricing the next run"
      : state.planStatus === "priced"
        ? "Plan priced — ready to execute"
        : state.planStatus === "executing"
          ? "Generating — no fake progress estimate"
          : state.planStatus === "done"
            ? "Generation complete"
            : state.busy
              ? "Working"
              : "Ready";

  const openAdvanced = () => {
    if (narrow) {
      if (!layout.dockOpen) toggleDock();
    } else if (layout.dockCollapsed) {
      toggleDockCollapsed();
    }
    window.setTimeout(() => {
      const summary = document.querySelector<HTMLElement>(".dock-group--settings > summary");
      if (summary) {
        const details = summary.closest("details");
        if (details && !details.open) summary.click();
        summary.scrollIntoView({ block: "center", behavior: "smooth" });
        summary.focus();
      }
    }, 0);
  };

  const submit = async () => {
    if (!draft.trim() || !state.capabilities) return;
    const typed = draft;
    setDraft("");
    const targetParent = state.pendingParentId ?? state.selectedId ?? lastId;
    const result = await branch({
      prompt: typed,
      parentId: targetParent,
      relation: targetParent ? state.pendingRelation : "root",
      continueFromParent: targetParent !== null,
    });
    if (result?.reality?.reality_id) {
      manuscript.appendGenerated(result.reality.reality_id);
    }
  };

  return (
    <div className={`compose${isEmpty ? " compose--empty" : ""}`}>
      <div className="compose-stage">
        <Manuscript manuscript={manuscript} />

        <div className="compose-prompt" aria-label="Generation composer">
          <div className="compose-prompt-head">
            <div className="compose-target">
              <label className="mono compose-label" htmlFor="compose-input">
                {hasParent ? "Continue from this passage" : "Begin this manuscript"}
              </label>
              <p className="compose-target-note mono-plain">
                {hasParent
                  ? `The next generation will continue from ${state.pendingRelation === "fork" ? "a branch of " : ""}the selected passage (${parentId!.slice(-8)}).`
                  : "Write an opening passage. The first generation becomes the root of this manuscript's genealogy."}
              </p>
            </div>
            <span className={`compose-status mono ${state.busy ? "is-busy" : ""}`} role="status" aria-live="polite">
              {planLabel}
            </span>
          </div>
          <textarea
            id="compose-input"
            className="compose-input"
            value={draft}
            rows={3}
            placeholder={hasParent ? "Write what should happen next..." : "Write an opening prompt..."}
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
              title={hasParent ? "Generate a continuation from the selected generation" : "Generate the first continuation"}
            >
              {state.busy ? "Generating…" : hasParent ? "Generate continuation" : "Generate"}
            </button>
            <button
              type="button"
              className="ghost"
              onClick={() => manuscript.appendUser(draft)}
              disabled={!draft.trim()}
              title="Add this text to the manuscript without generating from it"
            >
              Add as text
            </button>
            <button
              type="button"
              className="ghost"
              disabled={!hasParent}
              onClick={() => {
                if (parentId) actions.setParent(parentId, "fork");
              }}
              title="Make the next generation branch from the selected generation"
            >
              {state.pendingRelation === "fork" ? "Branch selected" : "Branch alternative"}
            </button>
            <button
              type="button"
              className={`ghost ${thread ? "is-on" : ""}`}
              aria-pressed={thread}
              onClick={() => setThread((value) => !value)}
            >
              Reality thread
            </button>
            <button
              type="button"
              className="ghost"
              disabled={!hasParent}
              onClick={() => {
                if (parentId) actions.setParent(parentId);
                actions.setMode("explore");
              }}
              title="Open this generation's alternatives in the genealogy"
            >
              Open genealogy
            </button>
            <button type="button" className="ghost" onClick={openAdvanced}>
              Advanced settings
            </button>
          </div>
          <p className="compose-hint mono-plain">
            Enter generates. Shift+Enter adds a line. Generated text is recorded from the model/runtime; your text is marked as yours.
          </p>
        </div>
      </div>

      {thread ? <ChatView /> : null}
    </div>
  );
}
