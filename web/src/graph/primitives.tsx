/**
 * Shared drawing primitives for the six renderers.
 *
 * Keeping the *node* drawing shared is deliberate: the brief asks for six visual languages
 * for one graph, not six products. What differs between styles is the field (contours, orbits,
 * rows, flow) and the edge vocabulary; the marker itself keeps the same meaning everywhere —
 * radius and warmth encode measured steering strength, the ring encodes selection, everything
 * else is identity.
 */

import type { Dims, Placed, Positions, TreeNodeIndex } from "./layout";
import { alphaWeight, LABEL_CLEARANCE } from "./layout";
import type { GraphNode } from "../state/realityGraph";

interface NodeMarkerProps {
  node: GraphNode;
  x: number;
  y: number;
  style: string;
  selected: boolean;
  inAncestry: boolean;
  dimmed?: boolean;
  onSelect: (id: string) => void;
  onAddSelect?: (id: string) => void;
  multiSelected?: boolean;
  onHover?: (id: string | null) => void;
  onContextMenu?: (id: string, x: number, y: number) => void;
  /** True when the node's caption hangs below the drawing box and must sit above the marker. */
  flipLabel?: boolean;
  registerRef?: (id: string, el: SVGGElement | null) => void;
}

interface BackdropProps {
  style: string;
  tree: TreeNodeIndex;
  positions: Positions;
  rings?: { depth: number; radius: number }[];
  dims?: Dims;
}

const NODE_BASE_R = 5;

