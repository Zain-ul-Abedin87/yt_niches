"""Research brief: everything stored about one topic of ONE research group, in one call.

Built for the MCP tool get_research_brief and the youtube-business-expert skill's
"brief + 7 titles" workflow. Every item has a short evidence ID (S1, V3, C2, Q5, G1, P1) so a
title recommendation can cite exactly what supports it, plus a source URL and the date the
data was collected.

Rules kept here:
- one research group only; a topic of another group is refused, never mixed in;
- the owner's own channels never appear as competitors or search evidence;
- raw YouTube Data API values only, each with its collection time: no growth, averages,
  ratios, scores or rankings (derived metrics need Google's approval, see
  docs/GOOGLE_DERIVED_METRICS_APPLICATION.md); videos keep YouTube's own result order;
- audience questions carry no author names (none are stored);
- nothing is fetched from the API: the brief reads the local database only (no quota).
"""
from __future__ import annotations

from urllib.parse import quote_plus

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ChannelSnapshot, ResearchTopic
from ..serializers import iso

VIDEOS_PER_SEARCH = 10
MAX_QUESTIONS = 60

LIMITATIONS = (
    "Raw YouTube Data API values with their collection time. No growth, average, ratio, score or ranking is "
    "calculated (derived metrics are off until Google approves them).",
    "Stored YouTube data is kept for at most 30 days; anything older has been deleted and is missing here.",
    "Video order is YouTube's own order for one search run (relevance unless the search says otherwise); it is "
    "not search volume, demand or a ranking by this tool.",
    "There is no keyword search volume: the official YouTube Data API does not provide it.",
    "A content gap only means none of your stored uploads in this group contain every word of the search; "
    "it is a word match, not a judgment of demand.",
    "Audience questions are top-level comments containing a question mark, word for word, from the pinned "
    "videos and top search results only; author names are not stored and nothing is counted or grouped.",
    "Subscriber counts are rounded down by YouTube to three significant figures.",
    "Private analytics of your own channels are not in this brief (public data only).",
)


# The order of the Phase E research report the skill writes from a brief. The brief supplies the
# evidence; the model writes the sections and must say "not enough evidence" where a section has none.
REPORT_SECTIONS = (
    "Research summary",
    "Audience problem or interest",
    "Supporting evidence (with URLs and dates)",
    "Competitor content coverage",
    "Market context",
    "Content opportunity",
    "Seven distinct video title ideas",
    "Hook and video angle for each title",
    "Evidence limitations and uncertainty",
    "Actionable next steps",
)


def _presence(items) -> str:
    return "present" if items else "none"


def evidence_inventory(searches: list, videos: list, pinned: list, competitors: list, questions: list,
                       gaps: list, notes: list | None = None, problems: list | None = None, *,
                       questions_shared: bool = True) -> tuple[dict, list[str]]:
    """Which kinds of evidence the brief holds ("present" / "none"; nothing is counted, following the owner's
    no-counting rule, POLICY_COMPLIANCE row 46) and the research still missing before a recommendation can rest
    on evidence. Nothing here ranks or weights."""
    notes, problems = notes or [], problems or []
    run = [s for s in searches if s.get("collected_at")]
    checked = [g for g in gaps if g.get("checked")]
    inventory = {"saved_searches": _presence(searches), "searches_with_stored_results": _presence(run),
                 "stored_videos": _presence(videos), "pinned_items": _presence(pinned),
                 "competitors_in_group": _presence(competitors),
                 "audience_questions": _presence(questions) if questions_shared else "not shared with Claude",
                 "audience_problems_you_recorded": _presence(problems), "your_notes": _presence(notes),
                 "gap_checks": _presence(checked),
                 "searches_with_no_upload_of_yours": _presence([g for g in checked if g.get("gap")])}
    missing = []
    if not searches:
        missing.append("No saved search on this topic: add one on Topic Research so YouTube results can be stored.")
    elif not run:
        missing.append("The topic's searches have not run yet: run them (Run now; each uses 1 of the 100 daily searches in your YouTube quota) before judging "
                       "competitor coverage.")
    if not videos:
        missing.append("No stored competitor videos: competitor coverage cannot be described yet.")
    if not problems and (not questions_shared or not questions):
        missing.append("No audience problems recorded and no audience questions in this brief: the audience "
                       "problem section can only be a hypothesis. Record what you see on the topic page or with `yti research problem-add`.")
    if not competitors:
        missing.append("No competitors or references linked to this research group.")
    if searches and not checked:
        missing.append("No content-gap check yet: it needs a stored search run and your channels' uploads.")
    missing.append("No keyword search volume or trend data: the YouTube Data API does not provide it, and no "
                   "Google Trends or Keyword Planner access is connected (see docs/RESEARCH_PROVIDERS.md).")
    return inventory, missing


