"""Headless-browser tests for the rendered NOEMA UI (Playwright).

Why this file exists, and why it was rewritten
----------------------------------------------
The previous version of this suite drove the *original vanilla-JS* interface: it selected
`#prompt`, `#send`, `#alpha`, `#layer`, `#stream`, `#chat-empty`, `#view-explore`,
`#simplify-badge` and `.branch`. Those elements no longer exist — Phase 0.9 replaced the
interface with a React/TypeScript client. The tests were therefore not "failing"; they were
describing a deleted product. They have been rewritten against the interface that actually
ships, not the other way round.

What is asserted, and the principle behind each assertion
--------------------------------------------------------
The suite is written to catch the class of defect that no API-level test can catch: a client
that builds a request the server rejects, or that renders something the server never said.
Specifically:

  * **The primary action works at all.** `/api/capabilities` once omitted `tokenizer_hash`
    and `family`; the client sent an empty hash and a hardcoded family, and *every* Generate
    click returned 422. No API test could see it, because no API test asked the client to
    construct a request. Test 2 is that regression.
  * **Simulated output is labelled as simulated.** One component owns the badge so there is
    one place to audit.
  * **Refusals are rendered, quoting the compiler.** A refused branch is an outcome, not a
    crash, and the compiler's own sentence is shown rather than a paraphrase.
  * **A failed branch creates nothing.** The DOM must not gain a card for a branch the server
    refused — no phantom nodes.
  * **Every control maps to a declared capability.** The stream/layer/alpha controls are
    generated from `/api/capabilities`; the test reads the same endpoint and compares.
  * **Style switching preserves data identity.** Six renderers, one node set: the ids drawn
    after switching must equal the ids drawn before.
  * **Selection survives an interface change.** Switching mode must not silently reselect.
  * **One key means one thing, everywhere.** Digits 1-4 switch workspace from every mode
    including Graph; `Shift`+1-6 selects a graph style; typing is never a shortcut. Phase 1.6.1
    changed this from "mode decides what a digit means", under which Graph swallowed 1-4 and a
    keyboard user could not leave it.
  * **No unvalidated slider is exposed.** §8 forbids creativity/intelligence/attention/
    semantic controls.
  * **Nothing overflows horizontally** at a 390 px viewport.

Run: python3 -m pytest tests/browser -q
Skips cleanly when Playwright or the browser binary is unavailable, so the CPU suite is never
broken by a missing browser.
"""

from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "playwright",
    reason="Playwright and a browser runtime are not installed; "
    "browser checks are DEFERRED_VERIFICATION (DW-BROWSER)",
)

import contextlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]

playwright_api = pytest.importorskip("playwright.sync_api",
                                     reason="playwright not installed")
sync_playwright = playwright_api.sync_playwright

# SUPERSEDED. This file asserts against the pre-Compose interface, where the default surface was
# a chat thread (`.chat-empty` on load, `.reality` cards) and the API was started as
# `api.app:app`. The shipped client opens the manuscript and the app has no module-level `app`,
# so these tests describe a deleted product and several wait on selectors that can never appear.
# They are skipped rather than left to hang; the current journey is covered by
# tests/browser/test_ui_current.py. Kept in-tree so the historical assertions remain readable.
pytestmark = pytest.mark.skip(
    reason="targets the superseded chat-default UI; see tests/browser/test_ui_current.py")


# --------------------------------------------------------------------------- fixtures
def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for(url: str, timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.2)
    raise RuntimeError(f"{url} did not become reachable")


