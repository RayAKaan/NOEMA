import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Check,
  Command,
  Copy,
  Crosshair,
  FileText,
  GitBranch,
  GitCompare,
  Layers,
  Loader2,
  Map as MapIcon,
  Minus,
  PenLine,
  Plus,
  ScanSearch,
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
import "./spatial.css";

const nav: { id: ViewName; label: string; icon: typeof PenLine }[] = [
  { id: "write", label: "Write", icon: PenLine },
  { id: "map", label: "Map", icon: MapIcon },
  { id: "inspect", label: "Inspect", icon: ScanSearch },
  { id: "compare", label: "Compare", icon: GitCompare },
];

const stateLabel: Record<RuntimeState, string> = {
  real: "Real",
  simulated: "Simulated",
  edited: "Edited",
  refused: "Refused",
};

type Position = { x: number; y: number; depth: number };

function layout(realities: Reality[]) {
  const roots = realities.filter((r) => !r.parentId);
  const positions = new Map<string, Position>();
  let leaf = 0;
  const gap = 168;

  const place = (reality: Reality, depth: number): number => {
    const children = childrenOf(realities, reality.id);
    let x: number;
    if (children.length === 0) {
      x = leaf * gap;
      leaf += 1;
    } else {
      const xs = children.map((child) => place(child, depth + 1));
      x = (xs[0] + xs[xs.length - 1]) / 2;
    }
    positions.set(reality.id, { x, y: depth * 156, depth });
    return x;
  };

  roots.forEach((root) => place(root, 0));
  const xs = Array.from(positions.values()).map((p) => p.x);
  const min = Math.min(...xs);
  const max = Math.max(...xs);
  const span = Math.max(1, max - min);
  const nodes = realities.map((reality) => {
    const position = positions.get(reality.id)!;
    return {
      reality,
      x: 80 + ((position.x - min) / span) * 840,
      y: 54 + position.y,
      depth: position.depth,
    };
  });
  return { nodes, width: 1000, height: Math.max(520, 54 + (Math.max(...Array.from(positions.values()).map((p) => p.depth)) + 1) * 156) };
}

