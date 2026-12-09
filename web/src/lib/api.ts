/**
 * API client. Every call reconciles against the real FastAPI routes in `api/app.py`.
 *
 * Deliberate choices, each of which corresponds to a documented behaviour of the backend:
 *
 * 1. **Pricing before executing.** `POST /api/branch` with `dry_run: true` returns the
 *    compiler's plan and a digest; the client echoes that digest back to execute. The server
 *    rejects a mismatch with 409 PLAN_CHANGED. We therefore *always* price first and treat a
 *    digest mismatch as a bug in this file, not as a retry to swallow.
 * 2. **Refusals are outcomes, not exceptions to hide.** A rejected plan comes back as HTTP
 *    422 whose `detail` is the compiler's reason. `postBranch` throws a `Refusal` that carries
 *    the structured detail, so the UI can show the compiler's own sentence.
 * 3. **Errors never become silence.** Anything unexpected throws `ApiError`; callers must
 *    render it. No call in this file resolves with a fabricated success.
 */

import type {
  BranchPayload,
  BranchResponse,
  Capabilities,
  CompareResponse,
  ConversationResponse,
  GraphIndex,
  Health,
  PlanResponse,
  Reality,
  RefusalDetail,
  ReplayResponse,
  RuntimeDocument,
  SiblingsResponse,
  VerificationRecord,
  SelectionVerdict,
  DocumentSummary,
  ManuscriptDocument,
  DecisionOutcome,
  DecisionPreviewRequest,
  DecisionStatus,
} from "../types/api";

const BASE = ""; // same origin: the static server proxies /api/* to the API

export class ApiError extends Error {
  status?: number;
  url?: string;
  body?: unknown;

  constructor(
    message: string,
    init: { status?: number; url?: string; body?: unknown } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = init.status;
    this.url = init.url;
    this.body = init.body;
  }
}

/** A refusal decided by the compiler: structured, expected, and shown verbatim. */
export class Refusal extends Error {
  code: string;
  detail: RefusalDetail;
  status: number;
  url?: string;
  body?: unknown;

  constructor(
    detail: RefusalDetail,
    init: { status?: number; url?: string; body?: unknown } = {},
  ) {
    super(detail?.detail || detail?.code || "refused");
    this.name = "Refusal";
    this.code = detail?.code || detail?.reasons?.[0] || "REFUSED";
    this.detail = detail;
    this.status = init.status ?? 422;
    this.url = init.url;
    this.body = init.body;
  }
}

