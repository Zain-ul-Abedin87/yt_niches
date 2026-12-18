"""Research intelligence (audit remediation, 16 Dec 2026): competitor research, keyword evidence, opportunities,
independent niche research and channel-profile questions.

Rules every function here keeps:
- Facts (what YouTube or a named source showed, with link and date), hypotheses (unproven) and
  recommendations (proposed actions) are returned in separate fields and never blended.
- Nothing is counted, scored, ranked, categorised or compared across channels by the app (policy rows 16/19,
  46/62, 47; decision D3). Competitor "formats" are the raw duration and Shorts guess YouTube data gives;
  "topics" are the owner's own saved searches the competitor's videos appeared in.
- Owned channels are never competitors. Research groups stay separate unless the caller asks for global
  (ungrouped) research, which needs no owned channel or competitor at all.
- No search volume, difficulty, RPM, demand or growth figure is produced. Keyword evidence is only what the
  owner read from a named source, labelled by source type.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    KEYWORD_SOURCE_TYPES, OPPORTUNITY_STATUSES, SEARCH_INTENTS, Channel, DiscoveryHit, DiscoveryQuery,
    KeywordEvidence, KeywordList, KeywordListItem, KEYWORD_KINDS, Opportunity, OpportunityEvent, ResearchNote,
    ResearchTopic, SavedBrief, Video, utcnow,
)
from ..serializers import iso

FACT_KINDS = ("fact", "observation")
HYPOTHESIS_KINDS = ("hypothesis", "question")
RECOMMENDATION_KINDS = ("recommendation",)
RECENT_UPLOADS = 25

SOURCE_TYPE_TEXT = {
    "youtube_search_results": "YouTube search results (what a search showed; not demand or volume)",
    "google_search_demand": "Google Search demand (Keyword Planner ranges; NOT YouTube search volume)",
    "google_trends_relative": "Google Trends relative interest (0-100 scale, not counts)",
    "own_analytics": "Your own YouTube Analytics (only your channels)",
    "third_party_estimate": "Third-party estimate (the vendor's own model, not YouTube or Google figures)",
    "other_public_source": "Other public source you read (forum, Q&A site, article)",
}


class IntelligenceError(ValueError):
    pass


def _url(u: str | None) -> str | None:
    from .research import is_web_url
    u = (u or "").strip() or None
    if u and not is_web_url(u):
        raise IntelligenceError("source_url must be an http(s) link")
    return u


def _group(session: Session, ref):
    from . import groups as G
    if ref is None or str(ref).strip().lower() in ("", "global", "none"):
        return None
    return G.get_group(session, ref)


# ---- competitor intelligence ---------------------------------------------------------------------------------
def competitor_research(session: Session, channel: Channel, *, uploads: int = RECENT_UPLOADS,
                        share_question_text: bool = True) -> dict:
    """What one competitor publishes, from stored public data, plus the owner's notes split into facts,
    hypotheses and recommendations. Raw values only; nothing is categorised or counted."""
    from ..models import AudienceQuestion
    from . import groups as G
    if channel.is_owned:
        raise IntelligenceError(f"{channel.title} is one of your own channels; your channels are never "
                                "researched as competitors")
    vids = list(session.scalars(select(Video).where(Video.channel_id == channel.id)
                                .order_by(Video.published_at.desc()).limit(max(1, min(uploads, 50)))))
    links = G.links_of(session, [channel.id]).get(channel.id, [])
    group_ids = {l.group_id for l in links}
    names = {g.id: g for g in G.list_groups(session)}
    # Topics: the owner's own saved searches whose latest run listed one of this channel's videos.
    appeared = []
    for q in session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.last_run_at.is_not(None))):
        if group_ids and q.group_id is not None and q.group_id not in group_ids:
            continue  # another group's research stays out
        hit = session.scalar(select(DiscoveryHit).where(
            DiscoveryHit.query_id == q.id, DiscoveryHit.observed_at == q.last_run_at,
            DiscoveryHit.youtube_channel_id == channel.youtube_channel_id).order_by(DiscoveryHit.result_position))
        if hit is not None:
            appeared.append({"search": q.query_text, "region": q.region_code, "language": q.relevance_language,
                             "searched_at": iso(q.last_run_at), "youtube_order_position": hit.result_position,
                             "note": "YouTube's order for that run, not a ranking"})
    notes = list(session.scalars(select(ResearchNote).where(
        ResearchNote.subject_type == "channel", ResearchNote.subject_id == channel.id)
        .order_by(ResearchNote.created_at)))

    def _n(kinds):
        return [{"kind": n.kind, "text": n.body, "source_url": n.source_url, "written_by": n.created_by,
                 "written_at": iso(n.created_at)} for n in notes if n.kind in kinds]
    questions = []
    if share_question_text and vids:
        vid_ids = [v.youtube_video_id for v in vids]
        for q in session.scalars(select(AudienceQuestion).where(AudienceQuestion.youtube_video_id.in_(vid_ids))
                                 .limit(40)):
            questions.append({"text": q.text, "video_url": f"https://www.youtube.com/watch?v={q.youtube_video_id}",
                              "comment_published_at": iso(getattr(q, "comment_published_at", None))})
    return {
        "channel": {"title": channel.title, "youtube_channel_id": channel.youtube_channel_id,
                    "handle": channel.handle, "classification": channel.classification,
                    "source_url": f"https://www.youtube.com/channel/{channel.youtube_channel_id}",
                    "groups": [names[g].slug for g in group_ids if g in names]},
        "facts": {
            "recent_uploads": [{"title": v.title, "published_at": iso(v.published_at),
                                "duration_seconds": v.duration_seconds, "is_short_guess": v.is_short_guess,
                                "default_audio_language": v.default_audio_language,
                                "source_url": f"https://www.youtube.com/watch?v={v.youtube_video_id}",
                                "stored_at": iso(v.last_updated_at)} for v in vids],
            "appeared_in_your_searches": appeared,
            "audience_questions_on_these_videos": questions,
            "your_notes": _n(FACT_KINDS + ("note",)),
            "publishing_pattern": "Listed as raw upload dates above and on the channel's upload calendar; "
                                  "the app doesn't compute a frequency.",
        },
        "hypotheses": _n(HYPOTHESIS_KINDS),
        "recommendations": _n(RECOMMENDATION_KINDS),
        "limitations": [
            "Formats are YouTube's raw duration and Shorts guess, not a category the app assigned.",
            "Topics are your own saved searches this channel's videos appeared in; the app doesn't categorise "
            "other channels' videos (policy rows 16/19).",
            "Creative approaches and opportunities come from your notes or Claude's own reading of the links, "
            "never from automated analysis.",
            "Stored YouTube data is at most 30 days old; open the links for current data.",
        ],
    }


# ---- keyword and market evidence ------------------------------------------------------------------------------
def record_keyword_evidence(session: Session, phrase: str, *, source_type: str, observation: str,
                            group=None, region_code: str | None = None, language: str | None = None,
                            source_name: str | None = None, value_text: str | None = None,
                            search_intent: str = "unknown", source_url: str | None = None,
                            observed_on: date | None = None, created_by: str = "user") -> KeywordEvidence:
    """The owner's record of what one named source showed for a phrase. Only the owner records these (the MCP
    server has no write tool for them), so no figure here was produced by Claude or by the app."""
    phrase = " ".join((phrase or "").split())
    if not phrase:
        raise IntelligenceError("phrase is empty")
    if source_type not in KEYWORD_SOURCE_TYPES:
        raise IntelligenceError(f"source_type must be one of {KEYWORD_SOURCE_TYPES}")
    if search_intent not in SEARCH_INTENTS:
        raise IntelligenceError(f"search_intent must be one of {SEARCH_INTENTS}")
    observation = (observation or "").strip()
    if not observation:
        raise IntelligenceError("observation is empty: say what the source showed")
    url = _url(source_url)
    if source_type != "own_analytics" and not url:
        raise IntelligenceError("a source_url is required so the evidence can be checked later")
    if value_text and source_type in ("youtube_search_results", "other_public_source"):
        raise IntelligenceError(f"{source_type} gives no demand figure; leave value_text empty")
    grp = _group(session, group)
    row = KeywordEvidence(phrase=phrase, group_id=grp.id if grp else None,
                          region_code=(region_code or "").upper() or None, language=(language or "").lower() or None,
                          source_type=source_type, source_name=(source_name or "").strip() or None,
                          observation=observation, value_text=(value_text or "").strip() or None,
                          search_intent=search_intent, source_url=url,
                          observed_on=observed_on or utcnow().date(), created_by=created_by)
    session.add(row)
    session.flush()
    return row


def keyword_evidence_dict(r: KeywordEvidence) -> dict:
    return {"id": r.id, "phrase": r.phrase, "group": r.group.slug if r.group else "global",
            "market": r.region_code, "language": r.language, "source_type": r.source_type,
            "source_type_means": SOURCE_TYPE_TEXT[r.source_type], "source_name": r.source_name,
            "observation": r.observation, "value_as_shown_by_source": r.value_text,
            "search_intent_owner_label": r.search_intent, "source_url": r.source_url,
            "observed_on": r.observed_on.isoformat(), "recorded_by": r.created_by}


def list_keyword_evidence(session: Session, *, phrase: str | None = None, group=None,
                          source_type: str | None = None, region_code: str | None = None) -> dict:
    """Evidence grouped by source type, newest first, with each phrase's history kept as dated rows."""
    stmt = select(KeywordEvidence).order_by(KeywordEvidence.observed_on.desc(), KeywordEvidence.id.desc())
    if phrase:
        stmt = stmt.where(KeywordEvidence.phrase.ilike(f"%{' '.join(phrase.split())}%"))
    if group is not None and str(group).lower() != "all":
        grp = _group(session, group)
        stmt = stmt.where(KeywordEvidence.group_id.is_(None) if grp is None else KeywordEvidence.group_id == grp.id)
    if source_type:
        stmt = stmt.where(KeywordEvidence.source_type == source_type)
    if region_code:
        stmt = stmt.where(KeywordEvidence.region_code == region_code.upper())
    by_type: dict[str, list] = {t: [] for t in KEYWORD_SOURCE_TYPES}
    for r in session.scalars(stmt):
        by_type[r.source_type].append(keyword_evidence_dict(r))
    return {"by_source_type": {k: v for k, v in by_type.items() if v},
            "source_types": SOURCE_TYPE_TEXT,
            "rules": ["Each source type measures something different; they are never added, averaged or "
                      "presented as one another.",
                      "Google Search demand is not YouTube search demand.",
                      "No volume, difficulty, RPM or growth figure is produced by the app. A value shown here is "
                      "exactly what the owner read from the named source on the stated date.",
                      "A phrase with no evidence row has no measured demand on record; that is not proof of "
                      "low demand."]}


