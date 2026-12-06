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

playwright_api = pytest.importorskip("playwright.sync_api",
                                     reason="playwright not installed")
sync_playwright = playwright_api.sync_playwright

ROOT = Path(__file__).resolve().parents[2]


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


def test_the_shell_renders_and_labels_a_simulated_provider(page: Any) -> None:
    assert page.locator(".shell").count() == 1
    # Capabilities arrive asynchronously; the badge is the shell's single statement of that.
    page.wait_for_selector(".chip.sim", timeout=15000)
    assert "simulated" in page.locator(".chip.sim").first.inner_text().lower()
    assert page.locator("#compose-input").count() == 1


def test_generating_appends_the_servers_own_text(page: Any) -> None:
    generate(page, "The quick brown fox jumps over")
    assert page.locator(".ms-seg").count() >= 1
    segment = page.locator(".ms-seg").first
    assert "generated" in segment.locator(".ms-kind").inner_text().lower()
    assert segment.locator(".ms-text").inner_text().strip() != ""
    assert not page._noema_errors, f"page errors: {page._noema_errors}"


def test_the_manuscript_survives_a_reload(page: Any) -> None:
    generate(page, "A lantern on the harbour wall")
    assert page.locator(".ms-seg").count() >= 1
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".shell", timeout=15000)
    deadline = time.time() + 15
    while time.time() < deadline and page.locator(".ms-seg").count() == 0:
        time.sleep(0.2)
    assert page.locator(".ms-seg").count() >= 1


def test_the_graph_workspace_draws_a_visible_canvas(page: Any) -> None:
    generate(page, "A bell across the water")
    page.click('button[aria-label="Graph"]')
    page.wait_for_selector(".graph-canvas", timeout=15000)
    box = page.locator(".graph-canvas").first.bounding_box()
    assert box is not None and box["width"] > 0 and box["height"] > 0
    assert page.locator(".graph-canvas [role='button']").count() >= 1
