import { useMemo, useState } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  ChevronRight,
  Columns,
  Command,
  Copy,
  FileText,
  GitBranch,
  GitCompare,
  HelpCircle,
  History,
  Loader2,
  Map,
  PenLine,
  Plus,
  Search,
  Settings,
  SlidersHorizontal,
  X,
} from "lucide-react";
import {
  childrenOf,
  lineage,
  parentOf,
  useStore,
  type Reality,
  type RuntimeState,
  type ViewName,
} from "../../prototype/store";
import "./precision.css";

const nav: { id: ViewName; label: string; icon: typeof PenLine }[] = [
  { id: "write", label: "Write", icon: PenLine },
  { id: "map", label: "Map", icon: Map },
  { id: "inspect", label: "Inspect", icon: Search },
  { id: "compare", label: "Compare", icon: GitCompare },
];

const stateLabel: Record<RuntimeState, string> = {
  real: "Real",
  simulated: "Simulated",
  edited: "Edited",
  refused: "Refused",
};

function StatusChip({ state }: { state: RuntimeState }) {
  return (
    <span className={`prec-chip prec-chip--${state}`}>
      <span className="prec-chip__dot" aria-hidden="true" />
      {stateLabel[state]}
    </span>
  );
}

function RealityMeta({ reality }: { reality: Reality }) {
  return (
    <div className="prec-reality-meta">
      <span>{reality.shortId}</span>
      <span>{reality.tokens} tok</span>
      <StatusChip state={reality.state} />
    </div>
  );
}

function emptyCopy(view: ViewName) {
  if (view === "map") return "Select a reality to see its lineage.";
  if (view === "inspect") return "Select a reality to inspect its provenance.";
  if (view === "compare") return "Select two realities to compare.";
  return "Write the next thought, then generate a continuation.";
}

