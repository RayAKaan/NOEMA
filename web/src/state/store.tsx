/**
 * One authoritative application state.
 *
 * The brief's requirement (§9) is that switching graph style must not reset the selected
 * Reality, and switching between Chat / Explore / Graph must not discard the user's state.
 * That is guaranteed structurally here rather than by remembering to copy fields around:
 * `mode`, `graphStyle`, `selectedId` and `compare` all live in this one reducer, and each
 * action touches only its own slice. A view change is an action that changes `mode` and
 * nothing else.
 *
 * Backend data stays the source of truth. Nothing here stores a generated text or a token
 * list: those are read from the Reality graph, so a failure can never leave a phantom branch
 * in the UI.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef } from "react";
import {
  ApiError,
  Refusal,
  getCapabilities,
  getHealth,
  getRuntime,
  runBranch,
  verifyReuse,
} from "../lib/api";
import type { GraphEdge, GraphNode, RealityDetails, RealityGraph } from "./realityGraph";
import { useRealityGraph } from "./realityGraph";
import { GRAPH_STYLES } from "../graph/styles";
import { getPreferences } from "./preferences";
import type {
  BranchConfig,
  BranchPayload,
  BranchResponse,
  Capabilities,
  Health,
  PlanResponse,
  RuntimeDocument,
  VerificationRecord,
} from "../types/api";
import type { BranchResponse as BranchResult } from "../types/api";

const SESSION_KEY = "noema.session.v1";

/**
 * How many Reality documents may be fetched concurrently while filling the card list.
 *
 * Four is chosen so a conversation of a few turns fills almost immediately without turning a
 * long conversation into a burst of parallel requests against one local API process.
 */
const PREFETCH_CONCURRENCY = 4;

/** The four principal modes. `compare` is a workspace, not a fifth data model. */
export type Mode = "chat" | "explore" | "graph" | "compare";

export type PlanStatus = "idle" | "pricing" | "priced" | "executing" | "done";

export interface ControlConfig {
  alpha: number;
  layer: number;
  stream: string;
  guardrail: number;
  maxNewTokens: number;
  temperature: number;
}

export interface NoticeDetail {
  code?: string;
  detail?: string;
  reasons?: string[];
  reality_id?: string;
  plan?: PlanResponse;
  [key: string]: unknown;
}

export interface Notice {
  kind: "refusal" | "error" | "plan";
  title: string;
  message: string;
  detail?: NoticeDetail;
}

export interface AppState {
  mode: Mode;
  graphStyle: string;
  conversationId: string;
  selectedId: string | null;
  compare: { a: string | null; b: string | null };
  config: ControlConfig;
  capabilities: Capabilities | null;
  health: Health | null;
  connection: "connecting" | "online" | "offline";
  connectionError: string | null;
  plan: PlanResponse | null;
  planStatus: PlanStatus;
  /**
   * What the last execution actually did, straight from the BranchResponse.
   *
   * The priced plan alone cannot answer "what happened": it is a proposal. Keeping the
   * result beside it is what lets the notice strip show planned and observed as two
   * separate lines instead of one sentence that quietly means both.
   */
  lastExecution: {
    realityId: string;
    planDigest: string;
    cacheMode: string;
    cacheFromToken: number | null;
    checkpointId: string | null;
  } | null;
  /** Runtime transparency documents, keyed by reality id. Fetched on demand, never guessed. */
  runtime: Record<string, RuntimeDocument>;
  runtimeStatus: Record<string, "loading" | "ready" | "error">;
  runtimeError: Record<string, string>;
  notice: Notice | null;
  busy: boolean;
  reloadKey: number;
  pendingParentId: string | null;
  /** What the next generation asks the server to record: continuation or fork. */
  pendingRelation: "continuation" | "fork";
  /** The composer's text. Kept here so changing workspace cannot discard a half-written prompt. */
  draft: string;
  /** A completed Reality the manuscript should append once Compose is mounted. */
  pendingManuscriptAppend: string | null;
  /**
   * Text handed to the composer by something other than the composer itself — currently the
   * selection bar's "explore as a prompt" action.
   *
   * It carries a nonce because the same text may be seeded twice, and a bare string would be
   * a no-op the second time. Nothing else reads it: the composer clears it by consuming it.
   */
  composerSeed: { text: string; nonce: number } | null;
}

