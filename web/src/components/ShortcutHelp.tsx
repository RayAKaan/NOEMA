/**
 * The keyboard reference: the map, in the product, rather than only in a document.
 *
 * It is a dialog because it takes focus, and it restores focus to whatever opened it, because
 * a reference you cannot get out of is worse than no reference.
 */

import { useEffect, useRef } from "react";
import { SHORTCUTS } from "../state/shortcuts";

export default function ShortcutHelp({ onClose }: { onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const returnTo = useRef<Element | null>(null);

  useEffect(() => {
    returnTo.current = document.activeElement;
    closeRef.current?.focus();
    return () => {
      (returnTo.current as HTMLElement | null)?.focus?.();
    };
  }, []);

  return (
    <div className="help-scrim" onMouseDown={onClose}>
      <div
        className="help-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="help-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="help-head">
          <h2 className="mono" id="help-title">
            Keyboard
          </h2>
          <button ref={closeRef} type="button" className="selection-close" onClick={onClose}>
            close
          </button>
        </header>
        <dl className="help-list">
          {SHORTCUTS.map((entry) => (
            <div key={entry.keys} className="help-row">
              <dt className="mono">{entry.keys}</dt>
              <dd className="mono-plain">{entry.action}</dd>
            </div>
          ))}
        </dl>
        <p className="mono-plain help-note">
          Nothing here fires while you are typing. Text fields keep their own keys.
        </p>
      </div>
    </div>
  );
}
