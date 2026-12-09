import ShadowPanel from "./ShadowPanel";
import SteeringPanel from "./SteeringPanel";

export default function InstrumentDock() {
  return (
    <div className="instrument-extra">
      <details className="dock-group">
        <summary className="dock-group-summary">
          <span className="mono">Steering evidence</span>
          <span className="dock-group-value mono">direction registry</span>
        </summary>
        <SteeringPanel />
      </details>
      <details className="dock-group">
        <summary className="dock-group-summary">
          <span className="mono">Shadow diagnostics</span>
          <span className="dock-group-value mono">recorded, not applied</span>
        </summary>
        <ShadowPanel />
      </details>
    </div>
  );
}
