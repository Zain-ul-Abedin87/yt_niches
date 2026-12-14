"""Channel-relative performance metrics computed from our own snapshots.

Definitions (shown in the dashboard so nobody mistakes them for YouTube data):
- outlier_ratio = video's latest views / median latest views of the same
  channel's *mature* videos (published >= MATURE_AFTER_DAYS ago), excluding itself.
- daily_view_velocity = view delta between the two most recent snapshots,
  scaled to 24h. Needs at least two snapshots, i.e. two collection days.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Video, VideoSnapshot

MATURE_AFTER_DAYS = 14
MIN_BASELINE_VIDEOS = 5
CONFIDENT_BASELINE_VIDEOS = 15


@dataclass
class VideoPerformance:
    youtube_video_id: str
    title: str
    published_at: datetime | None
    age_days: float | None
    views: int | None
    outlier_ratio: float | None
    baseline_median_views: float | None
    baseline_size: int
    daily_view_velocity: float | None
    confidence: str  # none | low | medium
    notes: list[str]


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _last_two(session: Session, video_id: int) -> list[VideoSnapshot]:
    return list(session.scalars(
        select(VideoSnapshot).where(VideoSnapshot.video_id == video_id)
        .order_by(VideoSnapshot.collected_at.desc()).limit(2)
    ))


def channel_video_performance(session: Session, channel_id: int, now: datetime | None = None) -> list[VideoPerformance]:
    now = now or datetime.now(timezone.utc)
    videos = session.scalars(select(Video).where(Video.channel_id == channel_id)).all()
    latest: dict[int, list[VideoSnapshot]] = {v.id: _last_two(session, v.id) for v in videos}

    def views_of(v: Video) -> int | None:
        snaps = latest[v.id]
        return snaps[0].view_count if snaps else None

    mature = [
        v for v in videos
        if v.published_at and now - _aware(v.published_at) >= timedelta(days=MATURE_AFTER_DAYS)
        and views_of(v) is not None
    ]

    out: list[VideoPerformance] = []
    for v in videos:
        notes: list[str] = []
        views = views_of(v)
        pub = _aware(v.published_at)
        age = (now - pub).total_seconds() / 86400 if pub else None
        baseline = [views_of(m) for m in mature if m.id != v.id]
        baseline = [b for b in baseline if b is not None]
        base_med = median(baseline) if baseline else None

        ratio = None
        if views is not None and base_med and len(baseline) >= MIN_BASELINE_VIDEOS:
            ratio = round(views / base_med, 2)
        else:
            notes.append(f"baseline has {len(baseline)} mature videos (<{MIN_BASELINE_VIDEOS})")
        if age is not None and age < MATURE_AFTER_DAYS:
            notes.append("video younger than baseline videos; ratio understates it")

        snaps = latest[v.id]
        velocity = None
        if len(snaps) == 2 and snaps[0].view_count is not None and snaps[1].view_count is not None:
            hours = (_aware(snaps[0].collected_at) - _aware(snaps[1].collected_at)).total_seconds() / 3600
            if hours >= 1:
                velocity = round((snaps[0].view_count - snaps[1].view_count) / hours * 24, 1)
        else:
            notes.append("velocity needs two snapshots")

        if ratio is None:
            conf = "none"
        elif len(baseline) >= CONFIDENT_BASELINE_VIDEOS:
            conf = "medium"  # never "high": one channel's history is a thin sample
        else:
            conf = "low"

        out.append(VideoPerformance(
            youtube_video_id=v.youtube_video_id, title=v.title, published_at=pub,
            age_days=round(age, 1) if age is not None else None, views=views,
            outlier_ratio=ratio, baseline_median_views=base_med, baseline_size=len(baseline),
            daily_view_velocity=velocity, confidence=conf, notes=notes,
        ))
    out.sort(key=lambda p: (p.outlier_ratio is None, -(p.outlier_ratio or 0)))
    return out
