"""F8: rules-made brief titles come from stored evidence first (audience problems you recorded, saved searches
your uploads don't match, wording 2+ other channels use), and say what each one rests on. Templates only fill
the rest and are marked. No AI and no quota anywhere in this file."""
from __future__ import annotations

from datetime import datetime, timezone

from backend.app.config import Settings
from backend.app.models import Video
from backend.app.services import ai_assistant as AI
from backend.app.services.research_workflow import record_audience_problem
from backend.tests.test_research_brief import _setup

NOW = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)


def _s(tmp_path) -> Settings:
    return Settings(ai_state_dir=str(tmp_path / "ai"), _env_file=None)


def _ctx(title="Lever guns"):
    return {"topic": {"title": title, "description": ""}, "audience_notes_from_owner": [],
            "audience_problems_from_owner": [], "evidence_summary": {}}


def test_audience_problem_becomes_a_title_with_its_evidence(session, client, fake, tmp_path):
    _, t = _setup(session, client, fake)
    record_audience_problem(session, t.id, "which caliber should a first lever gun be",
                            match_words="caliber first lever", source_url="https://www.reddit.com/r/guns/x")
    session.commit()
    r = AI.generate_brief(session, _s(tmp_path), "firearms-survival", "Lever guns", now=NOW)
    b = r.brief
    assert b["titles"][0].startswith("Which caliber should a first lever gun be?")
    assert b["title_evidence"][0].startswith("A1: audience problem you recorded (source linked)")
    assert len(b["titles"]) == len(b["hooks"]) == len(b["title_evidence"]) == 7
    assert AI.check_brief(b, AI._stored_titles(session)) == [] and r.warnings == []


def test_old_fixed_templates_are_no_longer_all_seven(session, client, fake, tmp_path):
    _, t = _setup(session, client, fake)
    record_audience_problem(session, t.id, "lever gun jams after cleaning", match_words="jams cleaning")
    session.commit()
    b = AI.generate_brief(session, _s(tmp_path), "firearms-survival", "Lever guns", now=NOW).brief
    old = {"Lever guns: what to check first", "Lever guns explained step by step", "The Lever guns mistakes I'd avoid",
           "Lever guns for beginners: the honest basics", "Is Lever guns worth it? What I found",
           "Lever guns: three things nobody told me", "Before you try Lever guns, watch this"}
    assert set(b["titles"]) != old
    assert "(no source link yet, so a hypothesis)" in b["title_evidence"][0]
    assert any("of 7 titles come from stored evidence" in x for x in b["limitations"])


def test_wording_two_other_channels_use_feeds_titles(session, client, fake, tmp_path):
    from backend.app.services.channels import add_external_channel
    from backend.app.services.research import classify_channel
    w, _ = _setup(session, client, fake)
    fake.add_channel("UCsecondrival00000000001", "secondrival")
    second, _ = add_external_channel(session, client, "@secondrival")
    classify_channel(session, second.id, "direct_competitor", group="firearms-survival", reason="lever guns")
    now = datetime.now(timezone.utc)
    session.add(Video(youtube_video_id="GGGGGGGGGG1", channel_id=w["gun"].id,
                      title="Peep sight install on lever guns", published_at=now))
    session.add(Video(youtube_video_id="RRRRRRRRRR1", channel_id=second.id,
                      title="Peep sight install for lever guns, easy way", published_at=now))
    session.commit()
    b = AI.generate_brief(session, _s(tmp_path), "firearms-survival", "Lever guns", now=NOW).brief
    hits = [(t, e) for t, e in zip(b["titles"], b["title_evidence"]) if e.startswith("Wording other channels use:")]
    assert hits, b["titles"]
    assert "install lever guns" in hits[0][0].lower() and "2 other channels" in hits[0][1]
    assert not AI.copied_titles([h[0] for h in hits], AI._stored_titles(session))


def test_gap_search_and_order_and_copy_guard():
    local = {"audience_problems": [
        {"id": "A1", "problem": "covered one", "your_uploads_with_these_words": [{"x": 1}]},
        {"id": "A2", "problem": "uncovered one", "your_uploads_with_these_words": []}],
        "content_gaps": [{"id": "G1", "query": "lever scope mount", "gap": True},
                         {"id": "G2", "query": "covered search", "gap": False}],
        "observed_phrases": [{"phrase": "how I built a budget bug out bag", "basis": "3 stored titles"}]}
    made = AI.evidence_titles(_ctx(), local, ["How I built a budget bug out bag: what I'd check first"])
    titles = [m[0] for m in made]
    assert titles[0].startswith("Uncovered one") and titles[1].startswith("Covered one")
    assert titles[2] == "Lever scope mount: what I found" and made[2][2].startswith("G1:")
    assert not any("Covered search" in x for x in titles)
    assert not any("bug out bag" in x.lower() for x in titles)          # would copy a stored title
    assert len(made) == 7 and all(m[2] for m in made)
    assert made[-1][2].startswith("Template:")


def test_no_evidence_means_marked_templates_only():
    made = AI.evidence_titles(_ctx("Drones"), {})
    assert len(made) == 7 and all(m[2].startswith("Template:") for m in made)
    assert len({m[0].lower() for m in made}) == 7


def test_page_shows_what_each_title_rests_on(session, client, fake, monkeypatch, tmp_path):
    from backend.app.config import get_settings
    from backend.tests.test_opportunity_evidence import _tc
    _, t = _setup(session, client, fake)
    record_audience_problem(session, t.id, "lever gun jams after cleaning", match_words="jams cleaning")
    session.commit()
    monkeypatch.setenv("YTI_AI_STATE_DIR", str(tmp_path / "ai"))
    get_settings.cache_clear()
    try:
        r = _tc(client, monkeypatch).post("/ui/assistant/brief", data={"group": "firearms-survival",
                                                                       "topic": "Lever guns"})
        page = r.text
    finally:
        get_settings.cache_clear()
    assert r.status_code == 200
    assert "Based on: A1: audience problem you recorded" in page