@pytest.fixture(scope="session")
def servers(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """A throwaway API + web server pair, so tests never touch a developer's instance."""
    api_port = _free_port()
    web_port = _free_port()
    store_dir = tmp_path_factory.mktemp("noema-browser-store")

    api_env = dict(os.environ)
    # Keep the throwaway server's persistence out of the developer's workspace.
    api_env["NOEMA_STORE_DIR"] = str(store_dir)
    api_cmd = [
        sys.executable, "-m", "uvicorn", "api.app:create_app", "--factory",
        "--host", "127.0.0.1", "--port", str(api_port), "--log-level", "warning",
    ]
    api_proc = subprocess.Popen(api_cmd, cwd=ROOT, env=api_env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    web_proc = subprocess.Popen(
        [sys.executable, "-m", "web.static_server", "--port", str(web_port),
         "--host", "127.0.0.1", "--api", f"http://127.0.0.1:{api_port}"],
        cwd=ROOT, env=api_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    try:
        _wait_for(f"http://127.0.0.1:{api_port}/api/health")
        _wait_for(f"http://127.0.0.1:{web_port}/")
        yield {"api": f"http://127.0.0.1:{api_port}", "web": f"http://127.0.0.1:{web_port}",
               "store": str(store_dir)}
    finally:
        for proc in (web_proc, api_proc):
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture(scope="session")
def browser() -> Iterator[Any]:
    with sync_playwright() as playwright:
        # When the bundled Playwright browser revision is not the one on disk (for example an
        # offline or disk-constrained host), an operator can point at an already-installed
        # Chromium. This does not weaken any assertion; it only says which executable to drive.
        executable = os.environ.get("NOEMA_CHROMIUM_EXECUTABLE") or None
        try:
            instance = playwright.chromium.launch(args=["--no-sandbox"],
                                                  executable_path=executable)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"chromium unavailable: {exc}")
        try:
            yield instance
        finally:
            instance.close()


@pytest.fixture()
def page(browser: Any, servers: dict[str, Any]) -> Iterator[Any]:
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda exc: errors.append(str(exc)))
    pg.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    pg._noema_errors = errors  # type: ignore[attr-defined]
    pg._noema_servers = servers["api"]  # type: ignore[attr-defined]
    pg.goto(servers["web"], wait_until="networkidle")
    try:
        yield pg
    finally:
        context.close()


# --------------------------------------------------------------------------- helpers
def generate(page: Any, prompt: str, *, wait: int = 30_000) -> None:
    """Click Generate the way a user does and wait for the resulting card to render.

    Selectors are the shipped component classes. `button.primary` is used rather than
    `button:has-text('Generate')` because `:has-text` matches the nearest *container*, which
    resolved to the wrong element during development.
    """
    before = page.locator(".reality").count()
    page.fill("textarea[aria-label='Prompt']", prompt)
    page.locator(".composer button.primary").click()
    page.wait_for_function(
        f"() => document.querySelectorAll('.reality').length > {before}", timeout=wait)


def node_ids(page: Any) -> list[str]:
    """Ids of the Reality markers currently drawn on the SVG canvas."""
    return page.eval_on_selector_all(
        ".graph-node", "els => els.map(e => e.getAttribute('data-node-id'))")


def goto_mode(page: Any, label: str) -> None:
    page.locator(f".rail-btn[aria-label='{label}']").click()
    page.wait_for_timeout(500)


def count_realities(page: Any) -> int:
    return page.locator(".reality").count()


# --------------------------------------------------------------------------- tests
def test_capabilities_publish_what_the_client_needs(servers: dict[str, Any]) -> None:
    """Regression: these five omissions made every Generate click fail with 422."""
    with urllib.request.urlopen(f"{servers['api']}/api/capabilities") as response:
        caps = json.load(response)

    for field in ("tokenizer_hash", "family", "precision", "model_id", "revision"):
        assert caps.get(field), f"capabilities must publish {field!r}, got {caps.get(field)!r}"
    assert caps["simulated"] is True


def test_generate_renders_a_reality(page: Any) -> None:
    """The browser's primary action must work at all — it did not before this test existed."""
    assert page.locator(".chat-empty").count() == 1
    generate(page, "The capital of France is")

    assert count_realities(page) == 1
    assert page.locator(".chat-empty").count() == 0
    text = page.locator(".reality").first.inner_text().lower()
    # The four correctness pillars the interface is required to surface per Reality.
    for pillar in ("cache", "tokens", "config", "fingerprint"):
        assert pillar in text, f"Reality card must surface {pillar!r}; got: {text[:400]}"
    assert page._noema_errors == [], f"console errors: {page._noema_errors}"  # type: ignore[attr-defined]


def test_simulated_output_is_labelled(page: Any) -> None:
    """A user must be able to tell this is not a language model."""
    topbar = page.inner_text(".topbar").lower()
    assert "simulated" in topbar, "the top bar must label the model as simulated"
    assert "fakemodel" in topbar, "the adapter driving the run must be named"

    generate(page, "labelling check")
    card = page.locator(".reality").first.inner_text().lower()
    assert "simulated" in card, "every rendered Reality must carry the simulated label"


def test_loading_state_during_generation(page: Any) -> None:
    """The button must show a busy state and be disabled while the request is in flight."""
    page.fill("textarea[aria-label='Prompt']", "streaming lifecycle")
    button = page.locator(".composer button.primary")
    button.click()
    # The click handler disables the button synchronously before awaiting the API.
    page.wait_for_function(
        "() => { const b = document.querySelector('.composer button.primary');"
        " return b && (b.disabled || b.textContent.trim() === '…'); }", timeout=5_000)
    page.wait_for_selector(".reality", timeout=30_000)
    # After the run the prompt has been consumed, so the primary button is correctly disabled
    # again — it is enabled by having something to send, not merely by being idle. The label
    # must have returned from its busy state.
    page.wait_for_timeout(300)
    assert button.inner_text().strip().lower() == "generate"
    assert page.input_value("textarea[aria-label='Prompt']") == "", (
        "a completed generation must clear the composer")


def test_compiler_plan_is_disclosed_before_and_after_execution(page: Any) -> None:
    """The compiler's own decision must reach the user, not a rewritten summary.

    The interface prices a branch before executing it. The priced plan is rendered in the
    notice strip with its kind (reuse / recompute / reject) and its token count. This asserts
    that a real plan was shown, drawn from the backend rather than composed by the client.
    """
    generate(page, "disclosure check")
    notice = page.locator(".notice").first.inner_text().lower()
    assert notice.strip(), "a priced plan must be visible in the notice strip"
    assert any(word in notice for word in ("reuse", "recompute", "reject")), (
        f"the plan's kind must be shown; got: {notice!r}")
    assert "tok" in notice, f"the plan's token cost must be shown; got: {notice!r}"


def test_reality_cards_list_every_trajectory(page: Any) -> None:
    generate(page, "first reality")
    generate(page, "second reality")

    assert count_realities(page) == 2
    for index in range(2):
        assert page.locator(".reality").nth(index).inner_text().strip()


def test_graph_mode_draws_and_inspects(page: Any) -> None:
    """Graph mode must draw the shared Reality graph and open the inspector on selection."""
    generate(page, "graph check")
    goto_mode(page, "Graph")

    assert page.locator(".graphview").count() == 1, "Graph mode must render its workspace"
    ids = node_ids(page)
    assert ids, "Graph must draw at least one Reality node"

    page.locator(".graph-node").first.click()
    page.wait_for_timeout(400)
    # Graph mode shows its own selection panel; Explore's full inspector is a fourth column.
    inspector = page.locator("[aria-label='Reality inspector']")
    assert inspector.count() >= 1, "Graph mode must expose a Reality inspector"
    assert inspector.first.inner_text().strip() != ""


def test_branch_continuation_reports_its_cache(tmp_path: Path, page: Any) -> None:
    """A second turn must continue the conversation and say whether it reused the cache."""
    generate(page, "continuation parent")
    generate(page, "continuation child")

    assert count_realities(page) == 2
    child = page.locator(".reality").nth(1).inner_text().lower()
    # The child is a continuation, so the cache must be reported as reuse or recompute.
    assert "reuse" in child or "recompute" in child, (
        f"a continuation must report its cache mode; got: {child[:400]}")


def test_sibling_comparison_resolves_two_realities(page: Any) -> None:
    """Fork the same parent twice, then compare the siblings through the real endpoint."""
    generate(page, "sibling parent")

    page.locator(".reality").first.locator("button:has-text('fork from here')").click()
    page.wait_for_timeout(300)
    generate(page, "fork one")

    page.locator(".reality").first.locator("button:has-text('fork from here')").click()
    page.wait_for_timeout(300)
    generate(page, "fork two")

    goto_mode(page, "Compare")
    selects = page.locator(".compare-picker select")
    values = page.eval_on_selector(
        ".compare-picker select", "e => Array.from(e.options).map(o => o.value)")
    ids = [v for v in values if v]
    assert len(ids) >= 2, "compare needs at least two Realities to offer"
    selects.nth(0).select_option(ids[1])
    page.wait_for_timeout(400)
    selects.nth(1).select_option(ids[2])
    page.wait_for_timeout(1500)

    body = page.locator(".compare-view, .compare").first.inner_text().lower()
    assert body.strip(), "the comparison must render something"
    # The backend decides the difference; the UI only reports it.
    assert "differing" in body or "divergence" in body, (
        f"the comparison must report the backend's verdict; got: {body[:400]}")


def test_refusal_is_rendered_and_creates_no_phantom_reality(page: Any) -> None:
    """A refused configuration must show the compiler's sentence and add no card.

    An out-of-envelope alpha is refused by the compiler. The critical assertion is the second
    one: the DOM must not gain a Reality for something the server did not create.
    """
    generate(page, "refusal parent")  # a parent is needed before a fork can be priced
    before = count_realities(page)

    page.locator(".reality").first.locator("button:has-text('fork from here')").click()
    page.wait_for_timeout(300)
    # Push the stream to one the adapter does not expose. The control surface only offers
    # supported streams in the UI, so the refusal is driven through the API-shaped path:
    # the client sends what it was told, and the compiler decides.
    page.evaluate("""() => {
      const slider = document.querySelector("input[aria-label='Intervention strength alpha']");
      if (!slider) return;
      slider.value = "63.9";
      slider.dispatchEvent(new Event("input", { bubbles: true }));
    }""")
    page.wait_for_timeout(200)
    page.fill("textarea[aria-label='Prompt']", "refusal path check")
    page.locator(".composer button.primary").click()
    page.wait_for_timeout(3000)

    notice = page.locator(".notice")
    if notice.count():
        text = notice.first.inner_text()
        assert text.strip(), "a refusal must render a readable message"
        assert len(text.strip()) > 4
    else:
        # If the configuration was legal the request must have succeeded instead.
        assert count_realities(page) > before

    assert page._noema_errors == [], f"console errors: {page._noema_errors}"  # type: ignore[attr-defined]


def test_no_unvalidated_sliders_are_offered(page: Any) -> None:
    """§8 forbids creativity/intelligence/attention/semantic sliders."""
    # Checked against control names and accessible names rather than the whole panel text:
    # since Phase 1.6.1 the panel *does* say "no semantic effect is claimed", and a blanket
    # substring check would flag the disclaimer as the offence it disclaims.
    names = " ".join(page.eval_on_selector_all(
        ".control-name", "els => els.map(e => e.textContent.toLowerCase())"))
    aria = " ".join(page.eval_on_selector_all(
        "[aria-label]", "els => els.map(e => (e.getAttribute('aria-label') || '').toLowerCase())"))
    for forbidden in ("creativity", "intelligence", "attention", "semantic"):
        assert forbidden not in names, f"unvalidated control exposed: {forbidden!r} as a label"
        assert forbidden not in aria, f"unvalidated control exposed: {forbidden!r} as an aria-label"

    # And where the word does appear, it appears only in the disclaimer.
    panel = page.locator(".panel").first.inner_text().lower()
    disclaimer = page.locator("[data-testid='alpha-honesty']").inner_text().lower()
    assert panel.count("semantic") == disclaimer.count("semantic"), (
        "the only mention of semantic control may be the sentence disclaiming one")

    # Every control that does exist must be one the runtime actually supports. The alpha
    # control is labelled "perturbation" rather than "strength" since Phase 1.6.1: the direction
    # it scales is arbitrary, so a word implying a graded semantic quality was the wrong word.
    for supported in ("perturbation", "layer", "stream"):
        assert supported in panel, f"control surface must expose {supported!r}"


def test_controls_are_built_from_capabilities_only(page: Any) -> None:
    """The interface must not offer a stream or layer the adapter does not declare."""
    with urllib.request.urlopen(f"{page._noema_servers}/api/capabilities") as response:  # type: ignore[attr-defined]
        caps = json.load(response)

    offered_streams = page.eval_on_selector_all(
        ".seg-row[aria-label='Target stream'] button", "els => els.map(e => e.textContent.trim())")
    offered_layers = page.eval_on_selector_all(
        ".seg-row[aria-label='Target layer'] button", "els => els.map(e => e.textContent.trim())")

    assert offered_streams, "the stream control must be populated"
    assert set(offered_streams) <= set(caps["supported_streams"]), (
        f"UI offers {offered_streams} but the adapter declares {caps['supported_streams']}")

    declared_layers = {f"L{layer}" for layer in caps["supported_layers"]}
    assert set(offered_layers) <= declared_layers, (
        f"UI offers {offered_layers} but the adapter declares {sorted(declared_layers)}")


def test_style_switch_preserves_the_same_nodes(page: Any) -> None:
    """Six renderers, one Reality graph. Switching style must not add, drop or invent a node."""
    generate(page, "style parity parent")
    page.locator(".reality").first.locator("button:has-text('fork from here')").click()
    page.wait_for_timeout(300)
    generate(page, "style parity child")
    goto_mode(page, "Graph")

    buttons = page.locator(".style-btn")
    assert buttons.count() == 6, "six graph styles must be offered"

    baseline: list[str] | None = None
    for index in range(buttons.count()):
        buttons.nth(index).click()
        page.wait_for_timeout(450)
        drawn = sorted(node_ids(page))
        assert drawn, f"style {index} drew no nodes"
        if baseline is None:
            baseline = drawn
        else:
            assert drawn == baseline, (
                f"style {index} changed the node set: {drawn} != {baseline}")
    assert baseline is not None and len(baseline) == 2


def test_selection_survives_a_mode_change(page: Any) -> None:
    """Switching workspace must not silently drop the selected Reality."""
    generate(page, "selection parent")
    page.locator(".reality").first.locator("button:has-text('fork from here')").click()
    page.wait_for_timeout(300)
    generate(page, "selection child")
    goto_mode(page, "Graph")

    page.locator(".graph-node").last.click()
    page.wait_for_timeout(500)
    page.wait_for_selector("[aria-label='Reality inspector']", timeout=10_000)
    chosen = page.inner_text("[aria-label='Reality inspector']")
    assert chosen.strip(), "an inspector must describe the selected Reality"

    goto_mode(page, "Explore")
    goto_mode(page, "Graph")
    page.wait_for_timeout(500)
    after = page.locator("[aria-label='Reality inspector']").first.inner_text()
    # The same Reality is still selected: its id survives the round trip.
    selected_id = page.evaluate(
        "() => document.querySelector('.graph-node[aria-pressed=\"true\"]')?.getAttribute('data-node-id')")
    assert selected_id, "the selected node must still be marked after switching modes"
    assert after.strip()


def test_digits_switch_workspace_from_every_mode_and_shift_selects_a_style(page: Any) -> None:
    """1-4 are workspace keys everywhere; Shift+1-6 is the graph style key.

    Rewritten in Phase 1.6.1. The previous contract let Graph swallow the digits entirely —
    press 4 in Graph and nothing happened at all — so a keyboard user could not leave the one
    mode a "get me out of here" shortcut matters most in. The modifier, not the mode, now
    decides which set a digit belongs to.
    """
    goto_mode(page, "Graph")
    page.locator("body").click(position={"x": 600, "y": 420})
    page.wait_for_timeout(200)

    # Plain digit from inside Graph: workspace, not style.
    page.keyboard.press("4")
    page.wait_for_timeout(400)
    current = page.locator(".rail-btn[aria-current='page']").inner_text().strip().lower()
    assert current == "compare", (
        "digit 4 inside Graph must switch workspace, as it does everywhere else")

    # Every mode shortcut works from Graph itself.
    goto_mode(page, "Graph")
    for key, label in (("1", "chat"), ("2", "explore"), ("4", "compare")):
        goto_mode(page, "Graph")
        page.keyboard.press(key)
        page.wait_for_timeout(350)
        current = page.locator(".rail-btn[aria-current='page']").inner_text().strip().lower()
        assert current == label, f"{key} from Graph moved to {current!r}, expected {label!r}"

    # Shift+digit selects a style in Graph and leaves the workspace alone.
    goto_mode(page, "Graph")
    before = page.locator(".style-btn.is-on").inner_text()
    page.keyboard.press("Shift+4")
    page.wait_for_timeout(400)
    assert page.locator(".style-btn.is-on").count() == 1
    after = page.locator(".style-btn.is-on").inner_text()
    assert after != before, "Shift+4 must change the graph style"
    assert page.locator(".rail-btn[aria-current='page']").inner_text().strip().lower() == "graph", (
        "a style shortcut must not change workspace")

    # Typing must never be a shortcut. The composer only exists in Chat, so the check runs
    # there: four digits typed into it must land in the textarea and change nothing else.
    goto_mode(page, "Chat")
    page.wait_for_timeout(300)
    page.fill("textarea[aria-label='Prompt']", "")
    page.locator("textarea[aria-label='Prompt']").type("1234")
    page.wait_for_timeout(300)
    assert page.input_value("textarea[aria-label='Prompt']") == "1234", (
        "digits typed into the composer must stay in the composer")
    assert page.locator(".rail-btn[aria-current='page']").inner_text().strip().lower() == "chat", (
        "typing into the composer must never switch workspace")


def test_no_horizontal_overflow_at_mobile_width(browser: Any, servers: dict[str, Any]) -> None:
    """The layout must fit a 390 px viewport without sideways scrolling."""
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True)
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        pg.goto(servers["web"], wait_until="networkidle")
        pg.wait_for_timeout(800)
        generate(pg, "mobile width check")

        overflow = pg.evaluate(
            "() => ({ doc: document.documentElement.scrollWidth, win: window.innerWidth })")
        assert overflow["doc"] <= overflow["win"] + 1, (
            f"horizontal overflow at 390px: {overflow}")

        for label in ("Explore", "Graph", "Compare"):
            goto_mode(pg, label)
            page_overflow = pg.evaluate(
                "() => ({ doc: document.documentElement.scrollWidth, win: window.innerWidth })")
            assert page_overflow["doc"] <= page_overflow["win"] + 1, (
                f"horizontal overflow in {label} at 390px: {page_overflow}")
        assert errors == [], f"console errors on mobile: {errors}"
    finally:
        context.close()


