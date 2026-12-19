"""Daily public-data collection for tracked channels (Phase 1).

Cost per run, with N enabled channels and K recent uploads each:
  channels.list      ceil(N/50) units
  playlistItems.list N * ceil(K/50) units
  videos.list        ceil(N*K/50) units
With 10 channels and K=50 that is about 21 units. No search.list is used.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..collectors.quota import QuotaBudgetExceeded, QuotaExhaustedByGoogle
from ..collectors.youtube_client import YouTubeApiError, YouTubeClient
from ..models import (
    Alert, Channel, ChannelSnapshot, DiscoveryHit, Report, ResearchJob, ResearchNote, Video, VideoSnapshot,
    utcnow,
)
from .channels import MIN_SNAPSHOT_INTERVAL, apply_channel_resource, snapshot_from_resource
from .parsing import best_thumbnail, parse_dt, parse_duration, parse_int

log = logging.getLogger(__name__)

# Re-running the job within this window refreshes metadata but does not add
# a duplicate snapshot.
STALE_JOB_AFTER = timedelta(hours=6)


class JobAlreadyRunning(RuntimeError):
    pass


@dataclass
class CollectionResult:
    job_id: int
    status: str
    channels_scanned: int = 0
    videos_seen: int = 0
    new_videos: int = 0
    video_snapshots_added: int = 0
    snapshots_purged: int = 0
    retention: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _start_job(session: Session, job_type: str) -> ResearchJob:
    now = utcnow()
    running = session.scalars(
        select(ResearchJob).where(ResearchJob.job_type == job_type, ResearchJob.status == "running")
    ).all()
    for job in running:
        started = job.started_at if job.started_at.tzinfo else job.started_at.replace(tzinfo=now.tzinfo)
        if now - started < STALE_JOB_AFTER:
            raise JobAlreadyRunning(f"{job_type} job #{job.id} is already running (started {started}).")
        job.status = "failed"
        job.finished_at = now
        job.error_summary = "Marked failed: process died or was interrupted."
    job = ResearchJob(job_type=job_type, status="running", started_at=now)
    session.add(job)
    session.commit()
    return job


def _latest_snapshot_time(session: Session, model, fk_col, fk_value):
    return session.scalar(
        select(model.collected_at).where(fk_col == fk_value).order_by(model.collected_at.desc()).limit(1)
    )


def _is_recent(ts, now) -> bool:
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=now.tzinfo)
    return now - ts < MIN_SNAPSHOT_INTERVAL


def upsert_video(session: Session, channel: Channel, item: dict, now) -> tuple[Video, bool]:
    vid = item["id"]
    video = session.scalar(select(Video).where(Video.youtube_video_id == vid))
    created = video is None
    if video is None:
        video = Video(youtube_video_id=vid, channel_id=channel.id, title="", first_seen_at=now)
        session.add(video)
    sn = item.get("snippet") or {}
    cd = item.get("contentDetails") or {}
    video.title = sn.get("title") or video.title
    video.description = sn.get("description")
    video.published_at = parse_dt(sn.get("publishedAt"))
    video.duration_seconds = parse_duration(cd.get("duration"))
    # is_short_guess is no longer written: guessing a video's format from its
    # duration is inferring content type (Developer Policies III.E.4.h; see
    # docs/POLICY_COMPLIANCE.md). The column and old values stay until the owner decides.
    tags = sn.get("tags")
    video.tags = json.dumps(tags) if tags else None
    video.category_id = sn.get("categoryId")
    video.default_language = sn.get("defaultLanguage")
    video.default_audio_language = sn.get("defaultAudioLanguage")
    video.live_broadcast_content = sn.get("liveBroadcastContent")
    video.thumbnail_url = best_thumbnail(sn) or video.thumbnail_url
    video.last_updated_at = now
    session.flush()
    return video, created


# synchronize_session="fetch": SQLite hands back stored timestamps without a time zone, so
# SQLAlchemy's default in-Python matching of loaded objects against an aware cutoff fails
# ("can't compare offset-naive and offset-aware datetimes") once the session holds rows
# read from a database file. "fetch" matches in SQL instead.
def purge_old_snapshots(session: Session, retention_days: int) -> int:
    cutoff = utcnow() - timedelta(days=retention_days)
    n1 = session.execute(delete(VideoSnapshot).where(VideoSnapshot.collected_at < cutoff).execution_options(synchronize_session="fetch")).rowcount or 0
    n2 = session.execute(delete(ChannelSnapshot).where(ChannelSnapshot.collected_at < cutoff).execution_options(synchronize_session="fetch")).rowcount or 0
    return n1 + n2


STALE_TITLE = "(not refreshed in 30 days: details removed per YouTube API policy)"


def enforce_retention(session: Session, retention_days: int) -> dict[str, int]:
    """Developer Policies III.E.4.d: non-authorized API data must be deleted or
    refreshed within 30 days. Applies to metadata (titles, descriptions), not
    only statistics. User-entered fields (labels, markets, source URL) are kept.
    """
    cutoff = utcnow() - timedelta(days=retention_days)
    out = {"snapshots_deleted": purge_old_snapshots(session, retention_days)}
    stale_video_ids = list(session.scalars(select(Video.id).where(Video.last_updated_at < cutoff)))
    # A user's note on a deleted video must not attach itself to a later video that SQLite
    # gives the same id: keep the note, but make it a general one.
    out["stale_videos_deleted"] = 0
    for i in range(0, len(stale_video_ids), 500):  # stay well under SQLite's bound-parameter limit
        chunk = stale_video_ids[i:i + 500]
        session.execute(update(ResearchNote).where(
            ResearchNote.subject_type == "video", ResearchNote.subject_id.in_(chunk))
            .values(subject_type="general", subject_id=None))
        out["stale_videos_deleted"] += session.execute(delete(Video).where(Video.id.in_(chunk))).rowcount or 0
    stale_channels = session.scalars(select(Channel).where(
        ((Channel.last_scanned_at < cutoff) | (Channel.last_scanned_at.is_(None) & (Channel.added_at < cutoff)))
        & (Channel.title != STALE_TITLE))).all()
    for ch in stale_channels:
        ch.title = STALE_TITLE
        ch.description = None
        ch.handle = None
        ch.thumbnail_url = None
        ch.country = None
        ch.default_language = None
        ch.channel_created_at = None
    out["stale_channels_scrubbed"] = len(stale_channels)
    # Search hits, alerts and report bodies quote API titles/IDs: same 30-day rule.
    out["discovery_hits_deleted"] = session.execute(
        delete(DiscoveryHit).where(DiscoveryHit.observed_at < cutoff).execution_options(synchronize_session="fetch")).rowcount or 0
    out["alerts_deleted"] = session.execute(delete(Alert).where(Alert.created_at < cutoff).execution_options(synchronize_session="fetch")).rowcount or 0
    # Daily idea picks quote reference video titles in their payload (Phase 4): same 30-day rule.
    from ..models import DailyIdeaPick
    out["daily_idea_picks_deleted"] = session.execute(
        delete(DailyIdeaPick).where(DailyIdeaPick.created_at < cutoff).execution_options(synchronize_session="fetch")).rowcount or 0
    out["reports_deleted"] = session.execute(
        delete(Report).where(Report.created_at < cutoff, Report.contains_api_data.is_(True)).execution_options(synchronize_session="fetch")).rowcount or 0
    # Audience questions are comment text: same 30-day rule (imported here to avoid a cycle).
    from .audience import purge_old_comments
    out["audience_questions_deleted"] = purge_old_comments(session, retention_days)
    # Featured-channel lists are API data too (channelSections.list): same rule.
    from .discovery import purge_old_featured
    out["featured_checks_deleted"] = purge_old_featured(session, retention_days)
    # Job records can quote channel titles in error messages.
    out["old_jobs_deleted"] = session.execute(
        delete(ResearchJob).where(ResearchJob.started_at < cutoff, ResearchJob.status != "running").execution_options(synchronize_session="fetch")).rowcount or 0
    # Saved research briefs are the owner's records and stay, but the collection times attached to their cited
    # evidence are API-derived: after the window only ID, section and public link are kept (audit 16 Dec 2026).
    from .research_workflow import expire_saved_brief_evidence
    out["saved_brief_evidence_expired"] = expire_saved_brief_evidence(session, retention_days)
    # --- own analytics --- Authorized Data: Developer Policies III.E.4.b (re-verify every 30 days)
    from .own_analytics.store import purge_unverified
    out.update(purge_unverified(session))
    return out


def collect_tracked_channels(
    session: Session,
    client: YouTubeClient,
    *,
    recent_uploads: int = 50,
    retention_days: int = 30,
    channel_ids: list[int] | None = None,
) -> CollectionResult:
    """channel_ids: collect only these (they must be enabled: owned or tracked). Default: all enabled."""
    job = _start_job(session, "collect_tracked_channels")
    result = CollectionResult(job_id=job.id, status="running")
    now = utcnow()
    try:
        stmt = select(Channel).where(Channel.is_enabled.is_(True))
        if channel_ids is not None:
            stmt = stmt.where(Channel.id.in_(channel_ids))
        channels = session.scalars(stmt).all()
        by_yt_id = {c.youtube_channel_id: c for c in channels}

        # 1) Refresh channel metadata + statistics in one batched call per 50.
        returned: set[str] = set()
        for item in client.channels_by_ids(list(by_yt_id)):
            returned.add(item["id"])
            ch = by_yt_id[item["id"]]
            apply_channel_resource(ch, item)
            if not _is_recent(_latest_snapshot_time(session, ChannelSnapshot, ChannelSnapshot.channel_id, ch.id), now):
                ch.snapshots.append(snapshot_from_resource(item))
            ch.last_scanned_at = now
        session.commit()

        # 2) Per channel: recent upload IDs, then batched video details.
        for ch in channels:
            if ch.youtube_channel_id not in returned:
                # Deleted, terminated or made private: don't spend quota on its old uploads playlist.
                result.errors.append(f"{ch.title}: not returned by the YouTube API (deleted, terminated or "
                                     f"private?); its uploads were not requested")
                continue
            if not ch.uploads_playlist_id:
                result.errors.append(f"{ch.title}: no uploads playlist")
                continue
            try:
                ids = client.playlist_video_ids(ch.uploads_playlist_id, recent_uploads)
                for item in client.videos_by_ids(ids):
                    video, created = upsert_video(session, ch, item, now)
                    result.videos_seen += 1
                    result.new_videos += int(created)
                    if not _is_recent(_latest_snapshot_time(session, VideoSnapshot, VideoSnapshot.video_id, video.id), now):
                        st = item.get("statistics") or {}
                        session.add(VideoSnapshot(
                            video_id=video.id, collected_at=now,
                            view_count=parse_int(st.get("viewCount")),
                            like_count=parse_int(st.get("likeCount")),
                            comment_count=parse_int(st.get("commentCount")),
                        ))
                        result.video_snapshots_added += 1
                session.commit()
                result.channels_scanned += 1
            except YouTubeApiError as exc:
                session.rollback()
                result.errors.append(f"{ch.title}: {exc}")
                log.warning("channel collection failed", extra={"data": {"channel": ch.youtube_channel_id, "err": str(exc)}})

        result.status = "partial" if result.errors else "succeeded"
    except (QuotaBudgetExceeded, QuotaExhaustedByGoogle) as exc:
        session.rollback()
        result.status = "partial"
        result.errors.append(f"Quota stop: {exc}")
    except Exception as exc:
        session.rollback()
        result.status = "failed"
        result.errors.append(repr(exc))
        log.exception("collection failed")
    finally:
        # The 30-day rule must hold even when the API work stopped early (quota, bad key,
        # network), so it runs here, on its own, after any rollback above.
        try:
            result.retention = enforce_retention(session, retention_days)
            result.snapshots_purged = result.retention["snapshots_deleted"]
            session.commit()
        except Exception as exc:
            session.rollback()
            result.status = "failed"
            result.errors.append(f"30-day retention failed: {exc!r}")
            log.exception("retention failed")
        job = session.get(ResearchJob, result.job_id)
        assert job is not None
        job.status = result.status
        job.finished_at = utcnow()
        job.items_processed = result.videos_seen
        job.error_summary = "\n".join(result.errors) or None
        job.detail_json = json.dumps({k: v for k, v in result.__dict__.items() if k != "errors"})
        session.commit()
    return result