def keyword_research(session: Session, phrase: str, *, group=None, region_code: str | None = None,
                     language: str | None = None) -> dict:
    """One phrase: owner-recorded evidence by source type, saved YouTube searches with that text and their
    dated runs (history), related phrases from the owner's own searches and topics, and what is missing."""
    from .research_workflow import PHRASE_LIMITATIONS
    from .topics import search_words
    text = " ".join((phrase or "").split())
    if not text:
        raise IntelligenceError("phrase is empty")
    grp = _group(session, group)
    words = set(search_words(text))
    ev = list_keyword_evidence(session, phrase=text, group="all" if grp is None and group is None else group,
                               region_code=region_code)
    from . import groups as G
    slugs = {g.id: g.slug for g in G.list_groups(session)}
    searches, related = [], set()
    global_only = group is not None and grp is None  # "global" asked for explicitly: ungrouped searches only
    for q in session.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.query_text)):
        if grp is not None and q.group_id not in (None, grp.id):
            continue
        if global_only and q.group_id is not None:
            continue
        qwords = set(search_words(q.query_text))
        if q.query_text.lower() == text.lower() and (not region_code or q.region_code == region_code.upper()) \
                and (not language or (q.relevance_language or "") == language.lower()):
            runs = sorted({h.observed_at for h in session.scalars(
                select(DiscoveryHit).where(DiscoveryHit.query_id == q.id))}, reverse=True)
            searches.append({"search_id": q.id, "market": q.region_code, "language": q.relevance_language,
                             "group": slugs.get(q.group_id, "global"),
                             "dated_runs_stored": [iso(r) for r in runs[:10]],
                             "source_url": "https://www.youtube.com/results?search_query=" + "+".join(text.split())})
        elif words and qwords and words & qwords and len(q.query_text) > len(text):
            related.add(q.query_text)
    missing = []
    present = set(ev["by_source_type"])
    for t in ("google_search_demand", "google_trends_relative", "own_analytics"):
        if t not in present:
            missing.append(f"No {SOURCE_TYPE_TEXT[t]} recorded for this phrase.")
    if not searches:
        missing.append("This phrase isn't a saved YouTube search yet, so no dated results are stored.")
    return {"phrase": text, "group": grp.slug if grp else "global", "market": region_code, "language": language,
            "evidence": ev, "saved_youtube_searches": searches,
            "longer_related_phrases_from_your_searches": sorted(related)[:30],
            "missing_evidence": missing,
            "rising_topics": "Not available: needs Google Trends API access (alpha, by application). The "
                             "Trends website can be read by you and recorded as google_trends_relative.",
            "limitations": list(PHRASE_LIMITATIONS) + [
                "Related phrases are your own saved searches that share words; they are not suggestions from "
                "YouTube or Google and say nothing about demand."]}


# ---- opportunities ------------------------------------------------------------------------------------------
def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _no_figures(text, what: str) -> None:
    from .research_workflow import refuse_figures
    refuse_figures(None if text is None else str(text), what, IntelligenceError)


def _evidence_refs(items) -> list[dict]:
    out = []
    for e in items or []:
        if not isinstance(e, dict):
            raise IntelligenceError("each evidence item must be an object: {kind, ref, source_url, date}")
        kind, ref = _clean(e.get("kind")), _clean(str(e.get("ref") or ""))
        if not kind or not ref:
            raise IntelligenceError("each evidence item needs kind and ref (e.g. kind=video, ref=V2)")
        _no_figures(e.get("date"), "an evidence date")
        out.append({"kind": kind, "ref": ref, "source_url": _url(e.get("source_url")), "date": _clean(e.get("date"))})
    return out


