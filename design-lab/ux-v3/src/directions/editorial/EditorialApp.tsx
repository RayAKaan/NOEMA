import { useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  FileText,
  GitBranch,
  GitCompare,
  History,
  Info,
  Library,
  Loader2,
  Map,
  PenLine,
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
import "./editorial.css";

const nav: { id: ViewName; label: string; icon: typeof PenLine }[] = [
  { id: "write", label: "Manuscript", icon: BookOpen },
  { id: "map", label: "Genealogy", icon: Map },
  { id: "inspect", label: "Provenance", icon: Search },
  { id: "compare", label: "Comparison", icon: GitCompare },
];

const stateLabel: Record<RuntimeState, string> = {
  real: "Real",
  simulated: "Simulated",
  edited: "Edited",
  refused: "Refused",
};

export function EditorialApp({ onExit }: { onExit: () => void }) {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];

  return (
    <div className="edit">
      <header className="edit-top">
        <button className="edit-mark" onClick={onExit} title="Back to direction chooser">
          N
        </button>
        <nav className="edit-top__nav" aria-label="Sections">
          {nav.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={`edit-top__item ${store.view === item.id ? "is-active" : ""}`}
                onClick={() => store.setView(item.id)}
                aria-current={store.view === item.id ? "page" : undefined}
              >
                <Icon size={14} strokeWidth={1.5} />
                {item.label}
              </button>
            );
          })}
        </nav>
        <div className="edit-top__right">
          <span className="edit-sim"><span /> Simulated</span>
          <button className="edit-icon" aria-label="Search"><Search size={16} /></button>
          <button className="edit-icon" aria-label="Settings"><Settings size={16} /></button>
        </div>
      </header>

      <div className="edit-body">
        <aside className="edit-library" aria-label="Library and outline">
          <div className="edit-library__head">
            <span className="edit-eyebrow">Library</span>
            <button className="edit-icon" aria-label="New manuscript"><PenLine size={15} /></button>
          </div>
          <button className="edit-library__item is-active">
            <FileText size={14} />
            <span>{store.title}</span>
            <small>{store.realities.length} r</small>
          </button>
          <div className="edit-library__section">
            <span className="edit-eyebrow">Outline</span>
            {store.segments.map((segment, index) => {
              const reality = store.realities.find((r) => r.id === segment.realityId);
              if (!reality) return null;
              return (
                <button
                  key={segment.id}
                  className={`edit-outline__item ${reality.id === store.selectedRealityId ? "is-active" : ""}`}
                  onClick={() => store.selectReality(reality.id)}
                >
                  <span className="edit-outline__num">{String(index + 1).padStart(2, "0")}</span>
                  <span>{segment.kind === "user" ? "Opening" : reality.title}</span>
                  <i className={`edit-dot edit-dot--${reality.state}`} />
                </button>
              );
            })}
          </div>
          <div className="edit-library__foot">
            <History size={13} />
            <span>All realities preserved</span>
          </div>
        </aside>

        <main className="edit-main">
          {store.notice && (
            <div className="edit-notice" role="status">
              <Check size={13} /> {store.notice}
              <button onClick={store.clearNotice} aria-label="Dismiss"><X size={13} /></button>
            </div>
          )}
          {store.view === "write" && <Manuscript />}
          {store.view === "map" && <Genealogy />}
          {store.view === "inspect" && <ProvenancePage />}
          {store.view === "compare" && <ComparisonAppendix />}
        </main>

        <aside className="edit-margin" aria-label="Margin notes">
          <MarginPanel />
        </aside>
      </div>
    </div>
  );
}