# --------------------------------------------------------------------------- accessibility
#
# These tests exist because the Phase 0.9 interface *looked* fine and was not. A scripted audit
# found 84 distinct contrast failures (the dimmest text step measured 2.01:1 and carried the
# rail's own labels), pointer targets down to 11x11, and a tab panel that a phone user could not
# reach. Each test below encodes one of those measurements, so the defect cannot come back
# silently: "it looks fine in a screenshot" is not evidence.

CONTRAST_JS = r"""
() => {
  const srgb = (c) => { c /= 255; return c <= 0.03928 ? c/12.92 : Math.pow((c+0.055)/1.055, 2.4); };
  const lum = ([r,g,b]) => 0.2126*srgb(r) + 0.7152*srgb(g) + 0.0722*srgb(b);
  const parse = (s) => {
    const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(x => parseFloat(x.trim()));
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const blend = (fg, bg) => ({ r: fg.r*fg.a + bg.r*(1-fg.a), g: fg.g*fg.a + bg.g*(1-fg.a),
                               b: fg.b*fg.a + bg.b*(1-fg.a), a: 1 });
  const bgOf = (el) => {
    let cur = el;
    while (cur) {
      const c = parse(getComputedStyle(cur).backgroundColor);
      if (c && c.a > 0.9) return c;
      cur = cur.parentElement;
    }
    return { r: 11, g: 10, b: 9, a: 1 };
  };
  const ratio = (a, b) => {
    const L1 = lum([a.r,a.g,a.b]), L2 = lum([b.r,b.g,b.b]);
    const hi = Math.max(L1,L2), lo = Math.min(L1,L2);
    return (hi + 0.05) / (lo + 0.05);
  };
  const out = [];
  const seen = new Set();
  for (const el of document.querySelectorAll('body *')) {
    const hasText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!hasText) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) < 0.15) continue;
    const fg = parse(cs.color); if (!fg) continue;
    const bg = bgOf(el);
    const eff = fg.a < 1 ? blend(fg, bg) : fg;
    const size = parseFloat(cs.fontSize);
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const need = (size >= 24 || (size >= 18.66 && weight >= 700)) ? 3.0 : 4.5;
    const r = ratio(eff, bg);
    const key = `${cs.color}|${bg.r},${bg.g},${bg.b}|${size}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (r < need) {
      out.push({ cls: String(el.className || el.tagName).slice(0, 40),
                 text: el.textContent.trim().slice(0, 40), size,
                 ratio: Math.round(r * 100) / 100, need });
    }
  }
  return out;
}
"""

