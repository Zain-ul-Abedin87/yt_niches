"""Export and import the data the user typed in, so it survives a database restore.

What goes in the file (all of it entered by the user, or by Claude through the MCP
server's explicitly enabled write tools):
- niches (name, description)
- discovery queries (the search text and its settings, and which niche it belongs to)
- the user's labels on channels: owned/tracked/reviewed/ignored status, classification,
  category, niche label, target markets, the URL the user added it from, and our own
  record of when and by which query it was discovered
- channel profiles (purpose, pillars, audience, title/thumbnail/script/editing guidelines)
- channel relationships ("B is a niche competitor of our channel A") and their notes
- research topics and research notes, each topic's extra searches, and the videos and
  channels pinned to a topic as evidence (their YouTube IDs and the user's note only)
- version 2 (16 Dec 2026): saved research briefs (report, titles, review status, the evidence
  IDs each title cites with their public links only), keyword evidence the owner recorded from
  named sources, and opportunities. A brief's evidence is always exported in its reduced,
  post-retention form (ID, section, public link; no collection time or key), so an export can't
  carry API data past the 30-day limit back into a database.

What never goes in the file:
- YouTube API data: channel titles, handles, descriptions, thumbnails, countries,
  statistics, videos, snapshots, search hits, alerts, reports, job records. The
  30-day rule (Developer Policies III.E.4) applies to those, and an export file
  can be kept for longer than 30 days, so none of it is written.
- app settings (the privacy-policy acceptance): accept it again in the app after a restore.

Channels are identified by their YouTube channel ID, which the live database already
keeps for every channel after the 30-day scrub (POLICY_COMPLIANCE.md row 50), so the
export keeps nothing the live database doesn't. Only channels the user has acted on are
written; a channel that discovery found and nobody has looked at is not user data.

Notes on videos refer to the YouTube video ID. If that video has already been deleted
by the 30-day rule, the note is exported without a video and imported unlinked.

Import never deletes and never overwrites a value the database already has. It adds
missing records and fills empty fields, so running it twice changes nothing the second
time. `dry_run=True` does all the work inside a transaction and rolls it back.
"""
from __future__ import annotations

import json
import re
import logging
from dataclasses import dataclass, field
import hashlib
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    AUTO_LABELS, CLASSIFICATIONS, NOTE_KINDS, REVIEW_LABELS, REVIEW_STATUSES, Channel, ChannelGroupLink, ChannelLabel, ChannelTag,
    ChannelProfile, ChannelRelationship, DiscoveryQuery, ResearchGroup,
    TOPIC_EVIDENCE_KINDS, Niche, ResearchNote, ResearchTopic, TopicEvidence, TopicQuery, Video, utcnow,
    KEYWORD_SOURCE_TYPES, OPPORTUNITY_STATUSES, SAVED_BRIEF_STATUSES, SEARCH_INTENTS, KeywordEvidence, Opportunity,
    SavedBrief, KEYWORD_KINDS, TITLE_REVIEW_STATUSES, KeywordList, KeywordListItem, OpportunityEvent,
    SavedTitleReview,
)
from .research import is_web_url

log = logging.getLogger(__name__)

FORMAT = "yti-user-data"
VERSION = 3  # 2: saved briefs, keyword evidence, opportunities; 3: 12-part opportunities with history, title
# reviews, keyword lists (version 1 and 2 files still import)
_EVIDENCE_ID = {"video": re.compile(r"[A-Za-z0-9_-]{11}"), "channel": re.compile(r"UC[A-Za-z0-9_-]{22}")}
FILE_PREFIX = "yti-user-data-"
# Title shown for a channel restored from an export until the next collect refreshes it.
RESTORED_TITLE = "(restored from export: details load on the next collect)"

PROFILE_FIELDS = ("purpose", "content_pillars", "target_audience", "title_guidelines",
                  "thumbnail_guidelines", "script_guidelines", "editing_guidelines")
CHANNEL_LABEL_FIELDS = ("category_label", "niche_label", "target_markets", "source_url", "discovery_source")
QUERY_FIELDS = ("published_within_days", "max_results", "order", "schedule", "enabled", "created_by",
                "video_duration")
SUBJECT_TYPES = ("channel", "video", "topic", "general")
TOPIC_STATUSES = ("open", "parked", "done")
SCHEDULES = ("manual", "daily", "weekly")
ORDERS = ("relevance", "date", "viewCount")


class UserDataError(ValueError):
    """The file is not a valid export. Nothing was written."""