export function SpatialApp({ onExit }: { onExit: () => void }) {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const [zoom, setZoom] = useState(1);

  useEffect(() => {
    if (store.view === "write") store.setView("map");
  }, []);

  const activePath = useMemo(() => new Set(lineage(store.realities, selected.id).map((r) => r.id)), [store.realities, selected.id]);
  const { nodes, width, height } = useMemo(() => layout(store.realities), [store.realities]);
  const byId = useMemo(() => new Map(nodes.map((node) => [node.reality.id, node])), [nodes]);

  return (
    <div className="spat">
      <header className="spat-top">
        <button className="spat-mark" onClick={onExit} title="Back to direction chooser">
          N
        </button>
        <div className="spat-top__title">
          <span>NOEMA / map</span>
          <strong>{store.title}</strong>
        </div>
        <div className="spat-top__center">
          <span className="spat-lens">
            <Layers size={13} /> Thread lens
          </span>
          <span className="spat-sim">
            <span className="spat-sim__dot" /> Simulated
          </span>
        </div>
        <div className="spat-top__actions">
          <button className="spat-icon" aria-label="Search reality">
            <Search size={16} />
          </button>
          <button className="spat-icon" aria-label="Settings">
            <Settings size={16} />
          </button>
          <button className="spat-command">
            <Command size={13} /> K
          </button>
        </div>
      </header>

      <aside className="spat-rail" aria-label="Spatial navigation">
        {nav.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              className={`spat-rail__item ${store.view === item.id ? "is-active" : ""}`}
              onClick={() => store.setView(item.id)}
              aria-current={store.view === item.id ? "page" : undefined}
              title={item.label}
            >
              <Icon size={18} strokeWidth={1.6} />
              <span>{item.label}</span>
            </button>
          );
        })}
        <div className="spat-rail__bottom">
          <button className="spat-rail__item" onClick={store.reset} title="Reset sample">
            <FileText size={18} strokeWidth={1.6} />
            <span>Reset</span>
          </button>
        </div>
      </aside>

      <main className="spat-canvas" aria-label="Lineage canvas">
        {store.view === "write" && <ReadingPanel />}
        <div className="spat-viewport">
          <svg
            className="spat-svg"
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio="xMidYMin meet"
            aria-label="Lineage graph"
            style={{ transform: `scale(${zoom})`, transformOrigin: "50% 0%" }}
          >
            <defs>
              <pattern id="spat-grid" width="40" height="40" patternUnits="userSpaceOnUse">
                <path d="M 40 0 L 0 0 0 40" fill="none" stroke="rgba(232,240,238,0.055)" strokeWidth="1" />
              </pattern>
            </defs>
            <rect width={width} height={height} fill="url(#spat-grid)" />
            {nodes.map((node) => {
              if (!node.reality.parentId) return null;
              const parent = byId.get(node.reality.parentId);
              if (!parent) return null;
              const active = activePath.has(node.reality.id) && activePath.has(parent.reality.id);
              const midY = parent.y + (node.y - parent.y) / 2;
              const d = `M ${parent.x} ${parent.y + 66} C ${parent.x} ${midY}, ${node.x} ${midY}, ${node.x} ${node.y}`;
              return (
                <path
                  key={`edge-${node.reality.id}`}
                  d={d}
                  fill="none"
                  stroke={active ? "#4fd1b5" : "#2a3637"}
                  strokeWidth={active ? 2 : 1.2}
                  strokeDasharray={node.reality.kind === "branch" && !active ? "4 5" : undefined}
                  opacity={active ? 0.95 : 0.7}
                />
              );
            })}
            {store.view === "compare" && store.compareLeft !== store.compareRight && (() => {
              const a = byId.get(store.compareLeft);
              const b = byId.get(store.compareRight);
              if (!a || !b) return null;
              return (
                <path
                  d={`M ${a.x} ${a.y + 30} C ${(a.x + b.x) / 2} ${a.y - 30}, ${(a.x + b.x) / 2} ${b.y - 30}, ${b.x} ${b.y + 30}`}
                  fill="none"
                  stroke="#f2c14e"
                  strokeWidth="1.5"
                  strokeDasharray="6 5"
                  opacity="0.9"
                />
              );
            })()}
          </svg>

          <div className="spat-nodes" style={{ transform: `scale(${zoom})`, transformOrigin: "50% 0%" }}>
            {nodes.map((node) => {
              const isSelected = node.reality.id === selected.id;
              const isCompared = node.reality.id === store.compareLeft || node.reality.id === store.compareRight;
              return (
                <button
                  key={node.reality.id}
                  className={`spat-node ${isSelected ? "is-selected" : ""} ${isCompared ? "is-compared" : ""} spat-node--${node.reality.state}`}
                  style={{
                    left: `${(node.x / width) * 100}%`,
                    top: `${node.y}px`,
                  }}
                  onClick={() => store.selectReality(node.reality.id)}
                  aria-pressed={isSelected}
                >
                  <span className="spat-node__title">{node.reality.title}</span>
                  <span className="spat-node__meta">
                    {node.reality.shortId} · {node.reality.tokens} tok
                  </span>
                  <span className={`spat-node__state spat-node__state--${node.reality.state}`}>
                    {stateLabel[node.reality.state]}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="spat-controls" aria-label="Canvas controls">
          <button onClick={() => setZoom((z) => Math.min(1.6, z + 0.15))} aria-label="Zoom in">
            <Plus size={15} />
          </button>
          <button onClick={() => setZoom((z) => Math.max(0.7, z - 0.15))} aria-label="Zoom out">
            <Minus size={15} />
          </button>
          <button onClick={() => setZoom(1)} aria-label="Focus active path">
            <Crosshair size={15} />
          </button>
          <span>{Math.round(zoom * 100)}%</span>
        </div>

        <div className="spat-legend">
          <span><i className="spat-legend__line is-active" /> active path</span>
          <span><i className="spat-legend__line" /> branch</span>
          <span><i className="spat-legend__node is-sim" /> simulated</span>
          <span><i className="spat-legend__node is-real" /> real</span>
        </div>

        {store.view === "inspect" && <FloatingInspector />}
        {store.view === "compare" && <ComparePanel />}
      </main>

      <ComposerDock />
    </div>
  );
}

function ReadingPanel() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  return (
    <aside className="spat-reading" aria-label="Manuscript">
      <div className="spat-reading__head">
        <span className="spat-eyebrow">Manuscript</span>
        <h1>{store.title}</h1>
        <p>Read here; act on the map. The selected node is the parent for the next continuation.</p>
      </div>
      <div className="spat-reading__segments">
        {store.segments.map((segment) => {
          const reality = store.realities.find((r) => r.id === segment.realityId);
          if (!reality) return null;
          return (
            <article
              key={segment.id}
              className={`spat-seg ${reality.id === selected.id ? "is-selected" : ""}`}
              onClick={() => store.selectReality(reality.id)}
            >
              <div className="spat-seg__meta">
                <span>{segment.kind === "user" ? "Written" : segment.kind === "edited" ? "Edited" : "Generated"}</span>
                <span>{reality.shortId}</span>
              </div>
              <p>{segment.text}</p>
            </article>
          );
        })}
      </div>
      <button className="spat-reading__action" onClick={() => store.setView("map")}>
        Open full map <ArrowRight size={14} />
      </button>
    </aside>
  );
}

function ComposerDock() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const [advanced, setAdvanced] = useState(false);
  return (
    <div className="spat-dock">
      <div className="spat-dock__parent">
        <span className="spat-eyebrow">Parent</span>
        <strong>{selected.title}</strong>
        <span>{selected.shortId}</span>
      </div>
      <div className="spat-dock__input">
        <textarea
          id="compose-input"
          rows={1}
          value={store.draft}
          onChange={(event) => store.setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              store.generate("append");
            }
          }}
          placeholder="Continue from the selected node…"
        />
        <div className="spat-dock__bar">
          <button className="spat-mini" onClick={() => setAdvanced((v) => !v)} aria-expanded={advanced}>
            <SlidersHorizontal size={13} /> {advanced ? "Hide controls" : "Controls"}
          </button>
          <span className="spat-dock__hint">Enter generates · Shift+Enter newline</span>
          <div className="spat-dock__actions">
            <button className="spat-btn spat-btn--ghost" onClick={() => store.generate("branch")}>
              <GitBranch size={14} /> Branch
            </button>
            <button className="spat-btn spat-btn--primary" onClick={() => store.generate("append")} disabled={store.generating}>
              {store.generating ? <Loader2 className="spat-spin" size={14} /> : <ArrowRight size={14} />}
              {store.generating ? "Generating" : "Generate"}
            </button>
          </div>
        </div>
        {advanced && (
          <div className="spat-dock__advanced">
            <label>
              Temperature <input type="range" min={0} max={2} step={0.1} value={store.controls.temperature} onChange={(e) => store.setControls({ temperature: Number(e.target.value) })} />
              <span>{store.controls.temperature.toFixed(1)}</span>
            </label>
            <label>
              Max tokens <input type="range" min={8} max={120} step={8} value={store.controls.maxTokens} onChange={(e) => store.setControls({ maxTokens: Number(e.target.value) })} />
              <span>{store.controls.maxTokens}</span>
            </label>
            <span className="spat-dock__note">Values are recorded in provenance when sent.</span>
          </div>
        )}
      </div>
    </div>
  );
}