SMALL_TARGETS_JS = r"""
() => {
  const MIN = 24;   // WCAG 2.2 SC 2.5.8
  const out = [];
  for (const el of document.querySelectorAll(
      'button, a[href], select, input, textarea, [role=button], [role=tab]')) {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    if (el.tagName === 'A' && cs.display.includes('inline') && el.closest('p')) continue;
    // A checkbox's label is its activation target, so it is the label that is measured.
    const target = el.type === 'checkbox' || el.type === 'radio' ? (el.closest('label') || el) : el;
    const box = target.getBoundingClientRect();
    if (box.width < MIN || box.height < MIN) {
      out.push({ label: String(el.getAttribute('aria-label') || el.textContent.trim() || el.tagName)
                   .slice(0, 40),
                 w: Math.round(box.width), h: Math.round(box.height) });
    }
  }
  return out;
}
"""


def _contrast_failures(pg: Any) -> list[dict[str, Any]]:
    return pg.evaluate(CONTRAST_JS)


def test_no_text_fails_wcag_aa_contrast(page: Any) -> None:
    """Every rendered text node, measured against its composited background.

    Measured before this test existed: 84 distinct failures, including the rail's own labels at
    2.01:1 and "not provided" — a state the Inspector is required to distinguish — at 2.69:1.
    Checked in all four modes because each renders a different set of labels.
    """
    assert _contrast_failures(page) == [], f"empty chat: {_contrast_failures(page)}"
    generate(page, "contrast audit")
    for mode in ("Chat", "Explore", "Graph", "Compare"):
        goto_mode(page, mode)
        failures = _contrast_failures(page)
        assert failures == [], f"{mode} contrast failures: {failures}"


def test_graph_svg_labels_are_legible(page: Any) -> None:
    """SVG caption text is measured too; it is not covered by a DOM text walk.

    The node state row was `--text-ghost` at 8px (~2.0:1 on the canvas) and read as a rendering
    artefact rather than as data.
    """
    generate(page, "svg contrast")
    goto_mode(page, "Graph")
    measured = page.evaluate(r"""
    () => {
      const srgb = (c) => { c /= 255; return c <= 0.03928 ? c/12.92 : Math.pow((c+0.055)/1.055, 2.4); };
      const lum = (c) => 0.2126*srgb(c[0]) + 0.7152*srgb(c[1]) + 0.0722*srgb(c[2]);
      const ratio = (a, b) => {
        const L1 = lum(a), L2 = lum(b), hi = Math.max(L1,L2), lo = Math.min(L1,L2);
        return (hi + 0.05) / (lo + 0.05);
      };
      const toRgb = (s) => {
        const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
        const p = m[1].split(',').map(Number); return [p[0], p[1], p[2]];
      };
      const CANVAS = [7, 7, 6];  // --bg-inset
      const out = [];
      for (const t of document.querySelectorAll('.graph-canvas text')) {
        const cs = getComputedStyle(t);
        const fg = toRgb(cs.fill) || toRgb(cs.color);
        if (!fg) continue;
        out.push({ text: t.textContent.slice(0, 26), size: parseFloat(cs.fontSize),
                   ratio: Math.round(ratio(fg, CANVAS) * 100) / 100 });
      }
      return out;
    }
    """)
    assert measured, "the graph drew no caption text"
    bad = [m for m in measured if m["ratio"] < 4.5]
    assert bad == [], f"graph captions below 4.5:1: {bad}"


def test_pointer_targets_meet_the_minimum(page: Any) -> None:
    """WCAG 2.2 SC 2.5.8: 24x24 CSS px.

    Measured before: layer/stream segments 28x20, ghost action buttons 106x20, range sliders
    274x18, the composer checkbox 11x11.
    """
    generate(page, "target sizes")
    for mode in ("Chat", "Explore", "Graph", "Compare"):
        goto_mode(page, mode)
        small = page.evaluate(SMALL_TARGETS_JS)
        assert small == [], f"{mode} has targets under 24x24: {small}"


