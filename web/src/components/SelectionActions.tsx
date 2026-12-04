/**
 * The selection action surface.
 *
 * It offers what the engine can actually do, and it names the difference between the two
 * things a user is likely to assume are the same:
 *
 *   "Continue from this Reality" — a real exact-token continuation, but it appends at the end
 *   of the stored sequence. The highlight is *not* the insertion point, and the bar says so.
 *
 *   "Explore selection as a prompt" — the highlighted text becomes a new prompt. That path
 *   tokenises text, so its provenance is `source: text, exact: false`, and the button says so.
 *
 * Nothing here is offered for a highlight the server could not classify: a bar that invents a
 * checkpoint out of a mid-token range would be the one lie the whole Phase 1.2 guarantee
 * exists to prevent.
 */

import { useStore } from "../state/store";
import { useSelectionProvenance } from "../state/selection";

const STATUS_LABEL: Record<string, string> = {
  verified_span: "token boundaries verified",
  unaligned: "not a token boundary",
  text_mismatch: "screen text differs from the record",
  out_of_range: "outside the stored text",
  unverifiable: "provenance unverifiable",
};

export default function SelectionActions() {
  const { actions } = useStore();
  const { selection, dismiss } = useSelectionProvenance();
  if (!selection) return null;

  const verdict = selection.verdict;
  const verified = verdict?.status === "verified_span";
  const actionsOffered = verdict?.actions;
  const left = Math.max(12, Math.min(selection.x - 180, window.innerWidth - 384));

  const copy = () => {
    void navigator.clipboard?.writeText(selection.text);
    dismiss();
  };

  const exploreAsPrompt = () => {
    actions.seedComposer(selection.text);
    actions.setMode("chat");
    dismiss();
  };

  const continueFrom = () => {
    actions.setParent(selection.realityId);
    actions.select(selection.realityId);
    actions.setMode("chat");
    dismiss();
  };

  return (
    <div
      className="selection-bar"
      role="toolbar"
      aria-label="Selection actions"
      style={{ left, top: Math.max(12, selection.y - 76) }}
      // Keeping the highlight alive while the bar is used: a mousedown anywhere else would
      // clear the selection before the click lands.
      onMouseDown={(event) => event.preventDefault()}
    >
      <div className="selection-head">
        <span className={`mono selection-state is-${verdict?.status ?? "pending"}`}>
          {selection.phase === "classifying"
            ? "checking the stored sequence…"
            : selection.phase === "error"
              ? "could not check this selection"
              : (STATUS_LABEL[verdict?.status ?? ""] ?? "unclassified")}
        </span>
        <button type="button" className="selection-close" onClick={dismiss} aria-label="Dismiss">
          ×
        </button>
      </div>

      <p className="selection-note mono-plain">
        {selection.phase === "error"
          ? `This highlight cannot be checked, so it is text only: ${selection.error ?? ""}`
          : !verdict
            ? "Comparing the highlight with this Reality's stored token ids."
            : verified
              ? `tokens ${verdict.absolute_token_start}–${verdict.absolute_token_end} of the stored sequence. ${
                  verdict.at_end
                    ? "It ends at the last token, so it is also a legal continuation point."
                    : "It does not end at the last token, so it is not a continuation point."
                }`
              : verdict.reason}
      </p>

      <div className="selection-actions">
        {verified && actionsOffered?.continue_at_selection ? (
          <button type="button" className="selection-act is-primary" onClick={continueFrom}>
            Continue from this Reality
            <span className="selection-act-note">appends after its last token</span>
          </button>
        ) : null}
        {verified && !actionsOffered?.continue_at_selection ? (
          <span className="selection-act is-quiet" aria-disabled="true">
            continue unavailable
            <span className="selection-act-note">
              the engine has no mid-sequence continuation
            </span>
          </span>
        ) : null}
        {actionsOffered?.explore_as_prompt || !verdict ? (
          <button type="button" className="selection-act" onClick={exploreAsPrompt}>
            Explore as a prompt
            <span className="selection-act-note">re-tokenised: text provenance</span>
          </button>
        ) : null}
        {verified ? (
          <button
            type="button"
            className="selection-act"
            onClick={() => {
              actions.select(selection.realityId);
              actions.setMode("graph");
              dismiss();
            }}
          >
            Inspect tokens
            <span className="selection-act-note">tokens {verdict?.token_count} in this range</span>
          </button>
        ) : null}
        <button type="button" className="selection-act" onClick={copy}>
          Copy
        </button>
      </div>
    </div>
  );
}
