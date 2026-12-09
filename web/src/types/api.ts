/**
 * Wire types for the NOEMA API.
 *
 * Every interface here was transcribed from a live response of the routes in `api/app.py`,
 * not from a schema document and not from what the UI would prefer the server to say. Field
 * names are the server's field names; where the server uses a name this UI would not have
 * chosen (`relation.parent_ids` rather than `parent_ids`, `content.token_ids` rather than
 * `tokens`) the server's name is kept so a mismatch becomes a compile error rather than a
 * silent `undefined` at runtime.
 *
 * Optionality is honest: a key marked `?` is one that the server omits or sends as `null` in
 * a real case observed during the audit. A key that is always present is not marked optional
 * even where the value can itself be null (`seed: number | null`).
 */

// --------------------------------------------------------------------- health

export interface Health {
  status: string;
  simulated: boolean;
  adapter: string;
  model: string;
}

/**
 * The capability envelope. This is the whole vocabulary of what the control surface is
 * allowed to offer: if a stream, layer or alpha is not listed here, the UI must not present
 * a control for it. `simulated` is what drives the "simulated" badge, never a guess.
 */
export interface Capabilities {
  model_id: string;
  family: string;
  revision: string;
  precision: string;
  tokenizer_hash: string;
  weight_hash: string;
  supported_kinds: string[];
  supported_streams: string[];
  supported_layers: number[];
  alpha_envelope: [number, number];
  kv_reuse_after_edit: string[];
  per_sequence_interventions: boolean;
  batch_isolated: boolean;
  simulated: boolean;
  /* ---- Phase 1.1: published by the adapter, previously untyped here ---- */
  /** Checkpoint kinds the adapter can *write*. Not a claim that each can be restored. */
  checkpoint_kinds?: string[];
  /** Whether the adapter's stream bindings were verified against the architecture. */
  architecture_verified?: boolean;
  /** How attention-score streams are exposed: `unavailable` means interventions there are
   *  refused rather than installed inert. */
  attn_stream_semantics?: string;
  layer_count?: number;
  hidden_size?: number;
  /** Attention heads. `kv_heads` is the key/value count; when it is smaller than `heads`
   *  the model is grouped-query and the cache geometry follows `kv_heads`. */
  heads?: number;
  kv_heads?: number | null;
  positional_encoding?: string | null;
  vocab_size?: number;
  tokenizer_revision?: string;
}

// --------------------------------------------------------------------- graph

export type RealityState = "completed" | "paused" | "failed" | "running";
export type RelationKind = "root" | "continuation" | "fork" | "retry";

export type GraphClusterKind = "cycle" | "parents" | "siblings" | "root";

/** One branch group derived from `cycle_id`, then parent, then recorded siblings. */
export interface GraphCluster {
  key: string;
  kind: GraphClusterKind;
  cycle_id: string | null;
  node_ids: string[];
  representative_id: string;
  count: number;
}

/** One node of `GET /api/graph/{conversation_id}`. Index only: no text, no coordinates. */
export interface GraphNode {
  id: string;
  label: string;
  state: string;
  turn_index: number;
  relation: RelationKind | string;
  config_hash: string;
  cache_mode: string;
  gen_tokens: number;
  parent_ids: string[];
  simulated: boolean;
  /* ---- graphview parity: present on both filtered and unfiltered responses ---- */
  reality_id?: string;
  sibling_ids?: string[];
  cycle_id?: string | null;
  alpha?: number;
  steered?: boolean;
  tokens?: number;
  hidden_children?: number;
}

export interface GraphEdge {
  from: string;
  to: string;
  kind: string;
}

export interface GraphIndex {
  conversation_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  clusters?: GraphCluster[];
}

// --------------------------------------------------------------------- reality

export interface PositionMask {
  intervention_id: string;
  layer: number;
  stream: string;
  token_range: [number, number];
  alpha_raw: number;
  applies_at: string;
}

export interface ModelIdentity {
  id: string;
  family: string;
  revision: string;
  weight_hash: string;
  tokenizer_revision: string;
  tokenizer_hash: string;
  precision: string;
}

export interface GenerationSettings {
  sampling: {
    mode: string;
    temperature: number;
    top_p: number;
    seed: number | null;
  };
  max_new_tokens: number;
  stop_reason: string | null;
}

