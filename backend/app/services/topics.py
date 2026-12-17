"""Topic evidence: several searches per topic, pinned videos/channels, and a raw coverage check.

A topic is something the owner wants to research. It can hold:
- several saved searches the owner typed (its first search is ResearchTopic.query_id; more are
  TopicQuery rows). Each search's latest results are shown in the API's order.
- videos and channels the owner pinned as evidence (TopicEvidence: YouTube ID + optional note).
  Titles and figures come from stored API data and disappear under the 30-day rule; the pin and
  the note stay, with a link to YouTube.
- a coverage check ("content gap"): which of the owner's own stored uploads contain every word
  of each search. It's a plain word match on titles and descriptions, shown as two lists side by
  side (what the search returned / what you have). There's no score, count, ranking or judgment
  of what a video is about; the owner reads the lists and decides.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..models import (
    TOPIC_EVIDENCE_KINDS, Channel, ChannelSnapshot, DiscoveryQuery, ResearchTopic, TopicEvidence, TopicQuery, Video,
    VideoSnapshot,
)
from .discovery import add_query
from .video_search import RunResults, latest_run_results

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
MAX_NOTE = 2000


class TopicError(ValueError):
    pass


def _topic(session: Session, topic_id: int) -> ResearchTopic:
    t = session.get(ResearchTopic, topic_id)
    if t is None:
        raise TopicError("Topic not found.")
    return t


def topic_searches(session: Session, topic: ResearchTopic) -> list[DiscoveryQuery]:
    """The topic's first search, then the ones added later, without repeats."""
    out: list[DiscoveryQuery] = []
    if topic.query is not None:
        out.append(topic.query)
    for tq in session.scalars(select(TopicQuery).where(TopicQuery.topic_id == topic.id).order_by(TopicQuery.id)):
        if tq.query not in out:
            out.append(tq.query)
    return out


def add_topic_search(session: Session, topic_id: int, query_text: str, *, region_code: str | None = "US",
                     relevance_language: str | None = "en") -> tuple[DiscoveryQuery, bool]:
    """Attach another typed search to a topic. Returns (query, newly attached)."""
    t = _topic(session, topic_id)
    q, _ = add_query(session, query_text, niche=t.niche.name if t.niche else None, region_code=region_code,
                     relevance_language=relevance_language, published_within_days=None, schedule="manual",
                     group=t.group if t.group is not None else None)
    if q in topic_searches(session, t):
        return q, False
    if t.query_id is None:
        t.query_id = q.id
    else:
        session.add(TopicQuery(topic_id=t.id, query_id=q.id))
    session.flush()
    return q, True


def remove_topic_search(session: Session, topic_id: int, query_id: int) -> None:
    """Detach a search from the topic. The saved search itself stays on Keyword Research."""
    t = _topic(session, topic_id)
    if t.query_id == query_id:
        nxt = session.scalar(select(TopicQuery).where(TopicQuery.topic_id == t.id).order_by(TopicQuery.id).limit(1))
        t.query_id = nxt.query_id if nxt else None
        if nxt:
            session.delete(nxt)
    else:
        tq = session.scalar(select(TopicQuery).where(TopicQuery.topic_id == t.id, TopicQuery.query_id == query_id))
        if tq is None:
            raise TopicError("That search isn't part of this topic.")
        session.delete(tq)
    session.flush()


def pin_evidence(session: Session, topic_id: int, kind: str, youtube_id: str, note: str | None = None
                 ) -> tuple[TopicEvidence, bool]:
    _topic(session, topic_id)
    youtube_id = (youtube_id or "").strip()
    if kind not in TOPIC_EVIDENCE_KINDS:
        raise TopicError(f"kind must be one of {TOPIC_EVIDENCE_KINDS}")
    if not (VIDEO_ID if kind == "video" else CHANNEL_ID).match(youtube_id):
        raise TopicError(f"{youtube_id!r} is not a YouTube {kind} ID.")
    note = (note or "").strip() or None
    if note and len(note) > MAX_NOTE:
        raise TopicError(f"Note is longer than {MAX_NOTE} characters.")
    ev = session.scalar(select(TopicEvidence).where(TopicEvidence.topic_id == topic_id, TopicEvidence.kind == kind,
                                                    TopicEvidence.youtube_id == youtube_id))
    if ev is not None:
        if note and not ev.note:
            ev.note = note
        return ev, False
    ev = TopicEvidence(topic_id=topic_id, kind=kind, youtube_id=youtube_id, note=note)
    session.add(ev)
    session.flush()
    return ev, True


