"""Browser tests for the *shipped* NOEMA interface (Playwright).

The older `test_ui_browser.py` in this directory drives the pre-Compose interface (a chat thread
as the default surface, `.chat-empty` on load). Phase 0.9/1.x replaced that default with the
manuscript, so those selectors describe a deleted product and the file is skipped rather than
left to hang. This file asserts the journey a user actually takes today:

  * the shell renders and labels the provider as simulated,
  * generating appends the server's own text to the manuscript,
  * a reload keeps the manuscript (persistence, not a re-fetch of nothing),
  * the graph workspace renders a real, non-zero canvas with the stored Reality.

Run: python -m pytest tests/browser/test_ui_current.py -q
Set NOEMA_CHROMIUM_EXECUTABLE to an installed chrome.exe when the bundled revision is absent.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from adapters.fakemodel import FakeModel

playwright_api = pytest.importorskip("playwright.sync_api",
                                     reason="playwright not installed")
sync_playwright = playwright_api.sync_playwright

ROOT = Path(__file__).resolve().parents[2]
AXE = ROOT / "web" / "node_modules" / "axe-core" / "axe.min.js"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for(url: str, timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"timed out waiting for {url}")


@pytest.fixture(scope="session")
def servers(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    api_port = _free_port()
    web_port = _free_port()
    store = tmp_path_factory.mktemp("noema-current-store")
    env = dict(os.environ, NOEMA_STORE_DIR=str(store), PYTHONIOENCODING="utf-8")
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.app:create_app", "--factory",
         "--host", "127.0.0.1", "--port", str(api_port), "--log-level", "warning"],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    web = subprocess.Popen(
        [sys.executable, "web/static_server.py", "--port", str(web_port),
         "--host", "127.0.0.1", "--api", f"http://127.0.0.1:{api_port}"],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        _wait_for(f"http://127.0.0.1:{web_port}/api/health")
        _wait_for(f"http://127.0.0.1:{web_port}/")
        yield {"api": f"http://127.0.0.1:{api_port}",
               "web": f"http://127.0.0.1:{web_port}", "store": str(store)}
    finally:
        for proc in (web, api):
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture(scope="session")
def browser() -> Iterator[Any]:
    with sync_playwright() as playwright:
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
    pg._noema_errors = errors  # type: ignore[attr-defined]
    pg._noema_servers = servers["api"]  # type: ignore[attr-defined]
    pg._noema_store = servers["store"]  # type: ignore[attr-defined]
    pg.goto(servers["web"], wait_until="networkidle")
    pg.wait_for_selector(".shell", timeout=15000)
    try:
        yield pg
    finally:
        context.close()


def generate(page: Any, prompt: str) -> None:
    before = page.locator(".ms-seg").count()
    seen: dict[str, list[Any]] = {
        "console": [], "errors": [], "failed": [], "branch": [], "documents": []}

    def on_console(message: Any) -> None:
        if message.type in ("error", "warning"):
            seen["console"].append(f"{message.type}: {message.text}")

    def on_error(exc: Any) -> None:
        seen["errors"].append(str(exc))

    def on_failed(request: Any) -> None:
        seen["failed"].append(f"{request.method} {request.url}: {request.failure}")

    def on_response(response: Any) -> None:
        if "/api/branch" in response.url:
            seen["branch"].append(
                {"method": response.request.method, "status": response.status})
        elif "/api/documents" in response.url:
            seen["documents"].append({
                "method": response.request.method,
                "url": response.url.split("?")[0],
                "status": response.status,
            })

    page.on("console", on_console)
    page.on("pageerror", on_error)
    page.on("requestfailed", on_failed)
    page.on("response", on_response)
    try:
        page.fill("#compose-input", prompt)
        page.wait_for_function(
            "() => { const b = document.querySelector('button.primary'); return b && !b.disabled; }",
            timeout=5000)
        page.click("button.primary")
        deadline = time.time() + 45
        while time.time() < deadline:
            if page.locator(".ms-seg").count() > before:
                return
            time.sleep(0.2)
    finally:
        page.remove_listener("console", on_console)
        page.remove_listener("pageerror", on_error)
        page.remove_listener("requestfailed", on_failed)
        page.remove_listener("response", on_response)

    report: dict[str, Any] = {
        "url": page.url,
        "prompt": prompt,
        "segments_before": before,
        "network": seen,
        "page_errors": list(getattr(page, "_noema_errors", [])),
    }
    try:
        api = getattr(page, "_noema_servers", None)
        store = getattr(page, "_noema_store", None)
        report["conversation"] = page.evaluate(
            "() => JSON.parse(sessionStorage.getItem('noema.session.v1')||'{}').conversationId")
        if api:
            with urllib.request.urlopen(f"{api}/api/documents", timeout=10) as response:
                report["server_documents"] = json.load(response)
        if store:
            documents = Path(store) / "documents"
            report["document_files"] = sorted(p.name for p in documents.glob("*.json"))
    except Exception as exc:  # noqa: BLE001 - diagnostics must not hide the real failure
        report["diagnostic_error"] = str(exc)
    try:
        report["notices"] = page.locator(".notice").all_inner_texts()
        report["button"] = page.locator("button.primary").inner_text()
        report["segments"] = page.locator(".ms-seg").all_inner_texts()
        screenshot = ROOT / "reports" / "generation-failure.png"
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot), full_page=True)
        report["screenshot"] = str(screenshot)
    except Exception as exc:  # noqa: BLE001 - the report must survive a closing page
        report["dom_error"] = str(exc)
    raise AssertionError(
        "generation did not append a manuscript segment within 45s\n"
        + json.dumps(report, indent=2)[:6000])


def open_thread(page: Any) -> None:
    """Reveal the secondary Reality thread without making it the product's default surface."""
    if page.locator("textarea[aria-label='Prompt']").count():
        return
    toggle = page.locator("button", has_text="Reality thread")
    if toggle.count() and toggle.first.get_attribute("aria-pressed") != "true":
        toggle.first.click()
    page.wait_for_selector("textarea[aria-label='Prompt']", timeout=15_000)


