from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend.app.collectors.quota import QuotaBudgetExceeded, QuotaTracker
from backend.app.models import ChannelSnapshot, ResearchJob, Video, VideoSnapshot
from backend.app.services.channels import ChannelNotFound, add_owned_channel
from backend.app.services.collection import JobAlreadyRunning, collect_tracked_channels

CID = "UC" + "b" * 22


def _iso(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_add_channel_by_handle_and_video_url(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    fake.add_video(CID, "AAAAAAAAAAA", 100, _iso(30))
    ch, created = add_owned_channel(session, client, "https://www.youtube.com/@SpaceDocs", niche_label="space")
    assert created and ch.youtube_channel_id == CID and ch.is_owned
    assert ch.channel_created_at.year == 2024 and ch.country == "US"
    assert ch.snapshots[-1].subscriber_count == 1230
    # same channel via a video URL -> no duplicate
    ch2, created2 = add_owned_channel(session, client, "https://youtu.be/AAAAAAAAAAA")
    assert not created2 and ch2.id == ch.id and ch2.niche_label == "space"


def test_hidden_subscribers_stored_as_null(session, client, fake):
    fake.add_channel(CID, "quiet", hidden=True)
    ch, _ = add_owned_channel(session, client, "@quiet")
    snap = ch.snapshots[-1]
    assert snap.subscriber_count is None and snap.subscriber_count_hidden


def test_unknown_custom_url_gives_actionable_error(session, client, fake):
    with pytest.raises(ChannelNotFound, match="@handle"):
        add_owned_channel(session, client, "https://www.youtube.com/c/Nobody")


def test_collection_is_incremental_and_deduplicated(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    for i in range(60):
        fake.add_video(CID, f"V{i:010d}", 1000 + i, _iso(60 - i), duration="PT45S" if i % 10 == 0 else "PT9M")
    add_owned_channel(session, client, "@spacedocs")
    session.commit()

    r1 = collect_tracked_channels(session, client, recent_uploads=55)
    assert r1.status == "succeeded" and r1.new_videos == 55 and r1.video_snapshots_added == 55
    # 2 playlist pages + 2 video batches + 1 channels batch (+1 from add)
    resources = [c[0] for c in fake.calls]
    assert resources.count("playlistItems") == 2 and resources.count("videos") == 2

    r2 = collect_tracked_channels(session, client, recent_uploads=55)
    assert r2.new_videos == 0 and r2.video_snapshots_added == 0  # same-day rerun: no duplicate snapshots
    assert session.scalar(select(func.count()).select_from(VideoSnapshot)) == 55
    assert session.scalar(select(func.count()).select_from(ChannelSnapshot)) == 1
    shorts = session.scalars(select(Video).where(Video.is_short_guess.is_(True))).all()
    assert len(shorts) == 5  # videos 10,20,30,40,50 among the 55 newest


def test_quota_budget_stops_job_as_partial(session, fake):
    import httpx
    from backend.app.collectors.youtube_client import YouTubeClient
    fake.add_channel(CID, "spacedocs")
    fake.add_video(CID, "AAAAAAAAAAA", 5, _iso(3))
    tight = YouTubeClient("k", QuotaTracker(daily_budget=2), http=httpx.Client(transport=httpx.MockTransport(fake.handler)))
    add_owned_channel(session, tight, "@spacedocs")  # 1 unit
    session.commit()
    r = collect_tracked_channels(session, tight)  # channels.list = unit 2, playlist would be 3
    assert r.status == "partial" and any("Quota" in e for e in r.errors)
    with pytest.raises(QuotaBudgetExceeded):
        tight.channels_by_ids([CID])


def test_google_quota_exceeded_is_recorded_and_stops(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    add_owned_channel(session, client, "@spacedocs")
    session.commit()
    fake.fail_next = [(403, "quotaExceeded")]
    r = collect_tracked_channels(session, client)
    assert r.status == "partial"
    assert session.get(ResearchJob, r.job_id).status == "partial"


def test_concurrent_job_refused_and_stale_job_recovered(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    add_owned_channel(session, client, "@spacedocs")
    session.add(ResearchJob(job_type="collect_tracked_channels", status="running"))
    session.commit()
    with pytest.raises(JobAlreadyRunning):
        collect_tracked_channels(session, client)
    stale = session.scalars(select(ResearchJob)).one()
    stale.started_at = datetime.now(timezone.utc) - timedelta(hours=7)
    session.commit()
    r = collect_tracked_channels(session, client)
    assert r.status == "succeeded"
    assert session.get(ResearchJob, stale.id).status == "failed"


def test_transient_500_is_retried(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    fake.fail_next = [(500, "backendError")]
    ch, _ = add_owned_channel(session, client, "@spacedocs")
    assert ch.youtube_channel_id == CID


def test_retention_purges_old_snapshots(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    ch, _ = add_owned_channel(session, client, "@spacedocs")
    ch.snapshots[0].collected_at = datetime.now(timezone.utc) - timedelta(days=31)
    session.commit()
    r = collect_tracked_channels(session, client, retention_days=30)
    assert r.snapshots_purged == 1


def test_readding_channel_same_day_adds_no_snapshot(session, client, fake):
    fake.add_channel(CID, "spacedocs")
    ch, _ = add_owned_channel(session, client, "@spacedocs")
    add_owned_channel(session, client, f"https://www.youtube.com/channel/{CID}")
    assert len(ch.snapshots) == 1


def test_retention_removes_stale_api_metadata_not_user_fields(session, client, fake):
    from backend.app.services.collection import STALE_TITLE, enforce_retention
    fake.add_channel(CID, "spacedocs")
    fake.add_video(CID, "OLDVIDEO001", 10, _iso(90))
    ch, _ = add_owned_channel(session, client, "@spacedocs", niche_label="survival")
    session.commit()
    collect_tracked_channels(session, client)
    old = datetime.now(timezone.utc) - timedelta(days=31)
    session.scalars(select(Video)).one().last_updated_at = old
    ch.last_scanned_at = old
    session.add(ResearchJob(job_type="x", status="failed", started_at=old, error_summary=f"{ch.title}: boom"))
    session.commit()
    out = enforce_retention(session, 30)
    session.commit()
    assert out["stale_videos_deleted"] == 1 and out["stale_channels_scrubbed"] == 1 and out["old_jobs_deleted"] == 1
    assert ch.title == STALE_TITLE and ch.description is None and ch.handle is None
    assert ch.niche_label == "survival" and ch.youtube_channel_id == CID  # user-entered config kept
    assert enforce_retention(session, 30)["stale_channels_scrubbed"] == 0  # idempotent
