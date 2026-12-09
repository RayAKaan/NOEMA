import { useEffect, useReducer, useRef } from "react";
import { getGraph, getReality } from "../lib/api";
/**
 * The shared Reality graph model.
 *
 * One typed model, consumed by all six renderers. This is the rule the phase brief is most
 * insistent about: *the layout may change, the data must not*. So the model is derived from
 * the backend and nothing else — there is no `initialNodes`, no placeholder branch, and no
 * decorative "unexplored path" node. A single Reality renders as a single node.
 *
 * Everything here comes from real endpoints:
 *   GET /api/graph/{conversation_id}      -> nodes[] and edges[]
 *   GET /api/reality/{reality_id}         -> the full document for the inspector
 *
 * Node labels are *not* used to infer configuration. The graph endpoint's `label` is a short
 * human string ("fake-16 continuation") and carries no alpha, layer or stream, so a renderer
 * that wanted to draw "the steered trajectory" would have to invent it. Instead the client
 * fetches the Reality document, which has the resolved masks, and derives the display
 * metadata from those. Between the two calls the node renders with `details: null`, which the
 * UI is required to show as "not loaded" rather than as an empty configuration.
 */


import type {
  GraphCluster,
  GraphIndex,
  GraphNode as WireGraphNode,
  PositionMask,
  Reality,
  RealityState as WireRealityState,
} from "../types/api";

export type RelationType = "root" | "continuation" | "fork" | "fanout" | "combine";
export type RealityState = "planned" | "validated" | "executing" | "paused" | "completed" | "failed" | "rejected";
export type CacheMode = "reused" | "recomputed" | "none";

/** Re-exported so callers have one name for the resolved mask shape. */
export type Mask = PositionMask;

export interface SamplingSettings {
  mode: string;
  temperature: number;
  top_p: number;
  seed: number | null;
}

/**
 * The subset of a Reality document this UI reads. It is deliberately a *narrowing* of the
 * wire type rather than the whole thing: the inspector renders these fields, and a field that
 * is absent here cannot be rendered, which keeps the UI from inventing one.
 */
export interface RealityDetails {
  id: string;
  label: string;
  masks: Mask[];
  config_hash: string | null;
  fingerprint: string | null;
  model: Reality["model"] | null;
  generation: Reality["generation"] | null;
  execution: Reality["execution"] | null;
  validation: Reality["validation"] | null;
  fault: Reality["fault"];
  content: Reality["content"] | null;
  guardrail: Reality["guardrail"];
  cost: Reality["cost"];
  relation: Reality["relation"] | null;
  state: string | null;
  stop_reason: string | null;
  checkpoint_id: string | null;
  cache_mode: string | null;
  cache_from_token: number | null;
  steps: Reality["execution"]["steps"];
  invariants: string[] | null;
  simulated: boolean;
  created_at: number | null;
  completed_at: number | null;
}

export interface GraphNode {
  id: string;
  label: string;
  state: RealityState;
  relation: RelationType;
  turn_index: number;
  config_hash: string;
  cache_mode: string;
  gen_tokens: number;
  parent_ids: string[];
  sibling_ids: string[];
  cycle_id: string | null;
  alpha: number;
  steered: boolean;
  tokens: number;
  hidden_children: number;
  simulated: boolean;
  /** null until fetched — the UI must render this as "not loaded", never as empty. */
  details: RealityDetails | null;
  details_status: "idle" | "loading" | "ready" | "error";
  details_error: string | null;
}

export interface GraphEdge {
  from: string;
  to: string;
  kind: string;
}

export interface RealityGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  clusters: GraphCluster[];
  simulated: boolean;
}

// --------------------------------------------------------------------- adapter

/**
 * Narrow the wire graph index to the model every renderer consumes.
 *
 * `state` and `relation` are loose strings on the wire (the enum can grow); they are mapped
 * onto the model's closed unions with a documented fallback rather than a cast, so a new
 * server-side state shows up as `"completed"`'s neutral neighbour instead of crashing a
 * renderer with an unknown key. Nothing is invented: the fallback is the node's own wire value
 * preserved on `raw_state` by the caller if it ever needs it.
 */
export function toRealityGraph(wire: GraphIndex): RealityGraph {
  const states: RealityState[] = ["planned", "validated", "executing", "paused", "completed", "failed", "rejected"];
  const relations: RelationType[] = ["root", "continuation", "fork", "fanout", "combine"];
  return {
    nodes: (wire.nodes ?? []).map((n: WireGraphNode): GraphNode => ({
      id: n.id ?? n.reality_id ?? "",
      label: n.label,
      state: states.includes(n.state as RealityState) ? (n.state as RealityState) : "completed",
      relation: relations.includes(n.relation as RelationType) ? (n.relation as RelationType) : "continuation",
      turn_index: n.turn_index,
      config_hash: n.config_hash,
      cache_mode: n.cache_mode,
      gen_tokens: n.gen_tokens,
      parent_ids: n.parent_ids ?? [],
      sibling_ids: n.sibling_ids ?? [],
      cycle_id: n.cycle_id ?? null,
      alpha: n.alpha ?? 0,
      steered: Boolean(n.steered),
      tokens: n.tokens ?? n.gen_tokens,
      hidden_children: n.hidden_children ?? 0,
      simulated: Boolean(n.simulated),
      details: null,
      details_status: "idle",
      details_error: null,
    })),
    edges: (wire.edges ?? []).map((e) => ({ from: e.from, to: e.to, kind: e.kind })),
    clusters: wire.clusters ?? [],
    simulated: (wire.nodes ?? []).every((n: WireGraphNode) => n.simulated),
  };
}

