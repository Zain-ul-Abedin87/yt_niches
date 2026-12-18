"""Video Lab: stored videos that match a research context, inside a publish-date window.

Shows what YouTube returned and when it was collected: title, channel, publish time, and the raw
public view / like / comment counts of the newest stored snapshot. No views-per-day, no outlier or
"viral" label, no prediction (those are derived metrics, off until Google approves them). The order
is a plain sort the owner picks (newest, or most views as YouTube reported them).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Channel, Video, VideoSnapshot
from .research_context import ResearchContext, _rank, _tags
from .semantic import get_backend

WINDOWS = {"1h": ("Last hour", timedelta(hours=1)), "6h": ("Last 6 hours", timedelta(hours=6)),
           "12h": ("Last 12 hours", timedelta(hours=12)), "24h": ("Last 24 hours", timedelta(hours=24)),
           "48h": ("Last 48 hours", timedelta(hours=48)), "7d": ("Last 7 days", timedelta(days=7)),
           "14d": ("Last 14 days", timedelta(days=14)), "30d": ("Last 30 days", timedelta(days=30)),
           "custom": ("Custom dates", None)}
SORTS = {"newest": "Newest first", "views": "Most views (as YouTube reported them)"}
SCAN = 8000


class WindowError(ValueError):
    pass


@dataclass
class LabRow:
    video: Video
    band: str
    owned: bool
    snapshot: VideoSnapshot | None


def window_bounds(window: str, start: str = "", end: str = "", now: datetime | None = None):
    now = now or datetime.now(timezone.utc)
    if window not in WINDOWS:
        raise WindowError(f"Unknown window {window!r}")
    if window != "custom":
        return now - WINDOWS[window][1], now
    try:
        a = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
        b = datetime.fromisoformat(end).replace(tzinfo=timezone.utc) + timedelta(days=1)
    except ValueError as exc:
        raise WindowError("Custom dates need a start and an end date (YYYY-MM-DD).") from exc
    if b <= a:
        raise WindowError("The end date must be on or after the start date.")
    return a, b


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def video_lab(session: Session, ctx: ResearchContext, window: str = "7d", *, start: str = "", end: str = "",
              sort: str = "newest", now: datetime | None = None, limit: int = 100,
              country: str = "", fmt: str = "") -> list[LabRow]:
    """country: the channel's own declared country (two-letter codes, or "unknown"); ValueError when invalid."""
    from .niche_tables import country_matches, parse_countries
    lo, hi = window_bounds(window, start, end, now)
    countries = parse_countries(country, "Channel country")
    if not ctx.queries or not ctx.allowed_channel_ids:
        return []
    ids_ok = list(ctx.allowed_channel_ids)
    if countries:
        ids_ok = [cid for cid, ctry in session.execute(select(Channel.id, Channel.country)
                                                       .where(Channel.id.in_(ids_ok)))
                  if country_matches(ctry, countries)]
        if not ids_ok:
            return []
    vids = session.scalars(select(Video).where(Video.channel_id.in_(ids_ok))
                           .order_by(Video.published_at.desc()).limit(SCAN)).all()
    vids = [v for v in vids if v.published_at is not None and lo <= _aware(v.published_at) <= hi]
    matches = _rank(get_backend(), ctx, [(v, f"{v.title} {_tags(v.tags)}") for v in vids], limit=len(vids) or 1)
    ids = [m.key.id for m in matches]
    snaps: dict[int, VideoSnapshot] = {}
    if ids:
        newest = (select(VideoSnapshot.video_id, func.max(VideoSnapshot.collected_at).label("t"))
                  .where(VideoSnapshot.video_id.in_(ids)).group_by(VideoSnapshot.video_id).subquery())
        for sn in session.scalars(select(VideoSnapshot).join(
                newest, (VideoSnapshot.video_id == newest.c.video_id) & (VideoSnapshot.collected_at == newest.c.t))):
            snaps[sn.video_id] = sn
    rows = [LabRow(m.key, m.band, m.key.channel_id in ctx.owned_ids, snaps.get(m.key.id)) for m in matches]
    if sort == "views":
        rows.sort(key=lambda r: -(r.snapshot.view_count or 0) if r.snapshot and r.snapshot.view_count is not None
                  else 1)
    else:
        rows.sort(key=lambda r: _aware(r.video.published_at), reverse=True)
    if fmt:  # the person's own format calls on the channels; never guessed
        from . import formats as F
        rows = F.apply(rows, fmt, F.formats_of(session, [r.video.channel_id for r in rows]),
                       key=lambda r: r.video.channel_id)
    return rows[:limit]