def goto_mode(page: Any, label: str) -> None:
    shipped = {"Chat": "Manuscript", "Explore": "Genealogy",
               "Graph": "Inspect", "Compare": "Comparison"}.get(label, label)
    button = page.locator(f".rail-btn[aria-label='{shipped}']")
    if button.count():
        button.first.click()
    else:
        page.keyboard.press({"Chat": "1", "Explore": "2",
                             "Graph": "3", "Compare": "4"}.get(label, "1"))
    page.wait_for_timeout(400)


def select_last_card(page: Any) -> str:
    cards = page.locator("[data-reality-id]")
    card = cards.nth(cards.count() - 1)
    card.click()
    page.wait_for_timeout(500)
    reality_id = card.get_attribute("data-reality-id")
    assert reality_id
    return reality_id


def document_of(api: str, reality_id: str) -> dict[str, Any]:
    with urllib.request.urlopen(f"{api}/api/reality/{reality_id}", timeout=30) as response:
        return json.load(response)


def runtime_document(api: str, reality_id: str) -> dict[str, Any]:
    with urllib.request.urlopen(
        f"{api}/api/reality/{reality_id}/runtime", timeout=30
    ) as response:
        return json.load(response)


def test_the_shell_renders_and_labels_a_simulated_provider(page: Any) -> None:
    assert page.locator(".shell").count() == 1
    # Capabilities arrive asynchronously; the badge is the shell's single statement of that.
    page.wait_for_selector(".chip.sim", timeout=15000)
    assert "simulated" in page.locator(".chip.sim").first.inner_text().lower()
    assert page.locator("#compose-input").count() == 1


def test_capabilities_publish_what_the_client_needs(servers: dict[str, Any]) -> None:
    with urllib.request.urlopen(f"{servers['api']}/api/capabilities", timeout=30) as response:
        caps = json.load(response)
    for field in ("tokenizer_hash", "family", "precision", "model_id", "revision"):
        assert caps.get(field), f"capabilities must publish {field!r}"
    assert caps["simulated"] is True


def test_generating_appends_the_servers_own_text(page: Any) -> None:
    generate(page, "The quick brown fox jumps over")
    assert page.locator(".ms-seg").count() >= 1
    segment = page.locator(".ms-seg").first
    assert "generated" in segment.locator(".ms-kind").inner_text().lower()
    assert segment.locator(".ms-text").inner_text().strip() != ""
    assert not page._noema_errors, f"page errors: {page._noema_errors}"


def test_a_continuation_names_its_parent_and_sends_only_new_text(page: Any) -> None:
    bodies: list[dict[str, Any]] = []

    def record(request: Any) -> None:
        if request.method == "POST" and request.url.split("?")[0].endswith("/api/branch"):
            bodies.append(json.loads(request.post_data or "{}"))

    page.on("request", record)
    try:
        generate(page, "The ocean city and the bells")
        generate(page, " of the harbour rang")
    finally:
        page.remove_listener("request", record)

    executed = [body for body in bodies if body.get("dry_run") is False]
    assert len(executed) == 2, bodies
    first, second = executed
    assert first["parent_reality_id"] is None
    assert not first.get("continue_from_parent")
    assert second["continue_from_parent"] is True
    assert second["parent_reality_id"]
    assert second["relation"] == "continuation"
    assert second["prompt"] == " of the harbour rang"
    assert "The ocean city and the bells" not in second["prompt"]
    assert not second.get("prompt_token_ids")
    notice = page.locator(".notice").first.inner_text().lower()
    assert "reuse" in notice or "recompute" in notice

    open_thread(page)
    child_id = select_last_card(page)
    recorded = document_of(page._noema_servers, child_id)  # type: ignore[attr-defined]
    assert recorded["relation"]["type"] == "continuation"
    assert recorded["relation"]["parent_ids"] == [second["parent_reality_id"]]
    runtime = runtime_document(page._noema_servers, child_id)  # type: ignore[attr-defined]
    assert runtime["tokens"]["recorded"] is True
    assert runtime["tokens"]["exact"] is True
    assert runtime["tokens"]["source"] == "parent_history+appended_text"
    assert runtime["tokens"]["parent_reality_id"] == second["parent_reality_id"]


def test_a_fork_still_works_after_a_reload(page: Any) -> None:
    generate(page, "a copper kettle on a cold stove")
    open_thread(page)
    root_id = select_last_card(page)
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    open_thread(page)

    card = page.locator(f"[data-reality-id='{root_id}']")
    fork = card.locator("button", has_text="fork")
    assert fork.is_enabled()
    fork.click()
    page.wait_for_timeout(200)

    bodies: list[dict[str, Any]] = []

    def record(request: Any) -> None:
        if request.method == "POST" and request.url.split("?")[0].endswith("/api/branch"):
            bodies.append(json.loads(request.post_data or "{}"))

    page.on("request", record)
    before = page.locator("[data-reality-id]").count()
    try:
        page.fill("textarea[aria-label='Prompt']", "now with steam")
        page.locator(".composer button.primary").click()
        page.wait_for_function(
            "(count) => document.querySelectorAll('[data-reality-id]').length > count",
            arg=before, timeout=45000)
    finally:
        page.remove_listener("request", record)

    executed = [body for body in bodies if body.get("dry_run") is False]
    assert len(executed) == 1
    payload = executed[0]
    assert payload["parent_reality_id"] == root_id
    assert payload["relation"] == "fork"
    assert payload["continue_from_parent"] is True
    assert payload["prompt"] == "now with steam"
    assert not payload.get("prompt_token_ids")

    open_thread(page)
    child_id = select_last_card(page)
    runtime = runtime_document(page._noema_servers, child_id)  # type: ignore[attr-defined]
    assert runtime["actual"]["observed"] in ("parent_history+appended_text", "reused")


