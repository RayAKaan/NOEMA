/**
 * One Reality, rendered honestly.
 *
 * The card answers, without interpretation: what was said, what the compiler decided, how it
 * was executed, and whether the output is simulated. Where a fact is not known yet it says
 * "not loaded" rather than rendering an empty value, because "unknown" and "zero" must not
 * look the same (§5).
 */

import type { GraphNode, RealityState } from "../state/realityGraph";
import { describeMask } from "../state/realityGraph";

const STATE_TONE: Record<string, string> = {
  completed: "ok",
  paused: "warn",
  failed: "refused",
  rejected: "refused",
  executing: "warn",
};

function StateChip({ state }: { state: RealityState | string }) {
  const map: Record<string, string> = {
    completed: "ok",
    paused: "warn",
    failed: "refused",
    rejected: "refused",
    executing: "warn",
  };
  return <span className={`chip ${map[state] ?? ""}`}>{state}</span>;
}

function shot(hash: string | null | undefined): string {
  if (!hash) return "—";
  const text = String(hash);
  return text.startsWith("sha256:") ? text.slice(7, 15) : text.slice(0, 10);
}

interface RealityCardProps {
  node: GraphNode;
  isSelected: boolean;
  onSelect: (id: string) => void;
  onFork: (id: string) => void;
  onInspect: (id: string) => void;
  /** Re-fetch this Reality's document after a failed load. */
  onRetry?: (id: string) => void;
}

export default function RealityCard({
  node, isSelected, onSelect, onFork, onInspect, onRetry,
}: RealityCardProps) {
  const details = node.details;
  const masks = details?.masks ?? [];
  const cache = details?.execution?.cache;
  const stop = details?.stop_reason;
  const simulated = details?.simulated ?? node.simulated;

  return (
    <article
      className={`reality ${isSelected ? "is-selected" : ""} ${simulated ? "is-simulated" : ""}`}
      data-reality-id={node.id}
      aria-label={`Reality ${node.id}`}
      onClick={() => onSelect?.(node.id)}
    >
      <header className="reality-head">
        <span className="mono reality-id">{node.id}</span>
        <span className="mono reality-rel">{node.relation}</span>
        <StateChip state={node.state} />
        {stop && <span className="chip">{stop}</span>}
        {simulated && <span className="chip sim">simulated</span>}
        <span className="reality-turn mono">turn {node.turn_index}</span>
      </header>

      {masks.length > 0 && (
        <div className="reality-steer mono">
          {masks.map((mask) => {
            const d = describeMask(mask);
            return (
              <span key={d.id} className="steer-tag">
                α {d.alpha.toFixed(2)} · L{d.layer} · {d.stream} · {d.scope}
              </span>
            );
          })}
        </div>
      )}
      {details && masks.length === 0 && (
        <div className="reality-steer mono">
          <span className="steer-tag is-baseline">baseline · no intervention</span>
        </div>
      )}

      {/* The body distinguishes four states, because they mean different things and the
          card used to collapse three of them into one placeholder. `loading` is transient and
          says so; `error` names the reason and offers the retry; a loaded document with no
          text is a fact about the run, not a failure; only then is the recorded text shown. */}
      <div
        className="reality-body prose"
        // Only this element's text is the Reality's stored string, so only here can a
        // highlight be mapped to offsets the server can check. The surrounding card (id,
        // chips, footer) deliberately is not a selection source.
        data-select-source={node.details_status === "ready" && details?.content?.text ? node.id : undefined}
        data-text-state={
        node.details_status === "ready"
          ? (details?.content?.text ? "text" : "empty")
          : node.details_status === "error"
            ? "error"
            : "loading"
      }>
        {node.details_status === "ready" ? (
          details?.content?.text ? details.content.text : (
            <span className="mono-plain reality-body-note">
              no text recorded for this Reality
            </span>
          )
        ) : node.details_status === "error" ? (
          <span className="mono-plain reality-body-note is-error">
            document unavailable — {node.details_error ?? "the server did not say why"}
          </span>
        ) : (
          <span className="mono-plain reality-body-note is-loading">
            loading this Reality&rsquo;s text…
          </span>
        )}
      </div>

      <footer className="reality-foot">
        <div className="meta-row">
          <span className="meta-pair">
            <b className="mono">cache</b>
            <span className="mono-plain">
              {cache
                ? `${cache.mode}${cache.from_token !== null && cache.from_token !== undefined ? ` @${cache.from_token}` : ""}`
                : node.cache_mode}
            </span>
          </span>
          <span className="meta-pair">
            <b className="mono">tokens</b>
            <span className="mono-value">{node.gen_tokens}</span>
          </span>
          <span className="meta-pair">
            <b className="mono">config</b>
            <span className="mono-value">{shot(details?.config_hash || node.config_hash)}</span>
          </span>
          <span className="meta-pair">
            <b className="mono">fingerprint</b>
            <span className="mono-value">{shot(details?.fingerprint)}</span>
          </span>
          <span className="meta-pair">
            <b className="mono">replay</b>
            {/* The reason lives in the server's own sentence; the chip shows only the verdict
                and must not paraphrase it into a decoding strategy it may not have used. */}
            <span className="mono-value" title={details?.validation?.replay_note ?? undefined}>
              {details?.validation?.replayable ?? "—"}
            </span>
          </span>
        </div>

        <div className="reality-actions">
          <button type="button" className="ghost" onClick={(e) => { e.stopPropagation(); onFork?.(node.id); }}>
            fork from here
          </button>
          <button type="button" className="ghost" onClick={(e) => { e.stopPropagation(); onInspect?.(node.id); }}>
            inspect
          </button>
          {node.details_status === "error" && onRetry && (
            <button
              type="button"
              className="ghost"
              onClick={(e) => { e.stopPropagation(); onRetry(node.id); }}
            >
              retry
            </button>
          )}
        </div>
      </footer>

      {details?.fault && (
        <div className="reality-fault mono-plain">
          {details.fault.kind}: {details.fault.detail}
        </div>
      )}
    </article>
  );
}
