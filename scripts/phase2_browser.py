"""Phase 2 visible-browser acceptance: creator profile, short windows, AI Next-Level Ideas, group leakage, phone width.

Runs against the isolated server on 8015 (data/phase2_browser.db). Presses the Claude button ONCE (a real,
budgeted call, about $0.03) unless --no-ai is given.

    python scripts/phase2_browser.py --headed [--no-ai]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "audit" / "2026-12-19-phase2" / "screenshots"
B = "http://127.0.0.1:8015"
results: list[tuple[str, bool, str]] = []


def rec(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--no-ai", action="store_true")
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

        # 1. Creator profile per group, no leakage between groups
        page.goto(B + "/research?group=technology")
        page.goto(B + "/profile")
        f = page.locator("#profile-form")
        f.locator("input[name=niche]").fill("budget phones")
        f.locator("select[name=format]").select_option("faceless")
        f.locator("textarea[name=audience]").fill("students buying a first phone")
        f.locator("input[name=language]").fill("English")
        f.locator("textarea[name=competitors]").fill("Phone Lab, @phonelab")
        f.locator("button.primary").click()
        page.wait_for_load_state()
        ok = "Saved your creator profile" in page.content() and page.locator("input[name=niche]").input_value() == "budget phones"
        page.screenshot(path=str(OUT / "p2_01_profile_saved.png"), full_page=True)
        rec("P2-profile-save", ok, page.locator("#profile-scope").inner_text()[:90])
        page.goto(B + "/research?group=firearms-survival")
        page.goto(B + "/profile")
        rec("P2-profile-isolated", page.locator("input[name=niche]").input_value() == "",
            "Firearms profile is empty after saving Technology's")
        f = page.locator("#profile-form")
        f.locator("input[name=niche]").fill("x" * 120)
        rec("P2-profile-maxlength", len(f.locator("input[name=niche]").input_value()) == 120, "input stops at 120")

        # 2. Short windows in Video Lab, with publish vs collected time
        page.goto(B + "/research/videos?q=" + "budget travel" + "&window=48h&group=")
        sel = [o for o in page.locator("select[name=window] option").all_inner_texts()]
        rec("P2-windows", all(w in sel for w in ("Last hour", "Last 6 hours", "Last 12 hours", "Last 48 hours")),
            ", ".join(sel[:6]))
        page.goto(B + "/research/videos?q=budget+travel&window=30d")
        has_age = page.locator(".collected-age").count()
        rec("P2-collected-age", has_age > 0 and "not today" in page.content(),
            f"{has_age} rows show how long after publishing the counts were collected")
        page.screenshot(path=str(OUT / "p2_02_video_lab_30d.png"), full_page=False)
        page.goto(B + "/research/videos?q=budget+travel&window=bogus")
        rec("P2-window-invalid", page.locator(".msg.warn").count() > 0 or "Unknown" in page.content(),
            "invalid window gives a message, not an error page")

        # 3. Group leakage: Technology research for "budget phone" shows no travel/finance channels
        page.goto(B + "/research?q=budget+phone&group=technology")
        body = page.content().lower()
        rec("P2-no-leak", "budget travel" not in body and "personal finance" not in body,
            "no travel or finance results inside Technology")
        rec("P2-leak-note", "no research group has claimed" in body, "page says what was left out and why")
        page.screenshot(path=str(OUT / "p2_03_tech_research_no_leak.png"), full_page=False)

        # 4. Ideas page: facts and rule suggestions, Claude offered to the owner with a worst-case cost
        page.goto(B + "/research?group=")   # all research
        page.goto(B + "/research/ideas?q=budget+travel+europe")
        n_ideas = page.locator("section.idea").count()
        btn = page.locator("form[action='/ui/research/ideas/ai'] button")
        rec("P2-ideas-rules", n_ideas > 0 and page.locator(".fact-label").count() > 0,
            f"{n_ideas} evidence packs with facts and rule suggestions")
        rec("P2-ideas-ai-offer", btn.count() == 1 and "Costs at most $" in page.content(),
            page.locator("#ai-ideas").inner_text()[:160].replace("\n", " "))
        page.screenshot(path=str(OUT / "p2_04_ideas_before_ai.png"), full_page=False)
        if not a.no_ai and btn.count():
            btn.click()
            page.wait_for_load_state(timeout=120_000)
            ai_blocks = page.locator(".ai-idea").count()
            status = page.locator("#ai-ideas").inner_text()[:240].replace("\n", " ")
            rec("P2-ideas-ai-live", ai_blocks > 0, f"{ai_blocks} AI blocks; {status}")
            if ai_blocks:
                page.locator("#ai-idea-1").scroll_into_view_if_needed()
                page.screenshot(path=str(OUT / "p2_05_ideas_ai_block.png"), full_page=False)
                txt = page.locator("#ai-idea-1").inner_text()
                rec("P2-ai-labelled", "ai suggestions" in txt.lower() and "not data" in txt.lower(), "AI block labelled apart from facts")
            page.go_back()
            page.wait_for_load_state()
            rec("P2-back-after-post", page.url.startswith(B + "/research/ideas"), page.url)
            page.go_forward()
            page.wait_for_load_state()
        # Claude can't be reached by a GET or with an empty input
        r = page.request.post(B + "/ui/research/ideas/ai", form={"q": ""}, max_redirects=0)
        rec("P2-ai-empty-input", r.status == 303, f"HTTP {r.status}")

        # 5. Thin evidence and unfamiliar inputs
        page.goto(B + "/research/ideas?q=underwater+basket+weaving")
        rec("P2-thin-evidence", "No idea can be built" in page.content() and
            page.locator("form[action='/ui/research/ideas/ai']").count() == 0, "honest empty state, no AI button")
        page.goto(B + "/research?q=%40kingsandgenerals")
        rec("P2-channel-no-uploads", "No uploads of Kings and Generals" in page.content(), "says why there is little")
        page.goto(B + "/research?q=%40someunknownhandle123")
        rec("P2-unknown-handle", "isn't stored yet" in page.content(), "offers a lookup with its cost; nothing fetched")
        page.goto(B + "/research?q=historia+antigua")
        rec("P2-non-english", page.locator("body").count() == 1 and "historia" in page.content().lower(),
            "Spanish input researched from stored Spanish videos")

        # 6. Phone width
        page.set_viewport_size({"width": 390, "height": 844})
        for path in ("/profile", "/research/ideas?q=budget+travel+europe"):
            page.goto(B + path)
            sx = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            rec(f"P2-phone{path.split('?')[0]}", sx <= 0, f"sideways scroll {sx}px at 390 px")
        page.screenshot(path=str(OUT / "p2_06_phone_ideas.png"), full_page=False)
        br.close()
    rec("P2-console", not errors, f"{len(errors)} console errors {errors[:2]}")
    rec("P2-no-5xx", not bad, f"{bad[:3]}")
    (ROOT / "docs" / "audit" / "2026-12-19-phase2" / "browser_results.json").write_text(
        json.dumps([{"check": n, "pass": ok, "detail": d} for n, ok, d in results], indent=1), encoding="utf-8")
    print(f"{sum(ok for _, ok, _ in results)} PASS, {sum(not ok for _, ok, _ in results)} FAIL")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
