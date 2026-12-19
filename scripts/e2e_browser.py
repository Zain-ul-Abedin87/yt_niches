"""Real-browser end-to-end check of the dashboard (Playwright + Chromium), for your Windows PC.

    .venv\\Scripts\\python scripts\\e2e_browser.py              (headless)
    .venv\\Scripts\\python scripts\\e2e_browser.py --headed     (watch it click)

What it does, in order:
1. Makes a NEW demo database (invented channels, UCdemo... IDs) in a new folder under data\\e2e\\. It never
   opens data\\yti.db and refuses to run if the demo file already exists.
2. Starts the dashboard on a free 127.0.0.1 port with that database, no YouTube API key and AI switched
   off, so no quota is used and no AI call can be made.
3. Drives a real Chromium: every menu page at desktop and phone width, detail pages, every Discover
   Channels filter alone and combined, bad ranges, sorting, paging, Clear, research-group switching and
   isolation, the AI Research Assistant brief in rules mode, a saved keyword list (persistence and a
   double-click), the one-input research journeys (keyword, handle, own channel, title, request, Video
   Lab windows, ideas), tester mode (password, look-only, closed pages), and readable primary buttons
   (text and icon contrast) on every menu page in light and dark themes.
4. Records console errors, page errors, failed requests, HTTP errors and any request that leaves this
   computer, and takes a screenshot of each step.
5. Writes report.md, results.json and screenshots\\ to that folder, and stops the dashboard.

Exit code 0 only if every check passed. Needs: pip install -r requirements-dev.txt and
python -m playwright install chromium (one download of Chromium, about 150 MB).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

TESTER_PW = "e2e-tester-password-123"
WIDTHS = {"desktop": 1280, "phone": 375}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(db: Path, port: int, log: Path, extra_env: dict | None = None) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items() if not k.startswith("YTI_")}  # nothing from your .env
    env.update({
        "YTI_DATABASE_URL": f"sqlite:///{db.as_posix()}",
        "YTI_YOUTUBE_API_KEY": "",
        "YTI_AI_ASSISTANT_ENABLED": "false",
        "YTI_AI_PROVIDER": "rules",
        "YTI_ANTHROPIC_API_KEY": "",
        "YTI_OWN_ANALYTICS_ENABLED": "false",
        "PYTHONIOENCODING": "utf-8",
    })
    env.update(extra_env or {})
    out = open(log, "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-m", "backend.app.cli", "serve", "--port", str(port)], cwd=str(REPO),
                         env=env, stdout=out, stderr=subprocess.STDOUT)
    for _ in range(150):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/privacy", timeout=1)
            return p
        except Exception:
            if p.poll() is not None:
                raise SystemExit(f"The dashboard stopped while starting; see {log}")
            time.sleep(0.2)
    p.terminate()
    raise SystemExit(f"The dashboard did not start in 30 s; see {log}")


class Run:
    def __init__(self, out: Path, base: str):
        self.out, self.base = out, base
        self.shots = out / "screenshots"
        self.shots.mkdir(parents=True, exist_ok=True)
        self.results: list[dict] = []
        self.outside: set[str] = set()
        self.n = 0

    def record(self, area, name, ok, detail="", shot=None):
        self.results.append({"area": area, "check": name, "result": "PASS" if ok else "FAIL",
                             "detail": detail, "screenshot": shot})
        print(f"{'PASS' if ok else 'FAIL'}  {area}: {name}" + (f"  ({detail})" if detail and not ok else ""))

    def shot(self, page, label) -> str:
        self.n += 1
        name = f"{self.n:03d}_" + re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_")[:60] + ".png"
        try:
            page.screenshot(path=str(self.shots / name), full_page=True)
        except Exception:
            return ""
        return f"screenshots/{name}"

    def watch(self, page):
        """Collect console errors, page errors, failed requests, HTTP errors and outside requests."""
        log = {"console": [], "pageerror": [], "failed": [], "http": []}
        host = urlsplit(self.base).netloc

        def on_request(req):
            u = urlsplit(req.url)
            if u.scheme in ("http", "https") and u.netloc != host:
                self.outside.add(f"{u.scheme}://{u.netloc}")

        page.on("console", lambda m: log["console"].append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: log["pageerror"].append(str(e)))
        page.on("requestfailed", lambda r: log["failed"].append(f"{r.url} {r.failure}"))
        page.on("response", lambda r: log["http"].append(f"{r.status} {r.url}")
                if r.status >= 400 and urlsplit(r.url).netloc == host else None)
        page.on("request", on_request)
        return log


def page_problems(page, log, expect_status=200, resp=None) -> list[str]:
    p = []
    if resp is not None and resp.status != expect_status:
        p.append(f"HTTP {resp.status}")
    if page.locator("h1").count() != 1:
        p.append(f"{page.locator('h1').count()} h1 headings")
    over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    if over > 1:
        p.append(f"scrolls sideways by {over}px")
    for k in ("console", "pageerror", "failed", "http"):
        if log[k]:
            p.append(f"{k}: {log[k][:2]}")
            log[k].clear()
    return p


def db_rows(db: Path, sql: str, args=()):
    with sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True) as c:
        return c.execute(sql, args).fetchall()


def check_pages(run, browser, nav):
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        for href, label in nav:
            try:
                t0 = time.time()
                resp = page.goto(run.base + href, wait_until="load")
                ms = int((time.time() - t0) * 1000)
                probs = page_problems(page, log, resp=resp)
                if mode == "phone" and page.locator("[data-nav-toggle]").count() == 0:
                    probs.append("no menu button on phone width")
                run.record("Pages", f"{label} ({href}) at {mode} width", not probs,
                           "; ".join(probs) or f"{ms} ms", run.shot(page, f"{label}_{mode}"))
            except Exception as exc:
                run.record("Pages", f"{label} ({href}) at {mode} width", False, str(exc).splitlines()[0])
        ctx.close()


def check_menu_navigation(run, browser):
    ctx = browser.new_context(viewport={"width": 375, "height": 800})
    page = ctx.new_page()
    log = run.watch(page)
    page.goto(run.base + "/")
    try:
        page.click("[data-nav-toggle]")
        opened = page.evaluate("document.body.classList.contains('nav-open')")
        page.get_by_role("link", name="Competitors").first.click()
        page.wait_for_load_state()
        ok = opened and page.url.rstrip("/").endswith("/competitors") and not page_problems(page, log)
        run.record("Navigation", "phone menu opens and a menu link loads its page", ok, page.url,
                   run.shot(page, "phone_menu_nav"))
    except Exception as exc:
        run.record("Navigation", "phone menu opens and a menu link loads its page", False, str(exc).splitlines()[0])
    try:
        before = page.evaluate("document.documentElement.dataset.theme")
        page.click("[data-theme-toggle]")
        after = page.evaluate("document.documentElement.dataset.theme")
        page.reload()
        kept = page.evaluate("document.documentElement.dataset.theme")
        run.record("Navigation", "theme switch changes and is kept after reload", before != after and kept == after,
                   f"{before} -> {after}, after reload {kept}")
    except Exception as exc:
        run.record("Navigation", "theme switch changes and is kept after reload", False, str(exc).splitlines()[0])
    ctx.close()


def check_detail_pages(run, browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    for listing, pattern, label in (("/competitors", r"^/channels/\d+$", "channel page"),
                                    ("/topics", r"^/topics/\d+$", "topic page"),
                                    ("/reports", r"^/reports/\d+$", "report page"),
                                    ("/keywords", r"^/keywords/\d+$", "saved search page"),
                                    ("/my-channels", r"^/channels/\d+$", "own channel page")):
        page.goto(run.base + listing)
        hrefs = [h for h in page.eval_on_selector_all("#content a[href]", "as => as.map(a => a.getAttribute('href'))")
                 if h and re.match(pattern, h)]
        if not hrefs:
            run.record("Detail pages", f"{label} from {listing}", False, "no link found on the list page",
                       run.shot(page, f"no_{label}"))
            continue
        resp = page.goto(run.base + hrefs[0])
        probs = page_problems(page, log, resp=resp)
        run.record("Detail pages", f"{label} from {listing} ({hrefs[0]})", not probs, "; ".join(probs),
                   run.shot(page, label))
    ctx.close()


EMERGING_FILTERS = [
    ("candidate niche", {"candidate": "{niche}"}),
    ("status: discovered", {"status": "discovered"}),
    ("status: reviewed", {"status": "reviewed"}),
    ("status: tracked", {"status": "tracked"}),
    ("status: ignored", {"status": "ignored"}),
    ("subscribers 0 to 1000", {"subs_min": "0", "subs_max": "1000"}),
    ("subscribers at least 1,000", {"subs_min": "1,000"}),
    ("subscribers boundary equal min and max", {"subs_min": "500", "subs_max": "500"}),
    ("videos 1 to 50", {"videos_min": "1", "videos_max": "50"}),
    ("total channel views 0 to 1,000,000", {"views_min": "0", "views_max": "1,000,000"}),
    ("hidden subscriber counts only", {"hidden": "only"}),
    ("hidden subscriber counts left out", {"hidden": "exclude"}),
    ("channel created after 2024-01-01", {"created_after": "2024-01-01"}),
    ("channel created before 2030-01-01", {"created_before": "2030-01-01"}),
    ("uploaded after 2026-01-01", {"uploaded_after": "2026-01-01"}),
    ("first found from 2026-01-01", {"found_after": "2026-01-01"}),
    ("country US", {"region": "US"}),
    ("language en", {"language": "en"}),
    ("sort by title", {"sort": "title"}),
    ("sort by created", {"sort": "created"}),
    ("combined: status discovered + subscribers 0-100000 + sort title",
     {"status": "discovered", "subs_min": "0", "subs_max": "100000", "sort": "title"}),
    ("matches nothing (future date)", {"found_after": "2099-01-01"}),
]


def emerging_rows(page) -> list[str]:
    return page.eval_on_selector_all(
        "#content table a[href^='/channels/']", "as => as.map(a => a.getAttribute('href'))")


def check_filters(run, browser, db):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    owned = {f"/channels/{r[0]}" for r in db_rows(db, "SELECT id FROM channels WHERE is_owned = 1")}
    niche = (db_rows(db, "SELECT candidate_niche FROM channels WHERE candidate_niche IS NOT NULL AND is_owned = 0 LIMIT 1")
             or [("",)])[0][0] or ""
    resp = page.goto(run.base + "/emerging")
    base_rows = emerging_rows(page)
    run.record("Filters", "Discover Channels without filters", resp.status == 200 and not page_problems(page, log),
               f"{len(base_rows)} channel links", run.shot(page, "emerging_all"))
    run.record("Filters", "your own channels never listed in Discover Channels", not (set(base_rows) & owned),
               f"{len(set(base_rows) & owned)} owned channel links found")
    run.record("Filters", "no channel listed twice", len(base_rows) == len(set(base_rows)) or
               _dupes_are_same_row(page), f"{len(base_rows)} links, {len(set(base_rows))} distinct")
    for label, params in EMERGING_FILTERS:
        q = "&".join(f"{k}={v.replace('{niche}', niche)}" for k, v in params.items())
        try:
            resp = page.goto(f"{run.base}/emerging?{q}")
            probs = page_problems(page, log, resp=resp)
            err = page.locator(".error, .flash.error, [role=alert]").count()
            rows = emerging_rows(page)
            if label.startswith("matches nothing"):
                if rows or page.locator(".empty").count() == 0:
                    probs.append(f"{len(rows)} rows, empty message shown: {page.locator('.empty').count() > 0}")
            if set(rows) & owned:
                probs.append("an owned channel appeared")
            if err and not label.startswith("matches nothing"):
                probs.append("filter error shown")
            run.record("Filters", f"Discover Channels: {label}", not probs,
                       "; ".join(probs) or f"{len(set(rows))} channels", run.shot(page, f"filter_{label}"))
        except Exception as exc:
            run.record("Filters", f"Discover Channels: {label}", False, str(exc).splitlines()[0])
    for label, q in (("subscribers min above max", "subs_min=5000&subs_max=10"),
                     ("subscribers not a number", "subs_min=abc"),
                     ("total views min above max", "views_min=900&views_max=10"),
                     ("negative category window", "cat_found=-3")):
        resp = page.goto(f"{run.base}/emerging?{q}")
        text = page.inner_text("#content")
        shown = bool(re.search(r"can't|cannot|not a (whole )?number|must|below|above|higher|lower|invalid", text, re.I))
        run.record("Filters", f"bad input is explained, not crashed: {label}",
                   resp.status == 200 and shown and not page_problems(page, log), f"HTTP {resp.status}",
                   run.shot(page, f"bad_{label}"))
    page.goto(f"{run.base}/emerging?status=discovered&sort=title")
    clear = page.get_by_role("link", name="Clear")
    if clear.count():
        clear.first.click()
        page.wait_for_load_state()
        run.record("Filters", "Clear resets every filter", urlsplit(page.url).query == "", page.url,
                   run.shot(page, "after_clear"))
    else:
        run.record("Filters", "Clear resets every filter", False, "no Clear link with filters set")
    # Saved filters: save the filters that are on, reopen them by name, delete them (confirm dialog).
    page.goto(f"{run.base}/emerging?status=discovered&sort=title")
    page.fill("#content input[name=name]", "E2E saved filter")
    page.get_by_role("button", name="Save filter").click()
    page.wait_for_load_state()
    page.goto(f"{run.base}/emerging")
    link = page.locator("#saved-filters a", has_text="E2E saved filter")
    opened = ""
    if link.count():
        link.first.click()
        page.wait_for_load_state()
        opened = urlsplit(page.url).query
    run.record("Filters", "a saved filter reopens the same filters",
               opened == "status=discovered&sort=title" and not page_problems(page, log), opened or "no saved link",
               run.shot(page, "saved_filter_opened"))
    page.goto(f"{run.base}/emerging")
    delete = page.get_by_role("button", name="Delete saved filter E2E saved filter")
    found = delete.count()
    if found:
        delete.first.click()
        # The confirm button submits the form; wait for that page load, not the one already finished.
        with page.expect_navigation():
            page.locator("#confirm-ok").click()
        page.wait_for_load_state()
    run.record("Filters", "a saved filter can be deleted after the confirm dialog",
               bool(found) and page.locator("#saved-filters a", has_text="E2E saved filter").count() == 0,
               page.url if found else "no delete button for the saved filter",
               run.shot(page, "saved_filter_deleted"))
    # Date presets (spec §6): clicking one fills the raw date filter and keeps the other filters.
    page.goto(f"{run.base}/emerging?status=discovered")
    for block, key, days in (("#created-presets", "created_after", 14), ("#uploaded-presets", "uploaded_after", 180)):
        link = page.locator(f"{block} a", has_text=f"{days} days")
        q = {}
        if link.count():
            with page.expect_navigation():
                link.first.click()
            q = dict(parse_qsl(urlsplit(page.url).query))
        want = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()  # the app uses UTC dates
        run.record("Filters", f"date preset: {key.split('_')[0]} in the last {days} days",
                   q.get(key) == want and q.get("status") == "discovered" and not page_problems(page, log),
                   page.url if q else f"no {days} days link in {block}", run.shot(page, f"preset_{key}_{days}"))
    # Channel language (spec §7): YouTube's own channel language or "unknown", never guessed.
    for qs, ok_badge in (("channel_language=unknown", lambda t: t == "language: unknown"),
                         ("exclude_language=unknown", lambda t: t != "language: unknown")):
        resp = page.goto(f"{run.base}/emerging?{qs}")
        badges = [b.strip() for b in page.locator(".channel-lang").all_inner_texts()]
        run.record("Filters", f"language filter {qs} shows only matching badges",
                   resp.status == 200 and all(ok_badge(b) for b in badges) and not page_problems(page, log),
                   f"{len(badges)} cards", run.shot(page, f"lang_{qs.split('=')[0]}"))
    resp = page.goto(f"{run.base}/emerging?channel_language=spanish!")
    run.record("Filters", "a bad language code is explained, not applied",
               resp.status == 200 and page.get_by_text("is not a language code").count() > 0
               and not page_problems(page, log), page.url)
    p2 = page.goto(f"{run.base}/emerging?page=2")
    run.record("Filters", "page 2 loads", p2.status == 200 and not page_problems(page, log),
               f"{len(emerging_rows(page))} rows")
    p9 = page.goto(f"{run.base}/emerging?page=999")
    run.record("Filters", "page past the end shows no rows and no error",
               p9.status == 200 and not emerging_rows(page) and not page_problems(page, log))
    ctx.close()


def _dupes_are_same_row(page) -> bool:
    """A channel can be linked twice in one row (name and 'open'); count rows instead of links."""
    rows = page.eval_on_selector_all(
        "#content table tbody tr", "trs => trs.map(t => (t.querySelector(\"a[href^='/channels/']\") || {}).href)")
    rows = [r for r in rows if r]
    return len(rows) == len(set(rows))


# The page-wide group picker (#group-select) also has name="group" and submits itself on change,
# so the assistant's own form field is picked inside #content only.
ASSISTANT_GROUP = "#content select[name=group]"


def pick_group(page, slug):
    """Choose a research group in the page-wide picker and wait for its form post and redirect to finish.
    Without the wait, the next page.goto can cut the post off before the choice is saved."""
    with page.expect_navigation():
        page.select_option("#group-select", slug)
    page.wait_for_load_state()
    picked = page.eval_on_selector("#group-select", "s => s.value")
    if picked != slug:
        raise RuntimeError(f"group picker shows {picked!r} after choosing {slug!r}")


def check_groups(run, browser, db):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    gun = {r[0] for r in db_rows(db, "SELECT c.title FROM channels c JOIN channel_group_links gc ON gc.channel_id = c.id "
                                     "JOIN research_groups g ON g.id = gc.group_id WHERE g.slug = 'firearms-survival'")}
    tech = {r[0] for r in db_rows(db, "SELECT c.title FROM channels c JOIN channel_group_links gc ON gc.channel_id = c.id "
                                      "JOIN research_groups g ON g.id = gc.group_id WHERE g.slug = 'technology'")}
    only_gun, only_tech = gun - tech, tech - gun
    for slug, other in (("technology", only_gun), ("firearms-survival", only_tech)):
        page.goto(run.base + "/competitors")
        pick_group(page, slug)
        for href in ("/competitors", "/emerging", "/topics", "/reports"):
            page.goto(run.base + href)
            text = page.inner_text("#content")
            leaked = sorted(t for t in other if t and t in text)
            probs = page_problems(page, log)
            run.record("Research groups", f"{slug}: {href} shows nothing from the other group",
                       not leaked and not probs, ("leaked: " + ", ".join(leaked[:3])) if leaked else "; ".join(probs),
                       run.shot(page, f"group_{slug}_{href}"))
    page.goto(run.base + "/competitors")
    pick_group(page, "all")
    ctx.close()


def check_assistant(run, browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    page.goto(run.base + "/assistant")
    box = page.locator("input[name=use_ai]")
    run.record("AI assistant", "Claude checkbox is off and disabled (paid AI off)",
               box.count() == 1 and box.is_disabled() and not box.is_checked())
    for group in ("firearms-survival", "technology"):
        try:
            page.goto(run.base + "/assistant")
            page.select_option(ASSISTANT_GROUP, group)
            opts = page.eval_on_selector_all(
                f"select[name=topic] optgroup", "gs => gs.map(g => [g.label, [...g.querySelectorAll('option')].map(o => o.value)])")
            label = {"firearms-survival": "Firearms", "technology": "Technology"}[group]
            topics = next((o for lab, o in opts if lab.startswith(label)), [])
            if not topics:
                run.record("AI assistant", f"brief for {group}", False, "no topic in this group")
                continue
            page.select_option("select[name=topic]", topics[0])
            page.get_by_role("button", name="Make the brief").click()
            page.wait_for_load_state()
            text = page.inner_text("#content")
            heads = ["Audience problem or interest", "Evidence", "What already covers it", "Angles", "Seven titles",
                     "Hooks", "Thumbnail concepts", "Limitations", "Next actions"]
            missing = [h for h in heads if h not in text]
            n_titles = page.locator("h3:has-text('Seven titles') + ol > li, h3:has-text('Seven titles') + ul > li").count()
            probs = page_problems(page, log)
            run.record("AI assistant", f"rules brief for {group} ({topics[0]}) has every section",
                       not missing and "Made by rules, not AI" in text and not probs,
                       ("missing: " + ", ".join(missing)) if missing else f"{n_titles} title items; " + "; ".join(probs),
                       run.shot(page, f"brief_{group}"))
        except Exception as exc:
            run.record("AI assistant", f"rules brief for {group}", False, str(exc).splitlines()[0])
    try:
        page.goto(run.base + "/assistant")
        page.select_option(ASSISTANT_GROUP, "technology")
        opts = page.eval_on_selector_all(
            "select[name=topic] optgroup", "gs => gs.map(g => [g.label, [...g.querySelectorAll('option')].map(o => o.value)])")
        gun_topic = next((o[0] for lab, o in opts if lab.startswith("Firearms") and o), None)
        if gun_topic:
            page.select_option("select[name=topic]", gun_topic)
            page.get_by_role("button", name="Make the brief").click()
            page.wait_for_load_state()
            text = page.inner_text("#content")
            run.record("AI assistant", "a firearms topic asked for in the technology group is refused",
                       "never mixes research groups" in text and "Seven titles" not in text, "",
                       run.shot(page, "brief_cross_group_refused"))
    except Exception as exc:
        run.record("AI assistant", "cross-group brief is refused", False, str(exc).splitlines()[0])
    ctx.close()


def check_saved_and_double_submit(run, browser, db):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    name = f"E2E list {datetime.now():%H%M%S}"
    try:
        page.goto(run.base + "/keyword-lists")
        form = page.locator("form[action='/ui/keyword-lists']")
        form.locator("input[name=name]").fill(name)
        btn = form.get_by_role("button", name="Create")
        btn.dblclick()  # a double click, as an impatient user would
        page.wait_for_load_state()
        time.sleep(1)
        n = db_rows(db, "SELECT COUNT(*) FROM keyword_lists WHERE name = ?", (name,))[0][0]
        run.record("Saving", "double-clicking Create makes one keyword list, not two", n == 1, f"{n} lists",
                   run.shot(page, "kwlist_created"))
        page.reload()
        run.record("Saving", "the new keyword list is still there after reload", name in page.inner_text("#content")
                   and not page_problems(page, log))
        ctx2 = browser.new_context()
        p2 = ctx2.new_page()
        p2.goto(run.base + "/keyword-lists")
        run.record("Saving", "the new keyword list is there in a fresh browser session",
                   name in p2.inner_text("#content"))
        ctx2.close()
    except Exception as exc:
        run.record("Saving", "keyword list create, reload, double click", False, str(exc).splitlines()[0])
    ctx.close()


BUTTON_CONTRAST_JS = """() => {
  const rgb = c => { const m = c.match(/[\\d.]+/g) || []; return m.slice(0, 4).map(Number); };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
                                return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const out = [];
  for (const el of document.querySelectorAll(".btn.primary, button.primary")) {
    if (!el.offsetParent) continue;                       // hidden (closed menu, other tab)
    const shut = el.closest("details:not([open])");      // inside a folded <details> section: not on screen
    if (shut && !el.closest("summary")) continue;
    const s = getComputedStyle(el), fg = rgb(s.color), bg = rgb(s.backgroundColor);
    const text = (el.innerText || "").trim();
    const icon = el.querySelector("svg.i");
    const iconFg = icon ? rgb(getComputedStyle(icon).stroke === "none" ? getComputedStyle(icon).color : getComputedStyle(icon).stroke) : null;
    out.push({text, ratio: ratio(fg, bg), iconRatio: iconFg ? ratio(iconFg, bg) : null, html: el.outerHTML.slice(0, 120)});
  }
  return out;
}"""


# One-input research journeys (17 Dec). Each journey types one input the way a creator would and checks
# what comes back stays inside one research group and never shows invented figures.
RESEARCH_JOURNEYS = [
    # (journey, input, must show, must not show)
    ("A keyword", "lever action rifle", ["Demo Rifle Bench", "You typed this", "not YouTube search volume"],
     ["Demo Gadget Desk", "Demo Drone Rookie"]),
    ("B competitor handle", "@demorifle1", ["Demo Rifle Bench 1", "Firearms / Survival"],
     ["Demo Gadget Desk", "Demo Drone Rookie"]),
    ("C own channel link (technology)", "https://www.youtube.com/@FuturesTech", ["your channel", "Technology",
     "Demo Gadget Desk"], ["Demo Rifle Bench", "Demo New Hunter"]),
    ("C own channel link (firearms)", "https://www.youtube.com/@survivalpulsezone", ["your channel",
     "Demo Rifle Bench"], ["Demo Gadget Desk", "Demo Drone Rookie"]),
    ("D video title", "I tested every budget drone review under 300 dollars", ["Demo Gadget Desk"],
     ["Demo Rifle Bench"]),
    ("E plain request", "find me channels about budget drone review", ["Demo Drone Rookie", "You typed this"],
     ["Demo Rifle Bench"]),
    ("E niche with nothing stored", "chicken curry for students", ["You typed this"],
     ["Demo Rifle Bench", "Demo Gadget Desk"]),
]
BANNED_WORDS = re.compile(r"\b(viral|outlier|rpm|revenue|trending)\b", re.I)


def check_research_journeys(run, browser):
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        # The one input starts on the Start page, the way a new user meets it.
        try:
            page.goto(run.base + "/start")
            box = page.locator('form[action="/research"] input[name="q"]').first
            box.fill("lever action rifle")
            box.press("Enter")
            page.wait_for_load_state("load")
            ok = "/research" in page.url and "Demo Rifle Bench" in page.inner_text("main")
            run.record("Research", f"Start page box opens research ({mode})", ok and not page_problems(page, log),
                       page.url, run.shot(page, f"research_from_start_{mode}"))
        except Exception as exc:
            run.record("Research", f"Start page box opens research ({mode})", False, str(exc).splitlines()[0])
        for journey, text, must, must_not in RESEARCH_JOURNEYS:
            name = f"{journey} ({mode})"
            try:
                page.goto(run.base + "/research")
                box = page.locator('main input[name="q"]').first
                box.fill(text)
                box.press("Enter")
                page.wait_for_load_state("load")
                body = page.inner_text("main")
                probs = page_problems(page, log)
                probs += [f"missing {m!r}" for m in must if m not in body]
                probs += [f"shows {m!r}" for m in must_not if m in body]
                if BANNED_WORDS.search(body.replace("not YouTube search volume", "")):
                    probs.append(f"derived label {BANNED_WORDS.search(body).group(0)!r}")
                run.record("Research", name, not probs, "; ".join(probs), run.shot(page, f"research_{journey}_{mode}"))
            except Exception as exc:
                run.record("Research", name, False, str(exc).splitlines()[0])
        # F: Video Lab windows, sort and a wrong custom range.
        try:
            for win in ("24h", "7d", "14d", "30d"):
                r = page.goto(f"{run.base}/research/videos?q=lever+action+rifle&window={win}")
                probs = page_problems(page, log, resp=r)
                run.record("Video Lab", f"window {win} ({mode})", not probs, "; ".join(probs))
            page.goto(f"{run.base}/research/videos?q=lever+action+rifle&window=30d")
            page.select_option('select[name="sort"]', "views")
            page.locator('main form[action="/research/videos"] button.primary').first.click()
            page.wait_for_load_state("load")
            body = page.inner_text("main")
            imgs = page.locator('main img[loading="lazy"][referrerpolicy="no-referrer"]').count()
            table = page.inner_text("main table") if page.locator("main table").count() else ""
            ok = ("Henry lever action rifle" in body and "Demo Gadget Desk" not in body and imgs > 0
                  and not re.search(r"\b(viral|outlier)\b", table, re.I))  # the intro text says "no viral labels"
            run.record("Video Lab", f"most views, thumbnails, no derived labels ({mode})",
                       ok and not page_problems(page, log), f"{imgs} thumbnails", run.shot(page, f"video_lab_{mode}"))
            page.goto(f"{run.base}/research/videos?q=lever+action+rifle&window=custom&start=2026-12-10&end=2026-12-01")
            run.record("Video Lab", f"end before start is explained ({mode})",
                       "on or after the start date" in page.inner_text("main"), "")
        except Exception as exc:
            run.record("Video Lab", f"step ({mode})", False, str(exc).splitlines()[0])
        # G: ideas from a content opportunity, with evidence and no paid call.
        try:
            page.goto(f"{run.base}/research?q=lever+action+rifle")
            page.get_by_role("link", name="Turn into ideas").first.click()
            page.wait_for_load_state("load")
            body = page.inner_text("main")
            probs = page_problems(page, log)
            for m in ("Hypothesis, not measured", "Evidence", "no paid call"):
                if m not in body:
                    probs.append(f"missing {m!r}")
            if re.search(r"\b(guarantee|will go viral)\b", body, re.I):
                probs.append("promises results")
            run.record("Ideas", f"ideas from research, with evidence ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"ideas_{mode}"))
        except Exception as exc:
            run.record("Ideas", f"ideas from research ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def check_research_feedback(run, browser, db):
    """H: feedback buttons on research results (section 13). Marks one channel not relevant, checks it
    leaves the results and is stored as the owner's label, then undoes it so later steps see the same data."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    url = f"{run.base}/research?q=lever+action+rifle"
    try:
        page.goto(url)
        main = page.locator("main")
        no_group = main.locator('button[data-feedback="competitor"]').count() == 0
        run.record("Feedback", "role buttons wait for a research group", no_group, "")
        row = main.locator("li", has=page.locator('button[data-feedback="not_relevant"]')).first
        title = row.locator("a.title").inner_text().strip()
        cid = int(row.locator('input[name="channel_id"]').first.get_attribute("value"))
        with page.expect_navigation():
            row.locator('button[data-feedback="not_relevant"]').click()
        page.wait_for_load_state("load")
        listed = [t.strip() for t in main.locator("li a.title").all_inner_texts()]
        stored = db_rows(db, "SELECT set_by FROM channel_labels WHERE channel_id = ? AND label = 'not_relevant'", (cid,))
        probs = page_problems(page, log)
        if title in listed:
            probs.append("still listed")
        if "Left out because you marked them not relevant" not in main.inner_text():
            probs.append("no undo line")
        if stored != [("user",)]:
            probs.append(f"label rows {stored}")
        run.record("Feedback", "Not relevant takes a channel out and is saved as yours", not probs,
                   "; ".join(probs) or title, run.shot(page, "feedback_not_relevant"))
        with page.expect_navigation():
            main.locator('button[data-feedback="relevant_again"]').first.click()
        page.wait_for_load_state("load")
        back = title in [t.strip() for t in main.locator("li a.title").all_inner_texts()]
        gone = not db_rows(db, "SELECT 1 FROM channel_labels WHERE channel_id = ? AND label = 'not_relevant'", (cid,))
        run.record("Feedback", "Show again undoes it", back and gone, "")
        pick_group(page, "firearms-survival")
        page.goto(url)
        has_roles = page.locator('main button[data-feedback="competitor"]').count() > 0
        run.record("Feedback", "competitor and reference buttons inside a chosen group", has_roles,
                   "", run.shot(page, "feedback_group"))
        pick_group(page, "all")
    except Exception as exc:
        run.record("Feedback", "step", False, str(exc).splitlines()[0])
    ctx.close()


