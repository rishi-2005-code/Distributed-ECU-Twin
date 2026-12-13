"""A real offline browser visit against a disposable site."""

import secrets
import sys
import threading
import time
from pathlib import Path

import pyotp
from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab.fleet.http import server
from lab.fleet.security import enroll
from lab.fleet.store import Store


def visit(browser):
    s = Store()
    user = "field01"
    pwd = secrets.token_hex(16)
    pin = secrets.token_hex(14)
    totp = pyotp.TOTP(enroll(s, user, "technician", pwd))
    s.call("register", dict(id="SIM1", site="West", family="P", name="Offline pump"))
    s.call(
        "ingest",
        dict(
            asset="SIM1",
            t=int(time.time()),
            reading=dict(
                rpm=1100, temp_c=45, flags=1, vibration_mg=30, amps=3, seconds=10, kw=1
            ),
        ),
    )
    http = server(s, 0)
    host = f"http://127.0.0.1:{http.server_port}/fleet/mobile/"
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    ctx = browser.new_context(viewport=dict(width=390, height=850))
    p = ctx.new_page()
    try:
        p.goto(host)

        def unlock():
            p.fill("#passphrase", pin)
            p.click("#unlock button")
            expect(p.locator("#desk")).to_be_visible()

        unlock()
        p.fill("[name=user]", user)
        p.fill("[name=password]", pwd)
        if time.time() % 30 > 26:
            time.sleep(4)
        p.fill("[name=otp]", totp.now())
        p.click("#login button")
        expect(p.locator("#jobs")).to_contain_text("SIM1", timeout=10000)
        ctx.set_offline(True)
        p.fill("#jobs textarea", "Independent offline inspection")
        p.select_option("#jobs select", label="Confirmed")
        p.click("#jobs button")
        expect(p.locator("#pending")).to_contain_text("1 pending")
        assert "inspection" not in s.jobs()[0]
        p.screenshot(path="build/technician.png")
        ctx.set_offline(False)
        p.click("#send")
        expect(p.locator("#status")).to_contain_text("Synchronized.")
        assert s.jobs()[0]["inspection"] == "Independent offline inspection"
        ctx.set_offline(True)
        p.fill("#jobs textarea", "More evidence from second inspection")
        p.select_option("#jobs select", label="False alert")
        p.click("#jobs button")
        expect(p.locator("#pending")).to_contain_text("1 pending")
        p.reload()
        expect(p.locator("#unlock")).to_be_visible()
        assert "second inspection" not in p.locator("body").inner_text()
        unlock()
        expect(p.locator("#queue")).to_contain_text("second inspection")
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        print(
            "Offline technician queue, encrypted restart and online sync passed",
            flush=True,
        )
    finally:
        ctx.close()
        http.shutdown()
        http.server_close()
        thread.join(5)
        s.db.close()
