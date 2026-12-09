/**
 * The intervention control surface.
 *
 * §6 of the brief is a constraint, not a style note: every control must map to a capability
 * the backend declares, and must never be silently converted into a prompt modification.
 * So this panel is built *from* `GET /api/capabilities`:
 *
 *  * streams come from `supported_streams` (the fake adapter deliberately omits `mlp_out`);
 *  * layers come from `supported_layers`;
 *  * the alpha slider is clamped to `alpha_envelope`;
 *  * nothing appears that the adapter does not implement.
 *
 * The control is drawn as an arc because strength and layer are both "position on a scale",
 * and an arc makes the selected configuration readable at a glance. The numeric truth is
 * always printed next to it — the arc is a second reading of the same number, never a
 * replacement for it.
 *
 * **What α is, stated here because the interface must state it.** The direction being scaled
 * is derived from the reference string (`vec:ui:L{layer}:{stream}`) by hashing it into a unit
 * vector; it is not a validated feature direction and it was not extracted from any behaviour.
 * So α is the magnitude of an arbitrary perturbation, not "more of" anything. The panel says
 * that in words, the dial and the slider carry the same number, and no copy on this screen
 * suggests a semantic effect. Phase 1.8 is where a measured direction would come from; until
 * then this is an exploration knob with a disclosure, not a semantic control.
 *
 * **One value, two readings.** The dial used to be `role="presentation"` (inert) while the
 * slider beside it was clamped to a *different* maximum, so at the top of the slider's range
 * the dial showed ≈56 % of its own. Both are now driven by the same `envelope` from
 * `/api/capabilities`, both call the same `onChange`, and both are operable by pointer and
 * keyboard.
 */

import { useCallback, useMemo, useRef } from "react";
import { useStore } from "../state/store";

const ARC = { cx: 96, cy: 96, r: 62, from: 135, to: 405 };

function polar(cx: number, cy: number, r: number, degrees: number) {
  const rad = (degrees * Math.PI) / 180;
  return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
}

function arcPath(fromDeg: number, toDeg: number) {
  const start = polar(ARC.cx, ARC.cy, ARC.r, fromDeg);
  const end = polar(ARC.cx, ARC.cy, ARC.r, toDeg);
  const large = Math.abs(toDeg - fromDeg) > 180 ? 1 : 0;
  return `M ${start.x} ${start.y} A ${ARC.r} ${ARC.r} 0 ${large} 1 ${end.x} ${end.y}`;
}

interface AlphaDialProps {
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  disabled?: boolean;
}

/**
 * The steering dial: an operable control, not decoration.
 *
 * It carries the same value as the slider beside it and the same bounds, from the envelope the
 * backend declares in `/api/capabilities` — never a fixed guess. Pointer, arrow keys, Home/End
 * and PageUp/PageDown all work, because a knob-shaped control that only a mouse can move is an
 * accessibility defect as well as an honesty one. `role="slider"` with `aria-valuemin/max/now`
 * and a spoken `aria-valuetext` means a screen reader hears the number the dial is showing.
 */