export interface ExecutionStep {
  step: number;
  alpha: number;
  top1: number;
  margin: number;
  guardrail: string | null;
}

/** One detector reading. It measures token-id repetition, not meaning or quality. */
export interface GuardrailRecord {
  action: string;
  detector: string;
  note: string;
  scope: string;
  step: number;
  threshold: number;
  tripped: boolean;
  value: number;
}

export interface ExecutionRecord {
  runtime: {
    adapter: string;
    version: string;
    engine: string;
    engine_version: string | null;
    cuda: string | null;
  };
  device: {
    gpu: string | null;
    vram_gb: number | null;
    count: number;
    class: string;
  };
  batch: {
    size: number;
    sequence_index: number;
    siblings_in_batch: number;
    sequential: boolean;
  };
  cache: {
    /** `none` | `recomputed` | `reused` — whether prefix state was rebuilt or shared. */
    mode: string;
    from_token: number | null;
    checkpoint_id: string | null;
  };
  steps: ExecutionStep[];
}

export interface RealityContent {
  prompt_ids_digest: string;
  position_ids_digest: string;
  attention_mask_digest: string;
  prompt_token_ids: number[];
  token_ids: number[];
  text: string;
  start_token: number;
  end_token: number;
}

/** `GET /api/reality/{reality_id}` — the full record behind one node. */
export interface Reality {
  reality_id: string;
  schema_version: string;
  conversation_id: string;
  turn_index: number;
  label: string;
  relation: {
    type: RelationKind | string;
    parent_ids: string[];
    fork_at_token: number | null;
    sibling_ids: string[];
    cycle_id: string | null;
  };
  model: ModelIdentity;
  generation: GenerationSettings;
  config: {
    config_hash: string;
    resolved: {
      position_masks: PositionMask[];
      fingerprint: string;
    };
  };
  execution: ExecutionRecord;
  content: RealityContent;
  validation: {
    control_cards: unknown[];
    flags: unknown[];
    /** `exact` | `config_equivalent` | `approximate` | `unavailable`. */
    replayable: string;
    /**
     * The server's own sentence explaining the verdict — completion first, fault second,
     * decoding strategy third. Derived at read time from the recorded run, never guessed by
     * the client, and never narrowed to "sampled" when sampling was not the reason.
     */
    replay_note?: string;
    /** The recorded facts the verdict rests on. */
    replay_basis?: {
      state?: string;
      stop_reason?: string | null;
      sampling?: string;
      temperature?: number;
      fault_kind?: string | null;
    };
  };
  /** Lifecycle state of the Reality itself (`planned` … `completed` / `paused` / `failed`). */
  state: string;
  fault: { kind?: string; detail?: string; recovered_from?: string | null; attempts?: number } | null;
  guardrail: {
    max_repeat_ratio?: number | null;
    scope?: string;
    records?: GuardrailRecord[];
  } | null;
  cost: {
    prompt_tokens?: number;
    gen_tokens?: number;
    gpu_ms?: number | null;
    usd?: number | null;
    prefill_ms?: number | null;
    ttft_ms?: number | null;
    decode_ms_per_token?: number | null;
  } | null;
  /**
   * The plan this run executed, persisted with the document (Phase 1.1).
   *
   * `null` means the plan was not recorded - a document written before plans were persisted,
   * or a run that never reached planning. It does not mean "no plan".
   */
  executed_plan?: ExecutedPlan | null;
  /** Raw token provenance, as written by the engine. `{}` means not recorded. */
  token_provenance?: Record<string, unknown>;
  /** Invariant ids the run was checked against, e.g. `["I-1","I-3"]`. */
  invariants: string[] | null;
  simulated: boolean;
  created_at?: number;
  completed_at?: number | null;
}

/** One entry of `GET /api/reality/{id}/siblings`. */
export interface SiblingSummary {
  reality_id: string;
  label: string;
  text: string;
  config_hash: string;
  state: string;
  stop_reason: string | null;
  simulated: boolean;
}

export interface SiblingsResponse {
  reality_id: string;
  siblings: SiblingSummary[];
}

/** One turn of `GET /api/conversation/{id}`. Carries prose; the graph index does not. */
export interface ConversationTurn {
  reality_id: string;
  turn_index: number;
  label: string;
  state: string;
  relation: RelationKind | string;
  parent_ids: string[];
  text: string;
  stop_reason: string | null;
  simulated: boolean;
}