class BriefError(ValueError):
    pass


def _latest(session, model, column, value):
    return session.scalar(select(model).where(column == value).order_by(model.collected_at.desc()).limit(1))


def _video_url(vid: str) -> str:
    return f"https://www.youtube.com/watch?v={vid}"


def _channel_url(cid: str) -> str:
    return f"https://www.youtube.com/channel/{cid}"


def _channel_figures(s: ChannelSnapshot | None) -> dict:
    if s is None:
        return {"subscriber_count": None, "subscriber_count_hidden": None, "channel_view_count": None,
                "channel_video_count": None, "channel_figures_collected_at": None}
    return {"subscriber_count": s.subscriber_count, "subscriber_count_hidden": s.subscriber_count_hidden,
            "channel_view_count": s.view_count, "channel_video_count": s.video_count,
            "channel_figures_collected_at": iso(s.collected_at)}


def find_topic(session: Session, group, topic: str | int) -> ResearchTopic:
    """A topic of `group`, by id or exact title (case-insensitive). A topic of another group is refused."""
    from .topics import topic_group
    text = str(topic or "").strip()
    if not text:
        raise BriefError("Give a topic id or its exact title (see get_saved_research_topics).")
    cands = []
    if text.isdigit():
        t = session.get(ResearchTopic, int(text))
        if t is not None:
            cands = [t]
    if not cands:
        cands = [t for t in session.scalars(select(ResearchTopic)) if (t.title or "").strip().lower() == text.lower()]
    in_group = [t for t in cands if (g := topic_group(session, t)) is not None and g.id == group.id]
    if in_group:
        return in_group[0]
    if cands:
        g = topic_group(session, cands[0])
        where = f"research group {g.slug!r}" if g is not None else "no research group"
        raise BriefError(f"Topic {text!r} belongs to {where}, not {group.slug!r}. A brief never mixes research "
                         "groups; ask for it in its own group (or link the topic to a group first).")
    mine = [t.title for t in session.scalars(select(ResearchTopic).order_by(ResearchTopic.title))
            if (g := topic_group(session, t)) is not None and g.id == group.id]
    raise BriefError(f"No topic {text!r} in research group {group.slug!r}. Topics there: "
                     + (", ".join(mine[:30]) if mine else "none yet"))