async function request<T>(
  path: string,
  init: { method?: string; body?: unknown; timeoutMs?: number } = {},
): Promise<T> {
  const { method = "GET", body, timeoutMs = 60000 } = init;
  const url = `${BASE}${path}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (error) {
    clearTimeout(timer);
    if ((error as Error).name === "AbortError") {
      throw new ApiError(`request timed out after ${timeoutMs}ms`, { url });
    }
    throw new ApiError(
      "cannot reach the NOEMA API — is the server running on port 8001?",
      { url, body: String(error) },
    );
  }
  clearTimeout(timer);

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = { detail: text.slice(0, 400) };
    }
  }

  if (!response.ok) {
    const payload = parsed as { detail?: unknown } | null;
    // A pydantic validation error arrives as a list of {loc, msg}; our own refusals arrive as
    // a structured object. Both are distinguished here so the UI can render a compiler
    // sentence when there is one and a field error when there is not.
    const detail = payload?.detail as unknown;
    if (response.status === 422 && detail && typeof detail === "object" && !Array.isArray(detail)) {
      throw new Refusal(detail as RefusalDetail, { status: 422, url, body: parsed });
    }
    const message = Array.isArray(detail)
      ? (detail as { loc?: (string | number)[]; msg?: string }[])
          .map((d) => `${(d.loc || []).join(".")}: ${d.msg}`)
          .join("; ")
      : typeof detail === "string"
        ? detail
        : (detail as RefusalDetail | undefined)?.detail || `HTTP ${response.status}`;
    throw new ApiError(message, { status: response.status, url, body: parsed });
  }
  return parsed as T;
}

// --------------------------------------------------------------------- reads

export const getHealth = () => request<Health>("/api/health");

export const getCapabilities = () => request<Capabilities>("/api/capabilities");

export const getGraph = (conversationId: string) =>
  request<GraphIndex>(`/api/graph/${encodeURIComponent(conversationId)}`);

export const getReality = (realityId: string) =>
  request<Reality>(`/api/reality/${encodeURIComponent(realityId)}`);

/**
 * What a stored Reality planned, what it actually did, and what its checkpoint really is.
 *
 * Composed by the server from the Reality document, the event log and the checkpoint store's
 * metadata. The client renders it and never recomputes a field: the whole point is that the
 * browser has no second opinion about what the runtime did.
 */
export const getRuntime = (realityId: string) =>
  request<RuntimeDocument>(`/api/reality/${realityId}/runtime`);

/**
 * Ask the server to re-run this Reality's prompt with no cache and compare the tokens.
 *
 * The only action that can make a run "verified", and deliberately an action: it costs one
 * more generation. A 422 means there was nothing to verify (the run reused no cache), which
 * is a refusal to report, not a failure.
 */
export async function verifyReuse(realityId: string): Promise<VerificationRecord> {
  return request<VerificationRecord>(`/api/reality/${realityId}/verify-reuse`, {
    method: "POST",
    timeoutMs: 120000,
  });
}

export const getSiblings = (realityId: string) =>
  request<SiblingsResponse>(`/api/reality/${encodeURIComponent(realityId)}/siblings`);

/**
 * `GET /api/conversation/{id}` — the legacy turns payload.
 *
 * Renamed in the Phase 1.12 audit: `getConversation` is now the conversation *summary* endpoint
 * (`/api/conversations/{id}`), and two exports under one name meant the later definition
 * silently won. The compiler caught it (TS2300); the names now say which endpoint each calls.
 */
export const getConversationTurns = (conversationId: string) =>
  request<ConversationResponse>(`/api/conversation/${encodeURIComponent(conversationId)}`);

export const getReplay = (conversationId: string, realityId: string) =>
  request<ReplayResponse>(
    `/api/conversation/${encodeURIComponent(conversationId)}/replay/${encodeURIComponent(realityId)}`,
  );

export const getCompare = (a: string, b: string) =>
  request<CompareResponse>(`/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);

// --------------------------------------------------------------------- writes

/**
 * Price a branch. Pure: no Reality is created, nothing is stored.
 * @returns {Promise<Object>} the PlanResponse, including its digest
 */
export async function priceBranch(payload: BranchPayload): Promise<PlanResponse> {
  return request<PlanResponse>("/api/branch", {
    method: "POST",
    body: { ...payload, dry_run: true },
  });
}

/**
 * Execute a branch that has already been priced, echoing the plan digest.
 *
 * The digest is not optional here on purpose. If it is missing the server would execute an
 * unpriced operation, which is exactly the gap the two-step flow exists to close.
 */
export async function executeBranch(
  payload: BranchPayload,
  digest: string,
): Promise<BranchResponse> {
  if (!digest) throw new ApiError("refusing to execute without a plan digest");
  return request<BranchResponse>("/api/branch", {
    method: "POST",
    body: { ...payload, dry_run: false, confirm_plan_digest: digest },
    timeoutMs: 120000,
  });
}

/**
 * Price then execute.
 *
 * Returns `{ plan, result }` on success. Throws `Refusal` when the compiler refused — in that
 * case `refusal.detail.plan` still holds the priced plan, so the UI can show the reason and
 * the disclosure sentence together.
 */
export async function runBranch(
  payload: BranchPayload,
  options: { onPriced?: (plan: PlanResponse) => void } = {},
): Promise<{ plan: PlanResponse; result: BranchResponse }> {
  const { onPriced } = options;
  const plan = await priceBranch(payload);
  onPriced?.(plan);
  const result = await executeBranch(payload, plan.digest);
  return { plan, result };
}

/* ------------------------------------------------------------------------- *
 * Phase 1.12 — conversations, attempts and retry.
 *
 * Every function here mirrors a route in `api/app.py` and stores nothing: the caller renders
 * what the server said. Error shapes are the server's: a refusal carries a stable `code`, so
 * the UI can phrase it without parsing a sentence.
 * ------------------------------------------------------------------------- */

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  title_source: "user" | "derived" | "derived_fallback" | "unavailable";
  reality_count: number;
  first_created_at: number;
  last_created_at: number;
  root_reality_id: string | null;
  states: Record<string, number>;
  hidden: boolean;
  warnings: string[];
}

