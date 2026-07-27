#!/usr/bin/env python3
"""Rivierlab (kids' levels) browser smoke — Playwright, headless.

Walks all four activities through their win paths via UI + the __rivier
hook: water-cycle molecule catching, gold panning (density), brick firing
(temperature window + wet-clay guard), water purification (layer order +
cooling-water vs drinking choice), and the 4/4 diploma. Exit 0 = pass.
"""
from __future__ import annotations

import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "e2e" / "artifacts"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "web"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/rivierlab.html"
    failures: list[str] = []
    check = lambda ok, msg: (print(f"  {'✓' if ok else '✗ FAIL:'} {msg}"),
                             failures.append(msg) if not ok else None)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" else None)
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_function("window.__rivier !== undefined", timeout=10000)
        page.wait_for_timeout(800)
        check(not errors, f"no console/page errors ({errors[:2]})")

        # Brick: wet clay must refuse the oven; 1000C in window wins.
        page.click("#h-brick")
        page.click("#b-scoop")
        page.click("#b-bake")
        st = page.text_content("#b-status") or ""
        check("drogen" in st.lower() or "nat" in st.lower() or
              page.evaluate("window.__rivier.brick.stage") == "nat",
              "wet clay is refused by the oven")
        page.click("#b-dry")
        page.eval_on_selector("#b-temp", "el => { el.value = 1300; "
                              "el.dispatchEvent(new Event('input')); }")
        page.click("#b-bake")
        check(page.evaluate("window.__rivier.brick.stage") == "kapot",
              "1300 C cracks the brick (too hot)")
        page.click("#b-scoop"); page.click("#b-dry")
        page.eval_on_selector("#b-temp", "el => { el.value = 1000; "
                              "el.dispatchEvent(new Event('input')); }")
        page.click("#b-bake")
        check(page.evaluate("window.__rivier.brick.stage") == "gebakken",
              "1000 C fires a proper brick")
        page.click("[data-close=m-brick]")

        # Water: wrong order fails, right order purifies, drink is refused,
        # cooling water wins.
        page.click("#h-water")
        page.evaluate("window.__rivier.layers = []")
        for l in ("kool", "zand", "grind"):
            page.click(f"[data-layer={l}]")
        page.click("#w-run")
        st = page.text_content("#w-status") or ""
        check("troebel" in st.lower(), "wrong layer order stays murky")
        for l in ("grind", "zand", "kool"):
            page.click(f"[data-layer={l}]")
        page.click("#w-run")
        page.click("[data-dest=drink]")
        check(not page.evaluate("window.__rivier.state.water"),
              "drinking filtered water is (correctly) refused")
        page.click("[data-dest=koel]")
        check(page.evaluate("window.__rivier.state.water"),
              "cooling water to the steel oven wins the activity")
        page.click("[data-close=m-water]")

        # Gold: scoop, swirl via synthetic drags -> sand out, gold stays.
        page.click("#h-gold")
        page.click("#g-scoop")
        page.evaluate("""
          (() => {
            const c = document.querySelector('#c-gold');
            const r = c.getBoundingClientRect();
            const cx = r.left + r.width/2, cy = r.top + r.height/2;
            for (let t = 0; t < 260; t++) {
              const a = t * 0.35;
              c.dispatchEvent(new PointerEvent('pointermove', {
                bubbles: true, buttons: 1,
                clientX: cx + Math.cos(a) * 90,
                clientY: cy + Math.sin(a) * 60 }));
            }
          })()""")
        check(page.evaluate("window.__rivier.state.gold"),
              "swirling pans the gold (sand washes out)")
        page.click("[data-close=m-gold]")

        # Cycle: crank the sun, force a rainy cloud, catch all four phases.
        page.click("#h-cycle")
        page.eval_on_selector("#sun", "el => { el.value = 100; "
                              "el.dispatchEvent(new Event('input')); }")
        page.evaluate("window.__rivier.forceCloud(40)")
        page.wait_for_timeout(1500)
        page.evaluate("""
          (() => {
            const c = document.querySelector('#c-cycle');
            const r = c.getBoundingClientRect();
            const at = (x, y) => c.dispatchEvent(new PointerEvent('pointerdown',
              { bubbles: true, clientX: r.left + x * r.width / 680,
                clientY: r.top + y * r.height / 330 }));
            at(460, 58);            // cloud
            at(420, 290);           // river
          })()""")
        deadline = 40
        while deadline and not page.evaluate(
                "window.__rivier.phases.damp && window.__rivier.phases.regen"):
            page.evaluate("""
              (() => {
                const c = document.querySelector('#c-cycle');
                const r = c.getBoundingClientRect();
                const R = window.__rivier;
                const hit = (arr) => {
                  const v = arr.find(v => v.mol);
                  if (!v) return;
                  c.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true,
                    clientX: r.left + v.x * r.width / 680,
                    clientY: r.top + v.y * r.height / 330 }));
                };
                hit(window.cVaporRef || []);
              })()""")
            # direct phase taps through exposed arrays are fiddly; use clicks
            # on molecule positions via a JS sweep instead:
            page.evaluate("""
              (() => {
                const c = document.querySelector('#c-cycle');
                const r = c.getBoundingClientRect();
                for (let x = 60; x < 640; x += 40)
                  for (const y of [120, 180, 230])
                    c.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true,
                      clientX: r.left + x * r.width / 680,
                      clientY: r.top + y * r.height / 330 }));
              })()""")
            page.wait_for_timeout(300)
            deadline -= 1
        check(page.evaluate("window.__rivier.state.cycle"),
              "all four H2O phases caught -> cycle complete")

        n = page.evaluate(
            "Object.values(window.__rivier.state).filter(Boolean).length")
        check(n == 4, f"all activities complete ({n}/4)")
        page.wait_for_timeout(500)
        check(page.evaluate(
            "document.querySelector('#m-diploma').classList.contains('open')"),
            "diploma modal opens at 4/4")
        page.screenshot(path=str(OUT / "rivierlab_diploma.png"))
        page.click("[data-close=m-diploma]")
        page.screenshot(path=str(OUT / "rivierlab_panorama.png"))
        check(not errors, f"still no errors after full play ({errors[:2]})")
        browser.close()
    srv.shutdown()
    print(f"\n{'PASS' if not failures else f'{len(failures)} FAILURES'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
