"""Thumbnail impressions and CTR from the YouTube Reporting API (channel_reach_basic_a1), behind
YTI_OWN_ANALYTICS_ENABLED. Fully mocked; no real network call is made."""
from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from backend.app.models import OwnAnalyticsRow
from backend.app.services.own_analytics import OwnAnalyticsDisabled
from backend.app.services.own_analytics import service as OS
from backend.app.services.own_analytics import store as S
from backend.app.services.own_analytics.token_store import TokenStore  # noqa: F401
from backend.tests.token_helpers import protected_test_store
from backend.tests.test_own_analytics import NOW, SPZ, FakeGoogle, _authorize
from backend.tests.test_own_analytics import settings  # noqa: F401  (fixture)

CSV_OLD = ("date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n"
           f"20261214,{SPZ},VIDaaaaaaa1,100,0.01\n")
CSV_NEW = ("date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n"
           f"20261214,{SPZ},VIDaaaaaaa1,1200,0.045\n"
           f"20261214,{SPZ},VIDaaaaaaa2,0,\n"                 # empty CTR stays NULL, 0 stays 0
           f"20261214,UCsomeoneelse000000000000,VIDzzz,9,0.5\n"  # never store another channel's row
           f"20250101,{SPZ},VIDold,5,0.1\n")                    # outside the window


class ReachGoogle(FakeGoogle):
    def __init__(self):
        super().__init__()
        self.jobs: list[dict] = []
        self.reports: list[dict] = []
        self.files: dict[str, str] = {}
        self.created = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "youtubereporting.googleapis.com":
            assert req.headers["Authorization"].startswith("Bearer ")
            self.calls.append((req.url.host + req.url.path, dict(req.url.params)))
            p = req.url.path
            if p == "/v1/jobs" and req.method == "GET":
                return httpx.Response(200, json={"jobs": self.jobs})
            if p == "/v1/jobs" and req.method == "POST":
                body = json.loads(req.content)
                assert body["reportTypeId"] == "channel_reach_basic_a1"
                self.created += 1
                job = {"id": f"job-{self.created}", "reportTypeId": body["reportTypeId"], "name": body["name"],
                       "createTime": "2026-12-16T12:00:00Z"}
                self.jobs.append(job)
                return httpx.Response(200, json=job)
            if p.startswith("/v1/jobs/") and p.endswith("/reports"):
                assert "startTimeAtOrAfter" in req.url.params
                return httpx.Response(200, json={"reports": self.reports})
            if p.startswith("/v1/jobs/") and req.method == "DELETE":
                self.jobs = [j for j in self.jobs if j["id"] != p.rsplit("/", 1)[1]]
                return httpx.Response(200, json={})
            if p.startswith("/v1/media/"):
                return httpx.Response(200, text=self.files[p])
            return httpx.Response(404, json={"error": {"message": "unexpected " + p}})
        return super().handler(req)


@pytest.fixture
def g():
    return ReachGoogle()


@pytest.fixture
def deps(g, settings):  # noqa: F811
    return OS.Deps(httpx.Client(transport=httpx.MockTransport(g.handler)),
                   protected_test_store(settings.own_analytics_token_dir))


def _report(start, created, path):
    return {"id": path, "startTime": start, "endTime": start, "createTime": created,
            "downloadUrl": "https://youtubereporting.googleapis.com" + path}


def test_no_job_keeps_impressions_unavailable_and_makes_no_reporting_call(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    run = OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    meta = json.loads(run.reports_json)
    assert meta["impressions_and_ctr"]["status"] == "unavailable"
    assert "reach-setup" in meta["impressions_and_ctr"]["reason"]
    assert not any(h.startswith("youtubereporting") for h, _ in g.calls)


def test_reach_setup_preview_creates_nothing_then_apply_creates_one_job(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    r = OS.reach_setup(session, settings, SPZ, deps, now=NOW)
    assert r["job_id"] is None and g.created == 0 and S.get_auth(session, SPZ).reach_job_id is None
    r = OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)
    assert r["created"] and g.created == 1 and S.get_auth(session, SPZ).reach_job_id == "job-1"
    r = OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)  # reused, never duplicated
    assert not r["created"] and g.created == 1