def build_research_brief(session: Session, group_ref, topic_ref, *, videos_per_search: int = VIDEOS_PER_SEARCH,
                         questions_enabled: bool = True, share_question_text: bool = True,
                         derived_metrics_approved: bool = False) -> dict:
    from . import groups as G
    from .audience import comment_link, questions_for_videos, topic_video_ids
    from .topics import pinned_items, topic_coverage, topic_searches
    from .video_search import latest_run_results

    G.ensure_default_groups(session)
    if group_ref is None or str(group_ref).strip().lower() in ("", G.SCOPE_ALL):
        raise BriefError("get_research_brief needs one research group (e.g. firearms-survival or technology); "
                         "a brief never combines groups.")
    grp = G.get_group(session, group_ref)  # unknown slug -> GroupError (a ValueError) with the existing slugs
    topic = find_topic(session, grp, topic_ref)
    limitations = list(LIMITATIONS)

    def owners(ch) -> bool:
        return ch is not None and G.is_owners_channel(ch)

    # -- searches (only this group's or global ones) ------------------------------------------------
    searches, sid = [], {}
    for q in topic_searches(session, topic):
        if q.group_id is not None and q.group_id != grp.id:
            limitations.append(f"Search {q.query_text!r} belongs to another research group and was left out.")
            continue
        sid[q.id] = f"S{len(searches) + 1}"
        searches.append({"id": sid[q.id], "query": q.query_text, "region": q.region_code,
                         "language": q.relevance_language, "order": q.order, "video_duration": q.video_duration,
                         "published_within_days": q.published_within_days,
                         "group": grp.slug if q.group_id == grp.id else None,
                         "source_url": "https://www.youtube.com/results?search_query=" + quote_plus(q.query_text),
                         "collected_at": iso(q.last_run_at),
                         "note": None if q.last_run_at else "Not run yet: no results stored."})

    # -- top stored videos, YouTube's order per search, owner's channels left out -------------------
    videos, seen = [], set()
    for q in [x for x in topic_searches(session, topic) if x.id in sid]:
        res = latest_run_results(session, q.id)
        if res is None or not res.rows:
            continue
        n = 0
        for r in res.rows:
            if n >= videos_per_search:
                break
            if owners(r.channel) or r.youtube_video_id in seen:
                continue
            seen.add(r.youtube_video_id)
            n += 1
            vs = r.video_snapshot
            videos.append({
                "id": f"V{len(videos) + 1}", "youtube_video_id": r.youtube_video_id, "title": r.title,
                "channel": r.channel.title if r.channel else None, "channel_id": r.youtube_channel_id,
                "channel_url": _channel_url(r.youtube_channel_id), "published_at": iso(r.published_at),
                "duration_seconds": r.video.duration_seconds if r.video else None,
                "found_by": sid[q.id], "api_position": r.position, "search_run_at": iso(res.observed_at),
                "view_count": vs.view_count if vs else None, "like_count": vs.like_count if vs else None,
                "comment_count": vs.comment_count if vs else None,
                "source_url": _video_url(r.youtube_video_id),
                "collected_at": iso(vs.collected_at) if vs else iso(res.observed_at),
                **_channel_figures(r.channel_snapshot)})

    # -- videos and channels the owner pinned to the topic -------------------------------------------
    pinned = []
    for it in pinned_items(session, topic.id):
        ev = it.evidence
        if owners(it.channel) and ev.kind == "channel":
            continue
        d = {"id": f"P{len(pinned) + 1}", "kind": ev.kind, "youtube_id": ev.youtube_id, "owner_note": ev.note,
             "pinned_at": iso(ev.added_at),
             "source_url": _video_url(ev.youtube_id) if ev.kind == "video" else _channel_url(ev.youtube_id)}
        if ev.kind == "video":
            vs = it.video_snapshot
            d.update(title=it.video.title if it.video else None,
                     channel=it.channel.title if it.channel else None,
                     own_channel=owners(it.channel),
                     view_count=vs.view_count if vs else None, collected_at=iso(vs.collected_at) if vs else None)
        else:
            d.update(title=it.channel.title if it.channel else None, collected_at=None,
                     **_channel_figures(it.channel_snapshot))
            d["collected_at"] = d["channel_figures_collected_at"]
        if d.get("collected_at") is None:
            d["note"] = "Stored API data for this item is gone (30-day rule) or was never collected."
        pinned.append(d)

    # -- competitors and references the owner linked to THIS group -----------------------------------
    links = {}
    comps = G.competitor_channels(session, grp)
    for ch_id, ls in G.links_of(session, [c.id for c in comps]).items():
        links[ch_id] = [l for l in ls if l.group_id == grp.id]
    competitors = []
    for c in comps:
        snap = _latest(session, ChannelSnapshot, ChannelSnapshot.channel_id, c.id)
        ln = links.get(c.id) or []
        competitors.append({"id": f"C{len(competitors) + 1}", "title": c.title, "handle": c.handle,
                            "youtube_channel_id": c.youtube_channel_id, "classification": c.classification,
                            "role_in_group": ln[0].role if ln else None, "owner_reason": ln[0].reason if ln else None,
                            "source_url": _channel_url(c.youtube_channel_id),
                            "collected_at": iso(snap.collected_at) if snap else None, **_channel_figures(snap)})

    # -- audience questions (no author names are stored) ---------------------------------------------
    questions = []
    if questions_enabled and not share_question_text:
        limitations.append("Audience questions (YouTube comment text) are not shared with Claude: finding problems "
                           "in comments with AI needs Google's approval (POLICY_COMPLIANCE rows 19, 53a). Read them "
                           "on the topic page yourself and record what you see as audience problems.")
    elif not questions_enabled:
        limitations.append("Audience questions are switched off (YTI_AUDIENCE_QUESTIONS_ENABLED=false).")
    else:
        for vq in questions_for_videos(session, topic_video_ids(session, topic)):
            if vq.fetch is None:
                continue
            for q in vq.questions:
                if len(questions) >= MAX_QUESTIONS:
                    break
                questions.append({"id": f"Q{len(questions) + 1}", "text": q.text,
                                  "video_id": vq.youtube_video_id,
                                  "video_title": vq.video.title if vq.video else None,
                                  "like_count": q.like_count, "comment_published_at": iso(q.published_at),
                                  "source_url": comment_link(vq.youtube_video_id, q.youtube_comment_id),
                                  "collected_at": iso(vq.fetch.fetched_at)})
        if len(questions) >= MAX_QUESTIONS:
            limitations.append(f"Only the first {MAX_QUESTIONS} stored questions are included.")
        if not questions:
            limitations.append("No audience questions are stored for this topic (press the Audience questions "
                               "button on the topic page; 1 unit per video).")

    # -- content-gap status per search (owner's uploads in this group only) --------------------------
    gaps = []
    for cov in topic_coverage(session, topic):
        if cov.query.id not in sid:
            continue
        gaps.append({"id": f"G{len(gaps) + 1}", "search": sid[cov.query.id], "query": cov.query.query_text,
                     "checked": cov.checked, "gap": cov.checked and not cov.your_uploads, "reason": cov.reason,
                     "your_matching_uploads": [{"youtube_video_id": v.youtube_video_id, "title": v.title,
                                                "url": _video_url(v.youtube_video_id),
                                                "published_at": iso(v.published_at)} for v in cov.your_uploads],
                     "source_url": cov.search_url, "collected_at": iso(cov.run_at)})

    # -- the owner's own notes on this topic (his words; kept beyond 30 days) -------------------------
    from .research_workflow import (
        COVERAGE_LIMITATIONS, PHRASE_LIMITATIONS, audience_problems, next_steps, phrase_ideas, problem_coverage,
        topic_result_video_ids,
    )
    from ..models import ResearchNote
    notes = []
    for n in session.scalars(select(ResearchNote).where(
            ResearchNote.subject_type == "topic", ResearchNote.subject_id == topic.id,
            ResearchNote.kind != "audience_problem").order_by(ResearchNote.created_at, ResearchNote.id)):
        notes.append({"id": f"N{len(notes) + 1}", "kind": n.kind, "text": n.body, "source_url": n.source_url,
                      "written_by": n.created_by, "collected_at": iso(n.created_at),
                      "unproven": n.kind == "hypothesis"})
    problems = []
    result_ids = topic_result_video_ids(session, topic, grp)
    for n in audience_problems(session, topic):
        cov = problem_coverage(session, topic, grp, n, result_ids)
        vid_ref = {v["youtube_video_id"]: v["id"] for v in videos}
        problems.append({
            "id": f"A{len(problems) + 1}", "problem": n.body, "source_url": n.source_url,
            "recorded_by": n.created_by, "collected_at": iso(n.created_at), "match_words": cov["match_words"],
            "checked": cov["checked"], "coverage": cov["status"],
            "other_channels_videos_with_these_words": [
                {"evidence_id": vid_ref.get(v.youtube_video_id), "youtube_video_id": v.youtube_video_id,
                 "url": _video_url(v.youtube_video_id)} for v in cov["competitor_videos"][:15]],
            "your_uploads_with_these_words": [
                {"youtube_video_id": v.youtube_video_id, "url": _video_url(v.youtube_video_id)}
                for v in cov["your_uploads"][:15]]})
    if problems:
        limitations.extend(COVERAGE_LIMITATIONS)

    inventory, missing = evidence_inventory(searches, videos, pinned, competitors, questions, gaps, notes,
                                            problems, questions_shared=share_question_text)
    owned = [{"title": c.title, "youtube_channel_id": c.youtube_channel_id,
              "source_url": _channel_url(c.youtube_channel_id)} for c in G.owned_channels(session, grp)]
    out = {
        "context": {"group": grp.slug, "group_name": grp.name,
                    "note": f"Only {grp.name} research. Other research groups are left out and never compared."},
        "topic": {"id": topic.id, "title": topic.title, "status": topic.status, "description": topic.description,
                  "created_at": iso(topic.created_at)},
        "your_channels_in_group": owned,
        "searches": searches, "videos": videos, "pinned": pinned, "competitors": competitors,
        "audience_questions": questions, "content_gaps": gaps,
        "owner_notes": notes, "audience_problems": problems,
        "evidence_id_prefixes": {"S": "saved search", "V": "stored video from a search", "P": "pinned by the owner",
                                 "C": "competitor/reference in this group", "Q": "audience question",
                                 "G": "content-gap check", "N": "your own note on the topic",
                                 "A": "audience problem you recorded (your words, your source)"},
        "policy": {"derived_metrics_approved": derived_metrics_approved,
                   "derived_metrics_in_this_brief": False, "data": "public YouTube Data API values only",
                   "retention_days": 30},
        "evidence_inventory": inventory,
        "missing_evidence": missing,
        "report_sections": list(REPORT_SECTIONS),
        "search_phrase_ideas": phrase_ideas(session, topic)[:24],
        "limitations": limitations + list(PHRASE_LIMITATIONS),
    }
    out["next_research_steps"] = next_steps(out, problems)
    keys = evidence_keys(out)
    out["evidence_keys"] = keys
    out["evidence_fingerprint"] = evidence_fingerprint(keys)
    return out


