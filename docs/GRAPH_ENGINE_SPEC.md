# NOEMA — Graph Engine Specification

---

## 0. The gap I must declare first

Brief §6.1 instructs me to search the repository and available project assets for previous
NOEMA screenshots, reference images and design files, and to preserve their visual
direction.

**There is no repository and there are no assets.** The workspace was empty. I have no
access to any prior NOEMA design work, and I will not reconstruct it from memory or
invention. Anything below is a **new interpretation derived only from the written
adjectives in §6.1**, and is marked as such. Before UI implementation, either the original
screenshots are supplied, or this interpretation is ratified as the new direction. Building
a visual identity that is then revealed to contradict an existing one is expensive.

---

## 1. What the graph is for

Not decoration, and not the product. It has three jobs, in priority order:

1. **Show that alternatives exist.** The user must *see* that their answer is one path among
   several, without reading a menu.
2. **Make structure legible.** Which trajectories share a prefix? Where did this one diverge?
   What was the parent's configuration?
3. **Support selection.** Click a node → inspect, compare, branch, continue.

If a visual style cannot express job 1 and 2 faithfully, it does not ship (see §4).

---

## 2. The graph data model (independent of any renderer)

```ts
type NodeId = string;

interface GraphNode {
  id: NodeId;
  kind: "reality" | "checkpoint" | "root" | "combination";
  // geometric hints only — layout owns exact positions
  depth: number;              // generations from root
  branchIndex: number;        // which sibling slot at this depth
  weight: number;             // 0..1 importance, from recency/selection/score
  state: "complete" | "streaming" | "paused" | "failed" | "guardrailed";
  // never renderer-specific
  parentIds: NodeId[];
  cycleId?: string;
}

interface GraphEdge {
  id: string;
  source: NodeId;
  target: NodeId;
  kind: "continuation" | "fork" | "fanout" | "combine";
  divergenceToken?: number;   // where the child departs from the parent's tokens
  sharedPrefixTokens?: number;
}

interface GraphModel {
  nodes: Map<NodeId, GraphNode>;
  edges: Map<string, GraphEdge>;
  focusId: NodeId;            // the Reality the user is working in
  selection: NodeId[];        // for comparison (≤5)
  view: { zoom: number; pan: {x:number;y:number}; mode: ViewStyle };
}
```

**Hard rule:** the renderer receives this model and returns geometry. It may not query the
server, mutate the graph, or infer edges from positions. Equality tests in CI assert that
all six styles produce identical node/edge sets for identical input.

**Layout is not truth.** If two edges cross in a layout, that means nothing. Any visual
device that implies a relationship not present in `edges` (a crossing that reads as a merge,
an orbit that reads as a parent) is a defect.

---

## 3. Layout engine (one engine, six parameterisations)

Single force-directed + hierarchical hybrid, parameterised per style, so that a node's
*identity* is stable across style switches (same node id → same visual object, animated
between positions).

```
layout(graphModel, style) -> { nodePositions, edgePaths, zOrder }
```

Pipeline:
1. **Seeded deterministic placement.** Same graph + same style ⇒ same layout (PRNG seeded by
   graph hash). Prevents the "graph jumps around" failure.
2. **Constraint pass.** Depth drives one axis; sibling groups are kept as fans; `combine`
   edges pull their two parents together.
3. **Relaxation.** Force sim (Barnes-Hut) over edge attraction + node repulsion.
4. **Edge shaping.** Bezier or arc-length parameterised paths; organic styles use
   curvature and taper, architectural styles use orthogonal routing.
5. **Incremental repulsion.** New nodes inserted without re-running the whole sim
   (O(local), not O(n)) — this is what makes streaming new branches feel alive.

Node visual encoding — fixed across styles:

| Channel | Encoding | Never |
|---|---|---|
| brightness | recency + focus | quality |
| size | token count (bounded) | "importance score" |
| ring | state (streaming = animated arc; guardrailed = broken arc) | decoration |
| path thickness | tokens shared with parent | confidence |
| dash | unseen/unexplored trajectory | error |

---

## 4. The six styles — and which aspects they are allowed to show

Each style is a **citation of the same graph**, not a different graph.

| Style | Parameterisation | Best for | Prohibited |
|---|---|---|---|
| **Organic** | high curvature, growth-like taper, radial sibling fans | default; reads as evolution | curved edges that visually merge without a combine edge |
| **Orbital** | radial: depth = radius, sibling = angle | showing many alternatives at once | implying causal "pull" toward the centre |
| **Topographical** | depth = height; smoothing contours from node density | exploration density; "where the model went" | contours implying interpolation between real nodes |
| **Constellation** | sparse points, thin links, no edge labels | large graphs, overview | implying proximity = similarity (proximity is layout, not data) |
| **Architectural** | orthogonal routing, aligned siblings, structure-first | provenance reading, engineering users | implying time order from horizontal position when it is depth |
| **Fluid** | streamlines, continuous flow, merges drawn explicitly | long continuations, merges | merging streams that are not `combine` edges |

Default: **Organic**. Orbital is the best overview for fan-out heavy graphs. Fluid is the
only style allowed to draw converging paths, and only for `combine`.

---

## 5. Visual direction (new interpretation)

Derived strictly from §6.1's adjectives. Provisional, pending ratification (§0).

