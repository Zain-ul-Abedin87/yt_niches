"""Niche channel table and niche Video Lab (Stage 2 spec §11-13, Milestone E).

Both read stored rows only: the saved searches that belong to a category (see niche_radar._queries_for),
the channels and videos those searches returned, and the newest stored YouTube statistics. Nothing is
estimated, scored or predicted. A number YouTube did not give (hidden subscribers, a video that was only
seen in a search and never collected) is shown as missing, never as 0. Your own channels, ignored channels
and channels you marked "not relevant" are left out, the same way as on every other research page.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Channel, DiscoveryHit, Video, VideoSnapshot
from . import languages as L
from .niche_radar import (Category, _hidden_channel_ids, _latest_snapshots, _norm, _queries_for,
                          queries_for_sub_niche)

PER_PAGE = 50
CHANNEL_SORTS = {
    "found": "Newest found first",
    "subs_desc": "Most subscribers",
    "subs_asc": "Fewest subscribers",
    "created_desc": "Newest channel first",
    "created_asc": "Oldest channel first",
    "upload_desc": "Latest stored upload first",
    "name": "Name A-Z",
}
VIDEO_WINDOWS = {"1h": ("Last hour", timedelta(hours=1)), "6h": ("Last 6 hours", timedelta(hours=6)),
                 "12h": ("Last 12 hours", timedelta(hours=12)), "24h": ("Last 24 hours", timedelta(hours=24)),
                 "48h": ("Last 48 hours", timedelta(hours=48)), "7d": ("Last 7 days", timedelta(days=7)),
                 "14d": ("Last 14 days", timedelta(days=14)), "30d": ("Last 30 days", timedelta(days=30)),
                 "60d": ("Last 60 days", timedelta(days=60)), "90d": ("Last 90 days", timedelta(days=90)),
                 "180d": ("Last 180 days", timedelta(days=180)), "365d": ("Last 365 days", timedelta(days=365)),
                 "all": ("Any date", None), "custom": ("Custom dates", None)}
# YouTube's Data API has no field that says a video is a Short. The length filter splits by the stored
# duration only: "short" is 3 minutes or less (YouTube's own upper limit for a Short), "long" is longer.
# A video of 3 minutes or less can still be an ordinary upload, so this is a length, not a format label.
SHORT_MAX_SECONDS = 180
VIDEO_LENGTHS = {"": "Any length", "short": "3 minutes or less (may be a Short)", "long": "Longer than 3 minutes"}
VIDEO_SORTS = {"newest": "Newest first (publish date)", "views": "Most views (lifetime)",
               "longest": "Longest first", "shortest": "Shortest first"}


class TableError(ValueError):
    pass


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _int(raw: str, label: str) -> int | None:
    raw = (raw or "").strip().replace(",", "")
    if not raw:
        return None
    if not raw.isdigit():
        raise TableError(f"{label} must be a whole number, like 1000.")
    return int(raw)


UNKNOWN_COUNTRY = "UNKNOWN"


def parse_countries(raw: str, label: str = "Country") -> list[str]:
    """Two-letter country codes (ISO 3166-1 alpha-2), comma or space separated, e.g. "US, DE", plus the word
    "unknown" for channels that declare no country on YouTube."""
    out = []
    for part in (raw or "").replace(",", " ").split():
        code = part.strip().upper()
        if code != UNKNOWN_COUNTRY and (len(code) != 2 or not code.isalpha()):
            raise TableError(f"{label}: {part!r} isn't a two-letter country code such as US or DE (or \"unknown\").")
        if code not in out:
            out.append(code)
    return out


def country_matches(declared: str | None, countries: list[str]) -> bool:
    """True when the channel's own declared country (YouTube snippet.country) is one of `countries`.
    A blank country matches only "unknown", never a real code: it is never guessed."""
    if not countries:
        return True
    code = (declared or "").strip().upper()
    return (code or UNKNOWN_COUNTRY) in countries


def _date(raw: str, label: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise TableError(f"{label} must be a date like 2026-12-01.") from exc


def _niche_hits(session: Session, cat: Category, group, sub_niche: str = ""):
    """The category's saved searches (optionally one sub-niche's) and what they returned, newest first."""
    queries = _queries_for(session, cat, group)
    if sub_niche:
        sn = next((s for s in cat.sub_niches if _norm(s.name) == _norm(sub_niche)), None)
        if sn is None:
            raise TableError(f"{cat.name} has no sub-niche called {sub_niche!r}.")
        queries = queries_for_sub_niche(cat, queries, sn.name)
    if not queries:
        return queries, []
    hits = session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id.in_([q.id for q in queries]))
                           .order_by(DiscoveryHit.observed_at.desc(), DiscoveryHit.result_position)).all()
    return queries, hits


def _shown_channels(session: Session, hits) -> dict[str, Channel]:
    hidden = _hidden_channel_ids(session)
    yt_ids = {h.youtube_channel_id for h in hits}
    out = {}
    for c in session.scalars(select(Channel).where(Channel.youtube_channel_id.in_(yt_ids))):
        if c.is_owned or c.tracking_status == "ignored" or c.id in hidden:
            continue
        out[c.youtube_channel_id] = c
    return out


# ---------------------------------------------------------------- channel table

@dataclass
class ChannelRow:
    channel: Channel
    subscribers: int | None
    subscribers_hidden: bool
    views: int | None
    videos: int | None
    stats_date: datetime | None
    first_found: datetime
    earliest_upload: datetime | None
    latest_upload: datetime | None
    language: str
    examples: list[tuple[str, str]] = field(default_factory=list)  # (video id, title) from the searches
    labels: list[str] = field(default_factory=list)
    stored_videos: int = 0
    top_video: TopVideo | None = None

    @property
    def history_complete(self) -> bool:
        """True when this app has stored at least as many of the channel's videos as YouTube's own public
        video count says it has, so the earliest stored upload is the channel's first public upload.
        Otherwise the earliest stored upload is only the oldest one collected here."""
        return bool(self.videos is not None and self.videos > 0 and self.stored_videos >= self.videos)


@dataclass
class TopVideo:
    """The stored video of this channel with the highest view count in its newest stored statistics.
    Only videos this app collected are compared; it is not necessarily the channel's most viewed video."""
    youtube_video_id: str
    title: str
    views: int
    published_at: datetime | None
    stats_date: datetime


