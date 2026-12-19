"""Competitor upload monitoring (Phase 4): the public uploads of channels you follow, from stored rows only.

Two times are kept apart on every row: when YouTube says the video was published, and when this app collected
it. Views are "at collection": the public count on the newest stored snapshot, with its own time. Collection is
scheduled or pressed, never real time, so a video published a minute ago appears only after the next run.
No growth, CTR, retention, revenue, prediction or outlier score is computed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Channel, ResearchGroup, Video, VideoSnapshot, WatchItem, utcnow
from . import watchlist as W

WINDOWS = {
    "1h": ("Last hour", timedelta(hours=1)),
    "6h": ("Last 6 hours", timedelta(hours=6)),
    "12h": ("Last 12 hours", timedelta(hours=12)),
    "24h": ("Last 24 hours", timedelta(hours=24)),
    "48h": ("Last 48 hours", timedelta(hours=48)),
    "7d": ("Last 7 days", timedelta(days=7)),
    "30d": ("Last 30 days", timedelta(days=30)),
}
DEFAULT_WINDOW = "7d"


def _aware(ts):
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


@dataclass
class UploadRow:
    video: Video
    channel: Channel
    niche: str
    published_at: datetime | None
    collected_at: datetime | None        # newest stored snapshot of the video (or when first stored)
    views_at_collection: int | None
    first_seen_at: datetime | None
    is_new: bool                          # collected after you last opened these updates

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video.youtube_video_id}"


def _niche_of(item: WatchItem | None, ch: Channel, group: ResearchGroup | None) -> str:
    if item is not None and item.note:
        return item.note[:60]
    return ch.niche_label or ch.candidate_niche or ch.category_label or (group.name if group else "Not set")


def followed_uploads(session: Session, group: ResearchGroup | None, window: str = DEFAULT_WINDOW, *,
                     now: datetime | None = None, channel_id: int | None = None) -> list[UploadRow]:
    now = now or utcnow()
    if window not in WINDOWS:
        raise ValueError(f"Choose one of: {', '.join(WINDOWS)}")
    items = {i.channel_id: i for i in W.items(session, group) if i.kind == "channel" and i.channel_id}
    if channel_id is not None:
        items = {k: v for k, v in items.items() if k == channel_id}
    if not items:
        return []
    since = now - WINDOWS[window][1]
    vids = list(session.scalars(select(Video).where(Video.channel_id.in_(list(items)),
                                                    Video.published_at >= since, Video.published_at <= now + timedelta(minutes=5))
                                .order_by(Video.published_at.desc()).limit(500)))
    if not vids:
        return []
    latest = dict(session.execute(select(VideoSnapshot.video_id, func.max(VideoSnapshot.collected_at))
                                  .where(VideoSnapshot.video_id.in_([v.id for v in vids]))
                                  .group_by(VideoSnapshot.video_id)).all())
    views = {}
    for vid, at in latest.items():
        views[vid] = session.scalar(select(VideoSnapshot.view_count).where(
            VideoSnapshot.video_id == vid, VideoSnapshot.collected_at == at).limit(1))
    chans = {c.id: c for c in session.scalars(select(Channel).where(Channel.id.in_(list(items))))}
    rows = []
    for v in vids:
        it = items.get(v.channel_id)
        seen_mark = _aware(it.seen_at) if it else None
        first = _aware(v.first_seen_at)
        rows.append(UploadRow(video=v, channel=chans[v.channel_id], niche=_niche_of(it, chans[v.channel_id], group),
                              published_at=_aware(v.published_at), collected_at=_aware(latest.get(v.id)) or first,
                              views_at_collection=views.get(v.id), first_seen_at=first,
                              is_new=bool(first and (seen_mark is None or first > seen_mark))))
    return rows


def mark_seen(session: Session, group: ResearchGroup | None, now: datetime | None = None) -> int:
    now = now or utcnow()
    n = 0
    for i in W.items(session, group):
        if i.kind == "channel":
            i.seen_at = now
            n += 1
    return n


def last_collected(session: Session, group: ResearchGroup | None) -> datetime | None:
    ids = W.followed_channel_ids(session, group)
    if not ids:
        return None
    return _aware(session.scalar(select(func.max(Channel.last_scanned_at)).where(Channel.id.in_(ids))))
