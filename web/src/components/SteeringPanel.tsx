/**
 * Phase 1.8 (DW-07) — steering, with its evidence attached.
 *
 * The rule this panel exists to obey: the interface may state *what it did* (a perturbation of
 * magnitude α at layer L, on stream S) and *what it did not establish* (what that means). The
 * badge and the disclosure are copied verbatim from `GET /api/steering`, which refuses to store
 * a claim its evidence does not support (ADR-020). This component does not compose its own
 * sentence about the effect, because a sentence written here would not be checked by anything.
 *
 * Two states, both real:
 *
 *  * `synthetic_placeholder` — the direction the fake adapter derives by hashing its own
 *    identity. It moves output, which is exactly why it must be labelled: movement is not
 *    meaning. α is a magnitude, not "more of" anything.
 *  * `measured_artefact` — a versioned vector with a measurement record. Only this state may
 *    show numbers about an axis, and only the numbers the manifest carries.
 */
import { useEffect, useState } from "react";

import { ApiError, getSteering, type SteeringDirection, type SteeringResponse } from "../lib/api";
import { useStore } from "../state/store";

function DirectionCard({ direction }: { direction: SteeringDirection }) {
  const measured = direction.source === "measured_artefact" && direction.status === "measured";
  return (
    <article className={`steer-card ${measured ? "is-measured" : "is-exploratory"}`}>
      <header className="steer-head">
        <h3 className="steer-name mono">{direction.direction_id}</h3>
        <span className="steer-badge" data-source={direction.source}>
          {direction.badge}
        </span>
      </header>

      <p className="steer-disclosure">{direction.disclosure}</p>

      <dl className="steer-facts">
        <div>
          <dt>applied at</dt>
          <dd className="mono">
            layer {direction.layer} · {direction.stream}
          </dd>
        </div>
        <div>
          <dt>derived by</dt>
          <dd>{direction.derived_by}</dd>
        </div>
        <div>
          <dt>vector</dt>
          <dd className="mono">{direction.vector_digest}</dd>
        </div>
      </dl>

      {measured && direction.measurement ? (
        <dl className="steer-measurement">
          <div>
            <dt>axis</dt>
            <dd>{direction.measurement.axis}</dd>
          </div>
          <div>
            <dt>effect</dt>
            <dd className="mono">{direction.measurement.effect}</dd>
          </div>
          <div>
            <dt>prompts</dt>
            <dd className="mono">{direction.measurement.prompts}</dd>
          </div>
          <div>
            <dt>failure rate</dt>
            <dd className="mono">{direction.measurement.failure_rate}</dd>
          </div>
          <p className="steer-claim">{direction.claim}</p>
        </dl>
      ) : (
        <p className="steer-unmeasured">
          No axis was measured on real weights, so there is no effect size to report. Moving α
          changes the size of the perturbation; it does not select a meaning.
        </p>
      )}
    </article>
  );
}

export default function SteeringPanel() {
  const { state, buildConfig } = useStore();
  const [data, setData] = useState<SteeringResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getSteering()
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

  // The store's own producer, not a second guess at what the composer would send. Capabilities
  // arrive asynchronously; before then `buildConfig()` deliberately refuses to invent a model,
  // so render reports "no intervention" rather than throwing and blanking the whole app.
  const active = state.capabilities ? buildConfig().interventions.length : 0;

  return (
    <section className="steer-panel" aria-labelledby="steer-heading">
      <header className="steer-panel-head">
        <h2 id="steer-heading">Intervention provenance</h2>
        <span className="mono steer-active">
          {active === 0 ? "α 0 · no intervention" : `${active} intervention${active === 1 ? "" : "s"} · α ${state.config.alpha}`}
        </span>
      </header>

      {error ? (
        <p className="steer-error" role="alert">
          {error}
        </p>
      ) : !data ? (
        <p className="steer-loading">Reading the direction registry…</p>
      ) : (
        <>
          <p className="steer-outcome">{data.outcome}</p>
          {data.directions.map((direction) => (
            <DirectionCard key={direction.direction_id} direction={direction} />
          ))}
          <p className="steer-footnote">
            {data.measured_any
              ? "A measured direction is available; its claim is bounded by the prompts it was measured on."
              : "Nothing on this screen asserts that steering works. The control changes the magnitude of a perturbation, and this build has not measured what that perturbation means."}
          </p>
        </>
      )}
    </section>
  );
}