# ---- evidence resolution (Bugs A and B of the 16 Dec audit) -------------------------------------------------
# An evidence reference counts only when it names a record this database holds, of the right kind, inside the
# opportunity's research group and still within the 30-day rule for YouTube API data. Brief-local IDs (Q1, V2...)
# only mean something inside one saved brief, so they resolve through the opportunity's saved brief.
CONTEXT_ONLY_KINDS = ("gap", "word_match_gap", "search")
BRIEF_PREFIX_KINDS = {
    "Q": ("audience_question", "question", "comment"), "A": ("audience_problem", "problem"),
    "V": ("video",), "C": ("competitor", "channel"), "P": ("video", "channel", "competitor", "pinned"),
    "G": CONTEXT_ONLY_KINDS, "S": CONTEXT_ONLY_KINDS, "N": ("note",),
}
QUESTION_KINDS = ("audience_question", "question", "comment")
PROBLEM_KINDS = ("audience_problem", "problem")
KEYWORD_KINDS_EV = ("keyword", "keyword_evidence")
KNOWN_EVIDENCE_KINDS = tuple(sorted({k for ks in BRIEF_PREFIX_KINDS.values() for k in ks}
                                    | {"keyword", "keyword_evidence", "own_analytics"}))


def _brief_token(ref: str) -> bool:
    return len(ref) >= 2 and ref[0].isalpha() and ref[0].isupper() and ref[1:].isdigit()


def _group_slugs(session: Session, ids) -> str:
    from ..models import ResearchGroup
    return ", ".join(sorted(g.slug for g in (session.get(ResearchGroup, i) for i in ids) if g)) or "another group"


def _channel_group_ids(session: Session, channel_id: int) -> set[int]:
    from ..models import ChannelGroupLink
    return set(session.scalars(select(ChannelGroupLink.group_id).where(ChannelGroupLink.channel_id == channel_id)))


def _video_group_ids(session: Session, youtube_video_id: str) -> set[int]:
    """Groups a video belongs to: its channel's group links, plus the groups of the saved searches that found it."""
    out: set[int] = set()
    v = session.scalar(select(Video).where(Video.youtube_video_id == youtube_video_id))
    if v is not None:
        out |= _channel_group_ids(session, v.channel_id)
    out |= {g for g in session.scalars(select(DiscoveryQuery.group_id).join(
        DiscoveryHit, DiscoveryHit.query_id == DiscoveryQuery.id).where(
        DiscoveryHit.youtube_video_id == youtube_video_id)) if g is not None}
    return out


def _outside(session: Session, record_groups: set[int], group_id: int | None) -> str | None:
    """Why a record is outside the opportunity's group, or None. Ungrouped records fit every group; a global
    (ungrouped) opportunity is ungrouped research and may cite any record."""
    record_groups = {g for g in record_groups if g is not None}
    if group_id is None or not record_groups or group_id in record_groups:
        return None
    return f"it belongs to the {_group_slugs(session, record_groups)} group, not this opportunity's group"


def _topic_group(session: Session, note: ResearchNote) -> int | None:
    if note.subject_type == "topic" and note.subject_id:
        t = session.get(ResearchTopic, note.subject_id)
        return t.group_id if t else None
    return None


def _find_channel(session: Session, ref: str) -> Channel | None:
    r = ref.strip()
    if r.isdigit():
        return session.get(Channel, int(r))
    return session.scalar(select(Channel).where(
        (Channel.youtube_channel_id == r) | (Channel.handle == r) | (Channel.handle == r.lstrip("@"))
        | (Channel.handle == "@" + r.lstrip("@"))))


def resolve_evidence_ref(session: Session, e: dict, group_id: int | None, brief: SavedBrief | None,
                         now: datetime | None = None) -> str | None:
    """None when the reference resolves; otherwise the reason it doesn't, in plain words."""
    from ..models import AudienceQuestion, OwnAnalyticsRow
    from .research_workflow import API_PREFIXES, STALE_DAYS
    kind, ref = e.get("kind"), str(e.get("ref") or "").strip()
    now = now or datetime.now(timezone.utc)
    if kind not in KNOWN_EVIDENCE_KINDS:
        return f"unknown evidence kind {kind!r}; use one of {', '.join(KNOWN_EVIDENCE_KINDS)}"
    if _brief_token(ref):
        allowed = BRIEF_PREFIX_KINDS.get(ref[0])
        if allowed is None:
            return f"{ref} is not a research-brief evidence ID"
        if kind not in allowed:
            return f"{ref} is a brief ID of another type, not {kind}; it can stand for {', '.join(allowed)}"
        if brief is None:
            return (f"{ref} is a research-brief ID; it only names something inside a saved brief, and this "
                    f"opportunity links none (set saved_brief_id) - or cite the stored record's own ID")
        item = json.loads(brief.evidence_json or "{}").get(ref)
        if item is None:
            return f"{ref} is not among the evidence saved brief {brief.id} cites"
        if ref[0] in API_PREFIXES:
            collected = item.get("collected_at")
            old = False
            if collected:
                ts = datetime.fromisoformat(str(collected).replace("Z", "+00:00"))
                ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
                old = (now - ts) > timedelta(days=STALE_DAYS)
            if item.get("expired") or old:
                return (f"{ref} was YouTube API data and is past the 30 days it may be kept; it no longer "
                        "supports anything (the link stays as a pointer)")
        return None
    if kind in CONTEXT_ONLY_KINDS or kind == "note":
        return None
    if e.get("imported") and ref.isdigit():
        return (f"{ref} is a record number from the database this was exported from; record numbers don't "
                "carry over, so it was not matched here")
    if kind in QUESTION_KINDS:
        q = session.get(AudienceQuestion, int(ref)) if ref.isdigit() else None
        if q is None:
            return (f"audience question {ref} is not stored (never collected, or deleted after 30 days as "
                    "YouTube API data)")
        return _outside(session, _video_group_ids(session, q.youtube_video_id), group_id)
    if kind in PROBLEM_KINDS:
        n = session.get(ResearchNote, int(ref)) if ref.isdigit() else None
        if n is None or n.kind != "audience_problem":
            return f"note {ref} is not a recorded audience problem"
        return _outside(session, {_topic_group(session, n)}, group_id)
    if kind in KEYWORD_KINDS_EV:
        k = session.get(KeywordEvidence, int(ref)) if ref.isdigit() else None
        if k is None:
            return f"keyword evidence {ref} is not stored"
        return _outside(session, {k.group_id}, group_id)
    if kind == "own_analytics":
        row = session.get(OwnAnalyticsRow, int(ref)) if ref.isdigit() else None
        if row is None:
            return f"own-analytics row {ref} is not stored"
        ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == row.youtube_channel_id))
        if ch is None or not ch.is_owned:
            return f"own-analytics row {ref} is not from one of your channels"
        return _outside(session, _channel_group_ids(session, ch.id), group_id)
    if kind == "video":
        v = session.get(Video, int(ref)) if ref.isdigit() else session.scalar(
            select(Video).where(Video.youtube_video_id == ref))
        if v is None:
            return f"video {ref} is not stored"
        return _outside(session, _video_group_ids(session, v.youtube_video_id), group_id)
    if kind in ("competitor", "channel", "pinned"):
        ch = _find_channel(session, ref)
        if ch is None:
            return f"channel {ref} is not stored"
        if kind == "competitor" and ch.is_owned:
            return f"{ch.title} is your own channel; your channels are never competitors"
        return _outside(session, _channel_group_ids(session, ch.id), group_id)
    return f"unknown evidence kind {kind!r}"


