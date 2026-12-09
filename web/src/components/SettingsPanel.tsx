import { useMemo, useState } from "react";
import { GRAPH_STYLES } from "../graph/styles";
import { useLayout } from "../state/layout";
import { setPreferences, usePreferences } from "../state/preferences";
import type { Destination, Density, MotionPreference } from "../state/preferences";
import { SHORTCUTS } from "../state/shortcuts";
import { useStore } from "../state/store";
import { Badge, Kbd, Modal, Segmented } from "./ui";

type SectionId =
  | "appearance"
  | "workspace"
  | "keyboard"
  | "runtime"
  | "persistence"
  | "diagnostics"
  | "about";

const SECTIONS: { id: SectionId; label: string }[] = [
  { id: "appearance", label: "Appearance" },
  { id: "workspace", label: "Workspace" },
  { id: "keyboard", label: "Keyboard" },
  { id: "runtime", label: "Model & runtime" },
  { id: "persistence", label: "Persistence" },
  { id: "diagnostics", label: "Diagnostics" },
  { id: "about", label: "About" },
];

function Row({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="settings-row">
      <div className="settings-row-copy">
        <span className="settings-row-label">{label}</span>
        {hint ? <p className="settings-row-hint mono-plain">{hint}</p> : null}
      </div>
      <div className="settings-row-control">{children}</div>
    </div>
  );
}

function Value({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="settings-value">
      <dt className="mono">{label}</dt>
      <dd className={value === null || value === undefined || value === "" ? "is-missing" : ""}>
        {value === null || value === undefined || value === "" ? "not provided" : value}
      </dd>
    </div>
  );
}

