/**
 * Ask the decision gate what it would do — without doing anything.
 *
 * `POST /api/decision/preview` runs one decision cycle over a compact description of the
 * current state and returns what the orchestrator concluded. It cannot create a Reality, plan
 * a cache reuse or touch a checkpoint: the route builds a `DecisionRequest` and calls
 * `decide()`, and in `shadow`/`disabled` mode the policy gate's answer is advisory by
 * construction.
 *
 * So the panel is careful about verbs. It shows *proposed* (what was asked), *previewed* (what
 * came back), and the gate's own verdict. It never says approved, applied or recorded, because
 * a preview writes nothing — the decision log is a different route and it says so.
 */

import { useCallback, useEffect, useState } from "react";
import { getDecisionStatus, previewDecision } from "../lib/api";
import type { DecisionOutcome, DecisionStatus } from "../types/api";
import { useStore } from "../state/store";

export default function DecisionPreview() {
  const { state } = useStore();
  const [status, setStatus] = useState<DecisionStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [request, setRequest] = useState("continue from the selected Reality");
  const [outcome, setOutcome] = useState<DecisionOutcome | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      setStatus(await getDecisionStatus());
      setStatusError(null);
    } catch (problem) {
      setStatus(null);
      setStatusError(problem instanceof Error ? problem.message : "status unavailable");
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const run = async () => {
    if (!request.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setOutcome(
        await previewDecision({
          user_request: request.trim(),
          current_mode: state.mode === "compare" ? "compare" : state.mode,
          selected_reality_count: state.selectedId ? 1 : 0,
          selected_reality_types: state.selectedId ? ["selected"] : [],
          context_summary: state.selectedId ? `reality ${state.selectedId}`.slice(0, 400) : "",
          has_runtime_selection: Boolean(state.selectedId),
        }),
      );
    } catch (problem) {
      setOutcome(null);
      setError(problem instanceof Error ? problem.message : "the gate did not answer");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="gate" aria-labelledby="gate-heading">
      <header className="gate-head">
        <h3 className="mono" id="gate-heading">
          Decision gate
        </h3>
        <button type="button" className="ghost mono" onClick={() => void loadStatus()}>
          refresh status
        </button>
      </header>

      {statusError ? (
        <p className="gate-note mono-plain is-error" role="alert">
          status unavailable — {statusError}
        </p>
      ) : !status ? (
        <p className="gate-note mono-plain">reading the gate…</p>
      ) : (
        <dl className="gate-facts mono">
          <dt>mode</dt>
          <dd>{status.mode}</dd>
          <dt>policy</dt>
          <dd>{status.policy}</dd>
          <dt>provider</dt>
          <dd>
            {status.provider
              ? `${status.provider.provider} · ${status.provider.ready ? "ready" : status.provider.state}`
              : "none configured"}
          </dd>
          <dt>fallback</dt>
          <dd>{status.fallback.provider} · {status.fallback.detail}</dd>
        </dl>
      )}

      <label className="gate-label mono" htmlFor="gate-request">
        proposed request
      </label>
      <input
        id="gate-request"
        className="gate-input"
        value={request}
        onChange={(event) => setRequest(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter") void run();
        }}
      />
      <div className="gate-actions">
        <button type="button" className="ghost" onClick={() => void run()} disabled={busy}>
          {busy ? "previewing…" : "preview"}
        </button>
        <span className="gate-note mono-plain">
          preview writes nothing; it is not a recorded or applied decision
        </span>
      </div>

      {error ? (
        <p className="gate-note mono-plain is-error" role="alert">
          {error}
        </p>
      ) : null}

      {outcome ? (
        <div className="gate-outcome" data-actionable={outcome.actionable}>
          <div className="gate-line mono">
            <span className="gate-key">mode</span>
            <span>{outcome.mode}</span>
            <span className="gate-key">verdict</span>
            <span className="gate-verdict">{outcome.verdict.status}</span>
            <span className="gate-key">actionable</span>
            <span>{String(outcome.actionable)}</span>
          </div>
          {outcome.verdict.label ? (
            <p className="gate-label-line mono-plain">
              label <b className="mono">{outcome.verdict.label}</b>
            </p>
          ) : null}
          {outcome.verdict.reasons.length ? (
            <ul className="gate-reasons mono-plain">
              {outcome.verdict.reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          ) : (
            <p className="gate-note mono-plain">no gate reasons were given</p>
          )}
          {outcome.provider_error ? (
            <p className="gate-note mono-plain is-error">provider: {outcome.provider_error}</p>
          ) : null}
          {outcome.fallback_used ? (
            <p className="gate-note mono-plain">
              answered by the deterministic fallback
              {outcome.deterministic_label ? ` — ${outcome.deterministic_label}` : ""}
            </p>
          ) : null}
          {!outcome.actionable ? (
            <p className="gate-note mono-plain">
              the gate did not authorise an action, and this panel could not carry one out if it
              had
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
