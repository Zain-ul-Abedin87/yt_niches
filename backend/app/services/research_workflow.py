"""Research workflow (Phase E): owner-recorded audience problems, their coverage, search-phrase ideas from the
owner's own words, owned-channel research views, and saved briefs.

Policy lines kept here (docs/POLICY_COMPLIANCE.md):
- Audience problems are the OWNER's own notes (his words, his sources: forums, comments he read himself,
  emails, Google Trends' website). The tool never extracts problems from YouTube comments with NLP or AI
  (row 19 needs Google's approval), and comment text is not sent to Claude unless the owner switches
  YTI_MCP_SHARE_AUDIENCE_QUESTIONS on.
- Coverage is the same literal word filter as the content-gap check (row 50a): a stored video "covers" a
  problem when its title or description contains every one of the owner's match words. Results are listed,
  never counted, scored or ranked.
- Search-phrase ideas are built only from the owner's own words (topic title, his searches, his problem
  notes) with fixed patterns. They are not demand data; nothing is searched until he saves one.
- Saved briefs are the owner's records and are kept beyond 30 days, so they hold no YouTube text or
  figures: evidence is referenced by ID and URL, and a report that copies a stored video title is refused.
- One research group at a time; the owner's channels are never competitors; titles are only aimed at an
  owned channel of the same group.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import quote_plus

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..models import (
    SAVED_BRIEF_STATUSES, Channel, ResearchNote, ResearchTopic, SavedBrief, Video,
)
from ..serializers import iso

TITLES_REQUIRED = 7
MAX_MATCH_WORDS = 6
MIN_TITLE_CHARS_TO_GUARD = 20  # shorter stored titles are too generic to treat as copied text

COVERAGE_LIMITATIONS = (
    "Audience problems are your own notes. The tool does not read comments for you or decide what viewers want.",
    "Coverage is a plain word match on stored titles and descriptions: every match word must appear. It is not "
    "a judgment of quality, demand or search volume, and nothing is counted or ranked.",
    "Only videos stored from this topic's searches (other channels) and your uploads in this research group are "
    "checked. Stored YouTube data is deleted after 30 days.",
)

PHRASE_PATTERNS = (
    "how to {t}", "{t} for beginners", "{t} mistakes", "{t} explained", "is {t} worth it", "best {t} {year}",
    "{t} vs", "{t} problems",
)

PHRASE_LIMITATIONS = (
    "Built from your own words with fixed patterns. These are ideas to try, not search volume or demand.",
    "Nothing is searched until you save a phrase as a topic search (1 search costs 100 units).",
)


class WorkflowError(ValueError):
    pass


# ---- audience problems --------------------------------------------------------------------------------
def record_audience_problem(session: Session, topic_id: int, body: str, *, match_words: str | None = None,
                            source_url: str | None = None, created_by: str = "user") -> ResearchNote:
    """Save one audience problem the owner found (his words). match_words: the words a video must contain to
    count as covering it; defaults to the problem text when that is short enough."""
    from .research import add_note
    words = _clean_words(match_words) if match_words else []
    if match_words and not words:
        raise WorkflowError("match words are empty")
    if len(words) > MAX_MATCH_WORDS:
        raise WorkflowError(f"use at most {MAX_MATCH_WORDS} match words (every one must appear in a title)")
    return add_note(session, body, subject_type="topic", subject_id=topic_id, kind="audience_problem",
                    source_url=source_url, created_by=created_by, match_words=" ".join(words) or None)


def _clean_words(text: str | None) -> list[str]:
    from .topics import search_words
    return search_words(text or "")


def problem_match_words(note: ResearchNote) -> list[str]:
    if note.match_words:
        return _clean_words(note.match_words)
    words = _clean_words(note.body)
    return words if len(words) <= MAX_MATCH_WORDS else []


def audience_problems(session: Session, topic: ResearchTopic) -> list[ResearchNote]:
    return list(session.scalars(select(ResearchNote).where(
        ResearchNote.subject_type == "topic", ResearchNote.subject_id == topic.id,
        ResearchNote.kind == "audience_problem").order_by(ResearchNote.created_at, ResearchNote.id)))


def _contains_all(words: list[str]):
    return and_(*[or_(Video.title.ilike(f"%{w}%"), Video.description.ilike(f"%{w}%")) for w in words])


def problem_coverage(session: Session, topic: ResearchTopic, group, note: ResearchNote,
                     video_ids_in_results: set[str]) -> dict:
    """Which stored videos from this topic's search results (other channels) and which of the owner's uploads
    in this group contain every match word. Listed, never counted."""
    from . import groups as G
    from .topics import own_uploads_matching
    words = problem_match_words(note)
    out = {"match_words": words, "competitor_videos": [], "your_uploads": [], "checked": bool(words)}
    if not words:
        out["status"] = ("Not checked: give this problem up to "
                         f"{MAX_MATCH_WORDS} match words (the problem text is too long to match literally).")
        return out
    if video_ids_in_results:
        for v in session.scalars(select(Video).join(Channel, Video.channel_id == Channel.id).where(
                Video.youtube_video_id.in_(video_ids_in_results), _contains_all(words))
                .order_by(Video.published_at.desc())):
            if v.channel is not None and G.is_owners_channel(v.channel):
                continue
            out["competitor_videos"].append(v)
    out["your_uploads"] = own_uploads_matching(session, " ".join(words), group=group, require_group=True)
    if group is None:
        out["status"] = "Topic has no research group, so your uploads were not compared."
    elif not video_ids_in_results:
        out["status"] = "No stored search results for this topic yet, so other channels' coverage is unknown."
    elif not out["competitor_videos"] and not out["your_uploads"]:
        out["status"] = ("No stored video in this topic's results and none of your uploads in this group "
                         "contain every match word.")
    elif not out["your_uploads"]:
        out["status"] = "Other channels' stored videos contain these words; none of your uploads in this group do."
    elif not out["competitor_videos"]:
        out["status"] = "Some of your uploads contain these words; no stored video from other channels does."
    else:
        out["status"] = "Both your uploads and other channels' stored videos contain these words."
    return out


def topic_result_video_ids(session: Session, topic: ResearchTopic, group) -> set[str]:
    from . import groups as G
    from .topics import topic_searches
    from .video_search import latest_run_results
    ids: set[str] = set()
    for q in topic_searches(session, topic):
        if group is not None and q.group_id is not None and q.group_id != group.id:
            continue
        res = latest_run_results(session, q.id)
        for r in (res.rows if res else []):
            if not (r.channel and G.is_owners_channel(r.channel)):
                ids.add(r.youtube_video_id)
    return ids


# ---- search phrases from the owner's own words --------------------------------------------------------
def phrase_ideas(session: Session, topic: ResearchTopic, *, year: int | None = None) -> list[dict]:
    """Search phrases to try, built from the topic title and the owner's problem notes with fixed patterns.
    Phrases already saved as a search on the topic are marked, not hidden."""
    from .topics import topic_searches
    year = year or datetime.now(timezone.utc).year
    saved = {" ".join(_clean_words(q.query_text)) for q in topic_searches(session, topic)}
    bases = [("topic title", topic.title)]
    for n in audience_problems(session, topic):
        w = problem_match_words(n)
        if w:
            bases.append((f"your problem note #{n.id}", " ".join(w)))
    seen, out = set(), []
    for origin, base in bases:
        base = " ".join(_clean_words(base))
        if not base:
            continue
        for pat in PHRASE_PATTERNS:
            phrase = pat.format(t=base, year=year).strip()
            key = " ".join(_clean_words(phrase))
            if key in seen:
                continue
            seen.add(key)
            out.append({"phrase": phrase, "from": origin, "already_saved": key in saved,
                        "search_url": "https://www.youtube.com/results?search_query=" + quote_plus(phrase)})
    return out


# ---- next research steps ------------------------------------------------------------------------------
def next_steps(brief: dict, problems: list[dict]) -> list[str]:
    """Concrete actions that would close the evidence gaps of one brief. Fixed rules on what is missing;
    no judgment of the topic itself."""
    steps = []
    t = brief["topic"]
    grp = brief["context"]["group"]
    if not brief["searches"]:
        steps.append(f"Add a search to topic {t['id']} (Topic Research page) and run it once.")
    elif not any(s.get("collected_at") for s in brief["searches"]):
        steps.append("Run the topic's saved searches once (Run now) so other channels' videos are stored.")
    if not brief["competitors"]:
        steps.append(f"Link 2-5 competitor or reference channels to the {grp} group (Channels page or "
                     "`groups link`).")
    if not problems:
        steps.append("Record the audience problems you see yourself (topic page comments, forums, Reddit, "
                     "Q&A sites, your own comments) with `research problem add` and a source link.")
    elif any(not p["checked"] for p in problems):
        steps.append("Give each audience problem a few match words so its coverage can be checked.")
    if not brief.get("owner_notes"):
        steps.append("Check demand by hand on trends.google.com (choose 'YouTube Search' and the market), then "
                     "save what you saw as a 'fact' note with the page link.")
    if not brief["your_channels_in_group"]:
        steps.append(f"None of your channels is linked to {grp}; run `groups repair`.")
    steps.append("Pick the strongest 1-2 titles and check the newest uploads for that phrase on YouTube by hand "
                 "before scripting (stored data can be up to 30 days old).")
    return steps


# ---- owned-channel research ---------------------------------------------------------------------------
def owned_channel(session: Session, ref: str) -> Channel:
    """One of the owner's channels by profile key (e.g. futurestech), channel ID, @handle or exact title.
    Only channels stored as owned count."""
    from .own_analytics.channels import owned_channels as configured
    ref = (ref or "").strip()
    if not ref:
        raise WorkflowError("name one of your channels")
    key_to_id = {c.key.lower(): c.channel_id for c in configured()}
    ycid = key_to_id.get(ref.lower(), ref)
    low = ref.lstrip("@").lower()
    for ch in session.scalars(select(Channel).where(Channel.is_owned.is_(True))):
        if ch.youtube_channel_id == ycid or (ch.handle or "").lstrip("@").lower() == low \
                or (ch.title or "").lower() == ref.lower():
            return ch
    known = ", ".join(sorted(key_to_id)) or "none"
    raise WorkflowError(f"{ref!r} is not one of your stored owned channels (profile keys: {known})")


def owned_channel_groups(session: Session, ch: Channel) -> list:
    from . import groups as G
    return [link.group for link in G.links_of(session, [ch.id]).get(ch.id, []) if link.role == "owned"]


def channel_research(session: Session, ch: Channel, *, include_closed: bool = False) -> dict:
    """Open topics of the channel's own research group(s) and, per saved search, whether THIS channel has an
    upload containing every word. Other groups' topics are never listed."""
    from .topics import search_words, topic_group, topic_searches
    groups = owned_channel_groups(session, ch)
    gids = {g.id for g in groups}
    stmt = select(ResearchTopic).order_by(ResearchTopic.created_at.desc())
    if not include_closed:
        stmt = stmt.where(ResearchTopic.status == "open")
    topics = []
    for t in session.scalars(stmt):
        grp = topic_group(session, t)
        if grp is None or grp.id not in gids:
            continue
        rows = []
        for q in topic_searches(session, t):
            words = search_words(q.query_text)
            mine = [] if not words else list(session.scalars(
                select(Video).where(Video.channel_id == ch.id, _contains_all(words))
                .order_by(Video.published_at.desc()).limit(10)))
            rows.append({"query": q.query_text, "region": q.region_code, "searched_at": iso(q.last_run_at),
                         "this_channel_has_matching_upload": bool(mine),
                         "matching_uploads": [{"youtube_video_id": v.youtube_video_id, "title": v.title,
                                               "published_at": iso(v.published_at)} for v in mine]})
        saved = list(session.scalars(select(SavedBrief).where(SavedBrief.topic_id == t.id)
                                     .order_by(SavedBrief.created_at.desc())))
        topics.append({"topic_id": t.id, "topic": t.title, "group": grp.slug, "status": t.status,
                       "searches": rows, "saved_briefs": [b.id for b in saved],
                       "audience_problems_recorded": bool(audience_problems(session, t))})
    return {"channel": {"title": ch.title, "youtube_channel_id": ch.youtube_channel_id, "handle": ch.handle,
                        "classification": "owned"},
            "groups": [{"slug": g.slug, "name": g.name} for g in groups],
            "topics": topics,
            "limitations": [
                "Only topics of this channel's own research group(s) are listed; other groups are never compared.",
                "'has matching upload' is a plain word match on this channel's stored titles and descriptions.",
                "Your channel is never treated as a competitor.",
            ] + ([] if groups else ["This channel is not linked to any research group: run `groups repair`."])}


