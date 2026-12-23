"""Exercise the interactive fleet, offline snapshot and operator approval path."""

from playwright.sync_api import expect


def check(browser, host, offline):
    errors = []
    for mobile in (False, True):
        page = browser.new_page(
            viewport=dict(width=390 if mobile else 1440, height=1024)
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(host + "fleet/")
        expect(page.locator("#passport")).to_contain_text(
            "P-013" if mobile else "P-001"
        )
        if not mobile:
            page.screenshot(path="build/operations.png")
            page.click('[data-do="zoom"][data-id="1.25"]')
            page.click('[data-do="zoom"][data-id="0"]')
            page.fill("#search", "M-002")
            expect(page.locator("#list tbody tr")).to_have_count(1)
            page.fill("#search", "")
        else:
            for width in (320, 390, 720, 390):
                page.set_viewport_size(dict(width=width, height=1024))
                assert page.locator("nav button").evaluate_all(
                    "buttons => buttons.every(b => b.scrollWidth <= b.clientWidth && b.getBoundingClientRect().right <= innerWidth)"
                ), width
            page.screenshot(path="build/operations-mobile.png")
        for tab in (
            "overview",
            "water",
            "industry",
            "engineering",
            "stock",
            "pilot",
            "line",
            "neuro",
            "plan",
            "lab",
            "work",
        ):
            page.click('[data-tab="' + tab + '"]')
            expect(page.locator("#body")).to_contain_text(
                dict(
                    overview="Plant layout",
                    water="Delivery restriction",
                    work="Maintenance queue",
                    industry="Physical hardware",
                    engineering="Capacity by pump",
                    stock="Spare parts",
                    pilot="Pilot scorecard",
                    lab="What-if",
                    line="Fault propagation",
                    plan="Shift performance",
                    neuro="Dispatch comparison",
                )[tab]
            )
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                tab,
                mobile,
            )
            if tab == "water":
                if page.get_attribute("#wt-scene", "data-mode") == "3d":
                    page.click('[data-wt="split"]')
                    expect(page.locator('[data-wt="split"]')).to_have_text("Assemble")
                    page.click('[data-wt="home"]')
                page.screenshot(
                    path="build/pump-twin-mobile.png"
                    if mobile
                    else "build/pump-twin.png",
                    full_page=True,
                )
                page.select_option("#wt-mode", "Bearing drag")
                expect(page.locator("#wt-compare")).to_contain_text("Withheld")
                page.select_option("#wt-speed", "85")
                page.fill("#wt-time", "20")
                expect(page.locator("#wt-clock")).to_contain_text("10 / 30")
                for n, label in enumerate(
                    [
                        "Competing life limits",
                        "Proposed assignments",
                        "Independent observation",
                        "OEM connections",
                    ],
                    1,
                ):
                    page.click(f'[data-wt="page{n}"]')
                    expect(page.locator("#wt-main")).to_contain_text(label)
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
            if tab == "engineering":
                expect(page.locator(".en-kpis strong").first).to_have_text("49.71%")
                page.screenshot(
                    path="build/engineering-mobile.png"
                    if mobile
                    else "build/engineering.png"
                )
                for index, rate in [
                    (1, "0%"),
                    (2, "23.83%"),
                    (3, "94.92%"),
                    (0, "49.71%"),
                ]:
                    page.select_option("#en-case", str(index))
                    expect(page.locator(".en-kpis strong").first).to_have_text(rate)
                for index, label in enumerate(
                    (
                        "Event recorder",
                        "Annual capital limits",
                        "Task timing",
                        "Pilot evidence",
                    ),
                    1,
                ):
                    page.click(f'[data-eng="panel-{index}"]')
                    expect(page.locator("#body")).to_contain_text(label)
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                page.select_option("#en-template", "Steel")
                expect(page.locator("#en-preview")).to_contain_text("Rolling drive")
                page.click('[data-eng="panel-0"]')
            if tab == "industry":
                expect(page.locator(".iv-demo")).to_have_count(3)
                expect(page.locator(".iv-demo").last).to_contain_text("43,200")
                for n, item in enumerate(
                    [
                        "Independent calibration",
                        "Customer acceptance plan",
                        "Read-only gateway test",
                    ]
                ):
                    expect(page.locator(".iv-card").nth(n)).to_contain_text(item)
                page.screenshot(
                    path="build/industry" + ("-mobile" if mobile else "") + ".png",
                    full_page=True,
                )
                for panel, title in [
                    ("signals", "Sensor agreement"),
                    ("savings", "Matched operating windows"),
                    ("records", "Evidence register"),
                    ("checks", "Physical hardware"),
                ]:
                    page.click('[data-panel="' + panel + '"]')
                    expect(page.locator("#industry-view")).to_contain_text(title)
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
            if tab == "neuro":
                expect(page.locator("#nt-remaining")).to_contain_text("200 min")
                expect(page.locator(".nt-kpis")).to_contain_text("11:25")
                if not mobile:
                    page.screenshot(path="build/neuro.png", full_page=True)
                if page.get_attribute("#nt-view", "data-mode") == "3d":
                    page.select_option("#nt-mode", "thermal")
                    expect(page.locator("#nt-overlay")).to_contain_text("Pump A")
                    page.click("#nt-in")
                    page.click("#nt-reset")
                page.fill("#nt-run [name=duration]", "180")
                page.click("#nt-run button[type=submit]")
                expect(page.locator(".nt-kpis .stat").last).to_contain_text("0 m³")
                page.click("#nt-event")
                expect(page.locator("#nt-clock")).to_contain_text("11:00")
                for panel in (1, 2, 3):
                    page.click(f'[data-panel="{panel}"]')
                    expect(page.locator(f'[data-nt="{panel}"]')).to_be_visible()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
            if tab == "line":
                page.click("#sequence button:last-child")
                expect(page.locator("#clock")).to_contain_text("11:28")
                if not mobile:
                    page.screenshot(path="build/treatment-line.png", full_page=True)
                page.click("#clearFaults")
                page.click("#faults button.primary")
                expect(page.locator("#sequence")).to_contain_text(
                    "No additional process events."
                )
            if tab == "plan":
                page.select_option("#site", "North")
                page.click("#optPlan button")
                expect(page.locator("#proposals")).to_contain_text("Deferred jobs")
                if not mobile:
                    page.screenshot(path="build/planning.png", full_page=True)
                    with page.expect_download() as ticket:
                        page.click("#exportReport")
                    assert "Engineering review" in ticket.value.path().read_text()
                page.select_option("#site", "")
                expect(page.locator("#optPlan")).to_have_count(0)
            if tab == "lab":
                expect(page.locator("#body")).to_contain_text("Baseline drift")
                page.click("#scenario button")
                expect(page.locator("#impact")).to_contain_text("Energy change")
                page.click("#optimize button")
                expect(page.locator("#optimal")).to_contain_text("Speed scenario")
                page.click("#ask button")
                expect(page.locator("#answer")).to_contain_text("Review queue")
        if not mobile:
            page.click('[data-do="job"][data-id="1"]')

            def action(name, page=page, **values):
                page.click('[data-do="' + name + '"]')
                for k, v in values.items():
                    page.fill('#edit [name="' + k + '"]', v)
                page.click("#submit")
                expect(page.locator("#dialog")).not_to_be_visible()
                expect(page.locator("#body")).to_contain_text("Maintenance queue")

            action("inspect", text="Test inspection")
            action("approve", tech="operator")
            action("enqueue")
            action("repair", text="Test intervention", cost="125")
            action("recover")
            action("verify")
            expect(page.locator("#body")).to_contain_text("Recovery verified")
        page.close()
    p = browser.new_page()
    p.goto(offline)
    with p.expect_popup() as popup:
        p.click("#operations")
    preview = popup.value
    expect(preview.locator("#passport")).to_contain_text("P-001")
    expect(preview.locator("#notice")).to_contain_text("snapshot")
    preview.click('[data-tab="industry"]')
    expect(preview.locator("#body")).to_contain_text("Commercial readiness")
    preview.click('[data-tab="line"]')
    expect(preview.locator("#sequence")).to_contain_text("Overflow")
    preview.click('[data-tab="plan"]')
    expect(preview.locator("#body")).to_contain_text("Procurement forecast")
    preview.click('[data-tab="neuro"]')
    expect(preview.locator("#nt-clock")).to_contain_text("08:08")
    preview.select_option("#nt-presets", "1")
    expect(preview.locator(".nt-kpis .stat").last).to_contain_text("0 m³")
    preview.close()
    p.close()
    assert not errors, errors
    print("Fleet UI and offline snapshot passed", flush=True)
    site_check(browser)


