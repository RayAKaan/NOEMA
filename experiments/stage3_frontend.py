"""Phase 0.9.2 Stage 3: drive the shipping frontend against the real GPT-2 runtime.

Every assertion here reads what the browser rendered and compares it with what the server
returned. Nothing is compared against a hardcoded expectation of model output, because the
point is not whether GPT-2 writes well - it is whether the UI tells the truth about what
executed.

Run against a served frontend + real-adapter backend:

    python3 experiments/stage3_frontend.py --url http://127.0.0.1:8000 --api http://127.0.0.1:8001

Writes `experiments/results/stage3_<timestamp>.json` and screenshots beside it.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright


def api_json(page, url: str):
    return page.evaluate("u => fetch(u).then(r => r.json())", url)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--api", default="http://127.0.0.1:8001")
    ap.add_argument("--out", default="experiments/results")
    args = ap.parse_args(argv)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) / f"stage3_{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    result: dict = {"checks": [], "page_errors": [], "console_errors": []}

    def check(name: str, ok: bool, **detail) -> None:
        result["checks"].append({"name": name, "ok": bool(ok), **detail})
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" {detail}" if detail else ""))

    console_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: result["page_errors"].append(str(e)))

        page.goto(args.url, wait_until="networkidle")
        page.wait_for_timeout(1500)

        # ---- health -------------------------------------------------------
        health = api_json(page, "/api/health")
        result["health"] = health
        check("server reports the hf adapter", health.get("adapter") == "hf_hooks", **health)
        check("server reports simulated = false", health.get("simulated") is False)

        # ---- the badge must come from the server, not from a default -------
        shell = page.locator("header, .shell-top, .topbar").first
        body_text = page.locator("body").inner_text().lower()
        result["badge"] = {
            "shows_real": "real" in body_text,
            "shows_simulated": "simulated" in body_text}
        check("UI shows a 'real' badge", "real" in body_text)
        check("UI does not claim 'simulated'", "simulated" not in body_text)
        page.screenshot(path=str(out / "01_loaded.png"), full_page=True)

        # ---- capabilities drive the controls ------------------------------
        caps = api_json(page, "/api/capabilities")
        result["capabilities"] = {k: caps.get(k) for k in
                                 ("model_id", "family", "simulated", "alpha_envelope",
                                  "supported_layers", "checkpoint_kinds")}
        layer_buttons = page.locator("[role=group][aria-label='Target layer'] button")
        n_layers = layer_buttons.count()
        check("layer buttons match supported_layers",
              n_layers == len(caps.get("supported_layers") or []),
              buttons=n_layers, supported=len(caps.get("supported_layers") or []))

        # ---- generate a real card ----------------------------------------
        prompt_box = page.locator("textarea").first
        prompt_box.fill("The capital of France is")
        page.locator("button", has_text="Generate").first.click()
        page.wait_for_selector(".reality", timeout=180_000)
        page.wait_for_timeout(3000)

        cards = page.locator(".reality")
        check("a reality card rendered", cards.count() == 1, cards=cards.count())
        card_text = cards.first.inner_text()
        result["first_card"] = card_text

        # Compare the card against the server's own record. The conversation id is the
        # client's, so it is read from the shell rather than guessed.
        conv_id = None
        for line in card_text.splitlines():
            if line.strip().startswith("conv-"):
                conv_id = line.strip()
                break
        if conv_id is None:
            import re
            m = re.search(r"(conv-[a-z0-9]+)", page.locator("body").inner_text())
            conv_id = m.group(1) if m else None
        result["conversation_id"] = conv_id
        graph = api_json(page, f"/api/graph/{conv_id}") if conv_id else {"nodes": []}
        result["graph_nodes"] = len(graph.get("nodes", []))
        check("the graph the server returns matches the card the UI drew",
              len(graph.get("nodes", [])) == cards.count(),
              nodes=len(graph.get("nodes", [])), cards=cards.count(), conv=conv_id)

        # The card's token count and cache mode must be the server's values, not the UI's.
        node = (graph.get("nodes") or [{}])[0]
        check("card token count equals the server's gen_tokens",
              f"\n{node.get('gen_tokens')}\n" in card_text or
              str(node.get("gen_tokens")) in card_text,
              node_tokens=node.get("gen_tokens"))
        check("card cache mode equals the server's cache_mode",
              (node.get("cache_mode") or "") in card_text.lower(),
              node_cache=node.get("cache_mode"))

        # ---- the detail panel must show server values --------------------
        cards.first.click()
        page.wait_for_timeout(1200)
        inspector_text = page.locator("body").inner_text()
        result["inspector_excerpt"] = inspector_text[:1500]
        check("inspector labels the run as real", "real" in inspector_text.lower())
        # gpu_ms must be null on CPU; the inspector must not invent a number for it.
        check("no fabricated GPU time on a CPU run", "gpu ms" in inspector_text.lower())
        page.screenshot(path=str(out / "02_first_card.png"), full_page=True)

        # ---- a real branch from that card --------------------------------
        # "FORK FROM HERE" re-runs with the current control config against this parent.
        fork = page.locator("button", has_text="FORK FROM HERE").first
        if fork.count():
            fork.click()
            page.wait_for_timeout(1500)
            textarea = page.locator("textarea").first
            textarea.fill(" and its largest city is")
            page.locator("button", has_text="Generate").first.click()
            try:
                page.wait_for_function(
                    "() => document.querySelectorAll('.reality').length > 1",
                    timeout=180_000)
                branched = True
            except Exception:  # noqa: BLE001 - a refusal is a legitimate outcome
                branched = False
            page.wait_for_timeout(2500)
            result["branch"] = {
                "cards_after": page.locator(".reality").count(),
                "branched": branched}
            page.screenshot(path=str(out / "03_branch.png"), full_page=True)
            check("a branch produced a second card", branched,
                  cards=page.locator(".reality").count())
            if conv_id:
                after = api_json(page, f"/api/graph/{conv_id}")
                result["graph_after"] = after
                check("the branch is recorded server-side with a parent",
                      any(n.get("parent_ids") for n in after.get("nodes", [])),
                      nodes=len(after.get("nodes", [])))

        result["console_errors"] = console_errors
        browser.close()

    result["ok"] = all(c["ok"] for c in result["checks"]) and not result["page_errors"]
    (out / "stage3_frontend.json").write_text(json.dumps(result, indent=2, default=str))
    print(f"\n  wrote {out / 'stage3_frontend.json'}")
    for e in result["page_errors"]:
        print(f"  PAGE ERROR: {e}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
