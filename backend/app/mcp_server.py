"""Local MCP server: lets Claude Code read the research database through fixed tools.

Safety rules
- Read-only by default. The three write tools refuse unless YTI_MCP_ALLOW_WRITES=true.
- No SQL tool, no file access beyond the reference-channel doc, no settings dump: the
  API key is never returned.
- Only public YouTube Data API data already stored by the platform (30-day retention
  applies). Nothing is published anywhere. The one exception is get_own_channel_analytics: the
  owner's PRIVATE stored YouTube Analytics data, only when YTI_OWN_ANALYTICS_ENABLED=true, no network.
- No live search with words Claude makes up: discovery runs only queries the user
  stored. search_public_videos searches the local database.

Run:  python -m backend.app.cli mcp     (stdio transport; see docs/MCP_SETUP.md)
"""
from __future__ import annotations

import functools
import inspect
import json
import time
from collections import deque

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import func, or_, select

from . import serializers as ser
from .collectors.youtube_client import MissingApiKey
from .config import get_settings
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
    "'hypothesis' are unproven. Write tools only work when the owner enabled them. "
    "Research is split into research groups (e.g. firearms-survival, technology). Pass group=<slug> to stay "
    "inside one group; group='all' (the default) keeps every group labelled and never adds them together. "
    "Never compare one group's channels or topics with another group's. List tools return "
    "{context, items, paging, sources, limitations}; quote the context and limitations with any answer."
)

server = MCPServer(name="yt-intelligence", instructions=INSTRUCTIONS, version="0.2.0")


# Every answer is measured against a byte budget: YTI_MCP_MAX_RESPONSE_BYTES (32 KB by default, roughly 8-11K
# tokens), or a per-tool figure from YTI_MCP_TOOL_BYTE_LIMITS, never above the hard cap MAX_RESPONSE_BYTES
# (120 KB, roughly 30-40K tokens). A paged answer that is too big is cut to the items that fit, with
# paging.next_offset pointing at the rest; any other answer that is too big is refused with a plain message.
MAX_RESPONSE_BYTES = 120_000
RESPONSE_LOG: deque = deque(maxlen=500)  # (tool, bytes, milliseconds) of recent calls in this process


def response_bytes(result) -> int:
    return len(json.dumps(result, ensure_ascii=False, default=str).encode("utf-8"))


def size_report() -> dict:
    """Per tool: calls, largest and average answer in bytes, average milliseconds (this process only)."""
    out: dict[str, dict] = {}
    for name, size, ms in RESPONSE_LOG:
        r = out.setdefault(name, {"calls": 0, "max_bytes": 0, "total_bytes": 0, "total_ms": 0.0})
        r["calls"] += 1
        r["max_bytes"] = max(r["max_bytes"], size)
        r["total_bytes"] += size
        r["total_ms"] += ms
    return {k: {"calls": v["calls"], "max_bytes": v["max_bytes"], "avg_bytes": v["total_bytes"] // v["calls"],
                "avg_ms": round(v["total_ms"] / v["calls"], 1)} for k, v in sorted(out.items())}


def byte_limit(name: str) -> int:
    s = get_settings()
    want = s.mcp_tool_byte_limits.get(name, s.mcp_max_response_bytes)
    return min(max(4_000, int(want)), MAX_RESPONSE_BYTES)


def _pick_fields(result: dict, fields: str) -> dict:
    wanted = [f.strip() for f in fields.split(",") if f.strip()]
    items = result.get("items") or []
    have = sorted({k for it in items if isinstance(it, dict) for k in it})
    unknown = [f for f in wanted if items and f not in have]
    if unknown:
        raise ToolError(f"Unknown field(s) {', '.join(unknown)}. Fields here: {', '.join(have)}.")
    result = dict(result)
    result["items"] = [{k: it[k] for k in wanted if k in it} if isinstance(it, dict) else it for it in items]
    result["paging"] = {**result["paging"], "fields": wanted}
    return result


def _cut_to_fit(result: dict, limit: int) -> dict | None:
    """The longest leading run of items that keeps the answer under `limit` bytes, or None if not one item fits."""
    items, paging = result["items"], result["paging"]

    def build(k):
        r = dict(result)
        r["items"] = items[:k]
        off, total = paging.get("offset", 0), paging.get("total", len(items))
        r["paging"] = {**paging, "returned": k, "cut_to_fit": True,
                       "next_offset": off + k if off + k < total else None}
        r["limitations"] = list(result.get("limitations", [])) + [
            f"Cut to {k} of {len(items)} items to stay under {limit:,} bytes; ask again with offset="
            f"{off + k}, a smaller limit or fields=... for the rest."]
        return r
    lo, hi, best = 1, len(items) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        r = build(mid)
        if response_bytes(r) <= limit:
            best, lo = r, mid + 1
        else:
            hi = mid - 1
    return best


def tool(fn):
    """Register a tool; anticipated errors (bad input, not found, writes off) reach Claude as readable
    ToolErrors instead of the SDK's generic 'Error executing tool'. Answers are size-checked. Paged tools
    (those with an offset) also take `fields`, a comma-separated list of item fields to keep."""
    sig = inspect.signature(fn, eval_str=True)
    paged = "offset" in sig.parameters

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        fields = kwargs.pop("fields", None) if paged else None
        started = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
        except (ValueError, LookupError, PermissionError, MissingApiKey, JobAlreadyRunning) as exc:
            raise ToolError(str(exc)) from exc
        envelope = isinstance(result, dict) and isinstance(result.get("items"), list) and "paging" in result
        if fields and envelope:
            result = _pick_fields(result, fields)
        limit = byte_limit(fn.__name__)
        size = response_bytes(result)
        if size > limit and envelope and len(result["items"]) > 1:
            cut = _cut_to_fit(result, limit)
            if cut is not None:
                result, size = cut, response_bytes(cut)
        RESPONSE_LOG.append((fn.__name__, size, (time.perf_counter() - started) * 1000))
        if size > limit:
            raise ToolError(f"The answer would be {size:,} bytes, over the {limit:,}-byte limit. "
                            "Ask again with a smaller limit, an offset, fields=..., or a narrower filter."
                            if paged else
                            f"The answer would be {size:,} bytes, over the {limit:,}-byte limit. "
                            "Ask again with a smaller limit, an offset, or a narrower filter.")
        return result
    if paged:
        extra = inspect.Parameter("fields", inspect.Parameter.KEYWORD_ONLY, default=None, annotation=str | None)
        params = [p for p in sig.parameters.values() if p.kind != inspect.Parameter.VAR_KEYWORD] + [extra]
        wrapper.__signature__ = sig.replace(parameters=params)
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


MAX_PAGE = 100
DEFAULT_PAGE = 20
BASE_LIMITATIONS = (
    "Raw YouTube Data API values with their collection time; no growth, RPM, engagement or ranking is calculated.",
    "Stored YouTube data is kept for at most 30 days.",
)


def _scope(session, group: str | None):
    """None means all research (every group kept apart). Unknown slugs raise a readable error."""
    from .services import groups as G
    G.ensure_default_groups(session)
    return G.resolve_scope(session, group)


def _context(grp) -> dict:
    if grp is None:
        return {"group": "all", "group_name": "All research",
                "note": "Every item carries its own group labels; groups are never added together."}
    return {"group": grp.slug, "group_name": grp.name,
            "note": f"Only {grp.name} research. Other groups are left out."}


def _envelope(grp, items: list, total: int, limit: int, offset: int, sources: list[str],
              limitations=()) -> dict:
    return {"context": _context(grp), "items": items,
            "paging": {"limit": limit, "offset": offset, "returned": len(items), "total": total,
                       "next_offset": offset + len(items) if offset + len(items) < total else None},
            "sources": sources, "limitations": list(BASE_LIMITATIONS) + list(limitations)}


def _page(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(int(limit or DEFAULT_PAGE), MAX_PAGE)), max(0, int(offset or 0))