def site_check(browser):
    """Open a fresh operator database. Credentials exist only during this test."""
    import json
    import os
    import secrets
    import subprocess
    import sys
    import tempfile
    import time

    import pyotp

    with tempfile.TemporaryDirectory() as folder:
        cli = [sys.executable, "-m", "lab", "fleet", "--db", folder + "/ui.db"]
        password = secrets.token_hex(15)
        seed = json.loads(
            subprocess.check_output(
                [*cli, "user", "alex", "engineer"],
                env={**os.environ, "FLEET_PASSWORD": password},
            )
        )["totp_seed"]
        server = subprocess.Popen(
            [*cli, "serve", "--port", "18780"], stdout=subprocess.PIPE, text=True
        )
        page = browser.new_page()
        try:
            assert "Fleet ready" in server.stdout.readline()
            page.goto("http://127.0.0.1:18780/fleet/")
            page.fill('#login [name="user"]', "alex")
            page.fill('#login [name="password"]', password)
            if time.time() % 30 > 26:
                time.sleep(4)
            page.fill('#login [name="otp"]', pyotp.TOTP(seed).now())
            page.click("#login button")
            expect(page.locator("#body")).to_contain_text("No assets registered")

            def submit(**fields):
                for k, v in fields.items():
                    page.fill('#edit [name="' + k + '"]', str(v))
                page.click("#submit")
                expect(page.locator("#dialog")).not_to_be_visible()

            page.click("#add")
            submit(
                id="PU1",
                name="Cooling pump",
                site="West",
                family="R",
                line="West-1",
                serial="A001",
                installed="2025-04-01",
            )
            expect(page.locator("#passport")).to_contain_text("Offline")
            page.click('[data-do="ingest"]')
            submit(seconds=30, temp_c=46, rpm=1460, amps=3.6, kw=1.9, vibration_mg=9.2)
            expect(page.locator("#passport")).to_contain_text("Learning")
            page.click('[data-tab="engineering"]')
            expect(page.locator("#body")).to_contain_text("No study attached")
            page.click('[data-eng="panel-4"]')
            expect(page.locator('[data-eng="onboard"]')).to_have_count(0)
            page.click('[data-eng="upload"]')
            page.set_input_files(
                "#en-file",
                dict(
                    name="observations.json",
                    mimeType="application/json",
                    buffer=b'{"origin":"import","service":{"as_of_day":10,"jobs":[]}}',
                ),
            )
            submit(reference="Temporary regression data")
            expect(page.locator(".en-meta")).to_contain_text(
                "Temporary regression data"
            )
            from lab.water.twin import packet

            page.click('[data-tab="water"]')
            expect(page.locator("#wt-main")).to_contain_text("No pump study")
            page.click('[data-wt="page3"]')
            page.set_input_files(
                "#wt-file",
                dict(
                    name="test.json",
                    mimeType="application/json",
                    buffer=json.dumps(
                        dict(origin="import", pump_twin=packet())
                    ).encode(),
                ),
            )
            page.fill("#wt-ref", "Fixture in disposable database")
            page.click('[data-wt="import"]')
            expect(page.locator("#wt-main")).to_contain_text(
                "Fixture in disposable database"
            )
            expect(page.locator("#wt-mode")).to_have_count(0)
            page.click("#signout")
            expect(page.locator("#login")).to_be_visible()
            expect(page.locator("#body")).to_be_empty()
            print(
                "Operator login, fresh site and measured interval form passed",
                flush=True,
            )
        finally:
            page.close()
            server.terminate()
            server.wait(timeout=10)