def _check_refs(session: Session, refs: list[dict], group_id: int | None, brief_id: int | None) -> None:
    brief = session.get(SavedBrief, brief_id) if brief_id else None
    bad = [(r["ref"], why) for r in refs
           if (why := resolve_evidence_ref(session, r, group_id, brief)) is not None]
    if bad:
        raise IntelligenceError("evidence that doesn't resolve to a stored record of this group: "
                                + "; ".join(f"{ref}: {why}" for ref, why in bad))


def _check_link_group(session: Session, what: str, record_group: int | None, grp) -> None:
    why = _outside(session, {record_group}, grp.id if grp else None)
    if why:
        raise IntelligenceError(f"{what}: {why}; research groups stay separate")


def create_opportunity(session: Session, *, title: str, group=None, topic_id: int | None = None,
                       problem_note_id: int | None = None, audience_problem: str | None = None,
                       evidence: list[dict] | None = None, competitor_coverage: str | None = None,
                       owned_coverage: str | None = None, hypothesis: str | None = None,
                       recommendation: str | None = None, target_channel: str | None = None,
                       created_by: str = "user", target_audience: str | None = None,
                       search_intent: str | None = None, content_gap: str | None = None,
                       content_angle: str | None = None, market_relevance: str | None = None,
                       evidence_limitations: str | None = None, saved_brief_id: int | None = None) -> Opportunity:
    """Link a problem to its evidence, competitor coverage, owned coverage and a proposed video. Claude may
    propose one (status 'proposed'); only the owner moves it on. An opportunity needs at least one piece of
    evidence: a missing keyword match alone is not proof of demand."""
    from .research_workflow import WorkflowError, owned_channel, owned_channel_groups
    title = " ".join((title or "").split())
    if not title:
        raise IntelligenceError("title is empty")
    refs = _evidence_refs(evidence)
    if not refs:
        raise IntelligenceError("an opportunity needs at least one evidence reference; a gap in word matches "
                                "is not evidence of demand on its own")
    if all(r["kind"] in ("gap", "word_match_gap", "search") for r in refs):
        raise IntelligenceError("gap checks and search definitions alone don't show demand; add an audience "
                                "question, audience problem, video, competitor or keyword evidence reference")
    grp = _group(session, group)
    problem_text = _clean(audience_problem)
    if topic_id is not None:
        topic = session.get(ResearchTopic, topic_id)
        if topic is None:
            raise IntelligenceError(f"topic {topic_id} not found")
        _check_link_group(session, f"topic {topic_id} ({topic.title})", topic.group_id, grp)
    if problem_note_id is not None:
        note = session.get(ResearchNote, problem_note_id)
        if note is None or note.kind != "audience_problem":
            raise IntelligenceError(f"note {problem_note_id} is not a recorded audience problem")
        _check_link_group(session, f"audience problem note {problem_note_id}", _topic_group(session, note), grp)
        problem_text = problem_text or note.body
    target = None
    if target_channel:
        try:
            ch = owned_channel(session, target_channel)
        except WorkflowError as exc:
            raise IntelligenceError(str(exc)) from exc
        if grp is not None and grp.id not in {g.id for g in owned_channel_groups(session, ch)}:
            raise IntelligenceError(f"{ch.title} is not in the {grp.slug} group")
        target = ch.youtube_channel_id
    from .research_workflow import raw_figures
    extra = {"target_audience": target_audience, "content_gap": content_gap, "content_angle": content_angle,
             "market_relevance": market_relevance, "evidence_limitations": evidence_limitations}
    figs = raw_figures(" ".join(filter(None, [title, problem_text, competitor_coverage, owned_coverage,
                                              hypothesis, recommendation, *extra.values()])))
    if figs:
        raise IntelligenceError(f"opportunities are kept beyond 30 days, so they can't quote YouTube figures "
                                f"({figs[0]}); cite the evidence instead")
    intent = _intent(search_intent)
    brief_id = _brief_in_group(session, saved_brief_id, grp)
    _check_refs(session, refs, grp.id if grp else None, brief_id)
    opp = Opportunity(group_id=grp.id if grp else None, topic_id=topic_id, problem_note_id=problem_note_id,
                      title=title, audience_problem=problem_text, evidence_json=json.dumps(refs),
                      competitor_coverage=_clean(competitor_coverage), owned_coverage=_clean(owned_coverage),
                      hypothesis=_clean(hypothesis), recommendation=_clean(recommendation),
                      target_channel_id=target, status="proposed", created_by=created_by,
                      search_intent=intent, saved_brief_id=brief_id,
                      **{k: _clean(v) for k, v in extra.items()})
    session.add(opp)
    session.flush()
    _event(session, opp, "created", None, "proposed", created_by)
    return opp


def _intent(value: str | None) -> str | None:
    if value is None or not str(value).strip():
        return None
    v = str(value).strip().lower()
    if v not in SEARCH_INTENTS:
        raise IntelligenceError(f"search_intent must be one of {SEARCH_INTENTS}")
    return v


def _brief_in_group(session: Session, brief_id: int | None, grp) -> int | None:
    if brief_id is None:
        return None
    sb = session.get(SavedBrief, brief_id)
    if sb is None:
        raise IntelligenceError(f"saved brief {brief_id} not found")
    if (sb.group_id or None) != (grp.id if grp else None):
        raise IntelligenceError("that saved brief belongs to another research group; opportunities link only "
                                "to briefs of their own group")
    return sb.id


def _event(session: Session, opp: Opportunity, field: str, old, new, changed_by: str = "user",
           note: str | None = None) -> None:
    _no_figures(note, "the change note")
    session.add(OpportunityEvent(opportunity_id=opp.id, field=field,
                                 old_value=None if old is None else str(old),
                                 new_value=None if new is None else str(new), note=_clean(note),
                                 changed_by=changed_by))
    session.flush()


OPPORTUNITY_TEXT_FIELDS = ("title", "audience_problem", "target_audience", "competitor_coverage", "owned_coverage",
                           "content_gap", "content_angle", "market_relevance", "evidence_limitations",
                           "hypothesis", "recommendation")


