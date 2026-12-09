/**
 * Ancestry, executed with `node --test`.
 *
 *   npx esbuild tests/timeline.test.ts --bundle --platform=node --format=esm \
 *     --outfile=/tmp/timeline.test.mjs && node --test /tmp/timeline.test.mjs
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { ancestryPath } from "../src/state/timeline";
import type { GraphNode } from "../src/state/realityGraph";

function node(id: string, parent_ids: string[] = [], turn = 0): GraphNode {
  return {
    id,
    label: id,
    state: "completed",
    relation: parent_ids.length ? "continuation" : "root",
    turn_index: turn,
    config_hash: "h",
    cache_mode: "none",
    gen_tokens: 1,
    parent_ids,
    sibling_ids: [],
    cycle_id: null,
    alpha: 0,
    steered: false,
    tokens: 1,
    hidden_children: 0,
    simulated: true,
    details: null,
    details_status: "idle",
    details_error: null,
  };
}

test("no selection produces no strip", () => {
  const t = ancestryPath([node("a")], null);
  assert.deepEqual(t.steps, []);
  assert.equal(t.broken, null);
});

test("a straight line is walked root-first", () => {
  const nodes = [node("a", [], 0), node("b", ["a"], 1), node("c", ["b"], 2)];
  const t = ancestryPath(nodes, "c");
  assert.deepEqual(t.steps.map((s) => s.node.id), ["a", "b", "c"]);
  assert.deepEqual(t.steps.map((s) => s.depth), [0, 1, 2]);
  assert.ok(t.steps.every((s) => !s.branchPoint));
});

test("a fork is counted from the graph, not assumed", () => {
  const nodes = [
    node("a", [], 0),
    node("b", ["a"], 1),
    node("c", ["a"], 1),
    node("d", ["c"], 2),
  ];
  const t = ancestryPath(nodes, "d");
  assert.deepEqual(t.steps.map((s) => s.node.id), ["a", "c", "d"]);
  const fork = t.steps.find((s) => s.node.id === "c");
  assert.equal(fork?.branchPoint, true);
  assert.equal(fork?.siblingCount, 1);
});

test("a dangling parent stops the walk and names the missing id", () => {
  const t = ancestryPath([node("b", ["gone"], 1)], "b");
  assert.deepEqual(t.steps.map((s) => s.node.id), ["b"]);
  assert.equal(t.broken, "gone");
});

test("a cycle is reported rather than followed forever", () => {
  const nodes = [node("a", ["b"]), node("b", ["a"])];
  const t = ancestryPath(nodes, "a");
  assert.equal(t.cycle !== null, true);
  assert.ok(t.steps.length <= 2);
});

test("an id that is not in the graph yields an empty strip", () => {
  const t = ancestryPath([node("a")], "zzz");
  assert.deepEqual(t.steps, []);
});

test("the strip never invents a step the graph does not contain", () => {
  const nodes = [node("a", [], 0), node("b", ["a"], 1)];
  const t = ancestryPath(nodes, "b");
  for (const step of t.steps) {
    assert.ok(nodes.some((n) => n.id === step.node.id));
  }
});
