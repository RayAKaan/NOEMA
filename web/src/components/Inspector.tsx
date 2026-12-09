/**
 * Reality inspector.
 *
 * The brief (§5) asks for a specific set of fields and one rule that governs all of them:
 * **only show what the backend provides, and distinguish unavailable from empty.** So each
 * field is rendered through `Field`, which has three states — a value, "not loaded" (the
 * document has not arrived), and "not provided" (the backend omits it, e.g. `gpu_ms` is
 * `null` for simulated runs). A blank where a number should be is never acceptable.
 */

import { useEffect, useState } from "react";
import { useStore } from "../state/store";
import type { GraphNode } from "../state/realityGraph";
import { ancestryOf, childrenOf, describeMask, siblingsOf } from "../state/realityGraph";
import { IconChevron } from "./icons";
import RuntimePanel from "./RuntimePanel";
import ShadowPanel from "./ShadowPanel";

interface FieldProps {
  label: string;
  value: React.ReactNode;
  /** A second line explaining where the value came from, or why it is absent. */
  hint?: string | null;
  mono?: boolean;
}

/**
 * One inspector row.
 *
 * `undefined` / `null` / `""` all render as the literal words "not provided" and are styled
 * differently from a real value. That distinction is a hard requirement: an empty token list
 * and an endpoint that could not supply a token list are different facts, and the inspector
 * must never let the reader conflate them.
 */
function Field({ label, value, hint, mono = true }: FieldProps) {
  const unavailable = value === undefined || value === null || value === "";
  return (
    <div className="field">
      <dt className="mono">{label}</dt>
      <dd className={unavailable ? "field-none" : mono ? "mono-value" : "field-text"}>
        {unavailable ? "not provided" : value}
        {hint ? <p className="field-hint mono-plain">{hint}</p> : null}
      </dd>
    </div>
  );
}

function Loading() {
  return <p className="inspector-note mono-plain">loading the Reality document…</p>;
}


/** Server timestamps are epoch seconds in this API; keep the raw value available on hover. */
function stamp(value: number | null | undefined): React.ReactNode {
  if (value === null || value === undefined) return null;
  const date = new Date(value * 1000);
  if (Number.isNaN(date.getTime())) return String(value);
  return (
    <time dateTime={date.toISOString()} title={`raw ${value}`}>
      {date.toLocaleString()}
    </time>
  );
}


/**
 * The inspector's seven sections.
 *
 * They were nine flat headings in one scroll, which meant the answer to "why is this token
 * here?" was three screens below the identity of the Reality you were asking about. The tabs
 * are the questions a person actually asks, in the order they ask them: what is this, where did
 * it come from, how was it generated, what was done to it, what tokens does it hold, what did
 * the cache do, and what is it related to.
 *
 * Every tab renders data that exists in the Reality document or the runtime record. There is no
 * tab that is waiting for a feature, and no tab that shows a placeholder metric.
 */
const TABS = [
  { id: "overview", label: "Overview" },
  { id: "provenance", label: "Provenance" },
  { id: "generation", label: "Generation" },
  { id: "steering", label: "Steering" },
  { id: "tokens", label: "Tokens" },
  { id: "cache", label: "Cache" },
  { id: "relationships", label: "Relations" },
  { id: "shadow", label: "Shadow" },
] as const;

type TabId = (typeof TABS)[number]["id"];

/**
 * Module-level, so the tab survives the inspector unmounting when an arrangement change swaps
 * the dock (chat ⇄ graph). A React state alone would silently reset to Overview every time the
 * user moved between arrangements, which is exactly the "switching arrangements must preserve
 * context" requirement this is here to satisfy.
 */
let rememberedTab: TabId = "overview";

