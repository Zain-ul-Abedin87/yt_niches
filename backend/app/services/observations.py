"""Raw dated observations of a channel's videos, laid side by side by collection date.

Each cell is the raw view count YouTube returned at that collection, exactly as stored.
Nothing is subtracted, divided, ranked or compared: placing raw values in columns is a
display of stored records, not a derived metric (see docs/POLICY_COMPLIANCE.md)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Video, VideoSnapshot


@dataclass
class VideoObservationRow:
    video: Video
    views: list[int | None]  # one per date in VideoObservations.dates; None = not collected that day


@dataclass
class VideoObservations:
    dates: list[date]  # UTC collection dates, oldest first
    rows: list[VideoObservationRow]


def video_observations(session: Session, channel_id: int, *, max_dates: int = 7,
                       max_videos: int = 50) -> VideoObservations:
    """Newest uploads first; the latest `max_dates` UTC days on which any of them was collected.
    Where a video was collected twice on one day, the later record of that day is shown."""
    videos = list(session.scalars(select(Video).where(Video.channel_id == channel_id)
                                  .order_by(Video.published_at.desc()).limit(max_videos)))
    if not videos:
        return VideoObservations([], [])
    by_video: dict[int, dict[date, int | None]] = {v.id: {} for v in videos}
    snaps = session.scalars(select(VideoSnapshot).where(VideoSnapshot.video_id.in_(list(by_video)))
                            .order_by(VideoSnapshot.collected_at))
    all_dates: set[date] = set()
    for s in snaps:
        d = s.collected_at.date()
        by_video[s.video_id][d] = s.view_count  # later rows of the same day replace earlier ones
        all_dates.add(d)
    dates = sorted(all_dates)[-max_dates:]
    rows = [VideoObservationRow(v, [by_video[v.id].get(d) for d in dates]) for v in videos]
    return VideoObservations(dates, rows)


def tracking_quota_estimate(n_channels: int, uploads_per_channel: int) -> int:
    """Daily API units the collection spends on n tracked channels (quota planning, not a
    YouTube metric): channels.list 1 per 50 channels, then per channel one playlistItems
    page and one videos.list call per 50 uploads."""
    if n_channels <= 0:
        return 0
    pages = -(-uploads_per_channel // 50)
    return -(-n_channels // 50) + n_channels * pages * 2
