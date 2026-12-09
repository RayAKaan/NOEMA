/**
 * Wire-to-model parity for the graph index, executed with `node --test`.
 *
 *   npx esbuild tests/realityGraph.test.ts --bundle --platform=node --format=esm \
 *     --outfile=/tmp/realityGraph.test.mjs && node --test /tmp/realityGraph.test.mjs
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { toRealityGraph } from "../src/state/realityGraph";
import type { GraphIndex } from "../src/types/api";

const wire: GraphIndex = {
  conversation_id: "c1",
  nodes: [
    {
      id: "r1",
      reality_id: "r1",
      label: "root",
      state: "completed",
      turn_index: 0,
      relation: "root",
      config_hash: "h1",
      cache_mode: "none",
      gen_tokens: 4,
      parent_ids: [],
      sibling_ids: ["r2"],
      cycle_id: "cycle-1",
      alpha: 0.25,
      steered: true,
      tokens: 4,
      hidden_children: 2,
      simulated: false,
    },
  ],
  edges: [],
  clusters: [
    {
      key: "cy:cycle-1",
      kind: "cycle",
      cycle_id: "cycle-1",
      node_ids: ["r1"],
      representative_id: "r1",
      count: 1,
    },
  ],
};

test("toRealityGraph preserves every graphview field", () => {
  const graph = toRealityGraph(wire);
  const node = graph.nodes[0];
  assert.equal(node.id, "r1");
  assert.deepEqual(node.sibling_ids, ["r2"]);
  assert.equal(node.cycle_id, "cycle-1");
  assert.equal(node.alpha, 0.25);
  assert.equal(node.steered, true);
  assert.equal(node.tokens, 4);
  assert.equal(node.hidden_children, 2);
  assert.deepEqual(graph.clusters, wire.clusters);
});

test("a legacy index without graphview fields gets neutral defaults", () => {
  const legacy: GraphIndex = {
    conversation_id: "c1",
    nodes: [
      {
        id: "r1",
        label: "root",
        state: "completed",
        turn_index: 0,
        relation: "root",
        config_hash: "h1",
        cache_mode: "none",
        gen_tokens: 3,
        parent_ids: [],
        simulated: true,
      },
    ],
    edges: [],
  };
  const graph = toRealityGraph(legacy);
  const node = graph.nodes[0];
  assert.deepEqual(graph.clusters, []);
  assert.deepEqual(node.sibling_ids, []);
  assert.equal(node.cycle_id, null);
  assert.equal(node.alpha, 0);
  assert.equal(node.steered, false);
  assert.equal(node.tokens, 3);
  assert.equal(node.hidden_children, 0);
});
