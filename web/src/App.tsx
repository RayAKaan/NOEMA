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
import InstrumentDock from "./components/InstrumentDock";
import { noticeFor } from "./state/deepLink";
import SelectionActions from "./components/SelectionActions";
import RealityTimeline from "./components/RealityTimeline";
import ShortcutHelp from "./components/ShortcutHelp";
import CommandPalette from "./components/CommandPalette";
import SettingsPanel from "./components/SettingsPanel";
import Onboarding, { TOUR_EVENT } from "./components/Onboarding";
import { resolveShortcut } from "./state/shortcuts";
import ResizeHandle from "./components/ResizeHandle";
import { useLayout } from "./state/layout";
import { DOCK_LIMITS, RAIL_LIMITS } from "./state/layoutCore";

function Workspace() {
  const { state, actions, selectedNode } = useStore();
  const { layout, resize, reset } = useLayout();
  useModeShortcuts();
  // The URL is the durable reference for "which conversation am I in" (D-4). This hook owns
  // the URL <-> store synchronisation and renders nothing itself; the notice below is the
  // only visible consequence of a state the user cannot fix by clicking.
  const deepLink = useDeepLink();
  const [help, setHelp] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  // `?` and Escape only. The digits belong to `useModeShortcuts`, the Alt+digits to `useLayout`;
  // `state/shortcuts.ts` documents the split and its test asserts this module stays out of them.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen((open) => !open);
        return;
      }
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
      data-dock-collapsed={layout.dockCollapsed ? "true" : "false"}
      style={
        {
          "--rail-w": `${layout.rail}px`,
          "--dock-w": `${layout.dock}px`,
        } as React.CSSProperties
      }
    >
      <Rail
        onSearch={() => setCommandOpen(true)}
        onSettings={() => setSettingsOpen(true)}
        onHelp={() => setHelp(true)}
      />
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
        <TopBar onSearch={() => setCommandOpen(true)} />
        <Notice />
        <DeepLinkNotice deepLink={deepLink} />
        <Onboarding />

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
              <div className="workspace-side scroll" id="workspace-dock">
                <section className="panel selected-summary">
                  <header className="panel-head">
                    <span className="mono">Selected generation</span>
                    <span className="mono" style={{ color: "var(--text-ghost)" }}>
                      {selectedNode ? selectedNode.state : "none"}
                    </span>
                  </header>
                  <div className="panel-body" style={{ padding: "0 16px 16px" }}>
                    {selectedNode ? (
                      <>
                        <div className="selected-summary-title">{selectedNode.label}</div>
                        <p className="mono-plain" style={{ margin: "6px 0 0", color: "var(--text-muted)", fontSize: 12, lineHeight: 1.55 }}>
                          {selectedNode.relation} · {selectedNode.gen_tokens} generated tokens
                        </p>
                        <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
                          <button type="button" className="ghost" onClick={() => actions.setMode("graph")}>Provenance</button>
                          <button type="button" className="ghost" onClick={() => { actions.setParent(selectedNode.id); actions.setMode("explore"); }}>Genealogy</button>
                        </div>
                      </>
                    ) : (
                      <p className="mono-plain" style={{ margin: 0, color: "var(--text-muted)", fontSize: 12, lineHeight: 1.55 }}>
                        No generation selected yet. Generate to create the first one, or pick one from This manuscript.
                      </p>
                    )}
                  </div>
                </section>
                <details className="dock-group dock-group--settings">
                  <summary className="dock-group-summary">
                    <span className="mono">Advanced settings</span>
                    <span className="dock-group-value mono">model / sampling / intervention</span>
                  </summary>
                  <div className="dock-group-body">
                    <ControlSurface />
                  </div>
                </details>
                <InstrumentDock />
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
              <div className="workspace-side scroll" id="workspace-dock">
                {/* INSPECT: the field on the left, the selected Reality's record on the right.
                    The control surface stays here too, because inspecting a run and then
                    changing the setting that produced it is one motion, not two screens. */}
                <Inspector />
                <ControlSurface />
              </div>
            </>
          )}

          {state.mode === "compare" && (
            <main className="workspace-main workspace-main--wide">
              <CompareView />
            </main>
          )}
        </div>
        {(state.mode === "graph" || state.mode === "explore") && <RealityTimeline />}
        <SelectionActions />
        {help ? <ShortcutHelp onClose={() => setHelp(false)} /> : null}
        <SettingsPanel
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          onOpenTour={() => {
            setSettingsOpen(false);
            window.dispatchEvent(new Event(TOUR_EVENT));
          }}
        />
        <CommandPalette
          open={commandOpen}
          onOpenChange={setCommandOpen}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenHelp={() => setHelp(true)}
          onOpenConversations={() => window.dispatchEvent(new Event("noema:conversations"))}
        />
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
