/**
 * Layout arithmetic, executed with `node --test`.
 *
 *   npx esbuild tests/layout.test.ts --bundle --platform=node --format=esm \
 *     --outfile=/tmp/layout.test.mjs && node --test /tmp/layout.test.mjs
 *
 * No React and no DOM are involved: `layoutCore.ts` is pure, which is the whole reason the
 * clamps and the corrupt-storage recovery below can be tested at all.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ARRANGEMENTS, DOCK_LIMITS, RAIL_LIMITS, clampWidth, defaultLayout, readLayout,
  serializeLayout,
} from "../src/state/layoutCore";

test("the default desk is compose at the documented widths", () => {
  const layout = defaultLayout();
  assert.equal(layout.arrangement, "compose");
  assert.equal(layout.rail, RAIL_LIMITS.fallback);
  assert.equal(layout.dock, ARRANGEMENTS.compose.dock);
  assert.equal(layout.dockCollapsed, false);
});

test("widths clamp to their limits rather than trusting the caller", () => {
  assert.equal(clampWidth(10, DOCK_LIMITS), DOCK_LIMITS.min);
  assert.equal(clampWidth(9999, DOCK_LIMITS), DOCK_LIMITS.max);
  assert.equal(clampWidth(Number.NaN, RAIL_LIMITS), RAIL_LIMITS.fallback);
  assert.equal(clampWidth(300.6, DOCK_LIMITS), 301);
});

test("a missing or corrupt entry falls back instead of failing to start", () => {
  assert.deepEqual(readLayout(null), defaultLayout());
  assert.deepEqual(readLayout(""), defaultLayout());
  assert.deepEqual(readLayout("{not json"), defaultLayout());
  assert.deepEqual(readLayout("42"), defaultLayout());
});

test("an unknown arrangement name is refused, not rendered", () => {
  const layout = readLayout(JSON.stringify({ arrangement: "zen", rail: 80, dock: 300 }));
  assert.equal(layout.arrangement, "compose");
  assert.equal(layout.rail, RAIL_LIMITS.min);
});

test("a stored dock width outside the limits is clamped on read", () => {
  const layout = readLayout(JSON.stringify({ arrangement: "inspect", rail: 5, dock: 9000 }));
  assert.equal(layout.arrangement, "inspect");
  assert.equal(layout.rail, RAIL_LIMITS.min);
  assert.equal(layout.dock, DOCK_LIMITS.max);
});

test("each arrangement implies a surface and a dock width", () => {
  assert.equal(ARRANGEMENTS.compose.mode, "chat");
  assert.equal(ARRANGEMENTS.explore.mode, "explore");
  assert.equal(ARRANGEMENTS.inspect.mode, "graph");
  // Inspect is the wide one: it is the arrangement that shows the inspector beside the field.
  assert.ok(ARRANGEMENTS.inspect.dock > ARRANGEMENTS.compose.dock);
});

test("a round trip through storage keeps the desk", () => {
  const layout = {
    arrangement: "inspect" as const, rail: 240, dockOpen: false, dockCollapsed: true, dock: 440,
  };
  assert.deepEqual(readLayout(serializeLayout(layout)), layout);
});

test("the dock sheet is open unless storage says otherwise", () => {
  assert.equal(defaultLayout().dockOpen, true);
  assert.equal(readLayout(JSON.stringify({ dockOpen: false })).dockOpen, false);
  assert.equal(readLayout(JSON.stringify({ dockOpen: "no" })).dockOpen, true);
});

test("desktop dock collapse is opt-in and survives legacy storage", () => {
  assert.equal(defaultLayout().dockCollapsed, false);
  assert.equal(readLayout(JSON.stringify({ dock: 348 })).dockCollapsed, false);
  assert.equal(readLayout(JSON.stringify({ dockCollapsed: true })).dockCollapsed, true);
  assert.equal(readLayout(JSON.stringify({ dockCollapsed: "true" })).dockCollapsed, false);
});

test("serialisation clamps before writing", () => {
  const raw = serializeLayout({
    arrangement: "compose", rail: 4000, dockOpen: true, dockCollapsed: false, dock: 1,
  });
  const back = readLayout(raw);
  assert.equal(back.rail, RAIL_LIMITS.max);
  assert.equal(back.dock, DOCK_LIMITS.min);
});
