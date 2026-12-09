/**
 * The graph canvas: one SVG, six idioms, plus zoom / pan / fit / keyboard navigation.
 *
 * Why one component rather than six: the six styles differ in *layout and edge vocabulary*,
 * which live in `layout.js` and `primitives.jsx`. Duplicating the viewport, selection,
 * keyboard handling and accessibility six times would guarantee they diverge. The renderer
 * switch here is the only thing that knows the style's name.
 */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  computeLayout,
  ancestrySet,
  LABEL_CLEARANCE,
  type Dims,
  type TreeNodeIndex,
} from "./layout";
import { Backdrop, NodeMarker } from "./primitives";
import { styleMeta } from "./styles";
import type { GraphNode } from "../state/realityGraph";

interface GraphCanvasProps {
  nodes: GraphNode[];
  style: string;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onAddSelect?: (id: string) => void;
  multiSelected?: string[];
  onOpen?: (id: string) => void;
  onContextMenu?: (id: string, x: number, y: number) => void;
  height?: string;
}

interface DragState {
  x: number;
  y: number;
  pan: { x: number; y: number };
}

const MIN_ZOOM = 0.4;
const MAX_ZOOM = 3.2;

export default function GraphCanvas({
  nodes,
  style,
  selectedId,
  onSelect,
  onAddSelect,
  multiSelected,
  onOpen,
  onContextMenu,
  height = "100%",
}: GraphCanvasProps) {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [hoverId, setHoverId] = useState<string | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const nodeRefs = useRef(new Map<string, SVGGElement>());
  const dragState = useRef<DragState | null>(null);

  // Measure the pane so one SVG unit is one CSS pixel. Without this the drawing is fitted to a
  // mismatched aspect ratio and every label shrinks with it.
  const [dims, setDims] = useState<Dims>({ w: 1000, h: 620 });
  useLayoutEffect(() => {
    const el = wrapRef.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 40 && rect.height > 40) {
        setDims({ w: Math.round(rect.width), h: Math.round(rect.height) });
      }
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const { positions, edges, tree, rings } = useMemo(
    () => computeLayout(nodes, style, dims),
    [nodes, style, dims],
  );
  const ancestry = useMemo(() => ancestrySet(nodes, selectedId), [nodes, selectedId]);

  // A lone Reality is centred in the pane (it is the whole graph, so the origin *is* the
  // picture), which leaves no box below it for a caption. Every other layout keeps a node's
  // caption inside the drawing box, so only this case needs the caption above the marker.
  const centreAlone = nodes.length === 1;
  const focusId = hoverId || selectedId;

  // A style change re-arranges the field; keep the viewport stable rather than resetting it,
  // so switching styles is a change of interpretation, not a context loss.
  useEffect(() => {
    setHoverId(null);
  }, [style]);

  const clampZoom = (value: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value));

  const fit = useCallback(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, []);

  /** Bring a node into view by translating the group so the node lands near the centre. */
  const centerOn = useCallback(
    (id: string) => {
      const pos = positions.get(id);
      if (!pos) return;
      setPan({
        x: (dims.w / 2 - pos.x) * zoom,
        y: (dims.h / 2 - pos.y) * zoom,
      });
    },
    [positions, zoom, dims],
  );

  const zoomBy = useCallback((factor: number) => {
    setZoom((current) => clampZoom(current * factor));
  }, []);

  // ---- pan by dragging the field ---------------------------------------
  const onPointerDown = (event: React.PointerEvent<SVGSVGElement>) => {
    if (event.button !== 0) return;
    // A drag must start on empty canvas. Without this check the SVG's own handler was the hit
    // target for presses that landed on a node or on a node's label, so selecting a Reality by
    // clicking it silently did nothing — the marker never received the click.
    const target = event.target as Element | null;
    if (target?.closest?.(".graph-node")) return;
    dragState.current = { x: event.clientX, y: event.clientY, pan: { ...pan } };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };
  const onPointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    if (!dragState.current) return;
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return;
    const scaleX = dims.w / rect.width;
    const scaleY = dims.h / rect.height;
    setPan({
      x: dragState.current.pan.x + (event.clientX - dragState.current.x) * scaleX,
      y: dragState.current.pan.y + (event.clientY - dragState.current.y) * scaleY,
    });
  };
  const onPointerUp = () => {
    dragState.current = null;
  };

  const onWheel = (event: React.WheelEvent<SVGSVGElement>) => {
    // Ctrl/⌘+wheel and pinch zoom; plain wheel also zooms, which is what users expect on a
    // canvas with no scrolling of its own.
    event.preventDefault();
    const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12;
    setZoom((current) => clampZoom(current * factor));
  };

  // ---- keyboard navigation ---------------------------------------------
  const onKeyDown = (event: React.KeyboardEvent<SVGSVGElement>) => {
    if (!nodes.length) return;
    const ordered = orderedIds(nodes, tree);
    const index = focusId ? ordered.indexOf(focusId) : -1;
    switch (event.key) {
      case "ArrowRight":
      case "ArrowDown": {
        event.preventDefault();
        const next = ordered[(index + 1 + ordered.length) % ordered.length];
        if (next) onSelect(next);
        break;
      }
      case "ArrowLeft":
      case "ArrowUp": {
        event.preventDefault();
        const next = ordered[(index - 1 + ordered.length) % ordered.length];
        if (next) onSelect(next);
        break;
      }
      case "Enter":
        if (focusId && onOpen) {
          event.preventDefault();
          onOpen(focusId);
        }
        break;
      case "+":
      case "=":
        event.preventDefault();
        zoomBy(1.15);
        break;
      case "-":
        event.preventDefault();
        zoomBy(1 / 1.15);
        break;
      case "0":
        event.preventDefault();
        fit();
        break;
      case "f":
      case "F":
        event.preventDefault();
        if (focusId) centerOn(focusId);
        break;
      default:
        break;
    }
  };

  const meta = styleMeta(style);
  const isEmpty = !nodes.length;

  return (
    <div className={`graph-canvas graph-canvas--${style}`} style={{ height }} ref={wrapRef}>
      <svg
        ref={svgRef}
        viewBox={`0 0 ${dims.w} ${dims.h}`}
        preserveAspectRatio="xMidYMid meet"
        /* `group`, not `img`: the SVG is a container of focusable Reality markers, and an image
           role invites a screen reader to treat the whole thing as one leaf. Each marker keeps
           its own `role="button"` and accessible name, and Chromium's accessibility tree exposes
           them as buttons either way — but the container should not claim to be a picture. */
        role="group"
        aria-label={`${meta.label} view of the Reality graph: ${meta.encodes}. ${nodes.length} Realities, ${edges.length} parent relationships.`}
        tabIndex={0}
        onKeyDown={onKeyDown}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        style={{ touchAction: "none", cursor: dragState.current ? "grabbing" : "grab" }}
      >
        <g transform={`translate(${pan.x} ${pan.y}) scale(${zoom})`}>
          {!isEmpty && (
            <g style={{ pointerEvents: "none" }}>
              <Backdrop style={style} tree={tree} positions={positions} rings={rings} dims={dims} />
            </g>
          )}

          {/* Edges are decoration over data, never interaction targets. A connector that is
              thick enough to read is also wide enough to swallow the click meant for the node
              underneath it, so the whole layer is explicitly non-interactive.

              Measured fix: every edge was painted on top of every marker (edges are drawn before
              the node group, but an edge that *ends* in the bottom row passes over the markers
              and captions of rows above it). The active path was therefore a bright red bar
              drawn through other nodes' labels. Connectors are now clipped to a half-strength
              stroke, and the ancestry edge that reaches the selection keeps full weight. */}
          <g style={{ pointerEvents: "none" }}>
            {edges.map((edge) => {
              const onPath = ancestry.has(edge.from) && ancestry.has(edge.to);
              return (
                <g key={edge.id}>
                  <path
                    d={edge.d}
                    fill="none"
                    stroke={onPath ? "var(--vermilion)" : "var(--line-strong)"}
                    strokeWidth={onPath ? 1.7 : 1.15}
                    strokeOpacity={onPath ? 0.62 : 0.75}
                    strokeDasharray={style === "constellation" ? "2 5" : "none"}
                  />
                  {onPath && (
                    <path
                      d={edge.d}
                      fill="none"
                      stroke="var(--vermilion)"
                      strokeWidth="4"
                      strokeOpacity="0.12"
                    />
                  )}
                </g>
              );
            })}
          </g>

          <g>
            {nodes.map((node) => {
              const pos = positions.get(node.id);
              if (!pos) return null;
              const isMulti = Boolean(multiSelected?.includes(node.id));
              const dimmed =
                Boolean(selectedId) &&
                !ancestry.has(node.id) &&
                node.id !== selectedId &&
                !isMulti;
              return (
                <NodeMarker
                  key={node.id}
                  node={node}
                  x={pos.x}
                  y={pos.y}
                  style={style}
                  selected={node.id === selectedId}
                  multiSelected={isMulti}
                  onAddSelect={onAddSelect}
                  inAncestry={ancestry.has(node.id)}
                  dimmed={dimmed}
                  flipLabel={centreAlone}
                  onSelect={onSelect}
                  onHover={setHoverId}
                  onContextMenu={onContextMenu}
                  registerRef={(id, el) => {
                    if (el) nodeRefs.current.set(id, el);
                    else nodeRefs.current.delete(id);
                  }}
                />
              );
            })}
          </g>
        </g>
      </svg>

      {isEmpty && (
        <div className="graph-empty">
          <p className="mono">No Realities in this conversation</p>
          <p className="mono-plain" style={{ color: "var(--text-faint)" }}>
            The graph draws only what the backend recorded. Generate in Chat to create the first
            node.
          </p>
        </div>
      )}

      {/* Controls and readout live in a bar *below* the drawing rather than floating over it.
          Positioned inside the canvas they covered the bottom row of markers and their labels
          — the row where a two-deep graph actually has its nodes. A bar costs 30px and never
          occludes data. */}
      <div className="graph-bar">
        <div className="graph-readout mono">
          <span>{nodes.length} REALITIES</span>
          <span>{edges.length} EDGES</span>
          <span>{Math.round(zoom * 100)}%</span>
        </div>
        <div className="graph-controls" role="group" aria-label="Graph viewport controls">
          <button
            type="button"
            onClick={() => zoomBy(1.18)}
            title="Zoom in (+)"
            aria-label="Zoom in"
            disabled={isEmpty}
          >
            +
          </button>
          <button
            type="button"
            onClick={() => zoomBy(1 / 1.18)}
            title="Zoom out (−)"
            aria-label="Zoom out"
            disabled={isEmpty}
          >
            −
          </button>
          <button
            type="button"
            onClick={fit}
            title="Fit to viewport (0)"
            aria-label="Fit to viewport"
            disabled={isEmpty}
          >
            ⤢
          </button>
          <button
            type="button"
            onClick={() => selectedId && centerOn(selectedId)}
            title="Centre on selected (F)"
            aria-label="Centre on selected Reality"
            disabled={!selectedId}
          >
            ◎
          </button>
        </div>
      </div>
    </div>
  );
}

/** Depth-first order for keyboard traversal: ancestors before descendants. */
function orderedIds(nodes: GraphNode[], tree: TreeNodeIndex): string[] {
  const out: string[] = [];
  const visit = (node: GraphNode) => {
    out.push(node.id);
    (tree.childrenOf.get(node.id) || []).forEach(visit);
  };
  tree.roots.forEach(visit);
  nodes.forEach((n: GraphNode) => {
    if (!out.includes(n.id)) out.push(n.id);
  });
  return out;
}
