"""Local MCP server: lets Claude Code read the research database through fixed tools.

Safety rules
- Read-only by default. The three write tools refuse unless YTI_MCP_ALLOW_WRITES=true.
- No SQL tool, no file access beyond the reference-channel doc, no settings dump: the
  API key is never returned.
- Only public YouTube Data API data already stored by the platform (30-day retention
  applies). No YouTube Analytics, no OAuth, nothing is published anywhere.
- No live search with words Claude makes up: discovery runs only queries the user
  stored. search_public_videos searches the local database.

Run:  python -m backend.app.cli mcp     (stdio transport; see docs/MCP_SETUP.md)
"""
from __future__ import annotations

import functools

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import func, or_, select

from . import serializers as ser
from .collectors.youtube_client import MissingApiKey
from .config import REPO_ROOT, get_settings
from .db import session_scope
from .services.collection import JobAlreadyRunning
from .models import (
    Channel, DiscoveryQuery, ResearchTopic, Video, VideoSnapshot,
)

MAX_CHANNELS = 200  # bound every channel list a tool returns

INSTRUCTIONS = (
    "Research database of a local YouTube research tool. Figures are raw YouTube Data API values "
    "with their collection time; the tool calculates no growth, averages, ratios or rankings and you "
    "must not present any as if they came from it. History covers at most 30 days. Notes of kind "
    "'hypothesis' are unproven. Write tools only work when the owner enabled them."
)

server = MCPServer(name="yt-intelligence", instructions=INSTRUCTIONS, version="0.2.0")


