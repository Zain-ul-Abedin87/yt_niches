"""Quality pass, visible-browser acceptance on the isolated server 8015 (data/phase2_browser.db).

Covers: per-channel profiles inside one group, confirming observed sub-niches, the left-out list and the
insufficient-evidence state, one real Claude press (about $0.015, budget and ledger apply), saving the complete
AI idea and reopening it with no new cost, phone width, console and 5xx.

    python scripts/quality_browser.py --headed
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "audit" / "2026-12-19-quality" / "screenshots"
LEDGER = ROOT / "data" / "ai" / "usage.jsonl"
B = "http://127.0.0.1:8015"
results: list[tuple[str, bool, str]] = []


def rec(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def ledger_lines() -> int:
    return LEDGER.read_text(encoding="utf-8").count("\n") if LEDGER.exists() else 0


def pick(page, **kw):
    """Choose a profile in the picker and wait for that page (the select submits itself)."""
    with page.expect_navigation():
        page.locator("#profile-channel-pick select").select_option(**kw)
    page.wait_for_load_state()


def save_profile(page, niche):
    f = page.locator("#profile-form")
    f.locator("input[name=niche]").fill(niche)
    f.locator("button.primary").click()
    page.wait_for_load_state()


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

        # 1. Two channels in one group keep their own profiles
        page.goto(B + "/research?group=firearms-survival")
        page.goto(B + "/profile")
        opts = page.locator("#profile-channel-pick select option").all_inner_texts()
        rec("Q-profile-picker", len(opts) == 3, " | ".join(opts))
        group_before = page.locator("#profile-form input[name=niche]").input_value()
        pick(page, label="Survival Pulse (its own profile)")
        save_profile(page, "survival gear for beginners")
        pick(page, label="Survival Legacy (its own profile)")
        note = page.locator("#profile-channel-note").inner_text()
        rec("Q-profile-inherited-note", "no profile of its own" in note or "own profile" in note, note[:90])
        save_profile(page, "firearms history")
        pick(page, label="Survival Pulse (its own profile)")
        pulse = page.locator("#profile-form input[name=niche]").input_value()
        page.screenshot(path=str(OUT / "q01_channel_profile.png"), full_page=True)
        pick(page, value="")
        grp = page.locator("#profile-form input[name=niche]").input_value()
        legacy_url = B + "/profile?channel=" + page.locator("#profile-channel-pick option", has_text="Survival Legacy").get_attribute("value")
        page.goto(legacy_url)
        legacy = page.locator("#profile-form input[name=niche]").input_value()
        rec("Q-profile-no-overwrite", pulse == "survival gear for beginners" and grp == group_before
            and legacy == "firearms history", f"Legacy={legacy!r}; " + 
            f"Pulse={pulse!r}, group={grp!r} (unchanged)")

        # 2. Confirm observed sub-niches (tick first)
        page.goto(B + "/research?q=" + "survival knife")
        form = page.locator("#confirm-subniches")
        if form.count():
            form.locator("button").click()
            page.wait_for_load_state()
            rec("Q-subniche-needs-tick", "Tick at least one" in page.content(), "nothing added without a tick")
            box = page.locator("#confirm-subniches input[name=sub_niche]").first
            name = box.get_attribute("value")
            box.check()
            page.locator("#confirm-subniches button").click()
            page.wait_for_load_state()
            rec("Q-subniche-confirmed", "Added 1 sub-niche" in page.content(), name)
            page.goto(B + "/profile")
            rec("Q-subniche-labelled", "Confirmed by you" in page.content(), "marked as confirmed on the profile")
        else:
            rec("Q-subniche-form", False, "no observed sub-niches shown for this input")

        # 3. Left-out list and honest empty state
        page.goto(B + "/research/ideas?q=budget%20phone&group=technology")
        lo = page.locator("#left-out")
        rec("Q-left-out", lo.count() == 1 and "not about your input" in lo.inner_text(), lo.inner_text()[:100] if lo.count() else "")
        rec("Q-insufficient", page.locator("#insufficient").count() == 1
            and page.locator("form[action='/ui/research/ideas/ai']").count() == 0, "no Claude offer when nothing passes")
        page.screenshot(path=str(OUT / "q02_left_out.png"), full_page=True)

        # 4. Claude press, save the complete idea, reopen with no new cost
        page.goto(B + "/research/ideas?q=survival%20knife&group=firearms-survival")
        if not a.no_ai and page.locator("form[action='/ui/research/ideas/ai'] button").count():
            page.locator("form[action='/ui/research/ideas/ai'] button").click()
            page.wait_for_load_state(timeout=90000)
            ok = page.locator(".ai-idea").count() >= 1
            rec("Q-claude-ideas", ok, page.locator(".msg[role=status]").first.inner_text()[:110])
            if ok:
                before = ledger_lines()
                page.locator("form.save-ai-idea button").first.click()
                page.wait_for_load_state()
                msg = " ".join(page.locator(".msg[role=status]").all_inner_texts())
                rec("Q-save-ai", "Saved video idea" in msg and page.locator("#saved-ai-idea").count() == 1, msg[:90])
                url = page.url
                saved = page.locator("#saved-ai-idea").inner_text()
                need = ["Titles", "Hook", "Thumbnail concept", "Structure", "Production", "Keyword suggestions",
                        "Evidence", "Reference videos", "Limitations", "Next action", "Written by Claude"]
                rec("Q-saved-complete", all(n.lower() in saved.lower() for n in need),
                    f"{sum(n.lower() in saved.lower() for n in need)}/{len(need)} parts")
                page.screenshot(path=str(OUT / "q03_saved_ai_idea.png"), full_page=True)
                page.goto(B + "/")
                page.goto(url.split("?")[0])
                page.reload()
                rec("Q-reopen-free", page.locator("#saved-ai-idea").count() == 1 and ledger_lines() == before,
                    f"ledger rows before save {before}, after save and 2 reopens {ledger_lines()}")
                m = re.search(r"/opportunities/(\d+)", url)
                page.goto(B + "/research/ideas?q=survival%20knife&group=firearms-survival")
                page.locator("form[action='/ui/research/ideas/ai'] button").click()
                page.wait_for_load_state(timeout=90000)
                page.locator("form.save-ai-idea button").first.click()
                page.wait_for_load_state()
                dup = " ".join(page.locator(".msg[role=status]").all_inner_texts())
                rec("Q-no-double-save", f"Already saved as video idea {m.group(1)}" in dup, dup[:80])
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(B + f"/opportunities/{m.group(1)}")
                sw = page.evaluate("document.documentElement.scrollWidth")
                rec("Q-phone-saved-idea", sw <= 392, f"scrollWidth {sw}")
                page.screenshot(path=str(OUT / "q04_phone_saved_idea.png"))
                page.set_viewport_size({"width": 1366, "height": 900})
        else:
            rec("Q-claude-ideas", a.no_ai, "AI press skipped" if a.no_ai else "no Claude button")

        rec("Q-console", not errors, "; ".join(errors)[:120] or "0 console errors")
        rec("Q-no-5xx", not bad, "; ".join(bad)[:120] or "no 5xx")
        br.close()
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)} PASS, {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
