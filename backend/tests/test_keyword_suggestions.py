"""Keyword suggestions on /keywords.

Suggestions come from stored data only: no YouTube call, no AI call. Observed phrases (real wording
from other channels' stored videos) are kept apart from generated ones (built by a rule). Every
suggestion shows the videos and channels behind it, links to /research, can be saved to a keyword
list and marked relevant or not relevant. Counts are stored videos and channels, never search
volume. Groups stay separate, and own or not-relevant channels never feed suggestions.
"""
from __future__ import annotations

import re

import pytest
from sqlalchemy import func, select

from backend.app.models import AppSetting, DiscoveryQuery, KeywordList, KeywordListItem
from backend.app.services import groups as G
from backend.app.services import keyword_suggestions as KS
from backend.tests.test_research_context import _vids, tc, world  # noqa: F401  (pytest fixtures)

ROW = re.compile(r'<tr class="kw-suggestion" data-source="([a-z_]+)">.*?<a class="kw-phrase" '
                 r'href="([^"]+)"[^>]*>([^<]+)</a>', re.S)


def _rows(html: str) -> list[tuple[str, str, str]]:
    """(source, link, phrase) for every suggestion row on the page."""
    return ROW.findall(html)


def _phrases(html: str) -> list[str]:
    return [p for _, _, p in _rows(html)]


def _gun(tc):
    tc.post("/ui/group", data={"group": "firearms-survival", "back": "/keywords"})


@pytest.fixture
def patterns(session, world):
    """Two other gun channels use "for beginners", so the pattern rule has evidence."""
    _vids(session, world["r1"], ["Scope mounting for beginners"], cat="26")
    _vids(session, world["r2"], ["Reloading for beginners"], cat="26")
    session.commit()
    return world


# ---------------------------------------------------------------- service

def test_observed_and_generated_are_separate_and_carry_evidence(session, patterns):
    ks = KS.suggest(session, "lever action rifle", scope=patterns["gun"])
    assert ks.observed and ks.generated
    assert all(s.observed for s in ks.observed)
    assert all(not s.observed for s in ks.generated)
    for s in ks.observed:
        assert s.channels >= 2 and s.videos >= 2 and s.examples and s.channel_names, s
        assert set(s.channel_names) <= {"Rifle Bench", "Lever Gun Life"}
    pats = {s.phrase: s for s in ks.generated if s.source == "generated_pattern"}
    assert "lever action rifle for beginners" in pats, [s.phrase for s in ks.generated]
    p = pats["lever action rifle for beginners"]
    assert p.channels == 2
    assert {v.title for v in p.examples} == {"Scope mounting for beginners", "Reloading for beginners"}
    every = [s.phrase for s in ks.observed + ks.generated]
    assert len(every) == len({KS.key_of(x) for x in every}), every  # no duplicates by word set
    assert "lever action rifle" not in every and "rifle" not in every  # never echoes the input


def test_combination_seen_in_full_counts_as_observed_not_generated(session, world):
    ks = KS.suggest(session, "lever action rifle", scope=world["gun"])
    obs = {s.phrase: s for s in ks.observed}
    assert "lever action rifle ammo" in obs, list(obs)  # two other channels use all four words
    assert "lever action rifle ammo" not in [s.phrase for s in ks.generated]


def test_generic_and_fragment_phrases_dropped(session, world):
    phrases = [s.phrase for s in (lambda k: k.observed + k.generated)(KS.suggest(session, "chicken curry"))]
    assert "easy chicken curry" in phrases
    assert "easy" not in phrases
    assert KS.is_generic("video") and KS.is_generic("2026") and KS.is_generic("easy")
    assert not KS.is_generic("suppressor")


def test_own_and_not_relevant_channels_never_feed_suggestions(session, world):
    ks = KS.suggest(session, "lever action rifle", scope=world["gun"])
    every = ks.observed + ks.generated
    assert every
    assert not any("cleaning" in s.phrase for s in every)  # only in the owner's uploads
    assert not any("Survival Pulse Zone" in s.channel_names for s in every)
    G.set_labels(session, world["r2"], add=("not_relevant",), reason="test")
    session.commit()
    ks2 = KS.suggest(session, "lever action rifle", scope=world["gun"])
    assert not any("Lever Gun Life" in s.channel_names for s in ks2.observed + ks2.generated)
    assert not any("ammo" in s.phrase for s in ks2.observed)  # no longer shared by two channels


def test_technology_and_firearms_stay_separate(session, world):
    tech = KS.suggest(session, "lever action rifle", scope=world["tech"])
    assert not tech.observed and not tech.generated
    assert tech.notes
    gun = KS.suggest(session, "budget phone", scope=world["gun"])
    assert not any("phone" in s.phrase for s in gun.observed + gun.generated)