def tool(fn):
    """Register a tool; anticipated errors (bad input, not found, writes off) reach Claude as readable
    ToolErrors instead of the SDK's generic 'Error executing tool'."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, LookupError, PermissionError, MissingApiKey, JobAlreadyRunning) as exc:
            raise ToolError(str(exc)) from exc
    return server.tool()(wrapper)


class WritesDisabled(PermissionError):
    pass


def _writes_allowed() -> None:
    if not get_settings().mcp_allow_writes:
        raise WritesDisabled("Write tools are off. The owner must set YTI_MCP_ALLOW_WRITES=true in .env "
                             "and restart the MCP server.")


_iso, _snap, _channel_brief = ser.iso, ser.snap, ser.channel_brief


def _find_channel(session, channel: str) -> Channel:
    """Accepts the internal id, a UC… channel ID, an @handle or an exact title (case-insensitive)."""
    text = str(channel).strip()
    ch = None
    if text.isdigit():
        ch = session.get(Channel, int(text))
    if ch is None:
        handle = text if text.startswith("@") else "@" + text
        # Exact (case-insensitive) match only: "%" or "_" in the text are not wildcards here.
        ch = session.scalar(select(Channel).where(or_(
            Channel.youtube_channel_id == text, func.lower(Channel.handle) == handle.lower(),
            func.lower(Channel.title) == text.lower())))
    if ch is None:
        raise ValueError(f"No stored channel matches {channel!r}. Use list_tracked_channels to see what exists.")
    return ch


def _video(session, video_id: str) -> Video:
    v = session.scalar(select(Video).where(Video.youtube_video_id == video_id.strip()))
    if v is None:
        raise ValueError(f"Video {video_id!r} is not stored (only collected videos are available).")
    return v


def _latest_vsnap(session, vid: int) -> VideoSnapshot | None:
    return session.scalar(select(VideoSnapshot).where(VideoSnapshot.video_id == vid)
                          .order_by(VideoSnapshot.collected_at.desc()).limit(1))


def _video_dict(session, v: Video) -> dict:
    s = _latest_vsnap(session, v.id)
    return {"youtube_video_id": v.youtube_video_id, "url": f"https://www.youtube.com/watch?v={v.youtube_video_id}",
            "title": v.title, "channel": v.channel.title, "channel_id": v.channel.youtube_channel_id,
            "published_at": _iso(v.published_at), "duration_seconds": v.duration_seconds,
            "thumbnail_url": v.thumbnail_url, "view_count": s.view_count if s else None,
            "views_collected_at": _iso(s.collected_at) if s else None}


# ---- read tools ---------------------------------------------------------------
@tool
def list_tracked_channels(classification: str | None = None) -> list[dict]:
    """List stored channels (owned, competitors, references, discovered) with their latest raw observation.
    classification: optional filter, e.g. owned, direct_competitor, niche_competitor, emerging_competitor,
    creative_reference, thumbnail_reference, inspiration, unclassified."""
    with session_scope() as s:
        stmt = select(Channel).where(Channel.tracking_status != "ignored").order_by(Channel.classification, Channel.title)
        if classification:
            stmt = stmt.where(Channel.classification == classification)
        return [_channel_brief(c) for c in s.scalars(stmt.limit(MAX_CHANNELS))]


@tool
def get_channel_profile(channel: str) -> dict:
    """Identity, classification, the owner's profile (pillars, title/thumbnail/script/editing guidelines)
    and relationships for one channel. channel: id, UC… ID, @handle or exact title."""
    from .services.research import PROFILE_FIELDS, get_profile, relationships_for
    with session_scope() as s:
        ch = _find_channel(s, channel)
        prof = get_profile(s, ch.id)
        rels = []
        for r in relationships_for(s, ch.id):
            a, b = s.get(Channel, r.owned_channel_id), s.get(Channel, r.other_channel_id)
            rels.append({"owned_channel": a.title if a else None, "other_channel": b.title if b else None,
                         "relationship": r.relationship_type, "note": r.note})
        return {"channel": _channel_brief(ch), "description": ch.description,
                "profile": {f: getattr(prof, f) for f in PROFILE_FIELDS} if prof else None,
                "profile_note": "Profile text is written by the owner (fields marked DRAFT are unreviewed starting points).",
                "relationships": rels}


@tool
def get_reference_channel_profile() -> dict:
    """Creative reference channels (e.g. FuturesTech) and the written creative reference analysis."""
    doc = REPO_ROOT / "docs" / "REFERENCE_CHANNEL_FUTURESTECH.md"
    with session_scope() as s:
        refs = s.scalars(select(Channel).where(Channel.classification.in_(
            ("creative_reference", "thumbnail_reference", "inspiration")))).all()
        out = [get_channel_profile(c.youtube_channel_id) for c in refs]
    return {"channels": out, "analysis_doc": doc.read_text(encoding="utf-8") if doc.exists() else None}


@tool
def get_recent_channel_uploads(channel: str, limit: int = 20) -> list[dict]:
    """Most recent stored uploads of a channel (newest publish date first), raw views with collection time."""
    with session_scope() as s:
        ch = _find_channel(s, channel)
        vids = s.scalars(select(Video).where(Video.channel_id == ch.id)
                         .order_by(Video.published_at.desc()).limit(max(1, min(limit, 100))))
        return [_video_dict(s, v) for v in vids]


@tool
def get_video_metadata(video_id: str) -> dict:
    """Stored metadata for one video (title, description, tags, dates, duration from the API)."""
    import json
    with session_scope() as s:
        v = _video(s, video_id)
        d = _video_dict(s, v)
        d.update(description=v.description, tags=json.loads(v.tags) if v.tags else [],
                 category_id=v.category_id, default_language=v.default_language,
                 default_audio_language=v.default_audio_language, first_seen_at=_iso(v.first_seen_at),
                 last_updated_at=_iso(v.last_updated_at))
        return d


@tool
def get_video_snapshots(video_id: str) -> list[dict]:
    """Dated raw statistics for one video (oldest first). No differences are calculated."""
    with session_scope() as s:
        v = _video(s, video_id)
        return [{"collected_at": _iso(x.collected_at), "view_count": x.view_count, "like_count": x.like_count,
                 "comment_count": x.comment_count, "source": x.source} for x in v.snapshots]


@tool
def get_channel_observations(channel: str) -> list[dict]:
    """Dated raw public observations for a channel (oldest first, 30 days max). No differences are calculated."""
    with session_scope() as s:
        return [_snap(x) for x in _find_channel(s, channel).snapshots]


@tool
def list_emerging_channels(niche: str | None = None, status: str | None = None) -> list[dict]:
    """Channels found by the owner's discovery searches, with evidence (query, position, date) and the
    fixed evidence statement. status: discovered | reviewed | tracked | ignored."""
    from .services.discovery import list_emerging
    with session_scope() as s:
        out = []
        for v in list_emerging(s, niche=niche, status=status)[:MAX_CHANNELS]:
            d = _channel_brief(v.channel)
            d["evidence_statement"] = v.evidence_statement
            d["search_hits"] = [{"query": h.query.query_text, "position": h.result_position,
                                 "observed_at": _iso(h.observed_at), "video_id": h.youtube_video_id,
                                 "video_title": h.video_title, "video_published_at": _iso(h.video_published_at)}
                                for h in v.hits[:20]]
            out.append(d)
        return out


@tool
def search_public_videos(text: str, limit: int = 50) -> list[dict]:
    """Search titles and descriptions of videos ALREADY STORED in the local database. Costs no quota.
    To collect new videos, the owner adds a search on Keyword Research (the tool never invents queries)."""
    from .services.discovery import search_stored_videos
    with session_scope() as s:
        return [_video_dict(s, v) for v in search_stored_videos(s, text, max(1, min(limit, 200)))]


@tool
def get_saved_research_topics() -> list[dict]:
    """Saved topics with their search, and the notes on each (kind: fact, observation, hypothesis, ...)."""
    from .services.research import notes_for
    with session_scope() as s:
        out = []
        for t in s.scalars(select(ResearchTopic).order_by(ResearchTopic.created_at.desc())):
            out.append({"id": t.id, "title": t.title, "status": t.status, "description": t.description,
                        "niche": t.niche.name if t.niche else None,
                        "query": t.query.query_text if t.query else None,
                        "last_search": _iso(t.query.last_run_at) if t.query else None,
                        "notes": [{"kind": n.kind, "body": n.body, "source_url": n.source_url,
                                   "created_at": _iso(n.created_at), "created_by": n.created_by}
                                  for n in notes_for(s, "topic", t.id)]})
        return out


@tool
def list_discovery_queries() -> list[dict]:
    """The owner's stored discovery searches (ids are needed for discover_emerging_channels)."""
    with session_scope() as s:
        return [{"id": q.id, "query": q.query_text, "niche": q.niche.name if q.niche else None,
                 "region": q.region_code, "language": q.relevance_language, "schedule": q.schedule,
                 "enabled": q.enabled, "last_run_at": _iso(q.last_run_at)}
                for q in s.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.id))]