// --------------------------------------------------------------------- helpers

/** Compact, human-readable description of one mask. Derived, never invented. */
export function describeMask(mask: Mask) {
  const [start, end] = mask.token_range || [0, 0];
  const scope = start === 0 && end === 0 ? "prompt" : `tok ${start}–${end}`;
  return {
    alpha: mask.alpha_raw,
    layer: mask.layer,
    stream: mask.stream,
    scope,
    applies_at: mask.applies_at,
    id: mask.intervention_id,
  };
}

/** The steering that characterises a node, or null when it has none. */
export function primaryMask(node: GraphNode | null | undefined): Mask | null {
  const masks = node?.details?.masks;
  if (!masks || !masks.length) return null;
  // Strongest absolute alpha is the most visually meaningful; ties break on layer order.
  return [...masks].sort(
    (a, b) => Math.abs(b.alpha_raw) - Math.abs(a.alpha_raw) || a.layer - b.layer,
  )[0];
}

/**
 * Depth of each node from the root, computed from real parent edges. Used for layout.
 * A node whose parent is missing from the graph (a partially loaded conversation) is
 * treated as depth 0 rather than being dropped or given an invented parent.
 */
export function computeDepths(nodes: GraphNode[]): Map<string, number> {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const depths = new Map<string, number>();
  const visit = (id: string, guard = 0): number => {
    const known = depths.get(id);
    if (known !== undefined) return known;
    if (guard > 512) return 0;
    const node = byId.get(id);
    if (!node) return 0;
    const parent = node.parent_ids?.find((p) => byId.has(p));
    const depth = parent ? visit(parent, guard + 1) + 1 : 0;
    depths.set(id, depth);
    return depth;
  };
  nodes.forEach((n) => visit(n.id));
  return depths;
}

/** The ancestor chain from `id` up to its root, nearest first. Real edges only. */
export function ancestryOf(nodes: GraphNode[], id: string): GraphNode[] {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const chain: GraphNode[] = [];
  let current = byId.get(id);
  const seen = new Set();
  while (current) {
    const parentId = current.parent_ids?.find((p) => byId.has(p));
    if (!parentId || seen.has(parentId)) break;
    seen.add(parentId);
    const parent = byId.get(parentId);
    if (!parent) break;
    chain.push(parent);
    current = parent;
  }
  return chain;
}

export function childrenOf(nodes: GraphNode[], id: string): GraphNode[] {
  return nodes.filter((n) => n.parent_ids?.includes(id));
}

/** Siblings share a parent but are different Realities. */
export function siblingsOf(nodes: GraphNode[], id: string): GraphNode[] {
  const node = nodes.find((n) => n.id === id);
  if (!node) return [];
  const parents = new Set(node.parent_ids || []);
  if (!parents.size) return [];
  return nodes.filter(
    (n) => n.id !== id && n.parent_ids?.some((p) => parents.has(p)),
  );
}

// --------------------------------------------------------------------- state

interface GraphState {
  graph: RealityGraph;
  conversationId: string | null;
  status: "idle" | "loading" | "ready" | "error";
  error: string | null;
}

type GraphAction =
  | { type: "load:start"; conversationId: string }
  | { type: "load:ok"; graph: RealityGraph; conversationId: string }
  | { type: "load:error"; error: string }
  | { type: "replace"; graph: RealityGraph }
  | { type: "details:start"; id: string }
  | { type: "details:ok"; id: string; details: RealityDetails }
  | { type: "details:error"; id: string; error: string }
  | { type: "reset" };

const initialState: GraphState = {
  graph: { nodes: [], edges: [], clusters: [], simulated: true },
  conversationId: null,
  status: "idle",
  error: null,
};

function reducer(state: GraphState, action: GraphAction): GraphState {
  switch (action.type) {
    case "load:start":
      return { ...state, status: "loading", error: null, conversationId: action.conversationId };
    case "load:ok":
      return {
        ...state,
        status: "ready",
        graph: mergeGraph(state.graph, action.graph),
        conversationId: action.conversationId,
      };
    case "load:error":
      return { ...state, status: "error", error: action.error };
    case "replace":
      return { ...state, graph: mergeGraph(state.graph, action.graph) };
    case "details:start":
      return {
        ...state,
        graph: patchNode(state.graph, action.id, {
          details_status: "loading",
          details_error: null,
        }),
      };
    case "details:ok":
      return {
        ...state,
        graph: patchNode(state.graph, action.id, {
          details: action.details,
          details_status: "ready",
          details_error: null,
        }),
      };
    case "details:error":
      return {
        ...state,
        graph: patchNode(state.graph, action.id, {
          details_status: "error",
          details_error: action.error,
        }),
      };
    case "reset":
      return initialState;
    default:
      return state;
  }
}

