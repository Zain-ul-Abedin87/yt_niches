"""Own-channel YouTube Analytics (private, OAuth, behind YTI_OWN_ANALYTICS_ENABLED). Fully mocked:
every Google endpoint is an httpx.MockTransport; no real network call is made."""
from __future__ import annotations

import asyncio
import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import REPO_ROOT, Settings, get_settings
from backend.app.models import Base, OwnAnalyticsRow, OwnAnalyticsRun, OwnChannelAuthorization
from backend.app.services.own_analytics import OwnAnalyticsDisabled, OwnAnalyticsError
from backend.app.services.own_analytics import oauth as O
from backend.app.services.own_analytics import service as OS
from backend.app.services.own_analytics import store as S
from backend.app.services.own_analytics.channels import owned_channels, resolve_owned
from backend.app.services.own_analytics.token_store import TokenStore
from backend.tests.token_helpers import protected_test_store
from backend.tests.subprocess_utf8 import run_utf8

SPZ = "UC3mTsRpmU2NX3nlN2x1ojSA"   # Survival Pulse Zone
TSL = "UCjEnj2fYaflPDtcA5ZY-Rew"   # The Survival Legacy
FT = "UCz_Myes574ihap2wmMDd45Q"    # FuturesTech
SECRET_NUMBER = 987654321          # a value only the private tables hold
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


class FakeGoogle:
    """Token, revoke, channels.list?mine, videos.list and Analytics reports."""

    def __init__(self):
        self.mine = SPZ
        self.scope = f"{O.SCOPE_ANALYTICS} {O.SCOPE_YOUTUBE}"
        self.refresh_error: str | None = None
        self.calls: list[tuple[str, dict]] = []
        self.existing_videos: set[str] | None = None  # None: every video exists
        self.fail_reports: set[str] = set()
        self.n = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()} if req.method == "POST" else {}
        params = dict(req.url.params)
        self.calls.append((req.url.host + req.url.path, form or params))
        if url.startswith(O.TOKEN_ENDPOINT):
            self.n += 1
            if form["grant_type"] == "authorization_code":
                return httpx.Response(200, json={"access_token": "AT-1", "refresh_token": "RT-1", "expires_in": 3599,
                                                 "scope": self.scope, "token_type": "Bearer"})
            if self.refresh_error:
                return httpx.Response(400, json={"error": self.refresh_error, "error_description": "Token has been expired or revoked."})
            return httpx.Response(200, json={"access_token": f"AT-R{self.n}", "expires_in": 3599, "scope": self.scope})
        if url.startswith(O.REVOKE_ENDPOINT):
            return httpx.Response(200, json={})
        if url.startswith(O.CHANNELS_ENDPOINT):
            assert params.get("mine") == "true"
            return httpx.Response(200, json={"items": [{"id": self.mine}] if self.mine else []})
        if url.startswith(OS.VIDEOS_ENDPOINT):
            ids = params["id"].split(",")
            keep = ids if self.existing_videos is None else [i for i in ids if i in self.existing_videos]
            return httpx.Response(200, json={"items": [{"id": i} for i in keep]})
        if url.startswith(OS.REPORTS_ENDPOINT):
            assert params["ids"] == "channel==MINE"
            assert "monetary" not in json.dumps(params).lower() and "Revenue" not in params["metrics"]
            return self.report(params)
        return httpx.Response(404, json={"error": {"message": "unexpected " + url}})

    def report(self, p):
        dim = p["dimensions"]
        if dim in self.fail_reports:
            return httpx.Response(400, json={"error": {"message": f"bad request for {dim}"}})
        metrics = p["metrics"].split(",")
        heads = [{"name": dim, "columnType": "DIMENSION"}] + [{"name": m, "columnType": "METRIC"} for m in metrics]
        if dim == "day":
            # averageViewPercentage deliberately missing from the response: must be NULL, not 0
            heads = [h for h in heads if h["name"] != "averageViewPercentage"]
            rows = [["2026-12-14", SECRET_NUMBER, 0, 31.5, 2, 0], ["2026-12-15", 0, 0, 0, 0, 1]]
        elif dim == "video":
            rows = [["VIDaaaaaaa1", 500, 40, 120, 55.2, 3, 0], ["VIDaaaaaaa2", 300, 20, 90, 40.0, 0, 1]]
        elif dim == "insightTrafficSourceType":
            rows = [["YT_SEARCH", 400, 30], ["SUBSCRIBER", 0, 0]]
        elif dim == "insightTrafficSourceDetail":
            assert p["filters"] == "insightTrafficSourceType==YT_SEARCH" and p["maxResults"] == "25"
            rows = [["how to build a shelter", 120, 9]]
        elif dim == "country":
            rows = [["US", 700, 50, 100, 50.0, 3, 1]]
        elif dim == "elapsedVideoTimeRatio":
            rows = [[0.01, 1.2, None], [0.02, 0.9, 0.5]]  # relativeRetentionPerformance null from Google
        else:
            rows = []
        return httpx.Response(200, json={"kind": "youtubeAnalytics#resultTable", "columnHeaders": heads, "rows": rows})


