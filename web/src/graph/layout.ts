/**
 * Layout engine: one Reality graph in, six arrangements out.
 *
 * The contract this file exists to enforce is the brief's graph rule — *the layout may change,
 * the data must not*. Every function here takes the same `GraphNode[]` and returns positions
 * and paths derived only from real parent edges and real depth. Nothing is invented: there are
 * no placeholder branches, no attractor points, no "unexplored" decoration.
 *
 * Design notes:
 *
 * * **Deterministic.** No `Math.random()`: a node's position is a pure function of the graph,
 *   so re-rendering (or switching styles and back) never shuffles the picture under the user.
 *   Organic-looking irregularity comes from a hash of the id, which is stable across renders.
 * * **Depth is real.** Each style decides how to *express* depth; none of them fakes it. Where
 *   a style claims a geometric meaning in `styles.js` (orbital: "distance from the centre is
 *   depth"), the maths below is what makes that claim true.
 * * **Degenerate cases are explicit.** One Reality draws as one node at the origin, centred.
 *   An empty graph returns empty arrays and the caller renders an empty state, never a
 *   decorative graph.
 */

import { computeDepths } from "../state/realityGraph";
import type { GraphNode } from "../state/realityGraph";

//: Fallback drawing box. The canvas measures itself and passes real dimensions, so one SVG
//: unit is one CSS pixel and label sizes are truthful instead of being scaled by an
//: aspect-ratio fit. Measured problem this fixes: a 1000x620 viewBox inside a 780x680 pane is
//: letterboxed to 484px tall, so nodes drew at ~60% scale with ~200px of dead space.
export const VIEW_W = 1000;
export const VIEW_H = 620;
export const DEFAULT_DIMS = { w: VIEW_W, h: VIEW_H };

/**
 * Vertical clearance a marker needs below its centre so its three label rows are not clipped
 * by the canvas edge: marker radius + label rows + the "SELECTED" row. Every depth-layout
 * subtracts this from the usable height instead of a hand-tuned number, because the old
 * hand-tuned values (104/120/96) were smaller than the labels are tall and the bottom row was
 * cut off in Explore's shorter column.
 */
export const LABEL_CLEARANCE = 52;

/**
 * Breathing room a marker needs above its centre, so the top row's marker and caption are not
 * pinned to the pane's border. Every depth layout's first row starts at this offset.
 */
export const TOP_CLEARANCE = 56;

/**
 * Horizontal reserve at each side of the drawing box: half a caption plus a gutter, so a node
 * on the outermost slot keeps its label inside the pane. Slot allocation used to clamp to the
 * full width, which put a marker's caption half outside the drawing area on wide graphs.
 */
export const SIDE_CLEARANCE = 78;

/** Drawing box. The canvas measures itself and passes real pixels in. */
export interface Dims {
  w: number;
  h: number;
}

export interface Point {
  x: number;
  y: number;
}

/** One node's placed position, plus whatever the active style uses to express depth. */
export interface Placed extends Point {
  depth: number;
  radius?: number;
  angle?: number;
  band?: number;
  row?: number;
  column?: number;
  contourR?: number;
  slot?: number;
  jitter?: number;
}

export type Positions = Map<string, Placed>;

export interface TreeEntry {
  node: GraphNode;
  depth: number;
  order: number;
}

export interface TreeNodeIndex {
  roots: GraphNode[];
  childrenOf: Map<string, GraphNode[]>;
  index: Map<string, TreeEntry>;
  depths: Map<string, number>;
  maxDepth: number;
  total: number;
}

export interface Layout {
  positions: Positions;
  edges: { from: string; to: string; kind: string; path: string; from_pos: Placed; to_pos: Placed }[];
  tree: TreeNodeIndex;
  rings: { depth: number; radius: number }[];
  origin: Point;
}

/** Stable pseudo-random in [0,1) from a string. Used for organic irregularity only. */
function hash01(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  // xorshift finish so adjacent ids do not produce adjacent values
  h ^= h >>> 13;
  h = Math.imul(h, 0x5bd1e995);
  h ^= h >>> 15;
  return (h >>> 0) / 4294967296;
}

/**
 * Build the tree the layouts need: nodes ordered by parent relationship, with depth and a
 * stable sibling index. Orphans (parent missing from the graph) become extra roots rather
 * than being silently re-parented.
 */
