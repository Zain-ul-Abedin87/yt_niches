"""Search YouTube now, from the Video Research page, with words the owner types.

One search.list call (1 unit of the separate 100-a-day search bucket) plus the usual
channels.list / videos.list lookups for what it returned. The search is kept as a manual
saved search (Keyword Research), so it can be repeated or scheduled later, and every
result is recorded as evidence with its position, time and query.

What the results page shows: what the API returned, in the API's order, each with the
raw public figures collected in the same run and the time they were collected.
No sorting by figures, no scores, no "small channel" or "Shorts" labels made by this tool.
The only length filter is YouTube's own videoDuration parameter.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..models import Channel, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, Video, VideoSnapshot
from .discovery import DiscoveryResult, add_query, get_or_create_niche, run_discovery

DURATION_LABELS = {None: "any length", "short": "under 4 minutes", "medium": "4 to 20 minutes",
                   "long": "over 20 minutes"}
ORDER_LABELS = {"relevance": "relevance", "date": "newest first", "viewCount": "YouTube's view-count order"}


@dataclass
class LiveSearch:
    query: DiscoveryQuery
    created: bool
    settings_changed: bool
    result: DiscoveryResult | None
    message: str


def live_search(
    session: Session, client: YouTubeClient, text: str, *, niche: str | None = None,
    region_code: str | None = "US", relevance_language: str | None = "en",
    published_within_days: int | None = 30, max_results: int = 25, order: str = "relevance",
    video_duration: str | None = None, again: bool = False, now: datetime | None = None,
) -> LiveSearch:
    """Save (or reuse) the typed search and run it once.

    The same words, region and language are one saved search. If its other settings
    differ from what was typed now, they're updated to the new ones and it runs even if it
    ran in the last 20 hours. With the same settings it doesn't spend quota again within
    20 hours unless again=True; the last results are shown instead.
    Raises InvalidQuery for bad input (nothing is saved then).
    """
    q, created = add_query(session, text, niche=niche, region_code=region_code,
                           relevance_language=relevance_language, published_within_days=published_within_days,
                           max_results=max_results, order=order, schedule="manual",
                           video_duration=video_duration)
    changed = False
    if not created:
        wanted = {"published_within_days": published_within_days, "max_results": max(1, min(50, max_results)),
                  "order": order, "video_duration": None if video_duration in (None, "", "any") else video_duration}
        for name, value in wanted.items():
            if getattr(q, name) != value:
                setattr(q, name, value)
                changed = True
        if niche and q.niche_id is None:
            q.niche_id = get_or_create_niche(session, niche).id
    session.commit()

    if not q.enabled:
        return LiveSearch(q, created, changed, None,
                          f'The saved search "{q.query_text}" is switched off on Keyword Research, so it did not run.')
    result = run_discovery(session, client, query_ids=[q.id], force=again or changed, now=now)
    if result.queries_run:
        msg = (f"Searched YouTube: {result.hits_recorded} results, "
               f"{len(result.new_channel_ids)} channels seen for the first time. 1 search unit used.")
        if changed:
            msg += " The saved search's settings were updated to the ones you just used."
    elif result.queries_skipped:
        msg = ("This exact search already ran in the last 20 hours, so no quota was spent. "
               "Showing those results. Press \"Search again\" to spend 1 search unit on fresh results.")
    else:
        msg = "The search did not run."
    if result.errors:
        msg += f" Problem: {result.errors[0]}"
    return LiveSearch(q, created, changed, result, msg)


@dataclass
class ResultRow:
    position: int | None
    youtube_video_id: str
    title: str | None
    published_at: datetime | None
    youtube_channel_id: str
    channel: Channel | None
    video: Video | None
    video_snapshot: VideoSnapshot | None
    channel_snapshot: ChannelSnapshot | None


@dataclass
class RunResults:
    query: DiscoveryQuery
    observed_at: datetime | None = None
    runs: list[datetime] = field(default_factory=list)  # every stored run of this search, newest first
    rows: list[ResultRow] = field(default_factory=list)


def _latest(session: Session, model, column, value):
    return session.scalar(select(model).where(column == value).order_by(model.collected_at.desc()).limit(1))


def latest_run_results(session: Session, query_id: int, run: int = 0) -> RunResults | None:
    """The results of one stored run of a search (run 0 = newest, 1 = the one before, ...), in the
    API's order, with the newest raw figures stored for each video and channel. None if the search
    doesn't exist."""
    q = session.get(DiscoveryQuery, query_id)
    if q is None:
        return None
    out = RunResults(query=q)
    out.runs = list(session.scalars(select(DiscoveryHit.observed_at).where(DiscoveryHit.query_id == query_id)
                                    .group_by(DiscoveryHit.observed_at)
                                    .order_by(DiscoveryHit.observed_at.desc())))
    if not out.runs:
        return out
    when = out.runs[run] if 0 <= run < len(out.runs) else out.runs[0]
    out.observed_at = when
    hits = session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == query_id,
                                                      DiscoveryHit.observed_at == when)
                           .order_by(DiscoveryHit.result_position, DiscoveryHit.id))
    hits = list(hits)
    videos = {v.youtube_video_id: v for v in session.scalars(
        select(Video).where(Video.youtube_video_id.in_({h.youtube_video_id for h in hits})))}
    channels = {c.youtube_channel_id: c for c in session.scalars(
        select(Channel).where(Channel.youtube_channel_id.in_({h.youtube_channel_id for h in hits})))}
    seen: set[str] = set()
    for h in hits:
        if h.youtube_video_id in seen:
            continue
        seen.add(h.youtube_video_id)
        v, c = videos.get(h.youtube_video_id), channels.get(h.youtube_channel_id)
        out.rows.append(ResultRow(
            position=h.result_position, youtube_video_id=h.youtube_video_id,
            title=(v.title if v else None) or h.video_title, published_at=h.video_published_at,
            youtube_channel_id=h.youtube_channel_id, channel=c, video=v,
            # The newest figures stored for it; the page prints their collection time next to them.
            video_snapshot=_latest(session, VideoSnapshot, VideoSnapshot.video_id, v.id) if v else None,
            channel_snapshot=_latest(session, ChannelSnapshot, ChannelSnapshot.channel_id, c.id) if c else None,
        ))
    return out


def recent_searches(session: Session, limit: int = 15, group=None) -> list[DiscoveryQuery]:
    """Saved searches that have run, most recently run first (for the 'recent searches' list).
    With a research group chosen: that group's searches and searches in no group (global research) only."""
    stmt = select(DiscoveryQuery).where(DiscoveryQuery.last_run_at.is_not(None))
    if group is not None:
        stmt = stmt.where(DiscoveryQuery.group_id.is_(None) | (DiscoveryQuery.group_id == group.id))
    return list(session.scalars(stmt.order_by(DiscoveryQuery.last_run_at.desc()).limit(limit)))

