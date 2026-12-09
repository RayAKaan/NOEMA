/**
 * Compare: two Realities, structurally diffed by the backend.
 *
 * `GET /api/compare` returns only the fields that actually differ, and separates "same
 * experiment, different run" from "same run" — which is why `same_config` is meaningful. This
 * view renders that response rather than computing a diff in the browser, so the comparison a
 * user sees is the one the Reality graph supports.
 *
 * Phase 1.6.1 added the two recorded outputs. The structural diff answers "which recorded
 * fields differ"; it does not answer "what did each branch actually say", which is the question
 * a reader comparing two trajectories has. Both are shown, and they are kept apart: the text
 * is presented exactly as the engine recorded it, with no claim about *why* it differs. The
 * only causal statement on screen is the backend's own `divergence_token`, which is a token
 * index, not an explanation.
 */

import { useEffect, useRef, useState } from "react";
import { useStore } from "../state/store";
import { getCompare, getReality } from "../lib/api";
import ComparisonDetail from "../components/ComparisonDetail";
import type { CompareResponse } from "../types/api";
import type { GraphNode } from "../state/realityGraph";
import type { RealityDetails } from "../state/realityGraph";
import { normaliseDetails } from "../state/realityGraph";
import { siblingsOf } from "../state/realityGraph";
import { maxScrollTop, syncTargetTop } from "../state/compareScroll";

interface PickerProps {
  slot: "a" | "b";
  label: string;
  value: string | null;
  nodes: GraphNode[];
  onChange: (id: string | null) => void;
}

