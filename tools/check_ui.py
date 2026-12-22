"""Smoke test the packaged dashboard and the HTTP API in Chromium."""

import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from check_fleet import check
from check_mobile import visit
from playwright.sync_api import expect, sync_playwright


@contextmanager
def server():
    p = subprocess.Popen(
        [sys.executable, "-m", "lab", "serve", "--port", "18765"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert "Dashboard ready" in p.stdout.readline()
        yield "http://127.0.0.1:18765/"
    finally:
        p.terminate()
        p.wait(timeout=10)


def test(browser, url, mobile):
    page = browser.new_page(viewport=dict(width=375 if mobile else 1360, height=980))
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    expect(page.locator("#adapt")).to_contain_text("Resistance", timeout=30000)
    if not mobile:
        for key in page.locator("#case option").evaluate_all(
            "opts=>opts.map(o=>o.value)"
        ):
            page.select_option("#case", key)
            expect(page.locator("#save")).to_be_enabled(timeout=20000)
            expect(page.locator("#notice")).to_be_empty()
        page.select_option("#case", "dropout")
        expect(page.locator("#freeze")).to_contain_text("Telemetry timeout")
        page.select_option("#case", "drag")
        expect(page.locator("#finding")).to_contain_text("Shaft friction")
        page.screenshot(path="build/dashboard.png", full_page=True)
    for name in ["bench", "pump", "service", "bench"]:
        page.click(f'[data-view="{name}"]')
        if name == "pump":
            for k in ["nominal", "valve", "sag", "friction", "rotor", "bearing"]:
                page.select_option("#profile", k)
                expect(page.locator("#loads")).to_contain_text("Line current")
            if not mobile:
                page.screenshot(path="build/pump.png", full_page=True)
        if name == "service":
            expect(page.locator("#bearing option")).to_have_count(15)
            page.select_option("#bearing", "Bearing3_4")
            expect(page.locator("#bearingStats")).to_contain_text("843.5 min")
            expect(page.locator("#bearingPlot polyline")).to_have_count(2)
            page.select_option("#bearing", "Bearing2_1")
            if not mobile:
                page.screenshot(path="build/maintenance.png", full_page=True)
            page.fill("#search", "vibration")
            expect(page.locator("#answers")).to_contain_text("M03")
            expect(page.locator("#coverage")).to_contain_text("test histories")
        assert page.evaluate(
            "document.documentElement.scrollWidth<=window.innerWidth"
        ), (name, mobile)
    assert not errors, errors
    print("Passed", url, mobile, flush=True)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROME_BIN"), args=["--no-sandbox"]
        )
        with server() as served:
            for url in [
                served,
                Path("build/NeuroTwin-Industrial-Intelligence-Bench.html")
                .resolve()
                .as_uri(),
            ]:
                for mobile in [False, True]:
                    test(browser, url, mobile)
            check(
                browser,
                served,
                Path("build/NeuroTwin-Industrial-Intelligence-Bench.html")
                .resolve()
                .as_uri(),
            )
        visit(browser)
        browser.close()