def test_a_card_shows_the_servers_replay_verdict_and_reason(page: Any) -> None:
    generate(page, "a brass key on a windowsill")
    open_thread(page)
    reality_id = select_last_card(page)
    document = document_of(page._noema_servers, reality_id)  # type: ignore[attr-defined]
    note = document["validation"]["replay_note"]
    assert note
    chip = page.locator(
        f"[data-reality-id='{reality_id}'] .meta-pair", has_text="replay").first
    assert chip.locator(".mono-value").get_attribute("title") == note
    if document["validation"]["replayable"] != "config_equivalent":
        assert "sampled" not in note.lower()


def test_a_failed_document_renders_an_error_and_a_working_retry(page: Any) -> None:
    generate(page, "a stone bridge in fog")
    open_thread(page)
    reality_id = page.locator("[data-reality-id]").last.get_attribute("data-reality-id")
    assert reality_id
    calls = {"n": 0}

    def fail_once(route: Any) -> None:
        calls["n"] += 1
        route.abort("failed")

    pattern = f"**/api/reality/{reality_id}"
    page.route(pattern, fail_once)
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    open_thread(page)
    body = page.locator(f"[data-reality-id='{reality_id}'] .reality-body")
    page.wait_for_function(
        "(id) => document.querySelector(`[data-reality-id='${id}'] .reality-body`)"
        "?.getAttribute('data-text-state') === 'error'", arg=reality_id, timeout=15000)
    text = body.inner_text().lower()
    assert "unavailable" in text and "loading" not in text
    retry = page.locator(f"[data-reality-id='{reality_id}'] button", has_text="retry")
    assert retry.count() == 1
    page.unroute(pattern)
    retry.click()
    page.wait_for_function(
        "(id) => ['text','empty'].includes(document.querySelector("
        "`[data-reality-id='${id}'] .reality-body`)?.getAttribute('data-text-state'))",
        arg=reality_id, timeout=15000)
    assert calls["n"] >= 1


def test_a_refusal_is_rendered_and_creates_no_phantom_segment(page: Any) -> None:
    bodies: list[dict[str, Any]] = []

    def record(request: Any) -> None:
        if request.method == "POST" and request.url.split("?")[0].endswith("/api/branch"):
            bodies.append(json.loads(request.post_data or "{}"))

    page.on("request", record)
    try:
        generate(page, "A parent before the refusal")
    finally:
        page.remove_listener("request", record)
    executed = [body for body in bodies if body.get("dry_run") is False]
    assert executed
    bad = json.loads(json.dumps(executed[-1]))
    bad["dry_run"] = True
    bad.pop("confirm_plan_digest", None)
    bad["config"]["interventions"][0]["target"]["stream"] = "attn_scores"
    api = page._noema_servers  # type: ignore[attr-defined]
    priced = page.request.post(
        f"{api}/api/branch", data=json.dumps(bad),
        headers={"Content-Type": "application/json"})
    assert priced.status == 200, priced.text()
    bad["dry_run"] = False
    bad["confirm_plan_digest"] = priced.json()["digest"]
    response = page.request.post(
        f"{api}/api/branch", data=json.dumps(bad),
        headers={"Content-Type": "application/json"})
    assert response.status == 422, response.text()
    detail = response.json()["detail"]

    if page.locator(".notice-x").count():
        page.locator(".notice-x").first.click()
    refusal = {"detail": detail}

    def refuse(route: Any) -> None:
        route.fulfill(status=422, content_type="application/json",
                      body=json.dumps(refusal))

    before = page.locator(".ms-seg").count()
    page.route("**/api/branch", refuse)
    try:
        page.fill("#compose-input", "Refusal path check")
        page.click("button.primary")
        page.wait_for_selector(".notice", timeout=15000)
        notice = page.locator(".notice").first.inner_text()
        assert len(notice.strip()) > 4
        assert page.locator(".ms-seg").count() == before
    finally:
        page.unroute("**/api/branch")


def test_the_primary_action_is_busy_and_keyboard_operable(page: Any) -> None:
    page.locator("#compose-input").focus()
    page.keyboard.type("A keyboard only generation")
    page.keyboard.press("Enter")
    page.wait_for_function(
        "() => { const b = document.querySelector('button.primary'); return b && b.disabled; }",
        timeout=5000)
    page.wait_for_selector(".ms-seg", timeout=45000)
    assert page.input_value("#compose-input") == ""


def test_the_manuscript_survives_a_reload(page: Any) -> None:
    generate(page, "A lantern on the harbour wall")
    assert page.locator(".ms-seg").count() >= 1
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    deadline = time.time() + 15
    while time.time() < deadline and page.locator(".ms-seg").count() == 0:
        time.sleep(0.2)
    assert page.locator(".ms-seg").count() >= 1