@pytest.fixture
def g():
    return FakeGoogle()


@pytest.fixture
def settings(tmp_path):
    cs = tmp_path / "client_secret.json"
    cs.write_text(json.dumps({"installed": {"client_id": "cid.apps.googleusercontent.com", "client_secret": "csec"}}))
    return Settings(own_analytics_enabled=True, own_analytics_client_secrets=str(cs),
                    own_analytics_token_dir=str(tmp_path / "oauth"), own_analytics_retention_videos=2)


@pytest.fixture
def deps(g, settings):
    return OS.Deps(httpx.Client(transport=httpx.MockTransport(g.handler)), protected_test_store(settings.own_analytics_token_dir))


def loopback(code="CODE", state_override=None, error=None):
    def run(build):
        uri = "http://127.0.0.1:5555"
        state = parse_qs(urlparse(build(uri)).query)["state"][0]
        return O.LoopbackResult(None if error else code, state_override or state, error), uri
    return run


def _authorize(session, settings, deps, channel=SPZ):
    return OS.authorize_channel(session, settings, channel, deps, loopback=loopback(), show=lambda *_: None, now=NOW)


def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call while the feature flag is off")
    monkeypatch.setattr(httpx.Client, "send", boom)
    monkeypatch.setattr(httpx.AsyncClient, "send", boom)


# ---- owned channels ------------------------------------------------------------------------------
def test_owned_channels_come_from_config_and_futurestech_is_owned():
    ids = {c.channel_id: c for c in owned_channels()}
    assert set(ids) == {SPZ, TSL, FT}
    assert ids[FT].niche == "technology" and ids[SPZ].niche == ids[TSL].niche == "firearms-survival"
    assert resolve_owned("futurestech").channel_id == FT
    assert resolve_owned("@SurvivalPulseZone").channel_id == SPZ
    with pytest.raises(LookupError):
        resolve_owned("UC" + "x" * 22)  # a competitor can't be authorized as yours


# ---- flag off ------------------------------------------------------------------------------------
def test_flag_off_services_refuse_without_network(session, settings, deps, monkeypatch):
    off = settings.model_copy(update={"own_analytics_enabled": False})
    _no_network(monkeypatch)
    for fn in (lambda: OS.authorize_channel(session, off, SPZ, deps, loopback=loopback()),
               lambda: OS.fetch_channel(session, off, SPZ, deps),
               lambda: OS.verify_channel(session, off, SPZ, deps),
               lambda: OS.access_token(session, off, SPZ, deps)):
        with pytest.raises(OwnAnalyticsDisabled):
            fn()


