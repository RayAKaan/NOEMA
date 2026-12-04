/**
 * Behavioural tests for the deep-link machine.
 *
 * Lives outside `src/` on purpose: this is a Node test, not application code, and the app
 * tsconfig (`include: ["src"]`) has no business typechecking `node:test` — which needs
 * `@types/node`, a dependency this project does not carry. Separating tests from sources is
 * what lets both be checked: the app by `tsc --noEmit`, this file by running it.
 *
 * Executed with the devDependency already in the lockfile (esbuild), so nothing is installed:
 *
 *     npx esbuild tests/deepLink.test.ts --bundle --platform=node --format=esm \
 *         --outfile=/tmp/deepLink.test.mjs && node --test /tmp/deepLink.test.mjs
 *
 * The structural half of this contract — every event handled, every state present, no throw —
 * is executed today by `tests/architecture/test_deep_link_machine.py`.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { apply, hashFor, INITIAL, noticeFor, parseHash, type LinkSnapshot } from "../src/state/deepLink";

function run(start: LinkSnapshot, ...events: Parameters<typeof apply>[1][]): LinkSnapshot {
  return events.reduce<LinkSnapshot>((snapshot, event) => apply(snapshot, event).snapshot, start);
}

test("parseHash accepts only #/c/<id>", () => {
  assert.equal(parseHash("#/c/c_123"), "c_123");
  assert.equal(parseHash("#/c/"), null);
  assert.equal(parseHash("#/x/c_123"), null);
  assert.equal(parseHash(""), null);
});

test("hashFor is the inverse of parseHash", () => {
  assert.equal(parseHash(hashFor("c_1")), "c_1");
  assert.equal(hashFor(null), "");
});

test("BOOT prefers the hash over a stored session", () => {
  const result = apply(INITIAL, { type: "BOOT", hash: "#/c/from_url", storedId: "from_storage" });
  assert.equal(result.snapshot.conversationId, "from_url");
  assert.equal(result.snapshot.origin, "hash");
  assert.deepEqual(result.effects.map((e) => e.kind), ["load"]);
});

test("BOOT restores from storage and rewrites the URL without a history entry", () => {
  const result = apply(INITIAL, { type: "BOOT", hash: "", storedId: "c_saved" });
  assert.equal(result.snapshot.conversationId, "c_saved");
  assert.deepEqual(result.effects.map((e) => e.kind), ["load", "replaceHash"]);
});

test("BOOT with neither starts empty", () => {
  const result = apply(INITIAL, { type: "BOOT", hash: "", storedId: null });
  assert.equal(result.snapshot.state, "EMPTY_NEW");
  assert.deepEqual(result.effects, []);
});

test("a successful load resolves and writes the URL", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const result = apply(start, { type: "LOADED", conversationId: "c_1", hidden: false, count: 3 });
  assert.equal(result.snapshot.state, "RESOLVED");
  assert.deepEqual(result.effects.map((e) => e.kind), ["writeStorage", "writeHash"]);
});

test("a hidden conversation resolves to HIDDEN, not to missing", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const snapshot = run(start, { type: "LOADED", conversationId: "c_1", hidden: true, count: 1 });
  assert.equal(snapshot.state, "HIDDEN");
  assert.match(noticeFor(snapshot), /hidden/);
});

test("a late response for a conversation the user has left is dropped", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const afterNav = apply(start, { type: "HASH_CHANGED", hash: "#/c/c_2" }).snapshot;
  const stale = apply(afterNav, { type: "LOADED", conversationId: "c_1", hidden: false, count: 9 });
  assert.equal(stale.snapshot.conversationId, "c_2");
  assert.equal(stale.snapshot.state, "UNRESOLVED");
  assert.deepEqual(stale.effects, []);
});

test("a missing conversation from the URL is UNRESOLVED and keeps the reason", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/ghost", storedId: null });
  const snapshot = run(start, { type: "NOT_FOUND", conversationId: "ghost" });
  assert.equal(snapshot.state, "UNRESOLVED");
  assert.match(snapshot.reason, /ghost/);
});

test("a stored draft id that was never generated into is not an error", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "", storedId: "c_draft" });
  const snapshot = run(start, { type: "NOT_FOUND", conversationId: "c_draft" });
  assert.equal(snapshot.state, "EMPTY_NEW");
  assert.equal(snapshot.reason, "");
});

test("a read-only store is OFFLINE, which is not the same as missing", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const snapshot = run(start, { type: "FORBIDDEN_ERROR", conversationId: "c_1" });
  assert.equal(snapshot.state, "OFFLINE");
  assert.match(noticeFor(snapshot), /not ready/);
});

test("a network failure keeps the URL it was asked for", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const snapshot = run(start, { type: "NETWORK_ERROR" });
  assert.equal(snapshot.state, "OFFLINE");
  assert.equal(snapshot.conversationId, "c_1");
});

test("dismissing offline returns to a state the user can act from", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const snapshot = run(start, { type: "NETWORK_ERROR" }, { type: "DISMISS_OFFLINE" });
  assert.equal(snapshot.state, "UNRESOLVED");
});

test("SELECT writes the hash and loads", () => {
  const result = apply(INITIAL, { type: "SELECT", conversationId: "c_9" });
  assert.deepEqual(result.effects.map((e) => e.kind), ["writeHash", "load"]);
  assert.equal(result.snapshot.conversationId, "c_9");
});

test("selecting the conversation already shown is a no-op", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null },
                    { type: "LOADED", conversationId: "c_1", hidden: false, count: 2 });
  const result = apply(start, { type: "SELECT", conversationId: "c_1" });
  assert.deepEqual(result.effects, []);
});

test("a new conversation clears the URL and storage", () => {
  const result = apply(INITIAL, { type: "NEW_CONVERSATION" });
  assert.equal(result.snapshot.conversationId, null);
  assert.deepEqual(result.effects.map((e) => e.kind), ["writeHash", "writeStorage"]);
});

test("hide and unhide move between HIDDEN and RESOLVED", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null },
                    { type: "LOADED", conversationId: "c_1", hidden: false, count: 1 });
  const hidden = run(start, { type: "HIDE" });
  assert.equal(hidden.state, "HIDDEN");
  assert.equal(run(hidden, { type: "UNHIDE" }).state, "RESOLVED");
});

test("BACK and FORWARD wait for the browser's HASH_CHANGED", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  assert.deepEqual(apply(start, { type: "BACK" }).effects, []);
  assert.deepEqual(apply(start, { type: "FORWARD" }).effects, []);
});

test("an empty conversation is EMPTY_NEW, not RESOLVED with no turns", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  const snapshot = run(start, { type: "LOADED", conversationId: "c_1", hidden: false, count: 0 });
  assert.equal(snapshot.state, "EMPTY_NEW");
});

test("RESET returns the initial snapshot", () => {
  const start = run(INITIAL, { type: "BOOT", hash: "#/c/c_1", storedId: null });
  assert.deepEqual(apply(start, { type: "RESET" }).snapshot, INITIAL);
});
