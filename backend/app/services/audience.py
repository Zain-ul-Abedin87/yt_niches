"""Audience questions: comments on a topic's videos whose text contains a question mark.

What it does (and only this):
- On the owner's press, one commentThreads.list call per video (1 unit, top-level comments in
  YouTube's own "relevance" order, plain text).
- Keeps the comments whose text contains a question-mark character, word for word, with the like
  count and dates the API returned. Everything else is dropped at once and never stored. No author
  name or picture is stored: they add nothing to the research.
- Shows them next to the video's title and channel name with a link to the comment on YouTube
  (Required Minimum Functionality for comments), in the order the API returned them.
- Deleted after 30 days (Developer Policies III.E.4.d), like titles.

What it doesn't do: no NLP, sentiment, grouping by subject, counting, ranking or AI summary. Those
are "NLP on comments" and need the derived-metrics amendment. The question-mark filter is a
literal character match; Google hasn't confirmed it in writing (POLICY_COMPLIANCE.md, question 6).
Switch it all off with YTI_AUDIENCE_QUESTIONS_ENABLED=false.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..collectors.quota import QuotaBudgetExceeded, QuotaExhaustedByGoogle
from ..collectors.youtube_client import YouTubeApiError, YouTubeClient
from ..models import AudienceQuestion, CommentFetch, ResearchJob, ResearchTopic, TopicEvidence, Video, utcnow
from .collection import _start_job
from .parsing import parse_dt, parse_int
from .topics import topic_searches
from .video_search import latest_run_results

# The question mark in Latin, full-width (CJK), Arabic/Urdu and inverted Spanish forms.
QUESTION_MARKS = ("?", "？", "؟", "¿")
REFETCH_AFTER = timedelta(hours=20)
MAX_VIDEOS_PER_PRESS = 25
JOB_TYPE = "comments"


class AudienceQuestionsOff(RuntimeError):
    pass


def has_question_mark(text: str | None) -> bool:
    return bool(text) and any(m in text for m in QUESTION_MARKS)


def comment_link(video_id: str, comment_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}"


def topic_video_ids(session: Session, topic: ResearchTopic, per_search: int = 10) -> list[str]:
    """Pinned videos first, then each search's latest results from other channels, in the API's
    order, without repeats."""
    out = [ev.youtube_id for ev in session.scalars(
        select(TopicEvidence).where(TopicEvidence.topic_id == topic.id, TopicEvidence.kind == "video")
        .order_by(TopicEvidence.added_at, TopicEvidence.id))]
    for q in topic_searches(session, topic):
        res = latest_run_results(session, q.id)
        if res is None:
            continue
        rows = [r for r in res.rows if not (r.channel and r.channel.is_owned)][:per_search]
        out.extend(r.youtube_video_id for r in rows)
    return list(dict.fromkeys(out))


def channel_video_ids(session: Session, channel_id: int, limit: int = 10) -> list[str]:
    """A channel's newest stored uploads (by YouTube's publish date)."""
    return list(session.scalars(select(Video.youtube_video_id).where(Video.channel_id == channel_id)
                                .order_by(Video.published_at.desc()).limit(limit)))


def _aware(ts: datetime | None, now: datetime) -> datetime | None:
    if ts is not None and ts.tzinfo is None:
        return ts.replace(tzinfo=now.tzinfo)
    return ts


def latest_fetch(session: Session, video_id: str) -> CommentFetch | None:
    return session.scalar(select(CommentFetch).where(CommentFetch.youtube_video_id == video_id)
                          .order_by(CommentFetch.fetched_at.desc(), CommentFetch.id.desc()).limit(1))


@dataclass
class FetchResult:
    status: str = "succeeded"  # succeeded | partial | failed
    fetched: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)
    skipped_recent: list[str] = field(default_factory=list)
    skipped_unknown: list[str] = field(default_factory=list)  # title/channel not stored: can't show per RMF
    not_attempted: list[str] = field(default_factory=list)  # over the per-press limit
    errors: list[str] = field(default_factory=list)
    job_id: int | None = None


def fetch_audience_questions(session: Session, client: YouTubeClient, video_ids: list[str], *,
                             settings=None, force: bool = False, now: datetime | None = None) -> FetchResult:
    """One commentThreads.list call per video, newest fetch replaces the previous one."""
    from ..config import get_settings

    settings = settings or get_settings()
    if not settings.audience_questions_enabled:
        raise AudienceQuestionsOff("Audience questions are switched off (YTI_AUDIENCE_QUESTIONS_ENABLED=false).")
    now = now or utcnow()
    result = FetchResult()
    job = _start_job(session, JOB_TYPE)  # raises JobAlreadyRunning
    result.job_id = job.id
    todo: list[str] = []
    for vid in dict.fromkeys(video_ids):
        v = session.scalar(select(Video).where(Video.youtube_video_id == vid))
        if v is None or not v.title or v.channel is None or not v.channel.title:
            result.skipped_unknown.append(vid)
            continue
        last = latest_fetch(session, vid)
        if not force and last is not None and now - _aware(last.fetched_at, now) < REFETCH_AFTER:
            result.skipped_recent.append(vid)
            continue
        todo.append(vid)
    result.not_attempted = todo[MAX_VIDEOS_PER_PRESS:]
    todo = todo[:MAX_VIDEOS_PER_PRESS]
    units = 0
    try:
        for vid in todo:
            try:
                items = client.comment_threads(vid, max_results=settings.comments_per_video)
                units += 1
                outcome, error = "ok", None
            except YouTubeApiError as exc:
                units += 1
                items = []
                if exc.reason == "commentsDisabled":
                    outcome, error = "disabled", None
                    result.disabled.append(vid)
                elif exc.reason in ("videoNotFound", "notFound"):
                    outcome, error = "not_found", str(exc)[:500]
                    result.errors.append(f"{vid}: video not found")
                else:
                    outcome, error = "error", str(exc)[:500]
                    result.errors.append(f"{vid}: {exc}")
            _replace_fetch(session, vid, now, outcome, error, items)
            if outcome == "ok":
                result.fetched.append(vid)
            session.commit()
    except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
        session.rollback()
        result.errors.append(f"Quota stop: {exc}")
    except Exception as exc:
        session.rollback()
        result.errors.append(repr(exc))
    finally:
        if result.errors:
            result.status = "partial" if result.fetched or result.disabled else "failed"
        job = session.get(ResearchJob, result.job_id)
        job.status = result.status
        job.finished_at = utcnow()
        job.quota_units_used = units
        job.items_processed = len(result.fetched)
        job.error_summary = "\n".join(result.errors) or None
        job.detail_json = json.dumps({k: v for k, v in result.__dict__.items() if k != "errors"})
        session.commit()
    return result


def _replace_fetch(session: Session, vid: str, now: datetime, outcome: str, error: str | None,
                   items: list[dict]) -> CommentFetch:
    old = list(session.scalars(select(CommentFetch.id).where(CommentFetch.youtube_video_id == vid)))
    if old:
        session.execute(delete(AudienceQuestion).where(AudienceQuestion.fetch_id.in_(old))
                        .execution_options(synchronize_session="fetch"))
        session.execute(delete(CommentFetch).where(CommentFetch.id.in_(old))
                        .execution_options(synchronize_session="fetch"))
    f = CommentFetch(youtube_video_id=vid, fetched_at=now, outcome=outcome, error=error)
    session.add(f)
    session.flush()
    seen = set()
    for pos, item in enumerate(items, start=1):
        top = ((item.get("snippet") or {}).get("topLevelComment") or {})
        sn = top.get("snippet") or {}
        text = sn.get("textDisplay")
        cid = top.get("id") or item.get("id")
        if not cid or cid in seen or not has_question_mark(text):
            continue  # not kept: never stored
        seen.add(cid)
        published, updated = parse_dt(sn.get("publishedAt")), parse_dt(sn.get("updatedAt"))
        session.add(AudienceQuestion(
            fetch_id=f.id, youtube_video_id=vid, youtube_comment_id=cid[:128], text=text,
            like_count=parse_int(sn.get("likeCount")), published_at=published,
            edited_at=updated if updated and published and updated != published else None, position=pos))
    session.flush()
    return f


@dataclass
class VideoQuestions:
    youtube_video_id: str
    video: Video | None
    fetch: CommentFetch | None
    questions: list[AudienceQuestion] = field(default_factory=list)


def questions_for_videos(session: Session, video_ids: list[str]) -> list[VideoQuestions]:
    out = []
    for vid in dict.fromkeys(video_ids):
        f = latest_fetch(session, vid)
        qs = list(session.scalars(select(AudienceQuestion).where(AudienceQuestion.fetch_id == f.id)
                                  .order_by(AudienceQuestion.position))) if f else []
        out.append(VideoQuestions(vid, session.scalar(select(Video).where(Video.youtube_video_id == vid)), f, qs))
    return out


def purge_old_comments(session: Session, retention_days: int) -> int:
    cutoff = utcnow() - timedelta(days=retention_days)
    ids = list(session.scalars(select(CommentFetch.id).where(CommentFetch.fetched_at < cutoff)))
    if not ids:
        return 0
    n = 0
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        n += session.execute(delete(AudienceQuestion).where(AudienceQuestion.fetch_id.in_(chunk))
                             .execution_options(synchronize_session="fetch")).rowcount or 0
        session.execute(delete(CommentFetch).where(CommentFetch.id.in_(chunk))
                        .execution_options(synchronize_session="fetch"))
    return n


@dataclass
class GroupAudience:
    """Questions for one research group, grouped channel -> video. No names, no counts of people."""
    heading: str
    group: object | None
    channels: list[tuple[object, list[VideoQuestions]]] = field(default_factory=list)


def _dedupe(questions: list[AudienceQuestion]) -> list[AudienceQuestion]:
    seen, out = set(), []
    for q in questions:
        key = " ".join((q.text or "").lower().split())
        if key and key not in seen:
            seen.add(key)
            out.append(q)
    return out


def questions_by_group(session: Session, group=None) -> list[GroupAudience]:
    """Stored audience questions, kept apart by research group, then channel, then video.

    A video belongs to the groups its channel is linked to (owned, competitor, reference or
    research) and to the groups of the saved searches that found it. Videos in no group go under "Not in any research group" when all
    research is shown. Identical question text on the same video is listed once.
    """
    from . import groups as G
    vids = list(dict.fromkeys(session.scalars(select(CommentFetch.youtube_video_id).order_by(
        CommentFetch.fetched_at.desc()))))
    rows = [vq for vq in questions_for_videos(session, vids) if vq.fetch is not None and vq.video is not None]
    for vq in rows:
        vq.questions = _dedupe(vq.questions)
    links = G.links_of(session, {vq.video.channel_id for vq in rows})
    from ..models import DiscoveryHit, DiscoveryQuery
    found_in: dict[str, set[int]] = {}
    if rows:
        for vid, gid in session.execute(select(DiscoveryHit.youtube_video_id, DiscoveryQuery.group_id).join(
                DiscoveryQuery, DiscoveryHit.query_id == DiscoveryQuery.id).where(
                DiscoveryHit.youtube_video_id.in_([vq.youtube_video_id for vq in rows]))):
            if gid is not None:
                found_in.setdefault(vid, set()).add(gid)
    out = []
    for heading, g in G.scope_sections(session, group):
        by_channel: dict[int, list[VideoQuestions]] = {}
        for vq in rows:
            ls = links.get(vq.video.channel_id, [])
            gids = {l.group_id for l in ls} | found_in.get(vq.youtube_video_id, set())
            if (g is None and not gids) or (g is not None and g.id in gids):
                by_channel.setdefault(vq.video.channel_id, []).append(vq)
        chans = [(vq_list[0].video.channel, vq_list) for vq_list in by_channel.values()]
        chans.sort(key=lambda t: (t[0].title or "").lower())
        out.append(GroupAudience(heading, g, chans))
    return out


MIN_SHARED_WORDS = 2   # a question "shares words" with an upload when at least this many content words match

# Words that only make a sentence a question or a comment. They never show what a question is about.
_QUESTION_STOP_WORDS = ("""
about after again all also am any anyone anybody anything ask asking been before being but can cannot could
did do does doing done dont don else even ever every get gets getting give go going good got great had has
have having he help her here him his hey hi how if im into just know knows let like likes look looks lot lots
make many may maybe me more most much must need needs no not now ok okay one only other our out over please
pls really said say says see seems she should since so some someone something still such sure tell than thank
thanks that thats the their them then there these they thing things think thoughts tho though those too
try under up us use used using very want wants was way we well were what whats where whether while who whom
whose why would yes yet you youre yours thing things thought thoughts
""".split())


def _stop_set() -> frozenset:
    from .text_match import _stem
    return frozenset(w for x in _QUESTION_STOP_WORDS for w in (x, _stem(x)))


QUESTION_STOP = _stop_set()


def question_terms(text: str | None) -> list[str]:
    """The words of a question that say what it is about: Unicode words, letters split from digits
    ('AR15' -> 'ar', '15'), plural and -ing/-ed endings folded, question and filler words dropped."""
    from .text_match import terms
    return [t for t in terms(text) if t not in QUESTION_STOP and not t.endswith("'")]


def upload_terms(video: Video) -> list[str]:
    """Words of an owned upload that a question can share: its title and its own tags (YouTube's raw fields)."""
    import json
    from .text_match import terms
    tags = []
    try:
        tags = json.loads(video.tags) if video.tags else []
    except (TypeError, ValueError):
        tags = []
    return terms(" ".join([video.title or ""] + [str(t) for t in tags if isinstance(t, str)]))


def shared_words(q_terms: list[str], u_terms: list[str]) -> list[str]:
    """Question words that the upload also uses, the same word with another ending, or a one-letter typo of it."""
    from .text_match import near_word
    return [w for w in q_terms if any(near_word(w, u) for u in u_terms)]


def question_upload_matches(session: Session, group) -> dict | None:
    """For each stored question in `group`: up to 3 of the owner's stored uploads in the SAME group whose title or
    tags share at least MIN_SHARED_WORDS of the question's topic words (all of them when it has fewer), and at
    least one that is not a number. Words match across plural/-ing/-ed endings and one-letter typos; question and
    filler words ("does", "anyone", "think") are never counted. Uploads sharing more words come first.

    Values: a list of uploads, an empty list when no upload of the owner's in this group shares its words, or
    None when the question has no topic words to compare ("Why??", "anyone know?"), so it is never listed as
    unmatched. This is a word match only: an upload may answer the question in other words, and nothing here says
    the question is unanswered on YouTube. Returns None when there is no group or no owned upload is stored."""
    from . import groups as G
    if group is None:
        return None
    owned = [c.id for c in G.owned_channels(session, group)]
    if not owned:
        return None
    uploads = [(v, upload_terms(v)) for v in session.scalars(
        select(Video).where(Video.channel_id.in_(owned)).order_by(Video.published_at.desc()))]
    if not uploads:
        return None
    out = {}
    for sec in questions_by_group(session, group):
        if sec.group is None or sec.group.id != group.id:
            continue
        for _ch, vqs in sec.channels:
            for vq in vqs:
                for q in vq.questions:
                    words = question_terms(q.text)
                    if not any(not w.isdigit() for w in words):
                        out[q] = None
                        continue
                    need = min(MIN_SHARED_WORDS, len(words))
                    found = []
                    for pos, (v, ut) in enumerate(uploads):
                        hit = shared_words(words, ut)
                        if len(hit) >= need and any(not w.isdigit() for w in hit):
                            found.append((-len(hit), pos, v))
                    out[q] = [v for _n, _p, v in sorted(found, key=lambda t: (t[0], t[1]))[:3]]
    return out