def test_flag_off_cli_page_and_mcp(monkeypatch, tmp_path, capsys):
    from backend.app import cli
    monkeypatch.setenv("YTI_OWN_ANALYTICS_ENABLED", "false")
    monkeypatch.setenv("YTI_OWN_ANALYTICS_TOKEN_DIR", str(tmp_path / "oauth"))
    get_settings.cache_clear()
    _no_network(monkeypatch)
    try:
        assert cli.main(["own-analytics", "status"]) == 0
        out = capsys.readouterr().out
        assert "disabled" in out and "YTI_OWN_ANALYTICS_ENABLED=true" in out and "futurestech" in out
        for cmd in (["authorize", "--channel", "futurestech"], ["fetch"], ["verify"]):
            assert cli.main(["own-analytics", *cmd]) == 2
            assert "disabled" in capsys.readouterr().err
        # revoke still works offline: deletes the local token, no call to Google
        protected_test_store(tmp_path / "oauth").save(FT, {"access_token": "x", "refresh_token": "y"})
        assert cli.main(["own-analytics", "revoke", "--channel", "futurestech"]) == 0
        out = capsys.readouterr().out
        assert "local token deleted" in out and "no call to Google" in out
        assert not (tmp_path / "oauth" / f"{FT}.json").exists()

        from backend.app.main import create_app
        page = TestClient(create_app(run_migrations=False)).get("/my-channels/private")
        assert page.status_code == 200 and "disabled" in page.text and "PRIVATE" in page.text

        from mcp import Client

        from backend.app.mcp_server import TOOL_NAMES, server

        async def call():
            async with Client(server) as c:
                return await c.call_tool("get_own_channel_analytics", {"channel": "futurestech"})
        res = asyncio.run(call())
        assert res.is_error and "disabled" in str(res.content)
        assert "get_own_channel_analytics" in TOOL_NAMES
    finally:
        get_settings.cache_clear()


# ---- authorization -------------------------------------------------------------------------------
def test_authorize_stores_token_outside_db_after_identity_check(session, settings, deps, g, tmp_path):
    r = _authorize(session, settings, deps)
    assert r["channel_id"] == SPZ
    f = tmp_path / "oauth" / f"{SPZ}.json"
    assert f.exists() and json.loads(f.read_text())["protection"] == "dpapi"
    assert "RT-1" not in f.read_text()  # stored protected, never as plain text
    assert deps.store.load(SPZ)["refresh_token"] == "RT-1"
    if os.name != "nt":
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
    a = S.get_auth(session, SPZ)
    assert a.status == "authorized" and a.last_verified_at is not None
    # the token is not in any database column
    for tbl in (OwnChannelAuthorization, OwnAnalyticsRun, OwnAnalyticsRow):
        for row in session.scalars(select(tbl)):
            assert "RT-1" not in json.dumps({c: str(getattr(row, c)) for c in tbl.__table__.columns.keys()})
    # the consent request asked for read-only scopes only, with PKCE and offline access
    auth_q = parse_qs(urlparse(O.build_auth_url(O.ClientConfig("c", None), "http://127.0.0.1:1", "s", "ch")).query)
    assert set(auth_q["scope"][0].split()) == set(O.SCOPES) and auth_q["code_challenge_method"] == ["S256"]
    assert auth_q["access_type"] == ["offline"]
    token_call = next(p for h, p in g.calls if h.endswith("/token"))
    assert token_call["code_verifier"] and token_call["redirect_uri"] == "http://127.0.0.1:5555"


def test_identity_mismatch_is_rejected_and_grant_revoked(session, settings, deps, g, tmp_path):
    g.mine = TSL  # the user picked the other survival channel on Google's chooser
    with pytest.raises(O.IdentityMismatch) as exc:
        _authorize(session, settings, deps, channel=SPZ)
    assert "Brand Account" in str(exc.value)
    assert not (tmp_path / "oauth" / f"{SPZ}.json").exists()
    assert S.get_auth(session, SPZ) is None
    assert any(h.endswith("/revoke") and p["token"] == "RT-1" for h, p in g.calls)
    g.mine = None  # an account without a YouTube channel
    with pytest.raises(O.IdentityMismatch):
        _authorize(session, settings, deps, channel=SPZ)