export default function Inspector({ compact = false }: { compact?: boolean }) {
  const { state, actions, graph, selectedNode, loadDetails, loadRuntime, verifyRuntime } =
    useStore();
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [tab, setTabState] = useState<TabId>(rememberedTab);
  const setTab = (next: TabId) => {
    rememberedTab = next;
    setTabState(next);
  };

  // The runtime record is a property of a stored Reality, so it is fetched when the
  // selection changes and never recomputed from the graph node.
  const selectedId = selectedNode?.id ?? null;
  useEffect(() => {
    if (!selectedId) return;
    loadRuntime(selectedId);
  }, [selectedId, loadRuntime]);

  if (!selectedNode) {
    return (
      <aside className={`inspector ${compact ? "is-compact" : ""}`} aria-label="Reality provenance">
        <header className="panel-head">
          <span className="mono">Provenance</span>
        </header>
        <p className="inspector-note mono-plain">
          Nothing selected. Generate a Reality in the Manuscript, or select a node in the genealogy.
        </p>
  
    </aside>
    );
  }

  const details = selectedNode.details;
  const status = selectedNode.details_status;
  const masks = details?.masks || [];
  const ancestors = ancestryOf(graph, selectedNode.id);
  const kids = childrenOf(graph, selectedNode.id);
  const sibs = siblingsOf(graph, selectedNode.id);

  const open = (id: string) => {
    actions.select(id);
    loadDetails(id);
  };

  return (
    <aside className={`inspector ${compact ? "is-compact" : ""}`} aria-label="Reality provenance">
      <header className="panel-head">
        <span className="mono">Provenance</span>
        <span className={`chip ${selectedNode.simulated ? "sim" : "ok"}`}>
          {selectedNode.simulated ? "simulated" : "real"}
        </span>
      </header>

      {/* Roving tabindex: one stop for the whole tablist, arrows to move inside it. That is the
          WAI-ARIA tabs pattern, and it keeps the inspector from becoming nine tab stops. */}
      <div
        className="insp-tabs"
        role="tablist"
        aria-label="Inspector sections"
        onKeyDown={(event) => {
          const index = TABS.findIndex((entry) => entry.id === tab);
          if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
            event.preventDefault();
            const delta = event.key === "ArrowRight" ? 1 : -1;
            const next = TABS[(index + delta + TABS.length) % TABS.length];
            setTab(next.id);
            const el = event.currentTarget.querySelector<HTMLButtonElement>(
              `[data-tab="${next.id}"]`);
            el?.focus();
          } else if (event.key === "Home" || event.key === "End") {
            event.preventDefault();
            const next = event.key === "Home" ? TABS[0] : TABS[TABS.length - 1];
            setTab(next.id);
            event.currentTarget
              .querySelector<HTMLButtonElement>(`[data-tab="${next.id}"]`)?.focus();
          }
        }}
      >
        {TABS.map((entry) => (
          <button
            key={entry.id}
            type="button"
            role="tab"
            id={`insp-tab-${entry.id}`}
            data-tab={entry.id}
            aria-selected={tab === entry.id}
            aria-controls="insp-panel"
            tabIndex={tab === entry.id ? 0 : -1}
            className={`insp-tab mono ${tab === entry.id ? "is-on" : ""}`}
            onClick={() => setTab(entry.id)}
          >
            {entry.label}
          </button>
        ))}
      </div>

      <div
        className="insp-body"
        role="tabpanel"
        id="insp-panel"
        aria-labelledby={`insp-tab-${tab}`}
      >

      <section className="insp-section" hidden={tab !== "overview"} role="presentation">
        <h3 className="mono insp-title">Identity</h3>
        <dl className="fields">
          <Field label="reality" value={selectedNode.id} />
          <Field
            label="parent"
            value={selectedNode.parent_ids?.join(", ") || null}
            hint={selectedNode.parent_ids?.length ? null : "root Reality: no parent"}
          />
          <Field label="relation" value={selectedNode.relation} />
          <Field label="state" value={selectedNode.state} />
          <Field label="stop reason" value={details?.stop_reason} />
          <Field label="created" value={stamp(details?.created_at)} />
          <Field label="completed" value={stamp(details?.completed_at)} />
          <Field
            label="children / siblings"
            value={details ? `${kids.length} children / ${sibs.length} siblings` : null}
          />
          <Field
            label="tokens"
            value={
              details?.content
                ? `${details.content.prompt_token_ids?.length ?? 0} prompt + ${details.content.token_ids?.length ?? 0} generated`
                : details?.cost
                  ? `${details.cost.prompt_tokens ?? 0} prompt + ${details.cost.gen_tokens ?? 0} generated`
                  : null
            }
          />
          <Field
            label="runtime"
            value={
              details?.execution?.runtime
                ? `${details.execution.runtime.adapter ?? "adapter not provided"} / ${details.execution.runtime.engine ?? "engine not provided"}`
                : null
            }
          />
          <Field
            label="fault"
            value={details?.fault ? `${details.fault.kind ?? "unknown"} ? ${details.fault.detail ?? "no detail"}` : null}
            hint={details?.fault ? undefined : "no fault recorded"}
          />
        </dl>
      </section>

      <section className="insp-section" hidden={tab !== "overview"} role="presentation">
        <h3 className="mono insp-title">Model</h3>
        {details ? (
          <dl className="fields">
            <Field label="id" value={details.model?.id} />
            <Field label="family" value={details.model?.family} />
            <Field label="revision" value={details.model?.revision} />
            <Field label="precision" value={details.model?.precision} />
            <Field label="weights" value={details.model?.weight_hash} />
            <Field label="tokenizer" value={details.model?.tokenizer_hash} />
            <Field label="tok revision" value={details.model?.tokenizer_revision} />
          </dl>
        ) : status === "loading" ? (
          <Loading />
        ) : (
          <p className="inspector-note mono-plain">
            not loaded{selectedNode.details_error ? ` — ${selectedNode.details_error}` : ""}
          </p>
        )}
      </section>

      <section className="insp-section" hidden={tab !== "generation"} role="presentation">
        <h3 className="mono insp-title">Configuration</h3>
        {details ? (
          <>
            <dl className="fields">
              <Field label="config hash" value={details.config_hash} />
              <Field label="fingerprint" value={details.fingerprint} />
              <Field
                label="sampling"
                value={
                  details.generation?.sampling
                    ? `${details.generation.sampling.mode} · T ${details.generation.sampling.temperature}`
                    : null
                }
              />
              <Field label="seed" value={details.generation?.sampling?.seed} />
              <Field label="max tokens" value={details.generation?.max_new_tokens} />
            </dl>
            <h3 className="mono insp-title" style={{ marginTop: 14 }}>Recorded output</h3>
            {details.content?.text ? (
              <pre className="gen-output prose">{details.content.text}</pre>
            ) : (
              <p className="inspector-note mono-plain">no decoded text recorded for this Reality</p>
            )}
          </>
        ) : (
          <p className="inspector-note mono-plain">not loaded</p>
        )}
      </section>

      <section className="insp-section" hidden={tab !== "cache"} role="presentation">
        <h3 className="mono insp-title">Runtime</h3>
        {/* Planned, observed, checkpoint and verification, from the server's own record.
            `loadRuntime` is keyed on the selection, so this panel never shows one Reality's
            cache events under another's heading. */}
        <RuntimePanel
          runtime={selectedId ? state.runtime[selectedId] ?? null : null}
          status={
            (selectedId && state.runtimeStatus[selectedId]) || "idle"
          }
          error={selectedId ? state.runtimeError[selectedId] : null}
          onVerify={async () => {
            if (!selectedId) return;
            setVerifyError(null);
            const record = await verifyRuntime(selectedId);
            if (!record && state.runtimeError[selectedId]) {
              setVerifyError(state.runtimeError[selectedId]);
            }
          }}
          verifying={state.busy}
          verifyError={verifyError}
        />
      </section>

      <section className="insp-section" hidden={tab !== "generation"} role="presentation">
        <h3 className="mono insp-title">Execution</h3>
        {details ? (
          <dl className="fields">
            <Field label="cache" value={details.cache_mode} />
            <Field label="cache from" value={details.cache_from_token} hint="token index the cache was resumed at; null means nothing was reused" />
            <Field label="runtime" value={details.execution?.runtime?.adapter} />
            <Field label="engine" value={details.execution?.runtime?.engine} />
            <Field label="batch" value={details.execution?.batch?.size} />
            <Field label="gpu ms" value={details.cost?.gpu_ms} hint="null for simulated runs — no GPU was involved" />
            <Field label="ttft ms" value={details.cost?.ttft_ms} />
            <Field label="prompt tokens" value={details.cost?.prompt_tokens} />
            <Field label="gen tokens" value={details.cost?.gen_tokens} />
          </dl>
        ) : (
          <p className="inspector-note mono-plain">not loaded</p>
        )}
      </section>

      <section className="insp-section" hidden={tab !== "provenance"} role="presentation">
        <h3 className="mono insp-title">Provenance</h3>
        {details ? (
          <dl className="fields">
            <Field label="replayable" value={details.validation?.replayable} />
            <Field
              label="control cards"
              value={details.validation?.control_cards?.length ? details.validation.control_cards.join(", ") : null}
              hint={details.validation?.control_cards?.length ? null : "no validated control claims for this configuration"}
            />
            <Field
              label="flags"
              value={details.validation?.flags?.length ? details.validation.flags.join(", ") : null}
            />
            {/* The guardrail block is the detector's own record: it measures token-id
                repetition only. It is not a quality judgement and is labelled as such. */}
            <Field
              label="guardrail"
              value={details.guardrail?.scope ?? null}
              hint={
                details.guardrail?.records?.length
                  ? `${details.guardrail.records.length} readings · threshold ${
                      details.guardrail.max_repeat_ratio ?? "—"
                    } · repetition only`
                  : "repetition only; not a quality signal"
              }
            />
            <Field
              label="invariants"
              value={
                details.invariants?.length
                  ? `${details.invariants.length} checked · ${details.invariants.join(" ")}`
                  : null
              }
            />
          </dl>
        ) : (
          <p className="inspector-note mono-plain">not loaded</p>
        )}
      </section>

      <section className="insp-section" hidden={tab !== "relationships"} role="presentation">
        <h3 className="mono insp-title">Ancestry</h3>
        {ancestors.length ? (
          <ul className="nav-list">
            {ancestors.map((node) => (
              <li key={node.id}>
                <button type="button" className="nav-item" onClick={() => open(node.id)}>
                  <IconChevron width="12" height="12" style={{ transform: "rotate(180deg)" }} />
                  <span className="mono-value">{node.label}</span>
                  <span className="nav-id mono">{node.id.slice(-6)}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="inspector-note mono-plain">this is a root Reality</p>
        )}
      </section>

      <section className="insp-section" hidden={tab !== "relationships"} role="presentation">
        <h3 className="mono insp-title">Branching</h3>
        <dl className="fields">
          <Field label="children" value={kids.length} />
          <Field label="siblings" value={sibs.length} />
        </dl>
        {kids.length > 0 && (
          <>
            <h4 className="mono insp-subtitle">children</h4>
            <ul className="nav-list">
              {kids.map((node) => (
                <li key={node.id}>
                  <button type="button" className="nav-item" onClick={() => open(node.id)}>
                    <IconChevron width="12" height="12" />
                    <span className="mono-value">{node.label}</span>
                    <span className="nav-id mono">{node.id.slice(-6)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        {sibs.length > 0 && (
          <>
            <h4 className="mono insp-subtitle">siblings</h4>
            <ul className="nav-list">
              {sibs.map((node) => (
                <li key={node.id}>
                  <button type="button" className="nav-item" onClick={() => open(node.id)}>
                    <IconChevron width="12" height="12" />
                    <span className="mono-value">{node.label}</span>
                    <span className="nav-id mono">{node.id.slice(-6)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        <div className="insp-actions">
          <button
            type="button"
            className="ghost"
            onClick={() => {
              actions.setCompare("a", selectedNode.id);
              if (sibs.length) actions.setCompare("b", sibs[0].id);
              actions.setMode("compare");
            }}
            disabled={!sibs.length}
            title={sibs.length ? "Compare this Reality with a sibling" : "No siblings: this branch has not been forked"}
          >
            compare siblings
          </button>
          <button
            type="button"
            className="ghost"
            onClick={() => {
              actions.setParent(selectedNode.id);
              actions.setMode("chat");
            }}
          >
            continue from here
          </button>
        </div>
      </section>
      <section className="insp-section" hidden={tab !== "steering"} role="presentation">
        <h3 className="mono insp-title">Interventions</h3>
        <p className="inspector-note mono-plain">
          α is exploratory: it shifts the stream, it does not target a concept. These are the
          masks the engine resolved and applied — not a preview of what the controls would do.
        </p>
  <h3 className="mono insp-title" style={{ marginTop: 14 }}>
    Interventions
  </h3>
  {masks.length ? (
    <ul className="mask-list">
      {masks.map((mask) => {
        const d = describeMask(mask);
        return (
          <li key={d.id} className="mask">
            <div className="mask-head mono">
              <span>α {d.alpha.toFixed(2)}</span>
              <span>L{d.layer}</span>
              <span>{d.stream}</span>
            </div>
            <div className="mask-sub mono-plain">
              {d.scope} · {d.applies_at}
            </div>
            <div className="mask-id mono-value" title={d.id}>
              {String(d.id).slice(0, 20)}…
            </div>
          </li>
        );
      })}
    </ul>
  ) : (
    <p className="inspector-note mono-plain">
      none — this Reality ran with no intervention (a baseline).
    </p>
  )}
      </section>

      <section className="insp-section" hidden={tab !== "tokens"} role="presentation">
        <h3 className="mono insp-title">Tokens</h3>
        {details?.content ? (
          <>
            <dl className="fields">
              <Field
                label="prompt"
                value={`${details.content.prompt_token_ids?.length ?? 0} tokens`}
              />
              <Field
                label="generated"
                value={`${details.content.token_ids?.length ?? 0} tokens`}
              />
              <Field
                label="absolute range"
                value={`${details.content.start_token}…${details.content.end_token}`}
                hint="indices in the Reality's stored sequence, not in its text"
              />
              <Field label="prompt digest" value={details.content.prompt_ids_digest} />
              <Field label="first id" value={details.content.token_ids?.[0]} />
              <Field
                label="last id"
                value={details.content.token_ids?.[details.content.token_ids.length - 1]}
              />
            </dl>
            <p className="inspector-note mono-plain">
              A highlight in the document is text; these ids are the sequence the server can
              prove. The selection bar asks <span className="mono">POST
              /api/reality/{"{id}"}/selection</span> whether the two line up, and refuses when
              they do not.
            </p>
            {details.content.token_ids?.length ? (
              <div className="token-table-wrap">
                <table className="token-table">
                  <caption className="mono-plain">
                    Generated token sequence. Per-token text is not provided by this API; the
                    decoded generation is shown under Generation.
                  </caption>
                  <thead>
                    <tr>
                      <th className="mono" scope="col">position</th>
                      <th className="mono" scope="col">token id</th>
                    </tr>
                  </thead>
                  <tbody>
                    {details.content.token_ids.map((token, index) => (
                      <tr key={`${token}-${index}`}>
                        <td className="mono">{details.content!.start_token + index}</td>
                        <td className="mono-value">{token}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </>
        ) : (
          <p className="inspector-note mono-plain">not loaded</p>
        )}
      </section>

      <section className="insp-section" hidden={tab !== "shadow"} role="presentation">
        <ShadowPanel />
      </section>
      </div>
    </aside>
  );
}