@tool
def compare_search_markets(query: str, language: str | None = "en") -> dict:
    """The latest stored results of one owner search in each market (regionCode) it was saved for,
    e.g. US, GB, CA, AU. Costs no quota. Positions are YouTube's order for that run, not a ranking,
    and regionCode results are not search volume, demand or audience location."""
    from .services.markets import compare_markets
    with session_scope() as s:
        cmp = compare_markets(s, query, language)
        if not cmp.markets:
            raise LookupError(f'No stored search "{query}" ({language or "any language"}).')
        return ser.market_comparison(cmp)


@tool
def get_quota_status() -> dict:
    """Today's API units used against this tool's own budgets (Pacific-time day). Never returns the key."""
    from .services.runtime import build_quota
    q = build_quota()
    return {"quota_day_timezone": "America/Los_Angeles",
            "buckets": {b: {"used": q.used_today(b), "budget": q.budgets[b]} for b in q.budgets},
            "unit_costs": q.costs, "writes_enabled": get_settings().mcp_allow_writes}


# ---- write tools (off unless YTI_MCP_ALLOW_WRITES=true) --------------------------
@tool
def create_research_note(body: str, kind: str = "note", subject_type: str = "general",
                         subject_id: int | None = None, source_url: str | None = None) -> dict:
    """WRITE. Save a research note (marked created_by=mcp). kind: note | fact (needs source_url) |
    observation | hypothesis | recommendation | question. subject_type: general | channel | video | topic.
    Notes are the owner's records and are kept beyond 30 days, so write your own words only: do NOT copy
    YouTube titles, descriptions, view/subscriber/like counts or other API figures into a note (YouTube
    API data may be stored for 30 days at most). Refer to a video or channel by subject_type/subject_id."""
    _writes_allowed()
    from .services.research import add_note
    with session_scope() as s:
        n = add_note(s, body, subject_type=subject_type, subject_id=subject_id, kind=kind,
                     source_url=source_url, created_by="mcp")
        return {"id": n.id, "kind": n.kind, "saved": True}


@tool
def discover_emerging_channels(query_ids: list[int] | None = None, force: bool = False) -> dict:
    """WRITE, SPENDS QUOTA. Run the owner's stored discovery searches (all due scheduled ones, or the given
    ids). Each search costs 1 unit of the 100/day search bucket. Will not run a query that ran in the last
    20 hours unless force=true."""
    _writes_allowed()
    from dataclasses import asdict

    from .services.discovery import run_discovery
    from .services.runtime import build_client
    with session_scope() as s:
        return asdict(run_discovery(s, build_client(), query_ids=query_ids, force=force))


@tool
def generate_research_report(report_type: str, topic_id: int | None = None) -> dict:
    """WRITE. Build and store a report from stored evidence and return its Markdown. report_type:
    daily_research | weekly_competitor | emerging_discovery | quota | topic (needs topic_id)."""
    _writes_allowed()
    from .services.reports import build_report
    with session_scope() as s:
        r = build_report(s, report_type, topic_id)
        return {"id": r.id, "title": r.title, "markdown": r.body_markdown}


TOOL_NAMES = (
    "list_tracked_channels", "get_channel_profile", "get_reference_channel_profile", "get_recent_channel_uploads",
    "get_video_metadata", "get_video_snapshots", "get_channel_observations", "list_emerging_channels",
    "search_public_videos", "get_saved_research_topics", "list_discovery_queries", "compare_search_markets",
    "get_quota_status",
    "create_research_note", "discover_emerging_channels", "generate_research_report",
)
WRITE_TOOLS = ("create_research_note", "discover_emerging_channels", "generate_research_report")


def run_stdio() -> None:
    from .logging_setup import configure_logging
    from .migrate import upgrade_to_head
    configure_logging(get_settings().log_level)  # logs go to stderr and logs/, never stdout
    upgrade_to_head()
    server.run("stdio")


if __name__ == "__main__":
    run_stdio()