export function PrecisionApp({ onExit }: { onExit: () => void }) {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const parent = parentOf(store.realities, selected);
  const selectedChildren = childrenOf(store.realities, selected.id);

  return (
    <div className="prec">
      <aside className="prec-rail" aria-label="Workspace navigation">
        <button className="prec-mark" onClick={onExit} title="Back to direction chooser">
          N
        </button>
        <nav className="prec-nav">
          {nav.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={`prec-nav__item ${store.view === item.id ? "is-active" : ""}`}
                onClick={() => store.setView(item.id)}
                aria-current={store.view === item.id ? "page" : undefined}
              >
                <Icon size={18} strokeWidth={1.75} aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
        <div className="prec-rail__bottom">
          <button className="prec-icon-btn" aria-label="Search">
            <Search size={18} strokeWidth={1.75} />
          </button>
          <button className="prec-icon-btn" aria-label="Settings">
            <Settings size={18} strokeWidth={1.75} />
          </button>
          <button className="prec-icon-btn" aria-label="Help">
            <HelpCircle size={18} strokeWidth={1.75} />
          </button>
          <button className="prec-command" aria-label="Open command palette">
            <Command size={14} strokeWidth={1.75} /> K
          </button>
        </div>
      </aside>

      <div className="prec-main">
        <header className="prec-context">
          <div className="prec-context__title">
            <span>Manuscript</span>
            <strong>{store.title}</strong>
          </div>
          <div className="prec-context__right">
            <span className="prec-runtime">
              <span className="prec-runtime__dot" aria-hidden="true" />
              Simulated runtime
            </span>
            <button className="prec-text-btn" onClick={store.reset}>
              Reset sample
            </button>
          </div>
        </header>

        {store.notice && (
          <div className="prec-notice" role="status">
            <Check size={14} aria-hidden="true" />
            <span>{store.notice}</span>
            <button aria-label="Dismiss notice" onClick={store.clearNotice}>
              <X size={14} />
            </button>
          </div>
        )}

        <main className="prec-work">
          {store.view === "write" && <WriteView />}
          {store.view === "map" && <MapView />}
          {store.view === "inspect" && <InspectView />}
          {store.view === "compare" && <CompareView />}
        </main>

        {store.view === "write" && <Composer />}
      </div>

      <aside className="prec-inspector" aria-label="Inspector">
        <div className="prec-inspector__head">
          <div>
            <span className="prec-eyebrow">Selected reality</span>
            <h2>{selected.title}</h2>
          </div>
          <StatusChip state={selected.state} />
        </div>
        <p className="prec-inspector__note">{selected.note}</p>
        <dl className="prec-kv">
          <div>
            <dt>Reality</dt>
            <dd>{selected.shortId}</dd>
          </div>
          <div>
            <dt>Parent</dt>
            <dd>{parent ? parent.title : "None · root"}</dd>
          </div>
          <div>
            <dt>Relation</dt>
            <dd>{selected.kind}</dd>
          </div>
          <div>
            <dt>Tokens</dt>
            <dd>{selected.tokens}</dd>
          </div>
          <div>
            <dt>Children</dt>
            <dd>{selectedChildren.length}</dd>
          </div>
        </dl>
        <div className="prec-inspector__actions">
          <button className="prec-btn prec-btn--ghost" onClick={() => store.setView("inspect")}>
            Full inspection
            <ArrowRight size={14} />
          </button>
          <button className="prec-btn prec-btn--ghost" onClick={() => store.setView("map")}>
            Show in map
            <ArrowRight size={14} />
          </button>
        </div>
        {selectedChildren.length > 0 && (
          <div className="prec-children">
            <span className="prec-eyebrow">Alternatives</span>
            {selectedChildren.map((child) => (
              <button
                key={child.id}
                className={`prec-child ${child.id === selected.id ? "is-active" : ""}`}
                onClick={() => store.selectReality(child.id)}
              >
                <span>{child.title}</span>
                <StatusChip state={child.state} />
              </button>
            ))}
          </div>
        )}
      </aside>
    </div>
  );
}

function WriteView() {
  const store = useStore();
  return (
    <div className="prec-write">
      <div className="prec-doc-head">
        <span className="prec-eyebrow">Manuscript · rev 3</span>
        <h1>{store.title}</h1>
        <p>
          Generated text is exact model output until you edit it. Editing changes the state, not the
          provenance.
        </p>
      </div>
      <div className="prec-segments">
        {store.segments.map((segment) => {
          const reality = store.realities.find((r) => r.id === segment.realityId);
          if (!reality) return null;
          const isSelected = reality.id === store.selectedRealityId;
          return (
            <article
              key={segment.id}
              className={`prec-segment ${isSelected ? "is-selected" : ""} prec-segment--${segment.kind}`}
            >
              <div className="prec-segment__rail" aria-hidden="true" />
              <div className="prec-segment__body">
                <div className="prec-segment__meta">
                  <span className="prec-segment__kind">
                    {segment.kind === "user" ? "Written by you" : segment.kind === "edited" ? "Edited" : "Generated"}
                  </span>
                  <RealityMeta reality={reality} />
                </div>
                <p>{segment.text}</p>
                <div className="prec-segment__actions">
                  <button
                    className="prec-text-btn"
                    onClick={() => {
                      store.selectReality(reality.id);
                      store.setView("inspect");
                    }}
                  >
                    Inspect
                  </button>
                  <button
                    className="prec-text-btn"
                    onClick={() => store.continueFrom(reality.id)}
                  >
                    Continue from here
                  </button>
                  <button
                    className="prec-text-btn"
                    onClick={() => store.compare(reality.id, store.compareRight === reality.id ? store.compareLeft : store.compareRight)}
                  >
                    Compare
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
      <p className="prec-doc-foot">
        {store.segments.length} segments · {store.realities.length} realities · exact token order preserved
      </p>
    </div>
  );
}

function Composer() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const [advanced, setAdvanced] = useState(false);

  return (
    <div className="prec-composer-wrap">
      <div className="prec-consequence" aria-label="Consequence preview">
        <span>
          <strong>Continue from</strong> {selected.title}
        </span>
        <span>
          <strong>Action</strong> append to manuscript
        </span>
        <span>
          <strong>Runtime</strong> simulated · {store.controls.maxTokens} tokens max
        </span>
        <button className="prec-consequence__why" aria-label="Why this parent is selected">
          Why?
        </button>
      </div>
      <div className="prec-composer">
        <textarea
          id="compose-input"
          value={store.draft}
          onChange={(event) => store.setDraft(event.target.value)}
          placeholder="Write the next thought. Generate continues from the selected reality."
          rows={2}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              store.generate("append");
            }
          }}
        />
        <div className="prec-composer__bar">
          <div className="prec-composer__scope">
            <span className="prec-scope">{selected.shortId}</span>
            <span className="prec-scope">{selected.tokens} tok</span>
            <button className="prec-scope prec-scope--btn" onClick={() => setAdvanced((v) => !v)}>
              <SlidersHorizontal size={13} /> {advanced ? "Hide" : "Advanced"}
            </button>
          </div>
          <div className="prec-composer__actions">
            <button className="prec-btn prec-btn--ghost" onClick={() => store.generate("branch")}>
              <GitBranch size={15} />
              Branch
            </button>
            <button
              className="prec-btn prec-btn--primary"
              onClick={() => store.generate("append")}
              disabled={store.generating}
            >
              {store.generating ? <Loader2 className="prec-spin" size={15} /> : <ArrowRight size={15} />}
              {store.generating ? "Generating" : "Generate"}
            </button>
          </div>
        </div>
        {advanced && (
          <div className="prec-advanced">
            <label>
              Temperature
              <input
                type="range"
                min={0}
                max={2}
                step={0.1}
                value={store.controls.temperature}
                onChange={(e) => store.setControls({ temperature: Number(e.target.value) })}
              />
              <span>{store.controls.temperature.toFixed(1)}</span>
            </label>
            <label>
              Max tokens
              <input
                type="range"
                min={8}
                max={120}
                step={8}
                value={store.controls.maxTokens}
                onChange={(e) => store.setControls({ maxTokens: Number(e.target.value) })}
              />
              <span>{store.controls.maxTokens}</span>
            </label>
            <label>
              Layer
              <select
                value={store.controls.layer}
                onChange={(e) => store.setControls({ layer: e.target.value as "L0" | "L1" | "L2" | "L3" })}
              >
                <option>L0</option>
                <option>L1</option>
                <option>L2</option>
                <option>L3</option>
              </select>
            </label>
            <span className="prec-advanced__note">Recorded in provenance when sent.</span>
          </div>
        )}
      </div>
    </div>
  );
}

function MapView() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const path = lineage(store.realities, selected.id);
  const roots = store.realities.filter((r) => !r.parentId);

  return (
    <div className="prec-map">
      <div className="prec-view-head">
        <div>
          <span className="prec-eyebrow">Lineage</span>
          <h1>What this thought grew from.</h1>
        </div>
        <div className="prec-view-head__actions">
          <button className="prec-btn prec-btn--ghost" onClick={() => store.generate("branch")}>
            <GitBranch size={15} /> Branch selected
          </button>
          <button className="prec-btn prec-btn--primary" onClick={() => store.setView("write")}>
            <PenLine size={15} /> Back to write
          </button>
        </div>
      </div>

      <div className="prec-map-grid">
        <section className="prec-thread" aria-label="Lineage thread">
          <div className="prec-thread__path">
            {path.map((reality, index) => (
              <div key={reality.id} className="prec-thread__step">
                <div className="prec-thread__marker">
                  <span className={`prec-node prec-node--${reality.state}`} />
                  {index < path.length - 1 && <span className="prec-thread__line" />}
                </div>
                <button
                  className={`prec-thread__node ${reality.id === selected.id ? "is-active" : ""}`}
                  onClick={() => store.selectReality(reality.id)}
                >
                  <span className="prec-thread__title">{reality.title}</span>
                  <RealityMeta reality={reality} />
                </button>
              </div>
            ))}
          </div>
          <div className="prec-thread__hint">
            <History size={14} />
            Active path from root to selected reality. Alternatives appear as branches.
          </div>
        </section>

        <section className="prec-alternatives" aria-label="Realities">
          <div className="prec-section-head">
            <span className="prec-eyebrow">All realities</span>
            <span>{store.realities.length}</span>
          </div>
          {roots.map((root) => (
            <RealityGroup key={root.id} reality={root} depth={0} />
          ))}
        </section>
      </div>
    </div>
  );
}