def test_empty_database(session):
    ks = KS.suggest(session, "lever action rifle")
    assert ks.empty and ks.stored_videos == 0
    assert any("Nothing is stored yet" in n for n in ks.notes), ks.notes


def test_spelling_mistake_offers_did_you_mean(session, world):
    ks = KS.suggest(session, "levr acton", scope=world["gun"])
    assert ks.empty and "lever action" in ks.did_you_mean


def test_wording_in_one_group_is_not_ambiguous(session, world):
    assert not KS.suggest(session, "chicken curry").ambiguous_groups
    assert not KS.suggest(session, "survival knife").ambiguous_groups


def test_feedback_is_per_group(session, world):
    gun, tech = world["gun"], world["tech"]
    KS.set_feedback(session, gun, "rifle suppressor", "not_relevant")
    KS.set_feedback(session, gun, "action rifle ammo", "relevant")
    session.commit()
    fb = KS.feedback_for(session, gun)
    assert fb[KS.key_of("rifle suppressor")] == "not_relevant" and fb[KS.key_of("action rifle ammo")] == "relevant"
    assert KS.feedback_for(session, tech) == {}
    ks = KS.suggest(session, "@survivalpulsezone", scope=gun)
    assert "rifle suppressor" in [s.phrase for s in ks.hidden]
    shown = ks.observed + ks.generated
    assert "rifle suppressor" not in [s.phrase for s in shown]
    first = (ks.observed or ks.generated)[0]
    assert first.phrase == "action rifle ammo" and first.feedback == "relevant"  # relevant sorts first
    KS.set_feedback(session, gun, "rifle suppressor", "clear")
    assert KS.key_of("rifle suppressor") not in KS.feedback_for(session, gun)
    with pytest.raises(ValueError):
        KS.set_feedback(session, gun, "x", "delete everything")


def test_save_to_list_dedupes_and_refuses_other_group(session, world):
    kl, added = KS.save_to_list(session, "rifle ammo", group=world["gun"], new_list="Gun keywords",
                                kind="related", source="observed")
    assert added and kl.group_id == world["gun"].id
    kl2, added2 = KS.save_to_list(session, "Rifle  Ammo", group=world["gun"], list_id=kl.id)
    assert kl2.id == kl.id and not added2
    assert session.scalar(select(func.count()).select_from(KeywordListItem)
                          .where(KeywordListItem.list_id == kl.id)) == 1
    with pytest.raises(ValueError):
        KS.save_to_list(session, "phone mount", group=world["tech"], list_id=kl.id)
    with pytest.raises(ValueError):
        KS.save_to_list(session, "  ", group=world["gun"], list_id=kl.id)


def test_no_fabricated_metrics_in_reasons(session, patterns):
    ks = KS.suggest(session, "lever action rifle", scope=patterns["gun"])
    for s in ks.observed + ks.generated:
        low = s.basis.lower()
        for bad in ("search volume", "difficulty", "competition score", "trending", "viral", "growth"):
            assert bad not in low, (bad, s.basis)


# ---------------------------------------------------------------- the page

def test_page_without_seed_shows_pointer_and_quick_buttons(tc, world):
    _gun(tc)
    t = tc.get("/keywords").text
    assert 'id="kw-suggestions"' in t
    assert "Type a topic above" in t and 'class="kw-suggestion"' not in t
    assert "From your channel Survival Pulse Zone" in t
    assert "From your channel FuturesTech" not in t  # other group's channel not offered


def test_page_typed_seed_shows_observed_generated_and_click_to_research(tc, patterns):
    _gun(tc)
    r = tc.get("/keywords", params={"seed": "lever action rifle"})
    assert r.status_code == 200
    t = r.text
    rows = _rows(t)
    assert {src for src, _, _ in rows} >= {"observed_title", "generated_pattern"}, rows
    assert t.index("<h3>Observed") < t.index("<h3>Generated")
    assert all(link.startswith("/research?q=") for _, link, _ in rows)
    assert "lever action rifle for beginners" in [p for _, _, p in rows]
    assert "No YouTube search or AI ran" in t and "no search volume, difficulty or competition score" in t
    assert "Rifle Bench" in t and "Lever Gun Life" in t  # evidence channels shown
    assert "Cocina Rapida" not in t and "Phone Lab" not in t
    assert "yti_ctx" in r.headers.get("set-cookie", "")  # typed seed becomes the research input


def test_page_uses_last_research_input(tc, world):
    _gun(tc)
    assert tc.get("/research", params={"q": "lever action rifle"}).status_code == 200
    t = tc.get("/keywords").text
    assert 'your last <a href="/research">research</a> input' in t
    assert any("ammo" in p for p in _phrases(t))


