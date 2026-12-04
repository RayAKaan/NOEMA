/**
 * The manuscript: one continuous document, not a stack of cards.
 *
 * Every segment states its own authorship, and the statement is not decoration — it decides
 * what the interface may offer. A `generated` segment carries `data-select-source`, so the
 * selection bar can ask the server to verify a highlight against that Reality's stored ids.
 * An `edited` or `user` segment does not, because there is no exact token sequence behind its
 * characters any more, and offering one would be the lie this whole architecture exists to
 * prevent.
 *
 * Editing is direct (the text is focusable and editable in place). When a segment is committed
 * the server decides the new authorship and returns the document; this component never guesses
 * the transition itself.
 */

import { useState } from "react";
import { documentExportUrl } from "../lib/api";
import { segmentIsExact, segmentLimitation } from "../state/document";
import type { useManuscript } from "../state/document";
import type { DocumentSegment } from "../types/api";

function shortId(id: string | null): string {
  if (!id) return "—";
  return id.length > 12 ? `${id.slice(0, 11)}…` : id;
}

function Marker({ segment }: { segment: DocumentSegment }) {
  if (segment.kind === "generated") {
    return (
      <span className="ms-marker mono">
        <span className="ms-kind">generated</span>
        <span className="ms-origin">{shortId(segment.reality_id)}</span>
        {segment.token_span ? (
          <span className="ms-span">
            tokens {segment.token_span.start}–{segment.token_span.end}
          </span>
        ) : null}
      </span>
    );
  }
  if (segment.kind === "edited") {
    return (
      <span className="ms-marker mono is-edited">
        <span className="ms-kind">edited</span>
        <span className="ms-origin">from {shortId(segment.reality_id)}</span>
        <span className="ms-span">not exact tokens</span>
      </span>
    );
  }
  return (
    <span className="ms-marker mono is-user">
      <span className="ms-kind">written</span>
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

  if (manuscript.status === "loading" || manuscript.status === "idle") {
    return (
      <section className="manuscript" aria-label="Manuscript" aria-busy="true">
        <p className="mono-plain ms-note">opening the manuscript…</p>
      </section>
    );
  }

  if (manuscript.status === "error" || !document) {
    return (
      <section className="manuscript" aria-label="Manuscript">
        <p className="mono-plain ms-note is-error">
          the manuscript could not be opened — {manuscript.error ?? "the server did not say why"}
        </p>
        <button type="button" className="ghost" onClick={() => void manuscript.reload()}>
          try again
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
        <span className="ms-meta mono">
          rev {document.revision}
          {manuscript.saving ? " · saving…" : manuscript.error ? " · unsaved" : " · saved"}
        </span>
        <a className="ms-export mono" href={documentExportUrl(document.document_id)} download>
          export
        </a>
      </header>

      {manuscript.error ? (
        <p className="ms-note mono-plain is-error" role="alert">
          {manuscript.error}
        </p>
      ) : null}

      <div className="ms-body scroll">
        {document.segments.length === 0 ? (
          <div className="ms-empty">
            <p className="mono">empty document</p>
            <p className="mono-plain">
              Write a prompt below and generate — the result lands here as a segment that
              remembers which Reality produced it. Text you type is marked as yours, and edited
              generated text is marked as edited, because it stops being exact tokens.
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
                // Only an unedited generated segment can be checked against stored ids.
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
    </section>
  );
}