function RealityGroup({ reality, depth }: { reality: Reality; depth: number }) {
  const store = useStore();
  const children = childrenOf(store.realities, reality.id);
  const active = reality.id === store.selectedRealityId;
  return (
    <div className="prec-group" style={{ "--depth": depth } as React.CSSProperties}>
      <button
        className={`prec-group__row ${active ? "is-active" : ""}`}
        onClick={() => store.selectReality(reality.id)}
      >
        <span className="prec-group__icon">
          {children.length > 0 ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        </span>
        <span className="prec-group__title">{reality.title}</span>
        <StatusChip state={reality.state} />
        <span className="prec-group__tokens">{reality.tokens} tok</span>
      </button>
      {children.length > 0 && (
        <div className="prec-group__children">
          {children.map((child) => (
            <RealityGroup key={child.id} reality={child} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}

function InspectView() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const parent = parentOf(store.realities, selected);
  const path = lineage(store.realities, selected.id);
  const [tab, setTab] = useState<"summary" | "provenance" | "generation" | "tokens" | "runtime">("summary");
  const [copied, setCopied] = useState(false);

  const tabs = [
    ["summary", "Summary"],
    ["provenance", "Provenance"],
    ["generation", "Generation"],
    ["tokens", "Tokens"],
    ["runtime", "Runtime"],
  ] as const;

  return (
    <div className="prec-inspect">
      <div className="prec-view-head">
        <div>
          <span className="prec-eyebrow">Inspection</span>
          <h1>{selected.title}</h1>
          <p>{selected.note}</p>
        </div>
        <div className="prec-view-head__actions">
          <button className="prec-btn prec-btn--ghost" onClick={() => store.setView("map")}>
            <Map size={15} /> Show in map
          </button>
          <button className="prec-btn prec-btn--primary" onClick={() => store.continueFrom(selected.id)}>
            <ArrowRight size={15} /> Continue
          </button>
        </div>
      </div>

      <div className="prec-tabs" role="tablist" aria-label="Inspection sections">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            className={`prec-tab ${tab === id ? "is-active" : ""}`}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="prec-tab-panel">
        {tab === "summary" && (
          <div className="prec-summary-grid">
            <div className="prec-panel">
              <h3>What this is</h3>
              <p>{selected.text}</p>
              <div className="prec-inline-states">
                <StatusChip state={selected.state} />
                <span>{selected.tokens} tokens</span>
                <span>{selected.kind}</span>
              </div>
            </div>
            <div className="prec-panel">
              <h3>Where it came from</h3>
              <div className="prec-path-mini">
                {path.map((item, index) => (
                  <span key={item.id} className="prec-path-mini__step">
                    <span>{item.title}</span>
                    {index < path.length - 1 && <ChevronRight size={12} />}
                  </span>
                ))}
              </div>
              <button className="prec-text-btn" onClick={() => setTab("provenance")}>
                Open full provenance
              </button>
            </div>
            <div className="prec-panel">
              <h3>What is safe next</h3>
              <ul className="prec-list">
                <li>Continue from this reality, or branch without changing it.</li>
                <li>Compare it with a sibling; comparison does not mutate either reality.</li>
                <li>Editing creates an edited state and preserves the source relation.</li>
              </ul>
            </div>
          </div>
        )}

        {tab === "provenance" && (
          <div className="prec-panel">
            <div className="prec-panel__head">
              <h3>Provenance record</h3>
              <button
                className="prec-text-btn"
                onClick={() => {
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1200);
                }}
              >
                {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? "Copied" : "Copy record"}
              </button>
            </div>
            <dl className="prec-kv prec-kv--wide">
              <div>
                <dt>Reality ID</dt>
                <dd>{selected.id} · {selected.shortId}</dd>
              </div>
              <div>
                <dt>Parent</dt>
                <dd>{parent ? `${parent.id} · ${parent.title}` : "No parent · root reality"}</dd>
              </div>
              <div>
                <dt>Relation</dt>
                <dd>{selected.kind}</dd>
              </div>
              <div>
                <dt>State</dt>
                <dd>{stateLabel[selected.state]}</dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{selected.createdAt}</dd>
              </div>
              <div>
                <dt>Content address</dt>
                <dd>sha256:4bd1…{selected.shortId.toLowerCase()} · exact tokens preserved</dd>
              </div>
            </dl>
          </div>
        )}

        {tab === "generation" && (
          <div className="prec-panel">
            <h3>Generation request</h3>
            <dl className="prec-kv prec-kv--wide">
              <div>
                <dt>Mode</dt>
                <dd>continuation · parent-bound</dd>
              </div>
              <div>
                <dt>Temperature</dt>
                <dd>{store.controls.temperature.toFixed(1)}</dd>
              </div>
              <div>
                <dt>Max new tokens</dt>
                <dd>{store.controls.maxTokens}</dd>
              </div>
              <div>
                <dt>Seed</dt>
                <dd>{store.controls.seed}</dd>
              </div>
              <div>
                <dt>Intervention</dt>
                <dd>{store.controls.layer} · {store.controls.stream} · α 0.60</dd>
              </div>
              <div>
                <dt>Requested / applied</dt>
                <dd>Requested controls are shown; applied values are recorded by the runtime.</dd>
              </div>
            </dl>
            <p className="prec-hint">
              Prototype only: this panel visualizes the record, it does not claim a real inference call.
            </p>
          </div>
        )}

        {tab === "tokens" && (
          <div className="prec-panel">
            <h3>Token history</h3>
            <div className="prec-token-strip" aria-label="Token strip">
              {selected.text.split(" ").map((word, index) => (
                <span key={`${word}-${index}`} className="prec-token">
                  {word}
                </span>
              ))}
            </div>
            <dl className="prec-kv">
              <div>
                <dt>Prompt tokens</dt>
                <dd>29</dd>
              </div>
              <div>
                <dt>Generated tokens</dt>
                <dd>{Math.max(1, selected.tokens - 29)}</dd>
              </div>
              <div>
                <dt>Exact</dt>
                <dd>{selected.state === "edited" ? "No · edited by user" : "Yes · immutable record"}</dd>
              </div>
            </dl>
          </div>
        )}

        {tab === "runtime" && (
          <div className="prec-panel">
            <h3>Runtime</h3>
            <div className="prec-runtime-card">
              <span className="prec-runtime__dot" aria-hidden="true" />
              <div>
                <strong>Simulated runtime</strong>
                <p>Prototype data. No model is loaded and no inference is running.</p>
              </div>
            </div>
            <dl className="prec-kv">
              <div>
                <dt>Model</dt>
                <dd>prototype / mock</dd>
              </div>
              <div>
                <dt>Tokenizer</dt>
                <dd>not loaded</dd>
              </div>
              <div>
                <dt>Checkpoint</dt>
                <dd>not written</dd>
              </div>
              <div>
                <dt>Observed execution</dt>
                <dd>recorded in UI only</dd>
              </div>
            </dl>
          </div>
        )}
      </div>
    </div>
  );
}

function CompareView() {
  const store = useStore();
  const left = store.realities.find((r) => r.id === store.compareLeft) ?? store.realities[0];
  const right = store.realities.find((r) => r.id === store.compareRight) ?? store.realities[1];
  const leftWords = left.text.split(" ");
  const rightWords = right.text.split(" ");
  const shared = useMemo(() => {
    let count = 0;
    while (count < leftWords.length && count < rightWords.length && leftWords[count] === rightWords[count]) {
      count += 1;
    }
    return count;
  }, [left.text, right.text]);

  return (
    <div className="prec-compare">
      <div className="prec-view-head">
        <div>
          <span className="prec-eyebrow">Comparison</span>
          <h1>What changed, and what did not.</h1>
          <p>Differences are shown first. Runtime detail stays available in the second layer.</p>
        </div>
        <div className="prec-view-head__actions">
          <button
            className="prec-btn prec-btn--ghost"
            onClick={() => {
              store.setCompare(right.id, left.id);
            }}
          >
            <Columns size={15} /> Swap
          </button>
        </div>
      </div>

      <div className="prec-compare-picker">
        <label>
          <span>Left</span>
          <select
            value={left.id}
            onChange={(event) => store.setCompare(event.target.value, right.id)}
            aria-label="Left reality"
          >
            {store.realities.map((reality) => (
              <option key={reality.id} value={reality.id}>
                {reality.title} · {reality.shortId}
              </option>
            ))}
          </select>
        </label>
        <span className="prec-vs">vs</span>
        <label>
          <span>Right</span>
          <select
            value={right.id}
            onChange={(event) => store.setCompare(left.id, event.target.value)}
            aria-label="Right reality"
          >
            {store.realities.map((reality) => (
              <option key={reality.id} value={reality.id}>
                {reality.title} · {reality.shortId}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="prec-diff-summary">
        <div>
          <span className="prec-eyebrow">Shared prefix</span>
          <strong>{shared} tokens</strong>
        </div>
        <div>
          <span className="prec-eyebrow">First divergence</span>
          <strong>{shared === leftWords.length || shared === rightWords.length ? "One is a prefix of the other" : `Token ${shared + 1}`}</strong>
        </div>
        <div>
          <span className="prec-eyebrow">Same parent</span>
          <strong>{left.parentId === right.parentId ? "Yes" : "No"}</strong>
        </div>
        <div>
          <span className="prec-eyebrow">Equal output</span>
          <strong>{left.text === right.text ? "Yes" : "No"}</strong>
        </div>
      </div>

      <div className="prec-diff-grid">
        <section className="prec-diff-col">
          <div className="prec-diff-col__head">
            <div>
              <strong>{left.title}</strong>
              <span>{left.shortId}</span>
            </div>
            <StatusChip state={left.state} />
          </div>
          <p>
            {leftWords.map((word, index) => (
              <span key={`${word}-${index}`} className={index < shared ? "is-shared" : "is-different"}>
                {word}{" "}
              </span>
            ))}
          </p>
          <dl className="prec-kv">
            <div><dt>Tokens</dt><dd>{left.tokens}</dd></div>
            <div><dt>Relation</dt><dd>{left.kind}</dd></div>
            <div><dt>Model</dt><dd>prototype / mock</dd></div>
            <div><dt>Cache</dt><dd>none</dd></div>
          </dl>
        </section>
        <section className="prec-diff-col">
          <div className="prec-diff-col__head">
            <div>
              <strong>{right.title}</strong>
              <span>{right.shortId}</span>
            </div>
            <StatusChip state={right.state} />
          </div>
          <p>
            {rightWords.map((word, index) => (
              <span key={`${word}-${index}`} className={index < shared ? "is-shared" : "is-different"}>
                {word}{" "}
              </span>
            ))}
          </p>
          <dl className="prec-kv">
            <div><dt>Tokens</dt><dd>{right.tokens}</dd></div>
            <div><dt>Relation</dt><dd>{right.kind}</dd></div>
            <div><dt>Model</dt><dd>prototype / mock</dd></div>
            <div><dt>Cache</dt><dd>none</dd></div>
          </dl>
        </section>
      </div>

      <details className="prec-details">
        <summary>Technical comparison</summary>
        <div className="prec-details__body">
          <div><span>Fingerprint</span><code>sha256:4bd1…{left.shortId.toLowerCase()}</code></div>
          <div><span>Fingerprint</span><code>sha256:4bd1…{right.shortId.toLowerCase()}</code></div>
          <div><span>Intervention</span><code>{store.controls.layer} · {store.controls.stream} · α 0.60</code></div>
          <div><span>Intervention</span><code>{store.controls.layer} · {store.controls.stream} · α 0.60</code></div>
        </div>
      </details>

      <div className="prec-compare-actions">
        <button className="prec-btn prec-btn--ghost" onClick={() => store.continueFrom(left.id)}>
          Continue from left
        </button>
        <button className="prec-btn prec-btn--ghost" onClick={() => store.continueFrom(right.id)}>
          Continue from right
        </button>
        <button className="prec-btn prec-btn--primary" onClick={() => store.setView("write")}>
          Back to manuscript
        </button>
      </div>
    </div>
  );
}
