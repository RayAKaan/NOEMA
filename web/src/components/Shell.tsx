/**
 * Application shell: rail, top bar, mode navigation, and the global notice area.
 *
 * The simulated/real distinction lives here rather than in each view, because the brief is
 * explicit that simulated output must never be presented as model output — one component
 * owning the badge means one thing to audit.
 */

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { hashFor } from "../state/deepLink";
import type { Mode } from "../state/store";
import { useStore } from "../state/store";
import { useLayout } from "../state/layout";
import { ARRANGEMENTS } from "../state/layoutCore";
import type { Arrangement } from "../state/layoutCore";
import { ConversationsPanel } from "./ConversationsPanel";
import { IconArrow, IconChat, IconCompare, IconExplore, IconGraph } from "./icons";

const MODES: { id: Mode; label: string; Icon: (p: { width?: string; height?: string }) => JSX.Element; hint: string }[] = [
  { id: "chat", label: "Chat", Icon: IconChat, hint: "Conversation (1)" },
  { id: "explore", label: "Explore", Icon: IconExplore, hint: "Conversation and trajectories (2)" },
  { id: "graph", label: "Graph", Icon: IconGraph, hint: "Graph workspace (3) · styles are Shift+1–6" },
  { id: "compare", label: "Compare", Icon: IconCompare, hint: "Compare siblings (4)" },
];