export interface ConversationsList {
  conversations: ConversationSummary[];
  count: number;
  include_hidden: boolean;
  limit: number;
  offset: number;
}

export interface ConversationDetail extends ConversationSummary {
  turns: ConversationTurn[];
}

export interface ConversationTurn {
  reality_id: string;
  turn_index: number;
  label: string;
  state: string;
  relation: string;
  parent_ids: string[];
  text: string;
  stop_reason: string | null;
  gen_tokens: number;
  prompt_len: number;
  token_provenance: Record<string, unknown>;
  config_hash: string;
  simulated: boolean;
}

export interface AttemptView {
  attempt_id: string;
  conversation_id: string;
  parent_reality_id: string | null;
  parent_token_count: number | null;
  prompt_len: number;
  label: string;
  relation: string;
  status: "created" | "running" | "succeeded" | "failed" | "uncertain";
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  reality_id: string | null;
  fault_kind: string | null;
  fault_detail: string | null;
  uncertain_reason: string | null;
  retryable: boolean;
  retry_of_attempt_id: string | null;
  retried_by_attempt_id: string | null;
  plan_digest: string;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  const text = await response.text();
  const body: unknown = text ? JSON.parse(text) : null;
  if (!response.ok) {
    throw new ApiError(`${response.status} ${url}`, { status: response.status, url, body });
  }
  return body as T;
}

export function listConversations(includeHidden = false, limit = 200): Promise<ConversationsList> {
  const query = `?include_hidden=${includeHidden}&limit=${limit}`;
  return requestJson<ConversationsList>(`/api/conversations${query}`);
}

export function getConversation(conversationId: string): Promise<ConversationDetail> {
  return requestJson<ConversationDetail>(
    `/api/conversations/${encodeURIComponent(conversationId)}`,
  );
}

export function renameConversation(conversationId: string, title: string): Promise<ConversationSummary> {
  return requestJson<ConversationSummary>(
    `/api/conversations/${encodeURIComponent(conversationId)}`,
    { method: "PATCH", body: JSON.stringify({ title }) },
  );
}

export function hideConversation(conversationId: string): Promise<{ hidden: boolean }> {
  return requestJson<{ hidden: boolean }>(
    `/api/conversations/${encodeURIComponent(conversationId)}/hide`,
    { method: "POST" },
  );
}

export function unhideConversation(conversationId: string): Promise<{ hidden: boolean }> {
  return requestJson<{ hidden: boolean }>(
    `/api/conversations/${encodeURIComponent(conversationId)}/unhide`,
    { method: "POST" },
  );
}

export function exportConversation(conversationId: string): Promise<Record<string, unknown>> {
  return requestJson<Record<string, unknown>>(
    `/api/conversations/${encodeURIComponent(conversationId)}/export`,
  );
}

/** The attempt that produced a Reality, or `null` for records that predate attempts. */
export function getRealityAttempt(
  realityId: string,
): Promise<{ reality_id: string; attempt: AttemptView | null }> {
  return requestJson(`/api/reality/${encodeURIComponent(realityId)}/attempt`);
}

export interface RetryResult {
  attempt: AttemptView;
  original_attempt_id: string;
  reality: Reality;
  reality_id: string;
  plan_digest: string;
  reused_parent_id: string | null;
  tokens: number[];
  simulated: boolean;
}

/**
 * Retry a failed attempt. The server decides whether it is safe; a refusal arrives as a typed
 * `code` (ATTEMPT_IN_FLIGHT, ATTEMPT_UNCERTAIN, RETRY_PLAN_CHANGED, …) and must be shown
 * verbatim. This function never retries on its own.
 */
export function retryAttempt(attemptId: string): Promise<RetryResult> {
  return requestJson<RetryResult>(`/api/attempt/${encodeURIComponent(attemptId)}/retry`, {
    method: "POST",
  });
}