def unpin_evidence(session: Session, topic_id: int, evidence_id: int) -> None:
    ev = session.get(TopicEvidence, evidence_id)
    if ev is None or ev.topic_id != topic_id:
        raise TopicError("Pinned item not found.")
    session.delete(ev)
    session.flush()


@dataclass
class PinnedItem:
    evidence: TopicEvidence
    video: Video | None = None
    video_snapshot: VideoSnapshot | None = None
    channel: Channel | None = None
    channel_snapshot: ChannelSnapshot | None = None


def _newest(session, model, column, value):
    return session.scalar(select(model).where(column == value).order_by(model.collected_at.desc()).limit(1))


def pinned_items(session: Session, topic_id: int) -> list[PinnedItem]:
    out = []
    for ev in session.scalars(select(TopicEvidence).where(TopicEvidence.topic_id == topic_id)
                              .order_by(TopicEvidence.added_at, TopicEvidence.id)):
        item = PinnedItem(ev)
        if ev.kind == "video":
            item.video = session.scalar(select(Video).where(Video.youtube_video_id == ev.youtube_id))
            if item.video:
                item.video_snapshot = _newest(session, VideoSnapshot, VideoSnapshot.video_id, item.video.id)
                item.channel = item.video.channel
        else:
            item.channel = session.scalar(select(Channel).where(Channel.youtube_channel_id == ev.youtube_id))
            if item.channel:
                item.channel_snapshot = _newest(session, ChannelSnapshot, ChannelSnapshot.channel_id, item.channel.id)
        out.append(item)
    return out


def search_words(text: str) -> list[str]:
    """The words of a typed search, lower-cased, without punctuation or repeats."""
    words = re.findall(r"[^\W_]+(?:['’][^\W_]+)?", (text or "").lower())
    return list(dict.fromkeys(words))


def own_uploads_matching(session: Session, text: str, limit: int = 20, *, group=None,
                         require_group: bool = False) -> list[Video]:
    """Your own channels' stored uploads whose title or description contains every word of `text`.

    With a research group, only the owned channels linked to that group count, so a tech upload is
    never offered as coverage for a firearms topic. With require_group and no group, nothing matches.
    """
    from . import groups as G
    words = search_words(text)
    if not words:
        return []
    if group is None and require_group:
        return []
    conds = [or_(Video.title.ilike(f"%{w}%"), Video.description.ilike(f"%{w}%")) for w in words]
    owned = Channel.is_owned.is_(True)
    if group is not None:
        owned = G.in_group(group, ("owned",))
    return list(session.scalars(
        select(Video).join(Channel, Video.channel_id == Channel.id)
        .where(owned, and_(*conds))
        .order_by(Video.published_at.desc()).limit(limit)))


def own_uploads_related(session: Session, text: str, *, group=None, require_group: bool = False,
                        exclude_ids=(), limit: int = 10, scan: int = 2000) -> list[tuple[Video, str]]:
    """Your own uploads (in the group) whose wording is close to or partly matches `text`, though they may not
    contain every word: e.g. "Reviewing the Glock19" for "glock 19 review". Query-time only; nothing is stored.
    Returns (video, band) with band "close" or "partial", close ones first, newest first within a band."""
    from . import groups as G
    from .text_match import match_band, terms
    if not terms(text) or (group is None and require_group):
        return []
    owned = Channel.is_owned.is_(True) if group is None else G.in_group(group, ("owned",))
    skip = set(exclude_ids)
    found = {"close": [], "partial": []}
    for v in session.scalars(select(Video).join(Channel, Video.channel_id == Channel.id).where(owned)
                             .order_by(Video.published_at.desc()).limit(scan)):
        if v.id in skip:
            continue
        band = match_band(text, f"{v.title or ''} {v.description or ''}") or match_band(text, v.title)
        if band:
            found[band].append(v)
    return ([(v, "close") for v in found["close"]] + [(v, "partial") for v in found["partial"]])[:limit]


