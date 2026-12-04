/**
 * The Reality timeline.
 *
 * A restrained horizontal strip of the selected Reality's ancestry: root at the left, the
 * selection at the right, fork points marked where the record shows a parent with more than one
 * child. It is a navigation control, not an animation — nothing moves, nothing reorders itself,
 * and every step is a real button pointing at a real Reality.
 *
 * What it does not do: invent timestamps (the graph payload has none), or show a "progress"
 * position. The position it shows is the index in the recorded chain.
 */

import { useMemo } from "react";
import { ancestryPath } from "../state/timeline";
import { useStore } from "../state/store";

function shortId(id: string): string {
  return id.length > 10 ? `${id.slice(0, 9)}…` : id;
}

export default function RealityTimeline() {
  const { state, actions, graph } = useStore();
  const timeline = useMemo(() => ancestryPath(graph, state.selectedId), [graph, state.selectedId]);

  return (
    <section className="timeline" aria-label="Reality timeline">
      <span className="timeline-label mono">ancestry</span>

      {!state.selectedId ? (
        <span className="timeline-empty mono-plain">
          select a Reality to see the chain that produced it
        </span>
      ) : timeline.steps.length === 0 ? (
        <span className="timeline-empty mono-plain">
          {shortId(state.selectedId)} is not in this conversation&rsquo;s graph
        </span>
      ) : (
        <ol className="timeline-steps">
          {timeline.steps.map((step, index) => {
            const isCurrent = step.node.id === state.selectedId;
            return (
              <li key={step.node.id} className="timeline-step">
                <button
                  type="button"
                  className={`timeline-node ${isCurrent ? "is-current" : ""}`}
                  aria-current={isCurrent ? "step" : undefined}
                  onClick={() => actions.select(step.node.id)}
                  title={`turn ${step.node.turn_index} · ${step.node.state} · ${step.node.relation}`}
                >
                  <span className="timeline-index mono">{index.toString().padStart(2, "0")}</span>
                  <span className="timeline-id mono">{shortId(step.node.id)}</span>
                  <span className="timeline-rel mono">{step.node.relation}</span>
                  {step.branchPoint ? (
                    <span
                      className="timeline-fork mono"
                      title={`${step.siblingCount} other ${step.siblingCount === 1 ? "Reality was" : "Realities were"} generated from the same parent`}
                    >
                      ⑂{step.siblingCount + 1}
                    </span>
                  ) : null}
                  {step.node.state !== "completed" ? (
                    <span className="timeline-state mono">{step.node.state}</span>
                  ) : null}
                </button>
                {index < timeline.steps.length - 1 ? (
                  <span className="timeline-link" aria-hidden="true" />
                ) : null}
              </li>
            );
          })}
        </ol>
      )}

      {timeline.broken ? (
        <span className="timeline-warn mono-plain">
          parent {shortId(timeline.broken)} is not in this graph
        </span>
      ) : null}
      {timeline.cycle ? (
        <span className="timeline-warn mono-plain">
          ancestry revisits {shortId(timeline.cycle)} — the record is cyclic
        </span>
      ) : null}
    </section>
  );
}
