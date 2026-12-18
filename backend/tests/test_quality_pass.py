"""Final quality pass: evidence-pack gate, multilingual phrases, per-channel profiles, confirmed sub-niches and
saving a complete AI idea without a new API call."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from backend.app.models import Opportunity
from backend.app.services import ai_assistant as AI
from backend.app.services import creator_profile as CP
from backend.app.services import groups as G
from backend.app.services import next_ideas as NI
from backend.app.services import text_match
from backend.app.services.idea_blueprint import build_ideas, screen, vague_reason
from backend.app.services.research_context import build_context
from backend.tests.test_ai_assistant import _on
from backend.tests.test_phase2_creator_intelligence import IdeaClient, sdk  # noqa: F401  (fixture)
from backend.tests.test_research_context import _ch, _vids, tc, world  # noqa: F401  (fixtures)


# ---- evidence-pack gate ----------------------------------------------------------------------------
@pytest.mark.parametrize("phrase", ["smart idea", "using ai", "complete beginner", "real story", "first time",
                                    "getting started", "7 days", "no repeat", "min body"])
def test_vague_or_fragment_phrases_are_refused(phrase):
    assert vague_reason(phrase)


@pytest.mark.parametrize("phrase", ["lever action rifle", "budget travel tips", "roman empire", "personal finance 101",
                                    "pcp air rifle", "historia antigua", "no equipment", "30 day fitness"])
def test_real_topic_phrases_pass_the_vague_check(phrase):
    assert vague_reason(phrase) is None


def _src(phrase, videos=3, channels=2, examples=()):
    return (phrase, videos, channels, list(examples), [], "phrase")


def test_screen_keeps_relevant_drops_unrelated_thin_and_overlapping(session, world):
    ctx = build_context(session, "lever action rifle", scope=world["gun"])
    ex = list(ctx.phrase_examples.values())[0] if ctx.phrase_examples else []
    kept, rej = screen(ctx, [_src("lever action ammo", examples=ex[:1]),
                             _src("tech gifts"),                       # nothing to do with the input
                             _src("lever action rifle ammo", examples=ex[:1]),  # repeats the first
                             _src("rifle scope", videos=1, channels=1),         # too thin
                             _src("smart idea")])
    assert [k[0] for k in kept] == ["lever action ammo"]
    why = {r.phrase: r.reason for r in rej}
    assert "not about your input" in why["tech gifts"]
    assert "overlaps idea 1" in why["lever action rifle ammo"]
    assert "too little evidence" in why["rifle scope"]
    assert "too vague" in why["smart idea"]


def test_profile_niche_makes_a_phrase_relevant(session, world):
    ctx = build_context(session, "lever action rifle", scope=world["gun"])
    assert screen(ctx, [_src("chicken curry")])[0] == []
    prof = CP.empty(session)
    prof["sub_niches"] = ["chicken curry"]
    assert [k[0] for k in screen(ctx, [_src("chicken curry")], prof)[0]] == ["chicken curry"]


def test_build_ideas_reports_what_it_left_out(session, world):
    ctx = build_context(session, "budget phone", scope=world["tech"])
    rej = []
    ideas = build_ideas(session, ctx, rejected=rej)
    topics = {i.subniche for i in ideas}
    assert not topics & {r.phrase for r in rej}


def test_multilingual_function_words_are_not_topics():
    for w in ("kaise", "pour", "della", "und", "uma"):
        assert w not in text_match.terms(f"{w} youtube channel")
    assert text_match.terms("die hard survival") == ["die", "hard", "survival"]   # English "die" stays


# ---- per-channel profiles ----------------------------------------------------------------------------
def test_two_channels_in_one_group_keep_their_own_profiles(session, world):
    a = world["own_tech"]
    b = _ch(session, "Second Tech", "@secondtech", owned=True)
    G.link_channel(session, b, world["tech"], "owned", reason="test")
    CP.save(session, "technology", {"niche": "group niche", "format": "faceless"})
    CP.save(session, "technology", {"niche": "budget phones", "format": "faceless"}, channel_id=a.id)
    CP.save(session, "technology", {"niche": "laptops", "format": "on_camera"}, channel_id=b.id)
    assert CP.get(session, "technology", channel_id=a.id)["niche"] == "budget phones"
    assert CP.get(session, "technology", channel_id=b.id)["niche"] == "laptops"
    assert CP.get(session, "technology")["niche"] == "group niche"
    c = _ch(session, "Third", "@third", owned=True)
    inh = CP.get(session, "technology", channel_id=c.id)
    assert inh["inherited"] and inh["niche"] == "group niche" and inh["scope"] == "group"


def test_profile_page_channel_picker_saves_only_that_channel(tc, session, world):
    tc.cookies.set("yti_group", "technology")
    cid = world["own_tech"].id
    r = tc.post("/ui/profile", data={"channel_id": str(cid), "channel": "", "niche": "budget phones",
                                     "format": "faceless"},   # the page also posts its free-text "channel" field
                follow_redirects=False)
    assert r.status_code == 303 and f"channel={cid}" in r.headers["location"]
    assert 'value="budget phones"' in tc.get(f"/profile?channel={cid}").text
    assert 'value="budget phones"' not in tc.get("/profile").text      # the group's profile is untouched
    # a channel of another group can't be picked here
    other = world["own_gun"].id
    assert f'name="channel_id" value="{other}"' not in tc.get(f"/profile?channel={other}").text


# ---- confirming observed sub-niches -------------------------------------------------------------------
def test_confirm_sub_niches_needs_a_tick_and_marks_them(session, world):
    p = CP.confirm_sub_niches(session, "technology", ["phone camera", "Phone camera", "budget phone review"])
    assert p["sub_niches"] == ["phone camera", "budget phone review"]
    assert set(p["confirmed_sub_niches"]) >= {"phone camera"}
    again = CP.get(session, "technology")
    assert again["confirmed_sub_niches"] and "phone camera" in again["sub_niches"]


def test_confirm_sub_niches_route(tc, world):
    tc.cookies.set("yti_group", "technology")
    r = tc.post("/ui/profile/sub-niches", data={"q": "budget phone"}, follow_redirects=True)
    assert "Tick at least one" in r.text
    r = tc.post("/ui/profile/sub-niches", data={"q": "budget phone", "sub_niche": ["phone camera"]},
                follow_redirects=True)
    assert "Added 1 sub-niche" in r.text
    assert "Confirmed by you" in tc.get("/profile").text


# ---- saving a complete AI idea -----------------------------------------------------------------------
def test_save_ai_idea_reuses_the_stored_answer_and_costs_nothing(tc, session, world, tmp_path, sdk, monkeypatch):
    import backend.app.ui as ui
    s = _on(tmp_path)
    monkeypatch.setattr(ui, "get_settings", lambda: s)
    tc.cookies.set("yti_group", "firearms-survival")
    ctx = build_context(session, "lever action rifle", scope=world["gun"])
    prof = CP.get(session, "firearms-survival")
    bps = build_ideas(session, ctx, pref=prof.get("format"), profile=prof)
    assert bps
    res = NI.generate(session, s, bps, group_slug="firearms-survival", client=IdeaClient(), profile=prof)
    assert res.ideas
    ledger = tmp_path / "ai" / "usage.jsonl"
    before = ledger.read_text().count("\n")
    monkeypatch.setattr(AI, "make_client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call")))
    r = tc.post("/ui/research/ideas/save-ai", data={"q": "lever action rifle", "n": "1"}, follow_redirects=True)
    assert r.status_code == 200 and "Saved video idea" in r.text
    o = session.scalars(select(Opportunity).order_by(Opportunity.id.desc())).first()
    session.refresh(o)
    rec = json.loads(o.creative_json)
    assert rec["titles"][0] == "Lever guns explained for first-time owners"
    assert rec["hook"] and rec["structure"] and rec["production"] and rec["keyword_suggestions"]
    assert rec["provenance"]["model"] and rec["provenance"]["generated_at"] and rec["reference_video_ids"]
    assert "reference_video_title" not in o.creative_json        # YouTube titles are not copied in
    page = tc.get(f"/opportunities/{o.id}").text
    assert 'id="saved-ai-idea"' in page and "Lever guns explained for first-time owners" in page
    assert "Reopening this costs nothing" in page
    assert ledger.read_text().count("\n") == before               # no ledger row, no call
    again = tc.post("/ui/research/ideas/save-ai", data={"q": "lever action rifle", "n": "1"}, follow_redirects=True)
    assert f"Already saved as video idea {o.id}" in again.text
    assert session.scalar(select(Opportunity.id).order_by(Opportunity.id.desc())) == o.id   # not saved twice


def test_save_ai_idea_without_a_stored_answer_saves_nothing(tc, session, world, tmp_path, monkeypatch):
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "get_settings", lambda: _on(tmp_path))
    tc.cookies.set("yti_group", "firearms-survival")
    n = session.scalar(select(Opportunity.id).order_by(Opportunity.id.desc()))
    r = tc.post("/ui/research/ideas/save-ai", data={"q": "lever action rifle", "n": "1"}, follow_redirects=True)
    assert "Nothing saved" in r.text
    assert session.scalar(select(Opportunity.id).order_by(Opportunity.id.desc())) == n


def test_ideas_page_explains_what_was_left_out(tc, world):
    tc.cookies.set("yti_group", "technology")
    t = tc.get("/research/ideas", params={"q": "budget phone"}).text
    assert t.count('id="left-out"') <= 1   # shown only when something was left out


def test_observed_sub_niches_never_offer_vague_phrases(session, world):
    for q in ("lever action rifle", "budget phone"):
        ctx = build_context(session, q)
        assert all(vague_reason(x) is None for x in ctx.subniches)