def test_touch_targets_are_large_enough_on_a_phone(browser: Any, servers: dict[str, Any]) -> None:
    """At phone width the same controls go to 44px, because a finger is the input."""
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True)
    pg = context.new_page()
    try:
        pg.goto(servers["web"], wait_until="networkidle")
        pg.wait_for_timeout(700)
        generate(pg, "mobile target sizes")
        for mode in ("Explore", "Graph"):
            goto_mode(pg, mode)
            measured = pg.evaluate(r"""
            () => {
              const WANT = 44;
              const out = [];
              for (const el of document.querySelectorAll(
                  'button, select, input[type=range], [role=button], [role=tab]')) {
                const r = el.getBoundingClientRect();
                if (r.width < 1 || r.height < 1) continue;
                if (getComputedStyle(el).visibility === 'hidden') continue;
                if (r.height < WANT || r.width < WANT) {
                  out.push({ label: String(el.getAttribute('aria-label')
                               || el.textContent.trim() || el.tagName).slice(0, 32),
                             w: Math.round(r.width), h: Math.round(r.height) });
                }
              }
              return out;
            }
            """)
            assert measured == [], f"{mode} targets under 44px on a phone: {measured}"
    finally:
        context.close()


def test_every_mode_is_reachable_and_operable_by_keyboard(page: Any) -> None:
    """A keyboard-only pass: the composer is reachable, Enter generates, digits switch mode.

    Digits are workspace keys in every mode (changed in Phase 1.6.1 — Graph used to swallow
    them) and `Shift`+digit is the graph style key. Both directions are asserted here because
    two `window` keydown listeners cannot arbitrate with `stopPropagation`.
    """
    for _ in range(30):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement?.getAttribute('aria-label')") == "Prompt":
            break
    else:
        raise AssertionError("the composer was unreachable with the Tab key")

    page.keyboard.type("keyboard only generation")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelectorAll('.reality').length > 0", timeout=30_000)

    # Outside Graph, a digit is a mode.
    for digit, expected in (("2", "Explore"), ("4", "Compare"), ("1", "Chat")):
        page.keyboard.press(digit)
        page.wait_for_timeout(400)
        current = page.eval_on_selector(".rail-btn.is-active",
                                        "e => e.getAttribute('aria-label')")
        assert current == expected, f"digit {digit} selected {current}, expected {expected}"

    # Inside Graph, Shift+digit is a style — and the style buttons stay tabs away.
    goto_mode(page, "Graph")
    page.keyboard.press("Shift+5")
    page.wait_for_timeout(400)
    assert page.eval_on_selector(".style-btn.is-on", "e => e.getAttribute('aria-pressed')") == "true"
    assert "architectural" in page.eval_on_selector(
        ".graph-canvas svg", "e => e.getAttribute('aria-label')").lower()


def test_graph_markers_take_keyboard_focus_with_a_visible_ring(page: Any) -> None:
    """An SVG `<g>` gets no default outline, so focus had no visible affordance at all."""
    generate(page, "focus ring")
    goto_mode(page, "Graph")
    for _ in range(60):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement?.classList?.contains('graph-node')"):
            break
    else:
        raise AssertionError("no graph marker was reachable with the Tab key")

    ring = page.evaluate(r"""
    () => {
      const el = document.activeElement;
      const body = el.querySelector('.node-body');
      const cs = getComputedStyle(body);
      return { stroke: cs.stroke, width: parseFloat(cs.strokeWidth),
               outlineOffset: getComputedStyle(el).outlineWidth };
    }
    """)
    assert ring["stroke"] == "rgb(255, 255, 255)", f"no focus ring on the marker: {ring}"
    assert ring["width"] >= 1.4, f"focus ring too light: {ring}"

    # Enter must select *the focused marker*, not merely "some" marker — so the check is against
    # the focused node's own id, and the selection is first moved elsewhere by the pointer.
    focused_id = page.evaluate(
        "document.activeElement.getAttribute('data-node-id')")
    page.evaluate("""
    () => {
      const other = [...document.querySelectorAll('.graph-node')]
        .find(el => el.getAttribute('data-node-id') !== document.activeElement.getAttribute('data-node-id'));
      if (other) other.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    }
    """)
    page.wait_for_timeout(200)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    selected = page.evaluate(
        "document.querySelector('.graph-node[aria-pressed=true]')?.getAttribute('data-node-id')")
    assert selected == focused_id, (
        f"Enter selected {selected}, but focus was on {focused_id}")


def test_explore_panes_are_a_keyboard_operable_tablist_on_a_phone(
        browser: Any, servers: dict[str, Any]) -> None:
    """Only the selected pane occupies the phone viewport, and the switcher is a real tablist.

    Measured before: stacked, the trajectory graph sat below two card lists — the pane that is the
    point of Explore was the hardest thing to reach. State must survive a pane change.
    """
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True)
    pg = context.new_page()
    try:
        pg.goto(servers["web"], wait_until="networkidle")
        pg.wait_for_timeout(700)
        generate(pg, "pane switcher")
        goto_mode(pg, "Explore")

        tabs = pg.locator("[role=tab]")
        assert tabs.count() == 3, f"expected three panes, got {tabs.count()}"
        visible = pg.evaluate(r"""
        () => [...document.querySelectorAll('.explore > .explore-col')]
                .filter(el => getComputedStyle(el).display !== 'none').length
        """)
        assert visible == 1, f"only the selected pane may be shown, {visible} were"

        # Selecting a Reality in the conversation, then switching panes, keeps the selection.
        selected = pg.evaluate(
            "document.querySelector('[role=tabpanel] .reality')?.getAttribute('data-reality-id')")
        pg.locator("[role=tab]").nth(2).click()
        pg.wait_for_timeout(500)
        assert pg.locator(".graph-canvas .graph-node").count() >= 1
        marked = pg.evaluate(
            "document.querySelector('.graph-node[aria-pressed=true]')?.getAttribute('data-node-id')")
        assert marked is not None, "the graph lost its selection across a pane change"
        if selected:
            assert pg.locator("[role=tab]").nth(0).get_attribute("aria-selected") == "false"

        # Arrow keys move between tabs, as a tablist is expected to: they move *from the selected
        # tab*, which is what a roving tabindex means — not from whichever tab happens to hold
        # DOM focus. Selecting pane 0 and pressing Right must therefore land on pane 1.
        pg.locator("[role=tab]").nth(0).click()
        pg.wait_for_timeout(300)
        assert pg.locator("[role=tab]").nth(0).get_attribute("aria-selected") == "true"
        pg.locator("[role=tab]").nth(0).focus()
        pg.keyboard.press("ArrowRight")
        pg.wait_for_timeout(300)
        assert pg.evaluate(
            "document.activeElement.getAttribute('role')") == "tab", "focus left the tablist"
        assert pg.locator("[role=tab]").nth(1).get_attribute("aria-selected") == "true"
        # Home/End are part of the same contract.
        pg.keyboard.press("End")
        pg.wait_for_timeout(250)
        assert pg.locator("[role=tab]").nth(2).get_attribute("aria-selected") == "true"
        pg.keyboard.press("Home")
        pg.wait_for_timeout(250)
        assert pg.locator("[role=tab]").nth(0).get_attribute("aria-selected") == "true"
    finally:
        context.close()


