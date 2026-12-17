"""One-input research start: classification, matching, group separation, no API calls, nothing stored."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend.app.models import Channel, ChannelLabel, DiscoveryQuery, Video
from backend.app.services import groups as G
from backend.app.services.research_context import build_context, classify_input
from backend.app.services.semantic import LexicalBackend, get_backend

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
_n = iter(range(1, 10_000))


def _ch(session, title, handle, *, owned=False, cls="unclassified", desc=""):
    c = Channel(youtube_channel_id="UC" + str(next(_n)).rjust(22, "x"), title=title, handle=handle, description=desc,
                is_owned=owned, classification="owned" if owned else cls,
                tracking_status="owned" if owned else "discovered")
    session.add(c)
    session.flush()
    return c


def _vids(session, ch, titles, *, cat="26", tags=None):
    out = []
    for i, t in enumerate(titles):
        v = Video(youtube_video_id=f"v{next(_n):010d}"[:11], channel_id=ch.id, title=t,
                  published_at=NOW - timedelta(days=i + 1), category_id=cat,
                  tags=json.dumps(tags) if tags else None)
        session.add(v)
        out.append(v)
    session.flush()
    return out


@pytest.fixture
def world(session):
    G.ensure_default_groups(session)
    gun = G.resolve_scope(session, "firearms-survival")
    tech = G.resolve_scope(session, "technology")
    own_gun = _ch(session, "Survival Pulse Zone", "@survivalpulsezone", owned=True)
    own_tech = _ch(session, "FuturesTech", "@futurestech", owned=True)
    G.link_channel(session, own_gun, gun, "owned", reason="test")
    G.link_channel(session, own_tech, tech, "owned", reason="test")
    _vids(session, own_gun, ["Lever action rifle for beginners", "Best survival knife under 50",
                             "Lever action rifle cleaning", "Survival knife sharpening",
                             "Bug out bag checklist", "Rifle scope basics"], cat="26")
    _vids(session, own_tech, ["Budget phone review 2026", "Phone camera test", "Budget phone battery test",
                              "Laptop for students", "Phone camera night mode"], cat="28")
    r1 = _ch(session, "Rifle Bench", "@riflebench")
    r2 = _ch(session, "Lever Gun Life", "@levergunlife")
    G.link_channel(session, r1, gun, "competitor", reason="test")
    _vids(session, r1, ["Henry lever action rifle review", "Lever action rifle ammo test",
                        "Rifle suppressor height over bore", "Survival knife steel"], cat="26")
    _vids(session, r2, ["Lever action rifle ammo comparison", "Rifle suppressor basics for hunters",
                        "Marlin lever action rifle"], cat="26")
    t1 = _ch(session, "Phone Lab", "@phonelab")
    G.link_channel(session, t1, tech, "competitor", reason="test")
    _vids(session, t1, ["Lever action rifle phone mount", "Budget phone review", "Phone camera shootout"], cat="28")
    c1 = _ch(session, "Cocina Rapida", "@cocinarapida")
    c2 = _ch(session, "Weeknight Curry", "@weeknightcurry")
    _vids(session, c1, ["Chicken curry in 20 minutes", "Easy chicken curry for beginners"], cat="26")
    _vids(session, c2, ["Chicken curry meal prep", "Easy chicken curry with rice"], cat="26")
    session.commit()
    return dict(gun=gun, tech=tech, own_gun=own_gun, own_tech=own_tech, r1=r1, r2=r2, t1=t1, c1=c1, c2=c2)


@pytest.mark.parametrize("raw,kind", [
    ("https://www.youtube.com/@riflebench", "channel"),
    ("@riflebench", "channel"),
    ("https://www.youtube.com/channel/UC" + "a" * 22, "channel"),
    ("https://youtu.be/dQw4w9WgXcQ", "video"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "video"),
    ("lever action rifle", "keyword"),
    ("I tested every budget phone under 200 dollars for a month", "title"),
    ("my channel is about budget cooking for students", "description"),
    ("find me channels about chicken curry", "request"),
    ("UCLA football highlights", "keyword"),
])
def test_classify_input(raw, kind):
    assert classify_input(raw).kind == kind


def test_request_strips_lead_words():
    assert classify_input("find me channels about chicken curry").text == "chicken curry"
    assert classify_input("ideas for lever action rifles").text == "lever action rifles"


def test_empty_input_refused():
    with pytest.raises(ValueError):
        classify_input("   ")


def test_keyword_finds_matching_channels_and_suggests_niche_by_wording(session, world):
    ctx = build_context(session, "lever action rifle")
    names = [r.channel.title for r in ctx.channels]
    assert "Rifle Bench" in names and "Lever Gun Life" in names
    assert "Cocina Rapida" not in names
    assert [r.channel.title for r in ctx.own_channels] == ["Survival Pulse Zone"]
    sources = {(n.source, n.name) for n in ctx.niches}
    assert ("user_provided", "lever action rifle") in sources
    gun_s = [n for n in ctx.niches if n.source == "shared_wording" and n.name == world["gun"].name]
    assert gun_s and "Confirm" in gun_s[0].detail
    assert not any(n.source == "shared_wording" and n.name == world["tech"].name for n in ctx.niches)


def test_owned_channel_input_stays_inside_its_group(session, world):
    ctx = build_context(session, "https://www.youtube.com/@survivalpulsezone")
    assert ctx.seed_channel.id == world["own_gun"].id
    assert ctx.role == "owned" and ctx.group.id == world["gun"].id
    titles = [r.channel.title for r in ctx.channels]
    assert "Phone Lab" not in titles  # tech-group channel never mixed into firearms research
    assert "Rifle Bench" in titles
    assert all(not r.channel.is_owned for r in ctx.channels)
    assert any(n.source == "youtube_metadata" for n in ctx.niches)


def test_opportunities_need_two_other_channels_and_skip_own_coverage(session, world):
    ctx = build_context(session, "https://www.youtube.com/@survivalpulsezone")
    phrases = [o.phrase for o in ctx.opportunities]
    assert any("suppressor" in p for p in phrases), phrases
    assert not any(p == "lever action rifle" for p in phrases)  # own uploads use these words
    for o in ctx.opportunities:
        assert o.other_channels >= 2
        assert o.status in ("similar wording in your uploads", "no match found in your uploads")


def test_unknown_channel_offers_priced_lookup_and_calls_nothing(session, world, monkeypatch):
    import httpx

    def boom(*a, **k):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(httpx.Client, "send", boom)
    ctx = build_context(session, "@somechannelnotstored")
    assert ctx.seed_channel is None and not ctx.channels
    assert ctx.lookups and ctx.lookups[0].units == 1


def test_stored_video_input(session, world):
    vid = session.scalar(select(Video).where(Video.title == "Henry lever action rifle review"))
    ctx = build_context(session, f"https://youtu.be/{vid.youtube_video_id}")
    assert ctx.seed_video.id == vid.id and ctx.seed_channel.id == world["r1"].id
    assert ctx.role == "reference"  # classified competitor by the owner
    assert all(r.video.id != vid.id for r in ctx.videos)


def test_new_niche_without_own_channel(session, world):
    ctx = build_context(session, "my channel is about easy chicken curry")
    assert {r.channel.title for r in ctx.channels} >= {"Cocina Rapida", "Weeknight Curry"}
    assert not ctx.opportunities
    assert any("Add your channel" in n for n in ctx.notes)
    assert ctx.input.text == "easy chicken curry" and "channel" not in ctx.terms
    assert all(not set(p.phrase.split()) <= set(ctx.terms) for p in ctx.phrases)  # never echoes the input


def test_scope_keeps_other_group_out(session, world):
    ctx = build_context(session, "phone camera", scope=world["gun"])
    assert "Phone Lab" not in [r.channel.title for r in ctx.channels]
    ctx2 = build_context(session, "phone camera", scope=world["tech"])
    assert "Phone Lab" in [r.channel.title for r in ctx2.channels]


def test_off_topic_channels_listed_last(session, world):
    session.add(ChannelLabel(channel_id=world["r1"].id, label="likely_off_topic", set_by="system"))
    session.commit()
    ctx = build_context(session, "lever action rifle")
    assert ctx.channels[-1].channel.id == world["r1"].id and ctx.channels[-1].off_topic


def test_saved_search_matched(session, world):
    session.add(DiscoveryQuery(query_text="lever action rifles", group_id=world["gun"].id))
    session.add(DiscoveryQuery(query_text="lever action rifle mount", group_id=world["tech"].id))
    session.commit()
    ctx = build_context(session, "lever action rifle", scope=world["gun"])
    assert [q.group_id for q in ctx.saved_searches] == [world["gun"].id]


def test_non_english_input(session, world):
    ctx = build_context(session, "pollo al curry fácil")
    assert ctx.terms and ctx.input.kind == "keyword"


def test_nothing_is_written(session, world):
    def counts():
        return [session.scalar(select(func.count()).select_from(m)) for m in (Channel, Video, ChannelLabel,
                                                                               DiscoveryQuery)]
    before = counts()
    for raw in ("lever action rifle", "@survivalpulsezone", "find chicken curry ideas", "@unknownchannel"):
        build_context(session, raw)
    session.commit()
    assert counts() == before


def test_semantic_backend_is_lexical_and_stores_nothing(monkeypatch):
    b = get_backend("embedding")
    assert isinstance(b, LexicalBackend) and b.stores_derived_data is False
    m = b.rank("glock 19 review", [(1, "Reviewing the Glock19"), (2, "Chicken curry")])
    assert [x.key for x in m] == [1] and m[0].band == "close"


# ---------------------------------------------------------------- the page

@pytest.fixture
def tc(monkeypatch, client):
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


def test_research_page_renders_results_and_remembers_input(tc, world):
    r = tc.get("/research", params={"q": "lever action rifle"})
    assert r.status_code == 200
    t = r.text
    assert "Rifle Bench" in t and "Lever Gun Life" in t and "Cocina Rapida" not in t
    assert "Suggestion from shared wording" in t and "You typed this" in t
    assert "not YouTube search volume" in t
    assert "yti_ctx" in r.headers.get("set-cookie", "")
    again = tc.get("/research")  # cookie brings the last input back
    assert 'value="lever action rifle"' in again.text


def test_research_page_empty_and_start_box(tc, world):
    assert "Research from one input" in tc.get("/research").text
    assert 'action="/research"' in tc.get("/start").text
    assert 'action="/research"' in tc.get("/").text


def test_unknown_channel_shows_cost_and_lookup_runs_only_on_press(tc, fake, session, world):
    fake.add_channel("UC" + "q" * 22, "newref")
    page = tc.get("/research", params={"q": "@newref"}).text
    assert "1 quota unit" in page and 'action="/ui/research/lookup"' in page
    assert session.scalar(select(Channel).where(Channel.handle == "@newref")) is None
    r = tc.post("/ui/research/lookup", data={"q": "@newref"}, follow_redirects=False)
    assert r.status_code == 303 and "/research?q=" in r.headers["location"]
    session.expire_all()
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == "UC" + "q" * 22))
    assert ch is not None and ch.classification == "unclassified" and ch.is_enabled is False


def test_lookup_refuses_plain_text(tc, world):
    r = tc.post("/ui/research/lookup", data={"q": "chicken curry"}, follow_redirects=False)
    assert "Only a channel or video link" in r.headers["location"].replace("%20", " ")


# ---------------------------------------------------------------- regressions found by the demo-DB run (17 Dec)

def test_unlinked_channel_found_by_another_groups_search_stays_out(session, world):
    """A channel with no group link, found only by a technology search, must not show in firearms research."""
    from backend.app.models import DiscoveryEvent
    drone = _ch(session, "Rifle Drone Rookie", "@riflednone")
    _vids(session, drone, ["Lever action rifle drone footage", "Budget drone review"], cat="28")
    session.add(DiscoveryEvent(channel_id=drone.id, youtube_channel_id=drone.youtube_channel_id, method="search",
                               query_text="budget drone review", group_id=world["tech"].id))
    session.commit()
    ctx = build_context(session, "https://www.youtube.com/@survivalpulsezone")
    assert "Rifle Drone Rookie" not in [r.channel.title for r in ctx.channels]
    assert drone.id not in ctx.allowed_channel_ids
    tech = build_context(session, "https://www.youtube.com/@futurestech")
    assert drone.id in tech.allowed_channel_ids


def test_one_shared_filler_word_is_never_a_close_match():
    from backend.app.services.semantic import LexicalBackend
    b = LexicalBackend()
    m = b.rank_any(["demo", "lever action"], [(1, "Demo Unseen Channel"), (2, "Lever action basics"),
                                             (3, "Demo lever review")])
    bands = {x.key: x.band for x in m}
    assert bands[1] == "partial"
    assert bands[2] == "close"
    assert bands[3] == "close"   # two different shared words


def test_channel_name_words_are_not_research_terms_unless_its_uploads_use_them(session, world):
    ch = _ch(session, "Pulse Zone Outdoors", "@pulsezoneoutdoors")
    _vids(session, ch, ["Lever action rifle outdoors", "Survival knife review"], cat="26")
    session.commit()
    ctx = build_context(session, "@pulsezoneoutdoors")
    assert "pulse" not in ctx.terms and "zone" not in ctx.terms
    assert "outdoor" in ctx.terms or "outdoors" in ctx.terms   # its uploads use this name word
    assert "Lever Gun Life" in [r.channel.title for r in ctx.channels]


def test_suggested_live_search_is_a_phrase_not_one_filler_word(session, world):
    for t, title in (("Zork", "zork lever action rifle"), ("Zork two", "lever action rifle with zork"),
                     ("Zork three", "lever rifle tips zork")):
        ch = _ch(session, f"{t} Channel", f"@{t.replace(' ', '').lower()}")
        _vids(session, ch, [title], cat="26")
    session.commit()
    ctx = build_context(session, "lever action rifle")
    assert ctx.phrases and ctx.phrases[0].phrase == "zork"   # one word heads the list here
    assert ctx.lookups and len(ctx.lookups[0].target.split()) >= 2