def top_videos(session: Session, channel_ids: list[int]) -> dict[int, TopVideo]:
    """Per channel, the stored video with the most views in its newest stored snapshot (no API call)."""
    out: dict[int, TopVideo] = {}
    if not channel_ids:
        return out
    newest = (select(VideoSnapshot.video_id, func.max(VideoSnapshot.id).label("sid"))
              .group_by(VideoSnapshot.video_id).subquery())
    rows = session.execute(
        select(Video, VideoSnapshot).join(newest, newest.c.video_id == Video.id)
        .join(VideoSnapshot, VideoSnapshot.id == newest.c.sid)
        .where(Video.channel_id.in_(channel_ids), VideoSnapshot.view_count.is_not(None))).all()
    for v, sn in rows:
        cur = out.get(v.channel_id)
        if cur is None or sn.view_count > cur.views:
            out[v.channel_id] = TopVideo(v.youtube_video_id, v.title or v.youtube_video_id, int(sn.view_count),
                                         v.published_at, sn.collected_at)
    return out


@dataclass
class ChannelTable:
    rows: list[ChannelRow]
    total: int
    page: int
    pages: int
    n_queries: int
    errors: list[str]


def niche_channels(session: Session, cat: Category, group=None, *, q: str = "", sub_niche: str = "",
                   min_subs: str = "", max_subs: str = "", created_after: str = "", created_before: str = "",
                   language: str = "", sort: str = "found", page: int = 1, per_page: int = PER_PAGE,
                   country: str = "", min_views: str = "", max_views: str = "", min_videos: str = "",
                   max_videos: str = "", fmt: str = "") -> ChannelTable:
    from .groups import labels_of
    errors: list[str] = []

    def take(fn, raw, label):
        try:
            return fn(raw, label)
        except (TableError, ValueError) as exc:
            errors.append(str(exc))  # explained on the page; that one filter is not applied
            return None
    lo = take(_int, min_subs, "Minimum subscribers")
    hi = take(_int, max_subs, "Maximum subscribers")
    ca = take(_date, created_after, "Created after")
    cb = take(_date, created_before, "Created before")
    langs = take(L.parse_list, language, "Channel language") or []
    vlo = take(_int, min_views, "Minimum channel views")
    vhi = take(_int, max_views, "Maximum channel views")
    nlo = take(_int, min_videos, "Minimum public videos")
    nhi = take(_int, max_videos, "Maximum public videos")
    countries = take(parse_countries, country, "Country") or []
    queries, hits = _niche_hits(session, cat, group, sub_niche)
    shown = _shown_channels(session, hits)
    first: dict[str, datetime] = {}
    examples: dict[str, list[tuple[str, str]]] = {}
    order: list[str] = []
    for h in hits:  # newest first
        if h.youtube_channel_id not in shown:
            continue
        if h.youtube_channel_id not in first:
            order.append(h.youtube_channel_id)
        first[h.youtube_channel_id] = h.observed_at  # ends as the oldest observation
        ex = examples.setdefault(h.youtube_channel_id, [])
        if len(ex) < 3 and all(v != h.youtube_video_id for v, _ in ex):
            ex.append((h.youtube_video_id, h.video_title or h.youtube_video_id))
    chans = [shown[y] for y in order]
    ids = [c.id for c in chans]
    snaps = _latest_snapshots(session, ids)
    span: dict[int, tuple[datetime | None, datetime | None]] = {}
    counts: dict[int, int] = {}
    if ids:
        for cid, a, b, n in session.execute(select(Video.channel_id, func.min(Video.published_at),
                                                   func.max(Video.published_at), func.count(Video.id))
                                            .where(Video.channel_id.in_(ids)).group_by(Video.channel_id)):
            span[cid] = (a, b)
            counts[cid] = int(n or 0)
    tops = top_videos(session, ids)
    labels = labels_of(session, ids) if ids else {}
    needle = _norm(q)
    rows = []
    for c in chans:
        sn = snaps.get(c.id)
        hid = bool(sn and sn.subscriber_count_hidden)
        subs = None if (sn is None or hid) else sn.subscriber_count
        row = ChannelRow(c, subs, hid, sn.view_count if sn else None, sn.video_count if sn else None,
                         sn.collected_at if sn else None, first[c.youtube_channel_id],
                         span.get(c.id, (None, None))[0], span.get(c.id, (None, None))[1],
                         L.channel_language(c.default_language), examples.get(c.youtube_channel_id, []),
                         labels.get(c.id, []), counts.get(c.id, 0), tops.get(c.id))
        if needle and needle not in _norm(" ".join([c.title or "", c.handle or "",
                                                     *[t for _, t in row.examples]])):
            continue
        # a range on subscribers leaves out channels whose count is hidden or not collected: it can't be checked
        if (lo is not None or hi is not None) and subs is None:
            continue
        if lo is not None and subs < lo or hi is not None and subs > hi:
            continue
        created = c.channel_created_at.date() if c.channel_created_at else None
        if (ca or cb) and created is None:
            continue
        if ca and created < ca or cb and created > cb:
            continue
        if langs and not L.keep(c.default_language, langs, None):
            continue
        # country is what the channel itself declares on YouTube (often blank): blank never matches a country
        if not country_matches(c.country, countries):
            continue
        # ranges on channel views or video count leave out channels whose counts weren't collected
        if (vlo is not None or vhi is not None) and row.views is None:
            continue
        if vlo is not None and row.views < vlo or vhi is not None and row.views > vhi:
            continue
        if (nlo is not None or nhi is not None) and row.videos is None:
            continue
        if nlo is not None and row.videos < nlo or nhi is not None and row.videos > nhi:
            continue
        rows.append(row)
    key = {
        "subs_desc": lambda r: (r.subscribers is None, -(r.subscribers or 0)),
        "subs_asc": lambda r: (r.subscribers is None, r.subscribers or 0),
        "created_desc": lambda r: (r.channel.channel_created_at is None,
                                   -(_aware(r.channel.channel_created_at).timestamp()
                                     if r.channel.channel_created_at else 0)),
        "created_asc": lambda r: (r.channel.channel_created_at is None,
                                  _aware(r.channel.channel_created_at).timestamp()
                                  if r.channel.channel_created_at else 0),
        "upload_desc": lambda r: (r.latest_upload is None,
                                  -(_aware(r.latest_upload).timestamp() if r.latest_upload else 0)),
        "name": lambda r: _norm(r.channel.title or r.channel.handle or ""),
    }.get(sort)
    if key:
        rows.sort(key=key)
    if fmt:  # the person's own faceless / on camera / mixed calls; never guessed
        from . import formats as F
        rows = F.apply(rows, fmt, F.formats_of(session, [r.channel.id for r in rows]), key=lambda r: r.channel.id)
    total = len(rows)
    pages = max(1, -(-total // per_page))
    page = min(max(1, page), pages)
    return ChannelTable(rows[(page - 1) * per_page: page * per_page], total, page, pages, len(queries), errors)


# ---------------------------------------------------------------- niche Video Lab

@dataclass
class VideoRow:
    youtube_video_id: str
    title: str
    channel: Channel
    published_at: datetime | None
    found_at: datetime
    video: Video | None            # None when the video was only seen in a search, never collected
    snapshot: VideoSnapshot | None
    language: str

    @property
    def views(self) -> int | None:
        return self.snapshot.view_count if self.snapshot else None

    @property
    def stats_date(self) -> datetime | None:
        return self.snapshot.collected_at if self.snapshot else None

    @property
    def duration(self) -> int | None:
        return self.video.duration_seconds if self.video else None

    @property
    def thumbnail(self) -> str:
        """The stored thumbnail address, or "" when none was collected. No address is built from
        the video id, so the page never contacts a YouTube image server for a missing thumbnail."""
        if self.video is not None and self.video.thumbnail_url:
            return self.video.thumbnail_url
        return ""


def video_window(window: str, start: str = "", end: str = "", now: datetime | None = None):
    now = now or datetime.now(timezone.utc)
    if window not in VIDEO_WINDOWS:
        raise TableError(f"Unknown time window {window!r}.")
    if window == "all":
        return None, None
    if window != "custom":
        return now - VIDEO_WINDOWS[window][1], now
    a, b = _date(start, "Start date"), _date(end, "End date")
    if a is None or b is None:
        raise TableError("Custom dates need a start and an end date (YYYY-MM-DD).")
    if b < a:
        raise TableError("The end date must be on or after the start date.")
    return (datetime(a.year, a.month, a.day, tzinfo=timezone.utc),
            datetime(b.year, b.month, b.day, tzinfo=timezone.utc) + timedelta(days=1))


def video_language(v: Video | None) -> str:
    """The video's own language setting from YouTube (audio language first), or unknown. Never guessed."""
    if v is None:
        return L.UNKNOWN
    return L.channel_language(v.default_audio_language or v.default_language)


def niche_videos(session: Session, cat: Category, group=None, *, window: str = "7d", start: str = "",
                 end: str = "", sort: str = "newest", sub_niche: str = "", language: str = "",
                 now: datetime | None = None, limit: int = 200, min_views: str = "", max_views: str = "",
                 min_minutes: str = "", max_minutes: str = "", length: str = "",
                 country: str = "", fmt: str = "") -> list[VideoRow]:
    lo, hi = video_window(window, start, end, now)
    langs = L.parse_list(language, "Video language")
    countries = parse_countries(country, "Channel country")
    if length not in VIDEO_LENGTHS:
        raise TableError(f"Unknown length {length!r}: use short, long or leave it empty.")
    vlo, vhi = _int(min_views, "Minimum views"), _int(max_views, "Maximum views")
    mlo, mhi = _int(min_minutes, "Minimum minutes"), _int(max_minutes, "Maximum minutes")
    for a, b, what in ((vlo, vhi, "views"), (mlo, mhi, "minutes")):
        if a is not None and b is not None and b < a:
            raise TableError(f"The maximum {what} must be at least the minimum.")
    _, hits = _niche_hits(session, cat, group, sub_niche)
    shown = _shown_channels(session, hits)
    seen: dict[str, DiscoveryHit] = {}
    for h in reversed(hits):  # oldest first: keep when each video was first found
        if h.youtube_channel_id in shown and h.youtube_video_id not in seen \
                and country_matches(shown[h.youtube_channel_id].country, countries):
            seen[h.youtube_video_id] = h
    stored = {v.youtube_video_id: v for v in session.scalars(
        select(Video).where(Video.youtube_video_id.in_(list(seen))))} if seen else {}
    rows = []
    for vid, h in seen.items():
        v = stored.get(vid)
        pub = _aware(v.published_at if v is not None and v.published_at else h.video_published_at)
        if lo is not None and (pub is None or not lo <= pub < hi):
            continue
        lang = video_language(v)
        if langs and not L.keep(lang if lang != L.UNKNOWN else None, langs, None):
            continue
        rows.append(VideoRow(vid, (v.title if v is not None and v.title else h.video_title) or vid,
                             shown[h.youtube_channel_id], pub, h.observed_at, v, None, lang))
    ids = [r.video.id for r in rows if r.video is not None]
    if ids:
        newest = (select(VideoSnapshot.video_id, func.max(VideoSnapshot.collected_at).label("t"))
                  .where(VideoSnapshot.video_id.in_(ids)).group_by(VideoSnapshot.video_id).subquery())
        snaps = {s.video_id: s for s in session.scalars(select(VideoSnapshot).join(
            newest, (VideoSnapshot.video_id == newest.c.video_id) & (VideoSnapshot.collected_at == newest.c.t)))}
        for r in rows:
            if r.video is not None:
                r.snapshot = snaps.get(r.video.id)
    # Range filters only keep videos whose stored value can be checked: a video seen only in a search
    # (no stored duration or view count) is left out while such a filter is on. The page says so.
    if vlo is not None or vhi is not None:
        rows = [r for r in rows if r.views is not None
                and (vlo is None or r.views >= vlo) and (vhi is None or r.views <= vhi)]
    if mlo is not None or mhi is not None or length:
        def fits(r: VideoRow) -> bool:
            d = r.duration
            if d is None:
                return False
            if mlo is not None and d < mlo * 60 or mhi is not None and d > mhi * 60:
                return False
            if length == "short" and d > SHORT_MAX_SECONDS or length == "long" and d <= SHORT_MAX_SECONDS:
                return False
            return True
        rows = [r for r in rows if fits(r)]
    if sort == "views":
        rows.sort(key=lambda r: (r.views is None, -(r.views or 0)))
    elif sort in ("longest", "shortest"):
        sign = -1 if sort == "longest" else 1
        rows.sort(key=lambda r: (r.duration is None, sign * (r.duration or 0)))
    else:
        rows.sort(key=lambda r: (r.published_at is None, -(r.published_at.timestamp() if r.published_at else 0)))
    if fmt:
        from . import formats as F
        rows = F.apply(rows, fmt, F.formats_of(session, [r.channel.id for r in rows]), key=lambda r: r.channel.id)
    return rows[:limit]