export default function SettingsPanel({
  open,
  onClose,
  onOpenTour,
}: {
  open: boolean;
  onClose: () => void;
  onOpenTour: () => void;
}) {
  const preferences = usePreferences();
  const { layout, reset } = useLayout();
  const { state, actions } = useStore();
  const [section, setSection] = useState<SectionId>("appearance");
  const { capabilities, health, connection, connectionError, graphStyle } = state;

  const runtimeRows = useMemo(
    () => [
      ["model", capabilities?.model_id],
      ["family", capabilities?.family],
      ["revision", capabilities?.revision],
      ["precision", capabilities?.precision],
      ["hidden size", capabilities?.hidden_size],
      ["layers", capabilities?.layer_count],
      ["heads", capabilities?.heads],
      ["kv heads", capabilities?.kv_heads],
      ["positional encoding", capabilities?.positional_encoding],
      ["streams", capabilities?.supported_streams?.join(", ")],
      ["attention streams", capabilities?.attn_stream_semantics],
      ["alpha envelope", capabilities?.alpha_envelope?.join(" to ")],
      ["checkpoint kinds", capabilities?.checkpoint_kinds?.join(", ")],
      ["architecture verified", capabilities?.architecture_verified === undefined
        ? null
        : capabilities.architecture_verified ? "yes" : "no"],
    ] as [string, unknown][],
    [capabilities],
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Settings"
      eyebrow="NOEMA"
      size="xl"
      className="settings-modal"
    >
      <div className="settings-grid">
        <nav className="settings-nav" aria-label="Settings sections">
          {SECTIONS.map((entry) => (
            <button
              key={entry.id}
              type="button"
              className={section === entry.id ? "is-on" : ""}
              aria-current={section === entry.id ? "page" : undefined}
              onClick={() => setSection(entry.id)}
            >
              {entry.label}
            </button>
          ))}
        </nav>

        <div className="settings-content">
          {section === "appearance" && (
            <section className="settings-section" aria-label="Appearance">
              <h3>Appearance</h3>
              <Row
                label="Interface density"
                hint="Compact tightens chrome and list spacing; the reading measure does not change."
              >
                <Segmented<Density>
                  label="Interface density"
                  value={preferences.density}
                  options={[
                    { id: "comfortable", label: "Comfortable" },
                    { id: "compact", label: "Compact" },
                  ]}
                  onChange={(density) => setPreferences({ density })}
                />
              </Row>
              <Row
                label="Motion"
                hint="Reduced turns off panel and selection transitions. The operating-system preference is always respected."
              >
                <Segmented<MotionPreference>
                  label="Motion"
                  value={preferences.motion}
                  options={[
                    { id: "system", label: "Follow system" },
                    { id: "reduced", label: "Reduced" },
                  ]}
                  onChange={(motion) => setPreferences({ motion })}
                />
              </Row>
              <Row label="Theme" hint="The warm charcoal and copper theme is the only shipped theme.">
                <Badge>NOEMA dark</Badge>
              </Row>
              <Row label="Getting started" hint="Reopen the short tour at any time.">
                <button type="button" className="ui-button" onClick={onOpenTour}>
                  Open the tour
                </button>
              </Row>
            </section>
          )}

          {section === "workspace" && (
            <section className="settings-section" aria-label="Workspace">
              <h3>Workspace</h3>
              <Row label="Landing destination" hint="Used the next time the application starts.">
                <select
                  value={preferences.defaultDestination}
                  onChange={(event) =>
                    setPreferences({ defaultDestination: event.target.value as Destination })
                  }
                  aria-label="Default landing destination"
                >
                  <option value="chat">Write</option>
                  <option value="explore">Map</option>
                  <option value="graph">Inspect</option>
                  <option value="compare">Compare</option>
                </select>
              </Row>
              <Row label="Default graph style" hint="Applies now and to new sessions.">
                <select
                  value={graphStyle}
                  onChange={(event) => {
                    actions.setStyle(event.target.value);
                    setPreferences({ defaultGraphStyle: event.target.value });
                  }}
                  aria-label="Default graph style"
                >
                  {GRAPH_STYLES.map((style) => (
                    <option key={style.id} value={style.id}>{style.label}</option>
                  ))}
                </select>
              </Row>
              <Row
                label="Panel widths"
                hint={`Rail ${layout.rail}px, instrument dock ${layout.dock}px. Resize handles also reset with Home, Enter or double-click.`}
              >
                <button type="button" className="ui-button" onClick={reset}>
                  Reset panel widths
                </button>
              </Row>
            </section>
          )}

          {section === "keyboard" && (
            <section className="settings-section" aria-label="Keyboard">
              <h3>Keyboard</h3>
              <p className="settings-note mono-plain">
                Shortcuts are fixed in this build. Nothing fires while you are typing.
              </p>
              <dl className="settings-shortcuts">
                {SHORTCUTS.map((entry) => (
                  <div key={entry.keys}>
                    <dt><Kbd>{entry.keys}</Kbd></dt>
                    <dd className="mono-plain">{entry.action}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}

          {section === "runtime" && (
            <section className="settings-section" aria-label="Model and runtime">
              <h3>Model & runtime</h3>
              <dl className="settings-values">
                {runtimeRows.map(([label, value]) => (
                  <Value key={label} label={label} value={value as React.ReactNode} />
                ))}
              </dl>
              <p className="settings-note mono-plain">
                Every value is published by the serving adapter. Absent values say ?not
                provided? rather than being filled with a default.
              </p>
            </section>
          )}

          {section === "persistence" && (
            <section className="settings-section" aria-label="Persistence">
              <h3>Persistence</h3>
              <dl className="settings-values">
                <Value label="layout key" value="noema.layout.v1" />
                <Value label="session key" value="noema.session.v1" />
                <Value label="preferences key" value="noema.preferences.v1" />
                <Value label="onboarding key" value="noema.onboarding.v1" />
                <Value label="manuscript session" value={state.conversationId} />
              </dl>
              <p className="settings-note mono-plain">
                Layout and preferences persist in this browser. The conversation, selection,
                graph style and configuration persist in this tab's session storage. Realities
                and manuscript documents are owned by the server.
              </p>
              <button type="button" className="ui-button" onClick={reset}>
                Reset saved layout
              </button>
            </section>
          )}

          {section === "diagnostics" && (
            <section className="settings-section" aria-label="Diagnostics">
              <h3>Diagnostics</h3>
              <dl className="settings-values">
                <Value label="connection" value={connection} />
                <Value label="adapter" value={health?.adapter} />
                <Value label="connection error" value={connectionError} />
                <Value
                  label="simulated"
                  value={capabilities?.simulated === undefined
                    ? null
                    : capabilities.simulated ? "yes" : "no"}
                />
                <Value label="selected generation" value={state.selectedId} />
                <Value label="pending parent" value={state.pendingParentId} />
                <Value label="composer draft" value={state.draft || "empty"} />
              </dl>
              <p className="settings-note mono-plain">
                A requested runtime is not a verified runtime. Inspect ? Runtime shows what the
                server recorded, including when a value is unavailable.
              </p>
            </section>
          )}

          {section === "about" && (
            <section className="settings-section" aria-label="About">
              <h3>About NOEMA</h3>
              <p className="settings-about">
                NOEMA is a writing and exploration instrument over a transformer's residual
                stream. Every continuation is a Reality: an immutable, content-addressed record
                with its own token history, provenance and priced plan.
              </p>
              <p className="settings-about">
                Compose writes. Explore navigates alternatives. Inspect explains a recorded run.
                Compare exposes differences without ranking them.
              </p>
              <button type="button" className="ui-button" onClick={onOpenTour}>
                Open the tour
              </button>
            </section>
          )}
        </div>
      </div>
    </Modal>
  );
}
