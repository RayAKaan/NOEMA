/**
 * Phase 1.10 (DW-09) — explore directions: price the fan-out, then run it.
 *
 * Two hard requirements from the roadmap are structural here:
 *
 *  * **Cost is disclosed before the run.** This panel calls `/api/fanout/plan` first and shows
 *    the worst-case token count against the budget; the execute button is disabled until a plan
 *    exists. The server refuses an over-budget plan with a number, and that number is shown.
 *  * **The children are siblings, not a fork.** Each result carries the shared `cycle_id` and
 *    mutual `sibling_ids`, so the graph draws a fan. This panel never sequences them.
 *
 * The axes are explicit. There is no "just give me three" button: three identical requests are
 * not a choice, and the server refuses them too.
 */
import { useState } from "react";

import {
  ApiError,
  planFanout,
  runFanout,
  type FanoutPlan,
  type FanoutRequest,
  type FanoutResult,
} from "../lib/api";
import type { BranchConfig } from "../types/api";

export interface FanoutPanelProps {
  conversationId: string;
  parentId: string | null;
  config: BranchConfig;
  maxNewTokens: number;
  onSelect: (realityId: string) => void;
  onCreated: () => void;
  onCompare: (a: string, b: string) => void;
  onContinue: (realityId: string) => void;
}

type Axis = "temperature" | "alpha" | "seed";

const PRESETS: Record<Axis, { values: number[]; label: string; hint: string }> = {
  temperature: {
    values: [0, 0.4, 0.8, 1.2],
    label: "temperature",
    hint: "sampling randomness: 0 is greedy, so the same request gives the same text",
  },
  alpha: {
    values: [-1.5, -0.5, 0, 0.5, 1.5],
    label: "alpha",
    hint: "intervention magnitude on the current layer and stream",
  },
  seed: {
    values: [1, 2, 3],
    label: "seed",
    hint: "sampling seed: same seed and settings reproduce the same sequence",
  },
};

