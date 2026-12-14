"""Dashboard pages render with empty and seeded data; forms work; nothing derived or secret leaks."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.main import create_app
from backend.app.models import Alert, Channel, DiscoveryQuery, ResearchTopic
from backend.app.ui import NAV, render_markdown

A = "UC" + "a" * 22
OWN = "UC" + "o" * 22


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


def _seed(tc, fake, session):
    fake.add_channel(OWN, "mine")
    fake.add_channel(A, "newgun")
    fake.add_video(A, "AAAAAAAAAA1", 120, _iso(3))
    fake.search_results["lever action"] = ["AAAAAAAAAA1"]
    assert tc.post("/ui/channels", data={"url": "@mine", "niche_label": "firearms"}).status_code in (200, 303)
    r = tc.post("/ui/queries", data={"query_text": "lever action", "niche": "firearms", "schedule": "daily",
                                     "run_now": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "/keywords/" in r.headers["location"]
    session.expire_all()
    return session.scalar(select(Channel).where(Channel.youtube_channel_id == A))


def test_every_nav_page_renders_empty(tc):
    for href, label in NAV:
        r = tc.get(href)
        assert r.status_code == 200, href
        assert label in r.text and "YouTube Terms of Service" in r.text


def test_pages_render_with_data_and_actions_work(tc, fake, session):
    ch = _seed(tc, fake, session)
    assert ch.tracking_status == "discovered" and ch.classification == "unclassified"
    page = tc.get("/emerging").text
    assert "Channel newgun" in page and "not yet sufficient to confirm growth" in page
    assert 'search.list q=&#34;lever action&#34;' in page or 'search.list q="lever action"' in page
    assert "Alert" in tc.get("/").text or "new channel" in tc.get("/").text.lower()
    # review actions
    tc.post(f"/ui/channels/{ch.id}/classify", data={"classification": "direct_competitor", "back": "/emerging"})
    tc.post(f"/ui/channels/{ch.id}/review", data={"action": "track"})
    session.expire_all()
    ch = session.get(Channel, ch.id)
    assert ch.classification == "direct_competitor" and ch.tracking_status == "tracked" and ch.is_enabled
    assert "Channel newgun" in tc.get("/competitors").text
    # profile, relationship, notes
    own = session.scalar(select(Channel).where(Channel.youtube_channel_id == OWN))
    tc.post(f"/ui/channels/{own.id}/profile", data={"content_pillars": "history", "title_guidelines": "specific"})
    tc.post("/ui/relationships", data={"owned_channel_id": own.id, "other_channel_id": ch.id,
                                       "relationship_type": "direct_competitor"})
    r = tc.post("/ui/notes", data={"body": "claim", "kind": "fact", "back": "/saved"}, follow_redirects=False)
    assert "primary" in r.headers["location"] or "source" in r.headers["location"]  # rejected: no source
    tc.post("/ui/notes", data={"body": "seen on page", "kind": "observation", "subject_type": "channel",
                               "subject_id": str(ch.id), "back": f"/channels/{ch.id}"})
    cpage = tc.get(f"/channels/{ch.id}").text
    assert "seen on page" in cpage and "direct competitor" in cpage.lower() and "Discovery evidence" in cpage
    assert "history" in tc.get(f"/channels/{own.id}").text
    # topics and briefs
    r = tc.post("/ui/topics", data={"title": "Lever guns", "query_text": "lever action"}, follow_redirects=False)
    tid = session.scalar(select(ResearchTopic)).id
    assert r.headers["location"].startswith(f"/topics/{tid}")
    tc.post(f"/ui/queries/{session.scalar(select(ResearchTopic)).query_id}/run", data={"force": "1"})
    r = tc.post(f"/ui/topics/{tid}/brief", follow_redirects=False)
    assert r.headers["location"].startswith("/reports/")
    brief = tc.get(r.headers["location"].split("?")[0]).text
    assert "Verified facts" in brief and "Hypotheses" in brief and "Missing evidence" in brief
    # other pages with data
    for href, _ in NAV:
        assert tc.get(href).status_code == 200, href
    assert "Channel newgun" in tc.get("/videos?q=Video").text or "AAAAAAAAAA1" in tc.get("/videos?q=Video").text
    assert "AAAAAAAAAA1" in tc.get("/trends").text
    tc.post("/ui/alerts/read")
    assert all(a.read_at for a in session.scalars(select(Alert)))


def test_reports_page_builds_every_type(tc, fake, session):
    _seed(tc, fake, session)
    for t in ("daily_research", "weekly_competitor", "emerging_discovery", "quota"):
        r = tc.post("/ui/reports", data={"report_type": t}, follow_redirects=False)
        assert r.headers["location"].startswith("/reports/"), t
        assert tc.get(r.headers["location"].split("?")[0]).status_code == 200


def test_no_derived_figures_or_secrets_on_any_page(tc, fake, session, monkeypatch):
    _seed(tc, fake, session)
    monkeypatch.setenv("YTI_YOUTUBE_API_KEY", "SECRET-KEY-123")
    from backend.app.config import get_settings
    get_settings.cache_clear()
    try:
        for href, _ in NAV + [("/channels/1", ""), ("/channels/2", ""), ("/keywords/1", "")]:
            text = tc.get(href).text
            assert "SECRET-KEY-123" not in text, href
            for banned in ("Views/24h†", "Channel avg†", "Outlier ×", "<th>Confidence", "views/day", "†</th>"):
                assert banned not in text, (href, banned)
    finally:
        get_settings.cache_clear()


def test_query_rerun_is_blocked_within_20_hours(tc, fake, session):
    _seed(tc, fake, session)
    q = session.scalar(select(DiscoveryQuery))
    r = tc.post(f"/ui/queries/{q.id}/run", follow_redirects=False)
    assert "skipped" in r.headers["location"]


def test_markdown_renderer_escapes_html():
    out = str(render_markdown("# T\n- <script>x</script> [ok](https://e.com) [bad](javascript:alert(1))\n| a | b |\n|---|---|\n| 1 | 2 |"))
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert '<a href="https://e.com"' in out and 'href="javascript' not in out
    assert "<table>" in out and "<h2>T</h2>" in out


def test_missing_api_key_shows_banner_not_crash(monkeypatch):
    monkeypatch.setenv("YTI_YOUTUBE_API_KEY", "")
    from backend.app.config import get_settings
    get_settings.cache_clear()
    try:
        tc = TestClient(create_app(run_migrations=False))
        assert "No API key configured" in tc.get("/").text
        r = tc.post("/ui/queries", data={"query_text": "x", "run_now": "1"}, follow_redirects=False)
        assert "failed" in r.headers["location"].lower() or "YTI_YOUTUBE_API_KEY" in r.headers["location"]
    finally:
        get_settings.cache_clear()


def test_tracking_a_discovered_channel_collects_its_uploads(tc, fake, session):
    from backend.app.models import Video, VideoSnapshot
    from backend.app.services.observations import tracking_quota_estimate, video_observations
    ch = _seed(tc, fake, session)
    for i in range(4):
        fake.add_video(A, f"BBBBBBBBBB{i}", 10 + i, _iso(i + 5))
    # not tracked yet: Collect now refuses and spends nothing
    r = tc.post(f"/ui/channels/{ch.id}/collect", follow_redirects=True)
    assert "Press Track first" in r.text
    r = tc.post(f"/ui/channels/{ch.id}/review", data={"action": "track", "back": "/emerging"}, follow_redirects=True)
    assert "collected in the next daily run" in r.text
    page = tc.get("/emerging").text
    assert "Tracked discovered channels: <strong>1</strong>" in page and "Collect uploads now" in page
    r = tc.post(f"/ui/channels/{ch.id}/collect", data={"back": "/emerging"}, follow_redirects=True)
    assert "Collected 5 recent uploads" in r.text and "quota units used" in r.text
    session.expire_all()
    assert session.query(Video).filter(Video.channel_id == ch.id).count() == 5
    # a second day's raw value appears in its own column, nothing computed between them
    snap = session.query(VideoSnapshot).first()
    session.add(VideoSnapshot(video_id=snap.video_id, collected_at=snap.collected_at + timedelta(days=1),
                              view_count=999_999))
    session.commit()
    obs = video_observations(session, ch.id)
    assert len(obs.dates) == 2 and any(r.views == [snap.view_count, 999_999] for r in obs.rows)
    page = tc.get(f"/channels/{ch.id}").text
    assert "Raw view counts by collection date" in page and "999,999" in page
    assert tracking_quota_estimate(0, 50) == 0 and tracking_quota_estimate(1, 50) == 3
    assert tracking_quota_estimate(51, 60) == 2 + 51 * 4


def test_video_observations_api(tc, fake, session):
    ch = _seed(tc, fake, session)
    tc.post(f"/ui/channels/{ch.id}/review", data={"action": "track"})
    tc.post(f"/ui/channels/{ch.id}/collect")
    body = tc.get(f"/api/channels/{ch.id}/video-observations").json()
    assert len(body["dates"]) == 1 and body["videos"][0]["views_by_date"] == [120]
    assert tc.get("/api/channels/9999/video-observations").status_code == 404


def test_search_youtube_now_from_video_research(tc, fake, session):
    from backend.app.models import DiscoveryHit, DiscoveryQuery
    fake.add_channel(A, "newgun", subs="4321")
    fake.add_video(A, "AAAAAAAAAA1", 1234, _iso(3), duration="PT1H2M3S")
    fake.add_video(A, "AAAAAAAAAA2", 55, _iso(4))
    fake.search_results["lever action"] = ["AAAAAAAAAA2", "AAAAAAAAAA1"]
    form = {"query_text": "lever action", "region_code": "US", "relevance_language": "en",
            "published_within_days": "", "max_results": "10", "order": "viewCount", "video_duration": "long"}
    r = tc.post("/ui/videos/search", data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/videos?search=")
    page = tc.get(r.headers["location"]).text
    assert "Searched YouTube: 2 results" in page and "1 search unit used" in page
    # API order kept (AAAAAAAAAA2 was returned first), raw figures and duration shown
    assert page.index("Video AAAAAAAAAA2") < page.index("Video AAAAAAAAAA1")
    assert "1,234" in page and "1:02:03" in page and "4,321 subscribers" in page and "Track (collect uploads daily)" in page
    search_call = [p for res, p in fake.calls if res == "search"][-1]
    assert search_call["order"] == "viewCount" and search_call["videoDuration"] == "long"
    assert "publishedAfter" not in search_call and search_call["maxResults"] == "10"
    q = session.scalar(select(DiscoveryQuery))
    assert q.schedule == "manual" and q.video_duration == "long" and q.created_by == "user"

    # the same search again within 20 h spends nothing and shows the stored results
    n_search = sum(1 for res, _ in fake.calls if res == "search")
    page = tc.post("/ui/videos/search", data=form, follow_redirects=True).text
    assert "no quota was spent" in page and "Video AAAAAAAAAA1" in page
    assert sum(1 for res, _ in fake.calls if res == "search") == n_search
    # changed settings run it, and the saved search takes the new settings
    page = tc.post("/ui/videos/search", data=form | {"video_duration": "any", "order": "date"},
                   follow_redirects=True).text
    assert "settings were updated" in page
    assert sum(1 for res, _ in fake.calls if res == "search") == n_search + 1
    assert "videoDuration" not in [p for res, p in fake.calls if res == "search"][-1]
    # "Search again" forces a fresh run; earlier runs stay reachable
    page = tc.post("/ui/videos/search", data=form | {"again": "1"}, follow_redirects=True).text
    assert "Searched YouTube" in page and "Earlier runs of this search" in page
    session.expire_all()
    assert session.query(DiscoveryHit).count() == 6
    assert tc.get(f"/videos?search={q.id}&run=2").status_code == 200
    # bad input saves nothing
    page = tc.post("/ui/videos/search", data=form | {"query_text": "x", "video_duration": "huge"},
                   follow_redirects=True).text
    assert "Search not run" in page and session.query(DiscoveryQuery).count() == 1


def test_query_api_accepts_video_duration(tc, fake):
    r = tc.post("/api/discovery/queries", json={"query_text": "lever action", "video_duration": "medium",
                                                "order": "viewCount"})
    assert r.status_code == 201, r.text
    assert r.json()["video_duration"] == "medium" and r.json()["order"] == "viewCount"


def test_cli_search_prints_results_in_api_order(monkeypatch, client, fake, capsys):
    import backend.app.cli as cli
    import backend.app.services.runtime as runtime
    monkeypatch.setattr(runtime, "build_client", lambda *a, **k: client)
    fake.add_channel(A, "newgun")
    fake.add_video(A, "AAAAAAAAAA1", 1234, _iso(3))
    fake.add_video(A, "AAAAAAAAAA2", 55, _iso(4))
    fake.search_results["lever action"] = ["AAAAAAAAAA2", "AAAAAAAAAA1"]
    assert cli.main(["search", "lever action", "--region", "", "--length", "medium"]) == 0
    out = capsys.readouterr().out
    assert "Searched YouTube: 2 results" in out and out.index("AAAAAAAAAA2") < out.index("AAAAAAAAAA1")
    assert "1,234" in out and "/videos?search=" in out
    call = [p for res, p in fake.calls if res == "search"][-1]
    assert "regionCode" not in call and call["videoDuration"] == "medium"


def test_compare_channels_side_by_side(tc, fake, session):
    from backend.app.models import Channel, ChannelSnapshot, VideoSnapshot
    B = "UCBBBBBBBBBBBBBBBBBBBBBB"
    ch = _seed(tc, fake, session)  # OWN (owned) and A (discovered, with one video)
    own = session.scalar(select(Channel).where(Channel.youtube_channel_id == OWN))
    fake.add_channel(B, "other", subs="777")
    fake.add_video(B, "CCCCCCCCCC1", 4242, _iso(2), duration="PT21M")
    assert tc.post("/ui/competitors", data={"url": "@other", "classification": "direct_competitor"}).status_code in (200, 303)
    b = session.scalar(select(Channel).where(Channel.youtube_channel_id == B))
    tc.post(f"/ui/channels/{b.id}/collect")
    page = tc.get(f"/compare?ids={b.id}&ids={own.id}&ids={ch.id}").text
    # columns stay in the picked order; raw figures with collection times; uploads side by side
    table = page[page.index("<table>"):]
    assert table.index("Channel other") < table.index("Channel mine") < table.index("Channel newgun")
    assert "777" in page and "4,242 views" in page and "21:00" in page and "Direct competitor" in page
    assert "your channel" in page
    # one channel: preselected, no error; six: refused; bad date: refused
    one = tc.get(f"/compare?ids={ch.id}").text
    assert "<strong>Pick 2" not in one and f'value="{ch.id}" selected' in one
    assert "<strong>Pick 2 to 5 channels" in tc.get("/compare?ids=1,2,3,4,5,6").text
    assert "is not a date" in tc.get(f"/compare?ids={b.id},{ch.id}&as_of=yesterday").text
    assert "not found" in tc.get(f"/compare?ids={b.id},9999").text
    # "as of" a date before any collection shows no observation rather than a later value
    page = tc.get(f"/compare?ids={b.id},{ch.id}&as_of=2000-01-01").text
    assert "no observation by that date" in page and "4,242 views" not in page
    # an older stored value is chosen when "as of" falls between two observations
    snap = session.scalar(select(ChannelSnapshot).where(ChannelSnapshot.channel_id == b.id))
    session.add(ChannelSnapshot(channel_id=b.id, collected_at=snap.collected_at - timedelta(days=3),
                                subscriber_count=111, view_count=5, video_count=1))
    session.commit()
    day = (snap.collected_at - timedelta(days=2)).date().isoformat()
    page = tc.get(f"/compare?ids={b.id},{ch.id}&as_of={day}").text
    assert ">111<" in page.replace(" ", "") and "777" not in page
    r = tc.get(f"/api/compare?ids={b.id},{ch.id}&uploads=3")
    assert r.status_code == 200 and [c["channel_id"] for c in r.json()["channels"]] == [b.id, ch.id]
    assert tc.get("/api/compare?ids=1").status_code == 422