export function AlphaDial({ value, min, max, step, onChange, disabled }: AlphaDialProps) {
  const ref = useRef<SVGSVGElement | null>(null);
  const span = ARC.to - ARC.from;
  const t = max > min ? (value - min) / (max - min) : 0;
  const angle = ARC.from + span * t;
  const knob = polar(ARC.cx, ARC.cy, ARC.r, angle);

  const clamp = useCallback(
    (next: number) => Math.min(max, Math.max(min, Number.isFinite(next) ? next : value)),
    [max, min, value],
  );

  /** Quantise to the same step the slider uses, so the two cannot disagree mid-drag. */
  const quantise = useCallback(
    (next: number) => {
      const stepped = min + Math.round((clamp(next) - min) / step) * step;
      return Math.min(max, Math.max(min, Number(stepped.toFixed(6))));
    },
    [clamp, max, min, step],
  );

  /** Angle (degrees) → value, using the same projection the drawing uses. */
  const valueAtPointer = useCallback(
    (clientX: number, clientY: number) => {
      const element = ref.current;
      if (!element) return value;
      const rect = element.getBoundingClientRect();
      if (!rect.width || !rect.height) return value;
      // Map the pointer into the SVG's own 0..192 user units.
      const cx = rect.left + (ARC.cx / 192) * rect.width;
      const cy = rect.top + (ARC.cy / 192) * rect.height;
      let deg = (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI;
      // The arc runs clockwise from 135° to 405°; fold the pointer angle into that sweep.
      if (deg < ARC.from) deg += 360;
      const clampedDeg = Math.min(ARC.to, Math.max(ARC.from, deg));
      return quantise(min + ((clampedDeg - ARC.from) / span) * (max - min));
    },
    [max, min, quantise, span, value],
  );

  const dragRef = useRef(false);

  const onPointerDown = (event: React.PointerEvent<SVGSVGElement>) => {
    if (disabled) return;
    dragRef.current = true;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    onChange(valueAtPointer(event.clientX, event.clientY));
  };
  const onPointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    if (disabled || !dragRef.current) return;
    onChange(valueAtPointer(event.clientX, event.clientY));
  };
  const endDrag = () => {
    dragRef.current = false;
  };

  const onKeyDown = (event: React.KeyboardEvent<SVGSVGElement>) => {
    if (disabled) return;
    const page = Math.max(step, (max - min) / 10);
    let next: number | null = null;
    switch (event.key) {
      case "ArrowRight":
      case "ArrowUp":
        next = value + step;
        break;
      case "ArrowLeft":
      case "ArrowDown":
        next = value - step;
        break;
      case "PageUp":
        next = value + page;
        break;
      case "PageDown":
        next = value - page;
        break;
      case "Home":
        next = min;
        break;
      case "End":
        next = max;
        break;
      default:
        return;
    }
    event.preventDefault();
    onChange(quantise(next));
  };

  // Tick marks every 1/8 of the envelope: gives a sense of where in the range you are.
  const ticks = useMemo(
    () =>
      Array.from({ length: 9 }, (_, i) => {
        const a = ARC.from + (span * i) / 8;
        const outer = polar(ARC.cx, ARC.cy, ARC.r + 7, a);
        const inner = polar(ARC.cx, ARC.cy, ARC.r + 2, a);
        return { a, inner, outer, active: i / 8 <= t + 1e-6 };
      }),
    [span, t],
  );

  return (
    <div className="alpha-dial">
      <svg
        ref={ref}
        viewBox="0 0 192 192"
        width="100%"
        height="100%"
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-label="Intervention strength alpha"
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={Number(value.toFixed(2))}
        aria-valuetext={`${value.toFixed(2)} of ${min} to ${max}`}
        aria-disabled={disabled || undefined}
        data-testid="alpha-dial"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onKeyDown={onKeyDown}
        style={{ touchAction: "none", cursor: disabled ? "default" : "grab" }}
      >
        <path d={arcPath(ARC.from, ARC.to)} fill="none" stroke="var(--line)" strokeWidth="3" strokeLinecap="round" />
        <path
          d={arcPath(ARC.from, angle)}
          fill="none"
          stroke="var(--vermilion)"
          strokeWidth="3"
          strokeLinecap="round"
          opacity={disabled ? 0.3 : 1}
        />
        {ticks.map((tick) => (
          <line
            key={tick.a}
            x1={tick.inner.x}
            y1={tick.inner.y}
            x2={tick.outer.x}
            y2={tick.outer.y}
            stroke={tick.active ? "var(--copper)" : "var(--line-strong)"}
            strokeWidth="1"
          />
        ))}
        <circle cx={ARC.cx} cy={ARC.cy} r="34" fill="var(--bg-inset)" stroke="var(--line)" />
        <text
          x={ARC.cx}
          y={ARC.cy + 2}
          textAnchor="middle"
          className="mono"
          style={{ fill: disabled ? "var(--text-ghost)" : "var(--vermilion)", fontSize: 15, letterSpacing: "0.04em" }}
        >
          {value.toFixed(2)}
        </text>
        <text
          x={ARC.cx}
          y={ARC.cy + 16}
          textAnchor="middle"
          className="mono"
          style={{ fill: "var(--text-ghost)", fontSize: 7.5 }}
        >
          ALPHA
        </text>
        <circle cx={knob.x} cy={knob.y} r="4.5" fill={disabled ? "var(--text-ghost)" : "var(--ember)"} />
      </svg>
    </div>
  );
}