export default function FanoutPanel({
  conversationId,
  parentId,
  config,
  maxNewTokens,
  onSelect,
  onCreated,
  onCompare,
  onContinue,
}: FanoutPanelProps) {
  const [axis, setAxis] = useState<Axis>("temperature");
  const [chosen, setChosen] = useState<number[]>(PRESETS.temperature.values.slice(0, 3));
  const [budget, setBudget] = useState(4000);
  const [plan, setPlan] = useState<FanoutPlan | null>(null);
  const [result, setResult] = useState<FanoutResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const request = (): FanoutRequest | null => {
    if (!parentId) return null;
    return {
      conversation_id: conversationId,
      parent_reality_id: parentId,
      config,
      prompt: "",
      alphas: axis === "alpha" ? chosen : null,
      temperatures: axis === "temperature" ? chosen : null,
      seeds: axis === "seed" ? chosen : null,
      max_new_tokens: maxNewTokens,
      budget,
    };
  };

  const price = async () => {
    const body = request();
    if (!body) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setPlan(await planFanout(body));
    } catch (failure) {
      setPlan(null);
      setError(failure instanceof ApiError ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  };

  const execute = async () => {
    const body = request();
    if (!body || !plan) return;
    setBusy(true);
    setError(null);
    try {
      const outcome = await runFanout(body);
      setResult(outcome);
      onCreated();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  };

  const toggle = (value: number) => {
    setPlan(null);
    setResult(null);
    setChosen((prev) =>
      prev.includes(value) ? prev.filter((v) => v !== value) : [...prev, value].sort((a, b) => a - b),
    );
  };

  const switchAxis = (next: Axis) => {
    setAxis(next);
    setChosen(PRESETS[next].values.slice(0, 3));
    setPlan(null);
    setResult(null);
  };

  return (
    <section className="fanout" aria-labelledby="fanout-heading">
      <header className="col-head">
        <span className="mono" id="fanout-heading">
          Explore directions
        </span>
        <span className="mono col-count">{chosen.length}</span>
      </header>

      {!parentId ? (
        <p className="inspector-note mono-plain">
          Select a generation first. Alternatives are generated from one selected generation.
        </p>
      ) : (
        <div className="fanout-body">
          <div className="fanout-axes" role="radiogroup" aria-label="Vary">
            {(Object.keys(PRESETS) as Axis[]).map((key) => (
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={axis === key}
                className={`chip ${axis === key ? "is-on" : ""}`}
                onClick={() => switchAxis(key)}
              >
                {PRESETS[key].label}
              </button>
            ))}
          </div>
          <p className="fanout-hint mono-plain">{PRESETS[axis].hint}</p>

          <div className="fanout-values">
            {PRESETS[axis].values.map((value) => (
              <label key={value} className="mono fanout-value">
                <input
                  type="checkbox"
                  checked={chosen.includes(value)}
                  onChange={() => toggle(value)}
                />
                {PRESETS[axis].label} {value}
              </label>
            ))}
          </div>

          <label className="fanout-budget mono">
            token budget
            <input
              type="number"
              min={1}
              step={100}
              value={budget}
              onChange={(event) => {
                setBudget(Number(event.target.value));
                setPlan(null);
              }}
            />
          </label>

          <div className="fanout-actions">
            <button type="button" className="ghost" onClick={price} disabled={busy || chosen.length < 2}>
              price it
            </button>
            <button type="button" className="ghost" onClick={execute} disabled={busy || !plan}>
              generate {chosen.length}
            </button>
          </div>

          {error ? (
            <p className="fanout-error" role="alert">
              {error}
            </p>
          ) : null}

          {plan && !result ? (
            <dl className="fanout-plan">
              <div>
                <dt>variants</dt>
                <dd className="mono">{plan.n}</dd>
              </div>
              <div>
                <dt>worst case</dt>
                <dd className="mono">
                  {plan.worst_case_tokens} of {plan.budget} tokens
                </dd>
              </div>
              <div>
                <dt>headroom</dt>
                <dd className="mono">{plan.headroom}</dd>
              </div>
              <div>
                <dt>prompt tokens (shared)</dt>
                <dd className="mono">{plan.prompt_tokens}</dd>
              </div>
            </dl>
          ) : null}

          {result ? (
            <div className="fanout-result">
              <p className="mono fanout-summary">
                {result.realities.length} generated
                {result.complete ? "" : ` · ${result.failures.length} refused`}
              </p>
              {result.failures.length > 0 ? (
                <ul className="fanout-failures">
                  {result.failures.map((failure) => (
                    <li key={failure.index} className="mono">
                      variant {failure.index + 1}: {failure.code} — {failure.detail}
                    </li>
                  ))}
                </ul>
              ) : null}

              <ol className="fanout-siblings">
                {result.realities.map((reality, index) => (
                  <li key={reality.reality_id} className="fanout-sibling">
                    <button
                      type="button"
                      className="link mono"
                      onClick={() => onSelect(reality.reality_id)}
                    >
                      sibling {index + 1}
                    </button>
                    <span className="mono fanout-sibling-meta">
                      {Object.entries(result.plan.variants[index]?.axes ?? {})
                        .map(([key, value]) => `${key} ${value}`)
                        .join(" · ")}
                    </span>
                    <span className="fanout-sibling-actions">
                      <button
                        type="button"
                        className="link"
                        onClick={() => onCompare(result.ids[0], reality.reality_id)}
                        disabled={index === 0}
                      >
                        compare
                      </button>
                      <button type="button" className="link" onClick={() => onContinue(reality.reality_id)}>
                        continue
                      </button>
                    </span>
                  </li>
                ))}
              </ol>
              <p className="fanout-note mono-plain">
                These are siblings: one cycle, one parent, no ordering. Continuing from one makes
                a child of it, not of the others.
              </p>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