export interface ConversationResponse {
  conversation_id: string;
  count: number;
  turns: ConversationTurn[];
}

// --------------------------------------------------------------------- compare

/** `GET /api/compare?a=&b=`. `differing_fields` is rendered verbatim, never recomputed. */
export interface CompareResponse {
  a: string;
  b: string;
  differing_fields: string[];
  same_config: boolean;
  shared_generated_tokens: number;
  divergence_token: number | null;
  same_model: boolean;
  a_replayable: string;
  b_replayable: string;
}

// --------------------------------------------------------------------- branch

export type PlanKind = "reuse" | "recompute" | "reject";

/** Returned by `POST /api/branch` with `dry_run: true`. Nothing is persisted. */
export interface PlanResponse {
  kind: PlanKind;
  from_token: number | null;
  reasons: string[];
  dirty_sites: [number, string, number][];
  disclosures: string[];
  digest: string;
  estimated_cost_ms: number | null;
  tokens_to_recompute: number;
  /** Where the dirty analysis found the first change. A diagnostic, not the resume point. */
  analysis_from_token?: number | null;
  /** What execution will really do with the cache, in positions. */
  coverage?: PlanCoverage | null;
  simulated: boolean;
}

/** How the request's prompt sits against what the cache actually holds. */
export type CacheRelation =
  | "none"
  | "prefix"
  | "exact"
  | "extension"
  | "diverged"
  | "incompatible";

/** Positions, not adjectives: reused + rebuilt must equal the request's length. */
export interface PlanCoverage {
  covered_tokens: number;
  request_tokens: number;
  relation: CacheRelation;
  resume_from: number;
  tokens_to_rebuild: number;
  reusable_tokens: number;
  crop_from_token: number | null;
  source: "none" | "recorded" | "live_handle" | "checkpoint";
}

/** The `detail` of a 422 from `POST /api/branch`. A compiler refusal, not a crash. */
export interface RefusalDetail {
  code: string;
  detail: string;
  reasons?: string[];
  reality_id?: string;
  plan?: PlanResponse;
}

/** Returned by `POST /api/branch` with `dry_run: false` and the echoed digest. */
export interface BranchResponse {
  reality: Reality;
  plan: PlanResponse;
  tokens: number[];
  guardrail_records: Record<string, unknown>[];
  simulated: boolean;
}

export interface ReplayResponse {
  reality_id: string;
  replayable: string;
  tokens?: number[];
  detail?: string;
}

// --------------------------------------------------------------------- runtime

/**
 * The plan a stored Reality actually executed.
 *
 * Structurally the same information as `PlanResponse`, but it is a *record of a decision
 * already taken*, not a proposal: it is read-only history and must never be presented as
 * something that might still happen.
 */
export interface ExecutedPlan {
  kind: PlanKind;
  from_token: number | null;
  reasons: string[];
  disclosures: string[];
  digest: string;
  tokens_to_recompute: number;
  estimated_cost_ms: number | null;
  analysis_from_token?: number | null;
  coverage: PlanCoverage | null;
}

/** Named checkpoint states. A boolean would collapse "written", "restorable" and "verified". */
export type CheckpointState =
  | "durable_kv_cache"
  | "metadata_only"
  | "hidden_serialized"
  | "hidden_unverified"
  | "absent"
  | "unavailable"
  | "expired"
  | "corrupt"
  | "incompatible"
  | "rejected";

/** What the checkpoint named by `Reality.checkpoint_id` actually is. Metadata only. */
export interface CheckpointBlock {
  state: CheckpointState;
  /** One sentence the UI may print verbatim. Never empty. */
  state_detail: string;
  checkpoint_id: string | null;
  kind?: string;
  token_position?: number;
  size_bytes?: number;
  created_at?: number;
  expires_at?: number | null;
  pinned?: boolean;
  model_compatible?: boolean;
  config_compatible?: boolean;
  kv_shape?: {
    layers: number;
    heads: number;
    head_dim: number;
    seq_len: number;
    dtype: string;
  } | null;
  /** False for every state except `durable_kv_cache`. Always present. */
  restorable: boolean;
  explanation?: string;
  recorded_by_engine?: boolean;
  reason?: string | null;
  source: string;
}