export function buildTree(nodes: GraphNode[]): TreeNodeIndex {
  const depths = computeDepths(nodes);
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const childrenOf = new Map<string, GraphNode[]>();
  const roots: GraphNode[] = [];

  nodes.forEach((node) => {
    const parentId = node.parent_ids?.find((p) => byId.has(p));
    if (!parentId) {
      roots.push(node);
      return;
    }
    const kids = childrenOf.get(parentId);
    if (kids) kids.push(node);
    else childrenOf.set(parentId, [node]);
  });

  // Stable sibling order: turn_index, then id. Never insertion order of a Map.
  const order = (a: GraphNode, b: GraphNode) => (a.turn_index - b.turn_index) || a.id.localeCompare(b.id);
  roots.sort(order);
  childrenOf.forEach((kids) => kids.sort(order));

  const index = new Map<string, TreeEntry>();
  let counter = 0;
  const walk = (node: GraphNode, depth: number): void => {
    index.set(node.id, { node, depth, order: counter });
    counter += 1;
    (childrenOf.get(node.id) || []).forEach((kid) => walk(kid, depth + 1));
  };
  roots.forEach((root) => walk(root, 0));

  // A cycle in the data would otherwise leave nodes unreachable; surface them as roots.
  nodes.forEach((node) => {
    if (!index.has(node.id)) walk(node, 0);
  });

  return {
    roots,
    childrenOf,
    index,
    depths: new Map([...depths].map(([id, d]) => [id, d])),
    maxDepth: Math.max(0, ...[...index.values()].map((v) => v.depth)),
    total: nodes.length,
  };
}

/** Count leaves under a node, so a parent's angular sector can be shared out by subtree. */
function leafCounts(tree: TreeNodeIndex): Map<string, number> {
  const counts = new Map<string, number>();
  const count = (id: string): number => {
    const kids = tree.childrenOf.get(id) || [];
    if (!kids.length) {
      counts.set(id, 1);
      return 1;
    }
    const total = kids.reduce((sum: number, kid) => sum + count(kid.id), 0);
    counts.set(id, total);
    return total;
  };
  tree.roots.forEach((root) => count(root.id));
  tree.index.forEach((_, id) => {
    if (!counts.has(id)) count(id);
  });
  return counts;
}

/**
 * Allocate horizontal slots by leaf order.
 *
 * Why this exists: the first implementation derived x from `Math.sin(lane.mid)`, which is
 * *symmetric*, so two siblings at mirror-image angles landed on the same x and their markers
 * (and labels) overlapped. Measured on a real 4-node conversation, three depth-1 nodes drew
 * on top of each other.
 *
 * A tidy-tree slot allocation fixes it structurally: every leaf gets its own evenly spaced
 * slot, and a parent sits at the mean of its children. Slots are monotone in tree order, so no
 * two nodes can share an x unless the graph itself is degenerate (a single node).
 */
export interface Slot {
  x: number;
  span: number;
}

function allocateSlots(tree: TreeNodeIndex): { slots: Map<string, Slot>; leaves: number } {
  const slots = new Map<string, Slot>();
  let nextLeaf = 0;

  const assign = (node: GraphNode): number => {
    const kids = tree.childrenOf.get(node.id) || [];
    if (!kids.length) {
      slots.set(node.id, { x: nextLeaf, span: 1 });
      nextLeaf += 1;
      return nextLeaf - 1;
    }
    const first = assign(kids[0]);
    let last = first;
    for (let i = 1; i < kids.length; i += 1) last = assign(kids[i]);
    const mean = (first + last) / 2;
    slots.set(node.id, { x: mean, span: Math.max(1, last - first) });
    return mean;
  };

  const roots: GraphNode[] = tree.roots.length ? tree.roots : [...tree.index.values()].map((v) => v.node);
  roots.forEach((root) => assign(root));

  // Any node unreachable through a root still needs a slot.
  tree.index.forEach((_, id) => {
    if (!slots.has(id)) {
      slots.set(id, { x: nextLeaf, span: 1 });
      nextLeaf += 1;
    }
  });

  return { slots, leaves: Math.max(1, nextLeaf) };
}

/** Map a slot index onto the canvas with margins that leave room for labels. */
function slotToX(slot: number, leaves: number, width = VIEW_W, margin = 120): number {
  if (leaves <= 1) return VIEW_W / 2;
  const usable = width - margin * 2;
  return margin + (usable * slot) / (leaves - 1);
}