def test_futurestech_is_authorized_independently(session, settings, deps, g, tmp_path):
    _authorize(session, settings, deps, channel=SPZ)
    g.mine = FT  # a different Google account / brand channel
    _authorize(session, settings, deps, channel="futurestech")
    assert {p.name for p in (tmp_path / "oauth").glob("UC*.json")} == {f"{SPZ}.json", f"{FT}.json"}
    assert {a.youtube_channel_id for a in session.scalars(select(OwnChannelAuthorization))} == {SPZ, FT}


def test_missing_scope_state_mismatch_and_denied_store_nothing(session, settings, deps, g, tmp_path):
    g.scope = O.SCOPE_YOUTUBE  # analytics box unticked on Google's granular consent screen
    with pytest.raises(OwnAnalyticsError, match="read-only permissions"):
        _authorize(session, settings, deps)
    with pytest.raises(OwnAnalyticsError, match="state"):
        OS.authorize_channel(session, settings, SPZ, deps, loopback=loopback(state_override="evil"), show=lambda *_: None)
    with pytest.raises(OwnAnalyticsError, match="access_denied"):
        OS.authorize_channel(session, settings, SPZ, deps, loopback=loopback(error="access_denied"), show=lambda *_: None)
    assert not list((tmp_path / "oauth").glob("UC*.json")) if (tmp_path / "oauth").exists() else True


def test_client_file_must_be_desktop_type(session, settings, deps, tmp_path):
    p = tmp_path / "client_secret.json"
    p.write_text(json.dumps({"web": {"client_id": "x"}}))
    with pytest.raises(OwnAnalyticsError, match="Desktop app"):
        _authorize(session, settings, deps)
    p.unlink()
    with pytest.raises(OwnAnalyticsError, match="not found"):
        _authorize(session, settings, deps)


# ---- refresh / loss / revoke ---------------------------------------------------------------------
def test_token_refresh_keeps_refresh_token(session, settings, deps, g):
    _authorize(session, settings, deps)
    later = NOW + timedelta(hours=2)  # access token expired
    tok = OS.access_token(session, settings, SPZ, deps, now=later)
    assert tok.startswith("AT-R")
    stored = deps.store.load(SPZ)
    assert stored["refresh_token"] == "RT-1" and stored["access_token"] == tok
    refresh = [p for h, p in g.calls if h.endswith("/token") and p.get("grant_type") == "refresh_token"]
    assert refresh and refresh[0]["refresh_token"] == "RT-1"
    # not expired: no new refresh
    n = len(g.calls)
    OS.access_token(session, settings, SPZ, deps, now=later + timedelta(minutes=1))
    assert len(g.calls) == n


def test_invalid_grant_deletes_token_and_data(session, settings, deps, g):
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    assert session.scalar(select(OwnAnalyticsRow.id))
    g.refresh_error = "invalid_grant"
    with pytest.raises(O.AuthorizationLost, match="7 days"):
        OS.verify_channel(session, settings, SPZ, deps, now=NOW + timedelta(days=8))
    assert not deps.store.exists(SPZ)
    assert S.get_auth(session, SPZ).status == "lost"
    assert session.scalar(select(OwnAnalyticsRow.id)) is None and session.scalar(select(OwnAnalyticsRun.id)) is None


def test_revoke_calls_google_and_deletes_everything(session, settings, deps, g):
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    msgs = OS.revoke_channel(session, settings, SPZ, deps)
    assert "revoked at Google" in msgs and "local token deleted" in msgs
    assert any(h.endswith("/revoke") and p["token"] == "RT-1" for h, p in g.calls)
    assert not deps.store.exists(SPZ)
    assert S.get_auth(session, SPZ).status == "revoked"
    assert session.scalar(select(OwnAnalyticsRow.id)) is None