def test_the_reality_thread_renders_every_recorded_card_with_its_own_text(page: Any) -> None:
    for prompt in ("a red bicycle by the door", "a blue lantern on the stair"):
        generate(page, prompt)
    open_thread(page)
    page.wait_for_function(
        "() => ![...document.querySelectorAll('.reality-body')]"
        ".some(n => n.getAttribute('data-text-state') === 'loading')")
    cards = page.locator("[data-reality-id]")
    assert cards.count() >= 2
    api = page._noema_servers  # type: ignore[attr-defined]
    seen: dict[str, str] = {}
    for index in range(cards.count()):
        reality_id = cards.nth(index).get_attribute("data-reality-id")
        assert reality_id
        assert cards.nth(index).locator(".chip.sim").count() >= 1
        shown = cards.nth(index).locator(".reality-body").inner_text().strip()
        expected = (document_of(api, reality_id).get("content") or {}).get("text") or ""
        if expected:
            assert expected.strip() in shown
            seen[reality_id] = shown
        else:
            assert "no text recorded" in shown.lower()
    for reality_id, shown in seen.items():
        for other_id, other_text in seen.items():
            if other_id != reality_id and other_text != shown:
                assert other_text not in shown


def test_the_graph_workspace_draws_a_visible_canvas(page: Any) -> None:
    generate(page, "A bell across the water")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas", timeout=15000)
    box = page.locator(".graph-canvas").first.bounding_box()
    assert box is not None and box["width"] > 0 and box["height"] > 0
    assert page.locator(".graph-canvas [role='button']").count() >= 1


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def test_the_graph_shows_and_focuses_recorded_branch_groups(
    page: Any, servers: dict[str, Any]
) -> None:
    generate(page, "A branch divides over the estuary")
    conversation = page.evaluate(
        "() => JSON.parse(sessionStorage.getItem('noema.session.v1')).conversationId")
    with urllib.request.urlopen(
        f"{servers['api']}/api/graph/{conversation}", timeout=30
    ) as response:
        root = json.load(response)["nodes"][0]["id"]
    model = FakeModel()
    config = {
        "model_id": "fake-16", "model_revision": "fake-r1",
        "tokenizer_hash": model.tokenizer_hash, "precision": "float32",
        "interventions": [], "temperature": 0.0,
    }
    for side in ("left", "right"):
        _post_json(f"{servers['api']}/api/branch", {
            "conversation_id": conversation, "prompt": f" {side}",
            "config": config, "max_new_tokens": 4,
            "parent_reality_id": root, "relation": "fork",
            "continue_from_parent": True,
        })

    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-cluster-bar", timeout=15000)
    groups = page.locator(".graph-cluster-bar button.chip")
    assert groups.count() >= 2
    groups.last.click()
    page.wait_for_function(
        "(count) => document.querySelectorAll(\".graph-canvas [role='button']\").length === count",
        arg=2, timeout=10000)
    assert groups.last.get_attribute("aria-pressed") == "true"


def test_the_runtime_panel_reports_the_servers_plan_observation_and_token_source(page: Any) -> None:
    generate(page, "A quiet street in the rain")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas [role='button']", timeout=15000)
    page.locator(".graph-canvas [role='button']").first.click()
    page.locator("[data-tab='cache']").click()
    page.wait_for_selector(".rt-panel", timeout=15000)

    selected = page.locator(
        ".graph-canvas [role='button'][aria-pressed='true']").first.get_attribute("data-node-id")
    assert selected
    runtime = runtime_document(page._noema_servers, selected)  # type: ignore[attr-defined]

    summary = page.locator("[data-testid='runtime-summary']").first.inner_text()
    coverage = runtime["planned"]["coverage"]
    assert f"{coverage['reusable_tokens']} reused" in summary
    assert f"{coverage['tokens_to_rebuild']} rebuilt" in summary
    for forbidden in ("$", "saved", "faster"):
        assert forbidden not in summary.lower()

    details = page.locator(".rt-details").first
    assert details.evaluate("element => element.open") is False
    summary_el = details.locator("summary").first
    summary_el.focus()
    assert page.evaluate("() => document.activeElement.tagName.toLowerCase()") == "summary"
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('.rt-details')?.open === true")

    text = page.locator(".rt-panel").first.inner_text().lower()
    assert "planned" in text and "observed" in text
    assert coverage["relation"] in text
    assert runtime["actual"]["observed"] in text
    assert "not performed" in text
    assert "matches clean recompute" not in text
    assert "differs from clean recompute" not in text
    assert "re-tokenised from text" in text
    assert "exact ids" not in text


def test_the_plan_notice_is_collapsed_but_present(page: Any) -> None:
    generate(page, "A copper thread through the dark")
    plan = page.locator("details.notice--plan")
    assert plan.count() == 1
    assert plan.evaluate("element => element.open") is False
    plan.locator("summary").click()
    assert plan.evaluate("element => element.open") is True
    text = plan.inner_text().lower()
    assert any(word in text for word in ("reuse", "recompute", "reject"))
    assert "tok" in text


def test_compare_is_one_workspace_without_a_second_inspector(page: Any) -> None:
    page.keyboard.press("Control+k")
    page.wait_for_selector(".command-content", timeout=10000)
    page.get_by_text("Go to Compare", exact=True).click()
    page.wait_for_selector(".workspace--compare", timeout=15000)
    assert page.locator(".workspace--compare .workspace-side").count() == 0


def test_the_narrow_shell_keeps_labels_and_does_not_overflow(page: Any) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    assert page.locator(".rail-btn .rail-btn-label").first.is_visible()
    for label in ("Chat", "Explore", "Graph", "Compare"):
        goto_mode(page, label)
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= window.innerWidth") is True, label


