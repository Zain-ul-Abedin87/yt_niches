"""Visual redesign: stat tiles and the raw-value charts on channel pages."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.models import Channel, ChannelSnapshot
from backend.app.services.charts import channel_charts, daily_series, line_chart


def _snap(day, subs, views, hour=12, hidden=False):
    return ChannelSnapshot(collected_at=datetime(2026, 12, day, hour, tzinfo=timezone.utc), subscriber_count=subs,
                           subscriber_count_hidden=hidden, view_count=views, video_count=10)


def test_daily_series_keeps_raw_values_one_per_day():
    snaps = [_snap(1, 100, 1000), _snap(1, 110, 1500, hour=20), _snap(3, 120, 2000), _snap(4, None, 2500)]
    assert [v for _, v in daily_series(snaps, "subscriber_count")] == [110, 120]
    assert [v for _, v in daily_series(snaps, "view_count")] == [1500, 2000, 2500]
    assert daily_series([_snap(2, 50, 1, hidden=True)], "subscriber_count") == []


def test_line_chart_places_values_without_changing_them():
    c = line_chart("x", [(datetime(2026, 12, d).date(), v) for d, v in ((1, 10), (2, 30), (3, 20))])
    assert [p.value for p in c.points] == [10, 30, 20] and (c.lo, c.hi) == (10, 30)
    assert c.points[1].y == c.top_y and c.points[0].y == c.baseline_y  # highest at top, lowest at bottom
    flat = line_chart("x", [(datetime(2026, 12, d).date(), 5) for d in (1, 2)])
    assert flat.top_y < flat.points[0].y < flat.baseline_y
    assert line_chart("x", []).points == []


def test_channel_charts_are_two_separate_charts():
    subs, views = channel_charts([_snap(2, 5, 50), _snap(1, 4, 40)])
    assert [p.value for p in subs.points] == [4, 5] and [p.value for p in views.points] == [40, 50]


@pytest.fixture
def tc():
    return TestClient(create_app(run_migrations=False), base_url="http://127.0.0.1")


def test_channel_page_shows_tiles_and_raw_chart(tc, session):
    tc.post("/ui/privacy/accept")
    ch = Channel(youtube_channel_id="UC" + "c" * 22, title="Chart Test", handle="@charttest",
                 classification="direct_competitor")
    session.add(ch)
    session.flush()
    for s in (_snap(1, 1000, 50000), _snap(2, 1100, 52000)):
        s.channel_id = ch.id
        session.add(s)
    session.commit()
    page = tc.get(f"/channels/{ch.id}").text
    assert '<div class="k">Subscribers</div><div class="v">1,100</div>' in page
    assert "Raw counts by collection day" in page and "<polyline" in page
    assert "2026-12-02: 52,000" in page and "not growth scores" in page
    charts = page.split('<div class="charts">')[1].split("<h2>")[0]
    for word in ("growth", "per day", "average", "%"):
        assert word not in charts


def test_overview_tiles_count_own_rows(tc, session):
    tc.post("/ui/privacy/accept")
    session.add(Channel(youtube_channel_id="UC" + "o" * 22, title="Mine", is_owned=True, classification="owned"))
    session.commit()
    page = tc.get("/").text
    assert '<div class="k">Your channels</div><div class="v">1</div>' in page
    assert "not YouTube figures" in page