# ---- fetch: NULL vs zero, unavailable metrics, partial runs ---------------------------------------
def test_fetch_stores_raw_values_null_is_not_zero(session, settings, deps, g):
    _authorize(session, settings, deps)
    run = OS.fetch_channel(session, settings, SPZ, deps, days=28, now=NOW)
    assert run.status == "succeeded"
    assert (run.start_date.isoformat(), run.end_date.isoformat()) == ("2026-11-18", "2026-12-15")
    data = S.run_data(session, run)
    day1, day2 = data["channel_daily"]["rows"]
    assert day1["views"] == SECRET_NUMBER and day1["estimatedMinutesWatched"] == 0
    assert day1["averageViewPercentage"] is None           # not returned -> NULL
    assert S.show(day1["averageViewPercentage"]) == "not available"
    assert S.show(day1["estimatedMinutesWatched"]) == "0"  # Google's 0 stays 0
    assert day2["views"] == 0 and day2["subscribersLost"] == 1
    assert [r["dimension"] for r in data["top_videos"]["rows"]] == ["VIDaaaaaaa1", "VIDaaaaaaa2"]
    assert data["search_terms"]["rows"][0]["dimension"] == "how to build a shelter"
    assert data["traffic_sources"]["rows"][1] == {"dimension": "SUBSCRIBER", "views": 0, "estimatedMinutesWatched": 0}
    assert data["geography"]["rows"][0]["dimension"] == "US"
    ret = data["retention"]["rows"]
    assert {r["dimension"] for r in ret} == {"VIDaaaaaaa1", "VIDaaaaaaa2"}  # top 2 (retention_videos=2)
    assert ret[0]["elapsed_ratio"] == "0.01" and ret[0]["relativeRetentionPerformance"] is None
    assert data["impressions_and_ctr"]["status"] == "unavailable"
    assert "Reporting API" in data["impressions_and_ctr"]["reason"]
    assert session.scalar(select(OwnAnalyticsRow).where(OwnAnalyticsRow.report == "impressions_and_ctr")) is None


def test_failed_report_gives_partial_run(session, settings, deps, g):
    _authorize(session, settings, deps)
    g.fail_reports = {"country"}
    run = OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    meta = json.loads(run.reports_json)
    assert run.status == "partial" and meta["geography"]["status"] == "failed"
    assert "bad request" in meta["geography"]["errors"][0]
    assert meta["channel_daily"]["status"] == "ok"


def test_fetch_rechecks_identity_first(session, settings, deps, g):
    _authorize(session, settings, deps)
    g.mine = TSL  # the grant now answers for another channel
    with pytest.raises(O.IdentityMismatch):
        OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    assert S.get_auth(session, SPZ).status == "mismatch" and not deps.store.exists(SPZ)
    assert not any(h.endswith("/v2/reports") for h, _ in g.calls)


# ---- separation from public data -----------------------------------------------------------------
def test_private_tables_are_separate_from_public_data(session, settings, deps, g, client, fake, monkeypatch):
    from backend.app.services.channels import add_owned_channel
    from backend.app.services.reports import build_report
    from backend.app.services.user_data import export_user_data

    fake.add_channel(SPZ, "survivalpulsezone")
    add_owned_channel(session, client, "@survivalpulsezone", niche_label="firearms-survival")
    session.commit()
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    secret = str(SECRET_NUMBER)
    # no foreign key ties the private tables to public channel/video tables
    for t in ("own_channel_authorizations", "own_analytics_runs", "own_analytics_rows"):
        refs = {fk.column.table.name for fk in Base.metadata.tables[t].foreign_keys}
        assert refs <= {"own_analytics_runs"}
    for rtype in ("daily_research", "weekly_competitor", "emerging_discovery"):
        assert secret not in build_report(session, rtype).body_markdown
    exp = json.dumps(export_user_data(session), default=str)
    assert secret not in exp and "own_analytics" not in exp
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = TestClient(create_app_off())
    for path in ("/api/channels", "/", "/my-channels", "/competitors", "/compare", "/reports"):
        r = tc.get(path)
        assert r.status_code == 200 and secret not in r.text and "987,654,321" not in r.text, path