/* ==========================================================================
 * Phase 1.8 / 1.9 / 1.10 / 1.11 / 1.13 / 1.14 — clients for the newer routes.
 *
 * Every shape below mirrors a payload the backend actually produces; the corresponding
 * Python test that pins the shape is named in the comment so a drift is traceable rather
 * than mysterious. Nothing here invents a field the server does not send.
 * ======================================================================== */

/** `GET /api/steering` — pinned by tests/unit/test_api_payloads.py::test_steering_payload_makes_no_claim */
export interface SteeringDirection {
  direction_id: string;
  version: string;
  /** `measured_artefact` or `synthetic_placeholder`. The UI may not upgrade this. */
  source: "measured_artefact" | "synthetic_placeholder";
  status: "unmeasured" | "measured" | "failed" | "retired";
  layer: number;
  stream: string;
  hidden_width: number;
  vector_digest: string;
  derived_by: string;
  claim: string;
  /** The only sanctioned wording. See ADR-020. */
  badge: string;
  disclosure: string;
  measurement: {
    prompt_set_digest: string;
    prompts: number;
    alphas: number[];
    seeds: number;
    metric: string;
    axis: string;
    effect: number;
    failure_rate: number;
  } | null;
  notes: string;
}

export interface SteeringResponse {
  directions: SteeringDirection[];
  measured_any: boolean;
  phase: string;
  outcome: string;
}

export const getSteering = () => request<SteeringResponse>("/api/steering");

/** `GET /api/decision/shadow` — pinned by test_shadow_payload_is_labelled_as_not_applied */
export interface ShadowDecisionView {
  prompt: string;
  intent: string;
  confidence: number;
  alternatives: { intent: string; p: number }[];
  provider: string;
  model_version: string;
  latency_ms: number;
  fallback: boolean;
  fallback_reason: string;
  /** Always false. There is no code path that sets it. */
  applied: false;
  parsed_preview: Record<string, unknown>[];
  label: string;
}

export interface ShadowResponse {
  mode: { mode: "disabled" | "shadow"; enabled: boolean; applies_decisions: false };
  decisions: ShadowDecisionView[];
  count: number;
  disclosure: string;
}

export const getShadowDecisions = () => request<ShadowResponse>("/api/decision/shadow");

/** `GET /api/graph/{id}` with filters — pinned by test_graph_payload_filters_and_reports_a_count */
export interface GraphViewNode {
  reality_id: string;
  label: string;
  relation: string;
  state: string;
  parent_ids: string[];
  sibling_ids: string[];
  cycle_id: string | null;
  alpha: number;
  steered: boolean;
  tokens: number;
  hidden_children: number;
  turn_index: number;
}

export interface GraphViewResponse {
  conversation_id: string;
  nodes: GraphViewNode[];
  edges: { from: string; to: string; kind: string }[];
  hidden: Record<string, number>;
  matched: number;
  total: number;
  filter: {
    query: string;
    relations: string[];
    states: string[];
    alpha_min: number | null;
    alpha_max: number | null;
    steered_only: boolean;
    unsteered_only: boolean;
  };
  count_label: string;
}

export interface GraphViewQuery {
  q?: string;
  relation?: string[];
  state?: string[];
  collapse?: string[];
}

export function getGraphView(conversationId: string, query: GraphViewQuery = {}) {
  const params = new URLSearchParams();
  if (query.q) params.set("q", query.q);
  if (query.relation?.length) params.set("relation", query.relation.join(","));
  if (query.state?.length) params.set("state", query.state.join(","));
  if (query.collapse?.length) params.set("collapse", query.collapse.join(","));
  const suffix = params.toString();
  return request<GraphViewResponse>(
    `/api/graph/${encodeURIComponent(conversationId)}${suffix ? `?${suffix}` : ""}`,
  );
}

/** Fan-out — pinned by tests/unit/test_fanout.py and test_api_payloads.py */
export interface FanoutRequest {
  conversation_id: string;
  parent_reality_id: string;
  config: BranchPayload["config"];
  prompt?: string;
  n?: number | null;
  alphas?: number[] | null;
  temperatures?: number[] | null;
  seeds?: number[] | null;
  max_new_tokens?: number;
  budget?: number;
}