# ---- helpers -----------------------------------------------------------------
def _ts(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _parse_ts(value: Any, where: str) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise UserDataError(f"{where}: bad timestamp {value!r}") from exc
    # Stored as UTC (SQLite drops the offset, so "+05:00" kept as-is would read 5 hours off).
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _same_ts(a: datetime | None, b: datetime | None) -> bool:
    if a is None or b is None:
        return a is b
    a = a if a.tzinfo else a.replace(tzinfo=timezone.utc)
    b = b if b.tzinfo else b.replace(tzinfo=timezone.utc)
    return abs((a - b).total_seconds()) < 1


def _query_key(q: DiscoveryQuery) -> dict:
    return {"query_text": q.query_text, "region_code": q.region_code, "relevance_language": q.relevance_language}


def _topic_key(t: ResearchTopic) -> dict:
    return {"title": t.title, "created_at": _ts(t.created_at)}


def _note_key(n: ResearchNote) -> dict:
    return {"created_at": _ts(n.created_at), "body_sha": hashlib.sha256((n.body or "").encode()).hexdigest()[:16]}


def _reduced_evidence(evidence_json: str | None) -> dict:
    """A brief's cited evidence as it stands after the 30-day retention pass: ID, section and public link."""
    ev = json.loads(evidence_json or "{}")
    return {k: {"section": (v or {}).get("section"), "source_url": (v or {}).get("source_url"), "expired": True}
            for k, v in ev.items()}


def _has_user_data(ch: Channel, referenced: set[int]) -> bool:
    return (ch.is_owned or ch.id in referenced or ch.tracking_status != "discovered"
            or ch.classification != "unclassified"
            or any(getattr(ch, f) for f in ("category_label", "target_markets")))


# ---- export ------------------------------------------------------------------
def export_user_data(session: Session, *, now: datetime | None = None) -> dict:
    """Build the export document. Contains no YouTube API data (see module docstring)."""
    niches = list(session.scalars(select(Niche).order_by(Niche.id)))
    niche_name = {n.id: n.name for n in niches}
    queries = list(session.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.id)))
    query_by_id = {q.id: q for q in queries}
    topics = list(session.scalars(select(ResearchTopic).order_by(ResearchTopic.id)))
    topic_by_id = {t.id: t for t in topics}
    profiles = list(session.scalars(select(ChannelProfile).order_by(ChannelProfile.channel_id)))
    rels = list(session.scalars(select(ChannelRelationship).order_by(ChannelRelationship.id)))
    notes = list(session.scalars(select(ResearchNote).order_by(ResearchNote.id)))

    referenced = {p.channel_id for p in profiles}
    referenced |= {r.owned_channel_id for r in rels} | {r.other_channel_id for r in rels}
    referenced |= {n.subject_id for n in notes if n.subject_type == "channel" and n.subject_id is not None}
    links = list(session.scalars(select(ChannelGroupLink).order_by(ChannelGroupLink.id)))
    user_labels = [lab for lab in session.scalars(select(ChannelLabel).order_by(ChannelLabel.id))
                   if lab.label not in AUTO_LABELS]
    referenced |= {l.channel_id for l in links} | {lab.channel_id for lab in user_labels}
    tags = list(session.scalars(select(ChannelTag).order_by(ChannelTag.id)))
    referenced |= {t.channel_id for t in tags}
    groups = list(session.scalars(select(ResearchGroup).order_by(ResearchGroup.id)))
    group_slug = {g.id: g.slug for g in groups}
    channels = [c for c in session.scalars(select(Channel).order_by(Channel.id)) if _has_user_data(c, referenced)]
    yt_id = {c.id: c.youtube_channel_id for c in channels}

    unlinked = 0
    out_notes = []
    for n in notes:
        ref: dict | None = None
        if n.subject_type == "channel" and n.subject_id in yt_id:
            ref = {"youtube_channel_id": yt_id[n.subject_id]}
        elif n.subject_type == "video" and n.subject_id is not None:
            v = session.get(Video, n.subject_id)
            ref = {"youtube_video_id": v.youtube_video_id} if v else None
        elif n.subject_type == "topic" and n.subject_id in topic_by_id:
            ref = _topic_key(topic_by_id[n.subject_id])
        if n.subject_type != "general" and ref is None:
            unlinked += 1
        out_notes.append({"subject_type": n.subject_type, "subject": ref, "kind": n.kind, "body": n.body,
                          "source_url": n.source_url, "created_by": n.created_by, "created_at": _ts(n.created_at)})

    data = {
        "niches": [{"name": n.name, "description": n.description, "created_at": _ts(n.created_at)} for n in niches],
        "discovery_queries": [{
            **_query_key(q), **{f: getattr(q, f) for f in QUERY_FIELDS},
            "niche": niche_name.get(q.niche_id), "group": group_slug.get(q.group_id), "created_at": _ts(q.created_at),
        } for q in queries],
        "channels": [{
            "youtube_channel_id": c.youtube_channel_id, "is_owned": bool(c.is_owned), "is_enabled": bool(c.is_enabled),
            "tracking_status": c.tracking_status, "classification": c.classification,
            **{f: getattr(c, f) for f in CHANNEL_LABEL_FIELDS},
            "discovered_at": _ts(c.discovered_at), "added_at": _ts(c.added_at),
            "candidate_niche": c.candidate_niche, "candidate_subniche": c.candidate_subniche,
        } for c in channels],
        "channel_profiles": [{
            "youtube_channel_id": yt_id[p.channel_id], **{f: getattr(p, f) for f in PROFILE_FIELDS},
            "updated_at": _ts(p.updated_at),
        } for p in profiles if p.channel_id in yt_id],
        "channel_relationships": [{
            "owned_youtube_channel_id": yt_id[r.owned_channel_id], "other_youtube_channel_id": yt_id[r.other_channel_id],
            "relationship_type": r.relationship_type, "note": r.note, "created_at": _ts(r.created_at),
        } for r in rels if r.owned_channel_id in yt_id and r.other_channel_id in yt_id],
        "research_topics": [{
            "title": t.title, "description": t.description, "status": t.status, "niche": niche_name.get(t.niche_id),
            "group": group_slug.get(t.group_id),
            "query": _query_key(query_by_id[t.query_id]) if t.query_id in query_by_id else None,
            "extra_queries": [_query_key(tq.query) for tq in session.scalars(
                select(TopicQuery).where(TopicQuery.topic_id == t.id).order_by(TopicQuery.id))],
            "evidence": [{"kind": e.kind, "youtube_id": e.youtube_id, "note": e.note, "added_at": _ts(e.added_at)}
                         for e in session.scalars(select(TopicEvidence).where(TopicEvidence.topic_id == t.id)
                                                  .order_by(TopicEvidence.id))],
            "created_at": _ts(t.created_at),
        } for t in topics],
        "research_notes": out_notes,
        # Phase 2 (optional keys; older files simply don't have them)
        "research_groups": [{"slug": g.slug, "name": g.name, "description": g.description,
                             "created_at": _ts(g.created_at)} for g in groups],
        "channel_group_links": [{
            "youtube_channel_id": yt_id[l.channel_id], "group": group_slug[l.group_id], "role": l.role,
            "reason": l.reason, "approved_by": l.approved_by, "created_at": _ts(l.created_at),
        } for l in links if l.channel_id in yt_id],
        "channel_labels": [{"youtube_channel_id": yt_id[lab.channel_id], "label": lab.label, "reason": lab.reason,
                            "set_by": lab.set_by, "set_at": _ts(lab.set_at)}
                           for lab in user_labels if lab.channel_id in yt_id],
        # version 2
        "saved_briefs": [_brief_out(b, topic_by_id, group_slug) for b in
                         session.scalars(select(SavedBrief).order_by(SavedBrief.id))],
        "keyword_evidence": [{
            "phrase": k.phrase, "group": group_slug.get(k.group_id), "region_code": k.region_code,
            "language": k.language, "source_type": k.source_type, "source_name": k.source_name,
            "observation": k.observation, "value_text": k.value_text, "search_intent": k.search_intent,
            "source_url": k.source_url, "observed_on": k.observed_on.isoformat() if k.observed_on else None,
            "created_by": k.created_by, "created_at": _ts(k.created_at),
        } for k in session.scalars(select(KeywordEvidence).order_by(KeywordEvidence.id))],
        "opportunities": [{
            "title": o.title, "group": group_slug.get(o.group_id),
            "topic": _topic_key(topic_by_id[o.topic_id]) if o.topic_id in topic_by_id else None,
            "problem_note": _note_key(session.get(ResearchNote, o.problem_note_id)) if o.problem_note_id
            and session.get(ResearchNote, o.problem_note_id) else None,
            "audience_problem": o.audience_problem, "evidence": json.loads(o.evidence_json or "[]"),
            "competitor_coverage": o.competitor_coverage, "owned_coverage": o.owned_coverage,
            "hypothesis": o.hypothesis, "recommendation": o.recommendation,
            "target_youtube_channel_id": o.target_channel_id, "status": o.status, "owner_note": o.owner_note,
            "created_by": o.created_by, "created_at": _ts(o.created_at), "updated_at": _ts(o.updated_at),
            # version 3
            "target_audience": o.target_audience, "search_intent": o.search_intent, "content_gap": o.content_gap,
            "content_angle": o.content_angle, "market_relevance": o.market_relevance,
            "evidence_limitations": o.evidence_limitations,
            "saved_brief": _brief_key(session.get(SavedBrief, o.saved_brief_id)) if o.saved_brief_id
            and session.get(SavedBrief, o.saved_brief_id) else None,
            "history": [{"field": e.field, "old_value": e.old_value, "new_value": e.new_value, "note": e.note,
                         "changed_by": e.changed_by, "changed_at": _ts(e.changed_at)}
                        for e in session.scalars(select(OpportunityEvent).where(
                            OpportunityEvent.opportunity_id == o.id).order_by(OpportunityEvent.id))],
        } for o in session.scalars(select(Opportunity).order_by(Opportunity.id))],
        "keyword_lists": [{
            "name": k.name, "group": group_slug.get(k.group_id), "region_code": k.region_code,
            "language": k.language, "note": k.note, "created_at": _ts(k.created_at),
            "items": [{"phrase": i.phrase, "kind": i.kind, "cluster": i.cluster, "search_intent": i.search_intent,
                       "source": i.source, "note": i.note, "created_at": _ts(i.created_at)} for i in k.items],
        } for k in session.scalars(select(KeywordList).order_by(KeywordList.id))],
        # version 3 (optional): your own tags on research channels, per group
        "channel_tags": [{"youtube_channel_id": yt_id[t.channel_id], "group": group_slug.get(t.group_id),
                          "tag": t.tag, "created_at": _ts(t.created_at)}
                         for t in tags if t.channel_id in yt_id],
    }
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": _ts(now or utcnow()),
        "contains_youtube_api_data": False,
        "excluded": ["YouTube titles, handles, descriptions, thumbnails and statistics", "videos and snapshots",
                     "search hits", "alerts", "reports", "job records", "app settings"],
        "counts": {k: len(v) for k, v in data.items()},
        "notes_without_subject": unlinked,
        "data": data,
    }


