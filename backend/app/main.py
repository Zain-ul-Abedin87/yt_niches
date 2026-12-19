"""FastAPI app: JSON API under /api, server-rendered dashboard pages from ui.py."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import Depends, FastAPI, Form
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from .api.research_routes import router as research_router
from .api.routes import get_session, router
from .collectors.youtube_client import MissingApiKey
from .config import get_settings
from .logging_setup import configure_logging
from .migrate import safe_upgrade_to_head
from .models import Channel
from .services.channels import add_owned_channel
from .services.collection import collect_tracked_channels
from .services.runtime import build_client
from .ui import router as ui_router
from .ui_phase4 import router as phase4_router


def _hostname(host_header: str) -> str:
    """Host header without the port; keeps IPv6 brackets ("[::1]:8000" -> "[::1]")."""
    h = host_header.strip().lower()
    if h.startswith("["):
        return h[: h.find("]") + 1] if "]" in h else h
    return h.rsplit(":", 1)[0] if ":" in h else h


def create_app(run_migrations: bool = True) -> FastAPI:
    configure_logging(get_settings().log_level)
    if run_migrations:
        # Backs the database up first when it needs a migration; refuses to start (MigrationBlocked)
        # rather than migrate without a backup.
        up = safe_upgrade_to_head()
        if up.migrated and up.backup is not None:
            import logging
            logging.getLogger(__name__).warning("Migrated the database from %s to %s; backup made first: %s",
                                                up.from_revision, up.to_revision, up.backup.name)
    app = FastAPI(title="YouTube Intelligence Engine", version="0.1.0")
    app.include_router(router)
    app.include_router(research_router)
    app.include_router(ui_router)
    app.include_router(phase4_router)
    # Stylesheet, script and icons for the dashboard (no build step, no third-party files).
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

    # Basic browser protections, mostly for a tester tunnel: no framing by another site (clickjacking), no
    # content-type guessing, and no page address sent to outside sites in the Referer header.
    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    # Developer Policies III.A.2: agree to the privacy policy before using the dashboard.
    @app.middleware("http")
    async def privacy_gate(request, call_next):
        path = request.url.path
        open_paths = ("/privacy", "/ui/privacy/accept", "/static/", "/api", "/docs", "/openapi.json", "/redoc")
        if get_settings().require_privacy_acceptance and not path.startswith(open_paths):
            from .ui import PRIVACY_VERSION
            if getattr(request.state, "tester", False):
                # A tester agrees for themselves; the owner's acceptance never stands in for them.
                from .services.tester_access import PRIVACY_COOKIE
                if request.cookies.get(PRIVACY_COOKIE) != PRIVACY_VERSION:
                    return RedirectResponse("/privacy", status_code=303)
                return await call_next(request)
            from .db import session_scope
            from .ui import privacy_accepted
            with session_scope() as s:
                if not privacy_accepted(s):
                    return RedirectResponse("/privacy", status_code=303)
        return await call_next(request)

    # Local-server protection. Registered last, so it runs first.
    # 1. Host check: a web page that rebinds its own domain to 127.0.0.1 can't talk to us.
    # 2. Cross-site writes: another website open in the browser can't submit our forms or
    #    call the API (which would spend quota or add records). Same-origin and non-browser
    #    clients (no Origin / Sec-Fetch-Site header) are allowed.
    @app.middleware("http")
    async def local_only(request, call_next):
        from fastapi.responses import HTMLResponse

        from .services import tester_access as T
        settings = get_settings()
        allowed = {h.strip().lower() for h in settings.allowed_hosts.split(",") if h.strip()}
        kind = T.classify(_hostname(request.headers.get("host", "")), request.headers, settings, allowed)
        if kind == "unknown_host":
            return PlainTextResponse("Host not allowed. See YTI_ALLOWED_HOSTS.", status_code=400)
        if kind == "off":
            why = ("Testing from outside this computer is off: this dashboard runs on the owner's own database, "
                   "which is never shown to testers. The owner can start a separate copy; see "
                   "docs/TESTER_ACCESS.md." if T.personal_database(settings) and settings.tester_password else
                   "Testing from outside this computer is off. The owner can switch it on; see "
                   "docs/TESTER_ACCESS.md.")
            return HTMLResponse(T.page("Not available", why), status_code=403)
        request.state.tester = kind == "tester"
        if kind == "tester" and settings.tester_can_save and T.interactive_problems(settings):
            return HTMLResponse(T.page("Not available", "This test copy is not set up safely for saving yet ("
                                       + "; ".join(T.interactive_problems(settings)) + "). The owner can start it "
                                       "with the tester-serve command; see docs/TESTER_ACCESS.md."), status_code=403)
        if kind == "tester":
            key = T.client_key(request)
            if T.locked_out(key):
                return HTMLResponse(T.page("Too many tries", "Too many wrong passwords. Wait ten minutes and "
                                           "try again."), status_code=429)
            if not T.password_ok(request.headers.get("authorization"), settings):
                T.note_failure(key)
                return HTMLResponse(T.page("Password needed", "Enter the test password the owner gave you."),
                                    status_code=401, headers={"WWW-Authenticate": T.REALM})
            path = request.url.path
            if T.closed_path(path):
                return HTMLResponse(T.page("Not available", "This page is not available in the test copy."),
                                    status_code=403)
            if request.method not in ("GET", "HEAD"):
                if path == "/ui/privacy/accept":
                    from .ui import PRIVACY_VERSION
                    resp = RedirectResponse("/start", status_code=303)
                    resp.set_cookie(T.PRIVACY_COOKIE, PRIVACY_VERSION, max_age=30 * 86400, samesite="lax",
                                    httponly=True, secure=True)
                    return resp
                if not T.save_allowed(path, settings):
                    text = ("In your test copy you can save ideas, notes, keyword lists and evidence, research "
                            "topics and channel formats. Searches, collections, AI and settings are switched "
                            "off, so nothing here uses YouTube quota or AI credits."
                            if settings.tester_can_save else
                            "In the test copy you can look around, but changes, searches and collections are "
                            "switched off.")
                    return HTMLResponse(T.page("Not available in the test copy", text), status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            site = request.headers.get("sec-fetch-site")
            origin = request.headers.get("origin")
            if site in ("cross-site", "same-site") or (
                    origin is not None and urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower()):
                return PlainTextResponse("Cross-site request refused.", status_code=403)
        return await call_next(request)

    @app.post("/ui/channels")
    def ui_add_channel(url: str = Form(...), niche_label: str = Form(""), target_markets: str = Form(""),
                       session: Session = Depends(get_session)):
        try:
            ch, created = add_owned_channel(session, build_client(), url,
                                            niche_label=niche_label or None, target_markets=target_markets or None)
            msg = f"{'Added' if created else 'Refreshed'}: {ch.title}"
        except MissingApiKey as exc:
            msg = str(exc)
        except Exception as exc:  # surfaced to the user, not swallowed
            session.rollback()
            msg = f"Could not add channel: {exc}"
        return RedirectResponse(f"/my-channels?msg={quote(msg[:300])}", status_code=303)

    @app.post("/ui/channels/{channel_id}/toggle")
    def ui_toggle(channel_id: int, session: Session = Depends(get_session)):
        # Owned channels only: for other channels, Track / Stop tracking on the channel page decides.
        ch = session.get(Channel, channel_id)
        if ch is None or not ch.is_owned:
            msg = "Only your own channels can be switched on or off here"
        else:
            ch.is_enabled = not ch.is_enabled
            msg = f"{ch.title}: collection {'on' if ch.is_enabled else 'off'}"
        return RedirectResponse(f"/my-channels?msg={quote(msg)}", status_code=303)

    # A dashboard form with a blank required field gets a message on the page, not raw JSON.
    from fastapi.exceptions import RequestValidationError
    from fastapi.exception_handlers import request_validation_exception_handler

    @app.exception_handler(RequestValidationError)
    async def ui_validation(request, exc):
        if request.method == "POST" and request.url.path.startswith("/ui/"):
            fields = sorted({str(e.get("loc", ["", "?"])[-1]) for e in exc.errors()})
            ref = request.headers.get("referer") or ""
            back = urlsplit(ref)
            path = back.path if back.netloc == request.headers.get("host", "") and back.path.startswith("/") \
                and not back.path.startswith("//") else "/"
            msg = quote(f"Please fill in: {', '.join(fields)}")
            return RedirectResponse(f"{path}?msg={msg}", status_code=303)
        return await request_validation_exception_handler(request, exc)

    @app.post("/ui/collect")
    def ui_collect(session: Session = Depends(get_session)):
        s = get_settings()
        try:
            r = collect_tracked_channels(session, build_client(), recent_uploads=s.recent_uploads_per_channel,
                                         retention_days=s.snapshot_retention_days)
            msg = f"Collection {r.status}: {r.channels_scanned} channels, {r.new_videos} new videos"
            if r.errors:
                msg += f", {len(r.errors)} errors"
        except Exception as exc:
            msg = f"Collection failed: {exc}"
        return RedirectResponse(f"/my-channels?msg={quote(msg[:300])}", status_code=303)

    return app


