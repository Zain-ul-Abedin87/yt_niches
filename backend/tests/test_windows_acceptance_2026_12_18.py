"""Regression tests for the fixes made during the Windows acceptance run of 2026-12-18 (commit cb22e18 + fixes).

OPEN-02  channel-country filter in the Video Lab (niche and one-input), including "unknown" for blank countries.
OPEN-04  keyword phrases: no helper-word fragments, no phrase across a title's colon, no odd "did you mean".
OPEN-05/06/08  the opportunity form is plain, open when empty, keeps what was typed; one toggle form per channel.
GI       the remembered research input belongs to one research group and never pre-fills another group's pages.
EVID     keyword evidence: plain error text, typed values kept, group chosen from a list.
NAV      the sidebar keeps every creator page and folds only the extra tools and owner admin.
"""
from __future__ import annotations

import pytest

from backend.app.services import keyword_suggestions as KS
from backend.app.services import research_context as R
from backend.app.services.niche_tables import TableError, country_matches, parse_countries
from backend.tests.test_milestone_i_audit import live  # noqa: F401  (pytest fixture)
from backend.tests.test_research_context import tc  # noqa: F401  (pytest fixture)


# ---- OPEN-02: channel country -------------------------------------------------------------------------------

def test_parse_countries_accepts_unknown_and_rejects_bad_codes():
    assert parse_countries("us, gb") == {"US", "GB"} or set(parse_countries("us, gb")) == {"US", "GB"}
    assert "UNKNOWN" in set(parse_countries("unknown"))
    for bad in ("USA", "1", "U$"):
        with pytest.raises(TableError):
            parse_countries(bad)


def test_country_matches_treats_blank_as_unknown():
    assert country_matches("US", {"US"}) and not country_matches("DE", {"US"})
    assert country_matches(None, {"UNKNOWN"}) and country_matches("", {"UNKNOWN"})
    assert not country_matches(None, {"US"})
    assert country_matches("DE", set())  # no filter keeps everything


def test_niche_video_lab_country_filter_returns_only_that_country(tc, live):
    us = tc.get("/niches/technology/videos", params={"window": "30d", "country": "US", "group": "technology"}).text
    assert "wristtech" in us and "uhrentest" not in us
    de = tc.get("/niches/technology/videos", params={"window": "30d", "country": "DE", "group": "technology"}).text
    assert "uhrentest" in de and "wristtech" not in de
    bad = tc.get("/niches/technology/videos", params={"window": "30d", "country": "USA", "group": "technology"})
    assert bad.status_code == 200 and "unknown" in bad.text.lower()


def test_one_input_video_lab_country_filter(tc, live):
    t = tc.get("/research/videos", params={"q": "smartwatch", "window": "30d", "country": "DE",
                                           "group": "technology"}).text
    assert "Channel country" in t
    assert "wristtech" not in t


# ---- OPEN-04: phrases ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("junk", ["gadgets can actually", "can actually buy", "actually buy 2026", "gadgets feel",
                                  "smart idea useful", "im vergleich", "worth buying", "actually", "under",
                                  "buy 2026", "2026 smartwatch"])
def test_helper_word_fragments_are_junk(junk):
    assert KS.is_junk(junk) or KS.is_generic(junk)


@pytest.mark.parametrize("good", ["smartwatch battery test", "pcp air rifle", "survival gear", "ai gadgets",
                                  "9mm pistol", "12 gauge shotgun"])
def test_real_phrases_survive(good):
    assert not KS.is_junk(good)


def test_phrases_never_cross_a_colon_or_hashtag():
    got = R._phrases("Die besten Smartwatches 2026: Unsere Favoriten in jeder Kategorie! #smartwatch")
    assert not any("2026 unsere" in p or "favoriten in" in p and "kategorie" in p and "2026" in p for p in got)
    assert all("#" not in p for p in got)


# ---- GI: remembered research input per group ----------------------------------------------------------------

def test_remembered_input_stays_in_its_group(tc, live):
    tc.get("/research", params={"q": "Henry lever action rifle review", "group": "firearms-survival"})
    fire = tc.get("/keywords", params={"group": "firearms-survival"}).text
    assert "Henry lever action rifle review" in fire
    tech = tc.get("/keywords", params={"group": "technology"}).text
    assert "Henry lever action rifle review" not in tech
    tech_research = tc.get("/research", params={"group": "technology"}).text
    assert "Henry lever action rifle review" not in tech_research


# ---- EVID: keyword evidence form ----------------------------------------------------------------------------

