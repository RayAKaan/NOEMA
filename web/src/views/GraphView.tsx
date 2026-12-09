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

import { useEffect, useMemo, useState } from "react";
import { useStore } from "../state/store";
import { isTypingTarget } from "../components/Shell";
import GraphCanvas from "../graph/GraphCanvas";
import { GRAPH_STYLES, styleMeta } from "../graph/styles";
import GraphFilters from "../components/GraphFilters";
import RealityContextMenu, { type MenuAnchor } from "../components/RealityContextMenu";

export default function GraphView() {
  const { state, actions, graph, rawGraph } = useStore();
  const meta = styleMeta(state.graphStyle);
  // `null` means unfiltered. The set comes from the server, so the canvas cannot show a
  // different graph from the one the filter strip counted.
  const [visible, setVisible] = useState<Set<string> | null>(null);
  const [menu, setMenu] = useState<MenuAnchor | null>(null);
  const [multi, setMulti] = useState<string[]>([]);
  const [cluster, setCluster] = useState<string | null>(null);
  const compareIds = Array.from(new Set([state.selectedId, ...multi].filter(Boolean))) as string[];
  const clusterIds = useMemo(() => {
    const group = rawGraph.clusters.find((entry) => entry.key === cluster);
    return group ? new Set(group.node_ids) : null;
  }, [rawGraph.clusters, cluster]);
  const shown = graph.filter(
    (node) => (!visible || visible.has(node.id)) && (!clusterIds || clusterIds.has(node.id)),
  );

  useEffect(() => {
    if (visible) setCluster(null);
  }, [visible]);

  useEffect(() => {
    setCluster((current) =>
      current && !rawGraph.clusters.some((entry) => entry.key === current) ? null : current,
    );
  }, [rawGraph.clusters]);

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
          <span className="mono">Genealogy · visual lens</span>
          <p className="mono-plain graphview-sub">
            Six ways to read the same lineage. The recorded data does not change.
          </p>
        </div>
        <div className="style-picker" role="group" aria-label="Genealogy visual lens">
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
          {!visible && rawGraph.clusters.length > 1 ? (
            <div className="graph-cluster-bar" role="group" aria-label="Branch groups">
              <span className="mono">{rawGraph.clusters.length} branches</span>
              {rawGraph.clusters.map((group, index) => (
                <button
                  key={group.key}
                  type="button"
                  className={`chip ${cluster === group.key ? "is-on" : ""}`}
                  aria-pressed={cluster === group.key}
                  aria-label={`Show branch group ${index + 1}: ${group.kind}, ${group.count} ${
                    group.count === 1 ? "Reality" : "Realities"
                  }`}
                  title={group.cycle_id ? `cycle ${group.cycle_id}` : `${group.kind} group`}
                  onClick={() => setCluster((current) => (current === group.key ? null : group.key))}
                >
                  {index + 1} · {group.count}
                </button>
              ))}
              {cluster ? (
                <button type="button" className="link" onClick={() => setCluster(null)}>
                  all branches
                </button>
              ) : null}
            </div>
          ) : null}
          <GraphCanvas
            nodes={shown}
            style={state.graphStyle}
            selectedId={state.selectedId}
            onSelect={(id) => {
              actions.select(id);
              setMulti([]);
            }}
            onAddSelect={(id) =>
              setMulti((current) =>
                current.includes(id) ? current.filter((entry) => entry !== id) : [...current, id],
              )
            }
            multiSelected={multi}
            onOpen={actions.select}
            onContextMenu={(id, x, y) => {
              actions.select(id);
              setMenu({ id, x, y });
            }}
          />
          {multi.length ? (
            <div className="graph-multi-bar" role="status">
              <span className="mono">{compareIds.length} selected</span>
              <span className="mono-plain">Shift-click another Reality to change the set.</span>
              <button
                type="button"
                className="ghost"
                disabled={compareIds.length < 2}
                onClick={() => {
                  actions.setCompare("a", compareIds[0]);
                  actions.setCompare("b", compareIds[1]);
                  actions.setMode("compare");
                }}
              >
                compare selected
              </button>
              <button type="button" className="ghost" onClick={() => setMulti([])}>
                clear
              </button>
            </div>
          ) : null}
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

      </div>
      <RealityContextMenu anchor={menu} onClose={() => setMenu(null)} />
    </div>
  );
}
