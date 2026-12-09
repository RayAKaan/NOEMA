/**
 * Explore: conversation and trajectories side by side.
 *
 * Layout is the concept mock's three-pane idea (conversation · siblings · trajectories), but
 * every pane is fed from the backend. The middle pane lists *actual siblings* of the selected
 * Reality — if it has none, it says so rather than inventing four alternatives, which is the
 * fictional content the reference mock deliberately used and the brief explicitly forbids.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useStore } from "../state/store";
import RealityCard from "../components/RealityCard";
import GraphCanvas from "../graph/GraphCanvas";
import { siblingsOf } from "../state/realityGraph";
import { STYLE_IDS, GRAPH_STYLES, styleMeta } from "../graph/styles";
import FanoutPanel from "../components/FanoutPanel";
import RealityContextMenu, { type MenuAnchor } from "../components/RealityContextMenu";

/**
 * The two panes, as a segmented control.
 *
 * Why this exists: stacked on a 390 px screen the trajectory graph sat below a card list and
 * could not be reached without a long scroll, so the one pane that is the point of Explore was
 * the hardest to see. Below 900 px only the selected pane is mounted in the viewport; above it,
 * CSS shows both side by side and this control is hidden.
 *
 * It is a *view* control, not state: switching panes changes nothing about the conversation,
 * the selection, the graph style or any loaded Reality document. `aria-controls` points at the
 * panel each segment owns, and the arrows/Home/End keys move between segments the way a
 * radiogroup is expected to.
 */
const PANES = [
  { id: "siblings", label: "Alternatives", short: "Alt" },
  { id: "trajectories", label: "Genealogy", short: "Gen" },
] as const;

type PaneId = (typeof PANES)[number]["id"];

/**
 * The breakpoint the stylesheet uses for the stacked Explore layout. The two must agree: below
 * it the panes are exclusive and the segmented control is a real `tablist`; above it both
 * are on screen at once, so the control is not rendered and the panes are plain landmarks.
 * Rendering the control at desktop width would have described a tab interface that does not
 * exist — a screen reader would announce "tab 1 of 3" while all three were visible.
 */
const STACK_QUERY = "(max-width: 900px)";

function useStacked(): boolean {
  const [stacked, setStacked] = useState(
    () => typeof window !== "undefined" && window.matchMedia(STACK_QUERY).matches,
  );
  useEffect(() => {
    const query = window.matchMedia(STACK_QUERY);
    const update = () => setStacked(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return stacked;
}

function PaneSwitcher({
  value,
  onChange,
  counts,
}: {
  value: PaneId;
  onChange: (id: PaneId) => void;
  counts: Record<PaneId, string>;
}) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const index = PANES.findIndex((pane) => pane.id === value);
    let next = index;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (index + 1) % PANES.length;
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      next = (index - 1 + PANES.length) % PANES.length;
    } else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = PANES.length - 1;
    else return;
    event.preventDefault();
    onChange(PANES[next].id);
    refs.current[next]?.focus();
  };

  return (
    <div className="pane-switch" role="tablist" aria-label="Explore pane" onKeyDown={onKeyDown}>
      {PANES.map((pane, index) => {
        const active = pane.id === value;
        return (
          <button
            key={pane.id}
            ref={(el) => {
              refs.current[index] = el;
            }}
            type="button"
            role="tab"
            id={`explore-tab-${pane.id}`}
            aria-selected={active}
            aria-controls={`explore-panel-${pane.id}`}
            // Roving tabindex: one stop for the whole control, arrows move inside it.
            tabIndex={active ? 0 : -1}
            className={`pane-tab mono ${active ? "is-on" : ""}`}
            onClick={() => onChange(pane.id)}
          >
            <span className="pane-tab-label">{pane.label}</span>
            <span className="pane-tab-count">{counts[pane.id]}</span>
          </button>
        );
      })}
    </div>
  );
}