export interface FanoutPlan {
  parent_id: string;
  conversation_id: string;
  cycle_id: string;
  n: number;
  max_new_tokens: number;
  prompt_tokens: number;
  worst_case_tokens: number;
  budget: number;
  headroom: number;
  variants: { index: number; axes: Record<string, number>; label: string }[];
}

export interface FanoutResult {
  cycle_id: string;
  realities: Reality[];
  ids: string[];
  failures: { index: number; axes: Record<string, number>; code: string; detail: string }[];
  complete: boolean;
  comparisons: ComparisonResponse[];
  plan: FanoutPlan;
  run?: Record<string, unknown>;
}

export const planFanout = (body: FanoutRequest) =>
  request<FanoutPlan>("/api/fanout/plan", { method: "POST", body });

export const runFanout = (body: FanoutRequest) =>
  request<FanoutResult>("/api/fanout", { method: "POST", body, timeoutMs: 180000 });

/** Comparison — pinned by tests/unit/test_compare.py */
export interface ComparisonDelta {
  field: string;
  a: unknown;
  b: unknown;
  class: "identity" | "sampling" | "intervention" | "cache" | "lineage";
}

/**
 * One `difflib.SequenceMatcher` opcode: `[tag, a_start, a_end, b_start, b_end]`.
 * Character offsets index the full recorded text of each side, so a renderer can mark
 * only the spans that actually changed instead of re-diffing in the browser.
 */
export type TextOpcode = [
  tag: "equal" | "replace" | "delete" | "insert",
  a_start: number,
  a_end: number,
  b_start: number,
  b_end: number,
];

export interface ComparisonResponse {
  a: { reality_id: string; text: string };
  b: { reality_id: string; text: string };
  comparable: boolean;
  comparable_reason: string;
  tokens: {
    shared_prefix: number;
    a_len: number;
    b_len: number;
    first_divergence: number | null;
    identical: boolean;
    a_suffix: number[];
    b_suffix: number[];
  };
  text: { shared: string; a_only: string; b_only: string; opcodes: TextOpcode[] };
  deltas: ComparisonDelta[];
  explanation: string;
  /** Present when the graph could still join the two records. */
  lineage?: Record<string, unknown>;
}

export const getComparison = (a: string, b: string) =>
  request<ComparisonResponse>(
    `/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`,
  );

/* ---------------------------------------------------------------- streaming */

export interface RunEvent {
  run_id: string;
  seq: number;
  type:
    | "run.started"
    | "run.progress"
    | "run.cancel_requested"
    | "run.cancelled"
    | "run.completed"
    | "run.failed"
    | "run.rejected"
    | "run.waiting"
    | string;
  at: number;
  [key: string]: unknown;
}

export interface StreamHandle {
  /** Ask the server to stop. Honoured at the next boundary, and reported twice. */
  cancel: () => Promise<void>;
  /** Stop reading the stream locally, without touching the server. */
  close: () => void;
}

/**
 * Read `POST /api/branch/stream` as Server-Sent Events.
 *
 * The engine does not stream tokens — it returns a finished Reality — so these frames are the
 * *lifecycle* (started → progress → completed/cancelled/failed), and the route says so in an
 * SSE comment (`: streaming_real_tokens=false`). `onRealTokens` is reported from the stream
 * itself, never assumed: a UI that printed "streaming…" here would be describing something
 * that did not happen.
 */