def _groups_of(links) -> list[dict]:
    return [{"group": l.group.slug, "role": l.role, "reason": l.reason, "linked_by": l.approved_by,
             "linked_at": _iso(l.created_at)} for l in links]


# ---- read tools ---------------------------------------------------------------
@tool
def list_research_groups() -> dict:
    """The research groups and the channels the owner linked to each (role and the stored reason).
    Groups are the owner's: a channel is in a group only through an explicit link."""
    from .services import groups as G
    with session_scope() as s:
        G.ensure_default_groups(s)
        items = []
        for g in G.list_groups(s):
            chans = list(s.scalars(select(Channel).where(G.in_group(g)).order_by(Channel.title)))
            links = G.links_of(s, [c.id for c in chans])
            items.append({"slug": g.slug, "name": g.name, "description": g.description,
                          "channels": [{"youtube_channel_id": c.youtube_channel_id, "title": c.title,
                                        "owned": c.is_owned,
                                        "links": _groups_of([l for l in links[c.id] if l.group_id == g.id])}
                                       for c in chans]})
        return _envelope(None, items, len(items), len(items), 0, ["research_groups and channel_group_links tables"],
                         ["A channel with no link is in no group; nothing is inferred from niche words or language."])

@tool
def list_tracked_channels(classification: str | None = None, group: str | None = "all",
                          limit: int = 20, offset: int = 0) -> dict:
    """List stored channels (owned, competitors, references, discovered) with their latest raw observation
    and their research groups. group: a research group slug (see list_research_groups) to list only channels
    the owner linked to it, or 'all'. classification: optional filter, e.g. owned, direct_competitor,
    niche_competitor, emerging_competitor, creative_reference, thumbnail_reference, inspiration, unclassified."""
    from .services import groups as G
    lim, off = _page(limit, offset)
    with session_scope() as s:
        grp = _scope(s, group)
        stmt = select(Channel).where(Channel.tracking_status != "ignored")
        if classification:
            stmt = stmt.where(Channel.classification == classification)
        if grp is not None:
            stmt = stmt.where(G.in_group(grp))
        total = s.scalar(select(func.count()).select_from(stmt.subquery()))
        chans = list(s.scalars(stmt.order_by(Channel.classification, Channel.title).limit(lim).offset(off)))
        links = G.links_of(s, [c.id for c in chans])
        items = []
        for c in chans:
            d = _channel_brief(c)
            d["groups"] = _groups_of(links[c.id]) or None
            items.append(d)
        return _envelope(grp, items, total, lim, off, ["channels.list (stored snapshots)", "channel_group_links"],
                         ["groups=null means the owner has not linked the channel to any group."])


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
    """External channels the owner classified as creative, thumbnail or inspiration references.
    Never the owner's own channels: FuturesTech is owned (technology niche), see get_channel_profile."""
    with session_scope() as s:
        from .services.groups import is_owners_channel
        refs = s.scalars(select(Channel).where(Channel.is_owned.is_(False), Channel.classification.in_(
            ("creative_reference", "thumbnail_reference", "inspiration")))).all()
        refs = [c for c in refs if not is_owners_channel(c)]
        out = [get_channel_profile(c.youtube_channel_id) for c in refs]
    return {"channels": out}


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
def list_emerging_channels(niche: str | None = None, status: str | None = None, group: str | None = "all",
                           label: str | None = None, method: str | None = None, region: str | None = None,
                           limit: int = 20, offset: int = 0, language: str | None = None,
                           created_on_or_after: str | None = None, created_on_or_before: str | None = None,
                           subscribers_min: int | None = None, subscribers_max: int | None = None,
                           videos_min: int | None = None, videos_max: int | None = None,
                           hidden_subscribers: str | None = None, history: str | None = None,
                           candidate_niche: str | None = None, candidate_subniche: str | None = None,
                           uploaded_on_or_after: str | None = None, sort: str = "found",
                           discovered_within_days: int | None = None, created_within_days: int | None = None,
                           small_max_subscribers: int | None = None, active_within_days: int | None = None) -> dict:
    """Channels found by discovery, with evidence (query, position, date), the first and latest discovery
    date, review stage, labels, research groups, market context and the fixed evidence statement.
    group: a research group slug or 'all'. A group shows channels linked to it plus channels its own
    searches found that the owner hasn't put in any group. status: discovered | reviewed | tracked | ignored.
    method: search | featured | suggestion | manual | legacy. region: a search regionCode such as US or GB.
    language: the relevanceLanguage of the search that found it (e.g. de), not the channel's own language.
    created_on_or_after / created_on_or_before: YYYY-MM-DD, YouTube's channel creation date.
    uploaded_on_or_after: YYYY-MM-DD, only channels with a stored upload published on or after that day.
    candidate_niche / candidate_subniche: the owner's own labels on the channel (exact match).
    subscribers_min/max, videos_min/max: ranges on the latest stored raw values (the owner's choice, no
    thresholds of ours). hidden_subscribers: include | exclude | only. history: none | single | multiple
    (how many dated observations exist; no number is derived from them). sort: found | title | created.
    Growth is never known from this data: 'Growth Status Unknown' applies to every row. A newly discovered
    channel is NOT a growing channel: growth needs derived metrics, which stay off until Google approves them.
    Categories (newly discovered, recently created, small, recently active, verified growing, insufficient growth
    evidence) use only the windows passed here (discovered_within_days, created_within_days,
    small_max_subscribers, active_within_days); a window not passed is reported as "not set", never as false.
    "Verified growing" is always unknown while derived metrics are off."""
    from datetime import date as _date

    from .services.discovery import CategoryWindows, emerging_categories, list_emerging
    lim, off = _page(limit, offset)

    def _d(x, name):
        if not x:
            return None
        try:
            return _date.fromisoformat(str(x))
        except ValueError as exc:
            raise ValueError(f"{name} must be YYYY-MM-DD") from exc
    if hidden_subscribers not in (None, "include", "exclude", "only"):
        raise ValueError("hidden_subscribers must be include, exclude or only")
    if history not in (None, "none", "single", "multiple"):
        raise ValueError("history must be none, single or multiple")
    if sort not in ("found", "title", "created"):
        raise ValueError("sort must be found, title or created")
    with session_scope() as s:
        grp = _scope(s, group)
        kw = dict(niche=niche, status=status, group=grp, label=label, method=method, region=region,
                  language=language, created_on_or_after=_d(created_on_or_after, "created_on_or_after"),
                  created_on_or_before=_d(created_on_or_before, "created_on_or_before"),
                  subscribers_min=subscribers_min, subscribers_max=subscribers_max, videos_min=videos_min,
                  videos_max=videos_max, hidden_subscribers=hidden_subscribers, history=history,
                  candidate_niche=candidate_niche, candidate_subniche=candidate_subniche,
                  uploaded_on_or_after=_d(uploaded_on_or_after, "uploaded_on_or_after"), sort=sort)
        for name, val in (("discovered_within_days", discovered_within_days), ("created_within_days", created_within_days),
                          ("small_max_subscribers", small_max_subscribers), ("active_within_days", active_within_days)):
            if val is not None and val < 0:
                raise ValueError(f"{name} can't be below 0")
        windows = CategoryWindows(discovered_within_days, created_within_days, small_max_subscribers, active_within_days)
        total = len(list_emerging(s, **kw))
        out = []
        for v in list_emerging(s, **kw, limit=lim, offset=off):
            d = _channel_brief(v.channel)
            d["evidence_statement"] = v.evidence_statement
            d["first_discovered"] = _iso(v.first_discovered)
            d["latest_discovered"] = _iso(v.latest_discovered)
            d["review_stage"] = v.stage
            d["labels"] = v.labels
            d["why_listed"] = v.reason
            d["candidate_niche"] = v.channel.candidate_niche
            d["candidate_subniche"] = v.channel.candidate_subniche
            d["groups"] = _groups_of(v.links) or None
            d["market"] = v.market
            d["growth_status"] = "unknown: growth needs derived metrics, which stay off until Google approves them"
            d["categories"] = emerging_categories(v, windows, derived_metrics_approved=get_settings().derived_metrics_approved)
            d["observation_history"] = ("none stored" if not v.observations else "one dated observation"
                                        if len(v.observations) == 1 else "more than one dated observation")
            d["search_hits"] = [{"query": h.query.query_text, "position": h.result_position,
                                 "observed_at": _iso(h.observed_at), "video_id": h.youtube_video_id,
                                 "video_title": h.video_title, "video_published_at": _iso(h.video_published_at)}
                                for h in v.hits[:20]]
            out.append(d)
        return _envelope(grp, out, total, lim, off,
                         ["search.list and channelSections.list results stored as discovery events",
                          "channels.list snapshots"],
                         ["A discovered channel is never made a competitor or owned automatically.",
                          "Search position is YouTube's order for one run, not a ranking or demand signal.",
                          "Channel country is what the channel set itself; it is never guessed from language."])


