/**
 * Text-diff projection, executed with `node --test`.
 *
 *   npx esbuild tests/textDiff.test.ts --bundle --platform=node --format=esm \
 *     --outfile=/tmp/td.test.mjs && node --test /tmp/td.test.mjs
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { sideSegments } from "../src/lib/textDiff";

test("an all-equal diff is one plain segment on both sides", () => {
  const opcodes = [["equal", 0, 5, 0, 5]];
  assert.deepEqual(sideSegments("hello", opcodes, "a"), [
    { text: "hello", changed: false },
  ]);
  assert.deepEqual(sideSegments("hello", opcodes, "b"), [
    { text: "hello", changed: false },
  ]);
});

test("a replace marks the replaced span on both sides and leaves context plain", () => {
  const opcodes = [
    ["equal", 0, 1, 0, 1],
    ["replace", 1, 2, 1, 2],
    ["equal", 2, 3, 2, 3],
  ];
  assert.deepEqual(sideSegments("cat", opcodes, "a"), [
    { text: "c", changed: false },
    { text: "a", changed: true },
    { text: "t", changed: false },
  ]);
  assert.deepEqual(sideSegments("cot", opcodes, "b"), [
    { text: "c", changed: false },
    { text: "o", changed: true },
    { text: "t", changed: false },
  ]);
});

test("code-point offsets stay aligned across astral characters", () => {
  const opcodes = [
    ["equal", 0, 1, 0, 1],
    ["replace", 1, 2, 1, 2],
    ["equal", 2, 3, 2, 3],
  ];
  assert.deepEqual(sideSegments("a😀b", opcodes, "a"), [
    { text: "a", changed: false },
    { text: "😀", changed: true },
    { text: "b", changed: false },
  ]);
  assert.deepEqual(sideSegments("a😁b", opcodes, "b"), [
    { text: "a", changed: false },
    { text: "😁", changed: true },
    { text: "b", changed: false },
  ]);
});

test("an insert appears only on side B, marked", () => {
  const opcodes = [
    ["equal", 0, 1, 0, 1],
    ["insert", 1, 1, 1, 2],
    ["equal", 1, 2, 2, 3],
  ];
  assert.deepEqual(sideSegments("ab", opcodes, "a"), [
    { text: "ab", changed: false },
  ]);
  assert.deepEqual(sideSegments("axb", opcodes, "b"), [
    { text: "a", changed: false },
    { text: "x", changed: true },
    { text: "b", changed: false },
  ]);
});

test("a delete appears only on side A, marked", () => {
  const opcodes = [
    ["equal", 0, 1, 0, 1],
    ["delete", 1, 2, 1, 1],
    ["equal", 2, 3, 1, 2],
  ];
  assert.deepEqual(sideSegments("axb", opcodes, "a"), [
    { text: "a", changed: false },
    { text: "x", changed: true },
    { text: "b", changed: false },
  ]);
  assert.deepEqual(sideSegments("ab", opcodes, "b"), [
    { text: "ab", changed: false },
  ]);
});

test("malformed opcodes fall back to null so the caller can use the server strings", () => {
  assert.equal(sideSegments("hello", null, "a"), null);
  assert.equal(sideSegments("hello", [], "a"), null);
  assert.equal(sideSegments("hello", [["nope", 0, 1, 0, 1]], "a"), null);
  assert.equal(sideSegments("hello", [["equal", 0, 99, 0, 5]], "a"), null);
  assert.equal(sideSegments("hello", [["equal", 2, 1, 0, 1]], "a"), null);
});

function reconstruct(source: string, opcodes: unknown, side: "a" | "b") {
  const segments = sideSegments(source, opcodes, side);
  assert.ok(segments, `expected ${side} segments to be valid`);
  assert.equal(segments.map((segment) => segment.text).join(""), source);
  return segments;
}

test("empty strings have no segments when the opcode list is complete", () => {
  assert.deepEqual(reconstruct("", [], "a"), []);
  assert.deepEqual(reconstruct("", [], "b"), []);
});

test("a single character is one plain segment", () => {
  assert.deepEqual(reconstruct("x", [["equal", 0, 1, 0, 1]], "a"), [
    { text: "x", changed: false },
  ]);
});

test("insertions at the beginning and end preserve both sides", () => {
  const start = [["insert", 0, 0, 0, 1], ["equal", 0, 2, 1, 3]];
  assert.deepEqual(reconstruct("ab", start, "a"), [{ text: "ab", changed: false }]);
  assert.deepEqual(reconstruct("xab", start, "b"), [
    { text: "x", changed: true },
    { text: "ab", changed: false },
  ]);
  const end = [["equal", 0, 2, 0, 2], ["insert", 2, 2, 2, 3]];
  assert.deepEqual(reconstruct("ab", end, "a"), [{ text: "ab", changed: false }]);
  assert.deepEqual(reconstruct("abx", end, "b"), [
    { text: "ab", changed: false },
    { text: "x", changed: true },
  ]);
});

test("deletions at the beginning and end preserve both sides", () => {
  const start = [["delete", 0, 1, 0, 0], ["equal", 1, 3, 0, 2]];
  assert.deepEqual(reconstruct("xab", start, "a"), [
    { text: "x", changed: true },
    { text: "ab", changed: false },
  ]);
  assert.deepEqual(reconstruct("ab", start, "b"), [{ text: "ab", changed: false }]);
  const end = [["equal", 0, 2, 0, 2], ["delete", 2, 3, 2, 2]];
  assert.deepEqual(reconstruct("abx", end, "a"), [
    { text: "ab", changed: false },
    { text: "x", changed: true },
  ]);
  assert.deepEqual(reconstruct("ab", end, "b"), [{ text: "ab", changed: false }]);
});

test("a change inside a combining sequence marks the whole grapheme", () => {
  const source = "a\u0301b";
  const opcodes = [["equal", 0, 1, 0, 1], ["replace", 1, 2, 1, 2], ["equal", 2, 3, 2, 3]];
  assert.deepEqual(reconstruct(source, opcodes, "a"), [
    { text: "a\u0301", changed: true },
    { text: "b", changed: false },
  ]);
});

test("a change inside a ZWJ family marks the whole visible emoji", () => {
  const family = "\u{1F468}\u200D\u{1F469}\u200D\u{1F467}";
  const source = family + "x";
  const opcodes = [["equal", 0, 1, 0, 1], ["replace", 1, 2, 1, 2], ["equal", 2, 6, 2, 6]];
  assert.deepEqual(reconstruct(source, opcodes, "a"), [
    { text: family, changed: true },
    { text: "x", changed: false },
  ]);
});

test("a change inside a regional-indicator flag marks the whole flag", () => {
  const flag = "\u{1F1EF}\u{1F1F5}";
  const source = flag + "x";
  const opcodes = [["equal", 0, 1, 0, 1], ["replace", 1, 2, 1, 2], ["equal", 2, 3, 2, 3]];
  assert.deepEqual(reconstruct(source, opcodes, "a"), [
    { text: flag, changed: true },
    { text: "x", changed: false },
  ]);
});

test("a CRLF is never split into a changed CR and a plain LF", () => {
  const source = "a\r\nb";
  const opcodes = [["equal", 0, 1, 0, 1], ["replace", 1, 2, 1, 2], ["equal", 2, 4, 2, 4]];
  assert.deepEqual(reconstruct(source, opcodes, "a"), [
    { text: "a", changed: false },
    { text: "\r\n", changed: true },
    { text: "b", changed: false },
  ]);
});

test("adjacent changed regions merge into one segment", () => {
  const source = "aXYb";
  const opcodes = [
    ["equal", 0, 1, 0, 1],
    ["replace", 1, 2, 1, 2],
    ["replace", 2, 3, 2, 3],
    ["equal", 3, 4, 3, 4],
  ];
  assert.deepEqual(reconstruct(source, opcodes, "a"), [
    { text: "a", changed: false },
    { text: "XY", changed: true },
    { text: "b", changed: false },
  ]);
});

test("overlapping, incomplete and out-of-bounds ranges are rejected", () => {
  assert.equal(sideSegments("abc", [["equal", 0, 2, 0, 2], ["equal", 1, 3, 2, 3]], "a"), null);
  assert.equal(sideSegments("abc", [["equal", 0, 2, 0, 2]], "a"), null);
  assert.equal(sideSegments("abc", [["equal", 0, 4, 0, 3]], "a"), null);
  assert.equal(sideSegments("abc", [["equal", 0.5, 1, 0, 1]], "a"), null);
  assert.equal(sideSegments("abc", [["equal", -1, 1, 0, 1]], "a"), null);
  assert.equal(sideSegments("abc", [["bogus", 0, 1, 0, 1]], "a"), null);
  assert.equal(sideSegments("abc", [], "a"), null);
});

test("the code-point fallback still preserves the source exactly", () => {
  const descriptor = Object.getOwnPropertyDescriptor(Intl, "Segmenter");
  if (!descriptor?.configurable) return;
  const source = "a\u0301b";
  const opcodes = [["equal", 0, 1, 0, 1], ["replace", 1, 2, 1, 2], ["equal", 2, 3, 2, 3]];
  try {
    Object.defineProperty(Intl, "Segmenter", { value: undefined, configurable: true });
    assert.deepEqual(reconstruct(source, opcodes, "a"), [
      { text: "a", changed: false },
      { text: "\u0301", changed: true },
      { text: "b", changed: false },
    ]);
  } finally {
    Object.defineProperty(Intl, "Segmenter", descriptor);
  }
});
