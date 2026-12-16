"""User-data export version 2: saved briefs, keyword evidence and opportunities travel with the
owner's other research, keep their links, never carry expired API data, and old files still import."""
from __future__ import annotations

import json
from datetime import date

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db import Base
from backend.app.models import KeywordEvidence, Opportunity, ResearchGroup, SavedBrief
from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.app.services.user_data import export_user_data, import_user_data
from backend.tests.test_groups_phase2 import FUT, SPZ
from backend.tests.test_research_workflow import _fp, _setup, _titles


def _fresh():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    return eng, sessionmaker(bind=eng, expire_on_commit=False)()


def _world(session, client, fake):
    w, t = _setup(session, client, fake)
    prob = W.record_audience_problem(session, t.id, "Viewers can't tell which scope suits a lever gun",
                                     match_words="lever action", source_url="https://example.com/forum/1")
    session.commit()
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="See V1.", titles=_titles(["V1"]), target_channel=SPZ)
    sb.status = "reviewed"
    sb.owner_note = "good one"
    I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                              observation="Interest rose in November (relative, 0-100 scale)",
                              group="firearms-survival", region_code="US", value_text="62",
                              source_url="https://trends.google.com/", observed_on=date(2026, 12, 10))
    I.record_keyword_evidence(session, "budget drone", source_type="youtube_search_results",
                              observation="Top results are mostly reviews", group="technology",
                              source_url="https://www.youtube.com/results?search_query=budget+drone")
    opp = I.create_opportunity(session, title="Scope picks for lever guns", group="firearms-survival",
                               topic_id=t.id, problem_note_id=prob.id, audience_problem=prob.body,
                               evidence=[{"kind": "note", "ref": str(prob.id)}], hypothesis="h",
                               recommendation="r", target_channel=SPZ)
    I.set_opportunity_status(session, opp.id, "researching", "checking")
    session.commit()
    return w, t, sb, opp


def test_export_v2_holds_briefs_keywords_opportunities_without_api_evidence(session, client, fake):
    _world(session, client, fake)
    raw = json.loads(session.scalar(select(SavedBrief)).evidence_json)
    assert any("collected_at" in v or "key" in v for v in raw.values())  # the live row has API details
    doc = export_user_data(session)
    assert doc["version"] == 3
    d = doc["data"]
    b = d["saved_briefs"][0]
    assert b["group"] == "firearms-survival" and b["status"] == "reviewed" and b["owner_note"] == "good one"
    assert b["target_youtube_channel_id"] == SPZ and len(b["titles"]) == 7 and b["created_at"]
    for v in b["evidence"].values():
        assert set(v) <= {"section", "source_url", "expired"} and v["expired"] is True
    assert b["evidence_check"]["expired"] is True
    kw = {k["phrase"]: k for k in d["keyword_evidence"]}
    assert kw["lever action scope"]["observed_on"] == "2026-12-10" and kw["lever action scope"]["value_text"] == "62"
    assert kw["budget drone"]["group"] == "technology"
    o = d["opportunities"][0]
    assert o["status"] == "researching" and o["topic"]["title"] == "Lever guns"
    assert o["problem_note"]["body_sha"] and o["target_youtube_channel_id"] == SPZ


