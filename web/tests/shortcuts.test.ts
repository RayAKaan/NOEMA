/**
 * Key ownership, executed with `node --test`.
 *
 * The important assertions are the negative ones: this module must not claim a key another
 * module already owns, and it must stay silent while the user is typing.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { isTypingTarget, resolveShortcut, SHORTCUTS } from "../src/state/shortcuts";

function key(k: string, extra: Record<string, unknown> = {}) {
  return { key: k, altKey: false, ctrlKey: false, metaKey: false, shiftKey: false, ...extra };
}

test("question mark opens the reference", () => {
  assert.equal(resolveShortcut(key("?")), "help");
  assert.equal(resolveShortcut(key("/", { shiftKey: true })), "help");
});

test("escape dismisses, even from a text field", () => {
  assert.equal(resolveShortcut(key("Escape", { target: { tagName: "TEXTAREA" } })), "dismiss");
});

test("digits belong to the surface and arrangement layers, not here", () => {
  for (const digit of ["1", "2", "3", "4"]) {
    assert.equal(resolveShortcut(key(digit)), null);
  }
  assert.equal(resolveShortcut(key("1", { altKey: true })), null);
});

test("nothing fires while typing", () => {
  assert.equal(resolveShortcut(key("?", { target: { tagName: "INPUT" } })), null);
  assert.equal(resolveShortcut(key("?", { target: { tagName: "TEXTAREA" } })), null);
  assert.equal(resolveShortcut(key("?", { target: { isContentEditable: true, tagName: "DIV" } })), null);
});

test("browser shortcuts are left alone", () => {
  for (const modifier of [{ metaKey: true }, { ctrlKey: true }, { altKey: true }]) {
    assert.equal(resolveShortcut(key("?", modifier)), null);
  }
});

test("typing-target detection covers the real elements", () => {
  assert.equal(isTypingTarget({ tagName: "INPUT" } as unknown as EventTarget), true);
  assert.equal(isTypingTarget({ tagName: "BUTTON" } as unknown as EventTarget), false);
  assert.equal(isTypingTarget(null), false);
});

test("the documented map has no duplicate key bindings", () => {
  const keys = SHORTCUTS.map((entry) => entry.keys);
  assert.equal(new Set(keys).size, keys.length);
  assert.ok(SHORTCUTS.every((entry) => entry.owner.length > 0));
});
