from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analyzers.performance import channel_video_performance, derived_approved, public_dict
from ..collectors.quota import QuotaBudgetExceeded, QuotaExhaustedByGoogle
from ..collectors.youtube_client import MissingApiKey, YouTubeApiError, YouTubeClient
from ..collectors.youtube_url import UnsupportedUrlError
from ..config import get_settings
from ..db import session_scope
from ..models import Channel, ResearchJob
from ..schemas import ChannelCreate, ChannelOut, ChannelUpdate, JobOut, SnapshotOut
from ..services.channels import ChannelNotFound, add_owned_channel
from ..services.collection import JobAlreadyRunning, collect_tracked_channels
from ..services.runtime import build_client, build_quota

router = APIRouter(prefix="/api")


def get_session() -> Iterator[Session]:
    with session_scope() as s:
        yield s


def get_client() -> YouTubeClient:
    try:
        return build_client()
    except MissingApiKey as exc:
        raise HTTPException(503, str(exc)) from exc


def to_out(ch: Channel) -> ChannelOut:
    out = ChannelOut.model_validate(ch)
    if ch.snapshots:
        out.latest_snapshot = SnapshotOut.model_validate(ch.snapshots[-1])
    return out


@router.get("/channels", response_model=list[ChannelOut])
def list_channels(session: Session = Depends(get_session)):
    return [to_out(c) for c in session.scalars(select(Channel).order_by(Channel.added_at)).all()]


@router.post("/channels", response_model=ChannelOut, status_code=201)
def create_channel(body: ChannelCreate, session: Session = Depends(get_session),
                   client: YouTubeClient = Depends(get_client)):
    try:
        ch, _ = add_owned_channel(session, client, body.url, category_label=body.category_label,
                                  niche_label=body.niche_label, target_markets=body.target_markets)
    except UnsupportedUrlError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ChannelNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
        raise HTTPException(429, str(exc)) from exc
    except YouTubeApiError as exc:
        raise HTTPException(502, str(exc)) from exc
    return to_out(ch)


@router.patch("/channels/{channel_id}", response_model=ChannelOut)
def update_channel(channel_id: int, body: ChannelUpdate, session: Session = Depends(get_session)):
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(404, "channel not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(ch, k, v)
    return to_out(ch)


@router.delete("/channels/{channel_id}", status_code=204)
def delete_channel(channel_id: int, session: Session = Depends(get_session)):
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(404, "channel not found")
    session.delete(ch)


@router.get("/channels/{channel_id}/performance")
def channel_performance(channel_id: int, session: Session = Depends(get_session)):
    if session.get(Channel, channel_id) is None:
        raise HTTPException(404, "channel not found")
    approved = derived_approved()
    return [public_dict(p, approved) for p in channel_video_performance(session, channel_id, include_derived=approved)]


@router.get("/channels/{channel_id}/video-observations")
def channel_video_observations(channel_id: int, dates: int = 7, session: Session = Depends(get_session)):
    """Raw view counts of the channel's latest uploads, one column per UTC collection date. No differences."""
    from ..services.observations import video_observations
    if session.get(Channel, channel_id) is None:
        raise HTTPException(404, "channel not found")
    obs = video_observations(session, channel_id, max_dates=max(1, min(30, dates)))
    return {"dates": [d.isoformat() for d in obs.dates],
            "videos": [{"youtube_video_id": r.video.youtube_video_id, "title": r.video.title,
                        "published_at": r.video.published_at, "views_by_date": r.views} for r in obs.rows],
            "note": "Raw view counts as YouTube returned them on each date. Nothing is subtracted or compared."}


@router.post("/jobs/collect")
def run_collection(session: Session = Depends(get_session), client: YouTubeClient = Depends(get_client)):
    s = get_settings()
    try:
        r = collect_tracked_channels(session, client, recent_uploads=s.recent_uploads_per_channel,
                                     retention_days=s.snapshot_retention_days)
    except JobAlreadyRunning as exc:
        raise HTTPException(409, str(exc)) from exc
    return asdict(r)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(session: Session = Depends(get_session)):
    return session.scalars(select(ResearchJob).order_by(ResearchJob.id.desc()).limit(50)).all()


@router.get("/quota")
def quota_status():
    q = build_quota()
    return {b: {"used": q.used_today(b), "budget": q.budgets[b], "remaining": q.remaining_today(b)}
            for b in q.budgets}
