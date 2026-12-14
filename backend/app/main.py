"""FastAPI app: JSON API under /api, a minimal server-rendered dashboard at /."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .analyzers.performance import channel_video_performance, derived_approved, public_dict
from .api.routes import get_session, router
from .collectors.youtube_client import MissingApiKey
from .config import get_settings
from .logging_setup import configure_logging
from .migrate import upgrade_to_head
from .models import Channel, ResearchJob
from .services.channels import add_owned_channel
from .services.collection import collect_tracked_channels
from .services.runtime import build_client, build_quota

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def create_app(run_migrations: bool = True) -> FastAPI:
    configure_logging(get_settings().log_level)
    if run_migrations:
        upgrade_to_head()
    app = FastAPI(title="YouTube Intelligence Engine", version="0.1.0")
    app.include_router(router)

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, msg: str | None = None, session: Session = Depends(get_session)):
        q = build_quota()
        quota = {b: {"used": q.used_today(b), "budget": q.budgets[b]} for b in q.budgets}
        return templates.TemplateResponse(request, "dashboard.html", {
            "channels": session.scalars(select(Channel).order_by(Channel.added_at)).all(),
            "jobs": session.scalars(select(ResearchJob).order_by(ResearchJob.id.desc()).limit(10)).all(),
            "quota": quota, "msg": msg, "has_key": bool(get_settings().youtube_api_key),
        })

    @app.get("/channels/{channel_id}", response_class=HTMLResponse)
    def channel_page(request: Request, channel_id: int, session: Session = Depends(get_session)):
        ch = session.get(Channel, channel_id)
        if ch is None:
            return RedirectResponse("/?msg=Channel+not+found", status_code=303)
        approved = derived_approved()
        perf = [public_dict(p, approved) for p in channel_video_performance(session, channel_id, include_derived=approved)]
        return templates.TemplateResponse(request, "channel.html", {"ch": ch, "perf": perf, "derived": approved})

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
        return RedirectResponse(f"/?msg={quote(msg[:300])}", status_code=303)

    @app.post("/ui/channels/{channel_id}/toggle")
    def ui_toggle(channel_id: int, session: Session = Depends(get_session)):
        ch = session.get(Channel, channel_id)
        if ch:
            ch.is_enabled = not ch.is_enabled
        return RedirectResponse("/", status_code=303)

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
        return RedirectResponse(f"/?msg={quote(msg[:300])}", status_code=303)

    return app