def create_app_off():
    from backend.app.main import create_app
    return create_app(run_migrations=False)


def test_private_page_and_mcp_when_enabled(session, settings, deps, g, monkeypatch, tmp_path):
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    monkeypatch.setenv("YTI_OWN_ANALYTICS_ENABLED", "true")
    monkeypatch.setenv("YTI_OWN_ANALYTICS_TOKEN_DIR", settings.own_analytics_token_dir)
    get_settings.cache_clear()
    _no_network(monkeypatch)  # page and MCP read stored data only
    try:
        page = TestClient(create_app_off()).get("/my-channels/private")
        assert page.status_code == 200
        assert "987,654,321" in page.text and "not available" in page.text and "PRIVATE" in page.text
        assert "Not authorized" in page.text  # the other two channels

        from mcp import Client

        from backend.app.mcp_server import server

        async def call(ch):
            async with Client(server) as c:
                return await c.call_tool("get_own_channel_analytics", {"channel": ch})
        res = asyncio.run(call("survivalpulsezone"))
        assert not res.is_error, res.content
        sc = res.structured_content
        body = sc.get("result", sc) if isinstance(sc, dict) else json.loads(res.content[0].text)
        assert body["private"] is True and body["label"].startswith("PRIVATE")
        daily = body["reports"]["channel_daily"]["rows"][0]
        assert daily["views"] == SECRET_NUMBER and daily["averageViewPercentage"] is None
        bad = asyncio.run(call("UC" + "x" * 22))
        assert bad.is_error
    finally:
        get_settings.cache_clear()


# ---- III.E.4.b retention --------------------------------------------------------------------------
def test_retention_deletes_data_not_reverified_within_30_days(session, settings, deps, g):
    from backend.app.services.collection import enforce_retention
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    assert S.purge_unverified(session, NOW + timedelta(days=29))["own_analytics_rows_deleted"] == 0
    assert session.scalar(select(OwnAnalyticsRow.id))
    out = enforce_retention(session, 30)  # the daily 30-day step (real clock: verification is in the past)
    assert "own_analytics_rows_deleted" in out
    S.get_auth(session, SPZ).last_verified_at = datetime.now(timezone.utc) - timedelta(days=31)
    session.flush()
    out = enforce_retention(session, 30)
    assert out["own_analytics_channels_purged"] == 1 and out["own_analytics_rows_deleted"] > 0
    assert session.scalar(select(OwnAnalyticsRow.id)) is None and session.scalar(select(OwnAnalyticsRun.id)) is None


def test_retention_deletes_data_without_valid_authorization(session):
    run = OwnAnalyticsRun(youtube_channel_id=FT, start_date=NOW.date(), end_date=NOW.date(), status="succeeded")
    session.add(run)
    session.flush()
    session.add(OwnAnalyticsRow(run_id=run.id, youtube_channel_id=FT, report="channel_daily", views=5))
    session.flush()
    assert S.purge_unverified(session, NOW)["own_analytics_rows_deleted"] == 1  # no authorization record at all


def test_verify_removes_rows_of_deleted_videos(session, settings, deps, g):
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)
    g.existing_videos = {"VIDaaaaaaa1"}
    r = OS.verify_channel(session, settings, SPZ, deps, now=NOW + timedelta(days=1))
    assert r["deleted_video_ids"] == ["VIDaaaaaaa2"] and r["rows_deleted"] > 0
    assert set(S.stored_video_ids(session, SPZ)) == {"VIDaaaaaaa1"}
    assert S.get_auth(session, SPZ).last_verified_at.replace(tzinfo=timezone.utc) == NOW + timedelta(days=1)