/**
 * Assign each node an angular sector [a0, a1] by sharing its parent's sector among subtree
 * leaves. This is what makes branching *look* like branching: a parent with three children of
 * unequal size gets a sector proportional to how much of the tree hangs off it.
 */
function assignAngles(tree: TreeNodeIndex, { startAngle, endAngle }: { startAngle: number; endAngle: number }): Map<string, { mid: number; span: number }> {
  const leaves = leafCounts(tree);
  const angles = new Map<string, { a0: number; a1: number; mid: number; span: number; depth: number }>();
  const roots: GraphNode[] = tree.roots.length ? tree.roots : [...tree.index.values()].map((v) => v.node);
  const totalLeaves = roots.reduce((sum: number, r: GraphNode) => sum + (leaves.get(r.id) || 1), 0) || 1;

  let cursor = startAngle;
  roots.forEach((root) => {
    const span = ((endAngle - startAngle) * (leaves.get(root.id) || 1)) / totalLeaves;
    distribute(root.id, cursor, cursor + span, 0);
    cursor += span;
  });

  function distribute(id: string, a0: number, a1: number, depth: number): void {
    angles.set(id, { a0, a1, mid: (a0 + a1) / 2, span: a1 - a0, depth });
    const kids = tree.childrenOf.get(id) || [];
    if (!kids.length) return;
    const kidsTotal = kids.reduce((sum: number, k: GraphNode) => sum + (leaves.get(k.id) || 1), 0) || 1;
    let c = a0;
    kids.forEach((kid) => {
      const span = ((a1 - a0) * (leaves.get(kid.id) || 1)) / kidsTotal;
      distribute(kid.id, c, c + span, depth + 1);
      c += span;
    });
  }

  return angles;
}

// --------------------------------------------------------------------- styles

/**
 * ORGANIC — root at the top, growth downward, subtree-proportional angular spread with a
 * stable per-node lean so the silhouette is irregular but reproducible.
 */
function organicLayout(tree: TreeNodeIndex, dims: Dims = DEFAULT_DIMS): Positions {
  const VIEW_W = dims.w;
  const VIEW_H = dims.h;
  const ORIGIN: Point = { x: VIEW_W / 2, y: VIEW_H / 2 };
  const positions: Positions = new Map();
  const maxDepth = Math.max(1, tree.maxDepth);
  const topY = TOP_CLEARANCE;
  const usableH = Math.max(40, VIEW_H - topY - LABEL_CLEARANCE);
  const { slots, leaves } = allocateSlots(tree);

  tree.index.forEach(({ node, depth }: TreeEntry) => {
    const slot = slots.get(node.id) || { x: 0 };
    const base = slotToX(slot.x, leaves, VIEW_W, SIDE_CLEARANCE);
    // A small stable lean keeps the silhouette organic without letting two siblings collide:
    // the slot spacing is always wider than twice the lean.
    const lean =
      (hash01(node.id) - 0.5) * Math.min(26, (VIEW_W - SIDE_CLEARANCE * 2 - 60) / (leaves * 3));
    positions.set(node.id, {
      x: base + lean,
      y: topY + usableH * (depth / maxDepth),
      depth,
    });
  });

  if (tree.total === 1) {
    positions.set([...tree.index.keys()][0], { x: ORIGIN.x, y: ORIGIN.y, depth: 0 });
  }
  return positions;
}

/**
 * ORBITAL — the root is the centre; radial distance IS depth. Siblings fan out on a shared
 * ring so "same generation" is visually obvious.
 */
