"""Emerging channel discovery: user-entered searches -> new channels, recorded with evidence.

What this does
- Runs search.list only for queries the user typed in (DiscoveryQuery.created_by == "user").
  It never writes queries of its own (no queries made from channel titles).
- Records every result as a DiscoveryHit: which query, when, which video and channel,
  and the position the API returned it at. That is the evidence trail.
- A channel seen for the first time is stored with tracking_status "discovered"
  and classification "unclassified". Nothing is labelled a competitor automatically.
- Channels and videos are deduplicated by their YouTube IDs.

What it does not do (Developer Policies III.E.4.h; docs/POLICY_COMPLIANCE.md)
- No growth rates, differences, averages, scores or rankings. Raw observations only.
- No "recently created" / "actively publishing" thresholds. The user filters on dates
  they choose (see list_emerging) instead.

Quota per run: 1 search unit per query (search bucket), plus ceil(new+refreshed
channels / 50) channels.list units and ceil(videos / 50) videos.list units.
"""
from __future__ import annotations

import re

import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..collectors.quota import QuotaBudgetExceeded, QuotaExhaustedByGoogle
from ..collectors.youtube_client import YouTubeApiError, YouTubeClient
from ..models import (
    Alert, Channel, ChannelFormat, ChannelGroupLink, ChannelLabel, ChannelSnapshot, DiscoveryEvent, DiscoveryHit, DiscoveryQuery,
    FeaturedCheck, FeaturedLink, Niche, ResearchJob, Video, VideoSnapshot, utcnow,
)
from .channels import apply_channel_resource, snapshot_from_resource
from .collection import _is_recent, _latest_snapshot_time, _start_job, upsert_video
from .parsing import parse_dt, parse_int

log = logging.getLogger(__name__)

SCHEDULES = ("manual", "daily", "weekly")
# search.list `order` values offered. viewCount is YouTube's own ordering, not a ranking by this tool.
ORDERS = ("relevance", "date", "viewCount")
# search.list `videoDuration`: YouTube's own buckets (short < 4 min, medium 4-20 min, long > 20 min).
VIDEO_DURATIONS = ("short", "medium", "long")
# How long after the last run a scheduled query is due again. Slightly under the
# nominal period so a task that fires a few minutes early still runs.
DUE_AFTER = {"daily": timedelta(hours=20), "weekly": timedelta(days=6, hours=12)}
MAX_QUERY_LENGTH = 256

NO_GROWTH_YET = ("Historical evidence is not yet sufficient to confirm growth.")
GROWTH_DISABLED = ("Growth is not calculated: differences, rates and scores stay switched off until "
                   "Google approves derived metrics for this tool.")


class InvalidQuery(ValueError):
    pass


# ---- configuration ---------------------------------------------------------
def get_or_create_niche(session: Session, name: str, description: str | None = None,
                        group_id: int | None = None) -> Niche:
    """group_id: put a new (or still ungrouped) niche in that research group. A niche is never
    placed in a group because of its name."""
    name = (name or "").strip()
    if not name:
        raise InvalidQuery("Niche name is empty.")
    niche = session.scalar(select(Niche).where(Niche.name == name))
    if niche is None:
        niche = Niche(name=name, description=description, group_id=group_id)
        session.add(niche)
        session.flush()
    else:
        if description and not niche.description:
            niche.description = description
        if group_id and niche.group_id is None:
            niche.group_id = group_id
    return niche


def _group_id(session: Session, group) -> int | None:
    if group in (None, "", "all"):
        return None
    from .groups import GroupError, get_group
    try:
        return get_group(session, group).id
    except GroupError as exc:
        raise InvalidQuery(str(exc)) from exc


def add_query(
    session: Session, query_text: str, *, niche: str | None = None, region_code: str | None = "US",
    relevance_language: str | None = "en", published_within_days: int | None = 30,
    max_results: int = 25, order: str = "relevance", schedule: str = "manual",
    video_duration: str | None = None, group: str | int | None = None,
) -> tuple[DiscoveryQuery, bool]:
    """Store a user-entered query. Returns (query, created). Same text+region+language = same query.
    group: optional research group. Without one (and without a grouped niche) the query is global
    research: it runs the same way and needs no owned channel."""
    text = " ".join((query_text or "").split())
    if not text:
        raise InvalidQuery("Query is empty.")
    if len(text) > MAX_QUERY_LENGTH:
        raise InvalidQuery(f"Query is longer than {MAX_QUERY_LENGTH} characters.")
    if schedule not in SCHEDULES:
        raise InvalidQuery(f"schedule must be one of {SCHEDULES}")
    if order not in ORDERS:
        raise InvalidQuery(f"order must be one of {ORDERS}")
    video_duration = (video_duration or "").strip() or None
    if video_duration == "any":
        video_duration = None
    if video_duration is not None and video_duration not in VIDEO_DURATIONS:
        raise InvalidQuery(f"video length must be any or one of {VIDEO_DURATIONS}")
    if published_within_days is not None and not 1 <= published_within_days <= 3650:
        raise InvalidQuery("published_within_days must be 1-3650 or empty")
    region_code = (region_code or "").strip().upper() or None
    relevance_language = (relevance_language or "").strip().lower() or None
    if region_code and not (len(region_code) == 2 and region_code.isascii() and region_code.isalpha()):
        raise InvalidQuery(f"Region {region_code!r} is not a two-letter country code (e.g. US, GB).")
    if relevance_language and not re.fullmatch(r"[a-z]{2,3}(-[a-z]{2,4})?", relevance_language):
        raise InvalidQuery(f"Language {relevance_language!r} is not a language code (e.g. en).")
    if niche and len(niche.strip()) > 128:
        raise InvalidQuery("Niche name is longer than 128 characters.")
    existing = session.scalar(select(DiscoveryQuery).where(
        DiscoveryQuery.query_text == text, DiscoveryQuery.region_code.is_(region_code) if region_code is None
        else DiscoveryQuery.region_code == region_code,
        DiscoveryQuery.relevance_language.is_(relevance_language) if relevance_language is None
        else DiscoveryQuery.relevance_language == relevance_language,
    ))
    group_id = _group_id(session, group)
    niche_obj = get_or_create_niche(session, niche, group_id=group_id) if niche else None
    if group_id is None and niche_obj is not None:
        group_id = niche_obj.group_id
    if existing:
        if group_id and existing.group_id is None:
            existing.group_id = group_id
        return existing, False
    q = DiscoveryQuery(
        query_text=text, region_code=region_code, relevance_language=relevance_language,
        published_within_days=published_within_days, max_results=max(1, min(50, max_results)),
        order=order, schedule=schedule, enabled=True, created_by="user", video_duration=video_duration,
        niche_id=niche_obj.id if niche_obj else None, group_id=group_id,
    )
    session.add(q)
    session.flush()
    return q, True


