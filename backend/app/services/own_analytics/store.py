"""Database side of own-channel analytics: authorization records, the 30-day re-verification rule,
and reading stored data back (raw values, NULL = not available).

YouTube API Services Developer Policies III.E.4.b
(https://developers.google.com/youtube/terms/developer-policies):
  Authorized Data from the YouTube Analytics and Reporting APIs (and statistics) may be stored as
  long as needed for the purpose the user consented to, but "the Client must still ensure every 30
  days that it is still authorized by the user to access that data" (and, per the clause's example,
  that a video whose data is stored has not been deleted).
How this app does it:
  - every fetch and every `own-analytics verify` re-checks the grant with Google (token refresh +
    channels.list?mine=true must return the same channel) and, for stored video IDs, that the videos
    still exist (videos.list); rows of videos that are gone are deleted;
  - purge_unverified() runs with the daily 30-day retention (and on backups when they are cleaned):
    when a channel's last successful verification is older than 30 days, or its authorization was
    revoked, lost or never recorded, ALL its stored analytics are deleted. It needs no network, so it
    also holds while the feature flag is off;
  - when Google says the grant is gone (revoked, expired) or answers for another channel, the token
    file and the data are deleted at once (III.D.2.c asks for deletion within 7 days of revocation).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ...models import OwnAnalyticsRow, OwnAnalyticsRun, OwnChannelAuthorization

REVERIFY_DAYS = 30  # III.E.4.b
METRIC_COLUMNS = {  # Analytics API metric name -> column
    "views": "views", "estimatedMinutesWatched": "estimated_minutes_watched",
    "averageViewDuration": "average_view_duration", "averageViewPercentage": "average_view_percentage",
    "subscribersGained": "subscribers_gained", "subscribersLost": "subscribers_lost",
    "audienceWatchRatio": "audience_watch_ratio", "relativeRetentionPerformance": "relative_retention_performance",
    # YouTube Reporting API, report channel_reach_basic_a1 (column names as in Google's CSV)
    "video_thumbnail_impressions": "video_thumbnail_impressions",
    "video_thumbnail_impressions_ctr": "video_thumbnail_impressions_ctr",
}
VIDEO_REPORTS = ("top_videos", "retention", "reach")  # reports whose dim_value is a video ID
NOT_AVAILABLE = "not available"


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def get_auth(session: Session, channel_id: str) -> OwnChannelAuthorization | None:
    return session.scalar(select(OwnChannelAuthorization).where(
        OwnChannelAuthorization.youtube_channel_id == channel_id))


def upsert_auth(session: Session, channel_id: str, **fields) -> OwnChannelAuthorization:
    a = get_auth(session, channel_id)
    if a is None:
        a = OwnChannelAuthorization(youtube_channel_id=channel_id, status=fields.pop("status", "authorized"))
        session.add(a)
    for k, v in fields.items():
        setattr(a, k, v)
    session.flush()
    return a


def delete_channel_data(session: Session, channel_id: str) -> int:
    """All stored analytics of one channel (rows first: SQLite may run without foreign keys)."""
    n = session.execute(delete(OwnAnalyticsRow).where(OwnAnalyticsRow.youtube_channel_id == channel_id)
                        .execution_options(synchronize_session="fetch")).rowcount or 0
    session.execute(delete(OwnAnalyticsRun).where(OwnAnalyticsRun.youtube_channel_id == channel_id)
                    .execution_options(synchronize_session="fetch"))
    return n


def verification_due(auth: OwnChannelAuthorization | None, now: datetime | None = None) -> datetime | None:
    """The time by which the authorization must be verified again (None = no valid verification)."""
    if auth is None or auth.status != "authorized" or auth.last_verified_at is None:
        return None
    return _aware(auth.last_verified_at) + timedelta(days=REVERIFY_DAYS)


def purge_unverified(session: Session, now: datetime | None = None) -> dict[str, int]:
    """III.E.4.b, offline: delete every channel's analytics that isn't covered by a successful
    authorization check in the last 30 days. Safe to run any time; no network."""
    now = now or datetime.now(timezone.utc)
    channels = set(session.scalars(select(OwnAnalyticsRun.youtube_channel_id).distinct()))
    channels |= set(session.scalars(select(OwnAnalyticsRow.youtube_channel_id).distinct()))
    purged_channels = rows = 0
    for cid in sorted(channels):
        due = verification_due(get_auth(session, cid), now)
        if due is None or due <= now:
            rows += delete_channel_data(session, cid)
            purged_channels += 1
    return {"own_analytics_channels_purged": purged_channels, "own_analytics_rows_deleted": rows}


def delete_rows_for_videos(session: Session, channel_id: str, video_ids: list[str]) -> int:
    if not video_ids:
        return 0
    return session.execute(delete(OwnAnalyticsRow).where(
        OwnAnalyticsRow.youtube_channel_id == channel_id,
        OwnAnalyticsRow.report.in_(VIDEO_REPORTS),
        OwnAnalyticsRow.dim_value.in_(video_ids)).execution_options(synchronize_session="fetch")).rowcount or 0


def stored_video_ids(session: Session, channel_id: str) -> list[str]:
    return sorted(session.scalars(select(OwnAnalyticsRow.dim_value).where(
        OwnAnalyticsRow.youtube_channel_id == channel_id,
        OwnAnalyticsRow.report.in_(VIDEO_REPORTS),
        OwnAnalyticsRow.dim_value.is_not(None)).distinct()))


# ---- read-back ---------------------------------------------------------------------------------
def latest_run(session: Session, channel_id: str) -> OwnAnalyticsRun | None:
    return session.scalars(select(OwnAnalyticsRun).where(
        OwnAnalyticsRun.youtube_channel_id == channel_id,
        OwnAnalyticsRun.status.in_(("succeeded", "partial"))).order_by(OwnAnalyticsRun.id.desc())).first()


def show(value: float | None) -> str:
    """Display a raw value: NULL is 'not available', never 0."""
    if value is None:
        return NOT_AVAILABLE
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def _row_dict(r: OwnAnalyticsRow, metrics: list[str]) -> dict:
    d = {"dimension": r.dim_value}
    if r.dim2_value is not None:
        d["date" if r.report == "reach" else "elapsed_ratio"] = r.dim2_value
    for api_name in metrics:
        d[api_name] = getattr(r, METRIC_COLUMNS[api_name])  # None stays None ("not available")
    return d


def run_data(session: Session, run: OwnAnalyticsRun, *, max_rows: int = 200) -> dict:
    reports = json.loads(run.reports_json or "{}")
    out = {}
    for name, meta in reports.items():
        metrics = [m for m in meta.get("metrics", []) if m in METRIC_COLUMNS]
        rows = session.scalars(select(OwnAnalyticsRow).where(
            OwnAnalyticsRow.run_id == run.id, OwnAnalyticsRow.report == name)
            .order_by(OwnAnalyticsRow.id).limit(max_rows)).all()
        out[name] = {**meta, "rows": [_row_dict(r, metrics) for r in rows]}
    return out


def channel_summary(session: Session, channel_id: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    a = get_auth(session, channel_id)
    run = latest_run(session, channel_id)
    due = verification_due(a, now)
    return {
        "channel_id": channel_id,
        "authorization": None if a is None else {
            "status": a.status, "authorized_at": a.authorized_at, "last_verified_at": a.last_verified_at,
            "reverify_by": due, "token_protection": a.token_protection, "last_error": a.last_error},
        "run": run,
        "rows_stored": session.scalar(select(func.count(OwnAnalyticsRow.id)).where(
            OwnAnalyticsRow.youtube_channel_id == channel_id)) or 0,
    }
