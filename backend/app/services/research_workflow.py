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
    SAVED_BRIEF_STATUSES, TITLE_REVIEW_STATUSES, Channel, ResearchNote, ResearchTopic, SavedBrief,
    SavedTitleReview, Video,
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
    "Nothing is searched until you save a phrase as a topic search (each search uses 1 of the 100 daily searches in your YouTube quota).",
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
# Evidence that can support a title on its own. S (a saved search's definition) and N (the owner's free note)
# describe what was searched or thought, not what the audience or YouTube showed, so they need company.
SUPPORTING_PREFIXES = ("V", "P", "C", "Q", "G", "A")
API_PREFIXES = ("V", "P", "C", "Q", "G")  # YouTube API data, subject to the 30-day rule
STALE_DAYS = 30   # older stored API data is past the 30-day limit and can't back a new brief
AGING_DAYS = 7    # older than this: saved with a warning to refresh first
_RAW_FIGURE = None
_STOP = {"with", "your", "this", "that", "from", "what", "when", "will", "have", "they", "their", "about", "into",
         "without", "best", "most", "more", "than", "here", "just", "every", "should", "would", "could", "idea",
         "hook", "angle", "words", "own"}


def _evidence_index(brief: dict) -> dict:
    keys = brief.get("evidence_keys") or {}
    idx = {}
    for section in ("searches", "videos", "pinned", "competitors", "audience_questions", "content_gaps",
                    "owner_notes", "audience_problems"):
        for item in brief.get(section) or []:
            if item.get("id"):
                text = " ".join(str(item.get(f) or "") for f in ("title", "query", "text", "problem", "gap",
                                                                    "match_words", "video_title", "owner_reason",
                                                                    "handle", "kind"))
                idx[item["id"]] = {"section": section, "source_url": item.get("source_url"),
                                   "collected_at": item.get("collected_at"), "key": keys.get(item["id"]),
                                   "_text": text}
    return idx


def _words(text: str) -> set[str]:
    import re
    out = set()
    for w in re.findall(r"[a-zA-Z\u00c0-\u024f]{4,}", (text or "").lower()):
        if w in _STOP:
            continue
        out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def _parse_time(value):
    if not value:
        return None
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def raw_figures(text: str) -> list[str]:
    """Numbers quoted next to YouTube counts (views, subscribers, likes, comments). Saved briefs are kept past 30
    days, so they may not carry API figures; refer to the evidence ID instead."""
    import re
    pat = re.compile(r"\b\d[\d,.]*\s*(?:k|m|thousand|million)?\s*(?:views?|subscribers?|subs|likes?|comments?)\b",
                     re.IGNORECASE)
    # the label first: "views: 12,000", "subscriber count = 3.4K"
    label_first = re.compile(r"\b(?:views?|subscribers?|subs|likes?|comments?)(?:\s+count)?\s*[:=]\s*\d[\d,.]*"
                             r"\s*(?:k|m|thousand|million)?\b", re.IGNORECASE)
    return [m.group(0) for m in pat.finditer(text or "")] + [m.group(0) for m in label_first.finditer(text or "")]


_PROMISE_PATTERNS = (
    r"\b(?:will|going to|gonna)\s+(?:\w+\s+){0,2}?go\s+viral\b",
    r"\bguarantee[sd]?\b",
    r"\bsure[- ]fire\b",
    r"\b(?:will|going to|gonna)\s+(?:\w+\s+){0,3}?(?:get|earn|make|bring|generate|pull|reach)\s+"
    r"(?:\w+\s+){0,3}?(?:views?|subscribers?|subs|money|revenue|income|dollars|ad\s+revenue)\b",
    r"\b(?:will|going to|gonna)\s+(?:\w+\s+){0,2}?(?:get|be|become)\s+monetized\b",
)
_NEGATION = r"\b(?:no|not|never|nothing|cannot|can't|can not|isn't|aren't|won't|don't|doesn't|without|nor)\b"


def promises(text: str) -> list[str]:
    """Wording that promises views, virality, money or monetization. The owner's prompt: "Do not promise
    virality"; research can only say what the evidence shows. A negated phrase ("no guarantee", "views are not
    guaranteed", "can't promise it will get views") is an honest caveat, not a promise."""
    import re
    found = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        if re.search(_NEGATION, sentence, re.IGNORECASE):
            continue
        for pat in _PROMISE_PATTERNS:
            m = re.search(pat, sentence, re.IGNORECASE)
            if m:
                found.append(m.group(0))
                break
    return found


KEPT_TEXT_NOTE = "it is kept beyond 30 days, so it can't quote YouTube figures"


def refuse_figures(text: str | None, what: str, error=None) -> None:
    """Raise when text that is kept beyond 30 days quotes a YouTube figure."""
    figs = raw_figures(text or "")
    if figs:
        raise (error or WorkflowError)(f"{what}: {KEPT_TEXT_NOTE} ({figs[0]}); cite the evidence ID instead")


