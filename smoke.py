"""Run an isolated synthetic UI exercise. --refresh updates only reviewed examples."""

import argparse
import json
from pathlib import Path
import socket
import threading
import time

import uvicorn
from playwright.sync_api import sync_playwright
from app import app, NAME, examples
from engine import analyze
from reporting import BROWSER
from ui_checks import check
from stage_smoke import check_stage


def fit(page):
    page.locator(".metrics").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.viewport_size


def exercise(browser, base, refresh):
    samples = examples()["cases"]
    first = next(iter(samples))
    page = browser.new_page(viewport={"width": 1280, "height": 860}, reduced_motion="reduce")
    page.set_default_timeout(8500)
    errors, external = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda req: (
            external.append(req.url)
            if req.url.startswith("http") and not req.url.startswith(base + "/")
            else None
        ),
    )
    page.goto(base)
    page.wait_for_load_state("networkidle")
    fit(page)
    dest = Path("samples" if refresh else "tmp")
    dest.mkdir(exist_ok=True)
    page.screenshot(path="preview.png" if refresh else str(dest / "preview.png"))
    check_stage(page, NAME)
    page.get_by_label("Time zone").select_option("HKT")
    with page.expect_download() as item:
        page.get_by_text("↓ Export findings", exact=True).click()
    exported = json.loads(item.value.path().read_bytes())
    assert exported["tool"] == NAME and exported["metrics"] == analyze(samples[first])["metrics"]
    page.locator('[data-tab="reports"]').click()
    for lang in ("en", "zh-HK"):
        page.get_by_label("Report language").select_option(lang)
        for fmt in ("html", "pdf"):
            with page.expect_download(timeout=35000) as item:
                page.get_by_role("button", name="Download " + fmt.upper()).click()
            data = item.value.path().read_bytes()
            if fmt == "html":
                html = data.decode()
                assert f'lang="{lang}"' in html and "HKT" in html and "<script" not in html
                assert ("管理層摘要" if lang == "zh-HK" else "EXECUTIVE SUMMARY") in html
                assert samples[first]["case_id"] not in html
            else:
                assert data.startswith(b"%PDF-") and len(data) > 10000 and b"%%EOF" in data[-1024:]
            (dest / f"{NAME}-{lang}.{fmt}").write_bytes(data)
    page.locator('[data-tab="review"]').click()
    check(page, exported)
    for lang in ("en", "zh-HK"):
        if lang == "zh-HK":
            page.locator(".locale").click()
            page.wait_for_selector('html[lang="zh-HK"]')
        for i, k in enumerate(samples):
            page.get_by_label("Scenario", exact=True).select_option(k)
            page.locator(".metrics").first.wait_for()
            for width in (320, 390, 768, 1180):
                page.set_viewport_size({"width": width, "height": 850})
                fit(page)
                if i == 0 and width == 390 and lang == "zh-HK":
                    page.screenshot(path=str(dest / "mobile.png"), full_page=True)
        page.locator('[data-tab="imports"]').click()
        assert page.get_by_label("Profile", exact=True).locator("option").count() == 12
        page.locator('[data-tab="review"]').click()
    page.locator('[data-tab="edit"]').click()
    page.get_by_label("Case JSON", exact=True).fill("{")
    page.locator(".editor .primary").click()
    page.locator("[role=alert]").wait_for()
    assert not errors, errors
    assert not external, external
    page.close()
    print(NAME, "browser checks OK", len(samples), "scenarios, 2 languages, 4 widths, 4 downloads")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", proxy_headers=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel=BROWSER, headless=True)
                try:
                    exercise(browser, f"http://127.0.0.1:{port}", args.refresh)
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(3)


if __name__ == "__main__":
    main()