@tool
def get_channel_discovery_history(channel: str, limit: int = 100) -> dict:
    """Every time discovery met this channel (method, the owner's search words, region, group, date) and
    every review/classification change (old -> new, reason, who, when). Earlier evidence is never overwritten."""
    from .services import groups as G
    with session_scope() as s:
        ch = _find_channel(s, channel)
        lim = max(1, min(int(limit or 100), 500))
        events = G.discovery_history(s, ch.id, lim)
        changes = G.history(s, ch.id, lim)
        return {"channel": _channel_brief(ch), "groups": _groups_of(G.links_of(s, [ch.id])[ch.id]) or None,
                "discoveries": [{"observed_at": _iso(e.observed_at), "method": e.method, "query": e.query_text,
                                 "region": e.region_code, "language": e.relevance_language,
                                 "group": e.group.slug if e.group else None, "video_id": e.youtube_video_id,
                                 "candidate_niche": e.candidate_niche, "first_time": e.was_new,
                                 "source": e.source_detail} for e in events],
                "review_history": [{"changed_at": _iso(c.changed_at), "field": c.field, "old": c.old_value,
                                    "new": c.new_value, "reason": c.reason, "by": c.changed_by} for c in changes],
                "sources": ["discovery_events", "channel_review_events"],
                "limitations": list(BASE_LIMITATIONS)}


@tool
def get_content_gaps(group: str) -> dict:
    """Open research topics of ONE research group, and for each stored search whether any of the owner's
    uploads in that same group contain its words. A gap is only 'no matching upload found', never a demand
    figure. group is required: a slug from list_research_groups (gaps are never pooled across groups)."""
    from .services.topics import gaps_overview
    with session_scope() as s:
        grp = _scope(s, group)
        if grp is None:
            raise ValueError("get_content_gaps needs one research group (e.g. firearms-survival or technology); "
                             "gaps are never compared across groups.")
        items = []
        for t, rows in gaps_overview(s, grp):
            items.append({"topic_id": t.id, "topic": t.title, "group": grp.slug, "searches": [
                {"query": r.query.query_text, "region": r.query.region_code, "searched_at": _iso(r.run_at),
                 "search_url": r.search_url, "checked": r.checked, "gap": r.gap,
                 "reason": r.reason,
                 "your_uploads_with_similar_wording": [{"title": v.title, "match": b,
                                                        "url": f"https://www.youtube.com/watch?v={v.youtube_video_id}"}
                                                       for v, b in r.related_uploads],
                 "your_matching_uploads": [{"video_id": v.youtube_video_id, "title": v.title,
                                            "url": f"https://www.youtube.com/watch?v={v.youtube_video_id}",
                                            "published_at": _iso(v.published_at)} for v in r.your_uploads]}
                for r in rows]})
        from .services.topics import GAP_LIMITATIONS
        return _envelope(grp, items, len(items), len(items), 0,
                         ["research_topics", "discovery_queries", "stored uploads of your channels in this group"],
                         list(GAP_LIMITATIONS))


@tool
def search_public_videos(text: str, limit: int = 50) -> list[dict]:
    """Search titles and descriptions of videos ALREADY STORED in the local database. Costs no quota.
    To collect new videos, the owner adds a search on Keyword Research (the tool never invents queries)."""
    from .services.discovery import search_stored_videos
    with session_scope() as s:
        return [_video_dict(s, v) for v in search_stored_videos(s, text, max(1, min(limit, 200)))]


@tool
def get_saved_research_topics(group: str | None = "all", limit: int = 20, offset: int = 0) -> dict:
    """Saved topics with their search, research group, and the notes on each (kind: fact, observation,
    hypothesis, ...). group: a research group slug or 'all'."""
    from .services.research import notes_for
    from .services.topics import topic_group
    lim, off = _page(limit, offset)
    with session_scope() as s:
        grp = _scope(s, group)
        topics = [t for t in s.scalars(select(ResearchTopic).order_by(ResearchTopic.created_at.desc()))
                  if grp is None or (topic_group(s, t) is not None and topic_group(s, t).id == grp.id)]
        out = []
        for t in topics[off:off + lim]:
            tg = topic_group(s, t)
            out.append({"id": t.id, "title": t.title, "status": t.status, "description": t.description,
                        "group": tg.slug if tg else None,
                        "niche": t.niche.name if t.niche else None,
                        "query": t.query.query_text if t.query else None,
                        "last_search": _iso(t.query.last_run_at) if t.query else None,
                        "notes": [{"kind": n.kind, "body": n.body, "source_url": n.source_url,
                                   "created_at": _iso(n.created_at), "created_by": n.created_by}
                                  for n in notes_for(s, "topic", t.id)]})
        return _envelope(grp, out, len(topics), lim, off, ["research_topics", "research_notes"],
                         ["Notes of kind 'hypothesis' are unproven."])


@tool
def list_discovery_queries(group: str | None = "all", limit: int = 100, offset: int = 0) -> dict:
    """The owner's stored discovery searches (ids are needed for discover_emerging_channels), with the research
    group each belongs to (null = global research, not tied to any group). group: a slug or 'all'."""
    lim, off = _page(limit, offset)
    with session_scope() as s:
        grp = _scope(s, group)
        stmt = select(DiscoveryQuery)
        if grp is not None:
            stmt = stmt.where(DiscoveryQuery.group_id == grp.id)
        total = s.scalar(select(func.count()).select_from(stmt.subquery()))
        from .models import ResearchGroup
        slugs = {g.id: g.slug for g in s.scalars(select(ResearchGroup))}
        items = [{"id": q.id, "query": q.query_text, "niche": q.niche.name if q.niche else None,
                  "group": slugs.get(q.group_id),
                  "region": q.region_code, "language": q.relevance_language, "schedule": q.schedule,
                  "enabled": q.enabled, "last_run_at": _iso(q.last_run_at)}
                 for q in s.scalars(stmt.order_by(DiscoveryQuery.id).limit(lim).offset(off))]
        return _envelope(grp, items, total, lim, off, ["discovery_queries (typed by the owner)"],
                         ["Only searches the owner stored are run; the tool never invents queries."])


@tool
def compare_search_markets(query: str, language: str | None = "en", group: str | None = None) -> dict:
    """The latest stored results of one owner search in each market (regionCode) it was saved for,
    e.g. US, GB, CA, AU. Costs no quota. Positions are YouTube's order for that run, not a ranking,
    and regionCode results are not search volume, demand or audience location."""
    from .services.markets import compare_markets
    with session_scope() as s:
        cmp = compare_markets(s, query, language, group=group)  # refuses to merge two groups' runs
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
    if kind == "audience_problem":
        raise PermissionError("Audience problems are the owner's own notes; he adds them on the topic page or with "
                              "`yti research problem-add`. Claude does not record them.")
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
def generate_research_report(report_type: str, topic_id: int | None = None, group: str | None = "all") -> dict:
    """WRITE. Build and store a report from stored evidence and return its Markdown. report_type:
    daily_research | weekly_competitor | emerging_discovery | quota | topic (needs topic_id).
    group: a research group slug, or 'all' (each group in its own section, never added together)."""
    _writes_allowed()
    from .services.reports import build_report
    with session_scope() as s:
        r = build_report(s, report_type, topic_id, group=_scope(s, group))
        return {"id": r.id, "title": r.title, "markdown": r.body_markdown}