def check_evidence(clean: list[dict], evidence: dict, now: datetime) -> list[str]:
    """Refuse unsupported or expired evidence; return warnings for aging evidence and weak links."""
    warnings = []
    for i, t in enumerate(clean, 1):
        ids = t["evidence_ids"]
        if not any(x[0] in SUPPORTING_PREFIXES for x in ids):
            raise WorkflowError(f"title {i} has no supporting evidence: {', '.join(ids)} only define a search or "
                                "hold your own note. Cite at least one video, pinned item, competitor, audience "
                                "question, gap check or audience problem (V, P, C, Q, G or A).")
        for x in ids:
            if x[0] not in API_PREFIXES:
                continue
            at = _parse_time(evidence[x].get("collected_at"))
            if at is None:
                continue
            age = (now - at).days
            if age > STALE_DAYS:
                raise WorkflowError(f"title {i} cites {x}, collected {age} days ago: older than {STALE_DAYS} days. "
                                    "Run the searches again, read the brief again, then save.")
            if age > AGING_DAYS:
                warnings.append(f"title {i}: {x} was collected {age} days ago; refresh before relying on it")
        own = _words(" ".join((t["title"], t["hook"], t["angle"], t.get("why_this_channel") or "")))
        linked = [x for x in ids if own & _words(evidence[x].get("_text", ""))]
        prob = t.get("audience_problem_id")
        t["support_check"] = {"ids_exist_in_brief": True, "ids_sharing_words": linked,
                              "problem_shares_words": bool(prob and prob in linked),
                              "factually_verified": False, "note": NOT_VERIFIED}
        if prob and prob not in linked:
            warnings.append(f"title {i}: shares no words with its audience problem {prob}; check that it really "
                            "answers that problem")
        if not linked:
            warnings.append(f"title {i}: shares no words with the evidence it cites ({', '.join(ids)}); "
                            "check that the evidence really supports it")
    return warnings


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


PROBLEM_PREFIXES = ("A", "Q")  # an owner-recorded audience problem, or a viewer's question shown in the brief
NOT_VERIFIED = ("not fact-checked: the app only confirmed that the cited IDs exist in the brief and whether they share "
                "words with the title. That is not proof the evidence supports the claim; read the sources.")


def validate_titles(titles: list[dict], evidence: dict, *, allow_fewer: bool = False) -> list[dict]:
    if allow_fewer and isinstance(titles, list) and not titles:
        return []  # an incomplete report: the evidence supports no title yet, and the reason says why
    if not isinstance(titles, list) or not titles:
        raise WorkflowError(f"a saved brief needs exactly {TITLES_REQUIRED} title ideas")
    if len(titles) > TITLES_REQUIRED or (len(titles) < TITLES_REQUIRED and not allow_fewer):
        raise WorkflowError(f"a saved brief needs exactly {TITLES_REQUIRED} title ideas, or fewer with "
                            "insufficient_evidence_reason saying why the evidence doesn't support seven")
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
        prob = str(t.get("audience_problem_id") or "").strip().upper()
        if not prob:
            raise WorkflowError(f"title {i} names no audience problem: set audience_problem_id to the A (problem "
                                "you recorded) or Q (viewer question) item it answers. If the brief has none, save "
                                "fewer titles, or none, with insufficient_evidence_reason.")
        if prob[0] not in PROBLEM_PREFIXES or prob not in evidence:
            raise WorkflowError(f"title {i}: audience_problem_id {prob} is not an audience problem (A) or viewer "
                                "question (Q) in the current brief")
        if not any(x != prob and x[0] in SUPPORTING_PREFIXES for x in ids):
            raise WorkflowError(f"title {i} cites only its audience problem {prob}; add at least one other "
                                "supporting item (a video, pinned item, competitor, gap check or another "
                                "problem or question) showing why this answer fits")
        item = {"title": title, "hook": hook, "angle": angle, "why_this_channel": why or None,
                "audience_problem_id": prob,
                "evidence_ids": list(dict.fromkeys([prob] + ids))}
        for field in TITLE_DETAIL_FIELDS:
            value = " ".join(str(t.get(field) or "").split())
            if value:
                item[field] = value
        clean.append(item)
    return clean


# Master execution prompt 7.4: each title also carries these. They are accepted and stored; a brief whose titles
# lack any of them is saved but reported as details_complete = false, with the missing fields named.
TITLE_DETAIL_FIELDS = ("target_audience", "reason", "differentiation", "structure", "limitations")
TITLE_DETAIL_REQUIRED = ("target_audience", "reason", "differentiation", "structure")


