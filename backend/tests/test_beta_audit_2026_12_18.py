"""Private-beta audit, 18 Dec 2026: defects found by driving a real browser over live-shaped data.

MOCKED DATA only (fake YouTube transport, temporary DB, in-process HTTP). Every test here fails on the code at
a2faf1e and passes after the fix. Browser evidence: docs/audit/2026-12-18/.

BUG-01 One-input research ignored every channel a saved search found: they are stored with is_enabled=False
       ("don't collect daily") and the research scan only read enabled channels. "ai gadgets 2026" had 25 stored
       results and the page said "Nothing stored matches these words yet". Keyword suggestions, research videos
       and research ideas read the same scan.
BUG-02 Group navigation: a niche page opened with ?group=X showed X's research and X in the selector, but its
       own links (Channels, Video Lab, Ideas, Refresh) carry no ?group=, so the next page fell back to the
       saved choice and showed 0 channels.
BUG-03 A niche researched only in another group said "Not researched yet" instead of where its research is.
BUG-04 Discover Channels had no channel-country filter; "Search region" US kept Canadian, German and Indian
       channels a US-market search returned.
BUG-05 Video Research listed other groups' searches under "Recent searches" and in its stored-video search.
BUG-06 One-input research said a live search costs 100 quota units (it is 1 from the 100-a-day search allowance).
BUG-07 Research phrases were shown as word stems ("gadgets 2026 accessori").
"""
from __future__ import annotations

import re

from sqlalchemy import select

from backend.app.models import Channel
from backend.app.services import groups as G
from backend.app.services import research_context as R
from backend.app.services.discovery import list_emerging
from backend.app.services.video_search import recent_searches
from backend.tests.test_milestone_i_audit import live  # noqa: F401  (pytest fixture)
from backend.tests.test_research_context import tc  # noqa: F401  (pytest fixture)
from backend.tests.test_tester_access import tester_env  # noqa: F401  (pytest fixture)


def test_bug01_search_found_channels_are_researched(session, live):
    found = session.scalars(select(Channel).where(Channel.discovered_at.is_not(None))).all()
    assert found and all(not c.is_enabled for c in found)  # the live shape: never collected daily
    ctx = R.build_context(session, "ai gadgets 2026")
    assert any("AI gadgets" in (v.video.title or "") for v in ctx.videos)
    assert ctx.found_anything
    assert "Nothing stored matches these words yet" not in " ".join(ctx.notes)


def test_bug01_ignored_channels_stay_out_and_groups_stay_apart(session, live):
    ctx = R.build_context(session, "survival gear", scope=live["fg"])
    assert ctx.videos
    ctx_tech = R.build_context(session, "survival gear", scope=live["tg"])
    assert not ctx_tech.videos and not ctx_tech.channels
    for row in ctx.channels:
        row.channel.tracking_status = "ignored"
    session.commit()
    again = R.build_context(session, "survival gear", scope=live["fg"])
    assert not again.channels


def test_bug01_research_page_shows_the_stored_videos(tc, live):
    r = tc.get("/research", params={"q": "ai gadgets 2026"})
    assert r.status_code == 200
    assert "Nothing stored matches these words yet" not in r.text
    assert "AI gadgets on my desk" in r.text


def test_bug02_group_in_the_address_is_kept_for_the_next_page(tc, live):
    tc.post("/ui/group", data={"group": "technology", "back": "/"})
    r = tc.get("/niches/firearms-and-survival", params={"group": "firearms-survival"})
    assert r.status_code == 200
    assert tc.cookies.get("yti_group") == "firearms-survival"
    # The page's own link to its channel table carries no ?group=; it must show the same research.
    assert 'href="/niches/firearms-and-survival/channels"' in r.text
    t = tc.get("/niches/firearms-and-survival/channels").text
    assert re.search(r"\b[1-9]\d* channels?\b", t), "channel table empty after following the overview's link"


def test_bug02_bad_group_in_the_address_changes_nothing(tc, live):
    tc.post("/ui/group", data={"group": "technology", "back": "/"})
    assert tc.get("/niches/technology", params={"group": "no-such-group"}).status_code == 200
    assert tc.cookies.get("yti_group") == "technology"