def _brief_out(b: SavedBrief, topic_by_id: dict, group_slug: dict) -> dict:
    check = json.loads(b.evidence_check_json or "{}")
    return {
        "topic_title": b.topic_title, "group": group_slug.get(b.group_id),
        "topic": _topic_key(topic_by_id[b.topic_id]) if b.topic_id in topic_by_id else None,
        "target_youtube_channel_id": b.target_channel_id, "report_markdown": b.report_markdown,
        "titles": json.loads(b.titles_json or "[]"), "evidence": _reduced_evidence(b.evidence_json),
        "evidence_fingerprint": b.evidence_fingerprint,
        "evidence_check": {"warnings": check.get("warnings", []), "expired": True,
                           "checked_at": check.get("checked_at")},
        "insufficient_evidence_reason": b.insufficient_evidence_reason, "complete": bool(b.complete),
        "status": b.status, "owner_note": b.owner_note, "created_by": b.created_by,
        "created_at": _ts(b.created_at), "reviewed_at": _ts(b.reviewed_at),
        "missing_title_details": check.get("missing_title_details", []),
        "title_reviews": [{"title_index": r.title_index, "status": r.status, "feedback": r.feedback,
                           "published_video_id": r.published_video_id, "updated_at": _ts(r.updated_at)}
                          for r in sorted(_title_reviews_of(b), key=lambda x: x.title_index)],
    }


def _title_reviews_of(b: SavedBrief) -> list:
    from sqlalchemy.orm import object_session
    s = object_session(b)
    return list(s.scalars(select(SavedTitleReview).where(SavedTitleReview.saved_brief_id == b.id))) if s else []


def _brief_key(b: SavedBrief) -> dict:
    return {"topic_title": b.topic_title, "created_at": _ts(b.created_at)}


def write_export(session: Session, out_dir: Path, *, keep: int | None = None,
                 now: datetime | None = None) -> tuple[Path, dict, list[str]]:
    """Write a timestamped export file into out_dir. If keep is given, delete the oldest
    export files beyond the newest `keep`. Returns (path, document, removed names)."""
    doc = export_user_data(session, now=now)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"{FILE_PREFIX}{stamp}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)  # never leave a half-written export behind
    removed: list[str] = []
    if keep is not None:
        files = sorted(out_dir.glob(f"{FILE_PREFIX}*.json"), key=lambda p: p.name, reverse=True)
        for old in files[max(1, keep):]:
            try:
                old.unlink()
                removed.append(old.name)
            except OSError as exc:  # Windows: file open elsewhere; the new export still stands
                log.warning("could not delete old export %s: %s", old.name, exc)
    return path, doc, removed


# ---- import ------------------------------------------------------------------
@dataclass
class ImportResult:
    dry_run: bool
    added: dict[str, int] = field(default_factory=dict)
    filled: dict[str, int] = field(default_factory=dict)
    unchanged: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    # Ownership claims in the file that were not applied (A3): only channels listed as owned in
    # config/channel_profiles.json can be made owned by an import. Each is also in `warnings`.
    skipped: list[str] = field(default_factory=list)

    def skip(self, msg: str) -> None:
        self.skipped.append(msg)
        self.warnings.append(f"skipped: {msg}")

    def _bump(self, bucket: str, table: str) -> None:
        d = getattr(self, bucket)
        d[table] = d.get(table, 0) + 1


