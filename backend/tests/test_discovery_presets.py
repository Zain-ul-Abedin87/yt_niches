"""Discover Channels date presets (Stage 2 spec §6, Milestone C).

Presets 7/14/30/60/90/180/365 fill the raw "created on/after" and "has a video published on/after" filters with
today minus N days. They keep the other filters that are on, drop the page number, mark the one in use, and
add no scores or thresholds. Synthetic data only (FakeYouTube); nothing here is a live API result.
"""
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qsl, urlsplit
import re

from sqlalchemy import select

from backend.app.models import DiscoveryHit, Video
from backend.app.ui import DISCOVERY_PRESET_DAYS
from backend.tests.test_ui import _seed, tc  # noqa: F401  (tc is a fixture)


def _day(n):
    return (datetime.now(timezone.utc).date() - timedelta(days=n)).isoformat()


def _links(page, block_id):
    m = re.search(rf'<span class="muted" id="{block_id}">(.*?)</span>', page, re.S)
    assert m, block_id
    return [(unescape(h), t) for h, t in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', m.group(1))]


def test_every_preset_is_offered_for_both_dates(tc):
    assert DISCOVERY_PRESET_DAYS == (7, 14, 30, 60, 90, 180, 365)
    page = tc.get("/emerging").text
    for block, key in (("created-presets", "created_after"), ("uploaded-presets", "uploaded_after")):
        links = _links(page, block)
        assert [t for _, t in links] == [f"{n} days" for n in DISCOVERY_PRESET_DAYS]
        for (href, _), n in zip(links, DISCOVERY_PRESET_DAYS):
            assert urlsplit(href).path == "/emerging"
            assert dict(parse_qsl(urlsplit(href).query)) == {key: _day(n)}
    # the custom date boxes stay for any other date
    assert 'type="date" name="created_after"' in page and 'type="date" name="uploaded_after"' in page


def test_preset_keeps_other_filters_drops_page_and_marks_current(tc):
    page = tc.get(f"/emerging?status=discovered&sort=title&page=3&uploaded_after={_day(60)}").text
    created = dict(_links(page, "created-presets"))
    href = next(h for h, t in created.items() if t == "14 days")
    q = parse_qsl(urlsplit(href).query)
    assert ("status", "discovered") in q and ("sort", "title") in q and ("uploaded_after", _day(60)) in q
    assert ("created_after", _day(14)) in q and not any(k == "page" for k, _ in q)
    uploaded = _links(page, "uploaded-presets")
    current = [t for _, t in uploaded if t.startswith("<strong>")]
    assert current == ["<strong>60 days</strong>"]
    # replacing a preset never leaves two values for the same filter
    other = next(h for h, t in uploaded if t == "180 days")
    assert [v for k, v in parse_qsl(urlsplit(other).query) if k == "uploaded_after"] == [_day(180)]


def test_uploaded_presets_filter_on_stored_publish_dates(tc, fake, session):
    ch = _seed(tc, fake, session)  # its one stored video was published 3 days ago
    assert ch.title in tc.get(f"/emerging?uploaded_after={_day(7)}").text
    old = datetime.now(timezone.utc) - timedelta(days=100)
    for v in session.scalars(select(Video).where(Video.channel_id == ch.id)):
        v.published_at = old
    for h in session.scalars(select(DiscoveryHit).where(DiscoveryHit.youtube_channel_id == ch.youtube_channel_id)):
        h.video_published_at = old
    session.commit()
    assert ch.title not in tc.get(f"/emerging?uploaded_after={_day(7)}").text
    assert ch.title not in tc.get(f"/emerging?uploaded_after={_day(60)}").text
    assert ch.title in tc.get(f"/emerging?uploaded_after={_day(180)}").text


def test_created_presets_60_and_180(tc, fake, session):
    ch = _seed(tc, fake, session)
    ch.channel_created_at = datetime.now(timezone.utc) - timedelta(days=100)
    session.commit()
    assert ch.title not in tc.get(f"/emerging?created_after={_day(14)}").text
    assert ch.title not in tc.get(f"/emerging?created_after={_day(60)}").text
    assert ch.title in tc.get(f"/emerging?created_after={_day(180)}").text


def test_presets_add_no_derived_words(tc, fake, session):
    _seed(tc, fake, session)
    page = tc.get(f"/emerging?created_after={_day(30)}").text.lower()
    for word in ("growth score", "outlier", "breakout", "viral", "revenue", "rpm"):
        m = re.search(r'id="created-presets">(.*?)</span>', page, re.S)
        assert word not in m.group(1)