def missing_report_sections(report: str) -> list[str]:
    """The ten report sections (REPORT_SECTIONS) the report doesn't name. Recorded on the saved brief and shown
    on its page; a section with no evidence should still appear, saying "not enough evidence"."""
    from .research_brief import REPORT_SECTIONS
    low = " ".join((report or "").lower().split())
    def key(s):
        return s.lower().split(" (")[0]
    return [s for s in REPORT_SECTIONS if key(s) not in low]


def missing_title_details(titles: list[dict]) -> list[str]:
    out = []
    for i, t in enumerate(titles, 1):
        gaps = [f for f in TITLE_DETAIL_REQUIRED if not t.get(f)]
        if gaps:
            out.append(f"title {i}: {', '.join(gaps)}")
    return out


def save_brief(session: Session, group_ref, topic_ref, *, report_markdown: str, titles: list[dict],
               target_channel: str | None = None, created_by: str = "user",
               questions_enabled: bool = True, share_question_text: bool = True,
               evidence_fingerprint: str | None = None, insufficient_evidence_reason: str | None = None,
               now: datetime | None = None) -> SavedBrief:
    """Validate against the brief as it stands now and save.

    The brief is rebuilt here so cited IDs are real, and evidence_fingerprint (from the brief the writer read)
    must still match: evidence IDs are positional, and a new search run can make V1 name another video."""
    import re

    from . import groups as G
    from .research_brief import build_research_brief
    now = now or datetime.now(timezone.utc)
    report = (report_markdown or "").strip()
    if not report:
        raise WorkflowError("the report is empty")
    if not (evidence_fingerprint or "").strip():
        raise WorkflowError("evidence_fingerprint is required: pass the evidence_fingerprint of the brief the "
                            "report was written from, so the saved IDs mean what the writer meant")
    reason = " ".join((insufficient_evidence_reason or "").split()) or None
    brief = build_research_brief(session, group_ref, topic_ref, questions_enabled=questions_enabled,
                                 share_question_text=share_question_text)
    if brief["evidence_fingerprint"] != evidence_fingerprint.strip():
        raise WorkflowError("the evidence in this brief changed since you read the brief (a search ran again or "
                            "notes changed), so evidence IDs may now point at other items. Fetch the brief "
                            "again, check the IDs, then save. Nothing was saved.")
    evidence = _evidence_index(brief)
    clean = validate_titles(titles, evidence, allow_fewer=bool(reason))
    warnings = check_evidence(clean, evidence, now)
    blob = report.lower() + " " + " ".join(
        " ".join(str(t.get(f) or "") for f in ("title", "hook", "why_this_channel") + TITLE_DETAIL_FIELDS).lower()
        for t in clean)
    copied = [t for t in _api_titles(brief) if t.lower() in blob]
    if copied:
        raise WorkflowError("the report copies a stored YouTube title word for word (" + copied[0][:80] + "). "
                            "Saved briefs are kept beyond 30 days, so refer to videos by evidence ID instead.")
    figures = raw_figures(blob + " " + " ".join(t["angle"].lower() for t in clean))
    if figures:
        raise WorkflowError(f"the report quotes a YouTube figure ({figures[0]}). Saved briefs are kept beyond 30 "
                            "days, so they may not hold API figures; cite the evidence ID instead.")
    promised = promises(report + "\n" + "\n".join(
        str(t.get(f) or "") for t in clean for f in ("title", "hook", "angle", "why_this_channel")
        + TITLE_DETAIL_FIELDS))
    if promised:
        raise WorkflowError(f"the brief makes a promise research can't back ({promised[0]!r}). Say what the "
                            "evidence shows instead; results, views, virality and money are never guaranteed.")
    grp = G.get_group(session, brief["context"]["group"])
    target = None
    if target_channel:
        ch = owned_channel(session, target_channel)
        if grp.id not in {g.id for g in owned_channel_groups(session, ch)}:
            raise WorkflowError(f"{ch.title} is not in the {grp.slug} group; titles are only aimed at your "
                                "channels of the same research group")
        target = ch.youtube_channel_id
    cited = {i for t in clean for i in t["evidence_ids"]}
    cited |= {m.upper() for m in re.findall(r"\b([SVPCQGNA]\d{1,3})\b", report)}
    kept = {i: {"section": evidence[i]["section"], "source_url": evidence[i]["source_url"],
                "collected_at": evidence[i]["collected_at"], "key": evidence[i]["key"]}
            for i in sorted(cited) if i in evidence}
    check = {"warnings": warnings, "expired": False, "checked_at": iso(now), "factually_verified": False,
             "verification_note": NOT_VERIFIED, "missing_title_details": missing_title_details(clean),
             "missing_report_sections": missing_report_sections(report)}
    sb = SavedBrief(topic_id=brief["topic"]["id"], group_id=grp.id, topic_title=brief["topic"]["title"],
                    target_channel_id=target, report_markdown=report, titles_json=json.dumps(clean),
                    evidence_json=json.dumps(kept), status="draft", created_by=created_by,
                    evidence_fingerprint=brief["evidence_fingerprint"], evidence_check_json=json.dumps(check),
                    insufficient_evidence_reason=reason if len(clean) < TITLES_REQUIRED else None,
                    complete=len(clean) == TITLES_REQUIRED, created_at=now)
    session.add(sb)
    session.flush()
    return sb


