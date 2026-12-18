"""UTubeRadar parity Phase B (B1-B8) and Phase C (competition assessment) regression tests.

MOCKED DATA only: the fake YouTube client and temporary DB from test_milestone_i_audit's `live` fixture
(six saved searches in one job, shaped like the owner's 18 Dec run). In-process HTTP, not a browser, and not
live API validation.

B1 category filtering (family, language, freshness)   B5 market overview (stored counts, labelled lines)
B2 niche cards (videos found, update schedule)         B6 evidence labels (one published set)
B3 first upload date (true first only when complete)   B7 research methodology page
B4 top video (stored snapshots only)                   B8 update frequency (schedule + stale badge)
C  qualitative competition assessment by published rules, no score
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.app.services import niche_insights as NI
from backend.app.services import niche_radar as NR
from backend.app.services import niche_tables as NT
from backend.tests.test_milestone_i_audit import AIR1, AIR2, FIRE, TECH, live  # noqa: F401  (fixture)
from backend.tests.test_research_context import tc  # noqa: F401  (pytest fixture)

FG = {"group": "firearms-survival"}


# ---------------------------------------------------------------- B1 category filtering

def test_built_in_categories_get_an_editorial_family(session):
    cats = {c.slug: c for c in NR.load_categories(session)}
    assert cats[TECH].family == "Tech and science"
    assert cats[FIRE].family == "Vehicles and outdoors"
    assert all(c.family for c in cats.values())
    assert NR.default_family("not a built-in name") == NR.OWN_FAMILY
    assert NR.family_names()[-1] == NR.OWN_FAMILY


def test_custom_category_family_is_kept_on_edit_and_defaults_when_not_given(session):
    c = NR.save_category(session, name="Cast iron cooking", seeds="cast iron skillet")
    assert c.family == NR.OWN_FAMILY
    c = NR.save_category(session, name="Cast iron cooking", seeds="cast iron skillet", slug=c.slug,
                         family="Health and lifestyle")
    assert NR.get_category(session, c.slug).family == "Health and lifestyle"
    NR.save_category(session, name="Cast iron cooking", seeds="cast iron pan", slug=c.slug)   # no family given
    assert NR.get_category(session, c.slug).family == "Health and lifestyle"


def test_explore_filters_by_family(session):
    cards = NR.explore(session, family="Tech and science")
    assert cards and all(k.category.family == "Tech and science" for k in cards)
    assert TECH in {k.category.slug for k in cards} and FIRE not in {k.category.slug for k in cards}


def test_explore_filters_by_channel_language_and_freshness(session, live):
    from backend.app.models import Channel
    from backend.tests.test_milestone_i_audit import DEW
    ch = session.query(Channel).filter_by(youtube_channel_id=DEW).one()
    ch.default_language = "de-DE"                          # the channel's own declared language
    session.commit()
    assert {k.category.slug for k in NR.explore(session, live["tg"], language="de")} == {TECH}
    assert {k.category.slug for k in NR.explore(session, live["fg"], language="de")} == set()
    assert FIRE in {k.category.slug for k in NR.explore(session, live["fg"], language="unknown")}
    fresh = {k.category.slug for k in NR.explore(session, live["fg"], freshness=NR.FRESH_OK)}
    assert FIRE in fresh
    never = {k.category.slug for k in NR.explore(session, live["fg"], freshness=NR.FRESH_NEVER)}
    assert FIRE not in never and never                     # other categories have never been researched


def test_freshness_turns_stale_after_30_days(session, live):
    card = NR.build_card(session, live["fire"], live["fg"])
    last = card.last_researched.replace(tzinfo=timezone.utc) if card.last_researched.tzinfo is None \
        else card.last_researched
    assert card.freshness(last + timedelta(days=NR.STALE_DAYS)) == NR.FRESH_OK
    assert card.freshness(last + timedelta(days=NR.STALE_DAYS + 1)) == NR.FRESH_STALE
    assert NR.build_card(session, NR.get_category(session, "history")).freshness() == NR.FRESH_NEVER


# ---------------------------------------------------------------- B2 niche cards / B8 update frequency

def test_card_counts_every_video_found_and_scheduled_searches(session, live):
    card = NR.build_card(session, live["fire"], live["fg"])
    assert card.n_videos == 6                              # all found videos, not just the 5 examples
    assert len(card.videos) <= 5
    assert card.n_scheduled == 0                           # the live searches were all --schedule manual


def test_niches_page_shows_new_filters_cards_and_methodology_link(session, live, tc):
    t = tc.get("/niches", params=FG).text
    for marker in ('id="niche-family"', 'id="niche-language"', 'id="niche-fresh"',
                   'id="niche-methodology-link"', 'class="niche-updates', "Videos found"):
        assert marker in t, marker
    assert "100 of your daily quota units" not in t
    t = tc.get("/niches", params={**FG, "family": "Tech and science"}).text
    assert f'href="/niches/{TECH}' in t and f'href="/niches/{FIRE}' not in t


# ---------------------------------------------------------------- B3 first upload / B4 top video

def test_first_upload_is_only_called_first_when_stored_history_is_complete(session, live):
    rows = {r.channel.youtube_channel_id: r for r in NT.niche_channels(session, live["fire"], live["fg"]).rows}
    r = rows[AIR1]
    assert r.stored_videos == 2
    r.videos = 2
    assert r.history_complete
    r.videos = 40
    assert not r.history_complete
    r.videos = None
    assert not r.history_complete


def test_top_video_is_the_most_viewed_stored_video(session, live):
    rows = {r.channel.youtube_channel_id: r for r in NT.niche_channels(session, live["fire"], live["fg"]).rows}
    top = rows[AIR1].top_video
    assert top is not None and top.youtube_video_id == "AIRAIRAIR01" and top.views == 81000
    assert rows[AIR2].top_video.youtube_video_id == "AIRAIRAIR03"
    assert NT.top_videos(session, []) == {}


def test_channels_page_labels_first_upload_and_top_video(session, live, tc):
    t = tc.get(f"/niches/{FIRE}/channels", params=FG).text
    assert "First upload / stored uploads" in t and "Top stored video" in t
    assert 'class="first-upload"' in t and 'data-complete="' in t
    assert 'class="top-video"' in t and "among" in t and "stored video" in t


# ---------------------------------------------------------------- B5 overview / B6 labels / C competition

def test_overview_counts_only_stored_rows_with_labels(session, live):
    ov = NI.overview(session, live["fire"], live["fg"])
    assert ov.n_channels == 5 and ov.n_videos == 6 and ov.n_queries_run == 3
    assert sum(n for _, n in ov.bands) + ov.subs_unknown == 5
    assert dict(ov.bands)["100K to 1M"] == 1 and dict(ov.bands)["10K to 100K"] == 1
    assert {k for k, _ in ov.countries} == {"US", "GB", "CA"}
    assert all(line.evidence in NI.LABELS for line in ov.lines)
    assert ov.lines[0].evidence == NI.VERIFIED
    names = [n for n, _ in ov.unavailable]
    assert any("Monthly views" in n for n in names) and any("RPM" in n for n in names)


def test_overview_of_an_unresearched_niche_is_pending_not_invented(session):
    ov = NI.overview(session, NR.get_category(session, "history"))
    assert ov.n_channels == 0 and ov.lines[0].evidence == NI.PENDING
    assert ov.competition.level == "not_enough"


def test_overview_never_counts_the_owners_channels_or_the_other_group(session, live):
    ov = NI.overview(session, live["tech"], live["tg"])
    assert ov.n_channels == 3 and ("DE", 1) in ov.countries


@pytest.mark.parametrize("subs,level", [
    ([5_000_000] * 9, "not_enough"),
    ([2_000_000] * 6 + [50_000] * 4, "large_dominate"),
    ([1_000_000] * 5 + [50_000] * 5, "mixed"),             # exactly half is not "most"
    ([20_000] * 6 + [3_000_000] * 4, "small_present"),
    ([99_999] * 6 + [500_000] * 4, "small_present"),
    ([100_000] * 6 + [500_000] * 4, "mixed"),               # 100K is not "small"
    ([300_000] * 10, "mixed"),
])
def test_competition_levels_follow_the_published_thresholds(subs, level):
    c = NI.assess_competition(subs, 0, 0)
    assert c.level == level and c.level_text == NI.LEVELS[level] and c.evidence == NI.RULES_LABEL
    assert str(len(subs)) in c.reasons[0]


def test_competition_reports_new_channels_without_changing_the_level():
    a = NI.assess_competition([2_000_000] * 10, 0, 10)
    b = NI.assess_competition([2_000_000] * 10, 10, 10)
    assert a.level == b.level == "large_dominate"
    assert "10 of 10" in b.reasons[1]


def test_live_niches_have_too_few_channels_for_an_assessment(session, live):
    assert NI.overview(session, live["fire"], live["fg"]).competition.level == "not_enough"


def test_evidence_labels_are_one_published_set():
    for key in ("verified", "your_input", "editorial", "rules", "estimate", "unavailable", "pending", "stale"):
        d = NI.label(key)
        assert d["key"] == key and d["text"] and d["meaning"]


def test_niche_page_shows_overview_competition_and_unavailable(session, live, tc):
    t = tc.get(f"/niches/{FIRE}", params=FG).text
    for marker in ('id="niche-overview"', 'id="niche-competition"', 'id="competition-level"',
                   'data-level="not_enough"', 'id="niche-unavailable"'):
        assert marker in t, marker
    for banned in ("monthly views:", "RPM:", "estimated revenue", "viral", "trending"):
        assert banned.lower() not in t.lower().split('id="niche-unavailable"')[0].split('id="niche-overview"')[-1]


# ---------------------------------------------------------------- B7 methodology

def test_methodology_page_lists_sources_rules_labels_and_unavailable(tc):
    r = tc.get("/niches/methodology")
    assert r.status_code == 200
    t = r.text
    for sec in ("method-sources", "method-mapping", "method-labels", "method-freshness", "competition",
                "method-unavailable"):
        assert f'id="{sec}"' in t, sec
    for rule in NI.RULES:
        assert rule.split(":")[0][:40].replace("'", "&#39;") in t or rule.split(":")[0][:40] in t
    for key in NI.LABELS:
        assert NI.LABELS[key][0] in t
    assert "1,000,000" in t and "100,000" in t and "30 days" in t


def test_methodology_route_wins_over_a_category_called_methodology(session, tc):
    c = NR.save_category(session, name="Methodology", seeds="research methods")
    session.commit()
    assert c.slug == "methodology-2"
    t = tc.get("/niches/methodology").text
    assert 'id="method-sources"' in t                      # the methodology page, not a niche page
