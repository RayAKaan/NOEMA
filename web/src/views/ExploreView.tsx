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
import Inspector from "../components/Inspector";
import { siblingsOf } from "../state/realityGraph";
import { STYLE_IDS, GRAPH_STYLES, styleMeta } from "../graph/styles";
import FanoutPanel from "../components/FanoutPanel";

/**
 * The three panes, as a segmented control.
 *
 * Why this exists: stacked on a 390 px screen the trajectory graph sat below two card lists and
 * could not be reached without a long scroll, so the one pane that is the point of Explore was
 * the hardest to see. Below 900 px only the selected pane is mounted in the viewport; above it,
 * CSS shows all three side by side and this control is hidden.
 *
 * It is a *view* control, not state: switching panes changes nothing about the conversation,
 * the selection, the graph style or any loaded Reality document. `aria-controls` points at the
 * panel each segment owns, and the arrows/Home/End keys move between segments the way a
 * radiogroup is expected to.
 */
const PANES = [
  { id: "conversation", label: "Conversation", short: "Talk" },
  { id: "siblings", label: "Siblings", short: "Kin" },
  { id: "trajectories", label: "Trajectories", short: "Graph" },
] as const;

type PaneId = (typeof PANES)[number]["id"];

/**
 * The breakpoint the stylesheet uses for the stacked Explore layout. The two must agree: below
 * it the panes are exclusive and the segmented control is a real `tablist`; above it all three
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
  const [pane, setPane] = useState<PaneId>("conversation");
  const stacked = useStacked();

  // Following the selection is what makes the sibling pane discoverable: selecting a Reality in
  // the conversation would otherwise fill a pane the reader cannot see. Only the switch *to* a
  // node does this, so a reader who deliberately moved to Trajectories stays there.
  const lastSelected = useRef<string | null>(state.selectedId);
  useEffect(() => {
    if (state.selectedId && state.selectedId !== lastSelected.current) {
      lastSelected.current = state.selectedId;
    }
  }, [state.selectedId]);

  const conversation = useMemo(
    () => [...graph].sort((a, b) => a.turn_index - b.turn_index || a.id.localeCompare(b.id)),
    [graph],
  );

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
            conversation: String(conversation.length),
            siblings: String(siblings.length),
            trajectories: String(graph.length),
          }}
        />
      )}

      <section
        className="explore-col explore-col--conversation"
        id="explore-panel-conversation"
        role={stacked ? "tabpanel" : undefined}
        aria-labelledby={stacked ? "explore-tab-conversation" : undefined}
        aria-label="Conversation"
      >
        <header className="col-head">
          <span className="mono">Conversation</span>
          <span className="mono col-count">{conversation.length} realities</span>
        </header>
        <div className="scroll col-body">
          {conversation.length === 0 && (
            <p className="inspector-note mono-plain">
              Nothing here yet. Start in Chat: the first generation becomes the root Reality.
            </p>
          )}
          {conversation.map((node) => (
            <RealityCard
              key={node.id}
              node={node}
              isSelected={node.id === state.selectedId}
              onSelect={actions.select}
              onFork={(id) => {
                actions.setParent(id);
                actions.setMode("chat");
              }}
              onInspect={(id) => actions.select(id)}
              onRetry={(id) => loadDetails(id, { force: true })}
            />
          ))}
        </div>
      </section>

      <section
        className="explore-col explore-col--siblings"
        id="explore-panel-siblings"
        role={stacked ? "tabpanel" : undefined}
        aria-labelledby={stacked ? "explore-tab-siblings" : undefined}
        aria-label="Siblings"
      >
        <header className="col-head">
          <span className="mono">Siblings</span>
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
            <p className="inspector-note mono-plain">Select a Reality to see its siblings.</p>
          )}
          {selectedNode && siblings.length === 0 && (
            <div className="sibling-empty">
              <p className="mono">No siblings</p>
              <p className="mono-plain">
                A sibling exists when two Realities share a parent. Fork{" "}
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
                fork this Reality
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
              onInspect={(id) => actions.select(id)}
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
        aria-label="Trajectories"
      >
        <header className="col-head">
          <span className="mono">Trajectories</span>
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
            onSelect={actions.select}
            onOpen={(id) => {
              actions.select(id);
              actions.setMode("inspector" in state ? state.mode : "graph");
            }}
            height="100%"
          />
          <p className="graph-caption mono-plain">
            {styleMeta(state.graphStyle).description}
          </p>
        </div>
      </section>

      <Inspector compact />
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
