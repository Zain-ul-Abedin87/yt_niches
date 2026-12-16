"""Optional real-browser check of the dashboard (Playwright + Chromium).

Skipped unless both are installed:
    .venv\\Scripts\\pip install -r requirements-dev.txt
    .venv\\Scripts\\python -m playwright install chromium
    .venv\\Scripts\\python -m pytest backend/tests/test_browser_optional.py -v

It serves the app on 127.0.0.1 from the in-memory test database filled with made-up demo data
(backend/tests/demo_data.py), so it never opens data\\yti.db and never calls YouTube. Set
YTI_BROWSER_SHOTS to a folder to keep a screenshot of every page, width and theme.
"""
from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from backend.app.ui import NAV  # noqa: E402

WIDTHS = (375, 768, 1280)
THEMES = ("light", "dark")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(session):
    import uvicorn
    from backend.app.main import create_app
    from backend.tests.demo_data import seed
    seed(session)
    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(create_app(run_migrations=False), host="127.0.0.1", port=port,
                                        log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    t.join(5)


@pytest.fixture
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # playwright installed but no browser downloaded
            pytest.skip(f"Chromium not available: {exc}".splitlines()[0])
        yield b
        b.close()


def test_every_page_in_every_width_and_theme(server, browser):
    shots = os.environ.get("YTI_BROWSER_SHOTS")
    problems = []
    for theme in THEMES:
        for width in WIDTHS:
            ctx = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            for href, label in NAV:
                resp = page.goto(server + href)
                if resp is None or resp.status != 200:
                    problems.append(f"{href} {width}px {theme}: HTTP {resp.status if resp else '?'}")
                    continue
                if page.evaluate("document.documentElement.dataset.theme") != theme:
                    problems.append(f"{href} {width}px: theme {theme} not applied")
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                if overflow > 1:
                    problems.append(f"{href} {width}px {theme}: page scrolls sideways by {overflow}px")
                if page.locator("h1").count() != 1:
                    problems.append(f"{href} {width}px {theme}: expected one h1")
                if shots:
                    d = Path(shots)
                    d.mkdir(parents=True, exist_ok=True)
                    name = (href.strip("/").replace("/", "_") or "overview")
                    page.screenshot(path=str(d / f"{name}_{width}_{theme}.png"), full_page=True)
            if errors:
                problems.append(f"{width}px {theme}: browser errors {errors[:3]}")
            ctx.close()
    assert not problems, "\n".join(problems)


def test_group_switch_date_range_and_mobile_menu(server, browser):
    ctx = browser.new_context(viewport={"width": 375, "height": 800})
    page = ctx.new_page()
    page.goto(server + "/trends?from=2020-01-01")
    page.select_option("#group-select", "technology")
    page.wait_for_load_state()
    assert "from=2020-01-01" in page.url and "group=" not in page.url
    assert "Lever" not in page.inner_text("#content")  # firearms searches stay out of Technology
    page.click("[data-nav-toggle]")
    assert page.evaluate("document.body.classList.contains('nav-open')")
    page.keyboard.press("Escape")
    page.click("[data-theme-toggle]")
    assert page.evaluate("document.documentElement.dataset.theme") in ("light", "dark")
    # empty state with a filter that matches nothing
    page.goto(server + "/reports?from=2099-01-01")
    assert page.locator(".empty").count() >= 1
    # emerging range filter: a hidden subscriber count shows "hidden", never 0
    page.goto(server + "/emerging?hidden=only")
    assert "hidden" in page.inner_text("#content")
    ctx.close()