# ---- saved briefs -------------------------------------------------------------------------------------
def _evidence_index(brief: dict) -> dict:
    idx = {}
    for section in ("searches", "videos", "pinned", "competitors", "audience_questions", "content_gaps",
                    "owner_notes", "audience_problems"):
        for item in brief.get(section) or []:
            if item.get("id"):
                idx[item["id"]] = {"section": section, "source_url": item.get("source_url"),
                                   "collected_at": item.get("collected_at")}
    return idx


def _api_titles(brief: dict) -> list[str]:
    out = []
    for section in ("videos", "pinned", "content_gaps"):
        for item in brief.get(section) or []:
            if item.get("title"):
                out.append(item["title"])
            for up in item.get("your_matching_uploads") or []:
                if up.get("title"):
                    out.append(up["title"])
    return [t for t in out if len(t.strip()) >= MIN_TITLE_CHARS_TO_GUARD]


def validate_titles(titles: list[dict], evidence: dict) -> list[dict]:
    if not isinstance(titles, list) or len(titles) != TITLES_REQUIRED:
        raise WorkflowError(f"a saved brief needs exactly {TITLES_REQUIRED} title ideas")
    clean, seen = [], set()
    for i, t in enumerate(titles, 1):
        if not isinstance(t, dict):
            raise WorkflowError(f"title {i} must be an object with title, hook, angle, evidence_ids")
        title = " ".join(str(t.get("title") or "").split())
        hook = " ".join(str(t.get("hook") or "").split())
        angle = " ".join(str(t.get("angle") or "").split())
        why = " ".join(str(t.get("why_this_channel") or "").split())
        ids = [str(x).strip().upper() for x in (t.get("evidence_ids") or []) if str(x).strip()]
        if not (title and hook and angle):
            raise WorkflowError(f"title {i} needs a title, a hook and an angle")
        if title.lower() in seen:
            raise WorkflowError(f"title {i} repeats another title; the seven ideas must be distinct")
        seen.add(title.lower())
        if not ids:
            raise WorkflowError(f"title {i} cites no evidence IDs (use IDs from the brief, e.g. V2, A1, N1)")
        unknown = [x for x in ids if x not in evidence]
        if unknown:
            raise WorkflowError(f"title {i} cites IDs that are not in the current brief: {', '.join(unknown)}")
        clean.append({"title": title, "hook": hook, "angle": angle, "why_this_channel": why or None,
                      "evidence_ids": list(dict.fromkeys(ids))})
    return clean