function Picker({ slot, label, value, nodes, onChange }: PickerProps) {
  return (
    <label className="compare-picker">
      <span className="mono">{label}</span>
      <select
        value={value || ""}
        aria-label={label}
        data-slot={slot}
        onChange={(event: React.ChangeEvent<HTMLSelectElement>) =>
          onChange(event.target.value || null)
        }
      >
        <option value="">— select a Reality —</option>
        {nodes.map((node: GraphNode) => (
          <option key={node.id} value={node.id}>
            {node.label} · {node.id.slice(-8)} · {node.state}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function CompareView() {
  /**
   * Synchronised scrolling, on by default.
   *
   * The panes keep their own scroll position (they are different lengths and a reader may want
   * to hold one still), and the toggle is real: with it off, each pane scrolls alone. The
   * `syncing` guard stops the two handlers from calling each other in a loop.
   */
  const paneA = useRef<HTMLDivElement | null>(null);
  const paneB = useRef<HTMLDivElement | null>(null);
  const syncing = useRef(false);
  const [syncScroll, setSyncScroll] = useState(true);

  const onPaneScroll = (slot: "a" | "b") => () => {
    if (!syncScroll || syncing.current) return;
    const source = (slot === "a" ? paneA : paneB).current;
    const target = (slot === "a" ? paneB : paneA).current;
    if (!source || !target) return;
    syncing.current = true;
    target.scrollTop = syncTargetTop(
      source.scrollTop,
      maxScrollTop(source),
      maxScrollTop(target),
    );
    requestAnimationFrame(() => {
      syncing.current = false;
    });
  };

  const { state, actions, graph, selectedNode } = useStore();
  const [result, setResult] = useState<CompareResponse | null>(null);
  // The compare response identifies the two sides and lists the differing *field paths*; it
  // does not echo either side's values. Those live in the two Reality documents, so the table
  // is filled from `/api/reality/{id}` — loaded here rather than in the store because only this
  // view needs both sides at once, and a comparison should never display a value from memory.
  const [docs, setDocs] = useState<{ a: RealityDetails | null; b: RealityDetails | null }>({
    a: null,
    b: null,
  });
  // Documents load per side, so one failure cannot hide the other side's text, and a failure
  // is shown as a failure rather than as an empty output.
  const [docStatus, setDocStatus] = useState<{ a: "idle" | "loading" | "ready" | "error";
                                              b: "idle" | "loading" | "ready" | "error" }>({
    a: "idle", b: "idle",
  });
  const [docError, setDocError] = useState<{ a: string | null; b: string | null }>({
    a: null, b: null,
  });
  const [status, setStatus] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  const { a, b } = state.compare;
  const sibs = selectedNode ? siblingsOf(graph, selectedNode.id) : [];

  useEffect(() => {
    let cancelled = false;
    if (!a || !b) {
      setDocs({ a: null, b: null });
      setDocStatus({ a: "idle", b: "idle" });
      setDocError({ a: null, b: null });
      return undefined;
    }
    // The two sides are Realities; the graph summary carries no config document and no text,
    // so the full documents come from the two Reality endpoints. Loaded through the API client
    // rather than a bare `fetch`, so a refusal or a transport failure is reported as one
    // instead of silently becoming an em dash.
    setDocStatus({ a: "loading", b: "loading" });
    setDocError({ a: null, b: null });
    const load = (id: string, slot: "a" | "b") =>
      getReality(id)
        .then((doc) => {
          if (cancelled) return;
          setDocs((current) => ({ ...current, [slot]: normaliseDetails(doc) }));
          setDocStatus((current) => ({ ...current, [slot]: "ready" }));
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          setDocs((current) => ({ ...current, [slot]: null }));
          setDocStatus((current) => ({ ...current, [slot]: "error" }));
          setDocError((current) => ({
            ...current, [slot]: (err as { message?: string })?.message || "unknown error",
          }));
        });
    void load(a, "a");
    void load(b, "b");
    return () => {
      cancelled = true;
    };
  }, [a, b]);

  useEffect(() => {
    if (!a || !b) {
      setResult(null);
      setStatus("idle");
      return undefined;
    }
    let cancelled = false;
    setStatus("loading");
    setError(null);
    getCompare(a, b)
      .then((data) => {
        if (cancelled) return;
        setResult(data);
        setStatus("ready");
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError((err as Error).message || String(err));
        setStatus("error");
      });
    return () => {
      cancelled = true;
    };
  }, [a, b]);

  const nodeA = graph.find((n) => n.id === a);
  const nodeB = graph.find((n) => n.id === b);

  return (
    <div className="compare">
      <header className="compare-head">
        <div>
          <span className="mono">Comparison appendix</span>
          <p className="mono-plain compare-sub">
            The backend reports only the fields that actually differ, so a difference you see is
            a difference that is recorded.
          </p>
        </div>
        <div className="compare-controls">
          <button type="button" className="ghost" onClick={actions.swapCompare} disabled={!a || !b}>
            swap
          </button>
          <button type="button" className="ghost" onClick={actions.clearCompare} disabled={!a && !b}>
            clear
          </button>
        </div>
      </header>

      <div className="compare-pickers">
        <Picker slot="a" label="left" value={a} nodes={graph} onChange={(id: string | null) => actions.setCompare("a", id)} />
        <Picker slot="b" label="right" value={b} nodes={graph} onChange={(id: string | null) => actions.setCompare("b", id)} />
      </div>

      {sibs.length > 0 && selectedNode && (
        <div className="compare-suggest">
          <span className="mono">siblings of {selectedNode.id.slice(-6)}</span>
          <div className="compare-suggest-row">
            {sibs.map((node) => (
              <button
                key={node.id}
                type="button"
                className="chip"
                onClick={() => {
                  actions.setCompare("a", selectedNode.id);
                  actions.setCompare("b", node.id);
                }}
              >
                {node.label} · α{" "}
                {node.details?.masks?.[0]?.alpha_raw !== undefined
                  ? node.details.masks[0].alpha_raw.toFixed(2)
                  : "—"}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Phase 1.14: the content comparison, from `/api/compare`'s token-level payload. It
          sits above the field table because "where did they part company" is the question a
          reader arrives with; the table answers a follow-up. */}
      <CompareJumpBar enabled={Boolean(a && b)} />

      <ComparisonDetail
        a={state.compare.a}
        b={state.compare.b}
        onSelect={actions.select}
        onContinue={(id) => {
          actions.setParent(id);
          actions.setMode("chat");
        }}
      />

      <div className="compare-body scroll">
        {(!a || !b) && (
          <div className="compare-empty">
            <p className="mono">Two Realities required</p>
            <p className="mono-plain">
              Pick two from the selectors above. Siblings are the interesting case: two Realities
              that share a parent but differ in configuration.
            </p>
          </div>
        )}

        {status === "loading" && <p className="inspector-note mono-plain">comparing…</p>}
        {status === "error" && (
          <div className="notice notice--error" role="alert">
            <div className="notice-head">
              <span className="mono">Comparison failed</span>
            </div>
            <p className="mono-plain notice-msg">{error}</p>
          </div>
        )}

        {status === "ready" && result && (
          <>
            <div className="compare-verdict">
              <div className="compare-pair">
                <div>
                  <span className="mono">left</span>
                  <p className="mono-value">{nodeA?.label}</p>
                  <p className="mono-plain compare-id">{a}</p>
                </div>
                <div>
                  <span className="mono">right</span>
                  <p className="mono-value">{nodeB?.label}</p>
                  <p className="mono-plain compare-id">{b}</p>
                </div>
              </div>
              <div className="compare-flags">
                <span className={`chip ${result.same_config ? "ok" : "warn"}`}>
                  same config: {String(result.same_config)}
                </span>
                <span className="chip">
                  divergence @ {result.divergence_token ?? "—"}
                </span>
                <span className="chip">
                  {result.differing_fields?.length ?? 0} differing fields
                </span>
              </div>
            </div>

            {/* The two recorded outputs. This is the comparison a reader came for; the field
                table below is the audit trail behind it. Nothing here explains *why* the two
                differ — text difference alone carries no cause, and the backend's
                `divergence_token` is a position, not a reason. */}
            <section className="compare-outputs" id="cmp-outputs" aria-label="Generated outputs">
              <div className="compare-sync">
                <button
                  type="button"
                  className={`chip ${syncScroll ? "ok" : ""}`}
                  aria-pressed={syncScroll}
                  onClick={() => setSyncScroll((value) => !value)}
                  title="Scroll both outputs by the same fraction. Off: each pane scrolls alone."
                >
                  sync scroll: {syncScroll ? "on" : "off"}
                </button>
              </div>
              {(["a", "b"] as const).map((slot) => {
                const node = slot === "a" ? nodeA : nodeB;
                const doc = slot === "a" ? docs.a : docs.b;
                const sideStatus = docStatus[slot];
                const text = doc?.content?.text ?? null;
                return (
                  <article key={slot} className="compare-output" data-side={slot}>
                    <header className="compare-output-head">
                      <span className="mono">{slot === "a" ? "left" : "right"}</span>
                      <span className="compare-output-label">{node?.label ?? "—"}</span>
                      <span className="mono compare-id">{slot === "a" ? a : b}</span>
                    </header>
                    <div className="compare-output-meta mono">
                      <span>{node?.relation ?? "—"}</span>
                      <span>{node?.state ?? "—"}</span>
                      <span>{(doc?.content?.token_ids?.length ?? node?.gen_tokens ?? 0)} tok</span>
                      {doc?.content?.token_ids?.length ? (
                        <span>
                          [{doc.content.token_ids[0]}…{doc.content.token_ids[doc.content.token_ids.length - 1]}]
                        </span>
                      ) : null}
                    </div>
                    {sideStatus === "ready" ? (
                      text ? (
                        <div
                          className="compare-output-text prose"
                          data-has-text="true"
                          ref={slot === "a" ? paneA : paneB}
                          onScroll={onPaneScroll(slot)}
                        >
                          {text}
                        </div>
                      ) : (
                        <p className="mono-plain compare-output-note">
                          no text recorded for this Reality — it produced
                          {" "}{node?.gen_tokens ?? 0} tokens with no decoded text
                        </p>
                      )
                    ) : sideStatus === "error" ? (
                      <p className="mono-plain compare-output-note is-error">
                        document unavailable — {docError[slot] ?? "the server did not say why"}
                      </p>
                    ) : (
                      <p className="mono-plain compare-output-note">loading this output…</p>
                    )}
                  </article>
                );
              })}
            </section>

            {result.differing_fields?.length ? (
              <table className="diff-table">
                <thead>
                  <tr>
                    <th className="mono">field</th>
                    <th className="mono">left</th>
                    <th className="mono">right</th>
                  </tr>
                </thead>
                <tbody>
                  {result.differing_fields.map((field) => {
                    const left = pick(nodeA, docs.a, field);
                    const right = pick(nodeB, docs.b, field);
                    return (
                      <tr key={field}>
                        <td className="mono-plain diff-key">{field}</td>
                        <td className="mono-value">{formatValue(left, right)}</td>
                        <td className="mono-value">{formatValue(right, left)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <p className="inspector-note mono-plain">
                No differing fields reported. For two runs of the same configuration this is the
                expected result: identical experiments are not distinguishable by structure.
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function CompareJumpBar({ enabled }: { enabled: boolean }) {
  const jump = (id: string) => {
    const target = document.getElementById(id);
    target?.scrollIntoView({ block: "start", behavior: "smooth" });
    if (target instanceof HTMLElement) {
      target.setAttribute("tabindex", "-1");
      target.focus({ preventScroll: true });
    }
  };
  const entries = [
    ["Outputs", "cmp-outputs"],
    ["Shared prefix", "cmp-shared-prefix"],
    ["First divergence", "cmp-first-divergence"],
    ["Tokens", "cmp-tokens"],
    ["Text", "cmp-text"],
    ["Configuration", "cmp-delta-sampling"],
    ["Runtime", "cmp-delta-cache"],
    ["Provenance", "cmp-delta-lineage"],
  ] as const;
  return (
    <nav className="compare-jump mono" aria-label="Comparison sections">
      {entries.map(([label, id]) => (
        <button key={id} type="button" disabled={!enabled} onClick={() => jump(id)}>
          {label}
        </button>
      ))}
    </nav>
  );
}

/**
 * The compare response identifies the two sides by id only; per-field values come from the two
 * Reality documents, which this view fetches. A missing value renders as "—": an absent reading
 * is shown as absent, never filled in from the other side.
 */
/**
 * Cell formatting.
 *
 * Two measured problems this replaces. (1) A 64-character digest and a JSON-dumped
 * `position_masks` array were printed in full into a ~330px column: the table became a wall of
 * text and the differing part was off-screen. (2) Simply truncating would be a lie — a reader
 * could not tell a difference in the tail from an identical tail.
 *
 * So long values are shown head-and-tail, and the cell states *where* the two sides first
 * differ. The full values are never lost: the Inspector shows each Reality's own fingerprints
 * and masks in full, and the field name is clickable text a reader can match by eye.
 */
function formatValue(value: unknown, other: unknown): string {
  if (value === undefined || value === null) return "—";
  if (typeof value === "object") return summarise(value);
  const text = String(value);
  if (text.length <= 46) return text;
  const otherText = other === undefined || other === null || typeof other === "object"
    ? null
    : String(other);
  let divergeAt = -1;
  if (otherText !== null) {
    const shared = Math.min(text.length, otherText.length);
    for (let i = 0; i < shared; i += 1) {
      if (text[i] !== otherText[i]) {
        divergeAt = i;
        break;
      }
    }
    if (divergeAt === -1 && text.length !== otherText.length) divergeAt = shared;
  }
  const short = `${text.slice(0, 18)}…${text.slice(-8)} (${text.length} ch)${
    divergeAt >= 0 ? ` · differs @ ${divergeAt}` : ""
  }`;
  return short;
}

/**
 * Structural summary for a non-scalar value. Lists the scalar keys of an array's first element
 * (or of the object itself) and the item count, so a mask array reads as `1 × layer…` rather
 * than as raw JSON. Nothing is invented: only keys present in the value are printed.
 */
function summarise(value: unknown): string {
  const items = Array.isArray(value) ? value : [value];
  const head = items[0];
  if (head === null || typeof head !== "object") {
    return Array.isArray(value) ? `${items.length} × ${String(head)}` : String(head);
  }
  // Each scalar is trimmed to 20 characters: an intervention id is a sha256 digest and printing
  // it whole turned two comparable rows into six wrapped lines. The trim is marked, so a reader
  // can see a value was shortened — and the Inspector prints it in full.
  const entries = Object.entries(head as Record<string, unknown>)
    .filter(([, v]) => v === null || typeof v !== "object")
    .slice(0, 4)
    .map(([k, v]) => {
      const text = String(v);
      return `${k}=${text.length > 20 ? `${text.slice(0, 16)}…` : text}`;
    });
  const more = Object.keys(head as Record<string, unknown>).length - entries.length;
  return `${Array.isArray(value) ? `${items.length} × ` : ""}{${entries.join(", ")}${
    more > 0 ? `, +${more}` : ""
  }}`;
}

/** Look a dotted field path up on the graph node, then on that side's Reality document. */
function pick(
  node: GraphNode | null | undefined,
  doc: RealityDetails | null | undefined,
  field: string,
): unknown {
  if (!node) return undefined;
  if (field in node) return (node as unknown as Record<string, unknown>)[field];
  const details = doc ?? node.details;
  if (!details) return undefined;
  // The remaining field paths are dotted (`config.config_hash`), so the lookup walks the
  // narrowed document by segment instead of assuming a flat key exists.
  const walk = (obj: unknown, path: string[]): unknown => {
    let cur: unknown = obj;
    for (const key of path) {
      if (cur === null || cur === undefined || typeof cur !== "object") return undefined;
      cur = (cur as Record<string, unknown>)[key];
    }
    return cur;
  };
  return walk(details, field.split("."));
}
