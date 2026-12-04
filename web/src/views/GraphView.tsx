/**
 * Graph: the immersive workspace.
 *
 * The six styles are presented as interpretations of one graph, and each one states what it
 * encodes. That sentence is checked against `layout.js`: if a style claims to encode depth,
 * its layout maths really does place nodes by depth.
 *
 * Selecting a node never leaves this view and never resets the style, which is the state rule
 * from §9 in practice.
 */

import { useEffect, useState } from "react";
import { useStore } from "../state/store";
import { isTypingTarget } from "../components/Shell";
import GraphCanvas from "../graph/GraphCanvas";
import { GRAPH_STYLES, styleMeta } from "../graph/styles";
import GraphFilters from "../components/GraphFilters";

export default function GraphView() {
  const { state, actions, graph, selectedNode } = useStore();
  const meta = styleMeta(state.graphStyle);
  // `null` means unfiltered. The set comes from the server, so the canvas cannot show a
  // different graph from the one the filter strip counted.
  const [visible, setVisible] = useState<Set<string> | null>(null);
  const shown = visible ? graph.filter((node) => visible.has(node.id)) : graph;

  // `Shift`+1..6 selects a style *while Graph is the active mode*. The shell owns the plain
  // digits for workspace switching — including from inside Graph, which it did not before
  // Phase 1.6.1. A modifier is used rather than mode-dependent overloading because two window
  // listeners cannot arbitrate with stopPropagation (they are siblings on the same target),
  // and because "the same key means two things depending on where you are" is exactly how a
  // keyboard user gets stuck in a mode.
  //
  // The capture phase is kept so a press that lands on the canvas is handled before anything
  // can act on it, and the typing guard is shared with the shell so neither can fire while a
  // prompt or a slider has focus.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey || !event.shiftKey) return;
      if (isTypingTarget(event.target)) return;
      const index = Number(event.key) - 1;
      if (Number.isInteger(index) && index >= 0 && index < GRAPH_STYLES.length) {
        event.preventDefault();
        event.stopPropagation();
        actions.setStyle(GRAPH_STYLES[index].id);
      }
    };
    window.addEventListener("keydown", onKey, { capture: true });
    return () => window.removeEventListener("keydown", onKey, { capture: true });
  }, [actions]);

  return (
    <div className="graphview">
      <header className="graphview-bar">
        <div className="graphview-intro">
          <span className="mono">Visual language</span>
          <p className="mono-plain graphview-sub">
            One graph, six interpretations. The data does not change between them.
          </p>
        </div>
        <div className="style-picker" role="group" aria-label="Graph visual language">
          {GRAPH_STYLES.map((style, index) => (
            <button
              key={style.id}
              type="button"
              className={`style-btn ${state.graphStyle === style.id ? "is-on" : ""}`}
              aria-pressed={state.graphStyle === style.id}
              onClick={() => actions.setStyle(style.id)}
              title={`${style.label} (Shift+${index + 1}) — ${style.encodes}`}
            >
              <span className="style-sym" aria-hidden="true">{style.symbol}</span>
              <span className="style-name mono">{style.label}</span>
              <span className="style-key mono">⇧{index + 1}</span>
            </button>
          ))}
        </div>
      </header>

      <div className="graphview-body">
        <div className="graphview-stage">
          <GraphFilters
            conversationId={state.conversationId}
            onView={setVisible}
            onSelect={actions.select}
          />
          <GraphCanvas
            nodes={shown}
            style={state.graphStyle}
            selectedId={state.selectedId}
            onSelect={actions.select}
            onOpen={actions.select}
          />
          <footer className="graphview-foot">
            <div>
              <strong className="graphview-style-name">{meta.label}</strong>
              <span className="mono-plain graphview-style-encodes">encodes {meta.encodes}</span>
            </div>
            <p className="mono-plain graphview-style-desc">{meta.description}</p>
            <div className="graphview-keys mono">
              <span>↑↓←→ select</span>
              <span>+/− zoom</span>
              <span>0 fit</span>
              <span>F centre</span>
              <span>enter open</span>
              <span>shift+1–6 style</span>
              <span>1–4 workspace</span>
            </div>
          </footer>
        </div>

        <aside className="graphview-side">
          {/* Named so the selection panel is reachable as a landmark, and so it is testable by
              role rather than by a class name. */}
          <section className="panel" aria-label="Reality inspector">
            <header className="panel-head">
              <span className="mono">Selection</span>
            </header>
            {selectedNode ? (
              <>
                <p className="mono-plain graphview-sel-id">{selectedNode.id}</p>
                <p className="graphview-sel-label">{selectedNode.label}</p>
                <dl className="fields">
                  <div className="field">
                    <dt className="mono">state</dt>
                    <dd className="mono-value">{selectedNode.state}</dd>
                  </div>
                  <div className="field">
                    <dt className="mono">relation</dt>
                    <dd className="mono-value">{selectedNode.relation}</dd>
                  </div>
                  <div className="field">
                    <dt className="mono">masks</dt>
                    <dd className="mono-plain">
                      {selectedNode.details
                        ? selectedNode.details.masks.length
                        : "not loaded"}
                    </dd>
                  </div>
                </dl>
                <div className="insp-actions">
                  <button
                    type="button"
                    className="ghost"
                    onClick={() => actions.setMode("explore")}
                  >
                    open in explorer
                  </button>
                  <button
                    type="button"
                    className="ghost"
                    onClick={() => {
                      actions.setParent(selectedNode.id);
                      actions.setMode("chat");
                    }}
                  >
                    continue from here
                  </button>
                </div>
              </>
            ) : (
              <p className="inspector-note mono-plain">
                No Reality selected. The graph shows only what the backend recorded.
              </p>
            )}
          </section>

          <section className="panel" aria-label="Graph summary">
            <header className="panel-head">
              <span className="mono">Graph</span>
            </header>
            <dl className="fields">
              <div className="field">
                <dt className="mono">realities</dt>
                <dd className="mono-value">{graph.length}</dd>
              </div>
              <div className="field">
                <dt className="mono">edges</dt>
                <dd className="mono-plain">
                  {graph.reduce((sum, node) => sum + (node.parent_ids?.length || 0), 0)}
                </dd>
              </div>
              <div className="field">
                <dt className="mono">roots</dt>
                <dd className="mono-plain">
                  {graph.filter((node) => !node.parent_ids?.length).length}
                </dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </div>
  );
}
