/**
 * The manuscript: one continuous document, not a stack of cards.
 */

import { useEffect, useRef, useState } from "react";
import { documentExportUrl } from "../lib/api";
import { segmentIsExact, segmentLimitation } from "../state/document";
import type { useManuscript } from "../state/document";
import type { DocumentSegment } from "../types/api";

function shortId(id: string | null): string {
  if (!id) return "—";
  return id.length > 12 ? `${id.slice(0, 8)}` : id;
}

function Marker({ segment }: { segment: DocumentSegment }) {
  if (segment.kind === "generated") {
    return (
      <span className="ms-marker mono">
        <span className="ms-kind">Generated continuation</span>
        <span className="ms-origin">from {shortId(segment.reality_id)}</span>
        {segment.token_span ? (
          <span className="ms-span">
            tokens {segment.token_span.start}-{segment.token_span.end}
          </span>
        ) : null}
      </span>
    );
  }
  if (segment.kind === "edited") {
    return (
      <span className="ms-marker mono is-edited">
        <span className="ms-kind">Edited from generation</span>
        <span className="ms-origin">{shortId(segment.reality_id)}</span>
        <span className="ms-span">no longer exact tokens</span>
      </span>
    );
  }
  return (
    <span className="ms-marker mono is-user">
      <span className="ms-kind">You wrote</span>
    </span>
  );
}

export default function Manuscript({
  manuscript,
}: {
  manuscript: ReturnType<typeof useManuscript>;
}) {
  const [titleDraft, setTitleDraft] = useState<string | null>(null);
  const document = manuscript.document;

  const bodyRef = useRef<HTMLDivElement | null>(null);
  const segmentCount = document?.segments.length ?? 0;
  const seenCount = useRef(segmentCount);
  useEffect(() => {
    if (segmentCount > seenCount.current) {
      const last = bodyRef.current?.querySelector<HTMLElement>(".ms-seg:last-of-type");
      last?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    seenCount.current = segmentCount;
  }, [segmentCount]);

  if (manuscript.status === "loading" || manuscript.status === "idle") {
    return (
      <section className="manuscript" aria-label="Manuscript" aria-busy="true">
        <p className="mono-plain ms-note">Opening the manuscript…</p>
      </section>
    );
  }

  if (manuscript.status === "error" || !document) {
    return (
      <section className="manuscript" aria-label="Manuscript">
        <p className="mono-plain ms-note is-error">
          The manuscript could not be opened. {manuscript.error ?? "The server did not provide a reason."}
        </p>
        <button type="button" className="ghost" onClick={() => void manuscript.reload()}>
          Try again
        </button>
      </section>
    );
  }

  const commit = (segment: DocumentSegment, element: HTMLElement) => {
    const text = element.innerText.replace(/\u00a0/g, " ");
    if (text === segment.text) return;
    manuscript.editSegment(segment.id, text);
  };

  return (
    <section className="manuscript" aria-label="Manuscript">
      <header className="ms-head">
        <div className="ms-head-main">
          <p className="ms-eyebrow mono">Manuscript</p>
          <input
            className="ms-title"
            value={titleDraft ?? document.title}
            aria-label="Document title"
            onChange={(event) => setTitleDraft(event.target.value)}
            onBlur={() => {
              if (titleDraft !== null && titleDraft.trim() && titleDraft !== document.title) {
                manuscript.rename(titleDraft.trim());
              }
              setTitleDraft(null);
            }}
          />
          <p className="ms-byline">
            A working manuscript. Generated continuations remain exact until you edit them.
          </p>
        </div>
        <div className="ms-head-meta">
          <span className="ms-meta mono-plain">
            Revision {document.revision}
            {manuscript.saving ? " · Saving…" : manuscript.error ? " · Unsaved changes" : " · Saved"}
          </span>
          <a className="ms-export mono" href={documentExportUrl(document.document_id)} download>
            Export
          </a>
        </div>
      </header>

      {manuscript.error ? (
        <p className="ms-note mono-plain is-error" role="alert">
          {manuscript.error}
        </p>
      ) : null}

      <div
        className="ms-body scroll"
        ref={bodyRef}
        tabIndex={0}
        aria-label="Manuscript body"
      >
        {document.segments.length === 0 ? (
          <div className="ms-empty">
            <p className="ms-empty-kicker mono">Start writing</p>
            <h2 className="ms-empty-title">This manuscript is where generations land.</h2>
            <p className="mono-plain">
              Write an opening passage below and generate. The result appears here as a recorded
              continuation. Text you add is marked as yours, and edited generated text is marked
              as edited because it is no longer the exact generated token sequence.
            </p>
          </div>
        ) : null}

        {document.segments.map((segment) => {
          const exact = segmentIsExact(segment);
          const limitation = segmentLimitation(segment);
          return (
            <article
              key={segment.id}
              className={`ms-seg ms-seg--${segment.kind}`}
              data-segment-id={segment.id}
            >
              <div
                className="ms-text prose"
                data-select-source={exact ? segment.reality_id : undefined}
                contentEditable
                suppressContentEditableWarning
                role="textbox"
                aria-multiline="true"
                aria-label={
                  segment.kind === "user"
                    ? "Your paragraph"
                    : segment.kind === "edited"
                      ? "Edited paragraph"
                      : "Generated paragraph"
                }
                spellCheck={false}
                onBlur={(event) => commit(segment, event.currentTarget)}
              >
                {segment.text}
              </div>
              <footer className="ms-foot">
                <Marker segment={segment} />
                {limitation ? <span className="ms-limit mono-plain">{limitation}</span> : null}
                <button
                  type="button"
                  className="ms-remove mono"
                  aria-label="Remove this paragraph from the document"
                  onClick={() => manuscript.removeSegment(segment.id)}
                >
                  remove
                </button>
              </footer>
            </article>
          );
        })}
      </div>
      <footer className="ms-page-foot mono">
        <span>Generated text remains exact until edited.</span>
        <span>{document.segments.length} segments · revision {document.revision}</span>
      </footer>
    </section>
  );
}