def save_brief(session: Session, group_ref, topic_ref, *, report_markdown: str, titles: list[dict],
               target_channel: str | None = None, created_by: str = "user",
               questions_enabled: bool = True, share_question_text: bool = True) -> SavedBrief:
    """Validate against the brief as it stands now and save. The brief is rebuilt here so cited IDs are real."""
    from . import groups as G
    from .research_brief import build_research_brief
    report = (report_markdown or "").strip()
    if not report:
        raise WorkflowError("the report is empty")
    brief = build_research_brief(session, group_ref, topic_ref, questions_enabled=questions_enabled,
                                 share_question_text=share_question_text)
    evidence = _evidence_index(brief)
    clean = validate_titles(titles, evidence)
    blob = report.lower() + " " + " ".join(t["title"].lower() + " " + t["hook"].lower() for t in clean)
    copied = [t for t in _api_titles(brief) if t.lower() in blob]
    if copied:
        raise WorkflowError("the report copies a stored YouTube title word for word (" + copied[0][:80] + "). "
                            "Saved briefs are kept beyond 30 days, so refer to videos by evidence ID instead.")
    grp = G.get_group(session, brief["context"]["group"])
    target = None
    if target_channel:
        ch = owned_channel(session, target_channel)
        if grp.id not in {g.id for g in owned_channel_groups(session, ch)}:
            raise WorkflowError(f"{ch.title} is not in the {grp.slug} group; titles are only aimed at your "
                                "channels of the same research group")
        target = ch.youtube_channel_id
    cited = {i for t in clean for i in t["evidence_ids"]}
    import re
    cited |= {m.upper() for m in re.findall(r"\b([SVPCQGNA]\d{1,3})\b", report)}
    kept = {i: {k: v for k, v in evidence[i].items() if k != "section"} | {"section": evidence[i]["section"]}
            for i in sorted(cited) if i in evidence}
    sb = SavedBrief(topic_id=brief["topic"]["id"], group_id=grp.id, topic_title=brief["topic"]["title"],
                    target_channel_id=target, report_markdown=report, titles_json=json.dumps(clean),
                    evidence_json=json.dumps(kept), status="draft", created_by=created_by)
    session.add(sb)
    session.flush()
    return sb