TOOL_NAMES = (
    "list_tracked_channels", "get_channel_profile", "get_reference_channel_profile", "get_recent_channel_uploads",
    "get_video_metadata", "get_video_snapshots", "get_channel_observations", "list_emerging_channels",
    "search_public_videos", "get_saved_research_topics", "list_discovery_queries", "compare_search_markets",
    "get_quota_status", "list_research_groups", "get_channel_discovery_history", "get_content_gaps",
    "create_research_note", "discover_emerging_channels", "generate_research_report",
)
WRITE_TOOLS = ("create_research_note", "discover_emerging_channels", "generate_research_report")


# --- own analytics ---
@tool
def get_own_channel_analytics(channel: str, max_rows: int = 50) -> dict:
    """READ-ONLY, PRIVATE. Stored YouTube Analytics (OAuth) data for ONE of the owner's own channels
    (channel ID, profile key such as futurestech, or @handle). Only works when the owner enabled
    YTI_OWN_ANALYTICS_ENABLED. Makes no network call: returns what `own-analytics fetch` stored.
    Values are raw API values; null means 'not available' (never treat it as 0). This is private data:
    never compare it with competitors' public figures, never derive growth rates, ratios or rankings
    from it, and never put it into notes or anything shared."""
    from .services.own_analytics import OwnAnalyticsDisabled
    from .services.own_analytics import store as OAS
    from .services.own_analytics.channels import resolve_owned
    settings = get_settings()
    if not settings.own_analytics_enabled:
        raise PermissionError(str(OwnAnalyticsDisabled()))
    owned = resolve_owned(channel)
    max_rows = max(1, min(int(max_rows), 200))
    with session_scope() as s:
        summ = OAS.channel_summary(s, owned.channel_id)
        run = summ["run"]
        a = summ["authorization"]
        return {
            "label": "PRIVATE owned-channel analytics (YouTube Analytics API, OAuth). Not public data.",
            "private": True,
            "channel": {"channel_id": owned.channel_id, "key": owned.key, "niche": owned.niche},
            "authorization": None if a is None else {
                "status": a["status"], "last_verified_at": ser.iso(a["last_verified_at"]),
                "reverify_by": ser.iso(a["reverify_by"])},
            "period": None if run is None else {"start": run.start_date.isoformat(), "end": run.end_date.isoformat(),
                                                "fetched_at": run.started_at.isoformat(), "status": run.status},
            "reports": {} if run is None else OAS.run_data(s, run, max_rows=max_rows),
            "limitations": [
                "null = not available from the API (or not requested), not zero",
                "impressions and impressions CTR are not available (YouTube Analytics API has no such metric)",
                "no derived metrics: derived_metrics_approved is off",
                "kept only while authorization is re-verified every 30 days (Developer Policies III.E.4.b)",
            ],
        }


TOOL_NAMES = TOOL_NAMES + ("get_own_channel_analytics",)
# --- end own analytics ---


# --- phase A docs/tools ---
@tool
def get_research_brief(group: str, topic: str) -> dict:
    """One research brief for ONE research group: the topic's saved searches, top stored videos (YouTube's
    order, raw figures with collection dates and URLs), pinned items, competitors/references linked to that
    group, stored audience questions (no author names), content-gap status per search, and limitations.
    Every item has an evidence ID (S1, V1, P1, C1, Q1, G1), a source_url and collected_at: cite those IDs.
    group: a research group slug (list_research_groups); 'all' is refused. topic: topic id or exact title
    (get_saved_research_topics). Reads the local database only: no quota, no derived metrics."""
    from .services.research_brief import build_research_brief
    st = get_settings()
    with session_scope() as s:
        return build_research_brief(s, group, topic, questions_enabled=st.audience_questions_enabled,
                                    share_question_text=st.mcp_share_audience_questions,
                                    derived_metrics_approved=st.derived_metrics_approved)


TOOL_NAMES = TOOL_NAMES + ("get_research_brief",)
# --- end phase A docs/tools ---


# --- research workflow (Phase E, 16 Dec) ---
@tool
def list_owned_channels() -> dict:
    """The owner's own channels (never competitors) with the research group(s) each belongs to. Use one of
    these as target_channel when saving a brief; a title idea is only aimed at a channel of the same group."""
    from .services import groups as G
    from .services.research_workflow import owned_channel_groups
    with session_scope() as s:
        items = [{"title": c.title, "youtube_channel_id": c.youtube_channel_id, "handle": c.handle,
                  "classification": "owned",
                  "groups": [{"slug": g.slug, "name": g.name} for g in owned_channel_groups(s, c)]}
                 for c in G.owned_channels(s)]
        return {"items": items, "limitations": ["Owned channels are never listed or treated as competitors.",
                                                "Groups stay separate unless the owner asks for a cross-niche view."]}


@tool
def get_owned_channel_research(channel: str, include_closed: bool = False) -> dict:
    """ONE owned channel (profile key such as survivalpulsezone / thesurvivallegacy / futurestech, channel ID,
    @handle or title): the open topics of its own research group(s), and per saved search whether THIS channel
    already has an upload containing every word, plus saved brief IDs. Other groups are never included."""
    from .services.research_workflow import channel_research, owned_channel
    from .services.intelligence import profile_questions
    from .services.own_analytics.channels import owned_channels as configured
    with session_scope() as s:
        ch = owned_channel(s, channel)
        out = channel_research(s, ch, include_closed=include_closed)
        key = next((c.key for c in configured() if c.channel_id == ch.youtube_channel_id), None)
        out["profile_questions"] = profile_questions(key) if key else []
        out["profile_note"] = ("Ask the owner these profile decisions before relying on the profile; never fill "
                               "them in yourself.")
        return out


@tool
def list_saved_research_briefs(group: str | None = "all", topic_id: int | None = None, status: str | None = None,
                               limit: int = 20) -> dict:
    """Saved research briefs (report + seven title ideas + cited evidence IDs and links) for review.
    status: draft | reviewed | used | rejected. Briefs hold no YouTube text or figures of their own."""
    from .services.research_workflow import brief_dict, list_briefs
    with session_scope() as s:
        items = [brief_dict(b) for b in list_briefs(s, group=group, topic_id=topic_id, status=status,
                                                     limit=max(1, min(int(limit or 20), 100)))]
        for it in items:
            it.pop("report_markdown", None)
        return {"items": items, "note": "Use get_saved_research_brief for the full report."}


@tool
def get_saved_research_brief(brief_id: int) -> dict:
    """One saved research brief in full, with its status and the owner's review note."""
    from .services.research_workflow import brief_dict, get_brief
    with session_scope() as s:
        return brief_dict(get_brief(s, int(brief_id)))