| Element | Value | Note |
|---|---|---|
| Background | `#0B0A09` near-black, warm-shifted | not blue-black |
| Surface | `#141210`, `#1C1917` | flat, no gradients |
| Primary accent | vermilion `#D4432B` | active trajectory, focus ring |
| Secondary accent | copper `#B87333` | secondary emphasis, hover |
| Text primary | `#EDE6DC` warm off-white | |
| Text muted | `#8A7F73` | |
| Unexplored path | `#2A2521` at 40 % opacity | faint, present |
| Guardrail/error | `#D4432B` at 100 %, dashed ring | same hue as focus — deliberate: a broken generation *is* an attention event |
| Type, UI | monospaced, e.g. an editorial-console mono for labels and numerals | editorial, not terminal |
| Type, long text | a serif or high-contrast sans for response bodies | monospaced long-form is unpleasant to read; the brief says "monospaced editorial typography", which I read as *labels* mono, *bodies* editorial |
| Motion | 120–240 ms, ease-out; streaming = per-token reveal with 10–20 ms stagger | motion only as feedback |
| Destructive | none; nothing deletes | Realities are immutable |

Forbidden: card grids, conventional flowchart boxes, decorative particle fields, gradients
as decoration, blue/purple/teal dominance, animation not tied to an event.

**Open question for ratification:** the brief specifies monospaced editorial typography
throughout. I have split mono-for-labels / editorial-for-body on readability grounds. This
is a real disagreement with the brief and needs a decision, not silent divergence.

---

## 6. Interaction spec

| Gesture | Behaviour |
|---|---|
| Hover node | shows prompt excerpt + configuration chip; edges to ancestors brighten |
| Click node | opens the Reality in the side panel (Conversation continues, mode = Explore) |
| Cmd/Ctrl-click | adds to comparison set (max 5); ring turns copper |
| Drag node | nudge only; layout relaxes back (positions are not user-authored truth) |
| Drag canvas | pan | 
| Wheel / pinch | zoom, anchored at cursor |
| Double-click edge | inspect the divergence point; jump to that token in the text |
| Key `F` | fork from focused node at the current caret token |
| Key `E` | fan-out from the focused root |
| Key `1..6` | switch style, animated |

Latency budget: 60 fps at 2 000 nodes, interactive at 10 000. Beyond that, cluster by cycle
and expand on demand.

---

## 7. Rendering technology — evaluated against NOEMA's actual requirements

Requirements: (a) 1k–50k nodes, (b) streaming insertion without full relayout,
(c) custom node shapes/rings/arcs impossible in stock graph libs, (d) animated edge paths
with per-edge taper, (e) precise hit-testing for token-level interaction, (f) run in a
sandboxed iframe with no external network, (g) one model, six renderers.

| Candidate | Strengths | Why it does not fit (or does) | Verdict |
|---|---|---|---|
| **cosmos.gl** | GPU-native, 1M+ points, force layout on GPU | point-and-line grammar only; custom node rings/arcs/taper, per-edge animation and DOM overlays fight it; little support for hierarchical constraint layouts | **reject as primary** — possible fallback for Constellation only at >50k nodes |
| **Sigma.js + Graphology** | mature, WebGL, good hit-testing, Graphology gives a proper graph data structure | node/edge *programs* are extensible enough; 10k–100k nodes fine; animation and custom geometry require custom programs but are supported | **select as primary** for Canvas/WebGL path |
| **deck.gl** | excellent for geo/spatial layers, performant | heavy, geo-centric abstractions, awkward for organic curves and text labels; bundle size | reject |
| **Raw WebGL2 (regl / three.js)** | total control, exactly our grammar | we must write hit-testing, label layout, text rendering ourselves | **select for Organic/Topographical/Fluid** — these need shapes no library gives |
| **WebGPU** | future-proof, compute for layout | browser support in 2026 is good on Chrome, uneven elsewhere; not needed at our scale | **defer**; design the renderer interface so it can be added |
| **SVG** | trivial styling, accessible | dies at ~2k nodes with animation | acceptable only for Architectural (structured, few nodes) |
| **D3 + Canvas** | flexible, familiar | manual everything above 5k nodes | not primary |

### Decision (ADR-006): hybrid, two-tier

```
GraphModel ──▶ LayoutEngine (pure, testable, no DOM)
                   │
        ┌──────────┴──────────┐
   Graphology-backed    Custom WebGL renderer
   Sigma.js renderer    (regl/three)
   · Constellation      · Organic
   · Architectural      · Orbital
   · large graphs       · Topographical
                        · Fluid
```

Rationale: the styles that are *graph-shaped* (points + links, large n) get a mature library;
the styles that are *shape-shaped* (curves, contours, streamlines, custom glyphs) get a
purpose-built renderer. Both consume the identical `layout()` output, so the "do not build
six graph engines" constraint holds — there are **two** renderers and **six**
parameterisations.

Rejected explicitly: building six engines; using a node-link library for a visual language
it cannot express; and choosing cosmos.gl for its benchmark numbers when our node counts are
two orders of magnitude below its ceiling and its grammar cannot express our marks.

---

## 8. Non-functional requirements

- Deterministic layout (same input ⇒ same output, seeded).
- Style switch preserves focus and selection; animates positions over 240 ms.
- Graph renders correctly with 1 node (no degenerate force-sim explosion).
- No layout recomputation on token streaming; only local insertion.
- Full keyboard navigation; the graph is not the only path to any function.
- Works in the sandboxed iframe preview: no external fonts/CDN. Bundle everything.