def test_the_mode_switch_is_not_a_decorative_icon(page: Any) -> None:
    """Each mode's mark must be distinguishable, and the accessible name is the button's label."""
    marks = page.evaluate(r"""
    () => [...document.querySelectorAll('.rail-btn')].map(b => ({
      label: b.getAttribute('aria-label'),
      paths: [...b.querySelectorAll('svg path, svg circle, svg rect')]
               .map(n => n.getAttribute('d')
                    || `${n.getAttribute('cx')},${n.getAttribute('cy')},${n.getAttribute('r')}`),
      stroke: getComputedStyle(b.querySelector('svg')).strokeWidth,
      box: (() => { const r = b.getBoundingClientRect();
                    return { w: Math.round(r.width), h: Math.round(r.height) }; })(),
    }))
    """)
    assert len(marks) == 4
    for mark in marks:
        assert mark["label"], "every rail button needs an accessible name"
        assert mark["box"]["w"] >= 44 and mark["box"]["h"] >= 44, mark
    drawings = {tuple(m["paths"]) for m in marks}
    assert len(drawings) == 4, "two modes share one drawing, so the rail cannot be told apart"
    weights = {m["stroke"] for m in marks}
    assert len(weights) == 1, f"the icon set must share one stroke weight, got {weights}"


# --------------------------------------------------------------------------- runtime panel
# Phase 1.1. The panel's job is to say what the runtime did and to say nothing else, so every
# assertion here is about a *distinction* the UI must not collapse: planned vs observed,
# verified vs not-verified, published vs unpublished capability.

def _runtime_document(api: str, reality_id: str) -> dict[str, Any]:
    with urllib.request.urlopen(f"{api}/api/reality/{reality_id}/runtime") as response:
        return json.load(response)


def _select_last_card(page: Any) -> str:
    """Select the most recent Reality and return its id.

    Generation leaves the selection where the reader left it (deliberately - the inspector
    must not jump under the cursor), so a test that wants the *new* record has to click it.
    """
    cards = page.locator("[data-reality-id]")
    card = cards.nth(cards.count() - 1)
    card.click()
    page.wait_for_timeout(600)
    return card.get_attribute("data-reality-id")


def test_the_panel_reports_the_servers_own_observed_block(page: Any) -> None:
    """Planned and observed are separate rows, and both come from the API."""
    generate(page, "The ocean city and the bells")
    reality_id = _select_last_card(page)
    doc = _runtime_document(page._noema_servers, reality_id)

    page.locator(".rt-details summary").first.click()
    text = page.locator(".rt-panel").first.inner_text().lower()

    assert "planned" in text and "observed" in text, (
        "the panel must keep the compiler's plan and the engine's observation in separate "
        f"blocks; got: {text[:600]}")
    # The relation shown must be the server's, not a re-derivation.
    assert doc["planned"]["coverage"]["relation"] in text
    assert doc["actual"]["observed"] in text


def test_no_verification_is_claimed_before_one_runs(page: Any) -> None:
    """A run that was never verified must not render a verification verdict."""
    generate(page, "A quiet street in the rain")
    _select_last_card(page)
    page.locator(".rt-details summary").first.click()
    page.wait_for_timeout(300)

    panel = page.locator(".rt-panel").first
    text = panel.inner_text().lower()
    assert "not performed" in text, "no verification has run, so the panel must say so"
    assert "matches clean recompute" not in text
    assert "differs from clean recompute" not in text


def test_the_capability_states_match_the_endpoint(page: Any, servers: dict[str, Any]) -> None:
    """The UI must not keep its own list of what the model can do."""
    with urllib.request.urlopen(f"{servers['api']}/api/capabilities") as response:
        caps = json.load(response)

    page.locator("[data-testid='capability-states'] summary").click()
    text = page.locator("[data-testid='capability-states']").inner_text()

    for stream in caps["supported_streams"]:
        assert stream in text, f"capability panel omits a declared stream: {stream}"
    assert (caps["precision"] in text), "precision is published but not shown"
    if caps.get("layer_count") is not None:
        assert str(caps["layer_count"]) in text


def test_the_summary_line_states_positions_not_estimates(page: Any) -> None:
    generate(page, "A quiet street in the rain")
    reality_id = _select_last_card(page)
    doc = _runtime_document(page._noema_servers, reality_id)
    coverage = doc["planned"]["coverage"]

    summary = page.locator("[data-testid='runtime-summary']").first.inner_text()
    assert f"{coverage['reusable_tokens']} reused" in summary
    assert f"{coverage['tokens_to_rebuild']} rebuilt" in summary
    # No money, no saved milliseconds: those do not exist and must not be invented.
    for forbidden in ("$", "€", "saved", "faster"):
        assert forbidden not in summary.lower()


def test_runtime_details_stay_inside_the_shell_on_a_narrow_viewport(
        browser: Any, servers: dict[str, Any]) -> None:
    context = browser.new_context(viewport={"width": 390, "height": 780})
    page = context.new_page()
    try:
        page.goto(servers["web"], wait_until="networkidle")
        generate(page, "A quiet street in the rain", wait=45_000)
        goto_mode(page, "Explore")
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, f"the shell scrolls horizontally by {overflow}px at 390px"
    finally:
        context.close()


def test_the_details_disclosure_is_keyboard_operable(page: Any) -> None:
    generate(page, "A quiet street in the rain")
    _select_last_card(page)
    summary = page.locator(".rt-details summary").first
    summary.focus()
    assert page.evaluate("() => document.activeElement.tagName.toLowerCase()") == "summary"
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert page.locator(".rt-details").first.evaluate("el => el.open") is True


# --------------------------------------------------------------------------- token identity
# Phase 1.2. The claim under test is about what the *client sends*, which no API test can see:
# a continuation must name its parent and send only the new text, never an accumulated prompt
# that the server would have to re-tokenise.

def _branch_payloads(page: Any) -> list[dict[str, Any]]:
    """Every `/api/branch` body the page has posted so far."""
    return list(getattr(page, "_noema_branch_bodies", []))


def _watch_branch(page: Any) -> None:
    bodies: list[dict[str, Any]] = []
    page._noema_branch_bodies = bodies  # type: ignore[attr-defined]

    def record(request: Any) -> None:
        if "/api/branch" not in request.url:
            return
        with contextlib.suppress(ValueError):
            bodies.append(json.loads(request.post_data or "{}"))

    page.on("request", record)


def test_a_continuation_sends_its_parent_and_not_an_accumulated_prompt(
        page: Any, servers: dict[str, Any]) -> None:
    _watch_branch(page)
    generate(page, "The ocean city and the bells")
    first = _branch_payloads(page)[-1]
    assert first["parent_reality_id"] is None
    assert not first.get("continue_from_parent"), "a root run is not a continuation"

    generate(page, " of the harbour rang")
    bodies = _branch_payloads(page)
    second = bodies[-1]

    assert second["continue_from_parent"] is True, (
        "the continuation did not ask the server to use the parent's own tokens")
    assert second["parent_reality_id"], "a continuation must name its parent"
    assert second["prompt"] == " of the harbour rang", (
        "the client must send only the new text; got "
        f"{second['prompt']!r}")
    assert "The ocean city and the bells" not in second["prompt"], (
        "the client rebuilt the accumulated prompt - that is the reconstruction Phase 1.2 "
        "removed")
    assert "prompt_token_ids" not in second or second["prompt_token_ids"] is None, (
        "the client must not ship token arrays; the server owns the sequence")

    # And the server's answer says the sequence came from history.
    doc = _runtime_document(servers["api"], second_reality_id := _last_reality_id(page))
    assert doc["tokens"]["recorded"] is True
    assert doc["tokens"]["exact"] is True
    assert doc["tokens"]["source"] == "parent_history+appended_text"
    assert doc["tokens"]["parent_reality_id"] == second["parent_reality_id"]
    assert second_reality_id