function orbitalLayout(tree: TreeNodeIndex, dims: Dims = DEFAULT_DIMS): Positions {
  const VIEW_W = dims.w;
  const VIEW_H = dims.h;
  const ORIGIN: Point = { x: VIEW_W / 2, y: VIEW_H / 2 };
  const angles = assignAngles(tree, { startAngle: -Math.PI / 2, endAngle: (3 * Math.PI) / 2 });
  const positions: Positions = new Map();
  const maxDepth = Math.max(1, tree.maxDepth);
  // Elliptical orbit radii, bounded by the pane. Measured bug this fixes: with a fixed
  // rMax the outer ring landed outside the visible area, so two of four nodes were drawn
  // off-canvas and the style looked broken rather than sparse.
  const xFactor = 1.45;
  const yFactor = 0.86;
  const rMaxX = Math.max(70, (VIEW_W / 2 - 96) / xFactor);
  const rMaxY = Math.max(60, (VIEW_H / 2 - 74) / yFactor);
  const rMax = Math.min(rMaxX, rMaxY);
  const rMin = Math.min(88, rMax * 0.42);

  tree.index.forEach(({ node, depth }: TreeEntry) => {
    const lane = angles.get(node.id) || { mid: 0 };
    const radius = depth === 0 ? 0 : rMin + ((rMax - rMin) * depth) / maxDepth;
    positions.set(node.id, {
      x: ORIGIN.x + Math.cos(lane.mid) * radius * xFactor,
      y: ORIGIN.y + Math.sin(lane.mid) * radius * yFactor,
      depth,
      radius,
      angle: lane.mid,
    });
  });
  return positions;
}

/**
 * TOPOGRAPHICAL — nested contours. Each node is drawn inside its parent's contour band, and
 * the bands expand with depth. Elevation is deliberately *not* encoded: the brief forbids
 * implying a measured semantic distance where none exists, so the rings encode ancestry only.
 */
function topographicalLayout(tree: TreeNodeIndex, dims: Dims = DEFAULT_DIMS): Positions {
  const VIEW_W = dims.w;
  const VIEW_H = dims.h;
  const ORIGIN: Point = { x: VIEW_W / 2, y: VIEW_H / 2 };
  const positions: Positions = new Map();
  const maxDepth = Math.max(1, tree.maxDepth);
  const { slots, leaves } = allocateSlots(tree);
  // Terrain read: depth descends in bands, siblings spread across their band. This uses the
  // tall pane honestly instead of compressing every node into one horizontal stripe, and a
  // band boundary is drawn per depth (see Backdrop) so the layering is explicit.
  const topY = TOP_CLEARANCE + 32;
  const usableH = Math.max(40, VIEW_H - topY - LABEL_CLEARANCE);

  tree.index.forEach(({ node, depth }: TreeEntry) => {
    const slot = slots.get(node.id) || { x: 0 };
    const x = slotToX(slot.x, leaves, VIEW_W, 34);
    const y = maxDepth > 0 ? topY + (usableH * depth) / maxDepth : ORIGIN.y;
    positions.set(node.id, {
      x,
      y,
      depth,
      band: depth,
      contourR: 40 + depth * 30,
    });
  });

  if (tree.total === 1) {
    positions.set([...tree.index.keys()][0], {
      x: ORIGIN.x, y: ORIGIN.y, depth: 0, band: 0, contourR: 62,
    });
  }
  return positions;
}

/**
 * CONSTELLATION — a wide point field. Positions are still depth-ordered top-to-bottom and
 * subtree-ordered left-to-right (so it is readable), but spread further and joined by faint
 * dashed lines, which is what makes the branching structure visible as clusters.
 */
function constellationLayout(tree: TreeNodeIndex, dims: Dims = DEFAULT_DIMS): Positions {
  const VIEW_W = dims.w;
  const VIEW_H = dims.h;
  const ORIGIN: Point = { x: VIEW_W / 2, y: VIEW_H / 2 };
  const positions: Positions = new Map();
  const maxDepth = Math.max(1, tree.maxDepth);
  const { slots, leaves } = allocateSlots(tree);

  tree.index.forEach(({ node, depth }: TreeEntry) => {
    const slot = slots.get(node.id) || { x: 0 };
    const base = slotToX(slot.x, leaves, VIEW_W, SIDE_CLEARANCE + 20);
    // Jitter is bounded well below the slot spacing so points stay distinguishable.
    const spacing = (VIEW_W - (SIDE_CLEARANCE + 20) * 2) / Math.max(1, leaves - 1);
    const jitterX = (hash01(`x${node.id}`) - 0.5) * Math.min(58, spacing * 0.4);
    const jitterY = (hash01(`y${node.id}`) - 0.5) * 46;
    positions.set(node.id, {
      x: base + jitterX,
      y:
        TOP_CLEARANCE +
        Math.max(40, VIEW_H - TOP_CLEARANCE - LABEL_CLEARANCE) * (depth / maxDepth) +
        jitterY,
      depth,
    });
  });
  if (tree.total === 1) {
    const id = [...tree.index.keys()][0];
    positions.set(id, { x: ORIGIN.x, y: ORIGIN.y, depth: 0 });
  }
  return positions;
}