def update_opportunity(session: Session, opp_id: int, *, changed_by: str = "user", note: str | None = None,
                       evidence: list[dict] | None = None, search_intent: str | None = None,
                       saved_brief_id: int | None = None, **fields) -> Opportunity:
    """Edit an opportunity's own-words fields or replace its evidence. Each change is kept in its history.
    Claude (changed_by='mcp') may only edit opportunities that are still 'proposed'."""
    from .research_workflow import raw_figures
    opp = session.get(Opportunity, opp_id)
    if opp is None:
        raise IntelligenceError(f"opportunity {opp_id} not found")
    if changed_by == "mcp" and opp.status != "proposed":
        raise IntelligenceError("Claude can only edit opportunities that are still proposed; this one has been "
                                "reviewed by the owner")
    unknown = set(fields) - set(OPPORTUNITY_TEXT_FIELDS)
    if unknown:
        raise IntelligenceError(f"unknown fields: {', '.join(sorted(unknown))}")
    figs = raw_figures(" ".join(str(v) for v in fields.values() if v))
    if figs:
        raise IntelligenceError(f"opportunities can't quote YouTube figures ({figs[0]}); cite the evidence instead")
    for name, value in fields.items():
        new = _clean(value)
        if name == "title" and not new:
            raise IntelligenceError("title is empty")
        if new != getattr(opp, name):
            _event(session, opp, name, getattr(opp, name), new, changed_by, note)
            setattr(opp, name, new)
    if search_intent is not None:
        intent = _intent(search_intent)
        if intent != opp.search_intent:
            _event(session, opp, "search_intent", opp.search_intent, intent, changed_by, note)
            opp.search_intent = intent
    if saved_brief_id is not None:
        bid = _brief_in_group(session, saved_brief_id, opp.group)
        if bid != opp.saved_brief_id:
            _event(session, opp, "saved_brief", opp.saved_brief_id, bid, changed_by, note)
            opp.saved_brief_id = bid
    if evidence is not None:
        refs = _evidence_refs(evidence)
        if not refs:
            raise IntelligenceError("an opportunity needs at least one evidence reference")
        if all(r["kind"] in ("gap", "word_match_gap", "search") for r in refs):
            raise IntelligenceError("gap checks and search definitions alone don't show demand")
        _check_refs(session, refs, opp.group_id, opp.saved_brief_id)
        new = json.dumps(refs)
        if new != opp.evidence_json:
            _event(session, opp, "evidence", len(json.loads(opp.evidence_json or "[]")), len(refs), changed_by,
                   note or "evidence updated")
            opp.evidence_json = new
    opp.updated_at = utcnow()
    session.flush()
    return opp


def opportunity_history(session: Session, opp_id: int) -> list[dict]:
    rows = session.scalars(select(OpportunityEvent).where(OpportunityEvent.opportunity_id == opp_id)
                           .order_by(OpportunityEvent.changed_at, OpportunityEvent.id))
    return [{"field": e.field, "old": e.old_value, "new": e.new_value, "note": e.note,
             "changed_by": e.changed_by, "changed_at": iso(e.changed_at)} for e in rows]


# Evidence kinds that show the audience itself (not only what creators published).
INDEPENDENT_EVIDENCE_KINDS = ("audience_question", "audience_problem", "question", "problem", "keyword",
                              "keyword_evidence", "own_analytics", "comment")


def opportunity_support(o: Opportunity) -> dict:
    """How well the opportunity is supported, from what it cites. Not a score: a label and the reasons.
    Competitor coverage (or its absence) alone never makes an opportunity strongly supported."""
    from sqlalchemy.orm import object_session
    refs = json.loads(o.evidence_json or "[]")
    session = object_session(o)
    brief = session.get(SavedBrief, o.saved_brief_id) if session is not None and o.saved_brief_id else None
    unresolved = []
    for r in refs:
        why = (resolve_evidence_ref(session, r, o.group_id, brief) if session is not None
               else "not checked: the record is not attached to a database session")
        if why is not None:
            unresolved.append({"kind": r.get("kind"), "ref": r.get("ref"),
                               "reason": "does not resolve: " + why})
    bad = {(u["kind"], u["ref"]) for u in unresolved}
    independent = [r for r in refs if r.get("kind") in INDEPENDENT_EVIDENCE_KINDS
                   and (r.get("kind"), r.get("ref")) not in bad]
    missing = [label for label, value in (
        ("target audience", o.target_audience), ("audience problem", o.audience_problem),
        ("search intent", o.search_intent), ("competitor coverage", o.competitor_coverage),
        ("owned-channel coverage", o.owned_coverage), ("potential content gap", o.content_gap),
        ("content angle", o.content_angle), ("market relevance", o.market_relevance),
        ("evidence limitations", o.evidence_limitations), ("recommended next action", o.recommendation))
        if not value]
    if independent and not missing:
        label = "supported"
        reason = "cites audience evidence (questions, problems or keyword evidence) and every field is filled"
    elif independent:
        label = "partly supported"
        reason = "cites audience evidence, but some fields are empty"
    else:
        label = "hypothesis"
        reason = ("cites no audience evidence; what competitors cover or skip does not show that viewers want "
                  "it")
    if unresolved and label != "supported":
        reason += f"; {len(unresolved)} cited reference(s) don't resolve and count for nothing"
    return {"label": label, "reason": reason, "independent_evidence": len(independent),
            "missing_fields": missing, "unresolved_evidence": unresolved}


def set_opportunity_status(session: Session, opp_id: int, status: str, note: str | None = None,
                           changed_by: str = "user") -> Opportunity:
    if status not in OPPORTUNITY_STATUSES:
        raise IntelligenceError(f"status must be one of {OPPORTUNITY_STATUSES}")
    _no_figures(note, "the status note")
    opp = session.get(Opportunity, opp_id)
    if opp is None:
        raise IntelligenceError(f"opportunity {opp_id} not found")
    if opp.status != status:
        _event(session, opp, "status", opp.status, status, changed_by, note)
    opp.status = status
    if note is not None:
        opp.owner_note = _clean(note)
    opp.updated_at = utcnow()
    session.flush()
    return opp


def opportunity_dict(o: Opportunity) -> dict:
    return {"id": o.id, "title": o.title, "group": o.group.slug if o.group else "global", "topic_id": o.topic_id,
            "status": o.status, "created_by": o.created_by, "created_at": iso(o.created_at),
            "updated_at": iso(o.updated_at), "target_channel_id": o.target_channel_id,
            "audience_problem": o.audience_problem,
            "facts": {"evidence": json.loads(o.evidence_json or "[]"),
                      "competitor_coverage": o.competitor_coverage, "owned_coverage": o.owned_coverage},
            "target_audience": o.target_audience, "search_intent": o.search_intent,
            "potential_gap": o.content_gap, "content_angle": o.content_angle,
            "market_relevance": o.market_relevance, "evidence_limitations": o.evidence_limitations,
            "saved_brief_id": o.saved_brief_id,
            "hypothesis": o.hypothesis, "recommendation": o.recommendation, "owner_note": o.owner_note,
            "support": opportunity_support(o),
            "note": "Facts are what the cited sources show. The gap, hypothesis and recommendation are proposals, "
                    "not proof of demand, views or revenue."}


def compare_opportunities(session: Session, ids: list[int]) -> dict:
    """Side by side, same research group only (no cross-niche comparison without the owner asking)."""
    if not 2 <= len(ids) <= 6:
        raise IntelligenceError("compare 2 to 6 opportunities")
    opps = []
    for i in ids:
        o = session.get(Opportunity, i)
        if o is None:
            raise IntelligenceError(f"opportunity {i} not found")
        opps.append(o)
    if len({o.group_id for o in opps}) > 1:
        raise IntelligenceError("these opportunities belong to different research groups; compare within one "
                                "group")
    return {"group": opps[0].group.slug if opps[0].group else "global",
            "opportunities": [opportunity_dict(o) for o in opps]}