def test_evidence_without_link_keeps_typed_values_in_plain_words(tc, live):
    r = tc.post("/ui/keyword-evidence", data={"phrase": "best smartwatch 2026", "source_type": "google_trends_relative",
                                              "observation": "rose in November", "value_text": "100",
                                              "group": "technology"}, follow_redirects=False)
    loc = r.headers["location"]
    assert r.status_code == 303 and "add%20a%20link" in loc and "source_url%20is" not in loc
    page = tc.get(loc).text
    assert 'value="rose in November"' in page and 'value="best smartwatch 2026"' in page
    assert '<option value="technology" selected>' in page
    assert 'name="group" placeholder="group slug' not in page


# ---- OPEN-08: opportunity form -------------------------------------------------------------------------------

def test_opportunity_form_is_plain_and_open_when_empty(tc, live):
    t = tc.get("/opportunities", params={"group": "technology"}).text
    assert 'id="new-opportunity" open' in t
    assert "yti research" not in t and "opportunity-add" not in t
    assert "/opportunities/compare" not in t  # compare needs two items


def test_evidence_refs_on_one_line_are_all_read():
    from backend.app.ui import _form_evidence
    got = _form_evidence("video:Mg8-nfL0DUA keyword_evidence:1, audience_question:12")
    assert [(e["kind"], e["ref"], e["source_url"]) for e in got] == [
        ("video", "Mg8-nfL0DUA", None), ("keyword_evidence", "1", None), ("audience_question", "12", None)]
    with_link = _form_evidence("comment:abc:https://www.youtube.com/watch?v=x\nnote:7")
    assert with_link[0]["source_url"] == "https://www.youtube.com/watch?v=x" and with_link[1]["ref"] == "7"
    with pytest.raises(ValueError):
        _form_evidence("justaword")


def test_failed_opportunity_save_keeps_what_was_typed(tc, live):
    r = tc.post("/ui/opportunities", data={"title": "Budget watches", "group": "technology",
                                           "evidence": "video:NOPE_NOT_STORED", "content_angle": "under 200"},
                follow_redirects=False)
    loc = r.headers["location"]
    assert r.status_code == 303 and "Not%20saved" in loc
    page = tc.get(loc).text
    assert 'value="Budget watches"' in page and "video:NOPE_NOT_STORED</textarea>" in page
    assert 'value="under 200"' in page and 'id="new-opportunity" open' in page


# ---- OPEN-06 and NAV -----------------------------------------------------------------------------------------

def test_sidebar_keeps_creator_pages_and_folds_only_extras(tc, live):
    from backend.app.ui import MAIN_SECTIONS, NAV_FOLDED, NAV_GROUPS
    t = tc.get("/", params={"group": "technology"}).text
    for label in MAIN_SECTIONS:
        assert label in t
    assert NAV_FOLDED == ("More tools", "Owner admin")
    assert t.count('<details class="nav-fold"') == len(NAV_FOLDED)
    folded = {lbl for grp, items in NAV_GROUPS if grp in NAV_FOLDED for lbl, *_ in items}
    assert not folded & set(MAIN_SECTIONS)


def test_my_channels_has_one_toggle_form_per_channel(tc, live):
    t = tc.get("/my-channels").text
    assert "cli groups repair" not in t
    import re
    ids = re.findall(r'<form[^>]*id="toggle-(\d+)"', t)
    assert len(ids) == len(set(ids))
    for i in set(re.findall(r'form="toggle-(\d+)"', t)):
        assert i in ids


# ---- did you mean, when a typo still matched something --------------------------------------------------------

def test_did_you_mean_also_when_a_typo_matched_a_channel(session, live):
    from backend.app.services import groups as G
    ks = KS.suggest(session, "wristtech smartwach", scope=G.get_group(session, "technology"))
    assert ks.empty
    assert any("smartwatch" in d for d in ks.did_you_mean), (ks.did_you_mean, ks.notes)
    ok = KS.suggest(session, "smartwatch", scope=G.get_group(session, "technology"))
    assert not ok.did_you_mean


def test_topics_empty_example_matches_the_group(tc, live):
    tech = tc.get("/topics", params={"group": "technology"}).text
    assert "No topics yet" in tech and "rifle" not in tech.lower()
    fire = tc.get("/topics", params={"group": "firearms-survival"}).text
    assert "PCP air rifle" in fire


def test_pages_declare_an_icon_so_browsers_do_not_ask_for_a_missing_favicon(tc, live):
    t = tc.get("/research").text
    assert '<link rel="icon" href="data:image/svg+xml' in t