function FloatingInspector() {
  const store = useStore();
  const selected = store.realities.find((r) => r.id === store.selectedRealityId) ?? store.realities[0];
  const parent = parentOf(store.realities, selected);
  const path = lineage(store.realities, selected.id);
  const [copied, setCopied] = useState(false);
  return (
    <aside className="spat-inspector" aria-label="Inspector">
      <div className="spat-inspector__head">
        <div>
          <span className="spat-eyebrow">Selected node</span>
          <h2>{selected.title}</h2>
        </div>
        <span className={`spat-pill spat-pill--${selected.state}`}>{stateLabel[selected.state]}</span>
      </div>
      <p className="spat-inspector__note">{selected.note}</p>
      <div className="spat-kv">
        <div><span>ID</span><strong>{selected.id}</strong></div>
        <div><span>Parent</span><strong>{parent ? parent.title : "Root"}</strong></div>
        <div><span>Kind</span><strong>{selected.kind}</strong></div>
        <div><span>Tokens</span><strong>{selected.tokens}</strong></div>
        <div><span>Children</span><strong>{childrenOf(store.realities, selected.id).length}</strong></div>
      </div>
      <div className="spat-path">
        <span className="spat-eyebrow">Active path</span>
        {path.map((item) => (
          <span key={item.id} className="spat-path__step">{item.title}</span>
        ))}
      </div>
      <div className="spat-inspector__actions">
        <button className="spat-btn spat-btn--ghost" onClick={() => store.continueFrom(selected.id)}>
          Continue from here <ArrowRight size={13} />
        </button>
        <button
          className="spat-btn spat-btn--ghost"
          onClick={() => {
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1200);
          }}
        >
          {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? "Copied" : "Copy record"}
        </button>
        {childrenOf(store.realities, selected.id).length > 0 && (
          <button
            className="spat-btn spat-btn--ghost"
            onClick={() => {
              const children = childrenOf(store.realities, selected.id);
              store.compare(selected.id, children[0].id);
            }}
          >
            Compare with branch
          </button>
        )}
      </div>
      <details className="spat-details">
        <summary>Runtime & tokens</summary>
        <div className="spat-kv">
          <div><span>Runtime</span><strong>simulated / mock</strong></div>
          <div><span>Tokenizer</span><strong>not loaded</strong></div>
          <div><span>Checkpoint</span><strong>not written</strong></div>
          <div><span>Exact</span><strong>{selected.state === "edited" ? "No · edited" : "Yes"}</strong></div>
        </div>
      </details>
    </aside>
  );
}

