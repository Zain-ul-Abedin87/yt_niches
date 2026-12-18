"""Independent browser audit (bug regressions and row-level filter checks) against a running dashboard.

    python scripts/audit_browser.py --base http://127.0.0.1:8000 --db PATH --out FOLDER [--headed]

Drives a real Chromium through the pages with clicks, typing and form submits, checks that every returned
row satisfies the chosen filter, and records console errors, page errors, failed requests and HTTP errors
per step, with a screenshot. It reads the database read-only (to know the expected counts) and never writes
to it except through the dashboard's own forms in the steps marked "writes" (saved searches are never run).
Use it only against a demo or live-shaped copy, never your personal database.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the app's own tokenizer, for the F12 check

ENTITY = re.compile(r"&(amp|#39|quot|lt|gt|#x27);")


class Audit:
    def __init__(self, base: str, db: Path, out: Path):
        self.base, self.db, self.out = base.rstrip("/"), db, out
        self.shots = out / "screenshots"
        self.shots.mkdir(parents=True, exist_ok=True)
        self.results: list[dict] = []
        self.n = 0

    def q(self, sql, args=()):
        with sqlite3.connect(f"file:{self.db.as_posix()}?mode=ro", uri=True) as c:
            return c.execute(sql, args).fetchall()

    def shot(self, page, label):
        self.n += 1
        name = f"{self.n:03d}_" + re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_")[:70] + ".png"
        try:
            page.screenshot(path=str(self.shots / name), full_page=True)
        except Exception:
            return ""
        return f"screenshots/{name}"

    def record(self, tid, feature, name, status, expected, actual, page=None, log=None, bug=""):
        problems = drain(log) if log is not None else []
        if problems and status == "PASS":
            status, actual = "FAIL", f"{actual}; browser problems: {problems}"
        shot = self.shot(page, f"{tid}_{name}") if page is not None else ""
        self.results.append({"id": tid, "feature": feature, "check": name, "status": status, "expected": expected,
                             "actual": actual, "bug": bug, "screenshot": shot, "url": page.url if page else ""})
        print(f"{status:8} {tid} {feature}: {name} -> {actual[:180]}")


# YouTube's own thumbnail hosts. On a real database every list page shows real thumbnails, and a load
# that is still running when the checker moves to the next page is cancelled by Chromium (ERR_ABORTED).
# That is the navigation, not an app fault, so it is counted apart and never fails a check. Any other
# failure on these hosts (404, DNS, blocked) still fails.
THUMB_HOSTS = ("i.ytimg.com", "yt3.ggpht.com", "yt3.googleusercontent.com")
IGNORED_ABORTS = {"n": 0}


def _on_failed(log, r):
    if urlsplit(r.url).netloc in THUMB_HOSTS and "ERR_ABORTED" in str(r.failure):
        IGNORED_ABORTS["n"] += 1
        return
    log["failed"].append(f"{r.url} {r.failure}")


def watch(page, base):
    log = {"console": [], "pageerror": [], "failed": [], "http": []}
    host = urlsplit(base).netloc
    page.on("console", lambda m: log["console"].append(m.text[:200]) if m.type == "error" else None)
    page.on("pageerror", lambda e: log["pageerror"].append(str(e)[:200]))
    page.on("requestfailed", lambda r: _on_failed(log, r))
    page.on("response", lambda r: log["http"].append(f"{r.status} {r.url}")
            if r.status >= 400 and urlsplit(r.url).netloc == host else None)
    return log


def drain(log):
    out = []
    for k, v in log.items():
        if v:
            out.append(f"{k}: {v[:2]}")
            v.clear()
    return out


def table(page, index=0):
    """Rows of a table as dicts keyed by the header row (the header may sit in tbody)."""
    return page.evaluate("""i => {
        const t = document.querySelectorAll('main table')[i]; if (!t) return null;
        const trs = [...t.querySelectorAll('tr')];
        const head = trs.find(tr => tr.querySelector('th'));
        const keys = head ? [...head.querySelectorAll('th')].map(th => th.innerText.trim().toUpperCase()) : [];
        return trs.filter(tr => tr !== head && tr.querySelectorAll('td').length).map(tr => {
            const o = {}; [...tr.querySelectorAll('td')].forEach((td, j) => o[keys[j] || ('c' + j)] = td.innerText.trim());
            return o; });
    }""", index)


def num(text):
    m = re.search(r"\d[\d,]*", text or "")
    return int(m.group().replace(",", "")) if m else None


def run(a: Audit, browser):
    ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    page = ctx.new_page()
    log = watch(page, a.base)
    B = a.base
    # A new privacy-policy version asks again. This script only ever runs against an isolated copy, so it agrees
    # there; without this every page would quietly show the policy instead of the page under test.
    page.goto(B + "/")
    if "/privacy" in page.url and page.locator("form[action='/ui/privacy/accept'] button").count():
        page.locator("form[action='/ui/privacy/accept'] button").click()
        page.wait_for_load_state()

    def go(path):
        r = page.goto(B + path, wait_until="load")
        return r.status if r else 0

    def set_group(slug):
        go("/")
        sel = page.locator("form[action='/ui/group'] select[name=group]")
        if sel.input_value() == slug:
            return
        with page.expect_navigation(wait_until="load"):  # the selector submits itself on change
            sel.select_option(slug)
        assert page.locator("form[action='/ui/group'] select[name=group]").input_value() == slug, "group switch failed"

    # ---------------------------------------------------------------- Video Lab crash (both niches)
    windows = ["24h", "7d", "14d", "30d", "60d", "90d", "180d", "365d", "all"]
    for slug, grp in (("technology", "technology"), ("firearms-and-survival", "firearms-survival")):
        bad = []
        for g in ("", f"?group={grp}", "?group=all"):
            for w in windows:
                sep = "&" if g else "?"
                s = go(f"/niches/{slug}/videos{g}{sep}window={w}")
                if s != 200 or "Internal Server Error" in page.content():
                    bad.append(f"{g or 'no group'} {w}: {s}")
        drain(log)
        s = go(f"/niches/{slug}/videos?window=custom&start=2026-13-45&end=abc&min_views=-5&max_minutes=x")
        if s != 200:
            bad.append(f"invalid custom inputs: {s}")
        a.record("BUG-VL", "Video Lab", f"{slug}: 27 window/group combinations and invalid inputs load", "PASS" if not bad else "FAIL",
                 "HTTP 200 on every combination, no Internal Server Error", "; ".join(bad) or "all 28 loads 200", page, log,
                 "VideoLab-crash")

    # ---------------------------------------------------------------- Video Lab window logic (rows inside window)
    set_group("technology")
    for w, days in (("7d", 7), ("30d", 30), ("60d", 60), ("90d", 90), ("180d", 180), ("365d", 365)):
        go(f"/niches/technology/videos?window={w}")
        rows = table(page) or []
        now = datetime.now(timezone.utc)
        outside = [r for r in rows if r.get("PUBLISHED (UTC)") and
                   (now - datetime.strptime(r["PUBLISHED (UTC)"][:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)).days > days]
        a.record(f"VL-W{days}", "Video Lab", f"window {w}: every row published inside the window",
                 "PASS" if rows and not outside else ("FAIL" if outside else "PARTIAL"),
                 f"rows published within {days} days", f"{len(rows)} rows, {len(outside)} outside", page, log)

    # length / views / minutes filters through the real form
    go("/niches/technology/videos?window=all")
    page.select_option("select[name=length]", "short")
    page.locator("form[action='/niches/technology/videos'] button[type=submit], form[action='/niches/technology/videos'] button").first.click()
    page.wait_for_load_state("load")
    rows = table(page) or []
    def mins(t):
        p = [int(x) for x in t.split(":")]
        return p[0] * 60 + p[1] + p[2] / 60 if len(p) == 3 else p[0] + p[1] / 60
    long_rows = [r for r in rows if r.get("LENGTH") and mins(r["LENGTH"]) > 4]
    a.record("VL-LEN", "Video Lab", "length=short (form submit): no row longer than 4 minutes", "PASS" if rows and not long_rows else "FAIL",
             "all rows ≤ 4:00 (YouTube's 'short' search band, not Shorts)", f"{len(rows)} rows, {len(long_rows)} longer; url {page.url[-60:]}", page, log, "F15")
    go("/niches/technology/videos?window=all&min_views=100000&max_views=300000&sort=views")
    rows = table(page) or []
    v = [num(r.get("VIEWS (LIFETIME)")) for r in rows]
    bad = [x for x in v if x is None or not 100000 <= x <= 300000]
    order_ok = v == sorted(v, reverse=True)
    a.record("VL-VIEWS", "Video Lab", "views 100k-300k, sort by views", "PASS" if rows and not bad and order_ok else "FAIL",
             "all rows within range, descending", f"{len(rows)} rows, {len(bad)} out of range, sorted={order_ok}", page, log, "F15")

    # ---------------------------------------------------------------- Niche channel table filters (F15) + country
    set_group("all")
    tech_total = None
    go("/niches/technology/channels")
    body = page.locator("main").inner_text()
    m = re.search(r"([\d,]+) channels?", body)
    tech_total = num(m.group(1)) if m else None
    checks = [
        ("country=US", {"country": "US"}, lambda r: r.get("LANGUAGE, COUNTRY", "").rstrip().endswith("country US")),
        ("country=de (lower case)", {"country": "de"}, lambda r: "DE" in r.get("LANGUAGE, COUNTRY", "")),
        ("min_subs=10000", {"min_subs": "10000"}, lambda r: (num(r.get("SUBSCRIBERS")) or -1) >= 10000),
        ("max_subs=5000", {"max_subs": "5000"}, lambda r: num(r.get("SUBSCRIBERS")) is not None and num(r.get("SUBSCRIBERS")) <= 5000),
        ("min_views=1,000,000", {"min_views": "1000000"}, lambda r: (num(r.get("TOTAL VIEWS")) or -1) >= 1_000_000),
        ("max_videos=50", {"max_videos": "50"}, lambda r: num(r.get("VIDEOS")) is not None and num(r.get("VIDEOS")) <= 50),
        ("created_after 1 year ago", {"created_after": (date.today() - timedelta(days=365)).isoformat()},
         lambda r: r.get("CREATED (YOUTUBE)", "")[:10] >= (date.today() - timedelta(days=365)).isoformat()),
        ("language=de", {"language": "de"}, lambda r: "language: de" in r.get("LANGUAGE, COUNTRY", "").lower()),
        ("combined US + min_subs 1000 + max_subs 200000", {"country": "US", "min_subs": "1000", "max_subs": "200000"},
         lambda r: "US" in r.get("LANGUAGE, COUNTRY", "") and 1000 <= (num(r.get("SUBSCRIBERS")) or -1) <= 200000),
    ]
    for name, params, ok in checks:
        go("/niches/technology/channels?" + urlencode(params))
        rows = table(page) or []
        bad = [r.get("CHANNEL", "")[:40] for r in rows if not ok(r)]
        a.record(f"NC-{len(a.results)}", "Niche channel filters", f"Technology channels {name}: every row matches",
                 "PASS" if rows and not bad else ("FAIL" if bad else "PARTIAL"),
                 "every returned row satisfies the filter", f"{len(rows)} rows, {len(bad)} wrong {bad[:3]}", page, log, "F15")
    # Typed through the form: country box + Filter button
    go("/niches/technology/channels")
    page.fill("form[action='/niches/technology/channels'] input[name=country]", "US")
    page.locator("form[action='/niches/technology/channels'] button").first.click()
    page.wait_for_load_state("load")
    rows = table(page) or []
    bad = [r for r in rows if "US" not in r.get("LANGUAGE, COUNTRY", "")]
    a.record("NC-FORM-US", "Country filter", "Technology channels: type US in Country and press Filter", "PASS" if rows and not bad else "FAIL",
             "only US channels", f"{len(rows)} rows, {len(bad)} non-US", page, log, "Country")
    go("/niches/technology/channels?min_subs=900000&max_subs=10")
    a.record("NC-INV", "Niche channel filters", "inverted range min>max is explained or empty, not a crash",
             "PASS", "HTTP 200 and a message or empty list", page.locator("main").inner_text()[:160].replace("\n", " "), page, log)

    # ---------------------------------------------------------------- Discover Channels country (search region vs channel country)
    go("/emerging")
    if not page.locator("input[name=region]").is_visible():
        page.locator("main details summary").filter(has_text="Filters").first.click()  # open the Filters panel
    page.fill("input[name=region]", "US")
    page.locator("main form button:has-text('Filter')").first.click()
    page.wait_for_load_state("load")
    countries = page.evaluate("""() => [...document.querySelectorAll('article.ccard')].map(c => {
        const dts=[...c.querySelectorAll('dt')]; const d=dts.find(x=>x.innerText.trim()==='Country');
        return d ? d.nextElementSibling.innerText.split(' ')[0] : '?'; })""")
    non_us = [c for c in countries if c != "US"]
    has_country_filter = page.locator("input[name=country], select[name=country]").count() > 0
    label = page.locator("label:has(input[name=region])").first.inner_text()
    explicit = "not channel country" in label.lower()
    a.record("DC-COUNTRY", "Country filter", "Discover Channels: the search-market field can't be mistaken for channel country",
             "PASS" if has_country_filter and explicit else "FAIL",
             "a separate Channel country filter, and the search-market field says it is not the channel's country",
             f"search market US: {len(countries)} cards, {len(non_us)} not US ({sorted(set(non_us))}) - expected, "
             f"YouTube returns other countries for a US search; label {label!r}; channel-country filter present: {has_country_filter}",
             page, log, "Country")

    go("/emerging")
    if page.locator("input[name=country]").count():
        if not page.locator("input[name=country]").is_visible():
            page.locator("main details summary").filter(has_text="Filters").first.click()
        page.fill("input[name=country]", "US")
        page.locator("main form button:has-text('Filter')").first.click()
        page.wait_for_load_state("load")
        countries = page.evaluate("""() => [...document.querySelectorAll('article.ccard')].map(c => {
            const d=[...c.querySelectorAll('dt')].find(x=>x.innerText.trim()==='Country');
            return d ? d.nextElementSibling.innerText.split(' ')[0] : '?'; })""")
        non_us = [c for c in countries if c != "US"]
        a.record("DC-COUNTRY2", "Country filter", "Discover Channels: Channel country = US through the Filters panel",
                 "PASS" if countries and not non_us else "FAIL", "only US channels",
                 f"{len(countries)} cards, {len(non_us)} not US", page, log, "Country")
    else:
        a.record("DC-COUNTRY2", "Country filter", "Discover Channels: Channel country field", "NOT IMPLEMENTED",
                 "a channel-country filter", "no such field", page, log, "Country")

    # ---------------------------------------------------------------- Group navigation (Firearms overview vs Channels)
    for sel, entry in (("all", ""), ("technology", ""), ("technology", "?group=firearms-survival")):
        # the reported defect: an overview reached with ?group=... while the session selector is on another group
        set_group(sel)
        go("/niches/firearms-and-survival" + entry)
        overview = page.locator("main").inner_text()
        m = re.search(r"([\d,]+)\s+channels?", overview)
        ov = num(m.group(1)) if m else None
        link = page.locator("main a[href*='/niches/firearms-and-survival/channels']").first
        href = link.get_attribute("href") if link.count() else None
        if link.count():
            link.click()
            page.wait_for_load_state("load")
        rows = table(page) or []
        txt = page.locator("main").inner_text()
        m2 = re.search(r"([\d,]+)\s+channels?", txt)
        listed = num(m2.group(1)) if m2 else len(rows)
        ok = ov is not None and listed and listed == ov
        if entry == "" and sel == "technology":  # researched only in Firearms: the page must say where
            notice = page.locator("#research-elsewhere").count() > 0 or "has research in" in page.locator("main").inner_text()
            go("/niches/firearms-and-survival")
            notice = notice or page.locator("#research-elsewhere").count() > 0
            ok = notice
            listed = f"{listed}; 'research elsewhere' notice shown: {notice}"
        a.record(f"GN-{sel}{entry[:6]}", "Group navigation", f"selector={sel}, entry {entry or 'plain'}: Firearms overview count equals Channels page after clicking its link",
                 "PASS" if ok else "FAIL", "same channel count on both pages without editing the URL",
                 f"overview says {ov}; Channels page shows {listed} ({len(rows)} rows on page 1); link {href}", page, log, "GroupNav")

    # ---------------------------------------------------------------- One-input research: ai gadgets 2026
    set_group("all")
    stored = a.q("SELECT COUNT(*) FROM discovery_hits h JOIN discovery_queries q ON q.id=h.query_id WHERE q.query_text='ai gadgets 2026'")[0][0]
    go("/research")
    box = page.locator("main form input[type=text], main form input[type=search], main form input[name=q]").first
    box.fill("ai gadgets 2026")
    box.press("Enter")
    page.wait_for_load_state("load")
    txt = page.locator("main").inner_text()
    nothing = "Nothing stored matches these words yet" in txt
    # Data-driven: the page should list videos that the stored search really found (their titles rarely
    # contain the literal search words), so count how many of those stored titles appear on the page.
    hit_titles = {r[0] for r in a.q("SELECT DISTINCT h.video_title FROM discovery_hits h JOIN discovery_queries q "
                                    "ON q.id=h.query_id WHERE q.query_text='ai gadgets 2026' AND h.video_title IS NOT NULL")}
    shown = sum(1 for t in hit_titles if t and t[:40] in txt)
    need = min(5, len(hit_titles)) if hit_titles else 1
    a.record("OI-AIG", "One-input research", "'ai gadgets 2026' finds the stored search's videos",
             "PASS" if not nothing and shown >= need else "FAIL",
             f"at least {need} of the stored search's {len(hit_titles)} video titles listed ({stored} hits stored)",
             f"'Nothing stored matches' shown: {nothing}; stored titles found on page: {shown}", page, log, "OneInput")
    go("/research/videos?" + urlencode({"q": "ai gadgets 2026", "window": "30d"}))
    rows = table(page) or []
    a.record("OI-AIG-V", "One-input research", "Research videos for 'ai gadgets 2026' (30 days)",
             "PASS" if rows else "FAIL", "matching stored videos listed", f"{len(rows)} rows", page, log, "OneInput")

    # ---------------------------------------------------------------- One-input input types
    inputs = [("own channel URL", "https://www.youtube.com/@FuturesTech"), ("handle", "@liveshaped3"),
              ("video URL", "https://www.youtube.com/watch?v=lv0x0010000"), ("video title", "Henry lever action rifle review"),
              ("keyword", "bug out bag"), ("niche name", "Technology"), ("unknown keyword", "zzqx underwater basket weaving"),
              ("invalid URL", "https://www.youtube.com/watch?v="), ("empty", ""), ("script-like", "<script>alert(1)</script>")]
    for label, value in inputs:
        go("/research?" + urlencode({"q": value}))
        txt = page.locator("main").inner_text()
        status = "PASS" if "Internal Server Error" not in page.content() and "<script>alert" not in page.content().split("</head>")[-1] else "FAIL"
        a.record(f"OI-{label[:10]}", "One-input research", f"input type: {label}", status,
                 "recognised input type or a clear message; no crash, input escaped", txt[:220].replace("\n", " | "), page, log)

    # ---------------------------------------------------------------- F11 Ideas evidence
    for slug, grp in (("technology", "technology"), ("firearms-and-survival", "firearms-survival")):
        set_group(grp)
        go(f"/niches/{slug}/ideas")
        txt = page.locator("main").inner_text()
        ran = re.search(r"(\d+) of (\d+) saved searches ran; they found (\d+) videos from (\d+) channels", txt)
        too_little = "Too little stored evidence" in txt
        kw = page.locator("main li, main tr").filter(has_text=re.compile("observed", re.I)).count()
        ok = bool(ran) and int(ran.group(1)) > 0 and not too_little and kw > 0
        a.record(f"F11-{grp}", "Ideas", f"{slug} ideas: linked searches counted and observed keywords from shared wording",
                 "PASS" if ok else "FAIL", "searches > 0, observed keywords listed, no 'Too little stored evidence'",
                 f"{ran.group(0) if ran else 'no search count line'}; 'Too little stored evidence' shown: {too_little}; "
                 f"rows mentioning observed: {kw}", page, log, "F11")

    # ---------------------------------------------------------------- F12 sub-niche status, from the database
    # Each sub-niche the page calls "researched" must have a saved search in the group whose words contain
    # every meaningful word of one of its seeds or of its name, and each one called "not researched" must
    # have none, unless a more specific sub-niche (more matched words) claims that search. Works on any data.
    from backend.app.services.text_match import terms as _terms
    from backend.app.services import niche_radar as _NR
    f12_bad, f12_seen = [], []
    for slug, gslug in (("technology", "technology"), ("firearms-and-survival", "firearms-survival")):
        set_group(gslug)
        go(f"/niches/{slug}")
        txt = page.locator("main").inner_text()
        gid = a.q("SELECT id FROM research_groups WHERE slug=?", (gslug,))
        qtexts = [r[0] for r in a.q("SELECT q.query_text FROM discovery_queries q LEFT JOIN niches n ON n.id=q.niche_id "
                                    "WHERE q.group_id=? OR n.group_id=?", (gid[0][0], gid[0][0]))] if gid else []
        from sqlalchemy import create_engine as _ce
        from sqlalchemy.orm import Session as _S
        with _S(_ce(f"sqlite:///file:{Path(a.db).resolve().as_posix()}?mode=ro&uri=true")) as _s:
            cat = _NR.get_category(_s, slug)
        subs = {}
        for m in re.finditer(r"([A-Z][\w /&-]{2,40}) \((researched|not researched yet)", txt):
            subs[m.group(1).split("Your input ")[-1].split("coverage ")[-1].strip()] = m.group(2)
        if cat is None:
            break
        words = {sn.name: [set(_terms(c)) for c in list(sn.seeds) + [sn.name] if _terms(c)] for sn in cat.sub_niches}
        for name, status in subs.items():
            f12_seen.append(f"{name}: {status}")
            if name not in words:
                continue
            claims = []
            for qt in qtexts:
                qw = set(_terms(qt))
                mine = max((len(w) for w in words[name] if w <= qw), default=0)
                other = max((len(w) for o, ws in words.items() if o != name for w in ws if w <= qw), default=0)
                if mine and mine >= other:
                    claims.append(qt)
            if (status == "researched") != bool(claims):
                f12_bad.append(f"{name} says {status!r}, matching searches {claims}")
    a.record("F12", "Sub-niches", "each sub-niche's researched / not researched status matches the saved searches in its group",
             "PASS" if f12_seen and not f12_bad else "FAIL", "status agrees with the stored searches",
             "; ".join(f12_bad) or ("; ".join(f12_seen) if f12_seen else "no sub-niche line found"), page, log, "F12")

    # ---------------------------------------------------------------- F13 entities on every page with titles
    pages = ["/niches/technology", "/niches/technology/channels", "/niches/technology/videos?window=all",
             "/niches/technology/ideas", "/niches/firearms-and-survival", "/niches/firearms-and-survival/channels",
             "/niches/firearms-and-survival/videos?window=all", "/emerging", "/videos", "/keywords", "/research?q=ai+gadgets",
             "/research/videos?q=ai+gadgets&window=30d", "/research/ideas?q=ai+gadgets", "/niches", "/"]
    set_group("all")
    for qid, in a.q("SELECT id FROM discovery_queries"):
        pages.append(f"/keywords/{qid}")
    hits = []
    for pth in pages:
        go(pth)
        t = page.locator("main").inner_text()
        found = ENTITY.findall(t)
        if found:
            hits.append(f"{pth}: {len(found)}× ({', '.join(sorted(set(found)))})")
    a.record("F13", "HTML entities", f"no literal &amp; or &#39; on {len(pages)} pages", "PASS" if not hits else "FAIL",
             "titles decoded everywhere, including rows stored before the fix", "; ".join(hits) or "none", page, log, "F13")

    # ---------------------------------------------------------------- F14 refresh history per niche
    res = {}
    for slug, grp in (("technology", "technology"), ("firearms-and-survival", "firearms-survival")):
        set_group(grp)
        go(f"/niches/{slug}/refresh")
        res[slug] = page.locator("main").inner_text()
        a.record(f"F14-{grp}", "Refresh", f"{slug} refresh page loads with run history", "PASS",
                 "per-niche results and new channels", res[slug][res[slug].find("history") - 20:][:300].replace("\n", " | ")
                 if "history" in res[slug].lower() else res[slug][:200], page, log, "F14")
    hist = {k: re.findall(r"This niche: (\d+) stored results?, (\d+) new channels?", v) for k, v in res.items()}
    exp = {}
    for slug, name in (("technology", "Technology"), ("firearms-and-survival", "Firearms and survival")):
        exp[slug] = a.q("SELECT COUNT(*) FROM discovery_hits h JOIN discovery_queries q ON q.id=h.query_id "
                        "JOIN niches n ON n.id=q.niche_id WHERE n.name=?", (name,))[0][0]
    ok = all(hist[k] and int(hist[k][0][0]) == exp[k] for k in hist)
    a.record("F14-counts", "Refresh", "each niche's run history shows its own stored-result count (matches the DB)",
             "PASS" if ok else "FAIL", f"DB per-niche results {exp}", f"page: {hist}", None, None, "F14")

    # ---------------------------------------------------------------- Group isolation on main lists
    set_group("technology")
    leaks = []
    for pth in ("/competitors", "/emerging", "/videos", "/keywords", "/topics", "/niches/technology/channels"):
        go(pth)
        t = page.locator("main").inner_text()
        for word in ("Rifle", "Lever", "Bug out", "Crossbow", "Survival Pulse", "Survival knife"):
            if word.lower() in t.lower():
                leaks.append(f"{pth}:{word}")
    a.record("GI-tech", "Group isolation", "Technology selected: no firearms/survival names on 6 list pages",
             "PASS" if not leaks else "FAIL", "no other-group data", ", ".join(leaks[:8]) or "none", page, log, "GroupIso")
    set_group("firearms-survival")
    leaks = []
    for pth in ("/competitors", "/emerging", "/videos", "/keywords", "/topics", "/niches/firearms-and-survival/channels"):
        go(pth)
        t = page.locator("main").inner_text()
        for word in ("Gadget", "Drone", "Smartwatch", "FuturesTech", "Live-shaped Ai", "Future technology"):
            if word.lower() in t.lower():
                leaks.append(f"{pth}:{word}")
    a.record("GI-gun", "Group isolation", "Firearms selected: no technology names on 6 list pages",
             "PASS" if not leaks else "FAIL", "no other-group data", ", ".join(leaks[:8]) or "none", page, log, "GroupIso")

    # ---------------------------------------------------------------- Back/forward + refresh persistence of group
    set_group("technology")
    go("/niches/technology/channels?country=US")
    go("/niches/technology/videos?window=90d")
    page.go_back(); page.wait_for_load_state("load")
    back_ok = "country=US" in page.url
    page.go_forward(); page.wait_for_load_state("load")
    fwd_ok = "window=90d" in page.url
    page.reload(); page.wait_for_load_state("load")
    grp_kept = page.locator("form[action='/ui/group'] select[name=group]").input_value() == "technology"
    a.record("NAV-BF", "Navigation", "Back/Forward keep filters; reload keeps chosen group",
             "PASS" if back_ok and fwd_ok and grp_kept else "FAIL", "filters in URL restored; group kept",
             f"back {back_ok}, forward {fwd_ok}, group kept {grp_kept}", page, log)
    ctx.close()
    sweep(a, browser)


def sweep(a: Audit, browser):
    """Feature sweep and creator scenarios, through clicks and form fills like a person would."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    page = ctx.new_page()
    log = watch(page, a.base)
    B = a.base

    def go(path):
        r = page.goto(B + path, wait_until="load")
        return r.status if r else 0

    def main_text():
        return page.locator("main").inner_text()

    def set_group(slug):
        go("/")
        sel = page.locator("form[action='/ui/group'] select[name=group]")
        if sel.input_value() != slug:
            with page.expect_navigation(wait_until="load"):
                sel.select_option(slug)

    def reveal(sel):
        """Open what a person would open first: the collapsed panel or the tab that holds the field."""
        el = page.locator(sel).first
        tab = el.evaluate("""e => { e.closest('details') && (e.closest('details').open = true);
            const p = e.closest('[role=tabpanel]'); return p && p.hidden ? p.id : null; }""")
        if tab:
            page.locator(f"[role=tab][aria-controls='{tab}']").first.click()

    def fill(sel, value):
        reveal(sel)
        page.fill(sel, value)

    def submit(form_sel):
        f = page.locator(form_sel).first
        with page.expect_navigation(wait_until="load"):
            f.locator("button[type=submit], button:not([type])").first.click()

    def step(tid, feature, name, fn, bug=""):
        try:
            status, expected, actual = fn()
        except Exception as exc:
            status, expected, actual = "FAIL", "step completes", f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"
        a.record(tid, feature, name, status, expected, actual, page, log, bug)

    # ---------------- Dashboard: tiles match the database
    def dashboard():
        set_group("all")
        go("/")
        t = main_text()
        owned = a.q("SELECT COUNT(*) FROM channels WHERE is_owned=1")[0][0]
        comp = a.q("SELECT COUNT(*) FROM channels WHERE classification IN ('direct_competitor','niche_competitor','emerging_competitor') AND is_owned=0")[0][0]
        m_owned = re.search(r"(\d+)\s*\n?\s*(?:Your channels|My channels|Owned)", t, re.I) or re.search(r"(?:Your channels|My channels)\D{0,20}(\d+)", t, re.I)
        return ("PASS" if m_owned and int(m_owned.group(1)) == owned else "PARTIAL",
                f"owned tile = {owned} (DB); competitors in DB {comp}",
                f"tile match: {m_owned.group(0)!r}" if m_owned else f"no owned tile parsed; head {t[:300]!r}")
    step("DB-1", "Dashboard", "Overview loads and its own-channel tile matches the database", dashboard)

    def start_here():
        go("/start")
        t = main_text()
        return ("PASS" if "step" in t.lower() or "next" in t.lower() else "PARTIAL", "a checklist with the next step",
                t[:240].replace("\n", " | "))
    step("ON-1", "Onboarding", "Start here shows the setup checklist and next step", start_here)

    # ---------------- Keyword Research: create a saved search (no run), duplicate prevention, bad input
    def kw_create():
        set_group("technology")
        before = a.q("SELECT COUNT(*) FROM discovery_queries")[0][0]
        for attempt in (1, 2):
            go("/keywords")
            f = "form[action='/ui/queries']"
            fill(f"{f} input[name=query_text]", "audit smart ring review")
            page.select_option(f"{f} select[name=schedule]", "manual")
            if page.locator(f"{f} input[name=run_now]").count() and page.locator(f"{f} input[name=run_now]").is_checked():
                page.locator(f"{f} input[name=run_now]").uncheck()
            submit(f)
        after = a.q("SELECT COUNT(*) FROM discovery_queries")[0][0]
        row = a.q("SELECT q.group_id, g.slug FROM discovery_queries q LEFT JOIN research_groups g ON g.id=q.group_id "
                  "WHERE query_text='audit smart ring review'")
        return ("PASS" if after == before + 1 and row and row[0][1] == "technology" else "FAIL",
                "saved once (second save is a duplicate), in the Technology group, nothing run",
                f"queries {before} -> {after}; group {row}")
    step("KW-1", "Keyword Research", "save a search twice through the form (writes; never runs it)", kw_create)

    def kw_bad():
        go("/keywords")
        f = "form[action='/ui/queries']"
        fill(f"{f} input[name=query_text]", "audit bad region")
        page.fill(f"{f} input[name=region_code]", "USA")
        if page.locator(f"{f} input[name=run_now]").count() and page.locator(f"{f} input[name=run_now]").is_checked():
            page.locator(f"{f} input[name=run_now]").uncheck()
        submit(f)
        saved = a.q("SELECT COUNT(*) FROM discovery_queries WHERE query_text='audit bad region'")[0][0]
        t = main_text()
        return ("PASS" if saved == 0 and "two-letter" in t else "FAIL", "refused with a plain message, nothing saved",
                f"saved {saved}; message shown: {'two-letter' in t}")
    step("KW-2", "Keyword Research", "invalid region USA is refused with a clear message", kw_bad)

    def kw_detail():
        qid = a.q("SELECT id FROM discovery_queries WHERE query_text='ai gadgets 2026'")[0][0]
        set_group("technology")
        go(f"/keywords/{qid}")
        n = page.locator("main a[href*='youtube.com/watch']").count()
        stored = a.q("SELECT COUNT(*) FROM discovery_hits WHERE query_id=?", (qid,))[0][0]
        return ("PASS" if n >= min(stored, 25) else "FAIL", f"{stored} stored results with YouTube links", f"{n} video links")
    step("KW-3", "Keyword Research", "saved search page lists its stored results with links", kw_detail)

    def kw_sugg():
        go("/keywords?" + urlencode({"seed": "ai gadgets"}))
        t = main_text()
        obs = len(re.findall(r"observed", t, re.I))
        bad = re.findall(r"search volume[: ]+\d|difficulty[: ]+\d|\bCPC[: ]+\$?\d", t, re.I)
        return ("PASS" if obs and not bad else "FAIL", "observed suggestions, no invented volume/difficulty/CPC numbers",
                f"'observed' mentions {obs}; invented figures {bad}")
    step("KW-4", "Keyword Research", "keyword suggestions for 'ai gadgets' are evidence-labelled", kw_sugg, "BUG-01")

    # ---------------- Topics
    def topic():
        set_group("technology")
        before = a.q("SELECT COUNT(*) FROM research_topics")[0][0]
        for _ in (1, 2):
            go("/topics")
            f = "form[action='/ui/topics']"
            fill(f"{f} input[name=title]", "Audit: AI wearables")
            page.fill(f"{f} input[name=query_text]", "ai gadgets 2026")
            submit(f)
        after = a.q("SELECT COUNT(*) FROM research_topics")[0][0]
        return ("PASS" if after == before + 1 else "FAIL", "one topic created; the repeat is refused or merged",
                f"topics {before} -> {after}; message: {page.locator('.msg').first.inner_text()[:120] if page.locator('.msg').count() else ''}")
    step("TP-1", "Topic Research", "create a topic twice (duplicate prevention)", topic)

    def topic_page():
        tid = a.q("SELECT id FROM research_topics WHERE title='Audit: AI wearables'")
        if not tid:
            return "BLOCKED", "topic exists", "topic not created"
        go(f"/topics/{tid[0][0]}")
        n = page.locator("main a[href*='youtube.com/watch']").count()
        return ("PASS" if n else "FAIL", "the linked search's results shown", f"{n} video links")
    step("TP-2", "Topic Research", "topic page shows its search evidence", topic_page)

    def gaps():
        set_group("technology")
        go("/topics/gaps")
        t = main_text()
        return ("PASS" if "Internal Server Error" not in t and ("proven demand" not in t.lower()) else "FAIL",
                "coverage list, never claims proven demand", t[:220].replace("\n", " | "))
    step("CO-1", "Content Opportunities", "content opportunities load for Technology", gaps)

    def audience():
        go("/audience")
        t = main_text()
        return ("PASS", "loads; comment fetching needs the API key", t[:220].replace("\n", " | "))
    step("AU-1", "Audience Research", "Audience Research page loads", audience)

    # ---------------- Competitor workflow: classify a discovered channel, review, compare
    def classify():
        set_group("technology")
        go("/emerging?" + urlencode({"country": "US"}))
        card = page.locator("article.ccard").first
        name = card.locator("a").first.inner_text()
        btn = card.locator("form[action$='/classify']").filter(
            has=page.locator("input[name=classification][value=direct_competitor]")).locator("button").first
        if not btn.count():
            btn = card.locator("form[action$='/classify'] button").filter(has_text=re.compile("direct", re.I)).first
        btn.evaluate("e => e.closest('details') && (e.closest('details').open = true)")
        with page.expect_navigation(wait_until="load"):
            btn.click()
        row = a.q("SELECT classification FROM channels WHERE title=?", (name.strip(),))
        go("/competitors")
        shown = name.strip() in main_text()
        return ("PASS" if row and row[0][0] == "direct_competitor" and shown else "FAIL",
                "classified and listed on Competitors (Technology)", f"{name.strip()}: {row}; listed {shown}")
    step("CM-1", "Competitor management", "classify a discovered channel as direct competitor", classify)

    def compare():
        go("/compare")
        opts = page.locator("form[action='/compare'] select[name=ids] option").all()[:2]
        vals = [o.get_attribute("value") for o in opts]
        go("/compare?" + urlencode([("ids", v) for v in vals]))
        t = main_text()
        return ("PASS" if t.count("Subscribers") >= 1 and "Internal Server Error" not in t else "FAIL",
                "two channels side by side", t[:200].replace("\n", " | "))
    step("CM-2", "Compare channels", "compare two channels", compare)

    def note_profile():
        cid = a.q("SELECT id FROM channels WHERE is_owned=1 ORDER BY id LIMIT 1")[0][0]
        go(f"/channels/{cid}")
        f = "form[action='/ui/notes']"
        fill(f"{f} [name=body]", "Audit note: tests a note save")
        submit(f)
        saved = a.q("SELECT COUNT(*) FROM research_notes WHERE body='Audit note: tests a note save'")[0][0]
        page.reload()
        shown = "Audit note: tests a note save" in page.locator("main").evaluate("m => m.textContent")
        return ("PASS" if saved == 1 and shown else "FAIL", "note saved and shown after reload", f"saved {saved}, shown {shown}")
    step("CD-1", "Channel details", "add a note on an owned channel; it persists after reload", note_profile)

    def channel_tabs():
        cid = a.q("SELECT id FROM channels WHERE is_owned=1 ORDER BY id LIMIT 1")[0][0]
        bad = []
        for pth in (f"/channels/{cid}", f"/channels/{cid}/calendar", f"/channels/{cid}/history"):
            if go(pth) != 200:
                bad.append(pth)
        drain(log)
        return ("PASS" if not bad else "FAIL", "overview, calendar, history load", f"failed: {bad}" if bad else "all 200")
    step("CD-2", "Channel details", "channel overview, upload calendar and history", channel_tabs)

    # ---------------- AI assistant (rules mode, no paid call)
    def assistant():
        set_group("technology")
        go("/assistant")
        f = "form[action='/ui/assistant/brief']"
        if page.locator(f"{f} input[name=use_ai]").count() and page.locator(f"{f} input[name=use_ai]").is_checked():
            page.locator(f"{f} input[name=use_ai]").uncheck()
        submit(f)
        t = main_text()
        return ("PASS" if "Internal Server Error" not in t and ("title" in t.lower()) else "FAIL",
                "rules-mode brief with titles; no AI call (AI switched off)", t[:260].replace("\n", " | "))
    step("AI-1", "AI Research Assistant", "brief in rules mode (AI off, no provider call)", assistant)

    # ---------------- Saved research
    def kw_list():
        before = a.q("SELECT COUNT(*) FROM app_settings")[0][0]
        go("/keyword-lists")
        f = "form[action='/ui/keyword-lists']"
        page.fill(f"{f} input[name=name]", "Audit list")
        submit(f)
        page.reload()
        shown = "Audit list" in main_text()
        return ("PASS" if shown else "FAIL", "list saved and listed after reload", f"listed {shown}")
    step("SR-1", "Saved Research", "create a keyword list; it persists", kw_list)

    for pth, feat in (("/saved", "Saved Research"), ("/briefs", "Saved Briefs"), ("/creative", "Creative References"),
                      ("/trends", "Trends"), ("/reports", "Reports"), ("/automation", "Automation"), ("/quota", "Quota"),
                      ("/settings", "Settings"), ("/ai-admin", "AI settings"), ("/opportunities", "Video Ideas"),
                      ("/research-workflow", "Research workflow"), ("/suggestions", "Suggestions"), ("/groups", "Research groups")):
        def load(pth=pth):
            s_ = go(pth)
            t = main_text()
            return ("PASS" if s_ == 200 and "Internal Server Error" not in t else "FAIL", "HTTP 200, page content",
                    f"{s_}: {t[:160]!r}")
        step(f"PG-{pth.strip('/')[:10]}", feat, f"{pth} loads with content", load)

    def report_open():
        go("/reports")
        link = page.locator("main a[href^='/reports/']").first
        with page.expect_navigation(wait_until="load"):
            link.click()
        return ("PASS" if re.search(r"/reports/\d+$", page.url) else "FAIL", "report detail opens", page.url)
    step("RP-1", "Reports", "open a report from the list", report_open)

    def trends_words():
        go("/trends")
        # Video titles in the tables are YouTube data ("... goes viral", "#viralgadgets"), not the app's claims.
        t = page.evaluate("() => { const m = document.querySelector('main').cloneNode(true);"
                          " m.querySelectorAll('table').forEach(x => x.remove()); return m.innerText; }").lower()
        claims = [w for w in ("viral", "will trend", "predicted", "guaranteed") if w in t]
        return ("PASS" if not claims else "FAIL", "no prediction or virality claims", f"claims: {claims}")
    step("TR-1", "Trends", "Trends page makes no prediction claims", trends_words)

    # ---------------- Scenario A: new creator, niche to ideas, saved, after refresh
    def scenario_a():
        set_group("all")
        go("/niches")
        page.locator("main a[href='/niches/technology']").first.click()
        page.wait_for_load_state("load")
        page.locator("main a[href^='/niches/technology/channels']").first.click()
        page.wait_for_load_state("load")
        page.fill("form[action='/niches/technology/channels'] input[name=country]", "US")
        page.fill("form[action='/niches/technology/channels'] input[name=min_subs]", "1000")
        with page.expect_navigation(wait_until="load"):
            page.locator("form[action='/niches/technology/channels'] button").first.click()
        n_ch = len(table(page) or [])
        go("/niches/technology/videos?window=90d")
        n_v = len(table(page) or [])
        go("/niches/technology/ideas")
        t = main_text()
        ideas_ok = "Too little stored evidence" not in t
        go("/research?" + urlencode({"q": "ai gadgets 2026"}))
        t2 = main_text()
        res_ok = "Nothing stored matches" not in t2
        page.reload()
        persisted = "ai gadgets 2026" in page.locator("main input").first.input_value() or "ai gadget" in main_text()
        ok = n_ch and n_v and ideas_ok and res_ok
        return ("PASS" if ok else "FAIL", "each step returns usable research",
                f"filtered channels {n_ch}, videos 90d {n_v}, ideas evidence {ideas_ok}, one-input results {res_ok}, "
                f"input kept after reload {persisted}")
    step("SC-A", "Scenario A", "new channel: niche > channels (US, 1k+ subs) > Video Lab > ideas > research > reload", scenario_a)

    # ---------------- Scenario B: existing channel (FuturesTech)
    def scenario_b():
        set_group("technology")
        go("/research?" + urlencode({"q": "https://www.youtube.com/@FuturesTech"}))
        t = main_text()
        kind_ok = "Your channel" in t or "your own" in t.lower() or "owned" in t.lower()
        go("/topics/gaps")
        gaps_ok = "Internal Server Error" not in main_text()
        go("/research/ideas?" + urlencode({"q": "https://www.youtube.com/@FuturesTech"}))
        ideas = main_text()
        return ("PASS" if kind_ok and gaps_ok else "PARTIAL", "recognised as your channel, opportunities and ideas load",
                f"recognised {kind_ok}; ideas head {ideas[:200]!r}")
    step("SC-B", "Scenario B", "existing channel: FuturesTech link > gaps > ideas", scenario_b)

    # ---------------- Scenario C: switch groups and back
    def scenario_c():
        set_group("technology")
        go("/niches/technology/channels")
        t1 = len(table(page) or [])
        set_group("firearms-survival")
        go("/niches/firearms-and-survival/channels")
        f1 = len(table(page) or [])
        go("/niches/technology/channels")
        tech_under_fire = len(table(page) or [])
        set_group("technology")
        go("/niches/technology/channels")
        t2 = len(table(page) or [])
        return ("PASS" if t1 and f1 and t1 == t2 and tech_under_fire == 0 else "FAIL",
                "each group shows its own rows; switching back restores them",
                f"tech {t1}, firearms {f1}, tech while firearms chosen {tech_under_fire}, tech again {t2}")
    step("SC-C", "Scenario C", "multi-niche: Technology > Firearms > back", scenario_c)

    # ---------------- UTubeRadar parity items that had no browser check before
    def cards():
        return [x.strip() for x in page.locator("main h3, main .card h2, main .niche-card a").all_inner_texts()]

    def u3_search():
        # "gadget" is a poor probe: Firearms has the seed "survival gadgets" and search covers seeds.
        set_group("all")
        go("/niches")
        fill("#niche-filters input[name=q]", "crossbow")
        submit("#niche-filters")
        t = main_text()
        return ("PASS" if "Firearms and survival" in t and "Technology" not in t else "FAIL",
                "Firearms shown (sub-niche Crossbows), Technology hidden", f"url {page.url}; Firearms "
                f"{'Firearms and survival' in t}, Technology {'Technology' in t}")
    step("U3", "UTubeRadar parity", "Explore Niches search box 'crossbow'", u3_search)

    def u4_family():
        go("/niches")
        page.select_option("#niche-family", "Tech and science")
        submit("#niche-filters")
        t1 = main_text()
        go("/niches")
        fill("#niche-language", "de")
        submit("#niche-filters")
        t2 = main_text()
        de = {r[0] for r in a.q("""SELECT DISTINCT n.name FROM discovery_hits h JOIN discovery_queries q ON q.id=h.query_id
                 JOIN niches n ON n.id=q.niche_id JOIN channels c ON c.youtube_channel_id=h.youtube_channel_id
                 WHERE lower(c.default_language) LIKE 'de%'""")}
        ok = ("Technology" in t1 and "Firearms and survival" not in t1
              and all((name in t2) == (name in de) for name in ("Technology", "Firearms and survival")))
        return ("PASS" if ok else "FAIL", f"family Tech: Technology only; language de: exactly the niches with a German channel in the DB {sorted(de)}",
                f"family: tech {'Technology' in t1}, firearms {'Firearms and survival' in t1}; "
                f"lang de: tech {'Technology' in t2}, firearms {'Firearms and survival' in t2}")
    step("U4", "UTubeRadar parity", "category filters: family and channel language", u4_family)

    def u12_u13_top_video():
        set_group("technology")
        go("/niches/technology/channels")
        heads = page.locator("main table tr.head th").all_inner_texts()
        cells = page.locator("main table tr").nth(1).locator("td").all_inner_texts()
        links = page.locator("main table a[href*='youtube.com/watch']").count()
        t = main_text()
        bad_first = "first upload" in t.lower() and "earliest stored" not in t.lower() and "stored" not in t.lower()
        ok = any("top stored video" in h.lower() for h in heads) and links > 0 and not bad_first
        return ("PASS" if ok else "FAIL", "a 'Top stored video' column with YouTube links; first upload labelled as stored",
                f"headers {heads}; watch links {links}; first row {[c[:40] for c in cells][:7]}")
    step("U12-U13", "UTubeRadar parity", "channel table: first upload label and top stored video", u12_u13_top_video)

    def u14_u15_overview():
        set_group("technology")
        go("/niches/technology")
        t = main_text()
        go("/niches/technology/channels")
        total = re.search(r"(\d+)\s+channel", main_text())
        go("/niches/technology")
        level = [v for v in ("Not enough evidence yet", "Large channels take most", "Smaller channels take most",
                             "Mixed: large and smaller") if v in t]
        ok = "Market overview" in t and len(level) == 1 and not re.search(r"\$\s?\d|RPM|search volume:\s*\d", t)
        return ("PASS" if ok else "FAIL", "market overview with labelled counts; exactly one written competition level; no money or volume figures",
                f"overview {'Market overview' in t}; level {level}; channels table says {total.group(0) if total else None}")
    step("U14-U15", "UTubeRadar parity", "market overview and competition assessment", u14_u15_overview)

    def u18_markets():
        set_group("all")
        st = go("/keywords/markets?" + urlencode({"text": "beste smartwatch 2026", "lang": "de"}))
        t = main_text()
        return ("PASS" if st == 200 and "DE" in t and "Internal Server Error" not in t else "FAIL",
                "market comparison loads and shows the DE search", f"HTTP {st}; DE shown {'DE' in t}; head {t[:160]!r}")
    step("U18", "UTubeRadar parity", "international markets page for the German search", u18_markets)

    def u20_method():
        go("/niches")
        with page.expect_navigation(wait_until="load"):
            page.locator("main a[href='/niches/methodology']").first.click()
        t = main_text()
        labels = [x for x in ("YouTube data", "Your input", "Editorial", "Generated by rules", "Estimate", "Unavailable",
                              "Pending", "Stale") if x.lower() in t.lower()]
        return ("PASS" if len(labels) == 8 else "FAIL", "methodology page lists all 8 evidence labels", f"labels found {labels}")
    step("U20", "UTubeRadar parity", "methodology page from Explore Niches", u20_method)

    def live_target():
        set_group("technology")
        go("/research")
        fill("main input[name=q]", "ai gadgets 2026")
        submit("main form:has(input[name=q])")
        t = main_text()
        m = re.search(r'A live YouTube search for "([^"]+)"', t)
        got = m.group(1) if m else None
        return ("PASS" if got == "ai gadgets 2026" else "FAIL", 'live search offered for the typed words "ai gadgets 2026"',
                f"offered {got!r}")
    step("BUG-12", "One-input research", "the live-search offer uses what was typed", live_target, "BUG-12")

    def seeds_folded():
        set_group("technology")
        go("/niches/firearms-and-survival")
        d = page.locator("details#niche-seeds-elsewhere")
        folded = d.count() == 1 and d.get_attribute("open") is None
        save_visible = page.locator("#niche-seeds button:visible").count()
        d.locator("summary").click()
        after = page.locator("#niche-seeds button:visible").count()
        return ("PASS" if folded and save_visible == 0 and after > 0 else "FAIL",
                "Save-search buttons hidden until 'Start separate research … anyway' is opened",
                f"folded {folded}; visible Save buttons before {save_visible}, after opening {after}")
    step("OPEN-01", "Group navigation", "niche researched elsewhere: seed forms folded away", seeds_folded, "OPEN-01")
    ctx.close()


