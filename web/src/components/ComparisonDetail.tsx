/**
 * Phase 1.14 (DW-12) — the comparison a reader came for.
 *
 * `GET /api/compare` returns content: where the token sequences part company, a text diff
 * aligned on the shared prefix, and the metadata deltas ordered the way a person asks (identity
 * → sampling → intervention → cache → lineage). This component renders those and adds nothing.
 *
 * The one sentence it will not write is "this output is better". Two outputs are two outputs;
 * the panel says what differs and refuses to rank. When the backend says the two are not
 * comparable — different weights or, worse, different tokenizers — the panel leads with that,
 * because a token-level difference between two tokenizers is not a fact about anything.
 */
import { useEffect, useState } from "react";

import { ApiError, getComparison, type ComparisonResponse, type ComparisonDelta } from "../lib/api";
import { sideSegments, type SideSegment } from "../lib/textDiff";

export interface ComparisonDetailProps {
  a: string | null;
  b: string | null;
  onSelect: (realityId: string) => void;
  onContinue: (realityId: string) => void;
}

const CLASS_ORDER: ComparisonDelta["class"][] = [
  "identity",
  "sampling",
  "intervention",
  "cache",
  "lineage",
];

const CLASS_COPY: Record<ComparisonDelta["class"], string> = {
  identity: "different model or runtime — a difference here is not attributable to the controls",
  sampling: "sampling settings differ",
  intervention: "interventions differ",
  cache: "cache state differs — this explains a shared prefix, it does not make the outputs equal",
  lineage: "different place in the graph",
};

function render(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value).slice(0, 220);
  return String(value);
}

function MarkedText({ segments, side }: { segments: SideSegment[]; side: "a" | "b" }) {
  return (
    <>
      {segments.map((segment, index) =>
        segment.changed ? (
          <mark key={index} className={`cmp-mark cmp-mark--${side}`} data-changed="true">
            {segment.text}
          </mark>
        ) : (
          <span key={index}>{segment.text}</span>
        ),
      )}
    </>
  );
}

