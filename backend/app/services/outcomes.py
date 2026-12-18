"""Performance feedback loop: what happened to a video idea after the owner published it.

The owner links a saved idea (Opportunity) to the video they published from it, by typing its link or id.
The outcome page then shows, side by side with the idea's own hypothesis:
  - public counts this app stored for that video (each with when it was collected and how long after publishing),
  - private YouTube Analytics for it, only when the video belongs to a channel the owner authorized with Google
    sign-in and a fetch has run (views, watch time, average view duration and percentage, impressions and CTR when
    the Reporting API job delivered them).
Nothing is scored, predicted or judged: a value YouTube didn't return is "not available", never 0, and no rate
or ratio is calculated (derived_metrics_approved stays off). Linking never fetches anything from YouTube.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, Opportunity, OpportunityEvent, OwnAnalyticsRow, OwnAnalyticsRun, Video, VideoSnapshot

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_FROM_URL = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})")


class OutcomeError(ValueError):
    pass


def parse_video_id(raw: str) -> str:
    raw = (raw or "").strip()
    if _ID.match(raw):
        return raw
    m = _FROM_URL.search(raw)
    if m:
        return m.group(1)
    raise OutcomeError("Paste the video's link (youtube.com/watch?v=…, youtu.be/…, /shorts/…) or its 11-character id.")


def link(session: Session, opp: Opportunity, raw: str, now: datetime | None = None) -> str:
    vid = parse_video_id(raw)
    before = opp.published_video_id
    opp.published_video_id = vid
    opp.published_linked_at = now or datetime.now(timezone.utc)
    session.add(OpportunityEvent(opportunity_id=opp.id, field="published_video_id", old_value=before,
                                 new_value=vid, note="linked to the published video"))
    session.flush()
    return vid


def unlink(session: Session, opp: Opportunity) -> None:
    if opp.published_video_id:
        session.add(OpportunityEvent(opportunity_id=opp.id, field="published_video_id",
                                     old_value=opp.published_video_id, new_value=None, note="unlinked"))
    opp.published_video_id = None
    opp.published_linked_at = None
    session.flush()


@dataclass
class Outcome:
    video_id: str
    video: Video | None = None
    channel: Channel | None = None
    owned: bool = False
    snapshots: list[dict] = field(default_factory=list)      # public counts as collected
    private: dict | None = None                              # latest private analytics row for the video
    private_period: str = ""
    notes: list[str] = field(default_factory=list)


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def outcome(session: Session, opp: Opportunity) -> Outcome | None:
    if not opp.published_video_id:
        return None
    o = Outcome(opp.published_video_id)
    o.video = session.scalar(select(Video).where(Video.youtube_video_id == opp.published_video_id))
    if o.video is None:
        o.notes.append("This video isn't stored yet. The daily collection of your own channels stores it once it is "
                       "public, or collect your channel on its page (the quota cost is shown first).")
        return o
    o.channel = session.get(Channel, o.video.channel_id)
    o.owned = bool(o.channel and o.channel.is_owned)
    if not o.owned:
        o.notes.append("This video is on a channel not marked as yours. Only public counts are shown; private "
                       "analytics are never read for channels you don't own.")
    pub = _aware(o.video.published_at)
    for s in session.scalars(select(VideoSnapshot).where(VideoSnapshot.video_id == o.video.id)
                             .order_by(VideoSnapshot.collected_at)):
        col = _aware(s.collected_at)
        hours = (col - pub).total_seconds() / 3600 if pub and col else None
        o.snapshots.append({"collected_at": col, "hours_after": hours, "views": s.view_count,
                            "likes": s.like_count, "comments": s.comment_count})
    if o.owned and o.channel is not None:
        row = session.execute(
            select(OwnAnalyticsRow, OwnAnalyticsRun)
            .join(OwnAnalyticsRun, OwnAnalyticsRun.id == OwnAnalyticsRow.run_id)
            .where(OwnAnalyticsRow.youtube_channel_id == o.channel.youtube_channel_id,
                   OwnAnalyticsRow.report == "top_videos", OwnAnalyticsRow.dim_value == o.video.youtube_video_id)
            .order_by(OwnAnalyticsRun.id.desc()).limit(1)).first()
        if row is not None:
            r, run = row
            o.private = {k: getattr(r, k, None) for k in (
                "views", "estimated_minutes_watched", "average_view_duration", "average_view_percentage",
                "subscribers_gained", "subscribers_lost", "video_thumbnail_impressions",
                "video_thumbnail_impressions_ctr")}
            o.private_period = f"{run.start_date} to {run.end_date}"
        else:
            o.notes.append("No private analytics stored for this video. They appear after you authorize this "
                           "channel with Google sign-in and a fetch includes the video (top videos of the period). "
                           "YouTube Analytics data arrives 48-72 hours late.")
    return o