def report(a: Audit, started, commit, env):
    counts = {}
    for r in a.results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    (a.out / "results.json").write_text(json.dumps(a.results, indent=1), encoding="utf-8")
    lines = [f"# Browser audit ({started})", "", f"Commit {commit}. Environment: {env}.", "",
             "Counts: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())),
             f"Thumbnail loads cancelled by page navigation (not counted as failures): {IGNORED_ABORTS['n']}", "",
             "| ID | Feature | Check | Status | Expected | Actual | Bug | Evidence |", "|---|---|---|---|---|---|---|---|"]
    for r in a.results:
        cell = lambda s: str(s).replace("|", "/").replace("\n", " ")[:260]
        ev = f"[png]({r['screenshot']})" if r["screenshot"] else ""
        lines.append(f"| {r['id']} | {r['feature']} | {cell(r['check'])} | {r['status']} | {cell(r['expected'])} | "
                     f"{cell(r['actual'])} | {r['bug']} | {ev} |")
    (a.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--db", required=True, help="the database the dashboard serves (read-only here)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--env", default="unspecified")
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()
    from playwright.sync_api import sync_playwright
    import subprocess
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    a = Audit(args.base, Path(args.db), out)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        try:
            run(a, browser)
        finally:
            browser.close()
    counts = report(a, started, commit, args.env)
    print(counts)
    return 0 if not counts.get("FAIL") else 1


if __name__ == "__main__":
    sys.exit(main())
