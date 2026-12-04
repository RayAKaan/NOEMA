/**
 * The ancestry of one Reality, computed from the graph the server returned.
 *
 * Rules that keep this honest:
 *
 * * **It walks `parent_ids`; it does not invent order.** The strip is the chain the engine
 *   recorded, root first. There is no "most recent" heuristic and no sorting by anything the
 *   client made up.
 * * **A branch point is counted, not guessed.** A step is a branch point when its parent has
 *   more than one child in the graph — the count comes from the same node list the field is
 *   drawn from, so the strip and the field cannot disagree.
 * * **A cycle or a dangling parent is reported, not hidden.** The store validates ancestry, but
 *   this function is also handed graphs from an older build; it stops and says so.
 * * **No timestamps.** The graph payload does not carry them, so the strip uses `turn_index`
 *   and the relation label. Rendering a made-up "12:04" would be exactly the decorative
 *   history the redesign was meant to remove.
 */

import type { GraphNode } from "./realityGraph";

export interface TimelineStep {
  node: GraphNode;
  /** 0 for the root of the path. */
  depth: number;
  relation: string;
  /** True when this node's parent has more than one child, i.e. this is a fork point. */
  branchPoint: boolean;
  /** How many other children the parent has (0 when it is a straight line). */
  siblingCount: number;
}

export interface Timeline {
  steps: TimelineStep[];
  /** Set when the chain of parents is longer than the graph can resolve. */
  broken: string | null;
  /** Set when following parents revisited a node — a corrupt or cyclic record. */
  cycle: string | null;
}

export function ancestryPath(nodes: GraphNode[], selectedId: string | null): Timeline {
  if (!selectedId) return { steps: [], broken: null, cycle: null };
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const childrenOf = new Map<string, string[]>();
  for (const node of nodes) {
    for (const parent of node.parent_ids) {
      const list = childrenOf.get(parent) ?? [];
      list.push(node.id);
      childrenOf.set(parent, list);
    }
  }

  const chain: GraphNode[] = [];
  const seen = new Set<string>();
  let cursor: GraphNode | undefined = byId.get(selectedId);
  let cycle: string | null = null;

  while (cursor) {
    if (seen.has(cursor.id)) {
      cycle = cursor.id;
      break;
    }
    seen.add(cursor.id);
    chain.push(cursor);
    const parentId = cursor.parent_ids[0];
    if (!parentId) break;
    const parent = byId.get(parentId);
    if (!parent) {
      // The parent is referenced but not in this graph (filtered out, or a different
      // conversation). The strip stops here and says which id is missing.
      return {
        steps: chain.reverse().map((node, depth) => stepFor(node, depth, childrenOf)),
        broken: parentId,
        cycle: null,
      };
    }
    cursor = parent;
  }

  return {
    steps: chain.reverse().map((node, depth) => stepFor(node, depth, childrenOf)),
    broken: null,
    cycle,
  };
}

function stepFor(
  node: GraphNode,
  depth: number,
  childrenOf: Map<string, string[]>,
): TimelineStep {
  const parentId = node.parent_ids[0];
  const siblings = parentId ? (childrenOf.get(parentId) ?? []).filter((id) => id !== node.id) : [];
  return {
    node,
    depth,
    relation: node.relation,
    branchPoint: siblings.length > 0,
    siblingCount: siblings.length,
  };
}
