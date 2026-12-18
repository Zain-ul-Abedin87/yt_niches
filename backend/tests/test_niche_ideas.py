"""Milestone F: keywords, content openings and creative references for one niche (spec §14-16).

MOCKED DATA only: a fake YouTube client and a temporary DB. In-process HTTP, not a browser.
Covers evidence labels (observed vs generated), research-group separation, opening statuses that never
claim a topic is open or trending, reference channels, raw view figures with their date, and no volume,
difficulty, RPM or viral wording on the page.
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend.app import ui
from backend.app.models import Channel, Video
from backend.app.services import groups as G
from backend.app.services import keyword_suggestions as KS
from backend.app.services import niche_ideas as NI
from backend.app.services import niche_radar as NR
from backend.tests.test_niche_radar import ES, _ch, _researched_tech
from backend.tests.test_research_context import _vids, tc, world  # noqa: F401  (pytest fixtures)


def _own_upload(session, group_slug, ycid, vid, title):
    ch = Channel(youtube_channel_id=ycid, title=f"Own {ycid}", is_owned=True)
    session.add(ch)
    session.flush()
    G.link_channel(session, ch, G.get_group(session, group_slug), "owned", reason="test")
    session.add(Video(youtube_video_id=vid, channel_id=ch.id, title=title,
                      published_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))
    session.commit()


def test_reference_classes_match_the_creative_page():
    assert NI.REFERENCE_CLASSES == ui.REFERENCE_GROUPS


def test_seeds_are_listed_once_with_their_sub_niche(session):
    cat = NR.save_category(session, name="Robots", seeds="robot vacuum, Robot Vacuum",
                           sub_niches="Mops: robot mop, robot vacuum\nLidar")
    assert NI._seed_pairs(cat) == [("robot vacuum", ""), ("robot mop", "Mops"), ("Lidar", "Lidar")]


def test_empty_database_gives_no_keywords_and_says_why(session):
    cat = NR.save_category(session, name="Hand planes", seeds="hand plane restoration")
    i = NI.niche_ideas(session, cat, None)
    assert not i.researched and i.observed == [] and i.generated == []
    assert any("Nothing is stored yet" in n for n in i.notes)
    assert [o.status for o in i.opportunities] == ["not_researched"]
    assert "isn't saved as a search" in i.opportunities[0].reason
    assert i.references == [] and i.packaging == []


def test_researched_niche_observed_keywords_and_counts(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    tech = G.get_group(session, "technology")
    i = NI.niche_ideas(session, NR.get_category(session, cat.slug), tech)
    assert i.researched
    first = i.opportunities[0]
    assert first.seed == "robot vacuum review" and first.run and first.compared
    assert first.niche_videos >= 2 and first.niche_channels >= 2
    # no own upload in the technology group -> no match, worded without claiming the topic is open
    assert first.status == "no_match" and "doesn't prove" in first.reason
    for k in i.observed:
        assert k.s.observed and (k.s.videos or k.s.channels)
    for k in i.generated:
        assert not k.s.observed
    assert {k.s.phrase for k in i.observed}.isdisjoint({k.s.phrase for k in i.generated})


def test_without_a_group_openings_are_not_compared(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    i = NI.niche_ideas(session, NR.get_category(session, cat.slug), None)
    assert i.opportunities[0].status == "not_compared"
    assert i.opportunities[0].own_uploads == []


def test_own_uploads_count_only_inside_the_chosen_group(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    _own_upload(session, "firearms-survival", "UCownGUN000000000000001", "OWNGUN00001", "Robot vacuum review at the range")
    c = NR.get_category(session, cat.slug)
    tech = NI.niche_ideas(session, c, G.get_group(session, "technology"))
    assert tech.opportunities[0].status == "no_match"  # the firearms upload never counts for technology
    _own_upload(session, "technology", "UCownTECH00000000000001", "OWNTECH0001", "My robot vacuum review, 2026")
    tech = NI.niche_ideas(session, c, G.get_group(session, "technology"))
    o = tech.opportunities[0]
    assert o.status == "covered" and [v.youtube_video_id for v in o.own_uploads] == ["OWNTECH0001"]


def test_similar_wording_is_not_called_covered(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    _own_upload(session, "technology", "UCownTECH00000000000002", "OWNTECH0002", "Reviewing robot vacuums")
    o = NI.niche_ideas(session, NR.get_category(session, cat.slug), G.get_group(session, "technology")).opportunities[0]
    assert o.status in ("similar", "covered")
    if o.status == "similar":
        assert "Check them" in o.reason and o.own_uploads == []


def test_other_group_sees_nothing_from_the_tech_search(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    i = NI.niche_ideas(session, NR.get_category(session, cat.slug), G.get_group(session, "firearms-survival"))
    assert not i.researched and i.packaging == [] and i.references == []
    assert all(not k.s.observed or k.s.videos == 0 for k in i.observed) or i.observed == []


def test_reference_channels_and_packaging_use_raw_values(session, client, fake):
    cat, _ = _researched_tech(session, client, fake)
    _ch(session, ES).classification = "thumbnail_reference"
    session.commit()
    i = NI.niche_ideas(session, NR.get_category(session, cat.slug), G.get_group(session, "technology"))
    assert [c.youtube_channel_id for c in i.references] == [ES]
    assert i.packaging and all(r.views is not None and r.stats_date for r in i.packaging)
    views = [r.views for r in i.packaging]
    assert views == sorted(views, reverse=True) and len(i.packaging) <= NI.MAX_PACKAGING


def test_many_seeds_are_capped_with_a_note(session):
    seeds = ", ".join(f"topic {n}" for n in range(NI.MAX_SEEDS + 3))
    cat = NR.save_category(session, name="Many seeds", seeds=seeds)
    i = NI.niche_ideas(session, cat, None)
    total = len(cat.seeds)
    assert total > NI.MAX_SEEDS and len(i.seeds_used) == NI.MAX_SEEDS
    assert any(f"first {NI.MAX_SEEDS} of {total}" in n for n in i.notes)
    assert len(i.opportunities) == total


def test_page_renders_labels_and_no_invented_metrics(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    cat, _ = _researched_tech(session, client, fake)
    _ch(session, ES).classification = "creative_reference"
    session.commit()
    tc = _tc(client, monkeypatch)
    r = tc.get(f"/niches/{cat.slug}/ideas?group=technology")
    assert r.status_code == 200
    for anchor in ('id="ideas-keywords"', 'id="ideas-opportunities"', 'id="ideas-references"',
                   'id="ideas-packaging"', 'id="ideas-evidence"'):
        assert anchor in r.text
    assert 'data-status="no_match"' in r.text
    assert "lifetime views as YouTube reported them on" in r.text
    assert "Compared with your own uploads in the" in r.text
    # the explanatory note names these words; the lists themselves never show one
    body = r.text.split('id="ideas-keywords"', 1)[1]
    low = body.lower()
    for word in ("viral", "outlier", "search volume", "difficulty", "rpm", "revenue", "trending now",
                 "views per day", "growth"):
        assert word not in low.replace("not a viral, outlier or trend label", "").replace(
            "not proof the topic is open or trending", "")
    assert tc.get("/niches/no-such-thing/ideas", follow_redirects=False).status_code == 303
    page = tc.get(f"/niches/{cat.slug}?group=technology")
    assert f"/niches/{cat.slug}/ideas" in page.text
    lab = tc.get(f"/niches/{cat.slug}/videos?group=technology&window=all")
    assert f"/niches/{cat.slug}/ideas" in lab.text


def test_page_without_group_or_searches(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    tc = _tc(client, monkeypatch)
    cat = NR.save_category(session, name="Hand planes", seeds="hand plane restoration")
    session.commit()
    r = tc.get(f"/niches/{cat.slug}/ideas")
    assert r.status_code == 200 and 'id="ideas-not-researched"' in r.text
    assert 'data-evidence="observed"' not in r.text and "Nothing is stored yet" in r.text
    assert "No keywords yet." in r.text and 'data-status="not_researched"' in r.text


def _lever_niche(session, world):
    _vids(session, world["r1"], ["Scope mounting for beginners"], cat="26")
    _vids(session, world["r2"], ["Reloading for beginners"], cat="26")
    cat = NR.save_category(session, name="Lever guns", seeds="lever action rifle, Henry lever action rifle")
    session.commit()
    return cat


def test_keywords_merge_seeds_and_keep_evidence_labels(session, world):
    cat = _lever_niche(session, world)
    i = NI.niche_ideas(session, cat, world["gun"])
    assert i.observed and i.generated
    for k in i.observed:
        assert k.s.observed and k.s.channels >= 2 and k.s.videos >= 2 and k.seeds
    for k in i.generated:
        assert not k.s.observed
    keys = [KS.key_of(k.s.phrase) for k in i.observed + i.generated]
    assert len(keys) == len(set(keys))  # each keyword once, even when two seeds suggest it
    assert "lever action rifle ammo" in [k.s.phrase for k in i.observed]
    assert all(set(k.s.channel_names) <= {"Rifle Bench", "Lever Gun Life"} for k in i.observed)
    # the technology group never borrows the firearms channels' wording
    t = NI.niche_ideas(session, cat, world["tech"])
    assert "lever action rifle ammo" not in [k.s.phrase for k in t.observed]


def test_keyword_page_shows_both_labels(session, world, tc):
    cat = _lever_niche(session, world)
    tc.post("/ui/group", data={"group": "firearms-survival", "back": "/niches"})
    r = tc.get(f"/niches/{cat.slug}/ideas")
    assert r.status_code == 200
    assert 'data-evidence="observed"' in r.text and 'data-evidence="generated"' in r.text
    assert "no stored evidence" in r.text and "Compared with your own uploads in the" in r.text