const DEFAULT_CONFIG: ControlConfig = {
  alpha: 0.6,
  layer: 1,
  stream: "resid_pre",
  guardrail: 0.4,
  maxNewTokens: 24,
  temperature: 0,
};

function newConversationId() {
  return `conv-${Math.random().toString(36).slice(2, 10)}`;
}

interface SessionBlob {
  conversationId: string;
  graphStyle?: string;
  selectedId?: string | null;
  config?: Partial<ControlConfig>;
}

function loadSession(): SessionBlob | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as SessionBlob;
    if (parsed && typeof parsed.conversationId === "string") return parsed;
  } catch {
    /* a corrupt session blob is not worth failing the app over */
  }
  return null;
}

function initialState(): AppState {
  const session = loadSession();
  const preferences = getPreferences();
  return {
    mode: preferences.defaultDestination,
    graphStyle: session?.graphStyle && GRAPH_STYLES.some((s) => s.id === session.graphStyle)
      ? session.graphStyle
      : GRAPH_STYLES.some((s) => s.id === preferences.defaultGraphStyle)
        ? preferences.defaultGraphStyle
        : "organic",
    conversationId: session?.conversationId || newConversationId(),
    /** the Reality being inspected / acted on */
    selectedId: session?.selectedId || null,
    compare: { a: null, b: null },
    config: { ...DEFAULT_CONFIG, ...(session?.config || {}) },
    capabilities: null,
    health: null,
    connection: "connecting", // connecting | online | offline
    connectionError: null,
    /** last priced plan, shown before/while executing */
    plan: null,
    planStatus: "idle", // idle | pricing | priced | executing | done
    lastExecution: null,
    runtime: {},
    runtimeStatus: {},
    runtimeError: {},
    /** @type {{kind: "refusal"|"error", title: string, message: string, detail?: any}|null */
    notice: null,
    busy: false,
    reloadKey: 0,
    pendingParentId: null, // set when the user asks to branch from a specific Reality
    pendingRelation: "continuation",
    draft: "",
    pendingManuscriptAppend: null,
    composerSeed: null,
  };
}

type Action =
  | { type: "mode"; mode: Mode }
  | { type: "style"; style: string }
  | { type: "select"; id: string | null }
  | { type: "compare:set"; slot: "a" | "b"; id: string | null }
  | { type: "compare:swap" }
  | { type: "compare:clear" }
  | { type: "config"; patch: Partial<ControlConfig> }
  | { type: "capabilities"; capabilities: Capabilities }
  | { type: "health"; health: Health }
  | { type: "offline"; error: string }
  | { type: "parents"; id: string | null; relation?: "continuation" | "fork" }
  | { type: "draft"; text: string }
  | { type: "manuscript:append"; id: string }
  | { type: "manuscript:appended" }
  | { type: "composer:seed"; text: string }
  | { type: "plan:pricing" }
  | { type: "plan:priced"; plan: PlanResponse }
  | { type: "plan:executing" }
  | { type: "plan:done"; selectedId?: string; plan?: PlanResponse; execution?: AppState["lastExecution"] }
  | { type: "runtime:loading"; id: string }
  | { type: "runtime:ready"; id: string; runtime: RuntimeDocument }
  | { type: "runtime:error"; id: string; error: string }
  | { type: "plan:failed"; notice: Notice }
  | { type: "notice"; notice: Notice | null }
  | { type: "notice:clear" }
  | { type: "busy"; busy: boolean }
  | { type: "new-conversation" }
  | { type: "open-conversation"; id: string | null }
  | { type: "refresh" };

function reducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case "mode":
      // Only the mode changes. Selection, style, config survive by construction.
      return { ...state, mode: action.mode };
    case "style":
      return { ...state, graphStyle: action.style };
    case "select":
      return { ...state, selectedId: action.id };
    case "compare:set":
      return { ...state, compare: { ...state.compare, [action.slot]: action.id } };
    case "compare:swap":
      return { ...state, compare: { a: state.compare.b, b: state.compare.a } };
    case "compare:clear":
      return { ...state, compare: { a: null, b: null } };
    case "config":
      return { ...state, config: { ...state.config, ...action.patch } };
    case "capabilities":
      return { ...state, capabilities: action.capabilities };
    case "health":
      return { ...state, health: action.health, connection: "online", connectionError: null };
    case "offline":
      return {
        ...state,
        connection: "offline",
        connectionError: action.error,
        capabilities: state.capabilities,
      };
    case "parents":
      return {
        ...state,
        pendingParentId: action.id,
        pendingRelation: action.relation ?? "continuation",
      };
    case "draft":
      return { ...state, draft: action.text };
    case "manuscript:append":
      return { ...state, pendingManuscriptAppend: action.id };
    case "manuscript:appended":
      return { ...state, pendingManuscriptAppend: null };
    case "composer:seed":
      return {
        ...state,
        pendingParentId: null,
        pendingRelation: "continuation",
        composerSeed: { text: action.text, nonce: (state.composerSeed?.nonce ?? 0) + 1 },
      };
    case "plan:pricing":
      return { ...state, planStatus: "pricing", plan: null, notice: null, busy: true };
    case "plan:priced":
      return { ...state, planStatus: "priced", plan: action.plan };
    case "plan:executing":
      return { ...state, planStatus: "executing" };
    case "plan:done":
      return {
        ...state,
        planStatus: "done",
        // The executed plan is kept on screen with its result. What was priced and what was
        // produced belong next to each other; dropping the plan at completion was a defect.
        plan: action.plan ?? state.plan,
        lastExecution: action.execution ?? state.lastExecution,
        busy: false,
        selectedId: action.selectedId ?? state.selectedId,
        pendingParentId: null,
        pendingRelation: "continuation",
        reloadKey: state.reloadKey + 1,
      };
    case "runtime:loading":
      return {
        ...state,
        runtimeStatus: { ...state.runtimeStatus, [action.id]: "loading" },
        runtimeError: { ...state.runtimeError, [action.id]: "" },
      };
    case "runtime:ready":
      return {
        ...state,
        runtime: { ...state.runtime, [action.id]: action.runtime },
        runtimeStatus: { ...state.runtimeStatus, [action.id]: "ready" },
        runtimeError: { ...state.runtimeError, [action.id]: "" },
      };
    case "runtime:error":
      return {
        ...state,
        runtimeStatus: { ...state.runtimeStatus, [action.id]: "error" },
        runtimeError: { ...state.runtimeError, [action.id]: action.error },
      };
    case "plan:failed":
      return { ...state, planStatus: "idle", busy: false, notice: action.notice };
    case "notice":
      return { ...state, notice: action.notice };
    case "notice:clear":
      return { ...state, notice: null };
    case "busy":
      return { ...state, busy: action.busy };
    case "refresh":
      // Nothing local changes; the graph hook refetches because `reloadKey` moved.
      return { ...state, reloadKey: state.reloadKey + 1 };
    case "open-conversation":
      // Switching conversations. Everything that described the *previous* conversation is
      // cleared — selection, compare slots, the priced plan, the last execution, cached
      // runtime documents — because carrying them across would attribute one conversation's
      // Realities to another. Capabilities, health, config and graph style are properties of
      // the session, not of the conversation, and survive.
      return {
        ...state,
        conversationId: action.id ?? newConversationId(),
        selectedId: null,
        compare: { a: null, b: null },
        plan: null,
        planStatus: "idle",
        lastExecution: null,
        runtime: {},
        runtimeStatus: {},
        runtimeError: {},
        pendingParentId: null,
        pendingRelation: "continuation",
        pendingManuscriptAppend: null,
        notice: null,
        busy: false,
        reloadKey: state.reloadKey + 1,
      };
    case "new-conversation":
      return {
        ...initialState(),
        capabilities: state.capabilities,
        health: state.health,
        connection: state.connection,
        config: state.config,
        graphStyle: state.graphStyle,
        mode: "chat",
      };
    default:
      return state;
  }
}

export interface StoreActions {
  setMode: (mode: Mode) => void;
  setStyle: (style: string) => void;
  select: (id: string | null) => void;
  setConfig: (patch: Partial<ControlConfig>) => void;
  setCompare: (slot: "a" | "b", id: string | null) => void;
  swapCompare: () => void;
  clearCompare: () => void;
  clearNotice: () => void;
  setParent: (id: string | null, relation?: "continuation" | "fork") => void;
  setDraft: (text: string) => void;
  requestManuscriptAppend: (realityId: string) => void;
  clearManuscriptAppend: () => void;
  /** Hand text to the writing composer and drop any pending parent, so it is sent as its own prompt. */
  seedComposer: (text: string) => void;
  newConversation: () => void;
  /**
   * Switch to an existing conversation, or to a fresh draft when `id` is null.
   *
   * Called only with an id the server has confirmed, so a failed load can never replace the
   * conversation the user is looking at with an empty one.
   */
  openConversation: (id: string | null) => void;
  /** Re-read the conversation from the server. Used after a fan-out writes new siblings. */
  refresh: () => void;
}