/** What the runtime observed, read from the Reality the engine wrote after execution. */
export interface ActualExecution {
  observed: "reused" | "recomputed" | "none" | "unknown";
  cache_from_token: number | null;
  checkpoint_id: string | null;
  restored_from_checkpoint: boolean;
  restore_source: string | null;
  restored_checkpoint: {
    checkpoint_id: string;
    kind: string;
    token_position: number;
    size_bytes: number;
  } | null;
  cropped: {
    cache_covered_tokens: number;
    cropped_to_tokens: number;
    reason: string;
  } | null;
  reuse_declined: { reason: string; detail?: string } | null;
  prompt_tokens: number;
  generated_tokens: number;
  prompt_tokens_after_resume: number | null;
  state: string | null;
}

/** Whether the runtime did what the compiler priced. A disagreement is reported, not fixed. */
export interface PlanAgreement {
  comparable: boolean;
  agree: boolean | null;
  planned_kind?: PlanKind;
  planned_implies?: string | null;
  observed?: string;
  reason?: string;
  explanation?: string;
}

/** A verification that actually ran. Absent means none did - never "not needed". */
export interface VerificationRecord {
  kind: string;
  reality_id: string;
  clean_reality_id: string;
  verified: boolean;
  recorded_tokens: number[];
  clean_tokens: number[];
  shared_prefix_tokens: number;
  first_divergence: number | null;
  method: string;
  cost: { extra_generations: number; prompt_tokens: number; generated_tokens: number };
  caveat?: string | null;
  created_at: number;
}

export interface RuntimeEvent {
  kind: string;
  [key: string]: unknown;
}

/** `GET /api/reality/{id}/runtime` — planned, actual, checkpoint, verification, sources. */
export interface RuntimeDocument {
  reality_id: string;
  planned: {
    recorded: boolean;
    reason?: string;
    kind?: PlanKind;
    from_token?: number | null;
    reasons?: string[];
    disclosures?: string[];
    digest?: string;
    tokens_to_recompute?: number;
    estimated_cost_ms?: number | null;
    analysis_from_token?: number | null;
    coverage: PlanCoverage | null;
  };
  actual: ActualExecution;
  agreement: PlanAgreement;
  checkpoint: CheckpointBlock;
  events: RuntimeEvent[];
  verification: VerificationRecord | null;
  /** Phase 1.2: how this run's prompt ids were obtained. */
  tokens?: TokenProvenance;
  sources: Record<string, string>;
  notes: string[];
}

// --------------------------------------------------------------------- config

/**
 * The intervention spec the compiler accepts. Mirrors `InterventionSpec` in
 * `core/schema/intervention.py`; only the fields the UI actually sets are required here.
 */
export interface InterventionSpec {
  label: string;
  kind: string;
  target: {
    model_family: string;
    layers: number[];
    stream: string;
    positions: { scope: string; applies_at: string };
  };
  alpha: number;
  vector_ref: string;
  provenance: { source: string };
}

/** The `Config` model the branch route requires. All five identity fields are mandatory. */
export interface BranchConfig {
  model_id: string;
  model_revision: string;
  tokenizer_hash: string;
  precision: string;
  interventions: InterventionSpec[];
  temperature: number;
}

export interface BranchPayload {
  conversation_id: string;
  prompt: string;
  config: BranchConfig;
  max_new_tokens: number;
  parent_reality_id: string | null;
  relation: string;
  guardrail_threshold: number;
  with_guardrail: boolean;
  /**
   * Phase 1.2. When true, `prompt` is the text to *append* after the parent Reality's stored
   * token ids; the server reads that sequence itself, so nothing is re-tokenised from
   * accumulated text. Omitted (or false) keeps the pre-1.2 meaning: `prompt` is the whole
   * prompt and is tokenised as given.
   */
  continue_from_parent?: boolean;
  /** Optional explicit sequence. Validated against the parent's stored ids; never trusted. */
  prompt_token_ids?: number[] | null;
  /** Optional staleness guard: fail if the parent no longer holds this many tokens. */
  expect_parent_token_count?: number | null;
}

