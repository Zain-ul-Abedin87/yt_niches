"""JSON API for discovery, review, notes, topics, reports and alerts.

Mirrors the dashboard forms so scripts can do the same things. Same rules apply:
- Discovery runs only queries the owner stored. Running one spends 1 unit of the
  search bucket per query; a query that ran in the last 20 hours is skipped unless force=true.
- Nothing here calculates growth, averages, ratios, scores or rankings.
- Records are returned with the time they were collected (30-day retention applies).
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers as ser
from ..collectors.quota import QuotaBudgetExceeded, QuotaExhaustedByGoogle
from ..collectors.youtube_client import YouTubeClient
from ..models import Alert, DiscoveryQuery, Report, ResearchNote, ResearchTopic, utcnow
from ..services.discovery import (
    InvalidQuery, add_query, hits_for_query, list_emerging, run_discovery,
)
from ..services.collection import JobAlreadyRunning
from ..services.markets import add_market_queries, compare_markets, compare_queries
from ..services.reports import REPORT_TYPES, build_report
from ..services.research import (
    NOTE_KINDS, REVIEW_ACTIONS, SUBJECT_TYPES, ResearchError, add_note, classify_channel, create_topic,
    review_channel,
)
from . import group_scope as GS
from .routes import get_client, get_session

router = APIRouter(prefix="/api", tags=["research"])


def _bad(exc: Exception) -> HTTPException:
    msg = str(exc)
    return HTTPException(404 if "not found" in msg else 422, msg)


# ---- discovery queries ----------------------------------------------------------
class QueryCreate(BaseModel):
    query_text: str = Field(min_length=1, max_length=200)
    niche: str | None = Field(default=None, max_length=128)
    region_code: str | None = Field(default="US", max_length=2)
    relevance_language: str | None = Field(default="en", max_length=8)
    published_within_days: int | None = Field(default=30, ge=1, le=3650)
    max_results: int = Field(default=25, ge=1, le=50)
    order: Literal["relevance", "date", "viewCount"] = "relevance"
    schedule: Literal["manual", "daily", "weekly"] = "manual"
    video_duration: Literal["any", "short", "medium", "long"] | None = None


class QueryUpdate(BaseModel):
    schedule: Literal["manual", "daily", "weekly"] | None = None
    enabled: bool | None = None


class DiscoveryRun(BaseModel):
    query_ids: list[int] | None = Field(default=None, description="Empty = all due scheduled queries")
    force: bool = False


@router.get("/discovery/queries")
def list_queries(group: str | None = None, session: Session = Depends(get_session)):
    grp = GS.resolve(session, group)
    stmt = select(DiscoveryQuery).order_by(DiscoveryQuery.id)
    if grp is not None:
        stmt = stmt.where(DiscoveryQuery.id.in_(GS.query_ids(session, grp) or {-1}))
    return [ser.query(q) for q in session.scalars(stmt)]


@router.post("/discovery/queries", status_code=201)
def create_query(body: QueryCreate, session: Session = Depends(get_session)):
    try:
        q, created = add_query(session, body.query_text, niche=body.niche, region_code=body.region_code,
                               relevance_language=body.relevance_language,
                               published_within_days=body.published_within_days, max_results=body.max_results,
                               order=body.order, schedule=body.schedule, video_duration=body.video_duration)
    except InvalidQuery as exc:
        raise _bad(exc) from exc
    return {**ser.query(q), "created": created}


@router.patch("/discovery/queries/{query_id}")
def update_query(query_id: int, body: QueryUpdate, session: Session = Depends(get_session)):
    q = session.get(DiscoveryQuery, query_id)
    if q is None:
        raise HTTPException(404, "query not found")
    if body.schedule is not None:
        q.schedule = body.schedule
    if body.enabled is not None:
        q.enabled = body.enabled
    session.flush()
    return ser.query(q)


@router.get("/discovery/queries/{query_id}/hits")
def query_hits(query_id: int, limit: int = Query(200, ge=1, le=1000), group: str | None = None,
               session: Session = Depends(get_session)):
    grp = GS.resolve(session, group)
    if session.get(DiscoveryQuery, query_id) is None:
        raise HTTPException(404, "query not found")
    hits = hits_for_query(session, query_id, limit)
    if grp is not None:
        if query_id not in GS.query_ids(session, grp):
            raise HTTPException(404, f"query not found in research group {grp.slug!r}")
        foreign = GS.foreign_youtube_ids(session, grp)
        hits = [h for h in hits if h.youtube_channel_id not in foreign]
    return [ser.hit(h) for h in hits]


class MarketQueriesCreate(BaseModel):
    query_text: str = Field(min_length=1, max_length=200)
    markets: list[str] = Field(default=["US", "GB", "CA", "AU", "NZ", "IE"], min_length=1, max_length=20)
    language: str | None = Field(default="en", max_length=8)
    niche: str | None = Field(default=None, max_length=128)
    published_within_days: int | None = Field(default=30, ge=1, le=3650)
    max_results: int = Field(default=25, ge=1, le=50)
    order: Literal["relevance", "date", "viewCount"] = "relevance"
    schedule: Literal["manual", "daily", "weekly"] = "manual"


@router.post("/discovery/markets", status_code=201)
def create_market_queries(body: MarketQueriesCreate, session: Session = Depends(get_session)):
    """Store the same typed search once per market (regionCode). Running them costs 1 search unit each."""
    try:
        pairs = add_market_queries(session, body.query_text, body.markets, language=body.language,
                                   niche=body.niche, published_within_days=body.published_within_days,
                                   max_results=body.max_results, order=body.order, schedule=body.schedule)
        session.commit()
    except InvalidQuery as exc:
        raise _bad(exc) from exc
    return [ser.query(q) | {"created": created} for q, created in pairs]


@router.get("/discovery/markets")
def market_comparison(query_text: str, language: str | None = "en", group: str | None = None,
                      session: Session = Depends(get_session)):
    grp = GS.resolve(session, group)
    try:
        cmp = compare_markets(session, query_text, language, group=group)
    except InvalidQuery as exc:
        raise _bad(exc) from exc
    if grp is not None:
        allowed = GS.query_ids(session, grp)
        cmp.markets = [m for m in cmp.markets if m.query.id in allowed]
        cmp.presence = {}
        for m in cmp.markets:
            for h in m.hits:
                cmp.presence.setdefault(h.youtube_channel_id, {}).setdefault(m.market, h.result_position)
        GS.filter_runs(cmp.markets, cmp.presence, cmp.channels, GS.foreign_youtube_ids(session, grp))
    if not cmp.markets:
        raise HTTPException(404, "no stored search with that text and language")
    return ser.market_comparison(cmp)


@router.get("/discovery/side-by-side")
def side_by_side(ids: list[int] = Query(...), group: str | None = None, session: Session = Depends(get_session)):
    """Latest stored run of 2 to 5 saved searches. Reads stored data only (no quota)."""
    grp = GS.resolve(session, group)
    try:
        sbs = compare_queries(session, ids)
    except InvalidQuery as exc:
        raise _bad(exc) from exc
    if sbs.missing:
        raise HTTPException(404, f"query not found: {sbs.missing}")
    if grp is not None:
        outside = [m.query.id for m in sbs.columns if m.query.id not in GS.query_ids(session, grp)]
        if outside:
            raise HTTPException(404, f"query not found in research group {grp.slug!r}: {outside}")
        GS.filter_runs(sbs.columns, sbs.presence, sbs.channels, GS.foreign_youtube_ids(session, grp))
    return ser.side_by_side(sbs)


@router.post("/discovery/run")
def run_queries(body: DiscoveryRun, session: Session = Depends(get_session),
                client: YouTubeClient = Depends(get_client)):
    """SPENDS QUOTA: 1 search unit per query actually run."""
    if body.query_ids:
        found = set(session.scalars(select(DiscoveryQuery.id).where(DiscoveryQuery.id.in_(body.query_ids))))
        missing = sorted(set(body.query_ids) - found)
        if missing:
            raise HTTPException(404, f"query not found: {missing}")
    try:
        r = run_discovery(session, client, query_ids=body.query_ids or None, force=body.force)
    except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
        raise HTTPException(429, str(exc)) from exc
    except JobAlreadyRunning as exc:
        raise HTTPException(409, str(exc)) from exc
    return asdict(r)


# ---- emerging channels and review ---------------------------------------------
class Classify(BaseModel):
    classification: str


class Review(BaseModel):
    action: str = Field(description=f"one of {list(REVIEW_ACTIONS)}")


@router.get("/emerging")
def emerging(niche: str | None = None, status: str | None = None, created_on_or_after: date | None = None,
             uploaded_on_or_after: date | None = None, group: str | None = None,
             subscribers_min: int | None = Query(None, ge=0), subscribers_max: int | None = Query(None, ge=0),
             session: Session = Depends(get_session)):
    """subscribers_min/max: your own range, compared with the latest raw subscriber count."""
    grp = GS.resolve(session, group)
    allowed = GS.channel_ids(session, grp) if grp is not None else None
    out = []
    for v in list_emerging(session, niche=niche, status=status, created_on_or_after=created_on_or_after,
                           uploaded_on_or_after=uploaded_on_or_after, group=grp,
                           subscribers_min=subscribers_min, subscribers_max=subscribers_max):
        if allowed is not None and v.channel.id not in allowed:
            continue
        d = ser.channel_brief(v.channel)
        d["evidence_statement"] = v.evidence_statement
        d["observations"] = [ser.snap(s) for s in v.observations]
        d["search_hits"] = [ser.hit(h) for h in v.hits]
        out.append(d)
    return out


@router.post("/channels/{channel_id}/classify")
def classify(channel_id: int, body: Classify, session: Session = Depends(get_session)):
    try:
        return ser.channel_brief(classify_channel(session, channel_id, body.classification))
    except ResearchError as exc:
        raise _bad(exc) from exc


@router.post("/channels/{channel_id}/review")
def review(channel_id: int, body: Review, session: Session = Depends(get_session)):
    try:
        return ser.channel_brief(review_channel(session, channel_id, body.action))
    except ResearchError as exc:
        raise _bad(exc) from exc


# ---- notes and topics -----------------------------------------------------------
class NoteCreate(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    kind: str = Field(default="note", description=f"one of {list(NOTE_KINDS)}; 'fact' needs source_url")
    subject_type: str = Field(default="general", description=f"one of {list(SUBJECT_TYPES)}")
    subject_id: int | None = None
    source_url: str | None = Field(default=None, max_length=1024)


class TopicCreate(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    query_text: str | None = Field(default=None, max_length=200, description="Defaults to the title")
    niche: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=5000)
    region_code: str | None = Field(default="US", max_length=2)
    relevance_language: str | None = Field(default="en", max_length=8)


@router.get("/notes")
def list_notes(subject_type: str | None = None, subject_id: int | None = None, kind: str | None = None,
               limit: int = Query(200, ge=1, le=1000), group: str | None = None,
               session: Session = Depends(get_session)):
    """group: only notes on that group's channels, their videos and the group's topics
    (general notes belong to no group and are left out)."""
    grp = GS.resolve(session, group)
    stmt = select(ResearchNote)
    if grp is not None:
        from sqlalchemy import and_, or_
        from ..models import Video
        chans = GS.channel_ids(session, grp) or {-1}
        vids = set(session.scalars(select(Video.id).where(Video.channel_id.in_(chans)))) or {-1}
        stmt = stmt.where(or_(
            and_(ResearchNote.subject_type == "channel", ResearchNote.subject_id.in_(chans)),
            and_(ResearchNote.subject_type == "video", ResearchNote.subject_id.in_(vids)),
            and_(ResearchNote.subject_type == "topic", ResearchNote.subject_id.in_(GS.topic_ids(session, grp) or {-1}))))
    if subject_type:
        stmt = stmt.where(ResearchNote.subject_type == subject_type)
    if subject_id is not None:
        stmt = stmt.where(ResearchNote.subject_id == subject_id)
    if kind:
        stmt = stmt.where(ResearchNote.kind == kind)
    return [ser.note(n) for n in session.scalars(stmt.order_by(ResearchNote.created_at.desc()).limit(limit))]


@router.post("/notes", status_code=201)
def create_note(body: NoteCreate, session: Session = Depends(get_session)):
    try:
        n = add_note(session, body.body, subject_type=body.subject_type, subject_id=body.subject_id,
                     kind=body.kind, source_url=body.source_url, created_by="user")
    except ResearchError as exc:
        raise _bad(exc) from exc
    return ser.note(n)


@router.get("/topics")
def list_topics(group: str | None = None, session: Session = Depends(get_session)):
    grp = GS.resolve(session, group)
    stmt = select(ResearchTopic).order_by(ResearchTopic.created_at.desc())
    if grp is not None:
        stmt = stmt.where(ResearchTopic.id.in_(GS.topic_ids(session, grp) or {-1}))
    return [ser.topic(t) for t in session.scalars(stmt)]


@router.get("/topics/gaps")
def topic_gaps(group: str = Query(..., description="research group slug; gaps are never pooled across groups"),
               session: Session = Depends(get_session)):
    """Open topics of one research group: for each search, which of your own stored uploads in that
    group contain all of its words. A gap is only 'no matching upload found', never a demand figure."""
    from ..services.topics import gaps_overview
    grp = GS.resolve(session, group)
    if grp is None:
        raise HTTPException(422, "choose one research group (gaps are never compared across groups)")
    return {"group": grp.slug, "topics": [{
        "topic": ser.topic(t),
        "searches": [{"query_id": r.query.id, "query": r.query.query_text, "search_url": r.search_url,
                      "checked": r.checked, "gap": r.gap, "reason": r.reason,
                      "your_uploads": [{"youtube_video_id": v.youtube_video_id, "title": v.title}
                                       for v in r.your_uploads],
                      "your_uploads_with_similar_wording": [{"youtube_video_id": v.youtube_video_id,
                                                             "title": v.title, "match": b}
                                                            for v, b in r.related_uploads]} for r in rows]}
        for t, rows in gaps_overview(session, grp)]}


@router.get("/audience/questions")
def audience_questions(group: str | None = None, session: Session = Depends(get_session)):
    """Stored audience questions (comments with a question mark, word for word), kept apart by research
    group, then channel, then video. No counts, ranking or analysis."""
    from ..services.audience import comment_link, questions_by_group
    grp = GS.resolve(session, group)
    allowed = GS.channel_ids(session, grp) if grp is not None else None
    out = []
    for sec in questions_by_group(session, grp):
        out.append({"group": sec.group.slug if sec.group is not None else None, "heading": sec.heading,
                    "channels": [{
                        "channel": ser.channel_brief(ch),
                        "videos": [{"youtube_video_id": vq.video.youtube_video_id, "title": vq.video.title,
                                    "fetched_at": ser.iso(vq.fetch.fetched_at),
                                    "questions": [{"text": q.text, "like_count": q.like_count,
                                                   "published_at": ser.iso(q.published_at),
                                                   "link": comment_link(vq.video.youtube_video_id,
                                                                        q.youtube_comment_id)}
                                                  for q in vq.questions]} for vq in vqs]}
                        for ch, vqs in sec.channels if allowed is None or ch.id in allowed]})
    return out


@router.post("/topics", status_code=201)
def new_topic(body: TopicCreate, session: Session = Depends(get_session)):
    try:
        t = create_topic(session, body.title, niche=body.niche, query_text=body.query_text,
                         description=body.description, region_code=body.region_code,
                         relevance_language=body.relevance_language)
    except (ResearchError, InvalidQuery) as exc:
        raise _bad(exc) from exc
    return ser.topic(t)


# ---- reports and alerts ---------------------------------------------------------
class ReportCreate(BaseModel):
    report_type: str = Field(description=f"one of {list(REPORT_TYPES)}")
    topic_id: int | None = Field(default=None, description="Required for report_type 'topic'")
    group: str | None = Field(default=None, description="Research group slug; empty = all research")


@router.get("/reports")
def list_reports(report_type: str | None = None, limit: int = Query(50, ge=1, le=500), group: str | None = None,
                 session: Session = Depends(get_session)):
    """group: reports built for that group and briefs of its topics. 'All research' reports hold
    several groups' data, so they are not listed for one group."""
    grp = GS.resolve(session, group)
    stmt = select(Report)
    if report_type:
        stmt = stmt.where(Report.report_type == report_type)
    stmt = stmt.order_by(Report.created_at.desc())
    if grp is None:
        return [ser.report(r) for r in session.scalars(stmt.limit(limit))]
    topics = GS.topic_ids(session, grp)
    return [ser.report(r) for r in session.scalars(stmt) if GS.report_in_group(session, r, grp, topics)][:limit]


