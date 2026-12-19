"""Phase 4 pages through the real app (FastAPI TestClient): Today, Watchlist, Competitor Uploads, Daily Ideas, Alerts,
Keyword Families, Content Gaps and Export. Checks returned content, not only status codes, plus tester limits.
MOCKED: fake YouTube client, throwaway database."""
from __future__ import annotations

import html
from datetime import timedelta

import pytest
from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import Alert, DailyIdeaPick, Opportunity, Video, WatchItem, utcnow
from backend.app.services import groups as G
from backend.app.services import watchlist as W
from backend.tests.test_faceless_and_tester_beta import _auth, _tester, saver  # noqa: F401  (fixture)
from backend.tests.test_research_context import world  # noqa: F401  (fixture)

PAGES = ("/today", "/watchlist", "/watchlist/uploads", "/daily-ideas", "/alerts", "/keyword-families",
         "/content-gaps", "/export", "/export/report")


@pytest.fixture
def app(client, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    import backend.app.ui_phase4 as P4
    monkeypatch.setattr(P4, "build_client", lambda *a, **k: client)
    return _tc(client, monkeypatch)


@pytest.fixture
def linked(session, world):
    G.link_channel(session, world["r2"], world["gun"], "competitor", reason="test")
    session.commit()
    return world


def test_every_page_renders_with_and_without_a_group(app, linked):
    for path in PAGES:
        r = app.get(path)
        assert r.status_code == 200, path
        g = app.get(path, params={"group": "firearms-survival"})
        assert g.status_code == 200, path
        assert "Traceback" not in g.text


def test_today_shows_channel_context_and_recommendations(app, linked):
    r = app.get("/today", params={"group": "firearms-survival"})
    t = html.unescape(r.text)
    assert "Survival Pulse Zone" in t and "Today's recommendations" in t
    assert "Nothing on this page used YouTube quota or AI credits" in t
    assert "yti_channel" in r.headers.get("set-cookie", "")
    assert "FuturesTech" not in t     # the other group's channel never shows here


def test_watchlist_add_pause_schedule_delete_flow(app, session, linked):
    q = {"group": "firearms-survival"}
    r = app.post("/ui/watch", params=q, data={"kind": "keyword", "value": "pcp air rifle", "schedule": "daily"},
                 follow_redirects=True)
    assert "Watching keyword" in r.text and "Nothing was collected" in r.text
    dup = app.post("/ui/watch", params=q, data={"kind": "keyword", "value": "PCP air rifle"}, follow_redirects=True)
    assert "already watch" in dup.text
    r = app.post("/ui/watch", params=q, data={"kind": "channel", "value": "", "channel_pick": str(linked["r1"].id)},
                 follow_redirects=True)
    assert "Rifle Bench" in r.text
    page = app.get("/watchlist", params=q).text
    assert "pcp air rifle" in page and "Most it can use" in page and "Never collected" in page
    it = session.scalar(select(WatchItem).where(WatchItem.kind == "keyword"))
    assert "Paused" in app.post(f"/ui/watch/{it.id}/pause", params=q, follow_redirects=True).text
    assert "schedule weekly" in app.post(f"/ui/watch/{it.id}/schedule", params=q, data={"schedule": "weekly"},
                                         follow_redirects=True).text
    other = app.post(f"/ui/watch/{it.id}/delete", params={"group": "technology"}, follow_redirects=True)
    assert "isn't in this research group" in html.unescape(other.text)
    assert "Stopped watching" in app.post(f"/ui/watch/{it.id}/delete", params=q, follow_redirects=True).text


def test_run_needs_confirmation_and_allowance(app, session, linked, fake):
    q = {"group": "firearms-survival"}
    it = W.add_item(session, kind="channel", value=str(linked["r1"].id), group=linked["gun"])
    session.commit()
    r = app.post("/ui/watch-run", params=q, data={"item": str(it.id), "allowance": "10"}, follow_redirects=True)
    assert "Tick the box" in r.text and fake.calls == []
    r = app.post("/ui/watch-run", params=q, data={"item": str(it.id), "allowance": "0", "confirm": "yes"},
                 follow_redirects=True)
    assert "refused" in r.text and fake.calls == []


def test_automation_switch_is_off_by_default_and_validated(app, linked):
    q = {"group": "firearms-survival"}
    assert "nothing runs on its own" in app.get("/watchlist", params=q).text
    r = app.post("/ui/watch-automation", params=q, data={"enabled": "on", "daily_units": "0"}, follow_redirects=True)
    assert "Not changed" in r.text
    r = app.post("/ui/watch-automation", params=q, data={"enabled": "on", "daily_units": "40"}, follow_redirects=True)
    assert "up to 40 quota units" in r.text and "none was registered" in r.text


def test_uploads_page_windows_and_mark_seen(app, session, linked):
    q = {"group": "firearms-survival"}
    W.add_item(session, kind="channel", value=str(linked["r1"].id), group=linked["gun"])
    session.add(Video(youtube_video_id="freshupload", channel_id=linked["r1"].id, title="Fresh upload title",
                      published_at=utcnow() - timedelta(hours=5), first_seen_at=utcnow()))
    session.commit()
    t = app.get("/watchlist/uploads", params={**q, "window": "6h"}).text
    assert "Fresh upload title" in t and "not real-time monitoring" in t and "Views at collection" in t
    assert "Fresh upload title" not in app.get("/watchlist/uploads", params={**q, "window": "1h"}).text
    assert "Marked 1 followed" in app.post("/ui/watch-uploads/seen", params=q, data={"window": "6h"},
                                           follow_redirects=True).text


def test_daily_ideas_save_dismiss_and_refresh(app, session, linked):
    q = {"group": "firearms-survival"}
    t = app.get("/daily-ideas", params=q).text
    assert "Suggestions written by rules" in t and "Write with Claude" in t
    picks = session.scalars(select(DailyIdeaPick)).all()
    assert picks
    r = app.post(f"/ui/daily-ideas/{picks[0].id}/save", params=q, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/opportunities/")
    assert session.scalar(select(Opportunity)) is not None
    if len(picks) > 1:
        assert "won't be recommended again" in html.unescape(app.post(
            f"/ui/daily-ideas/{picks[1].id}/dismiss", params=q, follow_redirects=True).text)
    assert "Not done" in app.post(f"/ui/daily-ideas/{picks[0].id}/save", params={"group": "technology"},
                                  follow_redirects=True).text
    app.post("/ui/daily-ideas/refresh", params=q, follow_redirects=True)


def test_alerts_centre_filters_read_dismiss_and_prefs(app, session, linked):
    q = {"group": "firearms-survival"}
    it = W.add_item(session, kind="keyword", value="survival knife", group=linked["gun"])
    it.last_success_at, it.last_new_results = utcnow(), 3
    session.commit()
    t = app.get("/alerts", params=q).text
    assert "3 new stored result" in t and "In-app only" in t
    a = session.scalar(select(Alert).where(Alert.category == "research"))
    assert "Marked 1" in app.post("/ui/alerts/mark-read", params=q, data={"alert": str(a.id)}, follow_redirects=True).text
    assert "Dismissed 1" in app.post("/ui/alerts/dismiss", params=q, data={"alert": str(a.id)}, follow_redirects=True).text
    assert "3 new stored result" not in app.get("/alerts", params=q).text
    assert "3 new stored result" in app.get("/alerts", params={**q, "show": "dismissed"}).text
    r = app.post("/ui/alerts/prefs", params=q, data={"cat_upload": "on"}, follow_redirects=True)
    assert "preferences saved" in r.text


def test_keyword_families_and_gaps_pages(app, linked):
    q = {"group": "firearms-survival"}
    t = app.get("/keyword-families", params={**q, "q": "lever action rifle"}).text
    assert "observed" in t and "No search volume" in t
    r = app.post("/ui/keyword-families/confirm", params=q,
                 data={"name": "ammo", "phrase": ["lever action rifle ammo"], "q": "lever action rifle"},
                 follow_redirects=True)
    assert "Saved 1 phrase" in r.text
    g = app.get("/content-gaps", params=q).text
    assert "Not covered by your stored uploads" in g and "not proof" in g


def test_export_downloads_json_csv_and_print_report(app, session, linked):
    q = {"group": "firearms-survival"}
    app.get("/daily-ideas", params=q)
    page = app.get("/export", params=q).text
    assert "Never included" in page
    j = app.get("/export/download", params={**q, "kind": "all", "fmt": "json"})
    assert j.headers["content-type"].startswith("application/json") and "attachment" in j.headers["content-disposition"]
    doc = j.json()
    assert doc["research_group"] == "firearms-survival" and doc["data"]["daily_ideas"]
    assert "Henry lever action rifle review" not in j.text     # competitor titles stay out
    c = app.get("/export/download", params={**q, "kind": "daily_ideas", "fmt": "csv"})
    assert c.headers["content-type"].startswith("text/csv") and c.text.startswith("\ufeff")
    assert "CSV is one table" in app.get("/export/download", params={**q, "kind": "all", "fmt": "csv"},
                                          follow_redirects=True).text
    assert "Print or save as PDF" in app.get("/export/report", params=q).text


def test_nav_lists_the_new_pages(app, linked):
    t = app.get("/today").text
    for href in ("/today", "/watchlist", "/watchlist/uploads", "/alerts", "/daily-ideas", "/content-gaps", "/export"):
        assert f'href="{href}' in t, href


# ---------------------------------------------------------------------------- testers
def test_tester_can_use_local_phase4_actions_but_never_run_or_schedule(client, monkeypatch, saver, session, linked):
    from backend.tests.test_opportunity_evidence import _tc
    t = _tester(_tc(client, monkeypatch))
    h = _auth()
    q = {"group": "firearms-survival"}
    for path in PAGES:
        assert t.get(path, params=q, headers=h).status_code == 200, path
    r = t.post("/ui/watch", params=q, data={"kind": "keyword", "value": "crossbow hunting"}, headers=h,
               follow_redirects=False)
    assert r.status_code == 303
    it = session.scalar(select(WatchItem).where(WatchItem.label == "crossbow hunting"))
    assert it is not None and it.query_id is None      # a test copy never adds a saved search
    for path in ("/ui/watch-run", "/ui/watch-automation", "/ui/watch-stop"):
        rr = t.post(path, params=q, data={"item": str(it.id), "allowance": "5", "confirm": "yes"}, headers=h)
        assert rr.status_code == 403 and "quota" in rr.text, path
    page = t.get("/watchlist", params=q, headers=h).text
    assert "Run selected" not in page and "Scheduled watching" not in page
    assert "Write with Claude" not in t.get("/daily-ideas", params=q, headers=h).text
    assert t.post("/ui/alerts/read-all", params=q, headers=h, follow_redirects=False).status_code == 303


def test_tester_allowlist_includes_only_local_phase4_posts():
    from backend.app.services import tester_access as T

    class S:
        tester_can_save = True
    ok = ["/ui/watch", "/ui/watch/3/pause", "/ui/watch/3/resume", "/ui/watch/3/schedule", "/ui/watch/3/delete",
          "/ui/watch-uploads/seen", "/ui/alerts/mark-read", "/ui/alerts/dismiss", "/ui/alerts/prefs",
          "/ui/alerts/read-all", "/ui/daily-ideas/refresh", "/ui/daily-ideas/4/save", "/ui/daily-ideas/4/dismiss",
          "/ui/keyword-families/confirm"]
    closed = ["/ui/watch-run", "/ui/watch-automation", "/ui/watch-stop", "/ui/watch/3/run", "/ui/daily-ideas/4/ai"]
    assert all(T.save_allowed(p, S) for p in ok)
    assert not any(T.save_allowed(p, S) for p in closed)
