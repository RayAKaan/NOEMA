"""Phase 1.12 T8: static checks on the deep-link state machine.

There is no TypeScript test runner in this repository (`package.json` has none) and no compiler
in the implementation environment, so the machine's *behaviour* cannot be executed here. What
can be executed is its *shape*, and shape is where this file's two real risks live:

1. **An unhandled event.** The machine must answer every event the hook can emit; a missing
   `case` silently returns the previous snapshot, which is how "Back does nothing" ships.
2. **A missing state.** v2's contradiction was only resolvable by introducing a fifth state;
   if `UNRESOLVED` disappears, the contradiction comes back.

These are structural assertions over the source, not a substitute for running the reducer. The
behavioural suite lives in `web/tests/deepLink.test.ts` and runs wherever a TS runner exists.
"""
from __future__ import annotations

import re
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "web" / "src" / "state" / "deepLink.ts"

EXPECTED_STATES = {"RESOLVED", "HIDDEN", "UNRESOLVED", "EMPTY_NEW", "OFFLINE"}

EXPECTED_EVENTS = {
    "BOOT", "HASH_CHANGED", "LOADED", "NOT_FOUND", "FORBIDDEN_ERROR", "NETWORK_ERROR",
    "SELECT", "NEW_CONVERSATION", "HIDE", "UNHIDE", "DELETED_LAST_TURN", "RETRY_LOADED",
    "STORE_NOT_READY", "DISMISS_OFFLINE", "BACK", "FORWARD", "RESET",
}


def source() -> str:
    assert SOURCE.exists(), f"{SOURCE} is missing: the deep-link machine is not in the tree"
    return SOURCE.read_text(encoding='utf-8')


def declared_states(text: str) -> set[str]:
    block = re.search(r"export type LinkState =(.*?);\n", text, re.S)
    assert block, "LinkState union not found"
    return set(re.findall(r'\| "([A-Z_]+)"', block.group(1)))


def declared_events(text: str) -> set[str]:
    block = re.search(r"export type LinkEvent =(.*?);\n", text, re.S)
    assert block, "LinkEvent union not found"
    return set(re.findall(r'type:\s*"([A-Z_]+)"', block.group(1)))


def handled_events(text: str) -> set[str]:
    body = text[text.index("export function apply("):]
    return set(re.findall(r'case "([A-Z_]+)"', body))


# --------------------------------------------------------------------- states
def test_the_five_documented_states_exist():
    assert declared_states(source()) == EXPECTED_STATES


def test_unresolved_is_a_state_of_its_own():
    """v2 could not express "the URL names a conversation that is not here"."""
    assert "UNRESOLVED" in declared_states(source())


# --------------------------------------------------------------------- events
def test_every_event_the_hook_can_emit_is_handled():
    text = source()
    emitted = declared_events(text)
    handled = handled_events(text)
    missing = emitted - handled
    assert not missing, f"events declared but never handled: {sorted(missing)}"


def test_the_sixteen_documented_events_are_all_present():
    emitted = declared_events(source())
    assert EXPECTED_EVENTS <= emitted, f"missing: {sorted(EXPECTED_EVENTS - emitted)}"


def test_apply_is_total_and_does_not_throw():
    """An unknown (state, event) pair is ignored, never raised: a browser can deliver a
    HASH_CHANGED while an offline banner is up, and crashing to report that helps nobody."""
    text = source()
    body = text[text.index("export function apply("):text.index("export function noticeFor")]
    assert "throw " not in body
    assert "default:" in body


# ------------------------------------------------------------------ navigation
def test_the_hash_format_is_one_definition():
    text = source()
    assert 'const HASH_PREFIX = "#/c/";' in text
    assert "HASH_PREFIX" in text[text.index("export function parseHash"):][:400]


def test_boot_prefers_the_hash_over_stored_state():
    """A pasted link must win over the last session; the reverse makes links useless."""
    text = source()
    boot = text[text.index('case "BOOT"') : text.index('case "HASH_CHANGED"')]
    assert boot.index("parseHash") < boot.index("storedId")
    assert "restored from the last session" in boot


def test_a_stored_id_that_no_longer_exists_is_not_an_error():
    """A brand-new session generates a draft id that was never persisted; booting with it must
    land on EMPTY_NEW, not on a scary 'not found' notice."""
    text = source()
    not_found = text[text.index('case "NOT_FOUND"'):text.index('case "FORBIDDEN_ERROR"')]
    assert 'origin === "storage"' in not_found
    assert "EMPTY_NEW" in not_found


def test_a_stale_response_cannot_win():
    """The machine drops a LOADED for an id it has already navigated away from."""
    text = source()
    loaded = text[text.index('case "LOADED"'):text.index('case "NOT_FOUND"')]
    assert "conversationId !== snapshot.conversationId" in loaded


def test_every_state_has_notice_copy():
    text = source()
    notice = text[text.index("export function noticeFor"):]
    for state in EXPECTED_STATES:
        assert f'case "{state}"' in notice, f"{state} has no notice text"
