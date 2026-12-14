"""Emerging channel discovery: user queries only, dedup, evidence, no growth claims."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend.app.models import Alert, Channel, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, Video
from backend.app.services.discovery import (
    InvalidQuery, add_query, due_queries, evidence_statement, list_emerging, refresh_observed_channels,
    run_discovery,
)

A = "UC" + "a" * 22
B = "UC" + "b" * 22


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _setup(fake):
    fake.add_channel(A, "newgunchannel")
    fake.add_channel(B, "prepperbob")
    fake.add_video(A, "AAAAAAAAAA1", 120, _iso(3))
    fake.add_video(A, "AAAAAAAAAA2", 80, _iso(9))
    fake.add_video(B, "BBBBBBBBBB1", 5000, _iso(2))
    fake.search_results["lever action rifle"] = ["AAAAAAAAAA1", "BBBBBBBBBB1", "AAAAAAAAAA2"]


def test_query_validation_and_dedup(session):
    with pytest.raises(InvalidQuery):
        add_query(session, "   ")
    with pytest.raises(InvalidQuery):
        add_query(session, "x", schedule="hourly")
    q1, c1 = add_query(session, "  lever  action rifle ", niche="firearms")
    q2, c2 = add_query(session, "lever action rifle", niche="firearms")
    assert c1 and not c2 and q1.id == q2.id and q1.query_text == "lever action rifle"
    assert q1.created_by == "user" and q1.niche.name == "firearms"


def test_discovery_records_new_channels_hits_and_alerts(session, client, fake):
    _setup(fake)
    q, _ = add_query(session, "lever action rifle", niche="firearms", schedule="daily")
    session.commit()
    r = run_discovery(session, client, query_ids=[q.id])
    assert r.status == "succeeded", r.errors
    assert r.hits_recorded == 3 and sorted(r.new_channel_ids) == sorted([A, B])
    chans = session.scalars(select(Channel)).all()
    assert len(chans) == 2
    for c in chans:
        assert c.tracking_status == "discovered" and c.classification == "unclassified"  # never auto-competitor
        assert not c.is_owned and not c.is_enabled and c.niche_label == "firearms"
        assert 'search.list q="lever action rifle"' in c.discovery_source and "regionCode=US" in c.discovery_source
        assert len(c.snapshots) == 1
    hits = session.scalars(select(DiscoveryHit).order_by(DiscoveryHit.result_position)).all()
    assert [h.result_position for h in hits] == [1, 2, 3] and hits[0].youtube_video_id == "AAAAAAAAAA1"
    assert session.scalar(select(func.count()).select_from(Video)) == 3
    alerts = session.scalars(select(Alert)).all()
    assert len(alerts) == 2 and all(a.delivered_via == "in_app" for a in alerts)
    assert all("Historical evidence is not yet sufficient to confirm growth" in a.message for a in alerts)
    assert "in your firearms niche" in alerts[0].message
    # search params sent to the API
    sp = [c[1] for c in fake.calls if c[0] == "search"][0]
    assert sp["type"] == "video" and sp["regionCode"] == "US" and sp["relevanceLanguage"] == "en"
    assert "publishedAfter" in sp


def test_rerun_same_day_spends_no_search_quota_and_dedups(session, client, fake):
    _setup(fake)
    q, _ = add_query(session, "lever action rifle", schedule="daily")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    n_search = sum(1 for c in fake.calls if c[0] == "search")
    r2 = run_discovery(session, client, query_ids=[q.id])
    assert sum(1 for c in fake.calls if c[0] == "search") == n_search  # skipped, no quota spent
    assert r2.queries_skipped and not r2.new_channel_ids
    r3 = run_discovery(session, client, query_ids=[q.id], force=True)
    assert r3.new_channel_ids == []  # same channels: deduplicated
    assert session.scalar(select(func.count()).select_from(Channel)) == 2
    assert session.scalar(select(func.count()).select_from(ChannelSnapshot)) == 2  # no same-day duplicate


def test_ignored_channel_is_not_refreshed_or_alerted(session, client, fake):
    _setup(fake)
    q, _ = add_query(session, "lever action rifle")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    a = session.scalar(select(Channel).where(Channel.youtube_channel_id == A))
    a.tracking_status = "ignored"
    session.commit()
    session.execute(ChannelSnapshot.__table__.delete())
    session.commit()
    session.expire_all()
    run_discovery(session, client, query_ids=[q.id], force=True)
    fetched = [c[1]["id"] for c in fake.calls if c[0] == "channels" and "id" in c[1]]
    assert A not in fetched[-1].split(",")
    assert all(e.channel.youtube_channel_id != A for e in list_emerging(session))


def test_due_queries_respects_schedule(session):
    now = datetime.now(timezone.utc)
    d, _ = add_query(session, "daily one", schedule="daily")
    w, _ = add_query(session, "weekly one", schedule="weekly")
    m, _ = add_query(session, "manual one", schedule="manual")
    assert {q.id for q in due_queries(session, now)} == {d.id, w.id}
    d.last_run_at = now - timedelta(hours=21)
    w.last_run_at = now - timedelta(days=2)
    assert {q.id for q in due_queries(session, now)} == {d.id}


def test_scheduled_run_without_ids_runs_only_due(session, client, fake):
    _setup(fake)
    add_query(session, "lever action rifle", schedule="daily")
    add_query(session, "manual only", schedule="manual")
    session.commit()
    r = run_discovery(session, client)
    assert r.queries_run == ["lever action rifle"]


def test_evidence_statement_never_claims_growth(session, client, fake):
    _setup(fake)
    q, _ = add_query(session, "lever action rifle")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == A))
    one = evidence_statement(ch, list(ch.snapshots))
    assert "not yet sufficient to confirm growth" in one
    ch.snapshots.append(ChannelSnapshot(collected_at=datetime.now(timezone.utc) - timedelta(days=1),
                                        subscriber_count=10, view_count=1, video_count=1))
    two = evidence_statement(ch, list(ch.snapshots))
    assert "multiple dated public observations" in two
    for text in (one, two):
        assert "%" not in text and "growing" not in text.lower() and not any(ch.isdigit() for ch in text)


def test_list_emerging_user_date_filters(session, client, fake):
    _setup(fake)
    fake.channels[B]["snippet"]["publishedAt"] = "2026-06-01T00:00:00Z"
    q, _ = add_query(session, "lever action rifle", niche="firearms")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    ids = lambda **kw: {e.channel.youtube_channel_id for e in list_emerging(session, **kw)}
    assert ids() == {A, B}
    assert ids(created_on_or_after=date(2026, 1, 1)) == {B}
    assert ids(niche="survival") == set()
    future = date.today() + timedelta(days=5)
    assert ids(uploaded_on_or_after=future) == set()
    view = list_emerging(session)[0]
    assert view.hits and view.videos and view.latest is not None


def test_refresh_observed_adds_one_snapshot_per_day(session, client, fake):
    _setup(fake)
    q, _ = add_query(session, "lever action rifle")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    assert refresh_observed_channels(session, client) == 0  # observed today already
    later = datetime.now(timezone.utc) + timedelta(days=1)
    assert refresh_observed_channels(session, client, now=later) == 2


def test_quota_stop_is_partial_not_crash(session, fake):
    import httpx
    from backend.app.collectors.quota import QuotaTracker
    from backend.app.collectors.youtube_client import YouTubeClient
    _setup(fake)
    tight = YouTubeClient("k", QuotaTracker(daily_budget=1000, search_daily_budget=0),
                          http=httpx.Client(transport=httpx.MockTransport(fake.handler)))
    q, _ = add_query(session, "lever action rifle")
    session.commit()
    r = run_discovery(session, tight, query_ids=[q.id])
    assert r.status == "partial" and "Quota stop" in r.errors[0]
    assert session.scalar(select(func.count()).select_from(DiscoveryHit)) == 0