def list_opportunities(session: Session, *, group=None, status: str | None = None) -> list[Opportunity]:
    stmt = select(Opportunity).order_by(Opportunity.updated_at.desc(), Opportunity.id.desc())
    if group is not None and str(group).lower() != "all":
        grp = _group(session, group)
        stmt = stmt.where(Opportunity.group_id.is_(None) if grp is None else Opportunity.group_id == grp.id)
    if status:
        stmt = stmt.where(Opportunity.status == status)
    return list(session.scalars(stmt))


# ---- independent (global) niche research ----------------------------------------------------------------------
def niche_research(session: Session, phrase: str, *, region_code: str | None = None, language: str | None = None,
                   created_within_days: int | None = None, subscribers_min: int | None = None,
                   subscribers_max: int | None = None, videos_min: int | None = None,
                   videos_max: int | None = None, group=None, scoped: bool = False) -> dict:
    """Research a niche on its own: no owned channel, competitor or group is needed. Uses the owner's saved
    searches whose text shares words with the phrase (any group or none), the channels those searches found
    with their raw public values, and keyword evidence. Channels found are 'newly discovered'; none is called
    fast-growing, because growth needs derived metrics, which stay off (decision D3)."""
    from .discovery import list_emerging
    from .topics import search_words
    text = " ".join((phrase or "").split())
    words = set(search_words(text))
    if not words:
        raise IntelligenceError("phrase is empty")
    grp = _group(session, group) if scoped else None
    searches = []
    for q in session.scalars(select(DiscoveryQuery)):
        if not words & set(search_words(q.query_text)):
            continue
        if scoped and q.group_id != (grp.id if grp else None):
            continue  # scoped: this group's searches only, or only ungrouped ones for global research
        if region_code and q.region_code != region_code.upper():
            continue
        if language and (q.relevance_language or "") != language.lower():
            continue
        searches.append(q)
    found_ids = set()
    for q in searches:
        if q.last_run_at is None:
            continue
        for h in session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == q.id,
                                                             DiscoveryHit.observed_at == q.last_run_at)):
            found_ids.add(h.youtube_channel_id)
    created_after = (utcnow() - timedelta(days=created_within_days)).date() if created_within_days else None
    views = [v for v in list_emerging(session, include_ignored=True, region=region_code, language=language,
                                      created_on_or_after=created_after, subscribers_min=subscribers_min,
                                      subscribers_max=subscribers_max, videos_min=videos_min,
                                      videos_max=videos_max)
             if v.channel.youtube_channel_id in found_ids]
    channels = []
    for v in views[:50]:
        latest = v.latest
        channels.append({
            "title": v.channel.title, "youtube_channel_id": v.channel.youtube_channel_id,
            "source_url": f"https://www.youtube.com/channel/{v.channel.youtube_channel_id}",
            "channel_created_at": iso(v.channel.channel_created_at),
            "subscriber_count": None if latest is None or latest.subscriber_count_hidden else latest.subscriber_count,
            "subscriber_count_hidden": bool(latest and latest.subscriber_count_hidden),
            "video_count": latest.video_count if latest else None,
            "values_collected_at": iso(latest.collected_at) if latest else None,
            "first_discovered": iso(v.first_discovered), "status": "newly discovered",
            "growth_status": "not assessed: needs derived metrics, which are off until Google approves them",
            "evidence_statement": v.evidence_statement})
    kw = (keyword_research(session, text, region_code=region_code, language=language,
                           group=(grp.slug if grp else "global") if scoped else None) if searches else None)
    missing = []
    if not searches:
        missing.append("No saved search shares words with this phrase. Add one (any group, or none for global "
                       "research) and run it; each market uses 1 of the 100 daily searches in your YouTube quota.")
    elif not channels:
        missing.append("Your matching searches found no new channels within these filters.")
    return {"phrase": text, "scope": "global: no owned channel, competitor or group needed",
            "filters": {"market": region_code, "language": language, "created_within_days": created_within_days,
                        "subscribers": [subscribers_min, subscribers_max], "videos": [videos_min, videos_max]},
            "searches_used": [{"search_id": q.id, "text": q.query_text, "market": q.region_code,
                               "language": q.relevance_language, "searched_at": iso(q.last_run_at)} for q in searches],
            "newly_discovered_channels": channels,
            "verified_fast_growing_channels": [],
            "why_no_fast_growing_list": "Calling a channel fast-growing needs growth figures computed from dated "
                                        "observations (derived metrics). They stay off until Google approves "
                                        "them, so the app lists newly discovered channels only.",
            "keyword_evidence": kw["evidence"] if kw else None,
            "missing_evidence": missing + (kw["missing_evidence"] if kw else []),
            "limitations": ["Channel age, subscriber and video counts are YouTube's raw public values at the "
                            "stated collection time; hidden subscriber counts are never treated as 0.",
                            "The search language is what the search asked for, not the channel's language."]}


# ---- channel profile questions --------------------------------------------------------------------------------
PROFILE_FIELDS = ("purpose", "content_pillars", "target_audience", "title_guidelines", "thumbnail_guidelines",
                  "script_guidelines", "editing_guidelines")


def profile_questions(profile_key: str, path=None) -> list[str]:
    """Decisions still missing from an owned channel's profile (empty, or a DRAFT the owner hasn't reviewed).
    The profile is the owner's file; nothing here changes it."""
    from pathlib import Path

    from ..config import REPO_ROOT
    p = Path(path) if path else REPO_ROOT / "config" / "channel_profiles.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    rows = data.get("channels", data) if isinstance(data, dict) else data
    entry = next((c for c in rows if c.get("key") == profile_key), None)
    if entry is None:
        raise IntelligenceError(f"{profile_key} is not in config/channel_profiles.json")
    prof = entry.get("profile") or {}
    out = []
    for f in PROFILE_FIELDS:
        v = str(prof.get(f) or "").strip()
        label = f.replace("_", " ")
        if not v:
            out.append(f"{label}: not set. What should it be?")
        elif v.upper().startswith("DRAFT"):
            out.append(f"{label}: still a DRAFT. Keep it as written, or change it?")
    return out


# ---- one research workflow, owned channel optional ---------------------------------------------------------
MANUAL = "manual: recorded by you (or by Claude through a write tool you switched on); the app did not discover it"
AUTOMATED = "automated: found by the app's own YouTube Data API search runs, with the run date"
OWNER_LABEL = "owner decision: your own classification or review of an automatically found item"


