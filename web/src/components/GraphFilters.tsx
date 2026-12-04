/**
 * Phase 1.11 (DW-10) — the filter strip.
 *
 * Filtering is done by the server (`GET /api/graph/{id}?q=&relation=&state=&collapse=`), not in
 * the browser. That is the whole point: the count this strip prints ("7 of 31") and the nodes
 * the canvas draws come from one set, so the two cannot disagree after a slow refresh — which
 * is exactly what a client-side filter does when the store and the view diverge.
 *
 * Collapse is a *view* of descent, never a deletion: a collapsed node stays on screen carrying
 * the number of children it is hiding, because folding must not be a way to lose work.
 */
import { useCallback, useEffect, useState } from "react";

import { ApiError, getGraphView, type GraphViewResponse } from "../lib/api";

export interface GraphFiltersProps {
  conversationId: string;
  /** Called with the visible ids whenever the view changes; `null` means "no filter". */
  onView: (visibleIds: Set<string> | null) => void;
  onSelect: (realityId: string) => void;
}

const RELATIONS = ["root", "continuation", "fork", "fanout", "combine"];
const STATES = ["completed", "failed", "paused", "rejected"];

export default function GraphFilters({ conversationId, onView, onSelect }: GraphFiltersProps) {
  const [query, setQuery] = useState("");
  const [relations, setRelations] = useState<string[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const [view, setView] = useState<GraphViewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const active = Boolean(query || relations.length || states.length || collapsed.length);

  const load = useCallback(() => {
    if (!conversationId) return;
    if (!active) {
      setView(null);
      onView(null);
      return;
    }
    getGraphView(conversationId, { q: query, relation: relations, state: states, collapse: collapsed })
      .then((payload) => {
        setView(payload);
        setError(null);
        onView(new Set(payload.nodes.map((node) => node.reality_id)));
      })
      .catch((failure: unknown) => {
        setError(failure instanceof ApiError ? failure.message : String(failure));
        onView(null);
      });
  }, [conversationId, query, relations, states, collapsed, active, onView]);

  // Debounced: a search box that fires a request per keystroke makes the count flicker and the
  // canvas re-layout under the pointer.
  useEffect(() => {
    const timer = window.setTimeout(load, 180);
    return () => window.clearTimeout(timer);
  }, [load]);

  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

  return (
    <div className="graphfilters" role="search" aria-label="Filter the graph">
      <input
        type="search"
        className="graphfilters-q"
        placeholder="search label or text"
        aria-label="Search Realities"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />

      <div className="graphfilters-chips" role="group" aria-label="Filter by relation">
        {RELATIONS.map((relation) => (
          <button
            key={relation}
            type="button"
            aria-pressed={relations.includes(relation)}
            className={`chip ${relations.includes(relation) ? "is-on" : ""}`}
            onClick={() => setRelations((prev) => toggle(prev, relation))}
          >
            {relation}
          </button>
        ))}
        {STATES.map((state) => (
          <button
            key={state}
            type="button"
            aria-pressed={states.includes(state)}
            className={`chip chip--muted ${states.includes(state) ? "is-on" : ""}`}
            onClick={() => setStates((prev) => toggle(prev, state))}
          >
            {state}
          </button>
        ))}
        {collapsed.length > 0 ? (
          <button type="button" className="link" onClick={() => setCollapsed([])}>
            expand all
          </button>
        ) : null}
      </div>

      <div className="graphfilters-status mono">
        <span>{view ? view.count_label : `${active ? "filtering" : "unfiltered"}`}</span>
        {error ? <span className="graphfilters-error">{error}</span> : null}
      </div>

      {view && view.nodes.length > 0 ? (
        <ul className="graphfilters-matches">
          {view.nodes.slice(0, 8).map((node) => (
            <li key={node.reality_id}>
              <button type="button" className="link mono" onClick={() => onSelect(node.reality_id)}>
                {node.label || node.reality_id.slice(-6)}
              </button>
              <span className="mono graphfilters-meta">{node.relation}</span>
              {node.hidden_children > 0 ? (
                <span className="mono graphfilters-hidden">+{node.hidden_children}</span>
              ) : null}
              <button
                type="button"
                className="link mono"
                aria-label={
                  collapsed.includes(node.reality_id)
                    ? "expand this subtree"
                    : "collapse this subtree"
                }
                onClick={() =>
                  setCollapsed((prev) => toggle(prev, node.reality_id))
                }
              >
                {collapsed.includes(node.reality_id) ? "▸" : "▾"}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