def _last_reality_id(page: Any) -> str:
    cards = page.locator("[data-reality-id]")
    return cards.nth(cards.count() - 1).get_attribute("data-reality-id")


def test_the_panel_reports_exact_token_provenance(page: Any, servers: dict[str, Any]) -> None:
    generate(page, "The ocean city and the bells")
    generate(page, " of the harbour rang")
    _select_last_card(page)
    page.locator(".rt-details summary").first.click()
    page.wait_for_timeout(400)

    text = page.locator(".rt-panel").first.inner_text().lower()
    assert "exact ids" in text
    assert "parent_history+appended_text" in text
    assert "token sequence" in text

    summary = page.locator("[data-testid='runtime-summary']").first.inner_text().lower()
    assert "exact ids" in summary


def test_a_text_run_is_never_presented_as_an_exact_continuation(page: Any) -> None:
    """§7: the UI must not claim exact continuation when the server cannot establish it."""
    generate(page, "A quiet street in the rain")
    _select_last_card(page)
    page.locator(".rt-details summary").first.click()
    page.wait_for_timeout(400)

    text = page.locator(".rt-panel").first.inner_text().lower()
    assert "re-tokenised from text" in text
    assert "exact ids" not in text, (
        "a root run tokenised its own text; the panel called that exact")


# ============================================================ Phase 1.6.1 defect sweep
def _document(api: str, reality_id: str) -> dict[str, Any]:
    with urllib.request.urlopen(f"{api}/api/reality/{reality_id}") as response:
        return json.load(response)


def _card_text(page: Any, reality_id: str) -> str:
    return page.locator(f"[data-reality-id='{reality_id}'] .reality-body").inner_text().strip()


def test_every_card_shows_its_own_recorded_text(page: Any) -> None:
    """F1: a card's text comes from that Reality's document, for every card.

    The audit measured 2 of 6 cards showing text, because only the *selected* Reality's
    document was ever fetched and every other card printed "(text not loaded)".
    """
    prompts = ["a red bicycle by the door",
               "a blue lantern on the stair",
               "a green kite above the field"]
    for prompt in prompts:
        generate(page, prompt)
        page.wait_for_timeout(300)

    api = page._noema_servers
    cards = page.locator("[data-reality-id]")
    assert cards.count() >= 3, "this test needs at least three Realities"

    # Every card must have reached a settled state — no card may be left loading.
    states = page.locator("[data-reality-id] .reality-body").evaluate_all(
        "(nodes) => nodes.map((n) => n.getAttribute('data-text-state'))")
    assert "loading" not in states, f"cards were still loading their text: {states}"

    # And each card's text is *its own*: compare against the server's document for that id.
    seen: dict[str, str] = {}
    for index in range(cards.count()):
        reality_id = cards.nth(index).get_attribute("data-reality-id")
        doc = _document(api, reality_id)
        expected = (doc.get("content") or {}).get("text") or ""
        shown = _card_text(page, reality_id)
        if expected:
            assert expected.strip() in shown, (
                f"card {reality_id} shows text that is not its own recorded text;\n"
                f"expected: {expected!r}\nshown: {shown!r}")
            seen[reality_id] = shown
        else:
            assert "no text recorded" in shown.lower(), (
                f"card {reality_id} has no text but claims: {shown!r}")

    # No cross-contamination: a card must never show another card's text. Uniqueness is
    # *not* asserted — the stub is greedy and deterministic, so two different prompts can
    # legitimately generate the same tokens, and identical text would say nothing about the UI.
    for reality_id, shown in seen.items():
        for other_id, other_text in seen.items():
            if other_id == reality_id or other_text == shown:
                continue
            assert other_text not in shown, (
                f"card {reality_id} contains the text recorded for {other_id}")

    # Switching workspaces and re-selecting must not change any card's content.
    goto_mode(page, "Explore")
    goto_mode(page, "Chat")
    page.wait_for_timeout(500)
    for reality_id, text in seen.items():
        assert _card_text(page, reality_id) == text, (
            f"card {reality_id} changed its text after a workspace switch")


def test_a_fork_works_after_a_reload(page: Any) -> None:
    """F4: forking a Reality created before this browser session.

    The old fork path rebuilt `parent prompt + parent output` from sessionStorage, so after a
    reload it could not build a prefix and the button was disabled for every existing Reality.
    """
    root_prompt = "a copper kettle on a cold stove"
    generate(page, root_prompt)
    root_id = _select_last_card(page)

    page.reload()
    page.wait_for_selector("[data-reality-id]", timeout=15000)
    page.wait_for_timeout(800)

    # The fork affordance must be live, not disabled with "prompt unknown".
    card = page.locator(f"[data-reality-id='{root_id}']")
    fork_button = card.locator("button", has_text="fork")
    assert fork_button.is_enabled(), "fork must be available for a restored Reality"
    fork_button.click()
    page.wait_for_timeout(300)

    with page.expect_request(
            lambda r: "/api/branch" in r.url and r.method == "POST") as caught:
        page.fill("textarea[aria-label='Prompt']", "now with steam")
        page.locator(".composer button.primary").click()
        page.wait_for_function(
            "() => document.querySelectorAll('.reality').length > 1", timeout=30000)

    payload = caught.value.post_data_json
    assert payload["parent_reality_id"] == root_id
    assert payload["relation"] == "fork", "an explicit branch must be recorded as a fork"
    assert payload.get("continue_from_parent") is True
    assert payload["prompt"] == "now with steam", (
        "the client must send only the new text; the prefix is the server's")
    assert "prompt_token_ids" not in payload, "the client must never send token ids"

    # And the run is a genuine token continuation, per the server's own report: either the
    # parent's history was appended to, or (when every prompt token was already cached, which
    # is the normal case for a fork of a finished Reality) the cache was reused outright. Both
    # mean the same thing here — the prefix came from stored ids, not from re-tokenised text.
    child_id = _select_last_card(page)
    runtime = _runtime_document(page._noema_servers, child_id)
    assert runtime["actual"]["observed"] in ("parent_history+appended_text", "reused"), (
        f"the fork did not run on the parent's stored ids: {runtime['actual']['observed']!r}")


def test_a_continuation_is_recorded_as_a_continuation(page: Any) -> None:
    """F6: the client used to send `relation: "fork"` for everything."""
    generate(page, "a paper boat in a gutter")
    first_id = _select_last_card(page)

    with page.expect_request(
            lambda r: "/api/branch" in r.url and r.method == "POST") as caught:
        page.fill("textarea[aria-label='Prompt']", "and the rain picks up")
        page.locator(".composer button.primary").click()
        page.wait_for_function(
            "() => document.querySelectorAll('.reality').length > 1", timeout=30000)

    payload = caught.value.post_data_json
    assert payload["relation"] == "continuation", (
        "continuing a conversation must be recorded as a continuation; got "
        f"{payload['relation']!r}")
    assert payload["parent_reality_id"] == first_id

    second_id = _select_last_card(page)
    doc = _document(page._noema_servers, second_id)
    assert doc["relation"]["type"] == "continuation"
    assert doc["relation"]["parent_ids"] == [first_id]
    # The card shows what the backend recorded, not what the client assumed.
    relation_chip = page.locator(
        f"[data-reality-id='{second_id}'] .reality-rel").inner_text().strip().lower()
    assert relation_chip == "continuation", (
        f"the card must show the recorded relation; got {relation_chip!r}")


