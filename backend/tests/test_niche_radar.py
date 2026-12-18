"""Milestone B: Explore Niches (Global Niche Radar). MOCKED DATA only: a fake YouTube client and a temporary DB.

Covers the category library (defaults, add, edit, turn off, reorder, delete, restore), sub-niche parsing,
the three research states, examples taken only from stored rows, owned / ignored / not-relevant channels
left out, group separation, hidden vs missing subscriber counts, the "save a search" action (which never
runs a search), and the pages themselves (in-process HTTP, not a browser).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest
from sqlalchemy import select

from backend.app.models import AppSetting, Channel, ChannelLabel, DiscoveryHit, DiscoveryQuery
from backend.app.services import groups as G
from backend.app.services import niche_radar as NR
from backend.app.services.discovery import add_query, run_discovery

ES = "UC" + "e" * 22   # Spanish-language channel
AR = "UC" + "a" * 22   # Arabic-language channel, hidden subscribers
NOLANG = "UC" + "x" * 22  # no language, no subscriber count
GUNC = "UC" + "k" * 22    # a firearms channel


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ch(session, ycid):
    return session.scalar(select(Channel).where(Channel.youtube_channel_id == ycid))


def _researched_tech(session, client, fake, group="technology"):
    """A custom 'Robot vacuums' category with one run search that found three channels."""
    G.ensure_default_groups(session)
    cat = NR.save_category(session, name="Robot vacuums", description="Cleaning robots",
                           seeds="robot vacuum review", sub_niches="Mops: robot mop\nLidar")
    fake.add_channel(ES, "aspiradoras")
    fake.add_channel(AR, "arabtech", hidden=True)
    fake.add_channel(NOLANG, "nolang", subs=None)
    fake.add_video(ES, "ESESESESES1", 100, _iso(3), title="Mejor robot aspirador")
    fake.add_video(AR, "ARARARARAR1", 50, _iso(2), title="مكنسة روبوت")
    fake.add_video(NOLANG, "XXXXXXXXXX1", 7, _iso(1))
    fake.search_results["robot vacuum review"] = ["ESESESESES1", "ARARARARAR1", "XXXXXXXXXX1"]
    q, _ = add_query(session, "robot vacuum review", niche="Robot vacuums", group=group)
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    session.commit()
    _ch(session, ES).default_language = "es"
    _ch(session, AR).default_language = "ar"
    _ch(session, NOLANG).default_language = None
    session.commit()
    return cat, q


# ---------------------------------------------------------------- library

def test_defaults_cover_the_spec_categories_and_are_editorial_suggestions(session):
    cats = NR.load_categories(session)
    names = [c.name for c in cats]
    for want in ("Technology", "AI", "History", "Documentary", "Science", "Education", "Finance", "Business",
                 "Automotive", "Engineering", "Health", "Fitness", "Entertainment", "Celebrity", "True crime",
                 "Lifestyle", "Luxury", "Geography", "Travel", "Gaming", "Sports"):
        assert want in names
    assert any("Firearms" in n for n in names) and any("Nature" in n for n in names)
    assert all(c.enabled and not c.custom and c.all_seeds() for c in cats)
    assert len({c.slug for c in cats}) == len(cats)
    assert session.get(AppSetting, NR.KEY) is None  # nothing stored until the owner changes something


def test_add_edit_duplicate_and_unicode_names(session):
    c = NR.save_category(session, name="Woodworking", description="Hand tools", seeds="hand plane, chisel",
                         sub_niches="Planes: hand plane, block plane\nJoinery")
    assert c.custom and c.slug == "woodworking" and c.seeds == ["hand plane", "chisel"]
    assert [(s.name, s.seeds) for s in c.sub_niches] == [("Planes", ["hand plane", "block plane"]),
                                                       ("Joinery", ["Joinery"])]
    with pytest.raises(NR.NicheRadarError):
        NR.save_category(session, name="woodWORKING")
    with pytest.raises(NR.NicheRadarError):
        NR.save_category(session, name="   ")
    e = NR.save_category(session, slug="woodworking", name="Woodworking", description="Edited", seeds="")
    assert e.description == "Edited" and e.seeds == ["Woodworking"]  # no seeds -> the name is the seed
    ar = NR.save_category(session, name="تقنية", seeds="مراجعة هاتف")
    assert ar.slug.startswith("c-") and NR.get_category(session, ar.slug).name == "تقنية"
    de = NR.save_category(session, name="Oldtimer & Rennwagen", seeds="Oldtimer Sammlung, Rennwagen Museum")
    assert de.slug == "oldtimer-rennwagen" and "Rennwagen Museum" in de.seeds
    session.commit()
    stored = NR.load_categories(session)
    assert [c.name for c in stored][-3:] == ["Woodworking", "تقنية", "Oldtimer & Rennwagen"]


def test_sub_niche_parsing_limits():
    assert NR.parse_sub_niches("") == []
    assert [s.name for s in NR.parse_sub_niches("A: x\n\n  B  \n")] == ["A", "B"]
    with pytest.raises(NR.NicheRadarError):
        NR.parse_sub_niches("\n".join(f"S{i}" for i in range(NR.MAX_SUB_NICHES + 1)))


def test_turn_off_reorder_delete_and_restore(session):
    first, second = (c.slug for c in NR.load_categories(session)[:2])
    NR.set_enabled(session, first, False)
    assert first not in {k.category.slug for k in NR.explore(session)}
    assert first in {k.category.slug for k in NR.explore(session, show_disabled=True)}
    NR.move(session, second, "up")
    assert [c.slug for c in NR.load_categories(session)[:2]] == [second, first]
    with pytest.raises(NR.NicheRadarError):
        NR.delete_category(session, first)  # suggested categories are turned off, not deleted
    mine = NR.save_category(session, name="Woodworking")
    NR.delete_category(session, mine.slug)
    assert NR.get_category(session, mine.slug) is None
    assert NR.restore_defaults(session) == 0
    stored = [c.to_dict() for c in NR.load_categories(session) if c.slug != first]
    NR._store(session, [NR.Category(**{**d, "sub_niches": [NR.SubNiche(**s) for s in d["sub_niches"]]})
                        for d in stored])
    assert NR.restore_defaults(session) == 1 and NR.get_category(session, first) is not None


# ---------------------------------------------------------------- cards

def test_category_with_no_research_shows_no_numbers(session):
    k = NR.build_card(session, NR.get_category(session, "technology"))
    assert k.status == NR.STATUS_NOT_RESEARCHED and k.status_text == "Not researched yet"
    assert (k.n_queries, k.n_channels, k.channels, k.videos, k.languages, k.last_researched) == (0, 0, [], [], [],
                                                                                              None)
    assert set(k.sub_status.values()) == {NR.STATUS_NOT_RESEARCHED}


def test_saved_but_not_run_search(session):
    G.ensure_default_groups(session)
    cat = NR.save_category(session, name="Robot vacuums", seeds="robot vacuum review", sub_niches="Mops: robot mop")
    add_query(session, "robot mop", niche="Robot vacuums", group="technology")
    session.commit()
    k = NR.build_card(session, NR.get_category(session, cat.slug))
    assert k.status == NR.STATUS_SAVED and k.n_queries == 1 and k.n_queries_run == 0 and k.last_researched is None
    assert k.sub_status == {"Mops": NR.STATUS_SAVED}


def test_researched_card_uses_stored_rows_languages_and_never_zero_for_missing(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    k = NR.build_card(session, NR.get_category(session, cat.slug))
    assert k.status == NR.STATUS_RESEARCHED and k.last_researched is not None and k.n_queries_run == 1
    assert k.n_channels == 3
    assert dict(k.languages) == {"es": 1, "ar": 1, NR.UNKNOWN_LANGUAGE: 1}
    by = {c.youtube_channel_id: c for c in k.channels}
    assert by[ES].subscribers == 1230 and not by[ES].subscribers_hidden
    assert by[AR].subscribers is None and by[AR].subscribers_hidden
    assert by[NOLANG].subscribers is None and not by[NOLANG].subscribers_hidden
    assert {v.youtube_video_id for v in k.videos} == {"ESESESESES1", "ARARARARAR1", "XXXXXXXXXX1"}
    assert any(v.title == "مكنسة روبوت" for v in k.videos)  # Unicode titles kept as stored
    assert k.sub_status == {"Mops": NR.STATUS_NOT_RESEARCHED, "Lidar": NR.STATUS_NOT_RESEARCHED}


def test_owned_ignored_and_not_relevant_channels_are_left_out(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    _ch(session, ES).is_owned = True
    _ch(session, AR).tracking_status = "ignored"
    session.add(ChannelLabel(channel_id=_ch(session, NOLANG).id, label="not_relevant"))
    session.commit()
    k = NR.build_card(session, NR.get_category(session, cat.slug))
    assert k.status == NR.STATUS_RESEARCHED and k.n_channels == 0 and k.channels == [] and k.videos == []
    assert k.languages == []


def test_groups_stay_apart(session, client, fake):
    cat, q = _researched_tech(session, client, fake, group="technology")
    c = NR.get_category(session, cat.slug)
    assert NR.build_card(session, c, G.get_group(session, "technology")).n_channels == 3
    gun = NR.build_card(session, c, G.get_group(session, "firearms-survival"))
    assert gun.status == NR.STATUS_NOT_RESEARCHED and gun.channels == []
    # a firearms search saved under a firearms category never shows on the technology page
    fake.add_channel(GUNC, "gunreviews")
    fake.add_video(GUNC, "KKKKKKKKKK1", 9, _iso(1))
    fake.search_results["lever action review"] = ["KKKKKKKKKK1"]
    f = NR.save_category(session, name="Lever guns", seeds="lever action review")
    fq, _ = add_query(session, "lever action review", niche="Lever guns", group="firearms-survival")
    session.commit()
    run_discovery(session, client, query_ids=[fq.id])
    session.commit()
    fc = NR.get_category(session, f.slug)
    assert NR.build_card(session, fc, G.get_group(session, "technology")).status == NR.STATUS_NOT_RESEARCHED
    assert [x.youtube_channel_id for x in NR.build_card(session, fc, G.get_group(session, "firearms-survival"))
            .channels] == [GUNC]


def test_explore_search_status_and_sort(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    assert [k.category.slug for k in NR.explore(session, q="aspirador")] == []  # titles aren't searched
    assert [k.category.slug for k in NR.explore(session, q="mop")] == [cat.slug]  # sub-niche seeds are
    assert [k.category.slug for k in NR.explore(session, status=NR.STATUS_RESEARCHED)] == [cat.slug]
    assert cat.slug not in {k.category.slug for k in NR.explore(session, status=NR.STATUS_NOT_RESEARCHED)}
    assert NR.explore(session, sort="recent")[0].category.slug == cat.slug
    names = [k.category.name.casefold() for k in NR.explore(session, sort="az")]
    assert names == sorted(names)
    assert NR.explore(session, sort="za")[0].category.name.casefold() == max(names)


# ---------------------------------------------------------------- pages (in-process HTTP, mocked data)

def test_pages_render_and_actions_never_run_a_search(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    tc = _tc(client, monkeypatch)
    r = tc.get("/niches")
    assert r.status_code == 200 and "Explore Niches" in r.text and 'id="niche-technology"' in r.text
    assert "Not researched yet" in r.text
    assert 'href="/niches"' in tc.get("/").text  # in the menu
    cards = r.text.split('id="niche-cards"', 1)[1].lower()
    for word in ("monthly views", "growth", "outlier", "breakout", "rpm", "revenue", "score"):
        assert word not in cards  # the explanatory note names them; the cards never show one
    assert tc.get("/niches/technology").status_code == 200
    gone = tc.get("/niches/no-such-thing", follow_redirects=False)
    assert gone.status_code == 303 and gone.headers["location"].startswith("/niches?")

    r = tc.post("/ui/niches/save", data={"name": "Robot vacuums", "description": "Cleaning robots",
                                          "seeds": "robot vacuum review", "sub_niches": "Mops: robot mop"},
                follow_redirects=False)
    assert r.headers["location"].startswith("/niches/robot-vacuums?")
    dup = tc.post("/ui/niches/save", data={"name": "robot VACUUMS"}, follow_redirects=False)
    assert "already" in unquote(dup.headers["location"]).lower()

    before = fake.calls if hasattr(fake, "calls") else None
    r = tc.post("/ui/niches/robot-vacuums/research?group=technology",
                data={"seed": "robot mop", "region": "US", "language": "en"}, follow_redirects=False)
    msg = unquote(r.headers["location"])
    assert "Nothing ran yet" in msg and "100 daily searches in your YouTube quota" in msg
    session.expire_all()
    q = session.scalar(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "robot mop"))
    assert q is not None and q.last_run_at is None and q.schedule == "manual"
    assert q.group_id == G.get_group(session, "technology").id
    assert session.scalar(select(DiscoveryHit)) is None
    if before is not None:
        assert fake.calls == before
    bad = tc.post("/ui/niches/robot-vacuums/research", data={"seed": "something else"}, follow_redirects=False)
    assert "isn't one of this category's seeds" in unquote(bad.headers["location"])
    assert "Searches saved, not run yet" in tc.get("/niches?group=technology").text
    assert "Searches saved, not run yet" not in tc.get("/niches/robot-vacuums?group=firearms-survival").text

    assert tc.get("/niches?q=vacuum").text.count('class="ccard niche-card') == 1
    tc.post("/ui/niches/robot-vacuums/toggle", follow_redirects=False)
    assert 'id="niche-robot-vacuums"' not in tc.get("/niches").text
    assert 'id="niche-robot-vacuums"' in tc.get("/niches?disabled=1").text
    tc.post("/ui/niches/robot-vacuums/delete", follow_redirects=False)
    assert tc.get("/niches/robot-vacuums", follow_redirects=False).status_code == 303
    r = tc.post("/ui/niches/technology/delete", follow_redirects=False)
    assert "turn it off" in unquote(r.headers["location"]).lower()
    assert "already there" in unquote(tc.post("/ui/niches/restore", follow_redirects=False).headers["location"])


def test_researched_pages_show_raw_values_hidden_and_not_collected(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    cat, q = _researched_tech(session, client, fake)
    tc = _tc(client, monkeypatch)
    for url in ("/niches?group=technology", f"/niches/{cat.slug}?group=technology"):
        t = tc.get(url).text
        assert "Channel aspiradoras" in t and "1,230" in t
        assert "hidden" in t.lower() and "not collected" in t.lower()
        assert "مكنسة روبوت" in t and "ESESESESES1" in t
        assert "es" in t and "unknown" in t
    assert "Channel aspiradoras" not in tc.get(f"/niches/{cat.slug}?group=firearms-survival").text
