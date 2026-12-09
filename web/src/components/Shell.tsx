/**
 * Application shell: rail, top bar, mode navigation, and the global notice area.
 */

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { CircleHelp, Search, Settings } from "lucide-react";
import { hashFor } from "../state/deepLink";
import type { Mode } from "../state/store";
import { useStore } from "../state/store";
import { useLayout } from "../state/layout";
import { ConversationsPanel } from "./ConversationsPanel";
import { IconChat, IconCompare, IconExplore, IconGraph, IconPlus } from "./icons";

const MODES: {
  id: Mode;
  label: string;
  aria?: string;
  Icon: (p: { width?: string; height?: string }) => JSX.Element;
  hint: string;
  contextual?: boolean;
}[] = [
  { id: "chat", label: "Manuscript", Icon: IconChat, hint: "Write and continue the manuscript (1)" },
  { id: "explore", label: "Genealogy", Icon: IconExplore, hint: "See branches and alternatives (2)" },
  { id: "graph", label: "Provenance", aria: "Inspect", Icon: IconGraph, hint: "Inspect a generation and its record (3)" },
  { id: "compare", label: "Comparison", Icon: IconCompare, hint: "Compare two generations (4)", contextual: true },
];

const MODE_TITLE: Record<Mode, string> = {
  chat: "Manuscript",
  explore: "Genealogy",
  graph: "Provenance",
  compare: "Comparison",
};

function shortId(id: string): string {
  return id.length > 12 ? `${id.slice(0, 11)}…` : id;
}

export function Rail({
  onSearch,
  onSettings,
  onHelp,
}: {
  onSearch: () => void;
  onSettings: () => void;
  onHelp: () => void;
}) {
  const { state, actions, graph } = useStore();
  const [panelOpen, setPanelOpen] = useState(false);

  useEffect(() => {
    const open = () => setPanelOpen(true);
    window.addEventListener("noema:conversations", open);
    return () => window.removeEventListener("noema:conversations", open);
  }, []);

  const recent = [...graph]
    .sort((a, b) => b.turn_index - a.turn_index || b.id.localeCompare(a.id))
    .slice(0, 40);

  return (
    <>
      <nav className="rail" aria-label="Workspace navigation">
        <div className="rail-head">
          <div className="rail-mark" title="NOEMA" aria-hidden="true">
            n<span>o</span>
          </div>
          <div className="rail-brand">
            <strong>NOEMA</strong>
            <span>Manuscript studio</span>
          </div>
        </div>

        <button type="button" className="rail-new" onClick={actions.newConversation} title="Start a new manuscript">
          <IconPlus width="16" height="16" />
          <span>New manuscript</span>
        </button>

        <div className="rail-nav">
          <span className="rail-kicker mono">Sections</span>
          {MODES.map(({ id, label, aria, Icon, hint, contextual }, index) => {
            const compareReady = Boolean(state.compare.a && state.compare.b);
            if (id === "compare" && state.mode !== "compare" && !compareReady) return null;
            return (
              <button
                key={id}
                type="button"
                className={`rail-btn ${state.mode === id ? "is-active" : ""} ${contextual ? "is-contextual" : ""}`}
                aria-current={state.mode === id ? "page" : undefined}
                aria-label={aria ?? label}
                title={hint}
                onClick={() => actions.setMode(id)}
              >
                <Icon width="18" height="18" />
                <span className="rail-btn-label">{label}</span>
                <span className="rail-key mono" aria-hidden="true">{index + 1}</span>
              </button>
            );
          })}
        </div>

        <section className="rail-library" aria-label="Generations in this manuscript">
          <header className="rail-library-head">
            <span className="rail-kicker mono">This manuscript</span>
            <span className="rail-count mono" aria-label={`${graph.length} generations`}>{graph.length}</span>
          </header>
          <div className="rail-library-list scroll">
            {recent.length === 0 ? (
              <p className="rail-library-empty mono-plain">No generations yet. Your first generation will appear here.</p>
            ) : (
              recent.map((node) => (
                <button
                  key={node.id}
                  type="button"
                  className={`library-reality ${node.id === state.selectedId ? "is-selected" : ""}`}
                  aria-pressed={node.id === state.selectedId}
                  onClick={() => actions.select(node.id)}
                  title={`${node.label} · ${node.relation} · ${node.state}`}
                >
                  <span className="library-reality-label">{node.label}</span>
                  <span className="library-reality-meta mono">
                    <span>{node.relation}</span>
                    <span className={`library-state is-${node.state}`}>{node.state}</span>
                  </span>
                </button>
              ))
            )}
          </div>
        </section>

        <div className="rail-tools">
          <button type="button" className="rail-tool" onClick={onSearch} title="Search and commands (Ctrl/Cmd+K)">
            <Search width="16" height="16" />
            <span>Search</span>
            <kbd className="rail-tool-key mono">⌘K</kbd>
          </button>
          <button type="button" className="rail-tool" onClick={onSettings} title="Settings">
            <Settings width="16" height="16" />
            <span>Settings</span>
          </button>
          <button type="button" className="rail-tool" onClick={onHelp} title="Keyboard shortcuts (?)">
            <CircleHelp width="16" height="16" />
            <span>Help</span>
          </button>
        </div>

        <div className="rail-foot">
          <button
            type="button"
            className="rail-all"
            aria-expanded={panelOpen}
            aria-controls="conversations-panel"
            onClick={() => setPanelOpen((open) => !open)}
            title="All manuscripts"
          >
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
              <path d="M4 6h16M4 12h16M4 18h10" strokeLinecap="round" />
            </svg>
            <span>All manuscripts</span>
          </button>
        </div>
      </nav>
      {createPortal(
        <div id="conversations-panel">
          <ConversationsPanel
            open={panelOpen}
            activeId={state.conversationId || null}
            onClose={() => setPanelOpen(false)}
            onNew={() => {
              actions.newConversation();
              setPanelOpen(false);
            }}
            onSelect={(id) => {
              window.location.hash = hashFor(id);
              setPanelOpen(false);
            }}
          />
        </div>,
        document.body,
      )}
    </>
  );
}