export default function ControlSurface() {
  const { state, actions, buildConfig } = useStore();
  const { capabilities, config, connection } = state;

  const streams = capabilities?.supported_streams || [];
  const layers = capabilities?.supported_layers || [];
  const envelope = capabilities?.alpha_envelope || [-64, 64];
  const [alphaMin, alphaMax] = envelope.length === 2 ? envelope : [-64, 64];
  //: The one step both readings of α share. The slider used to stop at 8 while the dial spanned
  //: the whole envelope, so the same number appeared at two different places on two controls.
  const alphaStep = 0.05;
  const unavailable = !capabilities || connection === "offline";

  // The UI must not offer a zero-alpha "no intervention" state they cannot reach; alpha 0 is
  // a real, supported configuration (baseline), so it stays.
  const alphaDisabled = unavailable;

  return (
    <section className="panel" aria-label="Intervention controls">
      <header className="panel-head">
        <span className="mono">Control surface</span>
        {capabilities?.simulated ? <span className="chip sim">simulated</span> : null}
      </header>

      {unavailable ? (
        <p className="panel-note mono-plain">
          {connection === "offline"
            ? "The API is unreachable, so the real capability set is unknown. Controls are disabled rather than guessed."
            : "Loading capabilities…"}
        </p>
      ) : null}

      <details className="dock-group dock-group--intervention">
        <summary className="dock-group-summary">
          <span className="mono">Intervention</span>
          <span className="dock-group-value mono">
            Iα {config.alpha.toFixed(2)} · L{config.layer} · {config.stream}
          </span>
        </summary>
      <div className="control">
        <div className="control-row">
          {/* The label is uppercased by the panel's type rules, which would turn a Greek alpha
              into a capital Alpha — a different glyph, in a different symbol. The symbol stays
              in the value line, where it is not transformed. */}
          <span className="mono control-name">perturbation</span>
          <span className="mono control-val">
            <span aria-hidden="true">α </span>
            <span data-testid="alpha-value">{config.alpha.toFixed(2)}</span>
          </span>
          <span className="chip warn" title="The direction this scales was not derived from, or validated against, any behaviour.">
            arbitrary direction
          </span>
        </div>
        <AlphaDial
          value={config.alpha}
          min={alphaMin}
          max={alphaMax}
          step={alphaStep}
          disabled={alphaDisabled}
          onChange={(value) => actions.setConfig({ alpha: value })}
        />
        <input
          className="range"
          type="range"
          min={alphaMin}
          max={alphaMax}
          step={alphaStep}
          value={config.alpha}
          disabled={alphaDisabled}
          aria-label="Intervention strength alpha"
          aria-valuetext={`${config.alpha.toFixed(2)} of ${alphaMin} to ${alphaMax}`}
          onChange={(event) => actions.setConfig({ alpha: Number(event.target.value) })}
        />
        {/* The disclosure, in the panel rather than in a tooltip, because it qualifies the
            control above it and a reader is entitled to it without hovering. */}
        <p className="control-hint mono-plain" data-testid="alpha-honesty">
          <b className="mono-value">exploratory perturbation.</b> α scales a fixed direction
          derived from{" "}
          <span className="mono-value">vec:ui:L{config.layer}:{config.stream}</span> by hashing
          that string. The direction was not extracted from any behaviour and has
          not been validated, so a larger α means a larger perturbation — not more of a named
          quality. No semantic effect is claimed. Declared envelope {alphaMin} … {alphaMax};
          α 0 sends no intervention at all.
        </p>
      </div>

      <div className="control">
        <div className="control-row">
          <span className="mono control-name">layer</span>
        </div>
        <div className="seg-row" role="group" aria-label="Target layer">
          {layers.map((layer) => (
            <button
              key={layer}
              type="button"
              className={`seg ${config.layer === layer ? "is-on" : ""}`}
              aria-pressed={config.layer === layer}
              onClick={() => actions.setConfig({ layer })}
              disabled={unavailable}
            >
              L{layer}
            </button>
          ))}
        </div>
      </div>

      <div className="control">
        <div className="control-row">
          <span className="mono control-name">stream</span>
          <span className="chip warn" title="resid_post(L) is the same tensor as resid_pre(L+1), so a layer alone is ambiguous.">
            mandatory
          </span>
        </div>
        <div className="seg-row" role="group" aria-label="Target stream">
          {streams.map((stream) => (
            <button
              key={stream}
              type="button"
              className={`seg ${config.stream === stream ? "is-on" : ""}`}
              aria-pressed={config.stream === stream}
              onClick={() => actions.setConfig({ stream })}
              disabled={unavailable}
            >
              {stream}
            </button>
          ))}
        </div>
        {capabilities && !streams.includes("mlp_out") ? (
          <p className="control-hint mono-plain">
            mlp_out is not offered: this adapter does not expose it, and the compiler would
            refuse the request.
          </p>
        ) : null}
      </div>

      </details>

      <details className="dock-group" open>
        <summary className="dock-group-summary">
          <span className="mono">Sampling & limits</span>
          <span className="dock-group-value mono">
            T {config.temperature.toFixed(2)} · {config.maxNewTokens} tok
          </span>
        </summary>
      <div className="control">
        <div className="control-row">
          <span className="mono control-name">repetition guard</span>
          <span className="mono control-val">{config.guardrail.toFixed(2)}</span>
        </div>
        <input
          className="range"
          type="range"
          min="0.1"
          max="0.9"
          step="0.05"
          value={config.guardrail}
          disabled={unavailable}
          aria-label="Repetition guard threshold"
          onChange={(event) => actions.setConfig({ guardrail: Number(event.target.value) })}
        />
        <p className="control-hint mono-plain">
          token-id repetition only. Not a quality check and not evidence a control worked.
        </p>
      </div>

      {/*
        Temperature.

        Added because the parameter was *sent* and could not be *set*: `ControlConfig` carries
        it, `buildConfig()` puts it in every request, and nothing on screen could change it. A
        configured value a user cannot see or reach is worse than an unused one, because the
        outgoing payload then differs from the interface that claims to describe it.

        Bounds, stated honestly:
          * the schema constraint is `temperature >= 0` with **no upper bound** (`Config` in
            core/schema/intervention.py, `Ge(ge=0.0)`), so 2.0 here is this control's own limit,
            not the contract's — the hint says so rather than implying a backend maximum;
          * at 0 the sampler is greedy, which the engine records as `sampling_mode: "greedy"`
            (asserted in tests/unit/test_compare.py); above 0 the run is sampled and the same
            prompt gives a different sequence.
      */}
      <div className="control">
        <div className="control-row">
          <span className="mono control-name">temperature</span>
          <span className="mono control-val">{config.temperature.toFixed(2)}</span>
        </div>
        <input
          className="range"
          type="range"
          min="0"
          max="2"
          step="0.05"
          value={config.temperature}
          disabled={unavailable}
          aria-label="Sampling temperature"
          aria-valuetext={
            config.temperature === 0
              ? "0 — greedy sampling, the same prompt gives the same tokens"
              : `${config.temperature.toFixed(2)} — sampled`
          }
          onChange={(event) => actions.setConfig({ temperature: Number(event.target.value) })}
        />
        <p className="control-hint mono-plain">
          {config.temperature === 0
            ? "0 = greedy: the same prompt and settings produce the same sequence."
            : "sampled: the same prompt can produce a different sequence on a second run."}{" "}
          The schema sets no upper bound; 2.00 is this control&rsquo;s limit, not the backend&rsquo;s.
        </p>
      </div>

      <div className="control">
        <div className="control-row">
          <span className="mono control-name">max new tokens</span>
          <span className="mono control-val">{config.maxNewTokens}</span>
        </div>
        <input
          className="range"
          type="range"
          min="4"
          max="64"
          step="4"
          value={config.maxNewTokens}
          disabled={unavailable}
          aria-label="Maximum new tokens"
          onChange={(event) => actions.setConfig({ maxNewTokens: Number(event.target.value) })}
        />
      </div>

      </details>

      {/* Capability states, read from the payload and nowhere else.
          Three states, because two would force a lie: something can be published by the
          adapter and still be unverified, and something can be absent for a reason that is
          worth naming (attention scores are unavailable, not "not implemented yet"). */}
      <details className="panel-details" data-testid="capability-states">
        <summary className="mono">capability states</summary>
        {capabilities ? (
          <ul className="rt-list mono-plain">
            <li>
              <span className="mono-value">streams</span> ·{" "}
              {capabilities.supported_streams.join(", ") || "none"}
              {capabilities.attn_stream_semantics === "unavailable"
                ? " · attention scores unavailable: interventions there are refused, not installed inert"
                : ""}
            </li>
            <li>
              <span className="mono-value">architecture verified</span> ·{" "}
              {capabilities.architecture_verified ? "yes" : "not verified"}
              {capabilities.architecture_verified
                ? ""
                : " — stream bindings were not checked against this architecture"}
            </li>
            <li>
              <span className="mono-value">checkpoint kinds</span> ·{" "}
              {capabilities.checkpoint_kinds?.join(", ") || "none published"}
              {capabilities.checkpoint_kinds?.includes("hidden")
                ? " · `hidden` is written but its restore is not implemented, so it is never reported as restorable"
                : ""}
            </li>
            <li>
              <span className="mono-value">alpha envelope</span> · {alphaMin} … {alphaMax}
            </li>
            <li>
              <span className="mono-value">precision</span> · {capabilities.precision} ·{" "}
              <span className="mono-value">layers</span> {capabilities.layer_count ?? "?"}
              {capabilities.kv_heads !== undefined && capabilities.kv_heads !== null
                ? ` · kv heads ${capabilities.kv_heads} of ${capabilities.heads ?? "?"}`
                : ""}
            </li>
          </ul>
        ) : (
          <p className="panel-note mono-plain">
            capabilities have not loaded, so no state can be reported.
          </p>
        )}
        <p className="panel-note mono-plain rt-quiet">
          every value above is published by the serving adapter; this panel keeps no list of
          its own that could drift from it.
        </p>
      </details>

      <details className="panel-details">
        <summary className="mono">what will be sent</summary>
        <pre className="config-pre mono-plain">
          {(() => {
            try {
              return JSON.stringify(buildConfig(), null, 2);
            } catch (error) {
              return String((error as Error).message || error);
            }
          })()}
        </pre>
      </details>
    </section>
  );
}