def list_briefs(session: Session, *, group=None, topic_id: int | None = None, status: str | None = None,
                limit: int = 50) -> list[SavedBrief]:
    from . import groups as G
    stmt = select(SavedBrief).order_by(SavedBrief.created_at.desc(), SavedBrief.id.desc())
    if group is not None and str(group).lower() != G.SCOPE_ALL:
        stmt = stmt.where(SavedBrief.group_id == G.get_group(session, group).id)
    if topic_id is not None:
        stmt = stmt.where(SavedBrief.topic_id == topic_id)
    if status:
        stmt = stmt.where(SavedBrief.status == status)
    return list(session.scalars(stmt.limit(max(1, min(limit, 500)))))


def get_brief(session: Session, brief_id: int) -> SavedBrief:
    sb = session.get(SavedBrief, brief_id)
    if sb is None:
        raise WorkflowError(f"saved brief {brief_id} not found")
    return sb


def review_brief(session: Session, brief_id: int, status: str, note: str | None = None) -> SavedBrief:
    if status not in SAVED_BRIEF_STATUSES:
        raise WorkflowError(f"status must be one of {SAVED_BRIEF_STATUSES}")
    sb = get_brief(session, brief_id)
    sb.status = status
    if note is not None:
        sb.owner_note = note.strip() or None
    sb.reviewed_at = datetime.now(timezone.utc)
    session.flush()
    return sb


def brief_dict(sb: SavedBrief) -> dict:
    return {"id": sb.id, "topic_id": sb.topic_id, "topic": sb.topic_title,
            "group": sb.group.slug if sb.group else None, "target_channel_id": sb.target_channel_id,
            "status": sb.status, "owner_note": sb.owner_note, "created_by": sb.created_by,
            "created_at": iso(sb.created_at), "reviewed_at": iso(sb.reviewed_at),
            "titles": json.loads(sb.titles_json), "evidence": json.loads(sb.evidence_json),
            "report_markdown": sb.report_markdown,
            "note": "Evidence is kept as IDs and links only. Open the links for current YouTube data; stored "
                    "YouTube data older than 30 days has been deleted."}