@tool
def save_research_brief(group: str, topic: str, report_markdown: str, titles: list[dict],
                        evidence_fingerprint: str, target_channel: str | None = None,
                        insufficient_evidence_reason: str | None = None) -> dict:
    """WRITE. Save a finished research report and seven title ideas for the owner to review later.
    evidence_fingerprint: copy it from the get_research_brief result you wrote from. The save is refused if the
    brief's evidence changed since (IDs such as V1 are positional and can point at another video after a new run).
    Fewer than seven titles only with insufficient_evidence_reason saying why the evidence can't support seven;
    the brief is then marked incomplete. Never pad to seven with weak ideas.
    Each title must cite at least one V, P, C, Q, G or A item (S and N alone are not evidence). Evidence older
    than 30 days is refused; titles sharing no words with their evidence are saved with a warning.
    Each title: {"title", "hook", "angle", "why_this_channel", "audience_problem_id": "A1",
    "evidence_ids": ["V2", ...]}. audience_problem_id is the A (problem the owner recorded) or Q (viewer question)
    item the title answers, and the title must also cite at least one other supporting item. If the brief has no
    A or Q item, or the evidence supports fewer ideas, save fewer titles (zero is allowed) with
    insufficient_evidence_reason. The app only checks that IDs exist and whether words overlap: each saved title
    carries support_check.factually_verified false. Never describe a title as verified.
    Every evidence ID must exist in the current get_research_brief result for this group and topic (checked
    here). target_channel: an owned channel of the SAME group (list_owned_channels). Write in your own words:
    the save is refused if the report copies a stored YouTube title, because saved briefs are kept beyond 30
    days. Do not put view, like or subscriber figures in the report. The save is also refused if the report or a
    title promises views, virality, money or monetization ("will go viral", "guaranteed views"); honest caveats
    such as "results are not guaranteed" are fine. Use the ten report_sections headings from the brief: any the
    report leaves out are listed on the saved brief (evidence_check.missing_report_sections); a section with no
    evidence should say "not enough evidence". Saved as status 'draft'."""
    _writes_allowed()
    from .services.research_workflow import brief_dict, save_brief
    st = get_settings()
    with session_scope() as s:
        sb = save_brief(s, group, topic, report_markdown=report_markdown, titles=titles,
                        target_channel=target_channel, created_by="mcp",
                        evidence_fingerprint=evidence_fingerprint,
                        insufficient_evidence_reason=insufficient_evidence_reason,
                        questions_enabled=st.audience_questions_enabled,
                        share_question_text=st.mcp_share_audience_questions)
        d = brief_dict(sb)
        return {"id": d["id"], "status": d["status"], "saved": True, "evidence_kept": sorted(d["evidence"]),
                "complete": d["complete"], "warnings": d["evidence_check"]["warnings"]}


@tool
def list_research_providers() -> dict:
    """External research sources and their access state: which are connected (none beyond the YouTube Data
    API), what each measures (Google Search demand vs YouTube search demand), and what the owner must do to
    get access. No provider is ever called by this tool; vidIQ is never used without the owner's approval."""
    from .services.providers import providers_status
    with session_scope() as s:
        return providers_status(get_settings(), s)


TOOL_NAMES = TOOL_NAMES + ("list_owned_channels", "get_owned_channel_research", "list_saved_research_briefs",
                           "get_saved_research_brief", "save_research_brief", "list_research_providers")
WRITE_TOOLS = WRITE_TOOLS + ("save_research_brief",)
# --- end research workflow ---


# --- research intelligence (audit remediation 16 Dec 2026) ---
@tool
def get_competitor_research(channel: str) -> dict:
    """ONE competitor or reference channel (not one of the owner's): recent uploads with raw dates, durations and
    Shorts guess, the owner's saved searches its videos appeared in, audience questions on its videos (if
    sharing is on), and the owner's notes split into facts, hypotheses and recommendations. Nothing is
    categorised or counted by the app; describe creative approaches in your own words from the links, and keep
    your facts, hypotheses and recommendations separate. Refused for owned channels."""
    from .services.intelligence import competitor_research
    st = get_settings()
    with session_scope() as s:
        return competitor_research(s, _find_channel(s, channel),
                                   share_question_text=st.audience_questions_enabled and st.mcp_share_audience_questions)


@tool
def get_keyword_research(phrase: str, group: str | None = None, region: str | None = None,
                         language: str | None = None) -> dict:
    """One phrase: the owner's recorded evidence grouped by source type (YouTube search results, Google Search
    demand, Google Trends relative interest, own analytics, third-party estimates, other public sources; never
    mixed), the saved YouTube searches with that text and their dated runs, longer phrases from the owner's own
    searches, and what evidence is missing. group: a research group slug, or omit for all/global. Produces no
    volume, difficulty, RPM or growth figure; never present one source type as another."""
    from .services.intelligence import keyword_research
    with session_scope() as s:
        return keyword_research(s, phrase, group=group, region_code=region, language=language)


@tool
def list_keyword_evidence(phrase: str | None = None, group: str | None = "all", source_type: str | None = None,
                          region: str | None = None) -> dict:
    """Keyword and market evidence the OWNER recorded (there is no tool for Claude to record it), grouped by
    source type, each with its link and the date the owner read it."""
    from .services.intelligence import list_keyword_evidence as _list
    with session_scope() as s:
        return _list(s, phrase=phrase, group=group, source_type=source_type, region_code=region)


@tool
def get_niche_research(phrase: str, region: str | None = None, language: str | None = None,
                       created_within_days: int | None = None, subscribers_min: int | None = None,
                       subscribers_max: int | None = None, videos_min: int | None = None,
                       videos_max: int | None = None) -> dict:
    """Independent (global) niche research: needs no owned channel, competitor or group. Uses the owner's saved
    searches sharing words with the phrase and lists the channels they found with channel age, raw subscriber
    and video counts and collection dates, filtered by the owner's own ranges. Every channel is 'newly
    discovered'; none is called fast-growing (that needs derived metrics, which are off)."""
    from .services.intelligence import niche_research
    with session_scope() as s:
        return niche_research(s, phrase, region_code=region, language=language,
                              created_within_days=created_within_days, subscribers_min=subscribers_min,
                              subscribers_max=subscribers_max, videos_min=videos_min, videos_max=videos_max)


@tool
def get_research_workflow(phrase: str, group: str = "global", region: str | None = None,
                          language: str | None = None, created_within_days: int | None = None) -> dict:
    """The one research workflow for a phrase or niche. Needs no owned channel or competitor. group: a research
    group slug, or "global" for records in no group (groups are never mixed; other groups with matching
    material are only named). Returns discovery (automated YouTube searches), keyword evidence (manual, by
    source type), competitors the owner classified, audience problems the owner recorded, opportunities,
    missing_evidence and next_actions. Each section states its provenance: never describe a manual record as
    automatically discovered. Use next_actions to tell the owner what to research next; when evidence is
    missing, say the report is incomplete instead of filling the gap."""
    from .services.intelligence import research_workflow
    with session_scope() as s:
        return research_workflow(s, phrase, group=group, region_code=region, language=language,
                                 created_within_days=created_within_days)


@tool
def list_opportunities(group: str | None = "all", status: str | None = None) -> dict:
    """Content opportunities: each links an audience problem to evidence, competitor coverage, the owner's own
    coverage, a hypothesis and a recommendation. status: proposed | researching | approved | rejected | produced | used."""
    from .services.intelligence import list_opportunities as _list, opportunity_dict
    with session_scope() as s:
        return {"items": [opportunity_dict(o) for o in _list(s, group=group, status=status)],
                "note": "Only opportunities the owner approved are decisions; 'proposed' ones are suggestions."}