def test_job_without_reports_is_pending_not_zero(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)
    run = OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    meta = json.loads(run.reports_json)
    assert meta["impressions_and_ctr"]["status"] == "unavailable" and "48 hours" in meta["impressions_and_ctr"]["reason"]
    assert run.status == "succeeded"
    assert session.scalar(select(OwnAnalyticsRow).where(OwnAnalyticsRow.report == "reach")) is None


def test_reach_rows_raw_backfill_wins_other_channels_dropped(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)
    g.reports = [_report("2026-12-14T08:00:00Z", "2026-12-15T01:00:00Z", "/v1/media/old"),
                 _report("2026-12-14T08:00:00Z", "2026-12-16T01:00:00Z", "/v1/media/new")]  # backfill
    g.files = {"/v1/media/old": CSV_OLD, "/v1/media/new": CSV_NEW}
    run = OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    data = S.run_data(session, run)
    rows = data["reach"]["rows"]
    assert data["reach"]["status"] == "ok" and run.status == "succeeded"
    assert rows == [
        {"dimension": "VIDaaaaaaa1", "date": "2026-12-14", "video_thumbnail_impressions": 1200.0,
         "video_thumbnail_impressions_ctr": 0.045},
        {"dimension": "VIDaaaaaaa2", "date": "2026-12-14", "video_thumbnail_impressions": 0.0,
         "video_thumbnail_impressions_ctr": None},
    ]
    assert S.show(rows[1]["video_thumbnail_impressions_ctr"]) == "not available"
    assert "impressions_and_ctr" not in data
    assert not any(p.endswith("/old") for h, p in [(h, h) for h, _ in g.calls])  # old report never downloaded


def test_reach_rows_of_deleted_videos_are_removed_on_verify(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)
    g.reports = [_report("2026-12-14T08:00:00Z", "2026-12-16T01:00:00Z", "/v1/media/new")]
    g.files = {"/v1/media/new": CSV_NEW}
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    g.existing_videos = {"VIDaaaaaaa2"}
    OS.verify_channel(session, settings, SPZ, deps, now=NOW)
    left = session.scalars(select(OwnAnalyticsRow.dim_value).where(OwnAnalyticsRow.report == "reach")).all()
    assert set(left) == {"VIDaaaaaaa2"}


def test_reach_remove_deletes_job_and_rows(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)
    g.reports = [_report("2026-12-14T08:00:00Z", "2026-12-16T01:00:00Z", "/v1/media/new")]
    g.files = {"/v1/media/new": CSV_NEW}
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    r = OS.reach_remove(session, settings, SPZ, deps)
    assert r["job_deleted"] == "job-1" and r["rows_deleted"] == 2 and g.jobs == []
    assert S.get_auth(session, SPZ).reach_job_id is None


def test_reach_setup_refused_while_flag_off(session, deps):
    from backend.app.config import Settings
    with pytest.raises(OwnAnalyticsDisabled):
        OS.reach_setup(session, Settings(own_analytics_enabled=False), SPZ, deps)


def test_reach_download_failure_is_failed_not_zero(session, settings, deps, g):  # noqa: F811
    _authorize(session, settings, deps)
    OS.reach_setup(session, settings, SPZ, deps, apply=True, now=NOW)
    g.reports = [_report("2026-12-14T08:00:00Z", "2026-12-16T01:00:00Z", "/v1/media/missing")]
    run = OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    meta = json.loads(run.reports_json)
    assert meta["reach"]["status"] == "failed" and run.status == "partial"
    assert session.scalar(select(OwnAnalyticsRow).where(OwnAnalyticsRow.report == "reach")) is None