def test_explore_panes_are_a_keyboard_tablist_on_a_phone(page: Any) -> None:
    generate(page, "A pane switcher with a remembered selection")
    page.set_viewport_size({"width": 390, "height": 844})
    page.click('button[aria-label="Genealogy"]')
    page.wait_for_selector(".pane-switch [role='tab']", timeout=15000)
    tabs = page.locator(".pane-switch [role='tab']")
    assert tabs.count() == 2
    visible = page.evaluate(
        "() => [...document.querySelectorAll('.explore > .explore-col')]"
        ".filter(el => getComputedStyle(el).display !== 'none').length")
    assert visible == 1

    tabs.nth(1).click()
    page.wait_for_timeout(400)
    assert page.locator(".graph-canvas .graph-node").count() >= 1
    assert page.locator(".graph-node[aria-pressed='true']").count() >= 1

    tabs.nth(0).click()
    tabs.nth(0).focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(200)
    assert page.evaluate("document.activeElement.getAttribute('role')") == "tab"
    assert tabs.nth(1).get_attribute("aria-selected") == "true"
    page.keyboard.press("End")
    page.wait_for_timeout(200)
    assert tabs.nth(1).get_attribute("aria-selected") == "true"
    page.keyboard.press("Home")
    page.wait_for_timeout(200)
    assert tabs.nth(0).get_attribute("aria-selected") == "true"


def test_the_mobile_chat_dock_opens_as_a_full_height_sheet(page: Any) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    toggle = page.locator('[data-testid="dock-toggle"]')
    dock = page.locator("#workspace-dock")
    assert dock.is_hidden()
    toggle.click()
    assert toggle.get_attribute("aria-expanded") == "true"
    assert dock.is_visible()
    box = dock.bounding_box()
    assert box is not None
    assert box["width"] >= 389
    assert box["height"] >= 700
    toggle.click()
    assert dock.is_hidden()


def test_deep_link_restores_conversation(page: Any, servers: dict[str, Any]) -> None:
    generate(page, "A signal from the deep link harbour")
    page.wait_for_function(
        "() => { try { return Boolean(JSON.parse(sessionStorage.getItem("
        "'noema.session.v1')||'{}').conversationId); } catch { return false; } }"
    )
    conv_id = page.evaluate(
        "() => JSON.parse(sessionStorage.getItem('noema.session.v1')||'{}').conversationId"
    )
    assert conv_id
    conversation_hash = f"#/c/{conv_id}"

    context = page.context
    other = context.new_page()
    other.goto(f"{servers['web']}/{conversation_hash}", wait_until="networkidle")
    other.wait_for_selector(".shell", timeout=15000)
    other.wait_for_selector(".ms-seg", timeout=15000)
    assert other.locator(".ms-seg").count() >= 1
    assert other.evaluate("() => location.hash") == conversation_hash
    other.close()


def test_all_graph_styles_render_without_losing_nodes(page: Any) -> None:
    generate(page, "A map with six readings")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas", timeout=15000)
    page.wait_for_selector(".graph-canvas [role='button']", timeout=15000)
    count = page.locator(".graph-canvas [role='button']").count()
    assert count >= 1

    styles = ["organic", "orbital", "topographical", "constellation", "architectural", "fluid"]
    for index, style in enumerate(styles):
        page.locator(".style-btn").nth(index).click()
        page.wait_for_function(
            "(s) => document.querySelector('.graph-canvas')?.className.includes(`graph-canvas--${s}`)",
            arg=style,
            timeout=5000,
        )
        assert page.locator(".graph-canvas [role='button']").count() == count
        assert page.evaluate(
            "() => { const b = document.querySelector('.graph-canvas')"
            "?.getBoundingClientRect(); return !!b && b.width > 100 && b.height > 100; }"
        )


def test_graph_svg_labels_are_legible(page: Any) -> None:
    generate(page, "SVG label contrast")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas text", timeout=15000)
    measured = page.evaluate(
        """() => {
            const srgb = (c) => { c /= 255; return c <= 0.03928
                ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
            const lum = (rgb) => 0.2126 * srgb(rgb[0]) + 0.7152 * srgb(rgb[1])
                + 0.0722 * srgb(rgb[2]);
            const ratio = (a, b) => {
                const one = lum(a), two = lum(b);
                return (Math.max(one, two) + 0.05) / (Math.min(one, two) + 0.05);
            };
            const parse = (value) => {
                const match = value.match(/rgba?\\(([^)]+)\\)/);
                if (!match) return null;
                return match[1].split(',').slice(0, 3).map(Number);
            };
            const canvas = document.querySelector('.graph-canvas');
            const background = parse(getComputedStyle(canvas).backgroundColor)
                || [251, 248, 241];
            return [...canvas.querySelectorAll('text')].map((text) => {
                const style = getComputedStyle(text);
                const colour = parse(style.fill) || parse(style.color);
                return colour ? {text: text.textContent.slice(0, 26),
                    size: parseFloat(style.fontSize), ratio: ratio(colour, background)}
                    : null;
            }).filter(Boolean);
        }""")
    assert measured
    bad = [entry for entry in measured if entry["ratio"] < 4.5]
    assert bad == [], f"graph captions below 4.5:1: {bad}"


