"""Research export (Phase 4): a creator downloads their own research and creative work from the browser, as CSV
or JSON, or opens a print-friendly report. No terminal needed.

What can be exported (one research group at a time, or "no group"): keyword lists, saved video ideas (including a
saved Claude-written idea's titles, hook, thumbnail, structure and production), research notes, saved briefs (in
the reduced form the full user-data export uses), the watchlist, and today's daily recommendations.

What never goes in: API keys, OAuth tokens, settings, database paths, private own-channel analytics, other research
groups' records, and copied YouTube text (competitor titles, descriptions, statistics), which the 30-day rule
covers and an export file can outlive. Reference videos are exported as their YouTube ID and public link only.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DailyIdeaPick, KeywordList, Opportunity, ResearchGroup, ResearchNote, ResearchTopic, SavedBrief
from . import watchlist as W

KINDS = {
    "keyword_lists": "Keyword lists",
    "ideas": "Saved video ideas",
    "notes": "Research notes",
    "briefs": "Saved briefs",
    "watchlist": "Watchlist",
    "daily_ideas": "Today's recommendations",
}
FORMATS = ("csv", "json")
# Keys that must never appear in an export, checked on every bundle (tests assert it too).
FORBIDDEN_KEYS = {"api_key", "youtube_api_key", "anthropic_api_key", "token", "refresh_token", "client_secret",
                  "password", "tester_password", "database_url", "path"}


def _ts(dt):
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat(timespec="seconds")


def _group_filter(stmt, col, group: ResearchGroup | None):
    return stmt.where(col == group.id) if group is not None else stmt.where(col.is_(None))


def _video_ref(video_id: str | None) -> dict:
    return {"video_id": video_id, "link": f"https://www.youtube.com/watch?v={video_id}"} if video_id else {}


def keyword_lists(session: Session, group) -> list[dict]:
    out = []
    for kl in session.scalars(_group_filter(select(KeywordList), KeywordList.group_id, group).order_by(KeywordList.name)):
        for it in kl.items:
            out.append({"list": kl.name, "phrase": it.phrase, "kind": it.kind, "family": it.cluster,
                        "search_intent": it.search_intent, "source": it.source, "note": it.note,
                        "added": _ts(it.created_at)})
    return out


def ideas(session: Session, group) -> list[dict]:
    out = []
    for o in session.scalars(_group_filter(select(Opportunity), Opportunity.group_id, group).order_by(Opportunity.id)):
        ev = []
        for r in json.loads(o.evidence_json or "[]"):
            if r.get("kind") == "video":
                ev.append(_video_ref(r.get("ref")))
            else:
                ev.append({"kind": r.get("kind"), "ref": r.get("ref")})
        creative = json.loads(o.creative_json) if o.creative_json else None
        if isinstance(creative, dict):   # keep the creator's creative text; references as ids and links only
            creative = {k: v for k, v in creative.items() if k not in ("references", "reference_titles")}
        out.append({"id": o.id, "title": o.title, "status": o.status, "angle": o.content_angle,
                    "audience": o.target_audience, "audience_problem": o.audience_problem,
                    "content_gap": o.content_gap, "hypothesis": o.hypothesis, "next_action": o.recommendation,
                    "limitations": o.evidence_limitations, "owner_note": o.owner_note,
                    "published_video_id": o.published_video_id, "evidence": ev, "ai_idea": creative,
                    "created": _ts(o.created_at), "updated": _ts(o.updated_at)})
    return out


def notes(session: Session, group) -> list[dict]:
    """Notes on a research topic of this group, plus general notes when no group is chosen."""
    topic_ids = set(session.scalars(_group_filter(select(ResearchTopic.id), ResearchTopic.group_id, group)))
    out = []
    for n in session.scalars(select(ResearchNote).order_by(ResearchNote.id)):
        if n.subject_type == "topic" and n.subject_id in topic_ids or (group is None and n.subject_type == "general"):
            out.append({"id": n.id, "kind": n.kind, "about": n.subject_type, "note": n.body,
                        "source_link": n.source_url, "created": _ts(n.created_at)})
    return out


def briefs(session: Session, group) -> list[dict]:
    from .user_data import _brief_out
    topics = {t.id: t for t in session.scalars(select(ResearchTopic))}
    slugs = {group.id: group.slug} if group is not None else {}
    return [_brief_out(b, topics, slugs) for b in
            session.scalars(_group_filter(select(SavedBrief), SavedBrief.group_id, group).order_by(SavedBrief.id))]


def watchlist(session: Session, group) -> list[dict]:
    return [{"kind": i.kind, "watching": i.label if i.kind != "channel" else None,
             "channel_id": i.target_key if i.kind == "channel" else None, "schedule": i.schedule,
             "paused": i.paused, "note": i.note, "last_collected": _ts(i.last_success_at),
             "added": _ts(i.created_at)} for i in W.items(session, group)]


def daily_ideas(session: Session, group) -> list[dict]:
    out = []
    for p in session.scalars(select(DailyIdeaPick).where(DailyIdeaPick.group_key == W.group_key(group))
                             .order_by(DailyIdeaPick.day.desc(), DailyIdeaPick.rank)):
        d = json.loads(p.payload_json or "{}")
        out.append({"day": p.day, "status": p.status, "topic": p.topic, "angle": d.get("angle"),
                    "why": d.get("why_chosen"), "titles": d.get("titles"), "hook": d.get("hook"),
                    "thumbnail": d.get("thumbnail"), "keywords": d.get("keywords"),
                    "structure": d.get("structure"), "production": d.get("production"),
                    "limitations": d.get("limitations"), "next_action": d.get("next_action"),
                    "references": [_video_ref(r.get("video_id")) for r in d.get("references", []) if r.get("video_id")]})
    return out


BUILDERS = {"keyword_lists": keyword_lists, "ideas": ideas, "notes": notes, "briefs": briefs,
            "watchlist": watchlist, "daily_ideas": daily_ideas}


def _check(obj) -> None:
    if isinstance(obj, dict):
        bad = FORBIDDEN_KEYS & {str(k).lower() for k in obj}
        if bad:
            raise ValueError(f"export refused: it would contain {sorted(bad)}")
        for v in obj.values():
            _check(v)
    elif isinstance(obj, list):
        for v in obj:
            _check(v)


def bundle(session: Session, group: ResearchGroup | None, kinds: list[str]) -> dict:
    kinds = [k for k in kinds if k in BUILDERS] or list(BUILDERS)
    doc = {"export": "yt_niches research export", "version": 1,
           "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "research_group": group.slug if group else None,
           "note": "Your own research and creative work. YouTube titles and statistics are not included "
                   "(30-day rule); reference videos are listed by id and link.",
           "data": {k: BUILDERS[k](session, group) for k in kinds}}
    _check(doc)
    return doc


def _flat(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    w = csv.writer(buf)
    w.writerow(cols or ["empty"])
    for r in rows:
        # A cell starting with = + - @ would run as a formula in Excel: prefix it so it stays text.
        w.writerow([("'" + c) if c[:1] in ("=", "+", "-", "@") else c for c in (_flat(r.get(k)) for k in cols)])
    return "\ufeff" + buf.getvalue()   # BOM so Excel on Windows reads UTF-8 (Urdu, German, Arabic) correctly