@tool
def propose_opportunity(title: str, evidence: list[dict], group: str | None = None, topic_id: int | None = None,
                        problem_note_id: int | None = None, audience_problem: str | None = None,
                        competitor_coverage: str | None = None, owned_coverage: str | None = None,
                        hypothesis: str | None = None, recommendation: str | None = None,
                        target_channel: str | None = None, target_audience: str | None = None,
                        search_intent: str | None = None, content_gap: str | None = None,
                        content_angle: str | None = None, market_relevance: str | None = None,
                        evidence_limitations: str | None = None, saved_brief_id: int | None = None) -> dict:
    """WRITE. Propose one content opportunity for the owner to review (saved as 'proposed'; only the owner
    approves). evidence: [{"kind": "audience_question"|"audience_problem"|"video"|"competitor"|"keyword_evidence"|
    "gap", "ref", "source_url", "date"}]. Every ref must name a stored record of this group: a brief ID such as Q1
    or V2 only with saved_brief_id set to the saved brief that cites it, otherwise the stored record's own ID (an
    audience question or note number, a keyword evidence number, a YouTube video or channel ID). Invented or other-
    group refs are refused; refs that stop resolving later (30-day rule) are listed as unresolved and the label
    drops to hypothesis. Gap checks alone are refused: a missing word match is not proof of demand. Put facts in competitor_coverage / owned_coverage, unproven ideas in hypothesis and the
    proposed video in recommendation. No YouTube figures (kept beyond 30 days). target_channel must be an owned
    channel of the same group. Fill all 12 parts where the evidence allows: title (topic), target_audience,
    audience_problem, search_intent (unknown|learn|how_to|compare|buy|news|entertainment|problem_solving),
    evidence, competitor_coverage, owned_coverage, content_gap (a POTENTIAL gap), content_angle,
    market_relevance, evidence_limitations, recommendation (next action). The result's support label says whether
    it is backed by audience evidence or is only a hypothesis; report that label, never upgrade it."""
    _writes_allowed()
    from .services.intelligence import create_opportunity, opportunity_dict
    with session_scope() as s:
        o = create_opportunity(s, title=title, group=group, topic_id=topic_id, problem_note_id=problem_note_id,
                               audience_problem=audience_problem, evidence=evidence,
                               competitor_coverage=competitor_coverage, owned_coverage=owned_coverage,
                               hypothesis=hypothesis, recommendation=recommendation, target_channel=target_channel,
                               created_by="mcp", target_audience=target_audience, search_intent=search_intent,
                               content_gap=content_gap, content_angle=content_angle,
                               market_relevance=market_relevance, evidence_limitations=evidence_limitations,
                               saved_brief_id=saved_brief_id)
        return opportunity_dict(o)


@tool
def update_proposed_opportunity(opportunity_id: int, note: str, evidence: list[dict] | None = None,
                                fields: dict | None = None, search_intent: str | None = None) -> dict:
    """WRITE. Edit an opportunity Claude proposed that the owner has not reviewed yet (status 'proposed'), or
    replace its evidence after new research. fields: any of title, audience_problem, target_audience,
    competitor_coverage, owned_coverage, content_gap, content_angle, market_relevance, evidence_limitations,
    hypothesis, recommendation. note says why it changed; every change is kept in the opportunity's history."""
    _writes_allowed()
    from .services.intelligence import opportunity_dict, update_opportunity
    with session_scope() as s:
        o = update_opportunity(s, opportunity_id, changed_by="mcp", note=note, evidence=evidence,
                               search_intent=search_intent, **(fields or {}))
        return opportunity_dict(o)


@tool
def get_opportunity(opportunity_id: int) -> dict:
    """One opportunity with its full history (status changes, evidence updates, edits, who made them)."""
    from .services.intelligence import IntelligenceError, opportunity_dict, opportunity_history
    from .models import Opportunity
    with session_scope() as s:
        o = s.get(Opportunity, opportunity_id)
        if o is None:
            raise IntelligenceError(f"opportunity {opportunity_id} not found")
        return {**opportunity_dict(o), "history": opportunity_history(s, o.id)}


@tool
def compare_opportunities(opportunity_ids: list[int]) -> dict:
    """Two to six opportunities side by side, same research group only."""
    from .services.intelligence import compare_opportunities as _cmp
    with session_scope() as s:
        return _cmp(s, opportunity_ids)


@tool
def list_keyword_lists(group: str | None = "all") -> dict:
    """The owner's saved keyword lists (names, group, market, phrase counts)."""
    from .services.intelligence import list_keyword_lists as _list
    with session_scope() as s:
        return {"items": [{"id": k.id, "name": k.name, "group": k.group.slug if k.group else "global",
                           "market": k.region_code, "language": k.language, "phrases": len(k.items)}
                          for k in _list(s, group=group)]}


@tool
def get_keyword_list(list_ref: str) -> dict:
    """One saved keyword list by id or name, grouped by the owner's clusters, with how many evidence rows the
    owner recorded per phrase and source type. Counts of rows are not search volume."""
    from .services.intelligence import get_keyword_list as _get, keyword_list_dict
    with session_scope() as s:
        return keyword_list_dict(s, _get(s, list_ref))


TOOL_NAMES = TOOL_NAMES + ("get_competitor_research", "get_keyword_research", "list_keyword_evidence",
                           "get_niche_research", "get_research_workflow", "list_opportunities", "propose_opportunity",
                           "update_proposed_opportunity", "get_opportunity", "compare_opportunities",
                           "list_keyword_lists", "get_keyword_list")
WRITE_TOOLS = WRITE_TOOLS + ("propose_opportunity", "update_proposed_opportunity")
# --- end research intelligence ---


def run_stdio() -> None:
    from .logging_setup import configure_logging
    from .migrate import safe_upgrade_to_head
    configure_logging(get_settings().log_level)  # logs go to stderr and logs/, never stdout
    safe_upgrade_to_head()  # backs up first if a migration is due; raises MigrationBlocked otherwise
    server.run("stdio")


if __name__ == "__main__":
    run_stdio()


@tool
def compare_research_topics(topic_a: int, topic_b: int) -> dict:
    """Two research topics of the SAME group side by side (ids from get_saved_research_topics): their searches with
    the last run date and whether any of the owner's uploads in that group contain the search's words, the
    audience problems the owner recorded, opportunities and saved briefs on each, and channels that appear in
    both topics' latest stored search results. Stored records only; nothing is counted, scored or ranked, and no
    demand or growth is implied. Topics of different groups are refused: never compare across groups unless the
    owner explicitly asks for a cross-niche analysis (this tool doesn't do one)."""
    from .services.topics import compare_topics
    with session_scope() as s:
        d = compare_topics(s, topic_a, topic_b)
    for side in (d["a"], d["b"]):
        for q in side["searches"]:
            q["last_run_at"] = _iso(q["last_run_at"])
        for b in side["saved_briefs"]:
            b["created_at"] = _iso(b["created_at"])
    return d


@tool
def list_unmatched_audience_questions(group: str) -> dict:
    """Stored audience questions in ONE research group that none of the owner's stored uploads in that group share
    at least two content words with. A word match only: an upload may answer a question in other words, and this
    says nothing about whether other channels answered it. Question text is shared only when the owner allows
    it (YTI_MCP_SHARE_AUDIENCE_QUESTIONS). Nothing is counted or ranked."""
    from .services.audience import comment_link, question_upload_matches
    st = get_settings()
    with session_scope() as s:
        grp = _scope(s, group)
        if grp is None:
            raise ValueError("group is required: a slug from list_research_groups (groups are never pooled)")
        m = question_upload_matches(s, grp)
        share = st.audience_questions_enabled and st.mcp_share_audience_questions
        if m is None:
            return {"group": grp.slug, "checked": False, "items": [],
                    "note": "No upload of yours is stored for this group, so questions can't be compared."}
        items = [{"text": q.text if share else None, "video_id": q.youtube_video_id,
                  "source_url": comment_link(q.youtube_video_id, q.youtube_comment_id),
                  "posted_at": _iso(q.published_at)} for q, hits in m.items() if hits == []]
        return {"group": grp.slug, "checked": True, "items": items,
                "text_shared": share,
                "note": "Word match only: none of your stored uploads in this group (titles and tags) share two "
                        "topic words with these questions, allowing for word endings and one-letter typos. "
                        "Questions with no topic words are left out. That is not proof the question is unanswered."}


TOOL_NAMES = TOOL_NAMES + ("compare_research_topics", "list_unmatched_audience_questions")