def test_bug03_niche_researched_elsewhere_says_where(tc, live):
    tc.post("/ui/group", data={"group": "technology", "back": "/"})
    t = tc.get("/niches/firearms-and-survival").text
    assert 'id="research-elsewhere"' in t and "/niches/firearms-and-survival?group=firearms-survival" in t
    # OPEN-01: the Save-search forms stay available but folded away, so nobody re-saves them here by accident.
    assert '<details class="filters" id="niche-seeds-elsewhere">' in t
    assert "Save one of the searches below" not in t
    t = tc.get("/niches/firearms-and-survival/channels").text
    assert "Nothing researched for this category yet" not in t
    assert "/niches/firearms-and-survival/channels?group=firearms-survival" in t
    # A niche researched in the chosen group shows no such notice.
    t = tc.get("/niches/technology").text
    assert 'id="research-elsewhere"' not in t and "niche-seeds-elsewhere" not in t


def test_bug04_channel_country_filter(session, live):
    us = list_emerging(session, country="US")
    assert us and {v.channel.country for v in us} == {"US"}
    de = list_emerging(session, country="de")
    assert de and {v.channel.country for v in de} == {"DE"}
    every = list_emerging(session)
    assert {v.channel.country for v in every} - {"US"}, "fixture needs channels outside the US"
    # A US search region alone still returns other countries: that is why both filters exist.
    region_us = list_emerging(session, region="US")
    assert {v.channel.country for v in region_us} - {"US"}


def test_bug04_country_filter_on_the_page(tc, live):
    t = tc.get("/emerging", params={"country": "US"}).text
    assert "Channel country" in t and "Search market (not channel country)" in t
    countries = re.findall(r"<dt>Country</dt><dd>(\w+|\?)", t)
    assert countries and set(countries) == {"US"}
    bad = tc.get("/emerging", params={"country": "USA1"}).text
    assert "is not a two-letter code" in bad


def test_bug05_video_research_keeps_groups_apart(session, live, tc):
    tech = {q.query_text for q in recent_searches(session, group=live["tg"])}
    fire = {q.query_text for q in recent_searches(session, group=live["fg"])}
    assert "ai gadgets 2026" in tech and "pcp air rifle review" not in tech
    assert "pcp air rifle review" in fire and "ai gadgets 2026" not in fire
    tc.post("/ui/group", data={"group": "technology", "back": "/"})
    t = tc.get("/videos").text
    assert "ai gadgets 2026" in t and "pcp air rifle review" not in t
    t = tc.get("/videos", params={"q": "rifle"}).text
    assert "PCP Air Rifle" not in t
    tc.post("/ui/group", data={"group": "firearms-survival", "back": "/"})
    assert "PCP Air Rifle" in tc.get("/videos", params={"q": "rifle"}).text


def test_bug06_search_cost_wording(tc, live):
    t = tc.get("/research", params={"q": "zzqx underwater basket"}).text
    assert "would cost 100" not in t
    assert "1 of your 100 daily searches" in t


def test_bug07_phrases_use_real_title_wording(session, live):
    from datetime import datetime, timezone
    from backend.app.models import Video
    tw = session.scalars(select(Channel).where(Channel.handle.in_(["@wristtech", "@gadgetdesk"]))).all()
    assert len(tw) == 2
    for i, ch in enumerate(tw):
        session.add(Video(youtube_video_id=f"BATTERYTST{i}", channel_id=ch.id, published_at=datetime.now(timezone.utc),
                          title=f"Smartwatch batteries tested for {7 + i} days"))
    session.commit()
    ctx = R.build_context(session, "smartwatch", scope=live["tg"])
    shown = [p.phrase for p in ctx.phrases]
    assert "batteries tested" in shown, shown
    assert not any("batteri" in p.split() for p in shown), shown


def test_bug08_same_topic_twice_is_refused(session, live, tc):
    from backend.app.models import ResearchTopic
    from backend.app.services.research import ResearchError, create_topic
    create_topic(session, "AI wearables", query_text="ai gadgets 2026", group="technology")
    session.commit()
    import pytest
    with pytest.raises(ResearchError):
        create_topic(session, "ai WEARABLES", group="technology")
    # Same title in another group is a different piece of research.
    create_topic(session, "AI wearables", group="firearms-survival")
    session.commit()
    n = session.scalar(select(__import__("sqlalchemy").func.count()).select_from(ResearchTopic)
                       .where(ResearchTopic.title.ilike("ai wearables")))
    assert n == 2
    r = tc.post("/ui/topics", data={"title": "AI wearables", "group": "technology"}, follow_redirects=True)
    assert "already exists" in r.text