export default function ExploreView() {
  const { state, actions, graph, selectedNode, loadDetails } = useStore();
  const [pane, setPane] = useState<PaneId>("trajectories");
  const [menu, setMenu] = useState<MenuAnchor | null>(null);
  const [multi, setMulti] = useState<string[]>([]);
  const stacked = useStacked();
  const compareIds = Array.from(new Set([state.selectedId, ...multi].filter(Boolean))) as string[];

  const siblings = useMemo(
    () => (selectedNode ? siblingsOf(graph, selectedNode.id) : []),
    [graph, selectedNode],
  );

  return (
    <div className="explore" data-pane={pane}>
      {stacked && (
        <PaneSwitcher
          value={pane}
          onChange={setPane}
          counts={{
            siblings: String(siblings.length),
            trajectories: String(graph.length),
          }}
        />
      )}

      <section
        className="explore-col explore-col--siblings"
        id="explore-panel-siblings"
        role={stacked ? "tabpanel" : undefined}
        aria-labelledby={stacked ? "explore-tab-siblings" : undefined}
        aria-label="Siblings"
      >
        <header className="col-head">
          <span className="mono">Alternatives</span>
          {/* The id suffix identifies the selected Reality. It is not zero-padded: six digits of
              a hex id carry no magnitude, and padding them with zeros at the left would read as
              a formatted number ("756866"), which is the kind of small lie the brief forbids. */}
          <span className="mono col-count">
            {selectedNode ? selectedNode.id.slice(-6) : "—"}
          </span>
        </header>
        <div className="scroll col-body">
          <ExploreFanout parentId={selectedNode ? selectedNode.id : null} />
          {!selectedNode && (
            <p className="inspector-note mono-plain">Select a generation to see its alternatives.</p>
          )}
          {selectedNode && siblings.length === 0 && (
            <div className="sibling-empty">
              <p className="mono">No alternatives yet</p>
              <p className="mono-plain">
                An alternative exists when two generations share the same parent. Branch{" "}
                <b>{selectedNode.id.slice(-6)}</b> and this pane will show the alternatives that
                actually exist — it never fills itself with invented ones.
              </p>
              <button
                type="button"
                className="ghost"
                onClick={() => {
                  actions.setParent(selectedNode.id);
                  actions.setMode("chat");
                }}
              >
                branch this generation
              </button>
            </div>
          )}
          {siblings.map((node) => (
            <RealityCard
              key={node.id}
              node={node}
              isSelected={node.id === state.selectedId}
              onSelect={actions.select}
              onFork={(id) => {
                actions.setParent(id);
                actions.setMode("chat");
              }}
              onInspect={(id) => {
                actions.select(id);
                actions.setMode("graph");
              }}
              onRetry={(id) => loadDetails(id, { force: true })}
            />
          ))}
        </div>
      </section>

      <section
        className="explore-col explore-col--graph"
        id="explore-panel-trajectories"
        role={stacked ? "tabpanel" : undefined}
        aria-labelledby={stacked ? "explore-tab-trajectories" : undefined}
        aria-label="Genealogy"
      >
        <header className="col-head">
          <span className="mono">Genealogy</span>
          <div className="style-picker style-picker--inline">
            {GRAPH_STYLES.map((style) => (
              <button
                key={style.id}
                type="button"
                className={`style-dot ${state.graphStyle === style.id ? "is-on" : ""}`}
                onClick={() => actions.setStyle(style.id)}
                aria-pressed={state.graphStyle === style.id}
                title={`${style.label} — ${style.encodes}`}
              >
                <span aria-hidden="true">{style.symbol}</span>
                <span className="sr-only">{style.label}</span>
              </button>
            ))}
          </div>
        </header>
        <div className="col-body col-body--graph">
          <GraphCanvas
            nodes={graph}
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
            onOpen={(id) => {
              actions.select(id);
              actions.setMode("inspector" in state ? state.mode : "graph");
            }}
            onContextMenu={(id, x, y) => {
              actions.select(id);
              setMenu({ id, x, y });
            }}
            height="100%"
          />
          <p className="graph-caption mono-plain">
            {styleMeta(state.graphStyle).description}
          </p>
          {multi.length ? (
            <div className="graph-multi-bar" role="status">
              <span className="mono">{compareIds.length} selected</span>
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
        </div>
      </section>

      <RealityContextMenu anchor={menu} onClose={() => setMenu(null)} />
    </div>
  );
}

/**
 * The fan-out action, bound to the real store.
 *
 * Written as its own component so Explore does not need `buildConfig` in scope: the panel reads
 * the same configuration the composer would send, from the same store, so a fan-out cannot run
 * with a different layer, stream or alpha than the one the user can see on the control surface.
 */
function ExploreFanout({ parentId }: { parentId: string | null }) {
  const { state, actions, buildConfig } = useStore();
  // Capabilities arrive asynchronously; until they do, `buildConfig()` refuses to invent a
  // model. Render nothing for that brief window rather than throwing during render.
  if (!state.capabilities) return null;
  return (
    <FanoutPanel
      conversationId={state.conversationId}
      parentId={parentId}
      config={buildConfig()}
      maxNewTokens={state.config.maxNewTokens}
      onSelect={actions.select}
      onCreated={() => actions.refresh()}
      onCompare={(a, b) => {
        actions.setCompare("a", a);
        actions.setCompare("b", b);
        actions.setMode("compare");
      }}
      onContinue={(id) => {
        actions.setParent(id);
        actions.setMode("chat");
      }}
    />
  );
}
