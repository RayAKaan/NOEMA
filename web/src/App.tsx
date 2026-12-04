/**
 * Application root.
 *
 * One state provider, one shell, four modes. The mode switch is a pure render decision: no
 * view owns state that another needs, so switching never discards work-in-progress beyond the
 * composer text of the view you left (which is deliberately local to that view).
 */

import { useEffect, useState } from "react";
import { StoreProvider, useStore } from "./state/store";
import { useDeepLink } from "./state/useDeepLink";
import { Notice, Rail, TopBar, useModeShortcuts } from "./components/Shell";
import ControlSurface from "./components/ControlSurface";
import Inspector from "./components/Inspector";
import ComposeView from "./views/ComposeView";
import ExploreView from "./views/ExploreView";
import GraphView from "./views/GraphView";
import CompareView from "./views/CompareView";
import SteeringPanel from "./components/SteeringPanel";
import ShadowPanel from "./components/ShadowPanel";
import { noticeFor } from "./state/deepLink";
import SelectionActions from "./components/SelectionActions";
import RealityTimeline from "./components/RealityTimeline";
import ShortcutHelp from "./components/ShortcutHelp";
import { resolveShortcut } from "./state/shortcuts";
import ResizeHandle from "./components/ResizeHandle";
import { useLayout } from "./state/layout";
import { DOCK_LIMITS, RAIL_LIMITS } from "./state/layoutCore";

function Workspace() {
  const { state } = useStore();
  const { layout, resize, reset } = useLayout();
  useModeShortcuts();
  // The URL is the durable reference for "which conversation am I in" (D-4). This hook owns
  // the URL <-> store synchronisation and renders nothing itself; the notice below is the
  // only visible consequence of a state the user cannot fix by clicking.
  const deepLink = useDeepLink();
  const [help, setHelp] = useState(false);

  // `?` and Escape only. The digits belong to `useModeShortcuts`, the Alt+digits to `useLayout`;
  // `state/shortcuts.ts` documents the split and its test asserts this module stays out of them.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const command = resolveShortcut(event);
      if (command === "help") {
        event.preventDefault();
        setHelp(true);
      } else if (command === "dismiss") {
        setHelp(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div
      className="shell"
      data-dock={layout.dockOpen ? "open" : "closed"}
      style={
        {
          "--rail-w": `${layout.rail}px`,
          "--dock-w": `${layout.dock}px`,
        } as React.CSSProperties
      }
    >
      <Rail />
      <ResizeHandle
        label="Navigation rail width"
        value={layout.rail}
        min={RAIL_LIMITS.min}
        max={RAIL_LIMITS.max}
        onChange={(width) => resize("rail", width)}
        onReset={reset}
        testId="resize-rail"
      />
      <div className="shell-main">
        <TopBar />
        <Notice />
        <DeepLinkNotice deepLink={deepLink} />

        <div className={`workspace workspace--${state.mode}`}>
          {state.mode === "chat" && (
            <>
              <main className="workspace-main">
                <ComposeView />
              </main>
              <ResizeHandle
                label="Instrument dock width"
                value={layout.dock}
                min={DOCK_LIMITS.min}
                max={DOCK_LIMITS.max}
                direction={-1}
                onChange={(width) => resize("dock", width)}
                onReset={reset}
                testId="resize-dock"
              />
              <div className="workspace-side scroll">
                <ControlSurface />
                <SteeringPanel />
                <Inspector />
                <ShadowPanel />
              </div>
            </>
          )}

          {state.mode === "explore" && (
            <main className="workspace-main workspace-main--wide">
              <ExploreView />
            </main>
          )}

          {state.mode === "graph" && (
            <>
              <main className="workspace-main workspace-main--wide">
                <GraphView />
              </main>
              <ResizeHandle
                label="Instrument dock width"
                value={layout.dock}
                min={DOCK_LIMITS.min}
                max={DOCK_LIMITS.max}
                direction={-1}
                onChange={(width) => resize("dock", width)}
                onReset={reset}
                testId="resize-dock"
              />
              <div className="workspace-side scroll">
                {/* INSPECT: the field on the left, the selected Reality's record on the right.
                    The control surface stays here too, because inspecting a run and then
                    changing the setting that produced it is one motion, not two screens. */}
                <Inspector />
                <ControlSurface />
              </div>
            </>
          )}

          {state.mode === "compare" && (
            <>
              <main className="workspace-main">
                <CompareView />
              </main>
              <ResizeHandle
                label="Instrument dock width"
                value={layout.dock}
                min={DOCK_LIMITS.min}
                max={DOCK_LIMITS.max}
                direction={-1}
                onChange={(width) => resize("dock", width)}
                onReset={reset}
                testId="resize-dock"
              />
              <div className="workspace-side scroll">
                <Inspector />
              </div>
            </>
          )}
        </div>
        {(state.mode === "graph" || state.mode === "explore") && <RealityTimeline />}
        <SelectionActions />
        {help ? <ShortcutHelp onClose={() => setHelp(false)} /> : null}
      </div>
    </div>
  );
}

function DeepLinkNotice({ deepLink }: { deepLink: ReturnType<typeof useDeepLink> }) {
  const message = noticeFor(deepLink.snapshot);
  if (!message) return null;
  const retryable = deepLink.snapshot.state === "OFFLINE";
  return (
    <div className={`link-notice link-notice--${deepLink.snapshot.state.toLowerCase()}`}
         role="status" aria-live="polite">
      <span>{message}</span>
      {retryable ? (
        <button type="button" onClick={deepLink.reload}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

export default function App() {
  return (
    <StoreProvider>
      <Workspace />
    </StoreProvider>
  );
}
