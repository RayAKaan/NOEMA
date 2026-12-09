import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Compass,
  GitFork,
  GitCompareArrows,
  ScanSearch,
} from "lucide-react";
import { useStore } from "../state/store";
import { Modal } from "./ui";

const KEY = "noema.onboarding.v1";
export const TOUR_EVENT = "noema:tour";

const STEPS = [
  {
    title: "NOEMA writes over a residual stream",
    icon: <BookOpen />,
    body: "You are working with a writing instrument, not a chat window. The manuscript is the surface; the controls below it shape the next continuation.",
  },
  {
    title: "Every continuation is a Reality",
    icon: <GitFork />,
    body: "A Reality is an immutable record of one generation: its token history, configuration, provenance, cache decision and priced plan. Branching creates a child and leaves the parent untouched.",
  },
  {
    title: "Manuscript",
    icon: <BookOpen />,
    body: "Write in the manuscript, then generate or continue from a selected Reality. The planner prices the run before it executes; refusals keep their own sentence and create nothing.",
  },
  {
    title: "Genealogy",
    icon: <Compass />,
    body: "The genealogy field is the same recorded graph in six visual languages. Siblings are the Realities that actually share a parent; fan-out asks the backend for more alternatives.",
  },
  {
    title: "Comparison and branch",
    icon: <GitCompareArrows />,
    body: "Compare exposes shared prefixes, the first divergence, metadata deltas and the two recorded outputs. It never ranks them. Branch from either side when a path is worth keeping.",
  },
  {
    title: "Provenance",
    icon: <ScanSearch />,
    body: "Provenance opens the full record: configuration, execution, tokens, steering evidence, runtime, cache, ancestry and shadow diagnostics. Unsupported values say “not provided” instead of showing a zero.",
  },
];

function dismissed(): boolean {
  try {
    return globalThis.localStorage?.getItem(KEY) === "dismissed";
  } catch {
    return true;
  }
}

function rememberDismissed() {
  try {
    globalThis.localStorage?.setItem(KEY, "dismissed");
  } catch {
    /* private mode: the callout can return, nothing is lost */
  }
}

export default function Onboarding() {
  const { state } = useStore();
  const [hidden, setHidden] = useState(dismissed);
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    const start = () => {
      setIndex(0);
      setOpen(true);
    };
    window.addEventListener(TOUR_EVENT, start);
    return () => window.removeEventListener(TOUR_EVENT, start);
  }, []);

  const finish = () => {
    rememberDismissed();
    setHidden(true);
    setOpen(false);
  };

  const step = STEPS[index];
  const last = index === STEPS.length - 1;

  return (
    <>
      {!hidden && state.mode === "chat" ? (
        <aside className="onboarding-callout" aria-label="Getting started">
          <div>
            <p className="onboarding-kicker mono">Getting started</p>
            <p className="onboarding-title">Six ideas, about a minute.</p>
            <p className="onboarding-body mono-plain">
              A short tour of the manuscript, generations, Genealogy, Comparison and Provenance.
            </p>
          </div>
          <div className="onboarding-actions">
            <button type="button" className="ghost" onClick={() => { setHidden(true); rememberDismissed(); }}>
              Dismiss
            </button>
            <button type="button" className="ui-button" onClick={() => { setIndex(0); setOpen(true); }}>
              Start the tour
            </button>
          </div>
        </aside>
      ) : null}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={step.title}
        eyebrow={`Tour ${index + 1} of ${STEPS.length}`}
        size="md"
        footer={
          <div className="onboarding-foot">
            <button type="button" className="ghost" onClick={finish}>Skip</button>
            <div className="onboarding-nav">
              <button
                type="button"
                className="ui-button"
                disabled={index === 0}
                onClick={() => setIndex((value) => Math.max(0, value - 1))}
              >
                <ArrowLeft width="15" height="15" /> Back
              </button>
              <button
                type="button"
                className="primary"
                onClick={() => (last ? finish() : setIndex((value) => value + 1))}
              >
                {last ? "Finish" : "Next"} <ArrowRight width="15" height="15" />
              </button>
            </div>
          </div>
        }
      >
        <div className="onboarding-step">
          <div className="onboarding-icon" aria-hidden="true">{step.icon}</div>
          <p className="onboarding-body mono-plain">{step.body}</p>
          <div className="onboarding-dots" aria-hidden="true">
            {STEPS.map((entry, dot) => (
              <span key={entry.title} className={dot === index ? "is-on" : ""} />
            ))}
          </div>
        </div>
      </Modal>
    </>
  );
}