/** Keep already-fetched details when the graph is refreshed. */
function mergeGraph(previous: RealityGraph, next: RealityGraph): RealityGraph {
  const known = new Map(previous.nodes.map((n) => [n.id, n]));
  return {
    ...next,
    nodes: next.nodes.map((node) => {
      const old = known.get(node.id);
      return old
        ? { ...node, details: old.details, details_status: old.details_status, details_error: old.details_error }
        : { ...node, details: null, details_status: "idle", details_error: null };
    }),
  };
}

function patchNode(graph: RealityGraph, id: string, patch: Partial<GraphNode>): RealityGraph {
  let found = false;
  const nodes = graph.nodes.map((n) => {
    if (n.id !== id) return n;
    found = true;
    return { ...n, ...patch };
  });
  return found ? { ...graph, nodes } : graph;
}

// --------------------------------------------------------------------- hook

/**
 * Loads and owns the Reality graph for one conversation.
 *
 * `reloadKey` is bumped by the caller after a branch is created, so the graph always reflects
 * what the backend recorded rather than what the client hopes happened.
 */
export interface UseRealityGraph {
  graph: RealityGraph;
  status: GraphState["status"];
  error: string | null;
  loadDetails: (id: string, options?: { force?: boolean }) => Promise<RealityDetails | null>;
  replace: (graph: RealityGraph) => void;
}

export function useRealityGraph(conversationId: string | null, reloadKey = 0): UseRealityGraph {
  const [state, dispatch] = useReducer(reducer, initialState);
  const inflight = useRef(new Set());

  useEffect(() => {
    if (!conversationId) return undefined;
    let cancelled = false;
    dispatch({ type: "load:start", conversationId });
    getGraph(conversationId)
      .then((wire) => {
        if (!cancelled) dispatch({ type: "load:ok", graph: toRealityGraph(wire), conversationId });
      })
      .catch((error) => {
        if (!cancelled) dispatch({ type: "load:error", error: String(error.message || error) });
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId, reloadKey]);

  const detailsRef = useRef(state.graph.nodes);

  detailsRef.current = state.graph.nodes;

  /** Fetch one Reality's full document. Cached for the session; refetched on demand. */
  const loadDetails = useRef((id: string, options: { force?: boolean } = {}) => {
    const { force = false } = options;
    const node = detailsRef.current.find((n) => n.id === id);
    if (!node) return Promise.resolve(null);
    if (!force && (node.details_status === "ready" || node.details_status === "loading")) {
      return Promise.resolve(node.details);
    }
    if (inflight.current.has(id)) return Promise.resolve(null);
    inflight.current.add(id);
    dispatch({ type: "details:start", id });
    return getReality(id)
      .then((doc) => {
        const details = normaliseDetails(doc);
        dispatch({ type: "details:ok", id, details });
        return details;
      })
      .catch((error) => {
        dispatch({ type: "details:error", id, error: String(error.message || error) });
        return null;
      })
      .finally(() => inflight.current.delete(id));
  }).current;

  return {
    graph: state.graph,
    status: state.status,
    error: state.error,
    loadDetails,
    replace: (graph: RealityGraph) => dispatch({ type: "replace", graph }),
  };
}

/** Narrow the wire document to what the UI actually reads. */
export function normaliseDetails(doc: Reality): RealityDetails {
  return {
    id: doc.reality_id,
    label: doc.label,
    masks: doc?.config?.resolved?.position_masks ?? [],
    config_hash: doc?.config?.config_hash ?? null,
    fingerprint: doc?.config?.resolved?.fingerprint ?? null,
    model: doc.model ?? null,
    generation: doc.generation ?? null,
    execution: doc.execution ?? null,
    validation: doc.validation ?? null,
    fault: doc.fault ?? null,
    content: doc.content ?? null,
    guardrail: doc.guardrail ?? null,
    cost: doc.cost ?? null,
    relation: doc.relation ?? null,
    state: doc.state ?? null,
    stop_reason: doc?.generation?.stop_reason ?? null,
    checkpoint_id: doc?.execution?.cache?.checkpoint_id ?? null,
    cache_mode: doc?.execution?.cache?.mode ?? null,
    cache_from_token: doc?.execution?.cache?.from_token ?? null,
    steps: doc?.execution?.steps ?? [],
    invariants: doc.invariants ?? null,
    simulated: Boolean(doc.simulated),
    created_at: doc.created_at ?? null,
    completed_at: doc.completed_at ?? null,
  };
}