export interface BranchArgs {
  prompt: string;
  relation?: string;
  parentId?: string | null;
  /**
   * Phase 1.2. `true` means `prompt` is appended to the parent's stored token sequence by
   * the server. `false`/absent means `prompt` is the whole prompt (the pre-1.2 meaning).
   */
  continueFromParent?: boolean;
}

export interface StoreValue {
  state: AppState;
  graph: GraphNode[];
  edges: GraphEdge[];
  graphStatus: "idle" | "loading" | "ready" | "error";
  graphError: string | null;
  selectedNode: GraphNode | null;
  rawGraph: RealityGraph;
  loadDetails: (id: string, options?: { force?: boolean }) => Promise<RealityDetails | null>;
  /** Fetch (or refetch) the runtime-transparency document for one Reality. */
  loadRuntime: (id: string, options?: { force?: boolean }) => Promise<RuntimeDocument | null>;
  /** Ask the server to re-run this Reality's prompt from a clean cache and compare. */
  verifyRuntime: (id: string) => Promise<VerificationRecord | null>;
  branch: (args: BranchArgs) => Promise<BranchResult | null>;
  buildConfig: () => BranchConfig;
  actions: StoreActions;
}

const StoreContext = createContext<StoreValue | null>(null);

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);
  const { graph, status: graphStatus, error: graphError, loadDetails } = useRealityGraph(
    state.conversationId,
    state.reloadKey,
  );

  // ---- boot: capabilities + health -------------------------------------
  useEffect(() => {
    let cancelled = false;
    getCapabilities()
      .then((caps) => {
        if (cancelled) return;
        dispatch({ type: "capabilities", capabilities: caps });
        return getHealth();
      })
      .then((health) => {
        if (!cancelled && health) dispatch({ type: "health", health });
      })
      .catch((error) => {
        if (!cancelled) dispatch({ type: "offline", error: String(error.message || error) });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // ---- persist the durable bits of the session -------------------------
  useEffect(() => {
    try {
      sessionStorage.setItem(
        SESSION_KEY,
        JSON.stringify({
          conversationId: state.conversationId,
          selectedId: state.selectedId,
          graphStyle: state.graphStyle,
          config: state.config,
        }),
      );
    } catch {
      /* private mode: persistence is a convenience, not a requirement */
    }
  }, [state.conversationId, state.selectedId, state.graphStyle, state.config]);

  // ---- keep the selection valid as the graph changes -------------------
  useEffect(() => {
    const nodes = graph.nodes;
    if (!nodes.length) {
      if (state.selectedId !== null) dispatch({ type: "select", id: null });
      return;
    }
    if (!state.selectedId || !nodes.some((n) => n.id === state.selectedId)) {
      // Newest reality first: that is what a user expects to land on after generating.
      dispatch({ type: "select", id: nodes[nodes.length - 1].id });
    }
  }, [graph.nodes, state.selectedId]);

  // ---- fetch details for the selected Reality --------------------------
  const selectedId = state.selectedId;
  useEffect(() => {
    if (selectedId) loadDetails(selectedId);
  }, [selectedId, loadDetails]);

  // ---- fetch every Reality document, not only the selected one ---------
  //
  // Chat and Explore render one card per Reality, and a card's text comes from that
  // Reality's own document. Loading only the selection left every other card reading
  // "(text not loaded)" — measured at 2 of 6 cards in the Phase 1.6 audit — which made the
  // primary conversational surface unable to show the conversation.
  //
  // The work is bounded and deduplicated rather than fired all at once:
  //   * `loadDetails` is a no-op for a node that is ready or already in flight, and the hook
  //     keeps one in-flight request per id, so a refresh cannot double-fetch;
  //   * `PREFETCH_CONCURRENCY` caps how many run at once, so a 200-Reality conversation
  //     queues instead of opening 200 sockets;
  //   * the effect depends on the *set of ids still needing a document*, not on `graph`,
  //     because `graph` changes identity on every `details:ok` and would otherwise restart
  //     the workers once per document.
  const pendingDetailIds = useMemo(
    () => graph.nodes.filter((n) => n.details_status === "idle").map((n) => n.id),
    [graph.nodes],
  );
  const pendingKey = pendingDetailIds.join(",");
  useEffect(() => {
    if (!pendingKey) return undefined;
    const queue = pendingKey.split(",");
    let cancelled = false;
    const worker = async () => {
      // Re-read the queue each turn: another worker may have drained it.
      while (!cancelled) {
        const id = queue.shift();
        if (id === undefined) return;
        await loadDetails(id);
      }
    };
    const workers = Math.min(PREFETCH_CONCURRENCY, queue.length);
    void Promise.all(Array.from({ length: workers }, worker));
    return () => {
      cancelled = true;
    };
  }, [pendingKey, loadDetails]);

  const selectedNode = useMemo(
    () => graph.nodes.find((n) => n.id === selectedId) || null,
    [graph.nodes, selectedId],
  );

  // ---- config payload --------------------------------------------------
  const buildConfig = useCallback((): BranchConfig => {
    const caps = state.capabilities;
    if (!caps) throw new ApiError("capabilities have not loaded yet");
    const { alpha, layer, stream, temperature } = state.config;
    const interventions =
      alpha > 0
        ? [
            {
              label: `alpha ${alpha.toFixed(2)} · L${layer} · ${stream}`,
              kind: "activation_steer",
              target: {
                model_family: caps.family,
                layers: [layer],
                stream,
                positions: { scope: "generated", applies_at: "every_step" },
              },
              alpha,
              vector_ref: `vec:ui:L${layer}:${stream}`,
              provenance: { source: "ui_control_surface" },
            },
          ]
        : [];
    return {
      model_id: caps.model_id,
      model_revision: caps.revision,
      tokenizer_hash: caps.tokenizer_hash,
      precision: caps.precision,
      interventions,
      temperature: temperature || 0,
    };
  }, [state.capabilities, state.config]);

  const latestRef = useRef<{ state: AppState; graph: RealityGraph }>({ state, graph });
  latestRef.current = { state, graph };

  // ---- the one write path ---------------------------------------------
  /**
   * @param {{prompt: string, relation?: string, parentId?: string|null}} args
   *
   * Prices first, then executes with the echoed digest. A refusal is surfaced with the
   * compiler's own sentence; no phantom branch is created on failure.
   */
  // ---- runtime transparency ------------------------------------------------
  //
  // Fetched per Reality and cached, because the document is a property of a stored run and
  // does not change unless the user asks for a verification. `force` is what the verify
  // action uses to pick up the record it just produced.
  const loadRuntime = useCallback(
    async (id: string, options: { force?: boolean } = {}): Promise<RuntimeDocument | null> => {
      const { force = false } = options;
      const known = latestRef.current.state;
      if (!force && (known.runtimeStatus[id] === "ready" || known.runtimeStatus[id] === "loading")) {
        return known.runtime[id] ?? null;
      }
      dispatch({ type: "runtime:loading", id });
      try {
        const runtime = await getRuntime(id);
        dispatch({ type: "runtime:ready", id, runtime });
        return runtime;
      } catch (error) {
        const message = (error as { message?: string })?.message || "unknown error";
        dispatch({ type: "runtime:error", id, error: message });
        return null;
      }
    },
    [],
  );

  const verifyRuntime = useCallback(
    async (id: string): Promise<VerificationRecord | null> => {
      dispatch({ type: "busy", busy: true });
      try {
        const record = await verifyReuse(id);
        // Refetch rather than patching the cache: the server decides what the document
        // contains, and the client must not assemble a verification block of its own.
        await loadRuntime(id, { force: true });
        return record;
      } catch (error) {
        dispatch({
          type: "notice",
          notice: {
            kind: "error",
            title: "Verification not possible",
            message:
              (error as { message?: string })?.message ||
              "the server refused to verify this run",
            detail: ((error as { body?: unknown })?.body ?? undefined) as NoticeDetail | undefined,
          },
        });
        return null;
      } finally {
        dispatch({ type: "busy", busy: false });
      }
    },
    [loadRuntime],
  );

  const branch = useCallback(
    async ({
      prompt, relation, parentId = null, continueFromParent = false,
    }: BranchArgs): Promise<BranchResult | null> => {
      const { state: s } = latestRef.current;
      dispatch({ type: "plan:pricing" });
      try {
        const payload: BranchPayload = {
          conversation_id: s.conversationId,
          prompt,
          config: buildConfig(),
          max_new_tokens: s.config.maxNewTokens,
          parent_reality_id: parentId,
          relation: parentId ? relation || "fork" : "root",
          guardrail_threshold: s.config.guardrail,
          with_guardrail: true,
          // Phase 1.2: the server resolves the parent's exact token ids. The client sends
          // text only, and only the text the user typed.
          ...(continueFromParent ? { continue_from_parent: true } : {}),
        };
        const { plan, result } = await runBranch(payload, {
          onPriced: (priced) => dispatch({ type: "plan:priced", plan: priced }),
        });
        dispatch({ type: "plan:executing" });
        dispatch({
          type: "plan:done",
          selectedId: result.reality.reality_id,
          plan: result.plan,
          // Observed, from the Reality the engine wrote - never from the plan.
          execution: {
            realityId: result.reality.reality_id,
            planDigest: result.plan.digest,
            cacheMode: result.reality.execution?.cache?.mode ?? "unknown",
            cacheFromToken: result.reality.execution?.cache?.from_token ?? null,
            checkpointId: result.reality.execution?.cache?.checkpoint_id ?? null,
          },
        });
        // Fetch the runtime record for the run that just finished, so the notice's
        // planned-vs-observed verdict is the server's, not a second implementation of the
        // same rule in the browser.
        void loadRuntime(result.reality.reality_id, { force: true });
        return result;
      } catch (error) {
        // A refusal is an outcome the compiler decided, so it is shown with the compiler's own
        // sentence. Anything else is a transport/programming error and is labelled as one —
        // the two are never merged into a generic "something went wrong".
        if (error instanceof Refusal) {
          dispatch({
            type: "plan:failed",
            notice: {
              kind: "refusal",
              title: "Refused by the compiler",
              message: error.detail?.detail || error.message,
              detail: error.detail as unknown as NoticeDetail,
            },
          });
        } else {
          const err = error as { message?: string; body?: unknown } | undefined;
          dispatch({
            type: "plan:failed",
            notice: {
              kind: "error",
              title: "Request failed",
              message: err?.message || "unknown error",
              detail: err?.body as NoticeDetail | undefined,
            },
          });
        }
        return null;
      }
    },
    [buildConfig, loadRuntime],
  );

  const value = useMemo(
    () => ({
      state,
      dispatch,
      graph: graph.nodes,
      edges: graph.edges,
      graphStatus,
      graphError,
      selectedNode,
      rawGraph: graph,
      loadDetails,
      loadRuntime,
      verifyRuntime,
      branch,
      buildConfig,
      actions: {
        setMode: (mode: Mode) => dispatch({ type: "mode", mode }),
        setStyle: (style: string) => dispatch({ type: "style", style }),
        select: (id: string | null) => dispatch({ type: "select", id }),
        setConfig: (patch: Partial<ControlConfig>) => dispatch({ type: "config", patch }),
        setCompare: (slot: "a" | "b", id: string | null) => dispatch({ type: "compare:set", slot, id }),
        swapCompare: () => dispatch({ type: "compare:swap" }),
        clearCompare: () => dispatch({ type: "compare:clear" }),
        clearNotice: () => dispatch({ type: "notice:clear" }),
        setParent: (id: string | null, relation?: "continuation" | "fork") =>
          dispatch({ type: "parents", id, relation }),
        setDraft: (text: string) => dispatch({ type: "draft", text }),
        requestManuscriptAppend: (id: string) => dispatch({ type: "manuscript:append", id }),
        clearManuscriptAppend: () => dispatch({ type: "manuscript:appended" }),
        seedComposer: (text: string) => dispatch({ type: "composer:seed", text }),
        newConversation: () => dispatch({ type: "new-conversation" }),
        openConversation: (id: string | null) => dispatch({ type: "open-conversation", id }),
        refresh: () => dispatch({ type: "refresh" }),
      },
    }),
    [state, graph, graphStatus, graphError, selectedNode, loadDetails, loadRuntime,
     verifyRuntime, branch, buildConfig],
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

export function useStore() {
  const context = useContext(StoreContext);
  if (!context) throw new Error("useStore must be used inside <StoreProvider>");
  return context;
}

/** Convenience: the selected Reality's details, or null while they load. */
export function useSelectedDetails() {
  const { selectedNode } = useStore();
  return selectedNode?.details ?? null;
}