def test_compare_shows_both_recorded_outputs(page: Any) -> None:
    """F7: Compare showed metadata and config, and never the two texts."""
    generate(page, "a lighthouse at dusk")
    parent_id = _select_last_card(page)

    def fork(text: str) -> str:
        card = page.locator(f"[data-reality-id='{parent_id}']")
        card.locator("button", has_text="fork").click()
        page.wait_for_timeout(200)
        generate(page, text)
        page.wait_for_timeout(600)
        return _select_last_card(page)

    left = fork("and the lamp turns")
    right = fork("and the lamp dies")

    goto_mode(page, "Compare")
    page.wait_for_timeout(400)
    selects = page.locator(".compare-picker select")
    selects.nth(0).select_option(left)
    page.wait_for_timeout(300)
    selects.nth(1).select_option(right)
    page.wait_for_timeout(1800)

    outputs = page.locator(".compare-output-text")
    assert outputs.count() == 2, (
        f"both outputs must be rendered side by side; found {outputs.count()}")

    for slot, reality_id in (("a", left), ("b", right)):
        doc = _document(page._noema_servers, reality_id)
        expected = (doc.get("content") or {}).get("text") or ""
        column = page.locator(f".compare-output[data-side='{slot}']")
        # `.compare-id` is uppercased by CSS, so the id comparison is case-insensitive; the
        # recorded text is not, because the whole point is that it is shown as recorded.
        shown = column.inner_text()
        assert reality_id.lower() in shown.lower(), (
            f"the {slot} column must identify its Reality by id; got {shown[:200]!r}")
        if expected:
            assert expected.strip() in shown, (
                f"the {slot} column does not show the recorded output of {reality_id}")

    # The structural comparison is still there; the text was added beside it, not instead.
    assert page.locator(".diff-table").count() >= 1
    assert "differing fields" in page.locator(".compare-body").inner_text().lower()


def test_the_dial_and_the_slider_are_one_control_with_one_range(page: Any) -> None:
    """F11: the dial was inert and the slider stopped at 8 while the dial spanned ±64."""
    goto_mode(page, "Chat")
    page.wait_for_timeout(400)

    caps = json.loads(urllib.request.urlopen(
        f"{page._noema_servers}/api/capabilities").read())["alpha_envelope"]

    dial = page.locator("[data-testid='alpha-dial']")
    slider = page.locator(".control input.range").first
    assert dial.count() == 1
    assert dial.get_attribute("role") == "slider", "the dial must be an operable slider"
    assert dial.get_attribute("tabindex") == "0"

    assert float(slider.get_attribute("min")) == float(caps[0])
    assert float(slider.get_attribute("max")) == float(caps[1])
    assert float(dial.get_attribute("aria-valuemin")) == float(caps[0])
    assert float(dial.get_attribute("aria-valuemax")) == float(caps[1])

    # Keyboard on the dial moves the shared value, and the slider follows it.
    dial.focus()
    before = float(page.locator("[data-testid='alpha-value']").inner_text())
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(200)
    after = float(page.locator("[data-testid='alpha-value']").inner_text())
    assert after > before, "ArrowRight on the dial must increase alpha"
    assert float(slider.input_value()) == after, (
        "the slider and the dial must carry the same value")
    assert float(dial.get_attribute("aria-valuenow")) == after

    # The reverse direction: the slider drives the dial, by keyboard to its maximum.
    slider.focus()
    page.keyboard.press("End")
    page.wait_for_timeout(250)
    assert float(slider.input_value()) == float(caps[1]), (
        "End on the slider must reach the top of the declared envelope")
    assert float(dial.get_attribute("aria-valuenow")) == float(caps[1]), (
        "the dial must follow the slider to the top of the declared envelope")
    assert float(page.locator("[data-testid='alpha-value']").inner_text()) == float(caps[1])

    # The honesty line is present, and says the direction is not validated.
    honesty = page.locator("[data-testid='alpha-honesty']").inner_text().lower()
    assert "exploratory perturbation" in honesty
    assert "not been validated" in honesty
    assert "no semantic effect is claimed" in honesty

    # Keyboard must also move it back down. PageDown steps by a tenth of the envelope, so it
    # crosses ±64 in a dozen presses where ArrowLeft would need 1280.
    slider.focus()
    for _ in range(14):
        if abs(float(slider.input_value())) <= 6.5:
            break
        page.keyboard.press("PageDown")
        page.wait_for_timeout(40)
    assert abs(float(slider.input_value())) <= 6.5, (
        f"PageDown must walk alpha back toward 0; got {slider.input_value()!r}")
    assert float(dial.get_attribute("aria-valuenow")) == float(slider.input_value())


def test_a_card_never_paraphrases_the_replay_verdict(page: Any) -> None:
    """F10: the UI shows the server's sentence, and never narrows it to "sampled"."""
    generate(page, "a brass key on a windowsill")
    reality_id = _select_last_card(page)
    doc = _document(page._noema_servers, reality_id)

    note = doc["validation"]["replay_note"]
    assert note, "the document must publish the reason behind its replayability verdict"

    chip = page.locator(f"[data-reality-id='{reality_id}'] .meta-pair", has_text="replay").first
    assert chip.locator(".mono-value").get_attribute("title") == note, (
        "the card must show the server's own explanation, not a client-side paraphrase")

    if doc["validation"]["replayable"] != "config_equivalent":
        assert "sampled" not in note.lower(), (
            f"a non-sampled run must not be explained as sampled: {note!r}")


def test_a_failed_document_shows_a_failure_and_a_working_retry(page: Any) -> None:
    """F1: "unavailable" and "still loading" are different facts and must read differently.

    A card whose document request fails used to be indistinguishable from one that had simply
    not loaded yet, and there was no way to ask again.
    """
    generate(page, "a stone bridge in fog")
    _select_last_card(page)
    page.wait_for_timeout(500)

    reality_id = page.locator("[data-reality-id]").last.get_attribute("data-reality-id")
    calls = {"n": 0}

    def fail_once(route: Any) -> None:
        calls["n"] += 1
        route.abort("failed")

    page.route(f"**/api/reality/{reality_id}", fail_once)
    page.reload()
    page.wait_for_selector("[data-reality-id]", timeout=15000)
    page.wait_for_timeout(1500)

    body = page.locator(f"[data-reality-id='{reality_id}'] .reality-body")
    assert body.get_attribute("data-text-state") == "error", (
        f"a failed document must render as an error, not as loading; got "
        f"{body.get_attribute('data-text-state')!r}")
    text = body.inner_text().lower()
    assert "unavailable" in text and "loading" not in text

    retry = page.locator(f"[data-reality-id='{reality_id}'] button", has_text="retry")
    assert retry.count() == 1, "a failed document must offer a retry"

    # The retry re-fetches the same id and the card recovers on its own.
    page.unroute(f"**/api/reality/{reality_id}")
    retry.click()
    page.wait_for_timeout(1500)
    assert body.get_attribute("data-text-state") in ("text", "empty"), (
        "the retry must reload the document")
    assert calls["n"] >= 1