function DockToggle() {
  const { layout, narrow, toggleDock, toggleDockCollapsed } = useLayout();
  const expanded = narrow ? layout.dockOpen : !layout.dockCollapsed;
  const toggle = narrow ? toggleDock : toggleDockCollapsed;
  return (
    <button
      type="button"
      className="dock-toggle mono"
      aria-expanded={expanded}
      aria-controls="workspace-dock"
      onClick={toggle}
      title="Show or hide the instrument dock"
      data-testid="dock-toggle"
    >
      {expanded ? "hide panels" : "show panels"}
    </button>
  );
}

export function TopBar({ onSearch }: { onSearch: () => void }) {
  const { state, selectedNode, actions } = useStore();
  const { capabilities, health, connection, conversationId, mode, config } = state;
  const sampling = config.temperature === 0 ? "greedy" : `temp ${config.temperature}`;
  const modelLine = capabilities
    ? `${capabilities.model_id} · ${capabilities.precision} · ${sampling}`
    : "capabilities loading…";

  return (
    <header className="topbar">
      <div className="topbar-left">
        <span className="topbar-view mono">{MODE_TITLE[mode]}</span>
        <span className="topbar-sep" aria-hidden="true">/</span>
        <span className="topbar-crumb mono-plain" title={conversationId}>{shortId(conversationId)}</span>
        {selectedNode && (
          <>
            <span className="topbar-sep" aria-hidden="true">·</span>
            <span className="topbar-crumb mono-plain" style={{ color: "var(--text-muted)" }}>{selectedNode.label}</span>
          </>
        )}
      </div>

      <div className="topbar-right">
        <button type="button" className="topbar-search" aria-label="Search and commands" title="Search and commands (Ctrl/Cmd+K)" onClick={onSearch}>
          <Search width="16" height="16" />
        </button>
        {(mode === "chat" || mode === "graph") && <DockToggle />}
        <details className="topbar-runtime">
          <summary className="chip" title="Model, runtime and connection details">{modelLine}</summary>
          <div className="topbar-runtime-pop">
            <header className="topbar-runtime-head">
              <span className="mono">Model & runtime</span>
              <button type="button" className="link mono" onClick={() => actions.setMode("graph")}>inspect</button>
            </header>
            <dl className="topbar-runtime-facts">
              <div><dt className="mono">model</dt><dd>{capabilities?.model_id ?? "not provided"}</dd></div>
              <div><dt className="mono">family / revision</dt><dd>{capabilities ? `${capabilities.family} / ${capabilities.revision}` : "not provided"}</dd></div>
              <div><dt className="mono">precision</dt><dd>{capabilities?.precision ?? "not provided"}</dd></div>
              <div><dt className="mono">sampling</dt><dd>{sampling}</dd></div>
              <div><dt className="mono">adapter</dt><dd>{health?.adapter ?? "not provided"}</dd></div>
              <div><dt className="mono">connection</dt><dd>{connection === "offline" ? "API unreachable" : connection}</dd></div>
              <div><dt className="mono">streams</dt><dd>{capabilities?.supported_streams?.join(", ") ?? "not provided"}</dd></div>
              <div><dt className="mono">layers</dt><dd>{capabilities?.supported_layers?.join(", ") ?? "not provided"}</dd></div>
              <div><dt className="mono">alpha envelope</dt><dd>{capabilities?.alpha_envelope?.join(" to ") ?? "not provided"}</dd></div>
              <div><dt className="mono">checkpoint kinds</dt><dd>{capabilities?.checkpoint_kinds?.join(", ") ?? "not provided"}</dd></div>
            </dl>
            <p className="topbar-runtime-note">A requested runtime is not a verified runtime. The Inspector shows what the server recorded, including unavailable values.</p>
          </div>
        </details>
        {capabilities?.simulated ? (
          <span className="chip sim" title="Every generation in this build comes from the deterministic stub adapter. It exercises NOEMA's own machinery and is not evidence about any model's behaviour.">Simulated model</span>
        ) : (
          <span className="chip ok" title="A real model runtime is serving these generations.">Real model</span>
        )}
        <span className={`chip ${connection === "online" ? "ok" : connection === "offline" ? "refused" : ""}`}>
          {connection === "offline" ? "API unreachable" : connection === "online" ? (health?.adapter || "online") : "connecting"}
        </span>
      </div>
    </header>
  );
}