function ComparePanel() {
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
    <aside className="spat-compare" aria-label="Comparison">
      <div className="spat-inspector__head">
        <div>
          <span className="spat-eyebrow">Compare</span>
          <h2>Difference first</h2>
        </div>
        <button className="spat-icon" onClick={() => store.setView("map")} aria-label="Close comparison">
          <X size={16} />
        </button>
      </div>
      <div className="spat-compare__pickers">
        <select value={left.id} onChange={(e) => store.setCompare(e.target.value, right.id)} aria-label="Left reality">
          {store.realities.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
        </select>
        <span>vs</span>
        <select value={right.id} onChange={(e) => store.setCompare(left.id, e.target.value)} aria-label="Right reality">
          {store.realities.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
        </select>
      </div>
      <div className="spat-compare__summary">
        <span><b>{shared}</b> shared tokens</span>
        <span><b>{left.text === right.text ? "same" : "different"}</b> output</span>
        <span><b>{left.parentId === right.parentId ? "same" : "different"}</b> parent</span>
      </div>
      <div className="spat-compare__cols">
        <div>
          <strong>{left.title}</strong>
          <p>
            {leftWords.map((word, index) => (
              <span key={`${word}-${index}`} className={index < shared ? "is-shared" : "is-diff"}>{word} </span>
            ))}
          </p>
        </div>
        <div>
          <strong>{right.title}</strong>
          <p>
            {rightWords.map((word, index) => (
              <span key={`${word}-${index}`} className={index < shared ? "is-shared" : "is-diff"}>{word} </span>
            ))}
          </p>
        </div>
      </div>
      <div className="spat-compare__actions">
        <button className="spat-btn spat-btn--ghost" onClick={() => store.continueFrom(left.id)}>Continue left</button>
        <button className="spat-btn spat-btn--ghost" onClick={() => store.continueFrom(right.id)}>Continue right</button>
      </div>
    </aside>
  );
}