@tool
def research_from_input(text: str, group: str | None = None) -> dict:
    """Start research from ONE input: a channel or video link, a @handle, a title, a keyword, a niche or a plain
    request. Reads stored data only (no YouTube call, no quota, no AI, nothing written). Returns what the input
    was taken as, niche suggestions with their source (typed by the owner, the owner's label, YouTube's own
    category, or a suggestion from shared wording that the owner should confirm), matching channels kept inside
    one research group, phrases two or more other stored channels use (counts of stored videos, NOT search
    volume), content opportunities against the owner's uploads, and any live lookup with its quota cost (not run).
    Matches are word-stem bands ("close"/"partial"), never scores. Owned channels are listed apart, never as
    competitors."""
    from .services.research_context import build_context
    with session_scope() as s:
        grp = _scope(s, group) if group and group != "all" else None
        ctx = build_context(s, text, scope=grp)
        ch = lambda r: {"title": r.channel.title, "channel_id": r.channel.youtube_channel_id, "match": r.band,  # noqa: E731
                        "words": list(r.hits), "groups": r.groups, "marked_off_topic": r.off_topic}
        return {
            "input": {"text": ctx.input.raw[:300], "taken_as": ctx.input.kind, "role": ctx.role,
                      "seed_channel": ctx.seed_channel.title if ctx.seed_channel else None},
            "group": _context(ctx.group), "group_reason": ctx.group_source,
            "niches": [{"name": n.name, "source": n.source, "source_label": n.source_label, "detail": n.detail}
                       for n in ctx.niches],
            "subniche_phrases": ctx.subniches,
            "own_channels": [ch(r) for r in ctx.own_channels],
            "channels": [ch(r) for r in ctx.channels[:15]],
            "videos": [{"video_id": r.video.youtube_video_id, "title": r.video.title, "match": r.band,
                        "published_at": _iso(r.video.published_at), "owned": r.owned} for r in ctx.videos[:15]],
            "phrases": [{"phrase": p.phrase, "stored_videos": p.videos, "channels": p.channels,
                         "own_uploads": p.own_uploads} for p in ctx.phrases],
            "opportunities": [{"phrase": o.phrase, "other_channels": o.other_channels, "other_videos": o.other_videos,
                               "example_video_ids": [v.youtube_video_id for v in o.examples], "status": o.status,
                               "similar_own_uploads": [{"title": v.title, "match": b} for v, b in o.related_own]}
                              for o in ctx.opportunities],
            "live_lookups_not_run": [{"action": lk.action, "quota_units": lk.units, "target": lk.target}
                                     for lk in ctx.lookups],
            "notes": ctx.notes + ["Phrase counts are stored videos, not YouTube search volume. "
                                  "'No match found' in your uploads is not proof the topic is uncovered."],
            "matching": ctx.backend,
        }


TOOL_NAMES = TOOL_NAMES + ("research_from_input",)


# ---- Milestone G: Explore Niches categories (read only; reuse the web pages' services) -------------------
NICHE_LIMITS = (
    "Niche categories and their seeds are the owner's (or suggested defaults); a seed is a search phrase, "
    "not evidence of demand.",
    "Counts are stored rows found by the owner's saved searches: not YouTube search volume, keyword "
    "difficulty, RPM, revenue or a trend.",
)


def _niche(s, slug: str):
    from .services import niche_radar as NR
    cat = NR.get_category(s, slug)
    if cat is None:
        raise ToolError(f"No niche category '{slug}'. Call list_niches for the slugs.")
    return cat


def _niche_card(k) -> dict:
    c = k.category
    return {"slug": c.slug, "name": c.name, "description": c.description, "enabled": c.enabled,
            "custom": c.custom, "status": k.status, "status_text": k.status_text,
            "saved_searches": k.n_queries, "searches_run": k.n_queries_run,
            "last_researched": _iso(k.last_researched), "channels_stored": k.n_channels,
            "sub_niches": [{"name": sn.name, "status": k.sub_status.get(sn.name)} for sn in c.sub_niches]}


@tool
def list_niches(group: str | None = "all", q: str = "", status: str = "", include_disabled: bool = False,
                limit: int = DEFAULT_PAGE, offset: int = 0) -> dict:
    """The Explore Niches categories with their research status (not researched / saved, not run / researched),
    saved-search counts, last run and sub-niches. group: a research group slug, or 'all'. q filters by name,
    description, sub-niche or seed; status by status key. Stored rows only, no YouTube call."""
    from .services import niche_radar as NR
    lim, off = _page(limit, offset)
    with session_scope() as s:
        grp = _scope(s, group)
        cards = NR.explore(s, grp, q=q or "", status=status or "", show_disabled=bool(include_disabled))
        items = [_niche_card(k) for k in cards[off:off + lim]]
        return _envelope(grp, items, len(cards), lim, off, ["niche categories", "discovery_queries", "discovery_hits"],
                         NICHE_LIMITS)


@tool
def explore_niche(slug: str, group: str | None = "all") -> dict:
    """One niche category (slug from list_niches): description, seeds per sub-niche, research status, a few
    stored channel and video examples with their raw values and dates, and the languages channels report.
    Stored rows only, no YouTube call. Owned channels and channels the owner hid are left out."""
    from .services import niche_radar as NR
    with session_scope() as s:
        grp = _scope(s, group)
        cat = _niche(s, slug)
        k = NR.build_card(s, cat, grp)
        out = _niche_card(k)
        out.update({
            "context": _context(grp),
            "seeds": list(cat.seeds),
            "sub_niches": [{"name": sn.name, "seeds": list(sn.seeds), "status": k.sub_status.get(sn.name)}
                           for sn in cat.sub_niches],
            "channel_examples": [{"title": ch.title, "channel_id": ch.youtube_channel_id,
                                  "subscribers": None if ch.subscribers_hidden else ch.subscribers,
                                  "subscribers_hidden": ch.subscribers_hidden, "videos": ch.videos,
                                  "created_at": _iso(ch.created_at), "language": ch.language,
                                  "country": ch.country, "stats_collected_at": _iso(ch.stats_date)}
                                 for ch in k.channels],
            "video_examples": [{"video_id": v.youtube_video_id, "title": v.title, "channel": v.channel_title,
                                "published_at": _iso(v.published_at), "seen_in_search_at": _iso(v.observed_at)}
                               for v in k.videos],
            "languages": [{"language": lang, "channels": n} for lang, n in k.languages],
            "limitations": list(BASE_LIMITATIONS) + list(NICHE_LIMITS),
        })
        return out


def _opt(v: int | None) -> str:
    return "" if v is None else str(int(v))


@tool
def get_niche_channels(slug: str, group: str | None = "all", sub_niche: str = "", q: str = "",
                       min_subscribers: int | None = None, max_subscribers: int | None = None,
                       language: str = "", sort: str = "found", page: int = 1, country: str = "",
                       min_views: int | None = None, max_views: int | None = None,
                       min_videos: int | None = None, max_videos: int | None = None) -> dict:
    """Channels this niche's saved searches found, as on the niche's channel table (50 a page): raw subscriber,
    view and video counts with the date they were collected, first found, stored upload dates and language.
    sort: found, subs_desc, subs_asc, created_desc, created_asc, upload_desc or name. country: two-letter codes
    the channel declares itself (blank never matches). Ranges leave out channels whose counts weren't collected.
    No ranking or score; owned and hidden channels are left out."""
    from .services import niche_tables as NT
    if sort not in NT.CHANNEL_SORTS:
        raise ToolError(f"sort must be one of: {', '.join(NT.CHANNEL_SORTS)}")
    with session_scope() as s:
        grp = _scope(s, group)
        cat = _niche(s, slug)
        t = NT.niche_channels(s, cat, grp, q=q or "", sub_niche=sub_niche or "",
                              min_subs="" if min_subscribers is None else str(min_subscribers),
                              max_subs="" if max_subscribers is None else str(max_subscribers),
                              language=language or "", sort=sort, page=max(1, int(page or 1)),
                              country=country or "", min_views=_opt(min_views), max_views=_opt(max_views),
                              min_videos=_opt(min_videos), max_videos=_opt(max_videos))
        if t.errors:
            raise ToolError("; ".join(t.errors))
        items = [{"title": r.channel.title, "channel_id": r.channel.youtube_channel_id,
                  "subscribers": None if r.subscribers_hidden else r.subscribers,
                  "subscribers_hidden": r.subscribers_hidden, "views": r.views, "videos": r.videos,
                  "stats_collected_at": _iso(r.stats_date), "first_found": _iso(r.first_found),
                  "created_at": _iso(r.channel.channel_created_at),
                  "earliest_stored_upload": _iso(r.earliest_upload), "latest_stored_upload": _iso(r.latest_upload),
                  "language": r.language, "groups": r.labels} for r in t.rows]
        off = (t.page - 1) * NT.PER_PAGE
        out = _envelope(grp, items, t.total, NT.PER_PAGE, off, ["discovery_hits", "channels", "channel_snapshots"],
                        NICHE_LIMITS + ("Use page=N for more; this table pages by 50.",))
        out["paging"]["page"], out["paging"]["pages"] = t.page, t.pages
        return out