/**
 * ARCHITECTURAL — strict rows by depth. Horizontal order follows subtree order, so children
 * of the same parent are adjacent. This is the style that makes comparison easy.
 */
function architecturalLayout(tree: TreeNodeIndex, dims: Dims = DEFAULT_DIMS): Positions {
  const VIEW_W = dims.w;
  const VIEW_H = dims.h;
  const ORIGIN: Point = { x: VIEW_W / 2, y: VIEW_H / 2 };
  const positions: Positions = new Map();

  const rowCount = Math.max(1, tree.maxDepth + 1);
  const marginY = TOP_CLEARANCE + 6;
  const usableH = Math.max(40, VIEW_H - marginY - LABEL_CLEARANCE);
  const rowGap = rowCount > 1 ? usableH / (rowCount - 1) : 0;
  const marginX = SIDE_CLEARANCE + 18;
  const maxX = VIEW_W - marginX;

  // Rows are filled top-down so a child can be clustered beneath its own parent. The first
  // version spread each row across the full width, which pushed unrelated siblings to opposite
  // edges; their orthogonal connectors then shared one elbow row and drew a huge empty
  // rectangle across the pane. Clustering keeps each family readable as a family.
  const byDepth = new Map();
  tree.index.forEach(({ node, depth }: TreeEntry) => {
    if (!byDepth.has(depth)) byDepth.set(depth, []);
    byDepth.get(depth).push(node);
  });

  for (let depth = 0; depth < rowCount; depth += 1) {
    const rowNodes = byDepth.get(depth) || [];
    const y = rowCount > 1 ? marginY + rowGap * depth : ORIGIN.y;
    if (depth === 0 || rowNodes.length === 0) {
      const count = rowNodes.length;
      const usableW = VIEW_W - marginX * 2;
      const gap = count > 1 ? usableW / (count - 1) : 0;
      rowNodes.forEach((node: GraphNode, i: number) => {
        positions.set(node.id, {
          x: count > 1 ? marginX + gap * i : ORIGIN.x,
          y,
          depth,
          row: depth,
          column: i,
        });
      });
      continue;
    }

    // Group by parent, preserving sibling order, then centre each group on its parent's x.
    const groups = new Map<string, GraphNode[]>();
    rowNodes
      .map((node: GraphNode) => ({ node, order: tree.index.get(node.id)?.order ?? 0 }))
      .sort((a: { order: number }, b: { order: number }) => a.order - b.order)
      .forEach(({ node }: { node: GraphNode }) => {
        const parentId = node.parent_ids?.find((pid: string) => positions.has(pid));
        const key = parentId || "__orphan";
        const bucket = groups.get(key);
        if (bucket) bucket.push(node);
        else groups.set(key, [node]);
      });

    groups.forEach((groupNodes: GraphNode[], parentId: string) => {
      const anchor = parentId === "__orphan" ? ORIGIN.x : positions.get(parentId)?.x ?? ORIGIN.x;
      const spacing = Math.min(210, Math.max(88, (VIEW_W - marginX * 2) / Math.max(2, groupNodes.length)));
      const span = spacing * (groupNodes.length - 1);
      groupNodes.forEach((node: GraphNode, i: number) => {
        const x = Math.min(maxX, Math.max(marginX, anchor - span / 2 + spacing * i));
        positions.set(node.id, { x, y, depth, row: depth, column: i });
      });
    });
  }

  return positions;
}

/**
 * FLUID — one continuous path from the root down each branch. Nodes are ordered so that a
 * trajectory's own nodes form a smooth vertical line, and sibling branches bow outward.
 */