GAP_LIMITATIONS = (
    "Word match on stored titles and descriptions only (every word, then close or partial wording); no search "
    "volume, demand or growth figure exists.",
    "\"No match found\" doesn't prove the topic is uncovered: an upload may cover it in other words.",
    "Only your channels linked to this topic's research group are checked.",
    "Stored YouTube data is deleted after 30 days, so older uploads may be missing.",
)


@dataclass
class SearchCoverage:
    query: DiscoveryQuery
    results: RunResults | None
    your_uploads: list[Video] = field(default_factory=list)
    group: object | None = None
    checked: bool = True          # False when the topic has no research group to compare against
    reason: str = ""
    run_at: object | None = None  # when the search last ran (the evidence date)
    related_uploads: list = field(default_factory=list)  # (Video, "close"|"partial") without every word

    @property
    def gap(self) -> bool:
        """True only when no upload has every word AND none has close or partial wording."""
        return self.checked and not self.your_uploads and not self.related_uploads

    @property
    def search_url(self) -> str:
        from urllib.parse import quote_plus
        return "https://www.youtube.com/results?search_query=" + quote_plus(self.query.query_text)

    @property
    def limitations(self) -> tuple[str, ...]:
        return GAP_LIMITATIONS


def _coverage_reason(group, uploads, checked: bool, related=()) -> str:
    if not checked:
        return "Topic isn't linked to a research group, so no uploads were compared."
    if uploads:
        return f"{len(uploads)} of your {group.name} uploads contain every word of this search."
    if related:
        close = sum(1 for _, b in related if b == "close")
        return (f"No {group.name} upload has every word, but {len(related)} use similar wording"
                f" ({close} close, {len(related) - close} partial). Check them before treating this as a gap.")
    return (f"No match found: none of your stored {group.name} uploads have these words or similar wording. "
            "This doesn't prove it's uncovered; an upload may use other words.")


def topic_group(session: Session, topic: ResearchTopic):
    if topic.group is not None:
        return topic.group
    if topic.niche is not None and topic.niche.group is not None:
        return topic.niche.group
    return None


def topic_coverage(session: Session, topic: ResearchTopic, results_per_search: int = 15) -> list[SearchCoverage]:
    """For each of the topic's searches: its latest results (other channels, API order) next to your
    own stored uploads in the topic's research group containing all of its words."""
    from . import groups as G
    grp = topic_group(session, topic)
    out = []
    for q in topic_searches(session, topic):
        res = latest_run_results(session, q.id)
        if res is not None:
            res.rows = [r for r in res.rows if not (r.channel and G.is_owners_channel(r.channel))][:results_per_search]
        uploads = own_uploads_matching(session, q.query_text, group=grp, require_group=True)
        rel = own_uploads_related(session, q.query_text, group=grp, require_group=True,
                                  exclude_ids=[v.id for v in uploads]) if not uploads else []
        out.append(SearchCoverage(q, res, uploads, grp, grp is not None,
                                  _coverage_reason(grp, uploads, grp is not None, rel), q.last_run_at, rel))
    return out