def load_export(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UserDataError(f"can't read {path}: {exc}") from exc
    return doc


def _check(doc: Any) -> dict:
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise UserDataError(f"not a {FORMAT} file")
    version = doc.get("version")
    if not isinstance(version, int) or version < 1 or version > VERSION:
        raise UserDataError(f"unsupported export version {version!r}; this app reads versions 1-{VERSION}")
    if doc.get("contains_youtube_api_data") is not False:
        raise UserDataError("file does not say it is free of YouTube API data; refusing to import")
    data = doc.get("data")
    if not isinstance(data, dict):
        raise UserDataError("missing data section")
    for key in ("niches", "discovery_queries", "channels", "channel_profiles", "channel_relationships",
                "research_topics", "research_notes", "research_groups", "channel_group_links", "channel_labels",
                "saved_briefs", "keyword_evidence", "opportunities", "keyword_lists", "channel_tags"):
        if not isinstance(data.get(key, []), list):
            raise UserDataError(f"data.{key} must be a list")
    for i, c in enumerate(data.get("channels", [])):
        if not str(c.get("youtube_channel_id") or "").strip():
            raise UserDataError(f"channels[{i}]: youtube_channel_id is missing")
        if c.get("classification", "unclassified") not in CLASSIFICATIONS:
            raise UserDataError(f"channels[{i}]: unknown classification {c.get('classification')!r}")
        if c.get("tracking_status", "discovered") not in REVIEW_STATUSES:
            raise UserDataError(f"channels[{i}]: unknown tracking_status {c.get('tracking_status')!r}")
    for i, q in enumerate(data.get("discovery_queries", [])):
        if not str(q.get("query_text") or "").strip():
            raise UserDataError(f"discovery_queries[{i}]: query_text is empty")
        if q.get("schedule", "manual") not in SCHEDULES or q.get("order", "relevance") not in ORDERS:
            raise UserDataError(f"discovery_queries[{i}]: bad schedule or order")
        if q.get("video_duration") not in (None, "short", "medium", "long"):
            raise UserDataError(f"discovery_queries[{i}]: bad video_duration")
    for i, n in enumerate(data.get("research_notes", [])):
        if n.get("subject_type") not in SUBJECT_TYPES or n.get("kind", "note") not in NOTE_KINDS:
            raise UserDataError(f"research_notes[{i}]: bad subject_type or kind")
        if not str(n.get("body") or "").strip():
            raise UserDataError(f"research_notes[{i}]: body is empty")
    for i, t in enumerate(data.get("research_topics", [])):
        if not str(t.get("title") or "").strip() or t.get("status", "open") not in TOPIC_STATUSES:
            raise UserDataError(f"research_topics[{i}]: empty title or bad status")
        if not isinstance(t.get("extra_queries", []), list) or not isinstance(t.get("evidence", []), list):
            raise UserDataError(f"research_topics[{i}]: extra_queries and evidence must be lists")
        for e in t.get("evidence", []):
            if not isinstance(e, dict) or e.get("kind") not in TOPIC_EVIDENCE_KINDS \
                    or not _EVIDENCE_ID[e["kind"]].fullmatch(str(e.get("youtube_id") or "").strip()):
                raise UserDataError(f"research_topics[{i}]: bad evidence entry")
    for i, b in enumerate(data.get("saved_briefs", [])):
        if not isinstance(b, dict) or not str(b.get("topic_title") or "").strip() \
                or not str(b.get("report_markdown") or "").strip():
            raise UserDataError(f"saved_briefs[{i}]: topic_title and report_markdown are required")
        if b.get("status", "draft") not in SAVED_BRIEF_STATUSES or not isinstance(b.get("titles", []), list) \
                or not isinstance(b.get("evidence", {}), dict):
            raise UserDataError(f"saved_briefs[{i}]: bad status, titles or evidence")
    for i, k in enumerate(data.get("keyword_evidence", [])):
        if not isinstance(k, dict) or not str(k.get("phrase") or "").strip() \
                or not str(k.get("observation") or "").strip():
            raise UserDataError(f"keyword_evidence[{i}]: phrase and observation are required")
        if k.get("source_type") not in KEYWORD_SOURCE_TYPES or k.get("search_intent", "unknown") not in SEARCH_INTENTS:
            raise UserDataError(f"keyword_evidence[{i}]: unknown source_type or search_intent")
        if k.get("source_type") in ("youtube_search_results", "other_public_source") and k.get("value_text"):
            raise UserDataError(f"keyword_evidence[{i}]: {k['source_type']} carries no figure")
    for i, o in enumerate(data.get("opportunities", [])):
        if not isinstance(o, dict) or not str(o.get("title") or "").strip() \
                or o.get("status", "proposed") not in OPPORTUNITY_STATUSES \
                or not isinstance(o.get("evidence", []), list):
            raise UserDataError(f"opportunities[{i}]: empty title, bad status or evidence")
        if o.get("search_intent") not in (None, *SEARCH_INTENTS) or not isinstance(o.get("history", []), list):
            raise UserDataError(f"opportunities[{i}]: bad search_intent or history")
    for i, b in enumerate(data.get("saved_briefs", [])):
        for t in b.get("title_reviews", []) or []:
            if not isinstance(t, dict) or t.get("status", "unreviewed") not in TITLE_REVIEW_STATUSES \
                    or not isinstance(t.get("title_index"), int):
                raise UserDataError(f"saved_briefs[{i}]: bad title review")
            vid = t.get("published_video_id")
            if vid and not _EVIDENCE_ID["video"].fullmatch(str(vid)):
                raise UserDataError(f"saved_briefs[{i}]: bad published_video_id")
    for i, t in enumerate(data.get("channel_tags", [])):
        if not isinstance(t, dict) or not str(t.get("youtube_channel_id") or "").strip() \
                or not str(t.get("tag") or "").strip():
            raise UserDataError(f"channel_tags[{i}]: youtube_channel_id and tag are required")
    for i, k in enumerate(data.get("keyword_lists", [])):
        if not isinstance(k, dict) or not str(k.get("name") or "").strip() or not isinstance(k.get("items", []), list):
            raise UserDataError(f"keyword_lists[{i}]: name and items are required")
        for it in k.get("items", []):
            if not isinstance(it, dict) or not str(it.get("phrase") or "").strip() \
                    or it.get("kind", "seed") not in KEYWORD_KINDS \
                    or it.get("search_intent", "unknown") not in SEARCH_INTENTS:
                raise UserDataError(f"keyword_lists[{i}]: bad item")
    return data


def _fill(obj: Any, field_name: str, value: Any) -> bool:
    """Set obj.field only if it is empty in the database and the export has a value."""
    if value in (None, "") or getattr(obj, field_name) not in (None, ""):
        return False
    setattr(obj, field_name, value)
    return True


def import_user_data(session: Session, doc: dict, *, dry_run: bool = False) -> ImportResult:
    """Add what's missing from an export. Never deletes or overwrites. Raises UserDataError
    (and writes nothing) if the file is invalid. Commits unless dry_run."""
    data = _check(doc)
    r = ImportResult(dry_run=dry_run)
    try:
        _import(session, data, r)
        session.flush()
    except Exception:
        session.rollback()
        raise
    if dry_run:
        session.rollback()
    else:
        session.commit()
    return r


def _imported_refs(items) -> list:
    """Evidence as exported, with record numbers marked: an id from another database names some other record
    here (or none), so it is kept as a pointer and never counts as support. YouTube IDs and brief IDs carry over."""
    out = []
    for e in items or []:
        if isinstance(e, dict):
            e = dict(e)
            if str(e.get("ref") or "").strip().isdigit():
                e["imported"] = True
        out.append(e)
    return out


def _import(session: Session, data: dict, r: ImportResult) -> None:
    # niches
    niches: dict[str, Niche] = {n.name: n for n in session.scalars(select(Niche))}
    for item in data.get("niches", []):
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        n = niches.get(name)
        if n is None:
            n = Niche(name=name, description=item.get("description"),
                      created_at=_parse_ts(item.get("created_at"), "niche") or utcnow())
            session.add(n)
            niches[name] = n
            r._bump("added", "niches")
        elif _fill(n, "description", item.get("description")):
            r._bump("filled", "niches")
        else:
            r._bump("unchanged", "niches")
    session.flush()

    def niche_id(name: Any) -> int | None:
        if not name:
            return None
        n = niches.get(name)
        if n is None:
            n = Niche(name=name)
            session.add(n)
            session.flush()
            niches[name] = n
            r._bump("added", "niches")
        return n.id

    # discovery queries
    def find_query(key: dict) -> DiscoveryQuery | None:
        stmt = select(DiscoveryQuery).where(DiscoveryQuery.query_text == key.get("query_text"))
        for col in ("region_code", "relevance_language"):
            v = key.get(col)
            c = getattr(DiscoveryQuery, col)
            stmt = stmt.where(c.is_(None) if v is None else c == v)
        return session.scalar(stmt)

    for item in data.get("discovery_queries", []):
        q = find_query(item)
        if q is None:
            q = DiscoveryQuery(query_text=item["query_text"], region_code=item.get("region_code"),
                               relevance_language=item.get("relevance_language"),
                               niche_id=niche_id(item.get("niche")),
                               created_at=_parse_ts(item.get("created_at"), "query") or utcnow())
            for f in QUERY_FIELDS:
                if item.get(f) is not None or f == "published_within_days":
                    setattr(q, f, item.get(f))
            q.max_results = max(1, min(50, int(q.max_results or 25)))
            session.add(q)
            session.flush()
            r._bump("added", "discovery_queries")
        elif q.niche_id is None and item.get("niche"):
            q.niche_id = niche_id(item["niche"])
            r._bump("filled", "discovery_queries")
        else:
            r._bump("unchanged", "discovery_queries")

    # channels
    channels: dict[str, Channel] = {}

    def get_channel(yt: str) -> Channel | None:
        if yt not in channels:
            ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == yt))
            if ch is not None:
                channels[yt] = ch
        return channels.get(yt)

    # Ownership (A3): an import file can never make a channel owned unless config/channel_profiles.json
    # lists it as owned (with its expected channel ID), and it never demotes an owned channel.
    from .groups import configured_owned_ids
    allowed_owned = set(configured_owned_ids())

    def claims_owned(item: dict) -> bool:
        return bool(item.get("is_owned")) or item.get("classification") == "owned" \
            or item.get("tracking_status") == "owned"

    for item in data.get("channels", []):
        yt = item["youtube_channel_id"].strip()
        ch = get_channel(yt)
        claim = claims_owned(item)
        if claim and yt not in allowed_owned and not (ch is not None and ch.is_owned):
            r.skip(f"channel {yt}: the file marks it as owned, but it isn't one of your channels in "
                   "config/channel_profiles.json; imported as not owned. Register a new channel of yours "
                   "with `register-owned-channel` instead.")
        if ch is None:
            owned = yt in allowed_owned  # your config file decides, whatever the file says
            if owned and not claim:
                r.skip(f"channel {yt}: the file lists it as not owned, but config/channel_profiles.json lists it "
                       "as yours; kept as owned.")
            cls = item.get("classification") or "unclassified"
            status = item.get("tracking_status") or "reviewed"
            ch = Channel(youtube_channel_id=yt, title=RESTORED_TITLE, is_owned=owned,
                         is_enabled=True if owned else bool(item.get("is_enabled", True)),
                         tracking_status="owned" if owned else ("reviewed" if status == "owned" else status),
                         classification="owned" if owned else ("unclassified" if cls == "owned" else cls),
                         discovered_at=_parse_ts(item.get("discovered_at"), "channel"),
                         added_at=_parse_ts(item.get("added_at"), "channel") or utcnow())
            for f in CHANNEL_LABEL_FIELDS:
                setattr(ch, f, item.get(f))
            session.add(ch)
            session.flush()
            channels[yt] = ch
            r._bump("added", "channels")
            continue
        changed = False
        mine = ch.is_owned or yt in allowed_owned
        if claim and not ch.is_owned and yt in allowed_owned:
            ch.is_owned, ch.classification, ch.tracking_status, ch.is_enabled = True, "owned", "owned", True
            changed = True
        if mine and not claim and (item.get("classification") not in (None, "unclassified", "owned")
                                   or "is_owned" in item):
            r.skip(f"channel {yt}: the file lists it as not owned ({item.get('classification') or 'no class'}), "
                   "but it is one of your channels; left as it is.")
        if (not mine and ch.classification == "unclassified"
                and item.get("classification") not in (None, "unclassified", "owned")):
            ch.classification = item["classification"]
            changed = True
        if (not mine and ch.tracking_status == "discovered"
                and item.get("tracking_status") not in (None, "discovered", "owned")):
            ch.tracking_status = item["tracking_status"]
            ch.is_enabled = bool(item.get("is_enabled", ch.is_enabled))
            changed = True
        for f in CHANNEL_LABEL_FIELDS:
            changed = _fill(ch, f, item.get(f)) or changed
        changed = _fill(ch, "discovered_at", _parse_ts(item.get("discovered_at"), "channel")) or changed
        r._bump("filled" if changed else "unchanged", "channels")

    # profiles
    for item in data.get("channel_profiles", []):
        ch = get_channel(str(item.get("youtube_channel_id") or ""))
        if ch is None:
            r.warnings.append(f"profile for {item.get('youtube_channel_id')} skipped: channel not in file or database")
            continue
        prof = session.get(ChannelProfile, ch.id)
        if prof is None:
            prof = ChannelProfile(channel_id=ch.id, **{f: item.get(f) for f in PROFILE_FIELDS})
            session.add(prof)
            r._bump("added", "channel_profiles")
        elif any([_fill(prof, f, item.get(f)) for f in PROFILE_FIELDS]):
            r._bump("filled", "channel_profiles")
        else:
            r._bump("unchanged", "channel_profiles")
    session.flush()

    # relationships
    for item in data.get("channel_relationships", []):
        a = get_channel(str(item.get("owned_youtube_channel_id") or ""))
        b = get_channel(str(item.get("other_youtube_channel_id") or ""))
        if a is None or b is None:
            r.warnings.append("relationship skipped: a channel is missing from the file and the database")
            continue
        if b.is_owned or b.youtube_channel_id in allowed_owned:
            r.warnings.append(f"relationship skipped: {b.title or b.youtube_channel_id} is one of your own channels, "
                              "so it can't be a competitor or reference of another of your channels")
            continue
        rel = session.scalar(select(ChannelRelationship).where(
            ChannelRelationship.owned_channel_id == a.id, ChannelRelationship.other_channel_id == b.id,
            ChannelRelationship.relationship_type == item.get("relationship_type")))
        if rel is None:
            session.add(ChannelRelationship(owned_channel_id=a.id, other_channel_id=b.id,
                                            relationship_type=item.get("relationship_type"), note=item.get("note"),
                                            created_at=_parse_ts(item.get("created_at"), "relationship") or utcnow()))
            r._bump("added", "channel_relationships")
        elif _fill(rel, "note", item.get("note")):
            r._bump("filled", "channel_relationships")
        else:
            r._bump("unchanged", "channel_relationships")
    session.flush()

    # topics (matched on title + creation time: titles alone aren't unique)
    def find_topic(key: dict | None) -> ResearchTopic | None:
        if not key:
            return None
        created = _parse_ts(key.get("created_at"), "topic")
        for t in session.scalars(select(ResearchTopic).where(ResearchTopic.title == key.get("title"))):
            if _same_ts(t.created_at, created):
                return t
        return None

    for item in data.get("research_topics", []):
        t = find_topic(item)
        if t is not None:
            r._bump("unchanged", "research_topics")
        else:
            q = find_query(item["query"]) if item.get("query") else None
            t = ResearchTopic(title=item["title"], description=item.get("description"),
                              status=item.get("status") or "open", niche_id=niche_id(item.get("niche")),
                              query_id=q.id if q else None,
                              created_at=_parse_ts(item.get("created_at"), "topic") or utcnow())
            session.add(t)
            session.flush()
            r._bump("added", "research_topics")
        for key in item.get("extra_queries", []):
            q = find_query(key) if isinstance(key, dict) else None
            if q is None:
                r.warnings.append(f"topic {item['title']!r}: search {key!r} is not in the file or database; skipped")
                continue
            linked = q.id == t.query_id or session.scalar(select(TopicQuery).where(
                TopicQuery.topic_id == t.id, TopicQuery.query_id == q.id)) is not None
            if linked:
                r._bump("unchanged", "topic_searches")
                continue
            session.add(TopicQuery(topic_id=t.id, query_id=q.id))
            session.flush()
            r._bump("added", "topic_searches")
        for e in item.get("evidence", []):
            exists = session.scalar(select(TopicEvidence).where(
                TopicEvidence.topic_id == t.id, TopicEvidence.kind == e["kind"],
                TopicEvidence.youtube_id == e["youtube_id"].strip()))
            if exists is not None:
                if _fill(exists, "note", e.get("note")):
                    r._bump("filled", "topic_evidence")
                else:
                    r._bump("unchanged", "topic_evidence")
                continue
            session.add(TopicEvidence(topic_id=t.id, kind=e["kind"], youtube_id=e["youtube_id"].strip(),
                                      note=e.get("note"),
                                      added_at=_parse_ts(e.get("added_at"), "evidence") or utcnow()))
            session.flush()
            r._bump("added", "topic_evidence")

    # notes (matched on subject, kind, body and creation time)
    for item in data.get("research_notes", []):
        st, ref = item["subject_type"], item.get("subject") or {}
        subject_id: int | None = None
        if st == "channel" and ref.get("youtube_channel_id"):
            ch = get_channel(ref["youtube_channel_id"])
            subject_id = ch.id if ch else None
        elif st == "video" and ref.get("youtube_video_id"):
            v = session.scalar(select(Video).where(Video.youtube_video_id == ref["youtube_video_id"]))
            subject_id = v.id if v else None
        elif st == "topic":
            t = find_topic(ref)
            subject_id = t.id if t else None
        created = _parse_ts(item.get("created_at"), "note")
        stmt = select(ResearchNote).where(ResearchNote.subject_type == st, ResearchNote.kind == item.get("kind", "note"),
                                          ResearchNote.body == item["body"])
        if any(_same_ts(n.created_at, created) for n in session.scalars(stmt)):
            r._bump("unchanged", "research_notes")
            continue
        if st != "general" and subject_id is None:
            r.warnings.append(f"{st} note from {item.get('created_at')} imported without its {st} "
                              f"(not in this database)")
        src = item.get("source_url")
        if src and not is_web_url(src):
            r.warnings.append(f"note from {item.get('created_at')}: source URL dropped (not http/https)")
            src = None
        session.add(ResearchNote(subject_type=st, subject_id=subject_id, kind=item.get("kind", "note"),
                                 body=item["body"], source_url=src,
                                 created_by=item.get("created_by") or "user", created_at=created or utcnow()))
        r._bump("added", "research_notes")

    # ---- Phase 2: research groups, links, labels (optional keys) ----
    from .groups import GroupError, create_group, ensure_default_groups, get_group, link_channel
    ensure_default_groups(session)
    known = {g.slug: g for g in session.scalars(select(ResearchGroup))}
    for item in data.get("research_groups", []):
        slug = str(item.get("slug") or "").strip().lower()
        if not slug:
            continue
        if slug in known:
            r._bump("unchanged", "research_groups")
            continue
        try:
            known[slug] = create_group(session, slug, item.get("name") or slug, item.get("description"),
                                       created_by="import")
            r._bump("added", "research_groups")
        except GroupError as exc:
            r.warnings.append(f"research group {slug!r} skipped: {exc}")

    def grp(slug: Any):
        return known.get(str(slug).strip().lower()) if slug else None

    for item in data.get("discovery_queries", []):
        g = grp(item.get("group"))
        q = find_query(item) if g is not None else None
        if q is not None and q.group_id is None:
            q.group_id = g.id
            r._bump("filled", "query_groups")
    for item in data.get("research_topics", []):
        g = grp(item.get("group"))
        t = find_topic({"title": item.get("title"), "created_at": item.get("created_at")}) if g is not None else None
        if t is not None and t.group_id is None:
            t.group_id = g.id
            r._bump("filled", "topic_groups")
    for item in data.get("channels", []):
        ch = get_channel(str(item.get("youtube_channel_id") or ""))
        if ch is not None:
            for f in ("candidate_niche", "candidate_subniche"):
                if _fill(ch, f, item.get(f)):
                    r._bump("filled", "channels")
    for item in data.get("channel_group_links", []):
        ch, g = get_channel(str(item.get("youtube_channel_id") or "")), grp(item.get("group"))
        if ch is None or g is None:
            r.warnings.append(f"group link {item.get('youtube_channel_id')} -> {item.get('group')} skipped: "
                              "channel or group not found")
            continue
        existing = session.scalar(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == ch.id,
                                                                 ChannelGroupLink.group_id == g.id))
        if existing is not None:
            r._bump("unchanged", "channel_group_links")
            continue
        try:
            link_channel(session, ch, g, str(item.get("role") or "research"), reason=item.get("reason"),
                         by=item.get("approved_by") or "import")
            r._bump("added", "channel_group_links")
        except GroupError as exc:
            r.warnings.append(f"group link for {ch.youtube_channel_id} skipped: {exc}")
    for item in data.get("channel_labels", []):
        ch = get_channel(str(item.get("youtube_channel_id") or ""))
        label = str(item.get("label") or "")
        if ch is None or label not in REVIEW_LABELS or label in AUTO_LABELS:
            continue
        if session.scalar(select(ChannelLabel).where(ChannelLabel.channel_id == ch.id, ChannelLabel.label == label)):
            r._bump("unchanged", "channel_labels")
            continue
        session.add(ChannelLabel(channel_id=ch.id, label=label, reason=item.get("reason"),
                                 set_by=item.get("set_by") or "import"))
        session.flush()
        r._bump("added", "channel_labels")

    # ---- version 2: saved briefs, keyword evidence, opportunities --------------------------
    def find_note(key: dict | None) -> ResearchNote | None:
        if not key:
            return None
        created = _parse_ts(key.get("created_at"), "note")
        for n in session.scalars(select(ResearchNote)):
            if _same_ts(n.created_at, created) and _note_key(n)["body_sha"] == key.get("body_sha"):
                return n
        return None

    def target(yt: Any, g, what: str) -> str | None:
        """Keep a target channel only if it is an owned channel here, linked to the same group."""
        if not yt:
            return None
        ch = get_channel(str(yt))
        ok = ch is not None and ch.is_owned
        if ok and g is not None:
            ok = session.scalar(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == ch.id,
                                                               ChannelGroupLink.group_id == g.id)) is not None
        if not ok:
            r.skip(f"{what}: target channel {yt} is not an owned channel of that group here; imported without it")
            return None
        return str(yt)

    def group_or_skip(item: dict, what: str):
        """(ok, group). A record of a group this database doesn't have is skipped, never filed as global."""
        slug = item.get("group")
        if not slug:
            return True, None
        g = grp(slug)
        if g is None:
            r.warnings.append(f"{what} skipped: research group {slug!r} not found")
            return False, None
        return True, g

    for item in data.get("saved_briefs", []):
        what = f"saved brief {item.get('topic_title')!r}"
        ok, g = group_or_skip(item, what)
        if not ok:
            continue
        created = _parse_ts(item.get("created_at"), "saved brief")
        dup = any(_same_ts(b.created_at, created) for b in session.scalars(
            select(SavedBrief).where(SavedBrief.topic_title == item["topic_title"])))
        if dup:
            r._bump("unchanged", "saved_briefs")
            continue
        from .research_workflow import raw_figures as _rf
        bfigs = _rf(" ".join([str(item.get("report_markdown") or ""), json.dumps(item.get("titles") or []),
                              str(item.get("owner_note") or "")]
                             + [str((t or {}).get("feedback") or "") for t in item.get("title_reviews") or []
                                if isinstance(t, dict)]))
        if bfigs:
            r.warnings.append(f"{what}: not imported; it quotes YouTube figures ({bfigs[0]}), and saved briefs are "
                              "kept beyond 30 days")
            continue
        topic = find_topic(item.get("topic"))
        if topic is not None and g is not None and topic.group_id not in (None, g.id):
            r.warnings.append(f"{what}: its topic belongs to another group here; imported without the topic link")
            topic = None
        evidence = {k: {"section": (v or {}).get("section"), "source_url": (v or {}).get("source_url"),
                        "expired": True} for k, v in (item.get("evidence") or {}).items()}
        check = item.get("evidence_check") or {}
        session.add(SavedBrief(
            topic_id=topic.id if topic else None, group_id=g.id if g else None, topic_title=item["topic_title"],
            target_channel_id=target(item.get("target_youtube_channel_id"), g, what),
            report_markdown=item["report_markdown"], titles_json=json.dumps(item.get("titles") or []),
            evidence_json=json.dumps(evidence), status=item.get("status") or "draft",
            owner_note=item.get("owner_note"), created_by=item.get("created_by") or "import",
            created_at=created or utcnow(), reviewed_at=_parse_ts(item.get("reviewed_at"), "saved brief"),
            evidence_fingerprint=item.get("evidence_fingerprint"),
            evidence_check_json=json.dumps({"warnings": list(check.get("warnings") or []), "expired": True,
                                            "checked_at": check.get("checked_at"), "imported": True}),
            insufficient_evidence_reason=item.get("insufficient_evidence_reason"),
            complete=bool(item.get("complete", True))))
        session.flush()
        sb_new = session.scalars(select(SavedBrief).order_by(SavedBrief.id.desc())).first()
        n_titles = len(item.get("titles") or [])
        for tr in item.get("title_reviews") or []:
            if 1 <= tr["title_index"] <= n_titles:
                session.add(SavedTitleReview(saved_brief_id=sb_new.id, title_index=tr["title_index"],
                                             status=tr.get("status") or "unreviewed", feedback=tr.get("feedback"),
                                             published_video_id=tr.get("published_video_id"),
                                             updated_at=_parse_ts(tr.get("updated_at"), "title review") or utcnow()))
        session.flush()
        r._bump("added", "saved_briefs")

    for item in data.get("keyword_evidence", []):
        what = f"keyword evidence {item.get('phrase')!r}"
        ok, g = group_or_skip(item, what)
        if not ok:
            continue
        observed = date.fromisoformat(item["observed_on"]) if item.get("observed_on") else None
        dup = session.scalar(select(KeywordEvidence).where(
            KeywordEvidence.phrase == item["phrase"], KeywordEvidence.source_type == item["source_type"],
            KeywordEvidence.observation == item["observation"], KeywordEvidence.observed_on == observed,
            KeywordEvidence.group_id.is_(None) if g is None else KeywordEvidence.group_id == g.id))
        if dup is not None:
            r._bump("unchanged", "keyword_evidence")
            continue
        session.add(KeywordEvidence(
            phrase=item["phrase"], group_id=g.id if g else None, region_code=item.get("region_code"),
            language=item.get("language"), source_type=item["source_type"], source_name=item.get("source_name"),
            observation=item["observation"], value_text=item.get("value_text"),
            search_intent=item.get("search_intent") or "unknown", source_url=item.get("source_url"),
            observed_on=observed or (_parse_ts(item.get("created_at"), "keyword evidence") or utcnow()).date(),
            created_by=item.get("created_by") or "import",
            created_at=_parse_ts(item.get("created_at"), "keyword evidence") or utcnow()))
        session.flush()
        r._bump("added", "keyword_evidence")

    for item in data.get("opportunities", []):
        what = f"opportunity {item.get('title')!r}"
        ok, g = group_or_skip(item, what)
        if not ok:
            continue
        created = _parse_ts(item.get("created_at"), "opportunity")
        dup = any(_same_ts(o.created_at, created) for o in session.scalars(
            select(Opportunity).where(Opportunity.title == item["title"])))
        if dup:
            r._bump("unchanged", "opportunities")
            continue
        topic = find_topic(item.get("topic"))
        if topic is not None and g is not None and topic.group_id not in (None, g.id):
            r.warnings.append(f"{what}: its topic belongs to another group here; imported without the topic link")
            topic = None
        from .intelligence import OPPORTUNITY_TEXT_FIELDS, _outside, _topic_group
        from .research_workflow import raw_figures
        figs = raw_figures(" ".join([str(item.get(f) or "") for f in (*OPPORTUNITY_TEXT_FIELDS, "owner_note")]
                                    + [str(h.get("note") or "") for h in item.get("history") or []
                                       if isinstance(h, dict)]
                                    + [str(e.get("date") or "") for e in item.get("evidence") or []
                                       if isinstance(e, dict)]))
        if figs:
            r.warnings.append(f"{what}: not imported; it quotes YouTube figures ({figs[0]}), and opportunities are "
                              "kept beyond 30 days")
            continue
        note = find_note(item.get("problem_note"))
        if note is not None and _outside(session, {_topic_group(session, note)}, g.id if g else None):
            r.warnings.append(f"{what}: its audience problem note belongs to another group here; imported without "
                              "the note link")
            note = None
        brief = None
        bk = item.get("saved_brief")
        if bk:
            bcreated = _parse_ts(bk.get("created_at"), "opportunity brief link")
            brief = next((b for b in session.scalars(select(SavedBrief).where(
                SavedBrief.topic_title == bk.get("topic_title"))) if _same_ts(b.created_at, bcreated)), None)
            if brief is not None and (brief.group_id or None) != (g.id if g else None):
                brief = None
        opp_new = Opportunity(
            target_audience=item.get("target_audience"), search_intent=item.get("search_intent"),
            content_gap=item.get("content_gap"), content_angle=item.get("content_angle"),
            market_relevance=item.get("market_relevance"), evidence_limitations=item.get("evidence_limitations"),
            saved_brief_id=brief.id if brief else None,
            group_id=g.id if g else None, topic_id=topic.id if topic else None,
            problem_note_id=note.id if note else None, title=item["title"],
            audience_problem=item.get("audience_problem"), evidence_json=json.dumps(_imported_refs(item.get("evidence"))),
            competitor_coverage=item.get("competitor_coverage"), owned_coverage=item.get("owned_coverage"),
            hypothesis=item.get("hypothesis"), recommendation=item.get("recommendation"),
            target_channel_id=target(item.get("target_youtube_channel_id"), g, what),
            status=item.get("status") or "proposed", owner_note=item.get("owner_note"),
            created_by=item.get("created_by") or "import", created_at=created or utcnow(),
            updated_at=_parse_ts(item.get("updated_at"), "opportunity") or created or utcnow())
        session.add(opp_new)
        session.flush()
        for h in item.get("history") or []:
            if isinstance(h, dict) and h.get("field"):
                session.add(OpportunityEvent(opportunity_id=opp_new.id, field=str(h["field"])[:32],
                                             old_value=h.get("old_value"), new_value=h.get("new_value"),
                                             note=h.get("note"), changed_by=h.get("changed_by") or "import",
                                             changed_at=_parse_ts(h.get("changed_at"), "history") or utcnow()))
        session.flush()
        r._bump("added", "opportunities")

    for item in data.get("keyword_lists", []):
        what = f"keyword list {item.get('name')!r}"
        ok, g = group_or_skip(item, what)
        if not ok:
            continue
        kl = session.scalar(select(KeywordList).where(KeywordList.name == item["name"].strip()))
        if kl is not None and (kl.group_id or None) != (g.id if g else None):
            r.warnings.append(f"{what} skipped: a list with that name belongs to another group here")
            continue
        if kl is None:
            kl = KeywordList(name=item["name"].strip(), group_id=g.id if g else None,
                             region_code=item.get("region_code"), language=item.get("language"),
                             note=item.get("note"),
                             created_at=_parse_ts(item.get("created_at"), "keyword list") or utcnow())
            session.add(kl)
            session.flush()
            r._bump("added", "keyword_lists")
        else:
            r._bump("unchanged", "keyword_lists")
        have = {i.phrase.lower() for i in kl.items}
        for it in item.get("items") or []:
            phrase = " ".join(str(it["phrase"]).split())
            if phrase.lower() in have:
                continue
            have.add(phrase.lower())
            kl.items.append(KeywordListItem(phrase=phrase, kind=it.get("kind") or "seed", cluster=it.get("cluster"),
                                            search_intent=it.get("search_intent") or "unknown",
                                            source=it.get("source"), note=it.get("note"),
                                            created_at=_parse_ts(it.get("created_at"), "keyword") or utcnow()))
        session.flush()

    # ---- version 3 (optional): your tags on research channels, per group -------------------
    from .groups import add_tag as _add_tag
    for item in data.get("channel_tags", []):
        what = f"tag {item.get('tag')!r} on {item.get('youtube_channel_id')}"
        ok, g = group_or_skip(item, what)
        if not ok:
            continue
        ch = get_channel(str(item.get("youtube_channel_id") or ""))
        if ch is None:
            r.warnings.append(f"{what} skipped: channel not found")
            continue
        try:
            added = _add_tag(session, ch, str(item.get("tag") or ""), group=g, by="import")
        except GroupError as exc:
            r.warnings.append(f"{what} skipped: {exc}")
            continue
        r._bump("added" if added else "unchanged", "channel_tags")