def test_compare_flow_shows_two_realities(page: Any) -> None:
    generate(page, "First reality for compare")
    first_count = page.locator(".ms-seg").count()
    page.fill("#compose-input", "Second reality for compare")
    page.wait_for_function(
        "() => { const b = document.querySelector('button.primary'); return b && !b.disabled; }",
        timeout=5000,
    )
    page.click("button.primary")
    page.wait_for_function(
        "(n) => document.querySelectorAll('.ms-seg').length > n",
        arg=first_count,
        timeout=45000,
    )

    page.keyboard.press("Control+k")
    page.wait_for_selector(".command-content", timeout=10000)
    page.get_by_text("Go to Compare", exact=True).click()
    page.wait_for_selector(".workspace--compare", timeout=15000)

    options = page.locator(".compare-picker select option")
    assert options.count() >= 3  # placeholder + two realities
    value_a = options.nth(1).get_attribute("value")
    value_b = options.nth(2).get_attribute("value")
    assert value_a and value_b and value_a != value_b
    page.locator(".compare-picker select").nth(0).select_option(value_a)
    page.locator(".compare-picker select").nth(1).select_option(value_b)

    page.wait_for_selector(".cmp", timeout=15000)
    assert page.locator(".cmp-facts").count() >= 1
    assert page.locator("#cmp-outputs").count() == 1
    assert page.locator(".compare-output[data-side='a'] .compare-output-text").count() == 1
    assert page.locator(".compare-output[data-side='b'] .compare-output-text").count() == 1
    api = page._noema_servers  # type: ignore[attr-defined]
    for slot, reality_id in (("a", value_a), ("b", value_b)):
        expected = (document_of(api, reality_id).get("content") or {}).get("text") or ""
        shown = page.locator(f".compare-output[data-side='{slot}']").inner_text()
        assert reality_id.lower() in shown.lower()
        if expected:
            assert expected.strip() in shown
    assert page.locator(".diff-table").count() >= 1
    assert "differing fields" in page.locator(".compare-body").inner_text().lower()
    assert page.locator(".workspace--compare .workspace-side").count() == 0


def test_desktop_dock_collapses_and_restores_its_width(page: Any) -> None:
    toggle = page.locator('[data-testid="dock-toggle"]')
    dock = page.locator("#workspace-dock")
    handle = page.locator('[data-testid="resize-dock"]')
    assert toggle.is_visible()
    assert toggle.get_attribute("aria-expanded") == "true"
    assert dock.is_visible()
    width = dock.bounding_box()["width"]

    toggle.click()
    assert toggle.get_attribute("aria-expanded") == "false"
    assert dock.is_hidden()
    assert handle.is_hidden()
    assert page.evaluate(
        "() => document.activeElement?.getAttribute('data-testid')") == "dock-toggle"
    assert page.locator(".shell").get_attribute("data-dock-collapsed") == "true"

    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    assert page.locator('[data-testid="dock-toggle"]').get_attribute(
        "aria-expanded") == "false"
    assert page.locator("#workspace-dock").is_hidden()

    page.locator('[data-testid="dock-toggle"]').click()
    assert page.locator("#workspace-dock").is_visible()
    restored = page.locator("#workspace-dock").bounding_box()["width"]
    assert abs(restored - width) < 1


def test_advanced_settings_reopens_a_collapsed_desktop_dock(page: Any) -> None:
    page.locator('[data-testid="dock-toggle"]').click()
    assert page.locator("#workspace-dock").is_hidden()
    page.get_by_role("button", name="Advanced settings", exact=True).click()
    assert page.locator("#workspace-dock").is_visible()
    page.wait_for_function(
        "() => document.activeElement?.closest('.dock-group--settings') !== null",
        timeout=5000)


def test_the_control_surface_offers_only_declared_and_validated_controls(
    page: Any, servers: dict[str, Any]
) -> None:
    for selector in (".dock-group--settings", ".dock-group--intervention"):
        group = page.locator(selector)
        if not group.evaluate("element => element.open"):
            group.locator("summary").first.click()
    page.wait_for_selector("[data-testid='alpha-honesty']", state="visible", timeout=10000)
    with urllib.request.urlopen(f"{servers['api']}/api/capabilities", timeout=30) as response:
        caps = json.load(response)

    names = " ".join(page.eval_on_selector_all(
        ".control-name", "els => els.map(e => e.textContent.toLowerCase())"))
    aria = " ".join(page.eval_on_selector_all(
        "[aria-label]", "els => els.map(e => (e.getAttribute('aria-label') || '').toLowerCase())"))
    for forbidden in ("creativity", "intelligence", "attention", "semantic"):
        assert forbidden not in names
        assert forbidden not in aria

    panel = page.locator(".dock-group--settings").inner_text().lower()
    disclaimer = page.locator("[data-testid='alpha-honesty']").inner_text().lower()
    assert panel.count("semantic") == disclaimer.count("semantic")
    assert "no semantic effect is claimed" in disclaimer
    assert "not been validated" in disclaimer

    offered_streams = page.eval_on_selector_all(
        ".seg-row[aria-label='Target stream'] button",
        "els => els.map(e => e.textContent.trim())")
    offered_layers = page.eval_on_selector_all(
        ".seg-row[aria-label='Target layer'] button",
        "els => els.map(e => e.textContent.trim())")
    assert offered_streams
    assert set(offered_streams) <= set(caps["supported_streams"])
    assert set(offered_layers) <= {f"L{layer}" for layer in caps["supported_layers"]}

    capability_states = page.locator("[data-testid='capability-states']")
    if not capability_states.evaluate("element => element.open"):
        capability_states.locator("summary").click()
    states_text = capability_states.inner_text()
    for stream in caps["supported_streams"]:
        assert stream in states_text
    assert caps["precision"] in states_text
    if caps.get("layer_count") is not None:
        assert str(caps["layer_count"]) in states_text