function Manuscript() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  return (
    <div className="edit-page">
      <div className="edit-page__head">
        <span className="edit-eyebrow">Working manuscript · rev 3</span>
        <h1>{store.title}</h1>
        <p className="edit-byline">
          A study in continuation, provenance, and the difference between exact tokens and edited text.
        </p>
      </div>

      <div className="edit-page__body">
        {store.segments.map((segment, index) => {
          const reality = store.realities.find((r) => r.id === segment.realityId);
          if (!reality) return null;
          const isSelected = reality.id === selected.id;
          return (
            <article
              key={segment.id}
              className={`edit-seg ${isSelected ? "is-selected" : ""} edit-seg--${segment.kind}`}
              onClick={() => store.selectReality(reality.id)}
            >
              <div className="edit-seg__text">
                <span className="edit-seg__number">{String(index + 1).padStart(2, "0")}</span>
                <p>{segment.text}</p>
              </div>
              <div className="edit-seg__margin">
                <span className={`edit-seg__tag edit-seg__tag--${segment.kind}`}>
                  {segment.kind === "user" ? "written" : segment.kind === "edited" ? "edited" : "generated"}
                </span>
                <span>{reality.shortId}</span>
                <button
                  className="edit-seg__inspect"
                  onClick={(event) => {
                    event.stopPropagation();
                    store.selectReality(reality.id);
                    store.setView("inspect");
                  }}
                >
                  provenance <ChevronRight size={11} />
                </button>
              </div>
            </article>
          );
        })}
      </div>

      <div className="edit-page__foot">
        <span>Generated text remains exact until edited.</span>
        <span>{store.realities.length} realities · {store.segments.length} segments</span>
      </div>
    </div>
  );
}

function Genealogy() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const roots = store.realities.filter((r) => !r.parentId);
  return (
    <div className="edit-page edit-page--appendix">
      <div className="edit-page__head">
        <span className="edit-eyebrow">Appendix A · genealogy</span>
        <h1>Every thought has a parent.</h1>
        <p className="edit-byline">
          This is the reading view of lineage. The six spatial lenses remain available as optional
          appendices; the manuscript stays primary.
        </p>
      </div>

      <div className="edit-genealogy">
        {roots.map((root) => (
          <GenealogyNode key={root.id} reality={root} selectedId={selected.id} depth={0} />
        ))}
      </div>

      <div className="edit-genealogy__legend">
        <span><i className="edit-dot edit-dot--real" /> real</span>
        <span><i className="edit-dot edit-dot--simulated" /> simulated</span>
        <span><i className="edit-dot edit-dot--edited" /> edited</span>
        <span className="edit-genealogy__note">Full map supports six lenses in production.</span>
      </div>
    </div>
  );
}