def test_bug09_filter_forms_never_read_a_field_called_method():
    """The Discover Channels filter form has a field named "method", so form.method was that field and
    .toLowerCase() threw on every filter submit. Read the attribute instead."""
    from pathlib import Path
    app = Path(__file__).resolve().parents[1] / "app"
    for f in [app / "static" / "app.js", app / "templates" / "base.html"]:
        text = f.read_text(encoding="utf-8")
        assert '.method || "get"' not in text, f


def test_bug10_ideas_page_has_no_contradicting_evidence_banner(session, live):
    """F11 residue: one seed without evidence put "Too little stored evidence" at the top of the Ideas page,
    above the observed keywords other seeds found. The note now names the seeds that lack evidence."""
    from datetime import datetime, timezone
    from backend.app.models import Video
    from backend.app.services import niche_ideas as NI
    for i, ch in enumerate(session.scalars(select(Channel).where(Channel.handle.in_(["@wristtech", "@gadgetdesk"])))):
        session.add(Video(youtube_video_id=f"GADGETREV{i}", channel_id=ch.id, published_at=datetime.now(timezone.utc),
                          title=f"Smart ring gadget review: battery life {i}"))  # seed word inside one title segment (OPEN-04)
    session.commit()
    res = NI.niche_ideas(session, live["tech"], live["tg"])
    assert res.observed, "fixture should give observed keywords"
    assert not any(n.startswith(("Too little stored evidence", "Nothing stored matches")) for n in res.notes), res.notes
    assert any("smart home devices" in n for n in res.notes), res.notes  # the empty seed is named instead


def test_bug11_security_headers(tc):
    r = tc.get("/privacy")
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("referrer-policy") == "same-origin"


def test_bug12_live_search_offers_what_was_typed(session, live):
    """A typed keyword was offered as a live search of another channel's phrase ("2026 can buy")."""
    from datetime import datetime, timezone
    from backend.app.models import Video
    tw = session.scalars(select(Channel).where(Channel.handle.in_(["@wristtech", "@gadgetdesk"]))).all()
    for i, ch in enumerate(tw):
        session.add(Video(youtube_video_id=f"SMARTBUY{i}", channel_id=ch.id, published_at=datetime.now(timezone.utc),
                          title=f"Smartwatch deals you can buy now, part {i}"))
    session.commit()
    ctx = R.build_context(session, "  smartwatch   2026 ", scope=live["tg"])
    targets = [lk.target for lk in ctx.lookups if "search" in lk.action]
    assert targets == ["smartwatch 2026"], targets


def test_bug13_lockout_ignores_a_caller_chosen_forwarded_address():
    """Rotating the first X-Forwarded-For entry dodged the 10-try lockout; the proxy's own entry is the last one."""
    from types import SimpleNamespace
    from backend.app.services.tester_access import client_key

    def req(fwd):
        return SimpleNamespace(headers={"x-forwarded-for": fwd} if fwd else {}, client=SimpleNamespace(host="127.0.0.1"))

    assert client_key(req("10.0.0.1, 203.0.113.5")) == "203.0.113.5"
    assert client_key(req("10.0.0.2, 203.0.113.5")) == "203.0.113.5"
    assert client_key(req("203.0.113.5")) == "203.0.113.5"
    assert client_key(req("")) == "127.0.0.1"


def test_ux1_testers_never_see_the_missing_api_key_banner(session, client, monkeypatch, tester_env):
    """Every tester page said "No YouTube API key yet", which reads as a broken app; the owner still sees it."""
    from backend.tests.test_tester_access import TUNNEL, _accepted, _auth, _client
    monkeypatch.setenv("YTI_YOUTUBE_API_KEY", "")
    tc = _accepted(_client(client, monkeypatch, TUNNEL))
    for path in ("/", "/niches", "/emerging", "/keywords"):
        r = tc.get(path, headers=_auth())
        assert r.status_code == 200 and "No YouTube API key yet" not in r.text, path
