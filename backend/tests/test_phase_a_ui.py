"""Phase A dashboard work (A6, A7): raw-value range filters on Emerging Channels, hidden subscriber
counts handled explicitly, the top-bar date range, and the last pages moved onto the design system.
All data is made up inside the test database; nothing calls YouTube."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.models import (
    Channel, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, QuotaUsage, Report, ResearchJob, ResearchNote,
    ResearchTopic,
)
from backend.app.services import groups as G
from backend.app.services.discovery import EMERGING_SORTS, list_emerging
from backend.app.ui import DATED_PAGES, NAV

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    t = TestClient(create_app(run_migrations=False))
    t.post("/ui/privacy/accept")
    return t


def _found(session, title, subs=None, videos=None, hidden=False, created=None, found_days_ago=1, snapshot=True):
    ch = Channel(youtube_channel_id="UC" + re.sub(r"\W", "", title)[:20].ljust(22, "x"), title=title,
                 tracking_status="discovered", discovery_source="search",
                 discovered_at=NOW - timedelta(days=found_days_ago), channel_created_at=created)
    session.add(ch)
    session.flush()
    if snapshot:
        session.add(ChannelSnapshot(channel_id=ch.id, collected_at=NOW, subscriber_count=None if hidden else subs,
                                    subscriber_count_hidden=hidden, view_count=1000, video_count=videos))
    session.commit()
    return ch


@pytest.fixture
def emerging_set(session):
    G.ensure_default_groups(session)
    return {
        "small": _found(session, "Alpha Small", subs=900, videos=12, created=NOW - timedelta(days=100), found_days_ago=3),
        "mid": _found(session, "Bravo Mid", subs=15_000, videos=80, created=NOW - timedelta(days=50), found_days_ago=2),
        "big": _found(session, "Charlie Big", subs=250_000, videos=400, created=NOW - timedelta(days=900), found_days_ago=1),
        "hidden": _found(session, "Delta Hidden", hidden=True, videos=30, found_days_ago=4),
        "fresh": _found(session, "Echo Unseen", snapshot=False, found_days_ago=5),
    }


def _titles(views):
    return [v.channel.title for v in views]


# ---- A6: service ---------------------------------------------------------------------
def test_subscriber_range_uses_the_raw_value_and_leaves_hidden_out_by_default(session, emerging_set):
    assert set(_titles(list_emerging(session, subscribers_min=1000, subscribers_max=20_000))) == {"Bravo Mid"}
    assert set(_titles(list_emerging(session, subscribers_min=200_000))) == {"Charlie Big"}
    # a channel never collected ("?") never matches a range: it isn't 0
    assert "Echo Unseen" not in _titles(list_emerging(session, subscribers_max=1000))
    assert "Delta Hidden" not in _titles(list_emerging(session, subscribers_max=1000))


def test_hidden_subscriber_counts_are_handled_explicitly(session, emerging_set):
    inc = _titles(list_emerging(session, subscribers_min=1000, subscribers_max=20_000, hidden_subscribers="include"))
    assert set(inc) == {"Bravo Mid", "Delta Hidden"}
    assert _titles(list_emerging(session, hidden_subscribers="only")) == ["Delta Hidden"]
    assert "Delta Hidden" not in _titles(list_emerging(session, hidden_subscribers="exclude"))
    # no range and no choice: everything stays listed, hidden included
    assert len(list_emerging(session)) == 5


def test_video_count_range(session, emerging_set):
    assert set(_titles(list_emerging(session, videos_min=20, videos_max=100))) == {"Bravo Mid", "Delta Hidden"}
    assert _titles(list_emerging(session, videos_max=12)) == ["Alpha Small"]
    assert "Echo Unseen" not in _titles(list_emerging(session, videos_min=0))


def test_sorting_is_only_by_record_date_title_or_creation_date(session, emerging_set):
    assert set(EMERGING_SORTS) == {"found", "title", "created"}
    assert _titles(list_emerging(session))[:3] == ["Charlie Big", "Bravo Mid", "Alpha Small"]  # newest found first
    assert _titles(list_emerging(session, sort="title")) == sorted(_titles(list_emerging(session)))
    created = _titles(list_emerging(session, sort="created"))
    assert created[:3] == ["Bravo Mid", "Alpha Small", "Charlie Big"] and set(created[3:]) == {"Delta Hidden", "Echo Unseen"}


# ---- A6: page ------------------------------------------------------------------------
def test_emerging_page_filters_and_shows_hidden_not_zero(tc, session, emerging_set):
    page = tc.get("/emerging?subs_min=1000&subs_max=20000&hidden=include").text
    assert "Bravo Mid" in page and "Delta Hidden" in page and "Charlie Big" not in page
    card = page.split("Delta Hidden")[1].split("</article>")[0]
    assert "hidden" in card and ">0<" not in card
    page = tc.get("/emerging?videos_min=300").text
    assert "Charlie Big" in page and "Bravo Mid" not in page
    assert 'name="videos_min"' in page and 'name="hidden"' in page and 'name="sort"' in page
    # the order menu offers no YouTube count
    menu = page.split('name="sort"')[1].split("</select>")[0].lower()
    assert "subscriber" not in menu and "view" not in menu and "video" not in menu


def test_emerging_page_reports_bad_ranges_instead_of_guessing(tc, session, emerging_set):
    page = tc.get("/emerging?subs_min=abc").text
    assert "Subscribers from must be a whole number" in page and "Charlie Big" in page
    page = tc.get("/emerging?videos_min=500&videos_max=10").text
    assert "is above" in page and "Charlie Big" in page and "Alpha Small" in page
    page = tc.get("/emerging?subs_min=1,000&subs_max=20,000").text  # thousands separators are fine
    assert "Bravo Mid" in page and "Alpha Small" not in page
    assert "Charlie Big" in tc.get("/emerging?sort=subscribers").text  # unknown order falls back


def test_emerging_top_bar_dates_filter_first_found(tc, session, emerging_set):
    from backend.app.models import DiscoveryEvent
    for ch in emerging_set.values():
        session.add(DiscoveryEvent(channel_id=ch.id, youtube_channel_id=ch.youtube_channel_id, method="search",
                                    observed_at=ch.discovered_at))
    session.commit()
    day = (NOW - timedelta(days=2)).date().isoformat()
    page = tc.get(f"/emerging?from={day}&to={day}").text
    assert "Bravo Mid" in page and "Charlie Big" not in page and "Alpha Small" not in page


# ---- A7: date range ------------------------------------------------------------------
def test_date_bar_only_on_dated_pages(tc, session):
    G.ensure_default_groups(session)
    for href, _ in NAV:
        page = tc.get(href).text
        assert ('class="datebar"' in page) == (href in DATED_PAGES), href
    assert set(DATED_PAGES) <= {h for h, _ in NAV}


def _query(session, text, slug):
    g = G.resolve_scope(session, slug)
    q = DiscoveryQuery(query_text=text, group_id=g.id if g else None)
    session.add(q)
    session.flush()
    return q


def test_trends_date_range_and_group_isolation(tc, session):
    G.ensure_default_groups(session)
    gun = _query(session, "lever action", "firearms-survival")
    tech = _query(session, "phone gadgets", "technology")
    for q, title, day in ((gun, "Old Lever Video", 1), (gun, "New Lever Video", 9), (tech, "Tech Video", 9)):
        session.add(DiscoveryHit(query_id=q.id, youtube_video_id="v" + title[:6].replace(" ", ""),
                                 youtube_channel_id="UC" + "z" * 22, video_title=title,
                                 video_published_at=datetime(2026, 12, day, 10, tzinfo=timezone.utc)))
    session.commit()
    page = tc.get("/trends?from=2026-12-05&to=2026-12-31").text
    assert "New Lever Video" in page and "Tech Video" in page and "Old Lever Video" not in page
    assert "Research group" in page  # under All research each row names its group
    page = tc.get("/trends?group=firearms-survival").text
    assert "Lever Video" in page and "Tech Video" not in page
    page = tc.get("/trends?group=technology").text
    assert "Tech Video" in page and "Lever Video" not in page
    page = tc.get("/trends?from=2027-01-01").text
    assert "Nothing in this range." in page


def test_quota_reports_saved_and_automation_filter_by_date(tc, session):
    G.ensure_default_groups(session)
    session.add_all([QuotaUsage(quota_day=date(2026, 12, 1), endpoint="channels.list", calls=1, units=1),
                     QuotaUsage(quota_day=date(2026, 12, 9), endpoint="search.list", calls=1, units=100),
                     Report(report_type="daily_research", title="Early report", body_markdown="x",
                            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc)),
                     Report(report_type="daily_research", title="Late report", body_markdown="x",
                            created_at=datetime(2026, 12, 9, tzinfo=timezone.utc)),
                     ResearchNote(subject_type="general", body="early note", created_at=datetime(2026, 12, 1, tzinfo=timezone.utc)),
                     ResearchNote(subject_type="general", body="late note", created_at=datetime(2026, 12, 9, tzinfo=timezone.utc)),
                     ResearchJob(job_type="early_job", status="succeeded", started_at=datetime(2026, 12, 1, tzinfo=timezone.utc)),
                     ResearchJob(job_type="late_job", status="succeeded", started_at=datetime(2026, 12, 9, tzinfo=timezone.utc))])
    session.commit()
    rng = "from=2026-12-05&to=2026-12-09"
    page = tc.get(f"/quota?{rng}").text
    assert "search.list" in page and "channels.list" not in page.split("Calls by day")[1]
    page = tc.get(f"/reports?{rng}").text
    assert "Late report" in page and "Early report" not in page
    page = tc.get(f"/saved?{rng}").text
    assert "late note" in page and "early note" not in page
    page = tc.get(f"/automation?{rng}").text
    assert "late_job" in page and "early_job" not in page
    # the To day is included in full
    assert "Late report" in tc.get("/reports?to=2026-12-09").text


def test_bad_or_reversed_dates_are_reported_not_guessed(tc, session):
    G.ensure_default_groups(session)
    page = tc.get("/reports?from=12/01/2026").text
    assert "Dates must look like 2026-12-01" in page
    page = tc.get("/reports?from=2026-12-09&to=2026-12-01").text
    assert "From date is after the To date" in page


def test_group_switch_keeps_the_date_range_and_other_filters(tc, session):
    G.ensure_default_groups(session)
    page = tc.get("/trends?niche=x&from=2026-12-01&to=2026-12-09&group=technology").text
    back = re.search(r'name="back" value="([^"]+)"', page).group(1).replace("&amp;", "&")
    assert "from=2026-12-01" in back and "to=2026-12-09" in back and "niche=x" in back and "group=" not in back
    r = tc.post("/ui/group", data={"group": "firearms-survival", "back": back}, follow_redirects=False)
    assert r.status_code == 303
    loc = r.headers["location"]
    assert loc.startswith("/trends?") and "from=2026-12-01" in loc and "to=2026-12-09" in loc and "group=" not in loc
    # the date form itself keeps the group and other filters as hidden fields
    bar = page.split('class="datebar"')[1].split("</form>")[0]
    assert 'name="niche" value="x"' in bar and 'name="group" value="technology"' in bar


def test_saved_notes_follow_the_research_group(tc, session):
    G.ensure_default_groups(session)
    gun = Channel(youtube_channel_id="UC" + "q" * 22, title="Gun Rival", classification="direct_competitor",
                  tracking_status="tracked")
    tech = Channel(youtube_channel_id="UC" + "r" * 22, title="Tech Rival", classification="direct_competitor",
                   tracking_status="tracked")
    session.add_all([gun, tech])
    session.flush()
    G.link_channel(session, gun, "firearms-survival", "competitor")
    G.link_channel(session, tech, "technology", "competitor")
    topic = ResearchTopic(title="Phones", group_id=G.resolve_scope(session, "technology").id)
    session.add(topic)
    session.flush()
    session.add_all([ResearchNote(subject_type="channel", subject_id=gun.id, body="note on gun rival"),
                     ResearchNote(subject_type="channel", subject_id=tech.id, body="note on tech rival"),
                     ResearchNote(subject_type="topic", subject_id=topic.id, body="note on phones topic"),
                     ResearchNote(subject_type="general", body="general idea")])
    session.commit()
    page = tc.get("/saved?group=firearms-survival").text
    assert "note on gun rival" in page and "general idea" in page
    assert "note on tech rival" not in page and "note on phones topic" not in page
    page = tc.get("/saved?group=technology").text
    assert "note on tech rival" in page and "note on phones topic" in page and "note on gun rival" not in page


# ---- A7: design system everywhere ----------------------------------------------------
def test_every_page_uses_the_shared_header_and_theme_switch(tc, session):
    G.ensure_default_groups(session)
    q = _query(session, "lever action", "firearms-survival")
    ch = Channel(youtube_channel_id="UC" + "p" * 22, title="Page Rival", tracking_status="tracked",
                 classification="direct_competitor")
    session.add(ch)
    t = ResearchTopic(title="Kit", query_id=q.id)
    session.add(t)
    session.add(Report(report_type="daily_research", title="A report", body_markdown="# Hi"))
    session.commit()
    rep = session.query(Report).first()
    extra = [f"/keywords/{q.id}", f"/topics/{t.id}", f"/channels/{ch.id}/calendar", f"/channels/{ch.id}/history",
             f"/reports/{rep.id}", "/privacy", "/search?q=x"]
    for href in [h for h, _ in NAV] + extra:
        page = tc.get(href).text
        assert 'class="page-head"' in page or 'class="ch-head' in page, href
        assert "data-theme-toggle" in page and "/static/app.css" in page, href
        body = page.split('<main class="content"')[1]
        assert body.count("<h1") == 1, href


def test_empty_states_on_redesigned_pages(tc, session):
    G.ensure_default_groups(session)
    for path, text in (("/keywords", "No searches yet."), ("/trends", "Nothing yet."), ("/quota", "No API calls recorded yet."),
                       ("/saved", "No notes yet."), ("/automation", "No jobs yet."), ("/creative", "No reference channels yet.")):
        page = tc.get(path).text
        assert 'class="empty"' in page and text in page, path


def test_get_filters_have_a_loading_state(tc):
    js = tc.get("/static/app.js").text
    assert "aria-busy" in js and "Loading…" in js


# ---- demo-data crawl (HTML level; the real-browser version is test_browser_optional.py) ------
GLOBAL_PAGES = {"/groups"}  # lists every group on purpose, each in its own section


def test_demo_data_crawl_keeps_groups_apart_and_owned_channels_owned(tc, session):
    from backend.tests.demo_data import seed
    d = seed(session)
    link = lambda c: f'href="/channels/{c.id}"'  # noqa: E731 (help text names channels, so match links)
    gun = [d["owned"]["spz"], d["owned"]["tsl"], *d["gun_rivals"]]
    tech = [d["owned"]["ft"], *d["tech_rivals"]]
    for href, _ in NAV:
        for slug, banned in (("firearms-survival", tech), ("technology", gun), ("all", [])):
            r = tc.get(f"{href}?group={slug}")
            assert r.status_code == 200, (href, slug)
            if href in GLOBAL_PAGES:
                continue
            body = r.text.split('<main class="content"')[1]
            for c in banned:
                assert link(c) not in body, (href, slug, c.title)
    # the owner's channels are never listed as competitors, emerging channels or references
    for href in ("/competitors", "/emerging", "/creative"):
        body = tc.get(href + "?group=all").text.split('<main class="content"')[1]
        for c in d["owned"].values():
            assert link(c) not in body, (href, c.title)


# ---- 17 Dec filter audit: total channel views range ------------------------------------
def _set_views(session, ch, n):
    ch.snapshots[-1].view_count = n
    session.commit()


def test_total_views_range_uses_the_latest_raw_view_count(session, emerging_set):
    _set_views(session, emerging_set["small"], 5_000)
    _set_views(session, emerging_set["mid"], 2_000_000)
    _set_views(session, emerging_set["big"], 90_000_000)
    _set_views(session, emerging_set["hidden"], 40_000)  # a hidden subscriber count doesn't hide the views
    assert set(_titles(list_emerging(session, views_min=10_000, views_max=5_000_000))) == {"Bravo Mid", "Delta Hidden"}
    assert _titles(list_emerging(session, views_max=5_000)) == ["Alpha Small"]  # the bounds are inclusive
    assert _titles(list_emerging(session, views_min=90_000_000)) == ["Charlie Big"]
    # a channel never collected has no view count: it never matches a range and isn't treated as 0
    assert "Echo Unseen" not in _titles(list_emerging(session, views_min=0))
    assert len(list_emerging(session)) == 5  # no range: nothing left out


def test_total_views_range_on_the_page(tc, session, emerging_set):
    _set_views(session, emerging_set["big"], 90_000_000)
    page = tc.get("/emerging?views_min=1,000,000").text
    assert "Charlie Big" in page and "Bravo Mid" not in page
    assert 'name="views_min"' in page and 'name="views_max"' in page
    page = tc.get("/emerging?views_min=900&views_max=10").text  # from above to: said, and not applied
    assert "Total views: &#39;from&#39; (900) is above &#39;to&#39; (10)" in page and "Charlie Big" in page
    page = tc.get("/emerging?views_min=-5").text
    assert "Total views from can&#39;t be below 0" in page
    page = tc.get("/emerging?views_max=lots").text
    assert "Total views to must be a whole number" in page
