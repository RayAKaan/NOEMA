/**
 * The six visual languages. One registry, so the selector, the shortcut keys and the
 * renderers cannot drift apart.
 *
 * Each entry declares what the style *encodes*, which the UI surfaces next to the selector.
 * That sentence is a promise about the drawing: if a style claims to encode depth, its
 * renderer must place nodes by real depth, not by a pleasant-looking random arrangement.
 */

/** @typedef {"organic"|"orbital"|"topographical"|"constellation"|"architectural"|"fluid"} GraphStyleId */

export const GRAPH_STYLES = [
  {
    id: "organic",
    label: "Organic",
    symbol: "⌁",
    encodes: "ancestry as branching growth",
    description:
      "Branches curve out of shared origins with the origin at the crown. The active path is drawn thicker and warmer than its siblings.",
  },
  {
    id: "orbital",
    label: "Orbital",
    symbol: "◉",
    encodes: "depth as radial distance from the origin",
    description:
      "The root sits at the centre. Each generation of branching moves outward, so distance from the centre is real depth, not decoration.",
  },
  {
    id: "topographical",
    label: "Topographical",
    symbol: "◎",
    encodes: "ancestry as nested contours",
    description:
      "Generations are contour bands from the origin down; each Reality sits inside its band with its own nested rings. Rings mark ancestry only — elevation is not implied.",
  },
  {
    id: "constellation",
    label: "Constellation",
    symbol: "✳",
    encodes: "relationships as a point field",
    description:
      "Realities are plotted points on a wide field — evenly spaced within a generation, separated by depth below the origin, joined only by recorded parent edges. Nothing else is drawn: no grid, no star field.",
  },
  {
    id: "architectural",
    label: "Architectural",
    symbol: "⊞",
    encodes: "hierarchy as strict rows",
    description:
      "Depth is a row — one ruled guide per generation that exists. Orthogonal connectors and square markers make parent–child relationships read as a hierarchy.",
  },
  {
    id: "fluid",
    label: "Fluid",
    symbol: "≈",
    encodes: "continuation as flow",
    description:
      "Trajectories are drawn as continuous curves from the root, so a shared prefix reads as one continuous line and a divergence reads as a split.",
  },
];

export const STYLE_IDS: string[] = GRAPH_STYLES.map((s) => s.id);

/** Fall back to `organic` for an unknown style id rather than rendering nothing. */
export function normaliseStyle(id: string): string {
  return STYLE_IDS.includes(id) ? id : "organic";
}

export function styleMeta(id: string) {
  return GRAPH_STYLES.find((s) => s.id === id) || GRAPH_STYLES[0];
}