@router.get("/reports/{report_id}")
def get_report(report_id: int, group: str | None = None, session: Session = Depends(get_session)):
    grp = GS.resolve(session, group)
    r = session.get(Report, report_id)
    if r is None:
        raise HTTPException(404, "report not found")
    if grp is not None and not GS.report_in_group(session, r, grp):
        raise HTTPException(404, f"report not found in research group {grp.slug!r}")
    return ser.report(r, with_body=True)


@router.post("/reports", status_code=201)
def create_report(body: ReportCreate, session: Session = Depends(get_session)):
    if body.report_type == "topic" and body.topic_id is not None and session.get(ResearchTopic, body.topic_id) is None:
        raise HTTPException(404, "topic not found")
    grp = GS.resolve(session, body.group)
    try:
        r = build_report(session, body.report_type, body.topic_id, group=grp)
    except ValueError as exc:
        raise _bad(exc) from exc
    return ser.report(r, with_body=True)


@router.get("/alerts")
def list_alerts(unread_only: bool = False, limit: int = Query(100, ge=1, le=1000), group: str | None = None,
                session: Session = Depends(get_session)):
    """group: only alerts about that group's channels (alerts with no channel are left out)."""
    grp = GS.resolve(session, group)
    stmt = select(Alert)
    if grp is not None:
        stmt = stmt.where(Alert.channel_id.in_(GS.channel_ids(session, grp) or {-1}))
    if unread_only:
        stmt = stmt.where(Alert.read_at.is_(None))
    return [ser.alert(a) for a in session.scalars(stmt.order_by(Alert.created_at.desc()).limit(limit))]


@router.post("/alerts/{alert_id}/read")
def mark_alert_read(alert_id: int, session: Session = Depends(get_session)):
    a = session.get(Alert, alert_id)
    if a is None:
        raise HTTPException(404, "alert not found")
    a.read_at = a.read_at or utcnow()
    return ser.alert(a)