def test_round_trip_into_empty_database_keeps_links_and_groups(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    eng, s2 = _fresh()
    try:
        r = import_user_data(s2, doc)
        assert r.added["saved_briefs"] == 1 and r.added["keyword_evidence"] == 2 and r.added["opportunities"] == 1
        fire = s2.scalar(select(ResearchGroup).where(ResearchGroup.slug == "firearms-survival"))
        tech = s2.scalar(select(ResearchGroup).where(ResearchGroup.slug == "technology"))
        b = s2.scalar(select(SavedBrief))
        assert b.group_id == fire.id and b.topic is not None and b.topic.title == "Lever guns"
        assert b.status == "reviewed" and b.target_channel_id == SPZ and len(json.loads(b.titles_json)) == 7
        assert all(set(v) <= {"section", "source_url", "expired"} for v in json.loads(b.evidence_json).values())
        assert json.loads(b.evidence_check_json)["imported"] is True
        kws = {k.phrase: k for k in s2.scalars(select(KeywordEvidence))}
        assert kws["lever action scope"].group_id == fire.id and kws["budget drone"].group_id == tech.id
        assert kws["lever action scope"].observed_on == date(2026, 12, 10)
        o = s2.scalar(select(Opportunity))
        assert o.group_id == fire.id and o.topic_id == b.topic_id and o.status == "researching"
        assert o.problem_note_id is not None and o.target_channel_id == SPZ
        src = session.scalar(select(Opportunity))
        assert o.created_at.replace(tzinfo=None) == src.created_at.replace(tzinfo=None)
    finally:
        s2.close()
        eng.dispose()


def test_second_import_adds_no_duplicates(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    r = import_user_data(session, doc)  # into the same database
    assert "saved_briefs" not in r.added and "keyword_evidence" not in r.added and "opportunities" not in r.added
    assert r.unchanged["saved_briefs"] == 1 and r.unchanged["keyword_evidence"] == 2
    assert session.scalar(select(func.count(SavedBrief.id))) == 1
    assert session.scalar(select(func.count(KeywordEvidence.id))) == 2
    assert session.scalar(select(func.count(Opportunity.id))) == 1


def test_dry_run_writes_nothing(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    eng, s2 = _fresh()
    try:
        r = import_user_data(s2, doc, dry_run=True)
        assert r.added["saved_briefs"] == 1
        for m in (SavedBrief, KeywordEvidence, Opportunity, ResearchGroup):
            assert s2.scalar(select(func.count()).select_from(m)) == 0
    finally:
        s2.close()
        eng.dispose()


def test_target_must_be_owned_and_in_the_same_group(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    doc["data"]["saved_briefs"][0]["target_youtube_channel_id"] = FUT          # owned, but technology
    doc["data"]["opportunities"][0]["target_youtube_channel_id"] = "UC" + "z" * 22  # not owned at all
    eng, s2 = _fresh()
    try:
        r = import_user_data(s2, doc)
        assert s2.scalar(select(SavedBrief)).target_channel_id is None
        assert s2.scalar(select(Opportunity)).target_channel_id is None
        assert sum("target channel" in w for w in r.warnings) == 2
    finally:
        s2.close()
        eng.dispose()


def test_group_isolation_unknown_group_skipped_and_foreign_topic_unlinked(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    d = doc["data"]
    d["keyword_evidence"][1]["group"] = "gardening"            # a group nobody has
    d["research_groups"] = [g for g in d["research_groups"] if g["slug"] != "gardening"]
    d["opportunities"][0]["topic"] = {"title": "Drones", "created_at": next(
        t["created_at"] for t in d["research_topics"] if t["title"] == "Drones")}  # a technology topic
    eng, s2 = _fresh()
    try:
        r = import_user_data(s2, doc)
        assert r.added["keyword_evidence"] == 1
        assert s2.scalar(select(KeywordEvidence).where(KeywordEvidence.phrase == "budget drone")) is None
        assert any("gardening" in w for w in r.warnings)
        o = s2.scalar(select(Opportunity))
        assert o.topic_id is None and any("another group" in w for w in r.warnings)
        assert s2.scalar(select(func.count(KeywordEvidence.id)).where(KeywordEvidence.group_id.is_(None))) == 0
    finally:
        s2.close()
        eng.dispose()


def test_api_details_put_back_into_a_file_are_dropped_on_import(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    ev = doc["data"]["saved_briefs"][0]["evidence"]
    k = next(iter(ev))
    ev[k].update({"collected_at": "2026-01-01T00:00:00Z", "key": "video:XXXXXXXXXXX", "views": 123456})
    session.query(SavedBrief).delete()
    session.commit()
    import_user_data(session, doc)
    stored = json.loads(session.scalar(select(SavedBrief)).evidence_json)
    assert stored[k] == {"section": ev[k]["section"], "source_url": ev[k]["source_url"], "expired": True}
    assert "123456" not in session.scalar(select(SavedBrief)).evidence_json


def test_version_1_file_still_imports(session, client, fake):
    _world(session, client, fake)
    doc = export_user_data(session)
    doc["version"] = 1
    for k in ("saved_briefs", "keyword_evidence", "opportunities"):
        doc["data"].pop(k)
        doc.get("counts", {}).pop(k, None)
    eng, s2 = _fresh()
    try:
        r = import_user_data(s2, doc)
        assert r.added.get("research_topics", 0) >= 1 and "saved_briefs" not in r.added
        assert s2.scalar(select(func.count(SavedBrief.id))) == 0
    finally:
        s2.close()
        eng.dispose()


def test_bad_v2_records_are_refused_before_anything_is_written(session, client, fake):
    import pytest

    from backend.app.services.user_data import UserDataError
    _world(session, client, fake)
    doc = export_user_data(session)
    doc["data"]["keyword_evidence"][1]["value_text"] = "1,200 searches"  # youtube_search_results takes no figure
    eng, s2 = _fresh()
    try:
        with pytest.raises(UserDataError):
            import_user_data(s2, doc)
        assert s2.scalar(select(func.count()).select_from(ResearchGroup)) == 0
    finally:
        s2.close()
        eng.dispose()
