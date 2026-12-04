/**
 * Phase 1.13 (DW-11) — what the classifier would have decided, and nothing more.
 *
 * The panel is only meaningful if a reader can tell it had no authority, so the disclosure is
 * rendered first, the mode is always shown (disabled by default), and every row carries the
 * server's own label: "shadow decision · recorded, not applied". `applied` is `false` in the
 * payload by construction (ADR-021) and this component has no code path that could claim
 * otherwise — there is no control on this screen that changes anything.
 *
 * A fallback (provider down, classifier absent) is shown as a fallback with its reason, because
 * an empty panel and "the classifier agreed with the default" look identical otherwise.
 */
import { useEffect, useState } from "react";

import { ApiError, getShadowDecisions, type ShadowResponse } from "../lib/api";
import DecisionPreview from "./DecisionPreview";

export default function ShadowPanel() {
  const [data, setData] = useState<ShadowResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getShadowDecisions()
      .then((payload) => {
        if (!cancelled) setData(payload);
      })
      .catch((failure: unknown) => {
        if (cancelled) return;
        setError(failure instanceof ApiError ? failure.message : String(failure));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="shadow-panel" aria-labelledby="shadow-heading">
      {/* The gate is separate from the log below: this asks what it *would* decide, the log
          shows what it did decide. Conflating them is how a preview becomes a claim. */}
      <DecisionPreview />
      <header className="shadow-head">
        <h2 id="shadow-heading">Shadow decisions</h2>
        <span className="mono shadow-mode" data-enabled={data?.mode.enabled ?? false}>
          {data ? data.mode.mode : "…"}
        </span>
      </header>

      {error ? (
        <p className="shadow-error" role="alert">
          {error}
        </p>
      ) : !data ? (
        <p className="shadow-loading">Reading the decision log…</p>
      ) : (
        <>
          <p className="shadow-disclosure">{data.disclosure}</p>
          <p className="shadow-verdict mono">
            recorded, not applied — no decision on this panel has changed what the product did
          </p>

          {!data.mode.enabled ? (
            <p className="shadow-off">
              Recording is off. Set <code>NOEMA_DECISION_MODE=shadow</code> to record what the
              classifier would decide; suggestion mode is refused and always will be.
            </p>
          ) : data.decisions.length === 0 ? (
            <p className="shadow-empty">
              No decision has been observed yet in this session. Generation is unaffected either
              way.
            </p>
          ) : (
            <ol className="shadow-list">
              {data.decisions.map((decision, index) => (
                <li key={`${decision.prompt}-${index}`} className="shadow-row">
                  <div className="shadow-row-head">
                    <span className="mono shadow-intent">{decision.intent}</span>
                    <span className="mono shadow-confidence">
                      {Math.round(decision.confidence * 100)}%
                    </span>
                  </div>
                  <p className="shadow-label">{decision.label}</p>
                  <dl className="shadow-facts">
                    <div>
                      <dt>provider</dt>
                      <dd className="mono">{decision.provider || "—"}</dd>
                    </div>
                    <div>
                      <dt>latency</dt>
                      <dd className="mono">{decision.latency_ms.toFixed(2)} ms</dd>
                    </div>
                  </dl>
                  {decision.alternatives.length > 1 ? (
                    <ul className="shadow-alts">
                      {decision.alternatives.map((alternative) => (
                        <li key={alternative.intent} className="mono">
                          {alternative.intent} · {(alternative.p * 100).toFixed(0)}%
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {decision.fallback ? (
                    <p className="shadow-fallback">
                      Fallback: {decision.fallback_reason || "classifier unavailable"}
                    </p>
                  ) : null}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
