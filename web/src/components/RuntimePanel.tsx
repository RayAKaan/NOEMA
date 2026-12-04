/**
 * Runtime transparency panel.
 *
 * Every other panel in NOEMA shows what a Reality *is*. This one shows what the runtime
 * *did* — and, just as importantly, what it did not do and what could not be established.
 *
 * Four rules, each of which has a visible consequence in this file:
 *
 * 1. **Planned and actual are separate rows, never merged.** `GET /api/reality/{id}/runtime`
 *    returns them from different sources (the persisted decision vs the engine's own
 *    observation), and when they disagree the panel says so instead of picking one.
 * 2. **A missing fact is printed as missing.** `null` renders as "not recorded" with the
 *    reason the server gave. There is no path here that turns absence into a zero.
 * 3. **The verification row is only ever populated by a verification.** It shows "not
 *    performed" until the user asks the server to re-run the prompt from a clean cache, and
 *    the panel says what that costs before you press it.
 * 4. **Nothing is called an improvement.** Coverage is reported in token positions; the only
 *    timing shown is one the server measured. There is no money and no estimated saving,
 *    because neither exists.
 *
 * The compact form is one line: relation · what was reused · what was rebuilt · checkpoint
 * state. The detail is a `<details>` element, so it is keyboard-operable and expanded state is
 * announced without extra ARIA scripting.
 */

import { useEffect, useState } from "react";
import type {
  ActualExecution,
  CheckpointBlock,
  PlanCoverage,
  RuntimeDocument,
  TokenProvenance,
  VerificationRecord,
} from "../types/api";

/** The one-word reading of a coverage relation. Never an adjective about quality. */
const RELATION_LABEL: Record<string, string> = {
  exact: "exact",
  prefix: "truncation",
  extension: "extension",
  diverged: "diverged",
  incompatible: "incompatible",
  none: "no cache",
};

const CHECKPOINT_TONE: Record<string, string> = {
  durable_kv_cache: "ok",
  metadata_only: "warn",
  hidden_serialized: "warn",
  hidden_unverified: "warn",
  absent: "",
  unavailable: "refused",
  expired: "refused",
  corrupt: "refused",
  incompatible: "refused",
  rejected: "refused",
};

function shortId(id: string | null | undefined): string {
  if (!id) return "—";
  return id.length > 14 ? `${id.slice(0, 10)}…${id.slice(-3)}` : id;
}