def test_the_dial_and_slider_share_one_declared_range(
    page: Any, servers: dict[str, Any]
) -> None:
    for selector in (".dock-group--settings", ".dock-group--intervention"):
        group = page.locator(selector)
        if not group.evaluate("element => element.open"):
            group.locator("summary").first.click()
    with urllib.request.urlopen(f"{servers['api']}/api/capabilities", timeout=30) as response:
        envelope = json.load(response)["alpha_envelope"]

    dial = page.locator("[data-testid='alpha-dial']")
    slider = page.locator(".control input.range").first
    assert dial.count() == 1
    assert dial.get_attribute("role") == "slider"
    assert dial.get_attribute("tabindex") == "0"
    assert float(slider.get_attribute("min")) == float(envelope[0])
    assert float(slider.get_attribute("max")) == float(envelope[1])
    assert float(dial.get_attribute("aria-valuemin")) == float(envelope[0])
    assert float(dial.get_attribute("aria-valuemax")) == float(envelope[1])

    dial.focus()
    before = float(page.locator("[data-testid='alpha-value']").inner_text())
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(200)
    after = float(page.locator("[data-testid='alpha-value']").inner_text())
    assert after > before
    assert float(slider.input_value()) == after
    assert float(dial.get_attribute("aria-valuenow")) == after

    slider.focus()
    page.keyboard.press("End")
    page.wait_for_timeout(250)
    assert float(slider.input_value()) == float(envelope[1])
    assert float(dial.get_attribute("aria-valuenow")) == float(envelope[1])
    assert float(page.locator("[data-testid='alpha-value']").inner_text()) == float(envelope[1])

    honesty = page.locator("[data-testid='alpha-honesty']").inner_text().lower()
    assert "exploratory perturbation" in honesty
    assert "not been validated" in honesty
    assert "no semantic effect is claimed" in honesty

    slider.focus()
    for _ in range(14):
        if abs(float(slider.input_value())) <= 6.5:
            break
        page.keyboard.press("PageDown")
        page.wait_for_timeout(40)
    assert abs(float(slider.input_value())) <= 6.5
    assert float(dial.get_attribute("aria-valuenow")) == float(slider.input_value())


def test_graph_markers_take_keyboard_focus_with_a_visible_ring(page: Any) -> None:
    generate(page, "A focus ring on the estuary map")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas [role='button']", timeout=15000)
    for _ in range(60):
        page.keyboard.press("Tab")
        if page.evaluate("() => document.activeElement?.classList?.contains('graph-node')"):
            break
    else:
        raise AssertionError("no graph marker was reachable with Tab")

    ring = page.evaluate(
        """() => {
            const el = document.activeElement;
            const body = el.querySelector('.node-body');
            const other = [...document.querySelectorAll('.graph-node .node-body')]
                .find((candidate) => candidate !== body);
            const cs = getComputedStyle(body);
            return {stroke: cs.stroke, width: parseFloat(cs.strokeWidth),
                    other: other ? getComputedStyle(other).stroke : null,
                    outline: getComputedStyle(el).outlineWidth};
        }""")
    assert ring["stroke"] not in ("none", ring["other"]), ring
    assert ring["width"] >= 1.4, ring

    focused_id = page.evaluate("document.activeElement.getAttribute('data-node-id')")
    page.evaluate(
        """() => {
            const focused = document.activeElement;
            const other = [...document.querySelectorAll('.graph-node')]
                .find((el) => el !== focused);
            other?.dispatchEvent(new MouseEvent('click', {bubbles: true}));
        }""")
    page.wait_for_timeout(200)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    selected = page.evaluate(
        "document.querySelector('.graph-node[aria-pressed=true]')?.getAttribute('data-node-id')")
    assert selected == focused_id


SMALL_TARGETS_JS = r"""
() => {
  const MIN = 24;
  const out = [];
  for (const el of document.querySelectorAll(
      'button, a[href], select, input, textarea, [role=button], [role=tab]')) {
    const rect = el.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    if (el.tagName === 'A' && style.display.includes('inline') && el.closest('p')) continue;
    const target = el.type === 'checkbox' || el.type === 'radio' ? (el.closest('label') || el) : el;
    const box = target.getBoundingClientRect();
    if (box.width < MIN || box.height < MIN) {
      out.push({label: String(el.getAttribute('aria-label') || el.textContent.trim()
                            || el.tagName).slice(0, 40),
                cls: String(el.className || el.tagName).slice(0, 60),
                tag: el.tagName, type: el.getAttribute('type'),
                w: Math.round(box.width), h: Math.round(box.height)});
    }
  }
  return out;
}
"""


def test_pointer_targets_meet_the_minimum(page: Any) -> None:
    generate(page, "Target size audit")
    for label in ("Chat", "Explore", "Graph", "Compare"):
        goto_mode(page, label)
        small = page.evaluate(SMALL_TARGETS_JS)
        assert small == [], f"{label} has targets under 24x24: {small}"


def test_touch_targets_are_large_enough_on_a_phone(page: Any) -> None:
    generate(page, "Touch target audit")
    page.set_viewport_size({"width": 390, "height": 844})
    for label in ("Explore", "Graph"):
        goto_mode(page, label)
        small = page.evaluate(
            """() => {
                const WANT = 24;
                const out = [];
                for (const el of document.querySelectorAll(
                    'button, select, input[type=range], [role=button], [role=tab]')) {
                  const rect = el.getBoundingClientRect();
                  if (rect.width < 1 || rect.height < 1) continue;
                  if (getComputedStyle(el).visibility === 'hidden') continue;
                  if (rect.height < WANT || rect.width < WANT) {
                    out.push({label: String(el.getAttribute('aria-label')
                                 || el.textContent.trim() || el.tagName).slice(0, 32),
                               w: Math.round(rect.width), h: Math.round(rect.height)});
                  }
                }
                return out;
            }""")
        assert small == [], f"{label} targets under 24px on a phone: {small}"


def test_workspace_digits_switch_modes_and_shift_selects_a_style(page: Any) -> None:
    page.locator("body").click(position={"x": 600, "y": 420})
    for key, label in (("2", "Genealogy"), ("4", "Comparison"), ("1", "Manuscript"),
                       ("3", "Inspect")):
        page.keyboard.press(key)
        page.wait_for_function(
            "(label) => document.querySelector('.rail-btn[aria-current=page]')"
            "?.getAttribute('aria-label') === label", arg=label, timeout=5000)

    before = page.locator(".style-btn.is-on").inner_text()
    page.keyboard.press("Shift+4")
    page.wait_for_function(
        "(before) => document.querySelector('.style-btn.is-on')?.textContent !== before",
        arg=before, timeout=5000)
    assert page.locator(".rail-btn[aria-current=page]").get_attribute("aria-label") == "Inspect"