def test_page_feedback_hides_shows_again_and_marks_relevant(tc, world):
    _gun(tc)
    seed = "lever action rifle"
    assert "lever action rifle ammo" in _phrases(tc.get("/keywords", params={"seed": seed}).text)
    r = tc.post("/ui/keywords/suggestion/feedback",
                data={"phrase": "lever action rifle ammo", "action": "not_relevant", "seed": seed}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/keywords?seed=")
    t = tc.get(r.headers["location"]).text
    assert "lever action rifle ammo" not in _phrases(t) and "hidden as not relevant" in t
    tc.post("/ui/keywords/suggestion/feedback", data={"phrase": "lever action rifle ammo", "action": "clear", "seed": seed})
    assert "lever action rifle ammo" in _phrases(tc.get("/keywords", params={"seed": seed}).text)
    tc.post("/ui/keywords/suggestion/feedback", data={"phrase": "lever action rifle ammo", "action": "relevant", "seed": seed})
    t = tc.get("/keywords", params={"seed": seed}).text
    assert _phrases(t)[0] == "lever action rifle ammo" and "you marked relevant" in t


def test_page_save_to_new_then_existing_list(tc, session, world):
    _gun(tc)
    seed = "lever action rifle"
    r = tc.post("/ui/keywords/suggestion/save",
                data={"phrase": "lever action rifle ammo", "list_id": "", "new_list": "Gun ideas", "kind": "related",
                      "source": "observed", "seed": seed}, follow_redirects=False)
    assert r.status_code == 303
    assert "saved to Gun ideas" in tc.get(r.headers["location"]).text
    session.expire_all()
    kl = session.scalar(select(KeywordList).where(KeywordList.name == "Gun ideas"))
    assert kl is not None and kl.group_id == world["gun"].id
    r = tc.post("/ui/keywords/suggestion/save", data={"phrase": "lever action rifle ammo", "list_id": str(kl.id), "seed": seed})
    assert "already in Gun ideas" in r.text
    assert "in Gun ideas" in tc.get("/keywords", params={"seed": seed}).text


def test_page_get_writes_nothing_and_calls_no_youtube(tc, session, patterns, monkeypatch):
    from backend.app.collectors.youtube_client import YouTubeClient

    def _refuse(*a, **k):
        raise AssertionError("no YouTube call when suggesting keywords")
    monkeypatch.setattr(YouTubeClient, "__init__", _refuse)
    _gun(tc)

    def counts():
        session.expire_all()
        return tuple(session.scalar(select(func.count()).select_from(m))
                     for m in (DiscoveryQuery, KeywordList, KeywordListItem, AppSetting))
    before = counts()
    for seed in ("lever action rifle", "@survivalpulsezone", "levr acton", "chicken curry", ""):
        assert tc.get("/keywords", params={"seed": seed} if seed else None).status_code == 200
    assert counts() == before


def test_page_typo_offers_link(tc, world):
    _gun(tc)
    t = tc.get("/keywords", params={"seed": "levr acton"}).text
    assert re.search(r'class="kw-dym" href="/keywords\?seed=lever(\+|%20)action"', t), t[-3000:]


def test_page_empty_database(tc):
    assert "Nothing is stored yet" in tc.get("/keywords", params={"seed": "anything"}).text


def test_seed_longer_than_cap_is_cut(tc, world):
    tc.cookies.set("yti_ctx", "lever action rifle " + "x" * 400)
    assert tc.get("/keywords").status_code == 200
    assert tc.get("/keywords", params={"seed": "y" * 900}).status_code == 200


def test_pattern_evidence_ignores_unrelated_channels(session, patterns):
    # "Easy chicken curry for beginners" (a cooking channel) must not count for a firearms pattern
    ks = KS.suggest(session, "lever action rifle", scope=patterns["gun"])
    p = next(s for s in ks.generated if s.phrase == "lever action rifle for beginners")
    assert "Cocina Rapida" not in p.channel_names and set(p.channel_names) == {"Rifle Bench", "Lever Gun Life"}


def test_typed_keyword_suggestions_stay_on_its_subject(session, patterns):
    ks = KS.suggest(session, "lever action rifle", scope=patterns["gun"])
    seed = {"lever", "action", "rifl"}
    for s in ks.observed + ks.generated:
        k = set(KS.key_of(s.phrase).split())
        assert "rifl" in k or len(k & seed) >= 2, s.phrase
    # one wording per idea: no two suggestions add the same new words to the input
    extras = [frozenset(set(KS.key_of(s.phrase).split()) - seed) for s in ks.observed + ks.generated]
    assert len(extras) == len(set(extras)), [s.phrase for s in ks.observed + ks.generated]


def test_loose_one_word_overlap_is_not_a_suggestion(session, world):
    # a title that shares only "budget" with the input is not a keyword for "budget knife"
    ks = KS.suggest(session, "budget knife", scope=world["gun"])
    assert all("knife" in s.phrase for s in ks.observed + ks.generated), [s.phrase for s in ks.observed]