function fluidLayout(tree: TreeNodeIndex, dims: Dims = DEFAULT_DIMS): Positions {
  const VIEW_W = dims.w;
  const VIEW_H = dims.h;
  const ORIGIN: Point = { x: VIEW_W / 2, y: VIEW_H / 2 };
  const positions: Positions = new Map();
  const maxDepth = Math.max(1, tree.maxDepth);
  const topY = TOP_CLEARANCE;
  const usableH = Math.max(40, VIEW_H - topY - LABEL_CLEARANCE);
  const { slots, leaves } = allocateSlots(tree);

  tree.index.forEach(({ node, depth }: TreeEntry) => {
    const slot = slots.get(node.id) || { x: 0 };
    const base = slotToX(slot.x, leaves, VIEW_W, SIDE_CLEARANCE + 10);
    // Streams fan out from the single origin: a node's horizontal distance from the trunk
    // grows with depth, so the shared prefix is visibly shared before the split.
    const t = depth / maxDepth;
    const fan = 0.55 + 0.45 * t;
    positions.set(node.id, {
      x: ORIGIN.x + (base - ORIGIN.x) * fan,
      y: topY + usableH * t,
      depth,
    });
  });
  if (tree.total === 1) {
    positions.set([...tree.index.keys()][0], { x: ORIGIN.x, y: ORIGIN.y, depth: 0 });
  }
  return positions;
}

type LayoutFn = (tree: TreeNodeIndex, dims?: Dims) => Positions;

const LAYOUTS: Record<string, LayoutFn> = {
  organic: organicLayout,
  orbital: orbitalLayout,
  topographical: topographicalLayout,
  constellation: constellationLayout,
  architectural: architecturalLayout,
  fluid: fluidLayout,
};

// --------------------------------------------------------------------- edges

/** Path for one parent→child edge, in the vocabulary of the active style. */
function edgePath(
  style: string,
  from: Point,
  to: Point,
  hasSiblings: boolean,
  order = 0,
  count = 1,
): string {
  const dx = to.x - from.x;
  const dy = to.y - from.y;

  switch (style) {
    case "architectural": {
      // Orthogonal: down, across, down. Read as a hierarchy diagram, not a curve.
      //
      // The elbow is staggered by *sibling order*, not by horizontal distance. Distance-based
      // staggering was tried and failed for the exact graph this style is most useful on: a
      // root with two children at ±187px got the same |dx|, so both elbows landed on one y and
      // the two horizontal runs joined into a single bar straight across the pane — read as a
      // stray rectangle, which the brief forbids. Order-based staggering nests the elbows the
      // way a hierarchy diagram does.
      const spread = count > 1 ? order / (count - 1) : 0;
      const midY = from.y + dy * (0.3 + 0.42 * spread);
      return `M ${from.x} ${from.y} V ${midY} H ${to.x} V ${to.y}`;
    }
    case "orbital": {
      // An arc bulging perpendicular to the radius, following the ring.
      const mx = (from.x + to.x) / 2;
      const my = (from.y + to.y) / 2;
      const nx = -(to.y - from.y);
      const ny = to.x - from.x;
      const len = Math.hypot(nx, ny) || 1;
      const bow = Math.min(70, len * 0.22);
      return `M ${from.x} ${from.y} Q ${mx + (nx / len) * bow} ${my + (ny / len) * bow} ${to.x} ${to.y}`;
    }
    case "fluid": {
      const midY = from.y + dy * 0.55;
      return `M ${from.x} ${from.y} C ${from.x + dx * 0.12} ${midY}, ${to.x - dx * 0.12} ${midY}, ${to.x} ${to.y}`;
    }
    case "constellation":
      // Straight lines: a constellation's joins are literal, not stylised.
      return `M ${from.x} ${from.y} L ${to.x} ${to.y}`;
    case "topographical": {
      const midY = from.y + dy * 0.5;
      const bow = hasSiblings ? dx * 0.18 : 0;
      return `M ${from.x} ${from.y} C ${from.x + bow} ${midY}, ${to.x - bow} ${midY}, ${to.x} ${to.y}`;
    }
    case "organic":
    default: {
      // Smooth, monotone S-curve. The previous control points put the second handle *above*
      // the midpoint, which made the path reverse direction near the root and read as a stray
      // rectangle drawn across the canvas rather than as a branch. Both handles now stay
      // between the endpoints vertically, so the curve descends without overshoot.
      const midY = from.y + dy * 0.5;
      const bow = Math.min(90, Math.abs(dx) * 0.32);
      return `M ${from.x} ${from.y} C ${from.x + Math.sign(dx) * bow} ${midY}, ${to.x - Math.sign(dx) * bow * 0.5} ${midY}, ${to.x} ${to.y}`;
    }
  }
}

/** One drawn parent→child connector. `d` is the style-specific path. */
export interface LayoutEdge {
  id: string;
  from: string;
  to: string;
  d: string;
  kind: string;
}

