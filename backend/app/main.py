"""FastAPI app: JSON API under /api, server-rendered dashboard pages from ui.py."""
from __future__ import annotations

from urllib.parse import quote, urlsplit

from fastapi import Depends, FastAPI, Form
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy.orm import Session

from .api.research_routes import router as research_router
from .api.routes import get_session, router
from .collectors.youtube_client import MissingApiKey
from .config import get_settings
from .logging_setup import configure_logging
from .migrate import upgrade_to_head
from .models import Channel
from .services.channels import add_owned_channel
from .services.collection import collect_tracked_channels
from .services.runtime import build_client
from .ui import router as ui_router


def _hostname(host_header: str) -> str:
    """Host header without the port; keeps IPv6 brackets ("[::1]:8000" -> "[::1]")."""
    h = host_header.strip().lower()
    if h.startswith("["):
        return h[: h.find("]") + 1] if "]" in h else h
    return h.rsplit(":", 1)[0] if ":" in h else h


def create_app(run_migrations: bool = True) -> FastAPI:
    configure_logging(get_settings().log_level)
    if run_migrations:
        upgrade_to_head()
    app = FastAPI(title="YouTube Intelligence Engine", version="0.1.0")
    app.include_router(router)
    app.include_router(research_router)
    app.include_router(ui_router)

    # Developer Policies III.A.2: agree to the privacy policy before using the dashboard.
    @app.middleware("http")
    async def privacy_gate(request, call_next):
        path = request.url.path
        open_paths = ("/privacy", "/ui/privacy/accept", "/api", "/docs", "/openapi.json", "/redoc")
        if get_settings().require_privacy_acceptance and not path.startswith(open_paths):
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
        allowed = {h.strip().lower() for h in get_settings().allowed_hosts.split(",") if h.strip()}
        if _hostname(request.headers.get("host", "")) not in allowed:
            return PlainTextResponse("Host not allowed. See YTI_ALLOWED_HOSTS.", status_code=400)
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
        ch = session.get(Channel, channel_id)
        if ch:
            ch.is_enabled = not ch.is_enabled
        return RedirectResponse("/my-channels", status_code=303)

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


