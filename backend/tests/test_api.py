from fastapi.testclient import TestClient

from backend.app.api import routes
from backend.app.main import create_app

CID = "UC" + "d" * 22


def test_api_flow(client, fake):
    fake.add_channel(CID, "apitest")
    app = create_app(run_migrations=False)
    app.dependency_overrides[routes.get_client] = lambda: client
    tc = TestClient(app)
    r = tc.post("/api/channels", json={"url": "https://www.youtube.com/@apitest", "target_markets": "US,UK"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["youtube_channel_id"] == CID and body["latest_snapshot"]["subscriber_count"] == 1230
    assert tc.post("/api/channels", json={"url": "https://vimeo.com/1"}).status_code == 422
    assert tc.post("/api/channels", json={"url": "@nobodyhere"}).status_code == 404
    assert tc.post("/api/jobs/collect").json()["status"] == "succeeded"
    assert tc.get("/").status_code == 200
    assert tc.get(f"/channels/{body['id']}").status_code == 200
    assert tc.get("/api/quota").json()["default"]["used"] >= 1


def test_dashboard_has_required_disclosures_and_hides_outlier(client, fake):
    fake.add_channel(CID, "apitest")
    app = create_app(run_migrations=False)
    app.dependency_overrides[routes.get_client] = lambda: client
    tc = TestClient(app)
    cid = tc.post("/api/channels", json={"url": "@apitest"}).json()["id"]
    page = tc.get(f"/channels/{cid}").text
    assert "https://www.youtube.com/t/terms" in page  # Developer Policies III.A.1
    assert "not provided by YouTube" in page  # III.E.4.h disclosure
    assert "Outlier ×" not in page and "switched off" in page


def _seed(session):
    from datetime import datetime, timedelta, timezone

    from backend.app.models import Channel, Video, VideoSnapshot
    now = datetime.now(timezone.utc)
    ch = Channel(youtube_channel_id="UC" + "e" * 22, title="Seeded")
    session.add(ch)
    session.flush()
    for i, views in enumerate([1000, 3000]):
        v = Video(youtube_video_id=f"S{i:010d}", channel_id=ch.id, title=f"seed{i}",
                  published_at=now - timedelta(days=30))
        session.add(v)
        session.flush()
        session.add(VideoSnapshot(video_id=v.id, collected_at=now - timedelta(days=1), view_count=views - 240))
        session.add(VideoSnapshot(video_id=v.id, collected_at=now, view_count=views))
    session.commit()
    return ch.id


def _with_switch(monkeypatch, approved: bool):
    from backend.app.config import get_settings
    monkeypatch.setenv("YTI_DERIVED_METRICS_APPROVED", "true" if approved else "false")
    get_settings.cache_clear()
    return TestClient(create_app(run_migrations=False))


def test_switch_off_hides_derived_figures_from_api_and_page(monkeypatch, session):
    from backend.app.analyzers.performance import DERIVED_DISABLED_NOTE, DERIVED_FIELDS
    from backend.app.config import get_settings
    cid = _seed(session)
    try:
        tc = _with_switch(monkeypatch, False)
        rows = tc.get(f"/api/channels/{cid}/performance").json()
        assert sorted(r["views"] for r in rows) == [1000, 3000]  # raw views stay
        # Not ordered by views (no ranking): newest first, then title.
        assert [r["title"] for r in rows] == ["seed0", "seed1"]
        assert all(not set(DERIVED_FIELDS) & set(r) for r in rows)
        page = tc.get(f"/channels/{cid}").text
        for hidden in ("Views/24h†", "Channel avg†", "Outlier ×", "Confidence"):
            assert hidden not in page
        assert "3,000" in page and "switched off" in page
        assert "1,000" in page  # raw views of the second video
        assert "2,000" not in page  # the channel average (1,000 + 3,000) / 2 is not shown
        # Age: no "Age (d)" column and no age value; the raw publish date is shown instead.
        assert "Age (d)" not in page and "Published (UTC)" in page
        assert all("age_days" not in r and r["published_at"] for r in rows)
        published = rows[0]["published_at"][:10]
        assert published in page
        assert ">30.0<" not in page
        # Nothing but raw fields and the fixed disabled note may appear in the API response.
        assert all(set(r) == {"youtube_video_id", "title", "published_at", "views", "notes"} for r in rows)
        assert all(r["notes"] == [DERIVED_DISABLED_NOTE] for r in rows)
    finally:
        get_settings.cache_clear()


def test_switch_on_shows_derived_figures_only_when_approved(monkeypatch, session):
    from backend.app.config import get_settings
    cid = _seed(session)
    try:
        tc = _with_switch(monkeypatch, True)
        rows = tc.get(f"/api/channels/{cid}/performance").json()
        top = rows[0]
        assert top["channel_average_views"] == 2000.0
        assert top["daily_view_velocity"] == 240.0
        page = tc.get(f"/channels/{cid}").text
        assert "Views/24h†" in page and "Channel avg†" in page and "2,000" in page
        assert top["age_days"] == 30.0  # available via the API only when approved
        assert "Published (UTC)" in page and "Age (d)" not in page  # the column is the raw date in both states
    finally:
        get_settings.cache_clear()


def test_is_short_guess_not_exposed_in_api_or_pages(monkeypatch, session):
    from sqlalchemy import update

    from backend.app.config import get_settings
    from backend.app.models import Video
    cid = _seed(session)
    session.execute(update(Video).values(is_short_guess=True))  # a historical value
    session.commit()
    try:
        for approved in (False, True):
            tc = _with_switch(monkeypatch, approved)
            for path in ("/api/channels", f"/api/channels/{cid}/performance", "/api/jobs", "/",
                         f"/channels/{cid}"):
                r = tc.get(path)
                assert "short_guess" not in r.text.lower(), path
                if path.startswith("/api/"):
                    rows = r.json() if isinstance(r.json(), list) else [r.json()]
                    assert not any("short" in k.lower() for row in rows for k in row), path
    finally:
        get_settings.cache_clear()