function GenealogyNode({ reality, selectedId, depth }: { reality: Reality; selectedId: string; depth: number }) {
  const store = useStore();
  const children = childrenOf(store.realities, reality.id);
  const [open, setOpen] = useState(true);
  const active = reality.id === selectedId;
  return (
    <div className="edit-gene" style={{ "--depth": depth } as React.CSSProperties}>
      <div className={`edit-gene__row ${active ? "is-active" : ""}`}>
        <button
          className="edit-gene__toggle"
          onClick={() => setOpen((v) => !v)}
          aria-label={open ? "Collapse branch" : "Expand branch"}
          disabled={children.length === 0}
        >
          {children.length > 0 ? (open ? <ChevronDown size={12} /> : <ChevronRight size={12} />) : <span className="edit-gene__leaf" />}
        </button>
        <button className="edit-gene__title" onClick={() => store.selectReality(reality.id)}>
          {reality.title}
        </button>
        <span className={`edit-seg__tag edit-seg__tag--${reality.state}`}>{stateLabel[reality.state]}</span>
        <span className="edit-gene__tokens">{reality.tokens} tok</span>
        {children.length > 0 && <span className="edit-gene__count">{children.length} branch{children.length === 1 ? "" : "es"}</span>}
      </div>
      {open && children.length > 0 && (
        <div className="edit-gene__children">
          {children.map((child) => (
            <GenealogyNode key={child.id} reality={child} selectedId={selectedId} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}

function ProvenancePage() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const parent = parentOf(store.realities, selected);
  const path = lineage(store.realities, selected.id);
  const [copied, setCopied] = useState(false);
  return (
    <div className="edit-page edit-page--appendix">
      <div className="edit-page__head">
        <span className="edit-eyebrow">Appendix B · provenance</span>
        <h1>{selected.title}</h1>
        <p className="edit-byline">{selected.note}</p>
      </div>

      <div className="edit-provenance">
        <section className="edit-panel">
          <div className="edit-panel__head">
            <h2>Record</h2>
            <button
              className="edit-text-btn"
              onClick={() => {
                setCopied(true);
                window.setTimeout(() => setCopied(false), 1200);
              }}
            >
              {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <dl className="edit-kv">
            <div><dt>Reality</dt><dd>{selected.id} · {selected.shortId}</dd></div>
            <div><dt>Parent</dt><dd>{parent ? `${parent.title} · ${parent.id}` : "None · root"}</dd></div>
            <div><dt>Relation</dt><dd>{selected.kind}</dd></div>
            <div><dt>State</dt><dd>{stateLabel[selected.state]}</dd></div>
            <div><dt>Tokens</dt><dd>{selected.tokens}</dd></div>
            <div><dt>Created</dt><dd>{selected.createdAt}</dd></div>
            <div><dt>Content address</dt><dd>sha256:4bd1…{selected.shortId.toLowerCase()}</dd></div>
          </dl>
        </section>

        <section className="edit-panel">
          <h2>Active lineage</h2>
          <div className="edit-lineage">
            {path.map((item, index) => (
              <div key={item.id} className="edit-lineage__step">
                <span className="edit-lineage__index">{String(index + 1).padStart(2, "0")}</span>
                <div>
                  <strong>{item.title}</strong>
                  <span>{item.shortId} · {item.kind} · {stateLabel[item.state]}</span>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="edit-panel">
          <h2>Generation record</h2>
          <dl className="edit-kv">
            <div><dt>Mode</dt><dd>continuation · parent-bound</dd></div>
            <div><dt>Temperature</dt><dd>{store.controls.temperature.toFixed(1)}</dd></div>
            <div><dt>Max tokens</dt><dd>{store.controls.maxTokens}</dd></div>
            <div><dt>Seed</dt><dd>{store.controls.seed}</dd></div>
            <div><dt>Intervention</dt><dd>{store.controls.layer} · {store.controls.stream} · α 0.60</dd></div>
            <div><dt>Runtime</dt><dd>simulated · prototype mock</dd></div>
          </dl>
          <p className="edit-hint">
            The prototype visualizes the record only. It does not claim a real inference call or applied control.
          </p>
        </section>
      </div>
    </div>
  );
}

function ComparisonAppendix() {
  const store = useStore();
  const left = store.realities.find((r) => r.id === store.compareLeft) ?? store.realities[0];
  const right = store.realities.find((r) => r.id === store.compareRight) ?? store.realities[1];
  const leftWords = left.text.split(" ");
  const rightWords = right.text.split(" ");
  const shared = useMemo(() => {
    let count = 0;
    while (count < leftWords.length && count < rightWords.length && leftWords[count] === rightWords[count]) count += 1;
    return count;
  }, [left.text, right.text]);

  return (
    <div className="edit-page edit-page--appendix">
      <div className="edit-page__head">
        <span className="edit-eyebrow">Appendix C · comparison</span>
        <h1>What differs, and why.</h1>
        <p className="edit-byline">
          The human difference appears first. Runtime, intervention, and cache detail follow in the record.
        </p>
      </div>

      <div className="edit-compare__pickers">
        <label>
          <span>Left</span>
          <select value={left.id} onChange={(e) => store.setCompare(e.target.value, right.id)} aria-label="Left reality">
            {store.realities.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
          </select>
        </label>
        <span className="edit-compare__vs">vs</span>
        <label>
          <span>Right</span>
          <select value={right.id} onChange={(e) => store.setCompare(left.id, e.target.value)} aria-label="Right reality">
            {store.realities.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
          </select>
        </label>
      </div>

      <div className="edit-compare__summary">
        <span><b>{shared}</b> shared tokens</span>
        <span><b>{left.text === right.text ? "same" : "different"}</b> output</span>
        <span><b>{left.parentId === right.parentId ? "same" : "different"}</b> parent</span>
        <span><b>{left.state}</b> vs <b>{right.state}</b></span>
      </div>

      <div className="edit-compare__grid">
        <div>
          <h3>{left.title}</h3>
          <p>
            {leftWords.map((word, index) => (
              <span key={`${word}-${index}`} className={index < shared ? "is-shared" : "is-diff"}>{word} </span>
            ))}
          </p>
          <dl className="edit-kv">
            <div><dt>Tokens</dt><dd>{left.tokens}</dd></div>
            <div><dt>Relation</dt><dd>{left.kind}</dd></div>
            <div><dt>Runtime</dt><dd>simulated / mock</dd></div>
          </dl>
        </div>
        <div>
          <h3>{right.title}</h3>
          <p>
            {rightWords.map((word, index) => (
              <span key={`${word}-${index}`} className={index < shared ? "is-shared" : "is-diff"}>{word} </span>
            ))}
          </p>
          <dl className="edit-kv">
            <div><dt>Tokens</dt><dd>{right.tokens}</dd></div>
            <div><dt>Relation</dt><dd>{right.kind}</dd></div>
            <div><dt>Runtime</dt><dd>simulated / mock</dd></div>
          </dl>
        </div>
      </div>

      <div className="edit-compare__actions">
        <button className="edit-btn edit-btn--ghost" onClick={() => store.continueFrom(left.id)}>Continue from left</button>
        <button className="edit-btn edit-btn--ghost" onClick={() => store.continueFrom(right.id)}>Continue from right</button>
        <button className="edit-btn edit-btn--primary" onClick={() => store.setView("write")}>Back to manuscript</button>
      </div>
    </div>
  );
}

function MarginPanel() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const parent = parentOf(store.realities, selected);
  const [advanced, setAdvanced] = useState(false);
  return (
    <div className="edit-margin__inner">
      <div className="edit-margin__head">
        <span className="edit-eyebrow">Margin note</span>
        <span className={`edit-seg__tag edit-seg__tag--${selected.state}`}>{stateLabel[selected.state]}</span>
      </div>
      <h2>{selected.title}</h2>
      <p className="edit-margin__note">{selected.note}</p>
      <dl className="edit-kv edit-kv--margin">
        <div><dt>Parent</dt><dd>{parent ? parent.title : "Root"}</dd></div>
        <div><dt>Tokens</dt><dd>{selected.tokens}</dd></div>
        <div><dt>Reality</dt><dd>{selected.shortId}</dd></div>
      </dl>

      <div className="edit-margin__composer">
        <label htmlFor="compose-input">Continue from this passage</label>
        <textarea
          id="compose-input"
          rows={3}
          value={store.draft}
          onChange={(event) => store.setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              store.generate("append");
            }
          }}
          placeholder="Write the next thought…"
        />
        <div className="edit-margin__actions">
          <button className="edit-btn edit-btn--ghost edit-btn--small" onClick={() => store.generate("branch")}>
            <GitBranch size={12} /> Branch
          </button>
          <button className="edit-btn edit-btn--primary edit-btn--small" onClick={() => store.generate("append")} disabled={store.generating}>
            {store.generating ? <Loader2 className="edit-spin" size={12} /> : <ArrowRight size={12} />}
            {store.generating ? "Generating" : "Generate"}
          </button>
        </div>
        <button className="edit-text-btn edit-margin__advanced" onClick={() => setAdvanced((v) => !v)}>
          <SlidersHorizontal size={12} /> {advanced ? "Hide controls" : "Advanced controls"}
        </button>
        {advanced && (
          <div className="edit-margin__controls">
            <label>
              Temperature <span>{store.controls.temperature.toFixed(1)}</span>
              <input type="range" min={0} max={2} step={0.1} value={store.controls.temperature} onChange={(e) => store.setControls({ temperature: Number(e.target.value) })} />
            </label>
            <label>
              Max tokens <span>{store.controls.maxTokens}</span>
              <input type="range" min={8} max={120} step={8} value={store.controls.maxTokens} onChange={(e) => store.setControls({ maxTokens: Number(e.target.value) })} />
            </label>
            <p>Requested values are recorded; applied values come from the runtime.</p>
          </div>
        )}
      </div>

      <div className="edit-margin__links">
        <button onClick={() => store.setView("inspect")}><Info size={12} /> Full provenance</button>
        <button onClick={() => store.setView("map")}><Map size={12} /> Genealogy</button>
        <button onClick={() => store.setView("compare")}><GitCompare size={12} /> Compare</button>
      </div>

      <div className="edit-margin__footer">
        <Library size={12} />
        <span>Exact tokens are immutable. Edits are marked.</span>
      </div>
    </div>
  );
}