def check_keyword_suggestions(run, browser, db):
    """I: keyword suggestions. Observed and generated suggestions are kept apart, a click starts research,
    a suggestion saves to a new list, and Not relevant hides it until Show again. Desktop and phone width."""
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        try:
            page.goto(run.base + "/keywords")
            pick_group(page, "firearms-survival")
            page.goto(run.base + "/keywords?seed=lever+action+rifle")
            panel = page.locator("#kw-suggestions")
            rows = panel.locator("tr.kw-suggestion")
            observed = panel.locator('tr.kw-suggestion[data-source^="observed"]').count()
            text = panel.inner_text()
            probs = page_problems(page, log)
            if rows.count() == 0:
                probs.append("no suggestions")
            if observed == 0:
                probs.append("no observed suggestion")
            if "No YouTube search or AI ran" not in text:
                probs.append("source line missing")
            for word in ("search volume:", "difficulty:", "competition score:"):
                if word in text.lower():
                    probs.append(f"shows {word}")
            run.record("Keywords", f"suggestions for a typed topic ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"keywords_suggest_{mode}"))
            if mode != "desktop":
                ctx.close()
                continue
            first = rows.first.locator("a.kw-phrase")
            phrase = first.inner_text().strip()
            with page.expect_navigation():
                first.click()
            page.wait_for_load_state("load")
            run.record("Keywords", "clicking a suggestion starts research", "/research" in page.url, page.url)
            page.goto(run.base + "/keywords?seed=lever+action+rifle")
            row = page.locator("#kw-suggestions tr.kw-suggestion", has=page.locator("a.kw-phrase", has_text=phrase)).first
            row.locator('select[name="list_id"]').select_option("")
            row.locator('input[name="new_list"]').fill("E2E keyword list")
            with page.expect_navigation():
                row.locator("button", has_text="Save").click()
            page.wait_for_load_state("load")
            saved = db_rows(db, "SELECT 1 FROM keyword_list_items i JOIN keyword_lists l ON l.id = i.list_id "
                                "WHERE l.name = 'E2E keyword list' AND lower(i.phrase) = lower(?)", (phrase,))
            run.record("Keywords", "saving a suggestion to a new list", bool(saved) and "saved to" in page.inner_text("main"),
                       phrase, run.shot(page, "keywords_saved"))
            row = page.locator("#kw-suggestions tr.kw-suggestion", has=page.locator("a.kw-phrase", has_text=phrase)).first
            with page.expect_navigation():
                row.locator('button[data-kwfb="not_relevant"]').click()
            page.wait_for_load_state("load")
            listed = [t.strip() for t in page.locator("#kw-suggestions tr.kw-suggestion a.kw-phrase").all_inner_texts()]
            run.record("Keywords", "Not relevant hides a suggestion", phrase not in listed
                       and "hidden as not relevant" in page.inner_text("main"), phrase)
            page.locator("#kw-suggestions details summary", has_text="hidden as not relevant").click()
            with page.expect_navigation():
                page.locator('#kw-suggestions button[data-kwfb="clear"]', has_text="Show again").first.click()
            page.wait_for_load_state("load")
            listed = [t.strip() for t in page.locator("#kw-suggestions tr.kw-suggestion a.kw-phrase").all_inner_texts()]
            run.record("Keywords", "Show again brings it back", phrase in listed, phrase)
            pick_group(page, "all")
        except Exception as exc:
            run.record("Keywords", f"step ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def check_niche_radar(run, browser, db):
    """Stage 2 Milestone B: Explore Niches. Cards load with no input, filters work, a custom category is
    added, its saved search shows the demo results, and "Save search" stores a search without running it."""
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        try:
            page.goto(run.base + "/niches")
            cards = page.locator("#niche-cards .niche-card")
            probs = page_problems(page, log)
            if cards.count() < 20:
                probs.append(f"{cards.count()} cards")
            if "Not researched yet" not in page.inner_text("#niche-cards"):
                probs.append("no not-researched label")
            text = page.inner_text("#niche-cards").lower()
            for word in ("monthly views", "outlier", "breakout", "rpm", "revenue"):
                if word in text:
                    probs.append(f"card shows {word}")
            run.record("Niches", f"Explore Niches opens with no input ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"niches_{mode}"))
            if mode != "desktop":
                ctx.close()
                continue
            page.locator("#niche-filters input[name=q]").fill("gadget")
            with page.expect_navigation():
                page.locator("#niche-filters button").click()
            page.wait_for_load_state("load")
            shown = page.locator("#niche-cards .niche-card").count()
            run.record("Niches", "search filters the cards", 0 < shown < 20 and "q=gadget" in page.url, f"{shown} cards")
            page.goto(run.base + "/niches")
            page.locator("#niche-add summary").click()
            form = page.locator("#niche-add form")
            form.locator("input[name=name]").fill("E2E Drones")
            form.locator("input[name=seeds]").fill("budget drone review")
            form.locator("textarea[name=sub_niches]").fill("FPV: fpv drone build")
            with page.expect_navigation():
                form.locator("button").click()
            page.wait_for_load_state("load")
            body = page.inner_text("main")
            probs = page_problems(page, log)
            if "/niches/e2e-drones" not in page.url:
                probs.append(page.url)
            if "Researched" not in body:
                probs.append("demo search not counted")
            run.record("Niches", "adding a category shows what stored research already has", not probs,
                       "; ".join(probs), run.shot(page, "niche_detail"))
            before = db_rows(db, "SELECT COUNT(*) FROM discovery_hits")[0][0]
            seed_form = page.locator("form.niche-research", has=page.locator("input[name=seed][value='fpv drone build']"))
            with page.expect_navigation():
                seed_form.locator("button").click()
            page.wait_for_load_state("load")
            row = db_rows(db, "SELECT last_run_at, schedule FROM discovery_queries WHERE query_text = 'fpv drone build'")
            after = db_rows(db, "SELECT COUNT(*) FROM discovery_hits")[0][0]
            ok = row == [(None, "manual")] and after == before and "Nothing ran yet" in page.inner_text("main")
            run.record("Niches", "Save search stores a search and runs nothing", ok, f"{row}; hits {before}->{after}",
                       run.shot(page, "niche_saved_search"))
        except Exception as exc:
            run.record("Niches", f"step ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def check_niche_tables(run, browser, db):
    """Stage 2 Milestone E: the niche channel table and the niche Video Lab, on the category the
    Explore Niches step added (demo search "budget drone review")."""
    derived = ("viral", "outlier", "per day", "views gained", "rpm", "revenue")
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        try:
            page.goto(run.base + "/niches/e2e-drones/channels")
            probs = page_problems(page, log)
            rows = page.locator("#niche-channel-table .niche-channel")
            if rows.count() == 0:
                probs.append("no channel rows")
            else:
                text = page.inner_text("#niche-channel-table").lower()
                probs += [f"table shows {w}" for w in derived if w in text]
            run.record("Niche tables", f"channel table opens ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"niche_channels_{mode}"))
            page.goto(run.base + "/niches/e2e-drones/videos?window=all&sort=views")
            probs = page_problems(page, log)
            if page.locator("#niche-video-table .niche-video").count() == 0:
                probs.append("no video rows")
            elif "lifetime" not in page.inner_text("main").lower():
                probs.append("no lifetime-views note")
            else:
                text = page.inner_text("#niche-video-table").lower()
                probs += [f"table shows {w}" for w in derived if w in text]
            run.record("Niche tables", f"niche Video Lab opens ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"niche_videos_{mode}"))
            if mode != "desktop":
                ctx.close()
                continue
            page.goto(run.base + "/niches/e2e-drones/channels")
            total = page.locator("#niche-channel-table .niche-channel").count()
            page.locator("#niche-channel-filters input[name=min_subs]").fill("lots")
            with page.expect_navigation():
                page.locator("#niche-channel-filters button.primary").click()
            page.wait_for_load_state("load")
            body = page.inner_text("main")
            ok = "Minimum subscribers" in body and page.locator("#niche-channel-table .niche-channel").count() == total
            run.record("Niche tables", "a bad number is explained and that filter is skipped", ok, page.url)
            with page.expect_navigation():
                page.get_by_role("link", name="Clear filters").click()
            page.wait_for_load_state("load")
            run.record("Niche tables", "Clear filters resets the table", "min_subs" not in page.url, page.url)
            page.goto(run.base + "/niches/e2e-drones/videos?window=custom&start=2026-01-01")
            run.record("Niche tables", "custom dates without an end are explained",
                       "start and an end" in page.inner_text("main"), page.url)
            page.goto(run.base + "/niches/e2e-drones/channels")
            first = page.locator("#niche-channel-table .niche-channel").first
            name = first.locator("td").nth(0).inner_text().splitlines()[0].strip()
            with page.expect_navigation():
                first.get_by_role("button", name="Not relevant").click()
            page.wait_for_load_state("load")
            left = page.locator("#niche-channel-table .niche-channel").count() if page.locator(
                "#niche-channel-table").count() else 0
            ok = "/niches/e2e-drones/channels" in page.url and left == total - 1
            run.record("Niche tables", "Not relevant from the table returns to it and hides the channel", ok,
                       f"{name}: {total}->{left}; {page.url}", run.shot(page, "niche_channels_feedback"))
        except Exception as exc:
            run.record("Niche tables", f"step ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def check_niche_ideas(run, browser, db):
    """Stage 2 Milestone F: keywords, content openings and creative references for the e2e-drones niche."""
    banned = ("viral", "outlier", "search volume", "difficulty", "rpm", "revenue", "per day")
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        try:
            page.goto(run.base + "/niches/e2e-drones")
            link = page.locator('a[href="/niches/e2e-drones/ideas"]')
            if link.count() == 0:
                run.record("Niche ideas", f"niche page links to its ideas ({mode})", False, "no link")
                ctx.close()
                continue
            with page.expect_navigation():
                link.first.click()
            page.wait_for_load_state("load")
            probs = page_problems(page, log)
            for sec in ("#ideas-evidence", "#ideas-keywords", "#ideas-opportunities", "#ideas-references",
                        "#ideas-packaging"):
                if page.locator(sec).count() != 1:
                    probs.append(f"missing {sec}")
            lists = " ".join(page.inner_text(s).lower() for s in ("#ideas-keywords", "#ideas-opportunities")
                             if page.locator(s).count())
            probs += [f"lists show {w}" for w in banned if w in lists]
            for r in page.locator("#ideas-keywords .niche-keyword").all():
                if r.get_attribute("data-evidence") not in ("observed", "generated"):
                    probs.append("keyword row without an evidence label")
                    break
            if page.locator("#ideas-opportunities .niche-opportunity").count() == 0:
                probs.append("no content-opening rows")
            run.record("Niche ideas", f"keywords and ideas page opens from the niche ({mode})", not probs,
                       "; ".join(probs), run.shot(page, f"niche_ideas_{mode}"))
        except Exception as exc:
            run.record("Niche ideas", f"step ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def check_niche_refresh(run, browser, db):
    """Stage 2 Milestone G: the niche's refresh page shows freshness, a quota estimate and the schedule form.
    It never presses Run: the run would call YouTube. Changing the schedule is checked (no quota) and put back."""
    banned = ("viral", "outlier", "search volume", "rpm", "revenue", "trending now")
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900})
        page = ctx.new_page()
        log = run.watch(page)
        try:
            page.goto(run.base + "/niches/e2e-drones")
            link = page.locator('a[href="/niches/e2e-drones/refresh"]')
            if link.count() == 0:
                run.record("Niche refresh", f"niche page links to its refresh page ({mode})", False, "no link")
                ctx.close()
                continue
            with page.expect_navigation():
                link.first.click()
            page.wait_for_load_state("load")
            probs = page_problems(page, log)
            for sec in ("#refresh-freshness", "#refresh-estimate", "#refresh-searches", "#refresh-history",
                        "#refresh-schedule-form"):
                if page.locator(sec).count() != 1:
                    probs.append(f"missing {sec}")
            states = sum(page.locator(s).count() for s in ("#refresh-run-form", "#refresh-nothing",
                                                            "#refresh-no-room"))
            if states != 1:
                probs.append(f"estimate shows {states} of run form / nothing to run / no room")
            form = page.locator("#refresh-run-form")
            if form.count() and form.locator('input[name="confirm"][required]').count() != 1:
                probs.append("Run form has no required confirmation box")
            text = page.inner_text("main").lower() if page.locator("main").count() else page.content().lower()
            probs += [f"page shows {w}" for w in banned if w in text]
            run.record("Niche refresh", f"refresh page shows freshness and quota estimate ({mode})", not probs,
                       "; ".join(probs), run.shot(page, f"niche_refresh_{mode}"))
            if mode != "desktop":
                ctx.close()
                continue
            before = db_rows(db, "SELECT COALESCE(SUM(units), 0) FROM quota_usage")[0][0]
            page.select_option('#refresh-schedule-form select[name="schedule"]', "weekly")
            with page.expect_navigation():
                page.locator('#refresh-schedule-form button').first.click()
            page.wait_for_load_state("load")
            msg = page.content()
            after = db_rows(db, "SELECT COALESCE(SUM(units), 0) FROM quota_usage")[0][0]
            ok = "Nothing ran and no quota was used" in msg and after == before
            run.record("Niche refresh", "changing the schedule runs nothing and uses no quota", ok,
                       "" if ok else f"quota {before}->{after}", run.shot(page, "niche_refresh_schedule"))
            page.select_option('#refresh-schedule-form select[name="schedule"]', "manual")
            with page.expect_navigation():
                page.locator('#refresh-schedule-form button').first.click()
        except Exception as exc:
            run.record("Niche refresh", f"step ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def check_niche_consistency(run, browser, db):
    """Milestone I audit (F11, F13, F15): the niche's sub-pages must not contradict each other. When Keep up to
    date lists a run of this niche's searches, the ideas page must not say no search has run, and it must show
    the same saved searches. No page may show an HTML entity such as "&amp;" as text. The new Video Lab and
    channel filters are on the page and explain what they can't do."""
    slug = "/niches/e2e-drones"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    try:
        page.goto(run.base + slug + "/refresh")
        runs = page.locator("#refresh-history .refresh-run").count()
        saved = page.locator("#refresh-searches .refresh-search").count()
        page.goto(run.base + slug + "/ideas")
        probs = page_problems(page, log)
        warned = page.locator("#ideas-not-researched").count()
        listed = page.locator("#ideas-searches .niche-search").count()
        if runs and warned:
            probs.append(f"refresh lists {runs} run(s) but ideas says no search has run")
        if listed != saved:
            probs.append(f"ideas lists {listed} saved search(es), refresh lists {saved}")
        if not runs:
            probs.append("demo niche has no run on record, so the check proves nothing")
        run.record("Niche consistency", "ideas and refresh agree on searches and runs", not probs,
                   "; ".join(probs) or f"{saved} searches, {runs} runs", run.shot(page, "niche_consistency"))
        found = []
        for sub in ("", "/channels", "/videos?window=all", "/ideas", "/refresh"):
            page.goto(run.base + slug + sub)
            text = page.evaluate("document.body.textContent")
            for ent in ("&amp;", "&quot;", "&#39;", "&lt;", "&gt;"):
                if ent in text:
                    found.append(f"{slug + sub}: {ent}")
        run.record("Niche consistency", "no HTML entity shows as text on the niche pages", not found,
                   "; ".join(found))
        page.goto(run.base + slug + "/videos")
        options = page.locator('select[name="window"] option').evaluate_all("els => els.map(e => e.value)")
        missing = [w for w in ("60d", "90d", "180d", "365d") if w not in options]
        page.goto(run.base + slug + "/videos?window=all&length=short")
        note = page.locator("#video-range-note").inner_text() if page.locator("#video-range-note").count() else ""
        ok = not missing and "Shorts" in note and page.locator("#video-retention-note").count() == 1
        run.record("Niche consistency", "Video Lab has 60 to 365 day ranges and says Shorts can't be confirmed",
                   ok, f"missing {missing}; note {note[:60]!r}")
        page.goto(run.base + slug + "/channels?country=USA")
        ok = "two-letter country code" in page.inner_text("main")
        run.record("Niche consistency", "a country that isn't a two-letter code is explained", ok, page.url)
    except Exception as exc:
        run.record("Niche consistency", "step", False, str(exc).splitlines()[0])
    ctx.close()


def check_niche_research(run, browser, db):
    """UTubeRadar parity B1-B8 and C: family/language/freshness filters, card schedule and video counts, first
    upload and top stored video columns, the labelled overview, the rules-based competition panel and the
    methodology page. Nothing here may show a figure the app has no source for."""
    slug = "/niches/e2e-drones"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    log = run.watch(page)
    try:
        page.goto(run.base + "/niches")
        probs = page_problems(page, log)
        for sel in ("#niche-family", "#niche-language", "#niche-fresh", "#niche-methodology-link", ".niche-updates"):
            if page.locator(sel).count() == 0:
                probs.append(f"missing {sel}")
        run.record("Niche research", "Explore Niches has family, language and freshness filters", not probs,
                   "; ".join(probs), run.shot(page, "niche_research_filters"))
        page.click("#niche-methodology-link")
        page.wait_for_load_state("load")
        secs = [s for s in ("method-sources", "method-mapping", "method-labels", "method-freshness", "competition",
                            "method-unavailable") if page.locator(f"#{s}").count() == 0]
        run.record("Niche research", "methodology page opens from the link with every section",
                   page.url.endswith("/niches/methodology") and not secs, f"{page.url}; missing {secs}",
                   run.shot(page, "niche_methodology"))
        page.goto(run.base + slug)
        probs = page_problems(page, log)
        level = page.locator("#competition-level").get_attribute("data-level") \
            if page.locator("#competition-level").count() else None
        if level not in ("not_enough", "large_dominate", "small_present", "mixed"):
            probs.append(f"competition level {level!r}")
        if page.locator("#niche-overview").count() == 0:
            probs.append("no overview")
        if page.locator("#niche-unavailable").count() == 0:
            probs.append("no unavailable list")
        ov = page.locator("#niche-overview").inner_text().lower() if page.locator("#niche-overview").count() else ""
        for word in ("rpm", "revenue", "viral", "trending"):
            if word in ov:
                probs.append(f"overview mentions {word!r}")
        run.record("Niche research", "niche page shows the labelled overview and a rules-based competition level",
                   not probs, "; ".join(probs) or f"level {level}", run.shot(page, "niche_overview"))
        page.goto(run.base + slug + "/channels")
        probs = page_problems(page, log)
        if page.locator(".first-upload").count() == 0:
            probs.append("no first-upload cells")
        if page.locator(".top-video").count() == 0:
            probs.append("no top stored video")
        run.record("Niche research", "channel table labels first upload and the top stored video", not probs,
                   "; ".join(probs), run.shot(page, "niche_first_upload"))
    except Exception as exc:
        run.record("Niche research", "step", False, str(exc).splitlines()[0])
    ctx.close()


def check_button_contrast(run, browser, nav):
    """Every visible primary button shows its text (and icon) against its own fill, in both themes."""
    for theme in ("light", "dark"):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script(f"try{{localStorage.setItem('yti_theme','{theme}')}}catch(e){{}}")
        page = ctx.new_page()
        for href, label in nav:
            try:
                page.goto(run.base + href, wait_until="load")
                if page.evaluate("document.documentElement.dataset.theme") != theme:
                    run.record("Buttons", f"{label} ({href}) {theme} theme", False, "theme did not switch")
                    continue
                bad = []
                for b in page.evaluate(BUTTON_CONTRAST_JS):
                    if not b["text"]:
                        bad.append(f"empty text: {b['html']}")
                    elif b["ratio"] < 4.5:
                        bad.append(f"'{b['text']}' contrast {b['ratio']:.2f}:1")
                    if b["iconRatio"] is not None and b["iconRatio"] < 3:
                        bad.append(f"'{b['text']}' icon contrast {b['iconRatio']:.2f}:1")
                run.record("Buttons", f"{label} ({href}) {theme} theme", not bad, "; ".join(bad) or "primary buttons readable",
                           run.shot(page, f"buttons_{label}_{theme}") if bad else None)
            except Exception as exc:
                run.record("Buttons", f"{label} ({href}) {theme} theme", False, str(exc).splitlines()[0])
        ctx.close()


def check_tester_mode(run, browser, db, out):
    port = free_port()
    srv = start_server(db, port, out / "tester_server.log",
                       {"YTI_TESTER_PASSWORD": TESTER_PW, "YTI_TESTER_HOSTS": "e2e-tester.example"})
    base = f"http://127.0.0.1:{port}"
    fwd = {"X-Forwarded-For": "203.0.113.7"}  # what a tunnel adds; makes the request a tester's
    try:
        ctx = browser.new_context(extra_http_headers=fwd)
        r = ctx.request.get(base + "/")  # see the wrong-password note below: headed Chromium aborts the page load
        run.record("Tester mode", "no password: refused with 401", r.status == 401, f"HTTP {r.status}")
        ctx.close()
        ctx = browser.new_context(extra_http_headers=fwd, http_credentials={"username": "t", "password": "wrong-one-123"})
        # Headed Chromium gives up on a rejected Basic login with net::ERR_INVALID_AUTH_CREDENTIALS instead of
        # returning the 401 page (headless returns it), so ask with the context's request API, which always
        # reports the status.
        r = ctx.request.get(base + "/")
        run.record("Tester mode", "wrong password: refused", r.status == 401, f"HTTP {r.status}")
        ctx.close()
        ctx = browser.new_context(extra_http_headers=fwd, http_credentials={"username": "t", "password": TESTER_PW})
        page = ctx.new_page()
        r = page.goto(base + "/privacy")
        run.record("Tester mode", "right password: the privacy page opens", r.status == 200, f"HTTP {r.status}",
                   run.shot(page, "tester_privacy"))
        for path in ("/settings", "/automation", "/api/channels", "/docs", "/openapi.json"):
            r = page.goto(base + path)
            run.record("Tester mode", f"closed to testers: {path}", r.status in (403, 404), f"HTTP {r.status}")
        page.goto(base + "/privacy")
        txt = page.content()
        run.record("Tester mode", "database path is not shown to testers", db.name not in txt)
        resp = page.request.post(base + "/ui/keyword-lists", form={"name": "tester was here"})
        n = db_rows(db, "SELECT COUNT(*) FROM keyword_lists WHERE name = 'tester was here'")[0][0]
        run.record("Tester mode", "a tester can't save anything", resp.status == 403 and n == 0,
                   f"HTTP {resp.status}, rows {n}")
        ctx.close()
    finally:
        srv.terminate()
        srv.wait(10)



def check_phase4(run, browser, db):
    """Phase 4: watchlist, daily ideas, alerts, uploads, families, gaps and export, as a creator would use them.
    Checks returned content and the database, not just that pages load."""
    banned = ("search volume", "outlier score", "viral", "rpm", "revenue estimate")
    for mode, width in WIDTHS.items():
        ctx = browser.new_context(viewport={"width": width, "height": 900}, accept_downloads=True)
        page = ctx.new_page()
        log = run.watch(page)
        try:
            page.goto(run.base + "/today")
            pick_group(page, "firearms-survival")
            probs = page_problems(page, log)
            if page.locator("#today-recs").count() != 1 or page.locator("#channel-pick").count() != 1:
                probs.append("Today misses its recommendations or channel context")
            run.record("Phase 4", f"Today page with channel context ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"p4_today_{mode}"))
            # watchlist: add a keyword (collects nothing)
            page.goto(run.base + "/watchlist")
            if page.locator("#watch-add[open]").count() == 0:
                page.locator("#watch-add summary").click()
            word = f"e2e watch {mode}"
            page.select_option("#watch-kind", "keyword")
            page.fill('#watch-add input[name="value"]', word)
            with page.expect_navigation():
                page.locator('#watch-add button.primary').click()
            body = page.inner_text("body")
            rows = db_rows(db, "SELECT label, query_id FROM watch_items WHERE label = ?", (word,))
            ok = word in body and "Nothing was collected" in body and rows and rows[0][1] is not None
            run.record("Phase 4", f"watch a keyword; nothing collected ({mode})", bool(ok),
                       "" if ok else f"rows={rows}", run.shot(page, f"p4_watchlist_{mode}"))
            # daily ideas: open, read evidence, save the first one
            page.goto(run.base + "/daily-ideas")
            probs = page_problems(page, log)
            text = page.inner_text("main").lower() if page.locator("main").count() else page.inner_text("body").lower()
            probs += [f"shows {w}" for w in banned if w in text]
            recs = page.locator("section.idea")
            if recs.count() == 0:
                probs.append("no recommendation on demo data")
            run.record("Phase 4", f"daily recommendations with evidence ({mode})", not probs, "; ".join(probs),
                       run.shot(page, f"p4_daily_{mode}"))
            if recs.count():
                before = db_rows(db, "SELECT COUNT(*) FROM opportunities")[0][0]
                with page.expect_navigation():
                    recs.first.locator('form[action*="/save"] button').click()
                after = db_rows(db, "SELECT COUNT(*) FROM opportunities")[0][0]
                run.record("Phase 4", f"save a recommendation as a video idea ({mode})",
                           after == before + 1 and "/opportunities/" in page.url, f"{before}->{after} {page.url}")
                page.go_back()
                page.wait_for_load_state()
                page.go_forward()
                page.wait_for_load_state()
                run.record("Phase 4", f"Back and Forward after saving ({mode})", "/opportunities/" in page.url,
                           page.url)
            # alerts: open and mark all read
            page.goto(run.base + "/alerts")
            probs = page_problems(page, log)
            with page.expect_navigation():
                page.locator('form[action^="/ui/alerts/read-all"] button').click()
            unread = db_rows(db, "SELECT COUNT(*) FROM alerts WHERE read_at IS NULL AND dismissed_at IS NULL "
                                 "AND (group_id = (SELECT id FROM research_groups WHERE slug='firearms-survival'))")[0][0]
            run.record("Phase 4", f"alerts open and mark read ({mode})", not probs and unread == 0,
                       "; ".join(probs) or f"unread left {unread}", run.shot(page, f"p4_alerts_{mode}"))
            for path, sel in (("/watchlist/uploads?window=30d", "table, .empty"), ("/keyword-families?q=survival", "main"),
                              ("/content-gaps", "#gaps-none"), ("/export", "#export-ideas")):
                page.goto(run.base + path)
                probs = page_problems(page, log)
                if page.locator(sel).count() == 0:
                    probs.append(f"missing {sel}")
                run.record("Phase 4", f"{path} ({mode})", not probs, "; ".join(probs), run.shot(page, f"p4_{path}_{mode}"))
            with page.expect_download() as dl:
                page.locator('#export-ideas a', has_text="JSON").click()
            d = dl.value
            path = d.path()
            data = Path(path).read_text(encoding="utf-8") if path else ""
            ok = '"research_group": "firearms-survival"' in data and "api_key" not in data.lower()
            run.record("Phase 4", f"export saved ideas as JSON from the browser ({mode})", ok, d.suggested_filename)
        except Exception as exc:
            run.record("Phase 4", f"step ({mode})", False, str(exc).splitlines()[0])
        ctx.close()


def write_report(run, out: Path, started: str, commit: str):
    res = run.results
    passed = sum(r["result"] == "PASS" for r in res)
    (out / "results.json").write_text(json.dumps({"commit": commit, "started": started, "passed": passed,
                                                  "failed": len(res) - passed, "outside_requests": sorted(run.outside),
                                                  "results": res}, indent=2), encoding="utf-8")
    lines = [f"# Browser end-to-end check", "", f"- Commit: {commit}", f"- Started: {started}",
             f"- Browser: Chromium (Playwright), real pages on a demo database, no YouTube key, AI off",
             f"- Result: {passed} passed, {len(res) - passed} failed",
             f"- Requests that left this computer: {', '.join(sorted(run.outside)) or 'none'}", "",
             "| Area | Check | Result | Detail | Screenshot |", "|---|---|---|---|---|"]
    for r in res:
        d = (r["detail"] or "").replace("|", "/")[:200]
        s = f"[png]({r['screenshot']})" if r.get("screenshot") else ""
        lines.append(f"| {r['area']} | {r['check']} | {r['result']} | {d} | {s} |")
    lines += ["", "Not covered here (no such feature): user accounts, sessions, session expiry and cross-user",
              "access. The app has one owner; tester mode is a shared password for a look-only copy."]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return passed, len(res) - passed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--out", help="folder for the report (default data\\e2e\\<date-time>)")
    a = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("Playwright isn't installed: .venv\\Scripts\\python -m pip install -r requirements-dev.txt")
    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    out = Path(a.out) if a.out else REPO / "data" / "e2e" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=False)
    db = out / "e2e_demo.db"
    from backend.app.config import Settings
    personal = (REPO / Settings.model_fields["database_url"].default[len("sqlite:///"):]).resolve()
    if db.resolve() == personal:
        raise SystemExit("Refusing: that is your own database.")
    from backend.tests.demo_data import make_demo_db
    make_demo_db(db)
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True,
                                text=True).stdout.strip() or "unknown"
    except OSError:
        commit = "unknown"
    from backend.app.ui import NAV
    port = free_port()
    srv = start_server(db, port, out / "server.log")
    run = Run(out, f"http://127.0.0.1:{port}")
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=not a.headed)
            except Exception as exc:
                raise SystemExit("Chromium for Playwright isn't installed. Run: .venv\\Scripts\\python -m playwright "
                                 f"install chromium\n({str(exc).splitlines()[0]})")
            steps = [("pages", lambda: check_pages(run, browser, NAV)),
                     ("button contrast", lambda: check_button_contrast(run, browser, NAV)),
                     ("navigation", lambda: check_menu_navigation(run, browser)),
                     ("detail pages", lambda: check_detail_pages(run, browser)),
                     ("filters", lambda: check_filters(run, browser, db)),
                     ("groups", lambda: check_groups(run, browser, db)),
                     ("assistant", lambda: check_assistant(run, browser)),
                     ("research journeys", lambda: check_research_journeys(run, browser)),
                     ("research feedback", lambda: check_research_feedback(run, browser, db)),
                     ("keyword suggestions", lambda: check_keyword_suggestions(run, browser, db)),
                     ("explore niches", lambda: check_niche_radar(run, browser, db)),
                     ("niche tables", lambda: check_niche_tables(run, browser, db)),
                     ("niche ideas", lambda: check_niche_ideas(run, browser, db)),
                     ("niche refresh", lambda: check_niche_refresh(run, browser, db)),
                     ("niche consistency", lambda: check_niche_consistency(run, browser, db)),
                     ("niche research", lambda: check_niche_research(run, browser, db)),
                     ("saving", lambda: check_saved_and_double_submit(run, browser, db)),
                     ("phase 4", lambda: check_phase4(run, browser, db)),
                     ("tester mode", lambda: check_tester_mode(run, browser, db, out))]
            for name, step in steps:
                try:
                    step()
                except Exception as exc:  # one broken step must not hide the others
                    run.record(name, "step ran to the end", False, f"{type(exc).__name__}: {exc}".splitlines()[0])
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
    run.record("Privacy", "no request left this computer", not run.outside, ", ".join(sorted(run.outside)))
    passed, failed = write_report(run, out, started, commit)
    print(f"\n{passed} passed, {failed} failed. Report: {out / 'report.md'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