def gaps_overview(session: Session, group=None) -> list[tuple[ResearchTopic, list[SearchCoverage]]]:
    """Open topics with, for each search, whether any of your stored uploads in the same research
    group contain its words. With a group, only that group's topics are listed."""
    stmt = select(ResearchTopic).where(ResearchTopic.status == "open").order_by(ResearchTopic.created_at.desc())
    out = []
    for t in session.scalars(stmt):
        grp = topic_group(session, t)
        if group is not None and (grp is None or grp.id != group.id):
            continue
        rows = []
        for q in topic_searches(session, t):
            up = own_uploads_matching(session, q.query_text, limit=3, group=grp, require_group=True)
            rel = own_uploads_related(session, q.query_text, group=grp, require_group=True, limit=3) if not up else []
            rows.append(SearchCoverage(q, None, up, grp, grp is not None,
                                       _coverage_reason(grp, up, grp is not None, rel), q.last_run_at, rel))
        out.append((t, rows))
    return out


def compare_topics(session: Session, a_id: int, b_id: int) -> dict:
    """Two research topics of the SAME group side by side, from stored records only: their searches with the last
    run date and whether any of the owner's uploads in that group contain the search's words, the audience
    problems the owner recorded, opportunities and saved briefs on each topic, and the channels that appear in
    both topics' latest stored search results. Nothing is counted, scored or ranked; topics of two groups are
    refused (groups stay separate unless the owner asks for a cross-niche analysis)."""
    from ..models import Opportunity, SavedBrief
    from .research_workflow import audience_problems
    from .video_search import latest_run_results
    if a_id == b_id:
        raise TopicError("Pick two different topics.")
    ta, tb = _topic(session, a_id), _topic(session, b_id)
    ga, gb = topic_group(session, ta), topic_group(session, tb)
    if ga is None or gb is None:
        raise TopicError("Both topics need a research group before they can be compared.")
    if ga.id != gb.id:
        raise TopicError(f"{ta.title} is in {ga.name} and {tb.title} is in {gb.name}. Topics of different research "
                         "groups are not compared, because groups are kept separate.")

    def side(t):
        searches, channels = [], {}
        for cov in topic_coverage(session, t):
            searches.append({"query": cov.query.query_text, "last_run_at": cov.run_at, "search_url": cov.search_url,
                             "your_uploads_with_its_words": [v.title for v in cov.your_uploads],
                             "your_uploads_with_similar_wording": [{"title": v.title, "match": b}
                                                                   for v, b in cov.related_uploads],
                             "gap": cov.gap})
            res = latest_run_results(session, cov.query.id)
            for r in (res.rows if res else []):
                if r.channel is not None:
                    channels.setdefault(r.channel.youtube_channel_id, r.channel)
        return {"id": t.id, "title": t.title, "status": t.status, "searches": searches,
                "audience_problems": [n.body for n in audience_problems(session, t)],
                "opportunities": [{"id": o.id, "title": o.title, "status": o.status} for o in session.scalars(
                    select(Opportunity).where(Opportunity.topic_id == t.id).order_by(Opportunity.id))],
                "saved_briefs": [{"id": b.id, "status": b.status, "created_at": b.created_at,
                                  "complete": b.complete} for b in session.scalars(
                    select(SavedBrief).where(SavedBrief.topic_id == t.id).order_by(SavedBrief.id))],
                "_channels": channels}

    sa, sb = side(ta), side(tb)
    both = [sa["_channels"][k] for k in sa["_channels"] if k in sb["_channels"]]
    del sa["_channels"], sb["_channels"]
    return {"group": ga.slug, "group_name": ga.name, "a": sa, "b": sb,
            "channels_in_both_latest_results": [{"title": c.title, "youtube_channel_id": c.youtube_channel_id,
                                                 "url": f"https://www.youtube.com/channel/{c.youtube_channel_id}"}
                                                for c in both],
            "limitations": ["Stored records only; nothing here is counted, scored or ranked, and no demand or "
                            "growth figure is implied.",
                            "'gap' means none of your stored uploads in this group contain every word of the "
                            "search or use close or partial wording; an upload may still cover it in other words.",
                            "Channels in both results come from each search's latest stored run; a newer search "
                            "may show different channels."]}
