"""Release acceptance for the tester workspaces, in a real (visible) browser, against a base URL.

Local (through the router):  python scripts/release/tester_acceptance.py --base http://127.0.0.1:8100 --headed
External (the ngrok https address, the real check): python scripts/release/tester_acceptance.py --base https://<dev-domain> --headed

Reads tester passwords from data/testers/*.json and never prints them. Each check prints PASS/FAIL.
Saves screenshots under docs/audit/2026-12-19-release/screenshots/<label>_*.png (no password on screen).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "docs" / "audit" / "2026-12-19-release" / "screenshots"
results: list[tuple[str, bool, str]] = []


def rec(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)


def pw(n):
    return json.loads((ROOT / "data" / "testers" / f"{n}.json").read_text(encoding="utf-8"))["password"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--label", default="local")
    a = ap.parse_args()
    B = a.base.rstrip("/")
    SHOTS.mkdir(parents=True, exist_ok=True)
    extra = {"ngrok-skip-browser-warning": "1"}
    with sync_playwright() as p:
        br = p.chromium.launch(headless=not a.headed, slow_mo=60 if a.headed else 0)

        def ctx(user=None, password=None, **kw):
            opts = dict(viewport={"width": 1366, "height": 900}, extra_http_headers=extra, **kw)
            if user:
                opts["http_credentials"] = {"username": user, "password": password}
            return br.new_context(**opts)

        # --- refusals, each in a fresh session --------------------------------------------------------
        for label, args in (("no credentials", ()), ("wrong password", ("tester1", "wrong-password-123")),
                            ("unknown name", ("nobody", pw("tester1"))),
                            ("tester1 name with tester2 password", ("tester1", pw("tester2"))),
                            ("tester2 name with tester1 password", ("tester2", pw("tester1")))):
            c = ctx(*args)
            r = c.request.get(B + "/", max_redirects=0)
            rec(f"S-reject {label}", r.status == 401, f"HTTP {r.status}")
            c.close()

        # --- tester1 full workflow ------------------------------------------------------------------------
        errs, bad = [], []
        c1 = ctx("tester1", pw("tester1"))
        page = c1.new_page()
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("response", lambda r: bad.append(f"{r.status} {r.url.split('?')[0]}") if r.status >= 500 else None)
        page.goto(B + "/")
        if "/privacy" in page.url and page.locator("form[action='/ui/privacy/accept'] button").count():
            page.locator("form[action='/ui/privacy/accept'] button").click()
            page.wait_for_load_state()
        rec("T-login", page.locator("body").count() == 1 and "Test copy" in page.content() or "/welcome" in page.url,
            page.url.replace(B, ""))
        page.screenshot(path=str(SHOTS / f"{a.label}_01_home.png"))

        for path in ("/settings", "/automation", "/my-channels/private", "/groups", "/docs", "/openapi.json", "/api/channels"):
            r = c1.request.get(B + path, max_redirects=0)
            rec(f"S-blocked {path}", r.status in (401, 403, 404), f"HTTP {r.status}")
        for path, data in (("/ui/research/ideas/ai", {"q": "survival knife"}), ("/ui/research/ideas/save-ai", {"q": "x", "n": "1"}),
                           ("/ui/research/lookup", {"q": "survival knife"}), ("/ui/queries", {"text": "test"}),
                           ("/ui/settings", {})):
            r = c1.request.post(B + path, form=data, max_redirects=0)
            rec(f"S-paid/admin POST {path}", r.status in (401, 403, 404), f"HTTP {r.status}")

        # profile
        page.goto(B + "/profile?group=technology")
        page.locator("#profile-form input[name=niche]").fill("budget phone reviews (tester1)")
        page.locator("#profile-form button.primary").click()
        page.wait_for_load_state()
        rec("T-profile-saved", "budget phone reviews (tester1)" in page.content(), "tester1 niche saved")

        # research, filters, recent videos, faceless, keywords
        page.goto(B + "/research?q=survival%20knife&group=firearms-survival")
        rec("T-research", page.locator("main").inner_text().lower().count("survival") > 2, "research page has results")
        page.screenshot(path=str(SHOTS / f"{a.label}_02_research.png"))
        sub = page.locator("#confirm-subniches")
        if sub.count():
            sub.locator("input[name=sub_niche]").first.check()
            sub.locator("button").click()
            page.wait_for_load_state()
            rec("T-subniche-confirm", "Added 1 sub-niche" in page.content(), "ticked one observed sub-niche")
        else:
            rec("T-subniche-confirm", False, "no observed sub-niches offered")
        page.goto(B + "/research/videos?q=survival&window=30d&group=firearms-survival")
        rec("T-recent-videos", page.locator("main").count() == 1 and "Last 30 days" in page.content(), "Video Lab 30-day window")
        page.goto(B + "/research/videos?q=survival&window=6h&group=firearms-survival")
        rec("T-recent-filter", "Last 6 hours" in page.content(), "6-hour window filter")
        page.goto(B + "/research/ideas?q=history%20documentary&group=technology")
        fp = page.locator("form[action='/ui/format-preference']").first
        if fp.count():
            sel = fp.locator("select")
            if sel.count():
                sel.select_option("faceless")
            fp.locator("button").first.click()
            page.wait_for_load_state()
        rec("T-faceless", "faceless" in page.content().lower(), "faceless preference applied to ideas")
        page.goto(B + "/keywords?seed=survival%20knife&group=firearms-survival")
        rec("T-keywords", page.locator("main").inner_text().lower().count("survival") > 2, "keyword research shows phrases")
        page.screenshot(path=str(SHOTS / f"{a.label}_03_keywords.png"))

        # save a rules idea, refresh, persists
        page.goto(B + "/research/ideas?q=survival%20knife&group=firearms-survival")
        rec("T-no-ai-button", page.locator("form[action='/ui/research/ideas/ai']").count() == 0, "Claude button hidden for testers")
        form = page.locator("form.save-idea").first
        saved_id = None
        if form.count():
            form.locator("button").click()
            page.wait_for_load_state()
            m = re.search(r"Saved (?:video idea|opportunity) (\d+)", page.content())
            saved_id = m.group(1) if m else None
        rec("T-rules-idea-saved", saved_id is not None, f"idea {saved_id}")
        if saved_id:
            page.goto(f"{B}/opportunities/{saved_id}")
            page.reload()
            rec("T-saved-persists", page.locator("main").count() == 1 and "Survival" in page.content(), "after refresh")
        page.goto(B + "/opportunities")
        rec("T-sample-ai-ideas", "Sample AI idea" in page.content(), "samples listed")
        page.screenshot(path=str(SHOTS / f"{a.label}_04_ideas.png"))
        page.goto(B + "/opportunities/1")            # the samples are ideas 1-18 in every copy
        if True:
            rec("T-sample-opens", page.locator("#saved-ai-idea").count() == 1 and "synthetic test profile" in page.content(),
                "full idea, labelled as example")
            page.screenshot(path=str(SHOTS / f"{a.label}_05_sample.png"), full_page=True)

        # mobile
        page.set_viewport_size({"width": 390, "height": 844})
        for path in ("/research?q=survival%20knife", "/research/ideas?q=survival%20knife", "/profile"):
            page.goto(B + path)
            sw = page.evaluate("document.documentElement.scrollWidth")
            rec(f"T-mobile {path.split('?')[0]}", sw <= 392, f"scrollWidth {sw}")
        page.screenshot(path=str(SHOTS / f"{a.label}_06_mobile.png"))
        rec("T-console", not errs, "; ".join(errs)[:120] or "0 console errors")
        rec("T-no-5xx", not bad, "; ".join(bad)[:120] or "no 5xx")

        # --- tester2: isolation ------------------------------------------------------------------------
        c2 = ctx("tester2", pw("tester2"))
        p2 = c2.new_page()
        p2.goto(B + "/")
        if p2.locator("form[action='/ui/privacy/accept'] button").count():
            p2.locator("form[action='/ui/privacy/accept'] button").click()
            p2.wait_for_load_state()
        p2.goto(B + "/profile?group=technology")
        rec("I-profile-isolated", "budget phone reviews (tester1)" not in p2.content(), "tester2 doesn't see tester1's profile")
        if saved_id:
            r = c2.request.get(f"{B}/opportunities/{saved_id}", max_redirects=0)
            txt = r.text() if r.status == 200 else ""
            rec("I-idea-isolated", r.status == 404 or "Survival skills" not in txt or saved_id not in txt,
                f"tester1's idea {saved_id} on tester2: HTTP {r.status}")
        c1.close(); c2.close(); br.close()
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)} PASS, {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
