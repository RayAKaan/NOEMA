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

interface ActivityEvent {
  key: string;
  kind: string;
  time: number | null;
  detail: string;
  realityId?: string;
}

function eventTime(event: Record<string, unknown>): number | null {
  for (const key of ["at", "timestamp", "ts", "time", "created_at"]) {
    const value = event[key];
    if (typeof value === "number" && Number.isFinite(value)) return value;
  }
  return null;
}

function eventDetail(event: Record<string, unknown>): string {
  const skip = new Set(["kind", "reality_id", "conversation_id", "at", "timestamp", "ts", "time", "created_at"]);
  const parts: string[] = [];
  for (const [key, value] of Object.entries(event)) {
    if (skip.has(key) || value === null || value === undefined) continue;
    const text = typeof value === "object" ? JSON.stringify(value) : String(value);
    parts.push(`${key} ${text.length > 60 ? `${text.slice(0, 58)}\u2026` : text}`);
    if (parts.length === 4) break;
  }
  return parts.join(" \u00b7 ");
}

function clock(value: number | null): string {
  if (value === null) return "time not recorded";
  const date = new Date(value * 1000);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleTimeString();
}

export default function RealityTimeline() {
  const { state, actions, graph } = useStore();
  const timeline = useMemo(() => ancestryPath(graph, state.selectedId), [graph, state.selectedId]);
  const node = graph.find((entry) => entry.id === state.selectedId) ?? null;
  const details = node?.details ?? null;
  const runtime = state.selectedId ? state.runtime[state.selectedId] ?? null : null;

  const events = useMemo<ActivityEvent[]>(() => {
    const rows: ActivityEvent[] = [];
    if (node) {
      rows.push({
        key: "created",
        kind: "Reality recorded",
        time: details?.created_at ?? null,
        detail: `${node.relation} \u00b7 ${node.state} \u00b7 ${node.gen_tokens} generated tokens`,
        realityId: node.id,
      });
    }
    for (const [index, mask] of (details?.masks ?? []).entries()) {
      rows.push({
        key: `mask-${index}`,
        kind: "Intervention applied",
        time: null,
        detail: `\u03b1 ${mask.alpha_raw.toFixed(2)} \u00b7 L${mask.layer} \u00b7 ${mask.stream} \u00b7 ${mask.applies_at}`,
        realityId: node?.id,
      });
    }
    if (details?.cache_mode) {
      rows.push({
        key: "cache",
        kind: "Cache decision observed",
        time: null,
        detail: `${details.cache_mode}${details.cache_from_token !== null ? ` from token ${details.cache_from_token}` : ""}`,
        realityId: node?.id,
      });
    }
    for (const [index, event] of (runtime?.events ?? []).entries()) {
      rows.push({
        key: `runtime-${index}`,
        kind: event.kind,
        time: eventTime(event),
        detail: eventDetail(event),
        realityId: typeof event.reality_id === "string" ? event.reality_id : node?.id,
      });
    }
    if (runtime?.checkpoint?.created_at) {
      rows.push({
        key: "checkpoint",
        kind: "Checkpoint written",
        time: runtime.checkpoint.created_at,
        detail: runtime.checkpoint.state_detail,
        realityId: node?.id,
      });
    }
    if (runtime?.verification) {
      rows.push({
        key: "verification",
        kind: runtime.verification.verified ? "Reuse verification agreed" : "Reuse verification disagreed",
        time: runtime.verification.created_at,
        detail: `${runtime.verification.method} \u00b7 shared prefix ${runtime.verification.shared_prefix_tokens} \u00b7 first divergence ${runtime.verification.first_divergence ?? "none"}`,
        realityId: node?.id,
      });
    }
    if (details?.completed_at) {
      rows.push({
        key: "completed",
        kind: "Reality completed",
        time: details.completed_at,
        detail: details.stop_reason ?? "stop reason not provided",
        realityId: node?.id,
      });
    }
    return rows;
  }, [node, details, runtime]);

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