def link_queries(session: Session, query_ids: list[int], niche: str) -> list[DiscoveryQuery]:
    """Put existing saved searches under a niche by name, the same link `add-query --niche` makes.
    It changes only each search's niche link: never its text, region, language, schedule, group or
    stored results, and it runs nothing. A niche named like an Explore Niches category (for example
    "Technology") is what makes the category count the search. Groups stay separate: a search and a
    niche in two different research groups are never linked."""
    name = (niche or "").strip()
    if not name:
        raise InvalidQuery("Niche name is empty.")
    if len(name) > 128:
        raise InvalidQuery("Niche name is longer than 128 characters.")
    ids = list(dict.fromkeys(query_ids))
    if not ids:
        raise InvalidQuery("Give at least one saved search number.")
    found = {q.id: q for q in session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.id.in_(ids)))}
    missing = [i for i in ids if i not in found]
    if missing:
        raise InvalidQuery(f"Saved search not found: {', '.join(f'#{i}' for i in missing)}. Nothing was changed.")
    groups = {found[i].group_id for i in ids}
    if len(groups - {None}) > 1:
        raise InvalidQuery("These searches are in different research groups. Link each group's searches "
                           "separately. Nothing was changed.")
    group_id = next(iter(groups - {None}), None)
    existing = session.scalar(select(Niche).where(Niche.name == name))
    if existing is not None and existing.group_id is not None and group_id is not None \
            and existing.group_id != group_id:
        raise InvalidQuery(f'The niche "{name}" belongs to another research group, so these searches were not '
                           "linked to it. Nothing was changed.")
    niche_obj = get_or_create_niche(session, name, group_id=group_id)
    for i in ids:
        q = found[i]
        q.niche_id = niche_obj.id
        if q.group_id is None and niche_obj.group_id is not None:
            q.group_id = niche_obj.group_id
    session.flush()
    return [found[i] for i in ids]