export function NodeMarker({
  node,
  x,
  y,
  style,
  selected,
  inAncestry,
  dimmed = false,
  onSelect,
  onAddSelect,
  multiSelected = false,
  onHover,
  onContextMenu,
  flipLabel = false,
  registerRef,
}: NodeMarkerProps) {
  const weight = alphaWeight(node);
  const radius = NODE_BASE_R + weight * 3.4; // measured steering -> visibly larger
  const isOrigin = !node.parent_ids?.length;
  const active = selected || multiSelected;

  const fill = active
    ? "var(--vermilion)"
    : weight > 0
      ? `rgba(122, 46, 46, ${0.18 + weight * 0.42})`
      : isOrigin
        ? "var(--ember)"
        : "var(--bg-raised)";
  const stroke = active
    ? "var(--vermilion)"
    : inAncestry
      ? "var(--copper)"
      : weight > 0
        ? "var(--vermilion-dim)"
        : "var(--line-strong)";

  const label = node.label?.length > 22 ? `${node.label.slice(0, 22)}…` : node.label;

  // The caption plate is drawn only when something can actually cross the caption: a node on
  // the active ancestry path (edges are warm and bright there) or a dimmed sibling behind the
  // active path. Every other caption sits on empty canvas, and a plate there left a visible
  // darker rectangle around each of four labels — a box the graph did not need.
  const onActivePath = active || inAncestry;

  // Caption rows are derived from one origin instead of being written out per row, because the
  // marker also has to *reserve* this much space (see LABEL_CLEARANCE) and the two numbers
  // drifted apart when captions were split into three lines. `flip` moves the caption above
  // the marker for the single case where there is no box left below it (a one-Reality graph
  // centred in the pane); SELECTED then rides to the right of the label instead of taking a
  // fourth row, which would have needed clearance this variant does not have.
  // Caption rows advance *downward* from `captionBase` in both variants, so the flipped variant
  // has to start high enough above the marker that its last row still clears it: four rows at
  // 10px intervals plus the gap, i.e. radius + 4 + 30 + 4. Measured bug: with starts at
  // radius + 16 the α and SELECTED rows were painted on top of the marker itself.
  const captionBase = flipLabel ? y - radius - 38 : y + radius + 12;
  const hitTop = flipLabel ? captionBase - 8 : y - radius - 4;
  const hitBottom = flipLabel ? y + radius + 4 : y + radius + LABEL_CLEARANCE - 4;

  // A baseplate *under the marker*, one aspect per style, so the node reads as belonging to its
  // idiom rather than as the same dot pasted onto six backdrops. Radius-derived, so a stronger
  // measured steering still shows as a bigger mark.
  //
  // The marker needs it: a caption plate alone left the active red path visibly touching the
  // dot's edge (measured on `organic`, where the root's outgoing edge leaves exactly at the
  // caption), and the contour rings of `topographical` cut straight through the marker.
  const platePad = style === "constellation" ? 12 : 9;

  // An opaque backing plate under the caption. The measured problem it fixes: edges are drawn
  // *behind* the markers, so the active path ran straight down through "ORIGIN" and through the
  // α / state rows of every node it passed, and two faint diagonals crossed the root's caption
  // as well. Text over a 1px line in this palette is unreadable at 8–9px, and a halo would have
  // to be redrawn per style. A plate in the canvas colour is the honest fix: it hides nothing
  // the graph needs, and it makes a caption legible on every style.
  const captionPlate = {
    x: x - 58,
    y: captionBase - 9,
    width: 116,
    height: 42,
  };

  const alphaText =
    weight > 0 && node.details?.masks?.length
      ? `α ${node.details.masks[0].alpha_raw.toFixed(2)}`
      : weight === 0 && node.details
        ? "α 0"
        : "α —";

  return (
    <g
      className="graph-node"
      data-node-id={node.id}
      role="button"
      tabIndex={0}
      aria-label={`Reality ${node.id}, ${node.label}, ${node.relation}, ${node.state}, ${node.gen_tokens} generated tokens${
        node.parent_ids?.length ? `, parent ${node.parent_ids.join(", ")}` : ", root Reality"
      }${
        weight > 0 && node.details?.masks?.length
          ? `, steering alpha ${node.details.masks[0].alpha_raw}`
          : ""
      }`}
      aria-pressed={active}
      // Unselected nodes stay legible: ancestry is emphasised by colour, not by hiding
      // everything else. 0.34 made sibling labels unreadable, which is a data-loss bug, not
      // a focus effect.
      // Nodes own their pointer events so a press on a marker or its label selects it, rather
      // than starting a canvas pan. Text children stay `pointer-events: none`.
      style={{ cursor: "pointer", opacity: dimmed ? 0.62 : 1, pointerEvents: "all" }}
      onClick={(event) => {
        event.stopPropagation();
        if (event.shiftKey && onAddSelect) onAddSelect(node.id);
        else onSelect(node.id);
      }}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (event.shiftKey && onAddSelect) onAddSelect(node.id);
          else onSelect(node.id);
        } else if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
          event.preventDefault();
          const rect = event.currentTarget.getBoundingClientRect();
          onContextMenu?.(node.id, rect.left + rect.width / 2, rect.top + rect.height / 2);
        }
      }}
      onMouseEnter={() => onHover?.(node.id)}
      onMouseLeave={() => onHover?.(null)}
      onContextMenu={(event) => {
        event.preventDefault();
        event.stopPropagation();
        onContextMenu?.(node.id, event.clientX, event.clientY);
      }}
      ref={(el) => registerRef?.(node.id, el)}
    >
      {/* Explicit hit area.
          A marker is a 5px dot; its label sits below it. Without a hit rect the only clickable
          pixels were the dot itself, and a press anywhere on the label fell through to the
          canvas and started a pan. This rect spans the dot and both label lines, so the whole
          marker-plus-caption is one target for both pointer and touch. It is transparent, so
          it never draws. */}
      <rect
        x={x - 56}
        y={hitTop}
        width={112}
        height={hitBottom - hitTop}
        fill="transparent"
        stroke="none"
      />

      {/* Style baseplate, drawn first so the marker, its ring and its halo sit on top. */}
      {style === "architectural" ? (
        <rect
          x={x - radius - platePad - 4}
          y={y - radius - platePad - 4}
          width={(radius + platePad + 4) * 2}
          height={(radius + platePad + 4) * 2}
          fill="var(--bg-inset)"
          pointerEvents="none"
        />
      ) : (
        <circle
          cx={x}
          cy={y}
          r={radius + platePad + (style === "orbital" || style === "topographical" ? 9 : 0)}
          fill="var(--bg-inset)"
          pointerEvents="none"
        />
      )}

      {/* Caption plate: drawn only where a path can cross the caption (see onActivePath). */}
      {onActivePath && (
      <rect
        x={captionPlate.x}
        y={captionPlate.y}
        width={captionPlate.width}
        height={captionPlate.height}
        rx="1"
        /* Canvas colour, not panel colour. The drawing surface is `--bg-inset`; a plate in
           `--bg` was lighter than the canvas and read as a grey box around the caption. In the
           canvas colour the plate is invisible and only does its job — masking the path. */
        fill="var(--bg-inset)"
        /* Opaque on purpose. At 0.92 the residual 8% of the active edge stayed visible as a
           faint column through the middle of the caption, which read as a rendering artefact
           rather than as a path passing behind a label. */
        opacity="1"
        stroke="none"
        pointerEvents="none"
      />
      )}

      {/* halo: only for the selection, so "active" is never ambiguous */}
      {active && (
        <circle
          className="node-halo"
          cx={x}
          cy={y}
          r={radius + 9}
          fill="none"
          stroke="var(--vermilion)"
          strokeOpacity="0.45"
          strokeWidth="1"
        />
      )}

      {/* orbital style draws the reference ring; others get a square for hierarchy */}
      {/* Orbital: a dashed orbit arc, distinct from the solid selection halo above. Both are
          circles, so a second solid ring only made the marker look double-selected. */}
      {style === "orbital" && (
        <circle
          cx={x}
          cy={y}
          r={radius + 9}
          fill="none"
          stroke="var(--line-strong)"
          strokeOpacity="0.75"
          strokeDasharray="2 4"
        />
      )}

      {/* Topographical: two nested depression contours, drawn around the marker rather than only
          in the Backdrop, so each Reality carries its own elevation reading. */}
      {style === "topographical" && (
        <g fill="none" stroke="var(--copper-dim)" strokeOpacity="0.7">
          <ellipse cx={x} cy={y} rx={radius + 11} ry={(radius + 11) * 0.68} />
          <ellipse cx={x} cy={y} rx={radius + 18} ry={(radius + 18) * 0.68} strokeOpacity="0.42" />
        </g>
      )}

      {/* Constellation: a four-point cross at the marker, the way a star is plotted — the
          marker is the plotted point, not a decorated dot. */}
      {style === "constellation" && (
        <g stroke="var(--copper)" strokeOpacity="0.55" strokeWidth="0.8">
          <path d={`M ${x - radius - 7} ${y} H ${x + radius + 7}`} />
          <path d={`M ${x} ${y - radius - 7} V ${y + radius + 7}`} />
        </g>
      )}
      {style === "architectural" && (
        <rect
          x={x - radius - 6}
          y={y - radius - 6}
          width={(radius + 6) * 2}
          height={(radius + 6) * 2}
          fill="none"
          stroke={active ? "var(--vermilion)" : "var(--line-strong)"}
          strokeOpacity={active ? 0.9 : 0.55}
        />
      )}

      <circle
        className="node-body"
        cx={x}
        cy={y}
        r={radius}
        fill={fill}
        stroke={stroke}
        strokeWidth={active ? 1.7 : 1.1}
      />

      {/* Labels sit *below* the marker and are centred on it. The first version put them to
          the right, where a neighbour's marker landed on top of them; below-centre keeps the
          label inside its own slot, so horizontal spacing alone prevents collisions. */}
      <text
        x={x}
        y={captionBase}
        textAnchor="middle"
        className="mono"
        style={{
          fill: active ? "var(--vermilion)" : inAncestry ? "var(--text-muted)" : "var(--text-faint)",
          // 10px: the caption is the one place a reader reads *words* off the canvas, so it sits
          // deliberately above the 8.5px chrome floor. The two rows below it are metadata.
          fontSize: 10,
          pointerEvents: "none",
          letterSpacing: "0.09em",
        }}
      >
        {/* No pictographic state glyph: ⏸ rendered as a tofu box in the mono stack. The
            state is spelled out on the second line instead. */}
        {node.relation === "root" ? "ORIGIN" : node.relation.toUpperCase()}
      </text>
      {/* Second and third rows are split rather than joined with "·": in a narrow Explore
          column the single combined line ran wider than its slot and collided with the
          neighbouring label. Two short rows never do. */}
      <text
        x={x}
        y={captionBase + 10}
        textAnchor="middle"
        className="mono"
        /* 9px, up from 8.5. Graph metadata is read against a moving canvas, so it gets the
           label step rather than the chrome floor. */
        style={{ fill: "var(--text-muted)", fontSize: 9, pointerEvents: "none" }}
      >
        {alphaText} · {node.gen_tokens} tok
      </text>
      <text
        x={x}
        y={captionBase + 20}
        textAnchor="middle"
        className="mono"
        /* `--text-faint` at 9px. It was `--text-ghost` at 8px: two steps below the surrounding
           metadata, which measured at ~2.4:1 on the canvas — below every text contrast minimum
           and the reason the node state row looked like a rendering artefact. */
        style={{ fill: "var(--text-faint)", fontSize: 9, pointerEvents: "none" }}
      >
        {node.state}
      </text>
    </g>
  );
}