def test_the_mode_switch_has_four_distinct_named_icons(page: Any) -> None:
    page.keyboard.press("4")
    page.wait_for_timeout(300)
    marks = page.evaluate(
        """() => [...document.querySelectorAll('.rail-btn')].map((button) => ({
            label: button.getAttribute('aria-label'),
            paths: [...button.querySelectorAll(
                'svg path, svg circle, svg rect, svg line, svg polyline, svg polygon')]
                .map((shape) => shape.getAttribute('d') || shape.getAttribute('points')
                    || `${shape.tagName}:${shape.getAttribute('cx')},${shape.getAttribute('cy')},`
                       + `${shape.getAttribute('x')},${shape.getAttribute('y')},`
                       + `${shape.getAttribute('width')},${shape.getAttribute('height')}`),
            stroke: getComputedStyle(button.querySelector('svg')).strokeWidth,
            box: (() => { const rect = button.getBoundingClientRect();
                         return {w: Math.round(rect.width), h: Math.round(rect.height)}; })(),
        }))""")
    assert len(marks) == 4
    for mark in marks:
        assert mark["label"]
        assert mark["box"]["w"] >= 24 and mark["box"]["h"] >= 24
    assert len({tuple(mark["paths"]) for mark in marks}) == 4
    assert len({mark["stroke"] for mark in marks}) == 1


def test_selection_survives_a_mode_change(page: Any) -> None:
    generate(page, "A selection that stays chosen")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas [role='button']", timeout=15000)
    node = page.locator(".graph-canvas [role='button']").first
    node.click()
    chosen = node.get_attribute("data-node-id")
    assert chosen
    inspector = page.locator("[aria-label='Reality provenance']")
    assert inspector.count() >= 1
    assert inspector.first.inner_text().strip()
    page.locator("body").click(position={"x": 600, "y": 420})
    page.keyboard.press("2")
    page.keyboard.press("3")
    page.wait_for_selector(".graph-canvas [role='button'][aria-pressed='true']", timeout=10000)
    assert page.locator(
        ".graph-canvas [role='button'][aria-pressed='true']").first.get_attribute(
            "data-node-id") == chosen


def _serious_axe_violations(page: Any) -> list[dict[str, Any]]:
    if not AXE.exists():
        pytest.fail(f"axe-core is not installed at {AXE}")
    page.add_script_tag(path=str(AXE))
    return page.evaluate(
        """async () => {
            const result = await axe.run(document, {
                runOnly: {type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a",
                                                "wcag21aa", "wcag22aa"]},
            });
            return result.violations
                .filter((v) => v.impact === "serious" || v.impact === "critical")
                .map((v) => ({id: v.id, impact: v.impact, help: v.help,
                              targets: v.nodes.map((n) => n.target.join(" ")).slice(0, 4)}));
        }""")


def test_the_compose_surface_has_no_serious_axe_violations(page: Any) -> None:
    page.wait_for_selector(".chip.sim", timeout=15000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_the_graph_surface_has_no_serious_axe_violations(page: Any) -> None:
    generate(page, "An accessible map of the estuary")
    page.click('button[aria-label="Inspect"]')
    page.wait_for_selector(".graph-canvas [role='button']", timeout=15000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_settings_has_no_serious_axe_violations(page: Any) -> None:
    page.get_by_role("button", name="Settings", exact=True).click()
    page.wait_for_selector(".settings-modal", timeout=10000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_the_command_palette_has_no_serious_axe_violations(page: Any) -> None:
    page.keyboard.press("Control+k")
    page.wait_for_selector(".command-content", timeout=10000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_shortcut_help_has_no_serious_axe_violations(page: Any) -> None:
    page.keyboard.press("?")
    page.wait_for_selector(".help-panel", timeout=10000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_the_onboarding_tour_has_no_serious_axe_violations(page: Any) -> None:
    page.get_by_role("button", name="Start the tour", exact=True).click()
    page.wait_for_selector(".onboarding-step", timeout=10000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_the_mobile_compose_surface_has_no_serious_axe_violations(page: Any) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    page.wait_for_selector("#compose-input", timeout=15000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_explore_has_no_serious_axe_violations(page: Any) -> None:
    generate(page, "An accessible genealogy field")
    page.click('button[aria-label="Genealogy"]')
    page.wait_for_selector(".explore", timeout=15000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)


def test_compare_has_no_serious_axe_violations(page: Any) -> None:
    generate(page, "First accessible reality")
    first_count = page.locator(".ms-seg").count()
    page.fill("#compose-input", "Second accessible reality")
    page.wait_for_function(
        "() => { const b = document.querySelector('button.primary'); return b && !b.disabled; }",
        timeout=5000,
    )
    page.click("button.primary")
    page.wait_for_function(
        "(n) => document.querySelectorAll('.ms-seg').length > n",
        arg=first_count, timeout=45000)
    page.keyboard.press("Control+k")
    page.wait_for_selector(".command-content", timeout=10000)
    page.get_by_text("Go to Compare", exact=True).click()
    page.wait_for_selector(".workspace--compare", timeout=15000)
    options = page.locator(".compare-picker select option")
    first = options.nth(1).get_attribute("value")
    second = options.nth(2).get_attribute("value")
    page.locator(".compare-picker select").nth(0).select_option(first)
    page.locator(".compare-picker select").nth(1).select_option(second)
    page.wait_for_selector(".cmp", timeout=15000)
    violations = _serious_axe_violations(page)
    assert not violations, json.dumps(violations, indent=2)