export function Notice() {
  const { state, actions } = useStore();
  const { notice, plan, planStatus, lastExecution } = state;
  const runtime = lastExecution ? state.runtime[lastExecution.realityId] : undefined;
  const agreement = runtime?.agreement ?? null;
  const agreementIsDisagreement = Boolean(agreement?.comparable && agreement?.agree === false);

  if (!notice && !plan) return null;

  return (
    <div className="notice-stack" role="status" aria-live="polite">
      {notice && (
        <div className={`notice notice--${notice.kind}`} role={notice.kind === "error" ? "alert" : "status"}>
          <div className="notice-head">
            <span className="mono">{notice.title}</span>
            <button type="button" className="notice-x" onClick={actions.clearNotice} aria-label="Dismiss">×</button>
          </div>
          <p className="mono-plain notice-msg">{notice.message}</p>
          {notice.detail?.reasons?.length ? <p className="mono-plain notice-sub">reasons: {notice.detail.reasons.join(", ")}</p> : null}
          {notice.detail?.plan?.digest ? <p className="mono-plain notice-sub">plan {String(notice.detail.plan.digest).slice(7, 19)}</p> : null}
        </div>
      )}

      {plan && (
        <details className="notice notice--plan">
          <summary className="notice-head notice-summary">
            <span className="mono">
              {plan.kind === "reuse" ? "REUSE" : plan.kind === "recompute" ? "RECOMPUTE" : "REJECT"}
              {plan.from_token !== null && plan.from_token !== undefined ? ` FROM ${plan.from_token}` : ""}
              {plan.tokens_to_recompute !== undefined ? ` · ${plan.tokens_to_recompute} tok` : ""}
            </span>
            <span className="notice-summary-right">
              <span className="mono" style={{ color: "var(--text-ghost)" }}>
                {planStatus === "executing" ? "executing…" : planStatus === "pricing" ? "pricing…" : `digest ${plan.digest.slice(7, 15)}`}
              </span>
              <span className="notice-chev mono" aria-hidden="true" />
            </span>
          </summary>
          <div className="notice-detail">
            {plan.disclosures?.map((line) => <p key={line} className="mono-plain notice-msg">{line}</p>)}
            {plan.coverage ? (
              <p className="mono-plain notice-sub" data-testid="plan-coverage">
                {plan.coverage.relation} · {plan.coverage.reusable_tokens} reusable · {plan.coverage.tokens_to_rebuild} to rebuild · resume {plan.coverage.resume_from}
                {plan.coverage.crop_from_token !== null ? ` · crop ${plan.coverage.crop_from_token}` : ""} · <span className="notice-src">planned</span>
              </p>
            ) : null}
            <p className="mono-plain notice-sub">{plan.reasons?.join(" · ") || "no reasons recorded"} · {plan.tokens_to_recompute} tokens to rebuild</p>
          </div>
        </details>
      )}

      {lastExecution && planStatus === "done" ? (
        <div className="notice notice--observed" data-testid="observed-execution">
          <div className="notice-head">
            <span className="mono">OBSERVED · {lastExecution.cacheMode}{lastExecution.cacheFromToken !== null ? ` FROM ${lastExecution.cacheFromToken}` : ""}</span>
            <span className="mono" style={{ color: "var(--text-ghost)" }}>{lastExecution.checkpointId ? "checkpoint written" : "no checkpoint"}</span>
          </div>
          <p className={`mono-plain notice-msg${agreementIsDisagreement ? " rt-bad" : ""}`} data-testid="observed-agreement">
            {agreement
              ? agreement.comparable ? agreement.explanation : `not compared — ${agreement.reason}`
              : `recorded ${lastExecution.cacheMode}; no comparison with the plan yet.`}
          </p>
        </div>
      ) : null}
    </div>
  );
}

export function isTypingTarget(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  if (!element) return false;
  const tag = element.tagName;
  if (tag === "TEXTAREA" || tag === "INPUT" || tag === "SELECT" || tag === "OPTION") return true;
  if (element.isContentEditable) return true;
  const role = element.getAttribute?.("role");
  return role === "textbox" || role === "searchbox" || role === "slider" || role === "combobox";
}

export function useModeShortcuts() {
  const { actions } = useStore();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      if (isTypingTarget(event.target)) return;
      const map: Record<string, Mode> = { 1: "chat", 2: "explore", 3: "graph", 4: "compare" };
      const next = map[event.key];
      if (next) {
        event.preventDefault();
        actions.setMode(next);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [actions]);
}
