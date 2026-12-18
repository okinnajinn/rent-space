from pathlib import Path
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

base = "http://127.0.0.1:5000"
screens = Path("docs/screenshots")
screens.mkdir(exist_ok=True)
accounts = {
    "landlord": {
        "": "landlord-overview",
        "premises": "landlord-premises",
        "tenants": None,
        "contracts": None,
        "contracts/1": "landlord-contract",
        "payments": None,
        "accruals": "accruals",
        "reports?start=2026-04-01&at=2026-04-26": "reports",
    },
    "manager": {
        "": "overview",
        "contracts/1": "contracts-1",
        "premises": "premises",
        "contracts/new": "contracts-new",
    },
    "admin": {"users": "users", "audit": "audit"},
}

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="ru-RU", viewport={"width": 1440, "height": 940})
    page.set_default_timeout(10000)
    for role, pages in accounts.items():
        page.goto(base + "/login")
        page.fill("[name=login]", role)
        page.fill("[name=password]", dotenv_values(".env")[role.upper() + "_PASSWORD"])
        page.click("button")
        page.wait_for_url(base + "/")
        for path, filename in pages.items():
            response = page.goto(base + "/" + path)
            assert response.ok
            print(role, path, response.status)
            if path.startswith(("contracts/1", "reports", "accruals")):
                assert "10 000,00" in page.inner_text("body")
            if role != "admin":
                assert not page.locator(
                    "nav a[href='/users'], nav a[href='/audit']"
                ).count()
            if role == "landlord":
                assert "Арендодатель" in page.inner_text("header")
                assert not page.locator(
                    "main .btn,main a[href$='/edit'],main a[href$='/new'],main a[href$='/extend'],main a[href$='/stop'],main form[method=post]"
                ).count()
            if path == "users":
                assert "Арендодатель" in page.inner_text("table")
            if path == "contracts/new":
                page.select_option("select[name=premise_id]", index=1)
                assert page.input_value("[name=rate]") == "1500.00"
            if filename:
                page.screenshot(path=str(screens / (filename + ".png")), full_page=True)
        page.click("header button")
    browser.close()