export function streamBranch(
  payload: BranchPayload,
  handlers: {
    onEvent?: (event: RunEvent) => void;
    onComment?: (comment: string) => void;
    onError?: (error: ApiError) => void;
    onDone?: () => void;
  } = {},
): StreamHandle {
  const controller = new AbortController();
  let runId: string | null = null;

  const consume = async () => {
    let response: Response;
    try {
      response = await fetch(`${BASE}/api/branch/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
    } catch (error) {
      if ((error as Error).name !== "AbortError") {
        handlers.onError?.(new ApiError(`cannot reach the NOEMA API: ${String(error)}`, {}));
      }
      handlers.onDone?.();
      return;
    }
    if (!response.ok || !response.body) {
      handlers.onError?.(
        new ApiError(`stream refused (${response.status})`, { status: response.status }),
      );
      handlers.onDone?.();
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        // Frames are separated by a blank line; a partial frame stays in the buffer.
        let split = buffer.indexOf("\n\n");
        while (split >= 0) {
          const frame = buffer.slice(0, split);
          buffer = buffer.slice(split + 2);
          dispatch(frame);
          split = buffer.indexOf("\n\n");
        }
      }
    } catch (error) {
      if ((error as Error).name !== "AbortError") {
        handlers.onError?.(new ApiError(String(error), {}));
      }
    } finally {
      handlers.onDone?.();
    }

    function dispatch(frame: string) {
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith(":")) {
          handlers.onComment?.(line.slice(1).trim());
        } else if (line.startsWith("data:")) {
          data += line.slice(5).trim();
        }
      }
      if (!data) return;
      try {
        const event = JSON.parse(data) as RunEvent;
        if (event.run_id) runId = event.run_id;
        handlers.onEvent?.(event);
      } catch {
        handlers.onError?.(new ApiError("stream frame was not JSON", { body: data.slice(0, 200) }));
      }
    }
  };

  void consume();

  return {
    close: () => controller.abort(),
    cancel: async () => {
      if (!runId) return; // nothing to cancel yet; the caller shows the button as disabled
      await request<{ accepted: boolean }>(
        `/api/runs/${encodeURIComponent(runId)}/cancel`,
        { method: "POST" },
      );
    },
  };
}

/**
 * `POST /api/reality/{id}/selection` — is this highlight a position in the stored sequence?
 *
 * The alternative, and the one this client must never take, is to re-tokenise the highlighted
 * string locally and call the result "the same tokens". That is the lossy reconstruction
 * Phase 1.2 removed. The server decodes the ids it already has and answers with a verdict,
 * including the honest refusals.
 */
export function classifySelection(
  realityId: string,
  body: { start: number; end: number; text: string },
): Promise<SelectionVerdict> {
  return requestJson<SelectionVerdict>(
    `/api/reality/${encodeURIComponent(realityId)}/selection`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

/* ------------------------------------------------------------------ documents */

export function listDocuments(conversationId?: string): Promise<{ documents: DocumentSummary[] }> {
  const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
  return requestJson<{ documents: DocumentSummary[] }>(`/api/documents${query}`);
}

export function createDocument(conversationId: string, title = "Untitled"): Promise<ManuscriptDocument> {
  return requestJson<ManuscriptDocument>("/api/documents", {
    method: "POST",
    body: JSON.stringify({ conversation_id: conversationId, title }),
  });
}

export function getDocument(documentId: string): Promise<ManuscriptDocument> {
  return requestJson<ManuscriptDocument>(`/api/documents/${encodeURIComponent(documentId)}`);
}

export type DocumentOp =
  | { op: "append"; kind: "user"; text: string }
  | { op: "append"; kind: "generated"; reality_id: string }
  | { op: "edit"; segment_id: string; text: string }
  | { op: "remove"; segment_id: string }
  | { op: "rename"; title: string };

/**
 * `PATCH /api/documents/{id}` — the server owns the authorship rules.
 *
 * In particular, `append` with `kind: "generated"` sends only a Reality id: the text and the
 * token span come from the stored run, so a document cannot claim that a person's text was
 * model output.
 */
export function patchDocument(documentId: string, op: DocumentOp): Promise<ManuscriptDocument> {
  return requestJson<ManuscriptDocument>(`/api/documents/${encodeURIComponent(documentId)}`, {
    method: "PATCH",
    body: JSON.stringify(op),
  });
}

export function documentExportUrl(documentId: string): string {
  return `/api/documents/${encodeURIComponent(documentId)}/export`;
}

/* ------------------------------------------------------------------ decision gate */

/** `GET /api/decision/status` — what the decision subsystem actually is right now. */
export function getDecisionStatus(): Promise<DecisionStatus> {
  return requestJson<DecisionStatus>("/api/decision/status");
}

/**
 * `POST /api/decision/preview` — one decision cycle, with no side effects.
 *
 * It cannot create a Reality, plan a cache reuse or touch a checkpoint. In `shadow` and
 * `disabled` modes the answer is advisory by construction, and `actionable` is false.
 */
export function previewDecision(body: DecisionPreviewRequest): Promise<DecisionOutcome> {
  return requestJson<DecisionOutcome>("/api/decision/preview", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
