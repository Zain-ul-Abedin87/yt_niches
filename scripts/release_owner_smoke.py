"""Release: read-only visible smoke test of the owner dashboard on 127.0.0.1:8000 (no saves, no paid calls)."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "docs" / "audit" / "2026-12-19-release" / "screenshots"
PAGES = ["/", "/profile", "/research", "/research?q=survival%20knife", "/research/ideas?q=survival%20knife",
         "/videos", "/keywords", "/niches", "/my-channels", "/competitors", "/opportunities", "/coach", "/settings"]
ok = True
with sync_playwright() as p:
    br = p.chromium.launch(headless="--headed" not in sys.argv, slow_mo=80)
    pg = br.new_page(viewport={"width": 1366, "height": 900})
    errs, bad = [], []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 500 else None)
    for i, path in enumerate(PAGES):
        r = pg.goto("http://127.0.0.1:8000" + path)
        good = r.status == 200 and "/privacy" not in pg.url
        ok &= good
        print(f"[{'PASS' if good else 'FAIL'}] {path} {r.status}")
        if path in ("/", "/research/ideas?q=survival%20knife", "/settings"):
            pg.screenshot(path=str(OUT / f"owner_{i:02d}.png"), full_page=False)
    txt = pg.content()
    print("[INFO] settings shows AI daily limit:", "5.00" in txt, "monthly:", "20.00" in txt)
    print(f"[{'PASS' if not errs else 'FAIL'}] console errors: {len(errs)}"); ok &= not errs
    print(f"[{'PASS' if not bad else 'FAIL'}] 5xx: {len(bad)}"); ok &= not bad
    br.close()
sys.exit(0 if ok else 1)