EVIDENCE_SECTIONS = ("searches", "videos", "pinned", "competitors", "audience_questions", "content_gaps",
                     "owner_notes", "audience_problems")
_IDENTITY_FIELDS = ("youtube_video_id", "youtube_channel_id", "youtube_id", "video_id", "query", "region",
                    "language", "gap", "kind")


def evidence_keys(brief: dict) -> dict[str, str]:
    """What each evidence ID points at, independent of when it was collected: V1 -> the video's URL, and so on.
    IDs are positional (V1 is the first result of the latest run), so the same ID can name another item after a
    new search run. save_brief compares these keys to refuse a save built on a brief that has since changed."""
    import hashlib
    keys = {}
    for section in EVIDENCE_SECTIONS:
        for item in brief.get(section) or []:
            if not item.get("id"):
                continue
            parts = [section, str(item.get("source_url") or "")]
            parts += [f"{f}={item[f]}" for f in _IDENTITY_FIELDS if item.get(f) not in (None, "")]
            text = item.get("text") or item.get("problem")
            if text:
                parts.append("text#" + hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:12])
            keys[item["id"]] = "|".join(parts)
    return keys


def evidence_fingerprint(keys: dict[str, str]) -> str:
    import hashlib
    blob = "\n".join(f"{k}={keys[k]}" for k in sorted(keys))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
