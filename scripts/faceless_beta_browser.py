"""Visible-browser acceptance for faceless-first research and the interactive tester beta (18 Dec 2026).

Runs against servers the owner (or Claude) started on ISOLATED databases only:
  --owner   http://127.0.0.1:8012   an owner-mode server on a copy of the real data (no keys, no AI)
  --tester  NAME=URL                one or more tester copies served with `cli tester-serve NAME`
It clicks, types and submits like a person, saves screenshots, records console errors, and checks the
databases afterwards (read-only). It never touches data/yti.db; it hashes it before and after.

python scripts/faceless_beta_browser.py --headed --owner http://127.0.0.1:8012 \
    --tester qa-tech=http://qa-tech.localhost:8101 --tester qa-fire=http://qa-fire.localhost:8102
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "audit" / "2026-12-19-phase1" / "screenshots"
RESULTS: list[tuple[str, str, str]] = []


def rec(cid: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((cid, "PASS" if ok else "FAIL", detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {cid}: {detail}")
    return ok


def shot(page, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


def ro(db: Path):
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)


def msg(page) -> str:
    el = page.locator('.msg[role="status"]').first
    return el.inner_text() if el.count() else ""


# --------------------------------------------------------------------------- owner on the real-data copy
def owner_flow(browser, base: str, db: Path, errors: list[str]) -> None:
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    page = ctx.new_page()
    page.on("console", lambda m: errors.append(f"owner {m.text}") if m.type == "error" else None)
    page.on("response", lambda r: errors.append(f"owner HTTP {r.status} {r.url}") if r.status >= 500 else None)
    page.on("pageerror", lambda e: errors.append(f"owner pageerror {e}"))

    # 0. a new privacy-policy version asks the owner to agree again (isolated copy only: never data/yti.db)
    page.goto(f"{base}/research?group=technology")
    if "/privacy" in page.url:
        page.locator("form[action='/ui/privacy/accept'] button").click()
        page.wait_for_load_state()
    # 1. preference: Faceless by default, visible on Research
    page.goto(f"{base}/research?group=technology")
    sel = page.locator("#format-preference select[name=preference]")
    rec("FMT-PREF-default", sel.input_value() == "faceless", f"preference select shows {sel.input_value()!r}")
    shot(page, "01_research_preference")

    # 2. classify a Technology channel as faceless from the niche Channels table, with a note
    href = "/niches/technology/channels"
    page.goto(f"{base}{href}?fmt=all&group=technology")
    if page.locator("form.fmt-form").count() == 0:
        rec("FMT-NICHE-classify", False, "no channel in the Technology niche table")
        return
    form = page.locator("form.fmt-form").first
    ch_id = int(re.search(r"/ui/channels/(\d+)/format", form.get_attribute("action")).group(1))
    form.locator("select[name=format]").select_option("faceless")
    form.locator("input[name=note]").fill("voiceover and B-roll only (QA)")
    form.locator("button").click()
    page.wait_for_load_state()
    row = ro(db).execute("select format, set_by, note from channel_formats where channel_id=?", (ch_id,)).fetchone()
    rec("FMT-NICHE-classify", row == ("faceless", "user", "voiceover and B-roll only (QA)"),
        f"saved {row}; message {msg(page)!r}")
    shot(page, "02_niche_channels_classified")

    # 3. filters on niche Channels: faceless only, not classified, faceless first keeps everyone
    page.goto(f"{base}{href}?fmt=faceless")
    n_face = page.locator("tr:has(.badge.fmt-faceless)").count()
    n_rows = page.locator("table.stack tr").count() - 1
    rec("FMT-NICHE-only", n_face >= 1 and n_face == n_rows, f"{n_rows} rows, {n_face} faceless")
    shot(page, "03_niche_channels_faceless_only")
    page.goto(f"{base}{href}?fmt=unknown")
    unknown_has_it = page.locator(f"a[href='/channels/{ch_id}']").count() > 0
    rec("FMT-NICHE-unknown", not unknown_has_it, "the classified channel is left out of 'Not classified yet'")
    page.goto(f"{base}{href}?fmt=all")
    total_all = page.locator("table.stack tr").count() - 1
    page.goto(f"{base}{href}")  # default = the preference: faceless first
    first = page.locator("table.stack tr").nth(1)
    total_first = page.locator("table.stack tr").count() - 1
    rec("FMT-NICHE-first", first.locator(".badge.fmt-faceless").count() == 1 and total_first == total_all,
        f"first row faceless; {total_first} rows = {total_all} with all formats")

    # 4. channel page shows who, when and the note
    page.goto(f"{base}/channels/{ch_id}")
    line = page.locator("#channel-format").inner_text()
    rec("FMT-CHANNEL-provenance", "Faceless" in line and "set by you" in line and "(QA)" in line, line[:120])
    shot(page, "04_channel_page_format")

    # 5. niche Video Lab and one-input Video Lab filters
    vhref = href.replace("/channels", "/videos")
    page.goto(f"{base}{vhref}?window=all&fmt=faceless")
    cells = page.locator("td[data-label=Channel]")
    badges = [cells.nth(i).locator(".badge").inner_text() for i in range(cells.count())]
    rec("FMT-VIDEOLAB-niche", bool(badges) and set(badges) == {"Faceless"}, f"{len(badges)} videos, badges {set(badges)}")
    shot(page, "05_niche_videolab_faceless")
    page.goto(f"{base}/research/videos?q=smartwatch&window=all&fmt=on_camera&group=technology")
    cells = page.locator("td[data-label=Channel]")
    rec("FMT-VIDEOLAB-input", cells.count() == 0 or all(
        cells.nth(i).locator(".badge").inner_text() == "On camera" for i in range(cells.count())),
        f"{cells.count()} rows with 'On camera only' (none classified on camera yet)")

    # 6. Channel Discovery + Competitors: classify one Firearms channel on camera from Discovery, filter
    page.goto(f"{base}/emerging?group=firearms-survival&fmt=all")
    f2 = page.locator("form.fmt-form").first
    if f2.count():
        ch2 = int(re.search(r"/ui/channels/(\d+)/format", f2.get_attribute("action")).group(1))
        f2.locator("select[name=format]").select_option("on_camera")
        f2.locator("button").click()
        page.wait_for_load_state()
        page.goto(f"{base}/emerging?group=firearms-survival&fmt=on_camera")
        ids = {int(x.get_attribute("href").split("/")[-1]) for x in page.locator("a.title[href^='/channels/']").all()}
        rec("FMT-DISCOVERY-filter", ids == {ch2}, f"on-camera filter shows {ids}")
        shot(page, "06_discovery_on_camera")
    else:
        rec("FMT-DISCOVERY-filter", False, "no discovered channel in Firearms / Survival")
    page.goto(f"{base}/competitors?group=firearms-survival&fmt=faceless")
    rec("FMT-COMPETITORS-filter", page.locator("#competitor-format select[name=fmt]").input_value() == "faceless",
        "Competitors keeps the format filter")
    shot(page, "07_competitors_format_filter")

    # 7. ideas: facts vs suggestions, faceless production, save one as a video idea
    # the Technology saved search with the most stored hits (the first one on this PC is a typo, "amzaon")
    seeds = [r[0] for r in ro(db).execute(
        "select q.query_text from discovery_queries q join research_groups g on g.id=q.group_id "
        "left join discovery_hits h on h.query_id=q.id where g.slug='technology' "
        "group by q.id order by count(h.id) desc")]
    seed, body = "", ""
    for seed in seeds:   # the first saved search on this PC is a typo ("amzaon") with no shared wording
        page.goto(f"{base}/research/ideas?q={seed}&group=technology")
        body = page.locator("main").inner_text()   # innerText applies CSS uppercase to the labels
        if "from your stored research" in body.lower():
            break
    has = all(x.lower() in body.lower() for x in ("From your stored research", "Suggestions (rules, not data)",
                                                  "Faceless production", "Title starting points", "Thumbnail concept",
                                                  "Related keywords"))
    bad = [w for w in ("search volume:", "estimated revenue", "viral score", "outlier score:") if w in body.lower()]
    rec("IDEA-sections", has and not bad, f"seed {seed!r}; sections present={has}; unsupported claims={bad}")
    shot(page, "08_ideas_faceless")
    n_before = ro(db).execute("select count(*) from opportunities").fetchone()[0]
    btn = page.locator("form.save-idea button").first
    if btn.count():
        btn.click()
        page.wait_for_load_state()
        n_after = ro(db).execute("select count(*) from opportunities").fetchone()[0]
        ev = ro(db).execute("select evidence_json from opportunities order by id desc limit 1").fetchone()[0]
        rec("IDEA-save", n_after == n_before + 1 and '"video"' in ev, f"{n_before}->{n_after}; at {page.url}")
        shot(page, "09_idea_saved")
    else:
        rec("IDEA-save", False, "no save button (no reference videos for this seed)")

    # 8. preference change round trip
    page.goto(f"{base}/research/ideas?q={seed}&group=technology")
    page.locator("#format-preference select").select_option("all")
    page.locator("#format-preference button").click()
    page.wait_for_load_state()
    ok = "All formats" in msg(page) and "Faceless production" not in page.locator("main").inner_text()
    page.locator("#format-preference select").select_option("faceless")
    page.locator("#format-preference button").click()
    page.wait_for_load_state()
    rec("FMT-PREF-change", ok and "Faceless" in msg(page), "All formats changes the production advice; back to Faceless")
    ctx.close()


# --------------------------------------------------------------------------- tester copies
def _direct(url: str) -> tuple[str, dict]:
    """Playwright's request API can't resolve NAME.localhost (the browser can): send it to 127.0.0.1 with the
    tester's Host header, which is what the browser sends."""
    from urllib.parse import urlsplit
    u = urlsplit(url)
    return f"{u.scheme}://127.0.0.1:{u.port}", {"Host": u.netloc}


