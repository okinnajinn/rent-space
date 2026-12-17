from playwright.sync_api import sync_playwright
from dotenv import dotenv_values
from pathlib import Path
import os

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="ru-RU", viewport={"width": 1440, "height": 940})
    page.set_default_timeout(6000)
    base = "http://127.0.0.1:5000"
    for role, paths in [
        (
            "manager",
            [
                "",
                "contracts/1",
                "reports?start=2026-04-01&at=2026-04-26",
                "premises",
                "contracts/new",
            ],
        ),
        ("viewer", ["accruals"]),
        ("admin", ["users", "audit"]),
    ]:
        page.goto(base + "/login")
        page.fill("[name=login]", role)
        page.fill("[name=password]", dotenv_values(".env")[role.upper() + "_PASSWORD"])
        page.click("button")
        page.wait_for_url(base + "/")
        for path in paths:
            response = page.goto(base + "/" + path)
            print(response.status, page.title())
            assert response.ok
            if path.startswith(("contracts/1", "reports")):
                assert "10 000,00" in page.inner_text("body")
            if role == "viewer":
                assert page.locator(".btn").count() == 0
            if path == "contracts/new":
                page.select_option("select[name=premise_id]", index=1)
                assert page.input_value("[name=rate]") == "1500.00"
            page.screenshot(
                path="docs/screenshots/"
                + (path.split("?")[0].replace("/", "-") or "overview")
                + ".png",
                full_page=True,
            )
        page.click("header button")
    browser.close()
