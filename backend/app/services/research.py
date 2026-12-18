"""User-driven research records: classification, review status, profiles, relationships, notes.

Everything here is written by the user (or by Claude through the MCP server's explicitly
enabled write tools). Nothing is inferred from YouTube data.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    CLASSIFICATIONS, NOTE_KINDS, Channel, ChannelProfile, ChannelRelationship, ResearchNote, ResearchTopic, Video,
)
from .discovery import add_query

PROFILE_FIELDS = ("purpose", "content_pillars", "target_audience", "title_guidelines",
                  "thumbnail_guidelines", "script_guidelines", "editing_guidelines")
RELATIONSHIP_TYPES = tuple(c for c in CLASSIFICATIONS if c not in ("owned", "unclassified"))
REVIEW_ACTIONS = {
    # action: (tracking_status, collect uploads daily?)
    "track": ("tracked", True),
    "ignore": ("ignored", False),
    "reviewed": ("reviewed", False),
    "untrack": ("reviewed", False),
}
SUBJECT_TYPES = ("channel", "video", "topic", "general")


def is_web_url(url: str | None) -> bool:
    """Only http(s) links are stored or rendered (a javascript: link would run in the dashboard)."""
    from urllib.parse import urlsplit
    if not url:
        return False
    parts = urlsplit(url.strip())
    return parts.scheme.lower() in ("http", "https") and bool(parts.netloc)


class ResearchError(ValueError):
    pass


_SUBJECT_MODELS = {"channel": Channel, "video": Video, "topic": ResearchTopic}


def _channel(session: Session, channel_id: int) -> Channel:
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise ResearchError("channel not found")
    return ch


def classify_channel(session: Session, channel_id: int, classification: str, *, group: str | None = None,
                     reason: str | None = None, by: str = "user") -> Channel:
    """Set what a channel is to us. 'owned' is only set by adding an owned channel.
    group: also link it to that research group (competitor or reference role), explicitly.
    Every change is written to the channel's review history."""
    from .groups import CLASSIFICATION_ROLE, is_owners_channel, link_channel, log_event, set_labels
    if classification not in CLASSIFICATIONS or classification == "owned":
        raise ResearchError(f"classification must be one of {[c for c in CLASSIFICATIONS if c != 'owned']}")
    ch = _channel(session, channel_id)
    if ch.is_owned or is_owners_channel(ch):
        raise ResearchError("owned channels keep the 'owned' classification")
    if ch.classification != classification:
        log_event(session, ch, "classification", ch.classification, classification, reason=reason, by=by)
    ch.classification = classification
    if ch.tracking_status == "discovered":
        log_event(session, ch, "review_status", "discovered", "reviewed", reason=reason, by=by)
        ch.tracking_status = "reviewed"
        set_labels(session, ch, remove=["pending_review"], by=by, reason=reason)
    if group:
        link_channel(session, ch, group, CLASSIFICATION_ROLE.get(classification, "research"),
                     reason=reason or f"You classified it as {classification.replace('_', ' ')}", by=by)
    session.flush()
    return ch


def review_channel(session: Session, channel_id: int, action: str, *, by: str = "user") -> Channel:
    from .groups import log_event, set_labels
    if action not in REVIEW_ACTIONS:
        raise ResearchError(f"action must be one of {list(REVIEW_ACTIONS)}")
    ch = _channel(session, channel_id)
    if ch.is_owned:
        raise ResearchError("owned channels can't be reviewed or ignored here")
    new_status, enabled = REVIEW_ACTIONS[action]
    if ch.tracking_status != new_status:
        log_event(session, ch, "review_status", ch.tracking_status, new_status, by=by)
    ch.tracking_status, ch.is_enabled = new_status, enabled
    set_labels(session, ch, remove=["pending_review"], by=by)
    session.flush()
    return ch


def get_profile(session: Session, channel_id: int) -> ChannelProfile | None:
    return session.get(ChannelProfile, channel_id)


def upsert_profile(session: Session, channel_id: int, **fields: str | None) -> ChannelProfile:
    _channel(session, channel_id)
    unknown = set(fields) - set(PROFILE_FIELDS)
    if unknown:
        raise ResearchError(f"unknown profile fields: {sorted(unknown)}")
    prof = session.get(ChannelProfile, channel_id) or ChannelProfile(channel_id=channel_id)
    session.add(prof)
    for k, v in fields.items():
        if v is not None:
            setattr(prof, k, v.strip() or None)
    session.flush()
    return prof


