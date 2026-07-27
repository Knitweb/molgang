#!/usr/bin/env python3
"""Viscosity room browser smoke test (Playwright, headless).

Serves web/ statically, opens viscosity-room.html, and walks the core flow:
plug in -> stirrer on -> power drawn & rpm reached -> mixedness rises ->
88% slib locks the motor and trips the breaker. Saves a screenshot.
Exit 0 = pass. Run: python3 tests/e2e/viscosity_room_smoke.py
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


def serve(port: int) -> http.server.ThreadingHTTPServer:
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(WEB))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    srv = serve(0)
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}/viscosity-room.html"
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
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(2500)

        check(not errors, f"no console/page errors ({errors[:2]})")
        pel = page.text_content("#r-pel") or ""
        check(pel.strip() not in ("", "—"), f"sim ticking, meter shows '{pel}'")

        # Core flow: plug in, switch on, expect rpm + power.
        page.click("#b-plug")
        page.click("#b-on")
        page.wait_for_timeout(2500)
        rpm = page.text_content("#r-rpm") or ""
        check(rpm.strip().startswith("300"), f"stirrer reaches 300 rpm ('{rpm}')")
        pel_w = page.evaluate(
            "parseFloat(document.querySelector('#r-pel').textContent)")
        check(pel_w and pel_w * 1000 > 10, f"motor draws power ({pel_w} kW)")
        mix0 = page.evaluate(
            "parseFloat(document.querySelector('#r-mix').textContent)")
        page.wait_for_timeout(5000)
        mix1 = page.evaluate(
            "parseFloat(document.querySelector('#r-mix').textContent)")
        check(mix1 > mix0 + 3, f"mixedness rises while stirring ({mix0} -> {mix1}%)")
        page.screenshot(path=str(OUT / "viscosity_room_stirring.png"))

        # Silicon-wash level: start, both channels, gentle stir, fast-forward.
        page.click("#b-lvl")
        page.click("#b-28")
        page.click("#b-40")
        page.eval_on_selector("#s-rpm", "el => { el.value = 60; "
                              "el.dispatchEvent(new Event('input')); }")
        snap = page.evaluate("window.__visc.fastForward(360)")
        check(snap["captured_pct"] >= 60,
              f"level: correct play captures {snap['captured_pct']:.0f}% "
              f"(>=60), {snap['stars']} stars")
        page.wait_for_timeout(600)
        cap_txt = page.text_content("#l-cap") or ""
        check("★" in cap_txt, f"level HUD shows stars ('{cap_txt.strip()}')")
        page.screenshot(path=str(OUT / "viscosity_room_level.png"))

        # Fresh tank for the paste case below.
        page.click("#b-reset")
        page.click("#b-plug")
        page.click("#b-on")
        page.wait_for_timeout(400)

        # Paste case: 88% slib must overload and trip the breaker.
        page.eval_on_selector("#s-w", "el => { el.value = 88; "
                              "el.dispatchEvent(new Event('input')); }")
        page.wait_for_timeout(9000)
        status = page.text_content("#status") or ""
        check("ZEKERING" in status or "OVERBELAST" in status,
              f"paste locks/trips ('{status.strip()}')")
        page.screenshot(path=str(OUT / "viscosity_room_paste.png"))
        check(not errors, f"still no errors after flow ({errors[:2]})")
        browser.close()
    srv.shutdown()

    print(f"\n{'PASS' if not failures else f'{len(failures)} FAILURES'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