export interface LayoutResult {
  positions: Positions;
  edges: LayoutEdge[];
  tree: TreeNodeIndex;
  rings: { depth: number; radius: number }[];
  origin: Point;
}

/**
 * Compute the whole drawing for a style.
 *
 * The same `GraphNode[]` goes in and every style returns the same node set — only the
 * arrangement differs. That is what makes "the layout may change, the data must not" a
 * property of the code rather than a promise.
 */
export function computeLayout(
  nodes: GraphNode[],
  style: string,
  dims: Dims = DEFAULT_DIMS,
): LayoutResult {
  const tree = buildTree(nodes);
  const positioner: LayoutFn = LAYOUTS[style] ?? organicLayout;
  const positions = positioner(tree, dims);

  // Ring geometry for the styles that draw one, derived from the nodes that actually exist
  // rather than from a fixed count. Decorative rings that do not correspond to a real depth
  // would imply structure the graph does not have.
  const rings: { depth: number; radius: number }[] = [];
  if (style === "orbital") {
    const byDepth = new Map<number, number>();
    positions.forEach((pos: Placed) => {
      if (pos.radius === undefined) return;
      if (!byDepth.has(pos.depth)) byDepth.set(pos.depth, pos.radius);
    });
    [...byDepth.entries()]
      .filter(([depth]) => depth > 0)
      .sort((a, b) => a[0] - b[0])
      .forEach(([depth, radius]) => rings.push({ depth, radius }));
  }

  const edges: LayoutEdge[] = [];
  nodes.forEach((node: GraphNode) => {
    (node.parent_ids || []).forEach((parentId: string) => {
      const from = positions.get(parentId);
      const to = positions.get(node.id);
      if (!from || !to) return; // parent not in this graph: draw nothing rather than guess
      const kids = tree.childrenOf.get(parentId) || [];
      edges.push({
        id: `${parentId}->${node.id}`,
        from: parentId,
        to: node.id,
        d: edgePath(style, from, to, kids.length > 1, kids.indexOf(node), kids.length),
        kind: node.relation,
      });
    });
  });

  return { positions, edges, tree, rings, origin: { x: dims.w / 2, y: dims.h / 2 } };
}

/**
 * The magnitude the α control can reach: `|alpha_envelope|`, as `/api/capabilities` declares it
 * for both adapters. Shared with the control surface so the drawing and the control cannot
 * disagree about what "the whole range" means; Phase 1.6.1 widened the slider from its old
 * arbitrary cap of 8 to this, which is why the divisor is no longer 8.
 */
export const ALPHA_ENVELOPE_MAX = 64;

/**
 * Map a value to a visual weight. Used to draw steering strength as a *visible* attribute
 * (node radius / path glow) instead of a decorative size.
 * Returns 0 when the node has no measured steering — never a neutral 0.5, which would imply
 * an unknown configuration is "average".
 *
 * The scale is deliberately `sqrt`, and deliberately not linear: a linear map over ±64 puts the
 * product's default α 0.6 at a weight of 0.009, i.e. indistinguishable from no intervention at
 * all, while the top of the range saturates every strong setting into one radius. The square
 * root keeps small perturbations visible and still separates 8 from 64. It is a *visual* scale
 * and claims nothing about effect size — no such measurement exists yet (Phase 1.8).
 */
export function alphaWeight(
  node: GraphNode | null | undefined,
  envelopeMax: number = ALPHA_ENVELOPE_MAX,
): number {
  const masks = node?.details?.masks;
  if (!masks || !masks.length) return 0;
  const peak = Math.max(...masks.map((m: { alpha_raw: number }) => Math.abs(m.alpha_raw)));
  const span = envelopeMax > 0 ? envelopeMax : ALPHA_ENVELOPE_MAX;
  return Math.min(1, Math.sqrt(Math.max(0, peak) / span));
}

/** Highlight set: the selection plus its real ancestor chain. */
export function ancestrySet(nodes: GraphNode[], id: string | null): Set<string> {
  const set = new Set<string>();
  if (!id) return set;
  const byId = new Map(nodes.map((n: GraphNode) => [n.id, n]));
  let current = byId.get(id);
  const seen = new Set<string>();
  while (current) {
    set.add(current.id);
    const parentId = current.parent_ids?.find((p: string) => byId.has(p));
    if (!parentId || seen.has(parentId)) break;
    seen.add(parentId);
    current = byId.get(parentId);
  }
  return set;
}
