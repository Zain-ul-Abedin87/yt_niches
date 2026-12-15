"""Plain-dict views of stored records, shared by the JSON API and the MCP server.

Raw stored values only, each with the time it was collected. Nothing is calculated here.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .models import Alert, Channel, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, Report, ResearchNote, ResearchTopic


def iso(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    return v


def snap(s: ChannelSnapshot | None) -> dict | None:
    if s is None:
        return None
    return {"collected_at": iso(s.collected_at), "subscriber_count": s.subscriber_count,
            "subscriber_count_hidden": s.subscriber_count_hidden, "view_count": s.view_count,
            "video_count": s.video_count, "source": s.source}


def channel_brief(c: Channel) -> dict:
    return {"id": c.id, "youtube_channel_id": c.youtube_channel_id, "title": c.title, "handle": c.handle,
            "url": f"https://www.youtube.com/channel/{c.youtube_channel_id}", "classification": c.classification,
            "review_status": c.tracking_status, "niche": c.niche_label, "target_markets": c.target_markets,
            "owned": c.is_owned, "channel_created_at": iso(c.channel_created_at),
            "discovered_at": iso(c.discovered_at), "discovery_source": c.discovery_source,
            "latest_observation": snap(c.snapshots[-1] if c.snapshots else None)}


def hit(h: DiscoveryHit) -> dict:
    return {"query": h.query.query_text if h.query else None, "query_id": h.query_id,
            "position": h.result_position, "observed_at": iso(h.observed_at), "video_id": h.youtube_video_id,
            "channel_id": h.youtube_channel_id, "video_title": h.video_title,
            "video_published_at": iso(h.video_published_at)}


def query(q: DiscoveryQuery) -> dict:
    return {"id": q.id, "query": q.query_text, "niche": q.niche.name if q.niche else None,
            "region": q.region_code, "language": q.relevance_language,
            "published_within_days": q.published_within_days, "max_results": q.max_results, "order": q.order,
            "video_duration": q.video_duration or "any", "schedule": q.schedule, "enabled": q.enabled, "created_by": q.created_by,
            "last_run_at": iso(q.last_run_at)}


def note(n: ResearchNote) -> dict:
    return {"id": n.id, "subject_type": n.subject_type, "subject_id": n.subject_id, "kind": n.kind,
            "body": n.body, "source_url": n.source_url, "created_by": n.created_by,
            "created_at": iso(n.created_at)}


def topic(t: ResearchTopic) -> dict:
    return {"id": t.id, "title": t.title, "status": t.status, "description": t.description,
            "niche": t.niche.name if t.niche else None, "query_id": t.query_id,
            "query": t.query.query_text if t.query else None,
            "last_search": iso(t.query.last_run_at) if t.query else None, "created_at": iso(t.created_at),
            **_topic_extras(t)}


def _topic_extras(t: ResearchTopic) -> dict:
    """Other searches in the topic and the IDs pinned to it (the owner's own choices, no API data)."""
    from sqlalchemy import select
    from sqlalchemy.orm import object_session

    from .models import TopicEvidence, TopicQuery
    s = object_session(t)
    if s is None:
        return {}
    extra = [{"query_id": tq.query_id, "query": tq.query.query_text} for tq in
             s.scalars(select(TopicQuery).where(TopicQuery.topic_id == t.id).order_by(TopicQuery.id))]
    pins = [{"kind": e.kind, "youtube_id": e.youtube_id, "note": e.note, "added_at": iso(e.added_at)} for e in
            s.scalars(select(TopicEvidence).where(TopicEvidence.topic_id == t.id).order_by(TopicEvidence.id))]
    return {"other_searches": extra, "pinned": pins}


def report(r: Report, with_body: bool = False) -> dict:
    d = {"id": r.id, "report_type": r.report_type, "title": r.title, "created_at": iso(r.created_at),
         "contains_api_data": r.contains_api_data}
    if with_body:
        d["markdown"] = r.body_markdown
    return d


def alert(a: Alert) -> dict:
    return {"id": a.id, "alert_type": a.alert_type, "channel_id": a.channel_id, "message": a.message,
            "created_at": iso(a.created_at), "read_at": iso(a.read_at), "delivered_via": a.delivered_via}


def market_comparison(cmp) -> dict:
    """Latest run per market for one search text. Positions are the API's order, not a ranking."""
    return {"query": cmp.query_text, "language": cmp.language,
            "note": ("What YouTube search returned per regionCode on each market's latest run. "
                     "Not search volume, demand or audience location."),
            "markets": [{"region": m.market, "query_id": m.query.id, "latest_run_observed_at": iso(m.observed_at),
                         "results": [hit(h) for h in m.hits]} for m in cmp.markets],
            "channels_by_market": [{"channel_id": cid, "title": c.title if c else None,
                                    "positions": where} for cid, c, where in cmp.presence_rows()]}


def side_by_side(sbs) -> dict:
    """2 to 5 saved searches, latest run each. Positions are the API's order, not a ranking."""
    return {"note": ("What YouTube search returned for each saved search on its latest run. "
                     "Not search volume, demand or audience location."),
            "searches": [{"column": m.market, "query": query(m.query), "latest_run_observed_at": iso(m.observed_at),
                          "results": [hit(h) for h in m.hits]} for m in sbs.columns],
            "missing_query_ids": sbs.missing,
            "channels_by_search": [{"channel_id": cid, "title": c.title if c else None,
                                    "positions": where} for cid, c, where in sbs.presence_rows()]}
