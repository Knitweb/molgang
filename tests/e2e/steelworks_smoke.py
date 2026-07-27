#!/usr/bin/env python3
"""Steelworks start-environment browser smoke (Playwright, headless).

Serves web/ statically, opens steelworks.html and checks: index loads, the
default detailed site builds a scene with real terrain (buildings, water or
rivers), switching to another detailed site rebuilds, search filters, and
the OSM attribution is visible. Exit 0 = pass.
Run: python3 tests/e2e/steelworks_smoke.py
"""
from __future__ import annotations

import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
OUT = ROOT / "tests" / "e2e" / "artifacts"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(WEB))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/steelworks.html"
    failures: list[str] = []
    check = lambda ok, msg: (print(f"  {'✓' if ok else '✗ FAIL:'} {msg}"),
                             failures.append(msg) if not ok else None)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" else None)
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_function("window.__steel !== undefined", timeout=15000)
        page.evaluate("window.__steel.ready")
        page.wait_for_timeout(1500)

        check(not errors, f"no console/page errors ({errors[:2]})")
        n_sites = page.evaluate("window.__steel.index.sites.length")
        check(n_sites >= 200, f"worldwide index loaded ({n_sites} sites)")
        name = page.text_content("#i-name") or ""
        check(name.strip() not in ("", "—"), f"default site loaded: {name}")
        c = page.evaluate("window.__steel.counts")
        check(c["buildings"] >= 10, f"real footprints built ({c['buildings']})")
        check(c["rivers"] + c["water"] > 0,
              f"water context present (rivers={c['rivers']} water={c['water']})")
        attrib = page.text_content("#attrib") or ""
        check("OpenStreetMap" in attrib, "OSM attribution visible")
        page.screenshot(path=str(OUT / "steelworks_default.png"))

        # Switch to another detailed site and verify a rebuild.
        other = page.evaluate(
            "(() => { const d = window.__steel.index.sites.filter(s=>s.detail);"
            " return d[Math.min(3, d.length-1)].id; })()")
        page.evaluate(f"window.__steel.choose('{other}')")
        page.wait_for_timeout(2500)
        name2 = page.text_content("#i-name") or ""
        check(name2.strip() not in ("", name.strip()),
              f"site switch rebuilds ({name2.strip()[:40]})")
        c2 = page.evaluate("window.__steel.counts")
        check(c2["buildings"] > 0, f"second site has footprints ({c2['buildings']})")
        page.screenshot(path=str(OUT / "steelworks_second.png"))

        page.fill("#search", "tata")
        page.wait_for_timeout(300)
        hits = page.evaluate("document.querySelectorAll('#sitelist button').length")
        check(hits >= 1, f"search filters the worldwide list ({hits} hits)")
        check(not errors, f"still no errors after flow ({errors[:2]})")
        browser.close()
    srv.shutdown()
    print(f"\n{'PASS' if not failures else f'{len(failures)} FAILURES'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
