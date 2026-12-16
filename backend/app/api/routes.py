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
from ..services.channels import ChannelNotFound, OwnershipNotAuthorized, add_owned_channel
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
def list_channels(group: str | None = None, session: Session = Depends(get_session)):
    """group: optional research group slug; only that group's channels are returned."""
    from . import group_scope as GS
    grp = GS.resolve(session, group)
    stmt = select(Channel).order_by(Channel.added_at)
    if grp is not None:
        ids = GS.channel_ids(session, grp)
        stmt = stmt.where(Channel.id.in_(ids or {-1}))
    return [to_out(c) for c in session.scalars(stmt).all()]


@router.post("/channels", response_model=ChannelOut, status_code=201)
def create_channel(body: ChannelCreate, session: Session = Depends(get_session),
                   client: YouTubeClient = Depends(get_client)):
    try:
        ch, _ = add_owned_channel(session, client, body.url, category_label=body.category_label,
                                  niche_label=body.niche_label, target_markets=body.target_markets)
    except OwnershipNotAuthorized as exc:
        session.rollback()
        raise HTTPException(403, str(exc)) from exc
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
def channel_performance(channel_id: int, group: str | None = None, session: Session = Depends(get_session)):
    from . import group_scope as GS
    if session.get(Channel, channel_id) is None:
        raise HTTPException(404, "channel not found")
    GS.require_channel(session, GS.resolve(session, group), channel_id)
    approved = derived_approved()
    return [public_dict(p, approved) for p in channel_video_performance(session, channel_id, include_derived=approved)]


@router.get("/channels/{channel_id}/video-observations")
def channel_video_observations(channel_id: int, dates: int = 7, group: str | None = None,
                               session: Session = Depends(get_session)):
    """Raw view counts of the channel's latest uploads, one column per UTC collection date. No differences."""
    from ..services.observations import video_observations
    from . import group_scope as GS
    if session.get(Channel, channel_id) is None:
        raise HTTPException(404, "channel not found")
    GS.require_channel(session, GS.resolve(session, group), channel_id)
    obs = video_observations(session, channel_id, max_dates=max(1, min(30, dates)))
    return {"dates": [d.isoformat() for d in obs.dates],
            "videos": [{"youtube_video_id": r.video.youtube_video_id, "title": r.video.title,
                        "published_at": r.video.published_at, "views_by_date": r.views} for r in obs.rows],
            "note": "Raw view counts as YouTube returned them on each date. Nothing is subtracted or compared."}


@router.get("/compare")
def compare_channels_api(ids: str, uploads: int = 10, as_of: str | None = None, group: str | None = None,
                         session: Session = Depends(get_session)):
    """Raw side-by-side figures for 2-5 channels (ids=3,7,9), in the given order. No differences or ratios.
    group: every channel must belong to that research group (404 otherwise)."""
    from datetime import date
    from ..services.compare import CompareError, compare_channels, parse_ids
    from . import group_scope as GS
    grp = GS.resolve(session, group)
    if grp is not None:
        try:
            wanted = parse_ids(ids)
        except CompareError as exc:
            raise HTTPException(422, str(exc)) from exc
        outside = [i for i in wanted if i not in GS.channel_ids(session, grp)]
        if outside:
            raise HTTPException(404, f"channel(s) {outside} not found in research group {grp.slug!r}")
    try:
        day = date.fromisoformat(as_of) if as_of else None
    except ValueError as exc:
        raise HTTPException(422, "as_of must be YYYY-MM-DD") from exc
    try:
        cols = compare_channels(session, parse_ids(ids), uploads=uploads, as_of=day)
    except CompareError as exc:
        raise HTTPException(404 if "not found" in str(exc) else 422, str(exc)) from exc

    def snap(sn):
        return None if sn is None else {
            "subscriber_count": None if sn.subscriber_count_hidden else sn.subscriber_count,
            "subscriber_count_hidden": sn.subscriber_count_hidden, "view_count": sn.view_count,
            "video_count": sn.video_count, "collected_at": sn.collected_at}
    return {"as_of": as_of, "channels": [{
        "channel_id": c.channel.id, "youtube_channel_id": c.channel.youtube_channel_id, "title": c.channel.title,
        "owned": c.channel.is_owned, "classification": c.channel.classification, "niche": c.channel.niche_label,
        "country": c.channel.country, "created_at": c.channel.channel_created_at, "observation": snap(c.snapshot),
        "latest_uploads": [{"youtube_video_id": u.video.youtube_video_id, "title": u.video.title,
                            "published_at": u.video.published_at, "duration_seconds": u.video.duration_seconds,
                            "view_count": u.snapshot.view_count if u.snapshot else None,
                            "like_count": u.snapshot.like_count if u.snapshot else None,
                            "comment_count": u.snapshot.comment_count if u.snapshot else None,
                            "collected_at": u.snapshot.collected_at if u.snapshot else None} for u in c.uploads],
    } for c in cols], "note": "Raw public figures with their collection times, in the order requested. "
                              "Nothing is subtracted, divided, averaged or ranked."}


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