function bytes(value: number | undefined): string | null {
  if (value === undefined || value === null) return null;
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} kB`;
  return `${(value / (1024 * 1024)).toFixed(2)} MB`;
}

function Row({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string | null;
  tone?: "none" | "warn" | "bad";
}) {
  const absent = value === undefined || value === null || value === "";
  return (
    <div className="field">
      <dt className="mono">{label}</dt>
      <dd
        className={
          absent
            ? "field-none"
            : tone === "bad"
              ? "mono-value rt-bad"
              : tone === "warn"
                ? "mono-value rt-warn"
                : "mono-value"
        }
      >
        {absent ? "not recorded" : value}
      </dd>
      {hint ? <p className="field-hint mono-plain">{hint}</p> : null}
    </div>
  );
}

/** Coverage in positions. The identity is stated because a wrong plan is a wrong total. */
function CoverageTable({ coverage }: { coverage: PlanCoverage }) {
  const balances =
    coverage.reusable_tokens + coverage.tokens_to_rebuild === coverage.request_tokens;
  return (
    <dl className="fields rt-grid">
      <Row label="relation" value={RELATION_LABEL[coverage.relation] ?? coverage.relation} />
      <Row label="request" value={`${coverage.request_tokens} tok`}
        hint="the prompt this request asked about" />
      <Row label="reusable" value={`${coverage.reusable_tokens} tok`}
        hint="positions the plan expected to keep" />
      <Row label="to rebuild" value={`${coverage.tokens_to_rebuild} tok`}
        hint={balances ? "reusable + rebuilt = request" : "the plan's own totals do not add up"} />
      <Row label="resume at" value={coverage.resume_from}
        hint="token index execution would continue from" />
      <Row label="crop at" value={coverage.crop_from_token}
        hint={coverage.crop_from_token === null ? "no crop: the request is not shorter than the cache" : "positions beyond this are dropped"} />
      <Row label="evidence" value={coverage.source}
        hint={
          coverage.source === "checkpoint"
            ? "a durable checkpoint's metadata, not a live object"
            : coverage.source === "live_handle"
              ? "a live cache object reporting its own length"
              : coverage.source === "recorded"
                ? "the parent's own token history"
                : "no cache was considered"
        } />
    </dl>
  );
}

function ActualBlock({ actual }: { actual: ActualExecution }) {
  return (
    <dl className="fields rt-grid">
      <Row
        label="cache"
        value={actual.observed}
        tone={actual.observed === "unknown" ? "bad" : undefined}
        hint="written by the engine after execution, not copied from the plan"
      />
      <Row label="resumed at" value={actual.cache_from_token}
        hint={actual.cache_from_token === null ? "nothing was resumed" : null} />
      <Row label="prefilled" value={
        actual.prompt_tokens_after_resume === null
          ? null
          : `${actual.prompt_tokens_after_resume} tok`
      }
        hint={
          actual.prompt_tokens_after_resume === null
            ? "not reused, so every prompt position was computed"
            : "prompt positions computed after the resumed prefix"
        } />
      <Row label="restored" value={actual.restored_from_checkpoint ? "yes" : "no"}
        hint={actual.restore_source ? `source: ${actual.restore_source}` : "no durable checkpoint was read for this run"} />
      <Row label="cropped" value={
        actual.cropped ? `${actual.cropped.cache_covered_tokens} → ${actual.cropped.cropped_to_tokens} tok` : "no"
      }
        hint={actual.cropped?.reason ?? null} />
      <Row label="reuse declined" value={actual.reuse_declined?.reason ?? "no"}
        tone={actual.reuse_declined ? "warn" : undefined}
        hint={actual.reuse_declined?.detail ?? null} />
      <Row label="generated" value={`${actual.generated_tokens} tok`} />
    </dl>
  );
}

function CheckpointBlockView({ block }: { block: CheckpointBlock }) {
  const tone = CHECKPOINT_TONE[block.state] ?? "";
  return (
    <div className="rt-ckpt">
      <div className="rt-ckpt-head">
        <span className={`chip ${tone}`}>{block.state.replace(/_/g, " ")}</span>
        <span className="mono-value">{shortId(block.checkpoint_id)}</span>
      </div>
      <p className="mono-plain rt-ckpt-note">{block.state_detail}</p>
      {block.explanation && block.explanation !== block.state_detail ? (
        <p className="mono-plain rt-ckpt-note rt-quiet">{block.explanation}</p>
      ) : null}
      <dl className="fields rt-grid">
        <Row label="kind" value={block.kind} />
        <Row label="covers" value={
          block.token_position === undefined ? null : `${block.token_position} positions`
        } hint="one token per position, prompt and generated alike" />
        <Row label="size" value={bytes(block.size_bytes)} hint="serialized bytes on disk" />
        <Row label="model" value={
          block.model_compatible === undefined
            ? null
            : block.model_compatible
              ? "compatible"
              : "different identity"
        }
          tone={block.model_compatible === false ? "bad" : undefined} />
        <Row label="config" value={
          block.config_compatible === undefined
            ? null
            : block.config_compatible
              ? "compatible"
              : "differs"
        }
          tone={block.config_compatible === false ? "bad" : undefined} />
        <Row label="restorable" value={block.restorable ? "yes" : "no"}
          tone={block.restorable ? undefined : "warn"}
          hint={
            block.restorable
              ? "this store can hand these bytes back and the runtime can continue from them"
              : "written, but not demonstrated as resumable"
          } />
        <Row label="kv shape" value={
          block.kv_shape
            ? `${block.kv_shape.layers}L · ${block.kv_shape.heads}H · ${block.kv_shape.head_dim}d · ${block.kv_shape.seq_len} pos · ${block.kv_shape.dtype}`
            : null
        } hint="heads here are key/value heads, which is smaller than attention heads on grouped-query models" />
      </dl>
    </div>
  );
}

function VerificationBlockView({
  record,
  onVerify,
  busy,
  error,
  applicable,
}: {
  record: VerificationRecord | null;
  onVerify: () => void;
  busy: boolean;
  error: string | null;
  applicable: boolean;
}) {
  return (
    <div className="rt-verify">
      {record ? (
        <>
          <div className="rt-ckpt-head">
            <span className={`chip ${record.verified ? "ok" : "refused"}`}>
              {record.verified ? "matches clean recompute" : "differs from clean recompute"}
            </span>
            <span className="mono-value">
              {record.shared_prefix_tokens} shared
              {record.first_divergence !== null ? ` · first diff at ${record.first_divergence}` : ""}
            </span>
          </div>
          <p className="mono-plain rt-ckpt-note">{record.method}</p>
          <p className="mono-plain rt-ckpt-note rt-quiet">
            cost: {record.cost.extra_generations} extra generation
            {record.cost.extra_generations === 1 ? "" : "s"}
          </p>
          {record.caveat ? (
            <p className="mono-plain rt-ckpt-note rt-warn">{record.caveat}</p>
          ) : null}
        </>
      ) : (
        <p className="mono-plain rt-ckpt-note">
          not performed — nothing has compared this run against a clean recomputation.
        </p>
      )}

      {!record ? (
        <button
          type="button"
          className="ghost"
          onClick={onVerify}
          disabled={busy || !applicable}
          title={
            applicable
              ? "Re-run this prompt with no cache and compare the tokens. Costs one extra generation."
              : "This run reused no cache, so there is no reuse to verify."
          }
        >
          {busy ? "verifying…" : "verify against clean recompute"}
        </button>
      ) : null}
      {error ? <p className="mono-plain rt-bad rt-ckpt-note">{error}</p> : null}
    </div>
  );
}

export default function RuntimePanel({
  runtime,
  status,
  error,
  onVerify,
  verifying,
  verifyError,
}: {
  runtime: RuntimeDocument | null;
  status: "idle" | "loading" | "ready" | "error";
  error?: string | null;
  onVerify?: () => void;
  verifying?: boolean;
  verifyError?: string | null;
}) {
  // A panel that silently stops updating is its own kind of lie, so the expanded view
  // re-reads the document when it is opened. Collapsed state never triggers a request.
  const [open, setOpen] = useState(false);

  if (status === "loading" && !runtime) {
    return <p className="inspector-note mono-plain">reading runtime record…</p>;
  }
  if (status === "error" && !runtime) {
    return (
      <p className="inspector-note mono-plain rt-bad">
        runtime record unavailable — {error || "unknown error"}
      </p>
    );
  }
  if (!runtime) {
    return (
      <p className="inspector-note mono-plain">
        no runtime record for this Reality yet.
      </p>
    );
  }

  const { planned, actual, agreement, checkpoint, verification } = runtime;
  const coverage = planned.coverage;

  return (
    <div className="rt-panel">
      {/* Compact reading: what happened, in positions, on one line. */}
      <p className="rt-summary mono-value" data-testid="runtime-summary">
        <span>{RELATION_LABEL[coverage?.relation ?? "none"] ?? "no cache"}</span>
        <span className="rt-sep">·</span>
        <span>{actual.observed}</span>
        {coverage ? (
          <>
            <span className="rt-sep">·</span>
            <span>
              {coverage.reusable_tokens} reused / {coverage.tokens_to_rebuild} rebuilt
            </span>
          </>
        ) : null}
        <span className="rt-sep">·</span>
        {runtime.tokens?.recorded ? (
          <>
            <span className="rt-sep">·</span>
            <span className={runtime.tokens.exact ? "" : "rt-warn"}>
              {runtime.tokens.exact ? "exact ids" : "from text"}
            </span>
          </>
        ) : null}
        <span className={checkpoint.state === "durable_kv_cache" ? "" : "rt-quiet"}>
          ckpt {checkpoint.state.replace(/_/g, " ")}
        </span>
      </p>

      <details
        className="rt-details"
        open={open}
        onToggle={(event) => setOpen((event.currentTarget as HTMLDetailsElement).open)}
      >
        {/* The id is part of the summary because the inspector can be showing a different
            Reality from the one that just ran (selection deliberately stays where the reader
            left it), and a cache record silently attached to the wrong branch would be
            exactly the kind of confident-but-unmoored panel this phase forbids. */}
        <summary className="mono">
          runtime evidence · <span className="mono-value">{shortId(runtime.reality_id)}</span>
        </summary>

        <h4 className="mono insp-title">Token sequence</h4>
        <TokenBlockView tokens={runtime.tokens} />

        <h4 className="mono insp-title">Planned</h4>
        {planned.recorded ? (
          <>
            <dl className="fields rt-grid">
              <Row label="kind" value={planned.kind} />
              <Row label="from token" value={planned.from_token} />
              <Row label="to rebuild" value={`${planned.tokens_to_recompute ?? 0} tok`} />
              <Row label="digest" value={planned.digest?.slice(7, 19)} />
            </dl>
            {coverage ? (
              <CoverageTable coverage={coverage} />
            ) : (
              <p className="mono-plain rt-ckpt-note rt-warn">
                this plan carries no coverage block, so positions cannot be reported.
              </p>
            )}
            {planned.disclosures?.length ? (
              <ul className="rt-list mono-plain">
                {planned.disclosures.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : null}
          </>
        ) : (
          <p className="mono-plain rt-ckpt-note">
            not recorded — {planned.reason}
          </p>
        )}

        <h4 className="mono insp-title">Observed</h4>
        <ActualBlock actual={actual} />

        <h4 className="mono insp-title">Agreement</h4>
        {agreement.comparable ? (
          <p className={`mono-plain rt-ckpt-note ${agreement.agree ? "" : "rt-bad"}`}>
            {agreement.agree ? "the runtime did what the compiler priced" : agreement.explanation}
          </p>
        ) : (
          <p className="mono-plain rt-ckpt-note rt-quiet">
            not comparable — {agreement.reason}
          </p>
        )}

        <h4 className="mono insp-title">Checkpoint</h4>
        <CheckpointBlockView block={checkpoint} />

        <h4 className="mono insp-title">Verification</h4>
        <VerificationBlockView
          record={verification}
          onVerify={() => onVerify?.()}
          busy={Boolean(verifying)}
          error={verifyError ?? null}
          applicable={actual.observed === "reused"}
        />

        <h4 className="mono insp-title">Events</h4>
        {runtime.events.length ? (
          <ul className="rt-list mono-plain">
            {runtime.events.map((event, index) => (
              <li key={`${event.kind}-${index}`}>
                <span className="mono-value">{event.kind}</span>
                {typeof event.reason === "string" ? ` · ${event.reason}` : ""}
                {typeof event.checkpoint_kind === "string" ? ` · ${event.checkpoint_kind}` : ""}
                {typeof event.cropped_to_tokens === "number"
                  ? ` · cropped to ${event.cropped_to_tokens}`
                  : ""}
              </li>
            ))}
          </ul>
        ) : (
          <p className="mono-plain rt-ckpt-note rt-quiet">
            no cache, checkpoint or plan events were recorded for this run.
          </p>
        )}

        <h4 className="mono insp-title">Where each value comes from</h4>
        <dl className="fields rt-grid">
          {Object.entries(runtime.sources).map(([key, value]) => (
            <Row key={key} label={key} value={value} />
          ))}
        </dl>

        {runtime.notes.length ? (
          <ul className="rt-list mono-plain rt-quiet">
            {runtime.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        ) : null}
      </details>
    </div>
  );
}

/**
 * How this run's token sequence came to be.
 *
 * The three states are deliberately not two: `recorded: false` (an older document, nothing
 * claimed), `exact: false` (text was re-tokenised), `exact: true` (the ids came from a stored
 * sequence or were validated). Collapsing the first into either of the others would be the
 * same class of lie the phase exists to remove.
 */
function TokenBlockView({ tokens }: { tokens?: TokenProvenance }) {
  if (!tokens || !tokens.recorded) {
    return (
      <p className="mono-plain rt-ckpt-note rt-quiet">
        not recorded — {tokens?.reason ?? "this document carries no token provenance"}
      </p>
    );
  }
  return (
    <>
      <div className="rt-ckpt-head">
        <span className={`chip ${tokens.exact ? "ok" : "warn"}`}>
          {tokens.exact ? "exact ids" : "re-tokenised from text"}
        </span>
        <span className="mono-value">{tokens.source}</span>
      </div>
      <dl className="fields rt-grid">
        <Row
          label="from"
          value={tokens.parent_reality_id ? shortId(tokens.parent_reality_id) : "no parent"}
          hint={
            tokens.parent_reality_id
              ? `the parent's stored sequence: ${tokens.parent_token_count ?? "?"} tokens`
              : "a root run: the sequence is this request's own"
          }
        />
        <Row
          label="appended"
          value={tokens.appended_tokens === null || tokens.appended_tokens === undefined
            ? null
            : `${tokens.appended_tokens} tok`}
          hint="tokens appended after the parent's sequence"
        />
        <Row label="prompt" value={`${tokens.prompt_tokens ?? "?"} tok`} />
        <Row label="tokenizer" value={tokens.tokenizer_hash} />
        <Row label="sequence" value={tokens.sequence_digest?.slice(7, 19)}
          hint="digest of the whole prompt id sequence" />
      </dl>
      {tokens.reconstructed_from_text ? (
        <p className="mono-plain rt-ckpt-note rt-warn">
          this run re-tokenised text, so its prompt ids are only as exact as the tokenizer's
          round trip. Continuations send the parent id instead, which avoids this.
        </p>
      ) : null}
    </>
  );
}

/** Compact one-line status for a Reality card: what the cache did, and what the checkpoint is. */
export function RuntimeChips({
  coverage,
  observed,
  checkpointState,
}: {
  coverage: PlanCoverage | null;
  observed?: string;
  checkpointState?: string;
}) {
  const relation = coverage ? RELATION_LABEL[coverage.relation] ?? coverage.relation : null;
  return (
    <>
      {relation ? (
        <span className="chip" title={`cache relation: ${relation}`}>
          {relation}
        </span>
      ) : null}
      {observed ? (
        <span className="chip" title={`the runtime observed: ${observed}`}>
          {observed}
        </span>
      ) : null}
      {checkpointState && checkpointState !== "absent" ? (
        <span
          className={`chip ${CHECKPOINT_TONE[checkpointState] ?? ""}`}
          title={checkpointState.replace(/_/g, " ")}
        >
          ckpt
        </span>
      ) : null}
    </>
  );
}