def add_relationship(session: Session, owned_channel_id: int, other_channel_id: int,
                     relationship_type: str, note: str | None = None) -> ChannelRelationship:
    if relationship_type not in RELATIONSHIP_TYPES:
        raise ResearchError(f"relationship_type must be one of {list(RELATIONSHIP_TYPES)}")
    owned = _channel(session, owned_channel_id)
    if not owned.is_owned:
        raise ResearchError("the first channel must be one of your owned channels")
    if owned_channel_id == other_channel_id:
        raise ResearchError("a channel can't be related to itself")
    other = _channel(session, other_channel_id)
    if other.is_owned:
        raise ResearchError(f"{other.title or other.youtube_channel_id} is one of your own channels; "
                            "it can't be a competitor or reference of another of your channels")
    rel = session.scalar(select(ChannelRelationship).where(
        ChannelRelationship.owned_channel_id == owned_channel_id,
        ChannelRelationship.other_channel_id == other_channel_id,
        ChannelRelationship.relationship_type == relationship_type))
    if rel is None:
        rel = ChannelRelationship(owned_channel_id=owned_channel_id, other_channel_id=other_channel_id,
                                  relationship_type=relationship_type)
        session.add(rel)
        # The owner said B relates to their channel A, so B joins A's research group(s) explicitly.
        from .groups import CLASSIFICATION_ROLE, link_channel, links_of
        for link in links_of(session, [owned.id])[owned.id]:
            if link.role == "owned":
                link_channel(session, other, link.group, CLASSIFICATION_ROLE.get(relationship_type, "research"),
                             reason=f"You marked it as {relationship_type.replace('_', ' ')} of {owned.title}")
    if note is not None:
        rel.note = note.strip() or None
    session.flush()
    return rel


def remove_relationship(session: Session, relationship_id: int) -> bool:
    """True if a relationship was removed, False if there was none with that id."""
    rel = session.get(ChannelRelationship, relationship_id)
    if rel is None:
        return False
    session.delete(rel)
    session.flush()
    return True


def relationships_for(session: Session, channel_id: int) -> list[ChannelRelationship]:
    return list(session.scalars(select(ChannelRelationship).where(
        (ChannelRelationship.owned_channel_id == channel_id) | (ChannelRelationship.other_channel_id == channel_id))))


def add_note(session: Session, body: str, *, subject_type: str = "general", subject_id: int | None = None,
             kind: str = "note", source_url: str | None = None, created_by: str = "user",
             match_words: str | None = None) -> ResearchNote:
    body = (body or "").strip()
    if not body:
        raise ResearchError("note is empty")
    if subject_type not in SUBJECT_TYPES:
        raise ResearchError(f"subject_type must be one of {SUBJECT_TYPES}")
    if kind not in NOTE_KINDS:
        raise ResearchError(f"kind must be one of {NOTE_KINDS}")
    if kind == "fact" and not (source_url or "").strip():
        raise ResearchError("a verified fact needs a source URL (primary source)")
    if subject_type != "general" and subject_id is None:
        raise ResearchError("subject_id is required for channel/video/topic notes")
    if created_by == "mcp" or kind == "audience_problem":
        # Claude's notes and audience problems are kept for good and feed briefs; they may not carry API figures.
        from .research_workflow import raw_figures
        figs = raw_figures(body)
        if figs:
            raise ResearchError(f"this note is kept beyond 30 days, so it can't quote YouTube figures ({figs[0]}); "
                                "refer to the video or channel instead")
    if subject_type != "general" and session.get(_SUBJECT_MODELS[subject_type], subject_id) is None:
        raise ResearchError(f"{subject_type} {subject_id} not found")
    source_url = (source_url or "").strip() or None
    if source_url and not is_web_url(source_url):
        raise ResearchError("source URL must start with http:// or https://")
    match_words = " ".join((match_words or "").split())[:256] or None
    if kind == "audience_problem" and subject_type != "topic":
        raise ResearchError("an audience problem is recorded on a topic (subject_type=topic)")
    note = ResearchNote(subject_type=subject_type, subject_id=subject_id, kind=kind, body=body,
                        source_url=source_url, created_by=created_by, match_words=match_words)
    session.add(note)
    session.flush()
    return note


def notes_for(session: Session, subject_type: str, subject_id: int | None) -> list[ResearchNote]:
    stmt = select(ResearchNote).where(ResearchNote.subject_type == subject_type)
    stmt = stmt.where(ResearchNote.subject_id.is_(None) if subject_id is None else ResearchNote.subject_id == subject_id)
    return list(session.scalars(stmt.order_by(ResearchNote.created_at.desc())))


def create_topic(session: Session, title: str, *, niche: str | None = None, query_text: str | None = None,
                 description: str | None = None, region_code: str | None = "US",
                 relevance_language: str | None = "en", group: str | None = None) -> ResearchTopic:
    """A saved topic. Its search query is what the user typed (defaults to the title).
    group: the research group it belongs to; none = global research (no owned channel compared)."""
    title = (title or "").strip()
    if not title:
        raise ResearchError("topic title is empty")
    from .groups import resolve_scope
    grp = group if hasattr(group, "slug") else (resolve_scope(session, group) if group else None)
    same = session.scalars(select(ResearchTopic).where(func.lower(ResearchTopic.title) == title.lower(),
                                                       ResearchTopic.status == "open")).all()
    if any(t.group_id == (grp.id if grp is not None else None) for t in same):
        raise ResearchError(f'An open topic called "{title}" already exists in this research group. Open it instead.')
    q, _ = add_query(session, query_text or title, niche=niche, region_code=region_code,
                     relevance_language=relevance_language, published_within_days=None, schedule="manual",
                     group=group)
    topic = ResearchTopic(title=title, query_id=q.id, niche_id=q.niche_id, description=description,
                          group_id=q.group_id)
    session.add(topic)
    session.flush()
    return topic
