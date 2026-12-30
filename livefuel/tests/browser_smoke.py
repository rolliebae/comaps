"""End-to-end checks using a private loopback server and Playwright."""
import argparse
from contextlib import contextmanager
import os
import socket
from threading import Thread
import time
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright, expect
import uvicorn


@contextmanager
def local_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config("livefuel.api:app", log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.1)
            assert server.started
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(10)


def check(browser, base):
    errors = []
    context = browser.new_context(viewport={"width": 390, "height": 844}, locale="ru-RU")
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/#fuel=diesel")
    expect(page.locator("[data-code=diesel]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#refresh")).to_be_enabled()
    expect(page.locator("article")).to_have_count(3)
    expect(page.locator("#offline")).to_contain_text("доступны без сети")
    page.locator("#marker").fill("600")
    expect(page.locator("article")).to_have_count(2)
    expect(page.locator(".distance").first).to_contain_text("176 км")
    page.locator("#query").fill("281")
    expect(page.locator("article")).to_have_count(1)
    point = urlparse(page.locator("article .primary").get_attribute("href"))
    assert point.scheme == "cm" and point.netloc == "map"
    assert parse_qs(point.query)["n"] == ["Роснефть АЗК №281"]
    assert "cll=52.376106,38.894249" in page.locator(".near").get_attribute("href")
    page.locator("#marker").fill("5")
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#empty button").click()
    expect(page.locator("article")).to_have_count(3)
    page.locator("#route button").first.click()
    expect(page.locator("article").first).to_be_focused()

    def report(p, state, price=None):
        p.locator("article .secondary").first.click()
        p.locator("#status").select_option(state)
        if price is not None:
            p.locator("#amount").fill(price)
        if state == "unavailable":
            expect(p.locator("#amount")).to_be_hidden()
        p.locator("#submit").click()

    report(page, "available", "6,777")
    expect(page.locator("#error")).to_contain_text("Введите цену")
    page.locator("#amount").fill("64,19")
    page.locator("#submit").click()
    expect(page.locator("#info")).to_contain_text("Отметка принята")
    expect(page.locator(".price").first).to_contain_text("64,19")
    page.locator("#available").check()
    expect(page.locator("article")).to_have_count(1)
    page.locator("[data-code=ai95]").click()
    expect(page.locator("#empty")).to_be_visible()
    page.locator("[data-code=diesel]").click()
    report(page, "low")
    expect(page.locator("#error")).to_contain_text("Подождите")
    page.locator("#cancel").click()
    page.locator("#reset").click()

    other = browser.new_page(viewport={"width": 1366, "height": 920})
    other.on("pageerror", lambda error: errors.append(str(error)))
    other.goto(base + "/#fuel=diesel")
    expect(other.locator(".price").first).to_contain_text("64,19")
    report(other, "unavailable")
    expect(other.locator(".tag").first).to_have_text("Мнения разделились")
    page.locator("#refresh").click()
    expect(page.locator(".tag").first).to_have_text("Мнения разделились")
    expect(page.locator(".price").first).not_to_contain_text("64,19")
    other.close()

    for width in [320, 390, 720, 1024, 1366]:
        page.set_viewport_size({"width":width, "height":840})
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
    context.set_offline(True)
    expect(page.locator("article .secondary").first).to_be_hidden()
    page.reload()
    expect(page.locator("article")).to_have_count(3)
    expect(page.locator("#info")).to_contain_text("Без связи")
    expect(page.locator("article .secondary").first).to_be_hidden()
    assert page.evaluate("async () => (await (await fetch('/route.gpx')).text()).includes('<gpx')")
    cached = page.evaluate("async () => (await (await caches.open((await caches.keys())[0])).keys()).map(r=>r.url)")
    assert cached and all("/api/" not in url for url in cached)
    context.set_offline(False)
    expect(page.locator("article .secondary").first).to_be_visible()
    assert not errors, errors
    context.close()


def check_webkit(pw):
    # Stop the actual server to exercise WebKit's service worker during navigation.
    # Playwright's simulated offline state can block navigation before the worker runs.
    with pw.webkit.launch(executable_path=pw.webkit.executable_path, headless=True) as browser:
        context = browser.new_context(**pw.devices["iPhone 14"])
        with local_server() as base:
            page = context.new_page()
            page.goto(base + "/#fuel=diesel")
            expect(page.locator("[data-code=diesel]")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#offline")).to_contain_text("доступны без сети")
            expect(page.locator("article")).to_have_count(3)
            page.wait_for_function("!!navigator.serviceWorker.controller")

        page.reload()
        expect(page.locator("#info")).to_contain_text("Без связи")
        page.locator("#marker").fill("600")
        expect(page.locator("article")).to_have_count(2)
        expect(page.locator(".distance").first).to_contain_text("176 км")
        expect(page.locator(".tag").first).to_contain_text("Нет отметок")
        expect(page.locator(".price").first).to_contain_text("Цена неизвестна")
        expect(page.locator("article .secondary").first).to_be_hidden()
        assert page.evaluate("async () => (await (await fetch('/route.gpx')).text()).includes('<gpx')")
        other = context.new_page()
        other.goto(base + "/")
        expect(other.locator("article")).to_have_count(3)
        expect(other.locator("#info")).to_contain_text("Без связи")
        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--webkit", action="store_true", help="Also test WebKit after stopping the server")
    args = parser.parse_args()
    with sync_playwright() as pw:
        with local_server() as base:
            with pw.chromium.launch(executable_path=os.getenv("LIVEFUEL_CHROMIUM"), headless=True) as browser:
                check(browser, base)
                print("LiveFuel Chromium checks passed")
        if args.webkit:
            check_webkit(pw)
            print("LiveFuel WebKit offline checks passed")
