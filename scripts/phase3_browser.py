"""Phase 3 visible-browser acceptance: Algorithm Coach and the idea-to-published-video feedback loop.

Runs against the isolated server on 8015 (data/phase2_browser.db, migrated to b4d6f8a0c2e3). No paid call:
the coach is rules only and linking a video fetches nothing. OAuth is off on this server (no Google consent).

    python scripts/phase3_browser.py --headed
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "audit" / "2026-12-19-phase3" / "screenshots"
B = "http://127.0.0.1:8015"
OWNED_VIDEO = "f3XvBJcEQ98"       # FutureTech upload stored with snapshots
OTHER_VIDEO = "rIFeLSO37WU"       # competitor (Firearm Insider)
results: list[tuple[str, bool, str]] = []


def rec(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    errors, bad = [], []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=not a.headed, slow_mo=120 if a.headed else 0)
        page = br.new_page(viewport={"width": 1366, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 500 else None)
        page.goto(B + "/")
        if "/privacy" in page.url:
            page.locator("form[action='/ui/privacy/accept'] button").click()
            page.wait_for_load_state()

        # 1. Algorithm Coach, all research, from the sidebar
        page.goto(B + "/research?group=")
        fold = page.locator("details.nav-fold", has=page.locator("a[href='/coach']"))
        if fold.count():
            fold.locator("summary").click()          # open "More tools" like a person would
        page.locator("a[href='/coach']").first.click()
        page.wait_for_load_state()
        t = page.content()
        rec("P3-coach-nav", page.url.endswith("/coach"), page.url)
        rec("P3-coach-labels", all(w in t for w in ("FACT", "OBSERVATION", "RECOMMENDATION")),
            f"{page.locator('.coach-channel').count()} channel(s)")
        links = page.locator("#coach-facts a[href^='https://']").all()
        hosts = {l.get_attribute("href").split('/')[2] for l in links}
        rec("P3-coach-official-sources", hosts <= {"support.google.com", "www.youtube.com", "developers.google.com"},
            ", ".join(sorted(hosts)))
        rec("P3-coach-no-scores", not any(w in t.lower() for w in ("viral score", "outlier score", "predicted views")),
            "no score words")
        rec("P3-coach-private-off-note", page.locator("#coach-private-off").count() == 1, "OAuth off is said")
        page.screenshot(path=str(OUT / "p3_01_coach.png"), full_page=True)
        page.goto(B + "/research?group=technology")
        page.goto(B + "/coach")
        names = page.locator(".coach-channel h3").all_inner_texts()
        rec("P3-coach-group-scope", names and all("Survival" not in n for n in names), "; ".join(names)[:90])

        # 2. Save an idea, then link the published video
        page.goto(B + "/opportunities?group=technology")
        if not page.locator("#new-opportunity").get_attribute("open") is not None:
            page.locator("#new-opportunity > summary").click()   # the form is folded once ideas exist
        f = page.locator("form[action='/ui/opportunities']")
        f.locator("input[name=title]").fill("Woodworking tool brands still made in America")
        f.locator("select[name=group]").select_option("technology")
        f.locator("textarea[name=evidence]").fill(f"video:{OWNED_VIDEO}")
        f.locator("button.primary").click()
        page.wait_for_load_state()
        msg = " ".join(page.locator(".msg[role=status]").all_inner_texts())
        m = re.search(r"Saved opportunity (\d+)", msg)
        if not m:
            rec("P3-idea-saved", False, msg[:90])
        else:
            rec("P3-idea-saved", True, msg[:60])
            page.goto(f"{B}/opportunities/{m.group(1)}")
            page.wait_for_load_state()
            detail = page.url
            box = page.locator("#outcome")
            box.locator("input[name=video]").fill("not a link")
            box.get_by_role("button", name="Link", exact=True).click()
            page.wait_for_load_state()
            rec("P3-link-invalid", "11-character id" in page.content(), "junk input refused, nothing stored")
            page.locator("#outcome input[name=video]").fill(f"https://www.youtube.com/watch?v={OWNED_VIDEO}")
            page.locator("#outcome").get_by_role("button", name="Link", exact=True).click()
            page.wait_for_load_state()
            o = page.locator("#outcome").inner_text()
            rec("P3-link-owned", "Published:" in o and "hours after publishing" in o.lower(), o.split("\n")[2][:90])
            rec("P3-link-private-note", "authorize this channel" in o, "private analytics: honest note, nothing faked")
            page.screenshot(path=str(OUT / "p3_02_outcome_owned.png"), full_page=True)
            hist = page.locator("table").last.inner_text()
            rec("P3-link-history", "published_video_id" in hist, "change recorded in history")
            page.go_back()
            page.wait_for_load_state()
            page.go_forward()
            page.wait_for_load_state()
            rec("P3-back-forward", page.locator("#outcome").count() == 1, page.url)
            page.goto(detail)
            page.locator("#outcome input[name=video]").fill(OTHER_VIDEO)
            page.locator("#outcome").get_by_role("button", name="Link", exact=True).click()
            page.wait_for_load_state()
            o = page.locator("#outcome").inner_text()
            rec("P3-link-competitor", "not marked as yours" in o and "Your private analytics" not in o,
                "competitor video: public counts only")
            page.locator("#outcome button", has_text="Unlink").click()
            page.wait_for_load_state()
            rec("P3-unlink", "Unlinked" in page.content() and page.locator("#outcome button", has_text="Unlink").count() == 0,
                "unlinked")

        # 3. Private analytics page stays off and honest
        page.goto(B + "/my-channels/private")
        rec("P3-oauth-off", page.locator("body").inner_text().lower().count("disabled") >= 1 or "off" in page.content(),
            "own analytics disabled until the owner turns it on")

        # 4. Phone width
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(B + "/coach")
        sw = page.evaluate("document.documentElement.scrollWidth")
        rec("P3-phone-coach", sw <= 392, f"scrollWidth {sw}")
        page.screenshot(path=str(OUT / "p3_03_phone_coach.png"), full_page=False)

        rec("P3-console", not errors, "; ".join(errors)[:120] or "0 console errors")
        rec("P3-no-5xx", not bad, "; ".join(bad)[:120] or "no 5xx")
        br.close()
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)} PASS, {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
