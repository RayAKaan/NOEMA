import { useEffect, useState } from "react";
import { StoreProvider } from "./store";
import { PrecisionApp } from "../directions/precision/PrecisionApp";
import { SpatialApp } from "../directions/spatial/SpatialApp";
import { EditorialApp } from "../directions/editorial/EditorialApp";

type Direction = "precision" | "spatial" | "editorial";

const directions: { id: Direction; label: string; thesis: string; accent: string }[] = [
  {
    id: "precision",
    label: "A — Precision Instrument",
    thesis: "Control without coldness. Every action shows its parent, scope, and consequence.",
    accent: "#d08a4a",
  },
  {
    id: "spatial",
    label: "B — Spatial Instrument",
    thesis: "Lineage as landscape. The active path is always visible.",
    accent: "#4fd1b5",
  },
  {
    id: "editorial",
    label: "C — Editorial Research",
    thesis: "A research-grade manuscript with provenance in the margin.",
    accent: "#7a2e2e",
  },
];

function readHash(): Direction | null {
  const value = window.location.hash.replace(/^#\/?/, "");
  return value === "precision" || value === "spatial" || value === "editorial" ? value : null;
}

export function App() {
  const [direction, setDirection] = useState<Direction | null>(readHash);

  useEffect(() => {
    const onChange = () => setDirection(readHash());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const go = (id: Direction | null) => {
    window.location.hash = id ? `#/${id}` : "";
    setDirection(id);
  };

  if (!direction) {
    return (
      <main className="lab-index">
        <div className="lab-index__mark" aria-hidden="true">
          N
        </div>
        <p className="lab-index__eyebrow">NOEMA · UX v3 · prototype lab</p>
        <h1>Three ways to make continuation legible.</h1>
        <p className="lab-index__lede">
          Same product truth, same mock data, three different primary objects. Open a direction, run the
          Write → Generate → Map → Inspect → Compare → Branch → Continue flow, then return here.
        </p>
        <div className="lab-index__grid">
          {directions.map((item) => (
            <button
              key={item.id}
              className="lab-card"
              onClick={() => go(item.id)}
              style={{ "--card-accent": item.accent } as React.CSSProperties}
            >
              <span className="lab-card__id">{item.id}</span>
              <strong>{item.label}</strong>
              <span>{item.thesis}</span>
              <span className="lab-card__open">Open prototype →</span>
            </button>
          ))}
        </div>
        <p className="lab-index__note">
          Prototype data is simulated. Generation is deterministic mock text, never a real model call.
        </p>
      </main>
    );
  }

  return (
    <StoreProvider>
      {direction === "precision" && <PrecisionApp onExit={() => go(null)} />}
      {direction === "spatial" && <SpatialApp onExit={() => go(null)} />}
      {direction === "editorial" && <EditorialApp onExit={() => go(null)} />}
    </StoreProvider>
  );
}
