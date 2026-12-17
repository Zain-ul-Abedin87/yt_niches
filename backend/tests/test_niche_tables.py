"""Milestone E: niche channel table (spec §12) and niche Video Lab (spec §13).

MOCKED DATA only: a fake YouTube client and a temporary DB. In-process HTTP, not a browser.
Covers hidden vs not-collected counts (never shown as 0), search, numeric and date ranges, sorting, paging,
owned / ignored / not-relevant channels left out, feedback returning to the niche page, time windows,
publish date kept apart from the stats date, bad input, and no derived wording.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest
from sqlalchemy import select

from backend.app.models import Channel, ChannelLabel
from backend.app.services import groups as G
from backend.app.services import niche_radar as NR
from backend.app.services import niche_tables as NT
from backend.tests.test_niche_radar import AR, ES, NOLANG, _ch, _researched_tech


def _cat(session, slug):
    return NR.get_category(session, slug)


def test_channel_rows_keep_hidden_and_missing_apart(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    t = NT.niche_channels(session, _cat(session, cat.slug), G.get_group(session, "technology"))
    assert t.total == 3 and t.n_queries == 1 and t.errors == []
    by = {r.channel.youtube_channel_id: r for r in t.rows}
    assert by[ES].subscribers == 1230 and not by[ES].subscribers_hidden
    assert by[AR].subscribers is None and by[AR].subscribers_hidden
    assert by[NOLANG].subscribers is None and not by[NOLANG].subscribers_hidden
    assert by[ES].language == "es" and by[NOLANG].language == "unknown"
    assert by[ES].examples and by[ES].examples[0][1] == "Mejor robot aspirador"
    assert by[ES].first_found is not None and by[ES].stats_date is not None
    # other group sees nothing
    assert NT.niche_channels(session, _cat(session, cat.slug), G.get_group(session, "firearms-survival")).total == 0


def test_search_ranges_sort_and_paging(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    c, g = _cat(session, cat.slug), G.get_group(session, "technology")
    ids = lambda t: [r.channel.youtube_channel_id for r in t.rows]  # noqa: E731
    assert ids(NT.niche_channels(session, c, g, q="aspirador")) == [ES]          # example video title
    assert ids(NT.niche_channels(session, c, g, q="@arabtech")) == [AR]          # handle, as typed with @
    assert set(ids(NT.niche_channels(session, c, g, q="arabtech"))) == {AR}      # handle / name
    # a subscriber range leaves out hidden and uncollected counts: they can't be checked
    assert ids(NT.niche_channels(session, c, g, min_subs="1000")) == [ES]
    assert ids(NT.niche_channels(session, c, g, max_subs="1000")) == []
    assert ids(NT.niche_channels(session, c, g, min_subs="1,000", max_subs="2000")) == [ES]
    bad = NT.niche_channels(session, c, g, min_subs="lots")
    assert bad.total == 3 and any("Minimum subscribers" in e for e in bad.errors)
    # creation dates: fake channels are all created 2024-03-01
    assert NT.niche_channels(session, c, g, created_after="2024-01-01").total == 3
    assert NT.niche_channels(session, c, g, created_after="2025-01-01").total == 0
    assert any("Created before" in e for e in NT.niche_channels(session, c, g, created_before="31/12/2024").errors)
    assert ids(NT.niche_channels(session, c, g, language="ar")) == [AR]
    assert set(ids(NT.niche_channels(session, c, g, language="unknown"))) == {NOLANG}
    assert ids(NT.niche_channels(session, c, g, sort="subs_desc"))[0] == ES  # missing counts go last
    names = [r.channel.title.casefold() for r in NT.niche_channels(session, c, g, sort="name").rows]
    assert names == sorted(names)
    p1 = NT.niche_channels(session, c, g, sort="name", per_page=2)
    p2 = NT.niche_channels(session, c, g, sort="name", per_page=2, page=2)
    assert (p1.pages, len(p1.rows), len(p2.rows)) == (2, 2, 1) and not set(ids(p1)) & set(ids(p2))
    assert NT.niche_channels(session, c, g, per_page=2, page=99).page == 2
    with pytest.raises(NT.TableError):
        NT.niche_channels(session, c, g, sub_niche="No such sub-niche")


def test_owned_ignored_and_not_relevant_left_out(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    _ch(session, ES).is_owned = True
    _ch(session, AR).tracking_status = "ignored"
    session.add(ChannelLabel(channel_id=_ch(session, NOLANG).id, label="not_relevant"))
    session.commit()
    c, g = _cat(session, cat.slug), G.get_group(session, "technology")
    assert NT.niche_channels(session, c, g).total == 0
    assert NT.niche_videos(session, c, g, window="all") == []


def test_video_lab_windows_dates_and_sort(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    c, g = _cat(session, cat.slug), G.get_group(session, "technology")
    rows = NT.niche_videos(session, c, g, window="all")
    assert {r.youtube_video_id for r in rows} == {"ESESESESES1", "ARARARARAR1", "XXXXXXXXXX1"}
    for r in rows:  # publish date and the date the numbers were collected are two different fields
        assert r.published_at is not None and r.found_at is not None
        if r.snapshot is not None:
            assert r.stats_date is not None and r.stats_date != r.published_at
    assert [r.youtube_video_id for r in NT.niche_videos(session, c, g, window="24h")] == []
    two = {r.youtube_video_id for r in NT.niche_videos(session, c, g, window="7d")}
    assert two == {"ESESESESES1", "ARARARARAR1", "XXXXXXXXXX1"}
    now = datetime.now(timezone.utc)
    later = NT.niche_videos(session, c, g, window="24h", now=now + timedelta(days=-1, hours=12))
    assert {r.youtube_video_id for r in later} <= two
    by_views = NT.niche_videos(session, c, g, window="all", sort="views")
    views = [r.views for r in by_views if r.views is not None]
    assert views == sorted(views, reverse=True)
    newest = NT.niche_videos(session, c, g, window="all", sort="newest")
    pubs = [r.published_at for r in newest]
    assert pubs == sorted(pubs, reverse=True)
    day = (now - timedelta(days=2)).date().isoformat()
    custom = NT.niche_videos(session, c, g, window="custom", start=day, end=day)
    assert {r.youtube_video_id for r in custom} == {"ARARARARAR1"}
    with pytest.raises(NT.TableError, match="start and an end"):
        NT.niche_videos(session, c, g, window="custom", start=day)
    with pytest.raises(NT.TableError, match="on or after"):
        NT.niche_videos(session, c, g, window="custom", start=day, end="2000-01-01")
    with pytest.raises(NT.TableError):
        NT.niche_videos(session, c, g, window="forever")
    for r in rows:  # stored address or nothing: never one built from the video id
        stored = r.video.thumbnail_url if r.video is not None else None
        assert r.thumbnail == (stored or "")
        assert "i.ytimg.com" not in r.thumbnail or stored


# ---------------------------------------------------------------- pages

def test_pages_render_feedback_returns_and_no_derived_words(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    cat, _ = _researched_tech(session, client, fake)
    tc = _tc(client, monkeypatch)
    url = f"/niches/{cat.slug}/channels?group=technology"
    t = tc.get(url)
    assert t.status_code == 200 and 'id="niche-channel-table"' in t.text
    assert t.text.count('class="niche-channel') >= 3
    assert "hidden by the channel" in t.text and "not collected" in t.text
    assert "مكنسة روبوت" in t.text or "Channel arabtech" in t.text
    t2 = tc.get(f"/niches/{cat.slug}/channels?group=technology&min_subs=lots")
    assert t2.status_code == 200 and "Minimum subscribers" in t2.text
    assert tc.get(f"/niches/{cat.slug}/channels?group=technology&sub=Nope").status_code in (200, 303)
    gone = tc.get("/niches/no-such-thing/channels", follow_redirects=False)
    assert gone.status_code == 303

    v = tc.get(f"/niches/{cat.slug}/videos?group=technology&window=all&sort=views")
    assert v.status_code == 200 and 'id="niche-video-table"' in v.text and "ESESESESES1" in v.text
    assert "lifetime" in v.text.lower()
    # the explanatory note names these words; the tables themselves never show one
    tables = (t.text.split('id="niche-channel-table"', 1)[1].split("</table>", 1)[0]
              + v.text.split('id="niche-video-table"', 1)[1].split("</table>", 1)[0])
    low = tables.lower()
    for word in ("viral", "outlier", "per day", "views gained", "breakout score", "rpm", "revenue"):
        assert word not in low
    bad = tc.get(f"/niches/{cat.slug}/videos?group=technology&window=custom&start=2026-01-01")
    assert bad.status_code == 200 and "start and an end" in bad.text
    assert "/keywords/suggestions" not in v.text

    # feedback from the table comes back to the table, and the channel leaves it
    ch = _ch(session, NOLANG)
    r = tc.post("/ui/research/feedback", data={"channel_id": ch.id, "action": "not_relevant", "back": url},
                follow_redirects=False)
    assert r.status_code == 303 and unquote(r.headers["location"]).startswith(f"/niches/{cat.slug}/channels")
    session.expire_all()
    assert NT.niche_channels(session, _cat(session, cat.slug), G.get_group(session, "technology")).total == 2
    # a back address outside the niche pages is ignored
    r = tc.post("/ui/research/feedback", data={"channel_id": ch.id, "action": "relevant_again",
                                                "back": "https://example.com/x"}, follow_redirects=False)
    assert "example.com" not in r.headers["location"]

    # niche page links to both
    p = tc.get(f"/niches/{cat.slug}?group=technology").text
    assert f"/niches/{cat.slug}/videos" in p and f"/niches/{cat.slug}/channels" in p