export function Rail() {
  const { state, actions, graph } = useStore();
  // The panel is the only new surface: it lists what the store already holds and never
  // creates a conversation by being opened (§15.1).
  const [panelOpen, setPanelOpen] = useState(false);

  return (
    <>
    <nav className="rail" aria-label="Workspace navigation">
      <div className="rail-mark" title="NOEMA">
        n<span>o</span>
      </div>

      <div className="rail-stack">
        {MODES.map(({ id, label, Icon, hint }) => (
          <button
            key={id}
            type="button"
            className={`rail-btn ${state.mode === id ? "is-active" : ""}`}
            aria-current={state.mode === id ? "page" : undefined}
            aria-label={label}
            title={hint}
            onClick={() => actions.setMode(id)}
          >
            <Icon width="19" height="19" />
            <span className="rail-btn-label mono">{label}</span>
          </button>
        ))}
      </div>

      <div className="rail-foot">
        <button
          type="button"
          className="rail-new"
          onClick={actions.newConversation}
          title="Start a new conversation"
          aria-label="Start a new conversation"
        >
          <IconArrow width="16" height="16" style={{ transform: "rotate(180deg)" }} />
        </button>
        <button
          type="button"
          className="rail-btn"
          aria-expanded={panelOpen}
          aria-controls="conversations-panel"
          onClick={() => setPanelOpen((open) => !open)}
          title="Conversations"
          aria-label="Conversations"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               strokeWidth="1.6" aria-hidden="true">
            <path d="M4 6h16M4 12h16M4 18h10" strokeLinecap="round" />
          </svg>
          <span className="rail-btn-label mono">All</span>
        </button>
        <div className="rail-count mono" aria-label={`${graph.length} Realities`}>
          {graph.length}
        </div>
      </div>
    </nav>
    {/* Portaled to <body>: the panel is a fixed overlay, but as a direct child of `.shell` its
        wrapper still claimed a grid track and pushed `.shell-main` onto a second row (the graph
        canvas then measured 0px wide). A portal keeps the shell's three columns intact. */}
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
            // D-4: the URL is the durable reference. Selecting a conversation writes the hash
            // and lets the deep-link machine perform the load, so a reload restores the same
            // view rather than a different one.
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

/**
 * COMPOSE / EXPLORE / INSPECT.
 *
 * Alt+1/2/3, not 1/2/3: the plain digits already switch surfaces (1 chat, 2 explore, 3 graph,
 * 4 compare), and giving one key two meanings is how a shortcut layer starts fighting itself.
 */
function DockToggle() {
  const { layout, toggleDock } = useLayout();
  return (
    <button
      type="button"
      className="dock-toggle mono"
      aria-expanded={layout.dockOpen}
      aria-controls="workspace-dock"
      onClick={toggleDock}
      title="Show or hide the instrument dock"
    >
      {layout.dockOpen ? "hide panels" : "panels"}
    </button>
  );
}

function ArrangementSwitch() {
  const { actions } = useStore();
  const { layout, setArrangement, reset } = useLayout();
  const order: Arrangement[] = ["compose", "explore", "inspect"];
  return (
    <div className="arrangement" role="group" aria-label="Workspace arrangement">
      {order.map((key, index) => {
        const spec = ARRANGEMENTS[key];
        const active = layout.arrangement === key;
        return (
          <button
            key={key}
            type="button"
            className={`arrangement-btn mono ${active ? "is-on" : ""}`}
            aria-pressed={active}
            title={`${spec.hint} (Alt+${index + 1})`}
            onClick={() => {
              setArrangement(key);
              actions.setMode(spec.mode);
            }}
          >
            {spec.label}
          </button>
        );
      })}
      <button
        type="button"
        className="arrangement-btn is-reset mono"
        title="Reset panel widths and arrangement"
        onClick={() => {
          reset();
          actions.setMode(ARRANGEMENTS.compose.mode);
        }}
      >
        reset
      </button>
    </div>
  );
}

export function TopBar() {
  const { state, actions, selectedNode } = useStore();
  const { capabilities, health, connection, conversationId } = state;

  const modelLine = capabilities
    ? `${capabilities.model_id} · ${capabilities.precision} · greedy`
    : "capabilities loading…";

  return (
    <header className="topbar">
      <div className="topbar-left">
        <span className="topbar-brand mono">NOEMA</span>
        <span className="topbar-sep" aria-hidden="true">/</span>
        <span className="topbar-crumb mono-plain" title={conversationId}>
          {conversationId}
        </span>
        {selectedNode && (
          <>
            <span className="topbar-sep" aria-hidden="true">·</span>
            <span className="topbar-crumb mono-plain" style={{ color: "var(--text-muted)" }}>
              {selectedNode.label}
            </span>
          </>
        )}
      </div>

      <div className="topbar-right">
        {/* Arrangements are layout presets: they pick the primary surface and the dock width,
            and nothing else. Selection, the document and pending requests live in the store,
            so switching an arrangement cannot lose them. */}
        <ArrangementSwitch />
        {/* Narrow screens only (see the 760px media query): the dock is a sheet there, and this
            is its handle. Above that width it is not rendered at all. */}
        <DockToggle />
        <span className="chip" title={modelLine}>{modelLine}</span>
        {capabilities?.simulated ? (
          <span
            className="chip sim"
            title="Every generation in this build comes from the deterministic stub adapter. It exercises NOEMA's own machinery and is not evidence about any model's behaviour."
          >
            Simulated model
          </span>
        ) : (
          <span className="chip ok" title="A real model runtime is serving these generations.">
            Real model
          </span>
        )}
        <span className={`chip ${connection === "online" ? "ok" : connection === "offline" ? "refused" : ""}`}>
          {connection === "offline" ? "API unreachable" : connection === "online" ? (health?.adapter || "online") : "connecting"}
        </span>
      </div>
    </header>
  );
}

/** Global notice: refusals, errors, and the plan the compiler priced. */
export function Notice() {
  const { state, actions } = useStore();
  const { notice, plan, planStatus, lastExecution } = state;
  // The runtime record for the run that just finished, once the server has returned it.
  const runtime = lastExecution ? state.runtime[lastExecution.realityId] : undefined;
  const agreement = runtime?.agreement ?? null;
  const agreementIsDisagreement = Boolean(agreement?.comparable && agreement?.agree === false);

  // The plan is shown from the moment it is priced until the next request starts, including
  // after the run completes. It used to be hidden as soon as execution began, which meant the
  // disclosure ("recompute from token N, M tokens to rebuild") flashed for one frame and was
  // gone by the time there was a result to read it against.
  if (!notice && !plan) return null;

  return (
    <div className="notice-stack" role="status" aria-live="polite">
      {notice && (
        <div className={`notice notice--${notice.kind}`} role={notice.kind === "error" ? "alert" : "status"}>
          <div className="notice-head">
            <span className="mono">{notice.title}</span>
            <button type="button" className="notice-x" onClick={actions.clearNotice} aria-label="Dismiss">
              ×
            </button>
          </div>
          <p className="mono-plain notice-msg">{notice.message}</p>
          {notice.detail?.reasons?.length ? (
            <p className="mono-plain notice-sub">
              reasons: {notice.detail.reasons.join(", ")}
            </p>
          ) : null}
          {notice.detail?.plan?.digest ? (
            <p className="mono-plain notice-sub">plan {String(notice.detail.plan.digest).slice(7, 19)}</p>
          ) : null}
        </div>
      )}

      {plan && (
        <div className="notice notice--plan">
          <div className="notice-head">
            <span className="mono">
              {plan.kind === "reuse" ? "REUSE" : plan.kind === "recompute" ? "RECOMPUTE" : "REJECT"}
              {plan.from_token !== null && plan.from_token !== undefined ? ` FROM ${plan.from_token}` : ""}
              {plan.tokens_to_recompute !== undefined ? ` · ${plan.tokens_to_recompute} tok` : ""}
            </span>
            <span className="mono" style={{ color: "var(--text-ghost)" }}>
              {planStatus === "executing"
                ? "executing…"
                : planStatus === "pricing"
                  ? "pricing…"
                  : `digest ${plan.digest.slice(7, 15)}`}
            </span>
          </div>
          {plan.disclosures?.map((line) => (
            <p key={line} className="mono-plain notice-msg">
              {line}
            </p>
          ))}
          {/* Coverage in positions. This is the *plan*; the observed line below is separate
              and comes from the Reality the engine wrote. */}
          {plan.coverage ? (
            <p className="mono-plain notice-sub" data-testid="plan-coverage">
              {plan.coverage.relation} · {plan.coverage.reusable_tokens} reusable ·{" "}
              {plan.coverage.tokens_to_rebuild} to rebuild · resume {plan.coverage.resume_from}
              {plan.coverage.crop_from_token !== null ? ` · crop ${plan.coverage.crop_from_token}` : ""}
              {" · "}
              <span className="notice-src">planned</span>
            </p>
          ) : null}
          <p className="mono-plain notice-sub">
            {plan.reasons?.join(" · ") || "no reasons recorded"} · {plan.tokens_to_recompute} tokens to rebuild
          </p>
        </div>
      )}

      {/* Observed, kept deliberately distinct from the plan above. Only shown once a run has
          actually completed, and always labelled with where it came from. */}
      {lastExecution && planStatus === "done" ? (
        <div className="notice notice--observed" data-testid="observed-execution">
          <div className="notice-head">
            <span className="mono">
              OBSERVED · {lastExecution.cacheMode}
              {lastExecution.cacheFromToken !== null ? ` FROM ${lastExecution.cacheFromToken}` : ""}
            </span>
            <span className="mono" style={{ color: "var(--text-ghost)" }}>
              {lastExecution.checkpointId ? "checkpoint written" : "no checkpoint"}
            </span>
          </div>
          {/* The verdict comes from the server's `agreement` block when it has one, because
              "did the runtime do what the plan priced" is a rule with edge cases (a root run
              legitimately plans `recompute` and records `none`) and this component is not the
              place to re-derive it. With no record yet, the line says what was observed and
              makes no claim about agreement. */}
          <p
            className={`mono-plain notice-msg${agreementIsDisagreement ? " rt-bad" : ""}`}
            data-testid="observed-agreement"
          >
            {agreement
              ? agreement.comparable
                ? agreement.explanation
                : `not compared — ${agreement.reason}`
              : `recorded ${lastExecution.cacheMode}; no comparison with the plan yet.`}
          </p>
        </div>
      ) : null}
    </div>
  );
}

/**
 * True when the event came from something the user is typing into.
 *
 * `role="slider"` is included because the α dial is a focusable `div`-hosted SVG rather than an
 * `<input>`: a slider that also switched workspace under the arrow keys would be unusable, and
 * digits typed while it holds focus must not become mode changes either.
 */
export function isTypingTarget(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  if (!element) return false;
  const tag = element.tagName;
  if (tag === "TEXTAREA" || tag === "INPUT" || tag === "SELECT" || tag === "OPTION") return true;
  if (element.isContentEditable) return true;
  const role = element.getAttribute?.("role");
  return role === "textbox" || role === "searchbox" || role === "slider" || role === "combobox";
}

/**
 * Keyboard shortcuts: digits 1–4 switch workspace, from *every* mode including Graph.
 *
 * Phase 1.6.1 changed this. Digits used to select a graph style whenever Graph was active and
 * do nothing else, so a keyboard user inside Graph could not leave it with `1`–`4` at all — the
 * one mode where a shortcut for "get me out of here" matters most. The two sets are now
 * separated by a modifier instead of by mode: plain digits are always workspace, `Shift`+digit
 * is always a graph style (handled in `GraphView`, and only meaningful there).
 */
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