/** How a run's prompt ids were obtained (`GET /api/reality/{id}/runtime` → `tokens`). */
export interface TokenProvenance {
  recorded: boolean;
  /** Present only when `recorded`. Absent on documents written before Phase 1.2. */
  source?: string;
  /**
   * `true` only when the ids came from a stored sequence or validated client ids;
   * `false` when the run re-tokenised text; `null`/absent when provenance was not recorded —
   * which is *not* the same as either.
   */
  exact?: boolean | null;
  reason?: string;
  parent_reality_id?: string | null;
  parent_token_count?: number | null;
  appended_tokens?: number | null;
  prompt_tokens?: number | null;
  tokenizer_hash?: string;
  model_id?: string;
  model_revision?: string;
  sequence_digest?: string;
  /** True when the run re-tokenised text. The UI must say so rather than imply exactness. */
  reconstructed_from_text?: boolean;
}

/**
 * The verdict for one highlight, from `POST /api/reality/{id}/selection`.
 *
 * Five statuses, and three of them are refusals: a highlight is only a token checkpoint when
 * the server can prove both offsets are boundaries of the sequence it already stored.
 */
export type SelectionStatus =
  | "verified_span"
  | "unaligned"
  | "text_mismatch"
  | "out_of_range"
  | "unverifiable";

export interface SelectionVerdict {
  status: SelectionStatus;
  reason: string;
  reality_id?: string | null;
  selection: { start: number; end: number; chars: number };
  token_start: number | null;
  token_end: number | null;
  absolute_token_start: number | null;
  absolute_token_end: number | null;
  token_count: number | null;
  at_end: boolean;
  nearest: { token_start: number; token_end: number } | null;
  base_offset?: number;
  continuable: boolean;
  actions: {
    inspect_tokens: boolean;
    explore_as_prompt: boolean;
    continue_at_selection: boolean;
    continue_from_reality: boolean;
    fork_at_selection: boolean;
  };
}

/** The manuscript: segments with authorship the server maintains. */
export type SegmentKind = "user" | "generated" | "edited";

export interface DocumentSegment {
  id: string;
  kind: SegmentKind;
  text: string;
  reality_id: string | null;
  /** Absolute indices into that Reality's stored token sequence. Null once edited. */
  token_span: { start: number; end: number } | null;
  exact_tokens: boolean;
  created_at: number;
  edited_at: number | null;
}

export interface DocumentHistoryEntry {
  revision: number;
  at: number;
  op: string;
  segment_id: string | null;
  digest: string;
  dropped_token_span?: boolean;
}

export interface ManuscriptDocument {
  schema: string;
  document_id: string;
  conversation_id: string;
  title: string;
  created_at: number;
  updated_at: number;
  revision: number;
  segments: DocumentSegment[];
  history: DocumentHistoryEntry[];
}

export interface DocumentSummary {
  document_id: string;
  conversation_id?: string;
  title?: string;
  revision?: number;
  updated_at?: number;
  segments?: number;
  generated?: number;
  edited?: number;
  user?: number;
  words?: number;
  unreadable?: boolean;
}

/* ---------------------------------------------------------------- decision gate */

export interface DecisionStatus {
  mode: string;
  policy: string;
  provider: { provider: string; ready: boolean; state: string; detail?: string } | null;
  capabilities: unknown | null;
  fallback: { provider: string; ready: boolean; detail: string };
}

export interface DecisionOutcome {
  request_id: string;
  mode: string;
  result: {
    status: string;
    decision?: { label?: string | null; probabilities?: Record<string, number>; prediction_set?: string[]; confidence?: number | null };
    prediction_set?: string[];
    warnings?: string[];
  };
  verdict: { status: string; label: string | null; actionable: boolean; reasons: string[] };
  fallback_used: boolean;
  provider_error: string | null;
  deterministic_label: string | null;
  /**
   * True only in `suggest` mode when the policy gate approved the answer. In `shadow` and
   * `disabled` modes it is always false, by construction — the interface must never present a
   * shadow decision as something it may act on.
   */
  actionable: boolean;
}

export interface DecisionPreviewRequest {
  user_request: string;
  current_mode?: "chat" | "explore" | "graph" | "compare";
  selected_reality_count?: number;
  selected_reality_types?: string[];
  context_summary?: string;
  has_runtime_selection?: boolean;
  deadline_ms?: number;
}
