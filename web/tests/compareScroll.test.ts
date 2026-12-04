/**
 * Comparison scroll mapping, executed with `node --test`.
 *
 *   npx esbuild tests/compareScroll.test.ts --bundle --platform=node --format=esm \
 *     --outfile=/tmp/cs.test.mjs && node --test /tmp/cs.test.mjs
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { maxScrollTop, syncTargetTop } from "../src/state/compareScroll";

test("a pane that does not overflow reports no scroll range", () => {
  assert.equal(maxScrollTop({ scrollHeight: 300, clientHeight: 300 }), 0);
  assert.equal(maxScrollTop({ scrollHeight: 200, clientHeight: 300 }), 0);
  assert.equal(maxScrollTop({ scrollHeight: 800, clientHeight: 300 }), 500);
});

test("the same fraction lands in the same relative place, not the same pixel", () => {
  // Half way down a 1000px range is half way down a 400px range.
  assert.equal(syncTargetTop(500, 1000, 400), 200);
  // Top and bottom are exact.
  assert.equal(syncTargetTop(0, 1000, 400), 0);
  assert.equal(syncTargetTop(1000, 1000, 400), 400);
});

test("a target with no range does not throw or scroll", () => {
  assert.equal(syncTargetTop(500, 1000, 0), 0);
});

test("a source with no range maps to the top of the target", () => {
  assert.equal(syncTargetTop(0, 0, 400), 0);
});

test("an out-of-range value is clamped rather than amplified", () => {
  assert.equal(syncTargetTop(5000, 1000, 400), 400);
  assert.equal(syncTargetTop(-40, 1000, 400), 0);
});