@tool
def get_niche_videos(slug: str, group: str | None = "all", window: str = "7d", sort: str = "newest",
                     sub_niche: str = "", language: str = "", limit: int = 50, min_views: int | None = None,
                     max_views: int | None = None, min_minutes: int | None = None, max_minutes: int | None = None,
                     length: str = "") -> dict:
    """Videos this niche's saved searches found, as in the niche Video Lab: title, channel, publish date, when
    the search first found it, and lifetime views as YouTube reported them on the date shown (null when not
    collected). window: 24h, 7d, 14d, 30d, 60d, 90d, 180d, 365d or all (by publish date; only videos a search found
    in the last 30 days are stored). sort: newest, views, longest or shortest. length: short (3 minutes or less,
    which the API can't confirm is a Short) or long. View and length filters leave out videos without stored
    figures. 'views' sorts by a raw lifetime value: it is not a viral, outlier or trend label."""
    from .services import niche_tables as NT
    if window not in NT.VIDEO_WINDOWS or window == "custom":
        raise ToolError("window must be one of: " + ", ".join(k for k in NT.VIDEO_WINDOWS if k != "custom"))
    if length not in NT.VIDEO_LENGTHS:
        raise ToolError("length must be short, long or empty")
    if sort not in NT.VIDEO_SORTS:
        raise ToolError(f"sort must be one of: {', '.join(NT.VIDEO_SORTS)}")
    lim = max(1, min(int(limit or 50), MAX_PAGE))
    with session_scope() as s:
        grp = _scope(s, group)
        cat = _niche(s, slug)
        try:
            rows = NT.niche_videos(s, cat, grp, window=window, sort=sort, sub_niche=sub_niche or "",
                                   language=language or "", min_views=_opt(min_views), max_views=_opt(max_views),
                                   min_minutes=_opt(min_minutes), max_minutes=_opt(max_minutes), length=length)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        items = [{"video_id": r.youtube_video_id, "title": r.title, "channel": r.channel.title,
                  "channel_id": r.channel.youtube_channel_id, "published_at": _iso(r.published_at),
                  "first_found": _iso(r.found_at), "views": r.views, "views_collected_at": _iso(r.stats_date),
                  "duration_seconds": r.duration, "language": r.language} for r in rows[:lim]]
        return _envelope(grp, items, len(rows), lim, 0, ["discovery_hits", "videos", "video_snapshots"], NICHE_LIMITS)


@tool
def get_niche_ideas(slug: str, group: str | None = "all") -> dict:
    """Keyword suggestions and content openings for one niche, as on its Keywords and ideas page. Keywords are
    'observed' (seen in stored titles or tags, with how many channels and videos) or 'generated' (a pattern from
    a seed, no evidence of demand). Openings compare each seed with the owner's own uploads in ONE group (pass a
    group slug; with 'all' nothing is compared): a word match only, never proof a topic is open or trending.
    No search volume, difficulty, CPC or RPM exists here."""
    from .services import niche_ideas as NI
    with session_scope() as s:
        grp = _scope(s, group)
        cat = _niche(s, slug)
        i = NI.niche_ideas(s, cat, grp)
        kw = lambda k: {"phrase": k.s.phrase, "evidence": "observed" if k.s.observed else "generated",  # noqa: E731
                        "basis": k.s.basis, "channels": k.s.channels if k.s.observed else None,
                        "videos": k.s.videos if k.s.observed else None, "from_seeds": k.seeds}
        return {
            "context": _context(grp), "niche": cat.name, "seeds_used": i.seeds_used,
            "keywords": [kw(k) for k in i.observed + i.generated],
            "keywords_marked_not_relevant": i.hidden_keywords,
            "openings": [{"seed": o.seed, "sub_niche": o.sub_niche or None, "status": o.status,
                          "status_text": NI.OPPORTUNITY_TEXT[o.status], "reason": o.reason,
                          "niche_videos": o.niche_videos if o.run else None,
                          "niche_channels": o.niche_channels if o.run else None,
                          "own_uploads": [v.youtube_video_id for v in o.own_uploads],
                          "similar_own_uploads": [{"video_id": v.youtube_video_id, "match": b}
                                                  for v, b in o.similar_uploads]} for o in i.opportunities],
            "reference_channels": [{"title": c.title, "channel_id": c.youtube_channel_id,
                                    "classification": c.classification} for c in i.references],
            "notes": i.notes,
            "limitations": list(BASE_LIMITATIONS) + list(NICHE_LIMITS),
        }


@tool
def get_niche_refresh_plan(slug: str, group: str | None = "all") -> dict:
    """How fresh one niche's research is and what one refresh would cost: each saved search with its state
    (never run, can run now, due by schedule, ran in the last 20 hours, turned off), schedule, last run, next due
    and results of its last run; an upper-bound quota estimate against what is left today; seeds not saved yet;
    and recent runs. Reads only. This tool never runs a search: the owner runs it from the app's niche page."""
    from .services import niche_refresh as NF
    with session_scope() as s:
        grp = _scope(s, group)
        cat = _niche(s, slug)
        p = NF.refresh_plan(s, cat, grp, get_settings())
        e = p.estimate
        return {
            "context": _context(grp), "niche": cat.name, "last_researched": _iso(p.last_researched),
            "searches": [{"id": x.query.id, "query": x.query.query_text, "state": x.state, "state_text": x.state_text,
                          "schedule": x.query.schedule, "last_run_at": _iso(x.last_run_at),
                          "next_due_at": _iso(x.next_due_at), "last_run_results": x.last_results if x.last_run_at else None}
                         for x in p.searches],
            "quota_estimate": {"searches_to_run": e.search_calls, "search_units": e.search_units,
                               "search_units_left_today": e.search_left, "other_units_at_most": e.default_units_max,
                               "other_units_left_today": e.default_left, "fits_today": e.fits,
                               "basis": "Upper bound from the app's configured unit costs; already stored channels "
                                        "and videos are not fetched again, so a run usually costs less."},
            "seeds_not_saved": p.unsaved_seeds,
            "recent_runs": [{"started_at": _iso(r.started_at), "status": r.status, "searches": r.searches,
                             "results_in_whole_run": r.results, "channels_first_seen_in_whole_run": r.new_channels,
                             "other_searches_in_run": r.other_searches,
                             "this_niche_stored_results": r.niche_results,
                             "this_niche_new_channels": r.niche_new_channels,
                             "error": r.errors} for r in p.history],
            "notes": p.notes,
        }


TOOL_NAMES = TOOL_NAMES + ("list_niches", "explore_niche", "get_niche_channels", "get_niche_videos",
                           "get_niche_ideas", "get_niche_refresh_plan")