export default function ComparisonDetail({ a, b, onSelect, onContinue }: ComparisonDetailProps) {
  const [report, setReport] = useState<ComparisonResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!a || !b || a === b) {
      setReport(null);
      return;
    }
    let cancelled = false;
    setError(null);
    getComparison(a, b)
      .then((payload) => {
        if (!cancelled) setReport(payload);
      })
      .catch((failure: unknown) => {
        if (!cancelled) setError(failure instanceof ApiError ? failure.message : String(failure));
      });
    return () => {
      cancelled = true;
    };
  }, [a, b]);

  if (!a || !b) {
    return (
      <p className="inspector-note mono-plain">
        Choose two Realities. The comparison reads their stored tokens, so it compares what was
        recorded, not what was remembered.
      </p>
    );
  }
  if (a === b) {
    return <p className="inspector-note mono-plain">These are the same Reality.</p>;
  }
  if (error) {
    return (
      <p className="compare-error" role="alert">
        {error}
      </p>
    );
  }
  if (!report) return <p className="compare-loading mono-plain">Comparing…</p>;

  const grouped = CLASS_ORDER.map((kind) => ({
    kind,
    deltas: report.deltas.filter((delta) => delta.class === kind),
  })).filter((group) => group.deltas.length > 0);

  const opcodes = Array.isArray(report.text.opcodes) ? report.text.opcodes : [];
  const segmentsA = sideSegments(report.a.text, opcodes, "a");
  const segmentsB = sideSegments(report.b.text, opcodes, "b");
  const changedRegions = opcodes.filter((opcode) => opcode[0] !== "equal").length;

  return (
    <div className="cmp" data-comparable={report.comparable}>
      <section className="cmp-verdict">
        <p className="cmp-explanation">{report.explanation}</p>
        {!report.comparable ? (
          <p className="cmp-incomparable" role="note">
            <b>Not comparable.</b> {report.comparable_reason}
          </p>
        ) : null}
      </section>

      <section className="cmp-tokens" id="cmp-tokens" aria-label="Token divergence">
        <dl className="cmp-facts">
          <div id="cmp-shared-prefix">
            <dt>shared prefix</dt>
            <dd className="mono">{report.tokens.shared_prefix} tokens</dd>
          </div>
          <div id="cmp-first-divergence">
            <dt>first divergence</dt>
            <dd className="mono">
              {report.tokens.first_divergence === null
                ? "none — one sequence is a prefix of the other"
                : `token ${report.tokens.first_divergence}`}
            </dd>
          </div>
          <div>
            <dt>lengths</dt>
            <dd className="mono">
              {report.tokens.a_len} vs {report.tokens.b_len}
            </dd>
          </div>
          <div>
            <dt>identical</dt>
            <dd className="mono">{report.tokens.identical ? "yes" : "no"}</dd>
          </div>
        </dl>
      </section>

      <section className="cmp-text" id="cmp-text" aria-label="Text difference">
        {segmentsA && segmentsB ? (
          <>
            <p className="cmp-text-note mono-plain">
              Shared text is unmarked. Changed spans are marked;{" "}
              {changedRegions} differing {changedRegions === 1 ? "region" : "regions"}.
            </p>
            {(["a", "b"] as const).map((side) => {
              const segments = side === "a" ? segmentsA : segmentsB;
              const id = side === "a" ? report.a.reality_id : report.b.reality_id;
              return (
                <div key={side} className={`cmp-col cmp-col--${side}`} data-side={side}>
                  <header className="cmp-col-head mono">
                    <span>{side === "a" ? "A" : "B"}</span>
                    <span>{id.slice(-8)}</span>
                  </header>
                  <pre className="cmp-col-body"><MarkedText segments={segments} side={side} /></pre>
                </div>
              );
            })}
          </>
        ) : (
          <>
            <div className="cmp-side">
              <header className="mono">A · shared</header>
              <pre className="cmp-pre">{report.text.shared || "—"}</pre>
            </div>
            <div className="cmp-side cmp-side--a">
              <header className="mono">A only</header>
              <pre className="cmp-pre">{report.text.a_only || "—"}</pre>
            </div>
            <div className="cmp-side cmp-side--b">
              <header className="mono">B only</header>
              <pre className="cmp-pre">{report.text.b_only || "—"}</pre>
            </div>
          </>
        )}
      </section>

      {grouped.length > 0 ? (
        <section className="cmp-deltas" id="cmp-deltas" aria-label="Metadata differences">
          {grouped.map((group) => (
            <div key={group.kind} id={`cmp-delta-${group.kind}`} className="cmp-delta-group" data-class={group.kind}>
              <h3 className="mono">{group.kind}</h3>
              <p className="cmp-delta-note mono-plain">{CLASS_COPY[group.kind]}</p>
              <table className="cmp-table">
                <tbody>
                  {group.deltas.map((delta) => (
                    <tr key={delta.field}>
                      <th scope="row" className="mono">
                        {delta.field}
                      </th>
                      <td className="mono">{render(delta.a)}</td>
                      <td className="mono">{render(delta.b)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </section>
      ) : (
        <p className="mono-plain cmp-nodeltas">
          No recorded field differs. The difference is in the generated tokens only.
        </p>
      )}

      <footer className="cmp-actions">
        <button type="button" className="ghost" onClick={() => onSelect(report.a.reality_id)}>
          inspect A
        </button>
        <button type="button" className="ghost" onClick={() => onSelect(report.b.reality_id)}>
          inspect B
        </button>
        <button type="button" className="ghost" onClick={() => onContinue(report.a.reality_id)}>
          continue from A
        </button>
        <button type="button" className="ghost" onClick={() => onContinue(report.b.reality_id)}>
          continue from B
        </button>
      </footer>
    </div>
  );
}
