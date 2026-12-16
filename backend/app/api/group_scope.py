"""Research-group filter for the JSON API (Phase A, A1).

Every list/read endpoint takes an optional `group` (a research group slug, e.g.
firearms-survival or technology). Without it, the endpoint behaves as before. With it, only data
linked to that group is returned:

- channels: linked to the group (any role), or found by the group's own searches and not yet put in
  any group by the owner (groups.research_member). A channel the owner put in another group never
  shows up, and an owner's channel listed in config/channel_profiles.json for another group is
  always left out, even if a database row is out of date.
- videos, notes, alerts, audience questions: through their channel (or topic) above.
- discovery searches: the search's own group, or a search of one of the group's topics.
- topics and gaps: the topic's group (topics.topic_group).
- reports: reports built for this group, and research briefs of this group's topics. Reports for
  "all research" hold several groups' data, so they are left out of a group's list.

Unknown group -> 404. Nothing here counts, ranks or combines groups.
"""
from __future__ import annotations

import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, ChannelGroupLink, DiscoveryQuery, Report, ResearchTopic
from ..services import groups as G


def resolve(session: Session, group: str | None):
    """None / '' / 'all' -> None (no filter). Unknown slug -> HTTP 404."""
    if group is None or not str(group).strip():
        return None
    try:
        return G.resolve_scope(session, group)
    except G.GroupError as exc:
        raise HTTPException(404, f"Unknown research group {group!r}. {exc}".strip()) from exc


def _other_groups_owned(grp) -> set[str]:
    return {cid for cid, slug in G.configured_owned_ids().items() if slug and slug != grp.slug}


def channel_ids(session: Session, grp) -> set[int]:
    """Channel row IDs that belong to the group (see module docstring)."""
    blocked = _other_groups_owned(grp)
    return {cid for cid, ycid in session.execute(
        select(Channel.id, Channel.youtube_channel_id).where(G.research_member(grp)))
        if ycid not in blocked}


def foreign_youtube_ids(session: Session, grp) -> set[str]:
    """YouTube channel IDs the owner put only in other groups (or owned channels of other groups).
    Used to keep them out of stored search results shown for this group."""
    linked: dict[str, set[int]] = {}
    for ycid, gid in session.execute(select(Channel.youtube_channel_id, ChannelGroupLink.group_id)
                                     .join(ChannelGroupLink, ChannelGroupLink.channel_id == Channel.id)):
        linked.setdefault(ycid, set()).add(gid)
    out = {ycid for ycid, gids in linked.items() if grp.id not in gids}
    return out | _other_groups_owned(grp)


def topic_ids(session: Session, grp) -> set[int]:
    from ..services.topics import topic_group
    return {t.id for t in session.scalars(select(ResearchTopic))
            if (tg := topic_group(session, t)) is not None and tg.id == grp.id}


def query_ids(session: Session, grp) -> set[int]:
    from ..services.topics import topic_searches
    ids = set(session.scalars(select(DiscoveryQuery.id).where(DiscoveryQuery.group_id == grp.id)))
    for tid in topic_ids(session, grp):
        ids |= {q.id for q in topic_searches(session, session.get(ResearchTopic, tid))}
    # A search another group owns is never shown here, even if a topic points at it.
    other = set(session.scalars(select(DiscoveryQuery.id).where(
        DiscoveryQuery.group_id.is_not(None), DiscoveryQuery.group_id != grp.id)))
    return ids - other


def report_in_group(session: Session, r: Report, grp, topics: set[int] | None = None) -> bool:
    try:
        params = json.loads(r.params_json or "{}")
    except ValueError:
        return False
    if params.get("group") == grp.slug:
        return True
    key = str(params.get("key") or "")
    if r.report_type == "topic" and key.startswith("topic:") and key[6:].isdigit():
        return int(key[6:]) in (topics if topics is not None else topic_ids(session, grp))
    return False


def require_channel(session: Session, grp, channel_id: int) -> None:
    if grp is not None and channel_id not in channel_ids(session, grp):
        raise HTTPException(404, f"channel not found in research group {grp.slug!r}")


def filter_runs(results, presence: dict, channels: dict, foreign: set[str]) -> None:
    """Drop other groups' channels from stored search runs (in place)."""
    for m in results:
        m.hits = [h for h in m.hits if h.youtube_channel_id not in foreign]
    for ycid in [c for c in presence if c in foreign]:
        presence.pop(ycid, None)
        channels.pop(ycid, None)