def research_workflow(session: Session, phrase: str, *, group=None, region_code: str | None = None,
                      language: str | None = None, created_within_days: int | None = None) -> dict:
    """One place for researching a phrase or niche. Needs no owned channel and no competitor.

    Scope: a research group slug keeps the work inside that group; "global" (the default) uses only records
    that belong to no group. Groups are never mixed; matching material in other groups is named so the owner
    can switch scope, but none of it is shown or compared here.

    Every section says whether its items were found automatically (the app's YouTube searches) or recorded by
    hand, and the result ends with what evidence is missing and the next research actions, each saying who
    does it, what it costs and the command or page to use."""
    from . import groups as G
    from .research_workflow import audience_problems
    from .topics import search_words
    text = " ".join((phrase or "").split())
    words = set(search_words(text))
    if not words:
        raise IntelligenceError("phrase is empty")
    grp = _group(session, group)
    scope = grp.slug if grp else "global"
    gid = grp.id if grp else None

    def shares(t: str | None) -> bool:
        return bool(t) and bool(words & set(search_words(t)))

    niche = niche_research(session, text, region_code=region_code, language=language,
                           created_within_days=created_within_days, group=scope, scoped=True)
    kw = keyword_research(session, text, group=scope, region_code=region_code, language=language)

    # Competitors: channels the owner already classified, in this scope, that appeared in a matching search run.
    hits_by_channel: dict[str, list[str]] = {}
    for s in niche["searches_used"]:
        q = session.get(DiscoveryQuery, s["search_id"])
        if q is None or q.last_run_at is None:
            continue
        for h in session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == q.id,
                                                             DiscoveryHit.observed_at == q.last_run_at)):
            hits_by_channel.setdefault(h.youtube_channel_id, []).append(q.query_text)
    competitors = []
    if hits_by_channel:
        chans = list(session.scalars(select(Channel).where(
            Channel.youtube_channel_id.in_(list(hits_by_channel)))))
        links = G.links_of(session, [c.id for c in chans])
        for ch in chans:
            if ch.is_owned or not (ch.classification or "").endswith("competitor"):
                continue
            ch_groups = {l.group_id for l in links.get(ch.id, [])}
            if gid is not None and gid not in ch_groups:
                continue
            if gid is None and ch_groups:
                continue  # global research leaves grouped competitors in their groups
            competitors.append({"title": ch.title, "youtube_channel_id": ch.youtube_channel_id,
                                "classification": ch.classification,
                                "found_by_searches": sorted(set(hits_by_channel[ch.youtube_channel_id])),
                                "source_url": f"https://www.youtube.com/channel/{ch.youtube_channel_id}",
                                "provenance": OWNER_LABEL,
                                "deeper": f"research competitor {ch.youtube_channel_id}"})

    topics = [t for t in session.scalars(select(ResearchTopic).where(
        ResearchTopic.group_id.is_(None) if gid is None else ResearchTopic.group_id == gid))
        if shares(t.title) or (t.query is not None and shares(t.query.query_text))]
    problems = []
    for t in topics:
        for n in audience_problems(session, t):
            problems.append({"note_id": n.id, "topic": t.title, "problem": n.body, "source_url": n.source_url,
                             "recorded_by": n.created_by, "recorded_at": iso(n.created_at), "provenance": MANUAL})
    opps = [opportunity_dict(o) for o in list_opportunities(session, group=scope)
            if shares(o.title) or shares(o.audience_problem) or (o.topic_id in {t.id for t in topics})]

    # Matching material elsewhere: named, never shown.
    elsewhere = set()
    for q in session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.group_id.is_not(None))):
        if q.group_id != gid and shares(q.query_text):
            elsewhere.add(q.group_id)
    for t in session.scalars(select(ResearchTopic).where(ResearchTopic.group_id.is_not(None))):
        if t.group_id != gid and shares(t.title):
            elsewhere.add(t.group_id)
    names = {g.id: g.slug for g in G.list_groups(session)}

    # What is missing, and what to do next.
    missing, actions = [], []
    searches_run = [s for s in niche["searches_used"] if s["searched_at"]]
    if not niche["searches_used"]:
        missing.append("No saved YouTube search in this scope shares words with the phrase.")
        actions.append({"action": f"Save and run a YouTube search for \"{text}\" in scope {scope}",
                        "who": "you (the app runs it)", "cost": "1 of the 100 daily searches in your YouTube quota, per market per run",
                        "how": f'Searches page, or cli add-query "{text}"' + (f" --group {scope}" if grp else ""),
                        "kind": "automated discovery"})
    elif not searches_run:
        missing.append("Matching searches are saved but have never run, so nothing was discovered yet.")
        actions.append({"action": "Run the saved searches (daily run or Run now on the Searches page)",
                        "who": "you (the app runs them)", "cost": "1 of the 100 daily searches in your YouTube quota, per search per market",
                        "how": "cli daily  /  Searches page", "kind": "automated discovery"})
    if searches_run and not niche["newly_discovered_channels"]:
        missing.append("The searches ran but found no new channels within these filters.")
    present = set(kw["evidence"]["by_source_type"])
    for st in ("google_trends_relative", "google_search_demand", "other_public_source"):
        if st not in present:
            missing.append(f"No {SOURCE_TYPE_TEXT[st]} recorded for this phrase.")
            actions.append({"action": f"Read {SOURCE_TYPE_TEXT[st].split(' (')[0]} for \"{text}\" and record what "
                                      "it showed, with the link and date",
                            "who": "you", "cost": "free (your time)",
                            "how": "Keyword evidence page, or cli research keyword-add",
                            "kind": "manual research"})
    if not topics:
        missing.append("No research topic in this scope matches the phrase, so no audience problems can be attached.")
        actions.append({"action": f"Create a research topic for \"{text}\"", "who": "you",
                        "cost": "free", "how": "Topics page (new topic form)", "kind": "manual research"})
    elif not problems:
        missing.append("No audience problem is recorded on the matching topics.")
        actions.append({"action": "Read comments, forums or Q&A sites and record the problems people describe, "
                                  "in your words with a source link",
                        "who": "you", "cost": "free (comment fetch: 1 quota unit per video)",
                        "how": "topic page, Audience problems", "kind": "manual research"})
    if niche["newly_discovered_channels"] and not competitors:
        actions.append({"action": "Review the newly discovered channels and mark the real competitors",
                        "who": "you", "cost": "free", "how": "Emerging / Review pages",
                        "kind": "owner decision on automated finds"})
    if problems and not opps:
        actions.append({"action": "Propose an opportunity that answers one recorded audience problem, citing its "
                                  "evidence", "who": "you or Claude (propose_opportunity needs writes switched on)",
                        "cost": "free", "how": "Opportunities page or cli research opportunity-add",
                        "kind": "manual research"})
    if elsewhere:
        actions.append({"action": "Matching material exists in other research groups: "
                                  + ", ".join(sorted(names.get(g, str(g)) for g in elsewhere))
                                  + ". Run this workflow with that group if you want it; groups are never mixed.",
                        "who": "you", "cost": "free", "how": "--group SLUG", "kind": "scope"})
    ready = bool(problems) and bool(searches_run) and bool(present - {"youtube_search_results"})
    return {
        "phrase": text, "scope": scope,
        "needs_owned_channel": False,
        "filters": niche["filters"],
        "stage": "ready for a research brief" if ready else "evidence incomplete",
        "provenance_key": {"automated": AUTOMATED, "manual": MANUAL, "owner_decision": OWNER_LABEL},
        "discovery": {"provenance": AUTOMATED, "searches": niche["searches_used"],
                      "newly_discovered_channels": niche["newly_discovered_channels"],
                      "verified_fast_growing_channels": [],
                      "why_no_fast_growing_list": niche["why_no_fast_growing_list"]},
        "keyword": {"provenance": "manual evidence by source type, plus automated saved-search run dates",
                    "evidence": kw["evidence"], "saved_youtube_searches": kw["saved_youtube_searches"],
                    "related_phrases_from_your_searches": kw["longer_related_phrases_from_your_searches"]},
        "competitors": competitors,
        "audience_problems": problems,
        "opportunities": opps,
        "other_groups_with_matching_material": sorted(names.get(g, str(g)) for g in elsewhere),
        "missing_evidence": missing,
        "next_actions": actions,
        "limitations": niche["limitations"] + [
            "Nothing here is a demand, volume, growth or difficulty figure; the app produces none.",
            "Matching is by shared words, which finds candidates, not proof that two things are about the same "
            "subject.",
            "The research expert (Claude) can only use what is listed here and the links' current pages; it "
            "can't verify a claim just because an evidence ID exists."],
    }


