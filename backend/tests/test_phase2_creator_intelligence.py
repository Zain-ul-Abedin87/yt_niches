"""Phase 2: creator profile, short recent-video windows and AI Next-Level Ideas.

Every Claude call here goes to a FAKE client. Nothing contacts Anthropic or spends money.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.app.services import ai_assistant as AI
from backend.app.services import creator_profile as CP
from backend.app.services import next_ideas as NI
from backend.app.services import video_lab as VL
from backend.app.services import niche_tables as NT
from backend.app.services.idea_blueprint import build_ideas
from backend.app.services.research_context import build_context
from backend.tests.test_ai_assistant import NOW, _on, _settings
from backend.tests.test_research_context import tc, world  # noqa: F401  (pytest fixtures)


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.setattr(AI, "sdk_installed", lambda: True)
    monkeypatch.setattr(AI, "sleep", lambda s: None)


# ---- recent windows ----------------------------------------------------------------------------
@pytest.mark.parametrize("w,hours", [("1h", 1), ("6h", 6), ("12h", 12), ("24h", 24), ("48h", 48)])
def test_short_windows_exist_in_video_lab_and_niche_tables(w, hours):
    now = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
    start, end = VL.window_bounds(w, now=now)
    assert end - start == timedelta(hours=hours)
    assert NT.VIDEO_WINDOWS[w][1] == timedelta(hours=hours)


def test_video_lab_page_shows_publish_and_collection_time_apart(tc, world):
    r = tc.get("/research/videos", params={"q": "lever action rifle", "window": "6h"})
    assert r.status_code == 200
    assert "Last 6 hours" in r.text and "not today" in r.text


# ---- creator profile ---------------------------------------------------------------------------
def test_profile_is_kept_per_group_and_never_leaks(session):
    CP.save(session, "technology", {"niche": "budget phones", "format": "faceless",
                                    "competitors": "Phone Lab, @phonelab, phone lab", "language": "English"})
    tech = CP.get(session, "technology")
    gun = CP.get(session, "firearms-survival")
    assert tech["niche"] == "budget phones" and tech["competitors"] == ["Phone Lab", "@phonelab"]
    assert gun["niche"] == "" and not CP.is_set(gun)
    assert CP.for_ai(tech) == {"niche": "budget phones", "format": "faceless", "language": "English",
                               "competitors": ["Phone Lab", "@phonelab"]}


def test_profile_refuses_bad_input_and_tester_default_is_all_formats(session):
    with pytest.raises(CP.ProfileError):
        CP.save(session, None, {"format": "viral"})
    with pytest.raises(CP.ProfileError):
        CP.save(session, None, {"format": "faceless", "niche": "x" * 121})
    assert CP.get(session, None)["format"] == "faceless"          # the owner's default
    assert CP.get(session, None, tester=True)["format"] == "all"  # not imposed on testers


def test_profile_page_saves_for_the_current_group(tc, world):
    tc.cookies.set("yti_group", "technology")
    r = tc.post("/ui/profile", data={"niche": "budget phones", "format": "mixed", "audience": "students"},
                follow_redirects=False)
    assert r.status_code == 303 and "Saved" in r.headers["location"]
    page = tc.get("/profile").text
    assert 'value="budget phones"' in page and "Technology" in page and "doesn't connect it" in page
    tc.cookies.set("yti_group", "firearms-survival")
    assert 'value="budget phones"' not in tc.get("/profile").text


# ---- AI next-level ideas -------------------------------------------------------------------------
def _ideas(session, world):
    ctx = build_context(session, "lever action rifle", scope=world["gun"] if "gun" in world else None)
    return build_ideas(session, ctx)


def _answer(nctx, **over):
    ideas = []
    for i in nctx["ideas"]:
        a = {"idea_id": i["idea_id"], "titles": ["Lever guns explained for first-time owners",
                                                 "What nobody tells you about lever actions",
                                                 "Lever action mistakes beginners make"],
             "hook": "You bought a lever gun. Here is what to check first.",
             "thumbnail_concept": "A lever rifle on a bench, text: FIRST CHECK",
             "structure": ["Problem", "Three checks", "Common mistakes", "Wrap-up"],
             "production": ["Voice-over script", "Bench b-roll", "Simple graphics"],
             "viewer": "guess: new lever gun owners",
             "why_it_could_work": "Several stored channels cover it.",
             "evidence_ids": [i["evidence"][0]["id"]] if i["evidence"] else [],
             "difference_from_references": "A checklist instead of a review.",
             "phrases_to_test": ["lever action checklist", "lever gun first steps", "lever rifle care"],
             "limitations": ["Stored data only."], "next_action": "Search the phrases on YouTube by hand."}
        a.update(over)
        ideas.append(a)
    return {"ideas": ideas}


class IdeaClient:
    def __init__(self, answer=None, **over):
        self.calls, self.answer, self.over = [], answer, over
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        ctx = json.loads(kw["messages"][0]["content"].split("\n\n", 1)[1])
        body = self.answer or _answer(ctx, **self.over)
        return SimpleNamespace(stop_reason="end_turn", model=kw["model"],
                               usage=SimpleNamespace(input_tokens=1500, output_tokens=1800),
                               content=[SimpleNamespace(type="text", text=json.dumps(body))])


def test_ideas_context_sends_facts_not_reference_titles_unless_shared(session, world, tmp_path):
    bps = _ideas(session, world)
    assert bps
    prof = {"niche": "lever guns", "format": "faceless", "channel": "", "sub_niches": [], "audience": "",
            "language": "", "country": "", "style": "", "objectives": "", "competitors": []}
    off = NI.build_context(_settings(tmp_path), bps, prof, "faceless")
    assert len(off["ideas"]) <= NI.MAX_IDEAS and off["format"] == "Faceless"
    assert off["creator_profile"] == {"niche": "lever guns", "format": "faceless"}
    assert not any("reference_video_title" in e for i in off["ideas"] for e in i["evidence"])
    on = NI.build_context(_settings(tmp_path, ai_share_youtube_data=True), bps, prof, "faceless")
    assert any("reference_video_title" in e for i in on["ideas"] for e in i["evidence"])


@pytest.mark.parametrize("over,problem", [
    ({"evidence_ids": ["I9-E9"]}, "evidence ids not in the input"),
    ({"titles": ["Only one"]}, "3 to 5 titles"),
    ({"hook": "Watch at https://youtu.be/abc"}, "link"),
    ({"why_it_could_work": "This will go viral"}, "promises"),
    ({"why_it_could_work": "It gets 50,000 searches per month"}, "figure"),
    ({"next_action": "Expect $5 RPM"}, "figure"),
])
def test_ideas_check_refuses_invented_or_unsafe_answers(session, world, tmp_path, over, problem):
    ctx = NI.build_context(_settings(tmp_path), _ideas(session, world), CP.empty(session), "faceless")
    probs = NI.check(_answer(ctx, **over), ctx, [])
    assert probs and any(problem in p for p in probs)
    assert NI.check(_answer(ctx), ctx, []) == []


def test_ideas_check_refuses_copied_titles_and_wrong_order(session, world, tmp_path):
    ctx = NI.build_context(_settings(tmp_path), _ideas(session, world), CP.empty(session), "faceless")
    copied = _answer(ctx, titles=["Henry lever action rifle review", "b title here", "c title here"])
    assert any("too close" in p for p in NI.check(copied, ctx, ["Henry lever action rifle review"]))
    assert NI.check({"ideas": list(reversed(_answer(ctx)["ideas"]))}, ctx, []) if len(ctx["ideas"]) > 1 else True


def test_generate_uses_sonnet_records_cost_and_reuses_the_cache(session, world, tmp_path, sdk):
    s = _on(tmp_path)
    bps = _ideas(session, world)
    fc = IdeaClient()
    r = NI.generate(session, s, bps, group_slug="firearms-survival", client=fc, now=NOW)
    assert r.provider == "anthropic" and r.model == "claude-sonnet-5-5" and len(fc.calls) == 1
    assert set(r.ideas) == {f"I{n}" for n in range(1, min(len(bps), NI.MAX_IDEAS) + 1)}
    assert r.cost_usd > 0
    assert fc.calls[0]["output_config"]["format"]["schema"] is NI.IDEA_SCHEMA
    rows = [json.loads(x) for x in (tmp_path / "ai" / "usage.jsonl").read_text().splitlines()]
    assert rows[-1]["task"] == "ideas" and rows[-1]["status"] == "ok" and rows[-1]["model"] == "claude-sonnet-5-5"
    again = NI.generate(session, s, bps, group_slug="firearms-survival", client=IdeaClient(), now=NOW)
    assert again.cached and again.cost_usd == 0


def test_generate_refuses_a_failing_answer_and_never_stores_it(session, world, tmp_path, sdk):
    s = _on(tmp_path)
    bps = _ideas(session, world)
    r = NI.generate(session, s, bps, group_slug=None, client=IdeaClient(evidence_ids=["X1"]), now=NOW)
    assert r.ideas == {} and "checks" in r.note
    ok = NI.generate(session, s, bps, group_slug=None, client=IdeaClient(), now=NOW)
    assert ok.ideas and not ok.cached


def test_generate_is_off_for_testers_and_when_ai_is_off(session, world, tmp_path, sdk):
    bps = _ideas(session, world)
    fc = IdeaClient()
    assert NI.generate(session, _on(tmp_path), bps, group_slug=None, tester=True, client=fc).ideas == {}
    off = NI.generate(session, _settings(tmp_path), bps, group_slug=None, client=fc)
    assert off.ideas == {} and "isn't available" in off.note and fc.calls == []


def test_ideas_never_route_to_opus_even_when_premium_is_allowed(tmp_path):
    from backend.app.services import ai_finops as F
    s = _on(tmp_path, ai_allow_premium=True)
    assert [m for _, m in F.candidates(s, "ideas")] == ["claude-sonnet-5-5"]
    assert all("opus" not in m for _, m in F.candidates(s, "brief"))


def test_ideas_page_offers_claude_only_to_the_owner(tc, world):
    page = tc.get("/research/ideas", params={"q": "lever action rifle"}).text
    assert "creator profile" in page
    assert "/ui/research/ideas/ai" not in page or "Write the first" in page


def test_ideas_get_enough_output_room_but_never_past_the_hard_cap(tmp_path):
    from backend.app.services import ai_finops as F
    assert F.max_output(_on(tmp_path), "ideas") == 4500
    assert F.max_output(_on(tmp_path), "brief") == 2500          # other tasks unchanged
    assert F.max_output(_on(tmp_path, ai_max_output_tokens=3000), "ideas") == 3000


def test_a_channel_without_stored_uploads_says_so(session, world):
    from backend.tests.test_research_context import _ch
    _ch(session, "Brand New Channel", "@brandnewchannel")
    ctx = build_context(session, "@brandnewchannel")
    assert ctx.seed_channel is not None and any("No uploads of Brand New Channel" in n for n in ctx.notes)


def test_group_research_leaves_out_unclaimed_channels_that_share_one_word(session, world):
    from backend.tests.test_research_context import _ch, _vids
    stray = _ch(session, "Budget Travel Hacks", "@budgettravelhacks")   # in no research group (synthetic)
    _vids(session, stray, ["Budget travel tips for Europe", "Budget travel packing list"], cat="19")
    tech = build_context(session, "budget phone", scope=world["tech"])
    assert all(r.channel.id != stray.id for r in tech.channels) and stray.id not in tech.allowed_channel_ids
    assert any("no research group has claimed" in n for n in tech.notes)
    everywhere = build_context(session, "budget travel")
    assert any(r.channel.id == stray.id for r in everywhere.channels)
