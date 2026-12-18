"""Crawl a tester copy the way a tester sees it and flag technical or admin text on tester-facing pages.

python scripts/tester_exposure_crawl.py --name qa-tech --url http://qa-tech.localhost:8101 [--headed]
Reads the tester's password from data/testers/<name>.json; writes docs/audit/<dir>/tester_exposure_<name>.json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.services import tester_access as T  # noqa: E402


class _Saving:  # the settings a tester copy runs with (tester-serve): saving on
    tester_can_save = True
# Text a non-technical tester should never be shown.
PATTERNS = {
    "cli": re.compile(r"python -m|backend\.app\.cli|\bcli\.py\b|init-db|tester-(create|serve)|\bpip install\b"),
    "env": re.compile(r"\.env\b|YTI_[A-Z_]+|ANTHROPIC_API_KEY|YOUTUBE_API_KEY"),
    "paths": re.compile(r"[A-Z]:\\|data[/\\][\w.-]+\.db|\byti\.db\b|sqlite:///"),
    "secrets": re.compile(r"AIza[0-9A-Za-z_-]{20,}|sk-ant-[0-9A-Za-z_-]{10,}|ya29\.[0-9A-Za-z_-]+"),
    "provider": re.compile(r"claude-(haiku|sonnet|opus)-[\w.-]+|\bmodel id\b", re.I),
}
SKIP = re.compile(r"^/(static|favicon|ui/|logout)|\.(png|jpg|svg|css|js|ico)$")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", default=str(ROOT / "docs" / "audit" / "2026-12-19-phase1"))
    ap.add_argument("--max", type=int, default=160)
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    cfg = json.loads((ROOT / "data" / "testers" / f"{a.name}.json").read_text(encoding="utf-8"))
    base = a.url.rstrip("/")
    dead: dict[str, set] = {}
    seen, todo, findings, status, errors = set(), deque(["/", "/research", "/niches", "/keywords"]), [], {}, []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=not a.headed)
        ctx = b.new_context(http_credentials={"username": a.name, "password": cfg["password"]},
                            viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"{page.url} {m.text}") if m.type == "error"
                and "403" not in m.text else None)
        def scan(path):
            text = page.locator("body").inner_text()
            for kind, rx in PATTERNS.items():
                for m in rx.finditer(text):
                    ctx_txt = text[max(0, m.start() - 60):m.end() + 60].replace("\n", " ")
                    findings.append({"page": path, "kind": kind, "match": m.group(0), "context": ctx_txt})

        # The first thing a tester reads: the privacy policy. Scan it, then agree like a tester would.
        page.goto(base + "/privacy")
        scan("/privacy")
        privacy_is_tester_version = page.locator("#tester-privacy").count() == 1
        page.locator("form[action='/ui/privacy/accept'] button").click()
        page.wait_for_load_state()
        seen.add("/privacy")
        while todo and len(seen) < a.max:
            path = todo.popleft()
            if path in seen:
                continue
            seen.add(path)
            r = page.goto(base + path)
            status[path] = r.status if r else 0
            if r and r.status == 200 and "/privacy" in page.url and path != "/privacy":
                findings.append({"page": path, "kind": "gate", "match": "redirected to privacy", "context": ""})
            elif r and r.status == 200:
                scan(path)
                # visible buttons whose form a tester's copy refuses: they only lead to "Not available"
                for act in page.eval_on_selector_all(
                        "form[method=post], form[method=POST]",
                        "fs => fs.filter(f => getComputedStyle(f).display !== 'none' && (f.offsetParent !== null || f.closest('details'))).map(f => f.getAttribute('action'))"):
                    act_path = urlsplit(urljoin(base + path, act or path)).path
                    if not T.save_allowed(act_path, _Saving):
                        dead.setdefault(re.sub(r"/\d+", "/N", act_path), set()).add(path.split("?")[0])
                for href in page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))"):
                    u = urlsplit(urljoin(base + path, href))
                    if u.netloc != urlsplit(base).netloc:
                        continue
                    nxt = u.path + (("?" + u.query) if u.query and len(u.query) < 80 else "")
                    if not SKIP.search(u.path) and nxt not in seen:
                        todo.append(nxt)
        b.close()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    by_status = {}
    for k, v in status.items():
        by_status.setdefault(str(v), []).append(k)
    res = {"tester": a.name, "pages": len(seen), "privacy_is_tester_version": privacy_is_tester_version, "status": {k: len(v) for k, v in by_status.items()},
           "refused": by_status.get("403", []), "errors_5xx": [k for k, v in status.items() if v >= 500],
           "findings": findings, "console": errors[:20],
           "blocked_forms": {k: sorted(v) for k, v in sorted(dead.items())}}
    (out / f"tester_exposure_{a.name}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("pages", "privacy_is_tester_version", "status", "errors_5xx")}))
    kinds = {}
    for f in findings:
        kinds.setdefault((f["kind"], f["page"].split("?")[0]), f["match"])
    for (k, pth), m in sorted(kinds.items()):
        print(f"  {k:9} {pth:45} {m}")
    print("console errors:", len(errors))
    print("forms a tester sees that only lead to 'Not available':")
    for k, v in sorted(dead.items()):
        print(f"  {k:45} on {len(v)} page(s), e.g. {sorted(v)[:3]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