# ---- saved keyword lists (master execution prompt, Phase 4) ----------------------------------------------------
# The owner's own phrases with the owner's own labels (kind, cluster, intent). Nothing here is scored or
# generated from YouTube API text: suggestions come from the owner, Claude in its own words, or a named source
# the owner read. A list says nothing about demand by itself; demand evidence lives in keyword_evidence.
def create_keyword_list(session: Session, name: str, *, group=None, region_code: str | None = None,
                        language: str | None = None, note: str | None = None) -> KeywordList:
    name = " ".join((name or "").split())
    if not name:
        raise IntelligenceError("list name is empty")
    if session.scalar(select(KeywordList).where(KeywordList.name == name)) is not None:
        raise IntelligenceError(f"a keyword list called {name!r} already exists")
    grp = _group(session, group)
    kl = KeywordList(name=name, group_id=grp.id if grp else None,
                     region_code=(region_code or "").strip().upper() or None,
                     language=(language or "").strip().lower() or None, note=_clean(note))
    session.add(kl)
    session.flush()
    return kl


def get_keyword_list(session: Session, ref) -> KeywordList:
    kl = None
    if isinstance(ref, int) or str(ref).isdigit():
        kl = session.get(KeywordList, int(ref))
    if kl is None:
        kl = session.scalar(select(KeywordList).where(KeywordList.name == str(ref).strip()))
    if kl is None:
        raise IntelligenceError(f"keyword list {ref!r} not found")
    return kl


def add_keywords(session: Session, list_ref, phrases: list[str], *, kind: str = "seed", cluster: str | None = None,
                 search_intent: str = "unknown", source: str | None = None, note: str | None = None) -> dict:
    kl = get_keyword_list(session, list_ref)
    if kind not in KEYWORD_KINDS:
        raise IntelligenceError(f"kind must be one of {KEYWORD_KINDS}")
    intent = _intent(search_intent) or "unknown"
    have = {i.phrase.lower() for i in kl.items}
    added, skipped = [], []
    for raw in phrases:
        phrase = " ".join(str(raw or "").split())
        if not phrase:
            continue
        if len(phrase) > 256:
            raise IntelligenceError("a phrase is longer than 256 characters")
        if phrase.lower() in have:
            skipped.append(phrase)
            continue
        have.add(phrase.lower())
        kl.items.append(KeywordListItem(phrase=phrase, kind=kind, cluster=_clean(cluster), search_intent=intent,
                                        source=_clean(source), note=_clean(note)))
        added.append(phrase)
    session.flush()
    return {"added": added, "already_in_list": skipped}


def label_keyword(session: Session, list_ref, phrase: str, *, kind: str | None = None, cluster: str | None = None,
                  search_intent: str | None = None, note: str | None = None) -> KeywordListItem:
    kl = get_keyword_list(session, list_ref)
    item = next((i for i in kl.items if i.phrase.lower() == " ".join(phrase.split()).lower()), None)
    if item is None:
        raise IntelligenceError(f"{phrase!r} is not in {kl.name!r}")
    if kind is not None:
        if kind not in KEYWORD_KINDS:
            raise IntelligenceError(f"kind must be one of {KEYWORD_KINDS}")
        item.kind = kind
    if cluster is not None:
        item.cluster = _clean(cluster)
    if search_intent is not None:
        item.search_intent = _intent(search_intent) or "unknown"
    if note is not None:
        item.note = _clean(note)
    session.flush()
    return item


def remove_keyword(session: Session, list_ref, phrase: str) -> bool:
    kl = get_keyword_list(session, list_ref)
    item = next((i for i in kl.items if i.phrase.lower() == " ".join(phrase.split()).lower()), None)
    if item is None:
        return False
    kl.items.remove(item)
    session.flush()
    return True


def list_keyword_lists(session: Session, *, group=None) -> list[KeywordList]:
    stmt = select(KeywordList).order_by(KeywordList.name)
    if group is not None and str(group).lower() != "all":
        grp = _group(session, group)
        stmt = stmt.where(KeywordList.group_id.is_(None) if grp is None else KeywordList.group_id == grp.id)
    return list(session.scalars(stmt))


def keyword_list_dict(session: Session, kl: KeywordList) -> dict:
    """The list grouped by cluster, with how much owner-recorded evidence each phrase has (a count of rows,
    by source type; no volume or score)."""
    ev_rows = session.scalars(select(KeywordEvidence).where(
        KeywordEvidence.phrase.in_([i.phrase for i in kl.items]))) if kl.items else []
    evidence: dict[str, dict[str, int]] = {}
    for r in ev_rows:
        if kl.group_id is not None and r.group_id not in (None, kl.group_id):
            continue  # never count another group's evidence
        evidence.setdefault(r.phrase.lower(), {}).setdefault(r.source_type, 0)
        evidence[r.phrase.lower()][r.source_type] += 1
    clusters: dict[str, list] = {}
    for i in kl.items:
        clusters.setdefault(i.cluster or "(no cluster)", []).append({
            "phrase": i.phrase, "kind": i.kind, "search_intent": i.search_intent, "source": i.source,
            "note": i.note, "evidence_by_source": evidence.get(i.phrase.lower(), {})})
    return {"id": kl.id, "name": kl.name, "group": kl.group.slug if kl.group else "global",
            "region_code": kl.region_code, "language": kl.language, "note": kl.note,
            "created_at": iso(kl.created_at), "phrases": len(kl.items), "clusters": clusters,
            "note_on_evidence": "evidence_by_source counts rows you recorded; it is not search volume. Phrases "
                                "with no evidence are ideas to check, not proven demand."}


def compare_keyword_lists(session: Session, a, b) -> dict:
    la, lb = get_keyword_list(session, a), get_keyword_list(session, b)
    if la.group_id != lb.group_id:
        raise IntelligenceError("these lists belong to different research groups; compare within one group")
    pa = {i.phrase.lower(): i.phrase for i in la.items}
    pb = {i.phrase.lower(): i.phrase for i in lb.items}
    return {"a": la.name, "b": lb.name, "both": sorted(pa[k] for k in pa.keys() & pb.keys()),
            "only_a": sorted(pa[k] for k in pa.keys() - pb.keys()),
            "only_b": sorted(pb[k] for k in pb.keys() - pa.keys())}