/** Faint background field per style. Purely structural: encodes no data. */
export function Backdrop({
  style,
  tree,
  positions,
  rings = [],
  dims = { w: 1000, h: 620 },
}: BackdropProps) {
  const ORIGIN_X = dims.w / 2;
  const ORIGIN_Y = dims.h / 2;
  switch (style) {
    case "topographical":
      // Nested contours *per node*: each Reality sits inside the band belonging to its own
      // depth, so the rings communicate ancestry rather than decorating the field. The first
      // version drew nine global ellipses that had no relationship to the nodes at all —
      // exactly the "decorative graph with no relationship to actual data" the brief forbids.
      return (
        <g fill="none" stroke="var(--copper-dim)" strokeWidth="1">
          {/* One band per depth that has nodes, drawn immediately above that depth's row and
              labelled with the depth it is. The label is real data (generation index), not
              ornament: it is what makes "nested contours" mean something a reader can check
              against the explorer. No band is drawn for a generation that does not exist. */}
          {(() => {
            const bands = new Map<number, number>();
            positions.forEach((pos: Placed) => {
              if (!bands.has(pos.depth)) bands.set(pos.depth, pos.y);
            });
            return [...bands.entries()]
              .sort((a, b) => a[0] - b[0])
              .map(([depth, y]) => {
                const top = Math.max(12, y - 40);
                return (
                  <g key={`band-${depth}`}>
                    <path
                      d={`M 16 ${top} H ${dims.w - 16}`}
                      stroke="var(--copper-dim)"
                      strokeOpacity="0.2"
                      strokeDasharray="1 6"
                    />
                    <text
                      x="16"
                      y={top - 6}
                      className="mono"
                      style={{
                        fill: "var(--text-faint)",
                        fontSize: 9,
                        letterSpacing: "0.14em",
                        stroke: "none",
                      }}
                    >
                      {`DEPTH ${depth}`}
                    </text>
                  </g>
                );
              });
          })()}
          {[...positions.entries()].map(([id, pos]: [string, Placed]) => {
            const depth = pos.depth || 0;
            const base = pos.contourR || 34 + depth * 46;
            // Contours are strongest where the ancestry is closest, which is the only ordering
            // they encode. Opacity was 0.26 - depth*0.04, i.e. ~0.22 on screen — under the
            // visibility floor on this background, so the style read as a plain node-and-line
            // chart rather than as contour bands.
            return (
              <g key={`contour-${id}`} opacity={Math.max(0.16, 0.44 - depth * 0.07)}>
                {[1, 0.72, 0.44].map((scale, i) => (
                  <ellipse
                    key={i}
                    cx={pos.x}
                    cy={pos.y}
                    rx={base * scale}
                    ry={base * scale * 0.46}
                    transform={`rotate(-8 ${pos.x} ${pos.y})`}
                  />
                ))}
              </g>
            );
          })}
        </g>
      );
    case "orbital":
      // Exactly one ring per real depth that has nodes on it. No ring is drawn for a
      // generation that does not exist.
      return (
        <g fill="none" stroke="var(--copper-dim)" opacity="0.26">
          {rings.map((ring) => (
            <ellipse
              key={ring.depth}
              cx={ORIGIN_X}
              cy={ORIGIN_Y}
              rx={ring.radius * 1.45}
              ry={ring.radius * 0.86}
              strokeDasharray="2 6"
            />
          ))}
        </g>
      );
    case "architectural":
      return (
        <g stroke="var(--line)" strokeOpacity="0.7" fill="none">
          {Array.from({ length: Math.max(2, tree.maxDepth + 1) }, (_, i) => {
            const rows = Math.max(1, tree.maxDepth + 1);
            const y = rows > 1 ? 78 + ((dims.h - 156) / (rows - 1)) * i : ORIGIN_Y;
            return <path key={i} d={`M 40 ${y} H ${dims.w - 40}`} strokeDasharray="1 9" />;
          })}
        </g>
      );
    case "constellation":
      // No backdrop.
      //
      // This style used to draw 56 fixed pseudo-random dots as "star field texture". They were
      // decorative in exactly the way the brief forbids: at this size a dot in the field and a
      // Reality marker differ only in scale, so the field implied unexplored nodes that do not
      // exist. Measured against the first screenshot: the frame held 56 unexplained points for
      // 4 real ones. The style is carried by the point field layout and the straight recorded
      // edges alone, which is what it claims to encode.
      return null;
    case "fluid":
      // No backdrop, for the same reason as constellation: four sine-shaped strokes crossed the
      // pane with no relationship to any trajectory. Fluid's claim — "trajectories are drawn as
      // continuous paths from the root" — is carried by the edges themselves (see `edgePath`),
      // so adding unrelated stream lines made the claim false rather than clearer.
      return null;
    case "organic":
    default:
      // Organic draws no guide at all. It used to draw a dashed vertical axis through the
      // origin, but the origin marker sits *on* that axis, so the line read as a stray stroke
      // leaving the node. An axis implies a measured coordinate system this style does not use.
      return null;
  }
}