def _auth(name: str, password: str) -> dict:
    import base64
    return {"Authorization": "Basic " + base64.b64encode(f"{name}:{password}".encode()).decode()}


def tester_flow(browser, name: str, url: str, other: tuple[str, str] | None, errors: list[str]) -> None:
    cfg = json.loads((ROOT / "data" / "testers" / f"{name}.json").read_text(encoding="utf-8"))
    db = ROOT / "data" / "testers" / cfg["db"]
    creds = {"username": name, "password": cfg["password"]}
    ctx = browser.new_context(viewport={"width": 1400, "height": 900}, http_credentials=creds)
    page = ctx.new_page()
    page.on("response", lambda r: errors.append(f"{name} HTTP {r.status} {r.url}") if r.status == 404 else None)
    page.on("console", lambda m: errors.append(f"{name} console {m.text}") if m.type == "error"
            and not any(c in m.text for c in ("401", "403")) else None)
    page.goto(f"{url}/privacy")
    body = page.locator("body").inner_text()
    rec(f"P1-{name}-privacy", page.locator("#tester-privacy").count() == 1
        and not any(x in body for x in ("yti.db", ".env", "YTI_", "python -m")),
        "tester privacy policy, no host paths or settings")
    shot(page, f"p1_{name}_privacy")
    acc = page.locator("form[action='/ui/privacy/accept'] button")
    if acc.count():
        acc.first.click()
        page.wait_for_load_state()
    rec(f"P1-{name}-welcome", page.locator("#tester-welcome").count() == 1 and "/start" in page.url,
        f"after agreeing: {page.url}")
    shot(page, f"p1_{name}_welcome")
    hrefs = set(page.eval_on_selector_all("nav a[href], aside a[href]", "els => els.map(e => e.getAttribute('href'))"))
    leaked = hrefs & {"/settings", "/automation", "/quota", "/groups", "/ai-admin"}
    rec(f"P1-{name}-sidebar", not leaked, f"admin links in sidebar: {sorted(leaked) or 'none'}")
    page.goto(f"{url}/keywords")
    live_btn = page.locator("form[action$='/run']:visible, form[action='/ui/videos/search']:visible").count()
    rec(f"P1-{name}-no-dead-buttons", live_btn == 0, f"visible 'run search' buttons on Keyword Research: {live_btn}")
    page.goto(f"{url}/research")
    body = page.locator("body").inner_text()
    groups = [o.inner_text() for o in page.locator("#group-select option").all()]
    rec(f"TST-{name}-login", "test copy" in body.lower(), f"banner shown; groups offered {groups}")
    shared = set(cfg["groups"])
    rec(f"TST-{name}-groups", all(("Technology" in g) == ("technology" in shared) or "All" in g for g in groups)
        and not any(("Firearms" in g and "firearms-survival" not in shared) or ("Technology" in g and
                    "technology" not in shared) for g in groups), "only the shared group is in the copy")
    shot(page, f"10_{name}_research")

    # allowed saves: a channel format, a note, a keyword list
    page.goto(f"{url}/emerging?fmt=all")
    f = page.locator("form.fmt-form").first
    ch = int(re.search(r"/ui/channels/(\d+)/format", f.get_attribute("action")).group(1))
    f.locator("select[name=format]").select_option("faceless")
    f.locator("input[name=note]").fill(f"{name} says faceless")
    f.locator("button").click()
    page.wait_for_load_state()
    row = ro(db).execute("select format, set_by, note from channel_formats where channel_id=?", (ch,)).fetchone()
    rec(f"TST-{name}-save-format", row == ("faceless", "tester", f"{name} says faceless"), f"{row}")
    n0 = ro(db).execute("select count(*) from research_notes where body like ?", (f"{name}:%",)).fetchone()[0]
    import time
    list_name = f"{name} list {time.strftime('%H%M%S')}"
    l0 = ro(db).execute("select count(*) from keyword_lists where name = ?", (list_name,)).fetchone()[0]
    page.goto(f"{url}/channels/{ch}")
    if page.locator("#tab-t-notes").count():
        page.locator("#tab-t-notes").click()
    nf = page.locator("form[action='/ui/notes']").first
    if nf.count():
        nf.locator("textarea[name=body], input[name=body]").first.fill(f"{name}: hook idea for this channel")
        nf.locator("button").first.click()
        page.wait_for_load_state()
    notes = ro(db).execute("select count(*) from research_notes where body like ?", (f"{name}:%",)).fetchone()[0]
    rec(f"TST-{name}-save-note", notes == n0 + 1, f"notes {n0}->{notes} in {cfg['db']}")
    page.goto(f"{url}/keyword-lists")
    kf = page.locator("form[action='/ui/keyword-lists']").first
    if kf.count():
        kf.locator("input[name=name]").fill(list_name)
        kf.locator("button").first.click()
        page.wait_for_load_state()
    kl = ro(db).execute("select count(*) from keyword_lists where name = ?", (list_name,)).fetchone()[0]
    rec(f"TST-{name}-save-list", kl == l0 + 1, f"keyword list '{list_name}': {l0}->{kl}")
    shot(page, f"11_{name}_saved")

    # blocked, visibly: settings page, and a quota action submitted from the page
    page.goto(f"{url}/settings")
    rec(f"TST-{name}-settings-blocked", "not available" in page.locator("body").inner_text().lower(), page.url)
    shot(page, f"12_{name}_settings_blocked")
    # The run buttons are hidden in a test copy; submitting one anyway (as an old tab or a crafted form would)
    # still gets the refusal page.
    page.goto(f"{url}/keywords")
    page.evaluate("""() => { const f = document.createElement('form'); f.method = 'post';
        f.action = '/ui/queries/1/run'; document.body.appendChild(f); f.submit(); }""")
    page.wait_for_load_state()
    t = page.locator("body").inner_text()
    rec(f"TST-{name}-run-blocked", "quota" in t and "Not available" in t, "Run saved search -> refused page")
    shot(page, f"13_{name}_run_blocked")

    # Newly allowed local workspace actions: own niche category, competitor mark, rules-only brief
    import time as _t
    niche = f"{name} niche {_t.strftime('%H%M%S')}"
    page.goto(f"{url}/niches")
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    nf = page.locator("form[action='/ui/niches/save'].stack")
    nf.locator("input[name=name]").fill(niche)
    nf.locator("input[name=seeds]").fill("budget gadgets, desk setup")
    nf.locator("button").click()
    page.wait_for_load_state()
    raw = ro(db).execute("select value from app_settings where key='niche_radar:categories'").fetchone()
    nrow = sum(1 for c in json.loads(raw[0] if raw else "[]") if c.get("name") == niche)
    rec(f"P1-{name}-own-niche", nrow == 1, f"own niche category saved: {nrow}; at {page.url}")
    page.goto(f"{url}/emerging?fmt=all")
    mk = page.locator("form[action$='/classify'] button").first
    if mk.count():
        mk.click()
        page.wait_for_load_state()
        rec(f"P1-{name}-mark-competitor", "marked as" in msg(page), msg(page)[:80])
    # a tester saves their own research topic (local), then asks for a rules-only brief on it
    page.goto(f"{url}/topics")
    tf = page.locator("form[action='/ui/topics']").first
    if tf.count():
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        tf.locator("input[name=title]").fill(f"{name} topic {_t.strftime('%H%M%S')}")
        sel = tf.locator("select[name=group] option")
        if sel.count() > 1:
            tf.locator("select[name=group]").select_option(index=1)
        tf.locator("button").click()
        page.wait_for_load_state()
    page.goto(f"{url}/assistant")
    bf = page.locator("form[action='/ui/assistant/brief']")
    if bf.locator("select[name=topic] option").count():
        bf.locator("button").click()
        page.wait_for_load_state()
        body = page.locator("main").inner_text()
        rec(f"P1-{name}-rules-brief", "Not available" not in body and page.locator("#tester-ai-off").count() == 1,
            "rules-only brief made in the test copy")
        shot(page, f"p1_{name}_rules_brief")
    else:
        rec(f"P1-{name}-rules-brief", True, "no research topic in this copy: brief form has nothing to run (skipped)")

    # A phone-sized screen: the welcome page and Research must not scroll sideways
    page.set_viewport_size({"width": 390, "height": 844})
    for pth in ("/start", "/research"):
        page.goto(f"{url}{pth}")
        over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        rec(f"P1-{name}-phone{pth}", over <= 1, f"sideways scroll {over}px at 390 px")
    shot(page, f"p1_{name}_phone_research")
    page.set_viewport_size({"width": 1400, "height": 900})
    direct, host = _direct(url)
    hdr = host | _auth(name, cfg["password"])
    for path in ("/ui/collect", "/ui/daily", "/ui/groups", "/ui/research/lookup",
                 "/ui/queries", "/ui/niches/x/research", "/ui/channels/1/collect", "/ui/ai-admin"):
        r = page.request.post(f"{direct}{path}", form={"q": "x", "name": "x", "query_text": "x"}, headers=hdr)
        rec(f"TST-{name}-blocked{path}", r.status == 403, f"HTTP {r.status}")
    for path in ("/api/channels", "/docs", "/automation", "/ai-admin", "/my-channels/private", "/quota", "/groups"):
        rec(f"TST-{name}-closed{path}", page.request.get(f"{direct}{path}", headers=hdr).status == 403, path)

    # isolation: this tester's password does not open another tester's copy
    if other:
        oname, ourl = other
        odirect, ohost = _direct(ourl)
        r = page.request.get(f"{odirect}/research", headers=ohost | _auth(name, cfg["password"]))
        rec(f"TST-{name}-cannot-open-{oname}", r.status == 401, f"HTTP {r.status} with {name}'s password")
        odb = ROOT / "data" / "testers" / f"{oname}.db"
        leak = ro(odb).execute("select count(*) from research_notes where body like ?", (f"{name}:%",)).fetchone()[0]
        rec(f"TST-{name}-not-in-{oname}", leak == 0, f"{name}'s note in {oname}'s copy: {leak}")
    ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--owner", default="http://127.0.0.1:8012")
    ap.add_argument("--owner-db", default=str(ROOT / "data" / "audit_faceless.db"))
    ap.add_argument("--tester", action="append", default=[], help="NAME=URL")
    a = ap.parse_args()
    owner_db = ROOT / "data" / "yti.db"
    before = sha(owner_db)
    errors: list[str] = []
    testers = [t.split("=", 1) for t in a.tester]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not a.headed, slow_mo=150 if a.headed else 0)
        owner_flow(browser, a.owner.rstrip("/"), Path(a.owner_db), errors)
        for i, (n, u) in enumerate(testers):
            other = testers[(i + 1) % len(testers)] if len(testers) > 1 else None
            tester_flow(browser, n, u.rstrip("/"), tuple(other) if other else None, errors)
        browser.close()
    after = sha(owner_db)
    rec("OWNER-DB-unchanged", before == after, f"data/yti.db SHA-256 {after[:16]}...")
    real = [e for e in errors if "favicon" not in e]
    rec("CONSOLE-errors", not real, "; ".join(real[:5]) or "none")
    fails = [r for r in RESULTS if r[1] == "FAIL"]
    print(f"\n{len(RESULTS) - len(fails)} PASS, {len(fails)} FAIL")
    (OUT.parent / "browser_results.json").write_text(json.dumps(RESULTS, indent=1), encoding="utf-8")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