def test_network_failure_keeps_data_until_30_day_limit(session, settings, deps, g):
    _authorize(session, settings, deps)
    OS.fetch_channel(session, settings, SPZ, deps, days=7, now=NOW)

    def down(req):
        raise httpx.ConnectError("offline")
    deps.http = httpx.Client(transport=httpx.MockTransport(down))
    with pytest.raises(OwnAnalyticsError, match="30 days"):
        OS.verify_channel(session, settings, SPZ, deps, now=NOW + timedelta(days=2))
    a = S.get_auth(session, SPZ)
    assert a.status == "authorized" and "network error" in a.last_error
    assert S.purge_unverified(session, NOW + timedelta(days=10))["own_analytics_rows_deleted"] == 0
    assert S.purge_unverified(session, NOW + timedelta(days=31))["own_analytics_rows_deleted"] > 0


# ---- token store ----------------------------------------------------------------------------------
def test_token_store_protected_mode_writes_no_plaintext(tmp_path):
    st = TokenStore(tmp_path, protect=lambda b: bytes(x ^ 0x5A for x in b), unprotect=lambda b: bytes(x ^ 0x5A for x in b))
    assert st.save(FT, {"refresh_token": "SECRET-RT"}) == "dpapi"
    raw = (tmp_path / f"{FT}.json").read_text()
    assert "SECRET-RT" not in raw and json.loads(raw)["protection"] == "dpapi"
    assert st.load(FT) == {"refresh_token": "SECRET-RT"}
    plain = TokenStore(tmp_path, use_dpapi=False)
    with pytest.raises(OSError, match="DPAPI"):
        plain.load(FT)  # a DPAPI file can't be read without DPAPI
    with pytest.raises(ValueError):
        st.path("../../etc/passwd")
    # a file renamed to another channel's name is refused
    (tmp_path / f"{SPZ}.json").write_text(raw)
    with pytest.raises(ValueError, match="another channel"):
        st.load(SPZ)


def test_token_dir_is_git_ignored_and_outside_backups():
    gi = (REPO_ROOT / ".gitignore").read_text()
    assert "data/" in gi.splitlines()
    s = Settings()
    assert s.own_analytics_enabled is False and s.derived_metrics_approved is False and s.llm_enabled is False
    assert s.own_analytics_token_dir.startswith("data/") and s.own_analytics_client_secrets.startswith("data/")


# ---- migration ------------------------------------------------------------------------------------
def test_migration_upgrade_downgrade_upgrade(tmp_path):
    db = tmp_path / "m.db"
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{db}", PYTHONPATH=str(REPO_ROOT))
    alembic = [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini")]
    import sqlite3

    def tables():
        con = sqlite3.connect(db)
        try:
            return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        finally:
            con.close()
    own = {"own_channel_authorizations", "own_analytics_runs", "own_analytics_rows"}
    for step, present in ((["upgrade", "head"], True), (["downgrade", "f7b9c1d3e5a7"], False), (["upgrade", "head"], True)):
        r = run_utf8(alembic + step, cwd=REPO_ROOT, env=env, timeout=120)
        assert r.returncode == 0, r.stderr[-2000:]
        assert (own <= tables()) is present
        assert "research_groups" in tables()  # earlier tables untouched by the downgrade
    from sqlalchemy import create_engine
    eng = create_engine(f"sqlite:///{db}")
    cols = {c["name"] for c in inspect(eng).get_columns("own_analytics_rows")}
    eng.dispose()
    assert cols == set(OwnAnalyticsRow.__table__.columns.keys())


def test_loopback_listener_receives_code_on_127_0_0_1():
    import threading
    import urllib.request
    seen = {}

    def fake_browser(url):
        redirect = parse_qs(urlparse(url).query)["redirect_uri"][0]
        seen["redirect"] = redirect
        threading.Thread(target=lambda: urllib.request.urlopen(f"{redirect}/?code=abc&state=st", timeout=5).read()).start()

    res, uri = O.run_loopback(lambda u: O.build_auth_url(O.ClientConfig("c", None), u, "st", "ch"),
                              timeout=10, open_browser=fake_browser, show=lambda *_: None)
    assert uri.startswith("http://127.0.0.1:") and seen["redirect"] == uri
    assert (res.code, res.state, res.error) == ("abc", "st", None)