def _aware(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def due_queries(session: Session, now: datetime | None = None) -> list[DiscoveryQuery]:
    """Enabled daily/weekly queries whose last run is older than their period (operational timing only)."""
    now = now or utcnow()
    out = []
    # Never-run first, then the longest-waiting, so a per-run cap rotates through all queries.
    for q in session.scalars(select(DiscoveryQuery).where(
            DiscoveryQuery.enabled.is_(True), DiscoveryQuery.schedule.in_(("daily", "weekly")))
            .order_by(DiscoveryQuery.last_run_at.is_not(None), DiscoveryQuery.last_run_at, DiscoveryQuery.id)):
        last = _aware(q.last_run_at)
        if last is None or now - last >= DUE_AFTER[q.schedule]:
            out.append(q)
    return out


# ---- running ---------------------------------------------------------------
@dataclass
class DiscoveryResult:
    job_id: int
    status: str
    queries_run: list[str] = field(default_factory=list)
    queries_skipped: list[str] = field(default_factory=list)
    hits_recorded: int = 0
    new_channel_ids: list[str] = field(default_factory=list)
    videos_recorded: int = 0
    errors: list[str] = field(default_factory=list)


def _source_text(q: DiscoveryQuery, when: datetime) -> str:
    parts = [f'search.list q="{q.query_text}"']
    if q.region_code:
        parts.append(f"regionCode={q.region_code}")
    if q.relevance_language:
        parts.append(f"relevanceLanguage={q.relevance_language}")
    parts.append(f"order={q.order}")
    if q.video_duration:
        parts.append(f"videoDuration={q.video_duration}")
    return ", ".join(parts) + f" on {when.strftime('%Y-%m-%d %H:%M')} UTC"


def run_discovery(
    session: Session, client: YouTubeClient, *, query_ids: list[int] | None = None,
    force: bool = False, now: datetime | None = None,
) -> DiscoveryResult:
    """Run the given queries (or all due scheduled ones). Skips a query that already ran
    in the last 20 hours unless force=True, so repeated clicks don't spend quota."""
    job = _start_job(session, "discovery")
    result = DiscoveryResult(job_id=job.id, status="running")
    now = now or utcnow()
    try:
        if query_ids is None:
            queries = due_queries(session, now)
        else:
            queries = list(session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.id.in_(query_ids))))
        quota_stopped = False
        failed_queries = 0
        hit_video_ids: dict[str, str] = {}  # video -> channel
        first_source: dict[str, tuple[str, str | None]] = {}  # channel -> (source text, niche)
        encounters: list[dict] = []  # one per channel per query run: becomes a DiscoveryEvent
        for q in queries:
            if not q.enabled or q.created_by != "user":
                result.queries_skipped.append(f"{q.query_text} (disabled)")
                continue
            last = _aware(q.last_run_at)
            if not force and last is not None and now - last < DUE_AFTER["daily"]:
                result.queries_skipped.append(f"{q.query_text} (ran {last:%Y-%m-%d %H:%M} UTC)")
                continue
            published_after = None
            if q.published_within_days:
                published_after = (now - timedelta(days=q.published_within_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
            try:
                items = client.search_videos(
                    q.query_text, max_results=q.max_results, region_code=q.region_code,
                    relevance_language=q.relevance_language, published_after=published_after, order=q.order,
                    video_duration=q.video_duration)
            except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
                # Search quota is its own bucket: stop searching, but still record the channels
                # the queries that already ran found (channels.list uses the default bucket).
                session.rollback()
                result.errors.append(f"Quota stop: {exc}")
                quota_stopped = True
                break
            except YouTubeApiError as exc:  # one bad query (e.g. HTTP 400) must not stop the others
                session.rollback()
                result.errors.append(f'"{q.query_text}" ({q.region_code or "any region"}): {exc}')
                failed_queries += 1
                continue
            seen_here: set[str] = set()
            met_here: set[str] = set()
            for pos, item in enumerate(items, start=1):
                vid = item["id"]["videoId"]
                sn = item.get("snippet") or {}
                cid = sn.get("channelId")
                if not cid or vid in seen_here:
                    continue
                seen_here.add(vid)
                session.add(DiscoveryHit(
                    query_id=q.id, job_id=job.id, youtube_video_id=vid, youtube_channel_id=cid,
                    video_title=sn.get("title"), video_published_at=parse_dt(sn.get("publishedAt")),
                    result_position=pos, observed_at=now))
                result.hits_recorded += 1
                hit_video_ids[vid] = cid
                first_source.setdefault(cid, (_source_text(q, now), q.niche.name if q.niche else None))
                if cid not in met_here:
                    met_here.add(cid)
                    encounters.append(dict(
                        youtube_channel_id=cid, method="search", query_id=q.id, query_text=q.query_text,
                        source_detail=_source_text(q, now), youtube_video_id=vid, region_code=q.region_code,
                        relevance_language=q.relevance_language, group_id=q.group_id,
                        candidate_niche=q.niche.name if q.niche else None))
            q.last_run_at = now
            session.commit()
            result.queries_run.append(q.query_text)

        _record_channels_and_videos(session, client, hit_video_ids, first_source, now, result)
        record_discovery_events(session, encounters, now, result.new_channel_ids)
        _mark_off_topic(session, result.new_channel_ids, now,
                        touched_ids=[e["youtube_channel_id"] for e in encounters])
        if failed_queries and not result.queries_run and not quota_stopped:
            result.status = "failed"
        else:
            result.status = "partial" if result.errors else "succeeded"
    except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
        session.rollback()
        result.status = "partial"
        result.errors.append(f"Quota stop: {exc}")
    except YouTubeApiError as exc:
        session.rollback()
        result.status = "failed"
        result.errors.append(str(exc))
    except Exception as exc:
        session.rollback()
        result.status = "failed"
        result.errors.append(repr(exc))
        log.exception("discovery failed")
    finally:
        job = session.get(ResearchJob, result.job_id)
        assert job is not None
        job.status = result.status
        job.finished_at = utcnow()
        job.items_processed = result.hits_recorded
        job.error_summary = "\n".join(result.errors) or None
        job.detail_json = json.dumps({k: v for k, v in result.__dict__.items() if k != "errors"})
        session.commit()
    return result


def _mark_off_topic(session: Session, new_ids: list[str], now: datetime,
                    touched_ids: list[str] | None = None) -> None:
    """New channels whose every search hit fails the deterministic relevance check get the system
    label likely_off_topic, and their 'new channel' alert is marked read so it doesn't count as news.
    Known channels this run met again are checked again with all their hits, so a new on-topic hit
    takes the system label off and an all-off-topic record puts it on. Only plain 'discovered'
    channels with no label of the owner's are rechecked; owned, tracked, reviewed or owner-labelled
    channels are left as they are. The channel and its evidence stay stored either way."""
    from .relevance import assess_channels, label_off_topic
    new = set(new_ids)
    known = [c for c in dict.fromkeys(touched_ids or []) if c not in new]
    ids = list(session.scalars(select(Channel.id).where(Channel.youtube_channel_id.in_(list(new))))) if new else []
    if known:
        mine = set(session.scalars(select(ChannelLabel.channel_id).where(ChannelLabel.set_by == "user")))
        ids += [c.id for c in session.scalars(select(Channel).where(
            Channel.youtube_channel_id.in_(known), Channel.is_owned.is_(False),
            Channel.tracking_status == "discovered")) if c.id not in mine]
    if not ids:
        return
    verdicts = assess_channels(session, ids)
    changed = [v for v in verdicts if v.hits]
    if changed:
        label_off_topic(session, changed)
    off = [v.channel.id for v in verdicts if v.off_topic and v.channel.youtube_channel_id in new]
    if off:
        for a in session.scalars(select(Alert).where(Alert.alert_type == "new_channel", Alert.read_at.is_(None),
                                                     Alert.channel_id.in_(off))):
            a.read_at = now
    session.commit()


def record_discovery_events(session: Session, encounters: list[dict], now: datetime,
                            new_channel_ids: list[str]) -> int:
    """Append one DiscoveryEvent per encounter whose channel is stored, in the order met.
    A channel's first event in this run is marked was_new when the run created it. New channels
    get the automatic labels newly_discovered + pending_review, a candidate niche taken from the
    owner's search (never from the channel's name) and a 'discovered' history row. Nothing about a
    channel already known is relabelled; it only gains another event (the duplicate check)."""
    from .groups import log_event
    if not encounters:
        return 0
    ids = list(dict.fromkeys(e["youtube_channel_id"] for e in encounters))
    by_id = {c.youtube_channel_id: c for c in session.scalars(select(Channel).where(Channel.youtube_channel_id.in_(ids)))}
    new = set(new_channel_ids)
    first_done: set[str] = set()
    n = 0
    for e in encounters:
        ch = by_id.get(e["youtube_channel_id"])
        if ch is None:  # not returned by channels.list (deleted / terminated): nothing to attach to
            continue
        is_new = ch.youtube_channel_id in new and ch.youtube_channel_id not in first_done
        session.add(DiscoveryEvent(channel_id=ch.id, observed_at=now, was_new=is_new, **e))
        n += 1
        if is_new:
            first_done.add(ch.youtube_channel_id)
            if not ch.is_owned:
                if e.get("candidate_niche") and not ch.candidate_niche:
                    ch.candidate_niche = e["candidate_niche"]
                for lab in ("newly_discovered", "pending_review"):
                    session.add(ChannelLabel(channel_id=ch.id, label=lab, set_by="system",
                                             reason="Set when discovery first recorded this channel"))
                log_event(session, ch, "stage", None, "discovered",
                          reason=f"First met by {e['method']}: {e.get('source_detail') or e.get('query_text') or ''}"[:500],
                          by="system")
    session.commit()
    return n


def _record_channels_and_videos(session, client, hit_video_ids, first_source, now, result) -> None:
    if not hit_video_ids:
        return
    known, ignored = _record_channels(
        session, client, list(dict.fromkeys(hit_video_ids.values())), first_source, now, result)

    wanted = [v for v, c in hit_video_ids.items() if c in known and c not in ignored]
    for item in client.videos_by_ids(wanted):
        cid = (item.get("snippet") or {}).get("channelId")
        ch = known.get(cid)
        if ch is None:
            continue
        video, _ = upsert_video(session, ch, item, now)
        if not _is_recent(_latest_snapshot_time(session, VideoSnapshot, VideoSnapshot.video_id, video.id), now):
            st = item.get("statistics") or {}
            session.add(VideoSnapshot(
                video_id=video.id, collected_at=now, view_count=parse_int(st.get("viewCount")),
                like_count=parse_int(st.get("likeCount")), comment_count=parse_int(st.get("commentCount"))))
        result.videos_recorded += 1
    session.commit()


def _record_channels(session, client, channel_ids, first_source, now, result):
    """channels.list (1 unit per 50) for channels not observed in the last 20 h. New ones are
    stored as 'discovered' with their source text and an in-app alert. Ignored channels are
    never fetched. Returns (known channels by ID, ignored IDs)."""
    known = {c.youtube_channel_id: c for c in session.scalars(
        select(Channel).where(Channel.youtube_channel_id.in_(channel_ids)))}
    ignored = {cid for cid, c in known.items() if c.tracking_status == "ignored"}
    to_fetch = [cid for cid in channel_ids if cid not in ignored and (
        cid not in known or not _is_recent(
            _latest_snapshot_time(session, ChannelSnapshot, ChannelSnapshot.channel_id, known[cid].id), now))]
    for item in client.channels_by_ids(to_fetch):
        cid = item["id"]
        ch = known.get(cid)
        if ch is None:
            source, niche = first_source.get(cid, ("search.list", None))
            ch = Channel(
                youtube_channel_id=cid, title="", is_owned=False, is_enabled=False,
                tracking_status="discovered", classification="unclassified",
                discovered_at=now, discovery_source=source, niche_label=niche,
                source_url=f"https://www.youtube.com/channel/{cid}")
            session.add(ch)
            known[cid] = ch
            result.new_channel_ids.append(cid)
        apply_channel_resource(ch, item)
        ch.snapshots.append(snapshot_from_resource(item))
        ch.last_scanned_at = now
        session.flush()
        if cid in result.new_channel_ids:
            niche_txt = f" in your {ch.niche_label} niche" if ch.niche_label else ""
            session.add(Alert(
                alert_type="new_channel", channel_id=ch.id, delivered_via="in_app",
                message=(f"A new channel has been discovered{niche_txt}: {ch.title}. Its channel and video "
                         f"information has been recorded. {NO_GROWTH_YET}")))
    session.commit()
    return known, ignored


def refresh_observed_channels(session: Session, client: YouTubeClient, now: datetime | None = None) -> int:
    """Daily raw observation (channels.list, 1 unit per 50) for discovered/reviewed channels that
    the full collection does not cover. Keeps the 30-day refresh rule and builds the dated record."""
    now = now or utcnow()
    chans = list(session.scalars(select(Channel).where(
        Channel.is_enabled.is_(False), Channel.tracking_status.in_(("discovered", "reviewed", "tracked")))))
    due = {c.youtube_channel_id: c for c in chans if not _is_recent(
        _latest_snapshot_time(session, ChannelSnapshot, ChannelSnapshot.channel_id, c.id), now)}
    n = 0
    for item in client.channels_by_ids(list(due)):
        ch = due[item["id"]]
        apply_channel_resource(ch, item)
        ch.snapshots.append(snapshot_from_resource(item))
        ch.last_scanned_at = now
        n += 1
    session.commit()
    return n


# ---- reading ---------------------------------------------------------------
EMERGING_STATUSES = ("discovered", "reviewed", "tracked")


@dataclass
class EmergingView:
    channel: Channel
    latest: ChannelSnapshot | None
    observations: list[ChannelSnapshot]
    hits: list[DiscoveryHit]
    videos: list[Video]
    evidence_statement: str
    # Phase 2: lasting discovery history, groups, labels, review stage and market context
    events: list[DiscoveryEvent] = field(default_factory=list)
    links: list[ChannelGroupLink] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    stage: str = "discovered"
    reason: str | None = None
    market: dict = field(default_factory=dict)

    @property
    def first_discovered(self) -> datetime | None:
        return min((e.observed_at for e in self.events), default=self.channel.discovered_at)

    @property
    def latest_discovered(self) -> datetime | None:
        return max((e.observed_at for e in self.events), default=self.channel.discovered_at)


def evidence_statement(ch: Channel, observations: list[ChannelSnapshot]) -> str:
    """Fixed, qualified wording. Never claims growth. Uses whether more than one dated
    record exists (no number is shown); see POLICY_COMPLIANCE.md, open question 9."""
    if len(observations) > 1:
        return ("This channel has multiple dated public observations available. Review the recorded "
                "subscriber and video statistics to evaluate its development. " + GROWTH_DISABLED)
    if not observations:
        return ("No dated observation of this channel is stored yet; the next daily run records one. "
                + GROWTH_DISABLED)
    return "Its channel and video information has been recorded. " + NO_GROWTH_YET + " " + GROWTH_DISABLED


HISTORY_FILTERS = ("none", "single", "multiple")


# Orders the Emerging list may use: our own record date, the title, or YouTube's own creation date.
# Not by subscriber, view or video counts (POLICY_COMPLIANCE.md, "Display order").
EMERGING_SORTS = {"found": "First found (newest first)", "title": "Title (A to Z)",
                  "created": "Channel created (newest first)"}


def list_emerging(
    session: Session, *, niche: str | None = None, status: str | None = None,
    created_on_or_after: date | None = None, uploaded_on_or_after: date | None = None,
    include_ignored: bool = False, group=None, method: str | None = None, region: str | None = None,
    label: str | None = None, classification: str | None = None, candidate_niche: str | None = None,
    discovered_on_or_after: date | None = None, discovered_on_or_before: date | None = None,
    subscribers_min: int | None = None, subscribers_max: int | None = None, history: str | None = None,
    limit: int | None = None, offset: int = 0, videos_min: int | None = None, videos_max: int | None = None,
    hidden_subscribers: str | None = None, sort: str = "found", language: str | None = None,
    created_on_or_before: date | None = None, candidate_subniche: str | None = None,
    views_min: int | None = None, views_max: int | None = None,
    channel_languages: list[str] | None = None, exclude_languages: list[str] | None = None,
    country: str | None = None, fmt: str = "",
) -> list[EmergingView]:
    """Channels that came from discovery. Filters use values the user picks; no thresholds of our own.
    Order: newest discovery first (our own record), then title.

    group: a research group (or its slug). Shows channels the owner linked to that group, and
    channels found by that group's searches that the owner hasn't put in any group. A channel the
    owner assigned to another group stays out. None = all research.
    subscribers_min/max: the user's own range, compared with the latest raw value (hidden counts never match).
    history: none / single / multiple dated observations stored (no number is derived from them).
    hidden_subscribers: channels whose owner hides the subscriber count. "include" keeps them even when a
    subscriber range is set (they can't be compared, and are never treated as 0); "exclude" leaves them out;
    "only" shows just them. None: the old rule (a subscriber range leaves them out, no range keeps them).
    videos_min/max: the user's own range, compared with the latest raw videoCount (unknown never matches).
    views_min/max: the same for the channel's latest raw total viewCount (unknown never matches).
    language: the relevanceLanguage the owner set on the search that found the channel (e.g. "de"). It says
    which language the search asked for, not the channel's language, which YouTube does not report.
    channel_languages / exclude_languages: the channel's own language as YouTube reports it
    (defaultLanguage), or "unknown" when YouTube gives none; see services/languages.py. Never guessed.
    created_on_or_before: with created_on_or_after, YouTube's own channel creation date range.
    candidate_subniche: the owner's own sub-niche label on the channel (set on the review form).
    country: the channel's own country (YouTube snippet.country, set by the channel), e.g. "US", or "unknown"
    for channels that set none. Not the same as region, which is the market the search asked for: a US search
    also returns channels from Canada, Germany or India.
    sort: one of EMERGING_SORTS: "found" (our own discovery date, newest first, the default), "title",
    or "created" (YouTube's own channel creation date, newest first). Never by a YouTube count."""
    from .groups import labels_of, links_of, market_context, resolve_scope, review_stage, shown_labels
    from ..models import ChannelReviewEvent
    grp = resolve_scope(session, group) if not hasattr(group, "slug") else group
    stmt = select(Channel).where(Channel.discovered_at.is_not(None), Channel.is_owned.is_(False))
    if status:
        stmt = stmt.where(Channel.tracking_status == status)
    elif not include_ignored:
        stmt = stmt.where(Channel.tracking_status.in_(EMERGING_STATUSES))
    if niche:
        stmt = stmt.where(Channel.niche_label == niche)
    if candidate_niche:
        stmt = stmt.where(Channel.candidate_niche == candidate_niche)
    if candidate_subniche:
        stmt = stmt.where(Channel.candidate_subniche == candidate_subniche)
    if classification:
        stmt = stmt.where(Channel.classification == classification)
    if country:
        c = country.strip().upper()
        stmt = stmt.where(Channel.country.is_(None) | (Channel.country == "")) if c == "UNKNOWN" \
            else stmt.where(func.upper(Channel.country) == c)
    if created_on_or_after:
        stmt = stmt.where(Channel.channel_created_at >= datetime.combine(
            created_on_or_after, datetime.min.time(), tzinfo=timezone.utc))
    if created_on_or_before:
        stmt = stmt.where(Channel.channel_created_at < datetime.combine(
            created_on_or_before + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
    if grp is not None:
        from sqlalchemy import and_, exists
        linked_here = exists().where(and_(ChannelGroupLink.channel_id == Channel.id, ChannelGroupLink.group_id == grp.id))
        linked_any = exists().where(ChannelGroupLink.channel_id == Channel.id)
        found_here = exists().where(and_(DiscoveryEvent.channel_id == Channel.id, DiscoveryEvent.group_id == grp.id))
        stmt = stmt.where(or_(linked_here, and_(found_here, ~linked_any)))
    if method or region or language or discovered_on_or_after or discovered_on_or_before:
        from sqlalchemy import and_, exists
        cond = [DiscoveryEvent.channel_id == Channel.id]
        if language:
            cond.append(func.lower(DiscoveryEvent.relevance_language) == language.strip().lower())
        if method:
            cond.append(DiscoveryEvent.method == method)
        if region:
            cond.append(DiscoveryEvent.region_code == region.upper())
        if discovered_on_or_after:
            cond.append(DiscoveryEvent.observed_at >= datetime.combine(
                discovered_on_or_after, datetime.min.time(), tzinfo=timezone.utc))
        if discovered_on_or_before:
            cond.append(DiscoveryEvent.observed_at < datetime.combine(
                discovered_on_or_before + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
        stmt = stmt.where(exists().where(and_(*cond)))
    if label:
        from sqlalchemy import and_, exists
        if label in ("confirmed_competitor", "creative_reference"):
            role = "competitor" if label == "confirmed_competitor" else "reference"
            stmt = stmt.where(exists().where(and_(ChannelGroupLink.channel_id == Channel.id, ChannelGroupLink.role == role)))
        elif label != "growth_status_unknown":  # true for every channel while derived metrics are off
            stmt = stmt.where(exists().where(and_(ChannelLabel.channel_id == Channel.id, ChannelLabel.label == label)))
    if fmt:  # the person's own format calls (formats.py); unknown = nobody classified it
        from sqlalchemy import and_, exists
        def is_fmt(value):
            return exists().where(and_(ChannelFormat.channel_id == Channel.id, ChannelFormat.format == value))
        if fmt == "faceless_first":
            stmt = stmt.order_by(~is_fmt("faceless"))
        elif fmt == "unknown":
            stmt = stmt.where(~exists().where(ChannelFormat.channel_id == Channel.id))
        elif fmt in ("faceless", "on_camera", "mixed"):
            stmt = stmt.where(is_fmt(fmt))
    if sort == "title":
        stmt = stmt.order_by(func.lower(Channel.title), Channel.id)
    elif sort == "created":
        stmt = stmt.order_by(Channel.channel_created_at.is_(None), Channel.channel_created_at.desc(), Channel.title)
    else:
        stmt = stmt.order_by(Channel.discovered_at.desc(), Channel.title)
    chans = list(session.scalars(stmt))
    links = links_of(session, [c.id for c in chans])
    labels = labels_of(session, [c.id for c in chans])
    out = []
    from . import languages as L
    for ch in chans:
        if (channel_languages or exclude_languages) and not L.keep(ch.default_language, channel_languages,
                                                                    exclude_languages):
            continue
        obs = list(ch.snapshots)
        latest = obs[-1] if obs else None
        hidden = latest is not None and bool(latest.subscriber_count_hidden)
        if hidden_subscribers == "exclude" and hidden or hidden_subscribers == "only" and not hidden:
            continue
        if subscribers_min is not None or subscribers_max is not None:
            subs = None if latest is None or hidden else latest.subscriber_count
            if hidden and hidden_subscribers in ("include", "only"):
                pass
            elif subs is None or (subscribers_min is not None and subs < subscribers_min) or (
                    subscribers_max is not None and subs > subscribers_max):
                continue
        if videos_min is not None or videos_max is not None:
            vc = latest.video_count if latest is not None else None
            if vc is None or (videos_min is not None and vc < videos_min) or (
                    videos_max is not None and vc > videos_max):
                continue
        if views_min is not None or views_max is not None:
            tv = latest.view_count if latest is not None else None
            if tv is None or (views_min is not None and tv < views_min) or (
                    views_max is not None and tv > views_max):
                continue
        if history == "none" and obs or history == "single" and len(obs) != 1 or history == "multiple" and len(obs) < 2:
            continue
        videos = list(session.scalars(select(Video).where(Video.channel_id == ch.id)
                                      .order_by(Video.published_at.desc()).limit(20)))
        hits = list(session.scalars(select(DiscoveryHit).where(DiscoveryHit.youtube_channel_id == ch.youtube_channel_id)
                                    .order_by(DiscoveryHit.observed_at.desc()).limit(50)))
        if uploaded_on_or_after:
            cutoff = datetime.combine(uploaded_on_or_after, datetime.min.time(), tzinfo=timezone.utc)
            dates = [_aware(v.published_at) for v in videos] + [_aware(h.video_published_at) for h in hits]
            if not any(d and d >= cutoff for d in dates):
                continue
        events = list(session.scalars(select(DiscoveryEvent).where(DiscoveryEvent.channel_id == ch.id)
                                      .order_by(DiscoveryEvent.observed_at.desc(), DiscoveryEvent.id.desc()).limit(100)))
        last_reason = session.scalar(select(ChannelReviewEvent.reason).where(
            ChannelReviewEvent.channel_id == ch.id, ChannelReviewEvent.reason.is_not(None))
            .order_by(ChannelReviewEvent.changed_at.desc(), ChannelReviewEvent.id.desc()).limit(1))
        mine = links.get(ch.id, [])
        out.append(EmergingView(
            ch, latest, obs, hits, videos, evidence_statement(ch, obs), events=events, links=mine,
            labels=shown_labels(labels.get(ch.id, []), mine), stage=review_stage(ch, len(events), labels.get(ch.id, []), mine),
            reason=last_reason, market=market_context(ch, events)))
    if offset or limit is not None:
        out = out[offset:None if limit is None else offset + limit]
    return out


# ---- emerging-channel categories (master prompt P2) ---------------------------------------------
# Each category is a filter on raw stored values with a window YOU choose; this app sets no threshold of its
# own (POLICY_COMPLIANCE.md row 44). A category whose window is not set is reported as "not set", never as
# false. "Verified growing" stays unavailable while derived metrics are off; every channel is then in
# "insufficient growth evidence". None of these categories says a channel is growing.
EMERGING_CATEGORIES = (
    ("newly_discovered", "Newly discovered", "first found by your searches within the last {n} days"),
    ("recently_created", "Recently created", "YouTube says the channel was created within the last {n} days"),
    ("small", "Small", "latest raw subscriber count is at most {n} (hidden counts never match)"),
    ("recently_active", "Recently active", "has a video published within the last {n} days"),
    ("verified_growing", "Verified growing", "needs growth figures, which stay off until Google approves them"),
    ("insufficient_growth_evidence", "Insufficient growth evidence",
     "growth can't be shown from stored data while derived metrics are off"),
)


@dataclass(frozen=True)
class CategoryWindows:
    """The owner's windows. None means "not set"; the category is then not evaluated."""
    discovered_within_days: int | None = None
    created_within_days: int | None = None
    small_max_subscribers: int | None = None
    active_within_days: int | None = None

    def any_set(self) -> bool:
        return any(v is not None for v in (self.discovered_within_days, self.created_within_days,
                                           self.small_max_subscribers, self.active_within_days))


def emerging_categories(view: "EmergingView", windows: CategoryWindows, *, now: datetime | None = None,
                        derived_metrics_approved: bool = False) -> list[dict]:
    """One entry per category: {key, label, applies (True/False/None), rule}. applies None = not set or
    unknown; it is never shown as a yes."""
    now = now or utcnow()
    out = []

    def add(key, label, rule, n, applies):
        out.append({"key": key, "label": label, "applies": applies,
                    "rule": rule.format(n=n) if n is not None else "not set: choose a window"})
    for key, label, rule in EMERGING_CATEGORIES:
        if key == "newly_discovered":
            n = windows.discovered_within_days
            first = _aware(view.first_discovered)
            add(key, label, rule, n, None if n is None or first is None else first >= now - timedelta(days=n))
        elif key == "recently_created":
            n = windows.created_within_days
            created = _aware(view.channel.channel_created_at)
            add(key, label, rule, n, None if n is None or created is None else created >= now - timedelta(days=n))
        elif key == "small":
            n = windows.small_max_subscribers
            latest = view.latest
            known = latest is not None and not latest.subscriber_count_hidden and latest.subscriber_count is not None
            add(key, label, rule, n, None if n is None or not known else latest.subscriber_count <= n)
        elif key == "recently_active":
            n = windows.active_within_days
            dates = [_aware(v.published_at) for v in view.videos] + [_aware(h.video_published_at) for h in view.hits]
            dates = [d for d in dates if d is not None]
            add(key, label, rule, n, None if n is None or not dates else max(dates) >= now - timedelta(days=n))
        elif key == "verified_growing":
            out.append({"key": key, "label": label, "applies": None, "rule": rule if not derived_metrics_approved
                        else "approval recorded, but no growth calculation is built yet"})
        else:
            words = ("no dated observation" if not view.observations else "one dated observation"
                     if len(view.observations) == 1 else "more than one dated observation")
            out.append({"key": key, "label": label, "applies": True, "rule": f"{rule} ({words} stored)"})
    return out


def niche_names(session: Session) -> list[str]:
    names = set(session.scalars(select(Niche.name)))
    names |= {n for n in session.scalars(select(Channel.niche_label).where(Channel.niche_label.is_not(None))) if n}
    return sorted(names)


def hits_for_query(session: Session, query_id: int, limit: int = 200) -> list[DiscoveryHit]:
    return list(session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == query_id)
                                .order_by(DiscoveryHit.observed_at.desc(), DiscoveryHit.result_position)
                                .limit(limit)))


def search_stored_videos(session: Session, text: str, limit: int = 100) -> list[Video]:
    """Local search of collected video titles/descriptions. No API call."""
    like = f"%{text.strip()}%"
    return list(session.scalars(select(Video).where(or_(Video.title.ilike(like), Video.description.ilike(like)))
                                .order_by(Video.published_at.desc()).limit(limit)))


# --- Featured channels -------------------------------------------------------------------
# channelSections.list (1 unit, no OAuth for public channels) returns a channel's page sections.
# A "multipleChannels" section lists up to 100 channel IDs that the channel's owner chose to
# feature. That is the owner's own choice, published on their page: it is not a similarity
# score, and the tool doesn't rank or score it. New IDs are added to Discover Channels as
# "discovered", exactly like channels found by a search you typed.

FEATURED_JOB = "featured"
FEATURED_REFETCH_AFTER = timedelta(hours=20)


@dataclass
class FeaturedResult:
    status: str  # ok | skipped_recent | error | quota
    found: int = 0
    new_channel_ids: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    job_id: int | None = None


def latest_featured_check(session: Session, channel_id: int) -> FeaturedCheck | None:
    return session.scalar(select(FeaturedCheck).where(FeaturedCheck.channel_id == channel_id)
                          .order_by(FeaturedCheck.checked_at.desc()).limit(1))


def check_featured_channels(session: Session, client: YouTubeClient, channel: Channel, *,
                            force: bool = False, now: datetime | None = None) -> FeaturedResult:
    """Record the channels this channel features and add new ones as discovered channels.
    Skips a channel checked in the last 20 hours unless force=True."""
    now = now or utcnow()
    last = latest_featured_check(session, channel.id)
    if last is not None and not force and now - _aware(last.checked_at) < FEATURED_REFETCH_AFTER:
        return FeaturedResult(status="skipped_recent", found=len(last.links))
    job = _start_job(session, FEATURED_JOB)
    result = FeaturedResult(status="ok", job_id=job.id)
    try:
        try:
            ids = client.featured_channel_ids(channel.youtube_channel_id)
        except (QuotaBudgetExceeded, QuotaExhaustedByGoogle):
            raise
        except YouTubeApiError as exc:
            _replace_featured(session, channel, now, [], error=str(exc)[:512])
            result.status = "error"
            result.errors.append(str(exc))
            return result
        _replace_featured(session, channel, now, ids)
        result.found = len(ids)
        source = (f"channelSections.list channelId={channel.youtube_channel_id} (featured channels) "
                  f"on {now.strftime('%Y-%m-%d %H:%M')} UTC")
        if ids:
            _record_channels(session, client, ids, {cid: (source, None) for cid in ids}, now, result)
            record_discovery_events(session, [dict(
                youtube_channel_id=cid, method="featured", source_detail=source) for cid in ids
                if cid != channel.youtube_channel_id], now, result.new_channel_ids)
    except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
        session.rollback()
        result.status = "quota"
        result.errors.append(f"Quota stop: {exc}")
    except Exception as exc:
        session.rollback()
        result.status = "error"
        result.errors.append(repr(exc))
        log.exception("featured-channel check failed")
    finally:
        job = session.get(ResearchJob, result.job_id)
        assert job is not None
        job.status = {"ok": "succeeded", "quota": "partial"}.get(result.status, "failed")
        job.finished_at = utcnow()
        job.items_processed = result.found
        job.error_summary = "\n".join(result.errors) or None
        job.detail_json = json.dumps({"channel": channel.youtube_channel_id, "found": result.found,
                                      "new_channel_ids": result.new_channel_ids})
        session.commit()
    return result


def _replace_featured(session: Session, channel: Channel, now: datetime, ids: list[str],
                      error: str | None = None) -> None:
    for old in session.scalars(select(FeaturedCheck).where(FeaturedCheck.channel_id == channel.id)):
        session.delete(old)
    session.flush()
    check = FeaturedCheck(channel_id=channel.id, checked_at=now, outcome="error" if error else "ok", error=error)
    check.links = [FeaturedLink(youtube_channel_id=cid, position=i) for i, cid in enumerate(ids, start=1)]
    session.add(check)
    session.commit()


@dataclass
class FeaturedRow:
    youtube_channel_id: str
    channel: Channel | None  # None: we hold no details (deleted, ignored before fetch, or not returned)


def featured_rows(session: Session, check: FeaturedCheck | None) -> list[FeaturedRow]:
    if check is None:
        return []
    ids = [l.youtube_channel_id for l in check.links]
    by_id = {c.youtube_channel_id: c for c in session.scalars(
        select(Channel).where(Channel.youtube_channel_id.in_(ids)))} if ids else {}
    return [FeaturedRow(cid, by_id.get(cid)) for cid in ids]


def featured_by(session: Session, youtube_channel_id: str) -> list[Channel]:
    """Stored channels whose newest check lists this channel ID ("featured by")."""
    return list(session.scalars(
        select(Channel).join(FeaturedCheck, FeaturedCheck.channel_id == Channel.id)
        .join(FeaturedLink, FeaturedLink.check_id == FeaturedCheck.id)
        .where(FeaturedLink.youtube_channel_id == youtube_channel_id).order_by(Channel.title)))


def purge_old_featured(session: Session, retention_days: int) -> int:
    """30-day rule: drop checks (and their lists) older than the retention window."""
    cutoff = utcnow() - timedelta(days=retention_days)
    old = list(session.scalars(select(FeaturedCheck).where(FeaturedCheck.checked_at < cutoff)))
    for c in old:
        session.delete(c)
    return len(old)
