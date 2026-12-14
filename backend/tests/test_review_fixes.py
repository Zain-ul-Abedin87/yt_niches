"""Regression tests for the 2026-12-14 review: retention when the API fails, discovery that
stops part-way, query defaults, dashboard input handling, link safety, MCP lookups."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.collectors.quota import QuotaTracker
from backend.app.collectors.youtube_client import YouTubeClient
from backend.app.config import get_settings
from backend.app.main import create_app
from backend.app.models import (
    Channel, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, ResearchNote, Video,
)
from backend.app.services.channels import add_owned_channel
from backend.app.services.collection import collect_tracked_channels, enforce_retention
from backend.app.services.discovery import InvalidQuery, add_query, due_queries, run_discovery
from backend.app.services.research import ResearchError, add_note

OWN = "UC" + "o" * 22
A = "UC" + "a" * 22
B = "UC" + "b" * 22


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _age_everything(session, days=45):
    old = datetime.now(timezone.utc) - timedelta(days=days)
    for s in session.scalars(select(ChannelSnapshot)):
        s.collected_at = old
    for v in session.scalars(select(Video)):
        v.last_updated_at = old
    session.commit()


# ---- retention runs even when the API fails ------------------------------------
@pytest.mark.parametrize("failure", [(403, "forbidden"), (403, "quotaExceeded")])
def test_retention_runs_when_collection_fails(session, client, fake, failure):
    fake.add_channel(OWN, "mine")
    fake.add_video(OWN, "OOOOOOOOOO1", 10, _iso(2))
    add_owned_channel(session, client, "@mine")
    collect_tracked_channels(session, client)
    _age_everything(session)
    fake.fail_next = [failure] * 5
    r = collect_tracked_channels(session, client)
    assert r.status in ("failed", "partial")
    assert r.retention["snapshots_deleted"] >= 1 and r.retention["stale_videos_deleted"] == 1
    assert session.scalar(select(func.count()).select_from(Video)) == 0


def test_daily_without_api_key_still_applies_retention(session, client, fake):
    from backend.app.services.automation import run_daily
    fake.add_channel(OWN, "mine")
    add_owned_channel(session, client, "@mine")
    _age_everything(session)
    out = run_daily(session, None, get_settings())
    assert out["steps"]["retention"]["status"] == "succeeded"
    assert out["steps"]["retention"]["snapshots_deleted"] == 1
    assert "no YouTube API key" in out["steps"]["collect"]["error"]
    assert out["status"] == "failed"  # nothing reached YouTube: not "partial"
    assert out["steps"]["compact"] == {"status": "succeeded"}


def test_daily_with_dead_key_is_failed_not_partial(session, client, fake):
    from backend.app.services.automation import run_daily
    fake.add_channel(OWN, "mine")
    add_owned_channel(session, client, "@mine")
    add_query(session, "q1", schedule="daily")
    session.commit()
    fake.fail_next = [(400, "keyInvalid")] * 20
    out = run_daily(session, client, get_settings())
    assert out["status"] == "failed", out["steps"]


def test_cli_daily_without_key_exits_1_with_message(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path
    repo = Path(__file__).resolve().parents[2]
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{(tmp_path / 'x.db').as_posix()}", YTI_YOUTUBE_API_KEY="")
    for cmd, expect in ((["daily"], "Only the steps that need no API will run"),
                        (["collect"], "error: Set YTI_YOUTUBE_API_KEY"),
                        (["add-query", "   "], "error: Query is empty")):
        p = subprocess.run([sys.executable, "-m", "backend.app.cli", *cmd], cwd=repo, env=env,
                           capture_output=True, text=True, timeout=120)
        assert p.returncode == 1, (cmd, p.stdout, p.stderr)
        assert expect in p.stderr and "Traceback" not in p.stderr, (cmd, p.stderr)


# ---- discovery that stops part-way --------------------------------------------
def _two_queries(session, fake):
    fake.add_channel(A, "alpha")
    fake.add_channel(B, "bravo")
    fake.add_video(A, "AAAAAAAAAA1", 1, _iso(1))
    fake.add_video(B, "BBBBBBBBBB1", 1, _iso(1))
    fake.search_results["q one"] = ["AAAAAAAAAA1"]
    fake.search_results["q two"] = ["BBBBBBBBBB1"]
    q1, _ = add_query(session, "q one")
    q2, _ = add_query(session, "q two")
    session.commit()
    return q1, q2


def test_search_quota_stop_keeps_channels_from_queries_that_ran(session, fake):
    q1, q2 = _two_queries(session, fake)
    tight = YouTubeClient("k", QuotaTracker(daily_budget=1000, search_daily_budget=1),
                          http=httpx.Client(transport=httpx.MockTransport(fake.handler)), backoff_seconds=0)
    r = run_discovery(session, tight, query_ids=[q1.id, q2.id])
    assert r.status == "partial" and r.queries_run == ["q one"]
    assert session.scalar(select(Channel).where(Channel.youtube_channel_id == A)) is not None


def test_one_bad_query_does_not_stop_the_others(session, client, fake):
    q1, q2 = _two_queries(session, fake)
    fake.fail_next = [(400, "invalidRegionCode")]  # first search only
    r = run_discovery(session, client, query_ids=[q1.id, q2.id])
    assert r.status == "partial" and r.queries_run == ["q two"] and "q one" in r.errors[0]
    assert session.scalar(select(Channel).where(Channel.youtube_channel_id == B)) is not None


def test_due_queries_rotate_oldest_first(session):
    now = datetime.now(timezone.utc)
    qs = [add_query(session, f"q{i}", schedule="daily")[0] for i in range(3)]
    qs[0].last_run_at = now - timedelta(days=2)
    qs[1].last_run_at = now - timedelta(days=3)
    session.commit()
    assert [q.query_text for q in due_queries(session, now)] == ["q2", "q1", "q0"]


# ---- query values ---------------------------------------------------------------
def test_explicit_none_means_any_region_and_no_filter(session):
    q, _ = add_query(session, "nofilter", region_code=None, relevance_language=None, published_within_days=None)
    session.commit()
    session.expire_all()
    q = session.get(DiscoveryQuery, q.id)
    assert (q.region_code, q.relevance_language, q.published_within_days) == (None, None, None)
    again, created = add_query(session, "nofilter", region_code="", relevance_language="")
    assert not created and again.id == q.id


@pytest.mark.parametrize("kw", [{"region_code": "ZZZ"}, {"region_code": "1!"}, {"relevance_language": "english!"},
                                {"niche": "n" * 200}])
def test_bad_query_values_are_refused(session, kw):
    with pytest.raises(InvalidQuery):
        add_query(session, "x", **kw)


# ---- notes ----------------------------------------------------------------------
def test_note_source_must_be_web_url_and_subject_must_exist(session):
    with pytest.raises(ResearchError):
        add_note(session, "x", kind="fact", source_url="javascript:alert(1)")
    with pytest.raises(ResearchError):
        add_note(session, "x", subject_type="channel", subject_id=999999)
    n = add_note(session, "x", kind="fact", source_url="https://example.gov/a?b=1&c=2")
    assert n.source_url.startswith("https://")


def test_note_on_deleted_video_becomes_general(session, client, fake):
    fake.add_channel(OWN, "mine")
    fake.add_video(OWN, "OOOOOOOOOO1", 10, _iso(2))
    add_owned_channel(session, client, "@mine")
    collect_tracked_channels(session, client)
    v = session.scalar(select(Video))
    add_note(session, "my own thought", subject_type="video", subject_id=v.id)
    session.commit()
    _age_everything(session)
    enforce_retention(session, 30)
    session.commit()
    n = session.scalar(select(ResearchNote))
    assert n.body == "my own thought" and (n.subject_type, n.subject_id) == ("general", None)


# ---- dashboard ------------------------------------------------------------------
@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


@pytest.mark.parametrize("back", ["https://evil.example/x", "//evil.example", "/\\evil.example", "javascript:alert(1)"])
def test_back_field_cannot_redirect_off_site(tc, back):
    r = tc.post("/ui/notes", data={"body": "n", "back": back}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/?msg=")


def test_bad_number_in_form_gets_plain_message(tc):
    r = tc.post("/ui/queries", data={"query_text": "x", "published_within_days": "abc"}, follow_redirects=False)
    assert "whole%20number" in r.headers["location"] and "invalid%20literal" not in r.headers["location"]


def test_blank_required_field_redirects_with_message(tc):
    r = tc.post("/ui/notes", data={"back": "/saved"}, headers={"referer": "http://testserver/saved"},
                follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/saved?msg=Please%20fill%20in")


def test_run_missing_query_says_not_found(tc):
    r = tc.post("/ui/queries/999999/run", follow_redirects=False)
    assert "not%20found" in r.headers["location"]


def test_toggle_only_switches_owned_channels(tc, session, client, fake):
    from backend.app.services.discovery import run_discovery as rd
    fake.add_channel(A, "alpha")
    fake.add_video(A, "AAAAAAAAAA1", 1, _iso(1))
    fake.search_results["q"] = ["AAAAAAAAAA1"]
    q, _ = add_query(session, "q")
    session.commit()
    rd(session, client, query_ids=[q.id])
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == A))
    tc.post(f"/ui/channels/{ch.id}/toggle")
    session.expire_all()
    assert session.get(Channel, ch.id).is_enabled is False


def test_review_buttons_follow_status(tc, session, client, fake):
    fake.add_channel(A, "alpha")
    fake.add_video(A, "AAAAAAAAAA1", 1, _iso(1))
    fake.search_results["q"] = ["AAAAAAAAAA1"]
    q, _ = add_query(session, "q")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == A))
    tc.post(f"/ui/channels/{ch.id}/review", data={"action": "track"})
    page = tc.get(f"/channels/{ch.id}").text
    assert "Stop tracking" in page and ">Track (collect" not in page
    tc.post(f"/ui/channels/{ch.id}/review", data={"action": "ignore"})
    page = tc.get("/emerging?status=ignored").text
    assert "Restore (stop ignoring)" in page


def test_report_titles_cannot_inject_links(session, client, fake):
    from backend.app.services.reports import build_report
    from backend.app.ui import render_markdown
    fake.add_channel(A, "alpha")
    fake.add_video(A, "AAAAAAAAAA1", 1, _iso(1))
    fake.videos["AAAAAAAAAA1"]["snippet"]["title"] = "Vid [x](https://evil.example) | cell"
    fake.search_results["q"] = ["AAAAAAAAAA1"]
    q, _ = add_query(session, "q")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    r = build_report(session, "emerging_discovery")
    html_out = str(render_markdown(r.body_markdown))
    assert "evil.example\"" not in html_out and "https://www.youtube.com/watch?v=AAAAAAAAAA1" in html_out


def test_saved_page_does_not_link_non_web_source(tc, session):
    session.add(ResearchNote(subject_type="general", kind="fact", body="b", source_url="javascript:alert(1)"))
    session.commit()
    page = tc.get("/saved").text
    assert 'href="javascript:' not in page


def test_retention_setting_cannot_exceed_30(monkeypatch):
    from pydantic import ValidationError
    from backend.app.config import Settings
    with pytest.raises(ValidationError):
        Settings(snapshot_retention_days=90)


def test_mcp_channel_lookup_has_no_wildcards(session, client, fake):
    from backend.app.mcp_server import _find_channel
    fake.add_channel(OWN, "mine")
    add_owned_channel(session, client, "@mine")
    with pytest.raises(ValueError):
        _find_channel(session, "%")
    assert _find_channel(session, "@MINE").youtube_channel_id == OWN


def test_channel_missing_from_api_skips_its_uploads(session, client, fake):
    fake.add_channel(OWN, "mine")
    add_owned_channel(session, client, "@mine")
    del fake.channels[OWN]
    fake.calls.clear()
    r = collect_tracked_channels(session, client)
    assert r.status == "partial" and "not returned by the YouTube API" in r.errors[0]
    assert not [c for c in fake.calls if c[0] == "playlistItems"]


def test_import_converts_offset_timestamps_to_utc():
    from backend.app.services.user_data import _parse_ts
    assert _parse_ts("2026-12-14T10:00:00+05:00", "x") == datetime(2026, 12, 14, 5, 0, tzinfo=timezone.utc)


def test_second_daily_run_same_day_does_not_duplicate_reports(session, client, fake):
    from backend.app.models import Report
    from backend.app.services.automation import run_daily
    fake.add_channel(OWN, "mine")
    add_owned_channel(session, client, "@mine")
    run_daily(session, client, get_settings(), weekly_report=True)
    out = run_daily(session, client, get_settings(), weekly_report=True)
    assert out["steps"]["report:daily_research"]["note"].startswith("already built today")
    assert session.scalar(select(func.count()).select_from(Report).where(Report.report_type == "quota")) == 1


def test_weekly_report_day_uses_local_offset(session, client, fake, monkeypatch):
    from backend.app.services.automation import run_daily
    monkeypatch.setenv("YTI_LOCAL_UTC_OFFSET_HOURS", "5")
    monkeypatch.setenv("YTI_WEEKLY_REPORT_WEEKDAY", "0")
    get_settings.cache_clear()
    try:
        # Sunday 20:00 UTC is Monday 01:00 in Pakistan.
        out = run_daily(session, None, get_settings(), now=datetime(2026, 12, 13, 20, 0, tzinfo=timezone.utc))
    finally:
        get_settings.cache_clear()
    assert {r["type"] for r in out["reports"]} >= {"weekly_competitor", "quota"}


def test_retention_on_a_database_file_with_loaded_rows(tmp_path):
    """SQLite returns stored timestamps without a time zone. With snapshots loaded in the
    session, the bulk deletes used to fail comparing them to an aware cutoff."""
    from datetime import timedelta

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from backend.app.db import Base
    from backend.app.models import Channel, ChannelSnapshot, utcnow
    from backend.app.services.collection import enforce_retention
    eng = create_engine(f"sqlite:///{(tmp_path / 'r.db').as_posix()}")
    Base.metadata.create_all(eng)
    S = sessionmaker(bind=eng, expire_on_commit=False)
    with S() as s:
        ch = Channel(youtube_channel_id="UC" + "z" * 22, title="t", is_owned=True, last_scanned_at=utcnow())
        ch.snapshots.append(ChannelSnapshot(collected_at=utcnow() - timedelta(days=40), subscriber_count=1))
        ch.snapshots.append(ChannelSnapshot(collected_at=utcnow(), subscriber_count=2))
        s.add(ch)
        s.commit()
    with S() as s:
        loaded = s.scalars(select(Channel)).one()
        assert len(loaded.snapshots) == 2  # rows from the file are now in the session
        out = enforce_retention(s, 30)
        s.commit()
        assert out["snapshots_deleted"] == 1
    eng.dispose()


# ---- daily run record, lock and same-day retries ------------------------------
def test_daily_run_is_recorded_locked_and_retried_only_when_needed(session, client, fake):
    from datetime import timedelta

    from backend.app.models import ResearchJob
    from backend.app.services.automation import MAX_RUNS_PER_DAY, daily_status, run_daily
    from backend.app.services.collection import JobAlreadyRunning
    settings = get_settings()
    needed, why = daily_status(session, settings)
    assert needed and why == "no run yet today"
    # a run with no key is "failed": recorded with its errors, and a retry is still wanted
    out = run_daily(session, None, settings)
    job = session.get(ResearchJob, out["job_id"])
    assert job.job_type == "daily" and job.status == "failed" and "no YouTube API key" in job.error_summary
    needed, why = daily_status(session, settings)
    assert needed and "trying again" in why
    # a run in progress blocks a second one and says so
    job.status, job.finished_at = "running", None
    session.commit()
    assert daily_status(session, settings)[0] is False
    with pytest.raises(JobAlreadyRunning):
        run_daily(session, None, settings)
    # ...unless it has been "running" for 6 hours (PC slept, process killed): then it's marked failed
    job.started_at = job.started_at - timedelta(hours=7)
    session.commit()
    fake.add_channel(OWN, "mine")
    add_owned_channel(session, client, "@mine")
    out = run_daily(session, client, settings)
    session.refresh(job)
    assert job.status == "failed" and "interrupted" in job.error_summary
    assert out["status"] == "succeeded", out["steps"]
    assert session.get(ResearchJob, out["job_id"]).status == "succeeded"
    # a success today means later triggers do nothing
    needed, why = daily_status(session, settings)
    assert not needed and "succeeded" in why
    # failures only: capped at MAX_RUNS_PER_DAY a day
    session.query(ResearchJob).filter(ResearchJob.job_type == "daily").delete()
    session.commit()
    for _ in range(MAX_RUNS_PER_DAY):
        run_daily(session, None, settings)
    needed, why = daily_status(session, settings)
    assert not needed and "not trying again until tomorrow" in why
    # yesterday's runs don't count today
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    assert daily_status(session, settings, now=tomorrow)[0] is True


def test_cli_daily_check_exit_codes(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path
    repo = Path(__file__).resolve().parents[2]
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{(tmp_path / 'x.db').as_posix()}", YTI_YOUTUBE_API_KEY="")
    run = lambda *a: subprocess.run([sys.executable, "-m", "backend.app.cli", "daily", *a], cwd=repo, env=env,
                                    capture_output=True, text=True, timeout=120)
    p = run("--check")
    assert p.returncode == 0 and "daily run needed: no run yet today" in p.stdout, (p.stdout, p.stderr)
    p = run("--if-needed")
    assert p.returncode == 1 and '"job_id"' in p.stdout  # no key: retention and reports only, "failed"
    p = run("--check")
    assert p.returncode == 0 and "trying again" in p.stdout
