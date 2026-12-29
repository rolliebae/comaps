"""Exercise both scopes on a loopback server without ever writing to the public site."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright, expect
from livefuel.tests.browser_smoke import local_server


def check(pw, engine):
    with getattr(pw, engine).launch(executable_path=os.getenv('LIVEFUEL_' + engine.upper())) as browser:
        context = browser.new_context(**pw.devices["iPhone 14"], locale="ru-RU")
        page = context.new_page()
        errors, urls = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: urls.append(r.url))
        with local_server() as base:
            page.goto(base + "/#fuel=diesel")
            expect(page.locator("#offline")).to_contain_text("доступны без сети", timeout=20000)
            page.wait_for_function("!!navigator.serviceWorker.controller")
            page.screenshot(scale="css", path=f"preview/{engine}-trip.png")
            page.locator("#country").click()
            expect(page.locator("#refresh")).to_be_enabled()
            expect(page.locator("article")).to_have_count(12)
            page.locator("#towns button").first.click()
            expect(page.locator("#query")).to_have_value("Москва")
            expect(page.locator("article .km").first).to_contain_text("Москва")
            expect(page.locator("article").filter(has_text="MJ247")).to_have_count(0)
            expect(page.locator("#pages")).to_be_visible()
            page.locator("#next").click()
            expect(page.locator("#pages span")).to_contain_text("13–24")
            page.locator("#back").click()
            page.locator("#listed").check()
            expect(page.locator(".range").first).to_contain_text("ДТ")
            page.locator(".favorite").first.click()
            page.locator("#saved").click()
            expect(page.locator("article")).to_have_count(1)
            page.locator("article .secondary").click()
            page.locator("#status").select_option("available")
            page.locator("#amount").fill("61,39")
            page.locator("#submit").click()
            expect(page.locator("#info")).to_contain_text("Отметка принята")
            expect(page.locator(".price")).to_contain_text("61,39")
            page.locator("#refresh").click()
            expect(page.locator("#refresh")).to_be_enabled()
            expect(page.locator(".price")).to_contain_text("61,39")
            page.locator("#available").check()
            expect(page.locator("article")).to_have_count(1)
            page.locator("#reset").click()
            page.locator("#query").fill("Владивосток")
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(scale="css", path=f"preview/{engine}-stations.png")
            for width in [320, 390, 720, 1024, 1366]:
                page.set_viewport_size({"width":width,"height":920})
                assert page.evaluate("document.body.scrollWidth <= innerWidth"), (engine, width)
            page.screenshot(scale="css", path=f"preview/{engine}-wide.png")
            page.goto(base + "/#view=ru&fuel=ai95&near=52.376106,38.894249")
            expect(page.locator(".distance").first).to_contain_text("0 м")
            expect(page.locator("h2").first).to_contain_text("281")
            expect(page.locator("#refresh")).to_be_enabled()
            page.locator("article .secondary").first.click()
            page.locator("#status").select_option("available")
            page.locator("#amount").fill("64,57")
            page.locator("#submit").click()
            expect(page.locator("#info")).to_contain_text("Отметка принята")
            expect(page.locator(".price").first).to_contain_text("64,57")
            page.locator("#reset").click()
            expect(page.locator("#hint")).to_be_hidden()
            expect(page.locator(".distance").first).to_be_hidden()
            page.locator("#trip").click()
            expect(page.locator("article")).to_have_count(3)
            expect(page.locator("article").filter(has_text="№281").locator(".price")).to_contain_text("64,57")
            expect(page.locator("article").filter(has_text="№50").locator(".price")).to_have_text("Цена неизвестна")
            assert all("near=" not in url.split("#")[0] for url in urls)
            assert not errors, errors
        page.locator("#country").click()
        expect(page.locator("#country")).to_have_attribute("aria-pressed", "true")
        page.reload()
        expect(page.locator("#info")).to_contain_text("Без связи", timeout=15000)
        page.locator("#saved").click()
        expect(page.locator("article")).to_have_count(1)
        expect(page.locator(".price")).to_have_text("Цена неизвестна")
        expect(page.locator("article .secondary")).to_be_hidden()
        assert not errors, errors


if __name__ == "__main__":
    Path("preview").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        for engine in ("chromium", "webkit"):
            check(pw, engine)
            print(engine, "directory checks passed")
