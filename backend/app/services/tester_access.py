"""Access for outside testers (for example through an ngrok tunnel). Off unless the owner sets both
YTI_TESTER_PASSWORD (12+ characters) and, for a tunnel address, YTI_TESTER_HOSTS.

A tester:
- must give the password (HTTP Basic; any user name), and is slowed down after repeated wrong tries;
- can look at the research pages and switch the research group (a cookie), nothing else;
- can't change data, start searches or collections, or reach settings, automation, private analytics,
  the raw JSON API or the API docs;
- accepts the privacy policy for themselves (a cookie), never in the owner's name.

The owner on 127.0.0.1 / localhost is unchanged. A request that reaches a local address through a proxy
(X-Forwarded-For and the like, which a tunnel adds) is never taken for the owner.
"""
from __future__ import annotations

import base64
import binascii
import secrets
import threading
import time
from pathlib import Path

MIN_PASSWORD = 12
REALM = 'Basic realm="yt_niches test copy", charset="UTF-8"'
PRIVACY_COOKIE = "yti_tester_privacy"
FORWARD_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded", "x-real-ip",
                   "ngrok-skip-browser-warning")
CLOSED_PREFIXES = ("/api", "/docs", "/redoc", "/openapi.json", "/settings", "/automation",
                   "/my-channels/private", "/ai-admin")
OPEN_POSTS = ("/ui/group", "/ui/privacy/accept")
MAX_FAILURES = 10
LOCKOUT_SECONDS = 600

_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


def reset_failures() -> None:
    with _lock:
        _failures.clear()


def tester_hosts(settings) -> set[str]:
    return {h.strip().lower() for h in (settings.tester_hosts or "").split(",") if h.strip()}


def personal_database(settings) -> bool:
    """True when the dashboard runs on the owner's own database (the default data/yti.db). Testers are never
    shown it; tester access needs a separate database file (docs/TESTER_ACCESS.md)."""
    import os
    from ..config import REPO_ROOT, Settings
    prefix = "sqlite:///"
    url, default = settings.database_url, Settings.model_fields["database_url"].default
    if not url.startswith(prefix) or url[len(prefix):] in ("", ":memory:"):
        return False
    raw = Path(url[len(prefix):])
    mine = raw if raw.is_absolute() else REPO_ROOT / raw
    personal = REPO_ROOT / default[len(prefix):]
    return os.path.normcase(os.path.abspath(mine)) == os.path.normcase(os.path.abspath(personal))


def enabled(settings) -> bool:
    return len(settings.tester_password or "") >= MIN_PASSWORD and not personal_database(settings)


def forwarded(headers) -> bool:
    return any(h in headers for h in FORWARD_HEADERS)


def classify(host: str, headers, settings, local_hosts: set[str]) -> str:
    """'owner', 'tester', 'off' (tester access asked for but not switched on) or 'unknown_host'."""
    if host in tester_hosts(settings):
        return "tester" if enabled(settings) else "off"
    if host in local_hosts:
        if forwarded(headers):
            return "tester" if enabled(settings) else "off"
        return "owner"
    return "unknown_host"


def client_key(request) -> str:
    """The address the lockout counts wrong passwords against.

    Behind one proxy (ngrok), the proxy appends the address it saw to X-Forwarded-For, so the LAST entry is
    the real one. The first entry is whatever the caller sent: keying on it let anyone dodge the lockout by
    sending a new X-Forwarded-For with every guess (audit 18 Dec 2026, BUG-13)."""
    fwd = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in fwd.split(",") if p.strip()]
    if parts:
        return parts[-1]
    return request.client.host if request.client else "?"


def locked_out(key: str) -> bool:
    now = time.monotonic()
    with _lock:
        tries = [t for t in _failures.get(key, []) if now - t < LOCKOUT_SECONDS]
        _failures[key] = tries
        return len(tries) >= MAX_FAILURES


def note_failure(key: str) -> None:
    with _lock:
        _failures.setdefault(key, []).append(time.monotonic())


def password_ok(header: str | None, settings) -> bool:
    if not header or not header.lower().startswith("basic "):
        return False
    try:
        raw = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    _, _, given = raw.partition(":")
    return secrets.compare_digest(given.encode("utf-8"), (settings.tester_password or "").encode("utf-8"))


def closed_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") or (p == "/api" and path.startswith("/api")) for p in CLOSED_PREFIXES)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport"
content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:36rem;margin:3rem auto;padding:0 1rem;line-height:1.5}}</style>
</head><body><h1>{title}</h1><p>{text}</p><p><a href="/">Back to the dashboard</a></p></body></html>"""


def page(title: str, text: str) -> str:
    return PAGE.format(title=title, text=text)
