"""Deterministic local visual regression for the NOEMA web client.

Usage:
    python tools/visual_regression.py --update   # intentional baseline update
    python tools/visual_regression.py            # compare against the baselines

The command starts a throwaway API and static web server, drives the shipped client at a
fixed viewport, captures the named surfaces, and compares them with the retained baselines in
``tests/visual/baseline``. Temporary screenshots, diff images and reports go to
``.tmp/phase7-visual``.

Only Playwright and Pillow are used. A baseline is never replaced by a normal comparison run:
``--update`` is a separate, explicit action, and it still refuses to write when horizontal
overflow or an important element overlap is detected.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tests" / "visual" / "baseline"
ARTEFACTS = ROOT / ".tmp" / "phase7-visual"
ACTUAL = ARTEFACTS / "actual"
DIFF = ARTEFACTS / "diff"
STORE = ARTEFACTS / "store"

VIEWPORT = {"width": 1440, "height": 900}
PHONE = {"width": 390, "height": 844}
PIXEL_THRESHOLD = 8
MAX_CHANGED_PERCENT = 0.10
GEOMETRY_TOLERANCE = 2.0
MASK_SELECTORS = (".topbar-crumb",)

BOX_SELECTORS = (
    ".topbar", ".rail", ".shell-main", ".workspace", ".workspace-main",
    "#workspace-dock", ".ms-body", ".compose-prompt", ".graph-canvas", ".inspector",
    ".settings-modal", ".compare-body", ".pane-switch", ".command-content", ".help-panel",
)
OVERLAP_PAIRS = (
    (".rail", ".shell-main"),
    (".topbar", ".workspace"),
    (".workspace-main", "#workspace-dock"),
)
LOG_HANDLES: list[Any] = []


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for(url: str, timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.25)
    raise RuntimeError(f"timed out waiting for {url}")


def start_servers() -> tuple[subprocess.Popen[bytes], subprocess.Popen[bytes], str, str]:
    shutil.rmtree(STORE, ignore_errors=True)
    STORE.mkdir(parents=True, exist_ok=True)
    api_port, web_port = free_port(), free_port()
    env = dict(os.environ, NOEMA_STORE_DIR=str(STORE), PYTHONIOENCODING="utf-8")
    # Kept open for the child processes' lifetime; stop_servers closes them.
    api_log = open(ARTEFACTS / "api.log", "wb")  # noqa: SIM115
    web_log = open(ARTEFACTS / "web.log", "wb")  # noqa: SIM115
    LOG_HANDLES.extend([api_log, web_log])
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "tools.visual_api:app",
         "--host", "127.0.0.1", "--port", str(api_port), "--log-level", "warning"],
        cwd=str(ROOT), env=env, stdout=api_log, stderr=subprocess.STDOUT,
    )
    web = subprocess.Popen(
        [sys.executable, "web/static_server.py", "--host", "127.0.0.1",
         "--port", str(web_port), "--api", f"http://127.0.0.1:{api_port}"],
        cwd=str(ROOT), env=env, stdout=web_log, stderr=subprocess.STDOUT,
    )
    return api, web, f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{web_port}"


def stop_servers(*processes: subprocess.Popen[bytes]) -> None:
    for process in processes:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    while LOG_HANDLES:
        LOG_HANDLES.pop().close()


def normalise(page: Any) -> None:
    """Replace values that are genuinely per-run, never product content.

    Reality ids carry a timestamp/random prefix, the rail shows their suffixes, and the
    inspector prints creation time. Everything else - labels, counts, relations, states,
    hashes of configuration, token ranges - stays as recorded.
    """
    page.evaluate(
        """() => {
            const rules = [
                [/conv-[a-z0-9]+/gi, 'conv-visual'],
                [/r_[0-9a-f]+/gi, 'r_visual'],
                [/R_[0-9A-F]+/g, 'R_VISUAL'],
                [/\\b[0-9a-f]{8}\\b/gi, 'visualid'],
                [/\\d{1,2}\\/\\d{1,2}\\/\\d{4}, \\d{1,2}:\\d{2}:\\d{2} [AP]M/g, '<time>'],
            ];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                let value = node.nodeValue;
                for (const [pattern, replacement] of rules) value = value.replace(pattern, replacement);
                if (value !== node.nodeValue) node.nodeValue = value;
            }
        }""")


def stabilise(page: Any) -> None:
    page.evaluate(
        """async () => {
            if (document.fonts?.ready) await document.fonts.ready;
            window.scrollTo(0, 0);
            for (const element of document.querySelectorAll('.scroll')) element.scrollTop = 0;
            if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
        }""")
    page.wait_for_timeout(250)


def boxes(page: Any) -> dict[str, dict[str, float]]:
    return page.evaluate(
        """(selectors) => {
            const out = {};
            for (const selector of selectors) {
                const element = document.querySelector(selector);
                if (!element) continue;
                const style = getComputedStyle(element);
                if (style.display === 'none' || style.visibility === 'hidden') continue;
                const rect = element.getBoundingClientRect();
                if (rect.width < 1 || rect.height < 1) continue;
                out[selector] = {x: rect.x, y: rect.y, w: rect.width, h: rect.height};
            }
            return out;
        }""", list(BOX_SELECTORS))


def overlaps(found: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for first, second in OVERLAP_PAIRS:
        one, two = found.get(first), found.get(second)
        if not one or not two:
            continue
        width = min(one["x"] + one["w"], two["x"] + two["w"]) - max(one["x"], two["x"])
        height = min(one["y"] + one["h"], two["y"] + two["h"]) - max(one["y"], two["y"])
        if width > 2 and height > 2:
            out.append({"a": first, "b": second,
                        "area": round(max(0.0, width) * max(0.0, height), 1)})
    return out


def capture(page: Any, name: str, report: dict[str, Any]) -> None:
    normalise(page)
    stabilise(page)
    overflow = page.evaluate(
        "() => ({inner: innerWidth, scroll: document.documentElement.scrollWidth})")
    wide = page.evaluate(
        """() => [...document.querySelectorAll('body *')]
            .filter((element) => {
                const rect = element.getBoundingClientRect();
                const style = getComputedStyle(element);
                return rect.width > 0 && style.display !== 'none'
                    && rect.right > innerWidth + 1;
            })
            .map((element) => ({
                tag: element.tagName,
                cls: String(element.className || '').slice(0, 70),
                right: Math.round(element.getBoundingClientRect().right),
                width: Math.round(element.getBoundingClientRect().width),
            }))
            .slice(0, 12)""")
    found = boxes(page)
    overlap = overlaps(found)
    text = page.evaluate("() => document.body.innerText.replace(/\\s+/g, ' ').trim()")
    masks = [page.locator(selector) for selector in MASK_SELECTORS
             if page.locator(selector).count()]
    target = ACTUAL / f"{name}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(target), full_page=True, mask=masks)
    report[name] = {
        "screenshot": str(target),
        "overflow": overflow,
        "overflow_ok": overflow["scroll"] <= overflow["inner"] + 1,
        "wide": wide,
        "overlap": overlap,
        "boxes": found,
        "text": text,
        "masks": [selector for selector in MASK_SELECTORS
                  if page.locator(selector).count()],
    }


def generate(page: Any, prompt: str, expected: int) -> None:
    page.fill("#compose-input", prompt)
    page.wait_for_function(
        "() => { const b = document.querySelector('button.primary'); return b && !b.disabled; }",
        timeout=10_000)
    page.click("button.primary")
    page.wait_for_function(
        f"() => document.querySelectorAll('.ms-seg').length >= {expected}", timeout=45_000)
    page.wait_for_timeout(400)


def drive(page: Any, web: str, report: dict[str, Any]) -> None:
    page.goto(web, wait_until="domcontentloaded")
    page.wait_for_selector(".chip.sim", timeout=15_000)
    page.wait_for_selector(".ms-body", timeout=15_000)
    page.wait_for_selector(".ms-empty", timeout=15_000)
    page.emulate_media(reduced_motion="reduce", color_scheme="light")
    page.add_style_tag(content="""
        *, *::before, *::after {
          animation-duration: 0s !important; animation-delay: 0s !important;
          transition-duration: 0s !important; transition-delay: 0s !important;
          caret-color: transparent !important;
        }
    """)
    capture(page, "compose-empty", report)

    generate(page, "A lantern on the harbour wall", 1)
    generate(page, "A lantern on the harbour wall at dawn", 2)
    capture(page, "compose-populated", report)

    page.click("button[aria-label='Genealogy']")
    page.wait_for_selector(".explore", timeout=15_000)
    capture(page, "explore", report)

    page.click("button[aria-label='Inspect']")
    page.wait_for_selector(".graph-canvas [role='button']", timeout=15_000)
    capture(page, "graph", report)

    page.locator(".graph-canvas [role='button']").first.click()
    page.wait_for_selector(".inspector", timeout=15_000)
    capture(page, "inspect", report)

    page.keyboard.press("4")
    page.wait_for_selector(".compare-picker select", timeout=15_000)
    selects = page.locator(".compare-picker select")
    options = selects.nth(0).locator("option")
    if options.count() >= 3:
        value_a = options.nth(1).get_attribute("value")
        value_b = options.nth(2).get_attribute("value")
        selects.nth(0).select_option(value_a)
        selects.nth(1).select_option(value_b)
        page.wait_for_selector(".cmp", timeout=20_000)
        page.wait_for_timeout(400)
    capture(page, "compare", report)

    page.click("button[title='Settings']")
    page.wait_for_selector(".settings-modal", timeout=10_000)
    capture(page, "settings", report)
    page.click(".settings-modal button[aria-label='Close']")
    page.wait_for_timeout(250)

    page.set_viewport_size(PHONE)
    page.click("button[aria-label='Manuscript']")
    page.wait_for_timeout(400)
    capture(page, "mobile-390", report)

    page.set_viewport_size(VIEWPORT)
    page.click("button[aria-label='Manuscript']")
    page.wait_for_timeout(300)
    if page.locator(".notice-x").count():
        page.locator(".notice-x").first.click()

    def fail_branch(route: Any) -> None:
        route.fulfill(status=500, content_type="application/json",
                      body=json.dumps({"detail": "visual regression forced failure"}))

    page.route("**/api/branch", fail_branch)
    try:
        page.fill("#compose-input", "A request that fails")
        page.wait_for_function(
            "() => { const b = document.querySelector('button.primary');"
            " return b && !b.disabled; }", timeout=10_000)
        page.click("button.primary")
        page.wait_for_selector(".notice", timeout=15_000)
        capture(page, "error-1440", report)
    finally:
        page.unroute("**/api/branch")


def compare_image(name: str, failures: list[str]) -> dict[str, Any]:
    expected_path = BASELINE / f"{name}.png"
    actual_path = ACTUAL / f"{name}.png"
    expected = Image.open(expected_path).convert("RGB")
    actual = Image.open(actual_path).convert("RGB")
    if expected.size != actual.size:
        failures.append(f"{name}: image geometry changed {expected.size} -> {actual.size}")
        return {"size_before": expected.size, "size_after": actual.size, "changed_percent": 100.0}
    difference = ImageChops.difference(expected, actual)
    mask = difference.convert("L").point(lambda value: 255 if value > PIXEL_THRESHOLD else 0)
    changed = sum(mask.histogram()[1:])
    total = expected.size[0] * expected.size[1]
    percent = 100.0 * changed / total
    extremes = difference.getextrema()
    max_delta = max(channel[1] for channel in extremes)
    bbox = difference.getbbox()
    diff_path = DIFF / f"{name}.png"
    diff_path.parent.mkdir(parents=True, exist_ok=True)
    highlighted = actual.copy()
    red = Image.new("RGB", actual.size, (255, 0, 0))
    highlighted.paste(red, mask=mask)
    highlighted.save(diff_path)
    if percent > MAX_CHANGED_PERCENT:
        failures.append(
            f"{name}: {percent:.3f}% pixels changed (limit {MAX_CHANGED_PERCENT:.3f}%), "
            f"max channel delta {max_delta}, bbox {bbox}, diff {diff_path}")
    return {"changed_percent": round(percent, 5), "changed_pixels": changed,
            "total_pixels": total, "max_channel_delta": max_delta,
            "bbox": bbox, "diff": str(diff_path)}


def compare_metrics(name: str, current: dict[str, Any], baseline: dict[str, Any],
                    failures: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"geometry": [], "overflow": current["overflow"],
                          "overlap": current["overlap"]}
    if not current["overflow_ok"]:
        failures.append(f"{name}: horizontal overflow {current['overflow']}")
    if current["overlap"]:
        failures.append(f"{name}: important elements overlap {current['overlap']}")
    before = baseline.get(name, {}).get("boxes", {})
    after = current.get("boxes", {})
    for selector in sorted(set(before) | set(after)):
        old, new = before.get(selector), after.get(selector)
        if old is None or new is None:
            out["geometry"].append({"selector": selector, "before": old, "after": new})
            continue
        delta = {key: round(new[key] - old[key], 1) for key in ("x", "y", "w", "h")}
        if any(abs(value) > GEOMETRY_TOLERANCE for value in delta.values()):
            out["geometry"].append({"selector": selector, "delta": delta,
                                    "before": old, "after": new})
    for entry in out["geometry"]:
        failures.append(f"{name}: geometry changed for {entry['selector']}: {entry}")
    old_text = baseline.get(name, {}).get("text")
    if old_text is not None and old_text != current.get("text"):
        delta = list(difflib.unified_diff(
            [old_text], [current.get("text", "")], fromfile="baseline", tofile="current",
            lineterm="", n=0))[:12]
        out["text_diff"] = delta
        failures.append(f"{name}: visible text changed: {delta}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true",
                        help="replace the retained baselines with this captured run")
    args = parser.parse_args()

    BASELINE.mkdir(parents=True, exist_ok=True)
    ACTUAL.mkdir(parents=True, exist_ok=True)
    DIFF.mkdir(parents=True, exist_ok=True)

    api, web, _api_url, web_url = start_servers()
    report: dict[str, Any] = {}
    try:
        wait_for(f"{web_url}/api/health")
        wait_for(f"{web_url}/")
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            executable = os.environ.get("NOEMA_CHROMIUM_EXECUTABLE") or None
            browser = playwright.chromium.launch(args=["--no-sandbox"],
                                                 executable_path=executable)
            context = browser.new_context(
                viewport=VIEWPORT, device_scale_factor=1, reduced_motion="reduce",
                color_scheme="light", locale="en-US", timezone_id="UTC",
            )
            page = context.new_page()
            page.on("pageerror", lambda exc: report.setdefault("page_errors", []).append(str(exc)))
            drive(page, web_url, report)
            context.close()
            browser.close()
    finally:
        stop_servers(api, web)

    failures: list[str] = []
    comparison: dict[str, Any] = {}
    if args.update:
        hard = [name for name, entry in report.items()
                if isinstance(entry, dict)
                and (not entry.get("overflow_ok", True) or entry.get("overlap"))]
        if hard:
            for name in hard:
                print(f"layout failure {name}: overflow={report[name]['overflow']} "
                      f"overlap={report[name]['overlap']} wide={report[name]['wide']}")
            failures.append(f"refusing to update baselines with layout failures: {hard}")
        else:
            for name in [key for key, value in report.items() if isinstance(value, dict)]:
                shutil.copy2(ACTUAL / f"{name}.png", BASELINE / f"{name}.png")
            (BASELINE / "metrics.json").write_text(
                json.dumps({key: value for key, value in report.items()
                            if isinstance(value, dict)}, indent=2, sort_keys=True) + "\n",
                encoding="utf-8", newline="\n")
            print(f"updated {len(report)} baselines in {BASELINE}")
    else:
        baseline_metrics_path = BASELINE / "metrics.json"
        baseline_metrics = (json.loads(baseline_metrics_path.read_text(encoding="utf-8"))
                            if baseline_metrics_path.exists() else {})
        for name, entry in report.items():
            if not isinstance(entry, dict):
                continue
            if not (BASELINE / f"{name}.png").exists():
                failures.append(f"{name}: no baseline image")
                continue
            pixels = compare_image(name, failures)
            geometry = compare_metrics(name, entry, baseline_metrics, failures)
            comparison[name] = {"pixels": pixels, "geometry": geometry}
            print(f"{name}: changed={pixels['changed_percent']:.3f}% "
                  f"geometry_changes={len(geometry['geometry'])} "
                  f"overflow_ok={entry['overflow_ok']} overlaps={len(entry['overlap'])}")
        (ARTEFACTS / "comparison.json").write_text(
            json.dumps(comparison, indent=2, sort_keys=True) + "\n",
            encoding="utf-8", newline="\n")

    if report.get("page_errors"):
        failures.append(f"page errors: {report['page_errors']}")
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    print("visual regression passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
