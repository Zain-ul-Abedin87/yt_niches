"""Dashboard pages render with empty and seeded data; forms work; nothing derived or secret leaks."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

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
        assert "No YouTube API key yet" in tc.get("/").text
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


def test_topic_searches_evidence_and_coverage(tc, fake, session):
    from backend.app.models import TopicEvidence, TopicQuery, Video
    from backend.app.services.user_data import export_user_data, import_user_data
    _seed(tc, fake, session)
    own = session.scalar(select(Channel).where(Channel.youtube_channel_id == OWN))
    session.add(Video(youtube_video_id="OOOOOOOOOO1", channel_id=own.id, title="My Lever Action review",
                      description="a long look"))
    session.commit()
    fake.add_video(A, "AAAAAAAAAA3", 77, _iso(5))
    fake.search_results["henry rifle"] = ["AAAAAAAAAA3"]
    # Phase 2: coverage is per research group, so the topic and your channel share one.
    from backend.app.services import groups as G
    G.link_channel(session, own, G.get_group(session, "firearms-survival"), "owned")
    session.commit()
    tc.post("/ui/topics", data={"title": "Lever guns", "query_text": "lever action", "group": "firearms-survival"})
    t = session.scalar(select(ResearchTopic))
    # a second search in the same topic, run on adding (1 unit)
    page = tc.post(f"/ui/topics/{t.id}/searches", data={"query_text": "henry rifle", "region_code": "US",
                                                         "relevance_language": "en", "run_now": "1"},
                   follow_redirects=True).text
    assert "henry rifle" in page and "Video AAAAAAAAAA3" in page
    session.expire_all()
    assert session.query(TopicQuery).count() == 1
    # "Run all" runs the searches that haven't run lately (here the primary), and a second press costs nothing
    n_search = sum(1 for res, _ in fake.calls if res == "search")
    tc.post(f"/ui/topics/{t.id}/run")
    assert sum(1 for res, _ in fake.calls if res == "search") == n_search + 1
    tc.post(f"/ui/topics/{t.id}/run")
    assert sum(1 for res, _ in fake.calls if res == "search") == n_search + 1
    # coverage: plain word match on the owned channel's stored uploads
    page = tc.get(f"/topics/{t.id}").text
    assert "My Lever Action review" in page
    # "henry rifle": no upload has these words or similar wording, and the page says that proves nothing
    assert "No match found: none of your stored uploads have these words or similar wording" in page
    assert "doesn't prove it's uncovered" in page
    assert "Video AAAAAAAAAA1" in page  # the other channel's result, in API order
    gaps = tc.get("/topics/gaps").text
    assert "My Lever Action review" in gaps and "henry rifle" in gaps and "<strong>no match found</strong>" in gaps
    # pin a video (from Video Research's picker) and a channel, with a note; bad IDs refused
    q2 = session.scalar(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "henry rifle"))
    vr = tc.get(f"/videos?search={q2.id}").text
    assert "Pin to topic" in vr
    tc.post("/ui/topics/pin", data={"topic_id": t.id, "kind": "video", "youtube_id": "AAAAAAAAAA3",
                                    "back": f"/videos?search={q2.id}"})
    tc.post(f"/ui/topics/{t.id}/pin", data={"kind": "channel", "youtube_id": A, "note": "steady uploader"})
    page = tc.post(f"/ui/topics/{t.id}/pin", data={"kind": "video", "youtube_id": "not-an-id"},
                   follow_redirects=True).text
    assert "is not a YouTube video ID" in page
    page = tc.get(f"/topics/{t.id}").text
    assert "steady uploader" in page and "77 views" in page
    session.expire_all()
    assert session.query(TopicEvidence).count() == 2
    # the brief carries every search, the pins and the coverage, raw only
    r = tc.post(f"/ui/topics/{t.id}/brief", follow_redirects=False)
    brief = tc.get(r.headers["location"].split("?")[0]).text
    assert "henry rifle" in brief and "Pinned evidence" in brief and "steady uploader" in brief
    assert "Your coverage" in brief and "My Lever Action review" in brief
    # export keeps the extra search and the pins; import into the same DB changes nothing
    doc = export_user_data(session)
    item = doc["data"]["research_topics"][0]
    assert item["extra_queries"][0]["query_text"] == "henry rifle"
    assert {e["youtube_id"] for e in item["evidence"]} == {"AAAAAAAAAA3", A}
    res = import_user_data(session, doc)
    assert not res.added.get("topic_evidence") and not res.added.get("topic_searches")
    # removing the primary search promotes the next one; unpinning deletes only the pin
    tc.post(f"/ui/topics/{t.id}/searches/{t.query_id}/remove")
    ev = session.scalar(select(TopicEvidence).where(TopicEvidence.kind == "channel"))
    tc.post(f"/ui/topics/{t.id}/evidence/{ev.id}/remove")
    session.expire_all()
    t = session.get(ResearchTopic, t.id)
    assert t.query_id == q2.id and session.query(TopicQuery).count() == 0
    assert session.query(TopicEvidence).count() == 1 and session.query(Channel).count() == 2


def test_user_data_import_adds_topic_searches_and_pins(session):
    from backend.app.models import TopicEvidence, TopicQuery
    from backend.app.services.user_data import UserDataError, import_user_data
    doc = {"format": "yt-intelligence-user-data", "version": 1, "contains_youtube_api_data": False, "data": {
        "discovery_queries": [{"query_text": "a b", "region_code": "US", "relevance_language": "en"},
                              {"query_text": "c d", "region_code": "US", "relevance_language": "en"}],
        "research_topics": [{"title": "T", "created_at": "2026-12-01T00:00:00+00:00",
                             "query": {"query_text": "a b", "region_code": "US", "relevance_language": "en"},
                             "extra_queries": [{"query_text": "c d", "region_code": "US", "relevance_language": "en"},
                                               {"query_text": "missing", "region_code": None,
                                                "relevance_language": None}],
                             "evidence": [{"kind": "video", "youtube_id": "AAAAAAAAAA1", "note": "n"}]}]}}
    from backend.app.services import user_data
    doc["format"] = user_data.FORMAT
    res = import_user_data(session, doc)
    assert res.added["topic_searches"] == 1 and res.added["topic_evidence"] == 1
    assert any("missing" in w for w in res.warnings)
    assert session.query(TopicQuery).count() == 1 and session.query(TopicEvidence).count() == 1
    bad = dict(doc, data=dict(doc["data"], research_topics=[dict(doc["data"]["research_topics"][0],
                                                                 evidence=[{"kind": "video", "youtube_id": "x"}])]))
    with pytest.raises(UserDataError):
        import_user_data(session, bad)


def test_topic_pages_empty_states(tc, session):
    assert "No open topics" in tc.get("/topics/gaps").text
    page = tc.post("/ui/topics", data={"title": "Empty one"}, follow_redirects=True).text
    assert '"Empty one"' in page and "Nothing pinned yet" in page  # the title is the first search
    t = session.scalar(select(ResearchTopic))
    page = tc.post(f"/ui/topics/{t.id}/searches/{t.query_id}/remove", follow_redirects=True).text
    assert "No searches yet" in page
    assert "no searches" in tc.get("/topics/gaps").text
    assert "has no searches yet" in tc.post(f"/ui/topics/{t.id}/run", follow_redirects=True).text


def test_audience_questions_fetch_filter_display_and_retention(tc, fake, session):
    from datetime import timedelta

    from backend.app.models import AudienceQuestion, CommentFetch, ResearchJob
    from backend.app.services.collection import enforce_retention
    _seed(tc, fake, session)
    fake.add_video(A, "AAAAAAAAAA4", 90, _iso(4))
    fake.search_results["lever action"] = ["AAAAAAAAAA1", "AAAAAAAAAA4"]
    tc.post("/ui/topics", data={"title": "Lever guns", "query_text": "lever action"})
    t = session.scalar(select(ResearchTopic))
    tc.post(f"/ui/topics/{t.id}/run", data={"force": "1"})
    fake.comments["AAAAAAAAAA1"] = [
        ("c1", "Does it feed hollow points reliably?", 12),
        ("c2", "Great video, thanks", 40),
        ("c3", "¿Cuánto cuesta en México", 2),
        ("c4", "watch here https://example.com/x?y=1", 0),  # literal match: kept, as documented
    ]
    fake.comments["AAAAAAAAAA4"] = "disabled"
    n_before = sum(1 for res, _ in fake.calls if res == "commentThreads")
    page = tc.post(f"/ui/topics/{t.id}/questions", follow_redirects=True).text
    assert sum(1 for res, _ in fake.calls if res == "commentThreads") == n_before + 2
    call = [p for res, p in fake.calls if res == "commentThreads"][-1]
    assert call["order"] == "relevance" and call["textFormat"] == "plainText" and call["maxResults"] == "100"
    assert "Does it feed hollow points reliably?" in page and "Great video, thanks" not in page
    assert "¿Cuánto cuesta en México" in page
    assert 'Comments are disabled on "Video AAAAAAAAAA4"' in page
    assert "watch?v=AAAAAAAAAA1&amp;lc=c1" in page
    assert "Someone" not in page  # author names are not stored or shown
    session.expire_all()
    assert session.query(AudienceQuestion).count() == 3  # the comment without "?" was never stored
    job = session.scalar(select(ResearchJob).where(ResearchJob.job_type == "comments"))
    assert job.status == "succeeded" and job.quota_units_used == 2
    # a second press inside 20 h spends nothing; force fetches again and replaces the old set
    tc.post(f"/ui/topics/{t.id}/questions")
    assert sum(1 for res, _ in fake.calls if res == "commentThreads") == n_before + 2
    fake.comments["AAAAAAAAAA1"] = [("c9", "Is the 2027 model out yet?", 1)]
    tc.post(f"/ui/topics/{t.id}/questions", data={"force": "1"})
    session.expire_all()
    assert [q.youtube_comment_id for q in session.query(AudienceQuestion)] == ["c9"]
    assert session.query(CommentFetch).count() == 2  # one per video, newest only
    # a saved brief doesn't copy comment text
    tc.post(f"/ui/topics/{t.id}/brief")
    from backend.app.models import Report
    session.expire_all()
    body = session.scalar(select(Report).where(Report.report_type == "topic")).body_markdown
    assert "Is the 2027 model out yet?" not in body and "Audience questions: shown on the topic page only" in body
    # 30-day rule
    for f in session.query(CommentFetch):
        f.fetched_at = f.fetched_at - timedelta(days=31)
    session.commit()
    out = enforce_retention(session, 30)
    session.commit()
    assert out["audience_questions_deleted"] == 1
    assert session.query(CommentFetch).count() == 0 and session.query(AudienceQuestion).count() == 0


def test_audience_questions_switch_and_unknown_videos(tc, fake, session, monkeypatch):
    from backend.app.config import get_settings
    from backend.app.services.audience import has_question_mark, topic_video_ids
    assert has_question_mark("why؟") and has_question_mark("なぜ？") and not has_question_mark("no question")
    _seed(tc, fake, session)
    tc.post("/ui/topics", data={"title": "Lever guns", "query_text": "lever action"})
    t = session.scalar(select(ResearchTopic))
    tc.post(f"/ui/topics/{t.id}/run", data={"force": "1"})
    # a pinned video whose details were never stored is skipped (it couldn't be shown with its title)
    tc.post(f"/ui/topics/{t.id}/pin", data={"kind": "video", "youtube_id": "ZZZZZZZZZZ9"})
    session.expire_all()
    assert topic_video_ids(session, t)[0] == "ZZZZZZZZZZ9"
    n_before = sum(1 for res, _ in fake.calls if res == "commentThreads")
    page = tc.post(f"/ui/topics/{t.id}/questions", follow_redirects=True).text
    assert "1 skipped (video details not stored" in page
    assert sum(1 for res, _ in fake.calls if res == "commentThreads") == n_before + 1
    assert "No audience questions found in the fetched comments." in page
    # switched off: no button, and a press is refused without spending
    monkeypatch.setenv("YTI_AUDIENCE_QUESTIONS_ENABLED", "false")
    get_settings.cache_clear()
    try:
        page = tc.get(f"/topics/{t.id}").text
        assert "Switched off" in page and "/questions" not in page
        page = tc.post(f"/ui/topics/{t.id}/questions", data={"force": "1"}, follow_redirects=True).text
        assert "Not started" in page
        assert sum(1 for res, _ in fake.calls if res == "commentThreads") == n_before + 1
    finally:
        monkeypatch.delenv("YTI_AUDIENCE_QUESTIONS_ENABLED")
        get_settings.cache_clear()


def test_audience_questions_on_a_channel_page(tc, fake, session):
    ch = _seed(tc, fake, session)
    fake.comments["AAAAAAAAAA1"] = [("k1", "What scope is that?", 3), ("k2", "nice", 1)]
    page = tc.get(f"/channels/{ch.id}").text
    assert "Fetch comments on the newest 1 stored upload" in page
    page = tc.post(f"/ui/channels/{ch.id}/questions", follow_redirects=True).text
    assert "Comments fetched for 1 video" in page and "What scope is that?" in page and ">nice<" not in page


def test_busy_state_keeps_the_clicked_buttons_value(tc):
    # Buttons such as "Save and run now" send name=run_now value=1. Browsers leave disabled
    # buttons out of the form data, so the page must disable buttons only after the submit
    # event has returned, and only for POST forms (filters are GET forms and stay usable).
    html = tc.get("/keywords").text
    script = html[html.index("// Loading state"):]
    script = script[:script.index("</script>")]
    assert 'toLowerCase() !== "post"' in script
    disable = script.index("x.disabled = true")
    assert "setTimeout(" in script[:disable] and "e.submitter" in script[:disable]
    assert 'name="run_now" value="1"' in html


def test_featured_channels_discovery(tc, fake, session):
    from backend.app.models import Alert, FeaturedCheck, FeaturedLink, ResearchJob
    from backend.app.services.collection import enforce_retention
    ch = _seed(tc, fake, session)
    f1, f2, gone = "UCfeatured000000000001", "UCfeatured000000000002", "UCgone0000000000000003"
    fake.add_channel(f1, "pal")
    fake.add_channel(f2, "buddy")
    fake.sections[A] = [
        {"snippet": {"type": "recentUploads"}},
        {"snippet": {"type": "multipleChannels", "title": "Friends"},
         "contentDetails": {"channels": [f1, OWN, gone, A]}},          # self-reference dropped
        {"snippet": {"type": "multipleChannels"}, "contentDetails": {"channels": [f2, f1]}},  # duplicate dropped
    ]
    fake.calls.clear()
    page = tc.post(f"/ui/channels/{ch.id}/featured", follow_redirects=True).text
    assert "It features 4 channels; 2 are new and now on Discover Channels as discovered." in page
    sections = [p for r, p in fake.calls if r == "channelSections"]
    assert sections == [{"part": "snippet,contentDetails", "channelId": A}]
    # OWN is already stored and observed today, so only the unknown IDs are fetched (one call).
    assert [p["id"].split(",") for r, p in fake.calls if r == "channels"] == [[f1, gone, f2]]
    session.expire_all()
    new = session.scalars(select(Channel).where(Channel.youtube_channel_id.in_([f1, f2]))).all()
    assert {c.tracking_status for c in new} == {"discovered"} and len(new) == 2
    assert all(c.discovery_source.startswith(f"channelSections.list channelId={A} (featured channels)") for c in new)
    assert session.scalar(select(func.count()).select_from(Alert).where(Alert.alert_type == "new_channel")) >= 2
    assert "Friends" not in page                      # section titles are not stored or shown
    assert page.index("Channel pal") < page.index(gone) < page.index("Channel buddy")
    assert "(no details stored)" in page
    # The featured channel's own page says who features it.
    pal = next(c for c in new if c.youtube_channel_id == f1)
    assert f'Featured by: <a href="/channels/{ch.id}">' in tc.get(f"/channels/{pal.id}").text

    # 20-hour guard: no API call without "check again"; with it, the list is replaced.
    fake.calls.clear()
    page = tc.post(f"/ui/channels/{ch.id}/featured", follow_redirects=True).text
    assert "nothing was spent" in page and not fake.calls
    fake.sections[A] = []
    page = tc.post(f"/ui/channels/{ch.id}/featured", data={"force": "1"}, follow_redirects=True).text
    assert "doesn't feature any channels" in page
    session.expire_all()
    assert session.scalar(select(func.count()).select_from(FeaturedCheck)) == 1
    assert session.scalar(select(func.count()).select_from(FeaturedLink)) == 0
    job = session.scalars(select(ResearchJob).where(ResearchJob.job_type == "featured")
                          .order_by(ResearchJob.id.desc())).first()
    assert job.status == "succeeded"

    # An API error is recorded on the page, not raised.
    missing = session.scalar(select(Channel).where(Channel.youtube_channel_id == f2))
    del fake.channels[f2]
    page = tc.post(f"/ui/channels/{missing.id}/featured", follow_redirects=True).text
    assert "Featured-channel check stopped" in page and "The check didn't work" in page

    # 30-day rule.
    old = datetime.now(timezone.utc) - timedelta(days=31)
    for c in session.scalars(select(FeaturedCheck)):
        c.checked_at = old
    session.commit()
    assert enforce_retention(session, 30)["featured_checks_deleted"] == 2
    session.commit()
    assert session.scalar(select(func.count()).select_from(FeaturedCheck)) == 0


def test_emerging_created_presets(tc, fake, session):
    ch = _seed(tc, fake, session)
    page = tc.get("/emerging").text
    d90 = (datetime.now(timezone.utc).date() - timedelta(days=90)).isoformat()
    assert f'href="/emerging?created_after={d90}">90 days</a>' in page
    ch.channel_created_at = datetime.now(timezone.utc) - timedelta(days=200)
    session.commit()
    assert ch.title not in tc.get(f"/emerging?created_after={d90}").text
    assert ch.title in tc.get("/emerging?created_after=" + (datetime.now(timezone.utc).date() - timedelta(days=365)).isoformat()).text


def test_upload_calendar(tc, session, monkeypatch):
    from datetime import datetime, timezone
    from backend.app.models import Channel, Video
    from backend.app.services.upload_calendar import offset_label, upload_calendar
    ch = Channel(youtube_channel_id="UC" + "k" * 22, title="Cal Channel")
    session.add(ch)
    session.flush()
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    # 21:30 UTC on Dec 9 is 02:30 on Dec 10 at UTC+5
    session.add_all([Video(youtube_video_id="VIDCAL00001", channel_id=ch.id, title="One",
                           published_at=datetime(2026, 12, 9, 21, 30, tzinfo=timezone.utc)),
                     Video(youtube_video_id="VIDCAL00002", channel_id=ch.id, title="Two",
                           published_at=datetime(2026, 11, 2, 8, 0, tzinfo=timezone.utc)),
                     Video(youtube_video_id="VIDCAL00003", channel_id=ch.id, title="Old",
                           published_at=datetime(2025, 1, 2, 8, 0, tzinfo=timezone.utc))])
    session.commit()
    cal = upload_calendar(session, ch.id, months=3, offset_hours=5, now=now)
    assert [m.label for m in cal] == ["December 2026", "November 2026", "October 2026"]
    days = {c.day: c for m in cal for w in m.weeks for c in w if c.in_month}
    assert [u.video.title for u in days[datetime(2026, 12, 10).date()].uploads] == ["One"]
    assert days[datetime(2026, 12, 10).date()].uploads[0].local_time.strftime("%H:%M") == "02:30"
    assert not days[datetime(2026, 12, 9).date()].uploads
    assert [u.video.title for u in days[datetime(2026, 11, 2).date()].uploads] == ["Two"]
    assert all(len(w) == 7 for m in cal for w in m.weeks) and cal[0].weeks[0][0].day.weekday() == 0
    assert offset_label(5) == "UTC+5" and offset_label(5.5) == "UTC+5:30" and offset_label(0) == "UTC"
    assert len(upload_calendar(session, ch.id, months=7)) == 6  # unknown choice falls back to 6
    from datetime import timedelta
    session.add(Video(youtube_video_id="VIDCAL00004", channel_id=ch.id, title="Recent",
                      published_at=datetime.now(timezone.utc) - timedelta(days=1)))
    session.commit()
    html = tc.get(f"/channels/{ch.id}/calendar?months=12").text
    assert "Upload calendar" in html and "doesn't count uploads" in html and "VIDCAL00004" in html
    assert "VIDCAL00003" not in html  # older than the 12 months shown
    assert f'/channels/{ch.id}/calendar' in tc.get(f"/channels/{ch.id}").text
    assert tc.get("/channels/99999/calendar", follow_redirects=False).status_code == 303