def expire_saved_brief_evidence(session: Session, days: int = STALE_DAYS, now: datetime | None = None) -> int:
    """Retention for saved briefs: after `days`, drop collection times and keys from the cited evidence, keeping
    only the ID, its section and the public link, and mark the brief's evidence expired. The owner's report and
    titles stay (they hold no API text or figures; save_brief refuses both)."""
    from datetime import timedelta
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    n = 0
    for sb in session.scalars(select(SavedBrief)):
        created = sb.created_at if sb.created_at.tzinfo else sb.created_at.replace(tzinfo=timezone.utc)
        if created >= cutoff:
            continue
        check = json.loads(sb.evidence_check_json or "{}")
        if check.get("expired"):
            continue
        ev = json.loads(sb.evidence_json or "{}")
        sb.evidence_json = json.dumps({k: {"section": v.get("section"), "source_url": v.get("source_url"),
                                           "expired": True} for k, v in ev.items()})
        check.update(expired=True, expired_at=iso(now))
        check.setdefault("warnings", [])
        sb.evidence_check_json = json.dumps(check)
        n += 1
    session.flush()
    return n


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
    refuse_figures(note, "the brief's note")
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
            "complete": bool(sb.complete) if sb.complete is not None else True,
            "details_complete": not json.loads(sb.evidence_check_json or "{}").get("missing_title_details"),
            "sections_complete": not json.loads(sb.evidence_check_json or "{}").get("missing_report_sections"),
            "title_reviews": title_reviews(sb),
            "insufficient_evidence_reason": sb.insufficient_evidence_reason,
            "evidence_fingerprint": sb.evidence_fingerprint,
            "evidence_check": json.loads(sb.evidence_check_json or '{"warnings": [], "expired": false}'),
            "note": "Evidence is kept as IDs and links only. Open the links for current YouTube data; stored "
                    "YouTube data older than 30 days has been deleted."}


# ---- per-title review (master execution prompt 7.5) -------------------------------------------------------------
def title_reviews(sb: SavedBrief) -> list[dict]:
    from sqlalchemy.orm import object_session
    session = object_session(sb)
    n = len(json.loads(sb.titles_json or "[]"))
    rows = {}
    if session is not None:
        rows = {r.title_index: r for r in session.scalars(
            select(SavedTitleReview).where(SavedTitleReview.saved_brief_id == sb.id))}
    out = []
    for i in range(1, n + 1):
        r = rows.get(i)
        out.append({"title_index": i, "status": r.status if r else "unreviewed",
                    "feedback": r.feedback if r else None,
                    "published_video_id": r.published_video_id if r else None,
                    "updated_at": iso(r.updated_at) if r else None})
    return out


_VIDEO_ID = __import__("re").compile(r"^[A-Za-z0-9_-]{11}$")


def review_title(session: Session, brief_id: int, title_index: int, *, status: str | None = None,
                 feedback: str | None = None, published_video_id: str | None = None) -> SavedTitleReview:
    """The owner approves, rejects or marks a title idea used, adds feedback, and links the published video.
    Owner-only (CLI and dashboard); there is no MCP tool for this."""
    sb = get_brief(session, brief_id)
    n = len(json.loads(sb.titles_json or "[]"))
    if not 1 <= int(title_index) <= n:
        raise WorkflowError(f"title_index must be 1 to {n}")
    if status is not None and status not in TITLE_REVIEW_STATUSES:
        raise WorkflowError(f"status must be one of {TITLE_REVIEW_STATUSES}")
    vid = None
    if published_video_id:
        vid = published_video_id.strip()
        if not _VIDEO_ID.match(vid):
            raise WorkflowError("published_video_id must be an 11-character YouTube video ID")
    r = session.scalar(select(SavedTitleReview).where(SavedTitleReview.saved_brief_id == sb.id,
                                                      SavedTitleReview.title_index == int(title_index)))
    if r is None:
        r = SavedTitleReview(saved_brief_id=sb.id, title_index=int(title_index), status="unreviewed")
        session.add(r)
    if status is not None:
        r.status = status
    if feedback is not None:
        refuse_figures(feedback, "title feedback")
        r.feedback = feedback.strip() or None
    if vid:
        r.published_video_id = vid
        if status is None:
            r.status = "used"
    r.updated_at = datetime.now(timezone.utc)
    session.flush()
    return r
